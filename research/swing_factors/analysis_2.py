"""Analyst 2: does Prime Bands 30m/4h agreement add to sector pass + chart score? 2026 sample only (LOW CONFIDENCE).

    python3 analysis_2.py [outdir]      # writes tables/2_*.csv, ~5 min
Views: state = every stock-day; fresh = first day in the state after 5+ out; rec = first day sector+score pass together
(5+ out), split by the timeframe state on that day (= how the factor would be used on a new recommendation).
"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sf_stats as st

OUT = (sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/swing-factors-backtest") + "/tables/"
os.makedirs(OUT, exist_ok=True)
HS = [1, 3, 5, 10, 20]
full = pd.read_parquet(st.PANEL, columns=["symbol", "date", "close"]).sort_values(["symbol", "date"])
g = full.groupby("symbol").close
full["prior5"], full["prior21"] = (g.pct_change(5) * 1e4, g.pct_change(21) * 1e4)
p = st.load(sample="tf").merge(full[["symbol", "date", "prior5", "prior21"]], on=["symbol", "date"], how="left")
p["prior5x"] = p.prior5 - p[p.long_eligible].groupby("date").prior5.mean().reindex(p.date).to_numpy()
p["prior5_xret_"] = p.prior5x  # name carries 'ret_' so cell_table treats it as bps
p["month"] = p.date.dt.strftime("%Y-%m")
known = p.tf_agree.notna()
W = {"L": known & p.long_eligible, "S": known & p.short_eligible}
assert (p.short_eligible == p.short_eligible_noprice)[known].all()  # the $10 rule never bites in 2026, one short table is enough
D = {"L": 1, "S": -1}
F = {}
for s in W:
    d, l = D[s], "l" if s == "L" else "s"
    S, C, T = (p.gate_state == d).astype(float), p[l + "_pass"], (p.tf_agree == d).astype(float).where(known)
    X = (p.tf_agree == -d).astype(float).where(known)
    S2 = (p.sect_state == d).astype(float)
    C8 = (p[l + "_score_no_setup"] >= 5.5).astype(float)
    F[s] = dict(sector=S, score=C, tf=T, sec_score=S * C, sec_tf=S * T, score_tf=C * T, all3=S * C * T,
                none=(1 - S) * (1 - C) * (1 - T), both_tf_not=S * C * (1 - T), both_tf_mixed=S * C * (1 - T - X), both_tf_against=S * C * X,
                sec_against=S * X, sec_not_against=S * (1 - X), sec_tf_only=S * T * (1 - C), score_tf_only=C * T * (1 - S), rest=1 - S * C * T, tf_against=X,
                both_not_against=S * C * (1 - X), all3_sectETF=S2 * C * T, both_sectETF_not=S2 * C * (1 - T),
                all3_nosetup=S * C8 * T, both_nosetup_not=S * C8 * (1 - T), _S=S, _C=C, _T=T)


def oc(s, h):
    l = "l" if s == "L" else "s"
    return {"xR": f"{l}_xR", "R": f"{l}_R", "hit": f"{l}_hit15"}.get(h) or f"{l}_xret_{h}"


def rec(s, m):
    """fresh sector+score signal, split by mask m on the same day"""
    if s + "f" not in F:
        F[s + "f"] = st.fresh_mask(p, F[s]["sec_score"])
    return F[s + "f"] & (pd.Series(np.asarray(m)).fillna(0) == 1).to_numpy()


def cell(s, m, out, view="state", where=None, name="", **k):
    q = p.assign(_c=np.asarray(m, float))
    t = st.cell_table(q, "_c", out, view=view, where=W[s] if where is None else W[s] & where, pooled=True, **k)
    return t[t._c == 1].drop(columns="_c").assign(side=s, cell=name, outcome=out)


def con(s, a, b, out, view="state", where=None, name="", **k):
    if view == "rec":
        a, b, v = rec(s, a), rec(s, b), "state"
    else:
        v = view
    return st.contrast(p, a, b, out, view=v, where=W[s] if where is None else W[s] & where, pooled=True, **k).assign(
        side=s, contrast=name, outcome=out, view=view)


def save(rows, name, bh=True):
    t = pd.concat(rows, ignore_index=True)
    if "n_a" in t:  # fewer than 30 rows on a side: keep the means, drop the interval and p
        t.loc[t[["n_a", "n_b"]].min(axis=1) < 30, [c for c in ("ci_lo", "ci_hi", "p", "q") if c in t]] = np.nan
    if bh and "p" in t:
        t["q"] = np.nan
        for _, i in t.groupby(["split", "view"]).groups.items():
            t.loc[i, "q"] = st.bh(t.loc[i, "p"])
    lead = [c for c in ["side", "contrast", "cell", "outcome", "view", "split"] if c in t]
    t = t[lead + [c for c in t if c not in lead]]
    t.round(4).to_csv(OUT + f"2_{name}.csv", index=False)
    print("wrote", name, len(t), flush=True)
    return t


if __name__ == "__main__":
    # Q0 overlap / signal counts / sample shape
    r = []
    for s in W:
        w, f = W[s], F[s]
        z = {k: f[k][w] for k in ("sector", "score", "tf", "sec_score", "all3", "both_tf_not", "both_tf_mixed", "both_tf_against", "none")}
        nd = p[w].date.nunique()
        d = {"side": s, "stock_days": int(w.sum()), "days": nd, **{f"share_{k}": v.mean() for k, v in z.items()}}
        d.update(tf_given_score=z["tf"][z["score"] == 1].mean(), tf_given_sector=z["tf"][z["sector"] == 1].mean(),
                 tf_given_both=z["tf"][z["sec_score"] == 1].mean(), against_given_both=z["both_tf_against"].sum() / z["sec_score"].sum(),
                 corr_sec_score=z["sector"].corr(z["score"]), corr_sec_tf=z["sector"].corr(z["tf"]), corr_score_tf=z["score"].corr(z["tf"]))
        for k in ("sector", "score", "tf", "sec_score", "all3"):
            fm = st.fresh_mask(p, f[k]) & w.to_numpy()
            c = p[fm].groupby("date").size().reindex(p[w].date.unique(), fill_value=0)
            d.update({f"state_per_day_{k}": z[k].sum() / nd, f"fresh_per_day_{k}": c.mean(), f"fresh_median_day_{k}": c.median(),
                      f"fresh_days0_{k}": (c == 0).mean(), f"fresh_n_{k}": int(fm.sum())})
        r.append(pd.DataFrame([d]).T.rename(columns={0: s}))
    pd.concat(r, axis=1).to_csv(OUT + "2_overlap.csv"); print(pd.concat(r, axis=1).to_string())
    # Q1 tf alone
    r = []
    t30, t4 = p.tf_side_30m, p.tf_side_4h
    P = p.tf_agree
    cells = {"tf+1": P == 1, "tf0": P == 0, "tf-1": P == -1, "30m up": t30 == 1, "30m dn": t30 == -1, "4h up": t4 == 1, "4h dn": t4 == -1,
             "30m up 4h dn": (t30 == 1) & (t4 == -1), "30m dn 4h up": (t30 == -1) & (t4 == 1)}
    for nm, m in cells.items():
        m = m.astype(float).where(known)
        for v in ("state", "fresh"):
            for h in HS + ["raw5"]:
                r.append(cell("L", m, "l_ret_5" if h == "raw5" else oc("L", h), v, name=nm))
            r.append(cell("L", m, "prior5_xret_", v, name=nm))
    save(r, "tf_alone_cells")
    r = []
    up, dn = (P == 1).astype(float).where(known), (P == -1).astype(float).where(known)
    a30, b30, a4, b4 = [(x).astype(float).where(known) for x in (t30 == 1, t30 == -1, t4 == 1, t4 == -1)]
    for v in ("state", "fresh"):
        for h in HS + ["xR"]:
            for nm, a, b in (("tf+1 - tf-1", up, dn), ("30m up-dn", a30, b30), ("4h up-dn", a4, b4)):
                r.append(con("L", a, b, oc("L", h), v, name=nm))
    save(r, "tf_alone_contrasts")
    # prior-return control: terciles within day
    e = W["L"]
    p["ter"] = np.nan
    p.loc[e, "ter"] = p[e].groupby("date").prior5.rank(pct=True).mul(3).apply(np.ceil)
    r = []
    for h in HS:
        for v in ("state", "fresh"):
            for k in (1, 2, 3):
                r.append(con("L", up, dn, oc("L", h), v, where=p.ter == k, name=f"tf+1 - tf-1 | prior5 tercile {k}"))
    save(r, "tf_prior_terciles")
    # regression with week-block bootstrap: day-demeaned outcome on tf dummies and controls
    def reg(s, X, out, sel, view):
        k = W[s] & sel & np.isfinite(p[out]) & X.notna().all(axis=1)
        y, Z, dt = p.loc[k, out], X[k], p.date[k]
        y, Z = (y - y.groupby(dt).transform("mean")).to_numpy(), (Z - Z.groupby(dt).transform("mean")).to_numpy()
        rows = []
        for sp in ("half1", "half2", "all"):
            m = np.ones(len(y), bool) if sp == "all" else (p.split[k] == sp).to_numpy()
            b = np.unique(p.block[k][m], return_inverse=True)[1]; nb = b.max() + 1
            A = np.stack([Z[m][b == i].T @ Z[m][b == i] for i in range(nb)]); c = np.stack([Z[m][b == i].T @ y[m][b == i] for i in range(nb)])
            w = st._draws(nb, st.DRAWS, st.SEED)
            th = np.linalg.solve(A.sum(0), c.sum(0))
            sr = np.linalg.solve(np.einsum("db,bij->dij", w, A), np.einsum("db,bi->di", w, c)[..., None])[..., 0]
            for j, n in enumerate(X):
                lo, hi, pv = st._ci_p(th[j], sr[:, j])
                rows.append(dict(term=n, split=sp, view=view, coef=th[j], ci_lo=lo, ci_hi=hi, p=pv, n=int(m.sum()), blocks=nb))
        return pd.DataFrame(rows).assign(side=s, outcome=out)
    r = []
    L = F["L"]
    z5, z21 = p.prior5 / 100, p.prior21 / 100
    for h in HS:
        for nm, X in {"tf only": {"tf_agree": P}, "tf + prior5": {"tf_agree": P, "prior5_pct": z5}, "tf + prior5 + prior21": {"tf_agree": P, "prior5_pct": z5, "prior21_pct": z21},
                      "tf + score + sector": {"tf_agree": P, "score": p.l_score, "gate_state": p.gate_state}}.items():
            r.append(reg("L", pd.DataFrame(X), oc("L", h), pd.Series(True, p.index), "state").assign(model=nm))
    # 2x2x2 saturated regression (interaction)
    for s in W:
        f = F[s]; S, C, T = f["_S"], f["_C"], f["_T"]
        for h in (5, 10, "xR"):
            r.append(reg(s, pd.DataFrame({"S": S, "C": C, "T": T, "SC": S * C, "ST": S * T, "CT": C * T, "SCT": S * C * T}), oc(s, h), pd.Series(True, p.index), "state").assign(model="2x2x2 saturated"))
            r.append(reg(s, pd.DataFrame({"S": S, "C": C, "T": T}), oc(s, h), pd.Series(True, p.index), "state").assign(model="additive"))
    t = pd.concat(r); t.round(4).to_csv(OUT + "2_regressions.csv", index=False); print("reg")
    # Q2/3 strategies and 2x2x2
    names = ["sector", "score", "tf", "sec_score", "sec_tf", "score_tf", "all3", "none", "both_tf_not", "both_tf_mixed", "both_tf_against", "sec_tf_only", "score_tf_only"]
    r = []
    for s in W:
        l = "l" if s == "L" else "s"
        for nm in names:
            for v in ("state", "fresh"):
                for o in [oc(s, h) for h in HS] + [f"{l}_ret_5", f"{l}_ret_10", f"{l}_R", f"{l}_xR", f"{l}_hit15"]:
                    r.append(cell(s, F[s][nm], o, v, name=nm))
    strat = save(r, "strategies")
    r = []
    for s in W:
        q = p.assign(S=F[s]["_S"], C=F[s]["_C"], T=F[s]["_T"])
        for v in ("state", "fresh"):
            for h in (5, 10, "xR"):
                r.append(st.cell_table(q, ["S", "C", "T"], oc(s, h), view=v, where=W[s], pooled=True).assign(side=s, outcome=oc(s, h)))
    save(r, "cube_2x2x2")
    pairs = [("all3 - sector&score,tf not agreeing", "all3", "both_tf_not"), ("sector&score: tf not against - against", "both_not_against", "both_tf_against"),
             ("sector: tf not against - against", "sec_not_against", "sec_against"), ("all3 - sector&score (net gain of adding tf)", "all3", "sec_score"), ("all3 - rest", "all3", "rest"), ("all3 - none", "all3", "none"),
             ("all3 - sector", "all3", "sector"), ("all3 - score", "all3", "score"), ("all3 - tf", "all3", "tf"), ("all3 - sector&tf", "all3", "sec_tf"), ("all3 - score&tf", "all3", "score_tf")]
    r = []
    for s in W:
        for nm, a, b in pairs:
            for v in (("state", "fresh", "rec") if b in ("both_tf_not", "both_tf_against", "sec_score") else ("state", "fresh")):
                for h in HS + ["xR", "hit"]:
                    r.append(con(s, F[s][a], F[s][b], oc(s, h), v, name=nm))
    save(r, "combo_contrasts")
    # rec-view cells: fresh sector+score signal split by timeframe state
    r = []
    for s in W:
        l = "l" if s == "L" else "s"
        for nm, m in {"any": F[s]["sec_score"], "tf agrees": F[s]["tf"], "tf mixed": F[s]["both_tf_mixed"], "tf against": F[s]["tf_against"], "tf not agreeing": F[s]["both_tf_not"]}.items():
            for o in [oc(s, h) for h in HS] + [f"{l}_ret_5", f"{l}_R", f"{l}_xR", f"{l}_hit15"]:
                r.append(cell(s, rec(s, m), o, name=nm).assign(view="rec"))
    save(r, "rec_view_cells")
    # Q6 stability
    top = p[W["L"]].groupby("symbol").dollar_vol20.median().nlargest(19).index
    print("top19", list(top))
    tr = pd.Series(True, p.index)
    q1, q9 = [], []
    R = {"base": tr, "from 2026-06-02": p.date >= "2026-06-02", "ex top-19 liquid": ~p.symbol.isin(top), "ex thinnest third": p.dollar_vol20 >= p.dollar_vol20[W["L"]].quantile(1 / 3),
         "tech": p.sector.str.contains("Tech"), "non-tech": ~p.sector.str.contains("Tech"), "ex MRNA": p.symbol != "MRNA", "SPY>200d": p.spy_above200 == 1, "SPY<200d": p.spy_above200 == 0}
    R.update({f"month {m}": p.month == m for m in sorted(p.month.unique())})
    R.update({f"ex month {m}": p.month != m for m in sorted(p.month.unique())})
    R.update({f"sector {x}": p.sector == x for x in sorted(p.sector.unique())})
    r, rc = [], []
    for s in ("L", "S"):
        for nm, w in R.items():
            for h in (5, 10, "xR"):
                for cn, a, b, vs in (("all3 - both,tf not", "all3", "both_tf_not", ("state", "rec")), ("both: not against - against", "both_not_against", "both_tf_against", ("state", "rec")), ("all3 - rest", "all3", "rest", ("state", "fresh"))):
                    for v in vs:
                        r.append(con(s, F[s][a], F[s][b], oc(s, h), v, where=w, name=cn).assign(slice=nm))
                if s == "L":
                    for v in ("state", "fresh"):
                        r.append(con(s, up, dn, oc(s, h), v, where=w, name="tf+1 - tf-1").assign(slice=nm))
                for v in ("state", "fresh"):
                    rc.append(cell(s, F[s]["all3"], oc(s, h), v, where=w, name="all3").assign(slice=nm))
        for h in (5, 10):  # alternative factor definitions and winsorised outcome
            o = oc(s, h)
            r.append(con(s, F[s]["all3_sectETF"], F[s]["both_sectETF_not"], o, "state", name="all3 - both,tf not").assign(slice="sector_etf gate"))
            r.append(con(s, F[s]["all3_nosetup"], F[s]["both_nosetup_not"], o, "state", name="all3 - both,tf not").assign(slice="score_no_setup >= 5.5"))
            r.append(con(s, F[s]["all3"], F[s]["both_tf_not"], o, "state", name="all3 - both,tf not", block="4W").assign(slice="4-week blocks"))
            p["_w_ret_"] = p[o].clip(*p.loc[W[s], o].quantile([.01, .99]))
            for v in ("state", "rec"):
                r.append(con(s, F[s]["all3"], F[s]["both_tf_not"], "_w_ret_", v, name="all3 - both,tf not").assign(slice="winsorised 1/99", outcome=o))
            for v in ("state", "fresh"):
                rc.append(cell(s, F[s]["all3"], "_w_ret_", v, name="all3").assign(slice="winsorised 1/99", outcome=o))
    save(r, "stability_contrasts", bh=False); save(rc, "stability_all3_cells", bh=False)
    # Q7 power: bootstrap half-width and minimum detectable effect; placebo by shifting outcomes in time
    al = strat[(strat.split == "all")]
    pw = al[al.cell.isin(["all3", "sec_score", "tf", "both_tf_not", "both_tf_against"])][["side", "cell", "outcome", "view", "n", "days", "blocks", "mean", "ci_lo", "ci_hi"]].copy()
    cc = pd.read_csv(OUT + "2_combo_contrasts.csv"); cc = cc[cc.split == "all"].rename(columns={"contrast": "cell", "diff": "mean"})
    cc["n"] = cc.n_a + cc.n_b
    pw = pd.concat([pw, cc[["side", "cell", "outcome", "view", "n", "blocks", "mean", "ci_lo", "ci_hi"]]])
    pw["half_width"] = (pw.ci_hi - pw.ci_lo) / 2
    pw["mde80"] = pw.half_width / 1.96 * 2.8
    pw.round(3).to_csv(OUT + "2_power.csv", index=False)
    days = np.sort(p.date.unique()); nd = len(days); di = pd.Series(range(nd), index=days)
    i, sy = di.reindex(p.date).to_numpy(), p.symbol.astype("category").cat.codes.to_numpy()
    r = []
    for s in ("L", "S"):
        fr = st.fresh_mask(p, F[s]["all3"])
        sets = {"all3 mean, fresh": (fr, None), "all3 mean, state": (F[s]["all3"] == 1, None), "all3 - both,tf not, state": (F[s]["all3"] == 1, F[s]["both_tf_not"] == 1),
                "all3 - both,tf not, rec": (rec(s, F[s]["all3"]), rec(s, F[s]["both_tf_not"])),
                "both not against - against, state": (F[s]["both_not_against"] == 1, F[s]["both_tf_against"] == 1),
                "sector: tf not against - against, state": (F[s]["sec_not_against"] == 1, F[s]["sec_against"] == 1),
                "tf agree - against, state": (F[s]["tf"] == 1, F[s]["tf_against"] == 1)}
        for h in (5, 10):
            M = np.full((sy.max() + 1, nd), np.nan); M[sy, i] = p[oc(s, h)].to_numpy()
            M = M[:, :nd - h - 1]; n2 = M.shape[1]
            for nm, (a, b) in sets.items():
                def stat(k):
                    def mean(m):
                        j = np.flatnonzero(np.asarray(m) & W[s].to_numpy() & (i < n2)); return np.nanmean(M[sy[j], (i[j] + k) % n2])
                    return mean(a) - (mean(b) if b is not None else 0)
                obs, pl = stat(0), np.array([stat(k) for k in range(21, n2 - 20)])
                r.append(dict(side=s, stat=nm, horizon=h, observed=obs, placebo_mean=pl.mean(), placebo_sd=pl.std(), share_abs_ge=(abs(pl - pl.mean()) >= abs(obs - pl.mean())).mean(), shifts=len(pl)))
    t = pd.DataFrame(r); t.round(3).to_csv(OUT + "2_placebo_shift.csv", index=False); print(t.to_string())
