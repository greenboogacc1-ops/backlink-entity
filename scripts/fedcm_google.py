"""Bấm nút 'Continue with Google' kiểu FedCM (hộp chọn tài khoản là giao diện riêng của Chrome,
không nằm trong trang) và chọn tài khoản Gmail đang đăng nhập. Xử lý cả các hộp tiếp theo
(xác nhận, đồng ý) trong ~25 giây.

  python scripts\\fedcm_google.py <x> <y> [account_index]
"""
import sys

from playwright.sync_api import sync_playwright

x, y = float(sys.argv[1]), float(sys.argv[2])
idx = int(sys.argv[3]) if len(sys.argv) > 3 else 0

with sync_playwright() as pw:
    b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    page = [p for p in ctx.pages if not p.url.startswith("devtools://")][-1]
    start_pages = len(ctx.pages)
    cdp = ctx.new_cdp_session(page)
    events, closed = [], []
    cdp.on("FedCm.dialogShown", lambda e: events.append(e))
    cdp.on("FedCm.dialogClosed", lambda e: closed.append(e))
    cdp.send("FedCm.enable", {"disableRejectionDelay": True})
    try:
        cdp.send("FedCm.resetCooldown")
    except Exception:
        pass
    page.mouse.click(x, y)
    handled = 0
    for _ in range(100):  # ~25 giây
        page.wait_for_timeout(250)
        while handled < len(events):
            e = events[handled]
            handled += 1
            t = e.get("dialogType")
            print("Hộp:", t, "| tài khoản:", [a.get("email") for a in e.get("accounts", [])], "|", e.get("title", ""))
            try:
                if t in ("AccountChooser", "AutoReauthn"):
                    cdp.send("FedCm.selectAccount", {"dialogId": e["dialogId"], "accountIndex": idx})
                elif t == "ConfirmIdpLogin":
                    cdp.send("FedCm.clickDialogButton", {"dialogId": e["dialogId"], "dialogButton": "ConfirmIdpLoginContinue"})
                else:
                    print("  (loại hộp chưa xử lý)")
            except Exception as ex:
                print("  lỗi:", str(ex)[:150])
        if handled and (page.url != "https://www.pinterest.com/signup/" or len(ctx.pages) > start_pages):
            page.wait_for_timeout(3000)
            break
    print("Đóng hộp:", closed)
    print("URL:", page.url, "| số tab:", len(ctx.pages))
    page.screenshot(path=r"E:\backlink entity\data\shots\last.png")
    b.close()
