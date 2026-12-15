import pandas as pd, numpy as np, itertools
r=pd.read_pickle('backtest/data/feat11.pkl'); r=r[r.y14!=9].replace([np.inf,-np.inf],np.nan)
r["hit"]=r.y14==1; r["stop"]=r.y14==-1; r["win"]=r.ret14>0; tr=r.date<"2026-09-14"
C={}
for a in (5,7,9,12): C[f"atr>={a}"]=r.atrp>=a
for a in (7,9,12): C[f"atr<{a}"]=r.atrp<a
C.update({"ma20up2":r.ma20up>2,"ma20up5":r.ma20up>5,"ma60up1":r.ma60up>1,"ma60up3":r.ma60up>3,"hi250-15":r.hi250>-15,"hi250-5":r.hi250>-5,"hi250<-40":r.hi250<-40,
 "hi60-10":r.hi60>-10,"vr60>1":r.vr60>1,"vr60>2":r.vr60>2,"vr5>1.5":r.vr5>1.5,"clpos":r.clpos>=.5,"ext20<10":r.ext20<10,"ext20<20":r.ext20<20,"ext20>10":r.ext20>10,
 "r1<5":r.r1<5,"r1>3":r.r1>3,"r5<0":r.r5<0,"r20>20":r.r20>20,"r20<0":r.r20<0,"gap0_4":(r.gap>0)&(r.gap<4),"gap<0":r.gap<0,"ix5>0":r.ix5>0,"ix5<-3":r.ix5<-3,
 "ixma20>0":r.ixma20>0,"ixma20<-3":r.ixma20<-3,"wr>-20":r.wr>-20,"wr<-80":r.wr<-80,"uo<50":r.uo<50,"hold":r.f2.astype(bool),"vol4":r.f4.astype(bool),"wad":r.f6.astype(bool),"ma_init":r.f7.astype(bool),
 "kosdaq":r.kosdaq==1,"kospi":r.kosdaq==0,"val300":r.val>=300,"bbw_rel>1.5":r.bbw_rel>1.5,"rng10>40":r.rng10>40,"ush>3":r.ushadow>3})
keys=list(C); res=[]
for k in (1,2,3):
    for combo in itertools.combinations(keys,k):
        m=np.logical_and.reduce([C[c] for c in combo]); s=r[m&tr]
        if len(s)<200 or s.date.nunique()<40: continue
        b=r[m&~tr]
        res.append((" & ".join(combo),len(s),s.hit.mean(),s.stop.mean(),s.win.mean(),len(b),b.hit.mean() if len(b) else np.nan,b.stop.mean() if len(b) else np.nan,b.win.mean() if len(b) else np.nan))
d=pd.DataFrame(res,columns=["rule","trn","trhit","trstop","trwin","ten","tehit","testop","tewin"]); d.to_pickle('backtest/data/s14.pkl')
print("base", r[tr].hit.mean().round(3), r[~tr].hit.mean().round(3), "cur7", r[(r.atrp>=9)&(r.ma20up>2)&(r.hi250>=-15)&r.f4.astype(bool)].groupby(tr).hit.mean().round(3).to_dict())
print(d.sort_values("trhit",ascending=False).head(25).round(3).to_string())
