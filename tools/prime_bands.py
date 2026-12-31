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

--table prints the human's behaviour table instead (2026-12-28): one row each for 1m, 5m, 30m
and 4h, showing which side of the midpoint the 9 SMA is on and what has happened since it got
there: pushes into the overbought / oversold zone or outside the band, whether the midpoint held in between, and where it is now.
Usage: python3 tools/prime_bands.py MINUTE_FILE 5MINUTE_FILE [...] --table [--json]
The zone runs from the indicator's 2 SD band to its 3 SD band (2/3 of --sd in general).
Files for the same symbol and interval are merged. 30m and 4h are built from the 5-minute bars
(about 70 trading days are needed for 4h); if those are too short, older 30-minute or hour bars are added in front.

--scan looks for the human's re-entry setup (2026-12-28) in two sizes, long and mirrored short:
  1m trigger  5m and 30m have the 9 SMA on the same side of the midpoint, and the 1m 9 SMA has just come
              back inside the outer band on the other side (long: from below the lower band)
  5m trigger  the same one step up: 30m and 4h agree, and the 5m 9 SMA comes back inside
Usage: python3 tools/prime_bands.py 5MINUTE_FILE 30MINUTE_FILE [MINUTE_FILE ...] --scan [--within 6]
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


EARLY_BARS = 12  # a leg this short is still too new to judge
PUSH_GAP = 3  # bars back out of the zone before the next trip into it counts as a new push
TABLE_FRAMES = (("1m", "minute"), ("5m", "5minute"), ("30m", "30minute"), ("4h", "4hour"))


def behaviour(h, l, c, up, mid, lo, ma, zone_up, zone_lo, with_previous=True):
    """What price and its average did since the average last crossed the midpoint.

    A push is a stretch where price closes, or the average sits, in the overbought zone (oversold
    below the midpoint) or beyond the band. The zone runs from zone_up / zone_lo to the band.
    A push ends after PUSH_GAP bars back out of the zone. Returns None without enough data.
    """
    i = len(c) - 1
    if np.isnan(ma[i]) or np.isnan(mid[i]) or ma[i] == mid[i]: return None
    above = bool(ma[i] > mid[i]); sgn = 1 if above else -1
    start = i
    while start > 0 and sgn * (ma[start - 1] - mid[start - 1]) > 0: start -= 1
    complete = start > 0 and not np.isnan(ma[start - 1]) and not np.isnan(mid[start - 1])
    band, edge = (up, zone_up) if above else (lo, zone_lo)
    in_zone = (sgn * (c - edge) > 0) | (sgn * (ma - edge) > 0)
    price_out = sgn * (c - band) > 0; ma_out = sgn * (ma - band) > 0
    pushes = []  # [first bar, last bar, went outside the band]
    for k in range(start, i + 1):
        out = bool(price_out[k] or ma_out[k])
        if not (in_zone[k] or out): continue
        if pushes and k - pushes[-1][1] <= PUSH_GAP: pushes[-1][1:] = [k, pushes[-1][2] or out]
        else: pushes.append([k, k, out])
    outside = bool(price_out[i] or ma_out[i]); pressing = bool(in_zone[i] or outside)
    # latest pullback: between the last two pushes, or since the last one if it has ended
    pull = None
    if pushes and not pressing: pull = (pushes[-1][1] + 1, i + 1)
    elif len(pushes) > 1: pull = (pushes[-2][1] + 1, pushes[-1][0])
    depth = lost = None
    if pull:
        s = slice(*pull)
        depth = float(np.min((ma[s] - mid[s]) / (band[s] - mid[s])))  # 1 = at the band, 0 = at the midpoint
        lost = bool((sgn * (c[s] - mid[s]) < 0).any())
    # how deep the average got into the zone on this side: 0 = at the zone's edge, 1 = at the band, negative = never got in
    span = slice(start, i + 1)
    reach = float(np.max(sgn * (ma[span] - edge[span]) / np.abs(band[span] - edge[span])))
    before = None
    if with_previous and complete:  # the leg on the other side that just ended
        cut = [x[:start] for x in (h, l, c, up, mid, lo, ma, zone_up, zone_lo)]
        before = behaviour(*cut, with_previous=False)
    trend = float(sgn * (mid[i] - mid[max(0, i - 10)]))  # midpoint move over 10 bars, in the average's direction
    return {"side": "above" if above else "below", "start": start, "start_known": complete, "bars": i - start + 1,
            "pushes": len(pushes), "pushes_outside": sum(p[2] for p in pushes), "pressing_now": pressing,
            "bars_in_zone_or_outside": int((in_zone | price_out | ma_out)[start:i + 1].sum()),
            "ma_outside_bars": int(ma_out[start:i + 1].sum()),
            "price_outside_bars": int(price_out[start:i + 1].sum()),
            "bars_outside": int((price_out | ma_out)[start:i + 1].sum()),
            "wick_zone_bars": int((sgn * ((h if above else l) - edge) > 0)[start:i + 1].sum()),
            "outside_now": outside, "price_outside_now": bool(price_out[i]), "ma_outside_now": bool(ma_out[i]),
            "pullback_depth": None if depth is None else round(depth, 2), "price_lost_mid": lost,
            "ma_zone_reach": round(reach, 2),
            "previous_leg_weak": bool(before and before["bars"] > EARLY_BARS and is_weak(before)),
            "price_wrong_side": bool(sgn * (c[i] - mid[i]) < 0),
            "mid_moving": "with" if trend > 0 else "against" if trend < 0 else "flat"}


def is_weak(b):
    """Technically above (or below) the midpoint, but with little behind it (human's example, HD 1m, 2026-12-28):
    nothing went outside the band and the average got less than halfway into the zone."""
    return not b["pushes_outside"] and b["ma_zone_reach"] < 0.5


def read_behaviour(b):
    """One plain-English line. Describes what happened; it is not an entry signal."""
    up = b["side"] == "above"; band, zone = ("upper", "overbought") if up else ("lower", "oversold")
    other = "below" if up else "above"; n, out = b["pushes"], b["pushes_outside"]
    if b["price_wrong_side"]: return f"Price has closed {other} the midpoint"
    if not n: return f"Wicked into the {zone} zone, no close there yet" if b["wick_zone_bars"] else f"No push into the {zone} zone yet"
    where = f"outside the {band} band" if b["outside_now"] else f"in the {zone} zone" if b["pressing_now"] else "back out of the zone"
    count = f"{n} push{'es' if n > 1 else ''} ({out} outside the band), now {where}"
    if b["price_lost_mid"]: return f"{count}; price closed {other} the midpoint in the last pullback"
    return count + ("; midpoint held" if b["pullback_depth"] is not None else "; no pullback yet")


def interpret(b):
    """The agent's behaviour read for one timeframe: what the behaviour suggests, not just what happened."""
    up = b["side"] == "above"
    trend, bounce, way = ("Uptrend", "Weak bounce up", "up") if up else ("Downtrend", "Weak dip down", "down")
    word, against = ("Strength", "down") if up else ("Weakness", "up")
    side, rising, zone = ("above", "rising", "overbought") if up else ("below", "falling", "oversold")
    toward = b["mid_moving"] == "with"; long_push = b["bars_in_zone_or_outside"] >= 10
    if b["price_wrong_side"]: return f"Turning {against}? Price crossed first, the average has not confirmed"
    if b["price_lost_mid"]: return f"Choppy: pushes {way} are not holding, so neither side is in control"
    settled = b["bars"] > EARLY_BARS and (b["pushes"] != 1 or not b["pressing_now"])  # a first push still under way gets its chance
    if settled and is_weak(b) and (b["pushes"] or toward):
        got = "barely got into" if b["pushes"] else "only wicked into" if b["wick_zone_bars"] else "never reached"
        return f"{side.capitalize()} but weak: {got} the {zone} zone, so there is little push {way} behind it"
    if b["pushes"] >= 2:
        if b["pullback_depth"] < 0.2: return f"{trend} barely held: the last pullback nearly reached the midpoint"
        if not toward: return f"{trend} stalling: still pushing, but the midpoint has stopped following"
        if b["pressing_now"]: return f"{word} building: pullbacks hold and it keeps pushing {way}"
        return f"{trend} intact but resting: another push would confirm it"
    if b["pushes"] == 1:
        if b["pushes_outside"] and b["pressing_now"] and not b["outside_now"]:
            return f"{trend} easing: back inside the band, but still in the {zone} zone"
        if b["pressing_now"]: return f"{trend} running hard: no pullback to test it yet" if long_push else f"First push {way}: needs a pullback that holds"
        return f"{trend} cooling: the push {way} is easing, but it has not reversed" if long_push else f"First pullback {against} after a push {way}: holding the midpoint so far"
    if b["previous_leg_weak"] and b["bars"] <= EARLY_BARS: return f"Just crossed {way} after a weak push {against}: needs a push {way} to confirm"
    if not toward: return f"{bounce}: the average crossed {side} the midpoint, but the midpoint is not {rising}"
    if b["wick_zone_bars"]: return f"Testing the {zone} zone: needs a close there to confirm the move {way}"
    return f"Too early: just crossed {way}, nothing proven"


def frame_bars(series, sym, interval, args, need):
    """Bars for one timeframe. 30m and 4h are built from the finest data available; when that is
    too short, older 30-minute or hour bars are put in front of it. Returns (bars, source)."""
    if interval in ("minute", "5minute"): return series.get((sym, interval), []), interval
    raw, used, built = [], [], []
    for k in ("5minute", "30minute", "hour"):
        older = series.get((sym, k), [])
        if not older or MINUTES[k] > MINUTES[interval]: continue
        if raw:  # join at the first full bar of the coarser size, so no bar is counted twice or cut short
            size = MINUTES[k] * 60
            first = datetime.fromisoformat(raw[0]["begins_at"].replace("Z", "+00:00")).timestamp()
            cut = -(-first // size) * size
            ts = lambda b: datetime.fromisoformat(b["begins_at"].replace("Z", "+00:00")).timestamp()
            older = [b for b in older if ts(b) < cut]
            if not older: continue
            raw = older + [b for b in raw if ts(b) >= cut]
        else: raw = older
        used.append(k); built = resample(raw, MINUTES[interval], args.session)
        if len(built) >= need: break
    return built, "+".join(used) or None


def table_rows(series, args):
    """series: {(symbol, interval): bars}. One row per symbol for each of the four timeframes."""
    warm = 200 + args.length + 15; rows = []
    for sym in dict.fromkeys(s for s, _ in series):
        for label, interval in TABLE_FRAMES:
            bars, src = frame_bars(series, sym, interval, args, warm)
            row = {"symbol": sym, "tf": label, "history_bars": len(bars), "source": src}
            rows.append(row)
            if len(bars) < warm: continue
            h, l, c = (np.array([float(b[k]) for b in bars]) for k in ("high_price", "low_price", "close_price"))
            up, mid, lo, *_ = prime_bands(h, l, c, args.length, args.sd)
            ma = sma(c, args.ma) if args.ma_type == "sma" else ema(c, args.ma)
            zone_up, _, zone_lo, *_ = prime_bands(h, l, c, args.length, args.sd * 2 / 3)  # the indicator's 2 SD bands when sd is 3
            b = behaviour(h, l, c, up, mid, lo, ma, zone_up, zone_lo)
            if b is None: continue
            row.update(b, since=bars[b.pop("start")]["begins_at"], time=bars[-1]["begins_at"], close=round(float(c[-1]), 4),
                       ma=round(float(ma[-1]), 4), upper=round(float(up[-1]), 4), zone_upper=round(float(zone_up[-1]), 4), zone_lower=round(float(zone_lo[-1]), 4), mid=round(float(mid[-1]), 4),
                       lower=round(float(lo[-1]), 4), read=read_behaviour(b), my_read=interpret(b))
    return rows


def print_table(rows, args):
    et = lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET).strftime("%b %d %H:%M")
    print(f"Prime Bands behaviour (length {args.length}, {args.sd} SD, {args.ma_type.upper()} {args.ma}, session {args.session}, times ET)")
    print(f"| Symbol | TF | {args.ma} {args.ma_type.upper()} vs midpoint | On that side since | Pushes into zone (outside band) | Last pullback | Now | What happened | My read |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "side" not in r:
            print(f'| {r["symbol"]} | {r["tf"]} | not enough data ({r["history_bars"]} bars) | - | - | - | - | - | - |'); continue
        since = ("" if r["start_known"] else "before ") + et(r["since"]) + f' ({r["bars"]} bars)'
        if r["pullback_depth"] is None: pull = "-"
        else:
            d = round(100 * r["pullback_depth"])
            pull = f'average held {d}% of the way up to the band' if r["side"] == "above" else f'average held {d}% of the way down to the band'
            pull += "; price closed through midpoint" if r["price_lost_mid"] else "; price held midpoint"
        pushes = f'{r["pushes"]} ({r["pushes_outside"]}); {r["bars_in_zone_or_outside"]} of {r["bars"]} bars there' if r["pushes"] else "0"
        now = {(True, True): "price and average outside", (True, False): "price outside", (False, True): "average outside, price back in",
               (False, False): "in the zone" if r["pressing_now"] else "inside"}[(r["price_outside_now"], r["ma_outside_now"])]
        print(f'| {r["symbol"]} | {r["tf"]} | {r["side"].upper()} ({r["ma"]:.2f} vs {r["mid"]:.2f}) | {since} | {pushes} | {pull} | {now} | {r["read"]} | {r["my_read"]} |')
    print("The newest 30m and 4h bars may still be forming, so those rows can change until the bar closes.")


# The human's re-entry setup (2026-12-28), in two sizes: the two larger timeframes agree on the side of the
# midpoint, and on the smallest one the average has just come back inside the outer band on the other side.
TRIGGERS = (("1m", "minute", (("5m", "5minute"), ("30m", "30minute"))),
            ("5m", "5minute", (("30m", "30minute"), ("4h", "4hour"))))


def reentry(ma, up, lo, side):
    """Bars since the average came back inside the band it had left on the side against the trade
    (lower band for a long, upper for a short). 0 = on the newest bar, -1 = still outside, None = never.
    Also returns how many bars it had spent outside."""
    out = (ma < lo) if side > 0 else (ma > up)
    hits = np.flatnonzero(out)
    if not len(hits): return None, 0
    last = first = int(hits[-1])
    while first > 0 and out[first - 1]: first -= 1
    return len(ma) - 1 - last - 1, last - first + 1


def scan_rows(series, args):
    """One row per symbol and trigger that fired in the last --within bars, or whose average is still outside."""
    warm = 200 + args.length + 15; rows = []; skipped = []
    for sym in dict.fromkeys(s for s, _ in series):
        frames = {}
        def get(label, interval):
            if label not in frames:
                bars, _ = frame_bars(series, sym, interval, args, warm); frames[label] = None
                if len(bars) >= warm:
                    h, l, c = (np.array([float(b[k]) for b in bars]) for k in ("high_price", "low_price", "close_price"))
                    up, mid, lo, *_ = prime_bands(h, l, c, args.length, args.sd)
                    frames[label] = (bars, c, up, mid, lo, sma(c, args.ma) if args.ma_type == "sma" else ema(c, args.ma))
            return frames[label]
        for label, interval, bigger in TRIGGERS:
            if (sym, interval) not in series: continue
            trig, larger = get(label, interval), [get(*b) for b in bigger]
            if trig is None or None in larger: skipped.append(f"{sym} {label}"); continue
            sides = [int(np.sign(f[5][-1] - f[3][-1])) for f in larger]
            if sides[0] == 0 or sides[0] != sides[1]: continue
            bars, c, up, mid, lo, ma = trig; side = sides[0]
            ago, outside = reentry(ma, up, lo, side)
            if ago is None or ago >= args.within: continue
            half = (up[-1] - mid[-1]) if side < 0 else (mid[-1] - lo[-1])
            rows.append({"symbol": sym, "trigger": label, "agree": [b[0] for b in bigger], "side": "LONG" if side > 0 else "SHORT",
                         "status": "WAITING" if ago < 0 else "FIRED", "bars_ago": ago, "bars_outside": outside,
                         "fired_at": None if ago < 0 else bars[-1 - ago]["begins_at"], "time": bars[-1]["begins_at"], "close": float(c[-1]),
                         "fire_close": None if ago < 0 else float(c[-1 - ago]),
                         "ma": round(float(ma[-1]), 4), "upper": round(float(up[-1]), 4), "mid": round(float(mid[-1]), 4), "lower": round(float(lo[-1]), 4),
                         "to_mid": round(float(1 - side * (mid[-1] - ma[-1]) / half), 2),
                         "price_agrees": [bool(side * (f[1][-1] - f[3][-1]) > 0) for f in larger]})
    return sorted(rows, key=lambda r: (r["trigger"], r["status"], r["bars_ago"])), skipped


def print_scan(rows, skipped, args):
    et = lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET).strftime("%b %d %H:%M")
    print(f"Prime Bands re-entry scan (length {args.length}, {args.sd} SD, {args.ma_type.upper()} {args.ma}, session {args.session}, times ET, last {args.within} bars)")
    print("| Trigger | Agree | Symbol | Side | Status | Close | Average's way back to the midpoint | Price on the same side of the larger midpoints |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        band = "lower" if r["side"] == "LONG" else "upper"
        status = f'still outside the {band} band' if r["status"] == "WAITING" else f'back inside the {band} band at {et(r["fired_at"])} ({r["bars_ago"]} bars ago)'
        agree = ", ".join(f'{t} {"yes" if ok else "no"}' for t, ok in zip(r["agree"], r["price_agrees"]))
        print(f'| {r["trigger"]} | {" + ".join(r["agree"])} | {r["symbol"]} | {r["side"]} | {status} | {r["close"]:.2f} | {100 * r["to_mid"]:.0f}% | {agree} |')
    if skipped: print("Not enough history, not scanned: " + ", ".join(skipped))
    print("A trigger is a timing cue only. It is not an entry signal and not a recommendation.")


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
    ap.add_argument("--sd", type=int, default=3, choices=[1, 2, 3]); ap.add_argument("--ma", type=int, default=None, help="default 14, or 9 with --table / --scan")
    ap.add_argument("--ma-type", choices=["sma", "ema"], default="sma")
    ap.add_argument("--session", choices=["ext", "pre", "rth"], default="ext")
    ap.add_argument("--resample", choices=["hour", "4hour"], default=None)
    ap.add_argument("--table", action="store_true", help="four-timeframe behaviour table")
    ap.add_argument("--scan", action="store_true", help="re-entry triggers: 1m (5m + 30m agree) and 5m (30m + 4h agree)")
    ap.add_argument("--within", type=int, default=6, help="with --scan: how many bars back a re-entry still counts as new")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.ma is None: args.ma = 9 if args.table or args.scan else 14
    if args.table or args.scan:
        if args.resample: sys.exit("--table and --scan build their own 30-minute and 4-hour bars; drop --resample")
        merged = {}
        for f in args.files:
            for s, iv, b in load(f, args.session): merged.setdefault((s, iv), {}).update((x["begins_at"], x) for x in b)
        series = {k: [v[t] for t in sorted(v)] for k, v in merged.items()}
        if args.scan:
            rows, skipped = scan_rows(series, args)
            if args.json: print(json.dumps({"rows": rows, "skipped": skipped}, indent=1))
            else: print_scan(rows, skipped, args)
            sys.exit()
        rows = table_rows(series, args)
        if args.json: print(json.dumps(rows, indent=1))
        else: print_table(rows, args)
        sys.exit()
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
