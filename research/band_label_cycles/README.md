# Band label cycles

How the one-word Prime Bands labels (strong, resting, outside, easing, new, choppy, turning, weak) follow one
another, and whether they forecast anything. Research only: no broker calls, no verdicts.

```
cd research/band_label_cycles
python3 build_panel.py --bars BARS_DIR --out PANEL_DIR        # label every bar on 1m, 5m, 30m, 4h
python3 analysis.py    --panel PANEL_DIR --out TABLES_DIR     # shares, what follows what, push or flip, price
python3 null_model.py  --bars BARS_DIR --tf 5m --out null_5m.csv   # same odds on coin-toss price paths?
python3 build_odds.py  --panel PANEL_DIR --out ../../tools/band_label_odds.json --tables TABLES_DIR
```
Needs numpy, pandas, pyarrow. Bars: the store from the Prime Bands backtest (28 symbols; 1m 2026-11-16 to 12-28,
5m 2026-02-23 to 12-28, hour bars from 2025-12-22). The label rule is in `tools/band_labels.py`; it matches the
`--table` reads bar for bar (1,600 random bars checked).

## Results (2026-12-30)

- **The cycle is the same on every timeframe**, counted in bars. A leg (9 SMA on one side) lasts a median of about
  40 bars; 40% of legs never push into the zone. `turning` lasts 2 bars and ends in a flip about half the time;
  `strong` lasts 2 bars and becomes `resting` (47%) or `outside` (40%).
- **Label odds hold out of sample.** Counted on the early period and checked on the later one: 461 cells, average
  gap 1.4 points, 97% within 5 points. Knowing the word, the previous word and the time in the word explains a third
  of the uncertainty in "will the 9 SMA flip within 12 bars".
- **The same odds appear on coin-toss prices** (each bar's direction randomised, sizes kept): every figure within
  about 3 points of the real one. The cycle is a property of the rule.
- **Price: nothing.** Forward returns in the direction of the label, by word, on arrival or on every bar, at 6 and
  24 bars: no cell is significant in both periods beyond about 2 bps. A model given the word, history, the larger
  timeframes and the time of day scores no better than a coin toss on direction.
- **Larger timeframes add nothing** to a smaller timeframe's label odds. The next timeframe down does.

## Limits

28 large liquid names, one year, mostly a rising market. 1m has 28 sessions and 4h has about 21,000 bars, so their
own cells are thin and often fall back to the all-timeframe figure. Labels use closed bars; the human's live table
shows the forming bar. The word rule is Claude's choice (2026-12-30), not a rule the human wrote.
