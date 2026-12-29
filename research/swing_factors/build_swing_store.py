"""Build the swing-study bar store and universe.csv from raw broker JSON dumps.

Usage: python3 -I build_swing_store.py [--raw DIR] [--cand FILE] [--out DIR] [--fine DIR]
Writes <out>/bars/<SYMBOL>_day.parquet, <SYMBOL>_30minute.parquet, MANIFEST.json and
<out>/universe.csv, then prints the checks. Interpolated bars are dropped; nothing is
filled. Raw files are applied oldest to newest, so a later pull wins on a repeated bar.
"""
import argparse
import glob
import json
import os

import pandas as pd

ETFS = ("SPY QQQ XLK XLF XLV XLE XLI XLY XLP XLU XLB XLRE XLC SMH IGV CIBR XBI KRE XHB ITB XOP XRT XME "
        "IBB KBE").split()
PX = ["open", "high", "low", "close"]
COLS = ["ts_utc", *PX, "volume", "session"]
AGG = dict(open="first", high="max", low="min", close="last", volume="sum")
EARLY_CLOSE = {"2026-11-27", "2026-12-24"}
ET = "America/New_York"

SPDR = {"Technology": "XLK", "Financial Services": "XLF", "Healthcare": "XLV", "Energy": "XLE",
        "Industrials": "XLI", "Consumer Cyclical": "XLY", "Consumer Defensive": "XLP", "Utilities": "XLU",
        "Basic Materials": "XLB", "Real Estate": "XLRE", "Communication Services": "XLC"}
SECTOR_FIX = dict(UBER="XLI", ADP="XLI", XYZ="XLF", GRMN="XLY", APP="XLK", B="XLB")
GATE_BY_INDUSTRY = {"31130010": "SMH", "31130020": "SMH", "31110020": "IGV", "31110030": "IGV",
                    "20610010": "XBI", "10320020": "KRE", "30910020": "XOP",
                    "10150020": "XME", "10150030": "XME", "10150040": "XME", "10160020": "XME",
                    "10200010": "XRT", "10200030": "XRT", "10280010": "XRT", "10280030": "XRT",
                    "20550010": "XRT", "20550030": "XRT"}
GATE_FIX = dict(CRWD="CIBR", PANW="CIBR", FTNT="CIBR", ZS="CIBR", NET="CIBR", UBER="XLI", ADP="XLI", XYZ="XLF",
                APP="IGV", AMGN="XBI", GILD="XBI", BIIB="XBI", HDB="XLF", IBN="XLF", NU="XLF", EBAY="XRT",
                AMZN="XLY", MELI="XLY", BABA="XLY", PDD="XLY", SE="XLY", DASH="XLY")


def load_raw(raw):
    parts = {}
    for f in sorted(glob.glob(os.path.join(raw, "*.json")), key=os.path.getmtime):
        with open(f) as fh:
            results = json.load(fh)["data"]["results"]
        for r in results:
            if r["bars"]:
                parts.setdefault((r["symbol"], r["interval"]), []).append(pd.DataFrame(r["bars"]))
    return parts


def clean(frames):
    d = pd.concat(frames, ignore_index=True)
    interp = d["interpolated"].eq(True) if "interpolated" in d else pd.Series(False, d.index)
    d = d[~interp].rename(columns={"begins_at": "ts_utc", "open_price": "open", "high_price": "high",
                                   "low_price": "low", "close_price": "close"})
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    d[PX] = d[PX].astype(float)
    d["volume"] = d["volume"].astype("int64")
    if "session" not in d:
        d["session"] = None
    d = d[COLS].drop_duplicates()
    conflicts = int(d.duplicated("ts_utc").sum())
    return d.drop_duplicates("ts_utc", keep="last").sort_values("ts_utc").reset_index(drop=True), conflicts


def bad_px(d):
    return int(((d[PX] <= 0).any(axis=1) | (d["high"] < d[PX].max(axis=1)) | (d["low"] > d[PX].min(axis=1))).sum())


def universe(cand, stocks):
    rows = []
    for s in stocks:
        c = cand[s]
        sec = SECTOR_FIX.get(s, SPDR[c["SectorLabel"]])
        rows.append(dict(symbol=s, name=c["Name"], sector=c["SectorLabel"], industry=c["IndustryCode"],
                         gate_etf=GATE_FIX.get(s, GATE_BY_INDUSTRY.get(c["IndustryCode"], sec)), sector_etf=sec,
                         mcap=float(c["Market cap"])))
    return pd.DataFrame(rows).sort_values("mcap", ascending=False).drop(columns="mcap")


def cross_check(fine_dir, bars, stocks):
    out = []
    for s in stocks:
        p = os.path.join(fine_dir, f"{s}_5minute.parquet")
        if not os.path.exists(p):
            continue
        a = pd.read_parquet(p).set_index("ts_utc").resample("30min").agg(AGG).dropna()
        b = bars[(s, "30minute")].set_index("ts_utc")
        b = b[(b.index >= a.index.min()) & (b.index <= a.index.max())]
        j = a.join(b, how="outer", lsuffix="_5", rsuffix="_30")
        out.append(j.assign(symbol=s))
    j = pd.concat(out)
    print(f"\n== 30m vs 5m: {j.symbol.nunique()} symbols; only in 5m {int(j.close_30.isna().sum())}, "
          f"only in 30m {int(j.close_5.isna().sum())}, both {int((j.close_5.notna() & j.close_30.notna()).sum())}")
    j = j.dropna(subset=["close_5", "close_30"])
    ok = pd.DataFrame({c: (j[c + "_5"] - j[c + "_30"]).abs() <= 0.0051 for c in PX})
    ok["all4"] = ok[PX].all(axis=1)
    vr = j["volume_30"] / j["volume_5"]
    ok["vol_within_0.1pct"] = (vr - 1).abs() < 0.001
    ok["vol_30m_short_5pct"] = vr < 0.95
    ok["vol_30m_over_5pct"] = vr > 1.05
    ok["close_off_10bps"] = (j["close_5"] / j["close_30"] - 1).abs() > 0.001
    ok["range_off_10bps"] = ((j["high_5"] / j["high_30"] - 1).abs() > 0.001) | ((j["low_5"] / j["low_30"] - 1).abs() > 0.001)
    ses = j["session"]
    print((ok.groupby(ses).mean() * 100).round(2).assign(n=ses.value_counts()).T.to_string())
    hm = j.index.tz_convert(ET)
    bad = ~ok["all4"]
    print("mismatch % by ET bar", (bad.groupby(hm.strftime("%H:%M")).mean() * 100).round(1).to_dict())
    print("mismatch % by month", (bad.groupby(hm.strftime("%Y-%m")).mean() * 100).round(1).to_dict())
    print("mismatch % by symbol", (bad.groupby(j["symbol"]).mean() * 100).round(1).to_dict())
    d = bad.groupby(hm.strftime("%Y-%m-%d")).mean().sort_values(ascending=False).head(6)
    print("worst dates %", (d * 100).round(1).to_dict())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="/home/user/pb_data/swing/raw")
    ap.add_argument("--cand", default="/home/user/pb_data/swing/raw_scan/cand.json")
    ap.add_argument("--out", default="/home/user/pb_data/swing")
    ap.add_argument("--fine", default="/home/user/pb_data/bars")
    a = ap.parse_args()
    bdir = os.path.join(a.out, "bars")
    os.makedirs(bdir, exist_ok=True)
    with open(a.cand) as fh:
        cand = json.load(fh)
    parts = load_raw(a.raw)
    stocks = sorted({s for s, _ in parts} - set(ETFS))

    uni = universe(cand, stocks)
    uni.to_csv(os.path.join(a.out, "universe.csv"), index=False)
    print("universe", len(uni), "\n", uni.sector.value_counts().to_dict(), "\nsector_etf",
          uni.sector_etf.value_counts().to_dict())
    for g, x in uni.groupby("gate_etf"):
        print(f"gate {g} {len(x)}: {' '.join(x.symbol) if g not in SPDR.values() else ''}")

    bars, man, info = {}, {}, []
    for s in ETFS + stocks:
        for iv in ["day"] + (["30minute"] if s in cand and s not in ETFS else []):
            if (s, iv) not in parts:
                print("NO RAW DATA", s, iv)
                continue
            d, conf = clean(parts[(s, iv)])
            if d.empty:
                print("NO REAL BARS", s, iv)
                continue
            d.to_parquet(os.path.join(bdir, f"{s}_{iv}.parquet"), index=False)
            bars[(s, iv)] = d
            first, last = d.ts_utc.iloc[0], d.ts_utc.iloc[-1]
            man.setdefault(s, {})[iv] = dict(first=first.isoformat(), last=last.isoformat(), bars=len(d))
            info.append(dict(symbol=s, iv=iv, etf=s in ETFS, first=first, last=last, bars=len(d), conflicts=conf,
                             zero_vol=int((d.volume == 0).sum()), bad_px=bad_px(d)))
    info = pd.DataFrame(info)

    cal = set(bars[("SPY", "day")].ts_utc)
    gaps, odd, jumps = {}, {}, []
    for (s, iv), d in bars.items():
        if iv != "day":
            continue
        t = set(d.ts_utc)
        m = sorted(x for x in cal if d.ts_utc.iloc[0] < x < d.ts_utc.iloc[-1] and x not in t)
        o = sorted(t - cal)
        if m:
            gaps[s] = [f"{x:%Y-%m-%d}" for x in m]
            man[s]["day"]["missing_dates"] = gaps[s]
        for x in o:
            odd.setdefault(f"{x:%Y-%m-%d}", []).append(s)
        if d.ts_utc.iloc[0] > pd.Timestamp("2019-01-03", tz="UTC"):
            man[s]["day"]["late_start"] = True
        r = d.close / d.close.shift() - 1
        g = d.open / d.close.shift() - 1
        jumps += [(s, f"{t0:%Y-%m-%d}", round(x * 100, 1), round(y * 100, 1))
                  for t0, x, y in zip(d.ts_utc, r, g) if abs(x) > 0.4]
    print("\n== per interval")
    print(info.groupby(["iv", "etf"]).agg(symbols=("symbol", "size"), first_min=("first", "min"), first_max=("first", "max"),
          last_min=("last", "min"), last_max=("last", "max"), bars_min=("bars", "min"), bars_med=("bars", "median"),
          bars_max=("bars", "max"), zero_vol=("zero_vol", "sum"), bad_px=("bad_px", "sum"),
          conflicts=("conflicts", "sum")).T.to_string())
    day = info[info.iv == "day"]
    print("SPY calendar", len(cal), "calendar holes vs weekdays:", len(pd.bdate_range("2019-01-02", "2026-12-28")) - len(cal))
    print("day last-date counts", day["last"].dt.strftime("%F").value_counts().to_dict())
    print("day gaps inside life", gaps, "\ndates not in SPY", {k: (len(v), v[:30]) for k, v in odd.items()})
    late = day[day["first"] > pd.Timestamp("2019-01-03", tz="UTC")].sort_values("first")
    print("late starts", len(late), " ".join(f"{r.symbol}:{r['first']:%F}({r.bars})" for _, r in late.iterrows()))
    print("daily moves >40%", jumps)

    rows = []
    for (s, iv), d in bars.items():
        if iv != "30minute":
            continue
        t = d.ts_utc.dt.tz_convert(ET)
        n = d.groupby([t.dt.strftime("%Y-%m-%d"), "session"]).size().unstack(fill_value=0)
        n = n.reindex(columns=["pre", "reg", "post"], fill_value=0)
        dd = {f"{x:%Y-%m-%d}" for x in bars[(s, "day")].ts_utc}
        full = n[~n.index.isin(EARLY_CLOSE)].iloc[1:-1]
        miss = sorted(x for x in {f"{c:%Y-%m-%d}" for c in cal} if n.index[0] < x < n.index[-1] and x not in n.index)
        thin = full.index[full.reg < 13].tolist()
        early = [int(n.reg.get(x, -1)) for x in sorted(EARLY_CLOSE)]
        man[s]["30minute"].update(missing_days=miss, thin_regular_days=thin)
        rows.append(dict(symbol=s, first=f"{t.iloc[0]:%F %H:%M}", days=len(n), miss=len(miss), thin=len(thin), thin_d=thin,
                         reg=n.reg.sum(), pre=full.pre.median(), post=full.post.median(), early=tuple(early),
                         full_ext=(full.sum(axis=1) == 32).mean(), no_daily=len(set(n.index) - dd - {"2026-12-28"})))
    q = pd.DataFrame(rows)
    print("\n== 30m sessions\nfirst bar ET", q["first"].str[:10].value_counts().head(12).to_dict())
    print("late 30m", q[q["first"] > "2026-02-01"][["symbol", "first", "days"]].values.tolist())
    print("missing days", q[q.miss > 0][["symbol", "miss"]].values.tolist())
    print("thin reg days (<13 bars): symbols", int((q.thin > 0).sum()), "stock-days", int(q.thin.sum()))
    print(pd.Series([x for v in q.thin_d for x in v]).value_counts().head(10).to_dict())
    print(q.sort_values("thin", ascending=False)[["symbol", "thin"]].head(12).values.tolist())
    print("early close reg bars", q.early.value_counts().to_dict())
    print("pre bars/day median: quantiles", q.pre.quantile([0, .1, .25, .5, .75, 1]).to_dict(), "post", q.post.quantile([0, .1, .25, .5, .75, 1]).to_dict())
    print("share of days with all 32 bars, quantiles", q.full_ext.quantile([0, .1, .25, .5, .75, .9, 1]).round(3).to_dict(),
          "symbols >=95%", int((q.full_ext >= .95).sum()))
    print("lowest pre", q.sort_values("pre")[["symbol", "pre"]].head(15).values.tolist())
    print("30m days without daily bar", q[q.no_daily > 0][["symbol", "no_daily"]].values.tolist())
    # regular 30m session rebuilt to a day, against the daily bar
    k = []
    for (s, iv), d in bars.items():
        if iv == "30minute":
            r = d[d.session == "reg"]
            g = r.groupby(r.ts_utc.dt.tz_convert(ET).dt.strftime("%F")).agg(AGG)
            e = bars[(s, "day")].assign(d=lambda z: z.ts_utc.dt.strftime("%F")).set_index("d")
            k.append(g.join(e[PX + ["volume"]], how="inner", rsuffix="_d").assign(symbol=s))
    k = pd.concat(k)
    off = k[(k["close"] / k["close_d"] - 1).abs() > 0.02].groupby("symbol")
    for s, x in off:  # spin-offs / splits adjusted in one interval only
        if len(x) >= 3:
            man[s]["price_basis_differs_30m_vs_day"] = dict(first=x.index.min(), last=x.index.max(), days=len(x))
            print("PRICE BASIS DIFFERS", s, man[s]["price_basis_differs_30m_vs_day"])
    k = k[~k["symbol"].isin([s for s in man if "price_basis_differs_30m_vs_day" in man[s]])]
    e = pd.DataFrame({c: (k[c] / k[c + "_d"] - 1).abs() * 1e4 for c in PX})
    print("\n== regular 30m rebuilt to daily, abs diff bps, n", len(k))
    print(e.quantile([.5, .95, .99, 1]).round(1).to_string(), "\n>50bps", (e > 50).sum().to_dict())
    w = k.assign(e=e.max(axis=1)).sort_values("e", ascending=False).head(8)
    print(w[["symbol", "e", *PX, *[c + "_d" for c in PX]]].round(2).to_string())

    man = {"_meta": dict(first_real_30m=min(v["30minute"]["first"] for v in man.values() if "30minute" in v),
                         notes="interpolated bars dropped; nothing filled; ts_utc is the bar's left edge; daily bars stamped 00:00 UTC of the trading date"),
           **man}
    with open(os.path.join(bdir, "MANIFEST.json"), "w") as fh:
        json.dump(man, fh, indent=1)
    cross_check(a.fine, bars, stocks)


if __name__ == "__main__":
    main()
