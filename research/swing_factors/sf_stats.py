"""Shared statistics for the swing study: samples, block bootstrap, cell tables, contrasts.

    import sf_stats as st
    p = st.load(sample="long")            # 2020 on; split = discovery / holdout; blocks = calendar months
    q = st.load(sample="tf")              # days with tf_agree; split = half1 / half2; blocks = ISO weeks
    st.cell_table(p, ["gate_state", "l_pass"], "l_xret_5", view="fresh", where=p.long_eligible)
    st.contrast(p, p.both_long, p.l_pass, "l_xret_5", where=p.long_eligible)

Pass the panel as loaded and put row filters (eligibility, regime) in `where`: the fresh view needs every day of a stock.
"""
import numpy as np
import pandas as pd

PANEL = "/home/user/pb_data/swing/panel.parquet"
DRAWS, SEED, COST_BPS, FRESH_OUT = 2000, 20261229, 10.0, 5


def load(path=PANEL, sample="long", columns=None):
    if columns is not None:
        columns = list(dict.fromkeys(["date", "symbol", "day_idx", "tf_agree", "long_eligible", "short_eligible", *columns]))
    p = pd.read_parquet(path, columns=columns)
    if sample == "long":
        p["split"] = np.where(p.date < "2024-01-01", "discovery", "holdout")
        p["block"] = block_id(p.date, "M")
    elif sample == "tf":
        p = p[p.date >= p.date[p.tf_agree.notna()].min()].copy()  # rows with NaN tf_agree stay: use where=p.tf_agree.notna()
        days = np.sort(p.date.unique())
        p["split"] = np.where(p.date < days[(len(days) + 1) // 2], "half1", "half2")
        p["block"] = block_id(p.date, "W")
    else:
        raise ValueError(sample)
    return p.sort_values(["symbol", "date"], ignore_index=True)


def block_id(dates, kind):
    """'M' calendar month, 'W' ISO week, or '<n>M' / '<n>W' for runs of n of them (use longer runs for longer holds)."""
    n, k = int(kind[:-1] or 1), kind[-1]
    d = pd.DatetimeIndex(dates)
    if k == "M":
        return (d.year * 12 + d.month - 1).to_numpy() // n
    return np.asarray((d.normalize() - pd.Timestamp("1970-01-05")).days) // 7 // n  # weeks start on Monday


def fresh_mask(df, state, known=None):
    """First day a stock is in `state` after 5 consecutive sessions known to be out of it (all five present in df).

    A NaN state (or known == False) is unknown, which is neither in nor out.
    """
    state = pd.Series(np.asarray(state))
    x = np.asarray(state.fillna(False), dtype=bool)
    kn = state.notna().to_numpy() & (True if known is None else np.asarray(known, dtype=bool))
    o = np.lexsort((df["day_idx"].to_numpy(), df["symbol"].to_numpy(dtype=str)))
    s, d, y, kn = df["symbol"].to_numpy(dtype=str)[o], df["day_idx"].to_numpy()[o], x[o], kn[o]
    ok = y & kn
    ok[:FRESH_OUT] = False
    for k in range(1, FRESH_OUT + 1):
        ok[k:] &= (s[k:] == s[:-k]) & (d[k:] == d[:-k] + k) & ~y[:-k] & kn[:-k]
    out = np.zeros(len(df), bool)
    out[o] = ok
    return out


def _sums(v, b, nb):
    return np.bincount(b, v, nb), np.bincount(b, minlength=nb).astype(float)


def _draws(nb, draws, seed):
    """Block weights: how often each block is drawn. The same draws are used for every cell of a split."""
    return np.random.default_rng(seed).multinomial(nb, np.full(nb, 1 / nb), size=draws).astype(float)


def _ci_p(theta, star, min_ok=0.9):
    star = star[np.isfinite(star)]
    if len(star) < min_ok * DRAWS or not np.isfinite(theta):
        return np.nan, np.nan, np.nan
    lo, hi = np.percentile(star, [2.5, 97.5])
    return lo, hi, (1 + np.sum(np.abs(star - theta) >= abs(theta))) / (len(star) + 1)


def bh(p):
    """Benjamini-Hochberg q-values; NaN stays NaN."""
    p = np.asarray(p, dtype=float)
    q = np.full(len(p), np.nan)
    ok = np.flatnonzero(~np.isnan(p))
    if len(ok):
        o = ok[np.argsort(p[ok])]
        q[o] = np.minimum(np.minimum.accumulate((p[o] * len(o) / np.arange(1, len(o) + 1))[::-1])[::-1], 1)
    return q


def _splits(sp, pooled):
    return sorted(set(sp)) + ["all"] * pooled


def _in(sp, s):
    return np.ones(len(sp), bool) if s == "all" else sp == s


def _prep(df, where, outcome, block):
    keep = np.isfinite(df[outcome].to_numpy(float))
    if where is not None:
        keep &= np.asarray(pd.Series(where).fillna(False), dtype=bool)
    b = df["block"].to_numpy() if block is None else block_id(df["date"], block)
    return keep, b


def cell_table(df, by, outcome, view="state", where=None, block=None, draws=DRAWS, seed=SEED, cost_bps=COST_BPS,
               pooled=False):
    """One row per cell and split. mean/median/CI/net are in the outcome's unit (bps for returns, R for R).

    p: two-sided, share of centred bootstrap means at least as far from zero as the observed one. q: BH over the whole table.
    net subtracts cost_bps from the mean; NaN for outcomes that are not in bps. A cell with NaN in `by` is dropped.
    pooled=True adds rows with split = "all" (both splits together), for the 2026 sample.
    """
    by = [by] if isinstance(by, str) else list(by)
    keep, blk = _prep(df, where, outcome, block)
    bps = "ret_" in outcome
    cells = df[by].drop_duplicates().dropna().sort_values(by)
    v, sp, day = df[outcome].to_numpy(float), df["split"].to_numpy(dtype=str), df["date"].to_numpy()
    rows, W = [], {}
    for s in _splits(sp, pooled):
        u = np.unique(blk[keep & _in(sp, s)])
        W[s] = (u, _draws(len(u), draws, seed)) if len(u) else (u, None)
    for cell in cells.itertuples(index=False):
        m = np.ones(len(df), bool)
        for k, x in zip(by, cell):
            m &= (df[k] == x).to_numpy(dtype=bool, na_value=False)
        if view == "fresh":
            m = fresh_mask(df, m, df[by].notna().all(axis=1))
        elif view != "state":
            raise ValueError(view)
        for s, (u, w) in W.items():
            i = np.flatnonzero(m & keep & _in(sp, s))
            r = dict(zip(by, cell), split=s, view=view, n=len(i))
            if len(i):
                x = v[i]
                S, N = _sums(x, np.searchsorted(u, blk[i]), len(u))
                with np.errstate(invalid="ignore", divide="ignore"):
                    star = (w @ S) / (w @ N)
                lo, hi, p = _ci_p(x.mean(), star, 0.9 * draws / DRAWS)
                r.update(days=len(np.unique(day[i])), blocks=int((N > 0).sum()), mean=x.mean(), median=np.median(x),
                         hit=(x > 0).mean(), ci_lo=lo, ci_hi=hi, p=p, net=x.mean() - cost_bps if bps else np.nan)
            rows.append(r)
    t = pd.DataFrame(rows)
    if "p" in t:
        t["q"] = bh(t["p"])
    return t


def contrast(df, mask_a, mask_b, outcome, view="state", where=None, block=None, draws=DRAWS, seed=SEED, pooled=False):
    """Mean of A minus mean of B per split; whole blocks are resampled for both together, so shared market days cancel.

    Fresh view: masks built with == turn unknown (NaN) into False; pass the 1 / 0 / NaN column itself (e.g. df.all3_long) to keep it unknown.
    """
    keep, blk = _prep(df, where, outcome, block)
    ms = [fresh_mask(df, m) if view == "fresh" else np.asarray(pd.Series(np.asarray(m)).fillna(False), dtype=bool)
          for m in (mask_a, mask_b)]
    v, sp = df[outcome].to_numpy(float), df["split"].to_numpy(dtype=str)
    rows = []
    for s in _splits(sp, pooled):
        u = np.unique(blk[keep & _in(sp, s)])
        i = [np.flatnonzero(m & keep & _in(sp, s)) for m in ms]
        r = dict(split=s, view=view, n_a=len(i[0]), n_b=len(i[1]), blocks=len(u))
        if len(i[0]) and len(i[1]):
            w = _draws(len(u), draws, seed)
            with np.errstate(invalid="ignore", divide="ignore"):
                star = [(w @ S) / (w @ N) for S, N in (_sums(v[j], np.searchsorted(u, blk[j]), len(u)) for j in i)]
            a, b = v[i[0]].mean(), v[i[1]].mean()
            lo, hi, p = _ci_p(a - b, star[0] - star[1], 0.9 * draws / DRAWS)
            r.update(mean_a=a, mean_b=b, diff=a - b, ci_lo=lo, ci_hi=hi, p=p)
        rows.append(r)
    t = pd.DataFrame(rows)
    if "p" in t:
        t["q"] = bh(t["p"])
    return t
