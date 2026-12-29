# reads saved broker replies; salvages every COMPLETE symbol from cut files (the last, cut symbol is dropped)
import json,sys,pandas as pd,os,re
out='/home/user/t3/pq';os.makedirs(out,exist_ok=True)
tag=sys.argv[1];dec=json.JSONDecoder();n=0
for f in sys.argv[2:]:
    s=open(f).read();pos=[m.start() for m in re.finditer(r'\{"symbol":"',s)];ok=[]
    for p in pos:
        try: r,_=dec.raw_decode(s,p)
        except json.JSONDecodeError: print('CUT',s[p+11:p+17]);continue
        b=pd.DataFrame(r['bars'])
        if b.empty: print('empty',r['symbol']);continue
        if 'interpolated' in b: b=b[b.interpolated.fillna(False)!=True]
        if b.empty: continue
        o=pd.DataFrame({'ts':pd.to_datetime(b.begins_at,utc=True),**{k:pd.to_numeric(b[k+'_price']) for k in('open','high','low','close')},'volume':b.volume})
        q=f"{out}/{r['symbol']}_{tag}.parquet"
        if os.path.exists(q): o=pd.concat([pd.read_parquet(q),o]).drop_duplicates('ts',keep='last').sort_values('ts')
        o.to_parquet(q);ok.append(r['symbol'])
    print(len(ok),*ok)
