"""Build panel.parquet (one row per stock-day from 2020-01-02) and print the sanity report.

python3 build_panel.py --bars DIR --universe FILE --out FILE [--jobs 4]
python3 build_panel.py --report FILE        # sanity report of an existing panel
"""
import argparse
import os
from multiprocessing import Pool

import numpy as np
import pandas as pd

import sf_panel as sf

_etf, _bars = {}, None


def _init(bars, names):
    global _bars
    _bars = bars
    _etf.update({k: sf.load_daily(bars, k) for k in names})


def _one(meta):
    s = meta["symbol"]
    if not os.path.exists(os.path.join(_bars, f"{s}_day.parquet")):
        return s, None
    d = sf.load_daily(_bars, s)
    if d.empty:
        return s, None
    return s, sf.build_symbol(s, meta, d, sf.load_30m(_bars, s), _etf)


def build(bars, universe, jobs=1):
    u = universe.to_dict("records")
    names = sorted({"SPY"} | set(universe.gate_etf) | set(universe.sector_etf))
    if jobs > 1:
        with Pool(jobs, _init, (bars, names)) as pool:
            res = pool.map(_one, u, chunksize=4)
    else:
        _init(bars, names)
        res = [_one(m) for m in u]
    miss = [s for s, f in res if f is None]
    if miss:
        print("NO DAILY FILE, skipped:", miss)
    p = pd.concat([f for _, f in res if f is not None], ignore_index=True)
    p = p.sort_values(["date", "symbol"], kind="stable", ignore_index=True)
    return sf.add_excess(p)


def report(p, seed=7):
    pd.set_option("display.width", 200, "display.max_columns", 60)
    e, s = p[p.long_eligible], p[p.short_eligible]
    t = e[e.tf_agree.notna()]
    pct = lambda x: f"{100 * x:.1f}%"
    print(f"\n== SANITY REPORT\nrows {len(p)}, symbols {p.symbol.nunique()}, dates {p.date.min():%F} .. {p.date.max():%F} ({p.date.nunique()})")
    print(f"long-eligible {len(e)} ({pct(len(e) / len(p))}), short-eligible {len(s)}, short-eligible without the $10 rule {int(p.short_eligible_noprice.sum())}")
    print("long-eligible names per day by year", e.groupby([e.date.dt.year, "date"]).size().groupby(level=0).mean().round(0).to_dict())
    print("NaN among long-eligible:", {k: int(v) for k, v in e[["l_score", "s_score", "gate_state", "sect_state", "daily_pb_side", "tf_agree", "spy_above200",
                                                                 "l_ret_1", "l_ret_20", "l_R"]].isna().sum().items()})
    print("\n-- share of long-eligible stock-days in each state")
    for k in ("gate_state", "sect_state", "daily_pb_side", "tf_agree", "tf_side_30m", "tf_side_4h", "spy_above200", "l_pass", "s_pass", "l_bin", "s_bin"):
        print(f"{k:14}", e[k].value_counts(normalize=True).sort_index().round(4).to_dict())
    print("s_pass share of short-eligible", pct(s.s_pass.mean()))
    if len(t):
        n = t.groupby("date").size()
        print(f"tf_agree: {len(t)} stock-days, {n.index[0]:%F} .. {n.index[-1]:%F} ({len(n)} days); first day with 50%/90% of the universe:",
              *[f"{(n / e.groupby('date').size().reindex(n.index) >= q).idxmax():%F}" for q in (.5, .9)])
        print("basis-break stock-days set to NaN:", e[e.tf_basis_break == 1].groupby("symbol").size().to_dict())
    print("\n-- score distribution"), print(e[["l_score", "l_score_no_setup", "s_score"]].describe().round(2).T.to_string())
    print("component means (max):", {k: round(e[k].mean(), 2) for k in ("l_trend", "l_flow", "l_rs", "l_setup", "l_mom", "s_trend", "s_flow", "s_rs", "s_setup", "s_mom")})
    print("setup points long", e.l_setup.value_counts(normalize=True).sort_index().round(3).to_dict(),
          "| alt choices change the long pass flag on",
          {a: pct((((e.l_score_no_setup + e[a]) >= 7) != (e.l_pass == 1)).mean()) for a in ("l_setup_alt_above", "l_setup_alt_win")},
          "| 1-day instead of 5-day slope on", pct((((e.l_score - e.l_t1_above_rising50 + e.l_t1_alt1d) >= 7) != (e.l_pass == 1)).mean()))
    print("\n-- overlap (long side)")
    for nm, x, cols in (("2020-now", e, {"gate": e.gate_state == 1, "score": e.l_pass == 1, "daily_pb": e.daily_pb_side == 1}),
                        ("tf sample", t, {"gate": t.gate_state == 1, "score": t.l_pass == 1, "tf": t.tf_agree == 1, "daily_pb": t.daily_pb_side == 1})):
        if not len(x):
            continue
        m = pd.DataFrame(cols).astype(float)
        print(nm, "base rates", m.mean().round(3).to_dict(), "\n phi correlation\n", m.corr().round(3).to_string())
        print(" P(column | row)\n", pd.DataFrame({b: {a: m[b][m[a] == 1].mean() for a in m} for b in m}).round(3).to_string())
    print("rank corr l_score vs gate_state / tf_agree / daily_pb:", {k: round(e[["l_score", k]].corr("spearman").iloc[0, 1], 3) for k in ("gate_state", "tf_agree", "daily_pb_side")})
    print("\n-- names per day (mean / median / share of days with none)")
    for nm, x, m in (("long score>=7", e, e.l_pass == 1), ("long score+gate", e, e.both_long == 1), ("long score+gate, tf sample", t, t.both_long == 1),
                     ("long all three", t, t.all3_long == 1), ("short score>=7", s, s.s_pass == 1), ("short score+gate", s, s.both_short == 1),
                     ("short all three", s[s.tf_agree.notna()], s.all3_short[s.tf_agree.notna()] == 1),
                     ("fresh long score", e, e.fresh_l_pass), ("fresh long both", e, e.fresh_both_long), ("fresh long all3", t, t.fresh_all3_long)):
        if len(x):
            k = m.groupby(x.date).sum()
            print(f"{nm:28} {k.mean():7.1f} {k.median():6.0f} {pct((k == 0).mean()):>7}")
    print("\n-- outcomes, long-eligible (bps; no verdicts, plumbing check only)")
    print(e[[c for c in p.columns if c.startswith(("l_ret", "l_xret", "l_R", "l_xR", "l_hit", "s_R", "s_hit"))]].describe(percentiles=[.01, .5, .99]).round(2).T.to_string())
    print("\n-- 5 random stock-days")
    ks = ["close", "sma10", "sma20", "sma50", "sma200", "l_trend", "net_flow20_pct", "updown_vol20", "cmf20", "obv_slope20", "l_flow", "rs21_pts", "rs63_pts", "l_rs",
          "atr14", "l_trigger", "l_dist_trig_atr", "l_ext20_atr", "l_setup", "rsi14", "macd_hist", "l_mom", "l_score", "s_score", "gate_etf", "gate_vs20_pct",
          "gate_rel21_pts", "gate_state", "tf_side_30m", "tf_side_4h", "tf_agree", "daily_pb_side", "l_ret_5", "l_xret_5", "l_R"]
    x = e.sample(3, random_state=seed)
    x = pd.concat([x, t.sample(2, random_state=seed)]) if len(t) else x
    x = x.set_index(x.symbol + " " + x.date.dt.strftime("%F"))[ks]
    print(x.apply(lambda c: c.round(3) if c.dtype.kind == "f" else c).T.to_string())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars")
    ap.add_argument("--universe")
    ap.add_argument("--out")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--report")
    a = ap.parse_args()
    if a.report:
        return report(pd.read_parquet(a.report))
    if not (a.bars and a.universe and a.out):
        ap.error("--bars, --universe and --out are required")
    p = build(a.bars, pd.read_csv(a.universe, dtype={"industry": str}), a.jobs)
    p.to_parquet(a.out, index=False)
    print("wrote", a.out, p.shape)
    report(p)


if __name__ == "__main__":
    main()
