"""Chạy hằng ngày (Task Scheduler): kiểm tra tất cả link + index, ghi log ra data/daily_check.log"""
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.checker import run_all  # noqa: E402

stats = run_all()
line = f"{datetime.now():%Y-%m-%d %H:%M} {stats}\n"
(ROOT / "data" / "daily_check.log").open("a", encoding="utf-8").write(line)
print(line, end="")
