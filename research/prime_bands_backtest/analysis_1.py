"""Analyst 1: SMA 9 midline-cross entries and higher-timeframe state at entry. Research only.
python3 analysis_1.py [discovery]   -> with 'discovery', prints discovery columns only and skips Q5 (used to choose the Q5 filters)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd, pb_stats as ps

OUT = "/mnt/project-files/prime-bands-backtest/tables/"
DISC = "discovery" in sys.argv[1:]
H = ["15m", "30m", "60m", "to1555", "ride"]
pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 500, "display.max_colwidth", 60)
os.makedirs(OUT, exist_ok=True)

def show(t, name):
    if not DISC:
        t.to_csv(OUT + f"1_{name}.csv", index=False)
    c = [x for x in t if not DISC or not (x.startswith("h_") or x.startswith("holds"))]
    c = [x for x in c if not any(x.endswith(s) for s in ("_median", "_excess_atr", "_net5"))]
    print(f"\n### {name}\n" + t[c].round(3).to_string(index=False), flush=True)

def cells(d, by, name, outs=H):
    t = pd.concat([ps.cell_table(d, by=by, outcome=h) for h in outs], ignore_index=True)
    show(ps._verdict(t), name)          # BH re-run over the whole question

def prep(d):
    s = d.direction
    d["all"] = "all"
    d["dir"] = np.where(s > 0, "up", "down")
    d["pre_rth"] = np.where(d.session == "pre", "pre", "rth")
    for v in ("closed", "live"):
        for tf in ("5m", "60m", "240m"):
            x = d[f"tf{tf}_side_{v}"]
            d[f"al{tf}_{v}"] = np.where(x.isna() | (x == 0), np.nan, (x == s).astype(float))
    for tf in ("60m", "240m"):
        c = d[f"tf{tf}_colour_closed"] if f"tf{tf}_colour_closed" in d else d[f"tf{tf}_colour"]
        d[f"col{tf}"] = np.where(c == "green", (s > 0) * 1.0, np.where(c == "orange", (s < 0) * 1.0, np.nan))
    d["both"] = d.al60m_closed + d.al240m_closed          # 0,1,2
    d["right"] = d.right_side_sma200
    d["sdist"] = d.sma200_1h_dist_atr * s                  # signed: + = right side
    sl = d.sma200_1h_slope
    d["slope_al"] = np.where(sl == "up", (s > 0) * 1.0, np.where(sl == "down", (s < 0) * 1.0, np.nan))
    # terciles of |distance|, separately on each side, cut points from discovery only
    d["dist3"] = None
    for side in (1, 0):
        m = d.right == side
        q = d.sdist[m & (d.split == "discovery")].abs().quantile([1/3, 2/3]).to_numpy()
        lab = np.where(d.sdist.abs() <= q[0], "near", np.where(d.sdist.abs() <= q[1], "mid", "far"))
        d.loc[m, "dist3"] = pd.Series(lab, index=d.index)[m]
    return d

def yn(d, c, extra=True):
    return ((d[c] == 1) & extra, (d[c] == 0) & extra)

D = {tf: prep(ps.load("cross", tf)) for tf in ("5m", "1m")}
for tf, d in D.items():
    print(f"\n================ {tf} dropped {d.attrs['dropped']} split "
          f"{d.groupby('split').agg(n=('date','size'), days=('date','nunique'), first=('date','min'), last=('date','max')).to_dict('index')}")
    # Q1
    d1 = pd.concat([d.assign(cut=c, val=d[c] if c != "x" else 0) for c in ("all", "dir", "pre_rth")] +
                   [d.assign(cut="dir_x_pre", val=d.dir + "_" + d.pre_rth)], ignore_index=True)
    cells(d1, ["cut", "val"], f"q1_raw_{tf}"); del d1
    # Q2
    tfs = (["5m"] if tf == "1m" else []) + ["60m", "240m"]
    top = 3 if tf == "1m" else 2
    p = {f"{x} side aligned vs against": yn(d, f"al{x}_closed") for x in tfs}
    p[f"count {top} vs 0"] = (d.align_closed == top, d.align_closed == 0)
    p["60m effect given 240m aligned"] = yn(d, "al60m_closed", d.al240m_closed == 1)
    p["60m effect given 240m against"] = yn(d, "al60m_closed", d.al240m_closed == 0)
    p["240m effect given 60m aligned"] = yn(d, "al240m_closed", d.al60m_closed == 1)
    p["240m effect given 60m against"] = yn(d, "al240m_closed", d.al60m_closed == 0)
    show(ps.contrast_table(d, p, H), f"q2_side_contrasts_{tf}")
    cells(d, ["align_closed"], f"q2_count_cells_{tf}")
    # Q3
    r, w = d.right == 1, d.right == 0
    p = {"SMA200 right vs wrong": (r, w),
         "right side: far vs near": (r & (d.dist3 == "far"), r & (d.dist3 == "near")),
         "wrong side: far vs near": (w & (d.dist3 == "far"), w & (d.dist3 == "near")),
         "SMA200 slope with vs against": yn(d, "slope_al"),
         "slope with vs against, right side only": yn(d, "slope_al", r),
         "right vs wrong, 60m+240m both aligned": (r & (d.both == 2), w & (d.both == 2)),
         "right vs wrong, both against": (r & (d.both == 0), w & (d.both == 0)),
         "right vs wrong, mixed": (r & (d.both == 1), w & (d.both == 1)),
         "right vs wrong, up-cross": (r & (d.direction == 1), w & (d.direction == 1)),
         "right vs wrong, down-cross": (r & (d.direction == -1), w & (d.direction == -1))}
    show(ps.contrast_table(d, p, H), f"q3_sma200_contrasts_{tf}")
    cells(d, ["right", "dist3"], f"q3_dist_cells_{tf}")
    cells(d, ["right", "both"], f"q3_2x2_cells_{tf}")
    # Q4
    p = {}
    for x in ("60m", "240m"):
        p[f"{x} colour aligned vs against"] = yn(d, f"col{x}")
        p[f"{x} colour | side aligned"] = yn(d, f"col{x}", d[f"al{x}_closed"] == 1)
        p[f"{x} colour | side against"] = yn(d, f"col{x}", d[f"al{x}_closed"] == 0)
    show(ps.contrast_table(d, p, H), f"q4_colour_contrasts_{tf}")
    # Q7
    p = {f"{x} side {v}": yn(d, f"al{x}_{v}") for x in tfs for v in ("closed", "live")}
    for x in tfs:   # events where the two disagree: live says aligned / closed says aligned
        a, b = d[f"al{x}_live"], d[f"al{x}_closed"]
        p[f"{x} disagree: live-aligned vs closed-aligned"] = ((a == 1) & (b == 0), (a == 0) & (b == 1))
    for v in ("closed", "live"):
        p[f"count {top} vs 0 {v}"] = (d[f"align_{v}"] == top, d[f"align_{v}"] == 0)
    show(ps.contrast_table(d, p, H), f"q7_live_closed_{tf}")

if DISC:
    sys.exit()

# ---------------------------------------------------------------- Q5: filters fixed after reading DISCOVERY columns only
# F1 = the owner's idea (everything agrees). F2 = 60m side + far on the right side (best SMA200 cell in discovery).
# F3 = 60m with, 240m still against (best 2x2 cell in discovery at 15m/30m/60m on 5m signals).
def filters(d):
    cut = d.sdist[(d.right == 1) & (d.split == "discovery")].quantile(2/3)
    print(f"F2 distance cut (daily ATRs, discovery): {cut:.3f}")
    return {"F1 60m+240m aligned, right side": (d.both == 2) & (d.right == 1),
            "F2 60m aligned, right side, far": (d.al60m_closed == 1) & (d.right == 1) & (d.dist3 == "far"),
            "F3 60m aligned, 240m against": (d.al60m_closed == 1) & (d.al240m_closed == 0)}

for tf, d in D.items():
    F = filters(d)
    d5 = pd.concat([d[m].assign(filter=k) for k, m in F.items()], ignore_index=True)
    t = pd.concat([ps.cell_table(d5, by=["filter"], outcome=h) for h in H], ignore_index=True)
    t = ps._verdict(t)
    t.to_csv(OUT + f"1_q5_filters_{tf}.csv", index=False)
    print(f"\n### q5_filters_{tf}\n" + t[["filter", "outcome"] + [p + c for p in ("d_", "h_") for c in
          ("n", "days", "excess", "lo", "hi", "hit", "net2", "net5")] + ["h_p", "d_q", "holds"]].round(2).to_string(index=False))
    ok = d.al240m_closed.notna() & d.right.notna()
    show(ps.contrast_table(d, {k + " vs rest": (m, ~m & ok) for k, m in F.items()}, H), f"q5_filters_vs_rest_{tf}")

# ---------------------------------------------------------------- Q6: SMA 14 as the crossing average (HTF side = SMA 9 in both, and SMA 14 side)
rows = []
for tf in ("5m", "1m"):
    for ma, tab in (("SMA9", "cross"), ("SMA14", "cross_sma14")):
        d = D[tf] if ma == "SMA9" else prep(ps.load(tab, tf))
        d["_14"] = (d.tf60m_side14_closed == d.direction).astype(float) + (d.tf240m_side14_closed == d.direction)
        top = 3 if tf == "1m" else 2
        c = pd.concat([ps.cell_table(d.assign(cut=c, val=d[c]), by=["cut", "val"], outcome=h) for h in H for c in ("all", "dir", "pre_rth")])
        rows.append(ps._verdict(c.reset_index(drop=True)).assign(tf=tf, ma=ma, kind="cell").rename(columns={"val": "label"}))
        p = {"60m side aligned vs against": yn(d, "al60m_closed"), "240m side aligned vs against": yn(d, "al240m_closed"),
             f"count {top} vs 0": (d.align_closed == top, d.align_closed == 0), "SMA200 right vs wrong": (d.right == 1, d.right == 0),
             "60m side (SMA 14 of 60m)": (d.tf60m_side14_closed == d.direction, d.tf60m_side14_closed == -d.direction)}
        rows.append(ps.contrast_table(d, p, H).assign(tf=tf, ma=ma, kind="contrast").rename(columns={"contrast": "label"}))
t = pd.concat(rows, ignore_index=True)
t = t[["tf", "ma", "kind", "label", "outcome"] + [c for c in t if c not in ("tf", "ma", "kind", "label", "outcome", "cut")]]
t.to_csv(OUT + "1_q6_sma9_vs_sma14.csv", index=False)
print("\n### q6\n" + t.sort_values(["tf", "kind", "label", "outcome", "ma"])[["tf", "label", "outcome", "ma", "d_n", "d_n_a", "h_n", "h_n_a", "d_excess", "d_p", "d_q", "h_excess", "h_p", "d_net2", "h_net2", "holds"]].round(2).to_string(index=False))

# ---------------------------------------------------------------- robustness of the headline contrasts (checks, not new hypotheses)
rows = []
for tf in ("5m", "1m"):
    d = D[tf]; c = prep(ps.load("cross", tf, clean_only=True))
    top = 3 if tf == "1m" else 2
    heads = {"60m side": lambda x: yn(x, "al60m_closed"), "240m side": lambda x: yn(x, "al240m_closed"),
             f"count {top} vs 0": lambda x, top=top: (x.align_closed == top, x.align_closed == 0),
             "SMA200 side": lambda x: (x.right == 1, x.right == 0)}
    if tf == "1m": heads["5m side"] = lambda x: yn(x, "al5m_closed")
    subs = {"all": d, "up": d[d.direction == 1], "down": d[d.direction == -1], "tech": d[d.group == "tech"], "control": d[d.group == "control"],
            "pre": d[d.session == "pre"], "rth": d[d.session != "pre"], "clean_only": c}
    for hn, fn in heads.items():
        for sn, x in subs.items():
            x = x.reset_index(drop=True)
            rows.append(ps.contrast_table(x, {hn: fn(x)}, ["15m", "30m", "60m"]).assign(tf=tf, subset=sn))
        for h in ("15m", "30m"):          # leave one symbol out; drop the 5 days that contribute most (absolute)
            e = ps.excess(d, h); a, b = fn(d)
            for sp in ("discovery", "holdout"):
                s = d.split == sp
                diff = lambda k: e[k & a & s].mean() - e[k & b & s].mean()
                lo = [diff(d.symbol != y) for y in sorted(d.symbol.unique())]
                contrib = (e * (a * 1.0 / max((a & s).sum(), 1) - b * 1.0 / max((b & s).sum(), 1)))[s].groupby(d.date[s]).sum()
                top5 = contrib.abs().nlargest(5).index
                rows.append(pd.DataFrame([dict(contrast=hn, outcome=h, tf=tf, subset=f"LOSO/{sp}", full=diff(s), loso_min=min(lo), loso_max=max(lo), drop5days=diff(~d.date.isin(top5)))]))
t = pd.concat(rows, ignore_index=True)
t.to_csv(OUT + "1_robustness.csv", index=False)
m = t.subset.str.startswith("LOSO")
print("\n### robustness\n" + t[~m][["tf", "contrast", "subset", "outcome", "d_n_a", "d_n_b", "d_excess", "d_p", "h_n_a", "h_n_b", "h_excess", "h_lo", "h_hi", "h_p"]].round(2).to_string(index=False))
print(t[m][["tf", "contrast", "subset", "outcome", "full", "loso_min", "loso_max", "drop5days"]].round(2).to_string(index=False))

# ---------------------------------------------------------------- pooled (both splits) estimates: how big could an effect still be?
rows = []
for tf in ("5m", "1m"):
    d = D[tf]; top = 3 if tf == "1m" else 2
    P = {"all crosses": (d["all"] == "all", None), "60m side": yn(d, "al60m_closed"), "240m side": yn(d, "al240m_closed"),
         f"count {top} vs 0": (d.align_closed == top, d.align_closed == 0), "SMA200 side": (d.right == 1, d.right == 0),
         "SMA200 slope": yn(d, "slope_al"), "60m colour": yn(d, "col60m"), "240m colour": yn(d, "col240m"),
         "60m side | 240m aligned": yn(d, "al60m_closed", d.al240m_closed == 1)}
    if tf == "1m": P["5m side"] = yn(d, "al5m_closed")
    for h in H:
        x = ps.excess(d, h)
        for k, ab in P.items():
            g = [(x[m & x.notna()].to_numpy(), d.date[m & x.notna()].to_numpy()) for m in ab if m is not None]
            e, lo, hi, pv = ps._boot(g)
            rows.append(dict(tf=tf, contrast=k, outcome=h, n=sum(len(q[0]) for q in g), excess=e, lo=lo, hi=hi, p=pv))
t = pd.DataFrame(rows); t.to_csv(OUT + "1_pooled_bounds.csv", index=False)
print("\n### pooled bounds\n" + t.round(2).to_string(index=False))

# ---------------------------------------------------------------- follow-up on the one pattern with both splits p < 0.10 (post hoc: chosen AFTER seeing holdout)
rows = []
d = D["5m"]; c = prep(ps.load("cross", "5m", clean_only=True)); lv = d.assign(al60m_closed=d.al60m_live, al240m_closed=d.al240m_live)
for sn, x in {"all": d, "up": d[d.direction == 1], "down": d[d.direction == -1], "tech": d[d.group == "tech"], "control": d[d.group == "control"],
              "pre": d[d.session == "pre"], "rth": d[d.session != "pre"], "clean_only": c, "live": lv}.items():
    x = x.reset_index(drop=True); a, b = yn(x, "al60m_closed", x.al240m_closed == 1)
    rows.append(ps.contrast_table(x, {"60m side | 240m aligned": (a, b)}, ["to1555", "ride"]).assign(subset=sn))
t = pd.concat(rows, ignore_index=True).drop(columns=["d_q", "h_p1", "holds", "holds_strict"])  # post hoc: no verdict columns
t.to_csv(OUT + "1_followup_60m_given_240m.csv", index=False)
print("\n### follow-up\n" + t[["subset", "outcome", "d_n_a", "d_n_b", "d_mean_a", "d_mean_b", "d_excess", "d_p", "h_n_a", "h_n_b", "h_mean_a", "h_mean_b", "h_excess", "h_p"]].round(2).to_string(index=False))
a, b = yn(d, "al60m_closed", d.al240m_closed == 1)
for h in ("to1555", "ride"):
    e = ps.excess(d, h)
    for sp in ("discovery", "holdout"):
        s = d.split == sp; diff = lambda k: e[k & a & s].mean() - e[k & b & s].mean()
        lo = [diff(d.symbol != y) for y in d.symbol.unique()]
        con = (e * (a / (a & s).sum() - b / (b & s).sum()))[s].groupby(d.date[s]).sum()
        print(h, sp, "full %.1f LOSO %.1f..%.1f" % (diff(s), min(lo), max(lo)), "drop 5 largest-|contribution| days %.1f" % diff(~d.date.isin(con.abs().nlargest(5).index)),
              "drop 5 most favourable days %.1f" % diff(~d.date.isin(con.nlargest(5).index)))
