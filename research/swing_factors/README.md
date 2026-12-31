# Swing factor study: panel and statistics

Spec: `PLAN_SWING.md` (project files). Research only: no order tools, no verdicts here.

```
python3 build_panel.py --bars /home/user/pb_data/swing/bars --universe /home/user/pb_data/swing/universe.csv \
        --out /home/user/pb_data/swing/panel.parquet --jobs 4      # ~15 s, prints the sanity report
python3 build_panel.py --report /home/user/pb_data/swing/panel.parquet
python3 -m pytest -q test_panel.py                                  # ~2 min
python3 test_panel.py --fpr 200                                     # bootstrap false-positive table
```

`sf_panel.py` factors and outcomes per symbol; `build_panel.py` CLI; `sf_stats.py` samples, bootstrap, cell tables;
`build_swing_store.py` (data agent) bar files.

## Timing
Row = stock-day D. Factors use daily bars through D and 30m bars that ended by D's regular close (16:00 ET, 13:00 on half days).
Outcomes start at the open of D+1. Returns are in **basis points**, `*_pct` in percent, `*_pts` in percentage points, `R` in units of
1.5 x ATR(14). `l_` = long, `s_` = short; short returns are signed so that positive = the short made money.

## Columns
| Column | Meaning |
|---|---|
| `day_idx` | position of D in the SPY calendar (gap detection) |
| `sector`, `gate_etf`, `sector_etf` | from universe.csv (today's classification) |
| `close`, `sma10/20/50/200`, `atr14`, `atr_pct`, `dollar_vol20`, `bars_prior` | inputs at D; `bars_prior` = daily bars before D |
| `long_eligible` | 20-day average close x volume (D included) >= $5M and `bars_prior` >= 200 |
| `short_eligible` | >= $20M, close >= $10, `bars_prior` >= 200. `short_eligible_noprice` leaves out the $10 rule |
| `gate_state`, `gate_vs20_pct`, `gate_rel21_pts` | +1 long-pass, -1 short-pass, 0 neither, and the two inputs, for `gate_etf` |
| `sect_state`, `sect_vs20_pct`, `sect_rel21_pts` | same for `sector_etf` |
| `*_t1_above_rising50`, `*_t2_50_vs_200`, `*_t3_stack`, `*_trend` | trend points 0-3 (`*_t1_alt1d`: slope over 1 day instead of 5) |
| `net_flow20_pct`, `updown_vol20`, `cmf20`, `obv_slope20`, `obv_chg20` | money-flow inputs (OBV figures divided by 20-day average volume) |
| `*_f1_netflow` .. `*_f4_obv`, `*_flow_count`, `*_flow` | the four tests, how many hold, points 0-2 |
| `rs21_pts`, `rs63_pts`; `*_rs1m`, `*_rs3m`, `*_rs` | return minus SPY's; points |
| `*_trigger`, `*_dist_trig_atr`, `*_ext20_atr`, `*_setup` | setup stand-in. dist > 0 = trigger not reached yet; ext > 0 = extended in the trade's direction |
| `*_setup_alt_above`, `*_setup_alt_win` | sensitivity versions, see below |
| `rsi14`, `macd_hist`; `*_m1_rsi`, `*_m2_macd`, `*_mom` | momentum inputs, tests, points |
| `*_score_no_setup`, `*_score`, `*_pass`, `*_bin`, `hard_gate` | 0-8 sum without setup; 0-10 score (capped at 5 if `hard_gate`); score >= 7; bins <5, 5-7, 7-8.5, 8.5+ (left edge included) |
| `tf_side_30m`, `tf_side_4h`, `tf_agree` | sign of SMA 9 minus Prime Bands midline (50 / 3) per timeframe; +1 both above, -1 both below, 0 mixed, NaN unknown |
| `tf_bar_end_30m`, `tf_bar_end_4h` | when the bar used ended, minutes after midnight ET of D |
| `tf_basis_break` | 1 = the 4h window mixes two price bases (see below); `tf_agree` is NaN, the two sides are kept |
| `daily_pb_side` | the same rule on daily bars, from bar 265. NOT Jacob's method |
| `spy_above200` | SPY close above its 200-day average |
| `both_long/short`, `all3_long/short` | gate and score pass; plus timeframe agreement in the same direction (NaN if tf_agree is NaN) |
| `fresh_*` | first day in the state after 5 sessions in a row known to be out of it |
| `*_ret_H`, `*_xret_H` | open of D+1 to close of D+H, H = 1, 3, 5, 10, 20; excess over the equal-weighted mean of all long-eligible stocks for the same D |
| `*_hit15`, `*_R`, `*_trade_days` | trade-like outcome: +1.5R reached before -1R within 20 sessions; realised R; session of the last exit |
| `*_xR` | R minus the day's mean R of long-eligible stocks in the same direction (extra, not in the spec) |
| `n_universe` | long-eligible stocks that day |

## Definitional choices (rule was ambiguous)
1. **"Rising" 50DMA**: above its value 5 sessions earlier (the convention of the earlier studies here).
2. **50 vs 200DMA under 200 bars**: close vs the average of all bars so far. Such rows are never eligible.
3. **Money flow**: up/down day = close vs prior close; unchanged days count only in the total. OBV slope = least-squares slope over the last 20 values.
   CMF of a zero-range bar is 0. Short mirrors: net flow < -10, down/up volume > 1.3, CMF < -0.05, slope < 0.
4. **1M / 3M** = 21 / 63 trading days; "smaller beat" = anything above 0.
5. **Setup window**: "prior 20 sessions excluding the last 3" = D-20..D-1 minus its last 3 = highs of D-20..D-4. `*_setup_alt_win` uses D-19..D-3.
6. **Setup, 1 point for "trigger 1.5-2.5 ATR away"**: read as a trigger still ahead of price. A close more than 1 ATR past the trigger scores 0 unless
   it is 4-5 ATR extended. `*_setup_alt_above` also gives 1 point for 1-2.5 ATR past it. More than 5 ATR extended is always 0. Close on the wrong side of the 50DMA is 0.
7. **RSI** 50-80 inclusive (short 20-50). RSI and ATR use Wilder smoothing, MACD 12/26/9; all seeded with a simple mean.
8. **Squeeze bonus omitted**; `score_no_setup` is not capped by the hard gate.
9. **Sector gate**: strict inequalities, 21-day return on the ETF's and SPY's closes.
10. **Trade**: stop, +1.5R and +3R from the D+1 open; the entry day counts as session 1. Per day: open through the stop fills at the open; else stop touched =
    stopped (even if a target was touched); else targets. The stop stays at -1R after half is off. Targets fill at their own price even on a gap up (conservative).
    Needs all 20 sessions of data, so the last 20 signal days are NaN. No costs inside R.
11. **Fresh view**: `sf_stats.cell_table(view="fresh")` applies the rule to the exact cell (e.g. gate pass AND score fail), so the panel must be passed unfiltered and
    eligibility given in `where`. The first 5 panel days cannot be fresh there (the panel's own `fresh_*` columns use 2019 bars).

## Known limits
- **Survivors**: the universe is today's list. Raw long returns are inflated; excess removes the common part, not the selection.
- **Split-adjusted prices**: the $10 short rule and the $1 hard gate use prices adjusted for later splits. Stocks that split later (NVDA, CVNA, APH...) look cheaper than they were, so
  `short_eligible` drops 4,740 stock-days, some of them wrongly and with hindsight. Check shorts with `short_eligible_noprice` too. The hard gate only ever fires for CVNA (18 days, never decisive).
- **Spin-offs**: for BDX, FDX, HON, SPGI the 30m file is not adjusted like the daily file, which leaves a fake jump in the 30m chart. 286 stock-days are flagged and `tf_agree` is NaN there (212 of them would otherwise have a value).
- **Timeframe sample** starts 2026-05-06 with 87 stocks and reaches 90% of the universe on 2026-06-02: stocks with busier pre-market trading warm up first.
- Earnings dates are not available, so "never through earnings" is not modelled.

## Statistics
`load(sample="long")`: discovery 2020-2023 / holdout 2024-2026, month blocks. `load(sample="tf")`: from the first `tf_agree` day, halves by date, ISO-week blocks;
use `where=p.tf_agree.notna() & p.long_eligible`. `pooled=True` adds both splits together. Bootstrap: whole blocks, 2,000 draws, fixed seed, percentile CI, two-sided p from centred draws, BH over the table.
`net` = mean minus 10 bps (long and short alike; no borrow cost).

**The p-values are too optimistic for long holds.** Share of p < 0.05 on null data (200 runs each; correlated stocks, overlapping holds, persistent sector-level state; should be 0.05):

| Sample, blocks | View | 1-day hold | 5-day | 20-day |
|---|---|---|---|---|
| long, months | state | 0.03-0.05 | 0.06 | 0.09-0.11 |
| long, months | fresh | 0.06-0.07 | 0.05-0.06 | 0.04-0.06 |
| 2026, weeks, pooled | state | 0.07 | 0.14 | 0.30 |
| 2026, weeks, one half | state | 0.08-0.10 | 0.14-0.17 | 0.31-0.36 |
| 2026, 4-week blocks, pooled | state | 0.12 | 0.14 | 0.18 |
| 2026, weeks, pooled | fresh | 0.07 | 0.07 | 0.04 |

`contrast` behaves like the state view. Longer blocks (`block="4W"`) help the 20-day hold but leave too few blocks to be reliable. In the 2026 sample a state-view p on a 5-20 day hold is not evidence by itself.
