# Standard reports (human request 2026-12-29)

Five fixed layouts for everything shown to the human in chat. Same columns, same
order, every time. A specialist's own report format (`CLAUDE.md`) is still what
agents send **each other** and what goes into the private journal.

| Report | Asked with | Written by |
|---|---|---|
| **Book** | `refresh`, "my positions" | `report-writer` |
| **Ticker** | a ticker alone, "`<ticker>` table" | `report-writer` |
| **Ideas** | `entries`, "2 longs 2 shorts", "`<ticker>` short" | `trading-orchestrator` (full team) |
| **Sectors** | `sectors` | `report-writer`, on `sector-analyst` rules |
| **Day** | `premarket`, `wrap` | orchestrator (premarket), `datakeeper` (wrap) |

Suffixes work on any report: `list` = names only, `csv` = tickers only in a code
block, `full` = add every agent's reasoning, the sign-off table and the gate table.

## Rules for every report

1. **Line 1 is the answer** in bold. **Line 2 is the as-of time** in the human's
   time zone, plus price or tape if it matters.
2. **Never add, drop, rename or reorder columns.** Missing data is `n/a`; an agent
   that did not run is `not run`. A pick missing any sign-off row is headed
   **UNVETTED** and gets no ticket.
3. **One finished report per ask.** No running updates while agents are still
   checking. Only exception: a stop or exit that cannot wait.
4. **If a level or verdict changes, repost the whole report** with one
   `**Changed since <time>:**` line. Never correct one number in prose.
5. **Cells hold 6 words or fewer.** Levels live in the table only; do not repeat
   them below it. At most 60 words outside the tables (`full` is exempt).
6. **Risk shows once**, in the Stop and Do columns. No repeated size lectures.
   The discipline alarm in `CLAUDE.md` still comes first when it trips, and a
   breached limit is still named, in one line under the headline.
7. **The checks still run.** Team sign-off, the BOSS SUMMARY and the Quality gate
   are completed in full and saved to the private journal. In chat, a clean gate
   is one line (`Checks: all passed`); a failed check is always written out.
8. **Position order:** worst fit first. **Pick order:** longs by rank, then shorts.
9. Any ranked list ends with its tickers as CSV in a code block.

## Timeframe cells

Always in the order **1m, 5m, 30m, 4h**. Each cell is an arrow plus one word. The
arrow is the side of the Prime Bands midpoint the 9 SMA is on (`↑` above, `↓` below).

| Word | Meaning (from the Prime Bands behaviour table) |
|---|---|
| strong | pushing into the outer zone, midpoint holding between pushes |
| resting | pushed earlier, now pulled back, midpoint still holding |
| outside | price or the 9 SMA is beyond the band now |
| weak | on that side with little or no push behind it |
| new | just crossed, nothing proven |
| choppy | pushes are not holding |
| turning | price closed across the midpoint, the 9 SMA has not |

**Fit (Book and Ticker), out of 4:** a timeframe on the position's side counts 1 if
strong, resting or outside, else 0.5. A timeframe on the other side counts 0, or
0.5 if weak. ✅ 3 or more, ⚠️ 2 to 2.5, ❌ below 2. Fit describes the chart; it is not
an entry signal (no edge in the Dec 2026 backtests).

## 1. Book

```markdown
**<which positions mismatch, what has no stop>**
<date, time>

| Position | 1m | 5m | 30m | 4h | Fit | Stop | Wrong if it closes | Do |
|---|---|---|---|---|---|---|---|---|
| ABC short 10 | ↑ weak | ↓ new | ↓ resting | ↓ strong | ✅ 3 | none | above 52.10 | Set stop |

**Changed since <time>:** <flips, closed or new positions, or "nothing">
```

## 2. Ticker

```markdown
**<TICKER> <side>: <fit>. <hold / exit / no position>**
<date, time>, <price>, <position and P&L if held>

| Timeframe | 9 SMA vs midpoint | Pushes (outside band) | My read |
|---|---|---|---|
| 1m | ↑ 51.20 vs 51.05 | 2 (0) | **Resting:** <one short clause> |
(5m, 30m, 4h)

| Helps you | Hurts you | Wrong if it closes | Stop |
|---|---|---|---|
```

With no position, the headline drops fit and side, and the last table reads
`Turns up if | Turns down if | Nearest support | Nearest resistance`.

## 3. Ideas

```markdown
**<what can be entered now, or "Nothing to enter now. <X> is closest.">**
<date, time>

| Pick | 1m | 5m | 30m | 4h | Trigger | Needs |
|---|---|---|---|---|---|---|
| 1. ABC long 51.20 | ↓ outside | ↑ resting | ↑ strong | ↑ strong | not yet | 1m re-entry |

| Pick | Macro | Sector | News | Chart pays | Boss |
|---|---|---|---|---|---|
| ABC long | For | Pass | Clear | 1.8x | Approve |

`ABC,DEF`
```

`Trigger` is which one fired and when, `not yet`, or `expired`. `Needs` is the one
thing still missing. `Chart pays` is reward to risk at the first target.

**Ticket - only for a boss APPROVE or RESIZE, one per pick:**

```markdown
| Order | Shares | Limit | Stop | Target 1 | Target 2 | Risk | Out by |
|---|---|---|---|---|---|---|---|

**Hypothesis:** <one sentence>. **Also wrong if:** <non-price falsifier>
**Place it only if:** <conditions>
```

For an option the `Shares` column becomes `Contracts`, and Stop is the level of the
underlying. Nothing is ever placed by an agent.

## 4. Sectors

```markdown
**<best groups, in order>**
<date, time>

| Rank | ETF | Group | vs SPY, 1 month | vs 20-day avg | Status |
|---|---|---|---|---|---|

**Skip:** <groups>

`ETF1,ETF2`
```

Status is `Go`, `Wait` (passes but stretched) or `Close` (does not pass yet).

## 5. Day

```markdown
**<number of theses, which ones are already held>**
<date, time>

| Thesis | Now | Target | By | Wrong if it closes | Odds | Why | Best case against |
|---|---|---|---|---|---|---|---|
```

```markdown
**<closed P&L, team score today>**
<date>

| Closed | P&L |
|---|---|

| Team call | Odds given | Result |
|---|---|---|

**No stop overnight:** <names or "none">
**One question:** <the single most useful journal question>
```
