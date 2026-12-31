"""Synthetic bar store for the tests: random-walk 1m bars, sparse pre/post-market, hour and day history before 5m."""
import os

import numpy as np
import pandas as pd

import pb_engine as pe
from prime_bands import close_minute

HOLIDAYS = {"2026-11-26", "2026-12-25", "2026-09-07", "2026-07-03", "2026-06-19", "2026-05-25"}


def make(symbols, days_total=230, days_5m=150, days_1m=30, end="2026-12-24", seed=1):
    dates = [d for d in pd.bdate_range(end=end, periods=days_total + 12) if str(d.date()) not in HOLIDAYS][-days_total:]
    grid = []
    for k, d in enumerate(dates):
        stop = 1020 if close_minute(d.date()) == 780 else 1200
        m = np.arange(240, stop)
        grid.append(pd.DataFrame({"k": k, "m": m, "ts": d + pd.to_timedelta(m, unit="m")}))
    g = pd.concat(grid, ignore_index=True)
    g["ts_utc"] = g.ts.dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    closes = np.array([close_minute(d.date()) for d in dates])[g.k]
    reg = ((g.m >= 570) & (g.m < closes)).to_numpy()
    out = {}
    rng = np.random.default_rng(seed)
    for s in symbols:
        n = len(g)
        vol = np.where(reg, 0.0006, 0.0003)
        drift = np.repeat(rng.normal(0, 2e-5, n // 400 + 1), 400)[:n]
        c = 100 * np.exp(np.cumsum(rng.normal(0, 1, n) * vol + drift))
        o = np.r_[100, c[:-1]] * np.exp(rng.normal(0, 1e-4, n))
        hi = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 2e-4, n)))
        lo = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 2e-4, n)))
        d = pd.DataFrame({"ts_utc": g.ts_utc, "open": o, "high": hi, "low": lo, "close": c,
                          "volume": rng.integers(1, 1000, n) * np.where(reg, 20, 1), "session": np.where(reg, "reg", "ext")})
        d["k"], d["m"], d["reg"] = g.k, g.m, reg
        d = d[reg | (rng.random(n) > (0.02 if s == "QQQ" else 0.45))]

        def agg(x, size):
            r = x.groupby(["k", (x.m - 240) // size]).agg(ts_utc=("ts_utc", "first"), open=("open", "first"), high=("high", "max"),
                                                          low=("low", "min"), close=("close", "last"), volume=("volume", "sum"),
                                                          session=("session", "first"), m=("m", "first")).reset_index(drop=True)
            r["ts_utc"] -= pd.to_timedelta((r.m - 240) % size, unit="m")
            return r.drop(columns="m")
        x = d[d.reg]
        day = x.groupby("k").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
        day.insert(0, "ts_utc", pd.DatetimeIndex([dates[k] for k in day.index]).tz_localize("UTC"))
        day["session"] = "reg"
        k5, k1 = days_total - days_5m, days_total - days_1m
        out[s] = {"minute": d[(d.k > k1) | ((d.k == k1) & (d.m >= 700))].drop(columns=["k", "m", "reg"]).reset_index(drop=True),
                  "5minute": agg(d[(d.k > k5) | ((d.k == k5) & (d.m >= 610))], 5), "hour": agg(d, 60), "day": day.reset_index(drop=True)}
    return out


def write(store, path):
    os.makedirs(path, exist_ok=True)
    for s, r in store.items():
        for iv, d in r.items():
            d.to_parquet(os.path.join(path, f"{s}_{iv}.parquet"), index=False)
