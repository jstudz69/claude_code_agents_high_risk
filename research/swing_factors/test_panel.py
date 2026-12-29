"""Tests: no lookahead, independent recomputation, outcome rules, excess, statistics.

python3 -m pytest -q test_panel.py          # synthetic store + the real store if it exists (SF_BARS / SF_UNIVERSE override)
python3 test_panel.py --fpr [SIMS]          # false-positive table of the block bootstrap
"""
import math
import os
import sys

import numpy as np
import pandas as pd
import pytest

import build_panel as bp
import sf_panel as sf
import sf_stats as st

sys.path.insert(0, os.path.join(sf.HERE, "..", "..", "tools"))
import prime_bands as ref  # noqa: E402

REAL = os.environ.get("SF_BARS", "/home/user/pb_data/swing/bars")
REAL_UNI = os.environ.get("SF_UNIVERSE", "/home/user/pb_data/swing/universe.csv")
REAL_SYMS = "NVDA MSFT CRWD JPM XOM LLY PLTR BDX HON CVNA NEE FDX".split()
rng = np.random.default_rng(11)


# ---------------------------------------------------------------- stores
def synth_store(path):
    """8 stocks + ETFs, daily 2022-06..2025-12 and 30m over the last 9 months, with a late listing and missing 30m bars."""
    r = np.random.default_rng(3)
    days = pd.bdate_range("2022-06-01", "2025-12-31")
    mkt = r.normal(0.0003, 0.01, len(days))
    syms = ["SPY", "XLK", "XLF", "SMH"] + [f"S{i}" for i in range(8)]
    for j, s in enumerate(syms):
        sc = 0.002 if s == "SPY" else 0.006 if j < 4 else 0.022
        c = 60 * np.exp(np.cumsum(mkt + r.normal(0, sc, len(days))))
        o = np.r_[c[0], c[:-1]] * np.exp(r.normal(0, sc / 2, len(days)))
        w = np.abs(r.normal(0, sc / 2 + 0.002, (2, len(days))))
        d = pd.DataFrame(dict(ts_utc=days.tz_localize("UTC"), open=o, high=np.maximum(o, c) * (1 + w[0]), low=np.minimum(o, c) * (1 - w[1]),
                              close=c, volume=r.integers(int(4e5), int(3e6), len(days)), session="reg"))
        if s == "S7":
            d = d.iloc[300:]
        d.to_parquet(os.path.join(path, f"{s}_day.parquet"), index=False)
        if j >= 4:
            rows = []
            for k in range(len(days) - 190, len(days)):
                t = pd.date_range(days[k] + pd.Timedelta(hours=4), periods=32, freq="30min")
                t = t[(r.random(32) > 0.15) | ((np.arange(32) >= 11) & (np.arange(32) < 24))]
                walk = np.cumsum(r.normal(0, sc / 5, len(t)))
                p = c[k] * np.exp(walk - walk[t < days[k] + pd.Timedelta(hours=16)][-1])  # 16:00 price = daily close
                q = np.r_[o[k], p[:-1]]
                rows.append(pd.DataFrame(dict(ts_utc=t.tz_localize("America/New_York").tz_convert("UTC"), open=q, high=np.maximum(p, q) * 1.001,
                                              low=np.minimum(p, q) * 0.999, close=p, volume=1000, session="x")))
            pd.concat(rows).to_parquet(os.path.join(path, f"{s}_30minute.parquet"), index=False)
    return pd.DataFrame([dict(symbol=f"S{i}", sector="x", gate_etf="SMH" if i % 2 else "XLF", sector_etf="XLK" if i % 2 else "XLF") for i in range(8)])


@pytest.fixture(scope="module", params=["synthetic", "real"])
def store(request, tmp_path_factory):
    if request.param == "synthetic":
        path = str(tmp_path_factory.mktemp("bars"))
        uni = synth_store(path)
    else:
        if not (os.path.isdir(REAL) and os.path.exists(REAL_UNI)):
            pytest.skip("real store not built")
        path, uni = REAL, pd.read_csv(REAL_UNI, dtype={"industry": str})
        uni = uni[uni.symbol.isin(REAL_SYMS)].reset_index(drop=True)
        assert len(uni) >= 8
    names = sorted({"SPY"} | set(uni.gate_etf) | set(uni.sector_etf))
    raw = {s: sf.load_daily(path, s) for s in names + list(uni.symbol)}
    m30 = {s: sf.load_30m(path, s) for s in uni.symbol}
    return dict(uni=uni.to_dict("records"), raw=raw, m30=m30, names=names, full=run(uni.to_dict("records"), raw, m30, names))


def run(uni, raw, m30, names, start=sf.START):
    e = {k: raw[k] for k in names}
    p = pd.concat([sf.build_symbol(m["symbol"], m, raw[m["symbol"]], m30[m["symbol"]], e, start) for m in uni], ignore_index=True)
    return sf.add_excess(p)


def end_of_30m(df):
    return pd.DatetimeIndex(df["ts_utc"]) + pd.Timedelta(minutes=30)


def close_utc(D):
    return (pd.Timestamp(D) + pd.Timedelta(minutes=ref.close_minute(pd.Timestamp(D).date()))).tz_localize("America/New_York").tz_convert("UTC")


def same(a, b, msg=""):
    """Equal strings, NaNs in the same places, numbers equal to 1e-9 relative."""
    for k in a.index:
        x, y = a[k], b[k]
        if isinstance(x, str) or isinstance(y, str) or x is None:
            assert x == y, (msg, k, x, y)
        elif isinstance(x, pd.Timestamp):
            assert x == y, (msg, k)
        else:
            x, y = float(x), float(y)
            assert (math.isnan(x) and math.isnan(y)) or x == y or abs(x - y) <= 1e-9 * max(1, abs(x), abs(y)), (msg, k, x, y)


def sample_rows(p, n, seed, tf_share=0.5):
    e = p[p.bars_prior >= 200]
    t = e[e.tf_agree.notna()]
    k = min(int(n * tf_share), len(t))
    x = pd.concat([t.sample(k, random_state=seed), e.sample(n - k, random_state=seed)])
    early = t[t.date.map(lambda d: ref.close_minute(d.date())) == 780]  # half days
    return pd.concat([x, early.head(3)]).drop_duplicates(["symbol", "date"])


# ---------------------------------------------------------------- (a) truncation
def test_truncation(store):
    p, fac = store["full"], sf.factor_columns(store["full"])
    x = sample_rows(p, 60, 1)
    assert (x.tf_agree.notna()).sum() >= 25
    for _, row in x.iterrows():
        D, s = row.date, row.symbol
        meta = next(m for m in store["uni"] if m["symbol"] == s)
        etfs = {k: store["raw"][k].loc[:D] for k in store["names"]}
        q = store["m30"][s]
        q = q[np.asarray(end_of_30m(q) <= close_utc(D))]
        f = sf.build_symbol(s, meta, store["raw"][s].loc[:D], q, etfs).iloc[-1]
        assert f.date == D
        same(row[fac], f[fac], f"{s} {D}")


# ---------------------------------------------------------------- (b) perturbation
def test_perturbation(store):
    p = store["full"]
    fac, out = sf.factor_columns(p), sf.outcome_columns(p)
    tf_days = np.sort(p.date[p.tf_agree.notna()].unique())
    allday = np.sort(p.date.unique())
    for D in (pd.Timestamp(allday[len(allday) // 3]), pd.Timestamp(tf_days[len(tf_days) // 2])):
        raw, D64 = {}, np.datetime64(D)
        for s, d in store["raw"].items():
            d = d.copy()
            m = d.index > D
            oc = d.loc[m, ["open", "close"]].to_numpy() * np.exp(rng.normal(0, 0.2, (m.sum(), 2)))
            d.loc[m, ["open", "high", "low", "close"]] = np.c_[oc[:, 0], oc.max(axis=1) * 1.05, oc.min(axis=1) * 0.95, oc[:, 1]]
            d.loc[m, "volume"] = rng.integers(1e5, 1e8, m.sum()).astype(float)
            raw[s] = d
        m30 = {}
        for s, d in store["m30"].items():
            d = d.copy()
            m = np.asarray(end_of_30m(d) > close_utc(D))
            d.loc[m, ["open", "high", "low", "close"]] = d.loc[m, ["open", "high", "low", "close"]].to_numpy() * np.exp(rng.normal(0, 0.2, (m.sum(), 1)))
            m30[s] = d
        q = run(store["uni"], raw, m30, store["names"])
        a, b = p[p.date <= D].reset_index(drop=True), q[q.date <= D].reset_index(drop=True)
        pd.testing.assert_frame_equal(a[fac], b[fac], rtol=1e-12, atol=1e-12)
        # outcomes: untouched when the window ends by D, changed for the last signal days
        cut = allday[np.searchsorted(allday, D64) - sf.HOLD]
        safe = a.date <= cut
        pd.testing.assert_frame_equal(a.loc[safe, out], b.loc[safe, out])
        last = a.date == D
        for k in ("l_ret_1", "l_ret_20", "s_ret_5", "l_xret_5"):
            assert (a.loc[last, k] != b.loc[last, k]).all(), k
        # and factors after D do change
        assert (p[p.date > D].l_score.to_numpy() != q[q.date > D].l_score.to_numpy()).mean() > 0.3


# ---------------------------------------------------------------- (c) plain-loop recomputation
def mean(x):
    return sum(x) / len(x)


def loop_wilder(x, n):
    v = mean(x[:n])
    for y in x[n:]:
        v = (v * (n - 1) + y) / n
    return v


def loop_ema(x, n):
    v, out = mean(x[:n]), []
    out.append(v)
    for y in x[n:]:
        v = v + 2 / (n + 1) * (y - v)
        out.append(v)
    return out


def loop_score(bars, spy, long):
    """The rubric for the last bar, written out rule by rule. bars: list of (o, h, l, c, v); spy: closes on the same dates."""
    H, L, C, V = ([b[i] for b in bars] for i in (1, 2, 3, 4))
    n, c = len(C), C[-1]
    m = lambda k, back=0: mean(C[n - back - k:n - back])
    better = (lambda a, b: a > b) if long else (lambda a, b: a < b)
    trend = 0
    trend += better(c, m(50)) and better(m(50), m(50, 5))
    trend += better(m(50), m(200))
    trend += better(m(10), m(20)) and better(m(20), m(50))
    net = tot = up = dn = num = den = 0.0
    for i in range(n - 20, n):
        val = C[i] * V[i]
        tot += val
        if C[i] > C[i - 1]:
            net, up = net + val, up + V[i]
        elif C[i] < C[i - 1]:
            net, dn = net - val, dn + V[i]
        num += V[i] * ((C[i] - L[i]) - (H[i] - C[i])) / (H[i] - L[i]) if H[i] > L[i] else 0
        den += V[i]
    obv, series = 0.0, []
    for i in range(1, n):
        obv += V[i] if C[i] > C[i - 1] else -V[i] if C[i] < C[i - 1] else 0
        series.append(obv)
    y = series[-20:]
    slope = sum((k - 9.5) * (v - mean(y)) for k, v in enumerate(y))
    flow = [net / tot * 100 > 10, up > 1.3 * dn, num / den > 0.05, slope > 0] if long else \
           [net / tot * 100 < -10, dn > 1.3 * up, num / den < -0.05, slope < 0]
    flow = {4: 2, 3: 1.5, 2: 1}.get(sum(flow), 0)
    rs = 0
    for k, big in ((21, 3), (63, 5)):
        x = ((c / C[-1 - k] - 1) - (spy[-1] / spy[-1 - k] - 1)) * 100 * (1 if long else -1)
        rs += 1 if x > big else 0.5 if x > 0 else 0
    tr = [H[0] - L[0]] + [max(H[i], C[i - 1]) - min(L[i], C[i - 1]) for i in range(1, n)]
    a = loop_wilder(tr, 14)
    prior20 = list(range(n - 21, n - 1))[:-3]  # the 20 sessions before today without the last 3 of them
    if long:
        dist, ext = (max(H[i] for i in prior20) - c) / a, (c - m(20)) / a
    else:
        dist, ext = (c - min(L[i] for i in prior20)) / a, (m(20) - c) / a
    if better(m(50), c):
        setup = 0
    elif -1 <= dist <= 1.5 and ext < 4:
        setup = 2
    elif 4 <= ext <= 5 or (1.5 < dist <= 2.5 and ext < 4):
        setup = 1
    else:
        setup = 0
    ch = [C[i] - C[i - 1] for i in range(1, n)]
    g, b = loop_wilder([max(x, 0) for x in ch], 14), loop_wilder([max(-x, 0) for x in ch], 14)
    rsi = 100 * g / (g + b)
    e12, e26 = loop_ema(C, 12), loop_ema(C, 26)
    macd = [x - y for x, y in zip(e12[14:], e26)]
    sig = loop_ema(macd, 9)[-1]
    mom = 0.5 * (50 <= rsi <= 80 if long else 20 <= rsi <= 50) + 0.5 * better(macd[-1], sig)
    dv = mean([C[i] * V[i] for i in range(n - 20, n)])
    total = trend + flow + rs + setup + mom
    if dv < 5e6 or c < 1 or n < 60:
        total = min(total, 5)
    return dict(trend=trend, flow=flow, rs=rs, setup=setup, mom=mom, score=total)


def loop_gate(e, s):
    """e, s: ETF and SPY closes on common dates."""
    above, rel = e[-1] - mean(e[-20:]), e[-1] / e[-22] - s[-1] / s[-22]
    return 1 if above > 0 and rel > 0 else -1 if above < 0 and rel < 0 else 0


def loop_tf(q, D, minutes):
    """Reference tool end to end: its session filter, its resampler, its bands."""
    bars = [dict(begins_at=t.isoformat(), high_price=h, low_price=l, close_price=c)
            for t, h, l, c in zip(q.ts_utc, q.high, q.low, q.close) if ref.in_session(t.isoformat())]
    if minutes > 30:
        bars = ref.resample(bars, minutes, "ext")
    cl, use = close_utc(D), []
    for b in bars:
        d, m = ref.et_time(b["begins_at"])
        left = 240 + (m - 240) // minutes * minutes  # a group's first bar may be missing, its slot is not
        end = (pd.Timestamp(d) + pd.Timedelta(minutes=min(left + minutes, 1200))).tz_localize("America/New_York")
        if end <= cl:
            use.append(b)
    if len(use) < 265:
        return None
    h, l, c = (np.array([b[k] for b in use], dtype=float) for k in ("high_price", "low_price", "close_price"))
    mid = ref.prime_bands(h, l, c)[1][-1]
    s9 = mean(list(c[-9:]))
    return 1 if s9 > mid else -1 if s9 < mid else 0


def test_independent_loops(store):
    p, raw = store["full"], store["raw"]
    spy = raw["SPY"]
    x = sample_rows(p, 60, 2)
    seen = {}
    for _, r in x.iterrows():
        D = r.date
        d = raw[r.symbol].loc[:D]
        bars, sc = list(d[["open", "high", "low", "close", "volume"]].itertuples(index=False, name=None)), spy.close.reindex(d.index).tolist()
        for pre, long in (("l_", True), ("s_", False)):
            for k, v in loop_score(bars, sc, long).items():
                assert r[pre + k] == pytest.approx(v, abs=1e-9), (r.symbol, D, pre + k)
                seen.setdefault(pre + k, set()).add(float(v))
        for k, e in (("gate_state", r.gate_etf), ("sect_state", r.sector_etf)):
            assert r[k] == loop_gate(raw[e].close.loc[:D].tolist(), spy.close.loc[:D].tolist()), (r.symbol, D, k)
        q = store["m30"][r.symbol]
        s30, s4 = loop_tf(q, D, 30), loop_tf(q, D, 240)
        for k, v in (("tf_side_30m", s30), ("tf_side_4h", s4)):
            assert (v is None and np.isnan(r[k])) or r[k] == v, (r.symbol, D, k)
        if s30 is None or s4 is None or r.tf_basis_break == 1:
            assert np.isnan(r.tf_agree)
        else:
            assert r.tf_agree == (s30 if s30 == s4 else 0)
    # the sample must have exercised the rules, not just zeros
    assert seen["l_setup"] == {0, 1, 2} and seen["s_setup"] >= {0, 2} and len(seen["l_flow"]) == 4 and len(seen["l_trend"]) >= 3


def test_fresh_and_flags(store):
    p = store["full"]
    k = 0
    for _, g in p.groupby("symbol"):
        g = g.reset_index(drop=True)
        for col, st_ in (("fresh_l_pass", g.l_pass), ("fresh_gate_short", (g.gate_state == -1).astype(float).where(g.gate_state.notna())),
                         ("fresh_all3_long", g.all3_long)):
            v = st_.tolist()
            for i in range(5, len(g)):
                want = v[i] == 1 and all(v[j] == 0 for j in range(i - 5, i))
                assert g[col][i] == want
                k += want
    assert k > 50
    assert ((p.dollar_vol20 >= 5e6) & (p.bars_prior >= 200) == p.long_eligible).all()
    m = st.fresh_mask(p, p.l_pass)
    late = p.day_idx > p.day_idx.min() + 5
    assert (m == p.fresh_l_pass)[late].all()


def test_early_close_uses_1300_state(store):
    p = store["full"]
    e = p[p.date.map(lambda d: ref.close_minute(d.date())) == 780]
    e = e[e.tf_side_4h.notna()]
    if not len(e):
        pytest.skip("no half day inside the 30m history")
    assert (e.tf_bar_end_4h == 720).all() and (e.tf_bar_end_30m <= 780).all()
    o = p[p.tf_side_4h.notna() & ~p.date.isin(e.date)]
    assert (o.tf_bar_end_4h <= 960).all() and (o.tf_bar_end_30m <= 960).all() and (o.tf_bar_end_4h == 960).mean() > 0.99


# ---------------------------------------------------------------- (d) outcomes
def naive_trade(rows, atr, long):
    """rows: the 20 sessions after the signal as (o, h, l, c)."""
    k = 1 if long else -1
    e, R = rows[0][0], 1.5 * atr
    pnl, size, hit = 0.0, 1.0, 0
    for o, h, l, c in rows:
        best, worst = (h - e, l - e) if long else (e - l, e - h)
        if k * (o - e) <= -R:
            return hit, pnl + size * k * (o - e) / R
        if worst <= -R:
            return hit, pnl - size
        if best >= 1.5 * R and not hit:
            pnl, size, hit = pnl + 0.75, 0.5, 1
        if best >= 3 * R:
            return hit, pnl + 1.5
    return hit, pnl + size * k * (rows[-1][3] - e) / R


def test_outcomes_naive(store):
    p, raw = store["full"], store["raw"]
    x = p[p.bars_prior >= 200].sample(500, random_state=5)
    n = 0
    for _, r in x.iterrows():
        d = raw[r.symbol]
        i = d.index.get_loc(r.date)
        for h in sf.H:
            if i + h >= len(d):
                assert np.isnan(r[f"l_ret_{h}"])
                continue
            v = (d.close.iloc[i + h] / d.open.iloc[i + 1] - 1) * 1e4
            assert r[f"l_ret_{h}"] == pytest.approx(v, abs=1e-6) and r[f"s_ret_{h}"] == pytest.approx(-v, abs=1e-6)
        w = list(d.iloc[i + 1:i + 21][["open", "high", "low", "close"]].itertuples(index=False, name=None))
        for pre, long in (("l_", True), ("s_", False)):
            if len(w) < 20:
                assert np.isnan(r[pre + "R"]) and np.isnan(r[pre + "hit15"])
                continue
            hit, R = naive_trade(w, r.atr14, long)
            assert r[pre + "hit15"] == hit and r[pre + "R"] == pytest.approx(R, abs=1e-9), (r.symbol, r.date, pre)
            n += 1
    assert n > 800


FLAT = (100, 100.5, 99.5, 100)
CASES = [  # entry 100, ATR 2 -> R = 3; stop 97, +1.5R = 104.5, +3R = 109
    ("both in one day: stop first", [FLAT, (100, 110, 96, 105)], 0, -1.0),
    ("gap through the stop fills at the open", [FLAT, (94, 95, 93, 94)], 0, -2.0),
    ("entry day can stop out", [(100, 101, 96.9, 98)], 0, -1.0),
    ("+1.5R then stopped", [FLAT, (103, 105, 102, 104), (100, 101, 96, 97)], 1, 0.75 - 0.5),
    ("+1.5R then gap under the stop", [FLAT, (103, 105, 102, 104), (91, 92, 90, 91)], 1, 0.75 - 1.5),
    ("+1.5R and +3R on one day", [FLAT, (103, 109, 102, 108)], 1, 2.25),
    ("+1.5R, rest out at the day-20 close", [FLAT, (103, 105, 102, 104)] + [(103, 104, 102, 103)] * 18, 1, 0.75 + 0.5),
    ("nothing hit: day-20 close", [FLAT] * 19 + [(100, 102, 99, 101.5)], 0, 0.5),
    ("target on day 21 does not count", [FLAT] * 20 + [(105, 120, 104, 119)], 0, 0.0),
]


@pytest.mark.parametrize("name,path,hit,R", CASES, ids=[c[0] for c in CASES])
def test_trade_rules(name, path, hit, R):
    rows = [(99, 200, 50, 99)] + path + [FLAT] * (25 - len(path))  # row 0 is the signal day: its range must be ignored
    for side in (1, -1):
        a = np.array(rows, float)
        if side == -1:  # mirror prices around 100
            a = 200 - a[:, [0, 2, 1, 3]]
        h, r, _ = sf.simulate(*a.T, np.full(len(a), 2.0), side)
        assert h[0] == hit and r[0] == pytest.approx(R)


# ---------------------------------------------------------------- (e) excess
def test_excess_sums_to_zero(store):
    p = store["full"]
    e = p[p.long_eligible]
    for h in [f"ret_{k}" for k in sf.H] + ["R"]:
        for s in ("l_", "s_"):
            assert e.groupby("date")[f"{s}x{h}"].sum().abs().max() < 1e-6
    ok = e.l_xret_5.notna()
    assert np.allclose(e.l_xret_5[ok], -e.s_xret_5[ok])


# ---------------------------------------------------------------- statistics
def null_panel(r, sample, stocks=60, sectors=10):
    """Null data shaped like the study: market + sector + own noise, persistent sector-level state unrelated to returns."""
    n = 1750 if sample == "long" else 162
    dates = pd.bdate_range(end="2026-12-24", periods=n)
    sec = np.arange(stocks) % sectors
    ret = r.normal(0, 100, (n + 20, 1)) + r.normal(0, 80, (n + 20, sectors))[:, sec] + r.normal(0, 150, (n + 20, stocks))
    z = np.cumsum(r.normal(0, 1, (n + 21, sectors)), axis=0)
    state = ((z[21:] - z[:-21]) > 0)[:n, sec]
    cs = np.vstack([np.zeros(stocks), np.cumsum(ret, axis=0)])
    df = pd.DataFrame(dict(date=np.repeat(dates, stocks), symbol=np.tile([f"S{i:02d}" for i in range(stocks)], n),
                           day_idx=np.repeat(np.arange(n), stocks), up=state.ravel()))
    for h in (1, 5, 20):
        x = cs[h:h + n] - cs[:n]
        df[f"ret_{h}"] = (x - x.mean(axis=1, keepdims=True)).ravel()
    if sample == "long":
        df["split"] = np.where(df.date < "2024-01-01", "discovery", "holdout")
    else:
        df["split"] = np.where(df.day_idx < (n + 1) // 2, "half1", "half2")
    df["block"] = st.block_id(df.date, "M" if sample == "long" else "W")
    return df


def fpr(sims, designs, views=("state", "fresh"), seed=1, pooled=False):
    out = {}
    r = np.random.default_rng(seed)
    for sample, blocks in designs.items():
        for _ in range(sims):
            df = null_panel(r, sample)
            for b in blocks:
                for v in views:
                    for h in (1, 5, 20):
                        t = st.cell_table(df, "up", f"ret_{h}", view=v, block=b, draws=500, pooled=pooled)
                        for s, p in zip(t.split, t.p):
                            out.setdefault((sample, b, v, h, s), []).append(p < 0.05 if p == p else np.nan)
                        if v == "state":
                            c = st.contrast(df, df.up, ~df.up, f"ret_{h}", view=v, block=b, draws=500, pooled=pooled)
                            for s, p in zip(c.split, c.p):
                                out.setdefault((sample, b, "contrast", h, s), []).append(p < 0.05)
    return pd.Series({k: np.nanmean(v) for k, v in out.items()}).rename_axis(["sample", "block", "view", "hold", "split"]).unstack("hold")


def test_false_positive_rate():
    t = fpr(60, {"long": ["M"]}, ("state",))
    print(t.to_string())
    assert t.to_numpy().max() < 0.20 and t.to_numpy().mean() < 0.12  # nominal 0.05; naive t-test gives far more, see below
    df = null_panel(np.random.default_rng(2), "long")
    r, naive = np.random.default_rng(4), []
    for _ in range(40):
        df = null_panel(r, "long")
        x = df.ret_20[df.up]
        naive.append(abs(x.mean() / (x.std() / len(x) ** 0.5)) > 1.96)
    assert np.mean(naive) > 0.3


def test_bootstrap_matches_plain_loop_and_finds_an_effect():
    df = null_panel(np.random.default_rng(8), "long")
    t = st.cell_table(df, "up", "ret_5")
    row = t[(t.up == True) & (t.split == "holdout")].iloc[0]  # noqa: E712
    x = df[df.up & (df.split == "holdout")]
    assert row.n == len(x) and row["mean"] == pytest.approx(x.ret_5.mean()) and row.days == x.date.nunique() and row.blocks == x.block.nunique()
    r = np.random.default_rng(0)
    g = {b: v.to_numpy() for b, v in x.groupby("block").ret_5}
    ids = np.unique(df.block[df.split == "holdout"])
    e = np.zeros(0)
    sim = [np.concatenate([g.get(b, e) for b in r.choice(ids, len(ids))]).mean() for _ in range(2000)]
    lo, hi = np.percentile(sim, [2.5, 97.5])
    w = hi - lo
    assert abs(row.ci_lo - lo) < 0.12 * w and abs(row.ci_hi - hi) < 0.12 * w
    df["l_xret_5"] = df.ret_5 + 60 * df.up
    t = st.cell_table(df, "up", "l_xret_5")
    assert (t.q[t.up == True] < 0.01).all() and np.allclose(t.net, t["mean"] - 10)  # noqa: E712
    a = st.cell_table(df, "up", "l_xret_5", pooled=True)
    a = a[(a.split == "all") & (a.up == True)].iloc[0]  # noqa: E712
    assert a.n == df.up.sum() and a["mean"] == pytest.approx(df.l_xret_5[df.up].mean()) and a.blocks == df.block.nunique()
    c = st.contrast(df, df.up, ~df.up, "l_xret_5")
    assert (c.p < 0.01).all()
    pd.testing.assert_frame_equal(t, st.cell_table(df, "up", "l_xret_5"))  # fixed seed


def test_bh_and_blocks():
    q = st.bh([0.01, 0.04, 0.03, np.nan, 0.5])
    assert np.allclose(q[[0, 1, 2, 4]], [0.04, 0.16 / 3, 0.16 / 3, 0.5]) and np.isnan(q[3])
    d = pd.to_datetime(["2026-08-28", "2026-08-31", "2026-09-04", "2026-09-07"])  # Fri, Mon, Fri, Mon
    b = st.block_id(d, "W")
    assert b[1] == b[2] == b[0] + 1 == b[3] - 1


if __name__ == "__main__":
    if "--fpr" in sys.argv:
        k = sys.argv.index("--fpr")
        n = int(sys.argv[k + 1]) if len(sys.argv) > k + 1 else 200
        print(fpr(n, {"long": ["M", "2M"], "tf": ["W", "2W", "4W"]}, pooled=True).to_string())
    else:
        sys.exit(pytest.main(["-q", __file__]))
