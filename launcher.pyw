"""Mở app bằng một cú nhấp (dùng cho icon trên Desktop).

Chạy server ẩn nếu chưa chạy, rồi mở app trong cửa sổ riêng của Edge/Chrome.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"


def server_up() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def start_server() -> None:
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    exe = str(pyw if pyw.exists() else sys.executable)
    log = open(ROOT / "data" / "app.log", "a", encoding="utf-8")
    subprocess.Popen(
        [exe, "-X", "utf8", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=ROOT, stdout=log, stderr=log,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
    )
    for _ in range(60):
        if server_up():
            return
        time.sleep(0.5)


def open_window() -> None:
    candidates = [
        shutil.which("msedge"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidates:
        if c and os.path.exists(c):
            subprocess.Popen([c, f"--app={URL}", "--window-size=1300,900"])
            return
    webbrowser.open(URL)


if __name__ == "__main__":
    if not server_up():
        start_server()
    open_window()
