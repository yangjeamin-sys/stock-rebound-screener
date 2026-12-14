# -*- coding: utf-8 -*-
"""
급등 전 종목 찾기 스크리너 (평일 08:00 장전 / 11:30 장중 / 16:00 장마감 하루 3회)

단계 (위에서부터 차례로 걸러냄, 단계마다 통과 종목 수를 기록)
 1) 거래대금: 당일(장전 실행이면 직전 거래일) 거래대금 30억원 이상인 코스피·코스닥 보통주
    (ETF·ETN·스팩·리츠·우선주 제외)
 2) 지수하락봉버팀 65% 이상: 최근 20거래일 중 소속 지수(코스피/코스닥)가 하락한 날,
    종목 등락률 >= 지수 등락률 이었던 날의 비율
 3) Volume OSC(단기 7, 장기 14) 정방향: 최근 7거래일 중 일봉 방향(종가 전일비)과
    VOSC 방향(전일비)이 같은 날이 5일 이상
 4) 거래량: 당일 거래량 > 직전 60일 평균  또는  10일·30일 평균거래량 골든크로스(최근 5거래일 내)
 5) Williams %R(14) > -42
 6) Williams Acc/Dist − MA70 구름(최근 9개월) 3분류 (해당 없으면 탈락)
    A: 음의 구름 폭이 최고에서 정지 또는 줄기 시작 (9개월 내 최대 폭이 최근 10일 안, 현재 폭이 최대의 85% 이상)
    B: 음의 구름 폭이 줄어드는 중 (5일 전보다 얇아짐, 최대 폭의 85% 미만)
    C: 양의 구름 폭이 늘어나는 중 (WAD > MA70, 5일 전보다 두꺼워짐)
 7) 이평선 정배열 초입 2분류 (해당 없으면 탈락)
    4선: 5>20>60>120 정배열이 최근 10거래일 안에 성립했거나, 5>20>60 이고 60선이 120선 바로 아래(2% 이내)로 상승 중
    3선: 5>20>60 정배열이 최근 10거래일 안에 성립
 8) 래리 윌리엄스 지표 점수로 매수 최적 4종목 순위, 1위 = 최고 종목
    %R(14) 위치·3일 방향, Ultimate Oscillator(7,14,28) 위치·3일 방향, WAD 구름 종류·5일 변화,
    Williams VIX Fix 공포신호, 정배열 초입 가점, 과열 감점(%R > -5, 20일선 이격 30% 초과, UO > 75)
 9) 최고 종목의 눌림목 매수가(1차·2차), 손절가, 매도 목표가(1차·2차) (ATR14·이평선 기준)

통과 종목이 하나도 없으면(프로젝트 규칙) 종목이 남은 마지막 단계의 종목들을
래리 윌리엄스 점수로 순위 매겨 최적 1종목을 제시하고 분석·매수가/매도가를 붙인다.

데이터: 네이버 금융 (m.stock.naver.com 종목·거래대금, api.finance.naver.com 일봉)
실행: python screener.py   (결과는 ./reports/)
필요 패키지: pip install pandas numpy requests tabulate
"""
import os, re, sys, ast, time, json, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0"}
MIN_VALUE_MIL = 3000       # 1) 거래대금 30억원 (단위: 백만원)
HOLD_DAYS, HOLD_MIN = 20, 65
VOSC_S, VOSC_L, VOSC_DAYS, VOSC_MIN_SAME = 7, 14, 7, 5
GC_DAYS = 5
WR_MIN = -42
WAD_MA, WAD_LOOKBACK = 70, 189   # 9개월 ~ 189거래일
PICK_N = 4
# 병행 기준: 4·7거래일 내 +10% 선도달 후보 (backtest/ 학습 2026-02~09, 검증 09~12)
SHORT_ATR, SHORT_MA20UP, SHORT_HI250, SHORT_CLPOS = 9.0, 2.0, -15.0, 0.5
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
KST = dt.timezone(dt.timedelta(hours=9))
STAGES = ["1_거래대금30억", "2_지수하락버팀65", "3_VOSC정방향", "4_거래량",
          "5_WilliamsR", "6_WAD구름", "7_정배열초입", "8_래리윌리엄스"]
LABELS = {"1_거래대금30억": "1) 거래대금 30억원 이상",
          "2_지수하락버팀65": "2) 지수하락봉버팀 65% 이상",
          "3_VOSC정방향": "3) Volume OSC(7,14) 7일 정방향",
          "4_거래량": "4) 거래량 > 60일평균 또는 10/30 골든크로스",
          "5_WilliamsR": "5) Williams %R(14) > -42",
          "6_WAD구름": "6) Williams A/D MA70 구름 3분류",
          "7_정배열초입": "7) 이평 정배열 초입 2분류",
          "8_래리윌리엄스": "8) 래리 윌리엄스 매수 최적 4종목"}
WAD_CLS = {"A": "음의구름 최고에서 정지·축소 시작", "B": "음의구름 축소", "C": "양의구름 확대"}
S = requests.Session()
S.headers.update(UA)


# ---------------- 데이터 수집 ----------------
def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def ticker_list():
    rows = []
    for m in ("KOSPI", "KOSDAQ"):
        for page in range(1, 60):
            url = f"https://m.stock.naver.com/api/stocks/marketValue/{m}?page={page}&pageSize=100"
            st = []
            for i in range(3):
                try:
                    st = S.get(url, timeout=15).json().get("stocks", [])
                    break
                except Exception as e:
                    print("네이버 목록 오류:", e, file=sys.stderr)
                    time.sleep(1 + i)
            if not st:
                break
            for x in st:
                rows.append({"code": x["itemCode"], "name": x["stockName"], "market": m,
                             "end": x.get("stockEndType", "stock"),
                             "value": _num(x.get("accumulatedTradingValue")),   # 백만원
                             "mcap": _num(x.get("marketValue")),                # 억원
                             "traded_at": x.get("localTradedAt", "")})
    return pd.DataFrame(rows).drop_duplicates("code")


def is_common(r):
    return (r["end"] == "stock" and r["code"].isdigit() and r["code"].endswith("0")
            and not re.search(r"스팩|리츠|SPAC|ETN", r["name"]))


def daily_ohlcv(symbol, start):
    end = (dt.datetime.now(KST) + dt.timedelta(days=1)).strftime("%Y%m%d")
    url = (f"https://api.finance.naver.com/siseJson.naver?symbol={symbol}&requestType=1"
           f"&startTime={start}&endTime={end}&timeframe=day")
    for i in range(4):
        try:
            rows = ast.literal_eval(S.get(url, timeout=20).text.strip())[1:]
            if not rows:
                return None
            df = pd.DataFrame([r[:6] for r in rows], columns=["date", "o", "h", "l", "c", "v"])
            df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
            df = df.set_index("date").astype(float)
            return df[df["c"] > 0]
        except Exception:
            time.sleep(1 + i)
    return None


# ---------------- 지표 ----------------
def wad_series(x):
    pc = x.c.shift()
    trh, trl = np.maximum(x.h, pc), np.minimum(x.l, pc)
    ad = np.where(x.c > pc, x.c - trl, np.where(x.c < pc, x.c - trh, 0.0))
    return pd.Series(np.cumsum(np.nan_to_num(ad)), index=x.index)


def williams_r(x, n=14):
    hh, ll = x.h.rolling(n).max(), x.l.rolling(n).min()
    return (hh - x.c) / (hh - ll) * -100


def atr(x, n=14):
    pc = x.c.shift()
    tr = pd.concat([x.h - x.l, (x.h - pc).abs(), (x.l - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def short_metrics(x, m):
    """병행 기준 지표: ATR14/종가, 20일선 5일 상승률, 250일 고점 대비, 당일 고저 범위 내 종가 위치"""
    c = x.c
    ma20 = c.rolling(20).mean()
    rng = float(x.h.iloc[-1] - x.l.iloc[-1])
    m["ATR%"] = round(float(atr(x).iloc[-1] / c.iloc[-1] * 100), 1)
    m["20일선 5일상승(%)"] = round(float(ma20.iloc[-1] / ma20.iloc[-6] - 1) * 100, 1)
    m["52주고점 대비(%)"] = round(float(c.iloc[-1] / x.h.iloc[-250:].max() - 1) * 100, 1)
    m["종가위치"] = round(float((c.iloc[-1] - x.l.iloc[-1]) / rng), 2) if rng > 0 else 0.0
    m["단기후보"] = bool(m["ATR%"] >= SHORT_ATR and m["20일선 5일상승(%)"] > SHORT_MA20UP
                       and m["52주고점 대비(%)"] >= SHORT_HI250 and m["종가위치"] >= SHORT_CLPOS)
    return m


def evaluate(x, ix, m):
    """m 에 지표를 채움. 반환: 통과한 마지막 단계 1~7. 1단계(거래대금)는 호출 전 통과."""
    c, v = x.c, x.v
    r = c.pct_change() * 100
    ir = ix.c.pct_change().reindex(x.index) * 100
    # 2) 지수하락봉버팀
    rr, ii = r.iloc[-HOLD_DAYS:], ir.iloc[-HOLD_DAYS:]
    down = ii < 0
    hold = float((rr[down] >= ii[down]).mean() * 100) if down.sum() else 0.0
    m["버팀률(%)"] = round(hold)
    m["지수하락일"] = int(down.sum())
    if hold < HOLD_MIN:
        return 1
    # 3) VOSC(7,14)
    vosc = (v.rolling(VOSC_S).mean() - v.rolling(VOSC_L).mean()) / v.rolling(VOSC_L).mean() * 100
    same = int((np.sign(c.diff().iloc[-VOSC_DAYS:]) == np.sign(vosc.diff().iloc[-VOSC_DAYS:])).sum())
    m["VOSC 정방향(7일중)"] = same
    m["VOSC"] = round(float(vosc.iloc[-1]), 1)
    if same < VOSC_MIN_SAME:
        return 2
    # 4) 거래량
    v60 = v.iloc[-61:-1].mean()
    m10, m30 = v.rolling(10).mean(), v.rolling(30).mean()
    gc = any(m10.iloc[-i] > m30.iloc[-i] and m10.iloc[-i - 1] <= m30.iloc[-i - 1]
             for i in range(1, GC_DAYS + 1))
    m["거래량/60일평균"] = round(float(v.iloc[-1] / v60), 2) if v60 else 0.0
    m["10/30 골든크로스"] = "O" if gc else ""
    if not (v.iloc[-1] > v60 or gc):
        return 3
    # 5) Williams %R
    if m["Williams %R"] <= WR_MIN:
        return 4
    # 6) WAD − MA70 구름 (종가 대비 %로 정규화)
    wad = wad_series(x)
    gap = (wad - wad.rolling(WAD_MA).mean()) / c * 100
    g = gap.iloc[-WAD_LOOKBACK:]
    cur, d5 = float(g.iloc[-1]), float(g.iloc[-1] - g.iloc[-6])
    cls = None
    if cur < 0:
        seg = g[::-1]
        n = int((seg < 0).values.argmin()) if (seg >= 0).any() else len(seg)
        neg = g.iloc[-n:]
        peak = float(neg.min())
        pk_ago = n - 1 - int(neg.values.argmin())
        ratio = cur / peak if peak else 0
        if pk_ago <= 10 and ratio >= 0.85:
            cls = "A"
        elif d5 > 0 and ratio < 0.85:
            cls = "B"
    elif d5 > 0:
        cls = "C"
    m["WAD-MA70(%)"], m["WAD 5일변화"] = round(cur, 1), round(d5, 1)
    m["WAD구름"] = cls or ""
    if not cls:
        return 5
    # 7) 이평 정배열 초입
    ma = {n: c.rolling(n).mean() for n in (5, 20, 60, 120)}
    a4 = (ma[5] > ma[20]) & (ma[20] > ma[60]) & (ma[60] > ma[120])
    a3 = (ma[5] > ma[20]) & (ma[20] > ma[60])
    fresh = lambda a, k=10: bool(a.iloc[-1]) and not bool(a.iloc[-k - 1:-1].all())
    pre4 = (bool(a3.iloc[-1]) and ma[60].iloc[-1] < ma[120].iloc[-1]
            and ma[120].iloc[-1] / ma[60].iloc[-1] - 1 < 0.02 and ma[60].iloc[-1] > ma[60].iloc[-6])
    ma_cls = "4선" if (fresh(a4) or pre4) else ("3선" if fresh(a3) else "")
    m["정배열초입"] = ma_cls
    if not ma_cls:
        return 6
    return 7


def larry_williams(x, m):
    """래리 윌리엄스 지표 계산 + 점수 (높을수록 우선)"""
    c, pc = x.c, x.c.shift()
    bp = c - np.minimum(x.l, pc)
    tr = np.maximum(x.h, pc) - np.minimum(x.l, pc)
    avg = lambda n: bp.rolling(n).sum() / tr.rolling(n).sum()
    uo = 100 * (4 * avg(7) + 2 * avg(14) + avg(28)) / 7
    hi22 = c.rolling(22).max()
    vix = (hi22 - x.l) / hi22 * 100
    vixsig = bool((vix.iloc[-10:] > (vix.rolling(20).mean() + 2 * vix.rolling(20).std()).iloc[-10:]).any())
    ext20 = float(c.iloc[-1] / c.rolling(20).mean().iloc[-1] - 1) * 100
    m.update({"UO": round(float(uo.iloc[-1]), 1), "UO 3일변화": round(float(uo.iloc[-1] - uo.iloc[-4]), 1),
              "VIX Fix 신호": "O" if vixsig else "", "20일선 이격(%)": round(ext20, 1)})
    wr, wr3 = m["Williams %R"], m["%R 3일변화"]
    sc = 0
    if wr > -5:
        sc += 1
    elif wr >= -30:
        sc += 2
    elif wr > -42:
        sc += 1
    sc += 2 if wr3 > 20 else (1 if wr3 > 0 else 0)
    sc += 2 if 50 <= m["UO"] <= 70 else (1 if m["UO"] > 70 or 45 <= m["UO"] < 50 else 0)
    sc += 2 if m["UO 3일변화"] > 5 else (1 if m["UO 3일변화"] > 0 else 0)
    cls = m.get("WAD구름", "")
    sc += {"A": 1, "B": 2, "C": 2}.get(cls, 0) + (1 if m.get("WAD 5일변화", 0) > 0 else 0)
    sc += 1 if vixsig else 0
    sc += 1 if m.get("정배열초입") else 0
    sc -= (wr > -5) + (ext20 > 30) + (m["UO"] > 75)
    m["LW점수"] = int(sc)
    return m


def tick(p):
    """KRX 호가단위로 내림"""
    for lim, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if p < lim:
            return int(p // t * t)
    return int(p // 1000 * 1000)


def trade_plan(x):
    """9) 눌림목 매수가 / 손절가 / 매도 목표가 (ATR14·이평선 기준)"""
    c = float(x.c.iloc[-1])
    a = float(atr(x).iloc[-1])
    ma5, ma20 = float(x.c.rolling(5).mean().iloc[-1]), float(x.c.rolling(20).mean().iloc[-1])
    hi9 = float(x.h.iloc[-WAD_LOOKBACK:].max())
    b1 = min(c, max(ma5, c - a))                 # 1차: 5일선 또는 종가-1ATR 중 높은 값
    b2 = min(b1, max(ma20, c - 2 * a))           # 2차: 20일선 또는 종가-2ATR 중 높은 값
    avg_buy = (b1 + b2) / 2
    stop = b2 - a                                # 2차 매수가 -1ATR 이탈 시 손절
    t1 = avg_buy + 2 * a
    t2 = max(avg_buy + 4 * a, hi9 if hi9 > avg_buy + 2.5 * a else 0)
    return {"종가": tick(c), "ATR14": tick(a), "5일선": tick(ma5), "20일선": tick(ma20),
            "9개월 고점": tick(hi9), "1차 매수가": tick(b1), "2차 매수가": tick(b2),
            "손절가": tick(stop), "1차 매도가": tick(t1), "2차 매도가": tick(t2),
            "1차 매도 기대수익(%)": round((t1 / avg_buy - 1) * 100, 1),
            "손절 시 손실(%)": round((stop / avg_buy - 1) * 100, 1)}


def analysis_text(b, plan):
    s = [f"{b['종목명']}({b['종목코드']}, {b['시장']}) 종가 {plan['종가']:,}원, 당일 거래대금 {b['거래대금(억원)']:,}억원."]
    s.append(f"지수 하락일 버팀률 {b['버팀률(%)']}%, VOSC 정방향 {b.get('VOSC 정방향(7일중)', '-')}/7일, "
             f"거래량 60일평균의 {b.get('거래량/60일평균', '-')}배"
             + (", 10/30 골든크로스" if b.get("10/30 골든크로스") == "O" else "") + ".")
    s.append(f"Williams %R {b['Williams %R']} (3일 {b['%R 3일변화']:+}), UO {b['UO']} (3일 {b['UO 3일변화']:+})"
             + (", VIX Fix 공포 신호 최근 10일 내 발생" if b.get("VIX Fix 신호") == "O" else "")
             + f", 20일선 이격 {b['20일선 이격(%)']:+}%.")
    if b.get("WAD구름"):
        s.append(f"WAD−MA70 {WAD_CLS[b['WAD구름']]}({b['WAD-MA70(%)']}%, 5일 {b['WAD 5일변화']:+}).")
    if b.get("정배열초입"):
        s.append(f"이평 {b['정배열초입']} 정배열 초입.")
    risk = []
    if b["Williams %R"] > -5:
        risk.append("%R -5 위 과열권")
    if b["20일선 이격(%)"] > 30:
        risk.append("20일선 이격 30% 초과")
    if b["UO"] > 75:
        risk.append("UO 75 초과")
    if risk:
        s.append("주의: " + ", ".join(risk) + " → 추격보다 눌림 대기.")
    s.append(f"눌림목 매수 1차 {plan['1차 매수가']:,}원 / 2차 {plan['2차 매수가']:,}원, "
             f"손절 {plan['손절가']:,}원, 매도 1차 {plan['1차 매도가']:,}원 / 2차 {plan['2차 매도가']:,}원.")
    return " ".join(s)


# ---------------- 실행 ----------------
def session_name(now):
    t = now.hour * 60 + now.minute
    if t < 10 * 60:
        return "08:00 장전"
    if t < 14 * 60:
        return "11:30 장중"
    return "16:00 장마감"


def run():
    now = dt.datetime.now(KST)
    start = (now - dt.timedelta(days=480)).strftime("%Y%m%d")
    idx = {k: daily_ohlcv(k, start) for k in ("KOSPI", "KOSDAQ")}
    if any(v is None or len(v) < 30 for v in idx.values()):
        sys.exit("코스피/코스닥 지수 데이터를 받지 못했습니다")
    last_day = idx["KOSPI"].index[-1]
    tl = ticker_list()
    if tl.empty:
        sys.exit("종목 목록을 받지 못했습니다")
    base = tl[tl.apply(is_common, axis=1)]
    f1 = base[base["value"] >= MIN_VALUE_MIL]
    print(f"전체 {len(tl)} / 보통주 {len(base)} / 거래대금 30억↑ {len(f1)}", file=sys.stderr)

    def work(row):
        try:
            x = daily_ohlcv(row.code, start)
            if x is None or len(x) < WAD_LOOKBACK + 10 or x.index[-1] != last_day:
                return 0, None, None
            m = {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                 "시가총액(억원)": int(row.mcap), "거래대금(억원)": int(row.value / 100),
                 "종가": int(x.c.iloc[-1]), "등락률(%)": round(float(x.c.iloc[-1] / x.c.iloc[-2] - 1) * 100, 2)}
            wr = williams_r(x)
            m["Williams %R"] = round(float(wr.iloc[-1]), 1)
            m["%R 3일변화"] = round(float(wr.iloc[-1] - wr.iloc[-4]), 1)
            stage = evaluate(x, idx[row.market], m)
            larry_williams(x, m)
            short_metrics(x, m)
            return stage, m, x
        except Exception as e:
            print(row.code, e, file=sys.stderr)
            return 0, None, None

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = [o for o in ex.map(work, f1.itertuples()) if o[1]]
    data = {m["종목코드"]: x for _, m, x in out}

    funnel = {STAGES[0]: int(len(f1))}
    for i, name in enumerate(STAGES[1:7], start=2):
        funnel[name] = sum(1 for s, _, _ in out if s >= i)
    finals = pd.DataFrame([m for s, m, _ in out if s == 7])
    rank = lambda d: d.sort_values(["LW점수", "WAD 5일변화", "%R 3일변화"], ascending=False) \
        .reset_index(drop=True).rename(lambda i: i + 1)
    picks, best, fallback = pd.DataFrame(), None, None
    if not finals.empty:
        finals = rank(finals)
        picks = finals.head(PICK_N)
        funnel[STAGES[7]] = int(len(picks))
        best = picks.iloc[0].to_dict()
    else:
        funnel[STAGES[7]] = 0
        # 프로젝트 규칙: 통과 종목이 없으면 종목이 나온 마지막 단계 종목 중 래리 윌리엄스 최적 1종목
        last = max((i for i, n in enumerate(STAGES[:7], start=1) if funnel[n] > 0), default=0)
        if last:
            pool = pd.DataFrame([m for s, m, _ in out if s >= last])
            ranked = rank(pool)
            best = ranked.iloc[0].to_dict()
            fallback = {"stage": STAGES[last - 1], "label": LABELS[STAGES[last - 1]],
                        "count": int(len(ranked)),
                        "ranked": json.loads(ranked.head(10).to_json(orient="records", force_ascii=False))}
    shorts = pd.DataFrame([m for _, m, _ in out if m.get("단기후보")])
    short_out = {"count": int(len(shorts)), "picks": []}
    if not shorts.empty:
        shorts = shorts.sort_values("ATR%", ascending=False).head(PICK_N)
        for _, r in shorts.iterrows():
            d = json.loads(r.to_json(force_ascii=False))
            d["목표가(+10%)"], d["손절가(-10%)"] = tick(d["종가"] * 1.1), tick(d["종가"] * 0.9)
            short_out["picks"].append(d)
    plan = trade_plan(data[best["종목코드"]]) if best else None
    best_out = None
    if best:
        best = json.loads(pd.Series(best).to_json(force_ascii=False))
        best_out = {**best, "plan": plan, "analysis": analysis_text(best, plan)}

    ix7 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-8] - 1) * 100, 2) for k, v in idx.items()}
    ix1 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-2] - 1) * 100, 2) for k, v in idx.items()}
    day = last_day.strftime("%Y-%m-%d")
    names = picks["종목명"].tolist() if not picks.empty else []
    summary = ", ".join(names) if names else (
        f"통과 종목 없음 → {fallback['label']} {fallback['count']}종목 중 최적 1종목: {best['종목명']}"
        if fallback else "통과 종목 없음")
    by = lambda key, val: [m["종목명"] for s, m, _ in out if s >= 6 and m.get(key) == val]
    status = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(), "session": session_name(now),
        "date": day, "scanned": int(len(base)), "funnel": funnel,
        "hits": int(len(finals)), "picks": names, "summary": summary,
        "index_1d_pct": ix1, "index_7d_pct": ix7,
        "wad_classes": {k: by("WAD구름", k) for k in "ABC"},
        "ma_classes": {"4선": [m["종목명"] for s, m, _ in out if s == 7 and m["정배열초입"] == "4선"],
                       "3선": [m["종목명"] for s, m, _ in out if s == 7 and m["정배열초입"] == "3선"]},
        "best": best_out, "fallback": fallback, "short7": short_out}
    save(finals, day, status)
    return status


def save(finals, day, status):
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    finals.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    md = lambda d: d.rename_axis("순위").to_markdown()
    f = status["funnel"]
    L = [f"# 급등 전 종목 찾기 ({day}, {status['session']})", "",
         f"**{status['summary']}**", "",
         f"지수 당일: 코스피 {status['index_1d_pct']['KOSPI']:+}%, 코스닥 {status['index_1d_pct']['KOSDAQ']:+}% · "
         f"7일: 코스피 {status['index_7d_pct']['KOSPI']:+}%, 코스닥 {status['index_7d_pct']['KOSDAQ']:+}% · "
         f"보통주 {status['scanned']:,}개 스캔", "",
         "## 단계별 통과 종목 수", "", "| 단계 | 통과 종목 수 |", "|---|---:|"]
    L += [f"| {LABELS[k]} | {n} |" for k, n in f.items()]
    w, mc = status["wad_classes"], status["ma_classes"]
    L += ["", "## 6단계 WAD 구름 분류", ""]
    L += [f"- {k}. {WAD_CLS[k]} ({len(w[k])}): {', '.join(w[k]) or '-'}" for k in "ABC"]
    L += ["", "## 7단계 정배열 초입 분류", "",
          f"- 5·20·60·120 정배열 초입 ({len(mc['4선'])}): {', '.join(mc['4선']) or '-'}",
          f"- 5·20·60 정배열 초입 ({len(mc['3선'])}): {', '.join(mc['3선']) or '-'}"]
    cols = ["종목코드", "종목명", "시장", "종가", "등락률(%)", "거래대금(억원)", "버팀률(%)", "VOSC 정방향(7일중)",
            "거래량/60일평균", "10/30 골든크로스", "Williams %R", "%R 3일변화", "UO", "UO 3일변화",
            "WAD구름", "WAD-MA70(%)", "WAD 5일변화", "정배열초입", "VIX Fix 신호", "20일선 이격(%)", "LW점수"]
    if not finals.empty:
        L += ["", "## 8단계 래리 윌리엄스 순위 (상위 4 = 매수 최적, 1위 = 최고 종목)", "",
              md(finals[[c for c in cols if c in finals]])]
        base = os.path.join(OUT_DIR, f"screener_{day}")
        finals.to_csv(base + ".csv", encoding="utf-8-sig", index_label="순위")
    fb = status.get("fallback")
    if fb:
        fdf = pd.DataFrame(fb["ranked"]).rename(lambda i: i + 1)
        L += ["", f"## 통과 종목 없음 → {fb['label']} 단계 {fb['count']}종목 중 래리 윌리엄스 최적 1종목", "",
              md(fdf[[c for c in cols if c in fdf]])]
    b = status.get("best")
    if b:
        p = b["plan"]
        L += ["", f"## 최고 종목: {b['종목명']} ({b['종목코드']})", "", b["analysis"], "",
              "## 9단계 눌림목 매수가·매도가", "", "| 구분 | 가격(원) | 근거 |", "|---|---:|---|",
              f"| 1차 매수 | {p['1차 매수가']:,} | 5일선({p['5일선']:,})과 종가-1ATR 중 높은 값 |",
              f"| 2차 매수 | {p['2차 매수가']:,} | 20일선({p['20일선']:,})과 종가-2ATR 중 높은 값 |",
              f"| 손절 | {p['손절가']:,} | 2차 매수가 -1ATR({p['ATR14']:,}) 종가 이탈 ({p['손절 시 손실(%)']}%) |",
              f"| 1차 매도 | {p['1차 매도가']:,} | 평균 매수가 +2ATR (+{p['1차 매도 기대수익(%)']}%) |",
              f"| 2차 매도 | {p['2차 매도가']:,} | 평균 매수가 +4ATR 또는 9개월 고점({p['9개월 고점']:,}) |"]
    sh = status.get("short7")
    if sh is not None:
        L += ["", "## [병행] 4~7거래일 내 +10% 선도달 후보 (새 기준)", "",
              "거래대금 30억↑ 중 ATR14/종가 ≥ 9%, 20일선 5일 상승 > 2%, 52주 고점 대비 -15% 이내, "
              "종가가 당일 고저 범위 위쪽 절반. ATR% 높은 순 상위 4종목.",
              "백테스트(다음 날 시가 진입, ±10% 중 먼저 닿는 쪽, 검증 2026-09-14~12-11) 상위 4종목: "
              "4거래일 +10% 50.3% / -10% 37.8% (현재 1~7단계 25.0% / 26.3%), "
              "7거래일 57.6% / 39.1% (현재 33.8% / 34.6%). 변동성이 큰 종목이라 손절도 잦습니다. "
              "목표가·손절가는 종가 기준 ±10% (실제는 다음 날 시가 기준으로 다시 계산).", "",
              f"통과 {sh['count']}종목"]
        if sh["picks"]:
            L += ["", "| 순위 | 종목 | 시장 | 종가 | ATR% | 20일선 5일상승(%) | 52주고점 대비(%) | 종가위치 | 목표가(+10%) | 손절가(-10%) |",
                  "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|"]
            for i, d in enumerate(sh["picks"], 1):
                L.append(f"| {i} | {d['종목명']}({d['종목코드']}) | {d['시장']} | {d['종가']:,} | {d['ATR%']} | "
                         f"{d['20일선 5일상승(%)']} | {d['52주고점 대비(%)']} | {d['종가위치']} | "
                         f"{d['목표가(+10%)']:,} | {d['손절가(-10%)']:,} |")
    L += ["", "투자 권유가 아닙니다."]
    text = "\n".join(L) + "\n"
    open(os.path.join(OUT_DIR, f"screener_{day}.md"), "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    run()
