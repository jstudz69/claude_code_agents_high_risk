#!/usr/bin/env python3
# The Super Osc part ports "Standardized SuperTrend Oscillator" (TradingView, (c) EliCobra),
# CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/ . This file keeps that licence.
# The DTOsc part ports Robert C. Miner's DT Oscillator (stochastic RSI) as a public Pine script.
"""
Oscillator pullback filter: DTOsc stretched AGAINST the Super Osc trend, on 30-minute bars.

  long   Super Osc above zero (price above its Supertrend) and DTOsc oversold or close to it
  short  Super Osc below zero and DTOsc overbought or close to it

It flags two setups (the human's request, 2026-12-31):
  FIRST   the first dip since the Super Osc flipped to this side
  STEADY  an established trend whose last two dips both bounced to a new high for the trend
          (new low for shorts), with this dip still holding above their lows
Every other stretched name is only counted (--all lists it as OTHER).

Stages: "in zone" (K at or past 25/75), "close" (within 10 points of it), "turning" (K has crossed
back over D in the last 6 bars and is still short of 50). "stalled" (drifting between 35 and 50, or
an old turn) is hidden unless --all.

Input: Robinhood get_equity_historicals JSON dumps, interval 30minute, bounds extended, at least
6 weeks back. Unfinished, interpolated and overnight bars are dropped.
Usage: python3 tools/osc_filter.py FILE [FILE ...] [--session ext|rth] [--all] [--symbol X] [--json]

This is a watchlist filter, NOT an entry signal. See the backtest note in the technical-analyst
definition. Hits are unvetted candidates until the full team signs off.
"""
import argparse, json, os, sys
from datetime import datetime, timedelta, timezone
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prime_bands import atr, close_minute, et_time, in_session, rma, sma

DT = (15, 15, 13, 5)      # DTOsc: RSI, stochastic, K, D
SO = (10, 9.0)            # Super Osc: length, factor (the second 10/9 only draws the red/blue lines)
ZONE, CLOSE, DONE = 25, 35, 50   # oversold line; "close to" it; K past this ends the dip
STEADY_SESSIONS = 3       # minimum trend age for STEADY
TURN_BARS = 6             # how many bars a turn counts as new
WARMUP = 100


def ema(x, n):  # skips leading NaN, SMA seed, like ta.ema
    out = np.full(len(x), np.nan); ok = np.flatnonzero(~np.isnan(x))
    if len(ok) < n: return out
    s = ok[0]; out[s + n - 1] = x[s:s + n].mean(); a = 2 / (n + 1)
    for i in range(s + n, len(x)): out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def dtosc(c, p=DT):
    d = np.diff(c); up, dn = rma(np.maximum(d, 0), p[0]), rma(np.maximum(-d, 0), p[0])
    r = np.full(len(c), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = np.where(dn == 0, 100., 100 - 100 / (1 + up / dn))
    r[1:][np.isnan(up)] = np.nan
    s = np.full(len(c), np.nan)
    for i in range(p[1] - 1, len(c)):
        w = r[i - p[1] + 1:i + 1]
        if np.isnan(w).any(): continue
        lo, hi = w.min(), w.max()
        s[i] = 100 * (r[i] - lo) / (hi - lo) if hi > lo else (s[i - 1] if not np.isnan(s[i - 1]) else 50.)
    k = sma(s, p[2]); return k, sma(k, p[3])


def super_osc(o, h, l, c, p=SO):
    """Returns (line, trend): trend +1 when price is above its Supertrend, else -1."""
    n = len(c); a = atr(h, l, c, p[0]); m = (h + l) / 2
    U, L, S = (np.full(n, np.nan) for _ in range(3)); T = np.zeros(n, int)
    for i in range(n):
        if np.isnan(a[i]): continue
        u, d = m[i] + p[1] * a[i], m[i] - p[1] * a[i]; t = -1
        if i and not np.isnan(U[i - 1]):
            if not (u < U[i - 1] or c[i - 1] > U[i - 1]): u = U[i - 1]
            if not (d > L[i - 1] or c[i - 1] < L[i - 1]): d = L[i - 1]
            t = (1 if c[i] > u else -1) if T[i - 1] == -1 else (-1 if c[i] < d else 1)
        U[i], L[i], T[i] = u, d, t; S[i] = d if t == 1 else u
    return ((o + h + l + c) / 4 - S) / (ema(U - L, p[0]) / 100), T


def track(o, h, l, c, day, warmup=WARMUP):
    """Walk the bars once (no lookahead). One record per bar: None, or the live dip's description."""
    K, D = dtosc(c); line, T = super_osc(o, h, l, c); n = len(c); out = [None] * n
    flip = None; known = False; peak = -np.inf; dips = []; dip = None; armed = False
    for i in range(1, n):
        if T[i] == 0 or np.isnan(D[i]): continue
        s = T[i]; k, d, kp, dp = (v if s == 1 else 100 - v for v in (K[i], D[i], K[i - 1], D[i - 1]))
        lo, hi = (l[i], h[i]) if s == 1 else (-h[i], -l[i])
        if T[i] != T[i - 1] or flip is None:
            known = T[i - 1] == -s and i >= warmup // 2; flip = i; dips = []; dip = None; armed = False; peak = hi
        if not armed:                       # a dip already under way at the flip is not a new one
            armed = k > CLOSE
        if dip is None and armed and k <= CLOSE:
            dip = dict(start=i, low=lo, kmin=k, turn=None, peak=peak)
        if hi > peak:                       # new high for the trend: the dip just before it bounced
            peak = hi
            if dips: dips[-1]["bounced"] = True
        if dip is None: continue
        if lo < dip["low"]: dip["low"] = lo
        dip["kmin"] = min(dip["kmin"], k)
        if k > d and not kp > dp: dip["turn"] = i
        elif k <= d: dip["turn"] = None
        if k > DONE:
            dips.append(dict(low=dip["low"], bounced=peak > dip["peak"])); dip = None; continue
        if i < warmup: continue
        ago = None if dip["turn"] is None else i - dip["turn"]
        stage = ("turning" if ago < TURN_BARS else "stalled") if ago is not None else "in zone" if k <= ZONE else "close" if k <= CLOSE else "stalled"
        age = day[i] - day[flip]
        good = len(dips) >= 2 and all(x["bounced"] for x in dips[-2:]) and dip["low"] >= min(x["low"] for x in dips[-2:])
        setup = "FIRST" if known and not dips else "STEADY" if good and age >= STEADY_SESSIONS else "OTHER"
        streak = 0
        for x in dips[::-1]:
            if not x["bounced"]: break
            streak += 1
        out[i] = dict(side="long" if s == 1 else "short", setup=setup, stage=stage, k=K[i], d=D[i], line=line[i],
                      kmin=dip["kmin"] if s == 1 else 100 - dip["kmin"], turned_ago=ago, dip_start=dip["start"], prior_dips=len(dips),
                      bounces=streak, age_bars=i - flip, age_sessions=age, flip_known=known)
    return out, K, D, line, T


def load(paths, session, now):
    data = {}
    for p in paths:
        j = json.load(open(p)); j = j.get("data", j)
        for r in j["results"]:
            if r.get("interval") not in (None, "30minute"): sys.exit(f"{p}: needs 30minute bars, got {r['interval']}")
            for b in r["bars"]:
                t = b["begins_at"]
                if b.get("interpolated") or not in_session(t, session): continue
                if datetime.fromisoformat(t.replace("Z", "+00:00")) + timedelta(minutes=30) > now: continue
                data.setdefault(r["symbol"], {})[t] = b
    return {s: [v[t] for t in sorted(v)] for s, v in data.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+"); ap.add_argument("--session", choices=["ext", "rth"], default="ext")
    ap.add_argument("--all", action="store_true"); ap.add_argument("--symbol"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(); data = load(a.files, a.session, datetime.now(timezone.utc)); hits = []; other = short = 0
    if not data: sys.exit("no usable 30-minute bars")
    days = sorted({et_time(v[-1]["begins_at"])[0] for v in data.values()}); oldest = days[-2:][0]; stale = []
    for s, bars in sorted(data.items()):
        if a.symbol and s != a.symbol.upper(): continue
        if len(bars) < WARMUP + 50: short += 1; continue
        if et_time(bars[-1]["begins_at"])[0] < oldest: stale.append(s); continue   # no trade today or last session
        o, h, l, c = (np.array([float(b[k + "_price"]) for b in bars]) for k in ("open", "high", "low", "close"))
        ds = [et_time(b["begins_at"])[0] for b in bars]; idx = {d: i for i, d in enumerate(sorted(set(ds)))}
        recs, K, D, line, T = track(o, h, l, c, [idx[d] for d in ds]); r = recs[-1]
        d, m = et_time(bars[-1]["begins_at"]); r_time = f"{d} {(m + 30) // 60:02d}:{(m + 30) % 60:02d} ET"
        if a.symbol: print(f"{s} {r_time}: DTOsc {K[-1]:.1f} / {D[-1]:.1f}, Super Osc {line[-1]:.1f} ({'up' if T[-1] == 1 else 'down'}), {r or 'no dip'}"); continue
        if r is None: continue
        if (r["setup"] == "OTHER" or r["stage"] == "stalled") and not a.all: other += 1; continue
        hits.append(dict(symbol=s, bar_close=r_time, **r))
    if a.symbol: return
    order = {"FIRST": 0, "STEADY": 1, "OTHER": 2}; so = {"turning": 0, "in zone": 1, "close": 2, "stalled": 3}
    hits.sort(key=lambda x: (order[x["setup"]], x["side"], so[x["stage"]], -x["bounces"], x["symbol"]))
    if a.json: print(json.dumps(hits, default=float, indent=1)); return
    print("CANDIDATES - UNVETTED, NOT RECOMMENDATIONS")
    print("| Setup | Side | Stock | Stage | DTOsc K / D | Super Osc | Trend age | Bounces in a row | Bar closed |\n|---|---|---|---|---|---|---|---|---|")
    for x in hits:
        st = x["stage"] + (f" ({x['turned_ago']} bars ago)" if x["stage"] == "turning" else "")
        print(f"| {x['setup']} | {x['side']} | {x['symbol']} | {st} | {x['k']:.0f} / {x['d']:.0f} | {x['line']:+.0f} | {x['age_sessions']} sessions | {x['bounces']} of {x['prior_dips']} | {x['bar_close']} |")
    print(f"\n{len(data)} symbols read, {len(hits)} listed, {other} stretched but neither setup or gone quiet, {short} with too little history, stale: {', '.join(stale) or 'none'}")


if __name__ == "__main__":
    main()
