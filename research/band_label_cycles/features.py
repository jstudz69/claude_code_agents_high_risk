"""Shared loader: adds what happened before and after each labelled bar.

prev   previous different word inside the same leg ("start" if none)
age    bars spent in the current word so far (1 = first bar)
to_flip   bars until the 9 SMA is on the other side (NaN if the data ends first)
to_push   bars until the next bar labelled strong or outside in the same leg (NaN if none)
push_first  1 if a push comes before the flip, 0 if the flip comes first, NaN if unknown
split  "disc" or "hold" by date
"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import band_labels as bl

W = list(bl.WORDS)
PUSH = (bl.W["strong"], bl.W["outside"])
FIRM = (bl.W["strong"], bl.W["resting"], bl.W["outside"])
SPLIT = {"1m": "2026-12-08", "5m": "2026-09-01", "30m": "2026-09-01", "4h": "2026-09-01"}  # holdout starts here


def load(panel_dir, tf):
    d = pd.read_parquet(f"{panel_dir}/labels_{tf}.parquet").sort_values(["symbol", "t_end"]).reset_index(drop=True)
    d["w"] = pd.Categorical.from_codes(d.word, W)
    n = len(d); idx = np.arange(n)
    newleg = (d.symbol != d.symbol.shift()) | (d.leg != d.leg.shift())
    newspell = newleg | (d.word != d.word.shift())
    d["legkey"] = newleg.cumsum(); d["spell"] = newspell.cumsum()
    d["age"] = d.groupby("spell").cumcount() + 1
    # previous different word in the leg
    first = d[newspell.values][["spell", "legkey", "word"]].copy()
    first["prev"] = first.groupby("legkey").word.shift().fillna(-1).astype(int)
    first["prev2"] = first.groupby("legkey").prev.shift().fillna(-1).astype(int)
    d = d.merge(first[["spell", "prev", "prev2"]], on="spell", how="left")
    d["prevw"] = d.prev.map(lambda k: "start" if k < 0 else W[k])
    # forward: leg end
    last_of_leg = d.groupby("legkey").cumcount(ascending=False)
    sym_last_leg = d.groupby("symbol").legkey.transform("max")
    d["to_flip"] = np.where(d.legkey == sym_last_leg, np.nan, last_of_leg + 1)
    # forward: next push bar within the leg (strictly after this bar)
    is_push = d.word.isin(PUSH).values
    nxt = np.where(is_push, idx, n + 10 ** 9).astype(float)
    nxt = np.minimum.accumulate(nxt[::-1])[::-1]          # next push at or after i
    nxt_after = np.concatenate([nxt[1:], [np.inf]])
    leg_end = idx + last_of_leg.values                    # last index of this leg
    tp = nxt_after - idx
    d["to_push"] = np.where(nxt_after <= leg_end, tp, np.nan)
    d["push_first"] = np.where(~np.isnan(d.to_push), 1.0, np.where(np.isnan(d.to_flip), np.nan, 0.0))
    d["resolve"] = np.where(d.push_first == 1, d.to_push, d.to_flip)
    d["split"] = np.where(d.date.astype(str) < SPLIT[tf], "disc", "hold")
    d["arrive"] = (d.age == 1)
    return d
