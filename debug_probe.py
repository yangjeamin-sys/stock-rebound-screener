import requests, re, sys
sys.path.insert(0, '.')
import screener as S
UA = S.UA
r = requests.get("https://finance.naver.com/sise/theme.naver?&page=1", headers=UA, timeout=10)
print("THEME status", r.status_code, len(r.text)); r.encoding = "euc-kr"
i = r.text.find("sise_group_detail"); print(repr(r.text[i-200:i+300]))
for sym in ("KOSPI", "005930"):
    t = requests.get(f"https://fchart.stock.naver.com/sise.nhn?symbol={sym}&timeframe=minute&count=3000&requestType=0", headers=UA, timeout=10).text
    items = re.findall(r'data="([^"]+)"', t); print("MIN", sym, len(items), items[:2], items[-2:])
s = S.intraday_15m("KOSPI"); print("15m", None if s is None else (len(s), s.tail(3)))
d = S.daily_ohlcv("416180"); print(d.tail(3)); print(S.rebound_metrics(d))
k = S.daily_ohlcv("KOSPI"); print(k.tail(3))
