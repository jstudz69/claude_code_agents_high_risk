import io,contextlib
src=open('/home/user/t3/scripts/daily.py').read()
with contextlib.redirect_stdout(io.StringIO()): exec(src.split("def port(")[0])
from numpy.lib.stride_tricks import sliding_window_view as sw
def nw(x,L=20):
    x=x.dropna().values;e=x-x.mean();n=len(e);v=(e@e)/n+2*sum((1-k/(L+1))*(e[k:]@e[:-k])/n for k in range(1,L+1));return x.mean()/np.sqrt(v/n)
Cx=C.where(ok);M=ret.rolling(21,min_periods=21).max();M5=ret.rolling(5,min_periods=5).max()
rk=M.where(ok).rank(axis=1,pct=True)
F={'top tenth, jump in last 5':(rk>.9)&(M5>=M-1e-12)&ok,'top tenth, jump 6-21 days ago':(rk>.9)&(M5<M-1e-12)&ok,'jump >=10% in last 5':(M5>=.10)&ok}
W={'d1-5':C.shift(-5)/O.shift(-1)-1,'d6-10':C.shift(-10)/C.shift(-5)-1,'d11-20':C.shift(-20)/C.shift(-10)-1}
u=ret.where(ok.shift(fill_value=False)).mean(axis=1);beta=ret.rolling(252,min_periods=200).cov(u).div(u.rolling(252,min_periods=200).var(),axis=0)
late=[s for s in st if D[s].index[0]>pd.Timestamp('2015-01-01')]+'GME AMC MARA RIOT MSTR SMCI PLUG ENPH RUN FSLR CVNA TSLA NVDA AMD'.split()
for lab,f in F.items():
  for drop in(False,True):
    if drop: f=f.copy();f[late]=False
    print(f"== {lab}{' (without recent listings and known movers)' if drop else ''}: flagged/day {f.sum(axis=1).mean():.1f} stock-days {int(f.values.sum())}")
    for w,r in W.items():
        r=r.where(ok);m=r.mean(axis=1);ex=r.sub(m,axis=0);ab=r-beta.mul(m,axis=0);ln=[]
        for l,k in(('all',slice(None)),('<2019',slice(None,'2018-12-31')),('2019+',slice('2019',None)),('2023+',slice('2023',None))):
            a=ex.where(f).loc[k].mean(axis=1);b=ab.where(f).loc[k].mean(axis=1);ln.append(f'{l} {a.mean()*1e4:6.1f} (t {nw(a):5.2f}) beta-adj {b.mean()*1e4:6.1f} (t {nw(b):5.2f})')
        v=ex.where(f).values;print(f'  {w:6s} lag {np.mean(v[~np.isnan(v)]<0):.2f} of names | '+' | '.join(ln))
# hand check of one flag day with plain lookups
d=[x for x in F['top tenth, jump in last 5'].index if str(x)[:10]=='2024-05-31'][0];g=F['top tenth, jump in last 5'].loc[d];n=list(g[g].index);i=cal.get_loc(d)
print('check',d.date(),n,{s:round(D[s].close.loc[cal[i+5]]/D[s].open.loc[cal[i+1]]-1,4) for s in n[:4]},W['d1-5'].loc[d,n[:4]].round(4).to_dict())
