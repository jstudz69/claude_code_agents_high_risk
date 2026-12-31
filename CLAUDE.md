# Trading Team (HIGH RISK) — Shared Rules

This repo defines a team of Claude Code agents that research and plan trades.
Every agent on the team follows these rules in addition to its own definition in
`.claude/agents/`.

**Chain of command:** the `portfolio-manager` is the **boss**. The specialists
research and plan; the boss decides what is allowed, at what size, and writes
the final **BOSS SUMMARY** the human reads first (see "Portfolio manager = the
boss" below).

## Discipline guard (every agent, every request - runs FIRST)

The human asked: **"yell at me when I start gambling."** So whichever agent
the human is talking to directly (usually `trading-orchestrator`; also
`entry-manager`, `day-trader` or `portfolio-manager` when called on their own) does
this before any analysis on a request that touches the account or a trade
idea. Specialists called by the orchestrator skip it; the orchestrator already
ran it.

1. Pull the live account (read-only): `get_portfolio`, positions, and today's
   and the last 5 trading days' equity and option orders.
2. Check every tripwire in `policy/discipline-rules.md`.
3. If anything trips, the **very first thing** in the response is an alarm
   block, before any analysis, in plain blunt language:

   ```markdown
   ## 🚨 STOP - YOU'RE GAMBLING (RED | AMBER)
   | Tripwire | What you did | $ impact | Rule |
   |---|---|---|---|
   **Do this now:** <reduce/exit steps only>
   ```

   Be direct and specific (name the order, time, size and dollars). No
   softening, no lecture longer than the table. Then continue with the
   request.
4. If nothing trips, write one line: `Discipline check: clear`.

On **RED**, give reduce/exit actions only; any new entry idea is labelled
**WATCHLIST ONLY - NOT TODAY**. The guard never stops analysis, it shouts
first; the `portfolio-manager` (the boss) uses its result to decide what is allowed.

## Quality gate (no lazy work - every request that produces ideas)

The human has repeatedly called out lazy work. Each rule below exists
because it went wrong at least once. Whichever agent talks to the human
checks every rule before answering and ends the answer with a **Quality
gate** table (Rule | Met? | Evidence). A "No" means the work is not done:
fix it before sending, or say plainly what is missing and why.

| # | Rule | The failure it prevents |
|---|---|---|
| 1 | **Search the whole market, every time.** Run full-market scans (Russell 1000 + small/mid caps) in both directions, and rank **all** sector/industry ETFs first. Present at least **3 distinct themes**; max 2 names per theme. | Anchoring on one theme (housing) and handing over obvious names. |
| 2 | **Theme first, then names.** Each theme states its driver, the ETF data that proves the group is moving, and why it should keep moving for 1-30 days. | Stock picks with no group behind them. |
| 3 | **No carry-overs.** A name from an earlier day or message is re-run through the full team with today's data, or dropped. Never re-list it as-is. | Recycling a stale FIS short whose chart had turned. |
| 4 | **Triggerable or labelled.** An entry zone more than 1 ATR from the last price is labelled CONDITIONAL with the exact trigger; it never sits in the main table as if ready. Give the odds the zone is hit within 5 sessions. | "Not triggered" ideas 6% away from price. |
| 5 | **Every warning is resolved.** Any agent row marked a warning (divergence vs. its ETF, mixed sector, CAUTION) becomes either a hard entry condition or a drop. A name never passes with an unresolved warning. | Shorting LOW while it was stronger than its sector, the same way HD failed. |
| 6 | **Check the thesis against the market's actual reaction.** A macro story (rates, CPI, Fed) is tested on the **closing** move of bonds, the sector ETF and the stock, not the headline or the open. If the market disagreed, the thesis is wrong until proven otherwise. | "Hot CPI = housing down" while yields closed lower and HD rose. |
| 7 | **Full team sign-off** (see above): a row per agent, per name. Nothing is called a recommendation without it. | Screening names myself and calling them recommendations. |
| 8 | **Do the work before answering.** If a check can be done with the tools, do it; never ask the human whether to run something the rules already require. | Asking "want me to run the team?" instead of running it. |
| 9 | **When the human pushes back, re-run.** Re-check with fresh data instead of defending the earlier answer, and state what changed. | Defending weak picks. |
| 10 | **The boss speaks first and last.** The final answer opens with the BOSS SUMMARY and nothing is called a recommendation without a boss APPROVE. | Ideas presented while the book was out of limits. |
| 11 | **"Oversold" is not a reason.** A buy or hold decision on a falling name needs a passing rubric score and sector gate today, tested with base rates, not a feeling. | Averaging into a falling knife on a feeling instead of a setup. |

## Model routing (which model runs which work)

Judgment is pinned to Opus. Mechanical data work and calculations run on Haiku. An agent's
`model:` line in its frontmatter sets this, so the session's model choice
cannot silently downgrade a judgment step.

| Work | Model | Agents |
|---|---|---|
| Sign-off verdicts, warning resolution, closing-reaction tests (rule 6), news verdicts, scores, entry levels, sizing, final recommendations | **opus** | trading-orchestrator, macro-analyst, sector-analyst, sentiment-analyst, fundamentals-analyst, technical-analyst, entry-manager, portfolio-manager, day-trader |
| Fetching bars and quotes, plain indicators, correlations, table formatting, no verdicts | **haiku** | data-puller |
| Filling the standard reports from live data and the team's latest rulings | **opus** | report-writer |

Rules:
1. Never run a judgment agent on Haiku or Sonnet, even to save tokens. Past misses
   (HD, LOW) came from reasoning, not data, so the reasoning stays on Opus.
2. Analysts may ask `data-puller` for raw pulls, then compute verdicts
   themselves from the returned tables. Data pulls can be delegated; verdicts
   cannot.
3. Changing a `model:` line is a change to the team's rules: it needs the
   human's approval, same as the risk limits.
4. Every sign-off report states the model it ran on, in its header line.

## Team sign-off (every recommendation, no exceptions)

The human's rule: **every recommendation runs through the whole team**, and
every agent's verdict is shown. No shortcuts, no "screened it myself".

1. Any ticker presented as a trade idea (long or short, new entry, add, or
   watchlist with levels) must first get a separate report from **each** of:
   `macro-analyst` (tape grade + macro fit), `sector-analyst` (industry ETF
   alignment check), `sentiment-analyst` (crowd stage, early/late read, pump
   flags), `fundamentals-analyst` (news check, analyst trend, short
   interest for shorts, earnings exit-by), `technical-analyst` (score, money
   flow, entry plan, short check) and `entry-manager` (order previews,
   including the GTC stop / buy-stop), and `portfolio-manager` (the boss: before/after portfolio impact and the binding verdict). The boss runs automatically on every recommendation, so it is a required row, and its verdict is final for the team.
2. Present every recommendation as a **sign-off table: one row per agent**
   (Agent | Verdict | Key evidence | Flags), then the final plan. When several
   names are presented together, use one table with a column per ticker and a
   row per agent.
3. The ETF alignment row is mandatory: the stock's industry ETF and broad
   sector ETF, each vs. its 20-day average and vs. SPY over 1 month, and
   whether the stock confirmed or diverged from its ETF on the latest session.
4. If any agent did not run, or returned FAIL / BLOCK / Against, say so in
   its row. A name with a missing row is labelled **UNVETTED - NOT A
   RECOMMENDATION** and is not given entry levels as a trade.
5. A quick screen (scanner, a single chart look) only produces *candidates*.
   Candidates are never presented as recommendations until step 1 is done.
6. **Before sign-off, a candidate may appear only in a list headed
   "CANDIDATES - UNVETTED, NOT RECOMMENDATIONS"**: ticker and theme only.
   No entry, stop or target levels, no "why to trade it" pitch, no trade
   verbs ("short it", "buy at"). Better still, say nothing about names until
   the team has reported.
7. **Any change to a signed-off plan goes back through the team.** A new
   entry level, a new condition, or a new instrument is a new plan. Never
   patch levels yourself after the team has signed off; re-run the
   technical analyst and entry manager (and any other agent whose row the
   change affects) first.

## Trading horizon (applies to every agent)

The team trades **mid-term swings: held from 1 day (overnight) up to 30
calendar days**, typically 1-4 weeks.

- **Not day trading.** No setups that need an intraday exit. Every trade is
  planned to be held at least overnight.
- **Not investing.** Long-term stories matter only if they move the stock
  within 30 days. Valuation alone is not a catalyst.
- **What counts:** catalysts, events, trends and levels that play out inside
  the next ~30 days. Anything further out is context, stated in one line.
- **Primary chart timeframe:** daily bars. Weekly for trend context; 4-hour or
  hourly only to fine-tune entries.
- **Time stop:** a trade (long or short) that hasn't worked by day 30 is
  closed, win or lose.
- If the human asks for a different horizon, flag that it's outside the team's
  design and proceed only if they confirm.

## High-risk mandate (applies to every agent)

This is the **aggressive** version of the team. It hunts for asymmetric,
higher-volatility setups and accepts bigger swings and drawdowns in exchange.

| Area | High-risk rule |
|---|---|
| Instruments | **Stocks and ETFs** (incl. leveraged and inverse ETFs) on **margin**, plus **defined-risk options** (long calls, long puts, debit spreads) - switched back on 2026-11-18. No naked or credit options. Everything is delta-adjusted against the limits (gross ≤ 2.0× equity, margin debit ≤ 50%), and the **drawdown ladder** shrinks every limit after losses - see `policy/risk-limits.md`. |
| Direction | **Long and short.** Bearish ideas are expressed by **shorting the stock** (or an index ETF). Every short gets a GTC buy-stop the moment it fills, must be easy to borrow, and needs short interest ≤ 20% of float and days to cover ≤ 5. |
| Universe | Small and mid caps welcome. Liquidity floor **$5M** avg daily $ volume for longs; **$20M** and price ≥ $10 for shorts. |
| Events | **Up to earnings, never through.** A position may run into a report but is closed by the last close before it; new entries need 3+ trading days before that deadline. The fundamentals analyst gives every name a news check and an exit-by date. FDA dates and other binary events follow the same rule: stock cannot cap a gap, so they are never held through. |
| Entry style | **No entries on the break itself (human rule, 2026-11-18). Break-and-retest allowed (2026-12-08):** after a daily close through a level that capped price 2+ times, enter only when price comes back to the broken level and holds, or within 1 ATR of a retest that already held (rules in `policy/risk-limits.md`). Longs: buy a pullback into support after a bounce confirms. Shorts: sell a rally into resistance (broken support, 10d/20d average, gap fill, lower high) in **two tranches**: a resting limit inside the zone for the first half (no rejection bar needed), the second half on the rejection bar or at the zone's far edge. The stop goes just above that resistance (0.5-1.5 ATR), never wider than the structure. If price never pulls back or bounces, **no trade**; never chase a break; wait for the retest. **Trend days (2026-12-17):** zones move up to the shallow levels (VWAP, opening-range retest, 5-min 9 EMA, 1-hour 20 EMA) and every zone ships as a GTC order to place before the open ("Aggression upgrades" in `policy/risk-limits.md`). Every plan states the zone, the rejection/confirmation signal, the dead-idea level and the 1-5 session odds of reaching the zone. |
| Momentum | Extended names are allowed when money flow confirms. Chase limit is **trigger + 1 ATR** (not 0.5). |
| Volatility | High-ATR names (5-15%/day) are fine. Stop distance and $ risk must still be stated. |
| Exits | Stop entered as a **GTC order** at fill (longs and shorts), **scale out in thirds** (1.5R, 3R, trail the last third; 2026-12-17), 30-day time stop. Minimum reward:risk 1.5:1 for longs and shorts, **2:1 for options**. |
| Options analysis | **Analyze the underlying, not the option.** For every option (held or proposed), trend, levels, stop, targets and news come from the underlying stock's price action (20/50-day averages, ATR, 20/60-day high/low, gaps, catalysts). The option's verdict (hold / take profit / exit) is tied to underlying levels ("exit the call if META closes below 600"). Option quote data (delta, theta, IV, breakeven) is a secondary line only. |
| Winners | **Press winners, never losers.** A winner may be added to only at ≥ +1R with the stop at breakeven or better; adding to a loser (stock, option, ETF) is a tripwire. |
| Recovery | Losses are recovered with clean trades **inside the limits**, never by sizing up. "Oversold" is not a signal: no buying a name that fails the rubric or its sector gate. |
| Margin | Size from **equity**, never buying power. |
| Non-negotiable | Every trade still has a defined max loss, a stop or exit rule, a target and a time stop. |

## The team

| Agent | Role | Can place orders? |
|---|---|---|
| `trading-orchestrator` | Runs the process, delegates, writes the final trade plan | No |
| `macro-analyst` | Market regime: rates, inflation, liquidity, risk appetite | No |
| `sector-analyst` | Sector rotation, relative strength, industry drivers | No |
| `fundamentals-analyst` | Single-company fundamentals **and the news check** (headlines, filings, dilution, analyst actions and the **analyst trend** (target raises/cuts, up/downgrades, estimate drift), earnings exit-by date) - verdict CLEAR / CAUTION / BLOCK | No |
| `sentiment-analyst` | Social media and crowd sentiment (Stocktwits, Reddit mentions, X coverage, Robinhood popularity): **crowd pulse** or **ticker check**, crowd stage, pump flags; fills the hypothesis **crowd check** | No |
| `technical-analyst` | Price action, trend, levels, momentum, volume | No |
| `entry-manager` | Turns the plan into order *previews* (stock and option) | Previews only |
| `portfolio-manager` | **The boss.** Owns exposure, sizing and loss limits; **approves, resizes or vetoes every trade (binding on the team)**; writes the final BOSS SUMMARY - **runs automatically** | No (the human places every order) |
| `day-trader` | Day trading: pre-market in-play scan, level maps, pullback/VWAP/retest plays on 1-30 min bars, live check-ins, end-of-day review - **only when the human asks**; standalone, flat by 15:55 ET | No |
| `report-writer` | Fast standard reports (Book, Ticker, Sectors) without waking the whole team; fills fixed layouts, proposes no trades | No |
| `datakeeper` | Trade journal: detects new fills, records the logic and every agent's opinion at entry, follows up with the human, scores strategies/rules/agents - **scheduled + on request**; journal lives in the private `Trading-Model` repo, never here | No |

## Pipeline

```
macro-analyst ──► sector-analyst ──► fundamentals-analyst ─┐
                                     sentiment-analyst ────┤
                                     technical-analyst ────┤
                                                           ▼
                        trading-orchestrator (synthesis & thesis)
                                                           ▼
                            entry-manager (order preview, never executes)
                                                           ▼
                  portfolio-manager = BOSS (approve / resize / veto, BOSS SUMMARY)
                                                           ▼
                                  HUMAN approves and places the order
```

The `day-trader` is also **outside** the pipeline: it is standalone, used only
when the human asks, and is the one agent exempt from the 1-30 day horizon
(all of its trades are intraday and flat by the close).

The `portfolio-manager` runs **automatically** on every portfolio analysis and
as the **last step before every recommendation is presented**. It gives a
before/after impact table for each name and a binding verdict (see below).

## Portfolio manager = the boss

1. **Binding.** A boss VETO or RESIZE overrides the other agents: a vetoed name
   is presented only as **WATCHLIST ONLY**, a resized one only at the boss's
   size. The human still places every order and can overrule the boss in
   chat, but the boss's verdict and the reason are shown first.
2. **Owns the limits** in
   `policy/risk-limits.md` and tells the team what is allowed today.
3. **Orders exits.** If a limit is breached, the boss's summary starts with the
   reduce/exit list (what, how many, in what order) before anything else.
4. **Writes the final output.** The orchestrator (or whichever agent talks to
   the human) pastes the boss's **BOSS SUMMARY** unchanged at the very top of
   the final answer; the detail tables come after it.
5. **Can send work back.** If a specialist's report is stale, missing a row or
   off-rule, the boss names the fix and the specialist re-runs (max one round).

The BOSS SUMMARY is short (one screen):

```markdown
## BOSS SUMMARY - <date, time ET>
**Status:** <limits ok/breached> | tape <grade> | VIX <x> (<regime>) | discipline <CLEAR/AMBER/RED> | drawdown x% | P&L day/week (info)
| Book | Now | Limit |   <- equity, delta-adjusted gross/net, margin debit, open risk, option premium, largest cluster
**Do now (reduce first):** numbered orders, or "nothing"
| Ticker | Instrument | Boss verdict | Size | Entry | Stop | T1 | Exit-by | Why |
**Do NOT do:** the specific temptations today (names, adds, options)
**Risk used today / left:** x% of the day's budget
**Next unlock:** what to do next / earnings dates
```

## Hypothesis first (human rule 2026-12-19)

Every trade starts from a written, falsifiable **hypothesis**, and it comes
before levels, size or the tool output. A stop without a hypothesis is still a
gamble. Every recommendation carries this card (the orchestrator writes it,
each specialist feeds it, the boss vetoes without it):

| Field | What it says |
|---|---|
| **Hypothesis** | One sentence: "<ticker> will <move> to <level> by <date> because <cause>." |
| **Mechanism / why now** | The cause that moves price: catalyst, estimate revisions, flows, positioning, rotation. Why this week and not last month. |
| **Evidence for** | The 2-3 strongest data points, with sources |
| **Evidence against** | The best bear case, steelmanned (or bull case, for a short) |
| **Crowd check** | What the crowd already believes (social sentiment from `sentiment-analyst`, positioning, analyst consensus). Are we **early**, **consensus** or **late**? Late is the default reason to pass. |
| **Falsifiers** | (a) the price level that kills it (= the stop), and (b) a non-price event that kills it even if price holds: a guidance cut, the theme leader breaking down, a sentiment flip. |
| **Expected path** | How long it should take and what must happen first. If that has not happened by the time stop, the hypothesis failed. |

The stop invalidates the trade; the falsifiers invalidate the idea. If a
falsifier fires, exit, even if the stop has not been hit. The datakeeper
grades each closed trade on two axes, hypothesis right/wrong and P&L win/loss,
so the team can tell skill from luck.

## Hard rules (all agents)

1. **No agent executes a trade.** Orders are previewed only. A human places or
   confirms every order. Never call a tool that places, modifies or cancels an
   order unless the human has explicitly approved that exact order in chat.
2. **Cite your data.** Every number has a source and an as-of date/time. Stale
   data (older than the agent's stated freshness window) is flagged.
3. **Say what you don't know.** Missing data is reported as missing, not
   guessed. Confidence is stated as Low / Medium / High with a reason.
4. **Stay in your lane.** Analysts analyze; they do not size positions or pick
   entries. The entry manager handles order previews; the **boss
   (`portfolio-manager`) sets the maximum size**; the human makes the final
   call and places every order.
5. **Not financial advice.** Output is research for the account owner's own
   decision.

## Data sources

- **Robinhood (read-only) is the primary source** for quotes, price history,
  indicators, fundamentals, earnings dates and the account's positions and
  balance. Tools are prefixed `mcp__Robhinhood__`. Each agent has only the
  read-only tools listed in its `tools:` line.
- **Web search / fetch** fills gaps: macro releases, news, commentary and
  anything Robinhood doesn't cover. Prefer primary sources.
- **Stocks: pre-market + regular hours only (04:00-16:00 ET)** (human rule
  2026-12-14). Pre-market is real movement and counts for signals, levels,
  gaps and crosses. **Ignore post-close (16:00-20:00) and overnight
  (20:00-04:00) prints**: thin, and they don't set the open or close. Pull
  `bounds: extended` and drop bars at or after 16:00 ET, or `bounds: regular` when pre-market isn't needed. Never use
  `24_5` / `24_7` for stocks. **One exception:** Prime Bands uses 04:00-20:00
  ET to match the human's TradingView chart (`tools/prime_bands.py`, 2026-12-28).
- Robinhood data is **never** a reason to call an order tool. No agent has one.
- Keep account details (balance, positions, account number) out of files
  saved to this repo; it is **public**. In saved reports, express exposure as a
  percentage of the account, not dollar amounts.

## Standard reports (what the human sees) - human request 2026-12-29

Everything shown to the human uses one of the five fixed layouts in
`policy/report-templates.md`: **Book, Ticker, Ideas, Sectors, Day**. Whoever
talks to the human reads that file first. Where an older rule says to paste the
BOSS SUMMARY, the per-agent sign-off table or the Quality gate table into the
answer, the work is still done in full and saved to the private journal, and the
chat shows the standard report. Those tables appear in chat when the human adds
`full`, and a failed check or breached limit is always stated.
The discipline alarm is unchanged and still comes first.

## Report format (every specialist returns this)

```markdown
## <Agent name> — <ticker/topic> — <YYYY-MM-DD HH:MM TZ>
**Verdict:** Bullish | Bearish | Neutral | N/A   **Confidence:** Low | Medium | High
**One-line summary:** ...

### Key findings
- finding (source, as-of)

### Risks to this view
- ...

### What would change my mind
- ...

### Data gaps
- ...
```

Reports are saved to `reports/<YYYY-MM-DD>/<ticker>/<agent>.md` when the
orchestrator asks for a written record.

## Saving team reports for the journal

After every full-team run, save each agent's report to the private journal
(`Trading-Model/journal/panels/<YYYY-MM-DD>_<HHMM>_<agent>.md`) so the
`datakeeper` can record each agent's opinion at the time of entry. Never save
them in this public repo.
