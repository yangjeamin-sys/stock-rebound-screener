import requests, re
UA = {"User-Agent": "Mozilla/5.0"}
r = requests.get("https://finance.naver.com/sise/theme.naver?&page=1", headers=UA, timeout=10); r.encoding = "euc-kr"
t = r.text
for kw in ("type=theme", "group_detail", "no="):
    i = t.find(kw); print(kw, i, repr(t[max(0,i-300):i+200]) if i >= 0 else "")
print(re.findall(r'href="([^"]*theme[^"]*)"', t)[:10])
for u in ["https://api.stock.naver.com/chart/domestic/index/KOSPI/minute?startDateTime=202612010900&endDateTime=202612041530",
          "https://api.stock.naver.com/chart/domestic/index/KOSPI/minute",
          "https://fchart.stock.naver.com/sise.nhn?symbol=KOSPI&timeframe=minute&count=500&requestType=0",
          "https://polling.finance.naver.com/api/realtime/domestic/index/KOSPI"]:
    try:
        x = requests.get(u, headers=UA, timeout=10); print("URL", u, x.status_code, repr(x.text[:300]), repr(x.text[-200:]))
    except Exception as e: print(u, e)
m = requests.get("https://m.stock.naver.com/api/stocks/theme?page=1&pageSize=5", headers=UA, timeout=10); print("MTHEME", m.status_code, m.text[:600])
