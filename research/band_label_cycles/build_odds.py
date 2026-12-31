#!/usr/bin/env python3
"""Build the odds table the band-forecaster agent reads, and check it on the later period.

Usage: python3 build_odds.py --panel PANEL_DIR --out ../../tools/band_label_odds.json [--tables DIR]

For every labelled bar the question is what comes next for the label, never for price:
  push    a bar labelled strong or outside comes before the 9 SMA changes side (not asked when
          the bar is already strong or outside)
  flip6 / flip12 / flip24   the 9 SMA is on the other side within that many bars
  next    the next different word in the leg, or "flip"
Cells, most specific first: word + previous word + time in the word + what the next timeframe
down is doing; word + previous word + time in the word; word + previous word; word.
A cell is used only with 300+ bars in each period. Odds are first counted on the early period and
scored on the later one (printed); the saved table then uses both periods and keeps each period's
figure so drift can be seen.
"""
import argparse, json, os
import numpy as np, pandas as pd
import features as F

LOWER = {"5m": "1m", "30m": "5m", "4h": "30m"}
TARGETS = ("push", "flip6", "flip12", "flip24")
LEVELS = (("word", "prevw", "ab", "low"), ("word_", "prevw", "ab"), ("word_", "prevw"), ("word_",))
MIN_N = 300


def prepare(panel):
    P = {tf: F.load(panel, tf) for tf in ("1m", "5m", "30m", "4h")}
    out = []
    for tf, d in P.items():
        d = d.copy()
        d["ab"] = pd.cut(d.age, [0, 1, 3, 8, 1e9], labels=["1", "2-3", "4-8", "9+"]).astype(str)
        d["push"] = np.where(d.word.isin(F.PUSH), np.nan, d.push_first)
        for k in (6, 12, 24): d[f"flip{k}"] = np.where(d.to_flip.isna(), np.nan, (d.to_flip <= k) * 1.0)
        d["low"] = "none"
        if tf in LOWER:
            lo = P[LOWER[tf]][["symbol", "t_end", "side", "word"]].rename(columns={"side": "s_lo", "word": "w_lo"})
            d = pd.merge_asof(d.sort_values("t_end"), lo.sort_values("t_end"), on="t_end", by="symbol",
                              tolerance=pd.Timedelta(minutes=60))
            ok = d.s_lo.notna()
            d.loc[ok, "low"] = np.where(d.s_lo[ok] * d.side[ok] > 0, "with", "against") + np.where(d.w_lo[ok].isin(F.FIRM), "_firm", "_soft")
        # next different word in the leg, or flip
        sp = d.sort_values(["symbol", "t_end"]).groupby("spell").agg(legkey=("legkey", "first"), w=("w", "first"), sym=("symbol", "first"))
        nxt = sp.w.astype(str).shift(-1); same = (sp.legkey == sp.legkey.shift(-1)).values
        nxt[~same] = "flip"; nxt[(sp.sym != sp.sym.shift(-1)).values] = None
        d["next"] = d.spell.map(nxt)
        d["remain"] = d.groupby("spell").cumcount(ascending=False) + 1
        d["word_"] = d.w.astype(str); d["word"] = d.word_
        out.append(d)
    return pd.concat(out, ignore_index=True)


def key(level, row_vals): return "|".join(str(v) for v in row_vals)


def cells(d, by_tf=True):
    """{scope: {level_index: DataFrame indexed by key columns with mean and n per target}}"""
    res = {}
    scopes = [("all", d)] + ([(tf, g) for tf, g in d.groupby("tf")] if by_tf else [])
    for name, g in scopes:
        res[name] = {}
        for li, cols in enumerate(LEVELS):
            cols = [c.rstrip("_") for c in cols]
            q = g[g.low != "none"] if "low" in cols else g
            res[name][li] = q.groupby(cols)[list(TARGETS)].agg(["mean", "count"])
    return res


def lookup(C, tf, target, vals):
    """vals: dict word, prevw, ab, low. Returns (p, n, where) from the most specific usable cell."""
    for li, cols in enumerate(LEVELS):
        cols = [c.rstrip("_") for c in cols]
        if "low" in cols and vals.get("low", "none") == "none": continue
        for scope in (tf, "all"):
            t = C.get(scope, {}).get(li)
            if t is None: continue
            k = tuple(vals[c] for c in cols)
            k = k if len(k) > 1 else k[0]
            if k in t.index:
                n = t.loc[k, (target, "count")]
                if n >= MIN_N: return float(t.loc[k, (target, "mean")]), int(n), f"{scope}:{'+'.join(cols)}"
    return None, 0, None


def score(d):
    """Fit on the early period, score on the later one. Brier skill against the later period scored with the early base rate."""
    disc, hold = d[d.split == "disc"], d[d.split == "hold"]
    C = cells(disc); rows = []
    hold = hold[(hold.arrive) | (hold.age % 3 == 0)]
    for target in TARGETS:
        h = hold[hold[target].notna()]; y = h[target].values
        base = disc[target].mean(); b0 = np.mean((y - base) ** 2)
        for name, levels in (("word only", (3,)), ("+ previous word", (2, 3)), ("+ time in word", (1, 2, 3)), ("+ next timeframe down", (0, 1, 2, 3))):
            p = np.full(len(h), base)
            done = np.zeros(len(h), bool)
            for li in levels:
                cols = [c.rstrip("_") for c in LEVELS[li]]
                # vectorised: merge the cell table per scope
                for scope in ("tf", "all"):
                    if scope == "tf":
                        tabs = pd.concat({tf: C[tf][li][target] for tf in C if tf != "all"}, names=["tf"]).reset_index()
                        m = h[["tf"] + cols].merge(tabs, on=["tf"] + cols, how="left")
                    else:
                        m = h[cols].merge(C["all"][li][target].reset_index(), on=cols, how="left")
                    use = (~done) & (m["count"].values >= MIN_N)
                    if "low" in cols: use &= (h.low.values != "none")
                    p[use] = m["mean"].values[use]; done |= use
            rows.append({"target": target, "inputs": name, "later_period_bars": len(h), "base_rate_early": round(base, 3),
                         "rate_later": round(y.mean(), 3), "brier_skill": round(1 - np.mean((y - p) ** 2) / b0, 3),
                         "mean_abs_gap_pts": None})
    return pd.DataFrame(rows)


def calibration(d):
    """Each early-period cell (word + previous word + time in word, all timeframes) against the later period."""
    cols = ["word", "prevw", "ab"]
    a = d[d.split == "disc"].groupby(cols)[list(TARGETS)].agg(["mean", "count"])
    b = d[d.split == "hold"].groupby(cols)[list(TARGETS)].agg(["mean", "count"])
    rows = []
    for t in TARGETS:
        x = pd.concat([a[t].add_prefix("early_"), b[t].add_prefix("later_")], axis=1).dropna()
        x = x[(x.early_count >= MIN_N) & (x.later_count >= MIN_N)].reset_index(); x.insert(0, "target", t)
        x["gap_pts"] = (x.later_mean - x.early_mean) * 100; rows.append(x)
    return pd.concat(rows, ignore_index=True)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--panel", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tables", default=None)
    a = ap.parse_args()
    d = prepare(a.panel)
    s = score(d); print(s.drop(columns="mean_abs_gap_pts").to_string(index=False))
    cal = calibration(d)
    print("cells checked", len(cal), "| mean absolute gap, points:", round(cal.gap_pts.abs().mean(), 1),
          "| share within 5 points:", round((cal.gap_pts.abs() <= 5).mean(), 2), "| worst:", round(cal.gap_pts.abs().max(), 1))
    if a.tables:
        os.makedirs(a.tables, exist_ok=True); s.to_csv(f"{a.tables}/later_period_skill.csv", index=False); cal.round(4).to_csv(f"{a.tables}/cell_calibration.csv", index=False)
    # the saved table: both periods together, each period's figure kept
    C = cells(d); Cd = cells(d[d.split == "disc"]); Ch = cells(d[d.split == "hold"])
    table = {}
    for scope in C:
        for li, cols in enumerate(LEVELS):
            cols = [c.rstrip("_") for c in cols]
            t = C[scope][li]
            for k, row in t.iterrows():
                kk = k if isinstance(k, tuple) else (k,)
                ent = {}
                for tg in TARGETS:
                    n = int(row[(tg, "count")])
                    if n < 2 * MIN_N: continue
                    e = {"p": round(float(row[(tg, "mean")]), 3), "n": n}
                    for nm, X in (("early", Cd), ("later", Ch)):
                        try:
                            r = X[scope][li].loc[k]
                            if r[(tg, "count")] >= MIN_N: e[nm] = round(float(r[(tg, "mean")]), 3)
                        except KeyError: pass
                    if "early" in e and "later" in e: ent[tg] = e
                if ent: table[f"{scope}|{'+'.join(cols)}|{'|'.join(kk)}"] = ent
    nxt = {}
    for (w, p), g in d[d.next.notna()].groupby(["word", "prevw"]):
        if len(g) < 2 * MIN_N: continue
        v = g.next.value_counts(normalize=True)
        nxt[f"{w}|{p}"] = {"n": int(len(g)), "next": {k: round(float(x), 3) for k, x in v.items() if x >= 0.03},
                           "median_bars_left_in_word": float(g.remain.median())}
    for w, g in d[d.next.notna()].groupby("word"):
        v = g.next.value_counts(normalize=True)
        nxt[f"{w}|any"] = {"n": int(len(g)), "next": {k: round(float(x), 3) for k, x in v.items() if x >= 0.03},
                           "median_bars_left_in_word": float(g.remain.median())}
    meta = {"built": str(pd.Timestamp.now(tz="UTC").date()), "symbols": int(d.symbol.nunique()),
            "bars": {tf: int(n) for tf, n in d.tf.value_counts().items()},
            "dates": {tf: [str(g.date.min()), str(g.date.max())] for tf, g in d.groupby("tf")},
            "later_period_starts": F.SPLIT, "min_bars_per_period": MIN_N,
            "price": "No label, label change or timeframe combination forecast price direction on the later period better than a coin toss. Never turn these odds into a price call."}
    json.dump({"meta": meta, "odds": table, "next_word": nxt}, open(a.out, "w"), indent=0, sort_keys=True)
    print("saved", a.out, len(table), "cells", os.path.getsize(a.out) // 1024, "KB")


if __name__ == "__main__":
    main()
