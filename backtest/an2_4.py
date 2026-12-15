import pandas as pd, numpy as np, itertools
r=pd.read_pickle('backtest/data/feat4.pkl'); r=r[r.y4!=9].replace([np.inf,-np.inf],np.nan)
r["hit"]=(r.y4==1); r["stop"]=(r.y4==-1)
r["per"]=np.where(r.date<"2026-09-14","train","test")
def st(s):
    return pd.Series(dict(n=len(s),perday=len(s)/s.date.nunique() if len(s) else 0,hit=s.hit.mean(),stop=s.stop.mean(),
        win=s.hit.sum()/max(1,(s.hit|s.stop).sum()),ret7=s.ret7.median(),days=s.date.nunique())).round(3)
print("by atrp: hit/stop"); q=pd.cut(r.atrp,[0,4,6,8,10,13,20,300])
print(r[r.per=="train"].groupby(q,observed=True)[["hit","stop"]].mean().round(3).T)
C={ "atr7":r.atrp>=7,"atr9":r.atrp>=9,"rng30":r.rng10>=30,
    "ma60up":r.ma60up>1.5,"ma20up":r.ma20up>2,"hi250":r.hi250>-15,"hi60":r.hi60>-10,
    "vr5":r.vr5>1.2,"vr60":r.vr60>1.5,"ush2":r.ushadow>2,"r20":r.r20>10,"ext20lt25":r.ext20<25,
    "wr42":r.wr>-42,"s3":r.stage>=3,"s5":r.stage>=5,"s2":r.stage>=2,"val100":r.val>=100,"clpos5":r.clpos>=0.5}
tr=r.per=="train"; res=[]
for k in (1,2,3,4):
    for combo in itertools.combinations(C,k):
        m=np.logical_and.reduce([C[c] for c in combo])
        s=r[m&tr]
        if len(s)<300 or s.date.nunique()<100: continue
        res.append((" & ".join(combo),len(s),round(s.hit.mean(),3),round(s.stop.mean(),3)))
res=pd.DataFrame(res,columns=["rule","n","hit","stop"]).sort_values("hit",ascending=False)
print(res.head(25).to_string())
res.to_pickle('backtest/data/rules4.pkl')
