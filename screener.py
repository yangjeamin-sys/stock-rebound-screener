# -*- coding: utf-8 -*-
"""
급등 후보 종목 스크리너 (매일 16시 KST 기준 분석)

[1] 강한 테마 + 지수 약세 때 버티는 종목 (10개)
    - 대상 테마: THEMES (초전도체, IT보안, 양자기술, 핵융합에너지, 딥페이크, 광섬유/광통신, 생체인식)
      종목 구성은 네이버 증권 테마에서 가져옴
    - 테마 강도: 테마 소속 종목(시총 1000억 이상) 동일가중 5일 수익률이 코스피·코스닥 5일 수익률보다 높으면 '강세 테마'
    - 코스피 15분봉(최근 5거래일)에서 코스피가 하락한 봉만 골라, 그 봉들에서 종목이
      오르거나 버틴 비율(버팀률)과 코스피 대비 초과수익(약세구간 초과수익)을 계산
    - 약세구간 초과수익 > 0 인 종목 중 강세 테마 우선, 점수 순 10개
[2] 반등 직전 종목 (10개)
    1) 3개월 이상 하락: 최근 250거래일 고점 -> 저점까지 63거래일 이상, 낙폭 20% 이상
    2) 후행스팬(오늘 종가를 26일 뒤로 그린 선)이 26일 전 주가선 아래에 있고,
       주가가 지금 수준이면 2~4거래일 뒤 주가선을 돌파 (3일 우선)
    3) 거래량: 오늘 거래량 > 60일 평균  또는  10일/30일 평균거래량 골든크로스(최근 3일 내)
    4) Williams Acc/Dist 가 EMA50 아래(음의 구름)이고, 간격이 좁아지는 속도로 5거래일 이내 상향 돌파 예상
[3] 1과 2의 교집합은 중점 분석. 1번 종목에는 2번 세부조건 충족 여부도 함께 표시
공통: 시가총액 1000억원 미만 제외

데이터: 네이버 일봉(fchart.stock.naver.com), 1분봉(api.stock.naver.com),
        종목·시총·테마 구성(m.stock.naver.com, 종목목록 실패 시 pykrx)
실행: python screener.py   (결과는 ./reports/)
필요 패키지: pip install pandas requests pykrx tabulate
"""
import os, re, sys, time, json, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
import pandas as pd

UA = {"User-Agent": "Mozilla/5.0"}
TOP_N = 10
DECLINE_DAYS = 63          # 약 3개월
MIN_DRAWDOWN = 0.20        # 고점 대비 20% 이상 하락
TARGET_DAYS = 3            # 후행스팬 돌파까지 남은 일수 목표
MIN_DAYS, MAX_DAYS = 2, 4  # 2~4거래일 뒤 돌파 예상 종목 (3일 우선)
MIN_TURNOVER = 3e8         # 20일 평균 거래대금 3억원 미만 제외
WAD_EMA = 50               # Williams A/D 지수이동평균 기간
WAD_CROSS_MAX = 5          # WAD 가 EMA50 을 이 거래일 이내 상향 돌파 예상
MIN_MCAP_EOK = 1000        # 시가총액 1000억원 미만 제외
INTRADAY_DAYS = 5          # 15분봉 분석 기간(거래일)
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")

# 사용자 지정 강세 테마 -> 네이버 테마명 매칭 키워드 (제외 키워드)
THEMES = {
    "초전도체": (["초전도"], []),
    "IT보안": (["보안주(정보)", "정보보안", "사이버보안", "보안솔루션"], ["물리"]),
    "양자기술": (["양자"], []),
    "핵융합에너지": (["핵융합"], []),
    "딥페이크": (["딥페이크", "딥보이스"], []),
    "광섬유/광통신": (["광통신", "광섬유", "광케이블"], []),
    "생체인식": (["생체인식", "지문인식", "홍채인식", "얼굴인식"], []),
}


# ---------------- 데이터 수집 ----------------
def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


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


def _fchart(symbol, timeframe, count):
    url = (f"https://fchart.stock.naver.com/sise.nhn?symbol={symbol}"
           f"&timeframe={timeframe}&count={count}&requestType=0")
    for _ in range(3):
        try:
            txt = requests.get(url, headers=UA, timeout=10).text
            items = re.findall(r'data="([^"]+)"', txt)
            if not items:
                return None
            df = pd.DataFrame([i.split("|")[:6] for i in items],
                              columns=["date", "open", "high", "low", "close", "volume"])
            intraday = len(df["date"].iloc[0]) >= 12
            df["date"] = pd.to_datetime(df["date"].str[:12 if intraday else 8],
                                        format="%Y%m%d%H%M" if intraday else "%Y%m%d")
            for c in ["open", "high", "low", "close", "volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df.set_index("date").dropna(subset=["close"])
        except Exception:
            time.sleep(1)
    return None


def daily_ohlcv(code, count=300):
    df = _fchart(code, "day", count)
    return None if df is None else df.dropna()


def intraday_15m(symbol):
    """네이버 1분봉 -> 15분봉 종가 (최근 INTRADAY_DAYS 거래일, 정규장 09:00~15:30)"""
    kind = "index" if symbol in ("KOSPI", "KOSDAQ") else "item"
    end = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    start = end - dt.timedelta(days=INTRADAY_DAYS * 2 + 4)
    url = (f"https://api.stock.naver.com/chart/domestic/{kind}/{symbol}/minute"
           f"?startDateTime={start:%Y%m%d}0900&endDateTime={end:%Y%m%d}1600")
    rows = None
    for _ in range(3):
        try:
            rows = requests.get(url, headers=UA, timeout=15).json()
            break
        except Exception:
            time.sleep(1)
    if not rows:
        return None
    s = pd.Series([_num(x.get("currentPrice")) for x in rows],
                  index=pd.to_datetime([x["localDateTime"][:12] for x in rows], format="%Y%m%d%H%M")).dropna()
    s = s[(s.index.time >= dt.time(9, 0)) & (s.index.time <= dt.time(15, 30))]
    days = sorted(set(s.index.date))[-INTRADAY_DAYS:]
    s = s[pd.Index(s.index.date).isin(days)]
    return s.resample("15min", label="right", closed="right").last().dropna()


def theme_members():
    """네이버 테마 목록에서 THEMES 키워드에 맞는 테마의 소속 종목 -> {code: {사용자테마}}, 매칭 테마명"""
    found = {}
    for page in range(1, 10):
        try:
            groups = requests.get(f"https://m.stock.naver.com/api/stocks/theme?page={page}&pageSize=100",
                                  headers=UA, timeout=10).json().get("groups", [])
        except Exception as e:
            print("테마 목록 오류:", e, file=sys.stderr)
            break
        if not groups:
            break
        for g in groups:
            nm = g["name"].strip()
            for ut, (kws, excl) in THEMES.items():
                if any(k in nm for k in kws) and not any(x in nm for x in excl):
                    found.setdefault(g["no"], (nm, set()))[1].add(ut)
    members, matched = {}, {}
    for no, (nm, uts) in found.items():
        codes = []
        for page in range(1, 5):
            try:
                st = requests.get(f"https://m.stock.naver.com/api/stocks/theme/{no}?page={page}&pageSize=100",
                                  headers=UA, timeout=10).json().get("stocks", [])
            except Exception as e:
                print("테마 상세 오류:", nm, e, file=sys.stderr)
                break
            codes += [x["itemCode"] for x in st]
            if len(st) < 100:
                break
        for ut in uts:
            matched.setdefault(ut, []).append(nm)
        for c in codes:
            members.setdefault(c, set()).update(uts)
    return members, matched


# ---------------- [2] 반등 직전 조건 ----------------
def rebound_metrics(df):
    """[2] 세부 조건 계산. 데이터 부족이면 None. 반환 dict 에 _pass(전체 통과) 와 조건별 O/X"""
    if df is None or len(df) < 130:
        return None
    c, v, h, l = df["close"], df["volume"], df["high"], df["low"]
    now = c.iloc[-1]
    out = {}

    win = c.iloc[-250:]
    hi_pos = int(win.values.argmax())
    lo_pos = hi_pos + int(win.iloc[hi_pos:].values.argmin())
    decline_days = lo_pos - hi_pos
    drawdown = 1 - win.iloc[lo_pos] / win.iloc[hi_pos]
    c1 = decline_days >= DECLINE_DAYS and drawdown >= MIN_DRAWDOWN

    ref_today = c.iloc[-27]
    days_to_cross = None
    if now <= ref_today:
        for k in range(1, MAX_DAYS + 1):
            if now > c.iloc[-27 + k]:
                days_to_cross = k
                break
    c2 = days_to_cross is not None and MIN_DAYS <= days_to_cross <= MAX_DAYS

    vol60 = v.iloc[-61:-1].mean()
    vol_ratio60 = v.iloc[-1] / vol60 if vol60 else 0
    ma10, ma30 = v.rolling(10).mean(), v.rolling(30).mean()
    diff = (ma10 - ma30).iloc[-4:]
    golden = bool((diff.iloc[:-1] <= 0).any() and diff.iloc[-1] > 0)
    c3 = vol_ratio60 > 1 or golden

    pc = c.shift(1)
    trh = pd.concat([h, pc], axis=1).max(axis=1)
    trl = pd.concat([l, pc], axis=1).min(axis=1)
    ad = (c - trl).where(c > pc, (c - trh).where(c < pc, 0.0)).fillna(0.0)
    wad = ad.cumsum()
    gap = wad - wad.ewm(span=WAD_EMA, adjust=False).mean()
    speed = (gap.iloc[-1] - gap.iloc[-4]) / 3
    wad_days = -gap.iloc[-1] / speed if (gap.iloc[-1] < 0 and speed > 0) else None
    c4 = (gap.iloc[-1] < 0 and speed > 0 and gap.iloc[-1] > gap.iloc[-2]
          and wad_days is not None and wad_days <= WAD_CROSS_MAX)

    turnover_ok = (c.iloc[-20:] * v.iloc[-20:]).mean() >= MIN_TURNOVER and v.iloc[-1] > 0
    out.update({
        "종가": int(now),
        "고점대비(%)": round(float(-drawdown) * 100, 1),
        "하락기간(일)": decline_days,
        "후행스팬 괴리(%)": round(float(now / ref_today - 1) * 100, 2),
        "돌파예상(일)": days_to_cross,
        "거래량/60일평균": round(float(vol_ratio60), 2),
        "10/30 거래량비": round(float(ma10.iloc[-1] / ma30.iloc[-1]), 2),
        "거래량 골든크로스": "O" if golden else "",
        "WAD-EMA50 간격(종가대비 %)": round(float(gap.iloc[-1] / now) * 100, 2),
        "WAD 돌파예상(일)": None if wad_days is None else round(float(wad_days), 1),
        "기준일": df.index[-1].strftime("%Y-%m-%d"),
        "_c": "".join("O" if x else "X" for x in (c1, c2, c3, c4)),
        "_pass": bool(c1 and c2 and c3 and c4 and turnover_ok),
    })
    return out


# ---------------- [1] 테마 강세 + 지수 약세 버팀 ----------------
def ret(s, n):
    return float(s.iloc[-1] / s.iloc[-1 - n] - 1) * 100 if s is not None and len(s) > n else float("nan")


def resilience(stock15, kospi15):
    """코스피 15분봉 하락 구간에서 종목의 버팀률(%)과 누적 초과수익(%p)"""
    df = pd.concat([stock15.rename("s"), kospi15.rename("k")], axis=1).dropna()
    r = df.pct_change()
    r = r[pd.Index(df.index.date) == pd.Index(df.index.date).to_series().shift(1).values]  # 장중 봉만
    weak = r[r["k"] < 0]
    if len(weak) < 5:
        return None
    return {"약세봉 수": int(len(weak)),
            "버팀률(%)": round(float((weak["s"] >= 0).mean()) * 100, 1),
            "약세구간 초과수익(%p)": round(float((weak["s"] - weak["k"]).sum()) * 100, 2),
            "약세구간 종목수익(%)": round(float(weak["s"].sum()) * 100, 2)}


def daily_resilience(sd, kd, n=20):
    """15분봉을 못 받을 때 대체: 최근 n일 중 코스피 하락일 기준"""
    df = pd.concat([sd["close"].rename("s"), kd["close"].rename("k")], axis=1).dropna().iloc[-n - 1:]
    r = df.pct_change().dropna()
    weak = r[r["k"] < 0]
    if len(weak) < 3:
        return None
    return {"약세봉 수": int(len(weak)),
            "버팀률(%)": round(float((weak["s"] >= 0).mean()) * 100, 1),
            "약세구간 초과수익(%p)": round(float((weak["s"] - weak["k"]).sum()) * 100, 2),
            "약세구간 종목수익(%)": round(float(weak["s"].sum()) * 100, 2)}


def theme_screen(tickers, kospi_d, kosdaq_d):
    members, matched = theme_members()
    print("매칭 테마:", matched, file=sys.stderr)
    info = tickers.set_index("code")
    codes = [c for c in members if c in info.index and info.at[c, "mcap"] >= MIN_MCAP_EOK]
    kospi15 = intraday_15m("KOSPI")
    mode = "15분봉" if kospi15 is not None and len(kospi15) > 20 else "일봉(15분봉 수신 실패)"

    def work(code):
        try:
            d = daily_ohlcv(code)
            if d is None or len(d) < 30:
                return None
            if mode == "15분봉":
                s15 = intraday_15m(code)
                res = resilience(s15, kospi15) if s15 is not None else None
            else:
                res = daily_resilience(d, kospi_d)
            return code, d, res
        except Exception as e:
            print(code, e, file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        got = [x for x in ex.map(work, codes) if x]

    idx5 = {"코스피": ret(kospi_d["close"], 5), "코스닥": ret(kosdaq_d["close"], 5)}
    idx1 = {"코스피": ret(kospi_d["close"], 1), "코스닥": ret(kosdaq_d["close"], 1)}
    rows, dailies = [], {}
    for code, d, res in got:
        dailies[code] = d
        rows.append({"종목코드": code, "종목명": info.at[code, "name"], "시장": info.at[code, "market"],
                     "시가총액(억원)": int(round(info.at[code, "mcap"])),
                     "테마": "/".join(sorted(members[code])),
                     "종가": int(d["close"].iloc[-1]),
                     "1일(%)": round(ret(d["close"], 1), 2), "5일(%)": round(ret(d["close"], 5), 2),
                     **(res or {})})
    allrows = pd.DataFrame(rows)

    # 테마 강도 (동일가중)
    tstats = []
    for ut in THEMES:
        sub = allrows[allrows["테마"].str.contains(re.escape(ut))] if not allrows.empty else allrows
        if sub.empty:
            tstats.append({"테마": ut, "네이버 테마": ", ".join(matched.get(ut, [])) or "(없음)",
                           "종목수": 0, "1일(%)": None, "5일(%)": None, "강세": ""})
            continue
        t1, t5 = sub["1일(%)"].mean(), sub["5일(%)"].mean()
        strong = t5 > max(idx5.values()) or (t1 > max(idx1.values()) and t5 > min(idx5.values()))
        tstats.append({"테마": ut, "네이버 테마": ", ".join(matched.get(ut, [])), "종목수": len(sub),
                       "1일(%)": round(t1, 2), "5일(%)": round(t5, 2), "강세": "O" if strong else ""})
    tstats = pd.DataFrame(tstats)
    strong_set = set(tstats.loc[tstats["강세"] == "O", "테마"])

    if allrows.empty or "약세구간 초과수익(%p)" not in allrows:
        return pd.DataFrame(), tstats, idx1, idx5, mode, dailies
    pick = allrows.dropna(subset=["약세구간 초과수익(%p)"]).copy()
    pick = pick[pick["약세구간 초과수익(%p)"] > 0]
    pick["강세테마"] = pick["테마"].apply(lambda t: "O" if any(x in strong_set for x in t.split("/")) else "")
    # 점수: 약세구간 초과수익 순위 + 버팀률 순위 + 5일 수익률 순위 (백분위 평균)
    pick["점수"] = (pick["약세구간 초과수익(%p)"].rank(pct=True) * 0.5
                  + pick["버팀률(%)"].rank(pct=True) * 0.3
                  + pick["5일(%)"].rank(pct=True) * 0.2).round(3)
    pick = pick.sort_values(["강세테마", "점수"], ascending=[False, False]).head(TOP_N).reset_index(drop=True)
    pick.index += 1
    return pick, tstats, idx1, idx5, mode, dailies


# ---------------- 실행 ----------------
def run():
    tickers = ticker_list()
    tickers = tickers[~tickers["name"].str.contains(r"스팩|ETN|리츠|우$|우B$|우\(전환\)", regex=True)]
    scanned = len(tickers)
    if scanned == 0:
        sys.exit("종목 목록을 받지 못했습니다 (데이터 소스 접속 실패)")
    if tickers["mcap"].notna().sum() > 500:
        big = tickers[tickers["mcap"] >= MIN_MCAP_EOK]
    else:
        print("시가총액 정보를 받지 못해 시총 필터를 건너뜀", file=sys.stderr)
        big = tickers.assign(mcap=tickers["mcap"].fillna(MIN_MCAP_EOK))
    print(f"대상 종목 {scanned}개, 시총 {MIN_MCAP_EOK}억 이상 {len(big)}개", file=sys.stderr)

    kospi_d, kosdaq_d = daily_ohlcv("KOSPI"), daily_ohlcv("KOSDAQ")

    # [1]
    theme, tstats, idx1, idx5, mode, theme_daily = theme_screen(big, kospi_d, kosdaq_d)

    # [2]
    def work(row):
        try:
            d = theme_daily.get(row.code)
            if d is None or len(d) < 250:
                d = daily_ohlcv(row.code)
            m = rebound_metrics(d)
            if m:
                return {"종목코드": row.code, "종목명": row.name, "시장": row.market,
                        "시가총액(억원)": int(round(row.mcap)), **m}
        except Exception as e:
            print(row.code, e, file=sys.stderr)
        return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        allm = pd.DataFrame([r for r in ex.map(work, big.itertuples()) if r])
    reb = allm[allm["_pass"]].copy() if not allm.empty else pd.DataFrame()
    if not reb.empty:
        reb["_rank"] = (reb["돌파예상(일)"] - TARGET_DAYS).abs()
        reb = (reb.sort_values(["_rank", "WAD 돌파예상(일)", "거래량/60일평균"], ascending=[True, True, False])
                  .drop(columns="_rank").head(TOP_N).reset_index(drop=True))
        reb.index += 1

    # [1] 종목에 [2] 세부조건 표시
    if not theme.empty and not allm.empty:
        cmap = allm.set_index("종목코드")["_c"]
        theme["2번조건(하락/후행/거래량/WAD)"] = theme["종목코드"].map(cmap).fillna("-")

    both = sorted(set(theme.get("종목코드", [])) & set(reb.get("종목코드", [])))
    day = kospi_d.index[-1].strftime("%Y-%m-%d")
    status = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(), "기준일": day,
              "scanned": int(scanned), "mcap_ok": int(len(big)), "hits": int(len(reb)),
              "theme_hits": int(len(theme)), "intersection": both, "theme_mode": mode,
              "kospi_1d": round(idx1["코스피"], 2), "kosdaq_1d": round(idx1["코스닥"], 2),
              "kospi_5d": round(idx5["코스피"], 2), "kosdaq_5d": round(idx5["코스닥"], 2)}
    save(day, theme, reb, tstats, both, allm, status)
    return theme, reb, both


def _md(df):
    if df is None or df.empty:
        return "_해당 종목 없음_"
    df = df[[c for c in df.columns if not c.startswith("_")]]
    try:
        return df.rename_axis("순위").to_markdown()
    except ImportError:
        return df.to_string()


def save(day, theme, reb, tstats, both, allm, status):
    os.makedirs(OUT_DIR, exist_ok=True)
    base = os.path.join(OUT_DIR, f"screener_{day}")
    clean = lambda d: d[[c for c in d.columns if not c.startswith("_")]] if not d.empty else d
    clean(reb).to_csv(base + ".csv", encoding="utf-8-sig", index_label="순위")
    clean(theme).to_csv(base + "_theme.csv", encoding="utf-8-sig", index_label="순위")
    clean(reb).rename_axis("순위").to_html(base + ".html", border=0)

    lines = [f"# 급등 후보 리포트 ({day}, 16시 기준)", "",
             f"코스피 1일 {status['kospi_1d']}% / 5일 {status['kospi_5d']}%, "
             f"코스닥 1일 {status['kosdaq_1d']}% / 5일 {status['kosdaq_5d']}%. "
             f"스캔 {status['scanned']}개, 시총 1000억 이상 {status['mcap_ok']}개.", "",
             "## 테마 강도", "", _md(tstats.set_index("테마")) if not tstats.empty else "_없음_", "",
             f"## 1. 지수 약세에도 버틴 강세 테마주 ({len(theme)}개, {status['theme_mode']})", "",
             "버팀률 = 코스피 15분봉 하락 봉에서 종목이 오르거나 보합인 비율. "
             "2번조건 = 3개월하락/후행스팬/거래량/WAD 충족 여부(O/X).", "", _md(theme), "",
             f"## 2. 반등 직전 종목 ({len(reb)}개)", "", _md(reb), "",
             "## 3. 교집합", ""]
    if both:
        for code in both:
            t = theme[theme["종목코드"] == code].iloc[0]
            r = reb[reb["종목코드"] == code].iloc[0]
            lines.append(f"- **{t['종목명']}({code})** 테마 {t['테마']}, 버팀률 {t['버팀률(%)']}%, "
                         f"약세구간 초과수익 {t['약세구간 초과수익(%p)']}%p, 후행스팬 {r['돌파예상(일)']}일 뒤 돌파 예상, "
                         f"WAD {r['WAD 돌파예상(일)']}일 뒤 양전 예상, 거래량 60일평균의 {r['거래량/60일평균']}배")
    else:
        lines.append("교집합 종목 없음.")
    lines += ["", "투자 권유가 아닙니다."]
    open(base + ".md", "w", encoding="utf-8").write("\n".join(lines) + "\n")

    clean(reb).to_json(os.path.join(OUT_DIR, "latest.json"), orient="records", force_ascii=False)
    clean(theme).to_json(os.path.join(OUT_DIR, "latest_theme.json"), orient="records", force_ascii=False)
    tstats.to_json(os.path.join(OUT_DIR, "latest_themes_strength.json"), orient="records", force_ascii=False)
    if not allm.empty:  # 교집합 근접 종목 확인용: 2번 조건 3개 이상 충족한 종목
        near = allm[allm["_c"].str.count("O") >= 3]
        clean(near.assign(조건=near["_c"])).to_json(os.path.join(OUT_DIR, "latest_near.json"),
                                                   orient="records", force_ascii=False)
    json.dump(status, open(os.path.join(OUT_DIR, "status.json"), "w"), ensure_ascii=False)
    print("\n".join(lines))


if __name__ == "__main__":
    run()
