# Third tester: results (2026-12-29)
Rules were fixed first in PLAN.md. bps = hundredths of a percent. Daily data 2008 to 24 Dec 2026; "early" is before 2019, "late" is 2019 on.

| Idea | Verdict | Key numbers |
|---|---|---|
| Turn of the month, index ETFs | Fails as an edge | QQQ +36.7 bps per 4-day trade (t 2.2, 227 trades), SPY +24.4 (t 1.8), IWM +10.6 (t 0.6). Days in the window were not better than other days: difference t 0.45 SPY, 0.64 QQQ, -0.31 IWM. The profit is ordinary market drift. |
| Overnight only, index ETFs | Fails at 5 bps on all five; IWM can't tell at 2 bps | IWM overnight +4.6 bps a day against -0.4 intraday (difference t 2.2; 2019 on t 2.6). Net of 2 bps, IWM made 5.7% a year against 7.9% for holding; 2019 on 12.2% against 10.5%. SPY net of 2 bps 1.2% against 10.2%. |
| 52-week-high momentum, 237 stocks | Fails | Top fifth against the same list: -8 bps a month (t -0.4), net -13. Early -21 net, late -3 net. 215 months. |
| Lottery-type stocks underperform | Not supported; can't tell cleanly | They beat the list by 88 bps a month (t 3.1), the opposite of the claim. Beta is 1.46; after adjusting for it 23 bps (t 1.0). The list holds only survivors, so this is neither a buy signal nor proof the claim is wrong. |
| Industry ETF trend, 200-day average | Fails on return, lowers drawdown | 6.9% a year against 11.2% holding all; worst drawdown -16% against -33%; Sharpe 0.76 against 0.68; alpha t 1.7. Top 3 by 6-month return: 10.1% against 11.2%. Price only, cash earns nothing. |
| Gap-and-go / gap fade, 4%+ | Both fail | Gap up, go: -14 bps net (t -0.5 before costs), fade -6. Gap down, go (short): +4 net (t 1.7), but -34 net pooled by trade; fade -24. 21,236 gaps. |
| First half hour predicts last half hour | Fails | 9 ETFs +0.5 bps (t 0.4), net of 2 bps -1.5; SPY -0.8; 19 stocks -0.9. 213 days. |
| VWAP trend on QQQ | Fails | 5-min: +0.8 bps a day before costs (t 0.1), about 7 trades a day, -30% summed over 214 days at 2 bps. 1-min: 28 days only, -2.7% at 2 bps. |
| 5-minute opening range breakout | Fails | On 1-min bars, 59 names, 29 days: 248 trades in the 10 most active names a day averaged -0.35R to -0.14R before costs; 10 bps costs another 0.19R. On 5-min bars the answer runs from -0.43R to +0.45R depending on the assumed order inside the bar, so 5-min tests of it mean nothing. |

By the letter of my own pass rule, turn of the month on QQQ passes (net positive in both periods, t 2.2). I call it a fail because it
does no better than any other four days, and because it is one of five ETFs tried. Pass rules should compare with holding.

## Limits
- Stock lists are names I chose from those trading today. Failed companies are missing. This hurts the 52-week and lottery tests most.
- Dividends are missing before mid-2014 and are left out of the industry and stock tests.
- Intraday history is Feb-Dec 2026, and 1-minute only since 16 Nov 2026: enough to reject, not to confirm.
- The opening range test used 59 liquid names, not the thousands in the published version, so its small-cap version stays untested.
- IWM overnight was picked out after looking at five ETFs. Real fills at the open and close were not tested.
- Second derivation with separate code matched for turn of month, IWM overnight and one 52-week month. The intraday tests had no second derivation;
  the opening range result on the 19 saved stocks is in line with the research thread's own (-0.06R to -0.01R here, -0.11R there).

## Recheck on fresh data
1. IWM overnight against intraday: monthly, with real open and close auction fills.
2. Opening range breakout on 1-minute bars: save them weekly, rerun at 100 days.
3. Short gap-downs of 4%+: positive in 2023-26 (+22 net, t 2.2) but not before; rerun quarterly.
4. Lottery and 52-week: only with a list that includes delisted stocks.

## Second batch: AS-3, a recent big jump as a do-not-buy filter
**Fails as a filter on this list.** Flag: largest daily gain of the past 21 sessions is in the top tenth and happened in the last 5 sessions
(22,574 stock-days, 2009-2026). Return minus the same list, bought at the next open:

| Days after | All | Before 2019 | 2019 on | All, beta-adjusted |
|---|---|---|---|---|
| 1-5 | +15 bps (t 1.1) | -5 (t -0.5) | +39 (t 1.4) | +8 (t 0.6) |
| 6-10 | +39 (t 2.7) | +13 (t 1.0) | +71 (t 2.6) | +24 (t 1.8) |
| 11-20 | +92 (t 2.3) | +71 (t 3.2) | +120 (t 1.4) | +55 (t 1.4) |

The first-week drop the paper reports did not appear. Taking out recent listings and known big movers (chosen by hand, afterwards) turns days 1-5 to
-8 bps (t -0.7), which is noise, and shows how much the gains lean on a few winners. Survivors only, so this is not a reason to buy jumps.
Published effect sits in small, illiquid stocks, which are not in this list. Any jump of 10%+ in the last 5 sessions: +51 bps (t 2.1), +36 beta-adjusted (t 1.5).
One flag day was checked by hand and matched. Recheck: yearly, or once a list with delisted stocks exists.
