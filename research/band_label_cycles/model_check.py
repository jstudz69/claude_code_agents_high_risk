#!/usr/bin/env python3
"""Upper bound check: boosted trees given the word, leg history, larger timeframes and time of day.
Fit on the early period, scored on the later one. Targets: push before flip, flip within 12 bars, and price
moving the label's way over 12 bars. Needs scikit-learn. Usage: python3 model_check.py PANEL_DIR"""
import sys
import features as F, pandas as pd, numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier as GB
from sklearn.metrics import log_loss, brier_score_loss, roc_auc_score
pd.set_option('display.width',250)
HI={'1m':('5m','30m'),'5m':('30m','4h'),'30m':('4h',),'4h':()}
for tf in ['1m','5m','30m']:
    d=F.load(sys.argv[1],tf); print('\n=====',tf)
    d['tod']=d.minute
    for hi in HI[tf]:
        d[f'agree_{hi}']=(d.side*d[f'side_{hi}']).fillna(0)
        d[f'firm_{hi}']=d[f'word_{hi}'].isin(F.FIRM)*1
        d[f'hw_{hi}']=d[f'word_{hi}'].fillna(-1)
    d['flip12']=np.where(d.to_flip.isna(),np.nan,(d.to_flip<=12)*1.0)
    d['up12']=(d.f12>0)*1.0; d.loc[d.f12.isna(),'up12']=np.nan
    d['with12']=((d.side*d.f12)>0)*1.0; d.loc[d.f12.isna(),'with12']=np.nan
    base=['word']; hist=['word','prev','prev2','age','leg_bars','pushes']; 
    htf=hist+[c for hi in HI[tf] for c in (f'agree_{hi}',f'hw_{hi}',f'legbars_{hi}')]
    allf=htf+['tod']
    for target,sel in [('push_first',~d.word.isin(F.PUSH)),('flip12',d.word>=0),('with12',d.word>=0)]:
        q=d[sel&d[target].notna()]
        # sample every bar but thin to reduce autocorr: arrivals + every 3rd bar
        q=q[(q.arrive)|(q.age%3==0)]
        tr,te=q[q.split=='disc'],q[q.split=='hold']
        p0=tr[target].mean(); b0=brier_score_loss(te[target],np.full(len(te),p0))
        res=[]
        for name,fs in [('word only',base),('+ history in leg',hist),('+ larger timeframes',htf),('+ time of day',allf)]:
            m=GB(max_iter=150,learning_rate=0.08,max_leaf_nodes=15,min_samples_leaf=200,categorical_features=[f in('word','prev','prev2') or f.startswith('hw_') for f in fs]).fit(tr[fs].assign(**{c:tr[c]+1 for c in fs if c in('prev','prev2') or c.startswith('hw_')}),tr[target])
            p=m.predict_proba(te[fs].assign(**{c:te[c]+1 for c in fs if c in('prev','prev2') or c.startswith('hw_')}))[:,1]
            res.append((name,round(1-brier_score_loss(te[target],p)/b0,4),round(roc_auc_score(te[target],p),3)))
        print(target,'base rate',round(p0,3),'n test',len(te),' skill(Brier vs base), AUC:',res)
