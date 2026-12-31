"""S4: six exit rules on one fixed set of long entries. usage: exits.py <day.parquet> <outdir>"""
import sys, numpy as np, pandas as pd
bars, out = pd.read_parquet(sys.argv[1]), sys.argv[2]
H = 20
def sim(o, h, l, c, a, stop=None, thirds=False):
    """o,h,l,c: the holding window (first bar = entry day), a = ATR at signal. Returns (return per $ of position, last day held)."""
    e = o[0]
    if stop is None: return c[-1] / e - 1, len(o)
    R = stop * a; st = e - R; left = 1.0; pnl = 0.0; hi = e; stage = 0
    for i in range(len(o)):
        if l[i] <= st:                                   # stop first; gap fills at the open
            px = o[i] if o[i] < st else st
            return (pnl + left * (px - e)) / e, i + 1
        if thirds:
            for k, m in ((0, 1.5), (1, 3.0)):
                if stage == k and h[i] >= e + m * R:
                    pnl += (max(o[i], e + m * R) - e) / 3; left -= 1 / 3; stage += 1
            hi = max(hi, c[i])                           # new stop applies from the next bar
            if stage >= 1: st = max(st, e)
            if stage == 2: st = max(st, hi - R)
    return (pnl + left * (c[-1] - e)) / e, len(o)
EX = {"E1 time only": {}, "E2 3ATR stop": dict(stop=3.), "E3 1ATR stop": dict(stop=1.), "E4 1.5ATR stop": dict(stop=1.5),
      "E5 team thirds 1.5ATR": dict(stop=1.5, thirds=True), "E6 thirds 3ATR": dict(stop=3., thirds=True)}
cl = bars[bars.symbol != "SPY"].pivot(index="date", columns="symbol", values="close")
gap = bars.open / bars.groupby("symbol").close.shift(1)
bars["bad"] = (gap > 2.5) | (gap < .35)                  # splits Robinhood failed to adjust (HTHT 2018, TNK 2019, ACLS 2016 ...)
print("unadjusted-split style gaps:", int(bars.bad.sum()))
ret1 = (cl / cl.shift(1) - 1); ret1 = ret1.mask((ret1 > 1.5) | (ret1 < -.65))
mkt = ret1.mean(axis=1).cumsum()       # equal-weight daily return of the same stocks, summed
rng = np.random.default_rng(1); T = []
for s, g in bars.groupby("symbol"):
    if s == "SPY" or len(g) < 300: continue
    o, h, l, c, v = (g[k].values for k in ["open", "high", "low", "close", "volume"]); S = pd.Series(c); dt = g.date.values
    pc = np.r_[np.nan, c[:-1]]; tr = np.fmax(h - l, np.fmax(abs(h - pc), abs(l - pc)))
    atr = pd.Series(tr).rolling(14).mean().values
    m10, m50, m200 = (S.rolling(n).mean().values for n in (10, 50, 200))
    below = pd.Series(c < m10).rolling(3).max().values == 1
    liq = pd.Series(c * v).rolling(20).mean().values >= 5e6
    base = liq & (c >= 5) & np.isfinite(m200); base[-H - 1:] = False
    bad = np.flatnonzero(g.bad.values)
    for b0 in bad: base[max(0, b0 - H - 1):b0 + 200] = False   # indicators and holding windows must not span one
    sig = base & (c > m50) & (m50 > m200) & below & (c > np.r_[np.nan, h[:-1]])
    for kind, idx in (("A pullback", np.flatnonzero(sig)), ("B random", None)):
        if idx is None:
            pool = rng.permutation(np.flatnonzero(base)); take = []   # random order, keep if 20+ days from every kept entry
            for i in pool:
                if len(take) >= nA: break
                if all(abs(i - j) > H for j in take): take.append(i)
            idx = np.sort(take).astype(int)
        last, n = -99, 0
        for i in idx:
            if i <= last + H: continue
            w = slice(i + 1, i + 1 + H); last = i; n += 1
            row = [s, kind, dt[i + 1], atr[i] / o[i + 1]]
            m = mkt.reindex(g.date).values
            for p in EX.values():
                x = sim(o[w], h[w], l[w], c[w], atr[i], **p); row += [*x, x[0] - (m[i + x[1]] - m[i])]
            T.append(row)
        if kind[0] == "A": nA = n
cols = ["symbol", "kind", "date", "atrp"] + [f"{k}|{z}" for k in EX for z in ("ret", "days", "ex")]
T = pd.DataFrame(T, columns=cols); T["mo"] = pd.to_datetime(T.date).dt.to_period("M"); T.to_parquet(f"{out}/exit_trades.parquet")
def ct(x, mo):                                           # t-stat clustered by entry month
    d = x - x.mean(); g = d.groupby(mo).sum(); return x.mean() / (np.sqrt((g ** 2).sum()) / len(x))
C = 10 / 1e4; PER = {"2013-2018": ("2013", "2018"), "2019-2026": ("2019", "2026")}; r1, r2 = [], []
for kind in T.kind.unique():
    for p, (a0, a1) in PER.items():
        y = T[(T.kind == kind) & (T.mo >= a0 + "-01") & (T.mo <= a1 + "-12")]
        for k in EX:
            x = y[f"{k}|ret"] - C; stop = EX[k].get("stop"); R = x / (stop * y.atrp) if stop else None
            r1.append(dict(entries=kind, period=p, exit=k, n=len(y), net_bps=x.mean() * 1e4, t=ct(x, y.mo), win=(x > 0).mean() * 100, sd=x.std() * 100,
                 worst=x.min() * 100, p5=x.quantile(.05) * 100, days=y[f"{k}|days"].mean(), bps_per_day=x.mean() * 1e4 / y[f"{k}|days"].mean(),
                 excess_bps=y[f"{k}|ex"].mean() * 1e4, ret_over_sd=x.mean() / x.std(), avgR=R.mean() if stop else np.nan))
        for a, b in (("E1 time only", "E5 team thirds 1.5ATR"), ("E1 time only", "E3 1ATR stop"), ("E2 3ATR stop", "E5 team thirds 1.5ATR"),
                     ("E2 3ATR stop", "E3 1ATR stop"), ("E1 time only", "E2 3ATR stop"), ("E4 1.5ATR stop", "E5 team thirds 1.5ATR"), ("E2 3ATR stop", "E6 thirds 3ATR")):
            d = y[f"{a}|ret"] - y[f"{b}|ret"]
            dx = y[f"{a}|ex"] - y[f"{b}|ex"]             # same, after removing the average stock's return over the days held
            sa, sb = EX[a].get("stop"), EX[b].get("stop")
            dR = (y[f"{a}|ret"] - C) / (sa * y.atrp) - (y[f"{b}|ret"] - C) / (sb * y.atrp) if sa and sb else None
            r2.append(dict(entries=kind, period=p, better=a, than=b, diff_bps=d.mean() * 1e4, t=ct(d, y.mo), drift_adj_bps=dx.mean() * 1e4, t_adj=ct(dx, y.mo),
                 same_risk_diff_R=dR.mean() if sa and sb else np.nan, t_R=ct(dR, y.mo) if sa and sb else np.nan, pct_better=(d > 0).mean() * 100, pct_worse=(d < 0).mean() * 100))
pd.set_option("display.width", 250, "display.max_columns", 30)
r1, r2 = pd.DataFrame(r1).round(3), pd.DataFrame(r2).round(2)
r1.to_csv(f"{out}/exit_results.csv", index=False); r2.to_csv(f"{out}/exit_paired.csv", index=False)
print(r1.to_string()); print(r2.to_string())
