# 급등 후보 종목 스크리너

매일(평일) 16:00 KST 기준으로 분석하고 17시까지 리포트합니다. 시가총액 1000억원 미만은 제외합니다.

1. **지수 약세에도 버틴 강세 테마주 10개**: 초전도체, IT보안, 양자기술, 핵융합에너지, 딥페이크, 광섬유/광통신, 생체인식 테마(네이버 테마 구성) 중
   코스피 15분봉(최근 5거래일)이 하락한 봉에서 오르거나 버틴 종목. 테마 5일 수익률이 코스피·코스닥보다 강한 테마를 우선합니다.
2. **반등 직전 종목 10개**: 3개월 이상 하락, 일목균형표 후행스팬이 2~4거래일 뒤 주가선 돌파 예상(3일 우선),
   당일 거래량 > 60일 평균 또는 10/30일 평균거래량 골든크로스, Williams Acc/Dist 가 EMA50 아래에서 5거래일 이내 상향 돌파 예상.
3. **교집합**: 1과 2에 모두 든 종목은 리포트에서 따로 분석합니다.

- GitHub Actions 자동 실행: 평일 16:00 KST (`.github/workflows/daily.yml`)
- 결과: `reports/screener_<날짜>.md`(전체 리포트), `reports/latest.json`(2번), `reports/latest_theme.json`(1번),
  `reports/latest_themes_strength.json`(테마 강도), `reports/latest_near.json`(2번 조건 3개 이상 충족), `reports/status.json`
- 로컬 실행: `pip install pandas requests pykrx tabulate && python screener.py`

투자 권유가 아닙니다.
