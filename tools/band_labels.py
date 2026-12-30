#!/usr/bin/env python3
"""
Band labels: the one-word read of each Prime Bands timeframe cell, as an exact rule.

The words (strong, resting, outside, easing, new, choppy, turning, weak) were first assigned
by eye from the behaviour table. This module fixes them as a rule so they can be computed for
every bar, counted and tested. The rule (2026-12-30) is Claude's choice, not the human's.

A "leg" is one unbroken stretch with the 9 SMA on the same side of the midpoint. The arrow is
the leg's side. A "push" is a stretch where the close or the 9 SMA sits in the outer zone
(between the 2 SD and 3 SD bands) or beyond the band; pushes 3 bars apart or less are one push.

Checked in this order, first match wins:
  turning  the close is on the other side of the midpoint, the 9 SMA is not
  outside  the close or the 9 SMA is beyond the 3 SD band on this bar
  choppy   the close crossed the midpoint during the latest pullback
  weak     the leg is older than 12 bars, nothing went outside the band, the 9 SMA got less than
           halfway into the zone, and it is not in its first push; or: no push yet and the
           midpoint is not moving the leg's way
  2+ pushes:  easing  if the last pullback came within 20% of the midpoint, or the midpoint
                      (10 bars) has stopped following
              strong  if in the zone now
              resting otherwise
  1 push:     easing  if it went outside the band and is back in the zone, or it is out of the
                      zone after 10+ bars there
              strong  if in the zone now
              resting otherwise
  no push:    new

Only numpy is needed. Used by tools/band_forecast.py and research/band_label_cycles/.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

WORDS = ("strong", "resting", "outside", "easing", "new", "choppy", "turning", "weak")
W = {w: k for k, w in enumerate(WORDS)}
EARLY_BARS = 12
PUSH_GAP = 3
WARM = 265  # ATR(200) + 50-bar window + SMA(15)


def _roll(x, n, fn):
    """Rolling fn over the last n values, NaN until n values exist."""
    out = np.full(len(x), np.nan)
    if len(x) >= n: out[n - 1:] = fn(sliding_window_view(x, n), axis=1)
    return out


def _roll_partial(x, n, fn):
    """Rolling nan-ignoring fn over up to n values (partial windows at the start)."""
    pad = np.concatenate([np.full(n - 1, np.nan), x])
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return fn(sliding_window_view(pad, n), axis=1)


def bands(h, l, c, length=50, sd=3.0):
    """Upper, mid, lower Prime Bands. Same maths as tools/prime_bands.py prime_bands()."""
    n = len(c)
    base = (_roll(h, length, np.max) + _roll(l, length, np.min)) / 2
    pc = np.concatenate([[np.nan], c[:-1]])
    tr = np.where(np.isnan(pc), h - l, np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc))))
    a = np.full(n, np.nan)
    if n >= 200:
        a[199] = tr[:200].mean()
        for i in range(200, n): a[i] = (a[i - 1] * 199 + tr[i]) / 200
    up = _roll(_roll_partial(base + a * sd, length - 1, np.nanmax), 15, np.mean)
    lo = _roll(_roll_partial(base - a * sd, length - 1, np.nanmin), 15, np.mean)
    return up, (up + lo) / 2, lo


def label_bars(h, l, c, length=50, sd=3.0, ma_n=9):
    """Label every bar. Returns a dict of arrays, one value per bar:
    side (+1 above, -1 below, 0 none), word (index into WORDS, -1 none), leg (running leg number),
    leg_bars (bars since the leg began), pushes, plus up / mid / lo / ma.
    Each value uses only bars up to and including its own."""
    h, l, c = (np.asarray(x, float) for x in (h, l, c))
    n = len(c)
    up, mid, lo = bands(h, l, c, length, sd)
    zu, _, zl = bands(h, l, c, length, sd * 2 / 3)
    ma = _roll(c, ma_n, np.mean)
    side = np.zeros(n, np.int8); word = np.full(n, -1, np.int8)
    leg = np.zeros(n, np.int32); leg_bars = np.zeros(n, np.int32); pushes = np.zeros(n, np.int16)
    sgn = 0; leg_no = 0; prev_weak = False
    start = npush = last_end = n_out = zone_bars = wick = 0
    cur_out = False; reach = -np.inf
    run_depth = np.inf; run_lost = False; btw_depth = None; btw_lost = False
    for i in range(n):
        d = ma[i] - mid[i]
        if np.isnan(d) or d == 0:
            sgn = 0; prev_weak = False
            continue
        s = 1 if d > 0 else -1
        if s != sgn:
            # the leg that just ended: was it "weak" and long enough to judge?
            prev_weak = bool(sgn != 0 and (i - start) > EARLY_BARS and not (n_out + cur_out) and reach < 0.5)
            sgn = s; leg_no += 1; start = i
            npush = last_end = n_out = zone_bars = wick = 0
            cur_out = False; reach = -np.inf
            run_depth = np.inf; run_lost = False; btw_depth = None; btw_lost = False
        band, edge = (up[i], zu[i]) if s > 0 else (lo[i], zl[i])
        inz = s * (c[i] - edge) > 0 or s * (ma[i] - edge) > 0
        out = s * (c[i] - band) > 0 or s * (ma[i] - band) > 0
        active = inz or out
        if active:
            if npush and i - last_end <= PUSH_GAP:
                cur_out = cur_out or out
            else:
                if npush:
                    btw_depth, btw_lost = run_depth, run_lost
                    n_out += cur_out
                npush += 1; cur_out = out
            last_end = i; run_depth = np.inf; run_lost = False
            zone_bars += 1
        elif npush:
            run_depth = min(run_depth, (ma[i] - mid[i]) / (band - mid[i]))
            run_lost = run_lost or s * (c[i] - mid[i]) < 0
        if s * ((h[i] if s > 0 else l[i]) - edge) > 0: wick += 1
        r = s * (ma[i] - edge) / abs(band - edge)
        if r > reach: reach = r
        if npush and not active: depth, lost = run_depth, run_lost
        elif npush > 1: depth, lost = btw_depth, btw_lost
        else: depth, lost = None, False
        nbars = i - start + 1
        toward = s * (mid[i] - mid[max(0, i - 10)]) > 0
        outs = n_out + cur_out
        weak = not outs and reach < 0.5
        settled = nbars > EARLY_BARS and (npush != 1 or not active)
        if s * (c[i] - mid[i]) < 0: w = "turning"
        elif out: w = "outside"
        elif lost: w = "choppy"
        elif settled and weak and (npush or toward): w = "weak"
        elif npush >= 2:
            w = "easing" if depth < 0.2 or not toward else "strong" if active else "resting"
        elif npush == 1:
            if active: w = "easing" if outs else "strong"
            else: w = "easing" if zone_bars >= 10 else "resting"
        elif prev_weak and nbars <= EARLY_BARS: w = "new"
        elif not toward: w = "weak"
        else: w = "new"
        side[i] = s; word[i] = W[w]; leg[i] = leg_no; leg_bars[i] = nbars; pushes[i] = npush
    return {"side": side, "word": word, "leg": leg, "leg_bars": leg_bars, "pushes": pushes,
            "up": up, "mid": mid, "lo": lo, "ma": ma}


def cell(side, word):
    """'↑ strong' style text for one bar."""
    return "n/a" if word < 0 else f"{'↑' if side > 0 else '↓'} {WORDS[word]}"
