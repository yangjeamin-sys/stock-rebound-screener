import pickle, pandas as pd, numpy as np, sys
sys.path.insert(0,'.'); import screener as sc
D=pickle.load(open('backtest/data/all.pkl','rb')); data=D["data"]
r=pd.read_pickle('backtest/data/feat4f.pkl')
out={}
for code,g in r.groupby("code"):
    df=data[code]; H,L,O,Cc=df.h.values,df.l.values,df.o.values,df.c.values
    a=sc.atr(df).values; m5=df.c.rolling(5).mean().values
    for i,t in zip(g.index,g.date):
        p=df.index.get_loc(t); buy=min(Cc[p],max(m5[p],Cc[p]-a[p]))
        y=9; fill=None
        for k in range(p+1,min(p+5,len(df))):
            if L[k]<=buy: fill=k; e=min(O[k],buy); break
        if fill is None: y=8 if p+4<len(df) else 9   # 8=미체결
        else:
            if fill+4<=len(df):
                y=0
                if L[fill]<=e*.9: y=-1
                else:
                    for k in range(fill+1,fill+4):
                        if L[k]<=e*.9: y=-1;break
                        if H[k]>=e*1.1: y=1;break
            else: y=9
        out[i]=y
r["ypb"]=pd.Series(out); r.to_pickle('backtest/data/feat4p.pkl'); print(r.ypb.value_counts())
