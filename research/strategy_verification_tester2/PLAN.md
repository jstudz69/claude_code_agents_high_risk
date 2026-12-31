# Second tester: rules fixed before looking at any result (2026-12-29)

## S3. Last month's winners with high turnover, held a month
Source claim: Medhat & Schmeling, "Short-term Momentum" (RFS 2022), US non-financials 1963-2018. High-turnover decile winner minus loser
+1.37%/month gross, 1.00% net; about 0.4-0.6%/month in large caps. The research doc quotes "about 0.6% a month net in large caps, no test after 2018".
- Data: Robinhood monthly bars, split-adjusted (price return, dividends excluded). ~1,650 non-financial stocks worth $2B+ today.
- Eligible at month-end t: price >= $5, month's dollar volume >= $105M, 12 prior months. Size = today's shares x split-adjusted price then
  (ignores buybacks/issuance). PRIMARY universe: 1,000 largest eligible. Also 500 largest, and all eligible.
- Sort: month-t return into quintiles, then turnover (month volume / shares) into quintiles inside each return quintile.
  Also reported: deciles; turnover relative to the stock's own prior 12-month average ("unusually high").
- PRIMARY trade: long top-return x top-turnover cell, equal weight. Buy at first open of t+1, sell at first open of t+2.
  Also: the paper's long-short (high-turnover winners minus high-turnover losers), and a 10-stock version (top 10 by return in the cell) for a small account.
- Benchmark: same eligible universe, equal weight, same dates (this absorbs most of the survivor bias); SPY as context.
- Costs: 2, 5, 10 bps per round trip, charged on positions actually changed. 
- Periods: 2007-2018 (overlaps the paper) and 2019 onward (new). Verdict rests on 2019 onward.
- HOLDS if primary excess over benchmark, net 10 bps, is positive with t >= 2 in 2019+, and same sign in both halves of it.
  FAILS if excess <= 0 in 2019+. Otherwise CAN'T TELL.
- Survivor bias: delisted names are not available from Robinhood (checked 10, none found). It favours today's big winners, and it favours
  momentum losers most (losers that died are missing), so it should flatter reversal and hurt the long-short, and flatter all raw long returns.

## S4. Exit rules, one fixed set of entries
Source claim: time exit and a wide stop beat tight stops and scaling out in thirds.
- Entries (long, daily bars): (A) pullback-in-uptrend, the team's style: close > 50-day average > 200-day average, a close below the 10-day average within
  the last 3 days, today closes above yesterday's high; (B) random entries on the same stocks, same number, seed fixed. Entry next open. Max one open trade per stock,
  spaced by the longest hold so that all exits see the same entries.
- ATR = 14-day at signal. Exits:
  E1 time only, 20 trading days (no stop). E2 3 ATR stop + 20-day time. E3 1 ATR stop + 20-day time. E4 1.5 ATR stop + 20-day time.
  E5 team rule: 1.5 ATR stop, a third off at +1.5R, a third at +3R, last third trailed at highest close minus 1.5 ATR (stop to breakeven after first third), 20-day time.
  E6 same thirds with a 3 ATR stop (R = 3 ATR), trail 3 ATR.
- Fills: stop checked before targets in the same bar; gap through stop fills at the open. Costs 10 bps per round trip (each partial exit is part of the one round trip).
- Compare paired, per entry, in % of position, and also at equal dollar risk where a stop exists (R multiples), because a tight stop allows a bigger position.
- Statistics: t-stats clustered by entry month. Periods: to 2018 and 2019+ .
- HOLDS if E1 and E2 both beat E5 and E3 per position, net, t >= 2 paired, in both periods. FAILS if the sign is reversed in either. Else CAN'T TELL.
