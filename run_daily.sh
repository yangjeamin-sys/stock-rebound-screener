#!/bin/sh
# macOS/Linux: crontab -e 에 추가 ->  0 17 * * 1-5 /경로/run_daily.sh
cd "$(dirname "$0")" && python3 -m pip install -q pandas requests pykrx tabulate && python3 screener.py
