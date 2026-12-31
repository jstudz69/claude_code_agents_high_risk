"""Tests for pb_engine. `python test_engine.py [--bars DIR] [--symbols NVDA XOM]`; pytest also works (synthetic only).
With --bars, every test also runs on the real store."""
import argparse
import importlib.util
import json
import os
import sys
import traceback

import numpy as np
import pandas as pd

import pb_engine as pe
import prime_bands as ref
import synth

SAMPLE = "/tmp/claude-tool-results/ec094013-59ac-51a0-b438-600ad85bffe2/mcp-Robhinhood-get_equity_historicals-diawwuakomgx-dd43106c.txt"
SCAN = "/tmp/chk/pb_pr3.py"  # the live scan (PR 3)
SIZE = {"minute": 1, "5minute": 5, "hour": 60}
KEY = ["tf", "event_t", "direction"]
_cache = {}


def world(src="synthetic"):
    """(raw files per symbol, symbols to test, full-run results, context) for a data source."""
    if src not in _cache:
        if src == "synthetic":
            store, syms = synth.make(["QQQ", "XLK", "SMH", "SPY", "NVDA", "XOM"]), ["NVDA", "XOM", "QQQ"]
        else:
            syms = REAL_SYMS
            store = {s: pe.load_raw(src, s) for s in dict.fromkeys(syms + pe.CONTEXT)}
        ctx = pe.make_context(store)
        _cache[src] = (store, syms, {s: pe.run_symbol(s, store[s], ctx) for s in syms}, ctx)
    return _cache[src]


def bar_end(df, iv):
    if iv == "day":  # known at the regular close
        ts = pd.DatetimeIndex(df["ts_utc"])
        d = np.asarray((ts.tz_localize(None).normalize() - pd.Timestamp(0)).days) + pe.ORD0
        return d * pe.DAY + pe.close_mod(d)
    return pe.et_abs(df["ts_utc"]) + SIZE[iv]


def pick_cuts(res, n, seed):
    """Event times to cut at: random 1m and 5m crosses plus a few first-of-day and top-of-hour ones."""
    e = res["cross"]
    rng = np.random.default_rng(seed)
    cuts = []
    for q in (e.tf == "1m", e.tf == "5m", e.overnight_gap_cross, e.event_t % 60 == 0, (e.event_t % 240 == 0), e.session == "pre"):
        t = e.loc[q, "event_t"].unique()
        cuts += list(rng.choice(t, min(n, len(t)), replace=False))
    return sorted(set(int(c) for c in cuts))


def same_features(full, other, cut, key):
    a = full[full.event_t <= cut].sort_values(key).reset_index(drop=True)
    b = other[other.event_t <= cut].sort_values(key).reset_index(drop=True) if len(other) else other
    assert len(a) == len(b), f"event count differs at {cut}: {len(a)} vs {len(b)}"
    if not len(a):
        return 0
    for c in [c for c in a.columns if not pe.is_outcome(c)]:
        x, y = a[c], b[c]
        if x.dtype.kind in "fiub" and y.dtype.kind in "fiub":
            bad = ~np.isclose(x.astype(float), y.astype(float), rtol=1e-9, atol=1e-9, equal_nan=True)
        else:
            bad = ~((x == y) | (x.isna() & y.isna())).to_numpy()
        assert not bad.any(), f"feature {c} differs at cut {cut}: {x[bad].iloc[0]} vs {y[bad].iloc[0]} ({bad.sum()} rows)"
    return len(a)


def rerun(store, sym, cut, change):
    """Re-run with every file passed through change(df, mask_of_bars_not_finished_at_cut)."""
    new = {}
    for s in dict.fromkeys([sym] + pe.CONTEXT):
        new[s] = {iv: change(df, bar_end(df, iv) > cut) if df is not None else None for iv, df in store[s].items()}
    return new


def check_both(src, change, asof_from_cut, n, seed):
    store, syms, full, _ = world(src)
    rows = cuts_n = 0
    changed = total = 0
    for sym in syms:
        for cut in pick_cuts(full[sym], n, seed):
            new = rerun(store, sym, cut, change)
            ctx = pe.make_context(new)
            r = pe.run_symbol(sym, new[sym], ctx, {"1m": cut, "5m": cut} if asof_from_cut else None)
            for k, key in (("cross", KEY), ("cross14", KEY), ("outside", KEY + ["target"]), ("reentry", KEY + ["target"]), ("setup", KEY)):
                rows += same_features(full[sym][k], r[k], cut, key)
            cuts_n += 1
            if not asof_from_cut:
                a = full[sym]["cross"].query("event_t <= @cut").sort_values(KEY).reset_index(drop=True)
                b = r["cross"].query("event_t <= @cut").sort_values(KEY).reset_index(drop=True)
                ent = pe.et_abs(a.entry_ts_utc.fillna(pd.Timestamp("2000-01-01", tz="UTC")))
                spans = a.ret_to1555.notna() & (ent + a.elapsed_to1555 > cut)
                changed += int((~np.isclose(a.ret_to1555[spans], b.ret_to1555[spans])).sum())
                total += int(spans.sum())
                past = a.ret_5m.notna() & (ent + 5 <= cut)
                assert np.allclose(a.ret_5m[past], b.ret_5m[past]), "a finished 5m window changed"
    if not asof_from_cut:
        assert total > 0 and changed == total, f"only {changed}/{total} open outcome windows changed"
    return f"{cuts_n} cuts, {rows} event rows identical" + ("" if asof_from_cut else f"; {changed}/{total} open outcome windows changed")


def test_bands_equal_reference(src="synthetic"):
    """bands() equals tools/prime_bands.prime_bands to 1e-9 with identical colours, on every timeframe."""
    worst, n = 0.0, 0
    _, syms, full, _ = world(src)
    for s in syms:
        for tf, f in full[s]["frames"].items():
            u, m, l, col = pe.bands(f.h, f.l, f.c)
            ru, rm, rl, rcol = ref.prime_bands(f.h, f.l, f.c)[:4]
            for a, b in ((u, ru), (m, rm), (l, rl), (pe.sma(f.c, 9), ref.sma(f.c, 9)), (pe.sma(f.c, 14), ref.sma(f.c, 14))):
                assert (np.isnan(a) == np.isnan(b)).all(), f"NaN pattern differs {s} {tf}"
                worst = max(worst, float(np.nanmax(np.abs(a - b))))
            assert (col == rcol).all(), f"colour differs {s} {tf}"
            n += f.n
    assert worst < 1e-9, worst
    return f"{n} bars, max abs diff {worst:.2e}, colours identical"


def test_resample_equals_tool(src="synthetic"):
    """60m/240m from 5m equal the tool's resample(), including on the raw broker JSON sample."""
    def compare(js, a5):
        for size in (60, 240):
            t, m = ref.resample(js, size, "ext"), pe.resample(a5, size)
            assert len(t) == len(m["c"])
            for k, c in (("high_price", "h"), ("low_price", "l"), ("close_price", "c")):
                assert np.allclose([float(b[k]) for b in t], m[c], rtol=0, atol=1e-12)
    n = 0
    if src == "synthetic" and os.path.exists(SAMPLE):
        for r in json.load(open(SAMPLE))["data"]["results"]:
            js = [b for b in r["bars"] if not b.get("interpolated") and ref.in_session(b["begins_at"])]
            d = pd.DataFrame(js).rename(columns=lambda c: c.replace("_price", "")).rename(columns={"begins_at": "ts_utc"})
            d["ts_utc"] = pd.to_datetime(d.ts_utc, utc=True)
            compare(js, pe.intraday_arrays(d, 5))
            n += len(js)
    store, syms, _, _ = world(src)
    d = store[syms[0]]["5minute"].iloc[-4000:]
    js = [{"begins_at": t.isoformat(), "high_price": h, "low_price": l, "close_price": c}
          for t, h, l, c in zip(d.ts_utc, d.high, d.low, d.close)]
    compare([b for b in js if ref.in_session(b["begins_at"])], pe.intraday_arrays(d, 5))
    return f"{n + len(js)} 5m bars"


def test_truncation(src="synthetic"):
    """Dropping every bar not finished at T leaves all events and features up to T unchanged."""
    return check_both(src, lambda d, late: d[~late].reset_index(drop=True), True, 3, 11)


def test_perturbation(src="synthetic"):
    """Randomising every price and volume after T changes no feature up to T, and changes every open outcome."""
    rng = np.random.default_rng(5)

    def change(d, late):
        d = d.copy()
        for c in ("open", "high", "low", "close"):
            d[c] = d[c].astype(float) * np.where(late, np.exp(rng.normal(0, 0.3, len(d))), 1)
        d["volume"] = np.where(late, rng.integers(1, 10**6, len(d)), d["volume"])
        return d
    return check_both(src, change, False, 3, 12)


def test_tests_catch_lookahead(src="synthetic"):
    """Control: joining on bar START instead of END (a deliberate leak) must make the truncation test fail."""
    good = pe.asof
    pe.asof = lambda f, T: np.searchsorted(f.start, T, side="left") - 1
    saved = dict(_cache)
    _cache.clear()
    try:
        test_truncation(src)
    except AssertionError as e:
        return f"leak caught: {str(e)[:90]}"
    finally:
        pe.asof = good
        _cache.clear()
        _cache.update(saved)
    raise AssertionError("a deliberate lookahead leak was not detected")


def test_features_against_reference(src="synthetic"):
    """Higher-timeframe features of sampled events, rebuilt one by one with the reference tool from bars ended by T."""
    store, syms, full, _ = world(src)
    rng = np.random.default_rng(3)
    n = 0
    for sym in syms[:2]:
        e = full[sym]["cross"]
        e = e[e.tf240m_mid.notna()]
        for _, r in e.iloc[sorted(rng.choice(len(e), min(5, len(e)), replace=False))].iterrows():
            T = r.event_t
            raw = store[sym]
            mk = lambda iv, sess=True: [b for b in (dict(begins_at=t.isoformat(), open_price=o, high_price=h, low_price=l, close_price=c)
                 for t, o, h, l, c in raw[iv].loc[bar_end(raw[iv], iv) <= T, ["ts_utc", "open", "high", "low", "close"]].itertuples(index=False))
                 if ref.in_session(b["begins_at"])]
            start = lambda b: (lambda x: x[0].toordinal() * 1440 + x[1])(ref.et_time(b["begins_at"]))
            b5 = mk("5minute")
            h60 = [b for b in ref.resample(b5, 60, "ext") if (start(b) // 60) * 60 + 60 <= T]
            first = start(b5[0]) // 60 * 60
            hrs = [b for b in mk("hour") if start(b) <= first]
            h60 = hrs + [b for b in h60 if not hrs or start(b) // 60 * 60 > start(hrs[-1])]
            h240 = ref.resample(h60, 240, "ext")
            lab = start(h240[-1])
            if lab // 1440 * 1440 + 240 + ((lab % 1440 - 240) // 240 + 1) * 240 > T:
                h240 = h240[:-1]
            sets = {"tf60m": h60, "tf240m": h240}
            if r.tf == "1m":
                sets["tf5m"] = b5
            for pre, bars in sets.items():
                h, l, c = (np.array([float(b[k]) for b in bars]) for k in ("high_price", "low_price", "close_price"))
                up, mid, lo, col = ref.prime_bands(h, l, c)[:4]
                s9, live = c[-9:].mean(), (c[-8:].sum() + r.px) / 9
                exp = {"upper": up[-1], "mid": mid[-1], "lower": lo[-1], "sma9_closed": s9, "sma9_live": live,
                       "side_closed": np.sign(s9 - mid[-1]), "side_live": np.sign(live - mid[-1]),
                       "px_dist_closed": (c[-1] - mid[-1]) / (up[-1] - mid[-1]), "px_dist_live": (r.px - mid[-1]) / (up[-1] - mid[-1]),
                       "mid_slope5_bps": (mid[-1] / mid[-6] - 1) * 1e4}
                for k, v in exp.items():
                    assert np.isclose(r[f"{pre}_{k}"], v, rtol=1e-9, atol=1e-9), f"{sym} {T} {pre}_{k}: {r[f'{pre}_{k}']} vs {v}"
                assert r[f"{pre}_colour"] == col[-1]
                n += 1
    assert n >= 10, n
    return f"{n} event-timeframe states rebuilt with the reference tool"


def test_entries_and_outcomes(src="synthetic"):
    """Entry, returns, 09:30 exit, MFE/MAE, ride exit, VWAP and prior close recomputed naively from the raw files."""
    store, syms, full, _ = world(src)
    rng = np.random.default_rng(4)
    n = no_entry = 0
    for sym in syms:
        day = store[sym]["day"]
        dd = np.array([t.toordinal() for t in pd.DatetimeIndex(day.ts_utc).date])
        for iv, tf in (("minute", "1m"), ("5minute", "5m")):
            d = store[sym][iv].copy()
            d["s"] = pe.et_abs(d.ts_utc)
            d = d[(d.s % 1440 >= 240) & (d.s % 1440 < 1200)]
            d["e"] = d.s + SIZE[iv]
            ev = full[sym]["cross"].query("tf == @tf")
            tail = ev[ev.et_time >= "15:50"].index[:10]
            idx = list(rng.choice(ev.index, min(40, len(ev)), replace=False)) + list(tail) + list(ev.index[ev.early_close][-10:])
            for _, r in ev.loc[idx].iterrows():
                D, T, sg = r.event_t // 1440 * 1440, r.event_t, r.direction
                close = ref.close_minute(pd.Timestamp(r.date).date())
                cap = D + close - 5
                td = d[(d.s >= D) & (d.s < D + 1440)]
                assert T <= cap
                known = td[td.e <= T]
                if not np.isnan(r.vwap) and tf == "5m":
                    tp = (known.high + known.low + known.close) / 3
                    assert np.isclose(r.vwap, (tp * known.volume).sum() / known.volume.sum())
                assert np.isclose(r.prior_close, day.close.to_numpy()[dd < D // 1440][-1])
                after = td[(td.s >= T) & (td.s < D + close)]
                if not len(after):
                    assert np.isnan(r.entry_price) and np.isnan(r.ret_5m) and np.isnan(r.ret_to1555) and np.isnan(r.ret_ride)
                    no_entry += 1
                    continue
                E, px = after.s.iloc[0], after.open.iloc[0]
                assert r.entry_price == px
                for h in pe.E1_H + [None]:
                    lim = cap if h is None else min(E + h, cap)
                    w = after[after.e <= lim]
                    nm = "to1555" if h is None else f"{h}m"
                    if h:
                        assert r[f"truncated_{nm}"] == (E + h > cap)
                    if not len(w):
                        assert np.isnan(r[f"ret_{nm}"])
                        continue
                    assert np.isclose(r[f"ret_{nm}"], sg * (w.close.iloc[-1] / px - 1) * 1e4), (nm, r.event_ts_utc)
                    assert r[f"elapsed_{nm}"] == w.e.iloc[-1] - E
                    if h == 60:
                        hi, lo = (w.high.max() / px - 1) * 1e4, (w.low.min() / px - 1) * 1e4
                        assert np.isclose(r.mfe_60m, hi if sg > 0 else -lo) and np.isclose(r.mae_60m, lo if sg > 0 else -hi)
                o = td[(td.s >= D + 570) & (td.s < D + 575)]
                if E < D + 570 and len(o):
                    assert np.isclose(r.ret_to0930, sg * (o.open.iloc[0] / px - 1) * 1e4)
                else:
                    assert np.isnan(r.ret_to0930)
                # ride: walk bars forward until the SMA is on the other side having crossed
                f = full[sym]["frames"][tf]
                i = np.searchsorted(f.end, T) + 1
                if E < cap:
                    while i < f.n and not ((f.sma9[i] - f.mid[i]) * sg < 0 and (f.sma9[i - 1] - f.mid[i - 1]) * sg >= 0):
                        i += 1
                    nxt = td[td.s >= f.end[i]] if i < f.n else td.iloc[:0]
                    if len(nxt) and nxt.s.iloc[0] < cap:
                        xp, xt = nxt.open.iloc[0], nxt.s.iloc[0]
                    else:
                        w = after[after.e <= cap]
                        xp, xt = (w.close.iloc[-1], w.e.iloc[-1]) if len(w) else (np.nan, np.nan)
                    assert np.isclose(r.ret_ride, sg * (xp / px - 1) * 1e4, equal_nan=True)
                    assert np.isclose(r.ride_minutes, xt - E, equal_nan=True)
                n += 1
    return f"{n} events recomputed, {no_entry} without an entry bar"


def test_event_rules(src="synthetic"):
    """Every cross found by a plain loop with warm-up and session limits; labels, gap flag, chop counts agree."""
    _, syms, full, _ = world(src)
    n = 0
    for sym in syms:
        for tf in ("1m", "5m"):
            f, ev = full[sym]["frames"][tf], full[sym]["cross"].query("tf == @tf").set_index("event_t")
            exp, allT, lasti = {}, [], None
            for i in range(pe.WARM, f.n):  # first bar with a valid band is index WARM-1; a cross needs the one before
                a, m, pa, pm = f.sma9[i], f.mid[i], f.sma9[i - 1], f.mid[i - 1]
                d = 1 if a > m and pa <= pm else -1 if a < m and pa >= pm else 0
                if d:
                    T = f.end[i]
                    if T % 1440 <= f.close_mod[i] - 5:
                        exp[T] = (d, f.day[i - 1] != f.day[i], sum(T - 60 < t < T for t in allT[-80:]), i - lasti if lasti else np.nan)
                    allT.append(T)
                    lasti = i
            assert set(exp) == set(ev.index), (sym, tf)
            for T, (d, gap, k, since) in exp.items():
                r = ev.loc[T]
                assert r.direction == d and r.overnight_gap_cross == gap and r.crosses_last_60m == k
                assert np.isclose(r.bars_since_prev_cross, since, equal_nan=True)
                m = T % 1440
                assert r.session == ("pre" if m < 570 else "open" if m < 600 else "morning" if m < 690 else "midday" if m < 840 else "afternoon")
                n += 1
    return f"{n} crosses match"


def test_outside_events(src="synthetic"):
    """Outside-band episodes and higher-timeframe outcomes recomputed with a plain loop."""
    _, syms, full, ctx = world(src)
    n = 0
    for sym in syms:
        for tf in pe.TFS:
            f = full[sym]["frames"][tf]
            out = full[sym]["outside"].query("tf == @tf")
            for target, x in (("price", f.c), ("sma9", f.sma9)):
                st = [0 if np.isnan(u) else 1 if v > u else -1 if v < l else 0 for v, u, l in zip(x, f.up, f.lo)]
                ev = out[out.target == target].set_index("event_t")
                exp = [i for i in range(pe.WARM, f.n) if st[i] and st[i] != st[i - 1] and
                       (f.end[i] % 1440 <= f.close_mod[i] - 5 if tf in pe.E2_H else f.src5[i]) and f.end[i] <= ctx.asof["1m" if tf == "1m" else "5m"]]
                assert [f.end[i] for i in exp] == sorted(ev.index), (sym, tf, target, len(exp), len(ev))
                for i in exp[:: max(1, len(exp) // 30)]:
                    r, s = ev.loc[f.end[i]], st[i]
                    assert r.direction == s
                    j = next((j for j in range(i + 1, f.n) if st[j] != s), None)
                    assert np.isclose(r.bars_to_reentry, np.nan if j is None else j - i, equal_nan=True)
                    j = next((j for j in range(i + 1, f.n) if (f.l[j] <= f.mid[j] if s > 0 else f.h[j] >= f.mid[j])), None)
                    assert np.isclose(r.bars_to_mid_price, np.nan if j is None else j - i, equal_nan=True)
                    if tf in pe.E2_B:
                        for b in pe.E2_B[tf]:
                            v = s * (f.c[i + b] / f.o[i + 1] - 1) * 1e4 if i + b < f.n and f.end[i + b] <= ctx.asof["5m"] else np.nan
                            assert np.isclose(r[f"ret_b{b}"], v, equal_nan=True)
                        f5 = full[sym]["frames"]["5m"]
                        if i + 1 < f.n:
                            reg = (f5.start % 1440 >= 570) & (f5.end % 1440 <= f5.close_mod) & (f5.day * 1440 + f5.close_mod > f.start[i + 1])
                            if reg.any():
                                D = f5.day[reg][0]
                                v = s * (f5.c[reg & (f5.day == D)][-1] / f.o[i + 1] - 1) * 1e4
                                assert np.isclose(r.ret_next_regclose, v, equal_nan=True)
                    n += 1
    return f"{n} episodes match"


def test_reentry_events(src="synthetic"):
    """Re-entries, episode length, excursion, midline / re-exit flags and returns recomputed with a plain loop."""
    _, syms, full, ctx = world(src)
    n = 0
    for sym in syms:
        for tf in pe.TFS:
            f, tab = full[sym]["frames"][tf], full[sym]["reentry"].query("tf == @tf")
            cut = ctx.asof["1m" if tf == "1m" else "5m"]
            hz = [f"{h}m" for h in pe.E2_H[tf]] if tf in pe.E2_H else [f"b{b}" for b in pe.E2_B[tf]]
            for target, x in (("price", f.c), ("sma9", f.sma9)):
                st = [None if np.isnan(u) else 1 if v > u else -1 if v < l else 0 for v, u, l in zip(x, f.up, f.lo)]
                exp = [i for i in range(pe.WARM, f.n) if st[i - 1] in (1, -1) and st[i] != st[i - 1] and f.end[i] <= cut and
                       (f.end[i] % 1440 <= f.close_mod[i] - 5 if tf in pe.E2_H else f.src5[i])]
                ev = tab[tab.target == target].set_index("event_t")
                assert [f.end[i] for i in exp] == sorted(ev.index), (sym, tf, target)
                for i in exp[:: max(1, len(exp) // 30)]:
                    r, sd = ev.loc[f.end[i]], st[i - 1]
                    assert r.side == ("upper" if sd > 0 else "lower") and r.direction == -sd
                    s = i - 1
                    while st[s - 1] == sd:
                        s -= 1
                    assert r.ep_bars == i - s and r.ep_left_censored == (st[s - 1] is None)
                    ex = max(((x[j] - f.up[j]) if sd > 0 else (f.lo[j] - x[j])) / (f.up[j] - f.mid[j]) for j in range(s, i))
                    assert np.isclose(r.ep_max_excursion_hb, ex) and ex > 0
                    if not np.isnan(r.sma200_1h_closed):
                        assert r.right_side_sma200 == float((r.px > r.sma200_1h_closed) == (sd > 0))
                        assert r.right_side_sma200_trade == float((r.px > r.sma200_1h_closed) == (sd < 0))
                    for h in hz:
                        if tf in pe.E2_H:
                            cap = f.day[i] * 1440 + f.close_mod[i] - 5
                            lim = min(f.start[i + 1] + int(h[:-1]), cap) if i + 1 < f.n and f.day[i + 1] == f.day[i] else -1
                            w = [j for j in range(i + 1, min(i + 200, f.n)) if f.end[j] <= lim]
                        else:
                            b = int(h[1:])
                            w = list(range(i + 1, i + b + 1)) if i + b < f.n and f.end[i + b] <= cut else []
                        if not w:
                            assert np.isnan(r[f"ret_{h}"]) and np.isnan(r[f"reexit_within_{h}"])
                            continue
                        assert np.isclose(r[f"ret_{h}"], -sd * (f.c[w[-1]] / f.o[i + 1] - 1) * 1e4)
                        assert r[f"reached_mid_within_{h}"] == float(any((f.l[j] <= f.mid[j]) if sd > 0 else (f.h[j] >= f.mid[j]) for j in w))
                        assert r[f"reexit_within_{h}"] == float(any(st[j] == sd for j in w))
                        if h == "b4":
                            hi, lo = max(f.h[j] for j in w), min(f.l[j] for j in w)
                            assert np.isclose(r.mfe_b4, ((f.o[i + 1] / f.o[i + 1] - lo / f.o[i + 1]) if sd > 0 else (hi / f.o[i + 1] - 1)) * 1e4)
                    n += 1
    return f"{n} re-entries match"


def test_added_cross_features(src="synthetic"):
    """SMA 200 (from raw bars via the tool's resample), right side, recent-outside, ordinals, previous ride, clean flags."""
    store, syms, full, _ = world(src)
    rng = np.random.default_rng(9)
    n = rides = 0
    for sym in syms[:2]:
        d = store[sym]["5minute"]
        js = [{"begins_at": t.isoformat(), "high_price": h, "low_price": l, "close_price": c}
              for t, h, l, c in zip(d.ts_utc, d.high, d.low, d.close)]
        js = [b for b in js if ref.in_session(b["begins_at"])]
        h60 = ref.resample(js, 60, "ext")  # 5m-only series, so compare only where clean_60m is True
        t60 = np.array([(lambda x: x[0].toordinal() * 1440 + x[1] // 60 * 60 + 60)(ref.et_time(b["begins_at"])) for b in h60])
        c60 = np.array([float(b["close_price"]) for b in h60])
        for tf in ("1m", "5m"):
            f, ev = full[sym]["frames"][tf], full[sym]["cross"].query("tf == @tf").reset_index(drop=True)
            for j in sorted(rng.choice(len(ev), min(60, len(ev)), replace=False)):
                r = ev.loc[j]
                i = int(np.searchsorted(f.end, r.event_t))
                k = int((t60 <= r.event_t).sum())
                f60 = full[sym]["frames"]["60m"]
                assert r.clean_60m == bool((f60.src5[f60.end <= r.event_t][-pe.WARM:]).all() and (f60.end <= r.event_t).sum() >= pe.WARM)
                if r.clean_60m:
                    v, v5 = c60[k - 200:k].mean(), c60[k - 205:k - 5].mean()
                    assert np.isclose(r.sma200_1h_closed, v)
                    assert r.px_vs_sma200_1h == ("above" if r.px > v else "below") and r.sma200_1h_slope == ("up" if v > v5 else "down")
                    assert r.right_side_sma200 == float((r.px > v) == (r.direction > 0))
                    assert np.isclose(r.sma200_1h_dist_atr, (r.px / v - 1) * 100 / r.atr20_pct)
                    assert r.sma9_60m_vs_sma200_1h == ("above" if c60[k - 9:k].mean() > v else "below")
                for w in (20, 60):
                    seg = range(i - w + 1, i + 1)
                    for nm, x in (("px", f.c), ("sma9", f.sma9)):
                        u, l = any(x[a] > f.up[a] for a in seg if a >= 0), any(x[a] < f.lo[a] for a in seg if a >= 0)
                        got = r[f"{nm}_outside_side_last_{w}"]
                        assert got == ("both" if u and l else "upper" if u else "lower" if l else "none") or (pd.isna(got) and np.isnan(f.up[max(i - w + 1, 0)]))
                same = ev[(ev.date == r.date) & (ev.event_t <= r.event_t)]
                assert r.cross_n_today == len(same) and r.desc_crosses_today_total == (ev.date == r.date).sum()
                zs = {k: r[f"tf{k}_zone_px_closed"] for k in pe.HIGHER[tf]}
                for k, z in zs.items():
                    if isinstance(z, str):
                        s = {"above_upper": 1, "below_lower": -1}.get(z, 0)
                        assert r[f"htf_outside_dir_{k}"] == ("inside" if not s else "with" if s == r.direction else "against")
                if j and same.shape[0] > 1:
                    q = ev.loc[j - 1]
                    assert np.isclose(r.prev_ride_ret_bps, q.direction * (r.px / q.entry_price - 1) * 1e4)
                    assert r.min_since_prev_cross == r.event_t - q.event_t
                    if q.ride_exit == "opposite_cross":  # true ride = the marked one moved to this event's entry price
                        assert np.isclose(q.ret_ride, q.direction * (r.entry_price / q.entry_price - 1) * 1e4)
                    rides += 1
                n += 1
        cnt = full[sym]["counts"]
        for tf in ("1m", "5m"):
            g = cnt[cnt.tf == tf].set_index("date")
            e = full[sym]["cross"].query("tf == @tf").groupby("date").size().reindex(g.index, fill_value=0)
            assert (g.n_pre + g.n_regular == e).all()
    return f"{n} crosses, {rides} previous rides"


def scan_module():
    """The live scan, with its slow prime_bands swapped for the engine's (proved equal in test_bands_equal_reference)."""
    spec = importlib.util.spec_from_file_location("pb_pr3", SCAN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.prime_bands = lambda h, l, c, length=50, sd=3: (*pe.bands(h, l, c, length, sd)[:3], None, None, None, None)
    return m


def scan_state(m, store_js, sym, T):
    """What the live scan prints when run at T: {trigger: +1 / -1} for rows FIRED on the newest bar, and its series."""
    series = {(sym, iv): js[:np.searchsorted(e, T, side="right")] for iv, (js, e) in store_js.items()}
    # live, the broker also returns the 5m bar still forming: build it from the 1m bars ended by T
    done = store_js["5minute"][1]
    done = done[done <= T][-1]
    form = [b for b, e in zip(series[(sym, "minute")][-5:], store_js["minute"][1][:len(series[(sym, "minute")])][-5:]) if e - 1 >= T - T % 5 >= done]
    if form and T % 5:
        t0 = pd.Timestamp(form[0]["begins_at"]).floor("5min").isoformat()
        series[(sym, "5minute")] = series[(sym, "5minute")] + [{"begins_at": t0, "open_price": form[0]["open_price"], "close_price": form[-1]["close_price"],
                                    "high_price": max(b["high_price"] for b in form), "low_price": min(b["low_price"] for b in form)}]
    a = argparse.Namespace(length=50, sd=3, ma=9, ma_type="sma", session="ext", within=6)
    rows, skipped = m.scan_rows(series, a)
    return {r["trigger"]: (1 if r["side"] == "LONG" else -1) for r in rows if r["status"] == "FIRED" and r["bars_ago"] == 0}, skipped, series


def scan_js(raw):
    out = {}
    for iv in ("minute", "5minute", "hour"):
        d = raw[iv]
        e = bar_end(d, iv)
        keep = (e - SIZE[iv]) % 1440 // 240 >= 1
        keep &= (e - SIZE[iv]) % 1440 < 1200
        js = [{"begins_at": t.isoformat(), "open_price": o, "high_price": h, "low_price": l, "close_price": c}
              for t, o, h, l, c in d.loc[keep, ["ts_utc", "open", "high", "low", "close"]].itertuples(index=False)]
        out[iv] = (js, e[keep])
    return out


def scan_compare(src, n, seed=21):
    """Counts comparing the scan at T with the table, over n sampled events per trigger and symbol."""
    m = scan_module()
    store, syms, full, _ = world(src)
    rng = np.random.default_rng(seed)
    c = dict(events=0, reentry_equal=0, compared=0, live_differs=0, closed_differs=0, fired=0, boundary_live=0)
    for sym in syms:
        js = scan_js(store[sym])
        for tf, iv in (("1m", "minute"), ("5m", "5minute")):
            ev = full[sym]["setup"].query("tf == @tf")
            for j in rng.choice(ev.index, min(n, len(ev)), replace=False):
                r = ev.loc[j]
                fired, skipped, series = scan_state(m, js, sym, int(r.event_t))
                b = series[(sym, iv)]
                h, l, cl = (np.array([x[k] for x in b]) for k in ("high_price", "low_price", "close_price"))
                up, _, lo = pe.bands(h, l, cl)[:3]
                ago, outside = m.reentry(m.sma(cl, 9), up, lo, int(r.direction))
                c["events"] += 1
                c["reentry_equal"] += ago == 0 and (outside == r.ep_bars or r.ep_left_censored)
                if r.agree_state is None or pd.isna(r.agree_state) or any(tf in q for q in skipped):
                    continue
                now = fired.get(tf) == r.direction
                c["compared"] += 1
                c["fired"] += now
                c["live_differs"] += now != (r.agree_state_live == "both_with")
                c["closed_differs"] += now != (r.agree_state == "both_with")
    return c


def test_trigger_matches_live_scan(src="synthetic"):
    """The PR 3 scan run on bars ended by T: reentry() reports bars_ago 0 and the same bars outside for EVERY event, and
    FIRED in the event's direction whenever agree_state_live says both_with (it uses the forming larger bar)."""
    if not os.path.exists(SCAN):
        return "skipped: scan file not present"
    c = scan_compare(src, 25)
    assert c["reentry_equal"] == c["events"], c
    assert c["live_differs"] <= 0.04 * c["compared"], c
    assert c["fired"] > 0
    return str(c)


def test_setup_trigger_and_agreement(src="synthetic"):
    """Every trigger, agreement state, episode fact and first_today / minutes-since rebuilt with a plain loop."""
    _, syms, full, _ = world(src)
    n = 0
    for sym in syms:
        fr = full[sym]["frames"]
        for tf in ("1m", "5m"):
            f, ev = fr[tf], full[sym]["setup"].query("tf == @tf").set_index("event_t")
            seen, prev, exp = set(), {}, []
            for i in range(pe.WARM, f.n):
                d = 1 if f.sma9[i - 1] < f.lo[i - 1] and f.sma9[i] >= f.lo[i] else -1 if f.sma9[i - 1] > f.up[i - 1] and f.sma9[i] <= f.up[i] else 0
                if not d:
                    continue
                T, last = f.end[i], prev.get(d)
                prev[d] = T
                if T % 1440 > f.close_mod[i] - 5:
                    continue
                exp.append(T)
                r = ev.loc[T]
                assert r.direction == d
                s = []
                for k in pe.SETUP_TFS[tf]:
                    g = fr[k]
                    j = int(np.count_nonzero(g.end <= T)) - 1
                    s.append(0 if j < 0 or np.isnan(g.mid[j]) else 1 if g.sma9[j] > g.mid[j] else -1)
                state = None if 0 in s else "both_with" if s == [d, d] else "both_against" if s == [-d, -d] else "mixed"
                assert (r.agree_state == state) or (state is None and pd.isna(r.agree_state)), (T, s, r.agree_state)
                assert r.is_strategy == (state == "both_with")
                if state == "both_with":
                    assert r.first_today == float((T // 1440, d) not in seen)
                    seen.add((T // 1440, d))
                else:
                    assert np.isnan(r.first_today)
                assert np.isclose(r.min_since_prev_same_dir, np.nan if last is None else T - last, equal_nan=True)
                a = i - 1
                while a > pe.WARM - 1 and ((f.sma9[a - 1] < f.lo[a - 1]) if d > 0 else (f.sma9[a - 1] > f.up[a - 1])):
                    a -= 1
                assert r.ep_bars == i - a and r.ep_low == min(f.l[a:i]) and r.ep_high == max(f.h[a:i])
                assert r.ep_overnight == (f.day[a] != f.day[i])
                k = 0
                while (f.c[i - k] >= f.lo[i - k]) if d > 0 else (f.c[i - k] <= f.up[i - k]):
                    k += 1
                    if np.isnan(f.up[i - k]):
                        break
                if not np.isnan(f.up[i - k]):
                    assert r.px_reentry_lead_bars == max(k - 1, 0) and r.px_inside_at_trigger == (k > 0)
                n += 1
            assert exp == sorted(ev.index)
    return f"{n} setups match"


def naive_exit(f, i, e, x, d, stop, rule):
    """Bar-by-bar walk of one exit rule in plain prices. Returns (price, reason, gap)."""
    E, R = f.o[e], d * (f.o[e] - stop)
    far = f.up if d > 0 else f.lo
    near = f.lo if d > 0 else f.up
    sl, moved, was_over = stop, False, d * (f.sma9[i] - f.mid[i]) > 0
    pending = None
    for k in range(e, x + 1):
        if pending:
            return f.o[k], pending, False
        tgt = {"mid": f.mid[k - 1], "mid_epi": f.mid[k - 1], "band": far[k - 1], "trail": far[k - 1], "r2": E + d * 2 * R}.get(rule)
        if k == e and tgt is not None and d * (E - tgt) >= 0:
            return E, "no_room", False
        worst, best = (f.l[k], f.h[k]) if d > 0 else (f.h[k], f.l[k])
        if rule != "mid" and d * (worst - sl) <= 0:
            why = "breakeven" if moved else "stop"
            return (f.o[k], why, True) if d * (f.o[k] - sl) < 0 else (sl, why, False)
        if tgt is not None and d * (best - tgt) >= 0:
            return (f.o[k] if d * (f.o[k] - tgt) >= 0 else tgt), "target", False
        if rule == "mid" and d * (f.c[k] - near[k]) < 0:
            pending = "stop"
        if rule == "trail" and not moved and d * (best - f.mid[k - 1]) >= 0:
            sl, moved = E, True
        if rule == "sma_mid_cross":
            v = d * (f.sma9[k] - f.mid[k])
            if was_over and v < 0:
                pending = "sma_cross"
            was_over = was_over or v > 0
    return f.c[x], pending or "close", False


def test_exit_rules(src="synthetic"):
    """All six exit rules and the 1R/2R/3R flags for 200 events per symbol set, walked bar by bar; late entries too."""
    _, syms, full, _ = world(src)
    rng = np.random.default_rng(8)
    n = 0
    seen = {}
    for sym in syms:
        for tf in ("1m", "5m"):
            f, ev = full[sym]["frames"][tf], full[sym]["setup"].query("tf == @tf")
            for j in rng.choice(ev.index, min(60, len(ev)), replace=False):
                r = ev.loc[j]
                d, i = int(r.direction), int(np.searchsorted(f.end, r.event_t))
                cap = f.day[i] * 1440 + f.close_mod[i] - 5
                e = i + 1
                ok = [k for k in range(e, min(e + 800, f.n)) if f.day[k] == f.day[i] and f.end[k] <= cap]
                a14 = ref.atr(f.h[:i + 1], f.l[:i + 1], f.c[:i + 1], 14)[-1]
                stop = r.ep_low - .1 * a14 if d > 0 else r.ep_high + .1 * a14
                assert np.isclose(r.entry_stop_price, stop)
                if not ok:
                    assert np.isnan(r.ret_mid) and np.isnan(r.ret_trail)
                    continue
                E = f.o[e]
                risk = d * (E - stop) / E * 1e4
                assert np.isclose(r.entry_risk_bps, risk)
                for rule in pe.EXIT_RULES:
                    if (rule != "mid" and risk <= 0) or (rule == "r2" and risk < 2):
                        assert np.isnan(r[f"ret_{rule}"])
                        continue
                    p, why, gap = naive_exit(f, i, e, ok[-1], d, stop, rule)
                    assert np.isclose(r[f"ret_{rule}"], d * (p / E - 1) * 1e4), (sym, tf, rule, r.event_ts_utc, why, r[f"exit_reason_{rule}"])
                    assert r[f"exit_reason_{rule}"] == why and r[f"gap_exit_{rule}"] == gap, (rule, why)
                    assert 0 <= r[f"exit_minutes_{rule}"] <= cap - f.start[e]
                    if risk >= 2:
                        assert np.isclose(r[f"R_{rule}"], d * (p / E - 1) * 1e4 / risk)
                    else:
                        assert np.isnan(r[f"R_{rule}"])
                    seen[rule, why] = seen.get((rule, why), 0) + 1
                if risk >= 2:
                    for m in (1, 2, 3):
                        got = 0.0
                        for k in ok:
                            if d * ((f.l[k] if d > 0 else f.h[k]) - stop) <= 0:
                                break
                            if d * ((f.h[k] if d > 0 else f.l[k]) - (E + d * m * (d * (E - stop)))) >= 0:
                                got = 1.0
                                break
                        assert r[f"r_reached_{m}"] == got
                for late in (3, 6, 12):
                    q = i + late
                    w = [k for k in range(q, min(q + 40, f.n)) if f.day[k] == f.day[i] and f.end[k] <= min(f.start[q] + 30, cap)] if q < f.n and f.day[q] == f.day[i] else []
                    v = d * (f.c[w[-1]] / f.o[q] - 1) * 1e4 if w else np.nan
                    assert np.isclose(r[f"ret_late{late}_30m"], v, equal_nan=True)
                n += 1
    assert len(seen) >= 15, seen
    return f"{n} events x 6 rules, {len(seen)} rule-reason combinations seen"


def test_setup_strength_and_liquidity(src="synthetic"):
    """is_weak and trend age against the live scan's behaviour(); liquidity and the agreement baseline rebuilt from raw bars."""
    store, syms, full, _ = world(src)
    rng = np.random.default_rng(6)
    n = 0
    if os.path.exists(SCAN):
        m = scan_module()
        for sym in syms[:2]:
            for tf in ("1m", "5m"):
                ev = full[sym]["setup"].query("tf == @tf")
                for j in rng.choice(ev.index, min(25, len(ev)), replace=False):
                    r = ev.loc[j]
                    for q in "ab":
                        g = full[sym]["frames"][r[f"{q}_tf"]]
                        k = int(np.count_nonzero(g.end <= r.event_t))
                        if np.isnan(r[f"{q}_age_bars"]) or k - r[f"{q}_age_bars"] < pe.WARM + 5:
                            continue
                        h, l, c = g.h[:k], g.l[:k], g.c[:k]
                        up, mid, lo = pe.bands(h, l, c)[:3]
                        zu, _, zl = pe.bands(h, l, c, sd=2)[:3]
                        b = m.behaviour(h, l, c, up, mid, lo, ref.sma(c, 9), zu, zl)
                        if abs(b["ma_zone_reach"] - .5) < .006:
                            continue  # the scan rounds reach to 2 decimals
                        assert r[f"{q}_weak"] == float(m.is_weak(b)) and r[f"{q}_age_bars"] == b["bars"] - 1, (sym, tf, q)
                        assert r[f"{q}_price_agrees"] == float(r.direction * (c[-1] - mid[-1]) > 0)
                        n += 1
    sym = syms[0]
    d = store[sym]["minute"]
    t = pe.et_abs(d.ts_utc)
    cl = np.array([ref.close_minute(pd.Timestamp.fromordinal(int(x)).date()) for x in t // 1440])
    reg = (t % 1440 >= 570) & (t % 1440 < cl)
    v = pd.Series((d.close * d.volume).to_numpy()[reg], index=t[reg])
    e = full[sym]["setup"].query("tf == '1m'").drop_duplicates("date")
    for _, r in e.iterrows():
        D = r.event_t // 1440
        days = sorted(set(x for x in v.index // 1440 if x < D))[-5:]
        assert r.liq_sessions == len(days)
        if days:
            mins = [x * 1440 + k for x in days for k in range(570, ref.close_minute(pd.Timestamp.fromordinal(int(x)).date()))]
            assert np.isclose(r.liq_dollar_vol_1m, v.reindex(mins).fillna(0).median())
    # baseline: one symbol, 5m trigger, 30 minutes, plain loop over the last 1,500 bars' dates
    fr, a = full[sym]["frames"], full[sym]["agree"].query("tf == '5m' and horizon == '30m'")
    f, tot = fr["5m"], {}
    d0 = f.day[-1500] + 1
    for i in np.flatnonzero(f.day >= d0):
        T, cap = f.end[i], f.day[i] * 1440 + f.close_mod[i] - 5
        if T > cap or i + 1 >= f.n or f.day[i + 1] != f.day[i]:
            continue
        s = [np.sign(g.sma9[k] - g.mid[k]) for g in (fr["30m"], fr["240m"]) for k in [int(np.searchsorted(g.end, T, side="right")) - 1]]
        w = [k for k in range(i + 1, min(i + 8, f.n)) if f.end[k] <= min(f.start[i + 1] + 30, cap)]
        if s[0] == s[1] != 0 and w:
            key = (pd.Timestamp.fromordinal(int(f.day[i])).strftime("%Y-%m-%d"), int(s[0]))
            x = tot.setdefault(key, [0.0, 0])
            x[0] += s[0] * (f.c[w[-1]] / f.o[i + 1] - 1) * 1e4
            x[1] += 1
    g = a[a.date >= pd.Timestamp.fromordinal(int(d0)).strftime("%Y-%m-%d")].groupby(["date", "agree_dir"])[["sum_bps", "n"]].sum()
    assert set(g.index) == set(tot) and all(np.isclose(g.loc[k, "sum_bps"], x[0]) and g.loc[k, "n"] == x[1] for k, x in tot.items())
    return f"{n} larger-timeframe legs match behaviour() / is_weak(); {len(e)} liquidity days; {len(tot)} baseline day-directions"


def test_theory_uses_prior_days(src="synthetic"):
    """Theory score rebuilt by hand from closes dated strictly before the event date; market theory and tape too."""
    store, syms, full, _ = world(src)
    cl = {k: pd.Series(store[k]["day"].close.to_numpy(float), index=[t.toordinal() for t in pd.DatetimeIndex(store[k]["day"].ts_utc).date]) for k in pe.CONTEXT}
    q5 = store["QQQ"]["5minute"]
    e = full[syms[0]]["cross"].drop_duplicates("date")
    for _, r in e.iterrows():
        D = r.event_t // 1440
        c = {k: v[v.index < D] for k, v in cl.items()}
        m = lambda x, back=0: x.iloc[len(x) - 20 - back: len(x) - back].mean()
        ratio = c["XLK"] / c["SPY"]
        sc = int(c["QQQ"].iloc[-1] > m(c["QQQ"])) + int(m(c["QQQ"]) > m(c["QQQ"], 5)) + int(ratio.iloc[-1] > m(ratio)) + int(c["SMH"].iloc[-1] > m(c["SMH"]))
        assert r.tech_theory_score == sc
        assert r.tech_theory == ("bullish" if sc >= 3 else "neutral" if sc == 2 else "bearish")
        assert r.market_theory == float(c["SPY"].iloc[-1] > m(c["SPY"]) and m(c["SPY"]) > m(c["SPY"], 5))
        if r.tf == "5m" and r.date < str(store["QQQ"]["minute"].ts_utc.iloc[0].date()):
            s = pe.et_abs(q5.ts_utc)
            k = q5[(s >= D * 1440 + 240) & (s + 5 <= r.event_t)]
            if len(k):
                vw = ((k.high + k.low + k.close) / 3 * k.volume).sum() / k.volume.sum()
                p, pc = k.close.iloc[-1], c["QQQ"].iloc[-1]
                assert r.tape == ("up" if p > pc and p > vw else "down" if p < pc and p < vw else "mixed")
    return f"{len(e)} dates"


def test_no_entry_bar(src="synthetic"):
    """If no signal-timeframe bar starts between T and the regular close (16:00, or 13:00 early), there is no outcome."""
    store, syms, full, ctx = world(src)
    sym, n = syms[0], 0
    e = full[sym]["cross"].query("tf == '5m'")
    picks = [e[~e.early_close].iloc[-3], e[~e.early_close].iloc[-20]] + ([e[e.early_close].iloc[-1]] if e.early_close.any() else [])
    for r in picks:
        T, D = r.event_t, r.event_t // 1440 * 1440
        d = store[sym]["5minute"]
        s = pe.et_abs(d.ts_utc)
        close = D + ref.close_minute(pd.Timestamp(r.date).date())
        gone = (s >= T) & (s < close)
        assert gone.any() and ((s >= close) & (s < D + 1200)).any(), "need post-close bars left in place for this check"
        x = pe.run_symbol(sym, {**store[sym], "5minute": d[~gone].reset_index(drop=True)}, ctx)["cross"]
        x = x[(x.tf == "5m") & (x.event_t == T)].iloc[0]
        cols = [c for c in x.index if c.startswith(("ret_", "retatr_", "elapsed_", "mfe", "mae", "ride_m")) or c == "entry_price"]
        assert x[cols].isna().all(), x[cols].dropna()
        assert not any(x[c] for c in x.index if c.startswith("truncated_"))
        n += 1
    return f"{n} events with the rest of the session removed: all outcomes NaN"


TESTS = [test_bands_equal_reference, test_resample_equals_tool, test_truncation, test_perturbation, test_tests_catch_lookahead,
         test_features_against_reference, test_entries_and_outcomes, test_no_entry_bar, test_event_rules, test_outside_events, test_reentry_events, test_added_cross_features, test_setup_trigger_and_agreement,
         test_trigger_matches_live_scan, test_exit_rules, test_setup_strength_and_liquidity, test_theory_uses_prior_days]
REAL_SYMS = ["NVDA", "XOM"]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars")
    ap.add_argument("--symbols", nargs="*", default=REAL_SYMS)
    a = ap.parse_args()
    REAL_SYMS = a.symbols
    fails = 0
    for src in ["synthetic"] + ([a.bars] if a.bars else []):
        for t in TESTS:
            try:
                print(f"PASS [{src}] {t.__name__}: {t(src)}", flush=True)
            except Exception as e:
                fails += 1
                print(f"FAIL [{src}] {t.__name__}: {type(e).__name__}: {e}", flush=True)
                traceback.print_exc()
    print("ALL PASS" if not fails else f"{fails} FAILED")
    sys.exit(bool(fails))
