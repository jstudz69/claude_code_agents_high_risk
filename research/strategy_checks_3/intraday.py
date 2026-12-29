import pandas as pd,numpy as np,glob,os
def t(x): x=pd.Series(x).dropna(); return x.mean()/x.std()*np.sqrt(len(x)) if len(x)>2 else np.nan
ETF='SPY QQQ IWM XLK SMH IGV XLF XLE XLV'.split()
def bars(s,tf):
    f=f'raw/bars/{s}_{tf}.parquet'
    if os.path.exists(f): d=pd.read_parquet(f);ts=pd.to_datetime(d.ts_utc)
    else: d=pd.read_parquet(f'pq/{s}_{"5m" if tf=="5minute" else "1m"}.parquet');ts=pd.to_datetime(d.ts)
    d=d.assign(et=ts.dt.tz_convert('America/New_York'));m=d.et.dt.hour*60+d.et.dt.minute
    d=d[(m>=570)&(m<960)].copy();d['m']=(d.et.dt.hour*60+d.et.dt.minute);d['day']=d.et.dt.date
    return d.sort_values('et')[['day','m','open','high','low','close','volume']].reset_index(drop=True)
def full(d,tf):  # drop days cut short (half days, bad pulls)
    n=d.groupby('day').m.agg(['count','min','max']);step=5 if tf=='5minute' else 1
    g=n[(n['min']==570)&(n['max']==960-step)&(n['count']>=.95*390/step)].index;return d[d.day.isin(g)]
saved=sorted({os.path.basename(f).split('_')[0] for f in glob.glob('raw/bars/*_5minute.parquet')})
if __name__=='__main__':
    B5={s:full(bars(s,'5minute'),'5minute') for s in saved}
    alld=sorted(set().union(*[set(d.day) for d in B5.values()]));mid=alld[len(alld)//2];print('days',len(alld),alld[0],alld[-1],'split',mid)
    print('\n== B1 first half hour -> last half hour (bps per trade, averaged per day)')
    A={}
    for s,d in B5.items():
        raw=bars(s,'5minute');pc=raw.groupby('day').close.last().shift()
        p10=d[d.m==595].set_index('day').close;o=d[d.m==930].set_index('day').open;c=d[d.m==955].set_index('day').close
        A[s]=(np.sign(p10/pc.reindex(p10.index)-1)*(c/o-1))
    A=pd.DataFrame(A).dropna(how='all')
    for lab,g in(('SPY',['SPY']),('QQQ',['QQQ']),('IWM',['IWM']),('9 ETFs',ETF),('19 stocks',[s for s in saved if s not in ETF])):
        x=A[g].mean(axis=1).dropna();a,b=x[x.index<mid],x[x.index>=mid]
        print(f'  {lab:10s} days {len(x)} mean {x.mean()*1e4:6.2f} t {t(x):5.2f} | half1 {a.mean()*1e4:6.2f} half2 {b.mean()*1e4:6.2f} | net2 {x.mean()*1e4-2:6.2f} net5 {x.mean()*1e4-5:6.2f} win {(x>0).mean():.2f}')
    print('\n== B2 VWAP trend (always in after bar 1, flat 16:00)')
    for s in('QQQ','SPY','IWM','SMH','NVDA','TSLA'):
      for tf in('5minute','minute'):
        d=full(bars(s,tf),tf);rows=[]
        for day,x in d.groupby('day'):
            tp=(x.high+x.low+x.close)/3;vw=(tp*x.volume).cumsum()/x.volume.cumsum();sg=np.where(x.close>vw,1,-1)[:-1]
            o=x.open.values;px=np.append(o[1:],x.close.values[-1]);r=px[1:]/px[:-1]-1  # px[i]=price at which the position from bar i's signal starts
            flips=1+(np.diff(sg)!=0).sum();rows.append((day,(sg*r).sum(),flips,x.close.values[-1]/o[0]-1))
        q=pd.DataFrame(rows,columns='day g n hold'.split()).set_index('day');md=mid if tf=='5minute' else q.index[len(q)//2]
        print(f'  {s:5s}{tf:8s} days {len(q)} trades {q.n.sum()} ({q.n.mean():.1f}/day) gross/day {q.g.mean()*1e4:6.1f}bps t {t(q.g):5.2f} | h1 {q.g[q.index<md].mean()*1e4:6.1f} h2 {q.g[q.index>=md].mean()*1e4:6.1f} | total gross {q.g.sum()*100:6.1f}% net2 {(q.g-q.n*2e-4).sum()*100:6.1f}% net5 {(q.g-q.n*5e-4).sum()*100:6.1f}% | open-close hold {q.hold.sum()*100:.1f}%')
