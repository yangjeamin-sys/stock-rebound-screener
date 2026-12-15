import pandas as pd, numpy as np
exec(open('backtest/s11.py').read().split('keys=list(C)')[0])
C.update({"gap0_4":(r.gap>0)&(r.gap<4),"atr>=6":r.atrp>=6,"cur7":(r.atrp>=7)&(r.ma20up>2)&(r.hi250>=-15)&r.f4.astype(bool),"cur9":(r.atrp>=9)&(r.ma20up>2)&(r.hi250>=-15)&r.f4.astype(bool)})
def ev(rule):
    m=np.logical_and.reduce([C[c] for c in rule.split(" & ")]); a,b=r[m&tr],r[m&~tr]
    print(f"{rule:55s} {len(a):5d} {a.hit.mean():.3f}/{a.stop.mean():.3f} {a.ret14.mean():+.2f} | {len(b):4d} {b.hit.mean():.3f}/{b.stop.mean():.3f} {b.ret14.mean():+.2f}")
for rule in ["cur9","cur7","cur7 & ix5<-3 & hold","hi250-15 & gap0_4 & wr>-20 & ixma20>0","atr>=5 & hi250-15 & gap0_4 & wr>-20 & ixma20>0","atr>=12 & gap<0 & ix5<-3","cur9 & gap<0 & ix5<-3","cur7 & gap<0 & ix5<-3 & hold","atr>=12 & gap<0 & ix5<-3 & vr60>1","atr>=12 & gap<0 & ix5<-3 & hi250-15","atr>=12 & gap<0 & ix5<-3 & kospi"]: ev(rule)
C.update({"vr60>1.5":r.vr60>1.5,"atr>=10":r.atrp>=10,"atr>=14":r.atrp>=14,"ix5<-5":r.ix5<-5,"gap<-2":r.gap<-2,"ma20up2":r.ma20up>2})
for rule in ["atr>=12 & gap<0 & ix5<-3 & kospi & vr60>1","atr>=10 & gap<0 & ix5<-3 & kospi","atr>=14 & gap<0 & ix5<-3 & kospi","atr>=12 & gap<0 & ix5<-5 & kospi","atr>=12 & gap<-2 & ix5<-3 & kospi","atr>=12 & gap<0 & ix5<-3 & kospi & ma20up2","atr>=12 & gap<0 & ix5<-3 & kospi & hold","atr>=12 & gap<0 & ix5<-3 & kospi & val300"]: ev(rule)
m=np.logical_and.reduce([C[c] for c in "atr>=12 & gap<0 & ix5<-3 & kospi".split(" & ")]); s=r[m].sort_values(["date","lw","atrp"],ascending=[True,False,False])
print(s.groupby(s.date.dt.to_period("M")).agg(n=("hit","size"),hit=("hit","mean")).round(2).T.to_string())
for nm,x in (("top4",s.groupby("date").head(4)),("top1",s.groupby("date").head(1))):
    print(nm, x.groupby(tr.reindex(x.index)).agg(n=("hit","size"),days=("date","nunique"),hit=("hit","mean"),stop=("stop","mean"),ret=("ret14","mean")).round(3).to_dict("index"))
print("days", s.groupby(tr.reindex(s.index)).date.nunique().to_dict())
print("----")
for rule in ["atr>=12 & gap<-2 & ix5<-3 & kospi","atr>=12 & gap<-2 & ix5<-5 & kospi","atr>=10 & gap<-2 & ix5<-3 & kospi","atr>=12 & gap<-2 & ix5<-3"]:
    ev(rule); m=np.logical_and.reduce([C[c] for c in rule.split(" & ")]); s=r[m]; print("   days", s.groupby(tr.reindex(s.index)).date.nunique().to_dict(), "per signal-day", round(len(s)/s.date.nunique(),1))
