"""Analyst 3: price / SMA 9 outside the Prime Bands, and re-entry. Research only.

    python3 analysis_3.py            # writes every table to $PB_OUT (default: project files tables/), prefix 3_
Tables that answer one question share ONE Benjamini-Hochberg family (all timeframes and targets together).
Order of tables = order of the questions in the brief. Q7 patterns were fixed from discovery columns only.
"""
import os
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pb_engine as pe  # noqa: E402
import pb_stats as ps  # noqa: E402

BARS = os.environ.get("PB_BARS", "/home/user/pb_data/bars")
OUT = os.environ.get("PB_OUT", "/mnt/project-files/prime-bands-backtest/tables/")
TFS, TARGETS = ["1m", "5m", "60m", "240m"], ["price", "sma9"]
HZ = {"1m": ["5m", "15m", "30m", "60m"], "5m": ["15m", "30m", "60m", "120m", "to1555"],
      "60m": ["b1", "b2", "b4", "b8"], "240m": ["b1", "b2", "b4"]}
MAIN = {"1m": ["30m", "60m"], "5m": ["30m", "60m", "120m"], "60m": ["b2", "b4"], "240m": ["b2"]}
FLAG = {"1m": "30m", "5m": "60m", "60m": "b4", "240m": "b4"}
_cache = {}


def ev(table, tf, target, clean=False):
    k = (table, tf, target, clean)
    if k not in _cache:
        d = ps.load(table, tf, target, clean_only=clean)
        d["mid_first"] = np.where(d.bars_to_mid_price.isna() & d.get("bars_to_reexit", pd.Series(np.nan, d.index)).isna(), np.nan,
                                  d.bars_to_mid_price.fillna(np.inf) < d.get("bars_to_reexit", pd.Series(np.nan, d.index)).fillna(np.inf))
        _cache[k] = d
    return _cache[k]


def save(t, name):
    os.makedirs(OUT, exist_ok=True)
    t.to_csv(os.path.join(OUT, f"3_{name}.csv"), index=False, float_format="%.5g")
    return t


def family(parts):
    """Concatenate tables of one question and redo BH / holds across all of them."""
    return ps._verdict(pd.concat([p for p in parts if len(p)], ignore_index=True))


# ------------------------------------------------------------- Q1 descriptive
def null_frame(f, rng):
    """Same bars with the sign of every bar's move flipped at random: keeps volatility and gaps, kills direction."""
    pc = np.r_[f.o[0], f.c[:-1]]
    c, h, l = (np.log(x / pc) for x in (f.c, f.h, f.l))
    s = rng.random(f.n) < 0.5
    c, h, l = np.where(s, -c, c), np.where(s, -l, h), np.where(s, -h, l)
    base = np.r_[0, np.cumsum(c)[:-1]]
    c, h, l = (f.o[0] * np.exp(base + x) for x in (c, h, l))
    up, mid, lo, _ = pe.bands(h, l, c)
    for x in (up, mid, lo):
        x[:pe.WARM - 1] = np.nan
    return SimpleNamespace(n=f.n, h=h, l=l, c=c, up=up, mid=mid, lo=lo, sma9=pe.sma(c, 9), end=f.end, day=f.day)


def describe(f, elig):
    rows = []
    for target, x in (("price", f.c), ("sma9", f.sma9)):
        ok = ~np.isnan(f.up) & ~np.isnan(x)
        st = np.where(ok, np.where(x > f.up, 1, np.where(x < f.lo, -1, 0)), 0)
        for sd, name in ((1, "upper"), (-1, "lower")):
            o = st == sd
            po = np.r_[False, o[:-1]]
            a = np.flatnonzero(o & ~po & elig & np.r_[False, ok[:-1]])
            re = pe.next_true(~o)
            a = a[re[a] < f.n]
            ln = re[a] - a
            exc = (x - f.up if sd > 0 else f.lo - x) / (f.up - f.mid)
            mx = np.array([exc[i:j].max() for i, j in zip(a, re[a])])
            r = np.flatnonzero(~o & po & ok & elig)
            m = pe.next_true((f.l <= f.mid) if sd > 0 else (f.h >= f.mid))[r]
            ms = pe.next_true((f.sma9 <= f.mid) if sd > 0 else (f.sma9 >= f.mid))[r]
            rx = pe.next_true(o)[r]
            known = np.minimum(m, rx) < f.n
            j = np.searchsorted(a_all := np.flatnonzero(o & ~po), r) - 1  # the episode that just ended
            eln, emx = (r - a_all[j]).astype(float), np.array([exc[p:q].max() for p, q in zip(a_all[j], r)])
            rows.append(dict(target=target, side=name, bars=int((ok & elig).sum()), out=int((o & elig).sum()), ln=ln, mx=mx,
                             mid=(m - r).astype(float), mids=(ms - r).astype(float), rx=(rx - r).astype(float),
                             mid_first=(m < rx)[known], eln=eln, emx=emx, rx12=(rx - r <= 12).astype(float), mf=(m < rx).astype(float),
                             mid12=(m - r <= 12).astype(float), pxd=np.abs(f.c - f.mid)[r] / (f.up - f.mid)[r]))
    return rows


def q1(n_null=5):
    real, null, state = [], [], []
    for s in pe.TECH + pe.CONTROL:
        fr = pe.build_frames(pe.load_raw(BARS, s))
        cut = min(fr["5m"].end[-1], 10**12)
        for tf in TFS:
            f = fr[tf]
            el = pe.eligible(f, cut)
            real += [dict(r, tf=tf) for r in describe(f, el)]
            for k in range(n_null):
                rng = np.random.default_rng([k, TFS.index(tf), (pe.TECH + pe.CONTROL).index(s)])
                null += [dict(r, tf=tf) for r in describe(null_frame(f, rng), el)]
            state.append(state_bars(s, tf, f, fr["5m"], el, cut))
    rows = []
    for src, data in (("real", real), ("random signs", null)):
        for tf in TFS:
            for target in TARGETS:
                for sd in ("upper", "lower"):
                    g = [r for r in data if (r["tf"], r["target"], r["side"]) == (tf, target, sd)]
                    cat = {k: np.concatenate([r[k] for r in g]) for k in ("ln", "mx", "mid", "mids", "rx", "mid_first", "pxd")}
                    q = lambda k, p: np.percentile(cat[k], p) if len(cat[k]) else np.nan
                    rows.append(dict(source=src, tf=tf, target=target, side=sd, bars=sum(r["bars"] for r in g),
                                     pct_time_outside=100 * sum(r["out"] for r in g) / sum(r["bars"] for r in g), episodes=len(cat["ln"]),
                                     len_mean=cat["ln"].mean(), len_p50=q("ln", 50), len_p75=q("ln", 75), len_p90=q("ln", 90),
                                     one_bar_pct=100 * (cat["ln"] == 1).mean(), exc_p50=q("mx", 50), exc_p75=q("mx", 75), exc_p90=q("mx", 90),
                                     re_to_mid_p25=q("mid", 25), re_to_mid_p50=q("mid", 50), re_to_mid_p75=q("mid", 75),
                                     re_to_sma9mid_p50=q("mids", 50), mid_within_20=100 * (cat["mid"] <= 20).mean(),
                                     reexit_within_5=100 * (cat["rx"] <= 5).mean(), reexit_within_20=100 * (cat["rx"] <= 20).mean(),
                                     mid_before_reexit_pct=100 * cat["mid_first"].mean(), price_dist_at_reentry_p50=q("pxd", 50)))
    save(pd.DataFrame(rows), "q1_descriptive")
    rows = []  # are the length / excursion effects on the RATES there in random data too?
    for src, data in (("real", real), ("random signs", null)):
        for tf in TFS:
            for target in TARGETS:
                g = [r for r in data if (r["tf"], r["target"]) == (tf, target)]
                cat = {k: np.concatenate([r[k] for r in g]) for k in ("eln", "emx", "rx12", "mf", "mid12")}
                for by in ("eln", "emx"):
                    lo, hi = np.percentile(cat[by], [100 / 3, 200 / 3])
                    a, b = cat[by] > hi, cat[by] <= lo
                    rows.append(dict(source=src, tf=tf, target=target, by={"eln": "long vs short episode", "emx": "far vs near excursion"}[by], n=len(a),
                                     **{f"{n}_{w}": 100 * cat[k][m].mean() for k, n in (("rx12", "reexit_12bars"), ("mid12", "mid_12bars"), ("mf", "mid_first"))
                                        for w, m in (("long_or_far", a), ("short_or_near", b))}))
    save(pd.DataFrame(rows), "q4_rates_vs_random")
    return pd.concat(state, ignore_index=True)


# ------------------------------------------------------------- state of every bar (not only the first bar outside)
def state_bars(s, tf, f, f5, el, cut):
    """Unsigned forward return of every eligible bar with its zone; signed later. No episode or future information."""
    fwd = pe.forward_intraday(f, [30, 60], cut) if tf in ("1m", "5m") else pe.forward_bars(f, f5, [2, 4], cut)
    ok = el & ~np.isnan(f.up)
    d = pd.DataFrame({k: v[ok] for k, v in fwd.items() if k.startswith("ret_") and k[4:] in ("30m", "60m", "b2", "b4")})
    p = np.where(f.c > f.up, 1, np.where(f.c < f.lo, -1, 0))[ok]
    m = np.where(f.sma9 > f.up, 1, np.where(f.sma9 < f.lo, -1, 0))[ok]
    d.insert(0, "px_st", p)
    d.insert(1, "sma_st", m)
    d["symbol"], d["tf"] = s, tf
    d["day"] = f.day[ok]
    d["session"] = pe.bucket(f.end[ok], (f.day * pe.DAY + f.close_mod - 5)[ok])
    d["group"] = "tech" if s in pe.TECH else "control"
    gap = np.abs(fwd["entry_price"][ok] / f.c[ok] - 1) * 1e4
    return d[(gap <= 100) & d.filter(like="ret_").notna().any(axis=1)]


def state_table(state):
    parts = []
    names = {(1, 0): "price above, SMA9 not", (1, 1): "price and SMA9 above", (0, 1): "SMA9 above, price back inside",
             (-1, 0): "price below, SMA9 not", (-1, -1): "price and SMA9 below", (0, -1): "SMA9 below, price back inside"}
    for tf in TFS:
        d = state[state.tf == tf].copy()
        u = np.unique(d.day)
        iso = dict(zip(u, [pe.date.fromordinal(int(x)).isoformat() for x in u]))
        d["date"] = d.day.map(iso)
        d["split"] = np.where(d.date < ps.split_dates(tf)[0], "discovery", "holdout")
        hs = ["30m", "60m"] if tf in ("1m", "5m") else ["b2", "b4"]
        g = d.groupby(["symbol", "session", "split"])[[f"ret_{h}" for h in hs]].transform("mean")
        for h in hs:
            d[f"splitbase_{h}"] = g[f"ret_{h}"]
        d["state"] = [names.get(k) for k in zip(d.px_st, d.sma_st)]
        d = d[d.state.notna()].copy()
        d["direction"] = np.where(d.px_st + d.sma_st > 0, 1.0, -1.0)
        for h in hs:
            d[f"ret_{h}"] *= d.direction
        d["atr20_pct"] = np.nan
        if tf == "240m":
            deep = d[d.state == "price and SMA9 below"]
        for h in hs:
            parts.append(ps.cell_table(d, ["tf", "state"], h))
    rows = []  # post hoc: the one bar state with the same large sign in both splits
    wk = deep.assign(date=pd.to_datetime(deep.date).dt.strftime("%G-%V"))
    big = [i for sp in ("discovery", "holdout") for i in deep[deep.split == sp].assign(x=ps.excess(deep, "b4")).groupby("date").x.sum().abs().nlargest(5).index]
    for lab, q in {"all, by day": deep, "all, resampled by week": wk, "drop 5 biggest days per split": deep[~deep.date.isin(big)],
                   "tech": deep[deep.group == "tech"], "control": deep[deep.group == "control"], "no post-close bars": deep[deep.session != "post"]}.items():
        t = ps.cell_table(q, ["tf"], "b4", min_events=50, min_days=8)
        t.insert(0, "check", lab)
        rows.append(t)
    save(pd.concat(rows).drop(columns=["d_q", "holds", "holds_strict"]), "posthoc_240m_deep_below")
    return save(family(parts), "q3b_state_every_bar")


# ------------------------------------------------------------- Q2, Q3, Q4 base cells
def base_cells(table, name):
    parts = []
    for tf in TFS:
        for tg in TARGETS:
            d = ev(table, tf, tg)
            for h in HZ[tf]:
                parts.append(ps.cell_table(d, ["tf", "target", "side"], h))
    return save(family(parts), name)


def q3_contrast():
    parts = []
    for tf in TFS:
        d = pd.concat([ev("outside", tf, "price"), ev("outside", tf, "sma9")], ignore_index=True)
        pr = {f"{tf} SMA9 exit vs price exit, {s}": ((d.target == "sma9") & (d.side == s), (d.target == "price") & (d.side == s))
              for s in ("upper", "lower")}
        parts.append(ps.contrast_table(d, pr, MAIN[tf]))
    return save(family(parts), "q3_sma9_vs_price")


def q4_rates():
    parts = []
    for tf in TFS:
        for tg in TARGETS:
            d = ev("reentry", tf, tg)
            hs = ["15m", "30m", "60m"] if tf in ("1m", "5m") else HZ[tf]
            full = d[~d[f"truncated_{hs[-1]}"].astype(bool)] if tf in ("1m", "5m") else d
            for h in hs:
                for c in (f"reached_mid_within_{h}", f"reexit_within_{h}"):
                    parts.append(ps.cell_table(full, ["tf", "target", "side"], c))
    t = pd.concat(parts, ignore_index=True)
    keep = ["tf", "target", "side", "outcome", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "h_n", "h_days", "h_excess", "h_lo", "h_hi"]
    return save(t[keep], "q4_rates")


def conditions(d, tf):
    """{label: (mask a, mask b)}; a = reversion trade WITH the condition, all known at T."""
    c = {}
    lo, hi = d.loc[d.split == "discovery", "ep_bars"].quantile([1 / 3, 2 / 3])
    c["long vs short episode"] = (d.ep_bars > hi, d.ep_bars <= lo)
    lo, hi = d.loc[d.split == "discovery", "ep_max_excursion_hb"].quantile([1 / 3, 2 / 3])
    c["far vs near excursion"] = (d.ep_max_excursion_hb > hi, d.ep_max_excursion_hb <= lo)
    for k in pe.HIGHER[tf]:
        if k in ("60m", "240m"):
            x = d[f"tf{k}_side_closed"] * d.direction
            c[f"with vs against {k} SMA9 side"] = (x == 1, x == -1)
    if tf in ("1m", "5m"):
        a = d.tf60m_side_closed * d.direction
        b = d.tf240m_side_closed * d.direction
        c["with both vs against both 60m+240m"] = ((a == 1) & (b == 1), (a == -1) & (b == -1))
    c["right vs wrong side 1h SMA200"] = (d.right_side_sma200_trade == 1, d.right_side_sma200_trade == 0)
    return c


def q4_conditions():
    parts = []
    for tf in TFS:
        for tg in TARGETS:
            d = ev("reentry", tf, tg)
            for sd in ("both", "upper", "lower"):
                m = np.ones(len(d), bool) if sd == "both" else (d.side == sd)
                e = d[m].reset_index(drop=True)
                pr = conditions(e, tf)
                t = ps.contrast_table(e, pr, MAIN[tf])
                t.insert(0, "side", sd), t.insert(0, "target", tg), t.insert(0, "tf", tf)
                parts.append(t)
    return save(family(parts), "q4_conditions")


def q4_rate_conditions():
    """Same contrasts on what happened: midline reached, back outside, midline before re-exit (outcomes, not entry rules)."""
    parts = []
    for tf in TFS:
        for tg in TARGETS:
            d = ev("reentry", tf, tg)
            t = ps.contrast_table(d, conditions(d, tf), [f"reached_mid_within_{FLAG[tf]}", f"reexit_within_{FLAG[tf]}", "mid_first"])
            t.insert(0, "target", tg), t.insert(0, "tf", tf)
            parts.append(t)
    return save(family(parts), "q4_rate_conditions")


# ------------------------------------------------------------- Q5 higher timeframe outside, Q6 theory
def q5():
    parts, cells = [], []
    for table in ("outside", "reentry"):
        for tf in ("1m", "5m", "60m"):
            for tg in TARGETS:
                d = ev(table, tf, tg)
                pr = {}
                for k in ("60m", "240m"):
                    if k in pe.HIGHER[tf]:
                        z = d[f"htf_outside_dir_{k}"]
                        pr[f"{k} outside same way vs opposite way"] = (z == "with", z == "against")
                        pr[f"{k} outside same way vs {k} inside"] = (z == "with", z == "inside")
                        pr[f"{k} outside opposite way vs {k} inside"] = (z == "against", z == "inside")
                        for h in MAIN[tf]:
                            t = ps.cell_table(d, ["tf", "target", f"htf_outside_dir_{k}"], h).rename(columns={f"htf_outside_dir_{k}": "htf_state"})
                            t.insert(0, "htf", k), t.insert(0, "table", table)
                            cells.append(t)
                t = ps.contrast_table(d, pr, MAIN[tf])
                t.insert(0, "target", tg), t.insert(0, "tf", tf), t.insert(0, "table", table)
                parts.append(t)
    save(family(cells), "q5_htf_outside_cells")
    return save(family(parts), "q5_htf_outside_contrasts")


def q6():
    parts, cells = [], []
    for table in ("outside", "reentry"):
        for tf in ("5m", "60m"):
            for tg in TARGETS:
                d = ev(table, tf, tg)
                for grp in ("tech", "control"):
                    for sd in ("upper", "lower"):
                        e = d[(d.group == grp) & (d.side == sd)].reset_index(drop=True)
                        t = ps.contrast_table(e, {"theory bullish vs bearish": (e.tech_theory == "bullish", e.tech_theory == "bearish")}, MAIN[tf])
                        t.insert(0, "side", sd), t.insert(0, "group", grp), t.insert(0, "target", tg), t.insert(0, "tf", tf), t.insert(0, "table", table)
                        parts.append(t)
    return save(family(parts), "q6_theory")


def q4_owner():
    """Owner's framing: re-entry from above (below) = short (long), by whether 60m and 240m SMA 9 agree with that trade."""
    parts, rates = [], []
    for tf in ("1m", "5m"):
        for tg in TARGETS:
            d = ev("reentry", tf, tg).copy()
            a, b = d.tf60m_side_closed, d.tf240m_side_closed
            d["htf_trend"] = np.where((a == 1) & (b == 1), "both bullish", np.where((a == -1) & (b == -1), "both bearish",
                                      np.where(a.isna() | b.isna(), None, "mixed")))
            for o in MAIN[tf]:
                parts.append(ps.cell_table(d, ["tf", "target", "side", "htf_trend"], o))
            for o in (f"reached_mid_within_{FLAG[tf]}", f"reexit_within_{FLAG[tf]}", "mid_first"):
                rates.append(ps.cell_table(d, ["tf", "target", "side", "htf_trend"], o))
    r = pd.concat(rates, ignore_index=True)  # a rate is never zero, so no p values here
    save(r[["tf", "target", "side", "htf_trend", "outcome", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "h_n", "h_days", "h_excess", "h_lo", "h_hi"]], "q4_owner_rates")
    return save(family(parts), "q4_owner_hypothesis")


# ------------------------------------------------------------- Q7 patterns, chosen from d_ columns only, before opening h_ columns
def patterns():
    o5, r5 = ev("outside", "5m", "price"), ev("reentry", "5m", "sma9")
    o60, o240 = ev("outside", "60m", "price"), ev("outside", "240m", "price")
    bear = (r5.tf60m_side_closed == -1) & (r5.tf240m_side_closed == -1)
    return {"A 240m close above upper: long 1 bar": (o240, o240.side == "upper", "b1"),
            "B 60m close above upper: long 8 bars": (o60, o60.side == "upper", "b8"),
            "C 5m close outside, 60m outside same way: follow 120m": (o5, o5.htf_outside_dir_60m == "with", "120m"),
            "D owner: 5m SMA9 re-entry from above, 60m+240m bearish: short 60m": (r5, (r5.side == "upper") & bear, "60m"),
            "E chase every 5m close outside: 60m": (o5, o5.side.notna(), "60m")}


def posthoc():
    """Same sign in both splits, noticed only AFTER the holdout columns were opened. Not tests: checks of fragility."""
    r5, o60, o5 = ev("reentry", "5m", "sma9"), ev("outside", "60m", "sma9"), ev("outside", "5m", "price")
    return {"P1 5m SMA9 re-entry from above: short 30m": (r5, r5.side == "upper", "30m"),
            "P2 60m SMA9 moves above upper: long 4 bars": (o60, o60.side == "upper", "b4"),
            "P3 tech, 5m close outside with 60m outside same way: follow 120m": (o5, (o5.htf_outside_dir_60m == "with") & (o5.group == "tech"), "120m")}


def robust(pats, name1, name2):
    main, rob = [], []
    for name, (d, m, h) in pats.items():
        e = d[m & (ps.raw(d, h).notna())].copy()
        x = ps.excess(e, h)
        e["_x"] = x
        e["all"] = "all"
        c = lambda q: ps.cell_table(q, ["all"], h, min_events=30, min_days=10)
        row = c(e)
        row.insert(0, "pattern", name)
        main.append(row)
        cuts = {"clean_only": e.clean_60m & e.clean_240m & ~e.trunc5m_recent, "tech": e.group == "tech", "control": e.group == "control",
                "pre-market": e.session == "pre", "regular hours": ~e.session.isin(["pre", "post"]), "no post-close signals": e.session != "post",
                "upper": e.side == "upper", "lower": e.side == "lower", "no wick 3%+": e.wick3_last64 == 0,
                "resampled by week": None, "first event per symbol and day": ~e.sort_values("event_t").duplicated(["symbol", "date"]).reindex(e.index)}
        for sp in ("discovery", "holdout"):
            s = e[e.split == sp]
            top = s.groupby("date")._x.sum().abs().sort_values(ascending=False).index[:5]
            cuts[f"drop 5 biggest days of {sp}"] = ~e.date.isin(top)
        for k, q in cuts.items():
            if q is None or q.sum():
                r = c(e.assign(date=pd.to_datetime(e.date).dt.strftime("%G-%V")) if q is None else e[q])
                if len(r):
                    r.insert(0, "check", k), r.insert(0, "pattern", name)
                    rob.append(r)
        for sp in ("discovery", "holdout"):  # leave one symbol out: range of the mean
            s = e[e.split == sp]
            l = [s[s.symbol != y]._x.mean() for y in s.symbol.unique()]
            rob.append(pd.DataFrame([{"pattern": name, "check": f"leave one symbol out, {sp}: min / max mean", "d_excess": min(l), "h_excess": max(l)}]))
    save(ps._verdict(pd.concat(main, ignore_index=True)), name1)
    r = pd.concat(rob, ignore_index=True)  # single-cell q / holds would be misleading here
    save(r.drop(columns=["d_q", "holds", "holds_strict", "all"]), name2)


def clean_checks():
    parts = []
    for table in ("outside", "reentry"):
        for tf in TFS:
            for tg in TARGETS:
                for lab, d in (("clean_only", ev(table, tf, tg, clean=True)), ("no post-close signals", ev(table, tf, tg).query("session != 'post'"))):
                    if lab == "no post-close signals" and tf in ("1m", "5m"):
                        continue
                    for h in MAIN[tf]:
                        t = ps.cell_table(d, ["tf", "target", "side"], h)
                        t.insert(0, "sample", lab), t.insert(0, "table", table)
                        parts.append(t)
    save(family(parts), "check_clean_and_post")


def excursion_cells():
    parts = []
    for table in ("outside", "reentry"):
        for tf in TFS:
            for tg in TARGETS:
                for c in (("mfeatr_60m", "maeatr_60m") if tf in ("1m", "5m") else ("mfeatr_b4", "maeatr_b4")):
                    t = ps.cell_table(ev(table, tf, tg), ["tf", "target", "side"], c)
                    t.insert(0, "table", table)
                    parts.append(t)
    save(pd.concat(parts, ignore_index=True)[["table", "tf", "target", "side", "outcome", "d_n", "d_days", "d_excess", "d_median", "h_n", "h_days", "h_excess", "h_median"]], "mfe_mae")


if __name__ == "__main__":
    st = q1()
    state_table(st)
    base_cells("outside", "q2_q3_outside")
    q3_contrast()
    base_cells("reentry", "q4_reentry")
    q4_rates()
    q4_conditions()
    q4_rate_conditions()
    q5()
    q6()
    q4_owner()
    robust(patterns(), "q7_patterns", "q7_robustness")
    robust(posthoc(), "posthoc_patterns", "posthoc_robustness")
    clean_checks()
    excursion_cells()
