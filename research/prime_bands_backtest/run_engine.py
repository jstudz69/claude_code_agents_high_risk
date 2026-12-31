"""CLI: bar store -> events_cross.parquet, events_outside.parquet (plus SMA-14 crosses, baselines, run log)."""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

import pb_engine as pe

NAMES = {"cross": "events_cross", "cross14": "events_cross_sma14", "outside": "events_outside", "reentry": "events_reentry",
         "baseline": "baseline_by_date", "counts": "cross_counts_by_day",
         "setup": "events_setup", "agree": "baseline_agree_by_date"}
_ctx = None


def _init(bars_dir):
    global _ctx
    _ctx = pe.make_context({s: pe.load_raw(bars_dir, s) for s in pe.CONTEXT})


def _job(a):
    bars_dir, sym = a
    raw = pe.load_raw(bars_dir, sym)
    r = pe.run_symbol(sym, raw, _ctx)
    fr = r.pop("frames")
    log = []
    for tf, f in fr.items():
        n = lambda k: int((r[k]["tf"] == tf).sum()) if len(r[k]) else 0
        log.append({"symbol": sym, "tf": tf, "bars": f.n, "bars_from_hour_file": int((~f.src5).sum()),
                    "first_bar": str(pe.abs_to_utc(f.start[:1])[0]) if f.n else None,
                    "first_band": str(pe.abs_to_utc(f.end[pe.WARM - 1:pe.WARM])[0]) if f.n >= pe.WARM else None,
                    "last_bar_end": str(pe.abs_to_utc(f.end[-1:])[0]) if f.n else None,
                    "cross_events": n("cross"), "cross_sma14_events": n("cross14"), "outside_events": n("outside"), "reentry_events": n("reentry"),
                    "setup_events": n("setup")})
    return sym, r, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbols", nargs="*", default=pe.TECH + pe.CONTROL)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    t0 = time.time()
    need = [f"{s}_{iv}.parquet" for s in dict.fromkeys(a.symbols + pe.CONTEXT) for iv in pe.INTERVALS]
    missing = [p for p in need if not os.path.exists(os.path.join(a.bars, p))]
    fatal = [p for p in missing if not p.endswith("_minute.parquet") and not p.endswith("_hour.parquet")]
    if fatal:
        sys.exit(f"missing required bar files: {fatal}")
    if missing:
        print("WARNING missing (continuing without):", missing)
    os.makedirs(a.out, exist_ok=True)
    parts, log = {k: [] for k in NAMES}, []
    with ProcessPoolExecutor(a.jobs, initializer=_init, initargs=(a.bars,)) as ex:
        for sym, r, lg in ex.map(_job, [(a.bars, s) for s in a.symbols]):
            for k in parts:
                if len(r[k]):
                    parts[k].append(r[k])
            log += lg
            print(sym, {x["tf"]: (x["bars"], x["cross_events"], x["outside_events"]) for x in lg}, flush=True)
    rows = {}
    for k, nm in NAMES.items():
        d = pd.concat(parts[k], ignore_index=True) if parts[k] else pd.DataFrame()
        d.to_parquet(os.path.join(a.out, nm + ".parquet"), index=False)
        rows[nm] = len(d)
    json.dump({"bars_dir": a.bars, "symbols": a.symbols, "missing_files": missing, "rows": rows,
               "seconds": round(time.time() - t0, 1), "per_symbol_tf": log}, open(os.path.join(a.out, "run_log.json"), "w"), indent=1)
    print(rows, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
