"""Build the clean bar store from raw broker JSON dumps and run quality checks.

Usage: python build_store.py [--raw DIR] [--out DIR]
Reads every *.json in raw/, writes <SYMBOL>_<interval>.parquet and MANIFEST.json,
prints the quality tables. Nothing is filled or fabricated: interpolated bars are
dropped, everything else the broker returned is kept.
"""
import argparse
import glob
import json
import os

import pandas as pd

UNIVERSE = ("QQQ XLK SMH IGV NVDA AMD AVGO MU MSFT AAPL META GOOGL AMZN TSLA NET PLTR CRWD PANW "
            "SPY IWM XLF XLE XLV JPM XOM UNH WMT CAT").split()
INTERVALS = ["minute", "5minute", "hour", "day"]
COLS = ["ts_utc", "open", "high", "low", "close", "volume", "session"]
PX = ["open", "high", "low", "close"]
HOLIDAYS = set("""2024-12-25 2025-01-01 2025-01-09 2025-01-20 2025-02-17 2025-04-18 2025-05-26 2025-06-19
2025-07-04 2025-09-01 2025-11-27 2025-12-25 2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25
2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25""".split())
EARLY_CLOSE = {"2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"}


def load_raw(raw):
    parts = {}
    for f in sorted(glob.glob(os.path.join(raw, "*.json"))):
        with open(f) as fh:
            results = json.load(fh)["data"]["results"]
        for r in results:
            if not r["bars"]:
                continue
            d = pd.DataFrame(r["bars"])
            if "interpolated" not in d:
                d["interpolated"] = False
            d["interpolated"] = d["interpolated"].eq(True)
            parts.setdefault((r["symbol"], r["interval"]), []).append(d)
    return parts


def clean(frames, interval):
    d = pd.concat(frames, ignore_index=True)
    raw_n = len(d)
    d = d[~d["interpolated"]]
    d = d.rename(columns={"begins_at": "ts_utc", "open_price": "open", "high_price": "high",
                          "low_price": "low", "close_price": "close"})
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    for c in PX:
        d[c] = d[c].astype(float)
    d["volume"] = d["volume"].astype("int64")
    if "session" not in d:
        d["session"] = None
    d = d[COLS].drop_duplicates()
    conflicts = int(d.duplicated("ts_utc").sum())  # same bar, different values across pages
    d = d.drop_duplicates("ts_utc", keep="last").sort_values("ts_utc").reset_index(drop=True)
    if interval == "day" and len(d) and d["volume"].iloc[-1] == 0:
        d = d.iloc[:-1]
    return d, raw_n, conflicts


def et_dates(d, interval):
    ts = d["ts_utc"] if interval == "day" else d["ts_utc"].dt.tz_convert("America/New_York")
    return ts.dt.strftime("%Y-%m-%d")


def check(sym, interval, d, conflicts):
    days = et_dates(d, interval)
    have = set(days)
    expected = [x.strftime("%Y-%m-%d") for x in pd.bdate_range(min(have), max(have))]
    missing = [x for x in expected if x not in have and x not in HOLIDAYS]
    odd = sorted(x for x in have if x in HOLIDAYS or pd.Timestamp(x).weekday() > 4)
    row = dict(symbol=sym, first=d["ts_utc"].iloc[0].strftime("%Y-%m-%d %H:%M"),
               last=d["ts_utc"].iloc[-1].strftime("%Y-%m-%d %H:%M"), bars=len(d), days=len(have),
               missing_days=len(missing), odd_days=len(odd), dup_ts=int(d["ts_utc"].duplicated().sum()),
               conflicts=conflicts, zero_vol=int((d["volume"] == 0).sum()),
               bad_px=int(((d["high"] < d["low"]) | (d[PX] <= 0).any(axis=1)
                           | (d["high"] < d[["open", "close"]].max(axis=1))
                           | (d["low"] > d[["open", "close"]].min(axis=1))).sum()))
    problems = [f"{sym} {interval} missing {missing}"] if missing else []
    if odd:
        problems.append(f"{sym} {interval} non-trading days present {odd}")
    if interval != "day":
        full = {"minute": 390, "5minute": 78, "hour": 6}[interval]
        short = {"minute": 210, "5minute": 42, "hour": 3}[interval]
        floor = {"minute": 300, "5minute": 60, "hour": 6}[interval]
        n = d.groupby([days, "session"]).size().unstack(fill_value=0).reindex(columns=["pre", "reg", "post"], fill_value=0)
        normal = ~n.index.isin(EARLY_CLOSE)
        thin = n.index[normal & (n["reg"] < floor)].tolist()
        row.update(reg_expected=int(sum(full if x else short for x in normal)), reg_bars=int(n["reg"].sum()),
                   thin_days=len(thin), pre_med=int(n["pre"].median()), pre_min=int(n["pre"].min()),
                   post_med=int(n["post"].median()))
        if thin:
            problems.append(f"{sym} {interval} thin regular days {[(t, int(n.loc[t, 'reg'])) for t in thin]}")
    return row, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="/home/user/pb_data/raw")
    ap.add_argument("--out", default="/home/user/pb_data/bars")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    parts = load_raw(a.raw)
    manifest, rows, problems = {}, {i: [] for i in INTERVALS}, []
    for sym in UNIVERSE:
        for iv in INTERVALS:
            if (sym, iv) not in parts:
                problems.append(f"{sym} {iv} NO RAW DATA")
                continue
            d, _, conflicts = clean(parts[(sym, iv)], iv)
            if d.empty:
                problems.append(f"{sym} {iv} NO REAL BARS")
                continue
            d.to_parquet(os.path.join(a.out, f"{sym}_{iv}.parquet"), index=False)
            manifest.setdefault(sym, {})[iv] = dict(first=d["ts_utc"].iloc[0].isoformat(),
                                                    last=d["ts_utc"].iloc[-1].isoformat(), bars=len(d))
            row, p = check(sym, iv, d, conflicts)
            rows[iv].append(row)
            problems += p
    with open(os.path.join(a.out, "MANIFEST.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)
    for iv in INTERVALS:
        print(f"\n== {iv}")
        print(pd.DataFrame(rows[iv]).to_string(index=False))
    print("\n== problems")
    print("\n".join(problems) or "none")


if __name__ == "__main__":
    main()
