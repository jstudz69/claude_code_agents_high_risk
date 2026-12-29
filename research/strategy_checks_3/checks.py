import re;src=open('/home/user/t3/scripts/daily.py').read()
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(src.split("port(C/C.rolling")[0])
sig=ret.rolling(21,min_periods=21).max()
late={s for s in st if D[s].index[0]>pd.Timestamp('2015-01-01')}|set('GME AMC MARA RIOT MSTR SMCI PLUG ENPH RUN FSLR CVNA TSLA NVDA AMD'.split())
def go(drop,lab):
    rows=[];con={}
    for d in fwd.index:
        e=ok.loc[d]&sig.loc[d].notna()&fwd.loc[d].notna();e&=~pd.Series(e.index.isin(drop),e.index)
        if e.sum()<50: continue
        r=sig.loc[d][e].rank(pct=True);f=fwd.loc[d][e];T=f[r>.8]
        for s,v in T.items(): con[s]=con.get(s,0)+(v-f.mean())/len(T)
        rows.append((T.mean(),T.median(),f.mean(),f.median()))
    x=pd.DataFrame(rows,columns='t tm u um'.split());b=np.cov(x.t,x.u)[0,1]/x.u.var();al=x.t-b*x.u
    c=pd.Series(con).sort_values(ascending=False)
    print(f'{lab:40s} excess {(x.t-x.u).mean()*1e4:6.1f} t {t(x.t-x.u):5.2f} | median-median {(x.tm-x.um).mean()*1e4:6.1f} t {t(x.tm-x.um):5.2f} | beta {b:.2f} alpha {al.mean()*1e4:6.1f} t(naive) {al.mean()/al.std()*len(al)**.5:5.2f} | top names',(c.head(5)/c.sum()).round(2).to_dict())
go([], 'A4 lottery, all');go(late,'A4 without recent listings and known movers')
b=pd.read_parquet('raw/bars/IWM_5minute.parquet');et=b.ts_utc.dt.tz_convert('America/New_York');o5=b[(et.dt.hour==9)&(et.dt.minute==30)].set_index(et[(et.dt.hour==9)&(et.dt.minute==30)].dt.date).open
do=load('IWM').open;do.index=do.index.date;j=pd.concat([do,o5],axis=1,join='inner').dropna();print('IWM daily open vs 09:30 5-min open: days',len(j),'median abs diff bps',((j.iloc[:,0]/j.iloc[:,1]-1).abs()*1e4).median().round(2),'mean bps',((j.iloc[:,0]/j.iloc[:,1]-1)*1e4).mean().round(2))
for a,z in((2008,2012),(2013,2018),(2019,2022),(2023,2026)):
    x=ON.IWM.loc[str(a):str(z)];y=ID.IWM.loc[str(a):str(z)];print('IWM',a,z,'overnight',round(x.mean()*1e4,2),'t',round(t(x),2),'intraday',round(y.mean()*1e4,2),'net2 ann%',round((x.mean()-2e-4)*25200,1),'hold ann%',round(R.IWM.loc[str(a):str(z)].mean()*25200,1))
