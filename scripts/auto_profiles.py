"""Tạo hồ sơ entity tự động cho một web: Pinterest, WordPress.com, Vimeo, Blogger.

Cách dùng (mở Chrome riêng của web, Gmail đã đăng nhập sẵn trong Chrome đó):

  python -X utf8 scripts\\auto_profiles.py vaileudecor.com
  python -X utf8 scripts\\auto_profiles.py vaileudecor.com --only pinterest,vimeo
  python -X utf8 scripts\\auto_profiles.py vaileudecor.com --dry       (chỉ kiểm tra, không tạo gì)

- Đăng ký bằng nút "Continue with Google" (không cần mật khẩu).
- Gặp CAPTCHA / xác minh: script dừng, hiện thông báo, chờ bạn xử lý trong Chrome rồi tự chạy tiếp.
- Nền tảng nào đã có link "live" trong app thì bỏ qua.
- Link tạo xong được ghi vào app (bảng placement).
- Ngày sinh (Pinterest) lấy từ biến BIRTHDATE trong .env, mặc định 02/02/1990.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from playwright.sync_api import Page, sync_playwright  # noqa: E402

from app import config  # noqa: E402,F401  (nạp .env)
from app.db import connect, init_db  # noqa: E402
from entity_runner import prepare_logo, start_chrome  # noqa: E402

PORT = 9333
SHOTS = ROOT / "data" / "shots"
BIRTHDATE = os.environ.get("BIRTHDATE", "02021990").replace("/", "")
CONSENT = re.compile(r"^(Tiếp tục|Continue|Allow|Cho phép)$")
HUMAN = re.compile(r"recaptcha|challenge|captcha|verify|xác minh", re.I)


# ---------------- tiện ích ----------------

def log(msg: str) -> None:
    print(msg, flush=True)


def shot(page: Page, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(SHOTS / f"{name}.png"))
    except Exception:  # noqa: BLE001
        pass


def needs_human(page: Page) -> bool:
    if HUMAN.search(page.url):
        return True
    try:
        return page.locator("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='arkoselabs']").count() > 0 \
            and page.locator("iframe[src*='recaptcha/api2/bframe'], iframe[title*='challenge']").count() > 0
    except Exception:  # noqa: BLE001
        return False


def wait_human(ctx, label: str, timeout: int = 900) -> None:
    """Nếu có tab nào đang ở trang CAPTCHA/xác minh thì chờ bạn xử lý."""
    t0, warned = time.time(), False
    while time.time() - t0 < timeout:
        blocked = [p for p in ctx.pages if not p.is_closed() and needs_human(p)]
        if not blocked:
            if warned:
                log("   ✓ Đã qua bước xác minh, chạy tiếp.")
            return
        if not warned:
            print("\a", end="")
            log(f"   ⚠ [{label}] Cần bạn: giải CAPTCHA / xác minh trong cửa sổ Chrome. Script đang chờ...")
            warned = True
        time.sleep(3)
    raise RuntimeError("Hết thời gian chờ xác minh")


def google_popup(ctx, before: set, timeout: int = 20) -> None:
    """Xử lý cửa sổ chọn tài khoản Google (dạng popup hoặc chuyển trang)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        pages = [p for p in ctx.pages if not p.is_closed() and "accounts.google.com" in p.url]
        if pages:
            g = pages[-1]
            g.wait_for_load_state("domcontentloaded")
            g.wait_for_timeout(1500)
            if needs_human(g):
                wait_human(ctx, "Google")
                continue
            acc = g.locator("[data-identifier]")
            if acc.count():
                acc.first.click()
                g.wait_for_timeout(3000)
                continue
            btn = g.get_by_role("button", name=CONSENT)
            if btn.count():
                btn.first.click()
                g.wait_for_timeout(4000)
                continue
            if "password" in g.url or g.locator("input[type=password]").count():
                print("\a", end="")
                log("   ⚠ Google hỏi mật khẩu: bạn nhập trong Chrome, script đang chờ...")
                g.wait_for_timeout(5000)
                continue
            g.wait_for_timeout(1500)
        else:
            return
    log("   (cửa sổ Google chưa đóng, tiếp tục kiểm tra trang chính)")


def fedcm_click(ctx, page: Page, locator) -> bool:
    """Nút Google kiểu FedCM: hộp chọn tài khoản là của Chrome, chọn qua CDP."""
    cdp = ctx.new_cdp_session(page)
    events: list = []
    cdp.on("FedCm.dialogShown", lambda e: events.append(e))
    cdp.send("FedCm.enable", {"disableRejectionDelay": True})
    try:
        cdp.send("FedCm.resetCooldown")
    except Exception:  # noqa: BLE001
        pass
    box = locator.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(40):
        if events:
            e = events[0]
            if e.get("dialogType") == "ConfirmIdpLogin":
                cdp.send("FedCm.clickDialogButton", {"dialogId": e["dialogId"], "dialogButton": "ConfirmIdpLoginContinue"})
            else:
                cdp.send("FedCm.selectAccount", {"dialogId": e["dialogId"], "accountIndex": 0})
            page.wait_for_timeout(5000)
            return True
        page.wait_for_timeout(250)
    return False


def click_google(ctx, page: Page, text: str = "Continue with Google") -> None:
    before = set(id(p) for p in ctx.pages)
    btn = page.get_by_text(text, exact=False).first
    # nút Google nằm trong iframe gsi -> FedCM
    if page.locator("iframe[src*='accounts.google.com/gsi/button']").count():
        frame_el = page.locator("iframe[src*='accounts.google.com/gsi/button']").first
        if fedcm_click(ctx, page, frame_el):
            return
    btn.click()
    page.wait_for_timeout(3000)
    google_popup(ctx, before)


def logged_in_already(page: Page, marker: str) -> bool:
    return marker in page.url


# ---------------- từng nền tảng ----------------

def do_pinterest(ctx, page: Page, e: dict, prop: dict, logo: str | None) -> str:
    handle = e["handle"]
    page.goto("https://www.pinterest.com/settings/edit-profile/")
    page.wait_for_timeout(4000)
    if "login" in page.url or "edit-profile" not in page.url:
        page.goto("https://www.pinterest.com/signup/")
        page.wait_for_timeout(4000)
        click_google(ctx, page)
        wait_human(ctx, "Pinterest")
        bd = page.locator("input[type=date], input[name*=birth], input[id*=birth]")
        if bd.count():
            bd.first.click()
            page.keyboard.type(BIRTHDATE)
            page.get_by_role("button", name=re.compile("Create account|Continue")).first.click()
            page.wait_for_timeout(5000)
        wait_human(ctx, "Pinterest")
    # chuyển Business
    page.goto("https://www.pinterest.com/business/convert/")
    page.wait_for_timeout(4000)
    cont = page.get_by_role("button", name="Continue")
    if cont.count():
        cont.first.click()
        page.wait_for_timeout(4000)
    if page.get_by_text("Online merchant or marketplace").count():
        page.get_by_text("Online merchant or marketplace").click()
        page.get_by_role("button", name="Next").click()
        page.wait_for_timeout(2500)
    if page.get_by_placeholder("Business or brand name").count():
        page.get_by_placeholder("Business or brand name").fill(e["brand_name"])
        page.locator("select").first.select_option(label="United States")
        page.get_by_placeholder("www.mywebsite.com").fill(f"https://www.{prop['domain']}/")
        page.get_by_role("button", name="Next").click()
        page.wait_for_timeout(2500)
    if page.get_by_text("Select up to 3 goals").count():
        page.get_by_text("Select up to 3 goals").click()
        page.wait_for_timeout(800)
        page.get_by_text("Drive traffic to your site", exact=True).click()
        page.wait_for_timeout(500)
        if not page.get_by_text("Grow brand awareness", exact=True).is_visible():
            page.get_by_text("Drive traffic to your site").first.click()
        page.get_by_text("Grow brand awareness", exact=True).click()
        page.mouse.click(120, 700)
        sels = page.locator("select")
        sels.nth(0).select_option(label="Fashion")
        sels.nth(1).select_option(label="I'm not sure yet")
        page.get_by_role("button", name=re.compile("Next|Done")).first.click()
        page.wait_for_timeout(3000)
    skip = page.get_by_text("Skip", exact=True)
    if skip.count():
        skip.first.click()
        page.wait_for_timeout(3000)
    # hồ sơ
    page.goto("https://www.pinterest.com/settings/edit-profile/")
    page.wait_for_timeout(4000)
    if page.locator("#business_name").count():
        page.fill("#business_name", e["brand_name"])
    page.fill("#about", (e["bio_long"] or e["bio_short"])[:500])
    page.fill("#website_url", f"https://www.{prop['domain']}/")
    page.fill("#username", handle)
    if page.locator("#partner_contact_email").count() and e.get("email"):
        page.fill("#partner_contact_email", e["email"])
    if page.locator("#partner_city").count():
        page.fill("#partner_city", "")
    page.get_by_role("button", name="Save").click()
    page.wait_for_timeout(3000)
    if logo:
        page.get_by_role("button", name="Change").first.click()
        page.wait_for_timeout(1500)
        page.locator("input[type=file]").first.set_input_files(logo)
        page.wait_for_timeout(4000)
    url = page.evaluate("() => location.origin") + "/" + page.input_value("#username") + "/"
    return url


def do_wordpress(ctx, page: Page, e: dict, prop: dict, logo: str | None) -> str:
    page.goto("https://wordpress.com/me")
    page.wait_for_timeout(4000)
    if "log-in" in page.url or "/me" not in page.url:
        page.goto("https://wordpress.com/start/account/user-social")
        page.wait_for_timeout(4000)
        click_google(ctx, page)
        wait_human(ctx, "WordPress")
        page.wait_for_timeout(8000)
        page.goto("https://wordpress.com/me")
        page.wait_for_timeout(4000)
    # hồ sơ tài khoản
    page.get_by_label(re.compile("Display name", re.I)).fill(e["brand_name"])
    page.locator("textarea").first.fill(e["bio_long"] or e["bio_short"])
    page.get_by_label(re.compile("Web address", re.I)).fill(f"https://www.{prop['domain']}/")
    page.get_by_role("button", name="Save").first.click()
    page.wait_for_timeout(3000)
    # tạo blog miễn phí
    page.goto("https://wordpress.com/start")
    page.wait_for_timeout(5000)
    page.locator("input[type=search], input").first.fill(e["handle"])
    page.get_by_role("button", name="Search domains").click()
    page.wait_for_timeout(6000)
    page.get_by_role("button", name="Skip").first.click()
    page.wait_for_timeout(5000)
    page.get_by_text("Start with Free").first.click()
    for _ in range(30):
        page.wait_for_timeout(2000)
        if "wp-admin" in page.url:
            break
    site = re.match(r"https://([^/]+)/", page.url).group(1)
    # tiêu đề + mô tả
    page.goto(f"https://{site}/wp-admin/options-general.php")
    page.wait_for_timeout(4000)
    page.fill("#blogname", e["brand_name"])
    page.fill("#blogdescription", e.get("tagline") or "")
    try:
        page.select_option("#timezone_string", "America/New_York")
    except Exception:  # noqa: BLE001
        pass
    page.locator("#submit").click()
    page.wait_for_timeout(3000)
    # mở công khai (launch)
    page.goto(f"https://wordpress.com/setup/launch-site/domains?siteSlug={site}")
    page.wait_for_timeout(6000)
    if page.get_by_text("Skip purchase").count():
        page.get_by_text("Skip purchase").click()
        page.wait_for_timeout(6000)
    if page.get_by_text("start with a free plan").count():
        page.get_by_text("start with a free plan").click()
        page.wait_for_timeout(8000)
    # bài giới thiệu
    page.goto(f"https://{site}/wp-admin/post-new.php")
    page.wait_for_timeout(7000)
    res = page.evaluate("""async (post) => {
        try { const r = await wp.apiFetch({path:'/wp/v2/posts', method:'POST', data: post}); return r.link; }
        catch (e) { return 'ERR ' + JSON.stringify(e).slice(0,200); }
    }""", {"title": intro_title(e), "content": intro_html(e, prop), "status": "publish"})
    if str(res).startswith("ERR"):
        log(f"   ! Không đăng được bài: {res}")
        return f"https://{site}/"
    return res


def do_vimeo(ctx, page: Page, e: dict, prop: dict, logo: str | None) -> str:
    page.goto("https://vimeo.com/settings/profile/general")
    page.wait_for_timeout(4000)
    if "settings" not in page.url:
        page.goto("https://vimeo.com/join")
        page.wait_for_timeout(4000)
        click_google(ctx, page)
        wait_human(ctx, "Vimeo")
        page.wait_for_timeout(4000)
        page.goto("https://vimeo.com/settings/profile/general")
        page.wait_for_timeout(4000)
    vis = page.locator('input[name="profile_discovery"]')
    if vis.count() and not vis.is_checked():
        page.get_by_text("Allow others to see your profile").click()
        page.wait_for_timeout(1500)
    page.fill('textarea[name="short_bio"]', (e["bio_short"] or "")[:160])
    page.locator("textarea").nth(1).fill(e["bio_long"] or "")
    page.fill('input[name="url_slug"]', e["handle"])
    if logo:
        page.locator("input[type=file]").first.set_input_files(logo)
        page.wait_for_timeout(4000)
    if not page.get_by_text(f"www.{prop['domain']}").count():
        page.get_by_text("+ Add a new link").click()
        page.wait_for_timeout(1000)
        page.fill('input[name="title"]', f"{e['brand_name']} – Official site")
        page.fill('input[name="url"]', f"https://www.{prop['domain']}/")
        page.fill('input[name="description"]', "Shop online")
        page.locator(".iris_modal").get_by_role("button", name="Save").click()
        page.wait_for_timeout(2500)
    page.locator('input[name="submit"]').click()
    page.wait_for_timeout(4000)
    slug = page.input_value('input[name="url_slug"]')
    # tên hiển thị
    page.goto("https://vimeo.com/settings/account/general")
    page.wait_for_timeout(4000)
    page.fill('input[name="display_name"]', e["brand_name"])
    page.locator('input[type=submit]').first.click()
    page.wait_for_timeout(3000)
    return f"https://vimeo.com/{slug}"


def do_blogger(ctx, page: Page, e: dict, prop: dict, logo: str | None) -> str:
    page.goto("https://www.blogger.com/onboarding")
    page.wait_for_timeout(5000)
    wait_human(ctx, "Blogger")
    if "accounts.google.com" in page.url:
        btn = page.get_by_role("button", name=re.compile("Tiếp theo|Next"))
        if btn.count():
            btn.first.click()
            page.wait_for_timeout(4000)
        wait_human(ctx, "Blogger")
        page.wait_for_timeout(4000)
    if page.get_by_label("Tiêu đề").count():
        page.get_by_label("Tiêu đề").fill(e["brand_name"])
        page.get_by_text("TIẾP THEO").click()
        page.wait_for_timeout(2500)
        inp = page.get_by_label("Địa chỉ")
        h = e["handle"]
        for cand in [f"{h}jerseys", f"{h}custom", f"{h}shop", f"{h}store", f"{h}blog"]:
            inp.fill("")
            inp.press_sequentially(cand, delay=30)
            page.wait_for_timeout(3000)
            page.get_by_text("TIẾP THEO").click()
            page.wait_for_timeout(3000)
            if page.get_by_label("Tên hiển thị").count():
                break
        page.get_by_label("Tên hiển thị").fill(e["brand_name"])
        page.get_by_text("HOÀN TẤT").click()
        page.wait_for_timeout(6000)
    m = re.search(r"/blog/posts/(\d+)", page.url)
    if not m:
        page.goto("https://www.blogger.com/")
        page.wait_for_timeout(5000)
        m = re.search(r"/blog/\w+/(\d+)", page.url)
    bid = m.group(1)
    page.goto(f"https://www.blogger.com/blog/posts/{bid}")
    page.wait_for_timeout(5000)
    page.locator("[aria-label*='bài đăng mới'], [aria-label*='New post']").first.click()
    page.wait_for_timeout(7000)
    page.locator("input[aria-label*='Tiêu đề'], input[aria-label*='Title']").first.fill(intro_title(e))
    body = None
    for f in page.frames:
        try:
            if f != page.main_frame and f.evaluate("() => document.designMode==='on' || document.body.isContentEditable"):
                body = f.locator("body")
        except Exception:  # noqa: BLE001
            pass
    body.click()
    body.evaluate("(el, h) => { el.innerHTML = h; }", intro_html(e, prop))
    page.keyboard.press("Control+End")
    page.keyboard.type(" ")
    page.wait_for_timeout(3000)
    page.get_by_role("button", name=re.compile("Đăng|Publish")).first.click()
    page.wait_for_timeout(2000)
    page.get_by_text(re.compile("XÁC NHẬN|CONFIRM")).click()
    page.wait_for_timeout(6000)
    page.goto(f"https://www.blogger.com/blog/posts/{bid}")
    page.wait_for_timeout(4000)
    link = page.locator("a[href*='.blogspot.com/20']").first
    return link.get_attribute("href") if link.count() else ""


PLATFORMS = {
    "pinterest": ("Pinterest", do_pinterest),
    "wordpress": ("WordPress", do_wordpress),
    "vimeo": ("Vimeo", do_vimeo),
    "blogger": ("Blogger", do_blogger),
}


# ---------------- nội dung chung ----------------

def intro_title(e: dict) -> str:
    return f"About {e['brand_name']} – {e.get('tagline') or 'Our Story'}"


def intro_html(e: dict, prop: dict) -> str:
    cats = [c.strip() for c in (e.get("categories") or "").split(",") if c.strip()]
    items = "".join(f"<li>{c}</li>" for c in cats)
    return (f"<p>{e['bio_long'] or e['bio_short']}</p>"
            + (f"<h2>What we make</h2><ul>{items}</ul>" if items else "")
            + f"<p>Visit <a href=\"https://www.{prop['domain']}/\">{prop['domain']}</a>.</p>")


# ---------------- app DB ----------------

def load(domain: str):
    init_db()
    with connect() as conn:
        prop = conn.execute("SELECT * FROM property WHERE domain=?", (domain,)).fetchone()
        if not prop:
            sys.exit(f"Chưa có web {domain} trong app")
        e = conn.execute("SELECT * FROM entity WHERE property_id=?", (prop["id"],)).fetchone()
        if not e or not e["handle"] or not e["bio_short"]:
            sys.exit("Hồ sơ entity chưa đủ (cần handle, bio). Điền trong app trước.")
        return dict(prop), dict(e)


def existing(prop: dict, plat_name: str) -> str | None:
    with connect() as conn:
        r = conn.execute("""SELECT p.source_url FROM placement p JOIN platform f ON f.id=p.platform_id
                            WHERE p.property_id=? AND p.status='live' AND lower(f.name) LIKE ? LIMIT 1""",
                         (prop["id"], f"%{plat_name.lower()}%")).fetchone()
        return r["source_url"] if r else None


def record(prop: dict, plat_name: str, url: str) -> None:
    with connect() as conn:
        row = conn.execute("SELECT id FROM platform WHERE lower(name) LIKE ? ORDER BY entity_tier IS NULL, id",
                           (f"%{plat_name.lower()}%",)).fetchone()
        conn.execute("""INSERT INTO placement (property_id, platform_id, source_url, target_url, status)
                        VALUES (?,?,?,?, 'live')
                        ON CONFLICT(property_id, source_url) DO UPDATE SET status='live'""",
                     (prop["id"], row["id"] if row else None, url, f"https://{prop['domain']}/"))


# ---------------- chạy ----------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("domain")
    ap.add_argument("--only", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    domain = a.domain.lower().removeprefix("www.")
    prop, e = load(domain)
    e["email"] = e.get("email_public") or ""
    keys = [k.strip() for k in a.only.split(",") if k.strip()] or list(PLATFORMS)
    logo = prepare_logo(domain, e.get("logo_path"))
    log(f"Web: {domain} | thương hiệu: {e['brand_name']} | handle: {e['handle']} | logo: {'có' if logo else 'không'}")

    todo = []
    for k in keys:
        name, fn = PLATFORMS[k]
        url = existing(prop, name)
        log(f" - {name}: {'đã có ' + url if url else 'sẽ tạo'}")
        if not url:
            todo.append((k, name, fn))
    if a.dry or not todo:
        return

    start_chrome(domain, a.port)
    results = []
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{a.port}")
        ctx = b.contexts[0]
        for k, name, fn in todo:
            log(f"\n=== {name} ===")
            page = ctx.new_page()
            try:
                url = fn(ctx, page, e, prop, logo)
                if url:
                    record(prop, name, url)
                    log(f"   ✓ Xong: {url}")
                    results.append((name, url))
                else:
                    log("   ! Không lấy được link, xem ảnh data/shots/" + k + ".png")
                    results.append((name, "LỖI"))
            except Exception as ex:  # noqa: BLE001
                shot(page, k)
                log(f"   ✗ Lỗi ở {name}: {str(ex).splitlines()[0][:200]}")
                log(f"     Ảnh màn hình: data/shots/{k}.png")
                traceback.print_exc(limit=1)
                results.append((name, "LỖI"))
        b.close()
    log("\nKẾT QUẢ:")
    for n, u in results:
        log(f"  {n}: {u}")


if __name__ == "__main__":
    main()
