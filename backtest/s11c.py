import pandas as pd, numpy as np, itertools
exec(open('backtest/s11.py').read().split("keys=list(C)")[0])
C.update({"atr>=4":r.atrp>=4,"atr<6":r.atrp<6,"atr4_9":(r.atrp>=4)&(r.atrp<9),"atr5_9":(r.atrp>=5)&(r.atrp<9)})
for k in list(C):
    if k in ("hi250<-40","wr<-80","r20<0","ixma20<-3","ush>3","rng10>40"): C.pop(k)
keys=list(C); res=[]
for k in (2,3):
    for combo in itertools.combinations(keys,k):
        m=np.logical_and.reduce([C[c] for c in combo]); a=r[m&tr]
        if len(a)<300 or a.date.nunique()<40: continue
        b=r[m&~tr]
        res.append((" & ".join(combo),len(a),a.hit.mean(),a.stop.mean(),a.ret14.mean(),len(b),b.hit.mean() if len(b) else np.nan,b.stop.mean() if len(b) else np.nan,b.ret14.mean() if len(b) else np.nan))
d=pd.DataFrame(res,columns=["rule","trn","trh","trs","trret","ten","teh","tes","teret"]); d["minh"]=d[["trh","teh"]].min(axis=1)
d.to_pickle('backtest/data/s11c.pkl')
print(d.sort_values("trh",ascending=False).head(15).round(3).to_string())
print(d[d.ten>=50].sort_values("minh",ascending=False).head(20).round(3).to_string())
