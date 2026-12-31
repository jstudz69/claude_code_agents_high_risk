"""Analyst 6, question B: WHEN does the re-entry strategy work? Research only.

    python3 analysis_6.py --stage discovery   # discovery columns only (used to fix the combined rules)
    python3 analysis_6.py                     # everything -> tables/6_*.csv, console summary
Contrasts were fixed from the lead's list before any holdout number was seen. Cut points (terciles for 5m, medians for 1m)
come from DISCOVERY strategy trades only and are applied unchanged to the holdout and to the comparison group.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pb_stats as ps

OUT = os.environ.get("PB_TABLES", "/mnt/project-files/prime-bands-backtest/tables/")
MAIN, EXITS = ["30m", "60m", "to1555"], ["mid_epi", "sma_mid_cross"]
pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 400, "display.max_colwidth", 60)


def features(s):
    """Derived columns; everything here is known at T."""
    d = s.direction
    bw = s["tf5m_bandwidth_pct"].where(s.tf == "5m", s["tf1m_bandwidth_pct"])
    s = s.assign(bandwidth=bw, any_weak=((s.a_weak == 1) | (s.b_weak == 1)).astype(float),
                 px_both=((s.a_price_agrees == 1) & (s.b_price_agrees == 1)).astype(float),
                 col_both=((s.a_colour_agrees == 1) & (s.b_colour_agrees == 1)).astype(float).where(s.a_colour_agrees.notna() & s.b_colour_agrees.notna()),
                 min_dist=np.minimum(s.a_sma9_dist * 1, s.b_sma9_dist * 1),
                 own_move=d * s.px_vs_prior_close_bps, own_move_atr=d * s.px_vs_prior_close_bps / 100 / s.atr20_pct,
                 qqq_move=d * s.qqq_vs_prior_close_bps, vwap_side=d * s.px_vs_vwap_bps,
                 tape_dir=s.tape.map({"up": 1, "down": -1, "mixed": 0}) * d,
                 theory_dir=s.tech_theory.map({"bullish": 1, "bearish": -1, "neutral": 0}) * d,
                 mkt_dir=np.where(s.market_theory == 1, 1, -1) * d, rth=s.session != "pre")
    return s


CUT_COLS = ["a_sma9_dist", "b_sma9_dist", "a_age_bars", "b_age_bars", "ep_bars", "ep_max_depth_hb", "room_atr", "atr20_pct", "bandwidth",
            "liq_dollar_vol_1m"]


def cut_points(strat, tf):
    f = strat[strat.split == "discovery"]
    q = (1 / 3, 2 / 3) if tf == "5m" else (0.5, 0.5)
    return {c: tuple(f[c].quantile(list(q))) for c in CUT_COLS if f[c].notna().any()}


def contrasts(x, cuts, tf):
    """{label: (mask_a, mask_b)}: always 'first minus second'."""
    lab = "third" if tf == "5m" else "half"
    lo = lambda c: x[c] <= cuts[c][0]
    hi = lambda c: x[c] > cuts[c][1]
    L, S, T = x.direction == 1, x.direction == -1, x.group == "tech"
    early = x.min_since_prev_same_dir
    p = {
        "1 pre-market vs regular hours": (~x.rth, x.rth),
        "1 09:30-11:30 vs rest of regular hours": (x.session.isin(["open", "morning"]), x.session.isin(["midday", "afternoon"])),
        "1 midday vs afternoon": (x.session == "midday", x.session == "afternoon"),
        "2 long vs short": (L, S),
        "2 tech vs control": (T, ~T),
        "3 tech theory with vs against, tech": (T & (x.theory_dir == 1), T & (x.theory_dir == -1)),
        "3 tech theory with vs against, controls (placebo)": (~T & (x.theory_dir == 1), ~T & (x.theory_dir == -1)),
        "3 tech theory with vs against, all": (x.theory_dir == 1, x.theory_dir == -1),
        "3 market theory with vs against": (x.mkt_dir == 1, x.mkt_dir == -1),
        "3 QQQ tape with vs against": (x.tape_dir == 1, x.tape_dir == -1),
        "4 both larger timeframes strong vs any weak": (x.any_weak == 0, x.any_weak == 1),
        "4 price agrees on both vs not": (x.px_both == 1, x.px_both == 0),
        "4 midline colours agree on both vs not": (x.col_both == 1, x.col_both == 0),
        f"4 smaller larger-TF SMA far vs near midline ({lab}s)": (hi("a_sma9_dist"), lo("a_sma9_dist")),
        f"4 bigger larger-TF SMA far vs near midline ({lab}s)": (hi("b_sma9_dist"), lo("b_sma9_dist")),
        f"4 smaller larger-TF trend young vs old ({lab}s)": (lo("a_age_bars"), hi("a_age_bars")),
        f"4 bigger larger-TF trend young vs old ({lab}s)": (lo("b_age_bars"), hi("b_age_bars")),
        f"5 dip short vs long ({lab}s)": (lo("ep_bars"), hi("ep_bars")),
        f"5 dip shallow vs deep ({lab}s)": (lo("ep_max_depth_hb"), hi("ep_max_depth_hb")),
        "5 price back inside first vs not": (x.px_reentered_first.astype(bool), ~x.px_reentered_first.astype(bool)),
        "5 price back 3+ bars before SMA vs 1-2": (x.px_reentry_lead_bars >= 3, x.px_reentry_lead_bars.between(1, 2)),
        f"5 room to midline large vs small, ATR ({lab}s)": (hi("room_atr"), lo("room_atr")),
        f"6 prior-day ATR% high vs low ({lab}s)": (hi("atr20_pct"), lo("atr20_pct")),
        f"6 band width wide vs narrow ({lab}s)": (hi("bandwidth"), lo("bandwidth")),
        "7 right vs wrong side of 1h SMA 200": (x.right_side_sma200 == 1, x.right_side_sma200 == 0),
        "7 own VWAP side with vs against": (x.vwap_side > 0, x.vwap_side < 0),
        "8 first signal of the day vs later": (x.first_today == 1, x.first_today == 0),
        "8 previous same-side setup within 4h vs longer ago": (early <= 240, early > 240),
        "10 QQQ day move with vs against": (x.qqq_move > 0, x.qqq_move < 0),
        "10 QQQ up vs down on the day": (x.qqq_vs_prior_close_bps > 0, x.qqq_vs_prior_close_bps < 0),
        "7/10 own day move with vs against": (x.own_move > 0, x.own_move < 0),
        "10 longs: name up vs down on the day": (L & (x.own_move > 0), L & (x.own_move < 0)),
        "10 shorts: name down vs up on the day": (S & (x.own_move > 0), S & (x.own_move < 0)),
    }
    if tf == "1m":
        p["9 dollar volume above vs below median"] = (hi("liq_dollar_vol_1m"), lo("liq_dollar_vol_1m"))
        p["9 dollar volume over vs under $100k a minute"] = (x.liq_dollar_vol_1m >= 1e5, x.liq_dollar_vol_1m < 1e5)
    return p


def disc_only(t):
    return t[[c for c in t if not c.startswith("h_") and c not in ("holds", "holds_strict")]]


def show(t, cols=None, stage="all"):
    keep = cols or ["contrast", "outcome", "d_n_a", "d_n_b", "d_days_a", "d_days_b", "d_mean_a", "d_mean_b", "d_excess", "d_lo", "d_hi", "d_p",
                    "d_q", "h_n_a", "h_n_b", "h_mean_a", "h_mean_b", "h_excess", "h_lo", "h_hi", "h_p", "holds"]
    print((disc_only(t) if stage == "discovery" else t).reindex(columns=[c for c in keep if stage != "discovery" or not c.startswith("h")])
          .round(3).to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=["all", "discovery"])
    stage = ap.parse_args().stage
    for tf in ("5m", "1m"):
        s = features(ps.load("setup", tf))
        st = s[s.is_strategy].copy()
        cuts = cut_points(st, tf)
        print(f"\n===== {tf}  cut points", {k: tuple(round(z, 3) for z in v) for k, v in cuts.items()})
        P = contrasts(st, cuts, tf)
        main_t = ps.contrast_table(st, P, MAIN)
        exit_t = ps.contrast_table(st, P, EXITS)
        for n, t in (("main", main_t), ("exits", exit_t)):
            print("---", n)
            show(t, stage=stage)
        if stage == "discovery":
            worst_best(st, tf, stage)
            continue
        finish(s, st, cuts, tf, main_t, exit_t)


WB = ["direction", "rth", "is_tech", "theory_dir", "tape_dir", "any_weak", "px_both", "col_both", "a_sma9_dist", "b_sma9_dist", "a_age_bars",
      "b_age_bars", "ep_bars", "ep_max_depth_hb", "px_reentry_lead_bars", "room_atr", "atr20_pct", "bandwidth", "right_side_sma200",
      "vwap_side", "first_today", "qqq_move", "own_move", "own_move_atr", "liq_dollar_vol_1m", "min_since_prev_same_dir"]


def worst_best(st, tf, stage="all"):
    """Discovery only, descriptive. Worst / middle / best fifth by 60m return, in bps and in ATR units."""
    f = st[st.split == "discovery"].assign(is_tech=lambda z: (z.group == "tech").astype(float), rth=lambda z: z.rth.astype(float))
    out = []
    for unit, c in (("bps", "ret_60m"), ("atr", "retatr_60m")):
        q = f[c].rank(pct=True)
        w, m, b = f[q <= 0.2], f[(q > 0.2) & (q <= 0.8)], f[q > 0.8]
        for v in WB:
            if f[v].notna().sum() < 100:
                continue
            binary = f[v].dropna().nunique() <= 3
            agg = (lambda z: z.mean()) if binary else (lambda z: z.median())
            sd = f[v].rank().std()
            r = f[v].rank()
            out.append(dict(ranked_by=unit, feature=v, stat="mean" if binary else "median", worst20=agg(w[v]), middle60=agg(m[v]), best20=agg(b[v]),
                            best_minus_worst_sd=(r[b.index].mean() - r[w.index].mean()) / sd,
                            tails_minus_middle_sd=((r[b.index].mean() + r[w.index].mean()) / 2 - r[m.index].mean()) / sd,
                            n_worst=len(w), days_worst=w.date.nunique(), days_best=b.date.nunique(), mean_ret_worst=w.ret_60m.mean(),
                            mean_ret_best=b.ret_60m.mean()))
    t = pd.DataFrame(out)
    print("--- worst vs best fifth (discovery)")
    print(t.drop(columns=["n_worst", "days_worst", "days_best", "mean_ret_worst", "mean_ret_best"]).round(3).to_string(index=False))
    if stage == "all":
        t.to_csv(f"{OUT}6_worst_best_{tf}.csv", index=False)
    return t


KEY = {  # strongest three on DISCOVERY, chosen before the holdout was opened
    "price agrees on both": lambda x: (x.px_both == 1, x.px_both == 0),
    "QQQ day move with": lambda x: (x.qqq_move > 0, x.qqq_move < 0),
    "dip 17 bars or less": lambda x: (x.ep_bars <= 17, x.ep_bars > 17),
}
POSTHOC = {  # looked at AFTER the holdout: same sign in both splits and at least one p < 0.05 in the main table. Ideas only.
    "midline colours agree on both": lambda x: (x.col_both == 1, x.col_both == 0),
    "both larger timeframes strong": lambda x: (x.any_weak == 0, x.any_weak == 1),
}
RULES = {  # fixed on 5m DISCOVERY, scored once
    "R1 price agrees on both + QQQ day move with": lambda x: (x.px_both == 1) & (x.qqq_move > 0),
    "R2 price agrees on both + dip 17 bars or less": lambda x: (x.px_both == 1) & (x.ep_bars <= 17),
    "R3 all three": lambda x: (x.px_both == 1) & (x.qqq_move > 0) & (x.ep_bars <= 17),
}
ALLOUT = MAIN + EXITS


def diff(x, a, b, h, sp, unit="bps"):
    v, m = ps.excess(x, h, unit), (x.split == sp)
    return v[m & a].mean() - v[m & b].mean()


def robustness(st, conds, hs):
    """Point estimates only (a minus b, per split)."""
    subs = {"long": st.direction == 1, "short": st.direction == -1, "tech": st.group == "tech", "control": st.group != "tech", "pre-market": ~st.rth,
            "regular": st.rth, "clean data only": st.clean_60m & st.clean_240m & ~st.trunc5m_recent, "live agreement too": st.agree_state_live == "both_with"}
    rob = []
    for h in hs:
        for k, f in conds.items():
            a, b = f(st)
            for sn, m in {"all": pd.Series(True, st.index), **subs}.items():
                rob.append(dict(contrast=k, outcome=h, check=sn, d_n_a=(m & a & (st.split == "discovery")).sum(), d_n_b=(m & b & (st.split == "discovery")).sum(),
                                h_n_a=(m & a & (st.split == "holdout")).sum(), h_n_b=(m & b & (st.split == "holdout")).sum(),
                                d=diff(st[m], a[m], b[m], h, "discovery"), h=diff(st[m], a[m], b[m], h, "holdout")))
            rob.append(dict(contrast=k, outcome=h, check="in daily ATR x100", d=100 * diff(st, a, b, h, "discovery", "atr"), h=100 * diff(st, a, b, h, "holdout", "atr")))
            loo = [[diff(st[st.symbol != q], a[st.symbol != q], b[st.symbol != q], h, sp) for q in st.symbol.unique()] for sp in ("discovery", "holdout")]
            for fn, nm in ((min, "leave one symbol out: lowest"), (max, "leave one symbol out: highest")):
                rob.append(dict(contrast=k, outcome=h, check=nm, d=fn(loo[0]), h=fn(loo[1])))
            row = dict(contrast=k, outcome=h, check="without 5 most extreme days")
            for sp, q in (("discovery", "d"), ("holdout", "h")):
                z = ps.excess(st, h)[st.split == sp].groupby(st.date).sum().abs().nlargest(5).index
                m = ~st.date.isin(z)
                row[q] = diff(st[m], a[m], b[m], h, sp)
            rob.append(row)
    return pd.DataFrame(rob)


def finish(s, st, cuts, tf, main_t, exit_t):
    save = lambda t, name: t.to_csv(f"{OUT}6_{name}_{tf}.csv", index=False)
    save(main_t, "contrasts_main"); save(exit_t, "contrasts_exits")
    save(pd.DataFrame([(k, *v) for k, v in cuts.items()], columns=["feature", "low_cut", "high_cut"]), "cut_points")
    P = contrasts(st, cuts, tf)
    agree_t = ps.contrast_table(st, P, MAIN, base="agree")
    save(agree_t, "contrasts_vs_agree_baseline")
    print("--- agree-baseline: smallest q", agree_t.d_q.min(), "holds", int(agree_t.holds.sum()))

    # is there any carry-over from discovery to holdout across ALL contrasts?
    rows = []
    for h, g in pd.concat([main_t, exit_t]).groupby("outcome", sort=False):
        g = g[g.d_excess.notna() & g.h_excess.notna()]
        rows.append(dict(outcome=h, contrasts=len(g), same_sign=int((np.sign(g.d_excess) == np.sign(g.h_excess)).sum()),
                         corr=g.d_excess.corr(g.h_excess), disc_p05=int((g.d_p < .05).sum()), hold_p05=int((g.h_p < .05).sum()),
                         median_halfwidth_d=((g.d_hi - g.d_lo) / 2).median(), median_halfwidth_h=((g.h_hi - g.h_lo) / 2).median(),
                         holds=int(g.holds.sum())))
    summ = pd.DataFrame(rows)
    save(summ, "carry_over"); print(summ.round(2).to_string(index=False))

    # levels
    x = st.assign(all="all", side=st.direction.map({1: "long", -1: "short"}), period=np.where(st.rth, "regular", "pre"))
    lev = pd.concat([ps.cell_table(x, by, h, base=b).assign(cell=lambda t: t[by].astype(str).agg(" / ".join, axis=1), base=b).drop(columns=by)
                     for by in (["all"], ["session"], ["period", "side"], ["group", "side"]) for b in ("drift", "agree") for h in ALLOUT
                     if not (b == "agree" and h in EXITS)])
    save(lev, "levels")
    c = ["cell", "base", "outcome", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "d_hit", "d_net2", "h_n", "h_days", "h_excess", "h_lo", "h_hi", "h_hit", "h_net2", "holds"]
    print(lev[(lev.base == "drift") & lev.outcome.isin(["60m", "mid_epi"])][c].round(2).to_string(index=False))

    # rules
    rr = []
    for k, f in RULES.items():
        m = f(st)
        for h in ALLOUT:
            t = ps.cell_table(st[m].assign(rule=k), ["rule"], h, min_events=60 if tf == "1m" else 100).iloc[0].to_dict()
            for sp, p in (("discovery", "d_"), ("holdout", "h_")):
                r = ps.raw(st[m & (st.split == sp)], h).dropna()
                t[p + "gross"], t[p + "median_raw"], t[p + "vs_rest"] = r.mean(), r.median(), diff(st, m, ~m, h, sp)
            rr.append(t)
    rr = pd.DataFrame(rr)
    save(rr, "rules")
    c = ["rule", "outcome"] + [p + q for p in ("d_", "h_") for q in ("n", "days", "gross", "net2", "net5", "excess", "lo", "hi", "p", "hit", "vs_rest")]
    print(rr[c].round(2).to_string(index=False))
    print(ps.contrast_table(st, {k: (f(st), ~f(st)) for k, f in RULES.items()}, ALLOUT, min_events=60 if tf == "1m" else 100)[
        ["contrast", "outcome", "d_excess", "d_p", "h_excess", "h_lo", "h_hi", "h_p"]].round(2).to_string(index=False))

    # the three key conditions: strategy vs the opposite-agreement group vs mixed, and robustness
    g = []
    for name, sub in (("strategy", st), ("both_against", s[s.agree_state == "both_against"]), ("mixed", s[s.agree_state == "mixed"])):
        g.append(ps.contrast_table(sub, {k: f(sub) for k, f in KEY.items()}, ALLOUT).assign(sample=name))
    g = pd.concat(g); save(g, "key_by_agree_state")
    c = ["sample", "contrast", "outcome", "d_n_a", "d_n_b", "d_excess", "d_lo", "d_hi", "d_p", "h_n_a", "h_n_b", "h_excess", "h_lo", "h_hi", "h_p", "holds"]
    print(g[c].round(2).to_string(index=False))
    rob = robustness(st, KEY, ("60m", "to1555", "mid_epi", "sma_mid_cross")); save(rob, "key_robustness")
    print(rob.round(1).to_string(index=False))
    if tf == "5m":
        rob = robustness(st, POSTHOC, ("30m", "60m")); save(rob, "posthoc_robustness")
        ph = pd.concat([ps.contrast_table(sub, {k: f(sub) for k, f in POSTHOC.items()}, ALLOUT).assign(sample=n) for n, sub in
                        (("strategy", st), ("both_against", s[s.agree_state == "both_against"]), ("mixed", s[s.agree_state == "mixed"]))])
        save(ph, "posthoc_by_agree_state")
        z = st.assign(col=st.col_both.map({1: "colours agree", 0: "colours do not agree"}), weak=st.any_weak.map({0: "both strong", 1: "any weak"}),
                      young=np.where(st.b_age_bars <= cuts["b_age_bars"][0], "4h trend young", np.where(st.b_age_bars > cuts["b_age_bars"][1], "4h trend old", "4h trend middle")))
        pl = pd.concat([ps.cell_table(z, [v], h).rename(columns={v: "cell"}) for v in ("col", "weak", "young") for h in ALLOUT])
        save(pl, "posthoc_levels")
        print("--- posthoc levels"); print(pl[["cell", "outcome", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "d_net2", "d_net5", "h_n", "h_days", "h_excess", "h_lo", "h_hi", "h_net2", "h_net5"]].round(1).to_string(index=False))
        print(z[["col_both", "any_weak", "b_age_bars", "b_sma9_dist"]].corr("spearman").round(2))
        print("--- posthoc"); print(rob.round(1).to_string(index=False)); print(ph[c].round(2).to_string(index=False))
    worst_best(st, tf)


if __name__ == "__main__":
    main()
