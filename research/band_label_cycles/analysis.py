#!/usr/bin/env python3
"""Tables behind the band label cycle report.

Usage: python3 analysis.py --panel PANEL_DIR --out TABLES_DIR
Writes, per timeframe: 1_label_shares.csv (share of bars, time in the word), 2_what_follows.csv (next different word
or flip), 3_legs.csv, 4_push_or_flip.csv (odds on arriving at a word, by period, by previous word, by pushes so far),
5_price.csv (forward return in the direction of the 9 SMA side, bps, t by day), 6_other_timeframes.csv.
"""
import argparse, os
import numpy as np, pandas as pd
import features as F

LOWER = {"5m": "1m", "30m": "5m", "4h": "30m"}


def day_t(x, dates):
    g = pd.DataFrame({"x": x, "d": dates}).dropna().groupby("d").x.agg(["sum", "size"])
    if len(g) < 3: return np.nan, np.nan, 0
    m = g["sum"].sum() / g["size"].sum(); r = g["sum"] - m * g["size"]
    se = np.sqrt((r ** 2).sum()) / g["size"].sum() * np.sqrt(len(g) / (len(g) - 1))
    return m, m / se, int(g["size"].sum())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--panel", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    P = {tf: F.load(a.panel, tf) for tf in ("1m", "5m", "30m", "4h")}
    T = {k: [] for k in ("1_label_shares", "2_what_follows", "3_legs", "4_push_or_flip", "5_price", "6_other_timeframes")}
    for tf, d in P.items():
        for k in (6, 12, 24): d[f"flip{k}"] = np.where(d.to_flip.isna(), np.nan, (d.to_flip <= k) * 1.0)
        sp = d.groupby("spell").agg(w=("w", "first"), n=("w", "size"), sym=("symbol", "first"), legkey=("legkey", "first"))
        s = pd.concat([d.w.value_counts(normalize=True).rename("share_of_bars"),
                       d[d.side > 0].w.value_counts(normalize=True).rename("share_above"),
                       d[d.side < 0].w.value_counts(normalize=True).rename("share_below"),
                       sp.groupby("w", observed=True).n.agg(visits="count", mean_bars="mean", median_bars="median", p90_bars=lambda x: x.quantile(.9))], axis=1)
        T["1_label_shares"].append(s.reset_index(names="word").assign(tf=tf))
        nxt = sp.w.astype(str).shift(-1); nxt[(sp.legkey != sp.legkey.shift(-1)).values] = "flip"; nxt[(sp.sym != sp.sym.shift(-1)).values] = None
        t = pd.crosstab(sp.w.astype(str), nxt, normalize="index").reset_index(names="word").melt("word", var_name="next", value_name="share")
        T["2_what_follows"].append(t[t.share > 0].assign(tf=tf))
        lg = d.groupby("legkey").agg(bars=("w", "size"), first=("w", "first"), max_pushes=("pushes", "max"),
                                     ever_strong=("word", lambda x: (x == F.bl.W["strong"]).any()), ever_outside=("word", lambda x: (x == F.bl.W["outside"]).any()))
        T["3_legs"].append(pd.DataFrame([{"tf": tf, "legs": len(lg), "mean_bars": lg.bars.mean(), "median_bars": lg.bars.median(), "p90_bars": lg.bars.quantile(.9),
                                          "never_pushed": (lg.max_pushes == 0).mean(), "one_push": (lg.max_pushes == 1).mean(), "two_plus": (lg.max_pushes >= 2).mean(),
                                          "ever_outside": lg.ever_outside.mean(), **{f"starts_{w}": (lg["first"] == w).mean() for w in F.W}}]))
        arr = d[d.arrive].copy(); arr["push"] = np.where(arr.word.isin(F.PUSH), np.nan, arr.push_first)
        arr["pushes_so_far"] = np.minimum(arr.pushes, 2).astype(str).replace("2", "2+")
        for by, name in ((["w"], "word"), (["w", "prevw"], "word + previous word"), (["w", "pushes_so_far"], "word + pushes so far")):
            g = arr.groupby(by + ["split"], observed=True).agg(n=("flip12", "size"), push_before_flip=("push", "mean"), bars_to_outcome=("resolve", "median"),
                                                               flip6=("flip6", "mean"), flip12=("flip12", "mean"), flip24=("flip24", "mean")).reset_index()
            g = g.pivot(index=by, columns="split").reset_index(); g.columns = ["_".join(c).strip("_") for c in g.columns]
            g.insert(0, "by", name); g.insert(0, "tf", tf); T["4_push_or_flip"].append(g)
        for sel, nm in ((d.arrive, "first bar of the word"), (pd.Series(True, index=d.index), "every bar")):
            for k in (6, 24):
                for w in F.W + ["any"]:
                    row = {"tf": tf, "bars_used": nm, "horizon_bars": k, "word": w}
                    for spl in ("disc", "hold"):
                        q = d[sel & (d.split == spl) & ((d.w == w) if w != "any" else True)]
                        m, t_, n = day_t(q.side * q[f"f{k}"], q.date); row.update({f"bps_{spl}": m, f"t_{spl}": t_, f"n_{spl}": n})
                    T["5_price"].append(pd.DataFrame([row]))
        hi = [c[5:] for c in d.columns if c.startswith("side_")]
        for h in hi:
            x = arr.assign(other=np.where(arr.side * arr[f"side_{h}"] > 0, "same side", "other side"))
            g = x.groupby(["w", "other"], observed=True).agg(n=("flip12", "size"), push_before_flip=("push", "mean"), flip12=("flip12", "mean")).reset_index()
            T["6_other_timeframes"].append(g.assign(tf=tf, other_tf=h, relation="larger"))
        if tf in LOWER:
            lo = P[LOWER[tf]][["symbol", "t_end", "side", "word"]].rename(columns={"side": "s_lo", "word": "w_lo"})
            x = pd.merge_asof(d.sort_values("t_end"), lo.sort_values("t_end"), on="t_end", by="symbol", tolerance=pd.Timedelta(minutes=60)).dropna(subset=["s_lo"])
            x["push"] = np.where(x.word.isin(F.PUSH), np.nan, x.push_first)
            x["other"] = np.where(x.s_lo * x.side > 0, "same side", "other side") + np.where(x.w_lo.isin(F.FIRM), ", firm", ", soft")
            g = x.groupby(["w", "other", "split"], observed=True).agg(n=("flip12", "size"), push_before_flip=("push", "mean"), flip12=("flip12", "mean")).reset_index()
            T["6_other_timeframes"].append(g.assign(tf=tf, other_tf=LOWER[tf], relation="smaller"))
    for k, parts in T.items():
        pd.concat(parts, ignore_index=True).round(4).to_csv(f"{a.out}/{k}.csv", index=False); print("wrote", k)


if __name__ == "__main__":
    main()
