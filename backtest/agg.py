import pandas as pd
r=pd.read_pickle('backtest/data/res.pkl')
r["s8"]=False
s7=r[r.stage>=7].sort_values(["date","lw","wad5","wr3"],ascending=[True,False,False,False])
r.loc[s7.groupby("date").head(4).index,"s8"]=True
nd=r.date.nunique(); print("days",nd,r.date.min().date(),r.date.max().date())
rows=[]
for k in range(0,9):
    s=r[r.s8] if k==8 else (r if k==0 else r[r.stage>=k])
    done=s[s.res.isin([1,-1,0])]
    rows.append(dict(stage=k,avg_day=round(len(s)/nd,1),signals=len(s),resolved=len(done),
      hit=round((done.res==1).mean()*100,1),stop=round((done.res==-1).mean()*100,1),none=round((done.res==0).mean()*100,1),
      days_w=s.date.nunique()))
print(pd.DataFrame(rows).to_string())
# 일자별 8단계 및 4개월 커버리지
s8=r[r.s8]; print(s8.groupby(s8.date.dt.to_period("M")).res.apply(lambda x:(x==1).sum()/x.isin([1,-1,0]).sum()))
print(r[r.stage>=7].groupby(r.date.dt.to_period("M")).res.apply(lambda x:((x==1).sum(),x.isin([1,-1,0]).sum())))
import pickle
D=pickle.load(open('backtest/data/all.pkl','rb'))
for k,v in D["idx"].items(): print(k, v.c.loc["2026-09-12":].iloc[[0,20,40,-1]].round(0).to_dict())
r["full"]=r.res.isin([1,-1,0])&(r.date<=sorted(r.date.unique())[-21])
r["best"]=False; r.loc[s7.groupby("date").head(1).index,"best"]=True
rows=[]
for k in list(range(0,9))+["1위"]:
    s=r[r.best] if k=="1위" else r[r.s8] if k==8 else (r if k==0 else r[r.stage>=k])
    rs=s[s.res.isin([1,-1])]; f=s[s.full]
    rows.append(dict(stage=k,avg=round(len(s)/nd,1),n=len(s),race=round((rs.res==1).mean()*100,1),nrace=len(rs),
       full_n=len(f),full_hit=round((f.res==1).mean()*100,1),full_stop=round((f.res==-1).mean()*100,1)))
print(pd.DataFrame(rows).to_string())
print("full window last date", sorted(r.date.unique())[-21])
