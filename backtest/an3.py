import pandas as pd, numpy as np
exec(open('backtest/an2.py').read().split("tr=r.per")[0])
res=pd.read_pickle('backtest/data/rules.pkl'); res["edge"]=res.hit-res.stop
te=r.per=="test"
def ev(rule):
    m=np.logical_and.reduce([C[c] for c in rule.split(" & ")])
    a,b=r[m&~te],r[m&te]
    return [len(a),round(a.hit.mean(),3),round(a.stop.mean(),3),len(b),round(len(b)/61,1),round(b.hit.mean(),3),round(b.stop.mean(),3)]
out=[]
for title,sub in (("by hit",res.sort_values("hit",ascending=False).head(10)),("by edge",res[res.hit>0.40].sort_values("edge",ascending=False).head(12))):
    for rule in sub.rule: out.append([title,rule]+ev(rule))
print(pd.DataFrame(out,columns=["sel","rule","trn","trhit","trstop","ten","te/day","tehit","testop"]).to_string())
for s in ["s1"]: pass
base1=r[te]; print("test stage1 base",round(base1.hit.mean(),3),round(base1.stop.mean(),3))
s7=r[te&(r.stage>=7)]; print("test stage7",len(s7),round(s7.hit.mean(),3),round(s7.stop.mean(),3))
