# Prime Bands backtest engine

Turns the bar store into event tables. Spec: `PLAN.md` in the project files. Research only; no broker calls, no verdicts.

```
cd research/prime_bands_backtest
python3 run_engine.py --bars /home/user/pb_data/bars --out /home/user/pb_data/events --jobs 4
python3 test_engine.py --bars /home/user/pb_data/bars      # omit --bars for synthetic only
python3 test_stats.py
```
Needs numpy, pandas, pyarrow, scipy. Analysts: use `pb_stats.py` for every number (usage in its docstring). Files: `pb_engine.py` (maths, features, events, outcomes), `run_engine.py` (CLI),
`test_engine.py`, `synth.py` (synthetic bar store for the tests).

Outputs: `events_cross.parquet` (SMA 9 midline crosses), `events_outside.parquet` (outside-band episodes),
`events_cross_sma14.parquet` (same layout, SMA 14 crosses: robustness only, never pool with SMA 9),
`events_reentry.parquet` (back inside the band after an outside episode), `cross_counts_by_day.parquet`
(symbol, tf, date, bars, n_pre, n_regular, n_all_0400_2000: includes days with ZERO crosses, so use it for "how many crosses"),
`events_setup.parquet` (every 9 SMA re-entry on 1m and 5m, for the re-entry strategy), `baseline_agree_by_date.parquet` (symbol, tf, session,
date, agree_dir, horizon, sum_bps, n: returns signed by agree_dir over ALL bars where the two larger timeframes agree),
`baseline_by_date.parquet` (symbol, tf, session, date, horizon, sum_bps, n: unsigned drift, to rebuild baselines inside a
discovery or holdout split), `run_log.json`.

## Conventions
- T = end of the signal bar, ET. Every feature uses only bars ended at or before T, and daily bars dated before T's date.
- Columns that look forward start with: `ret_ retatr_ baseline_ elapsed_ truncated_ mfe mae ride_ entry_ episode_ bars_to_ minutes_to_ reached_ reexit_ desc_ exit_ gap_exit_ R_ r_reached_`
  (`pb_engine.is_outcome`). Everything else is known at T. The `baseline_` values are full-sample means.
- Returns are signed: positive = the event direction was right (E2: positive = continuation, negative = reversion).
  `ret_*` in bps, gross of costs. `retatr_*` = the same return divided by `atr20_pct` (1.0 = one daily ATR).
- Net of costs = `ret_* - 2` or `- 5`. Excess = `ret_X - direction * baseline_X` (baselines are unsigned).
- NaN / None = not available (warm-up, not applicable to this timeframe, or window past the data end).

## Columns in both tables
| Column | Meaning |
|---|---|
| symbol, group, tf | ticker; tech / control; event timeframe 1m, 5m (E2 also 60m, 240m) |
| direction | +1 up-cross or break above upper, -1 down-cross or break below lower |
| event_t | T as integer ET minutes (day ordinal x 1440 + minute of day) |
| event_ts_utc, date, et_time | T in UTC; ET date; ET HH:MM |
| session | by T: pre [04:00,09:30), open [09:30,10:00), morning [10:00,11:30), midday [11:30,14:00), afternoon [14:00,15:55]; `post` (after 15:55, or 12:55 on early closes) exists only for 60m/240m E2 events |
| early_close | 13:00 ET close that day |
| overnight_gap_cross | previous bar of the series was on an earlier date |
| prev_bar_gap_min | minutes between the previous bar's end and this bar's start |
| wick3_last64 | bars among the last 64 of the event timeframe with a wick of 3% or more (likely bad prints distorting the band) |
| tf{1m,5m,60m,240m}_* | state per timeframe, see below. Filled: the event timeframe, those above it, and 5m for 60m/240m events |
| tf30m_* | 30m state (from 5m bars only, so NaN until 265 30m bars after 2026-02-23). On 1m and 5m events only; NOT counted in align_*, any_htf_outside or htf_outside_dir |
| align_closed, align_live | number of higher timeframes whose SMA 9 is on the event's side; NaN if any is in warm-up (E2: closed only) |
| align_max | number of higher timeframes: 3 (1m), 2 (5m), 1 (60m), 0 (240m) |
| px | close of the event bar |
| vwap, px_vs_vwap_bps | symbol's VWAP from 04:00 ET, typical price x volume (1m events: 1m bars, else 5m), and distance |
| prior_close, px_vs_prior_close_bps | official close of the last daily bar before the event date, and distance |
| atr20_pct | simple 20-day mean true range / close, in %, as of the prior day |
| daily_asof_day, theory_asof_day | day ordinals of the daily bars used |
| th_qqq_above_sma20, th_qqq_sma20_rising, th_xlk_spy_above_sma20, th_smh_above_sma20 | theory components, 0/1 |
| tech_theory_score, tech_theory | sum 0-4; bullish 3-4, neutral 2, bearish 0-1 |
| market_theory | 1 if SPY close > SMA 20 and SMA 20 above its value 5 days earlier, else 0 |
| tape | QQQ at T: up (above prior close and session VWAP), down (below both), mixed |
| qqq_vs_vwap_bps, qqq_vs_prior_close_bps | the two tape inputs |
| sma200_1h_closed | SMA 200 of close on the 60m series, last closed 60m bar |
| px_vs_sma200_1h, sma200_1h_dist_pct, sma200_1h_dist_atr | event bar close above / below it; distance in % and in daily ATRs (positive = above) |
| sma200_1h_slope, sma200_1h_slope5_bps | up / down vs 5 60m bars earlier; size in bps |
| sma9_60m_vs_sma200_1h | closed 60m SMA 9 above / below the SMA 200 |
| right_side_sma200 | 1 / 0 (float). Crosses: up and above, or down and below. Outside AND re-entry: price is on the episode `side` (upper and above, lower and below) |
| htf_outside_dir_{5m,60m,240m} | closed price of that higher timeframe outside its band `with` or `against` `direction`, or `inside`; None if not a higher timeframe or in warm-up |
| any_htf_outside | 1 if any is outside, 0 if all are inside, NaN if none known outside but some in warm-up |
| clean_60m, clean_240m | last 265 bars of that timeframe all built from 5m data, no broker hour bars |
| trunc5m_recent | one of the last 50 closed 5m bars had regular-hours volume below 10% of its TRAILING 7-bar median (min 4) |

State columns `tfX_<name>`; `_closed` = last bar ended by T, `_live` = same bands, price = event bar close, SMA = last 8 closed closes + that price:

| Column | Meaning |
|---|---|
| bar_end | end of the closed bar used, in event_t units (must be <= event_t) |
| side_closed/live, side14_closed/live | SMA 9 (SMA 14) vs midline: +1 above, -1 below, 0 equal |
| sma9_dist_*, px_dist_* | (x - mid) / (upper - mid): 0 = midline, 1 = upper band, -1 = lower band |
| zone_px_*, zone_sma9_* | above_upper, upper_half, lower_half, below_lower |
| close_*, sma9_* | price and SMA 9 used |
| upper, mid, lower | bands |
| colour | midline colour from the tool: green / orange |
| mid_slope5_bps, mid_slope5_hb | midline change over 5 bars, in bps and in half-bands |
| bandwidth_pct | (upper - lower) / close x 100 |

Outcomes in both:

| Column | Meaning |
|---|---|
| entry_ts_utc, entry_price, entry_delay_min | open of the first event-timeframe bar starting at or after T; minutes after T |
| entry_gap_bps | entry price vs event bar close, unsigned (large values: gap or bad print) |
| ret_X, retatr_X, baseline_X, elapsed_X | signed return, in ATR units, unsigned mean of all bars of that symbol / tf / session, actual minutes from entry to exit |
| truncated_{h}m | entry + h ran past 15:55 (12:55 early close); the return is then to 15:55 |
| *_to1555, *_to0930 | to the 15:55 flat time; to the 09:30 open (pre-market entries only). Not for 60m/240m |
| mfe_60m, mae_60m, mfeatr_60m, maeatr_60m | best and worst move within 60 minutes from bar highs / lows, signed by direction (mae is usually <= 0). 1m and 5m only |
| mfe_b4, mae_b4, mfeatr_b4, maeatr_b4 | the same over 4 bars, for 60m / 240m outside and re-entry events |

## events_cross only
| Column | Meaning |
|---|---|
| horizons | 5, 15, 30, 60, 120, 240 minutes |
| bars_since_prev_cross | bars since the previous cross in either direction, any session; NaN for the first |
| crosses_last_60m | other crosses in the 60 clock minutes before T |
| min_since_prev_cross | clock minutes since the previous cross, nights included |
| cross_n_today | ordinal of this cross in its day from 04:00 (1 = first) |
| desc_crosses_today_total | NOT KNOWN AT T, descriptive only: eligible crosses that day |
| was_outside_last_20 / _60 | 1 if price or SMA 9 was outside the signal-timeframe band in the last 20 / 60 bars, this bar included |
| px_outside_side_last_N, sma9_outside_side_last_N | upper, lower, both, none |
| prev_ride_ret_bps | previous cross's ride as known at T: marked at this bar's close if same day, else its 15:55 exit. Its true exit is this event's entry price, which is one tick into the future at T |
| ret_ride, retatr_ride, ride_minutes, ride_exit | exit at the open after the next opposite cross (`opposite_cross`) or at 15:55 (`close`) |

## events_outside only
| Column | Meaning |
|---|---|
| target | `price` (close) or `sma9` outside the band. Two separate event sets: filter on it |
| direct_flip | came straight from the opposite outside zone |
| episode_bars, episode_censored | bars spent outside; True if still outside when the data ends |
| bars_to_reentry, minutes_to_reentry | to the first close (SMA 9) not outside on that side |
| bars_to_mid_price, bars_to_mid_sma9 (and minutes_to_*) | to the first later bar whose range touches the midline / whose SMA 9 reaches it. These may run past the day's close |
| horizons, 1m / 5m | 5, 15, 30, 60 / 15, 30, 60, 120 minutes, same rules as crosses |
| horizons, 60m / 240m | `b1 b2 b4 b8` / `b1 b2 b4`: close n bars after the event bar, may cross days |
| *_next_regclose | to the last regular-hours 5m close on the first day whose close is after entry (60m / 240m only) |

`side` (upper / lower) is also stored here, and direction = +1 for upper.

## events_reentry only
Event = first bar whose close (`target` = price) or SMA 9 (`target` = sma9) is no longer beyond the band. **direction = back toward the
midline** (-1 after an upper episode, +1 after a lower one), so positive returns = reversion, and `align_*` and
`htf_outside_dir_*` are relative to that reversion trade. Horizons as in events_outside.

| Column | Meaning |
|---|---|
| side | band the episode was beyond |
| right_side_sma200, right_side_sma200_trade | price on the episode side of the 1h SMA 200; price on the reversion trade's side (the opposite) |
| ep_bars, ep_minutes | episode length (known at T); minutes include nights |
| ep_max_excursion_hb | furthest close / SMA 9 beyond the band, in half-bands |
| ep_left_censored | already outside when the bands became valid: length is a minimum |
| direct_flip | jumped straight to beyond the opposite band |
| reached_mid_within_X, reached_mid_sma9_within_X | 1 / 0: price range touched the midline / SMA 9 reached it between entry and the exit of horizon X (up to 15:55 when truncated) |
| reexit_within_X, bars_to_reexit | outside the same band again (same target) in that window; bars until it happens |
| bars_to_mid_price, bars_to_mid_sma9 | as in events_outside |

## events_setup only
One row per 9 SMA re-entry (first bar with sma9 >= lower after sma9 < lower = long, mirrored short), whether or not the larger
timeframes agree. **The strategy = `is_strategy`.** `tf` = `trigger`. direction = trade direction (+1 long, -1 short).
Causal unless the prefix says otherwise; `entry_*` also needs the entry price (next open).

| Column | Meaning |
|---|---|
| agree_state | both_with (both larger timeframes' SMA 9 on the trade's side), both_against, mixed; None in warm-up. 5m + 30m for the 1m trigger, 30m + 240m for 5m. Last CLOSED larger bars |
| agree_state_live | same with the live SMA 9 (closest to what the live scan shows) |
| is_strategy | agree_state == both_with |
| ep_bars, ep_minutes, ep_overnight, ep_left_censored | outside run before the trigger bar; whether it started on an earlier date; already outside at warm-up |
| ep_max_depth_hb | furthest SMA 9 beyond the band, half-bands |
| ep_low, ep_high | lowest low / highest high of the outside bars (trigger bar not included) |
| px_inside_at_trigger, px_reentered_first, px_reentry_lead_bars | trigger bar's close is inside the band; the close got back inside before the SMA; how many bars before |
| room_bps, room_atr | trigger close to midline, positive = room to run; `entry_room_*` = from the entry price |
| atr14_bps | Wilder ATR(14) on the trigger timeframe |
| a_* / b_* | the smaller / bigger of the two larger timeframes, closed: `tf`; `sma9_dist` (half-bands, positive = trade's side); `price_agrees` (close on the trade's side of its midline); `zone_px`; `colour`, `colour_agrees` (green for a long); `weak` (the live scan's is_weak(): no close or SMA 9 beyond the band in the current leg and SMA 9 never halfway from the 2 SD to the 3 SD band); `age_bars` (bars since its SMA 9 last changed side, 0 = on that bar) |
| liq_dollar_vol_1m, liq_sessions | 1m trigger only: median dollar volume per regular-hours minute over the prior 5 sessions, minutes without a trade = 0; sessions available |
| first_today | strategy rows only: 1 = first for this symbol, trigger and direction that day |
| min_since_prev_same_dir | minutes since the previous re-entry in the same direction (any agreement, any session) |
| ret_*m, ret_to1555, mfe/mae 30m and 60m, baseline_* | as in events_cross |
| ret_late{3,6,12}_{30,60}m | entry at the open of the bar 3 / 6 / 12 bars after the trigger bar (the normal entry is 1 bar after) |
| entry_stop_price, entry_risk_bps, entry_risk_atr | stop (b): episode extreme -/+ 0.1 x ATR(14); R = entry to stop |
| entry_stop_invalid, entry_r_too_small | entry already beyond the stop (rules b-f are NaN); R under 2 bps (R_*, r2 and r_reached_* are NaN) |

Exit rules, for X in: `mid` (midline; stop = close back outside the band, out at the next open), `mid_epi` (midline; stop b),
`band` (opposite band; stop b), `r2` (+2R; stop b), `sma_mid_cross` (SMA 9 back through the midline after having crossed it, out at
the next open; stop b), `trail` (stop b, moved to entry from the bar after the midline is touched; opposite band):

| Column | Meaning |
|---|---|
| ret_X, retatr_X, R_X | signed return in bps, daily ATRs, multiples of R |
| exit_reason_X | target, stop, breakeven, sma_cross, close (15:55 or 12:55), no_room (entry already at or past the target: return 0) |
| exit_ts_utc_X, exit_minutes_X | exit time and holding time (end of the bar for intrabar fills) |
| gap_exit_X | opened beyond the stop, filled at that open |
| r_reached_1/2/3 | +1R / +2R / +3R touched before the stop and 15:55 |

Midline and band targets use the previous bar's value. Stop and target in the same bar = stop. A target gapped through fills at the open.
