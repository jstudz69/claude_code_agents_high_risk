"""Analyst 4: midline crosses in/out of the higher-timeframe bands, nested states, lead-lag, failure (re-cross).
Research only. Run: python3 analysis_4.py [--discovery-only]   (the flag blanks every holdout number; used to choose the Q7 filters)

No-lookahead: every higher-timeframe value computed here is taken with pb_engine.asof(frame, T) = last bar whose END <= T.
assert_asof() re-checks it on every use. Forward-looking columns (cross-within-w, re-cross-within-n) are outcomes only.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_engine as E  # noqa: E402
import pb_stats as ps  # noqa: E402

DISC = "--discovery-only" in sys.argv
BARS = "/home/user/pb_data/bars"
OUT = "/tmp/a4_discovery" if DISC else "/mnt/project-files/prime-bands-backtest/tables"
os.makedirs(OUT, exist_ok=True)
H = ["15m", "30m", "60m", "to1555", "ride"]
HT = {"1m": ["5m", "60m", "240m"], "5m": ["60m", "240m"]}
pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 500, "display.max_colwidth", 60)


def save(t, name, show=True):
    t = t.copy()
    if DISC:
        t[[c for c in t if c.startswith("h_") or c.startswith("holds")]] = np.nan
    t.to_csv(f"{OUT}/4_{name}.csv", index=False, float_format="%.4g")
    if show:
        c = [k for k in t if not any(k.endswith(s) for s in ("_atr", "_lo", "_hi", "_p", "net5", "_b_days", "strict", "days_b"))
             and not (DISC and (k.startswith("h_") or k == "holds"))]
        print(f"\n== {name}\n" + t[c].round(3).to_string(index=False), flush=True)
    return t


def assert_asof(f, i, T):
    ok = i >= 0
    assert (f.end[i[ok]] <= T[ok]).all()
    nx = i + 1 < f.n
    assert (f.end[np.minimum(i + 1, f.n - 1)][nx] > T[nx]).all()


# ------------------------------------------------------------------ build
def next_cross_wait(g, gd, T, dirn, last_end):
    """Minutes from T to the first g-cross in direction dirn whose bar ends strictly after T (inf if none)."""
    t = g.end[gd == dirn]
    k = np.searchsorted(t, T, side="right")
    return np.where(k < len(t), np.r_[t, 0][np.minimum(k, len(t))] - T, np.inf)


def last_cross(g, gd, T, same_day=True):
    """Direction and age (clock minutes) of the last g-cross whose bar ended at or before T (same ET date only by default)."""
    ix = np.flatnonzero(gd)
    k = np.searchsorted(g.end[ix], T, side="right") - 1
    ok = k >= 0
    t = np.where(ok, g.end[ix][np.maximum(k, 0)], -10**9)
    same = ok & ((t // 1440 == T // 1440) | (not same_day))
    return np.where(same, gd[ix][np.maximum(k, 0)], np.nan), np.where(same, T - t, np.nan)


LEAD = {("1m", "5m"): [5, 15, 30, 60], ("5m", "60m"): [60, 120, 240, 1440], ("1m", "60m"): [60, 120, 240]}


def build():
    ctx = E.make_context({k: E.load_raw(BARS, k) for k in E.CONTEXT})
    bars, extra, htf = {"1m": [], "5m": []}, {"1m": [], "5m": []}, []
    for s in E.TECH + E.CONTROL:
        fr = E.build_frames(E.load_raw(BARS, s))
        X = {tf: E.find_crosses(f.sma9, f.mid) for tf, f in fr.items()}
        for tf in ("1m", "5m"):
            f, d = fr[tf], X[tf]
            cut = ctx.asof[tf]
            el = np.flatnonzero(E.eligible(f, cut) & ~np.isnan(f.mid))
            T = f.end[el]
            fw = E.forward_intraday(f, [30, 60], cut)
            b = {"symbol": s, "tf": tf, "T": T, "session": E.bucket(T, (f.day * 1440 + f.close_mod - 5)[el]),
                 "cross": d[el], "own_side": E.side(f.sma9, f.mid)[el], "sma9_up": (f.sma9 > f.mid)[el].astype(float),
                 "bw_atr": ((f.up - f.lo) / f.c * 100)[el]}
            for h in ("30m", "60m"):
                b[f"ret_{h}"] = fw[f"ret_{h}"][el]
            gap = np.abs(fw["entry_price"][el] / f.c[el] - 1) * 1e4 > 100
            for h in ("30m", "60m"):
                b[f"ret_{h}"][gap] = np.nan
            ev = {"symbol": s, "event_t": T[d[el] != 0]}
            for k in HT[tf]:
                g = fr[k]
                i = E.asof(g, T)
                assert_asof(g, i, T)
                b[f"{k}_zone"] = E.zone(E.take(g.c, i), E.take(g.up, i), E.take(g.mid, i), E.take(g.lo, i))
                b[f"{k}_side"] = E.side(E.take(g.sma9, i), E.take(g.mid, i))
                b[f"{k}_dist"] = (E.take(g.sma9, i) - E.take(g.mid, i)) / (E.take(g.up, i) - E.take(g.mid, i))
                ld, la = last_cross(g, X[k], T)
                b[f"{k}_lastdir"], b[f"{k}_lastage"] = ld, la
                b[f"{k}_anydir"], b[f"{k}_anyage"] = last_cross(g, X[k], T, same_day=False)
                b[f"{k}_lzone"] = E.zone(f.c[el], E.take(g.up, i), E.take(g.mid, i), E.take(g.lo, i))  # price now, closed bands
                if (tf, k) in LEAD:
                    for n, dr in (("up", 1), ("dn", -1)):
                        b[f"{k}_wait_{n}"] = next_cross_wait(g, X[k], T, dr, g.end[-1])
                    b[f"{k}_left"] = g.end[-1] - T
            # bars to the next opposite cross (closes after T; outcome only)
            ix = el[d[el] != 0]
            rc = np.full(len(ix), np.inf)
            for dr in (1, -1):
                o = np.flatnonzero(d == -dr)
                m = d[ix] == dr
                k = np.searchsorted(o, ix[m], side="right")
                rc[m] = np.where(k < len(o), np.r_[o, 0][np.minimum(k, len(o))] - ix[m], np.inf)
            for n in (5, 10, 20):
                ev[f"recross_{n}"] = np.where(ix + n < f.n, rc <= n, np.nan).astype(float)
            # lead: same-direction cross of the lower timeframe in the 30/60 minutes up to T
            if tf == "5m" and fr["1m"].n:
                g = fr["1m"]
                for w in (15, 30, 60):
                    v = np.full(len(ix), np.nan)
                    for dr in (1, -1):
                        t = g.end[X["1m"] == dr]
                        m = d[ix] == dr
                        v[m] = np.searchsorted(t, T[d[el] != 0][m], "right") > np.searchsorted(t, T[d[el] != 0][m] - w, "right")
                    v[T[d[el] != 0] < g.end[300]] = np.nan
                    ev[f"prev1m_{w}"] = v
                for n, dr in (("up", 1), ("dn", -1)):
                    t = g.end[X["1m"] == dr]
                    for w in (15, 30, 60):
                        z = (np.searchsorted(t, T, "right") > np.searchsorted(t, T - w, "right")).astype(float)
                        z[T < g.end[300]] = np.nan
                        b[f"prev1m_{n}_{w}"] = z
            bars[tf].append(pd.DataFrame(b))
            extra[tf].append(pd.DataFrame(ev))
    R = {}
    for tf in ("1m", "5m"):
        b = pd.concat(bars[tf], ignore_index=True)
        first, _ = ps.split_dates(tf)
        dd = b["T"] // 1440
        m = {x: E.date.fromordinal(int(x)).isoformat() for x in dd.unique()}
        b["date"] = dd.map(m)
        b["split"] = np.where(b.date < first, "discovery", "holdout")
        # split-specific baselines, as pb_stats.load does
        q = pd.read_parquet(os.path.join(ps.EVENTS, "baseline_by_date.parquet"), filters=[("tf", "==", tf)])
        q["split"] = np.where(q.date < first, "discovery", "holdout")
        g = q[q.horizon.isin(["30m", "60m"])].groupby(["symbol", "session", "split", "horizon"])[["sum_bps", "n"]].sum()
        b = b.join((g.sum_bps / g.n).unstack("horizon").add_prefix("splitbase_"), on=["symbol", "session", "split"])
        e = pd.concat(extra[tf], ignore_index=True)
        d = ps.load("cross", tf)
        n0 = len(d)
        at = d.attrs
        d = d.merge(e, on=["symbol", "event_t"], how="left", validate="1:1")
        keep = [c for c in b if c.split("_")[0] in ("5m", "60m", "240m") or c in ("symbol", "T")]
        d = d.merge(b[keep].rename(columns={"T": "event_t"}), on=["symbol", "event_t"], how="left", validate="1:1")
        assert len(d) == n0 and d[f"{HT[tf][0]}_lastage"].notna().any()
        for k in HT[tf]:  # engine agreement: my state equals the event table's closed state
            a = d[f"tf{k}_zone_px_closed"].fillna("NA") == d[f"{k}_zone"].fillna("NA")
            assert (d[f"tf{k}_zone_px_live"].fillna("NA") == d[f"{k}_lzone"].fillna("NA")).all()
            assert a.all() and (d[f"tf{k}_side_closed"].fillna(9) == d[f"{k}_side"].fillna(9)).all()
        d.attrs = at
        R[tf] = (d, b)
    return R


# ------------------------------------------------------------------ helpers
def state_adjusted(d, b, by, h):
    """Excess of each event minus the mean excess (signed by the event direction) of ALL bars of the same split in the same
    `by` state. Answers: does the cross add anything beyond simply being in that state?"""
    x = b[f"ret_{h}"] - b[f"splitbase_{h}"]
    m = x.groupby([b["split"], b[by]]).mean().rename("st").reset_index()
    e = d[["split", by]].merge(m, on=["split", by], how="left").st.to_numpy()
    return ps.excess(d, h) - d.direction * e


def checks(d, a, b, h, label):
    """Robustness panel for one contrast."""
    S = {"all": slice(None), "up-cross": d.direction == 1, "down-cross": d.direction == -1, "tech": d.group == "tech",
         "control": d.group == "control", "pre-market": d.session == "pre", "regular": d.session != "pre",
         "clean_only": d.clean_60m & d.clean_240m & ~d.trunc5m_recent}
    rows = []
    for n, m in S.items():
        m = np.ones(len(d), bool) if n == "all" else m.to_numpy(bool)
        rows.append(ps.contrast(d, a & m, b & m, h).assign(check=n))
    x = ps.excess(d, h)
    for sp in ("discovery", "holdout"):
        z = d.split == sp
        dif = [x[z & a & (d.symbol != s)].mean() - x[z & b & (d.symbol != s)].mean() for s in d.symbol.unique()]
        # drop the 5 days that push the difference most in its own direction
        A, B = x[z & a & x.notna()], x[z & b & x.notna()]
        full = A.mean() - B.mean()
        inf = pd.concat([(A - A.mean()).groupby(d.date).sum() / len(A), -(B - B.mean()).groupby(d.date).sum() / len(B)], axis=1).fillna(0).sum(axis=1)
        top = (inf * np.sign(full)).nlargest(5).index
        k = ~d.date.isin(top)
        r5 = x[z & a & k].mean() - x[z & b & k].mean()
        rows.append(pd.DataFrame([{"check": f"leave-one-symbol-out min..max ({sp})", ("d_" if sp == "discovery" else "h_") + "excess": min(dif),
                                   ("d_" if sp == "discovery" else "h_") + "hi": max(dif)},
                                  {"check": f"drop 5 most helpful days ({sp})", ("d_" if sp == "discovery" else "h_") + "excess": r5}]))
    t = pd.concat(rows, ignore_index=True)
    t.insert(0, "label", label)
    return t[["label", "check", "outcome", "d_n_a", "d_n_b", "d_excess", "d_lo", "d_hi", "d_p", "h_n_a", "h_n_b", "h_excess", "h_lo", "h_hi", "h_p", "holds"]].drop(columns="outcome")


def live_dir(d, k):
    z = d[f"tf{k}_zone_px_live"]
    s = np.where(z == "above_upper", 1, np.where(z == "below_lower", -1, 0))
    return pd.Series(np.where(z.isna(), None, np.where(s == 0, "inside", np.where(s == d.direction, "with", "against"))), index=d.index)


# ------------------------------------------------------------------ questions
def q1(d, b, tf):
    P = {}
    for k in HT[tf]:
        w, a, i = (d[f"htf_outside_dir_{k}"] == v for v in ("with", "against", "inside"))
        P.update({f"{k}: with vs inside": (w, i), f"{k}: against vs inside": (a, i), f"{k}: with vs against": (w, a)})
    w2 = (d.htf_outside_dir_60m == "with") & (d.htf_outside_dir_240m == "with")
    a2 = (d.htf_outside_dir_60m == "against") & (d.htf_outside_dir_240m == "against")
    P["60m+240m both: with vs against"] = (w2, a2)
    P["any HTF outside vs all inside"] = (d.any_htf_outside == 1, d.any_htf_outside == 0)
    save(ps.contrast_table(d, P, H), f"q1_{tf}_contrasts")
    L = pd.concat([ps.contrast_table(d, {f"{k} LIVE: with vs against": (live_dir(d, k) == "with", live_dir(d, k) == "against"),
                                         f"{k} LIVE: with vs inside": (live_dir(d, k) == "with", live_dir(d, k) == "inside"),
                                         f"{k} LIVE: against vs inside": (live_dir(d, k) == "against", live_dir(d, k) == "inside")}, ["30m", "60m"]) for k in HT[tf]])
    save(ps._verdict(L.reset_index(drop=True)), f"q1_{tf}_contrasts_live")
    S = {}
    for k in HT[tf]:
        for v, z, rel in (("closed", f"{k}_zone", d[f"htf_outside_dir_{k}"]), ("live", f"{k}_lzone", live_dir(d, k))):
            d["sa"] = state_adjusted(d, b, z, "60m")
            S[k, v] = ps.contrast_table(d, {f"{k} {v}, state-adjusted: with vs against": (rel == "with", rel == "against"),
                                           f"{k} {v}, state-adjusted: with vs inside": (rel == "with", rel == "inside"),
                                           f"{k} {v}, state-adjusted: against vs inside": (rel == "against", rel == "inside")}, ["sa"])
    save(ps._verdict(pd.concat(S.values(), ignore_index=True).assign(outcome="60m minus mean of all bars in the same zone")), f"q1_{tf}_state_adjusted")
    rows, cells = [], []
    for k in HT[tf]:
        z = f"{k}_zone"
        d["zone"], d["state_adj_60m"] = d[z], state_adjusted(d, b, z, "60m")
        for h in ("30m", "60m", "to1555", "state_adj_60m"):
            rows.append(ps.cell_table(d, ["zone", "direction"], h).assign(htf=k))
        d["rel"] = d[f"htf_outside_dir_{k}"]
        for h in ("30m", "60m", "to1555", "ride", "state_adj_60m"):
            cells.append(ps.cell_table(d, ["rel"], h).assign(htf=k))
    for lab, L in ((f"q1_{tf}_zone_by_direction", rows), (f"q1_{tf}_with_against_levels", cells)):
        t = pd.concat(L, ignore_index=True)
        t = ps._verdict(t)
        save(t, lab)


def q2(d, tf):
    P, dirn = {}, d.direction
    for n in (20, 60):
        for nm, c in (("px", "px_outside_side_last"), ("sma9", "sma9_outside_side_last")):
            s = d[f"{c}_{n}"]
            opp = ((s == "lower") & (dirn == 1)) | ((s == "upper") & (dirn == -1))
            same = ((s == "upper") & (dirn == 1)) | ((s == "lower") & (dirn == -1))
            d[f"rec_{nm}_{n}"] = np.select([opp, same, s == "both", s == "none"], ["reversal", "same_side", "both", "none"], None)
            P[f"{nm} last {n}: reversal vs none"] = (opp, s == "none")
            P[f"{nm} last {n}: same side vs none"] = (same, s == "none")
            P[f"{nm} last {n}: V-reversal up vs none up"] = ((s == "lower") & (dirn == 1), (s == "none") & (dirn == 1))
            P[f"{nm} last {n}: failed breakout down vs none down"] = ((s == "upper") & (dirn == -1), (s == "none") & (dirn == -1))
    save(ps.contrast_table(d, P, H), f"q2_{tf}_contrasts")
    rows = [ps.cell_table(d, [f"rec_{nm}_{n}", "direction"], h).rename(columns={f"rec_{nm}_{n}": "recent"}).assign(target=nm, last=n)
            for nm in ("px", "sma9") for n in (20, 60) for h in ("30m", "60m", "to1555")]
    save(ps._verdict(pd.concat(rows, ignore_index=True)), f"q2_{tf}_levels", show=False)


def q3(d, tf):
    x = d.direction * d[f"tf{tf}_px_dist_closed"]
    d["px_bucket"] = pd.cut(x, [-np.inf, 0, .15, .3, .6, 1, np.inf], labels=["a <0 (wrong side)", "b 0-.15", "c .15-.3", "d .3-.6", "e .6-1", "f >1 (outside)"]).astype(object)
    r = d[f"tf{tf}_bandwidth_pct"] / d.atr20_pct
    qs = r[d.split == "discovery"].quantile([1 / 3, 2 / 3]).to_numpy()  # cut points from discovery only
    d["bw_bucket"] = np.select([r.isna(), r <= qs[0], r <= qs[1]], [None, "1 narrow", "2 mid"], "3 wide")
    print(tf, "band width / daily ATR tercile cuts (discovery):", qs.round(3))
    P = {"price late (>.6) vs near (0-.3)": (x > .6, (x >= 0) & (x <= .3)), "price beyond band (>1) vs near (0-.3)": (x > 1, (x >= 0) & (x <= .3)),
         "price wrong side (<0) vs near (0-.3)": (x < 0, (x >= 0) & (x <= .3)), "narrow vs wide band": (d.bw_bucket == "1 narrow", d.bw_bucket == "3 wide")}
    save(ps.contrast_table(d, P, H), f"q3_{tf}_contrasts")
    save(ps._verdict(pd.concat([ps.cell_table(d, [c], h).rename(columns={c: "bucket"}) for c in ("px_bucket", "bw_bucket") for h in ("30m", "60m", "ride")], ignore_index=True)), f"q3_{tf}_levels")


def q4(d, b, tf):
    rows = []
    b["trend"] = np.where(b["60m_side"].isna() | b["240m_side"].isna(), None, np.where(b["60m_side"] == b["240m_side"], "60m & 240m same side", "60m & 240m opposite"))
    b["px60"] = np.where(b["60m_zone"].isna(), None, np.where(b["60m_zone"].isin(["above_upper", "below_lower"]), "60m px outside", "60m px inside"))
    b["px240"] = np.where(b["240m_zone"].isna(), None, np.where(b["240m_zone"].isin(["above_upper", "below_lower"]), "240m px outside", "240m px inside"))
    b["side60"] = b["60m_side"].map({1: "60m SMA9 above mid", -1: "60m SMA9 below mid"})
    b["zone_side60"] = b["60m_zone"].astype(str).where(b["60m_zone"].notna()) + " / SMA9 " + b["60m_side"].map({1: "above", -1: "below"}).astype(str)
    b["per_hour"] = (b["cross"] != 0) * (60.0 / int(tf[:-1]))
    b["sma9_up"] = b.own_side.map({1: 1.0, -1: 0.0})
    b["direction"], b["atr20_pct"] = 1.0, 1.0
    for by in ("side60", "zone_side60"):
        g = ps.cell_table(b, [by], "sma9_up", draws=500)[[by, "d_n", "d_days", "d_excess", "d_lo", "d_hi", "h_n", "h_days", "h_excess", "h_lo", "h_hi"]]
        tot = b[b[by].notna()].groupby("split").size()
        g["d_time_share"], g["h_time_share"] = g.d_n / tot["discovery"], g.h_n / tot["holdout"]
        rows.append(g.rename(columns={by: "state"}).assign(measure=f"share of {tf} bars with SMA9 above its midline"))
    save(pd.concat(rows, ignore_index=True), f"q4_{tf}_nested_share")
    rows = []
    for by in ("px60", "px240", "trend", "zone_side60", "session"):
        g = ps.cell_table(b, [by], "per_hour", draws=500)[[by, "d_n", "d_days", "d_excess", "d_lo", "d_hi", "h_n", "h_days", "h_excess", "h_lo", "h_hi"]]
        rows.append(g.rename(columns={by: "state"}))
    save(pd.concat(rows, ignore_index=True), f"q4_{tf}_cross_rate_per_hour")
    P = {f"{k} px outside vs inside": (b[c] == f"{k} px outside", b[c] == f"{k} px inside") for k, c in (("60m", "px60"), ("240m", "px240"))}
    P["trend same side vs opposite"] = (b.trend == "60m & 240m same side", b.trend == "60m & 240m opposite")
    for s in ("pre", "regular"):
        m = (b.session == "pre") == (s == "pre")
        P.update({f"{s}: {k} px outside vs inside": (m & (b[c] == f"{k} px outside"), m & (b[c] == f"{k} px inside")) for k, c in (("60m", "px60"), ("240m", "px240"))})
    b["per_hour_sess_adj"] = b.per_hour - b.groupby(["symbol", "session", "split"]).per_hour.transform("mean")  # removes symbol and time-of-day mix
    save(ps.contrast_table(b, P, ["per_hour", "per_hour_sess_adj"], draws=500), f"q4_{tf}_cross_rate_contrasts")
    # sma9 side persistence relative to 60m side
    P = {"60m SMA9 above vs below": (b["60m_side"] == 1, b["60m_side"] == -1), "240m SMA9 above vs below": (b["240m_side"] == 1, b["240m_side"] == -1)}
    save(ps.contrast_table(b, P, ["sma9_up"], draws=500), f"q4_{tf}_nested_contrasts")


def q5_lead(d, b, lo, hi):
    """Lift of an HTF cross in direction dirn within w minutes after a lower-timeframe cross, vs all bars."""
    rows, med, rob = [], [], []
    long = []
    for n, dr in (("up", 1), ("dn", -1)):
        q = b[["symbol", "session", "split", "date", "tf", f"{hi}_side", f"{hi}_dist", f"{hi}_left", "own_side"]].copy()
        q["direction"], q["wait"] = float(dr), b[f"{hi}_wait_{n}"]
        q["ev"] = b["cross"] == dr
        long.append(q)
    q = pd.concat(long, ignore_index=True)
    q["opposed"] = q[f"{hi}_side"] == -q.direction
    q["bin"] = np.floor((q[f"{hi}_dist"] * q.direction).clip(-2, 0) * 10)
    known = q[f"{hi}_side"].notna()
    for w in LEAD[(lo, hi)]:
        v = known & (q[f"{hi}_left"] >= w)
        hit = (q.wait <= w).astype(float).where(v)
        key = [q.symbol, q.session, q.split, q.direction]
        q["lift_all"] = hit - hit.groupby(key).transform("mean")
        ho = hit.where(q.opposed)
        q["lift_opposed"] = ho - ho.groupby(key).transform("mean")
        q["lift_matched"] = ho - ho.groupby([q.session, q.split, q.direction, q.bin]).transform("mean")
        q["hit"], q["hit_opposed"] = hit, ho
        q["atr20_pct"] = 1.0
        ev = q[q.ev].copy()
        ev["one"] = "all"
        for h, base in (("lift_all", "hit"), ("lift_opposed", "hit_opposed"), ("lift_matched", "hit_opposed")):
            for by in (["one"], ["direction"]):
                t = ps.cell_table(ev, by, h)
                t["who"] = "both" if by == ["one"] else t.direction.map({1.0: "up", -1.0: "down"})
                for p, sp in (("d_", "discovery"), ("h_", "holdout")):
                    r = [ev.loc[(ev.split == sp) & ((ev.direction == dd) if by != ["one"] else True), base].mean() for dd in (t.direction if by != ["one"] else [0])]
                    t[p + "rate_after"] = r
                    t[p + "base_rate"] = t[p + "rate_after"] - t[p + "excess"]
                t["window_min"], t["measure"] = w, h
                rows.append(t[["who", "measure", "window_min", "d_n", "d_days", "d_rate_after", "d_base_rate", "d_excess", "d_lo", "d_hi", "d_p", "h_n", "h_days", "h_rate_after", "h_base_rate", "h_excess", "h_lo", "h_hi", "h_p"]])
        for by in ("group", "sess"):  # robustness of the matched lift
            ev["group"] = np.where(ev.symbol.isin(E.TECH), "tech", "control")
            ev["sess"] = np.where(ev.session == "pre", "pre", "regular")
            t = ps.cell_table(ev, [by], "lift_matched")
            rob.append(t.assign(cut=t[by], window_min=w)[["cut", "window_min", "d_n", "d_days", "d_excess", "d_p", "h_n", "h_days", "h_excess", "h_p"]])
    t = ps._verdict(pd.concat(rows, ignore_index=True))
    save(pd.concat(rob, ignore_index=True), f"q5_lead_{lo}_to_{hi}_robust")
    save(t, f"q5_lead_{lo}_to_{hi}")
    ev = q[q.ev & known]
    for sp, g in ev.groupby("split"):
        o = g[g.opposed]
        mx = max(LEAD[(lo, hi)])
        med.append({"split": sp, "n_crosses": len(g), "htf_already_same_side": 1 - g.opposed.mean(),
                    "base_htf_same_side_all_bars": 1 - q[known & (q.split == sp)].opposed.mean(), "n_opposed": len(o),
                    f"median_wait_min_if_within_{mx}": o.wait[o.wait <= mx].median(), "within_max": (o.wait <= mx).mean()})
    save(pd.DataFrame(med), f"q5_lead_{lo}_to_{hi}_timing")


def q5_prev(d, b):
    """How often a 5m cross was preceded by a same-direction 1m cross, vs any 5m bar."""
    rows = []
    key = ["symbol", "session", "split"]
    m = b[b["T"] >= 0]
    for w in (15, 30, 60):
        bu = m.groupby(key)[[f"prev1m_up_{w}", f"prev1m_dn_{w}"]].mean()
        j = d[key].merge(bu.reset_index(), on=key, how="left")
        d[f"lift_prev_{w}"] = d[f"prev1m_{w}"].to_numpy() - np.where(d.direction == 1, j[f"prev1m_up_{w}"], j[f"prev1m_dn_{w}"])
    first, _ = ps.split_dates("1m")
    e = d[d.prev1m_60.notna()].copy()
    e["split"], e["one"] = np.where(e.date < first, "discovery", "holdout"), 1  # 1m split dates; days few
    for w in (15, 30, 60):
        b2 = b[b[f"prev1m_up_{w}"].notna()]
        for sp, g in e.groupby("split"):
            q = b2[(b2.date < first) == (sp == "discovery")]
            rows.append({"window_min": w, "split": sp, "n": len(g), "days": g.date.nunique(), "share_preceded": g[f"prev1m_{w}"].mean(),
                         "base": (q[f"prev1m_up_{w}"].mean() + q[f"prev1m_dn_{w}"].mean()) / 2})
    save(pd.DataFrame(rows).assign(lift=lambda t: t.share_preceded - t.base), "q5_5m_cross_preceded_by_1m")


def q5_after_htf(d, tf, k, wins):
    """Lower-timeframe crosses in the hours after a k-cross (same date)."""
    ld, la = d[f"{k}_lastdir"], d[f"{k}_lastage"]
    w, a = ld == d.direction, ld == -d.direction
    mx = wins[-1]
    fresh = la <= mx
    d["share_with"] = np.where(ld.notna(), w, np.nan).astype(float)
    d["age"] = pd.cut(la, [-1] + wins, labels=[f"<= {x} min" for x in wins]).astype(object)
    t = ps.cell_table(d, ["age"], "share_with")
    P = {f"fresh {k} cross (<= {mx}m): with vs against": (w & fresh, a & fresh),
         f"with fresh {k} cross vs {k} aligned, no {k} cross in {mx}m": (w & fresh, (d[f"{k}_side"] == d.direction) & ~fresh),
         f"with fresh {k} cross vs no {k} cross in {mx}m": (w & fresh, ~fresh)}
    first_ = d[fresh].sort_values("event_t").copy()
    first_["ct"] = first_.event_t - first_[f"{k}_lastage"]
    fi = first_.drop_duplicates(["symbol", "ct"]).index
    d["first_after"] = d.index.isin(fi)
    P[f"first {tf} cross after a {k} cross: with vs against"] = (w & d.first_after, a & d.first_after)
    save(t, f"q5_{tf}_after_{k}_share")
    f = d[d.first_after]
    g = f.groupby("split").agg(n=("date", "size"), days=("date", "nunique"), first_cross_with=("share_with", "mean"))
    save(g.reset_index(), f"q5_{tf}_first_after_{k}")
    return P


def q5_returns(d, tf):
    P = {}
    if tf == "1m":
        for n in (30, 60, 120):
            f = d["5m_lastage"] <= n
            w, a = f & (d["5m_lastdir"] == d.direction), f & (d["5m_lastdir"] == -d.direction)
            P[f"5m fresh same dir (<= {n}m) vs lone (no 5m cross in {n}m)"] = (w, ~f)
            P[f"5m fresh same dir vs fresh opposite (<= {n}m)"] = (w, a)
            if n == 30:
                P["5m fresh same dir (<= 30m) vs 5m same side, older cross"] = (w, ~f & (d["5m_side"] == d.direction))
        P.update(q5_after_htf(d, tf, "60m", [60, 120, 240]))
    else:
        P.update(q5_after_htf(d, tf, "60m", [60, 120, 240]))
        P.update(q5_after_htf(d, tf, "240m", [240, 480]))
    for k in ("60m", "240m"):  # last cross in either session or an earlier day, up to 24 clock hours old
        f = d[f"{k}_anyage"] <= 1440
        w, a = f & (d[f"{k}_anydir"] == d.direction), f & (d[f"{k}_anydir"] == -d.direction)
        P[f"{k} cross in the last 24h: with vs against"] = (w, a)
        P[f"with a {k} cross <24h old vs aligned with an older {k} cross"] = (w, (d[f"{k}_side"] == d.direction) & ~f & d[f"{k}_anyage"].notna())
    save(ps.contrast_table(d, P, H), f"q5_{tf}_returns_contrasts")


def q5_side_after(b, tf):
    """Share of lower-timeframe bars whose SMA 9 is already on the side of the last 60m / 240m cross, by age of that cross."""
    rows = []
    for k in ("60m", "240m"):
        x = b[b[f"{k}_anydir"].notna()].copy()
        x["same"] = np.where(x.own_side == 0, np.nan, x.own_side == x[f"{k}_anydir"]).astype(float)
        x["age"] = pd.cut(x[f"{k}_anyage"], [-1, 60, 240, 1440, 4320, np.inf], labels=["1: <=1h", "2: 1-4h", "3: 4-24h", "4: 1-3 days", "5: >3 days"]).astype(object)
        x["direction"], x["atr20_pct"] = 1.0, 1.0
        rows.append(ps.cell_table(x, ["age"], "same", draws=500).assign(cross_tf=k))
    t = pd.concat(rows, ignore_index=True)
    save(t[["cross_tf", "age", "d_n", "d_days", "d_excess", "d_lo", "d_hi", "h_n", "h_days", "h_excess", "h_lo", "h_hi"]], f"q5_{tf}_side_after_htf_cross")


def q6(d, tf):
    P, sd = {}, d.direction
    for k in HT[tf]:
        P[f"{k} SMA9 side: aligned vs against"] = (d[f"{k}_side"] == sd, d[f"{k}_side"] == -sd)
        z = d[f"htf_outside_dir_{k}"]
        P[f"{k} px outside vs inside"] = (z.isin(["with", "against"]), z == "inside")
        P[f"{k} px outside: with vs against"] = (z == "with", z == "against")
        P[f"{k} px outside against vs inside"] = (z == "against", z == "inside")
    P["all HTF aligned vs none aligned"] = (d.align_closed == d.align_max, d.align_closed == 0)
    save(ps.contrast_table(d, P, ["recross_5", "recross_10", "recross_20"]), f"q6_{tf}_recross")
    d["one"] = "all"
    save(ps.cell_table(d, ["one"], "recross_5").pipe(lambda t: pd.concat([t] + [ps.cell_table(d, ["one"], f"recross_{n}") for n in (10, 20)])), f"q6_{tf}_recross_overall")


# Q7: two filters, frozen from the discovery-only run before any holdout return was looked at.
#   F1 cross in the direction in which 60m price is outside its band (live version). Main outcome 60m.
#   F2 cross back through the midline within 20 bars of price being outside the OPPOSITE band. Main outcome ride.
def q7(d, tf):
    d["ride_x"] = d.ret_ride - d.direction * d.splitbase_60m / 60 * d.ride_minutes  # ride minus symbol/session drift for its length
    F = {"none (every cross)": np.ones(len(d), bool), "F1 with 60m outside (live)": (live_dir(d, "60m") == "with").to_numpy(),
         "F1 inverse: against 60m outside (live)": (live_dir(d, "60m") == "against").to_numpy(),
         "F2 reversal after opposite-side excursion": (d.rec_px_20 == "reversal").to_numpy()}
    rows = []
    for n, m in F.items():
        x = d[m].assign(filter=n)
        for h in ("30m", "60m", "to1555", "ride", "ride_x"):
            rows.append(ps.cell_table(x, ["filter"], h))
    t = ps._verdict(pd.concat(rows, ignore_index=True))
    save(t, f"q7_{tf}_filters")
    for sp, p in (("discovery", "d_"), ("holdout", "h_")):
        if DISC and p == "h_":
            continue
        print(f"\n{tf} raw return net of costs, {sp}")
        print(t[["filter", "outcome", p + "n", p + "days", p + "excess", p + "lo", p + "hi", p + "median", p + "net2", p + "net5"]].round(2).to_string(index=False))


def q_checks(d, b, tf):
    lw, la, li = (live_dir(d, "60m") == v for v in ("with", "against", "inside"))
    cw, ca = d.htf_outside_dir_60m == "with", d.htf_outside_dir_60m == "against"
    rv, nn = d.rec_px_20 == "reversal", d.rec_px_20 == "none"
    T = [checks(d, lw, la, "60m", "60m outside LIVE, with vs against, 60m return"), checks(d, lw, la, "30m", "60m outside LIVE, with vs against, 30m return"),
         checks(d, cw, ca, "60m", "60m outside CLOSED, with vs against, 60m return"),
         checks(d, la, li, "60m", "60m outside LIVE, against vs inside, 60m return"),
         checks(d, rv, nn, "ride", "reversal after opposite excursion (20 bars) vs none, ride"), checks(d, rv, nn, "to1555", "same, to 15:55")]
    save(pd.concat(T, ignore_index=True), f"checks_{tf}")


def q5_fresh240(d, b):
    """Follow-up of the only return contrast that passed: 5m cross in the direction of a 240m cross. Written AFTER seeing it: robustness, not new tests."""
    a240 = d["240m_anyage"]
    al, w = d["240m_side"] == d.direction, d["240m_anydir"] == d.direction
    P = {f"with 240m cross < {h}h old vs aligned, older": (w & (a240 <= h * 60), al & (a240 > h * 60)) for h in (24, 48, 72, 96, 120)}
    save(ps.contrast_table(d, P, ["60m"]), "q5_5m_fresh240_windows")
    f = a240 <= 1440
    save(checks(d, w & f, al & (a240 > 1440), "60m", "with 240m cross <24h vs aligned older, 60m return"), "q5_5m_fresh240_checks")
    x = b[b["240m_anyage"] <= 1440].copy()
    x["direction"], x["atr20_pct"], x["one"] = x["240m_anydir"], 1.0, "all 5m bars < 24h after a 240m cross, traded in its direction"
    x["ret_60m"] *= x.direction  # bar returns are unsigned; pb_stats.excess expects signed ones
    save(ps.cell_table(x, ["one"], "60m"), "q5_5m_fresh240_all_bars")
    y = d[w & f].assign(one="5m cross with a 240m cross < 24h old")
    save(pd.concat([ps.cell_table(y, ["one"], h) for h in H]), "q5_5m_fresh240_levels")
    s14 = ps.load("cross_sma14", "5m").merge(b[["symbol", "T", "240m_anydir", "240m_anyage", "240m_side"]].rename(columns={"T": "event_t"}), on=["symbol", "event_t"], how="left")
    g = s14["240m_anyage"]
    save(ps.contrast_table(s14, {"SMA 14 entries: with 240m cross <24h vs aligned, older": ((s14["240m_anydir"] == s14.direction) & (g <= 1440), (s14["240m_side"] == s14.direction) & (g > 1440))},
                           ["30m", "60m", "to1555"]), "q5_5m_fresh240_sma14")


def global_bh():
    """BH over every 5m RETURN contrast in this file together (stricter than per table)."""
    t = []
    for n in ("q1_5m_contrasts", "q1_5m_contrasts_live", "q1_5m_state_adjusted", "q2_5m_contrasts", "q3_5m_contrasts", "q5_5m_returns_contrasts"):
        t.append(pd.read_csv(f"{OUT}/4_{n}.csv").assign(table=n))
    t = ps._verdict(pd.concat(t, ignore_index=True)).sort_values("d_q")
    print("\n5m return contrasts with numbers:", int(t.d_p.notna().sum()), "| pass per-file BH:", int(t.holds.sum()))
    save(t[["table", "contrast", "outcome", "d_excess", "d_p", "d_q", "h_excess", "h_p1", "holds"]].head(12), "global_bh_5m")


def main():
    R = build()
    for tf in ("5m", "1m"):
        d, b = R[tf]
        print(f"\n################ {tf}: {len(d)} crosses, {len(b)} bars; dropped {d.attrs['dropped']}")
        q1(d, b, tf)
        q2(d, tf)
        q3(d, tf)
        q4(d, b, tf)
        q5_returns(d, tf)
        q5_side_after(b, tf)
        q6(d, tf)
        q7(d, tf)
        q_checks(d, b, tf)
    q5_lead(*R["1m"], "1m", "5m")
    q5_lead(*R["1m"], "1m", "60m")
    q5_lead(*R["5m"], "5m", "60m")
    q5_prev(*R["5m"])
    q5_fresh240(*R["5m"])
    global_bh()
    return R


if __name__ == "__main__":
    R = main()
    if not DISC:
        import pickle
        pickle.dump(R, open("/tmp/a4_R.pkl", "wb"))
