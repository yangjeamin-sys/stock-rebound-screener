# -*- coding: utf-8 -*-
"""
급등 후보 종목 스크리너 (일목균형표 후행스팬 돌파 임박 + 거래량 조건)

조건
 1) 3개월 이상 하락: 최근 250거래일 고점 -> 이후 저점까지 63거래일(약 3개월) 이상 걸렸고 낙폭 20% 이상
 2) 후행스팬(오늘 종가를 26일 뒤로 그린 선)이 아직 26일 전 주가선 아래에 있으나,
    주가가 오늘 수준을 유지하면 3거래일 뒤 주가선을 뚫는 상태 (2~4거래일 뒤, 3일에 가까울수록 우선)
 3) 거래량: 오늘 거래량 > 60일 평균 거래량  또는  10일 평균거래량이 30일 평균거래량을 최근 3일 내 골든크로스
 4) Williams Acc/Dist(WAD) 와 그 50일 지수이동평균(EMA50) 사이 구름이 음(WAD<EMA50)에서 양으로 바뀌기 직전:
    오늘 WAD 가 아직 EMA50 아래이고, 최근 3일간 간격이 좁아지는 중이며,
    최근 3일 평균 속도로 WAD_CROSS_MAX 거래일 이내에 EMA50 을 상향 돌파할 것으로 추정되는 종목
 5) 시가총액 1000억원 미만 제외
결과: 상위 15종목을 CSV / Markdown / HTML 로 저장

데이터: 네이버 금융 공개 차트 데이터(fchart.stock.naver.com), 종목목록은 네이버 증권(m.stock.naver.com) -> 실패 시 pykrx
실행: python screener.py            (결과는 ./reports/ 폴더)
필요 패키지: pip install pandas requests pykrx
"""
import os, re, sys, time, json, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
import pandas as pd

UA = {"User-Agent": "Mozilla/5.0"}
TOP_N = 15
DECLINE_DAYS = 63          # 약 3개월
MIN_DRAWDOWN = 0.20        # 고점 대비 20% 이상 하락
TARGET_DAYS = 3            # 후행스팬 돌파까지 남은 일수 목표
MIN_DAYS, MAX_DAYS = 2, 4  # 2~4거래일 뒤 돌파 예상 종목 (3일 우선)
MIN_TURNOVER = 3e8         # 20일 평균 거래대금 3억원 미만 제외
WAD_EMA = 50               # Williams A/D 지수이동평균 기간
WAD_CROSS_MAX = 5          # WAD 가 EMA50 을 이 거래일 이내 상향 돌파 예상
MIN_MCAP_EOK = 1000        # 시가총액 1000억원 미만 제외
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")


# ---------------- 데이터 수집 ----------------
def ticker_list():
    """네이버 증권 모바일 API(시가총액순) -> 실패 시 pykrx"""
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
        # 네이버 marketValue 단위 자동 판별 -> 억원 (삼성전자급 최댓값 기준)
        mx = df["mcap"].max()
        if mx > 1e11:
            df["mcap"] = df["mcap"] / 1e8      # 원
        elif mx > 1e8:
            df["mcap"] = df["mcap"] / 100      # 백만원
        print("시총(억원) 최댓값:", df["mcap"].max(), file=sys.stderr)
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


def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


def daily_ohlcv(code, count=300):
    url = (f"https://fchart.stock.naver.com/sise.nhn?symbol={code}"
           f"&timeframe=day&count={count}&requestType=0")
    for _ in range(3):
        try:
            txt = requests.get(url, headers=UA, timeout=10).text
            items = re.findall(r'data="([^"]+)"', txt)
            if not items:
                return None
            df = pd.DataFrame([i.split("|") for i in items],
                              columns=["date", "open", "high", "low", "close", "volume"])
            df["date"] = pd.to_datetime(df["date"])
            for c in ["open", "high", "low", "close", "volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df.set_index("date").dropna()
        except Exception:
            time.sleep(1)
    return None


# ---------------- 조건 계산 ----------------
def evaluate(df):
    """조건을 계산해 dict 반환 (조건 불충족이면 None)"""
    if df is None or len(df) < 130:
        return None
    c, v = df["close"], df["volume"]
    if (c.iloc[-20:] * v.iloc[-20:]).mean() < MIN_TURNOVER or v.iloc[-1] == 0:
        return None

    # 1) 3개월 이상 하락
    win = c.iloc[-250:]
    hi_pos = int(win.values.argmax())
    after = win.iloc[hi_pos:]
    lo_pos = hi_pos + int(after.values.argmin())
    decline_days = lo_pos - hi_pos
    drawdown = 1 - win.iloc[lo_pos] / win.iloc[hi_pos]
    if decline_days < DECLINE_DAYS or drawdown < MIN_DRAWDOWN:
        return None

    # 2) 후행스팬 돌파 임박 : 오늘 종가 vs 26일 전 주가선
    #    후행스팬(t) = close[t], 비교 대상 주가선 = close[t-26]
    #    k일 뒤에는 비교 대상이 close[t-26+k] 로 바뀜 -> 주가가 그대로면 처음으로 넘는 k를 찾음
    now = c.iloc[-1]
    ref_today = c.iloc[-27]                 # 26거래일 전(오늘 포함 기준)
    if now > ref_today:                     # 이미 돌파 -> 제외
        return None
    days_to_cross = None
    for k in range(1, MAX_DAYS + 1):
        if now > c.iloc[-27 + k]:
            days_to_cross = k
            break
    if days_to_cross is None or not (MIN_DAYS <= days_to_cross <= MAX_DAYS):
        return None
    chikou_gap = now / ref_today - 1        # 음수 = 아직 아래

    # 3) 거래량 조건
    vol60 = v.iloc[-61:-1].mean()
    vol_ratio60 = v.iloc[-1] / vol60 if vol60 else 0
    ma10, ma30 = v.rolling(10).mean(), v.rolling(30).mean()
    diff = (ma10 - ma30).iloc[-4:]
    golden = bool((diff.iloc[:-1] <= 0).any() and diff.iloc[-1] > 0)
    if not (vol_ratio60 > 1 or golden):
        return None

    # 4) Williams Acc/Dist 가 EMA50 상향 돌파 직전 (음의 구름 -> 양의 구름)
    h, l = df["high"], df["low"]
    pc = c.shift(1)
    trh = pd.concat([h, pc], axis=1).max(axis=1)
    trl = pd.concat([l, pc], axis=1).min(axis=1)
    ad = (c - trl).where(c > pc, (c - trh).where(c < pc, 0.0)).fillna(0.0)
    wad = ad.cumsum()
    ema = wad.ewm(span=WAD_EMA, adjust=False).mean()
    gap = wad - ema                          # 음수 = 음의 구름
    if gap.iloc[-1] >= 0:                    # 이미 양의 구름 -> 제외
        return None
    speed = (gap.iloc[-1] - gap.iloc[-4]) / 3
    if speed <= 0 or gap.iloc[-1] <= gap.iloc[-2]:   # 간격이 좁아지는 중이어야 함
        return None
    wad_days = -gap.iloc[-1] / speed
    if wad_days > WAD_CROSS_MAX:
        return None

    return {
        "종가": int(now),
        "고점대비(%)": round(float(-drawdown) * 100, 1),
        "하락기간(일)": decline_days,
        "후행스팬 괴리(%)": round(float(chikou_gap) * 100, 2),
        "돌파예상(일)": days_to_cross,
        "거래량/60일평균": round(float(vol_ratio60), 2),
        "10/30 거래량비": round(float(ma10.iloc[-1] / ma30.iloc[-1]), 2),
        "거래량 골든크로스": "O" if golden else "",
        "WAD-EMA50 간격(종가대비 %)": round(float(gap.iloc[-1] / now) * 100, 2),
        "WAD 돌파예상(일)": round(float(wad_days), 1),
        "기준일": df.index[-1].strftime("%Y-%m-%d"),
    }


def run():
    tickers = ticker_list()
    tickers = tickers[~tickers["name"].str.contains(r"스팩|ETN|리츠|우$|우B$|우\(전환\)", regex=True)]
    scanned = len(tickers)
    if tickers["mcap"].notna().sum() > 500:  # 시총 정보가 있으면 1000억 미만 제외
        tickers = tickers[tickers["mcap"] >= MIN_MCAP_EOK]
    else:
        print("시가총액 정보를 받지 못해 시총 필터를 건너뜀", file=sys.stderr)
    print(f"대상 종목 {scanned}개, 시총 {MIN_MCAP_EOK}억 이상 {len(tickers)}개", file=sys.stderr)

    def work(row):
        try:
            r = evaluate(daily_ohlcv(row.code))
            if r:
                mcap = None if pd.isna(row.mcap) else int(round(row.mcap))
                return {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                        "시가총액(억원)": mcap, **r}
        except Exception as e:
            print(row.code, e, file=sys.stderr)
        return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        hits = [r for r in ex.map(work, tickers.itertuples()) if r]

    res = pd.DataFrame(hits)
    os.makedirs(OUT_DIR, exist_ok=True)
    status = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "scanned": int(scanned), "mcap_ok": int(len(tickers)), "hits": int(len(res))}
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w"), ensure_ascii=False)
    if scanned == 0:
        sys.exit("종목 목록을 받지 못했습니다 (데이터 소스 접속 실패)")
    if res.empty:
        print("조건을 만족하는 종목이 없습니다.")
        res.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
        return res
    res["_rank"] = (res["돌파예상(일)"] - TARGET_DAYS).abs()
    res = (res.sort_values(["_rank", "WAD 돌파예상(일)", "거래량/60일평균"], ascending=[True, True, False])
              .drop(columns="_rank").head(TOP_N).reset_index(drop=True))
    res.index += 1
    save(res)
    return res


def save(res):
    os.makedirs(OUT_DIR, exist_ok=True)
    day = res["기준일"].iloc[0]
    base = os.path.join(OUT_DIR, f"screener_{day}")
    res.to_csv(base + ".csv", encoding="utf-8-sig", index_label="순위")
    try:
        md = res.rename_axis("순위").to_markdown()
    except ImportError:          # tabulate 미설치 시
        md = res.to_string()
    open(base + ".md", "w", encoding="utf-8").write(f"# 급등 후보 {len(res)}선 ({day})\n\n{md}\n")
    res.rename_axis("순위").to_html(base + ".html", border=0)
    res.to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    print(res.to_string())
    print("저장:", base + ".csv")


if __name__ == "__main__":
    run()
