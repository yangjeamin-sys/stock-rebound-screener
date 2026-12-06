import requests
UA = {"User-Agent": "Mozilla/5.0"}
for u in ["https://m.stock.naver.com/api/stocks/theme/537?page=1&pageSize=100",
          "https://m.stock.naver.com/api/stocks/theme?page=3&pageSize=100",
          "https://api.stock.naver.com/chart/domestic/item/005930/minute?startDateTime=202611280900&endDateTime=202612041530"]:
    x = requests.get(u, headers=UA, timeout=10); print("URL", u, x.status_code, len(x.text), repr(x.text[:700]))
