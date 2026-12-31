#!/usr/bin/env python3
"""Do the label cycles say anything about real prices, or would any random path show them?

Rebuilds every symbol's bars with each bar's direction decided by a coin toss (the size of every
bar, and so the volatility pattern through the day, is kept; any tendency to trend or reverse is
removed), labels them with the same rule, and compares the odds with the real ones.

Usage: python3 null_model.py --bars DIR --tf 5m [--seeds 3] --out OUT.csv
"""
import argparse, glob, os, sys
import numpy as np, pandas as pd
import build_panel as bp, features as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import band_labels as bl


def series(sym, tf, bars):
    if tf == "1m": return bp.load(f"{bars}/{sym}_minute.parquet")
    d = bp.load(f"{bars}/{sym}_5minute.parquet")
    return d if tf == "5m" else bp.resample(d, 30)


def flipped(d, rng):
    c = np.log(d.close.values); h = np.log(d.high.values); l = np.log(d.low.values)
    p = np.concatenate([[c[0]], c[:-1]])
    r, a, b = c - p, h - p, l - p
    s = rng.choice([-1.0, 1.0], len(c)); s[0] = 1
    r2 = s * r; a2 = np.where(s > 0, a, -b); b2 = np.where(s > 0, b, -a)
    c2 = c[0] + np.cumsum(r2) - r2[0] + r[0] * 0; c2 = np.concatenate([[c[0]], c[0] + np.cumsum(r2[1:])])
    p2 = np.concatenate([[c2[0]], c2[:-1]])
    return np.exp(p2 + a2), np.exp(p2 + b2), np.exp(c2)


def stats(parts, tag):
    d = pd.concat(parts, ignore_index=True)
    d = d[d.word >= 0]; tmp = "/tmp/_null"; os.makedirs(tmp, exist_ok=True)
    d.to_parquet(f"{tmp}/labels_{tag}.parquet")
    F.SPLIT[tag] = "9999"; x = F.load(tmp, tag)
    rows = []
    share = x.w.value_counts(normalize=True)
    a = x[x.arrive]
    for w in F.W:
        q = a[a.w == w]; row = {"word": w, "share_of_bars": share.get(w, 0), "arrivals": len(q),
                                "median_bars_in_label": x[x.w == w].groupby("spell").size().median()}
        row["push_before_flip"] = q.push_first.mean() if w not in ("strong", "outside") else np.nan
        for k in (6, 12, 24):
            ok = q.to_flip.notna(); row[f"flip_within_{k}"] = (q.to_flip[ok] <= k).mean()
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bars", required=True); ap.add_argument("--tf", default="5m")
    ap.add_argument("--seeds", type=int, default=3); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    syms = sorted(os.path.basename(p).split("_")[0] for p in glob.glob(f"{a.bars}/*_5minute.parquet"))
    out = []
    for seed in [None] + list(range(a.seeds)):
        parts = []
        for sym in syms:
            d = series(sym, a.tf, a.bars)
            if seed is None: h, l, c = d.high.values, d.low.values, d.close.values
            else: h, l, c = flipped(d, np.random.default_rng([seed, abs(hash(sym)) % 10 ** 6]))
            L = bl.label_bars(h, l, c)
            x = pd.DataFrame({"symbol": sym, "tf": a.tf, "date": d.date, "t_end": d.ts_utc, "side": L["side"], "word": L["word"],
                              "leg": L["leg"], "leg_bars": L["leg_bars"], "pushes": L["pushes"]})
            x.loc[:bl.WARM - 1, "word"] = -1; parts.append(x)
        s = stats(parts, a.tf); s.insert(0, "data", "real" if seed is None else f"coin_toss_{seed}"); out.append(s)
        print(s.round(3).to_string(), flush=True)
    pd.concat(out).to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
