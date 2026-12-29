import pandas as pd,glob,os
rows=[]
for f in sorted(glob.glob('/home/user/t3/pq/*_day.parquet')):
    d=pd.read_parquet(f);r=d.close.pct_change();on=d.open/d.close.shift()-1
    rows.append((os.path.basename(f)[:-12],len(d),str(d.ts.iloc[0])[:10],str(d.ts.iloc[-1])[:10],r.max(),r.min(),(d.volume==0).sum(),(d.low>d[['open','close']].min(axis=1)+1e-6).sum(),(r==0).mean(),d.ts.diff().dt.days.max()))
q=pd.DataFrame(rows,columns='s n first last maxr minr vol0 badlow zero gap'.split())
q.to_csv('/home/user/t3/qc.csv',index=False)
print(len(q),q['last'].value_counts().to_dict())
print(q[(q['first']>'2008-01-02')].to_string())
print(q[(q.maxr>.6)|(q.minr<-.5)|(q.vol0>0)|(q.zero>.05)|(q.badlow>3)|(q.gap>7)].to_string())
