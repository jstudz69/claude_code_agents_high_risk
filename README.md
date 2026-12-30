# claude_code_agents_high_risk

The **high-risk** version of [`claude_code_agents`](https://github.com/jstudz69/claude_code_agents):
the same core team, plus extra agents, for swing trades held 1 to 30 days, retuned to hunt
aggressive, asymmetric setups.

> ⚠️ This team takes bigger, more volatile bets: long **and short** stock on
> **margin**, plus **defined-risk options** (long calls/puts, debit spreads). Losses can be fast and large, and a short's loss has no ceiling.
> Every trade still has a stop resting at the broker — and you still place
> every order yourself.

## What's different from the standard team

| Area | Standard | High risk |
|---|---|---|
| Instruments | Stocks/ETFs | Stocks/ETFs incl. leveraged and inverse ETFs, on margin, plus long calls/puts and debit spreads (back on since 2026-11-18). No naked or credit options |
| Direction | Long only (in practice) | Long **and** short stock |
| Liquidity floor | $20M ADV | $5M ADV longs; $20M ADV and ≥ $10 for shorts |
| Earnings / catalysts | Exit before | Held up to the report, never through |
| Chase limit | Trigger + 0.5 ATR | Trigger + 1 ATR |
| Extension allowed | < 3 ATR over 20DMA | < 4 ATR if money flow confirms |
| Technical screen pass bar | 8.0 / 10 | 7.0 / 10 (`policy/tech-screen-rubric.md`) |
| Candidates per run | ~3-5 | Up to 10 long + 5 bearish |
| Risk limits (portfolio manager, the boss) | 0.5%/trade, 3% total, no options | 3%/trade, 20% total open risk, delta-adjusted gross ≤ 2.0× equity, option premium ≤ 25%, no loss breaker (full limits at all times) |
| Winners and losers | n/a | Press winners at +1R with a breakeven stop; **never add to a loser**; no buying "oversold" names that fail the rubric |
| Shorts | n/a | GTC buy-stop at fill, easy to borrow, short interest ≤ 20%, days to cover ≤ 5 |

| Agent | File | Job |
|---|---|---|
| Head orchestrator | `.claude/agents/trading-orchestrator.md` | Runs the process, synthesizes, presents the plan |
| Macro analyst | `.claude/agents/macro-analyst.md` | Market regime |
| Sector analyst | `.claude/agents/sector-analyst.md` | Sector rotation and candidates |
| Fundamentals analyst | `.claude/agents/fundamentals-analyst.md` | Single-stock business and valuation |
| Sentiment analyst | `.claude/agents/sentiment-analyst.md` | What social media is saying: crowd stage, early or late, pump flags |
| Band forecaster | `.claude/agents/band-forecaster.md` | On request: what a Prime Bands label (weak, choppy, easing...) usually does next, with measured odds. Label odds only, no price call |
| Technical analyst | `.claude/agents/technical-analyst.md` | Trend, levels, momentum, ATR |
| Entry manager | `.claude/agents/entry-manager.md` | Order previews (never places orders) |
| Portfolio manager (**boss**) | `.claude/agents/portfolio-manager.md` | Exposure, sizing; **binding approve / resize / veto**; exit orders; writes the **BOSS SUMMARY** shown first on every answer |

Shared rules, the pipeline and the report format are in [`CLAUDE.md`](CLAUDE.md).

## Setup

1. Open this repo in Claude Code.

## Usage

Run the orchestrator as the main agent so it can delegate to the others:

```bash
claude --agent trading-orchestrator
```

Then ask, for example:

- `Full analysis on NVDA, long`
- `What sectors look best right now? Find me 2 long candidates`
- `Use the sentiment-analyst agent: what is social media saying about the market?`
- `Just the macro regime today` (the orchestrator will call only the macro analyst)

You can also call any specialist directly from a normal session:
`Use the technical-analyst agent on AAPL`.

The portfolio manager is the boss and runs automatically as the last step of
every analysis. Ask it directly too, e.g. `Run a risk review on my positions`
or `Size an IQV entry at 272.76 with a stop at 264.70`. Every answer opens with
its **BOSS SUMMARY** (book vs limits, what to do now, what not to do,
next unlock). Its limits live in `policy/risk-limits.md` (aggressive defaults;
edit to taste), with no drawdown ladder: full limits at all times, a losing day or week does not lock you out.

## Day trader (intraday, on request)

`.claude/agents/day-trader.md` is a standalone intraday technician. Ask it
directly, e.g. `Use the day-trader agent: pre-market plan for MXL` or
`day-trader: live check on HPE`. It builds a level map (prior-day and
pre-market highs/lows, VWAP, pivots, opening range, relative volume), names
the setup (ORB, VWAP reclaim, EMA pullback, gap-and-go, failed breakout),
and gives entry / stop / 1R-2R targets and share size. Everything is flat by
the close.

## Discipline guard ("yell at me when I start gambling")

Before any analysis that touches the account or a trade idea, the agent you
are talking to pulls your recent orders (read-only) and checks the tripwires in
[`policy/discipline-rules.md`](policy/discipline-rules.md): entries before
9:45, averaging down, oversized positions, margin/leverage breaches, shorts
without a buy-stop, churn, revenge
re-entries, off-plan trades, chasing, options outside the rules, falling-knife
buys and sizing up to recover. Any hit is
shown first as a blunt **STOP** alarm with the order and dollars. It never
blocks analysis; on a RED alarm new ideas are marked "watchlist only".

## Safety design

- No agent has order-placing tools. The entry manager produces previews; you
  place orders yourself.
- Each agent's `tools:` line is an allowlist. Agents have **read-only
  Robinhood tools** only (quotes, historicals, indicators, fundamentals,
  earnings, positions, balance, order *review*). No agent has
  `place_*`, `cancel_*` or any other order tool. Never add them.
- The tool names use the prefix `mcp__Robhinhood__`, which is the name of
  the Robinhood connector in the Claude account this was built with. If your
  connector has a different name (check `/mcp` in Claude Code), find-and-replace
  the prefix in `.claude/agents/*.md`.
- The repo is public: agents keep account details out of saved reports.

## Not financial advice

These agents produce research for your own decisions.
