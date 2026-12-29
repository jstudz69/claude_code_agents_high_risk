# second, plain-loop derivation of headline numbers (shares no code with daily.py)
import pandas as pd,statistics as S,math
def rd(s): d=pd.read_parquet(f'/home/user/t3/pq/{s}_day.parquet');return [(str(a)[:10],o,c,v) for a,o,c,v in zip(d.ts,d.open,d.close,d.volume) if v>0]
T=lambda x:S.mean(x)/S.stdev(x)*math.sqrt(len(x))
q=rd('QQQ');tr=[]
for i in range(1,len(q)-3):
    if q[i][0][:7]!=q[i+1][0][:7]: tr.append(q[i+3][2]/q[i-1][2]-1)
print('A1 QQQ price-only 4-day trades',len(tr),round(S.mean(tr)*1e4,1),'t',round(T(tr),2))
w=rd('IWM');on=[w[i][1]/w[i-1][2]-1 for i in range(1,len(w)) if w[i][0]>='2019'];idr=[w[i][2]/w[i][1]-1 for i in range(1,len(w)) if w[i][0]>='2019']
print('A2 IWM 2019+ overnight price-only',round(S.mean(on)*1e4,2),'t',round(T(on),2),'intraday',round(S.mean(idr)*1e4,2))
# A3 one month by hand: signal 2024-05-31, held 2024-06-03 open to 2024-07-01 open
import glob,os
E='SPY QQQ IWM DIA MDY XLK XLF XLV XLE XLI XLY XLP XLU XLB XLRE XLC SMH IGV XBI KRE XHB ITB XOP XRT XME IBB KBE ITA IYT GDX OIH TAN'.split();L=[]
for f in glob.glob('/home/user/t3/pq/*_day.parquet'):
    s=os.path.basename(f)[:-12]
    if s in E: continue
    b=rd(s);d=[x[0] for x in b]
    if '2024-05-31' not in d: continue
    i=d.index('2024-05-31')
    if i<251 or b[i][2]<5 or S.mean(x[2]*x[3] for x in b[i-19:i+1])<2e7: continue
    L.append((b[i][2]/max(x[2] for x in b[i-251:i+1]),b[d.index('2024-07-01')][1]/b[d.index('2024-06-03')][1]-1))
L.sort();k=len(L)-int(len(L)*.8);print('A3 2024-05-31 n',len(L),'top',round(S.mean(x[1] for x in L[-k:]),5),'uni',round(S.mean(x[1] for x in L),5))
