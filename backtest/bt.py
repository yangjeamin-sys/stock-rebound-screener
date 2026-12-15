import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import screener as sc
from multiprocessing import Pool
D=pickle.load(open('backtest/data/all.pkl','rb'))
idx,base,data=D["idx"],D["base"],D["data"]
mk=dict(zip(base.code,base.market))
days=idx["KOSPI"].index; days=days[days>="2026-09-14"]
H,TP,SL=20,0.10,0.10
def outcome(df,t):
    f=df[df.index>t].iloc[:H]
    if f.empty: return None
    e=f.o.iloc[0]
    if e<=0: return None
    for h,l in zip(f.h,f.l):
        if l<=e*(1-SL): return -1
        if h>=e*(1+TP): return 1
    return 0 if len(f)==H else 9   # 9 = 기간 미완료 미결
def run(code):
    df=data.get(code); out=[]
    if df is None: return out
    ix=idx[mk[code]]
    for t in days:
        if t not in df.index: continue
        x=df.loc[:t]
        if len(x)<sc.WAD_LOOKBACK+10: continue
        res=outcome(df,t)
        val=x.c.iloc[-1]*x.v.iloc[-1]
        rec={"code":code,"date":t,"res":res,"stage":0}
        if val>=3e9:
            m={}
            wr=sc.williams_r(x); m["Williams %R"]=float(wr.iloc[-1]); m["%R 3일변화"]=float(wr.iloc[-1]-wr.iloc[-4])
            try:
                st=sc.evaluate(x,ix.loc[:t],m); sc.larry_williams(x,m)
            except Exception as ex: st=1
            rec.update(stage=st,lw=m.get("LW점수",0),wad5=m.get("WAD 5일변화",0),wr3=m["%R 3일변화"])
        out.append(rec)
    return out
if __name__=="__main__":
    with Pool(4) as p: R=[r for rs in p.imap_unordered(run,list(data),chunksize=20) for r in rs]
    pd.DataFrame(R).to_pickle('backtest/data/res.pkl'); print(len(R))
