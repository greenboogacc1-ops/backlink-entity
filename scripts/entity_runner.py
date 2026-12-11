"""Đi hồ sơ entity cho một web, từng nền tảng một — bán tự động.

  .venv\\Scripts\\python.exe -X utf8 scripts\\entity_runner.py vaileudecor.com --tier A

Script làm:  mở Chrome riêng của web này → mở trang đăng ký → (bạn tạo tài khoản) → điền tên, bio,
             website, handle → tô vàng nút Lưu → (bạn kiểm tra và bấm) → ghi URL hồ sơ vào app.
Script KHÔNG: bấm Lưu/Gửi/Đăng ký, nhập mật khẩu, giải CAPTCHA, nhập mã xác minh, tick điều khoản.

Chrome riêng: mỗi web một thư mục profile trong browser_profiles/<domain> (tách khỏi Chrome hằng ngày).
Lần đầu chạy, đăng nhập Gmail của web đó trong cửa sổ Chrome mở ra.
"""
from __future__ import annotations

import argparse
import io
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.autofill import fill_page, highlight, upload_logo  # noqa: E402
from app.db import connect, init_db  # noqa: E402

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
RECIPES = json.loads((ROOT / "data" / "recipes.json").read_text(encoding="utf-8-sig"))
PROFILES_DIR = ROOT / "browser_profiles"
ASSETS_DIR = ROOT / "data" / "assets"


# ---------------- tiện ích ----------------

def ask(prompt: str, default: str = "") -> str:
    try:
        v = input(prompt).strip()
    except EOFError:
        v = ""
    return v or default


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_chrome(domain: str, port: int) -> None:
    if port_open(port):
        return
    chrome = next((p for p in CHROME_PATHS if Path(p).exists()), None)
    if not chrome:
        sys.exit("Không tìm thấy chrome.exe")
    profile = PROFILES_DIR / domain
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([chrome, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
                      "--no-first-run", "--no-default-browser-check", "about:blank"])
    for _ in range(40):
        if port_open(port):
            return
        time.sleep(0.25)
    sys.exit("Chrome không mở được cổng điều khiển")


def prepare_logo(domain: str, logo_url: str | None) -> str | None:
    """Tải logo, đặt vào nền vuông 800x800 (đa số nền tảng cần ảnh vuông)."""
    if not logo_url:
        return None
    out = ASSETS_DIR / domain / "logo_square.png"
    if out.exists():
        return str(out)
    try:
        from PIL import Image
        r = httpx.get(logo_url, timeout=30, follow_redirects=True)
        r.raise_for_status()
        img = Image.open(io.BytesIO(r.content)).convert("RGBA")
        img.thumbnail((680, 680))
        canvas = Image.new("RGBA", (800, 800), (255, 255, 255, 255))
        canvas.paste(img, ((800 - img.width) // 2, (800 - img.height) // 2), img)
        out.parent.mkdir(parents=True, exist_ok=True)
        canvas.convert("RGB").save(out)
        return str(out)
    except Exception as e:  # noqa: BLE001
        print(f"  ! Không tải được logo: {e}")
        return None


def fmt(tpl: str | None, entity: dict, prop: dict) -> str | None:
    if not tpl:
        return None
    return tpl.replace("{handle}", entity.get("handle") or "HANDLE").replace("{domain}", prop["domain"])


# ---------------- dữ liệu ----------------

def load(domain_or_id: str, tier: str, only: list[str]):
    init_db()
    with connect() as conn:
        prop = conn.execute("SELECT * FROM property WHERE domain=? OR CAST(id AS TEXT)=?",
                            (domain_or_id.lower().removeprefix("www."), domain_or_id)).fetchone()
        if not prop:
            sys.exit(f"Chưa có web '{domain_or_id}' trong app. Thêm ở Dashboard trước.")
        entity = conn.execute("SELECT * FROM entity WHERE property_id=?", (prop["id"],)).fetchone()
        if not entity:
            sys.exit("Web chưa có hồ sơ entity. Bấm 'Lấy thông tin từ web' và Lưu hồ sơ trước.")
        plats = conn.execute(
            """SELECT f.*, (SELECT source_url FROM placement p WHERE p.property_id=? AND p.platform_id=f.id
                            AND p.status='live' LIMIT 1) AS existing
               FROM platform f WHERE f.active=1 AND f.entity_tier=? ORDER BY f.priority DESC""",
            (prop["id"], tier)).fetchall()
    plats = [dict(p) for p in plats if not only or any(o.lower() in p["name"].lower() for o in only)]
    return dict(prop), dict(entity), plats


def preflight(entity: dict) -> list[str]:
    problems = []
    if not entity.get("handle"):
        problems.append("Chưa có handle (username thống nhất)")
    if not entity.get("bio_short"):
        problems.append("Chưa có bio ngắn")
    if not entity.get("bio_long"):
        problems.append("Chưa có bio dài")
    if not entity.get("locked"):
        problems.append("Hồ sơ chưa được duyệt/khoá")
    return problems


def save_placement(prop: dict, platform_id: int, url: str, status: str = "live") -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO placement (property_id, platform_id, source_url, target_url, status)
                        VALUES (?,?,?,?,?)
                        ON CONFLICT(property_id, source_url) DO UPDATE SET status=excluded.status,
                            platform_id=excluded.platform_id""",
                     (prop["id"], platform_id, url, f"https://{prop['domain']}/", status))


# ---------------- vòng chạy ----------------

def run_platform(ctx, plat: dict, recipe: dict, prop: dict, entity: dict, logo: str | None, salt: int) -> str:
    name = plat["name"]
    print("\n" + "=" * 70)
    print(f"[{plat['entity_tier']}] {name}")
    if recipe.get("steps"):
        print("  Hướng dẫn: " + fmt(recipe["steps"], entity, prop))
    if plat.get("rules"):
        print("  Ghi chú:   " + plat["rules"][:300])
    if plat.get("existing"):
        print(f"  Đã có hồ sơ: {plat['existing']}")
        if ask("  Làm lại? [y/N] ").lower() != "y":
            return "đã có"
    if plat.get("needs_address") and not entity.get("address"):
        print("  → Bỏ qua: nền tảng cần địa chỉ thật mà hồ sơ chưa có địa chỉ.")
        return "bỏ qua (cần địa chỉ)"

    page = ctx.new_page()
    page.goto(fmt(recipe.get("signup"), entity, prop) or plat.get("submit_url") or plat["url"])
    page.bring_to_front()
    print("  1) Tạo tài khoản / đăng nhập trong cửa sổ Chrome (Google sign-up, mật khẩu, CAPTCHA, mã xác minh: bạn làm).")
    cmd = ask("  Nhấn Enter khi đã vào được tài khoản (s = bỏ qua, q = dừng): ").lower()
    if cmd in ("s", "q"):
        page.close()
        return "dừng" if cmd == "q" else "bỏ qua"

    while True:
        edit = fmt(recipe.get("edit"), entity, prop)
        if edit and ask(f"  2) Mở trang sửa hồ sơ {edit}? [Y/n] ").lower() != "n":
            page.goto(edit)
            page.wait_for_load_state("domcontentloaded")
            ask("     Mở đúng form sửa hồ sơ (nếu cần bấm 'Edit profile') rồi nhấn Enter: ")
        report = fill_page(page, entity, prop, salt)
        if report:
            for r in report:
                print(f"     - {r['key']:<8} {r['status']:<28} ← {r['label'][:60]}")
        else:
            print("     (không nhận ra ô nào để điền trên trang này)")
        if logo and ask("  Gán logo vào các ô chọn ảnh trên trang? [y/N] ").lower() == "y":
            print(f"     đã gán vào {upload_logo(page, logo)} ô")
        n = highlight(page, "Kiểm tra nội dung đã điền, chọn thêm mục còn thiếu (category…), rồi TỰ BẤM nút Lưu được tô vàng.")
        print(f"  3) Kiểm tra rồi tự bấm Lưu ({n} nút được tô vàng).")
        nxt = ask("  Enter = xong · f = điền lại trang hiện tại · s = bỏ qua: ").lower()
        if nxt == "f":
            recipe = {**recipe, "edit": None}
            continue
        if nxt == "s":
            page.close()
            return "bỏ qua"
        break

    if recipe.get("public") is False:
        page.close()
        print("  Không có URL công khai — không ghi vào đợt index.")
        return "xong (không URL)"
    guess = fmt(recipe.get("profile"), entity, prop) or page.url
    url = ask(f"  4) URL hồ sơ công khai [{guess}]: ", guess)
    save_placement(prop, plat["id"], url)
    print(f"  ✓ Đã ghi vào app: {url}")
    page.close()
    return "xong"


def main() -> None:
    ap = argparse.ArgumentParser(description="Đi hồ sơ entity bán tự động")
    ap.add_argument("site", help="domain hoặc id web trong app")
    ap.add_argument("--tier", default="A", choices=["A", "B", "C"])
    ap.add_argument("--only", default="", help="chỉ chạy các nền tảng có tên chứa chuỗi này, cách nhau bằng dấu phẩy")
    ap.add_argument("--port", type=int, default=9333)
    args = ap.parse_args()

    prop, entity, plats = load(args.site, args.tier, [o.strip() for o in args.only.split(",") if o.strip()])
    print(f"Web: {prop['name']} ({prop['domain']}) · Gmail: {prop.get('gmail') or '?'} · {len(plats)} nền tảng hạng {args.tier}")
    problems = preflight(entity)
    if problems:
        print("Cảnh báo hồ sơ: " + "; ".join(problems))
        if ask("Vẫn chạy? [y/N] ").lower() != "y":
            return

    start_chrome(prop["domain"], args.port)
    logo = prepare_logo(prop["domain"], entity.get("logo_path"))

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        ctx = browser.contexts[0]
        if ask("Chrome của web này đã đăng nhập đúng Gmail chưa? [Y/n] ").lower() == "n":
            p = ctx.new_page()
            p.goto("https://accounts.google.com/")
            ask(f"Đăng nhập {prop.get('gmail') or 'Gmail của web'} trong cửa sổ Chrome rồi nhấn Enter: ")

        results = []
        for i, plat in enumerate(plats):
            recipe = RECIPES.get(plat["name"], {})
            status = run_platform(ctx, plat, recipe, prop, entity, logo, salt=i)
            results.append((plat["name"], status))
            if status == "dừng":
                break

        print("\nTóm tắt:")
        for n, s in results:
            print(f"  {s:<22} {n}")
        browser.close()  # chỉ ngắt kết nối; cửa sổ Chrome vẫn mở


if __name__ == "__main__":
    main()
