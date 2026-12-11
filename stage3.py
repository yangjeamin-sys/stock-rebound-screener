# -*- coding: utf-8 -*-
"""3단계(거래량)까지 통과한 종목 전체를 래리 윌리엄스 지표로 순위화 (일회성 분석용)."""
import json, os, sys
import pandas as pd
import screener as s

def lw(df):
    df = df.dropna()
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]
    pc = c.shift(1)
    trh = pd.concat([h, pc], axis=1).max(axis=1)
    trl = pd.concat([l, pc], axis=1).min(axis=1)
    ad = (c - trl).where(c > pc, (c - trh).where(c < pc, 0.0)).fillna(0.0)
    wad = ad.cumsum()
    gap = wad - wad.ewm(span=s.WAD_EMA, adjust=False).mean()
    hh, ll = h.rolling(14).max(), l.rolling(14).min()
    wr = (hh - c) / (hh - ll) * -100
    bp, tr = c - trl, trh - trl
    avg = lambda n: bp.rolling(n).sum() / tr.rolling(n).sum()
    uo = 100 * (4 * avg(7) + 2 * avg(14) + avg(28)) / 7
    now = c.iloc[-1]
    dtc = next((k for k in range(1, s.MAX_DAYS + 1) if now > c.iloc[-27 + k]), None)
    return {"종가": int(now), "기준일": df.index[-1].strftime("%Y-%m-%d"),
            "7일수익률(%)": round(float(now / c.iloc[-8] - 1) * 100, 2),
            "후행스팬 돌파예상(일)": dtc,
            "거래량/60일평균": round(float(v.iloc[-1] / v.iloc[-61:-1].mean()), 2),
            "WAD-EMA50 간격": round(float(gap.iloc[-1]), 1),
            "WAD 간격 3일변화": round(float(gap.iloc[-1] - gap.iloc[-4]), 1),
            "WAD 구름": "양" if gap.iloc[-1] >= 0 else "음",
            "Williams %R": round(float(wr.iloc[-1]), 1),
            "%R 3일변화": round(float(wr.iloc[-1] - wr.iloc[-4]), 1),
            "UO": round(float(uo.iloc[-1]), 1),
            "UO 3일변화": round(float(uo.iloc[-1] - uo.iloc[-4]), 1)}

idx = s.index_info()
t = s.ticker_list()
t = t[~t["name"].str.contains(r"스팩|ETN|리츠|우$|우B$|우\(전환\)", regex=True)]
t = t[t["mcap"] >= s.MIN_MCAP_EOK]
rows = []
def work(r):
    try:
        df = s.daily_ohlcv(r.code)
        st, _ = s.evaluate(df, {**idx, "own": idx[r.market]})
        if st >= 3:
            return {"종목코드": r.code, "종목명": r.name, "시장": r.market,
                    "시가총액(억원)": int(round(r.mcap)), "통과단계": st, **lw(df)}
    except Exception as e:
        print(r.code, e, file=sys.stderr)
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(8) as ex:
    rows = [x for x in ex.map(work, t.itertuples()) if x]
res = s.pick_best(pd.DataFrame(rows))
os.makedirs("reports", exist_ok=True)
res.to_json("reports/stage3_latest.json", orient="records", force_ascii=False, indent=1)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(res.to_string())
