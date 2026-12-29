import pandas as pd,numpy as np,glob,os
P='/home/user/t3/pq/';HO=pd.Timestamp('2019-01-01')
def load(s,tag='day'):
    d=pd.read_parquet(f'{P}{s}_{tag}.parquet');d.index=pd.to_datetime(d.ts).dt.tz_localize(None);d=d[(d.volume>0)&(d.close>0)&(d.open>0)]
    return d.drop(columns='ts')
def t(x): x=pd.Series(x).dropna(); return x.mean()/x.std()*np.sqrt(len(x)) if len(x)>2 else np.nan
pr=lambda *a:print(*a)
IDX=['SPY','QQQ','IWM','DIA','MDY']
R={};ON={};ID={}
for s in IDX:
    d=load(s);a=load(s,'all');off=(d.close-a.close).reindex(d.index).ffill();div=(-off.diff()).fillna(0) # offset shrinks when a dividend is paid
    div[(div.abs()<.01)]=0
    R[s]=(d.close+div)/d.close.shift()-1;ON[s]=(d.open+div)/d.close.shift()-1;ID[s]=d.close/d.open-1
    y=div.groupby(div.index.year).sum()/d.close.groupby(d.index.year).mean()
    pr(s,'div yield % by yr',(y*100).round(2).to_dict() if s=='SPY' else round(y.mean()*100,2), 'neg divs',(div<0).sum())
R,ON,ID=[pd.DataFrame(x).dropna(how='all') for x in(R,ON,ID)]
pr('\n== A1 turn of month (bps/day)')
ix=R.index;m=pd.Series(ix.to_period('M'),ix);pos=m.groupby(m).cumcount();rev=m.groupby(m).cumcount(ascending=False)
W=((rev==0)|(pos<=2))
W[(m==m.iloc[0])&(pos<=2)]=False
last=m==m.iloc[-1];W[last&(rev==0)]=False   # Dec 24 2026 is not a month end
wid=(m.where(pos>2,m-1)).astype(str)
def tom(x,lab):
    a=x[W];b=x[~W];tr=(1+a).groupby(wid[W]).prod()-1
    se=np.sqrt(a.var()/a.count()+b.var()/b.count())
    pr(f'{lab:22s} n_months {len(tr)} in-window {a.mean()*1e4:6.1f} other {b.mean()*1e4:5.1f} diff t {(a.mean()-b.mean())/se:5.2f} | per 4-day trade {tr.mean()*1e4:6.1f} t {t(tr):5.2f} net2 {tr.mean()*1e4-2:6.1f} net5 {tr.mean()*1e4-5:6.1f} win {np.mean(tr>0):.2f} | excess over 4 avg days {(tr.mean()-4*x.mean())*1e4:.1f}')
for s in IDX:
    for lab,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None))): 
        x=R[s].loc[k].dropna();tom(x,s+' '+lab)
ew=R.mean(axis=1)
for a,b in((2008,2010),(2011,2014),(2015,2018),(2019,2022),(2023,2026)): tom(ew.loc[str(a):str(b)],f'EW5 {a}-{b}')
pr('\n== A2 overnight vs intraday (bps/day)')
for s in IDX:
    for lab,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None))):
        o=ON[s].loc[k].dropna();i=ID[s].loc[k].dropna();c=R[s].loc[k].dropna();f=lambda x:((1+x).prod()**(252/len(x))-1)*100
        pr(f'{s} {lab:6s} n {len(o)} overnight {o.mean()*1e4:5.2f} t {t(o):5.2f} | intraday {i.mean()*1e4:5.2f} t {t(i):5.2f} | diff t {t(o-i.reindex(o.index)):5.2f} | CAGR hold {f(c):5.1f} overnight gross {f(o):5.1f} net2 {f(o-2e-4):5.1f} net5 {f(o-5e-4):6.1f} intraday {f(i):5.1f}')
# ---------- stocks
E=set(IDX)|set('XLK XLF XLV XLE XLI XLY XLP XLU XLB XLRE XLC SMH IGV XBI KRE XHB ITB XOP XRT XME IBB KBE ITA IYT GDX OIH TAN'.split())
sy=[os.path.basename(f)[:-12] for f in sorted(glob.glob(P+'*_day.parquet'))];st=[s for s in sy if s not in E]
D={s:load(s) for s in st};D['FIS']=D['FIS'].loc['2008-07-07':]
cal=R.index
C=pd.DataFrame({s:d.close for s,d in D.items()}).reindex(cal);O=pd.DataFrame({s:d.open for s,d in D.items()}).reindex(cal);V=pd.DataFrame({s:d.close*d.volume for s,d in D.items()}).reindex(cal)
ret=C.pct_change(fill_method=None);DV=V.rolling(20,min_periods=20).mean()
ok=(DV>=2e7)&(C>=5)&(C.notna().rolling(252).sum()>=250)
me=[g.iloc[-1] for _,g in pd.Series(cal,cal).groupby(cal.to_period('M'))][:-1]
nx=[cal[cal.get_loc(x)+1] for x in me]
OO=O.loc[nx];fwd=OO.shift(-1)/OO-1;fwd.index=me;fwd=fwd.iloc[:-1]
pr('\nstocks',len(st),'eligible per month: first/median/last',[int(ok.loc[me].sum(axis=1).iloc[i]) for i in(13,110,-1)])
def port(sig,name,claim):
    w={};to={};prev=None
    for d in fwd.index:
        e=ok.loc[d]&sig.loc[d].notna()&fwd.loc[d].notna()
        if e.sum()<50: continue
        r=sig.loc[d][e].rank(pct=True);f=fwd.loc[d][e];T=set(r[r>.8].index);B=r[r<=.2].index
        w[d]=(f[list(T)].mean(),f[B].mean(),f.mean());to[d]=1-len(T&prev)/len(T) if prev else 1;prev=T
    x=pd.DataFrame(w,index=['top','bot','uni']).T;to=pd.Series(to);x['ex']=x.top-x.uni;x['net']=x.ex-to*1e-3;x['tb']=x.top-x.bot
    pr(f'== {name} | claim: {claim} | top-fifth turnover/month {to.mean():.2f}')
    for lab,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None)),('2009-13',slice('2009','2013')),('2014-18',slice('2014','2018')),('2019-22',slice('2019','2022')),('2023-26',slice('2023','2026'))):
        y=x.loc[k];pr(f'  {lab:8s} months {len(y)} top {y.top.mean()*100:5.2f}% uni {y.uni.mean()*100:5.2f}% bot {y.bot.mean()*100:5.2f}% | excess {y.ex.mean()*1e4:6.1f}bps t {t(y.ex):5.2f} net10 {y.net.mean()*1e4:6.1f} | top-bot {y.tb.mean()*1e4:6.1f} t {t(y.tb):5.2f} | win mo {np.mean(y.ex>0):.2f} worst {y.top.min()*100:.0f}%')
    x.to_csv(f'/home/user/t3/out/{name}.csv');return x
port(C/C.rolling(252,min_periods=250).max(),'A3_52wk_high','top outperforms')
port(ret.rolling(21,min_periods=21).max(),'A4_lottery','top UNDERperforms')
# ---------- A5
et=[s for s in sy if s in E and s not in IDX];X={s:load(s) for s in et}
c=pd.DataFrame({s:d.close for s,d in X.items()}).reindex(cal);o=pd.DataFrame({s:d.open for s,d in X.items()}).reindex(cal)
sma=c.rolling(200).mean();oo=o.loc[nx];f=oo.shift(-1)/oo-1;f.index=me;f=f.iloc[:-1]
pr('\n== A5 industry trend (price only, no dividends, cash earns 0)')
rows=[];pw=None;pt=None
for d in f.index:
    e=sma.loc[d].notna()&f.loc[d].notna()
    if e.sum()<15: continue
    up=(c.loc[d]>sma.loc[d])&e;w=up[e]/e.sum();mo=(c.loc[d]/c.shift(126).loc[d]-1)[e];top=mo.nlargest(3).index;w3=pd.Series(1/3,top)
    tw=1 if pw is None else w.sub(pw,fill_value=0).abs().sum()/2;t3=1 if pt is None else w3.sub(pt,fill_value=0).abs().sum()/2;pw,pt=w,w3
    rows.append((d,(w*f.loc[d][e]).sum(),f.loc[d][top].mean(),f.loc[d][e].mean(),up.sum()/e.sum(),tw,t3))
q=pd.DataFrame(rows,columns='d trend top3 hold inv to t3'.split()).set_index('d');q.to_csv('out/A5_industry_trend.csv')
dd=lambda x:((1+x).cumprod()/(1+x).cumprod().cummax()-1).min()*100
for lab,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None)),('2019-22',slice('2019','2022')),('2023-26',slice('2023','2026'))):
    y=q.loc[k];n=len(y);cg=lambda x:((1+x).prod()**(12/n)-1)*100;sh=lambda x:x.mean()/x.std()*12**.5
    beta=np.cov(y.trend,y.hold)[0,1]/y.hold.var();al=y.trend-beta*y.hold
    pr(f'  {lab:8s} m {n} | trend CAGR {cg(y.trend-y.to*5e-4):5.1f} Sh {sh(y.trend):.2f} DD {dd(y.trend):.0f} inv {y.inv.mean():.2f} | top3 CAGR {cg(y.top3-y.t3*5e-4):5.1f} Sh {sh(y.top3):.2f} DD {dd(y.top3):.0f} | hold CAGR {cg(y.hold):5.1f} Sh {sh(y.hold):.2f} DD {dd(y.hold):.0f} | trend-hold t {t(y.trend-y.hold):.2f} top3-hold {((y.top3-y.hold).mean()*1e4):.0f}bps/mo t {t(y.top3-y.hold):.2f} | trend beta {beta:.2f} alpha {al.mean()*1e4:.0f}bps/mo t {t(al):.2f}')
# ---------- A6
pr('\n== A6 gaps >=4%, open to close in the gap direction (bps); average per day first')
g=O/C.shift()-1;i=C/O-1;el=(DV.shift()>=2e7)&(C.shift()>=5)
i=i.where((g.abs()<.6))
mk=ID.SPY.reindex(cal)
for lab,mask in(('gap up 4%+',g>=.04),('gap down 4%+',g<=-.04),('gap up 8%+',g>=.08),('gap down 8%+',g<=-.08)):
    sg=1 if 'up' in lab else -1;z=(i*sg).where(mask&el)
    solo=mask.sum(axis=1)
    for l2,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None)),('2023-26',slice('2023','2026'))):
        y=z.loc[k];dm=y.mean(axis=1).dropna();ex=(dm-sg*mk.reindex(dm.index));n=y.notna().sum().sum()
        pr(f'  {lab:13s}{l2:8s} n {n:5d} days {len(dm):4d} | go: pooled {np.nanmean(y.values)*1e4:6.1f} day-avg {dm.mean()*1e4:6.1f} t {t(dm):5.2f} net10 {dm.mean()*1e4-10:6.1f} vs SPY t {t(ex):5.2f} | fade net10 {-dm.mean()*1e4-10:6.1f} | win {np.nanmean((y.values>0)[y.notna().values]):.2f}')
