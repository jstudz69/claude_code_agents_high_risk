#!/usr/bin/env python3
"""Label every bar of the stored bars (1m, 5m, 30m, 4h) and save one table per timeframe.

Usage: python3 build_panel.py --bars DIR_WITH_PARQUET --out OUT_DIR
Bars: <SYMBOL>_{minute,5minute,hour}.parquet with ts_utc, open, high, low, close, volume.
Session 04:00-20:00 ET (the human's chart). 30m is built from 5m bars; 4h from hour bars up to
the first 5m day and from 5m bars after it. All labels use closed bars only.
Columns: symbol, tf, t_end (UTC end of bar), date (ET), minute (ET minute of day at bar start),
close, side, word, leg, leg_bars, pushes, f<k> = forward close-to-close return in bps over k bars,
a<k> = forward absolute high-low range in bps over k bars, and for the larger timeframes the
side_/word_/legbars_ of the last bar that had closed by t_end.
"""
import argparse, glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import band_labels as bl

HORIZONS = (1, 3, 6, 12, 24)
TF_MIN = {"1m": 1, "5m": 5, "30m": 30, "4h": 240}
HIGHER = {"1m": ("5m", "30m"), "5m": ("30m", "4h"), "30m": ("4h",), "4h": ()}


def load(path):
    d = pd.read_parquet(path).sort_values("ts_utc").drop_duplicates("ts_utc")
    et = d.ts_utc.dt.tz_convert("America/New_York")
    d["date"] = et.dt.date; d["minute"] = et.dt.hour * 60 + et.dt.minute
    return d[(d.minute >= 240) & (d.minute < 1200)].reset_index(drop=True)


def resample(d, size):
    d = d.assign(block=(d.minute - 240) // size)
    out = d.groupby(["date", "block"], sort=True).agg(ts_utc=("ts_utc", "first"), high=("high", "max"),
                                                     low=("low", "min"), close=("close", "last")).reset_index()
    out["minute"] = 240 + out["block"] * size
    return out[["date", "minute", "ts_utc", "high", "low", "close"]]


def frame(sym, tf, bars):
    if tf == "1m": d = load(f"{bars}/{sym}_minute.parquet")
    elif tf == "5m": d = load(f"{bars}/{sym}_5minute.parquet")
    elif tf == "30m": d = resample(load(f"{bars}/{sym}_5minute.parquet"), 30)
    else:
        five = load(f"{bars}/{sym}_5minute.parquet"); hour = load(f"{bars}/{sym}_hour.parquet")
        cut = sorted(five.date.unique())[1]
        d = pd.concat([resample(hour[hour.date < cut], 240), resample(five[five.date >= cut], 240)], ignore_index=True)
    d = d.reset_index(drop=True)
    L = bl.label_bars(d.high.values, d.low.values, d.close.values)
    n = len(d); c = d.close.values; h = d.high.values; l = d.low.values
    out = pd.DataFrame({"symbol": sym, "tf": tf, "date": d.date, "minute": d.minute.astype(int), "close": c,
                        "side": L["side"], "word": L["word"], "leg": L["leg"], "leg_bars": L["leg_bars"], "pushes": L["pushes"]})
    # bar end: block start + size, as wall-clock ET turned back into UTC
    start = pd.to_datetime(d.date.astype(str)).dt.tz_localize("America/New_York") + pd.to_timedelta(d.minute, unit="m")
    out["t_end"] = (start + pd.Timedelta(minutes=TF_MIN[tf])).dt.tz_convert("UTC")
    for k in HORIZONS:
        f = np.full(n, np.nan); f[:-k] = (c[k:] / c[:-k] - 1) * 1e4; out[f"f{k}"] = f
        a = np.full(n, np.nan)
        if n > k:
            from numpy.lib.stride_tricks import sliding_window_view as sw
            hi = sw(h[1:], k).max(1); lw = sw(l[1:], k).min(1)
            a[:len(hi)] = (hi - lw) / c[:len(hi)] * 1e4
        out[f"a{k}"] = a
    out.loc[:bl.WARM - 1, "word"] = -1
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bars", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    syms = sorted(os.path.basename(p).split("_")[0] for p in glob.glob(f"{a.bars}/*_5minute.parquet"))
    frames = {tf: [] for tf in TF_MIN}
    for sym in syms:
        per = {tf: frame(sym, tf, a.bars) for tf in TF_MIN}
        for tf, d in per.items():
            for hi in HIGHER[tf]:
                r = per[hi][["t_end", "side", "word", "leg_bars"]].rename(
                    columns={"side": f"side_{hi}", "word": f"word_{hi}", "leg_bars": f"legbars_{hi}"})
                d = pd.merge_asof(d.sort_values("t_end"), r.sort_values("t_end"), on="t_end")
            frames[tf].append(d)
        print(sym, {tf: len(d) for tf, d in per.items()}, flush=True)
    for tf, parts in frames.items():
        d = pd.concat(parts, ignore_index=True); d = d[d.word >= 0]
        d.to_parquet(f"{a.out}/labels_{tf}.parquet"); print(tf, len(d), d.date.min(), d.date.max())


if __name__ == "__main__":
    main()
