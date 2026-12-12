# -*- coding: utf-8 -*-
"""
급등 전 종목 찾기 - 8단계 스크리너 (최신 종가 기준)

1. 일간 거래대금 30억원 이상 코스피·코스닥 전 종목 (스팩·리츠·우선주·ETF/ETN 제외)
2. 지수하락봉버팀 65% 이상
   최근 20거래일 중 소속 지수(코스피/코스닥)가 하락한 날에 종목 등락률 >= 지수 등락률인 날의 비율
3. Volume OSC(단기7, 장기14) = (거래량MA7 - 거래량MA14) / 거래량MA14 * 100
   최근 7거래일 중 일봉 방향(종가 전일비)과 VOSC 방향(전일비)이 같은 날이 5일 이상
4. 당일 거래량 > 직전 60일 평균  또는  10일·30일 평균거래량 골든크로스(최근 5거래일 내)
5. 9개월(약 185거래일) 일봉: 고점 대비 15% 이상 하락 후 저점이 지난 상태에서
   5/20/60/120 이평선 간격(최대-최소, 종가대비)이 20거래일 전보다 축소되고
   MA5 > MA20 > MA60 (단기 정배열) 이며 MA60 <= MA120 이거나 완전 정배열이 최근 20거래일 내 형성(=정배열 초입)
6. Williams %R(14) > -42
7. Williams A/D 와 MA70 의 차이(구름), 최근 9개월 기준으로 3분류
   A) 음의구름 폭이 최고에서 정지/축소: 음의구름이고, 9개월 최대 폭이 최근 15거래일 안에 나왔으며 현재 폭 <= 최대 폭
   B) 음의구름 폭 축소: 음의구름이고, 폭이 5거래일 전보다 줄었으며 최대 폭은 15거래일보다 이전
   C) 양의구름 폭 확대: 양의구름이고, 폭이 5거래일 전보다 커짐
8. 래리 윌리엄스 지표(%R, 얼티밋 오실레이터, WAD, Williams VIX Fix)로 점수화해 상위 4개와 최고 1개 제시
   어느 단계에서 0개가 되면 마지막으로 종목이 남은 단계의 종목으로 8단계를 수행

데이터: 네이버 증권(m.stock.naver.com 종목목록, api.finance.naver.com 일봉)
실행: python screener8.py  -> reports/screen8_<날짜>.md, reports/latest8.json
"""
import os, sys, json, ast, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
import pandas as pd
import numpy as np

UA = {"User-Agent": "Mozilla/5.0"}
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
MIN_VALUE_MIL = 3000          # 30억원 (네이버 거래대금 단위: 백만원)
RES_DAYS, RES_MIN = 20, 65.0
VOSC_S, VOSC_L, VOSC_DAYS, VOSC_AGREE = 7, 14, 7, 5
WR_MIN = -42
WAD_MA = 70
NINE_M = 185


def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


def universe():
    rows = []
    for m in ("KOSPI", "KOSDAQ"):
        for page in range(1, 40):
            url = f"https://m.stock.naver.com/api/stocks/marketValue/{m}?page={page}&pageSize=100"
            st = requests.get(url, headers=UA, timeout=15).json().get("stocks", [])
            if not st:
                break
            for x in st:
                if x.get("stockEndType", "stock") != "stock":
                    continue
                rows.append((x["itemCode"], x["stockName"], m, _num(x.get("marketValue")),
                             _num(x.get("accumulatedTradingValue")), _num(x.get("fluctuationsRatio"))))
    df = pd.DataFrame(rows, columns=["code", "name", "market", "mcap_eok", "value_mil", "chg"]).drop_duplicates("code")
    df = df[~df["name"].str.contains(r"스팩|리츠|ETN|우$|우B$|우\(전환\)|\d우$", regex=True)]
    return df


def daily(symbol, days=420):
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    url = (f"https://api.finance.naver.com/siseJson.naver?symbol={symbol}&requestType=1"
           f"&startTime={start:%Y%m%d}&endTime={end:%Y%m%d}&timeframe=day")
    for _ in range(3):
        try:
            txt = requests.get(url, headers=UA, timeout=15).text.strip()
            data = ast.literal_eval(txt.replace("null", "None"))
            df = pd.DataFrame(data[1:], columns=["date", "open", "high", "low", "close", "volume", "frgn"])
            df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
            df = df.set_index("date")[["open", "high", "low", "close", "volume"]].astype(float)
            return df[df["close"] > 0]
        except Exception:
            time.sleep(1)
    return None


# ---------------- 지표 ----------------
def williams_r(df, n=14):
    hh, ll = df["high"].rolling(n).max(), df["low"].rolling(n).min()
    return (hh - df["close"]) / (hh - ll).replace(0, np.nan) * -100


def wad(df):
    c, h, l = df["close"], df["high"], df["low"]
    pc = c.shift(1)
    trh = pd.concat([h, pc], axis=1).max(axis=1)
    trl = pd.concat([l, pc], axis=1).min(axis=1)
    ad = (c - trl).where(c > pc, (c - trh).where(c < pc, 0.0)).fillna(0.0)
    return ad.cumsum()


def ultimate_osc(df):
    c, h, l = df["close"], df["high"], df["low"]
    pc = c.shift(1)
    bp = c - pd.concat([l, pc], axis=1).min(axis=1)
    tr = pd.concat([h, pc], axis=1).max(axis=1) - pd.concat([l, pc], axis=1).min(axis=1)
    a = [bp.rolling(n).sum() / tr.rolling(n).sum() for n in (7, 14, 28)]
    return 100 * (4 * a[0] + 2 * a[1] + a[2]) / 7


def vix_fix(df, n=22):
    hc = df["close"].rolling(n).max()
    return (hc - df["low"]) / hc * 100


# ---------------- 단계별 조건 ----------------
def s2_resilience(d, idx):
    j = pd.concat([d["close"].pct_change().rename("s"), idx["close"].pct_change().rename("k")], axis=1, sort=True).dropna()
    j = j.iloc[-RES_DAYS:]
    down = j[j["k"] < 0]
    if len(down) < 3:
        return None, len(down)
    return float((down["s"] >= down["k"]).mean() * 100), len(down)


def s3_vosc(d):
    v = d["volume"]
    vosc = (v.rolling(VOSC_S).mean() - v.rolling(VOSC_L).mean()) / v.rolling(VOSC_L).mean() * 100
    pc = np.sign(d["close"].diff()).iloc[-VOSC_DAYS:]
    vc = np.sign(vosc.diff()).iloc[-VOSC_DAYS:]
    agree = int(((pc == vc) & (pc != 0)).sum())
    return agree, float(vosc.iloc[-1])


def s4_volume(d):
    v = d["volume"]
    r60 = v.iloc[-1] / v.iloc[-61:-1].mean()
    diff = (v.rolling(10).mean() - v.rolling(30).mean()).iloc[-6:]
    golden = bool(diff.iloc[-1] > 0 and (diff.iloc[:-1] <= 0).any())
    return float(r60), golden


def s5_ma(d):
    c = d["close"]
    ma = {n: c.rolling(n).mean() for n in (5, 20, 60, 120)}
    w = c.iloc[-NINE_M:]
    hi = int(w.values.argmax())
    lo = hi + int(w.iloc[hi:].values.argmin())
    dd = 1 - w.iloc[lo] / w.iloc[hi]
    m = pd.concat(ma.values(), axis=1)
    spread = (m.max(axis=1) - m.min(axis=1)) / c * 100
    sp_now, sp_20 = spread.iloc[-1], spread.iloc[-21]
    m5, m20, m60, m120 = (ma[n].iloc[-1] for n in (5, 20, 60, 120))
    full = (ma[5] > ma[20]) & (ma[20] > ma[60]) & (ma[60] > ma[120])
    short_ok = m5 > m20 > m60
    early = (m60 <= m120) or (full.iloc[-1] and not full.iloc[-21:-1].all())
    ok = dd >= 0.15 and lo < len(w) - 1 and sp_now < sp_20 and short_ok and early and c.iloc[-1] >= m20
    return ok, {"9M낙폭(%)": round(-dd * 100, 1), "이평간격(%)": round(float(sp_now), 1),
                "20일전 이평간격(%)": round(float(sp_20), 1),
                "정배열": "완전" if full.iloc[-1] else ("단기" if short_ok else "-")}


def s7_wad(d):
    w = wad(d)
    gap = (w - w.rolling(WAD_MA).mean()) / d["close"] * 100  # 종가대비 %
    g = gap.iloc[-NINE_M:]
    now, g5 = g.iloc[-1], g.iloc[-6]
    if now < 0:
        imin = int(g.values.argmin())
        recent_peak = imin >= len(g) - 15
        if recent_peak and now >= g.iloc[imin]:
            return "A", float(now)
        if now > g5 and not recent_peak:
            return "B", float(now)
        return None, float(now)
    if now > g5:
        return "C", float(now)
    return None, float(now)


def lw_score(d):
    wr = williams_r(d)
    uo = ultimate_osc(d)
    w = wad(d)
    vf = vix_fix(d)
    vf_hi = vf.rolling(50).mean() + 2 * vf.rolling(50).std()
    gap = (w - w.rolling(WAD_MA).mean()) / d["close"] * 100
    r = {"%R": round(float(wr.iloc[-1]), 1), "%R 3일변화": round(float(wr.iloc[-1] - wr.iloc[-4]), 1),
         "UO": round(float(uo.iloc[-1]), 1), "UO 3일변화": round(float(uo.iloc[-1] - uo.iloc[-4]), 1),
         "WAD-MA70(%)": round(float(gap.iloc[-1]), 2), "WAD 5일변화": round(float(gap.iloc[-1] - gap.iloc[-6]), 2),
         "VixFix": round(float(vf.iloc[-1]), 1), "VixFix 최근10일 공포신호": bool((vf.iloc[-10:] > vf_hi.iloc[-10:]).any())}
    # 점수: %R 이 -42~-10 (과열 아님) 이면서 상승, UO 50~70 상승, WAD 개선, 최근 공포신호 후 반등
    s = 0.0
    s += 2 if -42 < r["%R"] <= -10 else (1 if r["%R"] > -10 else 0)
    s += 1 if r["%R 3일변화"] > 0 else 0
    s += 2 if 50 <= r["UO"] <= 70 else (1 if 40 <= r["UO"] < 50 else 0)
    s += 1 if r["UO 3일변화"] > 0 else 0
    s += 2 if r["WAD 5일변화"] > 0 else 0
    s += 1 if r["WAD-MA70(%)"] > 0 else 0
    s += 1 if r["VixFix 최근10일 공포신호"] else 0
    s -= 1 if r["%R"] > -5 or r["UO"] > 75 else 0   # 단기 과열 감점
    r["LW점수"] = s
    return r


# ---------------- 실행 ----------------
def run():
    u = universe()
    total = len(u)
    s1 = u[u["value_mil"] >= MIN_VALUE_MIL].copy()
    idx = {"KOSPI": daily("KOSPI"), "KOSDAQ": daily("KOSDAQ")}
    day = idx["KOSPI"].index[-1].strftime("%Y-%m-%d")

    def fetch(code):
        try:
            return code, daily(code)
        except Exception:
            return code, None
    with ThreadPoolExecutor(max_workers=8) as ex:
        data = dict(ex.map(fetch, s1["code"]))

    rows = []
    for r in s1.itertuples():
        d = data.get(r.code)
        if d is None or len(d) < 130 or d.index[-1].strftime("%Y-%m-%d") != day:
            continue
        row = {"종목코드": r.code, "종목명": r.name, "시장": r.market, "시총(억)": int(r.mcap_eok),
               "거래대금(억)": round(r.value_mil / 100, 1), "종가": int(d["close"].iloc[-1]),
               "등락률(%)": r.chg}
        res, ndown = s2_resilience(d, idx[r.market])
        row["버팀률(%)"] = None if res is None else round(res, 1)
        agree, vosc = s3_vosc(d)
        row["VOSC일치(7일)"], row["VOSC"] = agree, round(vosc, 1)
        r60, golden = s4_volume(d)
        row["거래량/60일"], row["10/30GC"] = round(r60, 2), "O" if golden else ""
        ok5, info5 = s5_ma(d)
        row.update(info5)
        row["%R14"] = round(float(williams_r(d).iloc[-1]), 1)
        cls, gap = s7_wad(d)
        row["WAD분류"], row["WAD-MA70(%)"] = cls or "", round(gap, 2)
        row["_p"] = [True,
                     res is not None and res >= RES_MIN,
                     agree >= VOSC_AGREE,
                     r60 > 1 or golden,
                     ok5,
                     row["%R14"] > WR_MIN,
                     cls is not None]
        rows.append(row)
    allr = pd.DataFrame(rows)

    stages, cur = [], allr
    names = ["1) 거래대금 30억 이상", "2) 지수하락봉버팀 65% 이상", "3) VOSC(7,14) 7일 같은 방향",
             "4) 거래량 60일평균 초과 / 10·30 GC", "5) 하락 후 이평 수렴·정배열 초입",
             "6) Williams %R(14) > -42", "7) WAD-MA70 구름 3분류"]
    survivors = [cur]
    for i, nm in enumerate(names):
        cur = cur[cur["_p"].apply(lambda p: p[i])] if not cur.empty else cur
        stages.append((nm, len(cur)))
        survivors.append(cur)
    last_i = max(i for i, s in enumerate(survivors) if len(s) > 0)
    pool = survivors[last_i]
    fallback = last_i < len(survivors) - 1

    lw = []
    for r in pool.itertuples():
        lw.append({"종목코드": r.종목코드, **lw_score(data[r.종목코드])})
    lw = pd.DataFrame(lw)
    final = pool.merge(lw, on="종목코드", suffixes=("", "_lw"))
    final = final.sort_values(["LW점수", "거래량/60일", "버팀률(%)"], ascending=False).head(4).reset_index(drop=True)
    final.index += 1

    out = {"기준일": day, "전체": total, "단계": stages, "최종풀단계": names[last_i - 1] if last_i else "0",
           "대체선정": fallback, "kospi_1d": round(float(idx['KOSPI']['close'].pct_change().iloc[-1] * 100), 2),
           "kosdaq_1d": round(float(idx['KOSDAQ']['close'].pct_change().iloc[-1] * 100), 2)}
    os.makedirs(OUT_DIR, exist_ok=True)
    clean = lambda df: df[[c for c in df.columns if not c.startswith("_")]]
    clean(allr).to_csv(os.path.join(OUT_DIR, f"screen8_all_{day}.csv"), index=False, encoding="utf-8-sig")
    stage_tbl = {}
    for i, s in enumerate(survivors[1:]):
        stage_tbl[names[i]] = clean(s).to_dict("records") if 0 < len(s) <= 60 else len(s)
    json.dump({**out, "top4": clean(final).to_dict("records"), "stage_lists": stage_tbl},
              open(os.path.join(OUT_DIR, "latest8.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps(out, ensure_ascii=False, default=str))
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print(clean(final).T)
    return out, final, survivors


if __name__ == "__main__":
    run()
