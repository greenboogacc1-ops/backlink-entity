"""Điền hồ sơ thương hiệu vào form đang mở — KHÔNG bấm lưu/gửi, KHÔNG đụng mật khẩu, CAPTCHA, checkbox.

Cách làm: một đoạn JS quét mọi ô nhập (input, textarea, contenteditable) trong trang và các iframe,
đọc nhãn (label, aria-label, placeholder, name, id) để đoán ô đó là gì, gắn data-bl-key,
rồi Playwright điền bằng locator.fill() (hoạt động với form React/Vue).
"""
from __future__ import annotations

import json

from playwright.sync_api import Frame, Page

# Thứ tự quan trọng: khoá đầu tiên khớp sẽ được chọn
CLASSIFY_JS = r"""
() => {
  const RULES = [
    ["skip",     /pass(word)?|captcha|otp|verification|code|search|coupon|card|cvv|birth|age|phone|mobile|e-?mail/i],
    ["handle",   /user ?name|handle|vanity|custom url|public url|profile url|page url|@/i],
    ["website",  /website|web site|site url|your url|^url$|link|homepage|domain/i],
    ["bio",      /bio|about|description|describe|tagline|headline|summary|intro|tell (us|people)/i],
    ["location", /location|city|where/i],
    ["name",     /name|title/i],
  ];
  const textOf = el => {
    const parts = [];
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) parts.push(l.innerText); }
    const wrap = el.closest("label"); if (wrap) parts.push(wrap.innerText);
    const lb = el.getAttribute("aria-labelledby");
    if (lb) lb.split(/\s+/).forEach(id => { const n = document.getElementById(id); if (n) parts.push(n.innerText); });
    ["aria-label", "placeholder", "name", "id", "data-testid"].forEach(a => { const v = el.getAttribute(a); if (v) parts.push(v); });
    if (!parts.length) {  // chữ đứng ngay trước ô
      let p = el.previousElementSibling || el.parentElement?.previousElementSibling;
      if (p && p.innerText && p.innerText.length < 60) parts.push(p.innerText);
    }
    return parts.join(" | ").replace(/\s+/g, " ").trim().slice(0, 200);
  };
  const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const out = [];
  const els = document.querySelectorAll(
    'input:not([type]), input[type=text], input[type=url], textarea, [contenteditable=true], [role=textbox]');
  let i = 0;
  for (const el of els) {
    if (!visible(el) || el.disabled || el.readOnly) continue;
    if (el.closest('[aria-hidden=true]')) continue;
    const label = textOf(el);
    let key = null;
    for (const [k, re] of RULES) { if (re.test(label)) { key = k; break; } }
    if (!key && el.type === "url") key = "website";
    if (!key || key === "skip") continue;
    const id = "bl" + (i++) + "_" + Math.random().toString(36).slice(2, 6);
    el.setAttribute("data-bl-key", id);
    const value = el.isContentEditable ? el.innerText : (el.value || "");
    out.push({ id, key, label, value: value.trim(), max: el.maxLength > 0 ? el.maxLength : null,
               tag: el.tagName.toLowerCase(), editable: el.isContentEditable });
  }
  return out;
}
"""

HIGHLIGHT_JS = r"""
(msg) => {
  const re = /^(save|save changes|done|update|apply|continue|next|create|create page|publish|submit|finish|lưu)$/i;
  let n = 0;
  document.querySelectorAll('button, [role=button], input[type=submit]').forEach(b => {
    const t = (b.innerText || b.value || b.getAttribute("aria-label") || "").trim();
    if (re.test(t)) { b.style.outline = "4px solid #f59e0b"; b.style.outlineOffset = "2px"; n++; }
  });
  let bar = document.getElementById("bl-banner");
  if (!bar) { bar = document.createElement("div"); bar.id = "bl-banner"; document.body.appendChild(bar); }
  bar.textContent = msg;
  Object.assign(bar.style, { position: "fixed", left: "12px", bottom: "12px", zIndex: 2147483647,
    background: "#1d2330", color: "#fff", padding: "10px 14px", borderRadius: "8px",
    font: "14px system-ui", maxWidth: "460px", boxShadow: "0 4px 16px rgba(0,0,0,.3)" });
  return n;
}
"""


def _frames(page: Page) -> list[Frame]:
    return [page.main_frame] + [f for f in page.frames if f != page.main_frame]


def pick_bio(entity: dict, max_len: int | None, salt: int) -> str:
    """Chọn bio vừa giới hạn ký tự; xoay vòng các phiên bản để không trùng y hệt giữa các nền tảng."""
    variants = [v.strip() for v in (entity.get("bio_variants") or "").split("\n---\n") if v.strip()]
    long_pool = [b for b in [entity.get("bio_long")] + variants if b]
    short = entity.get("bio_short") or ""
    limit = max_len or 10_000
    if limit >= 300 and long_pool:
        fits = [b for b in long_pool if len(b) <= limit]
        if fits:
            return fits[salt % len(fits)]
    if short and len(short) <= limit:
        return short
    text = (short or (long_pool[0] if long_pool else ""))
    return text[: max(0, limit - 1)].rsplit(" ", 1)[0] if len(text) > limit else text


def fill_page(page: Page, entity: dict, prop: dict, salt: int, overwrite: bool = False) -> list[dict]:
    """Điền các ô nhận diện được. Trả về danh sách đã điền / bỏ qua để in ra cho người dùng."""
    values = {
        "name": entity.get("brand_name") or prop["name"],
        "handle": entity.get("handle") or "",
        "website": f"https://{prop['domain']}/",
        "location": "United States" if "US" in (prop.get("geo") or "US") else "Europe",
    }
    report = []
    used_keys: set[str] = set()
    for frame in _frames(page):
        try:
            fields = frame.evaluate(CLASSIFY_JS)
        except Exception:
            continue
        for f in fields:
            key = f["key"]
            if key in used_keys and key != "bio":   # mỗi loại chỉ điền 1 ô (trừ bio)
                continue
            val = pick_bio(entity, f["max"], salt) if key == "bio" else values.get(key, "")
            if not val:
                continue
            if f["value"] and not overwrite:
                report.append({"key": key, "label": f["label"], "status": "giữ nguyên (đã có giá trị)"})
                used_keys.add(key)
                continue
            loc = frame.locator(f'[data-bl-key="{f["id"]}"]')
            try:
                if f["editable"]:
                    loc.click()
                    loc.press("Control+A")
                    loc.type(val, delay=5)
                else:
                    loc.fill(val[: f["max"]] if f["max"] else val)
                report.append({"key": key, "label": f["label"], "status": "đã điền", "value": val[:60]})
                used_keys.add(key)
            except Exception as e:  # noqa: BLE001
                report.append({"key": key, "label": f["label"], "status": f"lỗi: {str(e)[:80]}"})
    return report


def highlight(page: Page, message: str) -> int:
    try:
        return page.evaluate(HIGHLIGHT_JS, message)
    except Exception:
        return 0


def upload_logo(page: Page, path: str) -> int:
    """Gán logo cho các ô chọn ảnh đang hiển thị. Chỉ gọi khi người dùng đồng ý."""
    n = 0
    for frame in _frames(page):
        for inp in frame.locator('input[type=file]').all():
            accept = (inp.get_attribute("accept") or "image").lower()
            if "image" in accept or accept == "":
                try:
                    inp.set_input_files(path)
                    n += 1
                except Exception:
                    pass
    return n


if __name__ == "__main__":
    print(json.dumps(pick_bio({"bio_short": "short", "bio_long": "x" * 400, "bio_variants": "y" * 350}, 380, 1)[:10]))
