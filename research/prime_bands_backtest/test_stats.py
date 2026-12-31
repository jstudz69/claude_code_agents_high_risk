"""Tests for pb_stats: `python test_stats.py [--events DIR]`."""
import sys

import numpy as np
import pandas as pd

import pb_stats as ps


def fake(rng, days=30, per_day=30, effect=0.0, day_sd=5.0, sd=20.0):
    """Clustered data: a shared daily shock plus noise; group b exists on the same dates."""
    n = days * per_day
    d = np.repeat(np.arange(days), per_day)
    x = rng.normal(0, day_sd, days)[d] + rng.normal(0, sd, n)
    g = rng.integers(0, 2, n)
    return pd.DataFrame({"tf": "5m", "date": [f"d{k:03d}" for k in d], "split": np.where(d < days * .6, "discovery", "holdout"),
                         "direction": 1.0, "atr20_pct": 2.0, "g": g, "ret_30m": x + effect * g, "splitbase_30m": 0.0})


def test_false_positive_rate():
    out = []
    for D in (8, 15, 60):
        r = np.random.default_rng(D)
        naive, mean, diff = [], [], []
        for _ in range(500):
            f = fake(r, days=D)
            v, d = f.ret_30m.to_numpy(), f.date.to_numpy()
            mean.append(ps._boot([(v, d)], 500)[3] < .05)
            a = f.g.to_numpy() == 1
            diff.append(ps._boot([(v[a], d[a]), (v[~a], d[~a])], 500)[3] < .05)
            naive.append(abs(v.mean() / (v.std() / np.sqrt(len(v)))) > 1.96)
        m, c = np.mean(mean), np.mean(diff)
        assert .02 <= m <= .085 and .02 <= c <= .085, (D, m, c)
        out.append(f"{D} days: mean {m:.3f}, contrast {c:.3f} (ignoring days {np.mean(naive):.2f})")
    return "false positives at nominal 0.05: " + "; ".join(out)


def test_known_effect():
    r = np.random.default_rng(1)
    cover, est, held = [], [], []
    for _ in range(200):
        f = fake(r, days=60, per_day=40, effect=6.0)
        t = ps.contrast(f, f.g == 1, f.g == 0, "30m", draws=500).iloc[0]
        est.append(t.d_excess)
        cover.append(t.d_lo <= 6 <= t.d_hi)
        held.append(t.holds)
    assert abs(np.mean(est) - 6) < .4 and .90 <= np.mean(cover) <= .99 and np.mean(held) > .9
    return f"effect 6.0 estimated {np.mean(est):.2f}, CI coverage {np.mean(cover):.3f}, holds in {np.mean(held):.0%}"


def test_null_rarely_holds():
    r = np.random.default_rng(2)
    n = h = 0
    for _ in range(60):
        f = fake(r, days=60, per_day=60)
        f["cell"] = r.integers(0, 6, len(f))
        t = ps.cell_table(f, ["cell"], "30m", min_events=50, draws=300)
        n, h = n + len(t), h + t.holds.sum()
    assert h / n < .03, h / n
    return f"{h}/{n} null cells marked holds"


def test_bh_and_minimums():
    q = ps.bh([.01, .04, .03, np.nan, .5])
    assert np.allclose(q, [.04, .16 / 3, .16 / 3, np.nan, .5], equal_nan=True)
    f = fake(np.random.default_rng(3), days=20, per_day=30)  # 12 discovery days: below the 15-day minimum
    t = ps.cell_table(f, "g", "30m")
    assert t.d_excess.isna().all() and (t.d_days == 12).all() and not t.holds.any()
    assert ps.cell_table(f.assign(tf="1m"), "g", "30m").h_excess.notna().all()  # 8 days suffice in the 1m holdout
    return "BH values, thin cells blanked"


def test_load_baseline(events_dir=ps.EVENTS):
    """On the real tables: filters, no overlap of splits, baseline rebuilt by hand, excess of ALL bars is zero by construction."""
    d = ps.load("cross", "5m", events_dir=events_dir)
    first, _ = ps.split_dates("5m", events_dir)
    assert (d.entry_gap_bps.abs() <= 100).all() and d.date[d.split == "discovery"].max() < first <= d.date[d.split == "holdout"].min()
    b = pd.read_parquet(f"{events_dir}/baseline_by_date.parquet")
    for _, r in d.sample(20, random_state=1).iterrows():
        k = b[(b.symbol == r.symbol) & (b.tf == "5m") & (b.session == r.session) & (b.horizon == "30m") & ((b.date < first) == (r.split == "discovery"))]
        assert np.isclose(r.splitbase_30m, k.sum_bps.sum() / k.n.sum())
    r = d[d.ret_30m.notna()]
    assert np.allclose(ps.excess(r, "30m"), r.ret_30m - r.direction * r.splitbase_30m)
    sizes = {}
    for t, tf, tg in [("cross", "1m", None), ("cross_sma14", "5m", None)] + [(a, b, c) for a in ("outside", "reentry") for b in ("1m", "5m", "60m", "240m") for c in ("price", "sma9")]:
        x = ps.load(t, tf, target=tg, events_dir=events_dir)
        assert len(x) and x[[c for c in x if c.startswith("splitbase_")]].notna().any().any()
        sizes[f"{t}/{tf}/{tg}"] = (len(x), len(ps.load(t, tf, target=tg, clean_only=True, events_dir=events_dir)))
    return f"holdout starts {first}; loaded rows (default, clean_only): {sizes}"


def test_setup_support(events_dir=ps.EVENTS):
    """load('setup'), the agreement baseline by hand, late-entry and exit-rule outcomes."""
    for tf in ("1m", "5m"):
        d = ps.load("setup", tf, events_dir=events_dir)
        first, _ = ps.split_dates(tf, events_dir)
        b = pd.read_parquet(f"{events_dir}/baseline_agree_by_date.parquet")
        s = d[d.is_strategy & d.ret_30m.notna()]
        assert s.splitagree_30m.notna().all()
        for _, r in s.sample(15, random_state=2).iterrows():
            k = b[(b.symbol == r.symbol) & (b.tf == tf) & (b.session == r.session) & (b.horizon == "30m") & (b.agree_dir == r.direction)
                  & ((b.date < first) == (r.split == "discovery"))]
            assert np.isclose(r.splitagree_30m, k.sum_bps.sum() / k.n.sum())
        assert np.allclose(ps.excess(s, "30m", base="agree"), s.ret_30m - s.splitagree_30m)
        x = s[s.ret_late3_30m.notna()]
        assert np.allclose(ps.excess(x, "late3_30m"), x.ret_late3_30m - x.direction * x.splitbase_30m)
        assert ps.excess(s, "mid_epi").equals(s.ret_mid_epi)
        t = ps.cell_table(s, ["direction"], "mid_epi", min_events=20, min_days=5)
        assert t.d_net2.notna().all()
    return "both triggers"


if __name__ == "__main__":
    fails = 0
    ev = sys.argv[2] if len(sys.argv) > 2 else ps.EVENTS
    for t in (test_bh_and_minimums, test_false_positive_rate, test_known_effect, test_null_rarely_holds, test_load_baseline, test_setup_support):
        try:
            print("PASS", t.__name__, t(ev) if t in (test_load_baseline, test_setup_support) else t(), flush=True)
        except Exception as e:
            fails += 1
            print("FAIL", t.__name__, type(e).__name__, e, flush=True)
    sys.exit(bool(fails))
