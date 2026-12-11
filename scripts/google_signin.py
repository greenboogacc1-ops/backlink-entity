"""Bấm nút đăng nhập bằng Google trên tab mới nhất và chọn Gmail của web.

  python -X utf8 scripts\\google_signin.py ["Continue with Google"]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from playwright.sync_api import sync_playwright  # noqa: E402

from auto_profiles import click_google, wait_human  # noqa: E402

text = sys.argv[1] if len(sys.argv) > 1 else "Continue with Google"
with sync_playwright() as pw:
    b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    host = sys.argv[2] if len(sys.argv) > 2 else ""
    pages = [p for p in ctx.pages if not p.url.startswith(("devtools://", "https://accounts.google", "chrome-error"))]
    page = [p for p in pages if host in p.url][-1]
    page.bring_to_front()
    print("Trang:", page.url[:80])
    click_google(ctx, page, text)
    wait_human(ctx, "Google")
    page.wait_for_timeout(5000)
    print("URL:", page.url)
    page.screenshot(path=str(Path(__file__).resolve().parent.parent / "data" / "shots" / "last.png"))
    b.close()
