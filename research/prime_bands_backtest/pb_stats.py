"""Shared statistics for the Prime Bands analysts, so every number is computed the same way.

    import pb_stats as ps
    d = ps.load("cross", "5m")                          # hygiene filters, split, split-specific baselines
    ps.excess(d, "30m")                                 # signed return minus direction x baseline, bps
    ps.cell_table(d, by=["session", "align_closed"], outcome="30m")
    ps.contrast(d, d.align_closed == 2, d.align_closed == 0, "30m")
    ps.contrast_table(d, {"aligned vs against": (d.align_closed == 2, d.align_closed == 0),
                          "SMA200 right vs wrong": (d.right_side_sma200 == 1, d.right_side_sma200 == 0)}, ["30m", "60m"])
    r = ps.load("reentry", "5m", target="sma9")         # outside / re-entry: always choose a target
    s = ps.load("setup", "5m")                          # every SMA 9 re-entry; the strategy is s.is_strategy
    ps.contrast_table(s, {"with vs against": (s.agree_state == "both_with", s.agree_state == "both_against")}, ["30m", "to1555"])
    ps.cell_table(s[s.is_strategy], ["direction"], "30m", base="agree")   # vs entering at any bar while both agree
    ps.cell_table(s[s.is_strategy], ["direction"], "mid_epi")             # an exit rule: raw return, no baseline
    ps.cell_table(r, by=["side"], outcome="60m")        # any numeric column works, e.g. outcome="reexit_within_60m"

Method. Unit of resampling = the trading date (all symbols together), 2,000 draws, fixed seed. The bootstrap gives the
standard error; CI and two-sided p use Student t with (days - 1) degrees of freedom, because plain percentile intervals
are too narrow with 8-20 days. Columns: d_ = discovery, h_ = holdout. q = Benjamini-Hochberg over the reportable
discovery cells of that one table. `holds` = same sign in both splits, discovery q < 0.10, and holdout ONE-SIDED p < 0.10
in the discovery direction. `holds_strict` = the same but the holdout 95% CI must exclude 0.
"""
import os

import numpy as np
import pandas as pd
from scipy import stats

EVENTS = os.environ.get("PB_EVENTS", "/home/user/pb_data/events")
FILES = {"cross": "events_cross", "cross_sma14": "events_cross_sma14", "outside": "events_outside", "reentry": "events_reentry",
         "setup": "events_setup"}
DRAWS, SEED, SHARE = 2000, 7, 0.6


def split_dates(tf, events_dir=None):
    """(first holdout date, all trading dates) from the 1m or the 5m cross sample (5m also serves 60m and 240m)."""
    d = pd.read_parquet(os.path.join(events_dir or EVENTS, "events_cross.parquet"), columns=["tf", "date"])
    dates = sorted(d.loc[d.tf == ("1m" if tf == "1m" else "5m"), "date"].unique())
    return dates[int(len(dates) * SHARE)], dates


def load(table, tf, target=None, clean_only=False, max_gap_bps=100, events_dir=None):
    """Events of one table and timeframe with default hygiene. What was dropped is in df.attrs['dropped'].
    clean_only=True also requires clean_60m, clean_240m and no trunc5m_recent."""
    root = events_dir or EVENTS
    d = pd.read_parquet(os.path.join(root, FILES[table] + ".parquet"), filters=[("tf", "==", tf)])
    if table in ("outside", "reentry"):
        if target not in ("price", "sma9"):
            raise ValueError("choose target='price' or target='sma9'")
        d = d[d.target == target]
    rets = [c for c in d if c.startswith("ret_")]
    dropped = {"start": len(d)}
    keep = d[rets].notna().any(axis=1)
    dropped["no_outcome"] = int((~keep).sum())
    d = d[keep]
    if max_gap_bps is not None:
        keep = ~(d.entry_gap_bps.abs() > max_gap_bps)
        dropped["entry_gap"] = int((~keep).sum())
        d = d[keep]
    if clean_only:
        keep = d.clean_60m & d.clean_240m & ~d.trunc5m_recent
        dropped["not_clean"] = int((~keep).sum())
        d = d[keep]
    d = d.reset_index(drop=True)
    first, _ = split_dates(tf, root)
    d["split"] = np.where(d.date < first, "discovery", "holdout")
    b = pd.read_parquet(os.path.join(root, "baseline_by_date.parquet"), filters=[("tf", "==", tf)])
    b["split"] = np.where(b.date < first, "discovery", "holdout")
    g = b.groupby(["symbol", "session", "split", "horizon"])[["sum_bps", "n"]].sum()
    g = (g.sum_bps / g.n).unstack("horizon").add_prefix("splitbase_")
    d = d.join(g, on=["symbol", "session", "split"])
    if table == "setup":  # same symbol, session, split and direction: entering at any bar while both larger timeframes agree
        b = pd.read_parquet(os.path.join(root, "baseline_agree_by_date.parquet"), filters=[("tf", "==", tf)])
        b["split"] = np.where(b.date < first, "discovery", "holdout")
        g = b.groupby(["symbol", "session", "split", "agree_dir", "horizon"])[["sum_bps", "n"]].sum()
        g = (g.sum_bps / g.n).unstack("horizon").add_prefix("splitagree_").reset_index()
        g["direction"] = g.pop("agree_dir").astype(float)
        d = d.merge(g, on=["symbol", "session", "split", "direction"], how="left", validate="m:1")
    d.attrs["dropped"] = dropped
    return d


def excess(df, h, units="bps", base="drift"):
    """Signed outcome minus direction x baseline of the same symbol, session and split. h = '30m', 'to1555', 'b4', ...
    base="agree" (setup table) subtracts instead the mean signed return of entering at ANY bar while the two larger
    timeframes agree with the trade. Late entries ('late3_30m') use the baseline of their horizon.
    Outcomes without a baseline (ride, MFE/MAE, *_within_* flags, any numeric column) come back unadjusted."""
    h = h[4:] if h.startswith("ret_") else h
    k = h.split("_")[1] if h.startswith("late") else h
    if base not in ("drift", "agree"):
        raise ValueError("base is 'drift' or 'agree'")
    if base == "agree":
        x = df[f"ret_{h}"] - df[f"splitagree_{k}"]  # KeyError if this outcome has no such baseline
    elif f"splitbase_{k}" in df and f"ret_{h}" in df:
        x = df[f"ret_{h}"] - df.direction * df[f"splitbase_{k}"]
    else:
        x = df[f"ret_{h}" if f"ret_{h}" in df else h].astype(float)
    return x / 100 / df.atr20_pct if units == "atr" else x


def raw(df, h):
    h = h[4:] if h.startswith("ret_") else h
    return df[f"ret_{h}" if f"ret_{h}" in df else h].astype(float)


def bh(p):
    """Benjamini-Hochberg q values; NaN p values are ignored."""
    p = np.asarray(p, float)
    q = np.full(len(p), np.nan)
    ok = np.flatnonzero(~np.isnan(p))
    if len(ok):
        o = ok[np.argsort(p[ok])]
        v = p[o] * len(o) / np.arange(1, len(o) + 1)
        q[o] = np.minimum(np.minimum.accumulate(v[::-1])[::-1], 1)
    return q


def _boot(groups, draws=DRAWS, seed=SEED):
    """groups = [(values, dates)] (1 = mean, 2 = difference a - b). Whole dates are resampled jointly.
    Returns estimate, CI low, CI high, two-sided p."""
    est = groups[0][0].mean() - (groups[1][0].mean() if len(groups) == 2 else 0)
    days, code = np.unique(np.concatenate([g[1] for g in groups]).astype(str), return_inverse=True)
    D, ndays, k, means = len(days), [], 0, []
    if D < 2:
        return est, np.nan, np.nan, np.nan
    W = np.random.default_rng(seed).multinomial(D, np.full(D, 1 / D), size=draws).astype(float)
    for v, dt in groups:
        c = code[k:k + len(v)]
        k += len(v)
        n = np.bincount(c, minlength=D)
        ndays.append((n > 0).sum())
        with np.errstate(invalid="ignore", divide="ignore"):
            means.append(W @ np.bincount(c, weights=v, minlength=D) / (W @ n))
    b = means[0] - means[1] if len(groups) == 2 else means[0]
    df = min(ndays) - 1
    if df < 1:
        return est, np.nan, np.nan, np.nan
    se = np.nanstd(b, ddof=1) * np.sqrt((df + 1) / df)
    if not se > 0:
        return est, np.nan, np.nan, np.nan
    t = stats.t.ppf(0.975, df)
    return est, est - t * se, est + t * se, 2 * stats.t.sf(abs(est) / se, df)


def _min_days(df, split, min_days, min_days_1m_holdout):
    return min_days_1m_holdout if split == "holdout" and (df.tf == "1m").all() else min_days


def _verdict(t):
    """Adds q, holds and holds_strict to a table with d_/h_ columns."""
    t["d_q"] = bh(t.d_p)
    same = np.sign(t.d_excess) == np.sign(t.h_excess)
    one_sided = np.where(same, t.h_p / 2, 1 - t.h_p / 2)
    t["h_p1"] = np.where(t.h_p.isna(), np.nan, one_sided)
    first = same & (t.d_q < 0.10)
    t["holds"] = first & (t.h_p1 < 0.10)
    t["holds_strict"] = first & ((t.h_lo > 0) | (t.h_hi < 0))
    return t


def cell_table(df, by, outcome, min_events=100, min_days=15, min_days_1m_holdout=8, draws=DRAWS, seed=SEED, base="drift"):
    """One row per cell. Per split: n, days, excess (mean), median, excess_atr, lo/hi (95% CI of the mean), hit (share of
    raw outcomes > 0), net2 / net5 (mean RAW return minus 2 / 5 bps), p. Cells under the minimum keep n and days only.
    Rows with a missing `by` value are left out."""
    by = [by] if isinstance(by, str) else list(by)
    w = df[by + ["date", "split"]].copy()
    w["_x"], w["_a"], w["_r"] = excess(df, outcome, base=base), excess(df, outcome, "atr", base), raw(df, outcome)
    w = w[w._x.notna()]
    is_ret = f"ret_{outcome.removeprefix('ret_')}" in df
    rows = []
    for key, g in w.groupby(by, observed=True):
        row = dict(zip(by, key if isinstance(key, tuple) else (key,)), outcome=outcome)
        for sp, p in (("discovery", "d_"), ("holdout", "h_")):
            s = g[g.split == sp]
            row[p + "n"], row[p + "days"] = len(s), s.date.nunique()
            ok = len(s) >= min_events and row[p + "days"] >= _min_days(df, sp, min_days, min_days_1m_holdout)
            m, lo, hi, pv = _boot([(s._x.to_numpy(), s.date.to_numpy())], draws, seed) if ok else [np.nan] * 4
            f = lambda v: v if ok else np.nan
            row.update({p + "excess": m, p + "lo": lo, p + "hi": hi, p + "median": f(s._x.median()),
                        p + "excess_atr": f(s._a.mean()) if is_ret else np.nan, p + "hit": f((s._r > 0).mean()),
                        p + "net2": f(s._r.mean() - 2) if is_ret else np.nan,
                        p + "net5": f(s._r.mean() - 5) if is_ret else np.nan, p + "p": pv})
        rows.append(row)
    return _verdict(pd.DataFrame(rows)) if rows else pd.DataFrame()


def contrast_table(df, pairs, outcomes, min_events=100, min_days=15, min_days_1m_holdout=8, draws=DRAWS, seed=SEED, base="drift"):
    """pairs = {label: (mask_a, mask_b)}. One row per label and outcome; excess = mean(a) - mean(b). Each group must meet
    the minimum counts. BH runs over the whole table, so put every contrast you test into one call."""
    rows = []
    for h in [outcomes] if isinstance(outcomes, str) else outcomes:
        x = excess(df, h, base=base)
        for lab, (a, b) in pairs.items():
            a, b = (np.asarray(pd.Series(m).fillna(False), bool) for m in (a, b))
            if (a & b).any():
                raise ValueError(f"groups overlap in {lab!r}")
            row = {"contrast": lab, "outcome": h}
            for sp, p in (("discovery", "d_"), ("holdout", "h_")):
                gs = [(x[k].to_numpy(), df.date[k].to_numpy()) for k in ((df.split == sp) & x.notna() & m for m in (a, b))]
                nd = [len(np.unique(g[1].astype(str))) for g in gs]
                ok = min(len(g[0]) for g in gs) >= min_events and min(nd) >= _min_days(df, sp, min_days, min_days_1m_holdout)
                m, lo, hi, pv = _boot(gs, draws, seed) if ok else [np.nan] * 4
                row.update({p + "n_a": len(gs[0][0]), p + "n_b": len(gs[1][0]), p + "days_a": nd[0], p + "days_b": nd[1],
                            p + "mean_a": gs[0][0].mean() if ok else np.nan, p + "mean_b": gs[1][0].mean() if ok else np.nan,
                            p + "excess": m, p + "lo": lo, p + "hi": hi, p + "p": pv})
            rows.append(row)
    return _verdict(pd.DataFrame(rows))


def contrast(df, mask_a, mask_b, outcome, **kw):
    """Single contrast: mean excess of a minus mean excess of b, per split. For several, use contrast_table (BH)."""
    return contrast_table(df, {"a - b": (mask_a, mask_b)}, [outcome], **kw)
