"""Turn saved Robinhood get_equity_historicals replies (JSON files) into one parquet.
usage: load_bars.py <month|day> <out.parquet> <reply.txt> [...]"""
import json, sys
import pandas as pd
iv, out, files = sys.argv[1], sys.argv[2], sys.argv[3:]
rows = []
def results(f):
    """All symbols in a reply. A reply cut at about 8 MB still yields its complete symbols; the partial last one is dropped."""
    s = open(f).read(); dec = json.JSONDecoder(); p = s.find('{"symbol"')
    while p >= 0:
        try: r, e = dec.raw_decode(s, p)
        except json.JSONDecodeError: print("cut reply, partial symbol dropped:", f[-12:]); return
        yield r
        p = e + 1 if s[e:e + 1] == "," else -1
for f in files:
    for r in results(f):
        if r["interval"] != iv or r["bounds"] != "regular": continue
        for b in r["bars"]:
            if b.get("interpolated") or not b["volume"]: continue
            rows.append((r["symbol"], b["begins_at"][:10], float(b["open_price"]), float(b["high_price"]),
                         float(b["low_price"]), float(b["close_price"]), float(b["volume"])))
x = pd.DataFrame(rows, columns="symbol date open high low close volume".split())
x["date"] = pd.to_datetime(x["date"])
x = x[(x.close > 0) & (x.open > 0)]          # negative prices = the broken "all" adjustment
x = x.drop_duplicates(["symbol", "date"]).sort_values(["symbol", "date"])
x.to_parquet(out)
print(len(x), "bars", x.symbol.nunique(), "symbols", x.date.min().date(), x.date.max().date())
