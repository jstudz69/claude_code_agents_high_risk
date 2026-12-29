import pandas as pd,glob,os
for f in sorted(glob.glob('/home/user/t3/pq/*_day.parquet')):
    d=pd.read_parquet(f).reset_index(drop=True);r=d.close.pct_change()
    for i in r[(r.abs()>.4)].index:
        a=d.iloc[i-1];b=d.iloc[i];dv=d.close*d.volume
        if dv.iloc[max(0,i-20):i].mean()>5e6: print(os.path.basename(f)[:-12],str(b.ts)[:10],round(a.close,2),'->',round(b.open,2),round(b.close,2),'vol x',round(b.volume/max(1,d.volume.iloc[max(0,i-20):i].mean()),1), 'next',round(d.close.iloc[min(i+1,len(d)-1)],2))
