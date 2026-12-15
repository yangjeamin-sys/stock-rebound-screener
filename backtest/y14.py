import pickle, pandas as pd, numpy as np
D=pickle.load(open('backtest/data/all.pkl','rb')); data=D["data"]
r=pd.read_pickle('backtest/data/feat4p.pkl')
Y={};R={}
for code,g in r.groupby("code"):
    df=data[code]; H,L,O,Cc=df.h.values,df.l.values,df.o.values,df.c.values; ix=df.index
    for i,t in zip(g.index,g.date):
        p=ix.get_loc(t)+1
        if p+14>len(df): Y[i]=9; continue
        e=O[p]; y=0
        for k in range(p,p+14):
            if L[k]<=e*.85: y=-1;break
            if H[k]>=e*1.14: y=1;break
        Y[i]=y; R[i]=(Cc[p+13]/e-1)*100 if y==0 else (14 if y==1 else -15)
r["y14"]=pd.Series(Y); r["ret14"]=pd.Series(R); r.to_pickle('backtest/data/feat14.pkl')
s=r[r.y14!=9]; print(s.y14.value_counts(normalize=True).round(3), s.date.max())
