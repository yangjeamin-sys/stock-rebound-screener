import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import screener as sc
from multiprocessing import Pool
D=pickle.load(open('backtest/data/all.pkl','rb'))
idx,base,data=D["idx"],D["base"],D["data"]
mk=dict(zip(base.code,base.market))
IX={}
for k,v in idx.items():
    IX[k]=pd.DataFrame({"ix5":v.c.pct_change(5)*100,"ixma20":(v.c/v.c.rolling(20).mean()-1)*100,"ix1":v.c.pct_change()*100})
START="2026-02-02"
def outc(f,e,H,tp,sl):
    for i,(h,l) in enumerate(zip(f.h.values[:H],f.l.values[:H])):
        if l<=e*(1-sl): return -1
        if h>=e*(1+tp): return 1
    return 0 if len(f)>=H else 9
def run(code):
    df=data.get(code); out=[]
    if df is None or len(df)<220: return out
    c,h,l,o,v=df.c,df.h,df.l,df.o,df.v
    val=c*v
    atr=sc.atr(df)/c*100
    wr=sc.williams_r(df)
    ma={n:c.rolling(n).mean() for n in (5,20,60,120)}
    F=pd.DataFrame({"val":val/1e8,"atrp":atr,"wr":wr,"wr3":wr-wr.shift(3),
      "r1":c.pct_change()*100,"r5":c.pct_change(5)*100,"r20":c.pct_change(20)*100,
      "hi20":(c/h.rolling(20).max()-1)*100,"hi60":(c/h.rolling(60).max()-1)*100,"hi250":(c/h.rolling(250,min_periods=150).max()-1)*100,
      "vr60":v/v.shift(1).rolling(60).mean(),"vr5":v.rolling(5).mean()/v.shift(5).rolling(60).mean(),
      "clpos":(c-l)/(h-l).replace(0,np.nan),"ushadow":(h-np.maximum(c,o))/c*100,
      "ext20":(c/ma[20]-1)*100,"ext5":(c/ma[5]-1)*100,"bbw":c.rolling(20).std()/ma[20]*100,
      "bbw_rel":(c.rolling(20).std()/ma[20])/(c.rolling(20).std()/ma[20]).rolling(120).mean(),
      "ma20up":(ma[20]/ma[20].shift(5)-1)*100,"ma60up":(ma[60]/ma[60].shift(5)-1)*100,
      "rng10":(h.rolling(10).max()/l.rolling(10).min()-1)*100,
      "upd10":(c.diff()>0).rolling(10).sum(),"price":c,"kosdaq":float(mk[code]=="KOSDAQ")})
    F=F.join(IX[mk[code]])
    ix=idx[mk[code]]
    for t in df.index[df.index>=START]:
        if val.loc[t]<3e9: continue
        pos=df.index.get_loc(t)
        if pos<sc.WAD_LOOKBACK+10: continue
        f=df.iloc[pos+1:pos+21]
        if f.empty: continue
        e=f.o.iloc[0]
        x=df.iloc[:pos+1]; m={"Williams %R":float(wr.iloc[pos]),"%R 3일변화":float(wr.iloc[pos]-wr.iloc[pos-3])}
        try: st=sc.evaluate(x,ix.loc[:t],m); sc.larry_williams(x,m)
        except Exception: st=1
        rec=F.loc[t].to_dict()
        rec.update(code=code,date=t,stage=st,lw=m.get("LW점수",np.nan),uo=m.get("UO",np.nan),hold=m.get("버팀률(%)",np.nan),
                   vosc_same=m.get("VOSC 정방향(7일중)",np.nan),wadcls=m.get("WAD구름",""),wad=m.get("WAD-MA70(%)",np.nan),
                   wad5=m.get("WAD 5일변화",np.nan),macls=m.get("정배열초입",""),gap=(e/df.c.iloc[pos]-1)*100,
                   y7=outc(f,e,7,.10,.10),y7s7=outc(f,e,7,.10,.07),y20=outc(f,e,20,.10,.10),
                   mfe7=(f.h.iloc[:7].max()/e-1)*100, ret7=(f.c.iloc[min(6,len(f)-1)]/e-1)*100, n_f=len(f))
        out.append(rec)
    return out
if __name__=="__main__":
    with Pool(4) as p: R=[r for rs in p.imap_unordered(run,list(data),chunksize=10) for r in rs]
    pd.DataFrame(R).to_pickle('backtest/data/feat.pkl'); print(len(R))
