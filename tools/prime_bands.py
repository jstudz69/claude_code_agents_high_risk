#!/usr/bin/env python3
# Python port of "Prime Bands [ChartPrime]" (TradingView Pine Script v5).
# Original code subject to the Mozilla Public License 2.0, https://mozilla.org/MPL/2.0/
# (c) ChartPrime. This port keeps the same calculations; plotting is replaced by a text report.
"""
Prime Bands, multi-timeframe report for the technical-analyst / day-trader agents.

Input: one or more Robinhood `get_equity_historicals` JSON dumps (any interval),
       {data: {results: [{symbol, interval, bars: [...]}]}}, or CSV with columns
       begins_at,open,high,low,close.
Sessions (--session), matching what a TradingView chart shows:
  ext (default)  04:00-20:00 ET, TradingView "Extended trading hours" (the human's chart, 2026-12-28)
  pre            04:00 to the regular close
  rth            09:30 to the regular close (1h / 4h bars must be built from 30-minute data)
Early closes (13:00 ET) are handled. Overnight and interpolated bars are always dropped.
Broker 4-hour bars are aligned to UTC, so in winter they start at 03/07/11/15 ET and do not
match TradingView (04/08/12/16 ET). Pass hour bars with --resample 4hour instead.
Usage: python3 tools/prime_bands.py FILE [FILE ...] [--session ext|pre|rth] [--resample hour|4hour] [--length 50] [--sd 3] [--ma 14] [--ma-type sma|ema] [--lookback 10] [--json]

Per symbol and interval it reports the upper / mid / lower band, the midline slope
colour (green = mid above its value 2 bars ago, orange = below), where price sits
(above upper / upper half / lower half / below lower), the mean-reversion oscillator,
the last price-MA (default SMA 14) vs midline cross and the last ChartPrime reversal signals.
"""
import json, sys, csv, math, argparse
import numpy as np
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


SESSION_START = {"ext": 240, "pre": 240, "rth": 570}  # minutes after midnight ET
MINUTES = {"minute": 1, "5minute": 5, "10minute": 10, "30minute": 30, "hour": 60, "4hour": 240}


def close_minute(d):
    """Regular close in minutes ET: 13:00 on early-close days, else 16:00."""
    nov1 = date(d.year, 11, 1)
    thanksgiving = nov1 + timedelta(days=(3 - nov1.weekday()) % 7 + 21)
    early = (d == thanksgiving + timedelta(days=1)
             or (d.month == 12 and d.day == 24 and d.weekday() < 4)
             or (d.month == 7 and d.day == 3 and d.weekday() < 4))
    return 780 if early else 960


def et_time(ts):
    e = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET)
    return e.date(), e.hour * 60 + e.minute


def in_session(ts, session="ext"):
    """True if an intraday bar starting at ts belongs to the session."""
    d, m = et_time(ts)
    return SESSION_START[session] <= m < (1200 if session == "ext" else close_minute(d))


def resample(bars, minutes, session):
    """Build larger bars anchored at the session start, as TradingView does."""
    groups = {}
    for b in bars:
        d, m = et_time(b["begins_at"])
        groups.setdefault((d, (m - SESSION_START[session]) // minutes), []).append(b)
    return [{"begins_at": g[0]["begins_at"], "close_price": g[-1]["close_price"],
             "high_price": max(float(x["high_price"]) for x in g),
             "low_price": min(float(x["low_price"]) for x in g)} for g in groups.values()]


# ---- Pine helpers -----------------------------------------------------------------
def highest(x, n):
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.max(x[i - n + 1:i + 1])
    return out


def lowest(x, n):
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.min(x[i - n + 1:i + 1])
    return out


def rma(x, n):  # Wilder smoothing, seeded with an SMA like ta.rma
    out = np.full(len(x), np.nan)
    if len(x) < n: return out
    out[n - 1] = np.mean(x[:n])
    for i in range(n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def atr(h, l, c, n):
    pc = np.concatenate([[np.nan], c[:-1]])
    tr = np.where(np.isnan(pc), h - l, np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc))))
    return rma(tr, n)


def sma(x, n):
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        w = x[i - n + 1:i + 1]
        if not np.isnan(w).any(): out[i] = w.mean()
    return out


def wma(x, n):
    out = np.full(len(x), np.nan); w = np.arange(1, n + 1)
    for i in range(n - 1, len(x)):
        s = x[i - n + 1:i + 1]
        if not np.isnan(s).any(): out[i] = (s * w).sum() / w.sum()
    return out


def hma(x, n):
    return wma(2 * wma(x, n // 2) - wma(x, n), int(math.floor(math.sqrt(n))))


def stdev(x, n):  # ta.stdev (biased / population)
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        s = x[i - n + 1:i + 1]
        if not np.isnan(s).any(): out[i] = s.std()
    return out


def ema(x, n):
    out = np.full(len(x), np.nan); a = 2 / (n + 1)
    if len(x) < n: return out
    out[n - 1] = np.mean(x[:n])
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


# ---- Prime Bands ------------------------------------------------------------------
def prime_bands(h, l, c, length=50, sd=3):
    n = len(c)
    base = (highest(h, length) + lowest(l, length)) / 2
    a = atr(h, l, c, 200)
    up_b, low_b = base + a * sd, base - a * sd
    # check_size(): push, then shift once size >= length  -> window of the last (length-1) values
    win = length - 1
    upmax = np.full(n, np.nan); lowmin = np.full(n, np.nan)
    for i in range(n):
        s = up_b[max(0, i - win + 1):i + 1]; t = low_b[max(0, i - win + 1):i + 1]
        s = s[~np.isnan(s)]; t = t[~np.isnan(t)]
        if len(s): upmax[i] = s.max()
        if len(t): lowmin[i] = t.min()
    up = sma(upmax, 15); lo = sma(lowmin, 15); mid = (up + lo) / 2
    hl2 = (h + l) / 2
    mr = (hl2 - lo) / (up - lo)
    mr = hma(mr / stdev(mr, 200), 15) - 1
    mr = np.clip(mr, -4, 4)
    mr1 = np.concatenate([[np.nan], mr[:-1]]); mr2 = np.concatenate([[np.nan, np.nan], mr[:-2]])
    hi_mr = highest(np.nan_to_num(mr, nan=-9), length); lo_mr = lowest(np.nan_to_num(mr, nan=9), length)
    hi_mr10 = np.concatenate([np.full(10, np.nan), hi_mr[:-10]]); lo_mr10 = np.concatenate([np.full(10, np.nan), lo_mr[:-10]])
    sig_down = (mr < mr1) & (mr1 >= mr2) & (h > up) & (mr > hi_mr10)
    sig_up = (mr > mr1) & (mr1 <= mr2) & (l < lo) & (mr < lo_mr10)
    mid2 = np.concatenate([[np.nan, np.nan], mid[:-2]])
    colour = np.full(n, "", dtype=object); cur = ""
    for i in range(2, n):
        if mid[i] > mid2[i] and mid[i - 1] <= mid2[i - 1]: cur = "green"
        if mid[i] < mid2[i] and mid[i - 1] >= mid2[i - 1]: cur = "orange"
        colour[i] = cur
    return up, mid, lo, colour, sig_down, sig_up, mr


def last_cross(a, b):
    for i in range(len(a) - 1, 0, -1):
        if np.isnan(a[i]) or np.isnan(b[i]) or np.isnan(a[i-1]) or np.isnan(b[i-1]): break
        if a[i] > b[i] and a[i - 1] <= b[i - 1]: return "up", len(a) - 1 - i, i
        if a[i] < b[i] and a[i - 1] >= b[i - 1]: return "down", len(a) - 1 - i, i
    return None, None, None


def analyse(sym, interval, bars, args):
    t = [b["begins_at"] for b in bars]
    h = np.array([float(b["high_price"]) for b in bars]); l = np.array([float(b["low_price"]) for b in bars])
    c = np.array([float(b["close_price"]) for b in bars])
    up, mid, lo, col, sdn, sup, mr = prime_bands(h, l, c, args.length, args.sd)
    e = sma(c, args.ma) if args.ma_type == "sma" else ema(c, args.ma)
    i = len(c) - 1
    warm_bands = 200 + args.length + 15  # ATR(200) + rolling window + SMA(15)
    warm_mr = warm_bands + 200 + 15      # + stdev(200) + HMA(15) for the oscillator / signals
    hl2 = (h[i] + l[i]) / 2  # side-table gauge, -4..+4 (hl2 outside the bands pins it to +/-4)
    gauge = 4 if hl2 > up[i] else -4 if hl2 < lo[i] else (None if np.isnan(mr[i]) else int(round(float(mr[i]))))
    pos = ("ABOVE upper" if c[i] > up[i] else "BELOW lower" if c[i] < lo[i]
           else "upper half" if c[i] >= mid[i] else "lower half")
    ed, eago, ei = last_cross(e, mid)
    pd, pago, pi = last_cross(c, mid)
    lu = next((len(c) - 1 - k for k in range(i, -1, -1) if sup[k]), None)
    ld = next((len(c) - 1 - k for k in range(i, -1, -1) if sdn[k]), None)
    return {"symbol": sym, "interval": interval, "bars": len(c), "warm": len(c) >= warm_bands, "warm_mr": len(c) >= warm_mr, "time": t[-1],
            "close": round(c[i], 4), "upper": round(up[i], 4), "mid": round(mid[i], 4), "lower": round(lo[i], 4),
            "mid_colour": col[i], "position": pos, "mean_rev": None if np.isnan(mr[i]) else round(float(mr[i]), 2), "gauge": gauge,
            f"{args.ma_type}{args.ma}": round(e[i], 4), "ma_vs_mid": "above" if e[i] > mid[i] else "below",
            "ma_mid_cross": ed, "ma_cross_bars_ago": eago, "ma_cross_time": t[ei] if ei else None,
            "price_mid_cross": pd, "price_cross_bars_ago": pago,
            "sig_up_bars_ago": lu, "sig_down_bars_ago": ld}


def load(path, session="ext", target=None):
    if path.endswith(".csv"):
        if target: sys.exit("--resample needs JSON input")
        rows = list(csv.DictReader(open(path)))
        bars = [{"begins_at": r["begins_at"], "high_price": r["high"], "low_price": r["low"], "close_price": r["close"]} for r in rows]
        return [(path, "csv", bars)]
    d = json.load(open(path)); out = []
    for r in d.get("data", d).get("results", []):
        interval = r.get("interval", "?"); bars = [b for b in r["bars"] if not b.get("interpolated")]
        size = MINUTES.get(interval)
        if size is None:  # daily or longer: no session filter
            if target: sys.exit(f"cannot resample {interval} bars to {target}")
            out.append((r["symbol"], interval, bars)); continue
        if size == 240:
            sys.exit("4-hour broker bars do not line up with TradingView; pass hour bars with --resample 4hour")
        if session == "rth" and size == 60:
            sys.exit("rth 1-hour bars start at 09:30; pass 30-minute bars with --resample hour")
        bars = [b for b in bars if in_session(b["begins_at"], session)]
        if target:
            if size > MINUTES[target]: sys.exit(f"cannot resample {interval} bars to {target}")
            bars = resample(bars, MINUTES[target], session); interval = target
        out.append((r["symbol"], interval, bars))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+"); ap.add_argument("--length", type=int, default=50)
    ap.add_argument("--sd", type=int, default=3, choices=[1, 2, 3]); ap.add_argument("--ma", type=int, default=14)
    ap.add_argument("--ma-type", choices=["sma", "ema"], default="sma")
    ap.add_argument("--session", choices=["ext", "pre", "rth"], default="ext")
    ap.add_argument("--resample", choices=["hour", "4hour"], default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    out = [analyse(s, iv, b, args) for f in args.files for s, iv, b in load(f, args.session, args.resample) if len(b) > args.length + 20]
    if args.json:
        print(json.dumps(out, indent=1)); sys.exit()
    print(f"Prime Bands (length {args.length}, {args.sd} SD, {args.ma_type.upper()} {args.ma}, session {args.session})")
    print("| Symbol | TF | Close | Upper | Mid (colour) | Lower | Position | MeanRev (gauge) | MA vs mid | Last MA/mid cross | Sig up / down (bars ago) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in out:
        cross = f'{r["ma_mid_cross"]} {r["ma_cross_bars_ago"]} bars ago' if r["ma_mid_cross"] else "-"
        warn = "" if r["warm_mr"] else " (mean-rev/signals unreliable)" if r["warm"] else " (short history)"
        print(f'| {r["symbol"]} | {r["interval"]}{warn} | {r["close"]} | {r["upper"]} | {r["mid"]} ({r["mid_colour"]}) | {r["lower"]} | '
              f'{r["position"]} | {r["mean_rev"]} ({r["gauge"]}) | {r["ma_vs_mid"]} | {cross} | {r["sig_up_bars_ago"]} / {r["sig_down_bars_ago"]} |')
