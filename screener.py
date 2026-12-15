# -*- coding: utf-8 -*-
"""
급등 전 종목 찾기 스크리너: 지수 급락 뒤 과매도 반등 (다듬은 안 1)
(평일 08:00 장전 / 11:30 장중 / 16:00 장마감 하루 3회)

단계 (위에서부터 차례로 걸러냄, 단계마다 통과 종목 수를 기록)
 1) 코스피 보통주, 당일(장전 실행이면 직전 거래일) 거래대금 30억원 이상 (ETF·ETN·스팩·리츠·우선주 제외)
 2) 변동성: ATR14 / 종가 >= 10%
 3) 시장: 코스피 지수가 5거래일 전 대비 3% 넘게 하락
 4) 과매도: Ultimate Oscillator(7,14,28) < 40  (래리 윌리엄스)
 5) 순위: 거래대금 100억원 이상 우선, 그다음 UO 낮은 순 → 상위 4종목, 1위 = 최고 종목
 6) 매매: 다음 날 시가가 기준 종가보다 2% 넘게 갭하락으로 출발하면 시가 매수,
    목표 +11%, 손절 -10% (매수가 기준), 14거래일 안에 둘 다 없으면 정리

어느 단계에서 통과 종목이 0개가 되면(프로젝트 규칙) 그 단계에서 아깝게 탈락한 근접 종목
(기준까지의 부족분이 작은 순 5종목) 중 최적 1종목을 제시하고 분석한다.

근거: backtest/ (다음 날 시가 진입, 14거래일 +11%/-10% 선도달)
  학습 2026-02~09-11: 성공 74.1% / 손절 21.8% (170건), 검증 09-14~11-24: 74.5% / 25.5% (51건)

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
ATR_MIN = 10.0                # 2) ATR14/종가 %
IX5_MAX = -3.0                # 3) 코스피 5일 등락률 %
UO_MAX = 40.0                 # 4) Ultimate Oscillator
PREF_VALUE = 100              # 5) 우선 순위 거래대금(억원)
GAP, TARGET, STOP, HOLD = 0.02, 0.11, 0.10, 14
PICK_N, NEAR_N = 4, 5
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
KST = dt.timezone(dt.timedelta(hours=9))
STAGES = ["1_코스피거래대금30억", "2_ATR10", "3_지수5일하락", "4_UO40미만", "5_최적4종목"]
LABELS = {"1_코스피거래대금30억": "1) 코스피 거래대금 30억원 이상",
          "2_ATR10": "2) ATR14/종가 10% 이상",
          "3_지수5일하락": "3) 코스피 5일 -3% 넘게 하락",
          "4_UO40미만": "4) Ultimate Oscillator < 40",
          "5_최적4종목": "5) 거래대금·UO 순위 상위 4종목"}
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


def ultimate_osc(x):
    c, pc = x.c, x.c.shift()
    bp = c - np.minimum(x.l, pc)
    tr = np.maximum(x.h, pc) - np.minimum(x.l, pc)
    avg = lambda n: bp.rolling(n).sum() / tr.rolling(n).sum()
    return 100 * (4 * avg(7) + 2 * avg(14) + avg(28)) / 7


# ---------------- 단계 판정 ----------------
def metrics(x, m, ix5):
    """2~4단계 지표, 통과 단계, 기준까지의 부족분(근접 종목 선정용)"""
    c = x.c
    m["ATR%"] = round(float(atr(x).iloc[-1] / c.iloc[-1] * 100), 1)
    m["UO(7,14,28)"] = round(float(ultimate_osc(x).iloc[-1]), 1)
    m["5일 등락(%)"] = round(float(c.iloc[-1] / c.iloc[-6] - 1) * 100, 1)
    m["20일선 이격(%)"] = round(float(c.iloc[-1] / c.rolling(20).mean().iloc[-1] - 1) * 100, 1)
    ok = {2: m["ATR%"] >= ATR_MIN, 3: ix5 < IX5_MAX, 4: m["UO(7,14,28)"] < UO_MAX}
    short = {2: (ATR_MIN - m["ATR%"]) / ATR_MIN, 3: (ix5 - IX5_MAX) / -IX5_MAX,
             4: (m["UO(7,14,28)"] - UO_MAX) / UO_MAX}
    stage = 1
    for k in (2, 3, 4):
        if not ok[k]:
            break
        stage = k
    m["_short"] = short
    return stage


def trade_plan(x):
    """6) 다음 날 시가 갭하락 매수 조건, 목표가, 손절가 (매수 조건가 기준 예시)"""
    c = float(x.c.iloc[-1])
    trig = tick(c * (1 - GAP))
    return {"기준 종가": tick(c), "매수 조건(시가 이하)": trig, "목표가": tick(trig * (1 + TARGET)),
            "손절가": tick(trig * (1 - STOP)), "ATR14": tick(float(atr(x).iloc[-1])),
            "보유 기한(거래일)": HOLD}


def analysis_text(b, plan, ix5, near=None):
    s = []
    if near:
        s.append(f"{near['label']} 단계 통과 종목이 없어, 이 단계에서 아깝게 탈락한 {near['count']}종목 중 "
                 f"최적 1종목입니다 ({near['miss']}). 조건을 다 채우지 못했으므로 참고용입니다.")
    s.append(f"{b['종목명']}({b['종목코드']}) 종가 {plan['기준 종가']:,}원({b['등락률(%)']:+}%), "
             f"거래대금 {b['거래대금(억원)']:,}억원, 5일 {b['5일 등락(%)']:+}%.")
    s.append(f"코스피 5일 {ix5:+.1f}% 급락 속에 ATR {b['ATR%']}%의 고변동 종목이 "
             f"UO {b['UO(7,14,28)']}, Williams %R {b['Williams %R']}로 과매도 구간입니다.")
    if b["거래대금(억원)"] < PREF_VALUE:
        s.append(f"거래대금이 {PREF_VALUE}억원 미만이라 시가 체결이 불리할 수 있습니다.")
    s.append(f"다음 날 시가가 {plan['매수 조건(시가 이하)']:,}원 이하(-2% 넘는 갭하락)로 시작하면 시가 매수, "
             f"목표 매수가 +11%, 손절 -10%, {HOLD}거래일 안에 둘 다 없으면 정리합니다. "
             f"(예: {plan['매수 조건(시가 이하)']:,}원 매수 시 목표 {plan['목표가']:,}원, 손절 {plan['손절가']:,}원) "
             f"갭하락이 없으면 매수하지 않습니다.")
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
    start = (now - dt.timedelta(days=200)).strftime("%Y%m%d")
    ix = daily_ohlcv("KOSPI", start)
    kq = daily_ohlcv("KOSDAQ", start)
    if ix is None or len(ix) < 30:
        sys.exit("코스피 지수 데이터를 받지 못했습니다")
    last_day = ix.index[-1]
    ix5 = float(ix.c.iloc[-1] / ix.c.iloc[-6] - 1) * 100
    tl = ticker_list()
    if tl.empty:
        sys.exit("종목 목록을 받지 못했습니다")
    base = tl[tl.apply(is_common, axis=1) & (tl["market"] == "KOSPI")]
    f1 = base[base["value"] >= MIN_VALUE_MIL]
    print(f"전체 {len(tl)} / 코스피 보통주 {len(base)} / 거래대금 30억↑ {len(f1)} / 코스피 5일 {ix5:+.2f}%", file=sys.stderr)

    def work(row):
        try:
            x = daily_ohlcv(row.code, start)
            if x is None or len(x) < 40 or x.index[-1] != last_day:
                return 1, None, None
            m = {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                 "시가총액(억원)": int(row.mcap), "거래대금(억원)": int(row.value / 100),
                 "종가": int(x.c.iloc[-1]), "등락률(%)": round(float(x.c.iloc[-1] / x.c.iloc[-2] - 1) * 100, 2)}
            wr = williams_r(x)
            m["Williams %R"] = round(float(wr.iloc[-1]), 1)
            m["%R 3일변화"] = round(float(wr.iloc[-1] - wr.iloc[-4]), 1)
            stage = metrics(x, m, ix5)
            larry_williams(x, m)
            return stage, m, x
        except Exception as e:
            print(row.code, e, file=sys.stderr)
            return 1, None, None

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = [o for o in ex.map(work, f1.itertuples()) if o[1]]
    data = {m["종목코드"]: x for _, m, x in out}

    def rank(d):
        d = d.assign(_pref=(d["거래대금(억원)"] >= PREF_VALUE).astype(int))
        return d.sort_values(["_pref", "UO(7,14,28)", "ATR%"], ascending=[False, True, False]) \
            .drop(columns=["_pref"]).reset_index(drop=True).rename(lambda i: i + 1)

    funnel = {STAGES[0]: int(len(f1))}
    for k in (2, 3, 4):
        funnel[STAGES[k - 1]] = sum(1 for s, _, _ in out if s >= k)
    finals = pd.DataFrame([m for s, m, _ in out if s == 4])
    picks, best, near = pd.DataFrame(), None, None
    if not finals.empty:
        finals = rank(finals.drop(columns="_short"))
        picks = finals.head(PICK_N)
        best = picks.iloc[0].to_dict()
    else:
        zero = next(k for k in (2, 3, 4) if funnel[STAGES[k - 1]] == 0)
        pool = [m for s, m, _ in out if s == zero - 1]
        if pool:
            cand = sorted(pool, key=lambda m: (round(m["_short"][zero], 4), m["UO(7,14,28)"]))[:NEAR_N]
            for m in cand:
                m["부족분(%)"] = round(m["_short"][zero] * 100, 1)
            ranked = rank(pd.DataFrame(cand).drop(columns="_short"))
            best = ranked.iloc[0].to_dict()
            miss = {2: f"ATR {best['ATR%']}%", 3: f"코스피 5일 {ix5:+.1f}%",
                    4: f"UO {best['UO(7,14,28)']}"}[zero]
            near = {"stage": STAGES[zero - 1], "label": LABELS[STAGES[zero - 1]], "count": int(len(ranked)),
                    "miss": miss, "ranked": json.loads(ranked.to_json(orient="records", force_ascii=False))}
    funnel[STAGES[4]] = int(len(picks))
    plan = trade_plan(data[best["종목코드"]]) if best else None
    best_out = None
    if best:
        best = json.loads(pd.Series(best).to_json(force_ascii=False))
        best_out = {**best, "plan": plan, "analysis": analysis_text(best, plan, ix5, near)}
    pick_plans = [{"종목명": r["종목명"], "종목코드": r["종목코드"], **trade_plan(data[r["종목코드"]])}
                  for _, r in picks.iterrows()]

    idx = {"KOSPI": ix, "KOSDAQ": kq}
    ix7 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-8] - 1) * 100, 2) for k, v in idx.items() if v is not None}
    ix1 = {k: round(float(v.c.iloc[-1] / v.c.iloc[-2] - 1) * 100, 2) for k, v in idx.items() if v is not None}
    day = last_day.strftime("%Y-%m-%d")
    names = picks["종목명"].tolist() if not picks.empty else []
    summary = ", ".join(names) if names else (
        f"통과 종목 없음 → {near['label']} 근접 {near['count']}종목 중 최적 1종목: {best['종목명']}"
        if near else "통과 종목 없음")
    status = {
        "criteria": "안1 지수급락 과매도반등 (14일 +11%/-10%)", "run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "session": session_name(now), "date": day, "scanned": int(len(base)), "kospi_5d_pct": round(ix5, 2),
        "funnel": funnel, "hits": int(len(finals)), "picks": names, "pick_plans": pick_plans, "summary": summary,
        "index_1d_pct": ix1, "index_7d_pct": ix7, "best": best_out, "near_miss": near}
    save(finals, day, status)
    return status


COLS = ["종목코드", "종목명", "종가", "등락률(%)", "거래대금(억원)", "ATR%", "UO(7,14,28)", "Williams %R",
        "%R 3일변화", "5일 등락(%)", "20일선 이격(%)", "VIX Fix 신호", "LW점수"]


def save(finals, day, status):
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    finals.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    md = lambda d: d.rename_axis("순위").to_markdown()
    f = status["funnel"]
    L = [f"# 급등 전 종목 찾기: 지수 급락 뒤 과매도 반등 ({day}, {status['session']})", "",
         f"**{status['summary']}**", "",
         f"코스피 당일 {status['index_1d_pct']['KOSPI']:+}% · 5일 {status['kospi_5d_pct']:+}% · 7일 {status['index_7d_pct']['KOSPI']:+}% · "
         f"코스피 보통주 {status['scanned']:,}개 스캔", "",
         "## 단계별 통과 종목 수", "", "| 단계 | 통과 종목 수 |", "|---|---:|"]
    L += [f"| {LABELS[k]} | {n} |" for k, n in f.items()]
    if not finals.empty:
        L += ["", "## 4단계 통과 종목 (거래대금 100억↑ 우선, UO 낮은 순, 상위 4 = 매수 후보)", "",
              md(finals[[c for c in COLS if c in finals]])]
        finals.to_csv(os.path.join(OUT_DIR, f"screener_{day}.csv"), encoding="utf-8-sig", index_label="순위")
        L += ["", "## 상위 종목 매매 조건 (다음 날 시가 기준)", "",
              "| 종목 | 기준 종가 | 매수 조건(시가 이하) | 목표가(+11%) | 손절가(-10%) |", "|---|---:|---:|---:|---:|"]
        L += [f"| {p['종목명']}({p['종목코드']}) | {p['기준 종가']:,} | {p['매수 조건(시가 이하)']:,} | {p['목표가']:,} | {p['손절가']:,} |"
              for p in status["pick_plans"]]
    nm = status.get("near_miss")
    if nm:
        ndf = pd.DataFrame(nm["ranked"]).rename(lambda i: i + 1)
        L += ["", f"## 통과 종목 없음 → {nm['label']} 단계 근접 {nm['count']}종목 (부족분: 기준 대비 %)", "",
              md(ndf[[c for c in COLS + ["부족분(%)"] if c in ndf]])]
    b = status.get("best")
    if b:
        p = b["plan"]
        L += ["", f"## 최고 종목: {b['종목명']} ({b['종목코드']})", "", b["analysis"], "",
              "## 매매 가격", "", "| 구분 | 가격(원) | 근거 |", "|---|---:|---|",
              f"| 매수 조건 | 시가 {p['매수 조건(시가 이하)']:,} 이하 | 기준 종가 {p['기준 종가']:,}원 대비 -2% 넘는 갭하락 출발 시 시가 매수 |",
              f"| 목표 매도 | {p['목표가']:,} | 매수가 +11% (예시는 매수 조건가 기준) |",
              f"| 손절 | {p['손절가']:,} | 매수가 -10% |",
              f"| 보유 기한 | {p['보유 기한(거래일)']}거래일 | 목표·손절 모두 없으면 정리 |"]
    L += ["", "백테스트(14거래일 +11%/-10% 선도달): 학습 성공 74.1% / 손절 21.8%, 검증 74.5% / 25.5%. "
          "신호는 지수 급락 직후에만 나옵니다. 투자 권유가 아닙니다."]
    text = "\n".join(L) + "\n"
    open(os.path.join(OUT_DIR, f"screener_{day}.md"), "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    run()
