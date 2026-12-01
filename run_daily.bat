@echo off
REM 매일 17:00 실행용 (Windows 작업 스케줄러 등록 명령은 아래 참고)
REM schtasks /Create /SC DAILY /ST 17:00 /TN "StockScreener" /TR "%~dp0run_daily.bat"
cd /d %~dp0
python -m pip install -q pandas requests pykrx tabulate
python screener.py
start "" reports
