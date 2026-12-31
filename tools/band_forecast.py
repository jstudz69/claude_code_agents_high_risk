#!/usr/bin/env python3
"""
Band label forecast for the band-forecaster agent.

Reads Robinhood `get_equity_historicals` JSON dumps, labels every closed bar on 1m, 5m, 30m and
4h with the exact rule in tools/band_labels.py, and looks up what usually came next for that
label in tools/band_label_odds.json (built by research/band_label_cycles/build_odds.py).

The odds are about the LABEL: another push, or the 9 SMA changing side. They are not about price.
On 28 liquid names in 2026 no label forecast price direction, and coin-toss price paths showed
the same label odds. The tool prints that line every time.

Usage: python3 tools/band_forecast.py FILE [FILE ...] [--asof 2026-12-30T15:00:00Z] [--json]
Files: minute bars (5+ sessions) for 1m; 5minute bars (as long as possible, 70+ trading days for
4h) for 5m, 30m and 4h; optional 30minute or hour bars are put in front when the 5-minute bars
are too short. Session 04:00-20:00 ET, like the human's chart. Only closed bars are labelled:
a bar still forming at --asof (default: now) is dropped.
"""
import argparse, json, os, sys
from datetime import datetime, timedelta, timezone
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import band_labels as bl
from prime_bands import load, et_time, ET

FRAMES = (("1m", 1), ("5m", 5), ("30m", 30), ("4h", 240))
SOURCES = {"1m": ("minute",), "5m": ("5minute",), "30m": ("5minute", "30minute"), "4h": ("5minute", "30minute", "hour")}
SIZE = {"minute": 1, "5minute": 5, "30minute": 30, "hour": 60}
LOWER = {"5m": "1m", "30m": "5m", "4h": "30m"}
FIRM = ("strong", "resting", "outside")
ODDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "band_label_odds.json")


def ts(s): return datetime.fromisoformat(s.replace("Z", "+00:00"))


def blocks(bars, minutes):
    """Bars of `minutes` anchored at 04:00 ET. Returns [(end time UTC, high, low, close)]."""
    out = {}
    for b in bars:
        d, m = et_time(b["begins_at"]); k = (d, (m - 240) // minutes)
        h, l, c = float(b["high_price"]), float(b["low_price"]), float(b["close_price"])
        if k in out: g = out[k]; g[1] = max(g[1], h); g[2] = min(g[2], l); g[3] = c
        else:
            start = datetime(d.year, d.month, d.day, tzinfo=ET) + timedelta(minutes=240 + k[1] * minutes)
            out[k] = [start.astimezone(timezone.utc) + timedelta(minutes=minutes), h, l, c]
    return [tuple(v) for _, v in sorted(out.items())]


def frame(series, sym, tf, minutes, asof):
    raw = []
    for src in SOURCES[tf]:
        older = series.get((sym, src), [])
        if not older: continue
        if raw:  # coarser, older bars go in front, up to the first whole coarse bar of the finer data
            size = SIZE[src] * 60; first = ts(raw[0]["begins_at"]).timestamp(); cut = -(-first // size) * size
            older = [b for b in older if ts(b["begins_at"]).timestamp() < cut]
            raw = older + [b for b in raw if ts(b["begins_at"]).timestamp() >= cut]
        else: raw = older
        built = [x for x in blocks(raw, minutes) if x[0] <= asof]
        if len(built) >= bl.WARM + 50: break
    return [x for x in blocks(raw, minutes) if x[0] <= asof] if raw else []


def history(L, i):
    """The words of the current leg, oldest first: [(word, bars)]."""
    out = []; k = i
    while k >= 0 and L["leg"][k] == L["leg"][i] and L["side"][k] == L["side"][i]:
        w = bl.WORDS[L["word"][k]]
        if out and out[-1][0] == w: out[-1][1] += 1
        else: out.append([w, 1])
        k -= 1
    return [tuple(x) for x in reversed(out)]


def lookup(odds, tf, target, word, prev, ab, low):
    for cols, vals in ((("word", "prevw", "ab", "low"), (word, prev, ab, low)), (("word", "prevw", "ab"), (word, prev, ab)),
                       (("word", "prevw"), (word, prev)), (("word",), (word,))):
        if "low" in cols and low is None: continue
        for scope in (tf, "all"):
            e = odds.get(f"{scope}|{'+'.join(cols)}|{'|'.join(vals)}", {}).get(target)
            if e: return dict(e, cell=("this timeframe" if scope == tf else "all timeframes") + ": " + " + ".join(
                {"word": "word", "prevw": "previous word", "ab": "time in word", "low": "next timeframe down"}[c] for c in cols))
    return None


def forecast(series, sym, asof, table):
    rows = []; state = {}
    for tf, minutes in FRAMES:
        bars = frame(series, sym, tf, minutes, asof)
        row = {"symbol": sym, "tf": tf, "bars": len(bars)}; rows.append(row)
        if len(bars) < bl.WARM + 1: row["note"] = f"not enough history ({len(bars)} closed bars, {bl.WARM + 1} needed)"; continue
        h, l, c = (np.array([b[k] for b in bars]) for k in (1, 2, 3))
        L = bl.label_bars(h, l, c); i = len(c) - 1
        if L["word"][i] < 0: row["note"] = "9 SMA is exactly on the midpoint"; continue
        hist = history(L, i); word, age = hist[-1]; prev = hist[-2][0] if len(hist) > 1 else "start"
        ab = "1" if age == 1 else "2-3" if age <= 3 else "4-8" if age <= 8 else "9+"
        side = int(L["side"][i]); state[tf] = (side, word)
        low = None
        if tf in LOWER and LOWER[tf] in state:
            s, w = state[LOWER[tf]]; low = ("with" if s == side else "against") + ("_firm" if w in FIRM else "_soft")
        row.update(bar_end=bars[i][0].isoformat(), close=float(c[i]), side="above" if side > 0 else "below", word=word,
                   cell=bl.cell(side, L["word"][i]), bars_in_word=age, leg_bars=int(L["leg_bars"][i]), pushes=int(L["pushes"][i]),
                   previous_word=prev, path=hist[-6:], lower_timeframe=low, minutes_per_bar=minutes,
                   mid=float(L["mid"][i]), ma=float(L["ma"][i]), upper=float(L["up"][i]), lower=float(L["lo"][i]))
        for tg in ("push", "flip6", "flip12", "flip24"):
            if tg == "push" and word in ("strong", "outside"): continue
            row[tg] = lookup(table["odds"], tf, tg, word, prev, ab, low)
        nx = table["next_word"].get(f"{word}|{prev}") or table["next_word"].get(f"{word}|any")
        row["next_word"] = nx
    return rows


def span(bars, minutes):
    m = bars * minutes
    return f"{m} min" if m < 120 else f"{m / 60:g} h" if m < 1440 * 2 else f"{m / 960:.0f} sessions"


def pct(e):
    if not e: return "no odds (too few cases)"
    drift = abs(e["early"] - e["later"]) > 0.05
    return f'{100 * e["p"]:.0f}%' + (f' (unsteady: {100 * e["early"]:.0f}% early, {100 * e["later"]:.0f}% later)' if drift else "")


def print_rows(rows, table):
    print("Band label forecast. Odds are for the LABEL only, from 28 liquid names in 2026; closed bars; times ET.")
    print("| Stock | TF | Now | Bars in word (leg) | How it got here | Another push before the 9 SMA flips | 9 SMA flips within 6 / 12 / 24 bars | Usually next | Odds from |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "word" not in r: print(f'| {r["symbol"]} | {r["tf"]} | n/a: {r.get("note", "no bars")} | - | - | - | - | - | - |'); continue
        path = " > ".join(f"{w} {n}" for w, n in r["path"])
        push = "in a push now" if "push" not in r else pct(r["push"])
        m = r["minutes_per_bar"]
        flips = " / ".join(pct(r[k]) for k in ("flip6", "flip12", "flip24")) + f' ({span(6, m)} / {span(12, m)} / {span(24, m)})'
        nx = r["next_word"]
        nxt = ", ".join(f"{w} {100 * p:.0f}%" for w, p in sorted(nx["next"].items(), key=lambda x: -x[1])[:3]) if nx else "-"
        src = (r.get("push") or r.get("flip12") or {}).get("cell", "-")
        end = datetime.fromisoformat(r["bar_end"]).astimezone(ET).strftime("%b %d %H:%M")
        print(f'| {r["symbol"]} | {r["tf"]} (to {end}) | {r["cell"]} | {r["bars_in_word"]} ({r["leg_bars"]}) | {path} | {push} | {flips} | {nxt} | {src} |')
    print("Price: " + table["meta"]["price"])
    print("The larger timeframes did not change a smaller timeframe's label odds. The next timeframe down does shift them, and is used when its bars are supplied.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("files", nargs="+"); ap.add_argument("--asof", default=None)
    ap.add_argument("--json", action="store_true"); ap.add_argument("--odds", default=ODDS)
    a = ap.parse_args()
    asof = ts(a.asof) if a.asof else datetime.now(timezone.utc)
    merged = {}
    for f in a.files:
        for s, iv, b in load(f, "ext"): merged.setdefault((s, iv), {}).update((x["begins_at"], x) for x in b)
    series = {k: [v[t] for t in sorted(v)] for k, v in merged.items()}
    table = json.load(open(a.odds))
    rows = [r for sym in dict.fromkeys(s for s, _ in series) for r in forecast(series, sym, asof, table)]
    if a.json: print(json.dumps({"meta": table["meta"], "rows": rows}, indent=1))
    else: print_rows(rows, table)
