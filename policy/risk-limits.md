# Risk Limits — HIGH RISK team (AGGRESSIVE mode)

Set by the human on 2026-10-09. Switched 2026-10-14 to stocks only. **Switched
on 2026-11-18 to AGGRESSIVE mode: options and margin are in play again, with
full limits at all times (no drawdown ladder).** Read by the
`portfolio-manager` (the team's boss) and by the discipline guard in
`CLAUDE.md` on every request. Changes to this file are made by the human only.
**Every number is a maximum, not a target.**

## Goal

High return from a **concentrated-but-diversified book of long and short
stock and option positions**, using margin and defined-risk options for extra
punch, so that no single sector, position, squeeze, gap or earnings report can
do serious damage. Winners are pressed; losers are cut. Recovering a drawdown
is done with clean trades inside the limits, **never by sizing past them**.

## Losses do not lock you out (no ladder, no breakers)

The drawdown ladder was **removed by the human on 2026-11-18** and the loss
breakers (day -5% / week -12% no-new-trades) were **removed on 2026-11-23**.
Limits below apply in full at all times, and a losing day or week does not stop
new trades. Daily and weekly P&L and drawdown from the 60-day peak are still
reported in the boss summary, **for information only**. What still limits risk:
position size, open risk, delta-adjusted exposure, a stop on every trade, and
5 opening trades a day.

## Account-level limits 

All exposure is **delta-adjusted**: an option counts at delta × 100 × shares of
the underlying, a 2× ETF counts at 2×. An option or leveraged ETF cannot be used
to dodge a limit.

| Limit | Max |
|---|---|
| Account size used for sizing | Live account **equity** (net liquidation value), never buying power |
| Gross exposure (long + absolute short, delta-adjusted) | **2.0×** equity |
| Net long exposure (delta-adjusted) | **1.5×** equity |
| Net short exposure (delta-adjusted) | **0.75×** equity |
| Margin debit (borrowed cash) | **50%** of equity |
| Margin cushion | equity stays **≥ 30% above** the maintenance requirement; a margin call is met by cutting positions, never by depositing more |
| Total open risk (sum of entry → stop risk on stock, plus **100% of premium** on options) | **20%** |
| Total option premium open | **25%** of equity |
| Positions open at once | 12 (options on the same underlying as a stock count as one position) |

## Per-position limits 

| Limit | Max |
|---|---|
| Risk per stock trade (entry → stop, plus a normal overnight gap) | **4%** of equity |
| Option position premium | **5%** of equity per position (100% of it counts as at risk) |
| Long stock position size | **35%** of equity |
| Short stock position size | **25%** of equity (a short's loss has no ceiling) |
| Leveraged / inverse ETF | counts at its leverage toward every size limit; max 25% of equity at market value |
| One underlying, all instruments combined (stock + options + 2× ETF, delta-adjusted) | **40%** of equity |

## Deployment: idle cash is a cost (added 2026-11-24, raised 2026-12-17)

The human wants capital working. The boss sizes the book to **use the risk
budget** whenever vetted setups exist.

| Rule | Value |
|---|---|
| Deployment target | With 2+ signed-off setups, aim for **100-150% of equity deployed** (delta-adjusted gross) and **12%+ open risk**, up to the limits above (human rule 2026-12-17: "go even more aggressive, deploy more capital") |
| Idle cash | If more than **30%** sits idle for 1 session, the BOSS SUMMARY says why and names what would deploy it (a zone to be reached, a vetoed name that could be resized, a starter that could go on) |
| Margin | **Use it** (human rule 2026-12-17: "don't be afraid to use that margin"). On YELLOW or better, fill toward 150%+ gross with margin once cash runs out, as long as the debit stays ≤ 50% of equity, the cushion ≥ 30% over maintenance, and every position has its stop. Margin buys more independent themes, never a bigger single name. |
| Not a licence | The target never overrides a veto, the 7.0 technical pass bar, the news check or the earnings exit dates. No entry is taken just to be invested. |

## Volatility regime (added 2026-11-25)

Read **VIX** (the prior close, or live if it moved more than 10% intraday; fall
back to VXX vs its 20d if VIX is unavailable) at the start of every run, and
state the regime in the BOSS SUMMARY. The regime caps risk per trade and sets
the stop width; everything else in this file still applies. Per-trade risk is
`min(4%, regime cap)`. Stops are still set above the structure; the regime only
widens the allowed range.

| VIX | Regime | Stop (ATR) | Risk per trade | Entries | Targets and holding |
|---|---|---|---|---|---|
| under 20 | Calm | 0.75-1.5 | 4% | Two tranches as written | T1 at 1.5R |
| 20-30 | Elevated | 1.0-2.0 | 3% | Two tranches, sell-the-bounce zones only | T1 at 1.5R, take half there |
| **30-40** | **Stress** | **1.5-2.5** (room for squeezes) | **2-3%**, so a 2-ATR gap through the stop stays inside the budget | Bounce/retest only, **no chasing gaps**, no breakouts or breakdowns | Take half at 1.5R; size down into scheduled data (PCE, FOMC, CPI) and holidays |
| over 40, or VIX up 20%+ in one day | Extreme | n/a | **Half size** (max 2% risk) | Index and hedge-level names only | Hold shorter, no new entry in the first 30 minutes |

Notes:
- Wider stops with a smaller risk percentage mean fewer shares. That is the
  intent: volatility consumes the risk budget, not the position cap. Use more
  small, uncorrelated names (one per theme) to put capital to work, never
  bigger size.
- Gap rule: a name that gaps beyond its zone gets no Tranche A, **except on a
  trend day** (see "Aggression upgrades"), where the zone moves up to the
  shallow trend-day levels instead.
- The 2-ATR overnight gap test (loss <= 4% per name at FULL regime, <= 3% in
  Stress) is checked at the new risk cap.

## Aggression upgrades (added 2026-12-17, human rule)

The human: "why do we often miss moves ... go even more aggressive, deploy more
capital." Post-mortem: the tape grade waited for closes, plan zones were too
deep for trending tapes, resting orders were never placed, and winners were
exited in full too early. These rules fix that. **Stops, caps, the earnings
rule and the discipline tripwires do not change**: aggression means more size
and earlier entries with stops, never entries without one.

| Rule | Value |
|---|---|
| **Tape sizing** | GREEN: full size. YELLOW: **75% size**, any name that passes its sector gate (not only leaders). RED: **quarter-size starter longs allowed** on relative-strength leaders (top RS in their sector, above their 20-day average), pullback or retest entries only, plus shorts as before. |
| **Intraday upgrade** | After 11:00 ET, if live quotes put the tape one grade higher and it holds for 30 minutes, trade at **half of the higher grade's size** now; the rest is added only once the close confirms. A failed upgrade (back below the levels by the close) means the starter's stop stays where it is, no add. |
| **Trend-day zones** | A trend day is SPY or QQQ gapping **≥ +0.75%** (or -0.75% for shorts) with VXX down (up), or holding above the opening-range high (below the low) after 10:00. On a trend day, long zones are the **shallow** ones: VWAP, the opening-range high retest, the 5-minute 9 EMA, or the 1-hour 20 EMA, whichever is nearest below price. Still a pullback, never the break. The deep daily zone stays as the Tranche B add. |
| **Orders placed ahead** | Every plan zone ships as an order ticket the human can enter **before the open**: GTC limit (Tranche A) + the GTC stop to attach on fill. The BOSS SUMMARY lists them under "Orders to place now". A zone that trades without a resting order is logged as a missed move. |
| **Scale out, don't dump** | Exit in thirds: 1/3 at 1.5R, 1/3 at 3R or the next level, trail the last third on the 10-day average or the 1-hour 20 EMA. No full exit before 1.5R unless the stop or the dead-idea level hits. |
| **Re-entry** | A winner stopped out on the trail can be re-entered on the next pullback the same week (not a revenge trade: tripwire 8 is for exits at a loss). |

## Entry style: two tranches (updated 2026-11-24)

No breakout or breakdown entries on the break itself (human rule); a
**break-and-retest** is allowed (see below). The old "wait for a rejection bar
before any order" is replaced by two tranches so price that touches the zone
does not run away without you:

| Tranche | Size | Order |
|---|---|---|
| A (starter) | 50% of the planned size | A **resting DAY limit inside the zone** (the zone's middle) from 9:45 ET on. No rejection bar needed. |
| B (confirmation) | 50% | On the rejection bar (a 30-minute bar into the zone that closes back beyond the zone's edge), or at the zone's far edge |

The stop is the same for the whole position and goes in as a GTC order the
moment any part fills. If price never reaches the zone: no trade, no chasing.

## Break-and-retest entries (added 2026-12-08, human rule)

Breakouts and breakdowns are tradable **only on the retest**, never on the
break itself. A retest is just a pullback to a new support (or a bounce into a
new resistance), so it uses the same two-tranche entry.

| Step | Long (breakout) | Short (breakdown) |
|---|---|---|
| **Level** | A resistance that capped price at least twice over 10+ sessions (range high, base top, prior high, 50d/200d average) | A support that held at least twice over 10+ sessions |
| **Break** | A **daily close** above the level, ideally on volume ≥ 1.2× the 20-day average. Intraday pokes don't count. | A daily close below the level, same volume test |
| **Retest** | Within 1-10 sessions price comes back to the level: zone = level to level + 0.5 ATR | Price bounces back up to the level: zone = level - 0.5 ATR to level |
| **Held** | No daily close more than 0.25 ATR back below the level | No daily close more than 0.25 ATR back above the level |
| **Entry** | Tranche A: resting DAY limit at level + 0.25 ATR. Tranche B: rejection bar (30-min bar into the zone that closes back above it) or at the level | Mirror |
| **Already retested** | If the retest held and price has bounced, entry is allowed only within **1 ATR of the retest low** (chase rule). Further away = wait for the next pullback | Within 1 ATR of the retest high |
| **Stop** | Below the retest low or 0.5-1 ATR below the level, inside the VIX regime's ATR band | Mirror |
| **Dead idea** | A daily close back below the level (failed breakout) | A daily close back above the level |

Never: buy-stop or sell-stop orders at the break, entries on the breakout day
itself, or entries more than 1 ATR beyond the broken level. Every plan names
the level, the breakout date and volume, the retest date (or "waiting for
retest") and how many times the level capped price before.
Within 0.5 ATR of the zone in a strong trend, the limit may sit at the zone's
near edge.

## Pressing winners (the aggressive part)

| Rule | Value |
|---|---|
| Add to a winner | Only when the position is **≥ +1R**, the stop has been moved to **breakeven or better**, and the new total risk stays inside the limits. Adds are sized so the combined position still risks ≤ 4% from the new stop. |
| Never add to a loser | Stock, option or ETF. Averaging down is a tripwire. |
| Exits | Take half at 2R, move the stop to breakeven, trail the rest (10- or 20-day average); no cap on the runner; 30-day time stop |
| Reward:risk to first target | **1.5:1** minimum for longs and shorts, **2:1** for options (premium risk to the underlying's T1 payoff) |

## Options (defined risk only)

| Rule | Value |
|---|---|
| Allowed structures | **Long calls, long puts, and debit vertical spreads.** Nothing with open-ended loss: **no naked or uncovered short options, no short straddles or strangles, no credit spreads** |
| Thesis | The option is only an instrument. The **underlying** must pass the same full team sign-off, entry zone and stop as a stock trade. No option on a name that failed any agent. |
| Expiration | Buy **30-75 DTE**, never closer than 2× the planned hold. **Exit by 14 DTE** at the latest. |
| Strike | **Delta 0.40-0.70.** Options below 0.25 delta (lottery tickets) are not allowed. Prefer a debit spread when IV is above its 60th percentile. |
| Liquidity | Bid-ask spread **≤ 10% of the mid** (or ≤ $0.10 under $1.00), open interest **≥ 100**. Orders are limits at or near the mid, never market orders. |
| Events | **Never through earnings, FDA or a regulatory decision** (IV collapse plus a gap). Out by the last close before. New entry needs 3+ trading days before that deadline. |
| Exit rules | Out if the underlying hits its stop, or the premium is **down 50%**, or 14 DTE, or day 30, whichever comes first. Take half at +100% premium or at the underlying's T1. |
| Resting stops | If the broker accepts a resting stop on the contract, enter it at fill. If not, set a price alert at the underlying stop and at -50% premium and exit by hand the same session. Say which one applies in the plan. |
| Count | At most **3 option positions** open at once; options + stock on one name = one position |
| No rolls | Never roll a losing option; a loser is closed |
| Tape | RED tape: long calls only on RS leaders at **half the premium cap**; puts and bear spreads on the weakest groups. YELLOW and GREEN: full premium cap (updated 2026-12-17). |

## Short selling rules

| Rule | Value |
|---|---|
| Protective order | A **GTC buy-stop (buy to cover)** at the plan's invalidation is entered as soon as the short fills. No mental stops on shorts, ever. |
| Stop distance | 0.75-3 ATR above entry, above the structure that defines the breakdown |
| Shortable | Must be shortable and easy to borrow (`get_equity_tradability`); no hard-to-borrow names |
| Squeeze risk | Short interest **≤ 20%** of float and days to cover **≤ 5**; above either = no new short |
| Liquidity | ≥ **$20M** average daily $ volume and price ≥ **$10** |
| Event risk | No shorts with pending M&A / buyout talk or an activist; never hold a short through earnings (same exit-by rule) |
| Dividends | A short pays the dividend: flag any ex-dividend date inside the hold |
| Adding | Never add to a short that is above its average entry |

## Diversification and correlation

| Limit | Max |
|---|---|
| Gross exposure in one **sector bucket** (delta-adjusted) | **40%** of equity |
| Open risk in one sector bucket | **6%** of equity |
| Positions in one sector bucket | **3** |
| Correlated cluster (pairwise correlation > +0.60, signed P&L, same direction) | **40%** of equity delta-adjusted and **50%** of portfolio risk |
| Effective independent bets (PCA) when 4+ positions are open | **≥ 2.5** |
| 1-day 95% VaR (delta-adjusted) | **6%** of equity |
| Worst beta scenario (SPY -3%, QQQ -5%, SMH -8%, sector -10%) | **-8%** of equity |
| When 4+ long positions are open | hold at least one short (single name or index ETF) of ≥ 10% of equity, or an equal-delta put position |

**Sector buckets** (a name goes in the bucket it trades with, not its label):

1. AI / semis / hardware / data-center power (MU, MRVL, AXTI, NVDA, BE ...)
2. Software / internet / cybersecurity (MSFT, CRWD, ZS, OKTA ...)
3. Healthcare services and managed care (UNH, HUM, ELV, CVS ...)
4. Healthcare other: biotech, tools, diagnostics, medtech
5. Financials / fintech
6. Consumer / retail / staples
7. Industrials / energy / materials / defense
8. Crypto-linked (miners, exchanges, BTC ETFs)
9. Index hedges (SPY / QQQ / IWM shorts, puts or inverse ETFs)

## Earnings: up to, never through

| Rule | Value |
|---|---|
| Holding any position (long, short, stock or option) **through** an earnings report | **Never** |
| Holding **up to** earnings | **Allowed** - the run-up is fair game |
| Exit-by deadline | The close of the **last session before the report** (an after-the-close report: that day's close; a before-the-open report: the prior day's close) |
| New entry | Only if at least **3 trading days** remain before the exit-by deadline |
| Earnings date not confirmed | Treat the estimated date as real; if the timing is unknown, assume before the open |

## Instruments and exits

| Rule | Value |
|---|---|
| Instruments | Stocks and ETFs (incl. leveraged and inverse ETFs), long or short, cash or margin; long options and debit spreads per the Options section |
| Stock exits (long and short) | Structure stop entered as a GTC order at fill; scale out in thirds (1/3 at 1.5R, 1/3 at 3R, trail the last third beyond the 10-day average or 1-hour 20 EMA); 30-day time stop (updated 2026-12-17) |
| Stock liquidity | ≥ $5M average daily $ volume for longs; ≥ $20M for shorts |
| Margin cost | State the margin interest (and any borrow fee) for a trade planned to last more than 2 weeks |
| Falling knives | Never buy a stock or call on a name that fails the technical rubric (score < 7) or its sector gate, however "oversold" it looks. Oversold is not a signal. |
