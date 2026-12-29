import sys;sys.path.insert(0,'/home/user/t3/scripts')
from intraday import *
def run(tf,syms):
    from multiprocessing import Pool
    with Pool(4) as p: return pd.concat(p.starmap(run1,[(tf,[x]) for x in syms]),ignore_index=True)
def run1(tf,syms):
    st=5 if tf=='5minute' else 1;T=[]
    for s in syms:
        d=full(bars(s,tf),tf)
        dd=pd.read_parquet(f'pq/{s}_day.parquet');dd.index=pd.to_datetime(dd.ts).dt.date;pc=dd.close.shift()
        atr=pd.concat([dd.high-dd.low,(dd.high-pc).abs(),(dd.low-pc).abs()],axis=1).max(axis=1).rolling(14).mean().shift()
        al=list(dd.index)
        b5=full(bars(s,'5minute'),'5minute');ov=b5[b5.m==570].set_index('day').volume;rv=ov/ov.rolling(14,min_periods=14).mean().shift()
        for day,x in d.groupby('day'):
            if day not in rv.index or np.isnan(rv[day]): continue
            a=atr.get(day,np.nan)
            if np.isnan(a): a=atr.iloc[-1] if day>al[-1] else np.nan
            v=x[['open','high','low','close','m']].values;k=5//st;o0,h0,l0,c0=v[0,0],v[:k,1].max(),v[:k,2].min(),v[k-1,3]
            if np.isnan(a) or a<.5 or o0<5 or c0==o0: continue
            sg=1 if c0>o0 else -1;lv=h0 if sg>0 else l0;R=.1*a;out={}
            for mode in('pess','opt'):
                ent=None
                for i in range(k,len(v)):
                    o,h,l,c,_=v[i]
                    if ent is None:
                        if (h>=lv if sg>0 else l<=lv):
                            ent=max(lv,o) if sg>0 else min(lv,o);sp=ent-sg*R
                            hit=(l<=sp if sg>0 else h>=sp) if mode=='pess' else (c<=sp if sg>0 else c>=sp)
                            if hit: ex=sp;break
                        continue
                    if (l<=sp if sg>0 else h>=sp): ex=min(sp,o) if sg>0 else max(sp,o);break
                else: ex=v[-1,3]
                if ent is None: break
                out[mode]=sg*(ex-ent)/R
            if out: T.append((s,day,sg,rv[day],out['pess'],out['opt'],R/ent*1e4))
    return pd.DataFrame(T,columns='s day sg rv pess opt stopbps'.split())
def rep(T,lab,modes=('pess','opt')):
    T=T.copy();T['cost']=10/T.stopbps;ds=sorted(T.day.unique());mid=ds[len(ds)//2]
    top=T[T.rv>=1].copy();top=top[top.groupby('day').rv.rank(ascending=False)<=10]
    for l,y in(('all signals',T),('rel vol>=1, top 10/day',top),('rel vol>=2',T[T.rv>=2]),('top10 long',top[top.sg>0]),('top10 short',top[top.sg<0])):
        for m in modes:
            g=y.groupby('day')[m].mean();print(f'  {lab} {l:24s}{m:5s} n {len(y):5d} days {len(g):3d} avg {y[m].mean():6.3f}R day-t {t(g):5.2f} | h1 {y[y.day<mid][m].mean():6.3f} h2 {y[y.day>=mid][m].mean():6.3f} | win {(y[m]>0).mean():.2f} | cost of 10bps {y.cost.mean():.2f}R net {(y[m]-y.cost).mean():6.3f}R | median stop {y.stopbps.median():.0f}bps')
if __name__=='__main__':
    only=sys.argv[1] if len(sys.argv)>1 else 'both'
    new=sorted({os.path.basename(f)[:-11] for f in glob.glob('pq/*_5m.parquet')});stk=[s for s in saved if s not in ETF]
    if only!='1m': print('== B3 ORB 5-min bars, names',len(new)+len(stk));rep(run('5minute',new+stk),'5m')
    one=[s for s in new if os.path.exists(f'pq/{s}_1m.parquet')]
    X=run('minute',one+stk);X.to_csv('out/orb_1m_trades.csv',index=False);print('== 1-min bars, names',len(one)+len(stk));rep(X,'1m');rep(X[X.s.isin(one)],'1m volatile40')
