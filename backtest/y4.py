import pickle, pandas as pd, numpy as np
D=pickle.load(open('backtest/data/all.pkl','rb')); data=D["data"]
r=pd.read_pickle('backtest/data/feat.pkl')
out=[]
for code,g in r.groupby("code"):
    df=data[code]; H=df.h.values; L=df.l.values; O=df.o.values; ix=df.index
    for i,t in zip(g.index,g.date):
        p=ix.get_loc(t)+1; e=O[p] if p<len(df) else np.nan; y=9
        if p+4<=len(df):
            y=0
            for k in range(p,p+4):
                if L[k]<=e*.9: y=-1;break
                if H[k]>=e*1.1: y=1;break
        out.append((i,y))
s=pd.Series(dict(out)); r["y4"]=s; r.to_pickle('backtest/data/feat4.pkl'); print(r.y4.value_counts())
