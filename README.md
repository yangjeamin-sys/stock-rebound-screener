# 급등 후보 종목 스크리너

3개월 이상 하락한 종목 중 일목균형표 후행스팬이 2~4거래일 뒤 주가선 돌파가 예상되고(3일 우선),
당일 거래량 > 60일 평균 또는 10/30일 평균거래량 골든크로스가 나왔으며,
Williams Acc/Dist 가 EMA50 아래(음의 구름)에서 5거래일 이내 상향 돌파(양의 구름 전환)가 예상되는 종목 중
시가총액 1000억원 이상인 종목 15개를 찾습니다.

- 매주 평일 15:35 KST GitHub Actions 자동 실행 (`.github/workflows/daily.yml`)
- 결과: `reports/latest.json`, `reports/screener_<날짜>.csv|md|html`
- 로컬 실행: `pip install pandas requests pykrx tabulate && python screener.py`

투자 권유가 아닙니다.
