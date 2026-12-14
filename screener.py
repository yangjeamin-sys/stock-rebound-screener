# -*- coding: utf-8 -*-
"""
급등 전 종목 찾기 스크리너: 4거래일 안에 +10% 선도달 후보
(평일 08:00 장전 / 11:30 장중 / 16:00 장마감 하루 3회)

단계 (위에서부터 차례로 걸러냄, 단계마다 통과 종목 수를 기록)
 1) 거래대금: 당일(장전 실행이면 직전 거래일) 거래대금 30억원 이상인 코스피·코스닥 보통주
    (ETF·ETN·스팩·리츠·우선주 제외)
 2) 변동성: ATR14 / 종가 >= 9%
 3) 단기 추세: 20일 이동평균이 5거래일 전보다 2% 넘게 상승
 4) 신고가 근처: 종가가 250거래일(52주) 고가 대비 -15% 이내
 5) 거래량: 당일 거래량 > 직전 60일 평균  또는  10일·30일 평균거래량 골든크로스(최근 5거래일 내)
 6) 래리 윌리엄스 점수(%R·Ultimate Oscillator·VIX Fix·과열 감점) 높은 순, 동점이면 ATR% 높은 순으로
    매수 최적 4종목 순위, 1위 = 최고 종목
 7) 최고 종목의 눌림목 매수가, 4거래일 +10% 목표 매도가, 손절가(-10%)

어느 단계의 통과 종목이 0개가 되면(프로젝트 규칙) 그 단계에서 아깝게 탈락한 근접 종목
(기준까지의 부족분이 작은 순 5종목) 중 래리 윌리엄스 점수 최적 1종목을 제시하고 분석한다.

근거: backtest/ (학습 2026-02~09-11, 검증 09-14~12-11, 다음 날 시가 진입, 4거래일 ±10% 선도달)
  학습 +10% 선도달 43.5% (-10% 45.4%), 검증 48.1% (-10% 43.8%) / 이전 9단계 기준 27.9%, 25.0%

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
MIN_VALUE_MIL = 3000          # 1) 거래대금 30억원 (단위: 백만원)
ATR_MIN = 9.0                 # 2) ATR14/종가 %
MA20_UP_MIN = 2.0             # 3) 20일선 5일 상승률 %
HI250_MIN = -15.0             # 4) 52주 고가 대비 %
GC_DAYS = 5                   # 5) 골든크로스 인정 기간
TARGET, STOP, HOLD = 0.10, 0.10, 4
PICK_N, NEAR_N = 4, 5
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
KST = dt.timezone(dt.timedelta(hours=9))
STAGES = ["1_거래대금30억", "2_ATR9", "3_20일선상승", "4_52주고점근처", "5_거래량", "6_래리윌리엄스"]
LABELS = {"1_거래대금30억": "1) 거래대금 30억원 이상",
          "2_ATR9": "2) ATR14/종가 9% 이상",
          "3_20일선상승": "3) 20일선 5일 전 대비 +2% 초과",
          "4_52주고점근처": "4) 종가 52주 고점 -15% 이내",
          "5_거래량": "5) 거래량 > 60일평균 또는 10/30 골든크로스",
          "6_래리윌리엄스": "6) 래리 윌리엄스 + ATR% 상위 4종목"}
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
def williams_r(x, n=14):
    hh, ll = x.h.rolling(n).max(), x.l.rolling(n).min()
    return (hh - x.c) / (hh - ll) * -100


def atr(x, n=14):
    pc = x.c.shift()
    tr = pd.concat([x.h - x.l, (x.h - pc).abs(), (x.l - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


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


# ---------------- 단계 판정 ----------------
def metrics(x, m):
    """2~5단계 지표와 통과 여부, 기준까지의 부족분(0 이하면 통과)"""
    c, v = x.c, x.v
    ma20 = c.rolling(20).mean()
    v60 = v.iloc[-61:-1].mean()
    m10, m30 = v.rolling(10).mean(), v.rolling(30).mean()
    gc = any(m10.iloc[-i] > m30.iloc[-i] and m10.iloc[-i - 1] <= m30.iloc[-i - 1]
             for i in range(1, GC_DAYS + 1))
    m["ATR%"] = round(float(atr(x).iloc[-1] / c.iloc[-1] * 100), 1)
    m["20일선 5일상승(%)"] = round(float(ma20.iloc[-1] / ma20.iloc[-6] - 1) * 100, 1)
    m["52주고점 대비(%)"] = round(float(c.iloc[-1] / x.h.iloc[-250:].max() - 1) * 100, 1)
    m["거래량/60일평균"] = round(float(v.iloc[-1] / v60), 2) if v60 else 0.0
    m["10/30 골든크로스"] = "O" if gc else ""
    m["20일선 이격(%)"] = round(float(c.iloc[-1] / ma20.iloc[-1] - 1) * 100, 1)
    # 통과 여부와 부족분(기준 대비 비율, 근접 종목 선정용)
    ok = {2: m["ATR%"] >= ATR_MIN,
          3: m["20일선 5일상승(%)"] > MA20_UP_MIN,
          4: m["52주고점 대비(%)"] >= HI250_MIN,
          5: gc or m["거래량/60일평균"] > 1}
    short = {2: (ATR_MIN - m["ATR%"]) / ATR_MIN,
             3: (MA20_UP_MIN - m["20일선 5일상승(%)"]) / MA20_UP_MIN,
             4: (HI250_MIN - m["52주고점 대비(%)"]) / -HI250_MIN,
             5: 1 - m["거래량/60일평균"]}
    stage = 1
    for k in (2, 3, 4, 5):
        if not ok[k]:
            break
        stage = k
    m["_short"] = short
    return stage


def trade_plan(x):
    """7) 눌림목 매수가 / 4거래일 +10% 목표가 / 손절가"""
    c = float(x.c.iloc[-1])
    a = float(atr(x).iloc[-1])
    ma5, ma20 = float(x.c.rolling(5).mean().iloc[-1]), float(x.c.rolling(20).mean().iloc[-1])
    hi52 = float(x.h.iloc[-250:].max())
    buy = min(c, max(ma5, c - a))                 # 5일선 또는 종가-1ATR 중 높은 값
    return {"종가": tick(c), "ATR14": tick(a), "5일선": tick(ma5), "20일선": tick(ma20), "52주 고점": tick(hi52),
            "매수가": tick(buy), "목표가": tick(buy * (1 + TARGET)), "손절가": tick(buy * (1 - STOP)),
            "매수가 괴리(%)": round((buy / c - 1) * 100, 1)}


def analysis_text(b, plan, near=None):
    s = []
    if near:
        s.append(f"{near['label']} 단계 통과 종목이 없어, 이 단계에서 아깝게 탈락한 {near['count']}종목 중 "
                 f"래리 윌리엄스 점수가 가장 높은 종목입니다 ({near['miss']}).")
    s.append(f"{b['종목명']}({b['종목코드']}, {b['시장']}) 종가 {plan['종가']:,}원({b['등락률(%)']:+}%), "
             f"거래대금 {b['거래대금(억원)']:,}억원.")
    s.append(f"ATR14 {b['ATR%']}%로 4거래일 +10% 폭이 충분하고, 20일선이 5일 새 {b['20일선 5일상승(%)']:+}%, "
             f"52주 고점({plan['52주 고점']:,}원) 대비 {b['52주고점 대비(%)']}%, 거래량 60일평균의 {b['거래량/60일평균']}배"
             + (", 10/30 골든크로스" if b.get("10/30 골든크로스") == "O" else "") + ".")
    s.append(f"래리 윌리엄스: %R {b['Williams %R']} (3일 {b['%R 3일변화']:+}), UO {b['UO']} (3일 {b['UO 3일변화']:+})"
             + (", VIX Fix 공포 신호 최근 10일 내 발생" if b.get("VIX Fix 신호") == "O" else "")
             + f", 점수 {b['LW점수']}.")
    risk = []
    if b["Williams %R"] > -5:
        risk.append("%R -5 위 과열권")
    if b["20일선 이격(%)"] > 30:
        risk.append(f"20일선 이격 {b['20일선 이격(%)']}%")
    if b["UO"] > 75:
        risk.append("UO 75 초과")
    if b["등락률(%)"] > 15:
        risk.append(f"당일 {b['등락률(%)']:+}% 급등")
    if risk:
        s.append("주의: " + ", ".join(risk) + " → 추격보다 눌림 대기.")
    s.append(f"눌림목 매수 {plan['매수가']:,}원, 목표 {plan['목표가']:,}원(+10%, 4거래일), 손절 {plan['손절가']:,}원(-10%). "
             f"4거래일 안에 매수가가 오지 않으면 매수하지 않고, 매수 후 4거래일 안에 목표·손절이 없으면 정리합니다.")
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
            if x is None or len(x) < 130 or x.index[-1] != last_day:
                return 1, None, None
            m = {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                 "시가총액(억원)": int(row.mcap), "거래대금(억원)": int(row.value / 100),
                 "종가": int(x.c.iloc[-1]), "등락률(%)": round(float(x.c.iloc[-1] / x.c.iloc[-2] - 1) * 100, 2)}
            wr = williams_r(x)
            m["Williams %R"] = round(float(wr.iloc[-1]), 1)
            m["%R 3일변화"] = round(float(wr.iloc[-1] - wr.iloc[-4]), 1)
            stage = metrics(x, m)
            larry_williams(x, m)
            return stage, m, x
        except Exception as e:
            print(row.code, e, file=sys.stderr)
            return 1, None, None

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = [o for o in ex.map(work, f1.itertuples()) if o[1]]
    data = {m["종목코드"]: x for _, m, x in out}
    rank = lambda d: d.sort_values(["LW점수", "ATR%", "%R 3일변화"], ascending=False) \
        .reset_index(drop=True).rename(lambda i: i + 1)

    funnel = {STAGES[0]: int(len(f1))}
    for k in (2, 3, 4, 5):
        funnel[STAGES[k - 1]] = sum(1 for s, _, _ in out if s >= k)
    finals = pd.DataFrame([m for s, m, _ in out if s == 5])
    picks, best, near = pd.DataFrame(), None, None
    if not finals.empty:
        finals = rank(finals.drop(columns="_short"))
        picks = finals.head(PICK_N)
        best = picks.iloc[0].to_dict()
    else:
        # 프로젝트 규칙: 처음으로 0개가 된 단계에서 아깝게 탈락한 근접 종목 중 최적 1종목
        zero = next(k for k in (2, 3, 4, 5) if funnel[STAGES[k - 1]] == 0)
        pool = [m for s, m, _ in out if s == zero - 1]
        if pool:
            cand = sorted(pool, key=lambda m: m["_short"][zero])[:NEAR_N]
            for m in cand:
                m["부족분"] = round(m["_short"][zero] * 100, 1)
            ranked = rank(pd.DataFrame(cand).drop(columns="_short"))
            best = ranked.iloc[0].to_dict()
            col = {2: "ATR%", 3: "20일선 5일상승(%)", 4: "52주고점 대비(%)", 5: "거래량/60일평균"}[zero]
            near = {"stage": STAGES[zero - 1], "label": LABELS[STAGES[zero - 1]], "count": int(len(ranked)),
                    "miss": f"{col} {best[col]}",
                    "ranked": json.loads(ranked.to_json(orient="records", force_ascii=False))}
    funnel[STAGES[5]] = int(len(picks))
    plan = trade_plan(data[best["종목코드"]]) if best else None
    best_out = None
    if best:
        best = json.loads(pd.Series(best).to_json(force_ascii=False))
        best_out = {**best, "plan": plan, "analysis": analysis_text(best, plan, near)}

    ix7 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-8] - 1) * 100, 2) for k, v in idx.items()}
    ix1 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-2] - 1) * 100, 2) for k, v in idx.items()}
    day = last_day.strftime("%Y-%m-%d")
    names = picks["종목명"].tolist() if not picks.empty else []
    summary = ", ".join(names) if names else (
        f"통과 종목 없음 → {near['label']} 근접 {near['count']}종목 중 최적 1종목: {best['종목명']}"
        if near else "통과 종목 없음")
    status = {
        "criteria": "4일+10% 7단계", "run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "session": session_name(now), "date": day, "scanned": int(len(base)), "funnel": funnel,
        "hits": int(len(finals)), "picks": names, "summary": summary,
        "index_1d_pct": ix1, "index_7d_pct": ix7, "best": best_out, "near_miss": near}
    save(finals, day, status)
    return status


COLS = ["종목코드", "종목명", "시장", "종가", "등락률(%)", "거래대금(억원)", "ATR%", "20일선 5일상승(%)",
        "52주고점 대비(%)", "거래량/60일평균", "10/30 골든크로스", "Williams %R", "%R 3일변화", "UO", "UO 3일변화",
        "VIX Fix 신호", "20일선 이격(%)", "LW점수"]


def save(finals, day, status):
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    finals.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    md = lambda d: d.rename_axis("순위").to_markdown()
    f = status["funnel"]
    L = [f"# 급등 전 종목 찾기: 4거래일 +10% 후보 ({day}, {status['session']})", "",
         f"**{status['summary']}**", "",
         f"지수 당일: 코스피 {status['index_1d_pct']['KOSPI']:+}%, 코스닥 {status['index_1d_pct']['KOSDAQ']:+}% · "
         f"7일: 코스피 {status['index_7d_pct']['KOSPI']:+}%, 코스닥 {status['index_7d_pct']['KOSDAQ']:+}% · "
         f"보통주 {status['scanned']:,}개 스캔", "",
         "## 단계별 통과 종목 수", "", "| 단계 | 통과 종목 수 |", "|---|---:|"]
    L += [f"| {LABELS[k]} | {n} |" for k, n in f.items()]
    if not finals.empty:
        L += ["", "## 5단계 통과 종목 (래리 윌리엄스 점수·ATR% 순, 상위 4 = 매수 최적, 1위 = 최고 종목)", "",
              md(finals[[c for c in COLS if c in finals]])]
        finals.to_csv(os.path.join(OUT_DIR, f"screener_{day}.csv"), encoding="utf-8-sig", index_label="순위")
    nm = status.get("near_miss")
    if nm:
        ndf = pd.DataFrame(nm["ranked"]).rename(lambda i: i + 1)
        L += ["", f"## 통과 종목 없음 → {nm['label']} 단계 근접 {nm['count']}종목 (부족분: 기준 대비 %)", "",
              md(ndf[[c for c in COLS + ["부족분"] if c in ndf]])]
    b = status.get("best")
    if b:
        p = b["plan"]
        L += ["", f"## 최고 종목: {b['종목명']} ({b['종목코드']})", "", b["analysis"], "",
              "## 7단계 매매 가격", "", "| 구분 | 가격(원) | 근거 |", "|---|---:|---|",
              f"| 눌림목 매수 | {p['매수가']:,} | 5일선({p['5일선']:,})과 종가-1ATR({p['ATR14']:,}) 중 높은 값 (종가 대비 {p['매수가 괴리(%)']}%) |",
              f"| 목표 매도 | {p['목표가']:,} | 매수가 +10%, 4거래일 안 |",
              f"| 손절 | {p['손절가']:,} | 매수가 -10% |",
              f"| 참고: 52주 고점 | {p['52주 고점']:,} | |"]
    L += ["", "백테스트: 다음 날 시가 진입 기준 4거래일 +10% 선도달 학습 43.5% / 검증 48.1%, "
          "-10% 선도달도 약 45%. 투자 권유가 아닙니다."]
    text = "\n".join(L) + "\n"
    open(os.path.join(OUT_DIR, f"screener_{day}.md"), "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    run()
