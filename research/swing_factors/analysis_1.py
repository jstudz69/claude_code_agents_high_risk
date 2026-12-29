"""Analyst 1: sector gate x chart score on 2020-2026 (long history). Research only.

python3 analysis_1.py [out_dir]     # ~3 min; --checks runs only the checks; writes tables/1_*.csv and prints them
Statistics come from sf_stats (same draws, p-values and fresh rule); `boot` generalises st.contrast to any weighted sum of cell
means so the 2x2 interaction can be tested. `selfcheck` proves it equals st.cell_table / st.contrast.
Cells and contrasts below were fixed from the questions before any holdout number was read.
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sf_stats as st  # noqa: E402

OUT = os.path.join(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1][0] != "-" else "/mnt/project-files/swing-factors-backtest", "tables")
VIEWS = ("state", "fresh")
pd.set_option("display.width", 230, "display.max_columns", 60, "display.max_rows", 500, "display.float_format", "{:.3f}".format)


class Study:
    def __init__(self, p, side):
        self.p, self.k = p, {"l": 1, "s": -1}[side]
        self.side, self.sp, self.blk = side, p.split.to_numpy(str), p.block.to_numpy()
        self.day = p.date.to_numpy()
        self.cache = {}

    def mask(self, name, m, view):
        """m is 1 / 0 / NaN (unknown)."""
        if (name, view) not in self.cache:
            m = pd.Series(np.asarray(m, float))
            self.cache[name, view] = st.fresh_mask(self.p, m) if view == "fresh" else (m == 1).to_numpy()
        return self.cache[name, view]

    def boot(self, terms, outcome, view, where, splits=("discovery", "holdout"), full=False):
        """terms: list of (weight, name, state). Weighted sum of cell means; whole months are resampled for all cells together."""
        v = self.p[outcome].to_numpy(float)
        keep = np.isfinite(v) & np.asarray(where, bool)
        rows = []
        for s in splits:
            ks = keep & (self.sp == s) if s != "all" else keep
            u = np.unique(self.blk[ks])
            w = st._draws(len(u), st.DRAWS, st.SEED)
            theta, star, ns, used, med, dd = 0.0, 0.0, [], np.zeros(len(u), bool), 0.0, []
            for a, nm, m in terms:
                i = np.flatnonzero(self.mask(nm, m, view) & ks)
                S, N = st._sums(v[i], np.searchsorted(u, self.blk[i]), len(u))
                with np.errstate(invalid="ignore", divide="ignore"):
                    star = star + a * ((w @ S) / (w @ N))
                x = v[i]
                theta += a * (x.mean() if len(i) else np.nan)
                med += a * (np.median(x) if len(i) else np.nan)
                ns.append(len(i)), dd.append(len(np.unique(self.day[i])))
                used |= N > 0
            lo, hi, pv = st._ci_p(theta, star)
            r = dict(split=s, n=ns[0], n_all="/".join(map(str, ns)), days=min(dd), blocks=int(used.sum()), eff=theta, median=med, lo=lo, hi=hi, p=pv)
            rows.append(r)
        return rows

    def table(self, items, outcomes, where, views=VIEWS, name=None):
        """items: dict label -> terms. One wide row per item x outcome x view, with discovery q and the evidence verdict."""
        R = []
        for lab, terms in items.items():
            for o in outcomes:
                for vw in views:
                    d, h = self.boot(terms, o, vw, where)
                    R.append(dict(item=lab, outcome=o, view=vw, n_disc=d["n_all"], n_hold=h["n_all"], days_disc=d["days"], days_hold=h["days"],
                                  blk_disc=d["blocks"], blk_hold=h["blocks"], disc=d["eff"], d_lo=d["lo"], d_hi=d["hi"], d_p=d["p"], hold=h["eff"],
                                  h_lo=h["lo"], h_hi=h["hi"], h_p=h["p"], d_med=d["median"], h_med=h["median"]))
        t = pd.DataFrame(R)
        t.insert(t.columns.get_loc("d_p") + 1, "d_q", st.bh(t.d_p))
        same = np.sign(t.disc) == np.sign(t.hold)
        cost = np.where(t.outcome.str.contains("ret_"), 10.0, self.cost_R)
        big = (t.disc.abs() > cost) & (t.hold.abs() > cost)
        conf = same & (t.d_q < .10) & (t.h_p / 2 < .10) & big
        sug = same & ((t.d_p < .10) | (t.h_p < .10))
        t["verdict"] = np.where(conf, "confirmed", np.where(sug & big, "suggestive", np.where(sug, "suggestive, under cost", "no evidence")))
        if name:
            save(t, name)
        return t


def save(t, name):
    os.makedirs(OUT, exist_ok=True)
    t.to_csv(os.path.join(OUT, f"1_{name}.csv"), index=False, float_format="%.5g")
    print(f"\n#### {name}")
    print(t.drop(columns=[c for c in ("d_lo", "d_hi", "h_lo", "h_hi", "blk_disc", "blk_hold", "days_disc", "days_hold") if c in t and len(t.columns) > 16]).to_string(index=False), flush=True)


def one(name, m):
    return [(1, name, m)]


def diff(a, b):
    return [(1, *a), (-1, *b)]


def masks(p, side, gate="gate_state"):
    """Every state used, 1 / 0 / NaN. Keys are prefixed by the gate so caches never mix."""
    k = 1 if side == "l" else -1
    kn = lambda x, *n: pd.Series(np.where(np.any([p[c].isna() for c in n], axis=0), np.nan, np.asarray(x, float)))
    P, G, S, D = side + "_pass", gate, side + "_score_no_setup", "daily_pb_side"
    g, c, d = p[G] == k, p[P] == 1, p[D] == k
    m = {"gate_pass": kn(g, G), "gate_neither": kn(p[G] == 0, G), "gate_opposite": kn(p[G] == -k, G), "gate_fail": kn(~g, G),
         "score_pass": kn(c, P), "score_fail": kn(~c, P), "nosetup_pass": kn(p[S] >= 5.5, S), "nosetup_fail": kn(p[S] < 5.5, S),
         "pb_pass": kn(d, D), "pb_fail": kn(~d, D),
         "both": kn(g & c, G, P), "score_only": kn(~g & c, G, P), "gate_only": kn(g & ~c, G, P), "neither": kn(~g & ~c, G, P),
         "score_opp_gate": kn(c & (p[G] == -k), G, P), "any_fail": kn(~(g & c), G, P),
         "both_nosetup": kn(g & (p[S] >= 5.5), G, S), "nosetup_only": kn(~g & (p[S] >= 5.5), G, S)}
    for b in ("<5", "5-7", "7-8.5", "8.5+"):
        m["score " + b] = kn(p[side + "_bin"] == b, side + "_bin")
    for lab, q in (("0-2", (0, 2)), ("2.5-5", (2.5, 5)), ("5.5-6.5", (5.5, 6.5)), ("7-8", (7, 8))):
        m["nosetup " + lab] = kn(p[S].between(*q), S)
    for comp, top in (("trend", 3), ("flow", 2), ("rs", 2), ("setup", 2), ("mom", 1)):
        for v, lab in ((top, "full"), (0, "zero")):
            m[f"{comp}_{lab}"] = kn(p[f"{side}_{comp}"] == v, f"{side}_{comp}")
    for a, x in (("both", g & c), ("score_only", ~g & c), ("gate_only", g & ~c), ("neither", ~g & ~c)):
        m[a + "+pb"], m[a + "-pb"] = kn(x & d, G, P, D), kn(x & ~d, G, P, D)
    drop = p.prior10 * k < -10
    for a, x in (("both", g & c), ("score_only", ~g & c), ("gate_only", g & ~c), ("neither", ~g & ~c), ("any_fail", ~(g & c)), ("score_fail", ~c),
                 ("score_pass", c), ("gate_fail", ~g), ("gate_pass", g), ("all", g | True)):
        m["drop&" + a], m["nodrop&" + a] = kn(drop & x, G, P, "prior10"), kn(~drop & x, G, P, "prior10")
    return m


def items_for(m, tag=""):
    n = lambda k: (tag + k, m[k])
    c = {}
    for k in ("gate_pass", "gate_neither", "gate_opposite", "score_pass", "score_fail", "score <5", "score 5-7", "score 7-8.5", "score 8.5+",
              "nosetup_pass", "nosetup_fail", "nosetup 0-2", "nosetup 2.5-5", "nosetup 5.5-6.5", "nosetup 7-8", "pb_pass", "pb_fail"):
        c["cell: " + k] = one(*n(k))
    for a, b in (("gate_pass", "gate_opposite"), ("gate_pass", "gate_fail"), ("score_pass", "score_fail"), ("score 8.5+", "score <5"), ("nosetup_pass", "nosetup_fail"),
                 ("trend_full", "trend_zero"), ("flow_full", "flow_zero"), ("rs_full", "rs_zero"), ("setup_full", "setup_zero"), ("mom_full", "mom_zero"),
                 ("pb_pass", "pb_fail")):
        c[f"diff: {a} - {b}"] = diff(n(a), n(b))
    q2 = {"cell: " + k: one(*n(k)) for k in ("both", "score_only", "gate_only", "neither", "both_nosetup")}
    for a, b in (("both", "score_only"), ("both", "gate_only"), ("both", "neither"), ("both_nosetup", "nosetup_only")):
        q2[f"diff: {a} - {b}"] = diff(n(a), n(b))
    q2["interaction: both - score_only - gate_only + neither"] = [(1, *n("both")), (-1, *n("score_only")), (-1, *n("gate_only")), (1, *n("neither"))]
    q3 = {"cell: " + a + s: one(*n(a + s)) for a in ("both", "score_only", "gate_only", "neither") for s in ("+pb", "-pb")}
    q3["diff: both+pb - both-pb"] = diff(n("both+pb"), n("both-pb"))
    q3["diff: neither+pb - neither-pb"] = diff(n("neither+pb"), n("neither-pb"))
    q3["diff: both+pb - neither-pb"] = diff(n("both+pb"), n("neither-pb"))
    v = {"cell: score_pass & gate opposite": one(*n("score_opp_gate")), "diff: both - score_pass & gate opposite": diff(n("both"), n("score_opp_gate")),
         "cell: any_fail": one(*n("any_fail")), "diff: both - any_fail": diff(n("both"), n("any_fail"))}
    v.update({f"cell: drop & {a}": one(*n("drop&" + a)) for a in ("all", "score_pass", "score_fail", "gate_pass", "gate_fail", "any_fail", "neither", "both")})
    for a, b in (("drop&score_fail", "drop&score_pass"), ("drop&gate_fail", "drop&gate_pass"), ("drop&any_fail", "nodrop&any_fail"), ("drop&any_fail", "drop&both")):
        v[f"diff: {a} - {b}"] = diff(n(a), n(b))
    return c, q2, q3, v


def headline(m, tag=""):
    n = lambda k: (tag + k, m[k])
    return {"both": one(*n("both")), "score_pass": one(*n("score_pass")), "gate_pass": one(*n("gate_pass")), "both - score_only": diff(n("both"), n("score_only")),
            "both - gate_only": diff(n("both"), n("gate_only")), "both - neither": diff(n("both"), n("neither")), "neither": one(*n("neither")),
            "drop & any_fail": one(*n("drop&any_fail"))}


def regression(S, side, where, outcomes, name):
    """Pooled least squares of excess return on all components at once (each scaled 0-1), month bootstrap: what each adds given the others."""
    p, k = S.p, S.k
    cols = {"trend": p[side + "_trend"] / 3, "flow": p[side + "_flow"] / 2, "rs": p[side + "_rs"] / 2, "setup": p[side + "_setup"] / 2, "mom": p[side + "_mom"],
            "gate": p.gate_state * k / 2, "daily_pb": p.daily_pb_side * k / 2}
    X = np.column_stack([np.ones(len(p))] + [c.to_numpy(float) for c in cols.values()])
    rows = []
    for o in outcomes:
        y = p[o].to_numpy(float)
        ok = np.isfinite(X).all(1) & np.isfinite(y) & np.asarray(where, bool)
        for s in ("discovery", "holdout"):
            i = np.flatnonzero(ok & (S.sp == s))
            u, b = np.unique(S.blk[i], return_inverse=True)
            xx = np.array([X[i[b == j]].T @ X[i[b == j]] for j in range(len(u))])
            xy = np.array([X[i[b == j]].T @ y[i[b == j]] for j in range(len(u))])
            th = np.linalg.solve(xx.sum(0), xy.sum(0))
            w = st._draws(len(u), st.DRAWS, st.SEED)
            star = np.linalg.solve(np.einsum("dj,jab->dab", w, xx), (w @ xy)[..., None])[..., 0]
            for j, c in enumerate(cols, 1):
                lo, hi, pv = st._ci_p(th[j], star[:, j])
                rows.append(dict(outcome=o, component=c, split=s, n=len(i), blocks=len(u), coef=th[j], lo=lo, hi=hi, p=pv))
    t = pd.DataFrame(rows)
    save(t.pivot(index=["outcome", "component"], columns="split", values=["n", "coef", "lo", "hi", "p"]).pipe(
        lambda x: x.set_axis([f"{a}_{b[:4]}" for a, b in x.columns], axis=1)).reset_index(), name)


def slices(S, m, outcomes, where, name, views=VIEWS, sect=None):
    p = S.p
    yr = p.date.dt.year.to_numpy()
    cuts = {"full": np.ones(len(p), bool)}
    cuts |= {f"year {y}": yr == y for y in range(2020, 2027)}
    cuts |= {"SPY above 200DMA": (p.spy_above200 == 1).to_numpy(), "SPY below 200DMA": (p.spy_above200 == 0).to_numpy()}
    cuts |= {f"sector {s}": (p.sector == s).to_numpy() for s in sorted(p.sector.unique())}
    cuts |= {f"without {s}": (p.sector != s).to_numpy() for s in ("Technology",)}
    cuts |= {f"leave out {y}": yr != y for y in range(2020, 2027)}
    rows = []
    H = headline(m)
    for c, cm in cuts.items():
        for lab, terms in H.items():
            for o in outcomes:
                for vw in views:
                    sp = ("discovery", "holdout") if c.startswith(("SPY", "sector", "without", "full")) else ()
                    for r in S.boot(terms, o, vw, np.asarray(where) & cm, (*sp, "all")):
                        rows.append(dict(cut=c, item=lab, outcome=o, view=vw, **{k: r[k] for k in ("split", "n_all", "days", "blocks", "eff", "median", "lo", "hi", "p")}))
    t = pd.DataFrame(rows)
    t.to_csv(os.path.join(OUT, f"1_{name}.csv"), index=False, float_format="%.5g")
    x = t[t.outcome == outcomes[0]]
    x = x.assign(cell=x.eff.map("{:.0f}".format) + " (p" + x.p.map("{:.2f}".format) + ")")
    for vw in views:
        print(f"\n#### {name} | {outcomes[0]} | {vw}")
        print(x[x["view"] == vw].pivot(index=["cut", "split"], columns="item", values="cell").reindex(columns=list(H)).loc[list(cuts)].to_string(), flush=True)


def trade_table(S, m, where, name):
    """Trade-like outcome per 2x2 cell: levels, costs in R, and signals per day."""
    p, sd, rows = S.p, S.side, []
    ndays = pd.Series(p.date.unique())
    uni = pd.Series(np.ones(len(p)))
    for lab, mm in (("universe", uni), *((k, m[k]) for k in ("both", "score_only", "gate_only", "neither", "score_pass", "gate_pass", "any_fail"))):
        for vw in VIEWS if lab != "universe" else ("state",):
            sel = S.mask("t:" + lab, mm, vw) & np.asarray(where, bool)
            for s in ("discovery", "holdout"):
                a = sel & (S.sp == s)
                x = p[a & p[sd + "_R"].notna().to_numpy()]
                per = p[a].groupby("date").size().reindex(p.date[S.sp == s].unique(), fill_value=0)
                rows.append(dict(cell=lab, view=vw, split=s, n=len(x), days=x.date.nunique(), blocks=x.block.nunique(), hit15=100 * x[sd + "_hit15"].mean(), R=x[sd + "_R"].mean(),
                                 R_median=x[sd + "_R"].median(), xR=x[sd + "_xR"].mean(), cost_R=(.10 / (1.5 * x.atr_pct)).mean(), held=x[sd + "_trade_days"].mean(),
                                 raw5=p.loc[a, sd + "_ret_5"].mean(), ex5=p.loc[a, sd + "_xret_5"].mean(), raw10=p.loc[a, sd + "_ret_10"].mean(), ex10=p.loc[a, sd + "_xret_10"].mean(),
                                 per_day_mean=per.mean(), per_day_median=per.median(), days_with_none=100 * (per == 0).mean()))
    save(pd.DataFrame(rows), name)


def selfcheck(S, m, where):
    p = S.p
    for vw in VIEWS:
        a = st.contrast(p, m["both"], m["score_only"], S.side + "_xret_5", view=vw, where=where)
        b = pd.DataFrame(S.boot(diff(("both", m["both"]), ("score_only", m["score_only"])), S.side + "_xret_5", vw, where))
        assert np.allclose(a["diff"], b.eff) and np.allclose(a.p, b.p) and np.allclose(a.ci_lo, b.lo), (a, b)
        c = st.cell_table(p, "gate_state", S.side + "_xret_5", view=vw, where=where)
        c = c[c.gate_state == S.k]
        d = pd.DataFrame(S.boot(one("gate_pass", m["gate_pass"]), S.side + "_xret_5", vw, where))
        assert np.allclose(c["mean"], d.eff) and np.allclose(c.p, d.p) and (c.n.to_numpy() == d.n.to_numpy()).all(), (c, d)
    print("selfcheck: boot equals sf_stats.contrast and cell_table, both views")


def extra_checks(p):
    """Independent recomputation from raw bars, the after-a-drop cell under trimming and on names already very liquid then, share of small p-values."""
    bars = "/home/user/pb_data/swing/bars"
    rd = lambda s: pd.read_parquet(f"{bars}/{s}_day.parquet").assign(d=lambda x: pd.to_datetime(x.ts_utc, utc=True).dt.tz_localize(None).dt.normalize()).set_index("d")
    spy = rd("SPY")
    x = p[p.long_eligible & p.l_xret_10.notna() & (p.date > "2020-06-01")].sample(400, random_state=1)
    bad = 0
    cache = {}
    get = lambda s: cache.setdefault(s, rd(s))
    for r in x.itertuples():
        b, e = get(r.symbol), get(r.gate_etf)
        i, j, k = b.index.get_loc(r.date), e.index.get_loc(r.date), spy.index.get_loc(r.date)
        for h in (5, 10):
            bad += abs((b.close.iloc[i + h] / b.open.iloc[i + 1] - 1) * 1e4 - getattr(r, f"l_ret_{h}")) > .01
        above = e.close.iloc[j] - e.close.iloc[j - 19:j + 1].mean()
        rel = e.close.iloc[j] / e.close.iloc[j - 21] - spy.close.iloc[k] / spy.close.iloc[k - 21]
        bad += (1 if above > 0 and rel > 0 else -1 if above < 0 and rel < 0 else 0) != r.gate_state
        bad += abs((b.close.iloc[i] / b.close.iloc[i - 10] - 1) * 100 - r.prior10) > 1e-6
    print(f"raw-bar recheck on {len(x)} rows (5d and 10d return, gate state, prior 10-day return): {bad} mismatches")
    S, m = Study(p, "l"), masks(p, "l")
    big = p.dollar_vol20 >= 2e8
    rows = []
    for lab, k in (("drop & any_fail", "drop&any_fail"), ("both", "both")):
        for vw in VIEWS:
            for o in ("l_xret_5", "l_xret_10"):
                for cut, w in (("all", p.long_eligible), ("20-day volume >= $200M then", p.long_eligible & big), ("under $200M then", p.long_eligible & ~big)):
                    for r in S.boot(one(k, m[k]), o, vw, w, ("discovery", "holdout", "all")):
                        sel = S.mask(k, m[k], vw) & w.to_numpy() & ((S.sp == r["split"]) | (r["split"] == "all"))
                        v = p.loc[sel, o].dropna()
                        lo, hi = v.quantile([.01, .99])
                        rows.append(dict(item=lab, cut=cut, outcome=o, view=vw, split=r["split"], n=r["n"], days=r["days"], blocks=r["blocks"], mean=r["eff"], lo=r["lo"], hi=r["hi"], p=r["p"],
                                         trimmed_1pct=v[(v >= lo) & (v <= hi)].mean(), median=r["median"], raw=p.loc[sel, o.replace("xret", "ret")].mean()))
    save(pd.DataFrame(rows), "long_checks_drop_and_both")
    d = p[p.long_eligible & (p.spy_above200 == 0)].groupby("split").agg(days=("date", "nunique"), months=("block", "nunique"))
    print("days with SPY below its 200-day average:\n", d)
    n = []
    for f in ("long_q1_single", "long_q2_2x2", "long_q3_veto", "short_q1_single", "short_q2_2x2", "short_q3_veto"):
        t = pd.read_csv(os.path.join(OUT, f"1_{f}.csv"))
        n.append(dict(table=f, tests=len(t), disc_p_under_05=(t.d_p < .05).mean(), hold_p_under_05=(t.h_p < .05).mean(), same_sign=(np.sign(t.disc) == np.sign(t.hold)).mean(),
                      corr_disc_hold=t[t.outcome.str.contains("ret")][["disc", "hold"]].corr("spearman").iloc[0, 1]))
    save(pd.DataFrame(n), "p_value_census")


def main():
    p = st.load(sample="long")
    # prior 10-session return from the panel's own closes; NaN across a gap
    g = p.groupby("symbol")
    p["prior10"] = ((p.close / g.close.shift(10) - 1) * 100).where(p.day_idx - g.day_idx.shift(10) == 10)
    os.makedirs(OUT, exist_ok=True)
    p["l_xsec_5"] = p.l_xret_5 - p.l_xret_5.where(p.long_eligible).groupby([p.date, p.sector]).transform("mean")
    p["l_xsec_10"] = p.l_xret_10 - p.l_xret_10.where(p.long_eligible).groupby([p.date, p.sector]).transform("mean")
    p["s_xsec_5"], p["s_xsec_10"] = -p.l_xsec_5, -p.l_xsec_10
    e = p[p.long_eligible]
    if "--checks" in sys.argv:
        return extra_checks(p)
    save(e.groupby("split")[["l_ret_1", "l_ret_5", "l_ret_10", "l_ret_20", "l_R", "l_hit15", "s_R", "s_hit15"]].mean().reset_index(), "universe_raw")
    for sd, elig in (("l", "long_eligible"), ("s", "short_eligible"), ("s", "short_eligible_noprice")):
        S, w = Study(p, sd), p[elig].to_numpy(bool)
        tag = {"long_eligible": "long", "short_eligible": "short", "short_eligible_noprice": "short_noprice"}[elig]
        S.cost_R = float((.10 / (1.5 * p.atr_pct[w])).mean())
        m = masks(p, sd)
        selfcheck(S, m, p[elig])
        prim = [f"{sd}_xret_5", f"{sd}_xret_10", f"{sd}_xR"]
        q1, q2, q3, q4 = items_for(m)
        S.table(q1, prim, w, name=f"{tag}_q1_single")
        S.table(q2, prim, w, name=f"{tag}_q2_2x2")
        S.table(q4, prim, w, name=f"{tag}_q3_veto")
        trade_table(S, m, w, f"{tag}_q4_trade")
        if tag == "short_noprice":
            continue
        S.table(q3, prim[:2], w, name=f"{tag}_q2_2x2x2")
        S.table(q2, [f"{sd}_xret_{h}" for h in (1, 3, 20)], w, name=f"{tag}_q2_secondary_horizons")
        regression(S, sd, w, prim[:2], f"{tag}_q1_components_together")
        slices(S, m, prim[:2], w, f"{tag}_q5_slices")
        # same 2x2 with the broad sector ETF
        S2 = Study(p, sd)
        S2.cost_R = S.cost_R
        S2.table(items_for(masks(p, sd, "sect_state"))[1], prim, w, name=f"{tag}_q5_sector_etf")
        S2 = Study(p.assign(**{f"{sd}_ret_sec5": p[f"{sd}_xsec_5"], f"{sd}_ret_sec10": p[f"{sd}_xsec_10"]}), sd)
        S2.cost_R = S.cost_R
        S2.table({k: v for k, v in (q1 | q2).items() if "score" in k or "both" in k or "gate_only" in k}, [f"{sd}_ret_sec5", f"{sd}_ret_sec10"], w, name=f"{tag}_q5_within_sector")
    extra_checks(p)


if __name__ == "__main__":
    main()
