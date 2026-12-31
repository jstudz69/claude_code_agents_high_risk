"""Prime Bands multi-timeframe event engine. Research only: reads bar files, writes event tables.

Time convention: every bar carries integer ET-absolute minutes, `day_ordinal * 1440 + minute_of_day_ET`.
`start` is the bar's left edge, `end` = start + size (capped at 20:00 ET). An event at time T is the END of
its signal bar. A higher-timeframe bar may be used at T only if its `end` <= T.
Column meanings are in README.md.
"""
import os
import sys
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from prime_bands import atr, close_minute  # noqa: E402  (atr: Wilder; close_minute: 13:00 ET early closes)

TECH = "QQQ XLK SMH IGV NVDA AMD AVGO MU MSFT AAPL META GOOGL AMZN TSLA NET PLTR CRWD PANW".split()
CONTROL = "SPY IWM XLF XLE XLV JPM XOM UNH WMT CAT".split()
CONTEXT = ["QQQ", "XLK", "SMH", "SPY"]
INTERVALS = ["minute", "5minute", "hour", "day"]
TFS = {"1m": 1, "5m": 5, "60m": 60, "240m": 240}
STATE_TFS = ["1m", "5m", "30m", "60m", "240m"]  # timeframes with state columns; 30m has no events and is not in align_*
SETUP_TFS = {"1m": ("5m", "30m"), "5m": ("30m", "240m")}  # trigger timeframe: the two larger ones that must agree
SETUP_H = [5, 15, 30, 60, 120]
HIGHER = {"1m": ["5m", "60m", "240m"], "5m": ["60m", "240m"], "60m": ["240m"], "240m": []}
DAY, OPEN_, SESS0, SESS1 = 1440, 570, 240, 1200
LENGTH, SD, WARM = 50, 3, 265
E1_H = [5, 15, 30, 60, 120, 240]
E2_H = {"1m": [5, 15, 30, 60], "5m": [15, 30, 60, 120]}
E2_B = {"60m": [1, 2, 4, 8], "240m": [1, 2, 4]}
ORD0 = date(1970, 1, 1).toordinal()


# ---------------------------------------------------------------- loading
def load_raw(bars_dir, symbol):
    """{interval: DataFrame} for one symbol; a missing file gives None."""
    out = {}
    for iv in INTERVALS:
        p = os.path.join(bars_dir, f"{symbol}_{iv}.parquet")
        out[iv] = pd.read_parquet(p) if os.path.exists(p) else None
    return out


def et_abs(ts):
    """UTC timestamps -> ET-absolute minutes."""
    et = pd.DatetimeIndex(ts).tz_convert("America/New_York")
    days = np.asarray((et.tz_localize(None).normalize() - pd.Timestamp(0)).days, dtype=np.int64) + ORD0
    return days * DAY + np.asarray(et.hour, dtype=np.int64) * 60 + np.asarray(et.minute, dtype=np.int64)


def abs_to_utc(t):
    """ET-absolute minutes (float, NaN allowed) -> UTC timestamps."""
    t = pd.Series(np.asarray(t, dtype=float))
    naive = pd.Timestamp(0) + pd.to_timedelta(t - ORD0 * DAY, unit="m")
    return naive.dt.round("min").dt.tz_localize("America/New_York").dt.tz_convert("UTC")


_close_cache = {}


def close_mod(day_ord):
    """Regular close (minute of day ET) for each day ordinal."""
    day_ord = np.asarray(day_ord, dtype=np.int64)
    u, inv = np.unique(day_ord, return_inverse=True)
    for x in u:
        if x not in _close_cache:
            _close_cache[x] = close_minute(date.fromordinal(int(x)))
    return np.array([_close_cache[x] for x in u], dtype=np.int64)[inv] if len(u) else np.zeros(0, np.int64)


def intraday_arrays(df, size):
    """Session-filtered (04:00-20:00 ET) arrays from a raw intraday file."""
    if df is None or not len(df):
        return dict(start=np.zeros(0, np.int64), end=np.zeros(0, np.int64),
                    **{k: np.zeros(0) for k in "ohlcv"}, src5=np.zeros(0, bool))
    s = et_abs(df["ts_utc"])
    keep = (s % DAY >= SESS0) & (s % DAY < SESS1)
    d = df.loc[keep]
    s = s[keep]
    if (np.diff(s) <= 0).any():
        raise ValueError("bars not strictly increasing in time")
    end = np.minimum(s + size, s // DAY * DAY + SESS1)
    return dict(start=s, end=end, o=d["open"].to_numpy(float), h=d["high"].to_numpy(float),
                l=d["low"].to_numpy(float), c=d["close"].to_numpy(float), v=d["volume"].to_numpy(float),
                src5=np.ones(len(s), bool))


def resample(a, size):
    """Bars of `size` minutes anchored at 04:00 ET: group by date and (minutes since 04:00) // size."""
    s = a["start"]
    if not len(s):
        return dict(a)
    label = s // DAY * DAY + SESS0 + (s % DAY - SESS0) // size * size
    first = np.flatnonzero(np.r_[True, np.diff(label) != 0])
    last = np.r_[first[1:], len(s)] - 1
    lab = label[first]
    return dict(start=lab, end=np.minimum(lab + size, lab // DAY * DAY + SESS1),
                o=a["o"][first], h=np.maximum.reduceat(a["h"], first), l=np.minimum.reduceat(a["l"], first),
                c=a["c"][last], v=np.add.reduceat(a["v"], first), src5=np.logical_and.reduceat(a["src5"], first))


def build_60m(a5, ah):
    """60m from 5m bars; broker hour bars only for slots before 5m history (and its first, possibly partial, slot)."""
    r = resample(a5, 60)
    if not len(ah["start"]):
        return r
    if not len(r["start"]):
        keep, drop = np.ones(len(ah["start"]), bool), 0
    else:
        s0 = r["start"][0]
        drop = int((ah["start"] == s0).any())
        keep = ah["start"] < s0 + drop
    head = {k: ah[k][keep] for k in ah}
    head["src5"] = np.zeros(keep.sum(), bool)
    return {k: np.concatenate([head[k], r[k][drop:]]) for k in r}


# ---------------------------------------------------------------- indicator maths
def _roll(x, n, fn):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = fn(sliding_window_view(x, n), axis=1)
    return out


def sma(x, n):
    return _roll(x, n, np.mean)


def bands(h, l, c, length=LENGTH, sd=SD):
    """Vectorised equal of tools/prime_bands.prime_bands -> upper, mid, lower, colour (no warm-up mask)."""
    n = len(c)
    nan = np.full(n, np.nan)
    if n < 200:
        return nan, nan.copy(), nan.copy(), np.full(n, "", dtype=object)
    base = (_roll(h, length, np.max) + _roll(l, length, np.min)) / 2
    pc = np.r_[np.nan, c[:-1]]
    tr = np.where(np.isnan(pc), h - l, np.fmax(h - l, np.fmax(np.abs(h - pc), np.abs(l - pc))))
    a = nan.copy()
    cur = a[199] = tr[:200].mean()
    trl = tr.tolist()
    for i in range(200, n):  # Wilder recursion
        cur = (cur * 199 + trl[i]) / 200
        a[i] = cur
    up_b, lo_b = base + a * sd, base - a * sd
    win = length - 1  # the indicator's array holds length-1 values
    pad = lambda x: np.r_[np.full(win - 1, np.nan), x]
    upmax = np.fmax.reduce(sliding_window_view(pad(up_b), win), axis=1)
    lomin = np.fmin.reduce(sliding_window_view(pad(lo_b), win), axis=1)
    up, lo = sma(upmax, 15), sma(lomin, 15)
    mid = (up + lo) / 2
    diff = mid - np.r_[np.nan, np.nan, mid[:-2]]
    prev = np.r_[np.nan, diff[:-1]]
    code = np.where((diff > 0) & (prev <= 0), 1, np.where((diff < 0) & (prev >= 0), -1, 0))
    idx = np.maximum.accumulate(np.where(code != 0, np.arange(n), -1))
    held = np.where(idx >= 0, code[np.maximum(idx, 0)], 0)
    colour = np.array(["orange", "", "green"], dtype=object)[held + 1]
    return up, mid, lo, colour


def make_frame(a, tf):
    """Bars + bands + averages of one timeframe. Band values are NaN before WARM bars."""
    f = SimpleNamespace(tf=tf, n=len(a["start"]), **a)
    f.day = f.start // DAY
    f.close_mod = close_mod(f.day)
    f.up, f.mid, f.lo, f.colour = bands(f.h, f.l, f.c)
    for x in (f.up, f.mid, f.lo):
        x[:WARM - 1] = np.nan
    f.colour[:WARM - 1] = ""
    f.sma9, f.sma14 = sma(f.c, 9), sma(f.c, 14)
    f.sum8, f.sum13 = _roll(f.c, 8, np.sum), _roll(f.c, 13, np.sum)
    f.slope5 = f.mid - np.r_[np.full(5, np.nan), f.mid[:-5]] if f.n > 5 else np.full(f.n, np.nan)
    f.sma200 = sma(f.c, 200)
    f.sma200_slope5 = f.sma200 - np.r_[np.full(min(5, f.n), np.nan), f.sma200[:-5]] if f.n else np.zeros(0)
    # clean: all 265 bars feeding the band (and so the 200 feeding SMA 200) were built from 5m data
    bad = np.r_[0, np.cumsum(~f.src5)]
    k = np.arange(f.n)
    f.clean = (k >= WARM - 1) & (bad[1:] - bad[np.maximum(k - WARM + 1, 0)] == 0)
    if tf == "5m":  # truncated-bar proxy: regular-hours volume under 10% of its TRAILING 7-bar median (causal)
        reg = np.flatnonzero((f.start % DAY >= OPEN_) & (f.end <= f.day * DAY + f.close_mod))
        v = pd.Series(f.v[reg])
        low = np.zeros(f.n, int)
        low[reg] = (v < 0.1 * v.rolling(7, min_periods=4).median()).astype(int)
        lc = np.r_[0, np.cumsum(low)]
        f.trunc50 = lc[1:] - lc[np.maximum(k - 49, 0)] > 0
    # likely bad prints: bars with a wick of 3%+ among the last 64 (the span the band window and its smoothing see)
    wick = np.maximum(f.h / np.maximum(f.o, f.c) - 1, 1 - f.l / np.minimum(f.o, f.c)) >= 0.03
    cs = np.r_[0, np.cumsum(wick)]
    f.wick64 = (cs[1:] - cs[np.maximum(np.arange(f.n) - 63, 0)]).astype(float)
    # session VWAP from 04:00 ET, typical price x volume
    tp = (f.h + f.l + f.c) / 3
    g = pd.Series(f.day)
    pv = pd.Series(tp * f.v).groupby(g.values).cumsum().to_numpy(float)
    vv = pd.Series(f.v).groupby(g.values).cumsum().to_numpy(float)
    f.vwap = np.where(vv > 0, pv / np.where(vv > 0, vv, 1), np.nan)
    # a file that starts part-way through its first day has no valid VWAP that day
    if f.n and f.start[0] % DAY >= SESS0 + 30:
        f.vwap[f.day == f.day[0]] = np.nan
    return f


def build_frames(raw):
    a1, a5, ah = (intraday_arrays(raw[k], s) for k, s in (("minute", 1), ("5minute", 5), ("hour", 60)))
    h60 = build_60m(a5, ah)
    return {"1m": make_frame(a1, "1m"), "5m": make_frame(a5, "5m"), "30m": make_frame(resample(a5, 30), "30m"),
            "60m": make_frame(h60, "60m"), "240m": make_frame(resample(h60, 240), "240m")}


# ---------------------------------------------------------------- daily context
def daily_frame(df):
    """Daily bars indexed by trading-day ordinal, with 20-day simple ATR %."""
    if df is None or not len(df):
        return pd.DataFrame(columns=["open", "high", "low", "close", "atr20_pct"], dtype=float)
    ts = pd.DatetimeIndex(df["ts_utc"])
    utc_day = np.asarray((ts.tz_localize(None).normalize() - pd.Timestamp(0)).days, dtype=np.int64) + ORD0
    midnight = np.asarray(ts.hour * 60 + ts.minute) == 0  # broker stamps daily bars 00:00 UTC of the trading date
    d = df[["open", "high", "low", "close"]].astype(float).set_index(np.where(midnight, utc_day, et_abs(ts) // DAY))
    if d.index.duplicated().any() or not d.index.is_monotonic_increasing:
        raise ValueError("daily bars not strictly increasing")
    if len(d) > 1 and (d.iloc[-1] == d["close"].iloc[-2]).all():  # flat copy of the prior close
        d = d.iloc[:-1]
    pc = d["close"].shift()
    tr = pd.concat([d.high - d.low, (d.high - pc).abs(), (d.low - pc).abs()], axis=1).max(axis=1)
    tr[pc.isna()] = np.nan
    d["atr20_pct"] = sma(tr.to_numpy(), 20) / d["close"] * 100
    return d


def prior(d, day_ord):
    """Row positions of the last daily bar strictly before each day; -1 if none."""
    return np.searchsorted(d.index.to_numpy(np.int64), day_ord, side="left") - 1


def take(x, idx):
    """x[idx] with -1 -> NaN."""
    x = np.asarray(x, dtype=float)
    if not len(x):
        return np.full(len(idx), np.nan)
    return np.where(idx >= 0, x[np.maximum(idx, 0)], np.nan)


def theory_table(daily):
    """Daily theory proxy. Row date = the close it is known at; use only for later dates."""
    q, x, s, y = (daily[k]["close"] for k in CONTEXT)
    j = pd.concat([q, x, s, y], axis=1, join="inner")
    j.columns = CONTEXT
    m = j.rolling(20).mean()
    ratio = j.XLK / j.SPY
    rm = ratio.rolling(20).mean()
    t = pd.DataFrame(index=j.index)
    t["th_qqq_above_sma20"] = j.QQQ > m.QQQ
    t["th_qqq_sma20_rising"] = m.QQQ > m.QQQ.shift(5)
    t["th_xlk_spy_above_sma20"] = ratio > rm
    t["th_smh_above_sma20"] = j.SMH > m.SMH
    t = t.astype(float)
    t["tech_theory_score"] = t.sum(axis=1)
    t["market_theory"] = ((j.SPY > m.SPY) & (m.SPY > m.SPY.shift(5))).astype(float)
    t[m.shift(5).isna().any(axis=1)] = np.nan
    return t


def make_context(raws):
    """Shared context from the raw files of QQQ, XLK, SMH, SPY."""
    daily = {k: daily_frame(raws[k]["day"]) for k in CONTEXT}
    fr = {tf: make_frame(intraday_arrays(raws["QQQ"][iv], TFS[tf]), tf) for tf, iv in (("1m", "minute"), ("5m", "5minute"))}
    return SimpleNamespace(theory=theory_table(daily), qqq=fr, qqq_daily=daily["QQQ"],
                           asof={tf: int(f.end[-1]) if f.n else 0 for tf, f in fr.items()})


def asof(f, T):
    """Index of the last bar of f that ENDED at or before T; -1 if none."""
    return np.searchsorted(f.end, T, side="right") - 1


def same_day_vwap(frames, T):
    """(close, vwap) from the first listed frame holding a bar of T's day that ended by T."""
    px, vw = np.full(len(T), np.nan), np.full(len(T), np.nan)
    for f in frames:
        if not f.n:
            continue
        i = asof(f, T)
        ok = (i >= 0) & (f.day[np.maximum(i, 0)] == (T - 1) // DAY) & np.isnan(vw)
        px[ok], vw[ok] = f.c[i[ok]], f.vwap[i[ok]]
    return px, vw


# ---------------------------------------------------------------- features
def side(x, m):
    return np.where(np.isnan(x) | np.isnan(m), np.nan, np.sign(x - m))


def zone(x, up, mid, lo):
    z = np.select([x > up, x < lo, x >= mid], ["above_upper", "below_lower", "upper_half"], "lower_half").astype(object)
    z[np.isnan(x) | np.isnan(up)] = None
    return z


def state_columns(pre, f, i, live_px=None):
    """Closed state of frame f at bar index i (and the live version when live_px is given)."""
    g = lambda x: take(x, i)
    up, mid, lo, half = g(f.up), g(f.mid), g(f.lo), g(f.up) - g(f.mid)
    out = {f"{pre}_bar_end": np.where(i >= 0, take(f.end, i), np.nan)}

    def one(px, s9, s14, v):
        out.update({f"{pre}_side_{v}": side(s9, mid), f"{pre}_side14_{v}": side(s14, mid),
                    f"{pre}_sma9_dist_{v}": (s9 - mid) / half, f"{pre}_px_dist_{v}": (px - mid) / half,
                    f"{pre}_zone_px_{v}": zone(px, up, mid, lo), f"{pre}_zone_sma9_{v}": zone(s9, up, mid, lo),
                    f"{pre}_close_{v}": px, f"{pre}_sma9_{v}": s9})
    one(g(f.c), g(f.sma9), g(f.sma14), "closed")
    if live_px is not None:
        one(live_px, (g(f.sum8) + live_px) / 9, (g(f.sum13) + live_px) / 14, "live")
    col = f.colour[np.maximum(i, 0)].copy() if f.n else np.full(len(i), "", dtype=object)
    col[(i < 0) | (col == "")] = None
    out.update({f"{pre}_upper": up, f"{pre}_mid": mid, f"{pre}_lower": lo, f"{pre}_colour": col,
                f"{pre}_mid_slope5_bps": g(f.slope5) / (mid - g(f.slope5)) * 1e4,
                f"{pre}_mid_slope5_hb": g(f.slope5) / half, f"{pre}_bandwidth_pct": (up - lo) / g(f.c) * 100})
    return out


def bucket(T, cap):
    m = T % DAY
    b = np.select([m < 570, m < 600, m < 690, m < 840], ["pre", "open", "morning", "midday"], "afternoon").astype(object)
    b[T > cap] = "post"
    return b


def common_features(symbol, tf, f, idx, direction, frames, ctx, daily, live):
    """Everything known at T = end of bar idx. Nothing here may read a bar ending after T."""
    T, day = f.end[idx], f.day[idx]
    cap = day * DAY + f.close_mod[idx] - 5
    px = f.c[idx]
    out = {"symbol": np.full(len(idx), symbol, dtype=object),
           "group": np.full(len(idx), "tech" if symbol in TECH else "control" if symbol in CONTROL else "other", dtype=object),
           "tf": np.full(len(idx), tf, dtype=object), "direction": direction.astype(float), "event_t": T,
           "event_ts_utc": abs_to_utc(T), "date": [date.fromordinal(int(x)).isoformat() for x in day],
           "et_time": [f"{m // 60:02d}:{m % 60:02d}" for m in T % DAY], "session": bucket(T, cap),
           "early_close": f.close_mod[idx] < 960}
    prev = np.maximum(idx - 1, 0)
    out["overnight_gap_cross"] = f.day[prev] != day
    out["prev_bar_gap_min"] = (f.start[idx] - f.end[prev]).astype(float)
    out["wick3_last64"] = f.wick64[idx]
    use = {"1m": STATE_TFS, "5m": STATE_TFS[1:],
           "60m": ["5m", "60m", "240m"], "240m": ["5m", "240m"]}[tf]
    none = np.full(len(idx), -1)
    larger = HIGHER[tf] + (["30m"] if tf in SETUP_TFS else [])
    for k in STATE_TFS:
        g = frames[k]
        i = (idx if k == tf else asof(g, T)) if k in use else none
        out.update(state_columns(f"tf{k}", g, i, px if live and k in larger else
                                 (np.full(len(idx), np.nan) if live and k != "1m" else None)))
    for v in ["closed"] + (["live"] if live else []):
        s = [out[f"tf{k}_side_{v}"] for k in HIGHER[tf]]
        out[f"align_{v}"] = (np.sum([np.where(np.isnan(x), np.nan, x == direction) for x in s], axis=0)
                             if s else np.full(len(idx), np.nan))
    out["align_max"] = np.full(len(idx), float(len(HIGHER[tf])))
    # the symbol's own session VWAP and daily context
    zs = [out[f"tf{k}_zone_px_closed"] for k in HIGHER[tf]]
    outside, unknown = np.zeros(len(idx), bool), np.zeros(len(idx), bool)
    for k in ("5m", "60m", "240m"):
        o = np.full(len(idx), None, dtype=object)
        if k in HIGHER[tf]:
            z = zs[HIGHER[tf].index(k)]
            sg = np.where(z == "above_upper", 1, np.where(z == "below_lower", -1, 0))
            miss = pd.isna(z)
            o = np.where(sg == 0, "inside", np.where(sg == direction, "with", "against")).astype(object)
            o[miss] = None
            outside |= sg != 0
            unknown |= miss
        out[f"htf_outside_dir_{k}"] = o
    out["any_htf_outside"] = np.where(outside, 1.0, np.where(unknown | (len(zs) == 0), np.nan, 0.0))
    _, vw = same_day_vwap([frames["1m"], frames["5m"]] if tf == "1m" else [frames["5m"]], T)
    p = prior(daily, day)
    pc = take(daily["close"], p)
    out["px"] = px
    out["vwap"], out["px_vs_vwap_bps"] = vw, (px / vw - 1) * 1e4
    out["prior_close"], out["px_vs_prior_close_bps"] = pc, (px / pc - 1) * 1e4
    out["atr20_pct"] = take(daily["atr20_pct"], p)
    f60 = frames["60m"]
    i60 = asof(f60, T)
    s200 = take(f60.sma200, i60)
    rel = np.sign(px - s200)
    updown = lambda x, a, b: np.where(np.isnan(x), None, np.where(x > 0, a, b)).astype(object)
    out["sma200_1h_closed"] = s200
    out["px_vs_sma200_1h"] = updown(rel, "above", "below")
    out["sma200_1h_dist_pct"] = (px / s200 - 1) * 100
    out["sma200_1h_dist_atr"] = out["sma200_1h_dist_pct"] / out["atr20_pct"]
    sl = take(f60.sma200_slope5, i60)
    out["sma200_1h_slope"] = updown(sl, "up", "down")
    out["sma200_1h_slope5_bps"] = sl / (s200 - sl) * 1e4
    out["sma9_60m_vs_sma200_1h"] = updown(take(f60.sma9, i60) - s200, "above", "below")
    out["right_side_sma200"] = np.where(np.isnan(rel), np.nan, rel == direction)
    out["clean_60m"] = take(f60.clean, i60) == 1
    out["clean_240m"] = take(frames["240m"].clean, asof(frames["240m"], T)) == 1
    out["trunc5m_recent"] = take(frames["5m"].trunc50, asof(frames["5m"], T)) == 1 if frames["5m"].n else np.zeros(len(idx), bool)
    out["daily_asof_day"] = take(daily.index, p)
    # theory: last daily close strictly before the event date
    th = ctx.theory
    p = prior(th, day)
    for k in th.columns:
        out[k] = take(th[k], p)
    sc = out["tech_theory_score"]
    lab = np.select([sc >= 3, sc == 2], ["bullish", "neutral"], "bearish").astype(object)
    lab[np.isnan(sc)] = None
    out["tech_theory"] = lab
    out["theory_asof_day"] = take(th.index, p)
    # intraday tape from QQQ
    q, qv = same_day_vwap([ctx.qqq["1m"], ctx.qqq["5m"]], T)
    qc = take(ctx.qqq_daily["close"], prior(ctx.qqq_daily, day))
    tape = np.select([(q > qc) & (q > qv), (q < qc) & (q < qv)], ["up", "down"], "mixed").astype(object)
    tape[np.isnan(q) | np.isnan(qv) | np.isnan(qc)] = None
    out["tape"] = tape
    out["qqq_vs_vwap_bps"], out["qqq_vs_prior_close_bps"] = (q / qv - 1) * 1e4, (q / qc - 1) * 1e4
    return out


# ---------------------------------------------------------------- outcomes (unsigned, for every bar)
def forward_intraday(f, horizons, asof_end):
    """For every bar as a would-be signal: entry at the next bar's open, returns in bps, windows end by close-5."""
    n = f.n
    ent = np.minimum(np.arange(n) + 1, max(n - 1, 0))
    has = (np.arange(n) + 1 < n) & (f.day[ent] == f.day) & (f.start[ent] < f.day * DAY + f.close_mod)
    E, cap = f.start[ent], f.day * DAY + f.close_mod - 5
    eo = np.where(has, f.o[ent], np.nan)
    out = {"entry_idx": np.where(has, ent, -1), "entry_t": np.where(has, E, np.nan), "entry_price": eo}

    def upto(lim):
        x = np.searchsorted(f.end, lim, side="right") - 1
        ok = has & (x >= ent) & (lim <= asof_end)
        return np.where(ok, x, -1), ok
    for name, h in [(f"{h}m", h) for h in horizons] + [("to1555", DAY)]:
        x, ok = upto(np.minimum(E + h, cap))
        out[f"ret_{name}"] = np.where(ok, (f.c[x] / eo - 1) * 1e4, np.nan)
        out[f"elapsed_{name}"] = np.where(ok, f.end[x] - E, np.nan)
        out[f"xidx_{name}"] = np.where(ok, x, -1)
        if name != "to1555":
            out[f"truncated_{name}"] = has & (E + h > cap)
    # pre-market entries: to the open of the 09:30 bar (first bar starting 09:30-09:34)
    t930 = f.day * DAY + OPEN_
    k = np.minimum(np.searchsorted(f.start, t930), max(n - 1, 0))
    ok = has & (E < t930) & (f.start[k] >= t930) & (f.start[k] < t930 + 5)
    out["ret_to0930"] = np.where(ok, (f.o[k] / eo - 1) * 1e4, np.nan)
    out["elapsed_to0930"] = np.where(ok, f.start[k] - E, np.nan)
    return out


def forward_bars(f, f5, horizons, asof_end):
    """60m/240m: entry at the next bar's open (may be the next day), exit at the close n bars after the signal."""
    n = f.n
    i = np.arange(n)
    has = (i + 1 < n)
    ent = np.minimum(i + 1, max(n - 1, 0))
    E, eo = f.start[ent], np.where(has, f.o[ent], np.nan)
    out = {"entry_idx": np.where(has, ent, -1), "entry_t": np.where(has, E, np.nan), "entry_price": eo}
    for b in horizons:
        x = np.minimum(i + b, max(n - 1, 0))
        ok = (i + b < n) & (f.end[x] <= asof_end)
        out[f"ret_b{b}"] = np.where(ok, (f.c[x] / eo - 1) * 1e4, np.nan)
        out[f"elapsed_b{b}"] = np.where(ok, f.end[x] - E, np.nan)
        out[f"xidx_b{b}"] = np.where(ok, x, -1)
    # next regular close: last 5m bar of regular hours on the first day whose close is after entry
    reg = (f5.start % DAY >= OPEN_) & (f5.end <= f5.day * DAY + f5.close_mod)
    last = np.flatnonzero(reg)
    last = last[np.r_[f5.day[last][1:] != f5.day[last][:-1], True]] if len(last) else last
    rc_t, rc_p = f5.day[last] * DAY + f5.close_mod[last], f5.c[last]
    ok5 = rc_t <= asof_end
    rc_t, rc_p = rc_t[ok5], rc_p[ok5]
    k = np.searchsorted(rc_t, E, side="right")
    ok = has & (k < len(rc_t))
    out["ret_next_regclose"] = np.where(ok, (np.r_[rc_p, np.nan][np.minimum(k, len(rc_t))] / eo - 1) * 1e4, np.nan)
    out["elapsed_next_regclose"] = np.where(ok, np.r_[rc_t, 0][np.minimum(k, len(rc_t))] - E, np.nan)
    return out


def eligible(f, asof_end):
    """Bars that may be signals: closed by the data cut-off; intraday 04:00 to regular close - 5; HTF from 5m data."""
    if f.tf in ("1m", "5m"):
        return (f.end <= f.day * DAY + f.close_mod - 5) & (f.end <= asof_end)
    return f.src5 & (f.end <= asof_end)


def baselines(symbol, f, fwd, elig):
    """Mean unsigned forward return of all eligible bars by session bucket, and per-date sums for re-splitting."""
    rets = [k for k in fwd if k.startswith("ret_")]
    d = pd.DataFrame({k: fwd[k][elig] for k in rets})
    d["session"] = bucket(f.end[elig], (f.day * DAY + f.close_mod - 5)[elig])
    d["date"] = f.day[elig]
    means = d.groupby("session")[rets].mean()
    g = d.groupby(["session", "date"])[rets]
    s, c = g.sum(min_count=1).stack().rename("sum_bps"), g.count().stack().rename("n")
    long = pd.concat([s, c], axis=1).reset_index().rename(columns={"level_2": "horizon"})
    long = long[long["n"] > 0]
    long["horizon"] = long["horizon"].str[4:]
    long["date"] = [date.fromordinal(int(x)).isoformat() for x in long["date"]]
    long.insert(0, "tf", f.tf)
    long.insert(0, "symbol", symbol)
    return means, long


def attach_outcomes(out, f, fwd, means, idx, direction, atr):
    for k, v in fwd.items():
        x = v[idx]
        if k.startswith("ret_"):
            x = x * direction
            out[k] = x
            out["retatr_" + k[4:]] = x / 100 / atr
            out["baseline_" + k[4:]] = means[k].reindex(out["session"]).to_numpy()
        elif k == "entry_t":
            out["entry_ts_utc"] = abs_to_utc(x)
            out["entry_delay_min"] = x - f.end[idx]
            out["entry_gap_bps"] = (fwd["entry_price"][idx] / f.c[idx] - 1) * 1e4
        elif k != "entry_idx" and not k.startswith("xidx_"):
            out[k] = x


def excursions_bars(f, fwd, idx, direction, atr, b=4):
    """60m/240m: best and worst move from entry to the close b bars after the event bar."""
    x = fwd[f"xidx_b{b}"][idx]
    mfe, mae = np.full(len(idx), np.nan), np.full(len(idx), np.nan)
    for j in np.flatnonzero(x >= 0):
        k = slice(idx[j] + 1, x[j] + 1)
        e = f.o[idx[j] + 1]
        up, dn = (f.h[k].max() / e - 1) * 1e4, (f.l[k].min() / e - 1) * 1e4
        mfe[j], mae[j] = (up, dn) if direction[j] > 0 else (-dn, -up)
    return {f"mfe_b{b}": mfe, f"mae_b{b}": mae, f"mfeatr_b{b}": mfe / 100 / atr, f"maeatr_b{b}": mae / 100 / atr}


def excursions(f, fwd, idx, direction, atr, asof_end, minutes=60):
    mfe, mae = np.full(len(idx), np.nan), np.full(len(idx), np.nan)
    for j, i in enumerate(idx):
        e = fwd["entry_idx"][i]
        if e < 0:
            continue
        lim = min(f.start[e] + minutes, f.day[i] * DAY + f.close_mod[i] - 5)
        x = np.searchsorted(f.end, lim, side="right")
        if x <= e or lim > asof_end:
            continue
        up, dn = (f.h[e:x].max() / f.o[e] - 1) * 1e4, (f.l[e:x].min() / f.o[e] - 1) * 1e4
        mfe[j], mae[j] = (up, dn) if direction[j] > 0 else (-dn, -up)
    h = f"{minutes}m"
    return {f"mfe_{h}": mfe, f"mae_{h}": mae, f"mfeatr_{h}": mfe / 100 / atr, f"maeatr_{h}": mae / 100 / atr}


# ---------------------------------------------------------------- events
def find_crosses(ma, mid):
    pm, pd_ = np.r_[np.nan, ma[:-1]], np.r_[np.nan, mid[:-1]]
    d = np.zeros(len(ma), int)
    d[(ma > mid) & (pm <= pd_)] = 1
    d[(ma < mid) & (pm >= pd_)] = -1
    return d


def outside_recent(f, x, idx, n):
    """Side(s) of the band x was outside of within the last n bars, event bar included; None if bands missing."""
    def cnt(m):
        c = np.r_[0, np.cumsum(m)]
        return (c[idx + 1] - c[np.maximum(idx + 1 - n, 0)]) > 0
    up, lo, miss = cnt(x > f.up), cnt(x < f.lo), cnt(np.isnan(f.up)) | (idx + 1 < n)
    out = np.select([up & lo, up, lo], ["both", "upper", "lower"], "none").astype(object)
    out[(out == "none") & miss] = None
    return out


def cross_counts(symbol, f, asof_end):
    """Crosses per day INCLUDING days with none (days whose bands were warm from the first bar)."""
    d = find_crosses(f.sma9, f.mid) != 0
    g = pd.DataFrame({"day": f.day, "warm": ~np.isnan(f.mid), "all": d, "pre": d & (f.end % DAY < OPEN_),
                      "regular": d & (f.end % DAY >= OPEN_) & (f.end <= f.day * DAY + f.close_mod - 5), "bars": 1})
    g = g[f.end <= asof_end].groupby("day").agg(warm=("warm", "first"), bars=("bars", "sum"), n_pre=("pre", "sum"),
                                                n_regular=("regular", "sum"), n_all_0400_2000=("all", "sum")).reset_index()
    g = g[g.warm].drop(columns="warm")
    g.insert(0, "date", [date.fromordinal(int(x)).isoformat() for x in g.pop("day")])
    g.insert(0, "tf", f.tf)
    g.insert(0, "symbol", symbol)
    return g


def cross_events(symbol, tf, frames, ctx, daily, asof_end, ma="sma9"):
    f = frames[tf]
    fwd = forward_intraday(f, E1_H, asof_end)
    elig = eligible(f, asof_end)
    means, long = baselines(symbol, f, fwd, elig)
    d = find_crosses(getattr(f, ma), f.mid)
    allx = np.flatnonzero(d)
    keep = elig[allx]
    idx = allx[keep]
    direction = d[idx]
    out = common_features(symbol, tf, f, idx, direction, frames, ctx, daily, live=True)
    pos = np.flatnonzero(keep)
    out["bars_since_prev_cross"] = np.where(pos > 0, idx - allx[np.maximum(pos - 1, 0)], np.nan)
    tx = f.end[allx]
    out["crosses_last_60m"] = (pos - np.searchsorted(tx, f.end[idx] - 60, side="right")).astype(float)
    pv = allx[np.maximum(pos - 1, 0)]
    out["min_since_prev_cross"] = np.where(pos > 0, f.end[idx] - f.end[pv], np.nan)
    # ordinal within the day: every cross with T on this date so far (from 04:00), this one included
    out["cross_n_today"] = (pos - np.searchsorted(tx, f.day[idx] * DAY) + 1).astype(float)
    n_day = pd.Series(1, index=f.day[idx]).groupby(level=0).sum()
    out["desc_crosses_today_total"] = n_day.reindex(f.day[idx]).to_numpy(float)
    for n in (20, 60):
        px_s, ma_s = outside_recent(f, f.c, idx, n), outside_recent(f, f.sma9, idx, n)
        out[f"px_outside_side_last_{n}"], out[f"sma9_outside_side_last_{n}"] = px_s, ma_s
        hit = np.isin(px_s.astype(str), ["upper", "lower", "both"]) | np.isin(ma_s.astype(str), ["upper", "lower", "both"])
        out[f"was_outside_last_{n}"] = np.where(hit, 1.0, np.where(pd.isna(px_s) | pd.isna(ma_s), np.nan, 0.0))
    attach_outcomes(out, f, fwd, means, idx, direction, out["atr20_pct"])
    out.update(excursions(f, fwd, idx, direction, out["atr20_pct"], asof_end))
    # ride the cross: out at the open after the next opposite cross, or at close-5, whichever is first
    rr, rm, why = np.full(len(idx), np.nan), np.full(len(idx), np.nan), np.full(len(idx), None, dtype=object)
    opp = {s: allx[d[allx] == s] for s in (1, -1)}
    for j, i in enumerate(idx):
        e = fwd["entry_idx"][i]
        cap = f.day[i] * DAY + f.close_mod[i] - 5
        if e < 0 or f.start[e] >= cap:
            continue
        o = opp[-direction[j]]
        k = np.searchsorted(o, i, side="right")
        x = o[k] + 1 if k < len(o) else f.n
        if x < f.n and f.start[x] < cap:
            p, t, w = f.o[x], f.start[x], "opposite_cross"
        else:
            x = np.searchsorted(f.end, cap, side="right") - 1
            if cap > asof_end or x < e:
                continue
            p, t, w = f.c[x], f.end[x], "close"
        rr[j], rm[j], why[j] = (p / f.o[e] - 1) * 1e4 * direction[j], t - f.start[e], w
    # previous cross's ride as known at T: closed at 15:55 if that was an earlier day, else marked at this bar's close
    # (its true exit is the NEXT open, i.e. this event's entry price, which is not known at T)
    prv = np.full(len(idx), np.nan)
    for j, i in enumerate(idx):
        if pos[j] == 0 or not elig[pv[j]]:
            continue
        q = pv[j]
        e, cap = fwd["entry_idx"][q], f.day[q] * DAY + f.close_mod[q] - 5
        if e < 0 or f.start[e] >= cap:
            continue
        x = i if f.end[i] <= cap else np.searchsorted(f.end, cap, side="right") - 1
        if x >= e:
            prv[j] = (f.c[x] / f.o[e] - 1) * 1e4 * d[q]
    out["prev_ride_ret_bps"] = prv
    out.update({"ret_ride": rr, "retatr_ride": rr / 100 / out["atr20_pct"], "ride_minutes": rm, "ride_exit": why})
    return pd.DataFrame(out), long


def next_true(mask):
    """For each i, first j > i with mask[j]; len(mask) if none."""
    n = len(mask)
    j = np.where(mask, np.arange(n), n)
    nxt = np.minimum.accumulate(j[::-1])[::-1]
    return np.r_[nxt[1:], n]


def outside_events(symbol, tf, frames, ctx, daily, asof_end):
    f = frames[tf]
    if not f.n:
        return pd.DataFrame(), pd.DataFrame()
    intraday = tf in E2_H
    fwd = forward_intraday(f, E2_H[tf], asof_end) if intraday else forward_bars(f, frames["5m"], E2_B[tf], asof_end)
    elig = eligible(f, asof_end)
    means, long = baselines(symbol, f, fwd, elig)
    done = int(np.searchsorted(f.end, asof_end, side="right"))  # bars closed by the cut-off
    parts = []
    for target, x in (("price", f.c), ("sma9", f.sma9)):
        st = np.where(np.isnan(x) | np.isnan(f.up), np.nan, np.where(x > f.up, 1, np.where(x < f.lo, -1, 0)))
        ps = np.r_[np.nan, st[:-1]]
        idx = np.flatnonzero((np.abs(st) == 1) & ~np.isnan(ps) & (st != ps) & elig)
        if not len(idx):
            continue
        direction = st[idx].astype(int)
        out = common_features(symbol, tf, f, idx, direction, frames, ctx, daily, live=False)
        out["target"] = np.full(len(idx), target, dtype=object)
        out["direct_flip"] = ps[idx] != 0
        out["side"] = np.where(direction > 0, "upper", "lower").astype(object)
        nx = lambda m: next_true(m[:done])[idx]
        pick = lambda a, b: np.where(direction > 0, a, b)
        re = pick(nx(st != 1), nx(st != -1))
        mp = pick(nx(f.l <= f.mid), nx(f.h >= f.mid))
        ms = pick(nx(f.sma9 <= f.mid), nx(f.sma9 >= f.mid))
        out["episode_bars"] = (re - idx).astype(float)
        out["episode_censored"] = re >= done
        for name, j in (("reentry", re), ("mid_price", mp), ("mid_sma9", ms)):
            ok = j < done
            out[f"bars_to_{name}"] = np.where(ok, j - idx, np.nan)
            out[f"minutes_to_{name}"] = np.where(ok, f.end[np.minimum(j, f.n - 1)] - f.end[idx], np.nan)
        attach_outcomes(out, f, fwd, means, idx, direction, out["atr20_pct"])
        if intraday:
            out.update(excursions(f, fwd, idx, direction, out["atr20_pct"], asof_end))
        else:
            out.update(excursions_bars(f, fwd, idx, direction, out["atr20_pct"]))
        parts.append(pd.DataFrame(out))
    return (pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()), long


def reentry_events(symbol, tf, frames, ctx, daily, asof_end):
    """First bar back inside the band after an outside episode. direction = back toward the midline (-side)."""
    f = frames[tf]
    if not f.n:
        return pd.DataFrame()
    intraday = tf in E2_H
    fwd = forward_intraday(f, E2_H[tf], asof_end) if intraday else forward_bars(f, frames["5m"], E2_B[tf], asof_end)
    elig = eligible(f, asof_end)
    means, _ = baselines(symbol, f, fwd, elig)
    done = int(np.searchsorted(f.end, asof_end, side="right"))
    half = f.up - f.mid
    parts = []
    for target, x in (("price", f.c), ("sma9", f.sma9)):
        st = np.where(np.isnan(x) | np.isnan(f.up), np.nan, np.where(x > f.up, 1, np.where(x < f.lo, -1, 0)))
        ps = np.r_[np.nan, st[:-1]]
        idx = np.flatnonzero((np.abs(ps) == 1) & ~np.isnan(st) & (st != ps) & elig)
        if not len(idx):
            continue
        sd = ps[idx].astype(int)
        direction = -sd
        begin = np.maximum.accumulate(np.where((np.abs(st) == 1) & (st != ps), np.arange(f.n), 0))[idx - 1]
        out = common_features(symbol, tf, f, idx, direction, frames, ctx, daily, live=False)
        out["target"] = np.full(len(idx), target, dtype=object)
        out["side"] = np.where(sd > 0, "upper", "lower").astype(object)
        out["direct_flip"] = st[idx] == -sd
        out["right_side_sma200_trade"] = out["right_side_sma200"]  # price on the trade direction's side
        above = out["px_vs_sma200_1h"]  # price on the episode side, as in events_outside
        out["right_side_sma200"] = np.where(pd.isna(above), np.nan, (above == "above") == (sd > 0))
        out["ep_bars"] = (idx - begin).astype(float)
        out["ep_minutes"] = (f.end[idx] - f.end[begin]).astype(float)
        out["ep_left_censored"] = np.isnan(ps[begin])  # already outside when the bands became valid
        exc = np.where(st > 0, x - f.up, f.lo - x) / half
        out["ep_max_excursion_hb"] = np.array([exc[a:b].max() for a, b in zip(begin, idx)])
        attach_outcomes(out, f, fwd, means, idx, direction, out["atr20_pct"])
        nx = lambda m: next_true(m[:done])[idx]
        pick = lambda a, b: np.where(sd > 0, a, b)
        hits = {"mid_price": pick(nx(f.l <= f.mid), nx(f.h >= f.mid)),
                "mid_sma9": pick(nx(f.sma9 <= f.mid), nx(f.sma9 >= f.mid)), "reexit": pick(nx(st == 1), nx(st == -1))}
        for name, j in hits.items():
            ok = j < done
            out[f"bars_to_{name}"] = np.where(ok, j - idx, np.nan)
            out[f"minutes_to_{name}"] = np.where(ok, f.end[np.minimum(j, f.n - 1)] - f.end[idx], np.nan)
        for h in [k[5:] for k in fwd if k.startswith("xidx_")]:
            xi = fwd["xidx_" + h][idx]
            for col, name in (("reached_mid", "mid_price"), ("reached_mid_sma9", "mid_sma9"), ("reexit", "reexit")):
                out[f"{col}_within_{h}"] = np.where(xi < 0, np.nan, hits[name] <= xi)
        out.update(excursions(f, fwd, idx, direction, out["atr20_pct"], asof_end) if intraday
                   else excursions_bars(f, fwd, idx, direction, out["atr20_pct"]))
        parts.append(pd.DataFrame(out))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


# ---------------------------------------------------------------- the re-entry strategy
def leg_state(f):
    """Per bar: bars since SMA 9 last changed side of the midline, and the live scan's is_weak() for that leg:
    no close and no SMA 9 beyond the band, and SMA 9 never halfway from the 2 SD band to the 3 SD band."""
    up2, _, lo2, _ = bands(f.h, f.l, f.c, sd=SD * 2 / 3)
    sg = np.sign(f.sma9 - f.mid)
    out = np.where(sg > 0, (f.c > f.up) | (f.sma9 > f.up), (f.c < f.lo) | (f.sma9 < f.lo)).tolist()
    reach = np.where(sg > 0, (f.sma9 - up2) / np.abs(f.up - up2), (lo2 - f.sma9) / np.abs(lo2 - f.lo)).tolist()
    age, weak = np.full(f.n, np.nan), np.full(f.n, np.nan)
    prev, start, o, r = 0, 0, False, -np.inf
    for i, x in enumerate(sg.tolist()):
        if x != x or x == 0:
            prev = 0
            continue
        if x != prev:
            prev, start, o, r = x, i, False, -np.inf
        o, r = o or out[i], max(r, reach[i])
        age[i], weak[i] = i - start, float(not o and r < 0.5)
    return age, weak


def agree_label(sa, sb, direction):
    s = np.where((sa == direction) & (sb == direction), "both_with",
                 np.where((sa == -direction) & (sb == -direction), "both_against", "mixed")).astype(object)
    s[np.isnan(sa) | np.isnan(sb)] = None
    return s


EXIT_RULES = ["mid", "mid_epi", "band", "r2", "sma_mid_cross", "trail"]


def simulate_exits(f, i, e, x, d, stop):
    """All exit rules for one trade: signal bar i, entry at the open of bar e, last usable bar x (ends by 15:55).
    Shorts are mirrored by negating prices, so everything reads as a long. {rule: (price, time, reason, gap)}.
    Targets and band levels use the previous bar's value; if stop and target are touched in one bar the stop counts."""
    b, pb = slice(e, x + 1), slice(e - 1, x)
    if d > 0:
        O, H, L, C, near, far, mid, ma, S = f.o[b], f.h[b], f.l[b], f.c[b], f.lo, f.up, f.mid, f.sma9, stop
    else:
        O, H, L, C, near, far, mid, ma, S = -f.o[b], -f.l[b], -f.h[b], -f.c[b], -f.up, -f.lo, -f.mid, -f.sma9, -stop
    n, t0, t1, E = len(O), f.start[b], f.end[b], O[0]
    first = lambda m: int(m.argmax()) if m.any() else n
    close = (C[-1], t1[-1], "close", False)
    at_open = lambda k, why: (O[k], t0[k], why, False) if k < n else (C[-1], t1[-1], why, False)

    def stopped(k, level, why="stop"):
        return (O[k], t0[k], why, True) if O[k] < level else (level, t1[k], why, False)

    def hit(k, tgt):  # limit order: a gap beyond the target fills at the open
        return (O[k], t0[k], "target", False) if O[k] >= tgt[k] else (tgt[k], t1[k], "target", False)
    out = {}
    midp, farp = mid[pb], far[pb]
    # a. target midline; stop = a CLOSE back outside the band, out at the next open. The close comes after the bar's high,
    #    so a target touched in that same bar was filled first.
    kt, kc = first(H >= midp), first(C < near[b])
    if E >= midp[0]:
        out["mid"] = (E, t0[0], "no_room", False)
    else:
        out["mid"] = hit(kt, midp) if kt < n and kt <= kc else at_open(kc + 1, "stop") if kc < n else close
    if not S < E:  # the stop is on the wrong side of the entry: rules b-f cannot be traded
        return out, None
    ks, R = first(L <= S), E - S

    def bracket(tgt):
        if E >= tgt[0]:
            return (E, t0[0], "no_room", False)
        k = first(H >= tgt)
        return stopped(ks, S) if ks < n and ks <= k else hit(k, tgt) if k < n else close
    out["mid_epi"], out["band"], out["r2"] = bracket(midp), bracket(farp), bracket(np.full(n, E + 2 * R))
    reached = []
    for m in (1, 2, 3):
        k = first(H >= E + m * R)
        reached.append(float(k < n and not ks <= k))
    # e. SMA 9 back below the midline after having been above it since the signal bar
    ab, be = ma[e - 1:x + 1] > mid[e - 1:x + 1], ma[e - 1:x + 1] < mid[e - 1:x + 1]
    a = first(ab)
    seg = be[a:] if a < n else be[:0]
    kb = a + int(seg.argmax()) - 1 if seg.any() else n
    out["sma_mid_cross"] = stopped(ks, S) if ks < n and ks <= kb else at_open(kb + 1, "sma_cross") if kb < n else close
    # f. stop to entry from the bar AFTER the midline is touched; target the opposite band
    if E >= farp[0]:
        out["trail"] = (E, t0[0], "no_room", False)
    else:
        km, k = first(H >= midp), first(H >= farp)
        if ks <= km:
            kz, lev, why = ks, S, "stop"
        else:
            kz, lev, why = km + 1 + first(L[km + 1:] <= E) if (L[km + 1:] <= E).any() else n, E, "breakeven"
        out["trail"] = stopped(kz, lev, why) if kz < n and kz <= k else hit(k, farp) if k < n else close
    return out, reached


def liquidity(f):
    """{day: (median dollar volume per regular-hours minute over the prior 5 sessions, sessions used)}; no-trade minutes = 0."""
    reg = (f.start % DAY >= OPEN_) & (f.end <= f.day * DAY + f.close_mod)
    dv = (f.c * f.v)[reg]
    days, code = np.unique(f.day[reg], return_inverse=True)
    grid = [np.concatenate([dv[code == k], np.zeros(max(int(close_mod([q])[0]) - OPEN_ - (code == k).sum(), 0))]) for k, q in enumerate(days)]
    out = {}
    for q in np.unique(f.day):
        k = np.searchsorted(days, q)
        use = grid[max(k - 5, 0):k]
        out[q] = (float(np.median(np.concatenate(use))) if use else np.nan, len(use))
    return out


def setup_events(symbol, tf, frames, ctx, daily, asof_end):
    """Every SMA 9 re-entry on the trigger timeframe with agreement state, context, fixed-horizon and exit-rule outcomes."""
    f, (ka, kb) = frames[tf], SETUP_TFS[tf]
    fwd = forward_intraday(f, SETUP_H, asof_end)
    del fwd["ret_to0930"], fwd["elapsed_to0930"]
    elig = eligible(f, asof_end)
    means, _ = baselines(symbol, f, fwd, elig)
    x = f.sma9
    st = np.where(np.isnan(x) | np.isnan(f.up), np.nan, np.where(x > f.up, 1, np.where(x < f.lo, -1, 0)))
    ps = np.r_[np.nan, st[:-1]]
    allx = np.flatnonzero((np.abs(ps) == 1) & ~np.isnan(st) & (st != ps))
    idx = allx[elig[allx]]
    if not len(idx):
        return pd.DataFrame()
    direction = -ps[idx].astype(int)
    begin = np.maximum.accumulate(np.where((np.abs(st) == 1) & (st != ps), np.arange(f.n), 0))[idx - 1]
    out = common_features(symbol, tf, f, idx, direction, frames, ctx, daily, live=True)
    out["trigger"] = out["tf"]
    out["side"] = np.where(direction < 0, "upper", "lower").astype(object)
    for v in ("closed", "live"):
        sa, sb = out[f"tf{ka}_side_{v}"], out[f"tf{kb}_side_{v}"]
        out["agree_state" + ("_live" if v == "live" else "")] = agree_label(sa, sb, direction)
    out["is_strategy"] = out["agree_state"] == "both_with"
    # the episode, all known at T
    out["ep_bars"] = (idx - begin).astype(float)
    out["ep_minutes"] = (f.end[idx] - f.end[begin]).astype(float)
    out["ep_overnight"] = f.day[begin] != f.day[idx]
    out["ep_left_censored"] = np.isnan(ps[begin])
    exc = np.where(st > 0, x - f.up, f.lo - x) / (f.up - f.mid)
    seg = [slice(a, b) for a, b in zip(begin, idx)]
    out["ep_max_depth_hb"] = np.array([exc[k].max() for k in seg])
    out["ep_low"], out["ep_high"] = np.array([f.l[k].min() for k in seg]), np.array([f.h[k].max() for k in seg])
    # closes in a row inside the band on the episode side, up to and including the trigger bar
    run = {}
    for sd, ins in ((1, f.c <= f.up), (-1, f.c >= f.lo)):
        run[sd] = np.arange(f.n) - np.maximum.accumulate(np.where(ins, -1, np.arange(f.n)))
    r = np.where(direction < 0, run[1][idx], run[-1][idx])
    out["px_inside_at_trigger"] = r > 0
    out["px_reentered_first"] = r > 1
    out["px_reentry_lead_bars"] = np.maximum(r - 1, 0).astype(float)
    out["room_bps"] = direction * (f.mid[idx] / f.c[idx] - 1) * 1e4
    out["room_atr"] = out["room_bps"] / 100 / out["atr20_pct"]
    atr14 = atr(f.h, f.l, f.c, 14)
    out["atr14_bps"] = atr14[idx] / f.c[idx] * 1e4
    # the two larger timeframes: a = smaller, b = bigger; "agrees" and signs are relative to the trade direction
    for q, k in (("a", ka), ("b", kb)):
        g = frames[k]
        j = asof(g, f.end[idx])
        age, weak = leg_state(g)
        out[f"{q}_tf"] = np.full(len(idx), k, dtype=object)
        out[f"{q}_sma9_dist"] = out[f"tf{k}_sma9_dist_closed"] * direction
        pdist = out[f"tf{k}_px_dist_closed"]
        out[f"{q}_price_agrees"] = np.where(np.isnan(pdist), np.nan, pdist * direction > 0)
        out[f"{q}_zone_px"], col = out[f"tf{k}_zone_px_closed"], out[f"tf{k}_colour"]
        out[f"{q}_colour"] = col
        out[f"{q}_colour_agrees"] = np.where(pd.isna(col), np.nan, (col == "green") == (direction > 0))
        out[f"{q}_weak"], out[f"{q}_age_bars"] = take(weak, j), take(age, j)
    liq = liquidity(frames["1m"]) if tf == "1m" else {}
    lq = np.array([liq.get(q, (np.nan, 0)) for q in f.day[idx]], float)
    out["liq_dollar_vol_1m"], out["liq_sessions"] = lq[:, 0], lq[:, 1]
    # order of signals
    strat, first_today, seen = out["is_strategy"], np.full(len(idx), np.nan), set()
    for j in np.flatnonzero(strat):
        key = (f.day[idx[j]], direction[j])
        first_today[j] = float(key not in seen)
        seen.add(key)
    out["first_today"] = first_today
    since = np.full(len(idx), np.nan)
    for sd in (1, -1):
        same = allx[ps[allx] == -sd]
        m = direction == sd
        k = np.searchsorted(same, idx[m]) - 1
        since[m] = np.where(k >= 0, f.end[idx[m]] - f.end[same[np.maximum(k, 0)]], np.nan)
    out["min_since_prev_same_dir"] = since
    # fixed horizons, excursions, late entries
    at = out["atr20_pct"]
    attach_outcomes(out, f, fwd, means, idx, direction, at)
    for m in (30, 60):
        out.update(excursions(f, fwd, idx, direction, at, asof_end, minutes=m))
    out["entry_room_bps"] = direction * (f.mid[idx] / out["entry_price"] - 1) * 1e4
    out["entry_room_atr"] = out["entry_room_bps"] / 100 / at
    for late in (3, 6, 12):  # entry at the open of bar i + late = the normal entry of a signal on bar i + late - 1
        q = np.minimum(idx + late - 1, f.n - 1)
        ok = (idx + late < f.n) & (f.day[q] == f.day[idx])
        for h in (30, 60):
            out[f"ret_late{late}_{h}m"] = np.where(ok, fwd[f"ret_{h}m"][q], np.nan) * direction
    # exit rules
    n = len(idx)
    stop = np.where(direction > 0, out["ep_low"] - 0.1 * atr14[idx], out["ep_high"] + 0.1 * atr14[idx])
    eo = out["entry_price"]
    risk = direction * (eo - stop) / eo * 1e4
    out["entry_stop_price"], out["entry_risk_bps"], out["entry_risk_atr"] = stop, risk, risk / 100 / at
    out["entry_stop_invalid"], out["entry_r_too_small"] = risk <= 0, risk < 2
    res = {r_: (np.full(n, np.nan), np.full(n, np.nan), np.full(n, None, dtype=object), np.zeros(n, bool)) for r_ in EXIT_RULES}
    reach = np.full((n, 3), np.nan)
    for j, i in enumerate(idx):
        e, cap = fwd["entry_idx"][i], f.day[i] * DAY + f.close_mod[i] - 5
        if e < 0 or f.start[e] >= cap or cap > asof_end:
            continue
        last = np.searchsorted(f.end, cap, side="right") - 1
        if last < e:
            continue
        o, rr = simulate_exits(f, i, e, last, direction[j], stop[j])
        for name, (p, t, why, gap) in o.items():
            a = res[name]
            a[0][j], a[1][j], a[2][j], a[3][j] = (abs(p) / f.o[e] - 1) * 1e4 * direction[j], t, why, gap
        if rr is not None and risk[j] >= 2:
            reach[j] = rr
    small = ~(risk >= 2)
    for name, (ret, t, why, gap) in res.items():
        if name == "r2":  # defined in R, so void when R is tiny
            ret, t, why, gap = np.where(small, np.nan, ret), np.where(small, np.nan, t), np.where(small, None, why), gap & ~small
        out[f"ret_{name}"], out[f"retatr_{name}"] = ret, ret / 100 / at
        out[f"R_{name}"] = np.where(small, np.nan, ret / np.where(small, 1, risk))
        out[f"exit_reason_{name}"], out[f"exit_ts_utc_{name}"] = why, abs_to_utc(t)
        out[f"exit_minutes_{name}"] = t - fwd["entry_t"][idx]
        out[f"gap_exit_{name}"] = gap
    for m in (1, 2, 3):
        out[f"r_reached_{m}"] = reach[:, m - 1]
    return pd.DataFrame(out)


def agree_baseline(symbol, tf, frames, asof_end):
    """Forward returns, signed by the agreed direction, over ALL eligible bars where both larger timeframes agree (closed)."""
    f = frames[tf]
    fwd = forward_intraday(f, SETUP_H, asof_end)
    sa, sb = (side(take(g.sma9, j), take(g.mid, j)) for g, j in ((frames[k], asof(frames[k], f.end)) for k in SETUP_TFS[tf]))
    keep = eligible(f, asof_end) & (sa == sb) & (np.abs(sa) == 1)
    names = [f"{h}m" for h in SETUP_H] + ["to1555"]
    d = pd.DataFrame({h: fwd["ret_" + h][keep] * sa[keep] for h in names})
    d["session"] = bucket(f.end[keep], (f.day * DAY + f.close_mod - 5)[keep])
    d["date"], d["agree_dir"] = f.day[keep], sa[keep].astype(int)
    g = d.melt(["session", "date", "agree_dir"], names, "horizon", "r").dropna(subset="r")
    g = g.groupby(["session", "date", "agree_dir", "horizon"])["r"].agg(sum_bps="sum", n="count").reset_index()
    g["date"] = [date.fromordinal(int(q)).isoformat() for q in g["date"]]
    g.insert(0, "tf", tf)
    g.insert(0, "symbol", symbol)
    return g


OUTCOME_PREFIXES = ("exit_", "gap_exit_", "R_", "r_reached_", "reached_", "reexit_", "desc_", "ret_", "retatr_", "baseline_", "elapsed_", "truncated_", "mfe", "mae", "ride_", "entry_",
                    "episode_", "bars_to_", "minutes_to_")


def is_outcome(col):
    return col.startswith(OUTCOME_PREFIXES)


def run_symbol(symbol, raw, ctx, asof_end=None):
    """All tables for one symbol. asof_end: {'1m':t,'5m':t} data cut-off; default = last QQQ bar of each interval."""
    cut = asof_end or ctx.asof
    cut = {"1m": cut["1m"], "5m": cut["5m"], "60m": cut["5m"], "240m": cut["5m"]}
    frames = build_frames(raw)
    daily = daily_frame(raw["day"])
    res = {"cross": [], "cross14": [], "outside": [], "reentry": [], "baseline": [], "counts": [], "setup": [], "agree": []}
    for tf in TFS:
        if not frames[tf].n:
            continue
        if tf in ("1m", "5m"):
            e, long = cross_events(symbol, tf, frames, ctx, daily, cut[tf])
            res["cross"].append(e)
            res["baseline"].append(long)
            res["counts"].append(cross_counts(symbol, frames[tf], cut[tf]))
            res["setup"].append(setup_events(symbol, tf, frames, ctx, daily, cut[tf]))
            res["agree"].append(agree_baseline(symbol, tf, frames, cut[tf]))
            res["cross14"].append(cross_events(symbol, tf, frames, ctx, daily, cut[tf], ma="sma14")[0])
        e, long = outside_events(symbol, tf, frames, ctx, daily, cut[tf])
        res["outside"].append(e)
        res["reentry"].append(reentry_events(symbol, tf, frames, ctx, daily, cut[tf]))
        if tf not in ("1m", "5m"):
            res["baseline"].append(long)
    out = {k: (lambda p: pd.concat(p, ignore_index=True) if p else pd.DataFrame())([x for x in v if len(x)])
           for k, v in res.items()}
    out["frames"] = frames
    return out
