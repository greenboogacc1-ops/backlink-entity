"""Công cụ nhỏ để Claude điều khiển Chrome riêng của một web (mỗi lệnh chạy rồi thoát, Chrome vẫn mở).

  python scripts\\cdp.py launch vaileudecor.com      mở Chrome riêng của web (cổng 9333)
  python scripts\\cdp.py goto <url>                   mở url ở tab đang dùng
  python scripts\\cdp.py shot [file]                  chụp màn hình tab đang dùng
  python scripts\\cdp.py state                        url, tiêu đề, các ô nhập và nút đang hiển thị
  python scripts\\cdp.py click "<chữ trên nút>"       bấm phần tử có chữ đó (hoặc css=..., xy=x,y)
  python scripts\\cdp.py fill "<css>" "<giá trị>"     điền một ô
  python scripts\\cdp.py type "<chữ>"                 gõ chữ vào ô đang chọn
  python scripts\\cdp.py key Enter                    bấm phím
  python scripts\\cdp.py profile vaileudecor.com      điền hồ sơ chuẩn vào form đang mở (không bấm lưu)
  python scripts\\cdp.py upload "<css>" logo|<file>   gán ảnh cho ô chọn file
  python scripts\\cdp.py tabs | tab <n>               liệt kê / chuyển tab
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PORT = 9333
STATE_FILE = ROOT / "data" / "cdp_state.json"
SHOT_DIR = ROOT / "data" / "shots"

STATE_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > 0 && r.top < innerHeight; };
  const lab = el => (el.getAttribute('aria-label') || el.placeholder || el.name || el.id ||
    (el.labels && el.labels[0] && el.labels[0].innerText) || '').trim().slice(0, 60);
  const inputs = [...document.querySelectorAll('input, textarea, select, [contenteditable=true]')].filter(vis)
    .filter(e => !['hidden','submit','button'].includes(e.type)).slice(0, 40)
    .map(e => ({tag: e.tagName.toLowerCase(), type: e.type || '', label: lab(e),
               value: (e.type === 'password') ? (e.value ? '***' : '') : (e.value || e.innerText || '').slice(0, 40),
               css: e.id ? '#' + CSS.escape(e.id) : (e.name ? `${e.tagName.toLowerCase()}[name="${e.name}"]` : '')}));
  const buttons = [...document.querySelectorAll('button, [role=button], a[role=link], input[type=submit], a')]
    .filter(vis).map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().replace(/\s+/g,' '))
    .filter(t => t && t.length < 50);
  return {url: location.href, title: document.title, inputs, buttons: [...new Set(buttons)].slice(0, 60),
          text: document.body.innerText.replace(/\s+/g, ' ').slice(0, 1500)};
}
"""


def _save_state(d: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(d), encoding="utf-8")


def _load_state() -> dict:
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}


def _page(browser):
    ctx = browser.contexts[0]
    pages = [p for p in ctx.pages if not p.url.startswith("devtools://")]
    idx = _load_state().get("tab", -1)
    page = pages[idx] if pages and -len(pages) <= idx < len(pages) else (pages[-1] if pages else ctx.new_page())
    return ctx, pages, page


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]

    if cmd == "launch":
        from scripts.entity_runner import start_chrome
        start_chrome(args[0].lower().removeprefix("www."), PORT)
        _save_state({"domain": args[0].lower().removeprefix("www."), "tab": -1})
        print("Chrome đang mở cho", args[0])
        return

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
        ctx, pages, page = _page(browser)
        page.set_default_timeout(15000)

        if cmd == "tabs":
            for i, p in enumerate(pages):
                print(i, p.url[:100])
        elif cmd == "tab":
            st = _load_state(); st["tab"] = int(args[0]); _save_state(st)
            pages[int(args[0])].bring_to_front()
            print("tab", args[0], pages[int(args[0])].url)
        elif cmd == "goto":
            page.goto(args[0], wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            print(page.url)
        elif cmd == "shot":
            SHOT_DIR.mkdir(parents=True, exist_ok=True)
            out = Path(args[0]) if args else SHOT_DIR / "last.png"
            page.screenshot(path=str(out))
            print(out)
        elif cmd == "state":
            print(json.dumps(page.evaluate(STATE_JS), ensure_ascii=False, indent=1))
        elif cmd == "click":
            target = args[0]
            if target.startswith("css="):
                page.locator(target[4:]).first.click()
            elif target.startswith("xy="):
                x, y = map(float, target[3:].split(","))
                page.mouse.click(x, y)
            else:
                loc = page.get_by_role("button", name=target, exact=False)
                if loc.count() == 0:
                    loc = page.get_by_role("link", name=target, exact=False)
                if loc.count() == 0:
                    loc = page.get_by_text(target, exact=False)
                loc.first.click()
            page.wait_for_timeout(2500)
            # trang mới mở (popup đăng nhập Google…) → chuyển sang
            now = [p for p in ctx.pages if not p.url.startswith("devtools://")]
            if len(now) > len(pages):
                st = _load_state(); st["tab"] = -1; _save_state(st)
                print("Mở tab mới:", now[-1].url[:100])
            print(page.url if not page.is_closed() else "(tab đã đóng)")
        elif cmd == "fill":
            page.locator(args[0]).first.fill(args[1])
            print("ok")
        elif cmd == "type":
            page.keyboard.type(args[0], delay=20)
            print("ok")
        elif cmd == "key":
            page.keyboard.press(args[0])
            page.wait_for_timeout(1500)
            print(page.url)
        elif cmd == "profile":
            from app.autofill import fill_page
            from scripts.entity_runner import load
            prop, entity, _ = load(args[0], "A", [])
            salt = int(args[1]) if len(args) > 1 else 0
            for r in fill_page(page, entity, prop, salt):
                print(r)
        elif cmd == "upload":
            f = args[1]
            if f == "logo":
                from scripts.entity_runner import load, prepare_logo
                prop, entity, _ = load(_load_state()["domain"], "A", [])
                f = prepare_logo(prop["domain"], entity.get("logo_path"))
            page.locator(args[0]).first.set_input_files(f)
            print("đã gán", f)
        else:
            print(__doc__)
        browser.close()  # chỉ ngắt kết nối


if __name__ == "__main__":
    main()
