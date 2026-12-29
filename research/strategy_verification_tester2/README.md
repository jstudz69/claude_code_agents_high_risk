# Second tester: high-turnover momentum and exit rules

1. Universe: Robinhood `preview_scan`, stocks with market cap >= $2B, every sector except Financial Services. It returns 200 rows sorted by price, so page
   with a "Last < x" filter. Save `symbol,name,sector,mcap,shares,last` as `universe.csv`.
2. Bars: `get_equity_historicals`, `adjustment_type` split (never `all`).
   - Monthly, from 2006-01, up to 75 symbols a call.
   - Daily, about 13 symbols a call back to 2012: replies are cut at about 8 MB. `load_bars.py` keeps the complete symbols of a cut reply.
3. `python3 load_bars.py month month.parquet <replies>` and `python3 load_bars.py day day.parquet <replies>`
4. `python3 momentum.py month.parquet universe.csv out/`, `python3 exits.py day.parquet out/`, `python3 test_checks.py` (seconds each; needs pandas, pyarrow)

For a frozen recheck keep the same `universe.csv` and daily symbol list, and only add new bars. Research only; nothing here places orders.
