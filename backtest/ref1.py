import pandas as pd, numpy as np, itertools
exec(open('backtest/s11.py').read().split('keys=list(C)')[0])
C.update({"r1<-5":r.r1<-5,"r1<0":r.r1<0,"r5<-10":r.r5<-10,"r20<-10":r.r20<-10,"r20>0":r.r20>0,"wr<-80":r.wr<-80,"wr<-50":r.wr<-50,"uo<40":r.uo<40,"ext20<0":r.ext20<0,"ext20<-10":r.ext20<-10,
 "hi250-30":r.hi250>-30,"hi250<-30":r.hi250<-30,"hi60-20":r.hi60>-20,"ma60up0":r.ma60up>0,"ma60up<0":r.ma60up<0,"clpos<.3":r.clpos<.3,"clpos>.5":r.clpos>.5,"ush<2":r.ushadow<2,
 "vr60<1":r.vr60<1,"val100":r.val>=100,"val500":r.val>=500,"price>5000":r.price>5000,"price>20000":r.price>20000,"ix1<-2":r.ix1<-2,"ix1>0":r.ix1>0,"ixma20<-5":r.ixma20<-5,"ixma20>-5":r.ixma20>-5,
 "gap-2_-6":(r.gap<-2)&(r.gap>-6),"gap<-4":r.gap<-4,"lw>=4":r.lw>=4,"bbw_rel<1.5":r.bbw_rel<1.5})
base=(r.atrp>=10)&(r.kosdaq==0)&(r.ix5<-3)&(r.gap<-2)
def st(m):
    a,b=r[base&m&tr],r[base&m&~tr]
    return [len(a),a.date.nunique(),a.hit.mean(),a.stop.mean(),a.ret14.mean(),len(b),b.date.nunique(),b.hit.mean(),b.stop.mean(),b.ret14.mean()]
rows=[["안1"]+st(pd.Series(True,index=r.index))]
for k in (1,2):
    for combo in itertools.combinations(C,k):
        m=np.logical_and.reduce([C[c] for c in combo]); x=st(m)
        if x[0]>=150 and x[5]>=40 and x[1]>=15: rows.append([" & ".join(combo)]+x)
d=pd.DataFrame(rows,columns=["add","trn","trd","trh","trs","trr","ten","ted","teh","tes","ter"]); d["maxs"]=d[["trs","tes"]].max(axis=1)
print(d.head(1).round(3).to_string()); print(d.sort_values("maxs").head(25).round(3).to_string())
print("singles")
s1=d[~d["add"].str.contains("&")]; print(s1.sort_values("maxs").head(12).round(3).to_string())
for th in (35,40,45,50):
    x=st(r.uo<th); print("uo<",th,[round(v,3) for v in x])
for nm,m in (("uo<40 & r5<0",(r.uo<40)&(r.r5<0)),("uo<40 & val100",(r.uo<40)&(r.val>=100))): print(nm,[round(v,3) for v in st(m)])
m=base&(r.uo<40); s=r[m]; print(s.groupby(s.date.dt.to_period("M")).agg(n=("hit","size"),hit=("hit","mean"),stop=("stop","mean")).round(2).T.to_string())
