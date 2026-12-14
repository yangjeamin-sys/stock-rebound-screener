import pandas as pd, numpy as np
exec(open('backtest/an2_4.py').read().split("tr=r.per")[0])
res=pd.read_pickle('backtest/data/rules4.pkl').sort_values("hit",ascending=False).head(15).rule.tolist()
res.append("atr9 & ma20up & hi250 & clpos5")
te=r.per=="test"; rows=[]
for rule in res:
    m=np.logical_and.reduce([C[c] for c in rule.split(" & ")]); s=r[m]
    p=s.sort_values("atrp",ascending=False).groupby("date").head(4)
    g=lambda d,t: (len(d[d.per==t]),round(d[d.per==t].hit.mean(),3),round(d[d.per==t].stop.mean(),3))
    rows.append([rule,*g(s,"train"),*g(s,"test"),*g(p,"train")[1:],*g(p,"test")])
print(pd.DataFrame(rows,columns=["rule","trn","trh","trs","ten","teh","tes","t4trh","t4trs","t4ten","t4teh","t4tes"]).to_string())
for nm,m in (("s1",r.stage>=1),("cur7",r.stage>=7)):
    print(nm, r[m].groupby("per").agg(n=("hit","size"),hit=("hit","mean"),stop=("stop","mean")).round(3).to_dict("index"))
