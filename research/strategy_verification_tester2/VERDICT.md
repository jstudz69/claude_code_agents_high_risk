# Second tester: verdicts (2026-12-29)
Rules were fixed in PLAN.md before any result. Own code (code/). Research only.

## High-turnover winners held a month: CAN'T TELL, with little sign that "winners" is what matters
Rule: 1,000 largest non-financial stocks, top fifth by last month's return, then top fifth of those by turnover (about 40 names),
buy the first open of the next month, sell a month later. Net of 10 bps per round trip, % per month against the same stocks equal-weighted.
| Period | Strategy | Benchmark | Excess | t | Worst drawdown |
|---|---|---|---|---|---|
| 2007 to Nov 2018 (142 mo) | +1.12 | +0.85 | +0.27 | 1.25 | -55% |
| Dec 2018 to Oct 2026 (95 mo) | +1.72 | +1.03 | +0.69 | 1.48 | -29% |
| first half of that (48) | +1.52 | +1.03 | +0.49 | 0.90 | |
| second half (47) | +1.93 | +1.03 | +0.90 | 1.19 | |
At 2 / 5 bps the recent excess is +0.76 (t 1.62) / +0.73 (t 1.57). SPY price-only made 13.4% a year in the recent period, the strategy 17.6%.
- Last month's LOSERS with high turnover also beat the benchmark (+0.47 before costs, t 1.0; winners +0.77, t 1.7). Winners minus losers is
  +0.14 net (t 0.25), against the paper's 1.00 net for 1963-2018. So this is mostly "busy stocks did well", which today's-survivors data exaggerates.
- After market exposure (beta 1.18) the recent excess is +0.59 before costs, t 1.3.
- 500 largest: +0.94, t 1.69. 10-stock version for a small account: +1.05, t 1.31, 38% yearly volatility, worst month -21%.
- "Unusually high for that stock" (against its own 12-month average) is worse than the benchmark: -0.34, t -0.94. The paper uses the plain level.
- Two variants do pass t = 2 in the recent period: value-weighted (+1.85, t 2.16) and the full list including smaller stocks (+1.29, t 2.84). I do not
  count them: seven variants were tried, the first leans on a few giant winners, and the second is the one most inflated by only having
  small stocks that later grew past $2B.

## Exit rules: CAN'T TELL as claimed. Thirds never helped, and cost a little on a second stock list; tight stops cost return per position but not per dollar risked
First list (the pre-planned test):
104 stocks (random draw), Jun 2012 to Dec 2026, 10,956 entries: 5,478 pullback-in-uptrend signals and 5,478 random dates. Same entries for every exit.
Net bps per trade (10 bps costs), 20 trading days maximum:
| Exit | Pullback 13-18 | Pullback 19-26 | Random 13-18 | Random 19-26 | Worst 5% of pullback trades 19-26 |
|---|---|---|---|---|---|
| Time only, no stop | +69 | +56 | +75 | +116 | -14.2% or worse |
| 3 ATR stop | +42 | +15 | +38 | +112 | -12.3% |
| 1.5 ATR stop | +27 | +9 | +7 | +63 | -7.4% |
| 1 ATR stop | +15 | -3 | +6 | +46 | -5.3% |
| Team rule: 1.5 ATR, thirds, trail | +22 | +5 | +5 | +51 | -7.3% |
| Thirds with 3 ATR stop | +41 | +12 | +38 | +112 | -12.2% |
- Time only beat the team rule in all four groups by 47 to 70 bps (t 2.1, 1.9, 3.5, 1.8). Most of that is longer time in a rising market: after
  removing the average stock's move over the days held it is +2, -12, +22, +19 (one of four has t above 2). It also doubles the bad tail.
- 3 ATR stop against the team rule: +20, +9, +34, +60 bps (t 1.2, 0.5, 2.0, 3.2). Sized to the same dollar risk the gap is -0.01 to +0.05R, t above 2 once.
- Thirds against selling all at once with the same stop: 1.5 ATR +5, +4, +2, +12 bps in favour of all-at-once (all t below 1.5); 3 ATR zero.
- The pullback entries did no better than the average stock over the same days (time-only excess -5 and -47 bps). My mechanical stand-in, not the team's judgement.

### Second list, run afterwards with the same frozen code (2026-12-29)
279 other stocks with trades (today's largest liquid names, none in the first list; HON left out for bad bars), entries Oct 2019 to Nov 2026, 8,456 of each kind.
| Net bps per trade | Time only | 3 ATR | 1.5 ATR all at once | 1 ATR | Team rule | Thirds 3 ATR |
|---|---|---|---|---|---|---|
| Pullback | +109 | +83 | +53 | +41 | +27 | +78 |
| Random | +143 | +123 | +77 | +51 | +60 | +121 |
- Thirds (with the breakeven stop and trail) against all at once, same 1.5 ATR stop: thirds cost 27 bps (t 3.2) and 17 bps (t 2.3), or 0.05R and 0.04R
  (t 2.5, 2.2). The first list pointed the same way but was not significant (2 to 12 bps). Net of the average stock's move, t is 1.9 and 1.3.
- 3 ATR beat the team rule by 57 and 62 bps (t 3.3, 3.8); at equal dollar risk +0.03R and +0.01R (t 1.5, 0.6), so still no clear difference.
- Time only beat the team rule by 83 bps in both (t 3.3, 2.6); net of the average stock's move +3 and +20.
- The strict pass mark (both periods) is still not met, and this list is made of today's winners, which favours any exit that lets trades run.

## Limits
- Only stocks that exist today with $2B+ value; delisted names are not available (10 of 10 checked missing). This inflates raw long returns.
- Turnover and size use today's share count. Prices exclude dividends. Costs are flat. Financials left out, foreign listings not separated.
- No earnings dates, so the "never hold through earnings" rule is not modelled. Not run on the trade journal: that was the research thread's version.
- Robinhood misses some splits (HTHT 2018, TNK 2019, ACLS 2016 ...). Months or trades touching a jump that looks like one are dropped, which also drops a few
  real extreme moves (GME Jan 2021, APA Mar 2020). Without the filter the momentum result is the same: +0.66, t 1.37.
- Checks: 4 months I picked of the momentum result rebuilt from raw bars with separate code match to 5 decimals; 6 hand-worked exit cases match.

## Recheck on fresh data (rules frozen)
1. Monthly, after the first trading day: momentum primary, winners minus losers, and the 500-largest version. About 95 months gave t 1.5, so a few months will not settle it.
2. Quarterly: exits on the same 104 stocks. The question that matters is the equal-dollar-risk column.
3. Once the journal has 30+ closed trades: the six exits on Jacob's real entries.
How to rerun: code/README.md.
