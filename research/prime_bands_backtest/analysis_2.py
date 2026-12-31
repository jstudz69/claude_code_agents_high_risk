"""Analyst 2: midline crosses vs theory, session, and how many crosses there are. Research only.

    python3 analysis_2.py            # everything -> tables/2_*.csv, console summary
Stage 1 rebuilds, with the engine's own functions, a table of EVERY eligible bar (needed for fair 'random entry' comparisons).
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pb_engine as pe
import pb_stats as ps

BARS = "/home/user/pb_data/bars"
CACHE = "/home/user/pb_data/a2_allbars_{}.parquet"
OUT = os.environ.get("PB_TABLES", "/mnt/project-files/prime-bands-backtest/tables/")
HS = ["15m", "30m", "60m", "to1555", "ride"]
SESS = ["pre", "open", "morning", "midday", "afternoon"]
pd.set_option("display.width", 260, "display.max_columns", 60, "display.max_rows", 300, "display.max_colwidth", 60)
_ctx = None


# ------------------------------------------------------------------ stage 1: every bar as a would-be entry
def _init():
    global _ctx
    _ctx = pe.make_context({s: pe.load_raw(BARS, s) for s in pe.CONTEXT})


def _bars(sym):
    raw = pe.load_raw(BARS, sym)
    frames, daily = pe.build_frames(raw), pe.daily_frame(raw["day"])
    res = {}
    for tf in ("1m", "5m"):
        f, cut = frames[tf], _ctx.asof[tf]
        fwd = pe.forward_intraday(f, pe.E1_H, cut)
        idx = np.flatnonzero(pe.eligible(f, cut) & ~np.isnan(f.mid) & ~np.isnan(f.sma9))
        one = np.ones(len(idx))
        c = pe.common_features(sym, tf, f, idx, one, frames, _ctx, daily, live=True)
        cols = ["symbol", "group", "tf", "date", "event_t", "session", "tape", "tech_theory", "tech_theory_score", "market_theory",
                "px", "px_vs_vwap_bps", "px_vs_prior_close_bps", "atr20_pct", "prev_bar_gap_min"]
        d = pd.DataFrame({k: c[k] for k in cols})
        d["align_up"] = c["align_closed"]
        d["side"] = np.sign(f.sma9 - f.mid)[idx]
        d["cross"] = pe.find_crosses(f.sma9, f.mid)[idx]
        for h in ("15m", "30m", "60m", "to1555"):
            d["r_" + h] = fwd["ret_" + h][idx]
        d["delay"] = fwd["entry_t"][idx] - f.end[idx]
        d["dollar_vol"] = f.c[idx] * f.v[idx]
        ex = pe.excursions(f, fwd, idx, one, one, cut)
        d["mfe_long"], d["mae_long"] = ex["mfe_60m"], ex["mae_60m"]
        # same exit rule as the ride trade, entered at any bar: next opposite cross (open after) or 15:55
        cr = pe.find_crosses(f.sma9, f.mid)
        cap = f.day * pe.DAY + f.close_mod - 5
        done = int(np.searchsorted(f.end, cut, side="right"))
        nxt_any = pe.next_true(cr != 0)[idx]
        d["bars_to_next_cross"] = np.where(nxt_any < done, nxt_any - idx, np.nan)
        d["min_to_next_cross"] = np.where(nxt_any < done, f.end[np.minimum(nxt_any, f.n - 1)] - f.end[idx], np.nan)
        d["next_cross_same_day"] = np.where(nxt_any < done, f.end[np.minimum(nxt_any, f.n - 1)] <= cap[idx], False)
        last = np.searchsorted(f.end, cap, side="right") - 1
        e = fwd["entry_idx"]
        for nm, s in (("ride_long", 1), ("ride_short", -1)):
            x = pe.next_true(cr == -s) + 1
            xi = np.minimum(x, f.n - 1)
            opp = (x < f.n) & (f.start[xi] < cap)
            px = np.where(opp, f.o[xi], f.c[np.maximum(last, 0)])
            ok = (e >= 0) & (f.start[np.maximum(e, 0)] < cap) & (opp | ((cap <= cut) & (last >= e)))
            d[nm] = np.where(ok, s * (px / np.where(ok, f.o[np.maximum(e, 0)], np.nan) - 1) * 1e4, np.nan)[idx]
        res[tf] = d
    return res


def build():
    if all(os.path.exists(CACHE.format(t)) for t in ("1m", "5m")):
        return
    with ProcessPoolExecutor(4, initializer=_init) as ex:
        r = list(ex.map(_bars, pe.TECH + pe.CONTROL))
    for tf in ("1m", "5m"):
        pd.concat([x[tf] for x in r], ignore_index=True).to_parquet(CACHE.format(tf), index=False)


def allbars(tf):
    b = pd.read_parquet(CACHE.format(tf))
    first, _ = ps.split_dates(tf)
    b["split"] = np.where(b.date < first, "discovery", "holdout")
    return b


if __name__ == "__main__" and "--build-only" in sys.argv:
    build()
    sys.exit()


# ------------------------------------------------------------------ statistics on top of pb_stats
def boot(groups, coefs, draws=ps.DRAWS, seed=ps.SEED):
    """ps._boot for any linear combination of group means (dates resampled jointly). Two groups (1,-1) = ps.contrast."""
    est = sum(c * g[0].mean() for g, c in zip(groups, coefs))
    days, code = np.unique(np.concatenate([g[1] for g in groups]).astype(str), return_inverse=True)
    D, k, b, nd = len(days), 0, 0, []
    W = np.random.default_rng(seed).multinomial(D, np.full(D, 1 / D), size=draws).astype(float)
    for (v, dt), cf in zip(groups, coefs):
        c = code[k:k + len(v)]
        k += len(v)
        n = np.bincount(c, minlength=D)
        nd.append((n > 0).sum())
        with np.errstate(invalid="ignore", divide="ignore"):
            b = b + cf * (W @ np.bincount(c, weights=v, minlength=D) / (W @ n))
    df = min(nd) - 1
    if df < 1:
        return est, np.nan, np.nan, np.nan
    se = np.nanstd(b, ddof=1) * np.sqrt((df + 1) / df)
    t = stats.t.ppf(0.975, df)
    return est, est - t * se, est + t * se, 2 * stats.t.sf(abs(est) / se, df)


def combo(rows, date_col="date", min_events=100, min_days=15):
    """rows = [(labels dict, df, outcome, [(mask, coef), ...])] -> one table with ONE multiple-testing correction."""
    out = []
    for lab, df, h, terms in rows:
        x = ps.excess(df, h) if not h.startswith("=") else df[h[1:]].astype(float)
        row = dict(lab, outcome=h.lstrip("="))
        for sp, p in (("discovery", "d_"), ("holdout", "h_")):
            ks = [((df.split == sp) & x.notna() & pd.Series(m, index=df.index).fillna(False).astype(bool)).to_numpy() for m, _ in terms]
            gs = [(x.to_numpy()[k], df[date_col].to_numpy()[k]) for k in ks]
            dd = [df.date[k].nunique() for k in ks]
            md = 8 if sp == "holdout" and (df.tf == "1m").all() else min_days
            ok = min(len(g[0]) for g in gs) >= min_events and min(dd) >= md
            m, lo, hi, pv = boot(gs, [c for _, c in terms]) if ok else [np.nan] * 4
            row.update({p + "n": "/".join(str(len(g[0])) for g in gs), p + "days": "/".join(map(str, dd)),
                        p + "means": "/".join(f"{g[0].mean():.1f}" for g in gs) if ok else "", p + "excess": m, p + "lo": lo, p + "hi": hi, p + "p": pv})
        out.append(row)
    t = ps._verdict(pd.DataFrame(out))
    same = np.sign(t.d_excess) == np.sign(t.h_excess)
    t["verdict"] = np.where(t.d_excess.isna() | t.h_excess.isna(), "too few", np.where(t.holds, "confirmed", np.where(
        same & ((t.d_p < .10) | (t.h_p < .10)), "suggestive", "no evidence")))
    return t


def with_base(d, bars, keys=()):
    """Copy of the events whose baseline = the average of ALL bars of the same symbol, session, split (and `keys`, e.g. the
    theory state): what a random entry in the same situation earned. Ride: random entry with the same exit rule."""
    k = ["symbol", "session", "split", *keys]
    g = bars.groupby(k)[["r_15m", "r_30m", "r_60m", "r_to1555", "ride_long", "ride_short", "mfe_long", "mae_long"]].mean()
    d = d.drop(columns=[c for c in d if c.startswith("splitbase_")]).join(g, on=k)
    for h in ("15m", "30m", "60m", "to1555"):
        d["splitbase_" + h] = d.pop("r_" + h)
    d["splitbase_ride"] = np.where(d.direction > 0, d.pop("ride_long"), -d.pop("ride_short"))
    return d


def raw_base(d):
    d = d.copy()
    for h in HS:
        d["splitbase_" + h] = 0.0
    return d


def robust(d, terms, h, label):
    """Same contrast under every check in the brief. terms(df) -> [(mask, coef)...]"""
    rows, add = [], lambda n, x: rows.append((dict(finding=label, check=n), x, h, terms(x)))
    add("all", d)
    for n, m in {"up-crosses": d.direction > 0, "down-crosses": d.direction < 0, "tech": d.group == "tech", "control": d.group == "control",
                 "pre-market": d.session == "pre", "regular hours": d.session != "pre", "clean_only": d.clean_60m & d.clean_240m & ~d.trunc5m_recent,
                 "no overnight-gap crosses": ~d.overnight_gap_cross}.items():
        add(n, d[m])
    # 5 most extreme days per split, by absolute contribution to the contrast
    x, c = ps.excess(d, h), 0
    for m, cf in terms(d):
        m = pd.Series(m, index=d.index).fillna(False).astype(bool) & x.notna()
        c = c + (x.where(m, 0) - x[m].groupby(d.split[m]).mean().reindex(d.split).to_numpy() * m) * cf / m.groupby(d.split).transform("sum")
    day = c.groupby([d.split, d.date]).sum().abs()
    bad = day.groupby(level=0, group_keys=False).nlargest(5).index.get_level_values(-1)
    add("drop 5 extreme days", d[~d.date.isin(bad)])
    t = combo(rows)
    w = d.assign(week=pd.to_datetime(d.date).dt.strftime("%G-%V"))
    t = pd.concat([t, combo([(dict(finding=label, check="resample whole weeks"), w, h, terms(w))], date_col="week")])
    lo = combo([(dict(finding=label, check=f"without {s}"), d[d.symbol != s], h, terms(d[d.symbol != s])) for s in sorted(d.symbol.unique())])
    t = pd.concat([t, lo.loc[[lo.d_excess.idxmin(), lo.d_excess.idxmax(), lo.h_excess.idxmin(), lo.h_excess.idxmax()]].drop_duplicates()])
    return t.drop(columns=["d_q", "holds", "holds_strict", "verdict"])


def save(t, name):
    os.makedirs(OUT, exist_ok=True)
    t.to_csv(os.path.join(OUT, f"2_{name}.csv"), index=False, float_format="%.4g")
    show = [c for c in t if c not in ("d_lo", "d_hi", "h_lo", "h_hi", "h_p1", "holds_strict", "holds")]
    print(f"\n### {name}\n" + t[show].round(3).to_string(index=False))
    return t


# ------------------------------------------------------------------ questions 1-3: theory and tape
def q1_theory(d, b):
    # facts about the regimes
    u = d.drop_duplicates("date").sort_values("date")[["date", "split", "tech_theory", "market_theory"]]
    runs = u.groupby("split").apply(lambda g: pd.Series({"days_" + s: (g.tech_theory == s).sum() for s in ("bullish", "neutral", "bearish")} | {
        "runs_" + s: ((g.tech_theory == s) & (g.tech_theory.shift() != s)).sum() for s in ("bullish", "neutral", "bearish")}), include_groups=False).reset_index()
    save(runs, "theory_regimes")
    # drift of a random long on bullish vs bearish days, no cross involved
    rows = []
    for g in ("tech", "control"):
        x = b[b.group == g]
        for th, up, dn in (("tech_theory", "bullish", "bearish"), ("market_theory", 1, 0)):
            for h in ("r_30m", "r_60m", "r_to1555"):
                rows.append((dict(group=g, theory=th, test="random LONG at any bar: bullish day - bearish day"), x, "=" + h, [(x[th] == up, 1), (x[th] == dn, -1)]))
    save(combo(rows), "theory_random_bar_drift")
    T = {"tech_theory": ("bullish", "bearish"), "market_theory": (1, 0)}
    res = []
    for kind in ("raw", "standard excess", "vs random entry, same theory day"):
        rows = []
        for th, (bu, be) in T.items():
            x = {"raw": raw_base(d), "standard excess": with_base(d, b)}.get(kind)
            if x is None:
                x = with_base(d, b, [th])
            up, bull, bear = x.direction > 0, x[th] == bu, x[th] == be
            for g in ("tech", "control"):
                m = x.group == g
                for h in ("30m", "60m", "to1555", "ride"):
                    for nm, a, c in (("up-cross: bullish - bearish", m & up & bull, m & up & bear), ("down-cross: bearish - bullish", m & ~up & bear, m & ~up & bull),
                                     ("with - against theory", m & ((up & bull) | (~up & bear)), m & ((up & bear) | (~up & bull)))):
                        rows.append((dict(returns=kind, theory=th, group=g, contrast=nm), x, h, [(a, 1), (c, -1)]))
            w, a = (up & bull) | (~up & bear), (up & bear) | (~up & bull)
            t, c = x.group == "tech", x.group == "control"
            for h in ("30m", "60m", "to1555", "ride"):
                rows.append((dict(returns=kind, theory=th, group="tech minus control", contrast="with - against theory"), x, h, [(t & w, 1), (t & a, -1), (c & w, -1), (c & a, 1)]))
        res.append(combo(rows))
    save(pd.concat(res), "theory_contrasts")
    # levels: is any single cell worth trading, and does the cross add to being long / short on such a day?
    x = with_base(d, b, ["tech_theory"])
    x["dir"] = np.where(x.direction > 0, "up", "down")
    lv = [ps.cell_table(x, ["group", "dir", "tech_theory"], h) for h in ("30m", "60m", "to1555", "ride")]
    lv = pd.concat(lv)
    save(ps._verdict(lv)[["group", "dir", "tech_theory", "outcome", "d_n", "d_days", "d_excess", "d_net2", "d_p", "h_n", "h_days", "h_excess", "h_net2", "h_p", "d_q", "h_p1", "holds"]], "theory_levels_vs_random_entry")
    # dose response on the 0-4 score, direction-adjusted (4 = fully agrees with the cross)
    dose = []
    for kind, x in (("raw", raw_base(d)), ("standard excess", with_base(d, b)), ("vs random entry, same score day", with_base(d, b, ["tech_theory_score"]))):
        x["agree"] = np.where(x.direction > 0, x.tech_theory_score, 4 - x.tech_theory_score)
        for h in ("60m", "ride"):
            t = ps.cell_table(x, ["group", "agree"], h, min_days=15)
            t.insert(0, "returns", kind)
            dose.append(t)
    save(pd.concat(dose)[["returns", "group", "agree", "outcome", "d_n", "d_days", "d_excess", "d_p", "h_n", "h_days", "h_excess", "h_p"]], "theory_dose_response")
    # by session
    x = with_base(d, b, ["tech_theory"])
    w = np.where(x.tech_theory == "neutral", None, (x.direction > 0) == (x.tech_theory == "bullish"))
    save(combo([(dict(group=g, session=s, contrast="with - against theory (vs random entry)"), x, h, [((x.group == g) & (x.session == s) & (w == True), 1), ((x.group == g) & (x.session == s) & (w == False), -1)])  # noqa: E712
                for g in ("tech", "control") for s in SESS for h in ("60m", "ride")]), "theory_by_session")


def agree(s, up, dn, direction):
    """1 = state agrees with the cross, 0 = against, NaN = mixed / missing."""
    return np.where((s == up) & (direction > 0) | (s == dn) & (direction < 0), 1.0, np.where((s == dn) & (direction > 0) | (s == up) & (direction < 0), 0.0, np.nan))


def add_flags(d):
    d = d.copy()
    d["th_with"] = agree(d.tech_theory, "bullish", "bearish", d.direction)
    d["tape_with"] = agree(d.tape, "up", "down", d.direction)
    d["vwap_side"], d["pc_side"] = np.sign(d.px_vs_vwap_bps), np.sign(d.px_vs_prior_close_bps)
    d["vwap_with"] = agree(d.vwap_side, 1, -1, d.direction)
    d["pc_with"] = agree(d.pc_side, 1, -1, d.direction)
    return d


def q2_tape(d, b):
    b = b.assign(vwap_side=np.sign(b.px_vs_vwap_bps), pc_side=np.sign(b.px_vs_prior_close_bps))
    d, rows = add_flags(d), []
    for kind in ("standard excess", "vs random entry, same state"):
        for flag, key, nm in (("tape_with", "tape", "QQQ tape"), ("vwap_with", "vwap_side", "own VWAP"), ("pc_with", "pc_side", "own prior close")):
            x = with_base(d, b, [key] if kind != "standard excess" else [])
            for g in ("tech", "control"):
                for h in ("30m", "60m", "to1555", "ride"):
                    m = x.group == g
                    rows.append((dict(returns=kind, state=nm, group=g, contrast="with - against"), x, h, [(m & (x[flag] == 1), 1), (m & (x[flag] == 0), -1)]))
    t = pd.concat([combo([r for r in rows if r[0]["returns"] == k]) for k in ("standard excess", "vs random entry, same state")])
    save(t, "tape_contrasts")
    x = with_base(d, b)
    save(pd.concat([ps.cell_table(x, ["group", "tape_with"], h) for h in ("30m", "60m", "ride")])[["group", "tape_with", "outcome", "d_n", "d_days", "d_excess", "d_net2", "h_n", "h_days", "h_excess", "h_net2"]], "tape_levels")


def q3_interaction(d, b, align="align_closed", name="theory_x_alignment"):
    rows = []
    for kind, base in (("standard excess", []), ("vs random entry, same theory day", ["tech_theory"])):
        x = add_flags(with_base(d, b, base))
        for g in ("tech", "control"):
            m = x.group == g
            c = {(t, a): m & (x.th_with == t) & (x[align] == a * 2) for t in (0, 1) for a in (0, 1)}
            for h in ("60m", "to1555", "ride"):
                L = lambda s: dict(returns=kind, group=g, contrast=s)
                rows += [(L("theory with-against | HTF aligned 2/2"), x, h, [(c[1, 1], 1), (c[0, 1], -1)]), (L("theory with-against | HTF aligned 0/2"), x, h, [(c[1, 0], 1), (c[0, 0], -1)]),
                         (L("both with - both against"), x, h, [(c[1, 1], 1), (c[0, 0], -1)]),
                         (L("interaction (do they stack?)"), x, h, [(c[1, 1], 1), (c[0, 1], -1), (c[1, 0], -1), (c[0, 0], 1)])]
    save(combo(rows), name)


# ------------------------------------------------------------------ question 4: sessions
def q4_session(d5, b5, d1, b1):
    out = []
    for tf, d, b in (("5m", d5, b5), ("1m", d1, b1)):
        x = with_base(d, b)
        x["dir"] = np.where(x.direction > 0, "up", "down")
        t = ps._verdict(pd.concat([ps.cell_table(x, by, h).assign(tf=tf, dir=lambda q: q.get("dir", "both")) for by in (["session", "dir"], ["session"]) for h in HS]))
        t["session"] = pd.Categorical(t.session, SESS, ordered=True)
        out.append(t.sort_values(["outcome", "dir", "session"])[["tf", "outcome", "dir", "session", "d_n", "d_days", "d_excess", "d_net2", "d_net5", "d_hit", "d_p", "d_q", "h_n", "h_days", "h_excess", "h_net2", "h_net5", "h_hit", "h_p", "h_p1", "holds"]])
    save(pd.concat(out), "session_levels")
    # pre-market liquidity
    p = b5[b5.session == "pre"]
    liq = p.groupby("symbol").agg(pre_bars_per_day=("date", lambda s: len(s) / s.nunique()), median_bar_dollar_vol=("dollar_vol", "median"), median_60m_move=("r_60m", lambda s: s.abs().median()))
    e = d5[d5.session == "pre"]
    liq = liq.join(e.groupby("symbol").agg(crosses=("date", "size"), entry_delayed=("entry_delay_min", lambda s: (s > 0).mean()), median_abs_entry_gap_bps=("entry_gap_bps", lambda s: s.abs().median())))
    liq["dense"] = liq.pre_bars_per_day >= 60  # 66 possible 5m bars
    save(liq.sort_values("pre_bars_per_day").reset_index(), "premarket_liquidity")
    x = with_base(d5, b5)
    x["pre_dense"] = np.where(x.session == "pre", np.where(x.symbol.isin(liq.index[liq.dense]), "dense", "thin"), None)
    t = ps._verdict(pd.concat([ps.cell_table(x, ["pre_dense"], h) for h in HS + ["to0930"] if h != "to0930"]))
    save(t[["pre_dense", "outcome", "d_n", "d_days", "d_excess", "d_net2", "d_net5", "d_p", "h_n", "h_days", "h_excess", "h_net2", "h_net5", "h_p", "d_q", "holds"]], "premarket_dense_vs_thin")


# ------------------------------------------------------------------ question 5: how many crosses
def day_type(b):
    """HINDSIGHT day label from the day's own 09:30-15:55 bars."""
    r = pe  # raw regular-hours bars
    out = []
    for s in b.symbol.unique():
        a = r.intraday_arrays(r.load_raw(BARS, s)["5minute"], 5)
        m = a["start"] % 1440
        k = (m >= 570) & (m < 960)
        g = pd.DataFrame({"day": a["start"][k] // 1440, "o": a["o"][k], "h": a["h"][k], "l": a["l"][k], "c": a["c"][k]}).groupby("day").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
        g["eff"] = (g.c - g.o).abs() / (g.h - g.l)
        g["range_pct"] = (g.h / g.l - 1) * 100
        g["symbol"], g["date"] = s, [pd.Timestamp.fromordinal(int(x)).strftime("%Y-%m-%d") for x in g.index]
        out.append(g[["symbol", "date", "eff", "range_pct"]])
    return pd.concat(out, ignore_index=True)


def q5_counts(d, b, tf):
    c = pd.read_parquet(os.path.join(ps.EVENTS, "cross_counts_by_day.parquet"))
    c = c[c.tf == tf].copy()
    c["n"] = c.n_pre + c.n_regular
    c["group"] = np.where(c.symbol.isin(pe.TECH), "tech", "control")
    first, _ = ps.split_dates(tf)
    c["split"] = np.where(c.date < first, "discovery", "holdout")
    c = c.merge(day_type(b), on=["symbol", "date"], how="left")
    c["day_type"] = np.where(c.eff.isna(), None, np.select([c.eff >= .6, c.eff <= .3], ["trend day (hindsight)", "range day (hindsight)"], "in between"))
    rows = []
    for col, nm in (("n", "04:00-15:55"), ("n_pre", "pre-market"), ("n_regular", "regular hours"), ("n_all_0400_2000", "04:00-20:00")):
        for lab, g in [("all", c)] + [(k, v) for q in ("group", "split", "day_type") for k, v in c.groupby(q)]:
            x = g[col]
            rows.append(dict(tf=tf, window=nm, cut=lab, symbol_days=len(g), mean=x.mean(), p10=x.quantile(.1), p25=x.quantile(.25), median=x.median(), p75=x.quantile(.75), p90=x.quantile(.9), max=x.max(), zero_share=(x == 0).mean(), one_share=(x == 1).mean(), four_plus_share=(x >= 4).mean()))
    save(pd.DataFrame(rows), f"counts_{tf}")
    # what a high count goes with (hindsight), including the day's total ride P&L
    r = d.groupby(["symbol", "date"]).ret_ride.agg(ride_sum="sum", ride_mean="mean").reset_index()
    z = c.merge(r, on=["symbol", "date"], how="left")
    z["ride_sum"] = z.ride_sum.fillna(0)
    z["rel_range"] = z.range_pct / z.groupby("symbol").range_pct.transform("median")
    z["bucket"] = pd.cut(z.n, [-1, 0, 1, 2, 3, 5, 99] if tf == "5m" else [-1, 2, 4, 6, 8, 11, 99])
    t = z.groupby("bucket", observed=True).agg(symbol_days=("n", "size"), day_efficiency=("eff", "mean"), trend_day_share=("eff", lambda s: (s >= .6).mean()), range_vs_own_median=("rel_range", "mean"),
                                                 ride_sum_bps=("ride_sum", "mean"), ride_sum_median=("ride_sum", "median"), share_days_net_positive=("ride_sum", lambda s: (s > 0).mean()), ride_per_trade=("ride_mean", "mean")).reset_index()
    save(t.assign(tf=tf, note="hindsight, descriptive"), f"count_meaning_{tf}")
    z = z.sort_values(["symbol", "date"])
    z["y"] = z.groupby("symbol").n.shift()
    pers = dict(tf=tf, corr_today_vs_yesterday=z[["n", "y"]].corr(method="spearman").iloc[0, 1], corr_pre_vs_regular=z[["n_pre", "n_regular"]].corr(method="spearman").iloc[0, 1],
                corr_count_vs_efficiency=z[["n", "eff"]].corr(method="spearman").iloc[0, 1], corr_count_vs_rel_range=z[["n", "rel_range"]].corr(method="spearman").iloc[0, 1])
    save(pd.DataFrame([pers]), f"count_persistence_{tf}")
    return c


def chop_flags(d, tf):
    """Everything here is known at the cross."""
    d = d.copy()
    same = d.cross_n_today > 1
    q = 30
    d["first_today"], d["fourth_plus"] = d.cross_n_today == 1, d.cross_n_today >= 4
    d["quick"] = same & (d.min_since_prev_cross < q)
    d["not_quick"] = ~d.quick
    d["long_quiet"] = d.bars_since_prev_cross >= 80
    d["mid_quiet"] = d.bars_since_prev_cross.between(20, 79)
    rth = (d.session != "pre")
    k = d[rth].sort_values("event_t").groupby(["symbol", "date"]).cumcount() + 1
    d["n_rth"] = k.reindex(d.index)
    d["n_pre_known"] = d.cross_n_today - d.n_rth
    lost = d.prev_ride_ret_bps < 0
    d["prev_lost"], d["prev_won"] = lost & same, (d.prev_ride_ret_bps > 0) & same
    bw = d[f"tf{tf}_bandwidth_pct"]
    disc = d.split == "discovery"
    lo, hi = (bw[disc].groupby([d.symbol[disc], d.session[disc] == "pre"]).quantile(x) for x in (1 / 3, 2 / 3))
    key = pd.MultiIndex.from_arrays([d.symbol, d.session == "pre"])
    d["bw_tercile"] = np.select([bw.to_numpy() <= lo.reindex(key).to_numpy(), bw.to_numpy() > hi.reindex(key).to_numpy()], [1, 3], 2)
    return d


def q5_predictive(d, b, tf):
    x = chop_flags(with_base(d, b), tf)
    P = {"1st cross of day - 4th or later": (x.first_today, x.fourth_plus), "1st regular-hours cross - 3rd or later": (x.n_rth == 1, x.n_rth >= 3),
         "within 30 min of previous - later/first": (x.quick, x.not_quick), "2+ crosses in last 60 min - none": (x.crosses_last_60m >= 2, x.crosses_last_60m == 0),
         "80+ quiet bars - under 20 bars": (x.long_quiet, x.bars_since_prev_cross < 20), "previous ride lost - won (same day)": (x.prev_lost, x.prev_won),
         "wide band - narrow band (terciles)": (x.bw_tercile == 3, x.bw_tercile == 1), "busy pre-market 2+ - none (RTH crosses)": (x.n_pre_known >= 2, x.n_pre_known == 0)}
    save(combo([(dict(tf=tf, contrast=k), x, h, [(a, 1), (c, -1)]) for k, (a, c) in P.items() for h in ("30m", "60m", "to1555", "ride")]), f"chop_contrasts_{tf}")
    x["nth"] = x.cross_n_today.clip(upper=6 if tf == "5m" else 10).astype(int)
    x["gap"] = np.where(x.first_today, "first today", pd.cut(x.min_since_prev_cross, [0, 15, 30, 60, 120, 9999], labels=["a <=15m", "b 15-30m", "c 30-60m", "d 1-2h", "e >2h"]).astype(str))
    t = pd.concat([ps.cell_table(x, [k], h).rename(columns={k: "bucket"}).assign(feature=k) for k in ("nth", "gap", "bw_tercile") for h in ("60m", "ride")])
    save(ps._verdict(t).assign(tf=tf)[["tf", "feature", "bucket", "outcome", "d_n", "d_days", "d_excess", "d_net2", "d_hit", "h_n", "h_days", "h_excess", "h_net2", "h_hit"]], f"chop_levels_{tf}")
    return x


# ------------------------------------------------------------------ question 6: what a cross tends to mean
def q6_meaning(d, b, tf):
    x = with_base(d, b).merge(b.loc[b.cross != 0, ["symbol", "event_t", "bars_to_next_cross", "min_to_next_cross", "next_cross_same_day"]], on=["symbol", "event_t"], how="left")
    g = b.groupby(["symbol", "session", "split"])[["mfe_long", "mae_long"]].mean()
    x = x.drop(columns=["mfe_long", "mae_long"]).join(g, on=["symbol", "session", "split"])
    rows = []
    cuts = [("all", x.index == x.index)] + [("up", x.direction > 0), ("down", x.direction < 0)] + [(s, x.session == s) for s in SESS] + [(k, x.group == k) for k in ("tech", "control")]
    for sp in ("discovery", "holdout"):
        for nm, m in cuts:
            y = x[m & (x.split == sp)]
            r, nb = y.ret_ride.dropna().sort_values(), y.bars_to_next_cross.dropna()
            up = y.direction > 0
            k = max(1, int(len(r) * .1))
            rows.append(dict(tf=tf, split=sp, cut=nm, n=len(y), days=y.date.nunique(), median_bars_to_opposite=nb.median(), p25_bars=nb.quantile(.25), p75_bars=nb.quantile(.75), opposite_same_day=y.next_cross_same_day.astype(float).mean(),
                             whipsaw5=(nb <= 5).mean(), whipsaw10=(nb <= 10).mean(), whipsaw20=(nb <= 20).mean(), ride_minutes_median=y.ride_minutes.median(), ride_mean=r.mean(), ride_net2=r.mean() - 2, ride_net5=r.mean() - 5,
                             ride_median=r.median(), ride_hit=(r > 0).mean(), ride_hit_net5=(r > 5).mean(), p5=r.quantile(.05), p10=r.quantile(.1), p25=r.quantile(.25), p75=r.quantile(.75), p90=r.quantile(.9), p95=r.quantile(.95),
                             top10_share_of_gross_wins=r[-k:].sum() / r[r > 0].sum(), mean_without_top10=r[:-k].mean(), avg_win=r[r > 0].mean(), avg_loss=r[r < 0].mean(),
                             mfe60=y.mfe_60m.mean(), mae60=y.mae_60m.mean(), mfe_minus_abs_mae=(y.mfe_60m + y.mae_60m).mean(),
                             rnd_mfe60=np.where(up, y.mfe_long, -y.mae_long).mean(), rnd_mae60=np.where(up, y.mae_long, -y.mfe_long).mean()))
    save(pd.DataFrame(rows), f"cross_meaning_{tf}")
    x["whip10"] = x.bars_to_next_cross <= 10
    t = x.groupby([pd.cut(x.bars_to_next_cross, [0, 5, 10, 20, 40, 80, 999])], observed=True).agg(n=("ret_ride", "size"), ride_mean=("ret_ride", "mean"), ride_median=("ret_ride", "median"), hit=("ret_ride", lambda s: (s > 0).mean()), total_bps=("ret_ride", "sum")).reset_index()
    save(t.assign(tf=tf, note="hindsight: length of the ride decides the result"), f"ride_by_length_{tf}")
    # overall: does the average cross beat a random entry?
    up = x.direction > 0
    save(combo([(dict(tf=tf, cut=c, test="mean excess over random entry"), x, h, [(m, 1)]) for c, m in (("all", up | ~up), ("up", up), ("down", ~up), ("tech", x.group == "tech"), ("control", x.group == "control")) for h in HS]), f"overall_edge_{tf}")
    save(combo([(dict(tf=tf, cut=c, test="mean RAW return (gross)"), raw_base(x), h, [(m, 1)]) for c, m in (("all", up | ~up), ("up", up), ("down", ~up)) for h in ("60m", "to1555", "ride")]), f"overall_raw_{tf}")


# ------------------------------------------------------------------ question 7: two filters, fixed on discovery before the holdout was opened
def q7_filters(d, b, tf):
    x = chop_flags(raw_base(d), tf)
    F = {"no filter": x.quick | ~x.quick, "F1 skip a cross within 30 min of the previous one": ~x.quick, "F2 only the first 2 crosses of the day": x.cross_n_today <= 2}
    rows = []
    for nm, m in F.items():
        for h in ("60m", "ride"):
            r = ps.raw(x, h)
            row = dict(tf=tf, filter=nm, outcome=h)
            for sp, p in (("discovery", "d_"), ("holdout", "h_")):
                k = (m & (x.split == sp) & r.notna()).to_numpy()
                e, lo, hi, pv = ps._boot([(r[k].to_numpy(), x.date[k].to_numpy())])
                row.update({p + "n": k.sum(), p + "days": x.date[k].nunique(), p + "gross": e, p + "lo": lo, p + "hi": hi, p + "net2": e - 2, p + "net5": e - 5, p + "hit": (r[k] > 0).mean(), p + "p": pv})
            rows.append(row)
    save(pd.DataFrame(rows), f"filters_{tf}")
    save(combo([(dict(tf=tf, contrast=nm + ": kept - skipped"), x, h, [(m, 1), (~m, -1)]) for nm, m in list(F.items())[1:] for h in ("60m", "ride")]), f"filters_kept_vs_skipped_{tf}")


# ------------------------------------------------------------------ robustness of the main contrasts, and a coin-flip benchmark
def robustness(d5, b5, d1, b1):
    x = chop_flags(add_flags(with_base(d5, b5)), "5m")
    xm = add_flags(with_base(d5, b5, ["tech_theory"]))
    T = [("with - against theory, standard excess", x, "60m", lambda q: [(q.th_with == 1, 1), (q.th_with == 0, -1)]),
         ("with - against theory, vs random entry same theory day", xm, "60m", lambda q: [(q.th_with == 1, 1), (q.th_with == 0, -1)]),
         ("with - against theory, vs random entry same theory day", xm, "ride", lambda q: [(q.th_with == 1, 1), (q.th_with == 0, -1)]),
         ("with - against QQQ tape", x, "60m", lambda q: [(q.tape_with == 1, 1), (q.tape_with == 0, -1)]),
         ("on own-VWAP side - wrong side", x, "60m", lambda q: [(q.vwap_with == 1, 1), (q.vwap_with == 0, -1)]),
         ("on own-VWAP side - wrong side", x, "ride", lambda q: [(q.vwap_with == 1, 1), (q.vwap_with == 0, -1)]),
         ("within 30 min of previous - later/first", x, "30m", lambda q: [(q.quick, 1), (q.not_quick, -1)]),
         ("1st cross of day - 4th or later", x, "30m", lambda q: [(q.first_today, 1), (q.fourth_plus, -1)]),
         ("mean excess of every cross", x, "60m", lambda q: [(q.px > 0, 1)]),
         ("mean excess of every cross", x, "ride", lambda q: [(q.px > 0, 1)])]
    save(pd.concat([robust(d, t, h, l) for l, d, h, t in T]), "robustness")


def _flip(a):
    """One symbol, one timeframe: cross statistics on the real bars (seed None) and on bars whose direction is a coin flip.
    Flipping mirrors each bar (gap, high, low, close) around the prior close: volatility and gaps stay, trend and reversal go."""
    sym, tf, seeds = a
    raw = pe.load_raw(BARS, sym)
    base = pe.intraday_arrays(raw["minute" if tf == "1m" else "5minute"], int(tf[:-1]))
    pc = np.r_[base["o"][0], base["c"][:-1]]
    L = {k: np.log(base[k] / pc) for k in "ohlc"}
    out = []
    for sd in seeds:
        q = dict(base)
        if sd is not None:
            s = np.random.default_rng([sd, sum(map(ord, sym))]).choice([-1, 1], len(pc))
            n = {"o": s * L["o"], "c": s * L["c"], "h": np.where(s > 0, L["h"], -L["l"]), "l": np.where(s > 0, L["l"], -L["h"])}
            prev = np.log(base["o"][0]) + np.r_[0, np.cumsum(n["c"])[:-1]]
            q.update({k: np.exp(prev + n[k]) for k in "ohlc"})
        f = pe.make_frame(q, tf)
        cr, cap = pe.find_crosses(f.sma9, f.mid), f.day * pe.DAY + f.close_mod - 5
        el = pe.eligible(f, f.end[-1]) & ~np.isnan(f.mid)
        i = np.flatnonzero((cr != 0) & el)
        nx = pe.next_true(cr != 0)[i]
        e = np.minimum(i + 1, f.n - 1)
        ok = (f.day[e] == f.day[i]) & (f.start[e] < cap[i])
        x = np.minimum(nx + 1, f.n - 1)
        opp = (nx + 1 < f.n) & (f.start[x] < cap[i])
        last = np.searchsorted(f.end, cap[i], side="right") - 1
        r = cr[i] * (np.where(opp, f.o[x], f.c[last]) / f.o[e] - 1) * 1e4
        out.append(pd.DataFrame({"seed": -1 if sd is None else sd, "symbol": sym, "tf": tf, "date": f.day[i], "ride": np.where(ok, r, np.nan),
                                 "nb": np.where(nx < f.n, nx - i, np.nan), "symbol_days": len(np.unique(f.day[el]))}))
    return pd.concat(out)


def coin_flip(draws=20):
    jobs = [(s, tf, [None, *range(draws)]) for tf in ("5m", "1m") for s in pe.TECH + pe.CONTROL]
    with ProcessPoolExecutor(4) as ex:
        z = pd.concat(ex.map(_flip, jobs))

    def st(g):
        r = g.ride.dropna().sort_values()
        return pd.Series({"crosses_per_symbol_day": len(g) / g.drop_duplicates("symbol").symbol_days.sum(), "whipsaw10": (g.nb <= 10).mean(), "whipsaw20": (g.nb <= 20).mean(), "median_bars": g.nb.median(),
                          "ride_mean": r.mean(), "ride_median": r.median(), "ride_hit": (r > 0).mean(), "top10_share_of_gross_wins": r[-len(r) // 10:].sum() / r[r > 0].sum(), "ride_sd": r.std()})
    t = z.groupby(["tf", "seed"])[["ride", "nb", "symbol", "symbol_days"]].apply(st).reset_index()
    rows = []
    for tf, g in t.groupby("tf"):
        real, sim = g[g.seed == -1].iloc[0], g[g.seed >= 0]
        for k in t.columns[2:]:
            rows.append(dict(tf=tf, statistic=k, real=real[k], coin_flip_mean=sim[k].mean(), coin_flip_min=sim[k].min(), coin_flip_max=sim[k].max(), draws=draws))
    save(pd.DataFrame(rows), "coin_flip_benchmark")


def main():
    build()
    d5, d1, b5, b1 = ps.load("cross", "5m"), ps.load("cross", "1m"), allbars("5m"), allbars("1m")
    print(d5.attrs, d1.attrs)
    # self-check: combo() must equal ps.contrast_table()
    m = d5.align_closed == 2, d5.align_closed == 0
    a, c = combo([({}, d5, "60m", [(m[0], 1), (m[1], -1)])]), ps.contrast(d5, *m, "60m")
    assert np.allclose(a[["d_excess", "d_lo", "h_hi", "h_p"]].astype(float), c[["d_excess", "d_lo", "h_hi", "h_p"]].astype(float))
    q1_theory(d5, b5)
    q2_tape(d5, b5)
    q3_interaction(d5, b5)
    q3_interaction(d5, b5, "align_live", "theory_x_alignment_live")
    q4_session(d5, b5, d1, b1)
    for tf, d, b in (("5m", d5, b5), ("1m", d1, b1)):
        q5_counts(d, b, tf)
        q5_predictive(d, b, tf)
        q6_meaning(d, b, tf)
        q7_filters(d, b, tf)
    robustness(d5, b5, d1, b1)
    coin_flip()


if __name__ == "__main__":
    main()
