# -*- coding: utf-8 -*-
"""
급등 후보 종목 스크리너 (매일 장 마감 후 실행, 16시 KST 리포트)

조건 (위에서부터 차례로 걸러냄)
 0) 시가총액 1000억원 미만, 당일 거래대금 30억원 미만 제외 (스팩/ETN/리츠/우선주 제외)
 1) 최근 7거래일 지수 대비 강세 (7일 누적 수익률 > 코스피·코스닥, 지수보다 강한 일봉 7일 중 4일 이상)
 2) Volume OSC(7,14): 최근 7거래일 중 5일 이상 일봉 등락과 Volume OSC 증감이 같은 방향
 3) Williams A/D 와 EMA50 구름이 음->양 전환 직전(5거래일 이내 예상) 이거나 양의 구름 확장 중
 4) 오늘 거래량 > 60일 평균  또는  10일/30일 평균거래량 최근 3일 내 골든크로스
 5) 이평선 5>20>60>120 정배열이 된 지 10거래일 이내(정배열 초입)
 6) 일목 후행스팬이 26일 전 주가선을 2~4거래일 뒤 돌파 예상
 7) 래리 윌리엄스 지표(%R, %R 3일변화, UO 3일변화)로 현재가 매수 최적 4종목 (과열은 뒤로)
표기: 통과 종목이 4개 이하면 통과한 종목만, 5개 이상이면 4개 + 괄호 안에 넘치는 종목 수

데이터: 네이버 금융 일봉(fchart.stock.naver.com), 종목·시총(m.stock.naver.com, 실패 시 pykrx)
실행: python screener.py   (결과는 ./reports/)
필요 패키지: pip install pandas requests pykrx tabulate
"""
import os, re, sys, time, json, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
import pandas as pd

UA = {"User-Agent": "Mozilla/5.0"}
PICK_N = 4                 # 최종 선별 종목 수
RS_DAYS = 7                # 지수 대비 강세 비교 기간(거래일)
RS_MIN_WIN_DAYS = 4        # 7일 중 지수보다 강한 일봉 최소 일수
TARGET_DAYS = 3            # 후행스팬 돌파까지 남은 일수 목표
MIN_DAYS, MAX_DAYS = 2, 4  # 2~4거래일 뒤 돌파 예상
MIN_TURNOVER = 30e8        # 일거래대금(당일) 30억원 미만 제외
VOSC_SHORT, VOSC_LONG = 7, 14  # Volume OSC 단기/장기
VOSC_MIN_MATCH = 5         # 최근 7일 중 일봉과 Volume OSC 가 같은 방향인 최소 일수
WAD_EMA = 50               # Williams A/D 지수이동평균 기간
WAD_CROSS_MAX = 5          # WAD 가 EMA50 을 이 거래일 이내 상향 돌파 예상
MIN_MCAP_EOK = 1000        # 시가총액 1000억원 미만 제외
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
KST = dt.timezone(dt.timedelta(hours=9))
STAGES = ["1_지수대비강세", "2_VolumeOSC", "3_WAD", "4_거래량", "5_정배열초입", "6_후행스팬"]
SKIP_CHIKOU = os.environ.get("SKIP_CHIKOU") == "1"  # 6단계(후행스팬) 건너뛰기
ALIGN_MAX_DAYS = 10        # 정배열이 된 지 10거래일 이내 = 초입


# ---------------- 데이터 수집 ----------------
def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


def ticker_list():
    """네이버 증권 모바일 API(시가총액순) -> 실패 시 pykrx. mcap 단위: 억원"""
    rows = []
    for m in ("KOSPI", "KOSDAQ"):
        for page in range(1, 40):
            url = f"https://m.stock.naver.com/api/stocks/marketValue/{m}?page={page}&pageSize=100"
            try:
                stocks = requests.get(url, headers=UA, timeout=10).json().get("stocks", [])
            except Exception as e:
                print("네이버 목록 오류:", e, file=sys.stderr)
                break
            if not stocks:
                break
            rows += [(x["itemCode"], x["stockName"], m, _num(x.get("marketValue")))
                     for x in stocks if x.get("stockEndType", "stock") == "stock"]
    if len(rows) > 500:
        df = pd.DataFrame(rows, columns=["code", "name", "market", "mcap"]).drop_duplicates("code")
        mx = df["mcap"].max()           # 단위 자동 판별 -> 억원
        if mx > 1e11:
            df["mcap"] = df["mcap"] / 1e8
        elif mx > 1e8:
            df["mcap"] = df["mcap"] / 100
        return df
    print(f"네이버 목록 {len(rows)}개뿐, pykrx로 대체", file=sys.stderr)
    from pykrx import stock
    today = dt.date.today().strftime("%Y%m%d")
    rows = []
    for m in ("KOSPI", "KOSDAQ"):
        cap = stock.get_market_cap(today, market=m)["시가총액"]
        for t in stock.get_market_ticker_list(today, market=m):
            rows.append((t, stock.get_market_ticker_name(t), m, cap.get(t, float("nan")) / 1e8))
    return pd.DataFrame(rows, columns=["code", "name", "market", "mcap"]).drop_duplicates("code")


def daily_ohlcv(symbol, count=300):
    url = (f"https://fchart.stock.naver.com/sise.nhn?symbol={symbol}"
           f"&timeframe=day&count={count}&requestType=0")
    for _ in range(3):
        try:
            txt = requests.get(url, headers=UA, timeout=10).text
            items = re.findall(r'data="([^"]+)"', txt)
            if not items:
                return None
            df = pd.DataFrame([i.split("|")[:6] for i in items],
                              columns=["date", "open", "high", "low", "close", "volume"])
            df["date"] = pd.to_datetime(df["date"].str[:8], format="%Y%m%d")
            for c in ["open", "high", "low", "close", "volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df.set_index("date").dropna(subset=["close"])
        except Exception:
            time.sleep(1)
    return None


# ---------------- 조건 계산 ----------------
def evaluate(df, idx):
    """조건을 차례로 계산. (통과한 마지막 단계 번호 0~6, 지표 dict) 반환. 6 = 전체 통과"""
    if df is None or len(df) < 130:
        return 0, None
    df = df.dropna()
    c, v, h, l = df["close"], df["volume"], df["high"], df["low"]
    if c.iloc[-1] * v.iloc[-1] < MIN_TURNOVER or v.iloc[-1] == 0:
        return 0, None
    own = idx["own"]
    if df.index[-1] != own.index[-1]:
        return 0, None
    now = c.iloc[-1]

    # 1) 최근 7거래일 지수 대비 강세
    r = c.pct_change().iloc[-RS_DAYS:]
    ir = own.pct_change().reindex(r.index)
    win_days = int((r > ir).sum())
    ret7 = c.iloc[-1] / c.iloc[-RS_DAYS - 1] - 1
    excess = ret7 - max(idx["KOSPI7"], idx["KOSDAQ7"])
    if not (excess > 0 and win_days >= RS_MIN_WIN_DAYS):
        return 0, None
    m = {"7일수익률(%)": round(float(ret7) * 100, 2),
         "지수대비 초과(%p)": round(float(excess) * 100, 2),
         "강한일봉(7일중)": win_days}

    # 2) Volume OSC(7,14): 최근 7거래일 일봉 방향과 Volume OSC 방향이 같은(정방향)
    es, el = v.ewm(span=VOSC_SHORT, adjust=False).mean(), v.ewm(span=VOSC_LONG, adjust=False).mean()
    vosc = (es - el) / el * 100
    dp, dv = c.diff().iloc[-RS_DAYS:], vosc.diff().iloc[-RS_DAYS:]
    match = int((((dp > 0) & (dv > 0)) | ((dp < 0) & (dv < 0))).sum())
    if match < VOSC_MIN_MATCH:
        return 1, None
    m.update({"VolumeOSC": round(float(vosc.iloc[-1]), 1), "VOSC 정방향(7일중)": match})

    # 3) Williams A/D vs EMA50: 음->양 구름 전환 직전 또는 양의 구름 확장 중
    pc = c.shift(1)
    trh = pd.concat([h, pc], axis=1).max(axis=1)
    trl = pd.concat([l, pc], axis=1).min(axis=1)
    ad = (c - trl).where(c > pc, (c - trh).where(c < pc, 0.0)).fillna(0.0)
    wad = ad.cumsum()
    gap = wad - wad.ewm(span=WAD_EMA, adjust=False).mean()   # 음수 = 음의 구름
    speed = (gap.iloc[-1] - gap.iloc[-4]) / 3
    if gap.iloc[-1] < 0:
        if speed <= 0 or gap.iloc[-1] <= gap.iloc[-2] or -gap.iloc[-1] / speed > WAD_CROSS_MAX:
            return 2, None
        wad_state = f"전환직전({-gap.iloc[-1] / speed:.1f}일)"
    else:
        if not (speed > 0 and gap.iloc[-1] > gap.iloc[-2]):
            return 2, None
        wad_state = "양의구름 확장"
    m["WAD"] = wad_state

    # 4) 거래량
    vol60 = v.iloc[-61:-1].mean()
    vol_ratio60 = v.iloc[-1] / vol60 if vol60 else 0
    ma10, ma30 = v.rolling(10).mean(), v.rolling(30).mean()
    diff = (ma10 - ma30).iloc[-4:]
    golden = bool((diff.iloc[:-1] <= 0).any() and diff.iloc[-1] > 0)
    if not (vol_ratio60 > 1 or golden):
        return 3, None
    m.update({"거래량/60일평균": round(float(vol_ratio60), 2),
              "거래량 골든크로스": "O" if golden else ""})

    # 5) 이평선 5>20>60>120 정배열 초입: 오늘 정배열이고, 정배열이 된 지 ALIGN_MAX_DAYS 거래일 이내
    ma = {n: c.rolling(n).mean() for n in (5, 20, 60, 120)}
    aligned = (ma[5] > ma[20]) & (ma[20] > ma[60]) & (ma[60] > ma[120])
    if not aligned.iloc[-1]:
        return 4, None
    run_len = 0
    for x in aligned.iloc[::-1]:
        if not x:
            break
        run_len += 1
    if run_len > ALIGN_MAX_DAYS:
        return 4, None
    m["정배열(일째)"] = run_len

    # 6) 후행스팬 돌파 2~4일 전: 후행스팬(t)=close[t], 비교 주가선=close[t-26]
    ref_today = c.iloc[-27]
    days_to_cross = None if now > ref_today else next(
        (k for k in range(1, MAX_DAYS + 1) if now > c.iloc[-27 + k]), None)
    if not SKIP_CHIKOU and (days_to_cross is None or not (MIN_DAYS <= days_to_cross <= MAX_DAYS)):
        return 5, None
    m.update({"후행스팬 괴리(%)": round(float(now / ref_today - 1) * 100, 2),
              "후행스팬 돌파예상(일)": days_to_cross})

    # 7) 래리 윌리엄스 지표 (순위 계산용)
    hh, ll = h.rolling(14).max(), l.rolling(14).min()
    wr = (hh - c) / (hh - ll) * -100
    bp, tr = c - trl, trh - trl
    avg = lambda n: bp.rolling(n).sum() / tr.rolling(n).sum()
    uo = 100 * (4 * avg(7) + 2 * avg(14) + avg(28)) / 7
    m.update({"Williams %R": round(float(wr.iloc[-1]), 1),
              "%R 3일변화": round(float(wr.iloc[-1] - wr.iloc[-4]), 1),
              "UO": round(float(uo.iloc[-1]), 1),
              "UO 3일변화": round(float(uo.iloc[-1] - uo.iloc[-4]), 1),
              "종가": int(now), "기준일": df.index[-1].strftime("%Y-%m-%d")})
    return 6, m


def index_info():
    kospi, kosdaq = daily_ohlcv("KOSPI", 60), daily_ohlcv("KOSDAQ", 60)
    if kospi is None or kosdaq is None:
        sys.exit("코스피/코스닥 지수 데이터를 받지 못했습니다")
    r7 = lambda s: s["close"].iloc[-1] / s["close"].iloc[-RS_DAYS - 1] - 1
    return {"KOSPI": kospi["close"], "KOSDAQ": kosdaq["close"],
            "KOSPI7": float(r7(kospi)), "KOSDAQ7": float(r7(kosdaq))}


def pick_best(res):
    """래리 윌리엄스 지표로 현재가 매수 최적 순위 (점수 낮을수록 우선, 과열 종목은 뒤로)"""
    rk = pd.concat([
        res["Williams %R"].rank(),
        res["%R 3일변화"].rank(ascending=False),
        res["UO 3일변화"].rank(ascending=False),
    ], axis=1).mean(axis=1)
    hot = (res["Williams %R"] > -20) | (res["UO"] > 70)
    res = res.assign(점수=rk.round(2), 과열=hot.map({True: "O", False: ""}))
    res = res.sort_values(["과열", "점수", "Williams %R"], ascending=[True, True, True])
    return res.reset_index(drop=True).rename(lambda i: i + 1)


def summary_line(res):
    """프로젝트 표기 규칙: 4개 이하면 전부, 넘치면 4개 + (넘치는 수)"""
    if res.empty:
        return "통과 종목 없음"
    names = ", ".join(res["종목명"].head(PICK_N))
    extra = len(res) - PICK_N
    return names + (f" ({extra})" if extra > 0 else "")


def run():
    idx = index_info()
    tickers = ticker_list()
    tickers = tickers[~tickers["name"].str.contains(r"스팩|ETN|리츠|우$|우B$|우\(전환\)", regex=True)]
    scanned = len(tickers)
    if scanned == 0:
        sys.exit("종목 목록을 받지 못했습니다 (데이터 소스 접속 실패)")
    if tickers["mcap"].notna().sum() > 500:
        tickers = tickers[tickers["mcap"] >= MIN_MCAP_EOK]
    else:
        print("시가총액 정보를 받지 못해 시총 필터를 건너뜀", file=sys.stderr)
    print(f"대상 종목 {scanned}개, 시총 {MIN_MCAP_EOK}억 이상 {len(tickers)}개", file=sys.stderr)

    def work(row):
        try:
            stage, m = evaluate(daily_ohlcv(row.code), {**idx, "own": idx[row.market]})
            if m:
                mcap = None if pd.isna(row.mcap) else int(round(row.mcap))
                m = {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                     "시가총액(억원)": mcap, **m}
            return stage, m
        except Exception as e:
            print(row.code, e, file=sys.stderr)
            return 0, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        out = list(ex.map(work, tickers.itertuples()))

    funnel = {"0_시총1000억이상": int(len(tickers))}  # 거래대금 30억 필터는 1단계에 포함
    for i, name in enumerate(STAGES, start=1):
        funnel[name] = sum(1 for s, _ in out if s >= i)
    res = pd.DataFrame([m for _, m in out if m])
    if not res.empty:
        res = pick_best(res)
    day = idx["KOSPI"].index[-1].strftime("%Y-%m-%d")
    line = summary_line(res)
    status = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(), "date": day,
              "scanned": int(scanned), "funnel": funnel, "hits": int(len(res)),
              "picks": [] if res.empty else res["종목명"].head(PICK_N).tolist(), "summary": line,
              "index_7d_pct": {"KOSPI": round(idx["KOSPI7"] * 100, 2),
                               "KOSDAQ": round(idx["KOSDAQ7"] * 100, 2)}}
    save(res, day, status)
    return res


def save(res, day, status):
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    res.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    base = os.path.join(OUT_DIR, f"screener_{day}")
    f = status["funnel"]
    lines = [f"# 급등 후보 ({day})", "",
             f"**오늘의 종목: {status['summary']}**", "",
             f"지수 7일 수익률: 코스피 {status['index_7d_pct']['KOSPI']}%, "
             f"코스닥 {status['index_7d_pct']['KOSDAQ']}%", "",
             "| 단계 | 통과 종목 수 |", "|---|---:|"]
    labels = {"0_시총1000억이상": "시총 1000억 이상", "1_지수대비강세": "1) 7거래일 지수 대비 강세",
              "2_VolumeOSC": "2) Volume OSC(7,14) 정방향", "3_WAD": "3) WAD 양전환 직전/양의 구름 확장",
              "4_거래량": "4) 거래량 조건", "5_정배열초입": "5) 이평 5·20·60·120 정배열 초입",
              "6_후행스팬": "6) 후행스팬 돌파 2~4일 전"}
    lines += [f"| {labels[k]} | {n} |" for k, n in f.items()]
    if not res.empty:
        try:
            md = res.rename_axis("순위").to_markdown()
        except ImportError:
            md = res.to_string()
        lines += ["", "## 통과 종목 (점수 낮을수록 우선)", "", md]
        res.to_csv(base + ".csv", encoding="utf-8-sig", index_label="순위")
        res.rename_axis("순위").to_html(base + ".html", border=0)
    lines += ["", "투자 권유가 아닙니다."]
    open(base + ".md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    run()
