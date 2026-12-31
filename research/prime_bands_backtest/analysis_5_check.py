"""Checks behind analysis_5.md: plain-loop rebuild of the 60m hold and the r2 exit from raw bars, robustness of the long r2 exit,
and the post-hoc R contrasts. Research only."""
import sys; sys.path.insert(0,'/home/user/claude_code_agents_high_risk/research/prime_bands_backtest')
import numpy as np,pandas as pd,pb_stats as ps
import analysis_5 as a
def resid(s,tf):
    fn={'1m':'minute','5m':'5minute'}[tf]; mins=int(tf[0]); out=[]
    for sym,g in s.groupby('symbol'):
        b=pd.read_parquet(f'/home/user/pb_data/bars/{sym}_{fn}.parquet')
        t=pd.DatetimeIndex(b.ts_utc).tz_convert('America/New_York'); b['t']=t; b=b.sort_values('t')
        m=t.hour*60+t.minute; b=b[(m>=240)&(m<1200)]
        tv=b.t.dt.tz_localize(None).to_numpy('datetime64[s]').astype('int64')//60
        O,H,L,C=[b[k].to_numpy() for k in('open','high','low','close')]
        for i,r in g.iterrows():
            et=int(pd.Timestamp(r.entry_ts_utc).tz_localize('UTC').tz_convert('America/New_York').tz_localize(None).timestamp()//60) if pd.Timestamp(r.entry_ts_utc).tz is None else int(pd.Timestamp(r.entry_ts_utc).tz_convert('America/New_York').tz_localize(None).timestamp()//60)
            k=np.searchsorted(tv,et); day=et//1440*1440; cap=day+(775 if r.early_close else 955); d=r.direction; e=O[k]
            def upto(lim):
                j=np.searchsorted(tv,lim-mins,side='right')-1; return j
            r60=d*(C[upto(min(et+60,cap))]/e-1)*1e4
            risk=d*(e-r.entry_stop_price)/e*1e4
            r2=np.nan
            if risk>=2:
                st=r.entry_stop_price; tg=e+2*(e-st); r2=None
                for j in range(k,upto(cap)+1):
                    if (d>0 and L[j]<=st) or (d<0 and H[j]>=st):
                        p=O[j] if (O[j]-st)*d<0 else st; r2=d*(p/e-1)*1e4;break
                    if (d>0 and H[j]>=tg) or (d<0 and L[j]<=tg):
                        p=O[j] if (O[j]-tg)*d>=0 else tg; r2=d*(p/e-1)*1e4;break
                if r2 is None: r2=d*(C[upto(cap)]/e-1)*1e4
            out.append((i,tv[k]==et,r60,r2))
    return pd.DataFrame(out,columns=['i','ok','r60','r2']).set_index('i')
for tf in('1m','5m'):
    s=ps.load('setup',tf); st=a.add_drift(s)[s.is_strategy]
    z=resid(st,tf).reindex(st.index)
    print(tf,'entry bar found',z.ok.mean(),'60m max diff',(z.r60-st.ret_60m).abs().max(),'n>0.01',((z.r60-st.ret_60m).abs()>.01).sum(),'r2 max diff',(z.r2-st.ret_r2).abs().max(),((z.r2-st.ret_r2).abs()>.01).sum(), 'nan mismatch',(z.r2.isna()!=st.ret_r2.isna()).sum())
    L=st[(st.direction>0)&st.ret_r2.notna()].copy(); L['n2']=L.ret_r2-2; L['mon']=L.date.str[:7]
    for lab,q in(('all',L),('rth',L[L.session!='pre']),('pre',L[L.session=='pre']),('clean',L[L.clean_60m&L.clean_240m&~L.trunc5m_recent]),('first',L[L.first_today==1])):
        for sp in('discovery','holdout'):
            v=q[q.split==sp]; m=ps._boot([(v.n2.to_numpy(),v.date.to_numpy())]); dd=v.groupby('date').n2.sum()
            print(' r2 long',lab,sp,len(v),v.date.nunique(),'net2 %.1f [%.1f,%.1f] p %.2f'%m,'drop5best %.1f'%v.n2[~v.date.isin(dd.nlargest(5).index)].mean(),'vs trend %.1f'%(v.xt_r2.mean()),'dropMU %.1f'%v.n2[v.symbol!='MU'].mean())
    print(L.groupby('mon').n2.agg(['size','mean','sum']).round(1).T.to_string())
    # one position per symbol+direction
    st2=st.sort_values('event_t'); print('entry on pre share',(st.session=='pre').mean(), 'median R', st.groupby('split').entry_risk_bps.median().to_dict(), 'live/closed strategy overlap', ((s.agree_state=='both_with')&(s.agree_state_live=='both_with')).sum()/(s.agree_state=='both_with').sum())
    print('dates in sample',{k:len([x for x in ps.split_dates(tf)[1] if (x>=ps.split_dates(tf)[0])==(k=='h')]) for k in 'dh'}, st.date.min(), st.date.max())
    print('clean share',st.groupby('split').clean_240m.mean().to_dict())

# post hoc: is +1R / +2R reached more often with agreement than without?
o = []
for tf in ("1m", "5m"):
    s = ps.load("setup", tf); g = s.agree_state; r = s.session != "pre"
    o.append(ps.contrast_table(s, {"with vs against": (g == "both_with", g == "both_against"), "with vs mixed": (g == "both_with", g == "mixed"),
        "rth with vs against": (r & (g == "both_with"), r & (g == "both_against")), "rth with vs mixed": (r & (g == "both_with"), r & (g == "mixed"))},
        ["r_reached_1", "r_reached_2", "R_r2", "R_mid_epi", "R_band"]).assign(tf=tf))
pd.concat(o).to_csv(a.OUT.rstrip("/") + "/5_posthoc_r_contrasts.csv", index=False)
