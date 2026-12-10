# 급등 후보 종목 스크리너

시가총액 1000억원 이상, 당일 거래대금 30억원 이상 코스피·코스닥 종목 중 아래 조건을 차례로 통과한 종목을 찾고, 매수 최적 4종목을 고릅니다.

1. 최근 7거래일 지수 대비 강세: 7일 수익률이 코스피·코스닥보다 모두 높고, 소속 지수보다 강한 일봉이 7일 중 4일 이상
2. Volume OSC(단기7, 장기14): 최근 7거래일 중 5일 이상 일봉 등락과 Volume OSC 증감이 같은 방향
3. Williams Acc/Dist 와 EMA50 구름이 음->양 전환 직전(5거래일 이내 예상)이거나 양의 구름 확장 중
4. 당일 거래량 > 60일 평균 거래량, 또는 10일/30일 평균거래량 골든크로스(최근 3일 내)
5. 이평선 5>20>60>120 정배열이 된 지 10거래일 이내(정배열 초입)
6. 래리 윌리엄스 지표로 현재가 매수 최적 4개 선별: Williams %R(14)이 낮고(바닥권), %R 과 Ultimate Oscillator 가 3일간 올라오는 종목 우선. 과열(%R > -20 또는 UO > 70)은 뒤로. 그중 1위를 최적 1종목으로 표시

표기: 통과 종목이 4개 이하면 통과 종목만, 넘치면 4개 + 괄호 안에 넘치는 종목 수 (예: `A, B, C, D (3)`)

- 평일 장 마감 후 GitHub Actions 자동 실행, 16시 KST 리포트 (`.github/workflows/daily.yml`)
  - 예약 실행이 늦게 시작되는 경우가 많아 15:35~16:10 사이 여러 번 예약하고, 이미 오늘 리포트가 있으면 건너뜀
  - 즉시 실행: Actions 탭에서 `Run workflow` 또는 `POST /repos/{owner}/{repo}/actions/workflows/daily.yml/dispatches`
- 결과: `reports/status.json`(단계별 통과 수, 오늘의 종목 요약), `reports/latest.json`, `reports/screener_<날짜>.md|csv|html`
- 로컬 실행: `pip install pandas requests pykrx tabulate && python screener.py`

투자 권유가 아닙니다.
