"""Swing-study factors and outcomes, one symbol at a time. Research only; reads bar files.

Every factor in row D uses daily bars up to and including D and 30m bars that ENDED by D's regular close.
Every outcome in row D starts at the open of D+1. Prefixes: `l_` scored/signed for a long, `s_` for a short.
Column dictionary and definitional choices: README.md.
"""
import os
import sys

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "prime_bands_backtest"))
from pb_engine import DAY, ORD0, WARM, bands, close_mod, intraday_arrays, resample, sma  # noqa: E402

START = pd.Timestamp("2020-01-02")
H = [1, 3, 5, 10, 20]
HOLD, STOP_ATR, T1, T2 = 20, 1.5, 1.5, 3.0
FRESH_OUT = 5
PASS = 7.0


# ---------------------------------------------------------------- loading
def load_daily(bars_dir, sym):
    """Daily bars indexed by trading date (the UTC date of the stamp)."""
    df = pd.read_parquet(os.path.join(bars_dir, f"{sym}_day.parquet"))
    d = df[["open", "high", "low", "close", "volume"]].astype(float)
    d.index = pd.DatetimeIndex(df["ts_utc"]).tz_convert("UTC").tz_localize(None).normalize().as_unit("ns")
    d.index.name = "date"
    if d.index.has_duplicates or not d.index.is_monotonic_increasing:
        raise ValueError(f"{sym}: daily bars not strictly increasing")
    if len(d) and d["volume"].iloc[-1] == 0:  # unfinished newest bar
        d = d.iloc[:-1]
    return d


def load_30m(bars_dir, sym):
    p = os.path.join(bars_dir, f"{sym}_30minute.parquet")
    return pd.read_parquet(p) if os.path.exists(p) else None


# ---------------------------------------------------------------- maths
def lag(x, n):
    return np.r_[np.full(min(n, len(x)), np.nan), x[:-n]] if n else x


def roll(x, n, fn):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = fn(sliding_window_view(x, n), axis=1)
    return out


def wilder(x, n):
    """Wilder smoothing seeded with a simple mean; leading NaNs are skipped."""
    out = np.full(len(x), np.nan)
    ok = np.flatnonzero(~np.isnan(x))
    if len(ok) < n:
        return out
    k = ok[0] + n - 1
    cur = out[k] = x[ok[0]:k + 1].mean()
    for i in range(k + 1, len(x)):
        cur = (cur * (n - 1) + x[i]) / n
        out[i] = cur
    return out


def ema(x, n):
    out = np.full(len(x), np.nan)
    ok = np.flatnonzero(~np.isnan(x))
    if len(ok) < n:
        return out
    k, a = ok[0] + n - 1, 2 / (n + 1)
    cur = out[k] = x[ok[0]:k + 1].mean()
    for i in range(k + 1, len(x)):
        cur = a * x[i] + (1 - a) * cur
        out[i] = cur
    return out


def atr14(h, l, c):
    pc = lag(c, 1)
    tr = np.where(np.isnan(pc), h - l, np.fmax(h - l, np.fmax(np.abs(h - pc), np.abs(l - pc))))
    return wilder(tr, 14)


def rsi14(c):
    d = c - lag(c, 1)
    up, dn = wilder(np.where(np.isnan(d), np.nan, np.maximum(d, 0)), 14), wilder(np.where(np.isnan(d), np.nan, np.maximum(-d, 0)), 14)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(dn == 0, np.where(up == 0, 50.0, 100.0), 100 - 100 / (1 + up / dn)) + 0 * up


def known(x, *need):
    """Boolean -> 1/0, NaN where any input is NaN."""
    return np.where(np.any([np.isnan(v) for v in need], axis=0), np.nan, np.asarray(x, dtype=float))


def fresh(x):
    """x is 1 / 0 / NaN by day. True on a day in the state after 5 known days out of it."""
    out = np.zeros(len(x), bool)
    n = FRESH_OUT
    if len(x) > n:
        out[n:] = (x[n:] == 1) & (sliding_window_view(x[:-1], n) == 0).all(axis=1)
    return out


# ---------------------------------------------------------------- factors
def etf_gate(etf, spy):
    """Sector gate by date: state +1 / -1 / 0 and its two inputs."""
    d = etf.join(spy["close"].rename("spy"), how="inner")
    c, s = d["close"].to_numpy(), d["spy"].to_numpy()
    m20 = sma(c, 20)
    vs20 = (c / m20 - 1) * 100
    rel = (c / lag(c, 21) - s / lag(s, 21)) * 100
    st = np.where((vs20 > 0) & (rel > 0), 1.0, np.where((vs20 < 0) & (rel < 0), -1.0, 0.0))
    st[np.isnan(vs20) | np.isnan(rel)] = np.nan
    return pd.DataFrame({"state": st, "vs20_pct": vs20, "rel21_pts": rel}, index=d.index)


def rs_points(rel, big):
    return np.where(np.isnan(rel), np.nan, np.where(rel > big, 1.0, np.where(rel > 0, 0.5, 0.0)))


def chart_score(d, spy_close):
    """All chart-score inputs, components and totals, long and mirrored short."""
    h, l, c, v = (d[k].to_numpy() for k in ("high", "low", "close", "volume"))
    n = len(c)
    o = {}
    bars = np.arange(1, n + 1)
    dv20 = sma(c * v, 20)
    s10, s20, s50, s200 = (sma(c, k) for k in (10, 20, 50, 200))
    # under 200 bars: the rubric's "close > 200DMA" uses the average of all bars so far (such rows are never eligible)
    young = bars < 200
    avg_all = np.cumsum(c) / bars
    slow, fast = np.where(young, avg_all, s200), np.where(young, c, s50)
    a = atr14(h, l, c)
    o.update(atr14=a, atr_pct=a / c * 100, dollar_vol20=dv20, sma10=s10, sma20=s20, sma50=s50, sma200=s200)
    # money flow inputs
    sgn = np.sign(c - lag(c, 1))
    dollar = c * v
    with np.errstate(divide="ignore", invalid="ignore"):
        o["net_flow20_pct"] = roll(sgn * dollar, 20, np.sum) / roll(np.where(np.isnan(sgn), np.nan, dollar), 20, np.sum) * 100
        up, dn = (roll(np.where(np.isnan(sgn), np.nan, np.where(sgn == k, v, 0)), 20, np.sum) for k in (1, -1))
        o["updown_vol20"] = np.where((dn == 0) & (up > 0), np.inf, up / dn)
        clv = np.where(h > l, ((c - l) - (h - c)) / np.where(h > l, h - l, 1), 0.0)
        o["cmf20"] = roll(clv * v, 20, np.sum) / roll(v, 20, np.sum)
    obv = np.cumsum(np.nan_to_num(sgn) * v)
    w = np.arange(20) - 9.5
    o["obv_slope20"] = roll(obv, 20, lambda x, axis: ((x - x[:, :1]) * w).sum(axis=1) / (w * w).sum()) / sma(v, 20)
    o["obv_chg20"] = (obv - lag(obv, 20)) / sma(v, 20)
    # relative strength, momentum, setup inputs
    sp = spy_close
    o["rs21_pts"], o["rs63_pts"] = ((c / lag(c, k) - sp / lag(sp, k)) * 100 for k in (21, 63))
    o["rsi14"] = rsi14(c)
    macd = ema(c, 12) - ema(c, 26)
    o["macd_hist"] = macd - ema(macd, 9)
    o["hard_gate"] = ((dv20 < 5e6) | np.isnan(dv20) | (c < 1) | (bars < 60)).astype(float)

    for p, s, ext_h in (("l_", 1, h), ("s_", -1, -l)):  # a short is the long rule on negated prices
        C, S10, S20, S50 = s * c, s * s10, s * s20, s * s50
        t1 = known((C > S50) & (S50 > lag(S50, 5)), S50, lag(S50, 5))
        o[p + "t1_alt1d"] = known((C > S50) & (S50 > lag(S50, 1)), S50, lag(S50, 1))
        t2 = known(s * fast > s * slow, fast, slow)
        t3 = known((S10 > S20) & (S20 > S50), S50)
        o.update({p + "t1_above_rising50": t1, p + "t2_50_vs_200": t2, p + "t3_stack": t3, p + "trend": t1 + t2 + t3})
        ud = o["updown_vol20"] if s == 1 else np.divide(1, o["updown_vol20"], out=np.full(n, np.inf), where=o["updown_vol20"] != 0)
        f = [known(s * o["net_flow20_pct"] > 10, o["net_flow20_pct"]), known(ud > 1.3, o["updown_vol20"]),
             known(s * o["cmf20"] > 0.05, o["cmf20"]), known(s * o["obv_slope20"] > 0, o["obv_slope20"])]
        k = np.sum(f, axis=0)
        o.update({p + m: x for m, x in zip(("f1_netflow", "f2_updown", "f3_cmf", "f4_obv"), f)})
        o[p + "flow_count"] = k
        o[p + "flow"] = np.where(np.isnan(k), np.nan, np.select([k == 4, k == 3, k == 2], [2.0, 1.5, 1.0], 0.0))
        o[p + "rs1m"], o[p + "rs3m"] = rs_points(s * o["rs21_pts"], 3), rs_points(s * o["rs63_pts"], 5)
        o[p + "rs"] = o[p + "rs1m"] + o[p + "rs3m"]
        # trigger: extreme of sessions D-20 .. D-4 (20 sessions before D, minus the last 3 of them)
        trig = lag(roll(ext_h, 17, np.max), 4)
        dist, ext = (trig - C) / a, (C - S20) / a
        o[p + "trigger"], o[p + "dist_trig_atr"], o[p + "ext20_atr"] = s * trig, dist, ext

        def setup(dist, above):
            two = (dist <= 1.5) & (dist >= -1) & (ext < 4)
            one = ((ext >= 4) & (ext <= 5)) | (((dist > 1.5) & (dist <= 2.5) | (dist < -1) & (dist >= -above)) & (ext < 4))
            x = np.where(two, 2.0, np.where(one, 1.0, 0.0))
            x[C < S50] = 0
            x[np.isnan(dist) | np.isnan(ext) | np.isnan(S50)] = np.nan
            return x
        o[p + "setup"] = setup(dist, 1)
        o[p + "setup_alt_above"] = setup(dist, 2.5)  # sensitivity: also 1 point when 1-2.5 ATR past the trigger
        o[p + "setup_alt_win"] = setup((lag(roll(ext_h, 17, np.max), 3) - C) / a, 1)  # sensitivity: window D-19 .. D-3
        r = o["rsi14"] if s == 1 else 100 - o["rsi14"]
        o[p + "m1_rsi"], o[p + "m2_macd"] = known((r >= 50) & (r <= 80), r), known(s * o["macd_hist"] > 0, o["macd_hist"])
        o[p + "mom"] = 0.5 * (o[p + "m1_rsi"] + o[p + "m2_macd"])
        o[p + "score_no_setup"] = o[p + "trend"] + o[p + "flow"] + o[p + "rs"] + o[p + "mom"]
        raw = o[p + "score_no_setup"] + o[p + "setup"]
        o[p + "score"] = np.where(o["hard_gate"] == 1, np.minimum(raw, 5), raw)
        o[p + "pass"] = known(o[p + "score"] >= PASS, o[p + "score"])
    o["bars_prior"] = bars - 1.0
    return pd.DataFrame(o, index=d.index)


def pb_side(h, l, c):
    """Sign of SMA 9 minus the Prime Bands midline; NaN before 265 bars."""
    _, mid, _, _ = bands(h, l, c)
    x = np.sign(sma(c, 9) - mid)
    x[:WARM - 1] = np.nan
    return x


def tf_state(d30, d):
    """30m and 4h Prime Bands side at each daily bar's regular close, from bars that ended by then."""
    days = np.asarray((d.index - pd.Timestamp(0)).days, dtype=np.int64) + ORD0
    T = days * DAY + close_mod(days)
    out = pd.DataFrame(np.nan, index=d.index, columns=["tf_side_30m", "tf_bar_end_30m", "tf_side_4h", "tf_bar_end_4h",
                                                         "tf_basis_break", "tf_agree"])
    if d30 is None or not len(d30):
        return out
    a = intraday_arrays(d30, 30)
    b = resample(a, 240)
    last30 = np.searchsorted(a["end"], T, side="right") - 1
    today = (last30 >= 0) & (a["start"][np.maximum(last30, 0)] // DAY == days)  # the stock traded that day
    for k, f in (("30m", a), ("4h", b)):
        s = pb_side(f["h"], f["l"], f["c"]) if len(f["c"]) else np.zeros(0)
        i = np.searchsorted(f["end"], T, side="right") - 1
        out[f"tf_side_{k}"] = np.where(today & (i >= 0), np.r_[s, np.nan][np.maximum(i, 0)], np.nan)
        out[f"tf_bar_end_{k}"] = np.where(i >= 0, np.r_[f["end"], 0][np.maximum(i, 0)] - days * DAY, np.nan)
    # price-basis break: a spin-off adjusted in the daily file but not in the 30m file leaves a fake jump in the
    # 30m series. Marked while the 265 4h bars behind the state mix days that match the daily close with days that do not.
    off = np.where(today, np.abs(a["c"][np.maximum(last30, 0)] / d["close"].to_numpy() - 1) > 0.02, np.nan)
    j = np.flatnonzero(today)
    i4 = np.searchsorted(b["end"], T, side="right") - 1
    first4 = b["start"][np.maximum(i4 - WARM + 1, 0)] // DAY
    lo = np.searchsorted(days[j], first4[j])
    cs = np.r_[0, np.cumsum(off[j])]
    k = np.arange(len(j))
    cnt, m = cs[k + 1] - cs[lo], k + 1 - lo
    # one odd close is noise (an auction print); a break is 3+ days on each basis
    out.iloc[j, out.columns.get_loc("tf_basis_break")] = ((cnt >= 3) & (m - cnt >= 3)).astype(float)
    ag = np.where(out.tf_side_30m == out.tf_side_4h, out.tf_side_30m, 0.0)
    ag[out.tf_side_30m.isna() | out.tf_side_4h.isna() | (out.tf_basis_break == 1)] = np.nan
    out["tf_agree"] = ag
    return out


STATES = {  # fresh_<name>: the state as 1 / 0 / NaN
    "gate_long": lambda f: known(f.gate_state == 1, f.gate_state), "gate_short": lambda f: known(f.gate_state == -1, f.gate_state),
    "sect_long": lambda f: known(f.sect_state == 1, f.sect_state), "sect_short": lambda f: known(f.sect_state == -1, f.sect_state),
    "l_pass": lambda f: f.l_pass.to_numpy(), "s_pass": lambda f: f.s_pass.to_numpy(),
    "tf_up": lambda f: known(f.tf_agree == 1, f.tf_agree), "tf_down": lambda f: known(f.tf_agree == -1, f.tf_agree),
    "pb_up": lambda f: known(f.daily_pb_side == 1, f.daily_pb_side), "pb_down": lambda f: known(f.daily_pb_side == -1, f.daily_pb_side),
    "both_long": lambda f: f.both_long.to_numpy(), "both_short": lambda f: f.both_short.to_numpy(),
    "all3_long": lambda f: f.all3_long.to_numpy(), "all3_short": lambda f: f.all3_short.to_numpy(),
}


def score_bin(x):
    b = pd.cut(x, [-np.inf, 5, 7, 8.5, np.inf], right=False, labels=["<5", "5-7", "7-8.5", "8.5+"])
    return pd.Series(b, index=x.index).astype(object)


def symbol_factors(d, d30, spy, gate, sect):
    """All factors for every daily bar of one stock (rows before START included)."""
    d = d[d.index.isin(spy.index)]
    f = chart_score(d, spy["close"].reindex(d.index).to_numpy())
    f.insert(0, "close", d["close"])
    f["long_eligible"] = (f.dollar_vol20 >= 5e6) & (f.bars_prior >= 200)
    f["short_eligible"] = (f.dollar_vol20 >= 20e6) & (f.close >= 10) & (f.bars_prior >= 200)
    f["short_eligible_noprice"] = (f.dollar_vol20 >= 20e6) & (f.bars_prior >= 200)
    for p, e in (("gate_", gate), ("sect_", sect)):
        f = f.join(etf_gate(e, spy).add_prefix(p))
    f["daily_pb_side"] = pb_side(*(d[k].to_numpy() for k in ("high", "low", "close")))
    f = f.join(tf_state(d30, d))
    sc = spy["close"].to_numpy()
    m = sma(sc, 200)
    f["spy_above200"] = pd.Series(known(sc > m, m), index=spy.index).reindex(f.index)
    f["l_bin"], f["s_bin"] = score_bin(f.l_score), score_bin(f.s_score)
    for p, k in (("l_", 1), ("s_", -1)):
        n = {"l_": "long", "s_": "short"}[p]
        f["both_" + n] = known((f.gate_state == k) & (f[p + "pass"] == 1), f.gate_state, f[p + "pass"])
        f["all3_" + n] = known((f["both_" + n] == 1) & (f.tf_agree == k), f["both_" + n], f.tf_agree)
    for k, fn in STATES.items():
        f["fresh_" + k] = fresh(np.asarray(fn(f), dtype=float))
    return f


# ---------------------------------------------------------------- outcomes
def simulate(o, h, l, c, atr, side):
    """Trade-like outcome for a signal at every row: entry at the next open, 20 sessions, daily bars.

    Per day, in this order: open through the stop -> filled at the open; stop touched -> stop price (stop first even if a
    target was touched too); +1.5R touched -> half off; +3R touched -> rest off. Stop stays at -1R. Targets fill at their price.
    """
    n = len(c)
    o, h, l, c = (o, h, l, c) if side == 1 else (-o, -l, -h, -c)
    i = np.arange(max(n - HOLD, 0))
    e, r = o[i + 1], STOP_ATR * atr[i]
    stop, t1, t2 = e - r, e + T1 * r, e + T2 * r
    left, R, hit, days = np.ones(len(i)), np.zeros(len(i)), np.zeros(len(i)), np.full(len(i), np.nan)
    bad = np.isnan(e) | np.isnan(r)
    for k in range(1, HOLD + 1):
        O, Hh, L, C = o[i + k], h[i + k], l[i + k], c[i + k]
        bad |= np.isnan(O) | np.isnan(C)
        op = left > 0
        out = op & (L <= stop)
        R[out] += (left * (np.minimum(O, stop) - e) / r)[out]
        left[out], days[out] = 0, k
        a = op & ~out & (Hh >= t1) & (hit == 0)
        R[a] += 0.5 * T1
        left[a], hit[a] = 0.5, 1
        b = op & ~out & (Hh >= t2)
        R[b] += 0.5 * T2
        left[b], days[b] = 0, k
        if k == HOLD:
            z = left > 0
            R[z] += (left * (C - e) / r)[z]
            days[z] = k
    pad = lambda x: np.r_[np.where(bad, np.nan, x), np.full(n - len(i), np.nan)]
    return pad(hit), pad(R), pad(days)


def symbol_outcomes(d, atr, cal):
    """Raw outcomes by date. Horizons count sessions of the SPY calendar; a missing bar gives NaN, never a shifted date."""
    x = d.reindex(cal[cal >= d.index[0]])
    o, h, l, c = (x[k].to_numpy() for k in ("open", "high", "low", "close"))
    a = atr.reindex(x.index).to_numpy()
    lead = lambda v, k: np.r_[v[k:], np.full(min(k, len(v)), np.nan)]
    out = {}
    e = lead(o, 1)
    for k in H:
        r = (lead(c, k) / e - 1) * 1e4
        out[f"l_ret_{k}"], out[f"s_ret_{k}"] = r, -r
    for p, s in (("l_", 1), ("s_", -1)):
        out[p + "hit15"], out[p + "R"], out[p + "trade_days"] = simulate(o, h, l, c, a, s)
    return pd.DataFrame(out, index=x.index).reindex(d.index)


def add_excess(p):
    """Excess over the equal-weighted mean of long-eligible stocks with the same signal date (so same entry and exit)."""
    for k in [f"ret_{h}" for h in H] + ["R"]:
        for s in ("l_", "s_"):
            m = p[s + k].where(p.long_eligible).groupby(p["date"]).transform("mean")
            p[s + "x" + k] = p[s + k] - m
    p["n_universe"] = p.long_eligible.groupby(p["date"]).transform("sum")
    return p


def build_symbol(sym, meta, d, d30, etfs, start=START):
    spy = etfs["SPY"]
    d = d[d.index.isin(spy.index)]
    f = symbol_factors(d, d30, spy, etfs[meta["gate_etf"]], etfs[meta["sector_etf"]])
    f = f.join(symbol_outcomes(d, f["atr14"], spy.index))
    f = f[f.index >= start].reset_index()
    f.insert(1, "symbol", sym)
    for i, k in enumerate(("sector", "gate_etf", "sector_etf")):
        f.insert(2 + i, k, meta[k])
    f.insert(5, "day_idx", spy.index.get_indexer(pd.DatetimeIndex(f["date"])))
    return f


FACTOR_KEYS_EXCLUDE = ("l_ret", "s_ret", "l_xret", "s_xret", "l_R", "s_R", "l_xR", "s_xR", "l_hit15", "s_hit15",
                       "l_trade_days", "s_trade_days")


def outcome_columns(p):
    return [c for c in p.columns if c.startswith(FACTOR_KEYS_EXCLUDE)]


def factor_columns(p):
    out = set(outcome_columns(p)) | {"n_universe"}
    return [c for c in p.columns if c not in out]
