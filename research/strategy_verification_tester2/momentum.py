"""S3: last month's winners with high turnover, held one month. usage: momentum.py <month.parquet> <universe.csv> <outdir>"""
import sys, numpy as np, pandas as pd
bars, uni, out = pd.read_parquet(sys.argv[1]), pd.read_csv(sys.argv[2]).set_index("symbol"), sys.argv[3]
P = {c: bars.pivot(index="date", columns="symbol", values=c).asfreq("MS") for c in ["open", "close", "volume"]}
O, C, V = P["open"], P["close"], P["volume"]
Oa = bars[bars.symbol == "SPY"].set_index("date").open.asfreq("MS")
spy = Oa.shift(-2) / Oa.shift(-1) - 1
for X in (O, C, V):
    if "SPY" in X: X.drop(columns="SPY", inplace=True)
sh = uni.shares.where(uni.shares > 0, uni.mcap / uni["last"]).reindex(C.columns)
R = C / C.shift(1) - 1                      # formation month t
F = O.shift(-2) / O.shift(-1) - 1           # buy first open of t+1, sell first open of t+2
TO = V / sh                                 # turnover, today's split-adjusted share count
REL = V / V.shift(1).rolling(12, min_periods=12).mean()
MC = C * sh
BADM = (O / C.shift(1) > 2.5) | (O / C.shift(1) < .35) | (C / O > 4) | (C / O < .2)   # unadjusted splits, on any month used
span = BADM.rolling(13, min_periods=1).max().astype(bool) | BADM.shift(-1, fill_value=False) | BADM.shift(-2, fill_value=False)
elig = ~span & (C >= 5) & (C * V >= 105e6) & C.shift(12).notna() & R.notna() & TO.notna() & F.notna()
def tstat(s, L=3):
    s = s.dropna(); n = len(s)
    if n < 12: return np.nan
    e = (s - s.mean()).values; v = e @ e / n
    for l in range(1, L + 1): v += 2 * (1 - l / (L + 1)) * (e[l:] @ e[:-l]) / n
    return s.mean() / np.sqrt(v / n)
def run(size, q, turn, sorting="cond", weight="ew", topn=None):
    rec, prev, prevL = [], set(), set()
    for d in C.index:
        e = elig.loc[d]; names = e.index[e]
        if size: names = MC.loc[d, names].nlargest(size).index
        if len(names) < 200: continue
        r, to, f = R.loc[d, names], turn.loc[d, names], F.loc[d, names]
        ok = to.notna(); r, to, f = r[ok], to[ok], f[ok]
        rq = np.ceil(r.rank(pct=True, method="first") * q)
        cell = lambda k: (to.groupby(rq).rank(pct=True, method="first") > 1 - 1 / q) & (rq == k)
        W, L = r.index[cell(q)], r.index[cell(1)]
        if topn: W = r[W].nlargest(topn).index
        w = MC.loc[d] if weight == "vw" else pd.Series(1.0, C.columns)
        m = lambda n: np.average(f[n], weights=w[n])
        sW, sL = set(W), set(L)
        rec.append((d, len(names), len(W), m(W), m(L), f.mean(), np.average(f, weights=MC.loc[d, f.index]),
                    f[rq == q].mean(), 1 - len(sW & prev) / len(sW), 1 - len(sL & prevL) / len(sL)))
        prev, prevL = sW, sL
    return pd.DataFrame(rec, columns="date n nW W L EW VW allwin turnW turnL".split()).set_index("date")
PER = {"2007-2018": ("2007", "2018-10"), "2019-2026": ("2018-11", "2026-12"),
       "2019-2022": ("2018-11", "2022-10"), "2023-2026": ("2022-11", "2026-12")}
CFG = {"PRIMARY 1000 5x5 ew": (1000, 5, TO), "500 5x5 ew": (500, 5, TO), "all 5x5 ew": (None, 5, TO),
       "1000 10x10 ew": (1000, 10, TO), "1000 5x5 vw": (1000, 5, TO, "cond", "vw"), "500 2x2 vw (paper)": (500, 2, TO, "cond", "vw"),
       "1000 5x5 relative turnover": (1000, 5, REL), "1000 top-10 names": (1000, 5, TO, "cond", "ew", 10)}
rows, keep = [], {}
for name, a in CFG.items():
    x = run(*a); keep[name] = x
    for p, (a0, a1) in PER.items():
        y = x[a0:a1]
        bench = y.VW if "vw" in name else y.EW
        for c in (0, 2, 5, 10):
            net = y.W - y.turnW * c / 1e4
            ex = net - bench
            ls = y.W - y.L - (y.turnW + y.turnL) * c / 1e4
            rows.append(dict(config=name, period=p, cost_bps=c, months=len(y), names=y.nW.mean(), turnover=y.turnW.mean(),
                long_ret=net.mean() * 100, bench=bench.mean() * 100, excess=ex.mean() * 100, t_excess=tstat(ex), pct_beat=(ex > 0).mean() * 100,
                winmo=(net > 0).mean() * 100, vol_ann=net.std() * 12 ** .5 * 100, worst_mo=net.min() * 100,
                maxdd=((1 + net).cumprod() / (1 + net).cumprod().cummax() - 1).min() * 100, cagr=((1 + net).prod() ** (12 / len(y)) - 1) * 100,
                bench_cagr=((1 + bench).prod() ** (12 / len(y)) - 1) * 100, spy_cagr=((1 + spy.reindex(y.index)).prod() ** (12 / len(y)) - 1) * 100,
                long_short=ls.mean() * 100, t_ls=tstat(ls),
                vs_all_winners=(y.W - y.allwin).mean() * 100, beta=np.polyfit(bench, y.W, 1)[0]))
T = pd.DataFrame(rows).round(2); T.to_csv(f"{out}/momentum_results.csv", index=False)
keep["PRIMARY 1000 5x5 ew"].to_csv(f"{out}/momentum_primary_monthly.csv")
pd.set_option("display.width", 250, "display.max_columns", 30)
print(T[T.cost_bps == 10].drop(columns=["cost_bps"]).to_string())
print("bad moves >300%:", int((F.where(elig) > 3).sum().sum()), "| eligible per year:", elig.sum(1).groupby(elig.index.year).mean().round().to_dict())
# Control added after seeing the results: does last month's return add anything once turnover is held fixed?
ctl = []
for d in C.index:
    names = elig.columns[elig.loc[d]]
    if len(names) < 200: continue
    names = MC.loc[d, names].nlargest(1000).index
    r, to, f = R.loc[d, names], TO.loc[d, names], F.loc[d, names]
    rq = np.ceil(r.rank(pct=True, method="first") * 5); hi = to.groupby(rq).rank(pct=True, method="first") > .8
    ctl.append([d, f.mean()] + [f[hi & (rq == k)].mean() for k in range(1, 6)] + [f[~hi & (rq == k)].mean() for k in range(1, 6)])
K = pd.DataFrame(ctl, columns=["date", "EW"] + [f"hi{k}" for k in range(1, 6)] + [f"lo{k}" for k in range(1, 6)]).set_index("date")
print("\nmonthly excess over universe, % (t), high-turnover vs other stocks by last-month return quintile (1=losers, 5=winners)")
for p, (a0, a1) in PER.items():
    y = K[a0:a1]; e = y.drop(columns="EW").sub(y.EW, axis=0)
    print(p, {c: f"{e[c].mean()*100:+.2f} ({tstat(e[c]):.1f})" for c in e})
    z = y.hi5 - y[["hi2", "hi3", "hi4"]].mean(axis=1); b = np.polyfit(y.EW, y.hi5, 1)
    res = y.hi5 - b[0] * y.EW
    print("   winners minus middle, both high turnover: %+.2f (t %.1f) | beta %.2f, alpha to universe %+.2f/mo (t %.1f)" % (z.mean()*100, tstat(z), b[0], b[1]*100, tstat(res)))
bad = F[elig].stack().dropna(); print("moves over 300% kept:", bad[bad > 3].to_dict())
