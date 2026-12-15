import pandas as pd, numpy as np
exec(open('backtest/an2.py').read().split("tr=r.per")[0])
rule=C["atr9"]&C["ma20up"]&C["hi250"]&C["clpos5"]
cur7=r.stage>=7
for nm,m in (("현재7단계",cur7),("새규칙",rule),("새규칙+2단계버팀",rule&(r.stage>=2)),("새규칙+거래량4",rule&(r.vr60>1)),("새규칙+%R",rule&C["wr42"])):
    s=r[m]; g=s.groupby(s.date.dt.to_period("M")).agg(n=("hit","size"),hit=("hit","mean"),stop=("stop","mean")).round(2)
    print(nm); print(g.T.to_string())
s=r[rule].copy()
for key,asc in (("atrp",False),("val",False),("lw",False),("vr60",False),("hi250",False)):
    p=s.sort_values(key,ascending=asc).groupby("date").head(4)
    print("top4 by",key, p.groupby("per").agg(n=("hit","size"),hit=("hit","mean"),stop=("stop","mean"),ret7=("ret7","median")).round(3).to_dict("index"))
