# Third tester: rules fixed before looking at results (2026-12-29)
Research only. Own code. Data: Robinhood bars. Daily bars use split adjustment; dividends recovered as the day-to-day
change in (split close - "all" close), because the "all" series subtracts dividends in dollars and distorts old percentages.
Costs: gross, and net of 2 and 5 bps round trip (ETFs), 10 bps (single stocks). Discovery = before 2019; holdout = 2019 on
(daily ideas). Intraday ideas have only Feb-Dec 2026, split in half by date: they can reject, not confirm.
"Holds" = net of the higher cost, same sign in both periods and |t| >= 2 on the full sample. "Fails" = net <= 0 on the full
sample or in the holdout. Otherwise "can't tell".
Statistics: t on daily or monthly portfolio returns (not on stock-days), so overlapping names do not inflate it.

## A. Daily, long history (2008 on)
A1 Turn of month. SPY QQQ IWM DIA MDY. Hold from the close of the second-to-last trading day of the month to the close of the
   3rd trading day of the next month (4 daily returns). Compare mean daily return in the window with all other days.
A2 Overnight. Same ETFs. Close to next open (dividend added) against open to close, every day. Round-trip cost every day.
A3 52-week-high momentum. Stocks. Each month end, nearness = close / highest close of the past 252 days. Long the top fifth, hold one month,
   equal weight, against the equal-weighted universe; also top minus bottom fifth.
A4 Lottery stocks. Each month end rank by the largest one-day return of the past 21 days. Top fifth (lottery) against
   the universe and against the bottom fifth. Claim: top fifth underperforms.
A5 Industry trend following. Industry and sector ETFs. Month end: hold ETFs whose close is above their 200-day average, equal
   weight, cash for the rest; compared with equal-weight holding of all. Second version: top 3 by 6-month return, monthly.
A6 Gaps. Stocks, daily bars. Gap = open / prior close - 1, |gap| >= 4%, prior-20-day average dollar volume >= $20M. Trade open to
   close in the gap direction (go) or against it (fade = the negative). Up and down gaps apart. Averaged per day first.

## B. Intraday (28 saved symbols, 5-min since 23 Feb 2026, 1-min since 16 Nov 2026, regular hours)
B1 First half hour predicts last half hour. Sign of (10:00 price / prior close - 1); trade 15:30 to 16:00 in that direction. ETFs apart from stocks.
B2 VWAP trend on QQQ. Long when a 1-min (5-min for the long sample) bar closes above session VWAP, short when below; enter next bar's open,
   flat at 16:00. First trade after the first bar.
B3 5-minute opening range breakout, stocks in play. Direction of the first 5-min candle (open vs close; doji skipped). Stop entry
   at that candle's high (long) or low (short), stop loss 10% of the 14-day ATR from entry, exit at 16:00. In play = opening-bar
   volume >= its own 14-day average, top 20 of the day by that ratio; price > $5, ATR > $0.50. Run on a wider list of volatile
   names pulled for this. Inside one 5-min bar the order of entry and stop is unknown: report both the pessimistic and optimistic case.
Universe bias: stock lists are names liquid today (survivors). Stock results are therefore reported as excess over the same list
equal-weighted; the lottery and 52-week tests are the most exposed because failed companies are missing.

## Amendments made before the affected results were seen
- B3: the wider list is 40 volatile liquid names (below) plus the 18 stocks already saved, 58 in all, so "top 20 of the day" becomes
  relative volume >= 1 and top 10 of the day; relative volume >= 2 is shown as a stricter subset.
- Dividends: the broker's "all" series only carries dividends from mid-2014, so total returns before then are price only.
- A3/A4/A6 were run on 237 stocks, all chosen from names known today.

## C1 (AS-3, second batch), written before results
MAX = largest close-to-close return of the past 21 sessions. Flag at the close when MAX is in that day's top tenth of eligible stocks AND the
jump was within the last 5 sessions. Buy next open. Windows: days 1-5 (next open to 5th close), 6-10, 11-20 (close to close). Score = flagged mean minus
universe mean per signal day, Newey-West t (lag 20). Beta version subtracts trailing 252-day beta to the universe times the universe return.
Holds as a filter if days 1-5 lag in both periods with |t| >= 2. Same liquidity rule and 237 survivor-only stocks as A4. Second cut: any one-day jump >= 10% in the last 5 sessions.
