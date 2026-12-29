"""Analyst 5: does the Prime Bands re-entry strategy work? Research only. Writes tables/5_*.csv.
Usage: python3 analysis_5.py [output folder]"""
import os
import sys

import numpy as np
import pandas as pd

import pb_stats as ps

OUT = sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/prime-bands-backtest/tables/"
HOR = ["15m", "30m", "60m", "120m", "to1555"]
EXITS = ["mid", "mid_epi", "band", "r2", "sma_mid_cross", "trail"]
SPLITS = (("discovery", "d_"), ("holdout", "h_"))
pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 300)


def save(t, name):
    t.to_csv(os.path.join(OUT, f"5_{name}.csv"), index=False, float_format="%.4f")
    return t


def sides(d):
    """Stack pooled, long and short so one table (one BH family) covers all three."""
    return pd.concat([d.assign(leg="both"), d[d.direction > 0].assign(leg="long"), d[d.direction < 0].assign(leg="short")],
                     ignore_index=True)


def cells(d, by, outcomes, base="drift"):
    t = pd.concat([ps.cell_table(d, by, h, base=base) for h in outcomes], ignore_index=True)
    return ps._verdict(t.drop(columns=["d_q", "h_p1", "holds", "holds_strict"]))


def add_drift(d):
    """drift_X = signed market drift over each trade's own holding time (same symbol, session, split), piecewise linear in minutes
    from the fixed-horizon baselines; trend_X = the same from the 'any bar while both agree' baseline; xd_X = return minus drift."""
    for x in EXITS:
        m = d[f"exit_minutes_{x}"].to_numpy(float)
        for name, pre, hs, sg in (("drift", "splitbase_", [5, 15, 30, 60, 120, 240], d.direction.to_numpy(float)),
                                  ("trend", "splitagree_", [5, 15, 30, 60, 120], 1.0)):
            Y = np.column_stack([np.zeros(len(d))] + [d[f"{pre}{h}m"].to_numpy(float) for h in hs])
            X = np.array([0] + hs, float)
            k = np.clip(np.searchsorted(X, np.nan_to_num(m), side="right") - 1, 0, len(X) - 2)
            r = np.arange(len(d))
            d[f"{name}_{x}"] = (Y[r, k] + (Y[r, k + 1] - Y[r, k]) * (m - X[k]) / (X[k + 1] - X[k])) * sg
        d[f"xd_{x}"] = d[f"ret_{x}"] - d[f"drift_{x}"]
        d[f"xt_{x}"] = d[f"ret_{x}"] - d[f"trend_{x}"]
    return d


def exit_stats(s, x):
    """Trader statistics of one exit rule on one set of trades."""
    r = s[f"ret_{x}"]
    s, r = s[r.notna()], r.dropna()
    if not len(r):
        return {"n": 0}
    n2, why = r - 2, s[f"exit_reason_{x}"]
    m, lo, hi, p = ps._boot([(n2.to_numpy(), s.date.to_numpy())]) if s.date.nunique() > 1 else [np.nan] * 4
    out = dict(n=len(r), days=s.date.nunique(), gross=r.mean(), median=r.median(), net2=n2.mean(), net2_lo=lo, net2_hi=hi, net2_p=p,
               net5=r.mean() - 5, win=(r > 0).mean(), win_net2=(n2 > 0).mean(), avg_win=r[r > 0].mean(), avg_loss=r[r < 0].mean(),
               R=s[f"R_{x}"].mean(), n_R=s[f"R_{x}"].notna().sum(), hold_med=s[f"exit_minutes_{x}"].median(),
               drift=s[f"drift_{x}"].mean(), trend_drift=s[f"trend_{x}"].mean())
    # "always long" over the same holding times
    out["long_only_drift"] = (s[f"drift_{x}"] * s.direction).mean()
    for w in ("target", "stop", "breakeven", "sma_cross", "close", "no_room"):
        out["pct_" + w] = (why == w).mean()
    return out


def exit_table(groups, exits=EXITS):
    rows = []
    for lab, g in groups.items():
        for leg, s in (("both", g), ("long", g[g.direction > 0]), ("short", g[g.direction < 0])):
            for x in exits:
                for sp, _ in SPLITS:
                    rows.append(dict(group=lab, leg=leg, exit=x, split=sp, **exit_stats(s[s.split == sp], x)))
    return pd.DataFrame(rows)


def streak(neg):
    best = cur = 0
    for v in neg:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def trader_view(st, x, all_dates, first):
    """Per split: distribution, concentration, daily P&L (equal size per trade, bps net of 2 and gross)."""
    rows, curve = [], []
    s = st[st[f"ret_{x}"].notna()].sort_values(["event_t", "symbol"])
    held = s[f"exit_minutes_{x}"] if f"exit_minutes_{x}" in s else s[f"elapsed_{x}"]
    s = s.assign(n2=s[f"ret_{x}"] - 2, n5=s[f"ret_{x}"] - 5, g=s[f"ret_{x}"], t0=s.event_t + s.entry_delay_min, held=held)
    for sp, _ in SPLITS:
        q = s[s.split == sp]
        days = [k for k in all_dates if (k >= first) == (sp == "holdout")]
        days = [k for k in days if k >= s.date.min()]
        day = q.groupby("date").n2.sum().reindex(days, fill_value=0)
        nt = q.groupby("date").size().reindex(days, fill_value=0)
        traded = day[nt > 0]
        top = q.n2.sort_values(ascending=False)
        k = max(int(round(len(top) * 0.1)), 1)
        t1 = (q.t0 + q.held).to_numpy()
        conc = [((q.t0.to_numpy() <= t) & (t1 > t)).sum() for t in q.t0]
        cum = day.cumsum()
        r = dict(exit=x, split=sp, n=len(q), sample_days=len(days), days_with_trades=int((nt > 0).sum()), trades_per_day=len(q) / len(days),
                 max_trades_day=nt.max(), max_open_at_once=max(conc))
        r.update({f"p{c}": np.percentile(q.n2, c) for c in (1, 5, 10, 25, 50, 75, 90, 95, 99)})
        r.update(total_net2=q.n2.sum(), total_net5=q.n5.sum(), total_gross=q.g.sum(), top10pct_sum=top[:k].sum(), rest_sum=top[k:].sum(),
                 top10_share_of_gross_wins=top[:k].sum() / top[top > 0].sum(), day_mean=day.mean(), day_median_traded=traded.median(),
                 best_day=day.max(), worst_day=day.min(), worst_date=day.idxmin(), pct_traded_days_pos=(traded > 0).mean(),
                 losing_streak_trades=streak(q.n2 < 0), losing_streak_days=streak(traded < 0),
                 max_drawdown=(cum - np.maximum(cum.cummax(), 0)).min(), total_without_5_best_days=day.sum() - day.nlargest(5).sum())
        rows.append(r)
        curve.append(pd.DataFrame(dict(exit=x, split=sp, date=days, trades=nt.to_numpy(), day_net2=day.to_numpy(),
                                       day_gross=q.groupby("date").g.sum().reindex(days, fill_value=0).to_numpy())))
    c = pd.concat(curve, ignore_index=True)
    c["cum_net2"], c["cum_gross"] = c.day_net2.cumsum(), c.day_gross.cumsum()
    c["cum_net2_in_split"] = c.groupby("split").day_net2.cumsum()
    sym = s.groupby(["group", "symbol", "split"]).n2.agg(["size", "mean", "sum"]).unstack("split")
    sym.columns = [f"{'d' if b == 'discovery' else 'h'}_{a}" for a, b in sym.columns]
    return pd.DataFrame(rows), c, sym.reset_index().assign(exit=x)


def run(tf):
    s = add_drift(ps.load("setup", tf))
    first, all_dates = ps.split_dates(tf)
    st = s[s.is_strategy].copy()
    rth = st[st.session != "pre"]
    clean = st[st.clean_60m & st.clean_240m & ~st.trunc5m_recent]
    print(f"\n######## {tf}: {len(s)} re-entries, {len(st)} strategy, holdout from {first}; agree baseline missing on "
          f"{st.splitagree_30m.isna().sum()} strategy rows")
    show = ["leg", "outcome", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "d_hit", "d_q", "h_n", "h_days", "h_excess", "h_lo", "h_hi", "h_hit", "holds"]

    # 1 fixed horizons: raw, excess vs random bar, excess vs any agreeing bar
    fixed = []
    for var, d in (("all hours", st), ("regular hours only", rth), ("first_today only", st[st.first_today == 1]), ("clean only", clean),
                   ("live agreement", s[s.agree_state_live == "both_with"])):
        d = sides(d)
        for base in ("drift", "agree"):
            t = cells(d, ["leg"], HOR, base)
            for sp, p in SPLITS:
                g = d[d.split == sp].groupby("leg")
                raw = pd.DataFrame({h: g[f"ret_{h}"].mean() for h in HOR}).stack().rename(p + "raw").reset_index()
                raw.columns = ["leg", "outcome", p + "raw"]
                t = t.merge(raw, on=["leg", "outcome"], how="left")
            fixed.append(t.assign(variant=var, base={"drift": "random bar", "agree": "any agreeing bar"}[base]))
            if var in ("all hours", "regular hours only"):
                print(f"\n1. {var} vs {base}\n", t[show + ["d_raw", "h_raw"]].round(2).to_string(index=False))
    save(pd.concat(fixed, ignore_index=True), f"fixed_horizons_{tf}")

    # 2 agreement filter
    pairs = {}
    for leg, m in (("both", s.direction != 0), ("long", s.direction > 0), ("short", s.direction < 0)):
        for other in ("both_against", "mixed"):
            pairs[f"{leg}: with vs {other}"] = (m & (s.agree_state == "both_with"), m & (s.agree_state == other))
    allc = []
    for var, m in (("all hours", s.session != ""), ("regular hours only", s.session != "pre")):
        t = ps.contrast_table(s, {k: (a & m, b & m) for k, (a, b) in pairs.items()}, ["30m", "60m", "to1555"])
        allc.append(t.assign(variant=var))
        print(f"\n2. filter, {var}\n", t[["contrast", "outcome", "d_n_a", "d_n_b", "d_mean_a", "d_mean_b", "d_excess", "d_p", "d_q", "h_n_a", "h_n_b", "h_mean_a", "h_mean_b", "h_excess", "h_p", "holds"]].round(2).to_string(index=False))
    save(pd.concat(allc, ignore_index=True), f"filter_contrasts_{tf}")

    # 3 exits
    ex = []
    for var, f in (("all hours", lambda d: d), ("regular hours only", lambda d: d[d.session != "pre"])):
        t = exit_table({g: f(s[s.agree_state == g]) for g in ("both_with", "both_against", "mixed")})
        ex.append(t.assign(variant=var))
    for var, d in (("first_today only", st[st.first_today == 1]), ("clean only", clean), ("live agreement", s[s.agree_state_live == "both_with"])):
        ex.append(exit_table({"both_with": d}).assign(variant=var))
    nr = []
    for x in EXITS:
        nr.append(exit_table({"both_with": st[st[f"exit_reason_{x}"] != "no_room"]}, [x]))
    ex.append(pd.concat(nr).assign(variant="without no_room"))
    ex = save(pd.concat(ex, ignore_index=True), f"exit_rules_{tf}")
    v = ex[ex.group == "both_with"]
    print("\n3. exits, all hours\n", v[v.variant == "all hours"].drop(columns=["group", "variant", "net5", "n_R", "win_net2"]).round(2).to_string(index=False))
    pv = ex.pivot_table(index=["variant", "group", "leg", "exit"], columns="split", values="net2")
    print("\n   net2 by variant and group\n", pv.unstack("exit").round(1).to_string())
    save(cells(sides(st), ["leg"], EXITS), f"exit_significance_gross_{tf}")
    xc = ps.contrast_table(s, pairs, [f"xd_{x}" for x in EXITS])
    save(xc, f"exit_contrasts_drift_adjusted_{tf}")
    print("\n   exits, drift-adjusted with vs others\n", xc[["contrast", "outcome", "d_mean_a", "d_mean_b", "d_excess", "d_p", "d_q", "h_mean_a", "h_mean_b", "h_excess", "h_p", "holds"]].round(2).to_string(index=False))
    xt = cells(sides(st), ["leg"], [f"xt_{x}" for x in EXITS])
    save(xt, f"exit_vs_trend_drift_{tf}")
    print("\n   exits minus trend drift over the same holding time\n", xt[show].round(2).to_string(index=False))
    rr = pd.concat([d.groupby("split")[["r_reached_1", "r_reached_2", "r_reached_3"]].agg(["mean", "count"])
                    .pipe(lambda k: k.set_axis([f"{a}_{b}" for a, b in k.columns], axis=1)).reset_index().assign(group=g, leg=leg)
                    for g in ("both_with", "both_against", "mixed") for leg, d in ((l, k[k.agree_state == g]) for l, k in
                    (("both", s), ("long", s[s.direction > 0]), ("short", s[s.direction < 0])))])
    print("\n   R reached\n", save(rr, f"r_reached_{tf}").round(3).to_string(index=False))

    # 4 trader's view: exit ranked on discovery net of 2 bps, pooled, all hours; then the plain 60m hold
    rank = v[(v.variant == "all hours") & (v.leg == "both") & (v.split == "discovery")].sort_values("net2", ascending=False)
    best = rank.exit.iloc[0]
    print("\n4. discovery ranking:", rank[["exit", "net2"]].round(2).to_dict("records"))
    tv, cu, sy = [], [], []
    for var, d in (("all hours", st), ("regular hours only", rth), ("long", st[st.direction > 0]), ("short", st[st.direction < 0])):
        for x in (best, "60m"):
            a, c, y = trader_view(d, x, all_dates, first)
            tv.append(a.assign(variant=var)); cu.append(c.assign(variant=var)); sy.append(y.assign(variant=var))
    tv = save(pd.concat(tv, ignore_index=True), f"trader_view_{tf}")
    print(tv.round(2).set_index(["variant", "exit", "split"]).T.to_string())
    save(pd.concat(cu, ignore_index=True), f"equity_curve_{tf}")
    sy = save(pd.concat(sy, ignore_index=True), f"per_symbol_{tf}")
    print(sy[sy.variant == "all hours"].round(1).to_string(index=False))

    # headline robustness: leave one symbol out, drop the 5 best / most extreme days
    rows = []
    for x in (best, "60m"):
        d = st[st[f"ret_{x}"].notna()]
        for leg, g in (("both", d), ("long", d[d.direction > 0]), ("short", d[d.direction < 0])):
            for sp, _ in SPLITS:
                q = g[g.split == sp]
                r, by = q[f"ret_{x}"] - 2, None
                loo = {k: r[q.symbol != k].mean() for k in q.symbol.unique()}
                dd = r.groupby(q.date).sum()
                rows.append(dict(exit=x, leg=leg, split=sp, net2=r.mean(), loo_min=min(loo.values()), loo_min_symbol=min(loo, key=loo.get),
                                 loo_max=max(loo.values()), drop5_best_days=r[~q.date.isin(dd.nlargest(5).index)].mean(),
                                 drop5_extreme_days=r[~q.date.isin(dd.abs().nlargest(5).index)].mean(),
                                 tech=r[q.group == "tech"].mean(), control=r[q.group == "control"].mean(),
                                 winsor_1_99=r.clip(r.quantile(.01), r.quantile(.99)).mean()))
    print("\n   robustness\n", save(pd.DataFrame(rows), f"robustness_{tf}").round(2).to_string(index=False))

    # whole sample together: not a test, only the tightest bound on the size of any effect
    rows = []
    for var, d in (("all hours", st), ("regular hours only", rth)):
        for leg, g in (("both", d), ("long", d[d.direction > 0]), ("short", d[d.direction < 0])):
            for lab, v in [(f"{h} vs {b}", ps.excess(g, h, base=b)) for h in ("30m", "60m", "to1555") for b in ("drift", "agree")] + \
                          [(f"{x} net2", g[f"ret_{x}"] - 2) for x in EXITS] + [("60m net2", g.ret_60m - 2)]:
                k = v.notna()
                m, lo, hi, p = ps._boot([(v[k].to_numpy(), g.date[k].to_numpy())])
                rows.append(dict(variant=var, leg=leg, measure=lab, n=k.sum(), days=g.date[k].nunique(), mean=m, lo=lo, hi=hi, p=p))
    print("\n   whole sample\n", save(pd.DataFrame(rows), f"whole_sample_bounds_{tf}").round(2).to_string(index=False))

    # 5 late entry: levels, and paired difference on the same trades
    outs = [f"{p}{h}" for h in ("30m", "60m") for p in ("", "late3_", "late6_", "late12_")]
    t = cells(sides(st), ["leg"], outs)
    save(t, f"late_entry_{tf}")
    print("\n5. late entry\n", t[show].round(2).to_string(index=False))
    for h in ("30m", "60m"):
        for n in (3, 6, 12):
            st[f"dlate{n}_{h}"] = st[f"ret_late{n}_{h}"] - st[f"ret_{h}"]
    dl = [f"dlate{n}_{h}" for h in ("30m", "60m") for n in (3, 6, 12)]
    t = cells(sides(st), ["leg"], dl)
    print("\n   late minus on time, same trades\n", save(t, f"late_entry_paired_{tf}")[show].round(2).to_string(index=False))


if __name__ == "__main__":
    for tf in ("1m", "5m"):
        run(tf)
