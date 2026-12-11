"""Đọc website công khai (Shopify / BigCommerce) để lấy thông tin thương hiệu.

Không cần API: chỉ tải các trang công khai (trang chủ, About, Contact, chính sách)
và các endpoint JSON công khai của Shopify (/meta.json, /collections.json) nếu shop để mở.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

SOCIAL_HOSTS = {
    "facebook.com": "Facebook Page", "instagram.com": "Instagram (Business)",
    "pinterest.com": "Pinterest Business", "x.com": "X (Twitter)", "twitter.com": "X (Twitter)",
    "tiktok.com": "TikTok", "youtube.com": "YouTube Channel", "linkedin.com": "LinkedIn Company Page",
    "threads.com": "Threads", "threads.net": "Threads", "bsky.app": "Bluesky",
    "trustpilot.com": "Trustpilot Business", "tumblr.com": "Tumblr", "medium.com": "Medium",
    "reddit.com": "Reddit (user profile)", "snapchat.com": "Snapchat Public Profile",
}
SKIP_SOCIAL_PATHS = ("/sharer", "/share", "/intent", "/pin/create", "/dialog", "/plugins")

PAGES = {
    "shopify": {
        "about": ["/pages/about-us", "/pages/about", "/pages/our-story", "/pages/who-we-are"],
        "contact": ["/pages/contact", "/pages/contact-us"],
        "shipping": ["/policies/shipping-policy", "/pages/shipping", "/pages/shipping-policy"],
        "returns": ["/policies/refund-policy", "/pages/returns", "/pages/return-policy"],
    },
    "bigcommerce": {
        "about": ["/about-us/", "/about/", "/our-story/"],
        "contact": ["/contact-us/", "/contact/"],
        "shipping": ["/shipping-returns/", "/shipping-policy/", "/shipping/"],
        "returns": ["/shipping-returns/", "/return-policy/", "/returns/"],
    },
    "unknown": {
        "about": ["/about-us", "/about"], "contact": ["/contact-us", "/contact"],
        "shipping": ["/shipping-policy", "/shipping"], "returns": ["/return-policy", "/returns"],
    },
}


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                        timeout=25, follow_redirects=True)


def _get(c: httpx.Client, url: str) -> httpx.Response | None:
    try:
        r = c.get(url)
        return r if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


def detect_platform(html: str) -> str:
    h = html.lower()
    if "cdn.shopify.com" in h or "shopify.theme" in h or "myshopify.com" in h:
        return "shopify"
    if "cdn11.bigcommerce.com" in h or "bigcommerce.com/s-" in h or "window.bcdata" in h:
        return "bigcommerce"
    return "unknown"


def _clean(text: str, limit: int = 2000) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


_BAD_CAT = re.compile(r"[$%]|\d{2,}|\b(sale|off|all|loop|search|home|login|log in|account|cart|"
                      r"sign|menu|close|skip|test|hidden|aff|discount|code|search)\b|^shop by", re.I)

_LEGAL = re.compile(r"(?:owned and operated by|operated by|a brand of|is a trading name of)\s+"
                    r"([A-Z][\w&.,' -]{2,80}?(?:LLC|L\.L\.C\.|Limited Liability Company|Inc\.?|Ltd\.?|Limited|GmbH|Corp\.?|Co\.))",
                    re.I)
_NOT_LICENSED = re.compile(r"not (?:officially )?licensed|not affiliated with|independent retailer", re.I)


def _good_cat(t: str) -> bool:
    return bool(t) and 2 < len(t) <= 30 and not _BAD_CAT.search(t)


def _main_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "form", "svg"]):
        tag.decompose()
    node = soup.find("main") or soup.find(id="MainContent") or soup.find(class_=re.compile("page|rte|content")) or soup.body
    return _clean(node.get_text(" ") if node else "")


def _jsonld(soup: BeautifulSoup) -> list[dict]:
    out = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        out += [i for i in items if isinstance(i, dict)]
    return out


def _socials(soup: BeautifulSoup) -> dict[str, str]:
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        p = urlparse(href)
        host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
        name = SOCIAL_HOSTS.get(host)
        if not name or any(p.path.startswith(x) for x in SKIP_SOCIAL_PATHS) or len(p.path) < 2:
            continue
        found.setdefault(name, href.split("?")[0])
    return found


def extract(domain: str) -> dict:
    base = "https://" + domain.strip().removeprefix("https://").removeprefix("http://").strip("/") + "/"
    result: dict = {"base": base, "errors": [], "pages": {}}
    with _client() as c:
        home = _get(c, base)
        if not home:
            result["errors"].append("Không tải được trang chủ")
            return result
        html = home.text
        platform = detect_platform(html)
        result["platform"] = platform
        soup = BeautifulSoup(html, "html.parser")

        og = {m.get("property"): m.get("content") for m in soup.find_all("meta", property=True)}
        desc = soup.find("meta", attrs={"name": "description"})
        result["title"] = _clean(soup.title.string if soup.title else "", 200)
        result["site_name"] = og.get("og:site_name")
        result["meta_description"] = _clean(desc.get("content") if desc else "", 400)
        result["og_image"] = og.get("og:image")

        # JSON-LD Organization / OnlineStore
        for item in _jsonld(soup):
            t = item.get("@type")
            t = t if isinstance(t, list) else [t]
            if any(x in ("Organization", "OnlineStore", "Store", "LocalBusiness", "Corporation") for x in t):
                logo = item.get("logo")
                result["jsonld"] = {
                    "name": item.get("name"), "url": item.get("url"),
                    "logo": logo.get("url") if isinstance(logo, dict) else logo,
                    "email": item.get("email"), "telephone": item.get("telephone"),
                    "sameAs": item.get("sameAs") or [], "address": item.get("address"),
                }
                break

        # Logo: JSON-LD > ảnh có chữ "logo"
        logo = (result.get("jsonld") or {}).get("logo")
        if not logo:
            img = soup.find("img", attrs={"class": re.compile("logo", re.I)}) or \
                  soup.find("img", attrs={"alt": re.compile("logo", re.I)}) or \
                  soup.find("img", src=re.compile("logo", re.I))
            if img:
                logo = img.get("src") or img.get("data-src")
        if not logo and "logo" in (result.get("og_image") or "").lower():
            logo = result["og_image"]
        if logo:
            logo = urljoin(base, logo if not logo.startswith("//") else "https:" + logo)
        result["logo"] = logo

        socials = _socials(soup)
        for s in (result.get("jsonld") or {}).get("sameAs", []) or []:
            host = urlparse(s).netloc.lower().removeprefix("www.")
            if host in SOCIAL_HOSTS:
                socials.setdefault(SOCIAL_HOSTS[host], s)
        emails = set(re.findall(r"mailto:([\w.+-]+@[\w-]+\.[\w.-]+)", html))
        phones = {a["href"][4:] for a in soup.find_all("a", href=re.compile(r"^tel:"))}

        # Shopify: endpoint công khai
        if platform == "shopify":
            r = _get(c, urljoin(base, "/meta.json"))
            if r:
                try:
                    m = r.json()
                    result["shopify_meta"] = {k: m.get(k) for k in
                                              ("name", "description", "country", "city", "currency", "ships_to_countries")}
                except ValueError:
                    pass
        # Danh mục: ưu tiên menu chính (đúng thứ khách thấy)
        nav = soup.find("nav") or soup.find("header")
        if nav:
            seen: dict[str, str] = {}
            for a in nav.find_all("a"):
                x = _clean(a.get_text(" "), 40)
                if _good_cat(x):
                    seen.setdefault(x.lower(), x)
            result["categories"] = list(seen.values())[:20]
        if platform == "shopify" and len(result.get("categories") or []) < 3:
            r = _get(c, urljoin(base, "/collections.json?limit=100"))
            if r:
                try:
                    titles = [x.get("title", "") for x in r.json().get("collections", [])]
                    result["categories"] = [t for t in titles if _good_cat(t)][:20]
                except ValueError:
                    pass

        # Trang con
        for key, paths in PAGES[platform].items():
            for path in paths:
                r = _get(c, urljoin(base, path))
                if r and len(r.text) > 500:
                    psoup = BeautifulSoup(r.text, "html.parser")
                    emails |= set(re.findall(r"mailto:([\w.+-]+@[\w-]+\.[\w.-]+)", r.text))
                    phones |= {a["href"][4:] for a in psoup.find_all("a", href=re.compile(r"^tel:"))}
                    for k, v in _socials(psoup).items():
                        socials.setdefault(k, v)
                    result["pages"][key] = {"url": str(r.url), "text": _main_text(psoup)}
                    break

    result["socials"] = socials
    result["emails"] = sorted(e for e in emails if not e.endswith((".png", ".jpg")))
    result["phones"] = sorted(phones)
    return result


def suggestions(data: dict) -> dict:
    """Gợi ý giá trị cho các ô hồ sơ entity từ dữ liệu trích xuất."""
    jl = data.get("jsonld") or {}
    sm = data.get("shopify_meta") or {}
    name = jl.get("name") or data.get("site_name") or sm.get("name") or (data.get("title") or "").split("|")[0].strip()
    about = (data.get("pages", {}).get("about") or {}).get("text", "")
    ships = sm.get("ships_to_countries")
    addr = jl.get("address")
    if isinstance(addr, dict):
        addr = ", ".join(str(addr.get(k)) for k in ("streetAddress", "addressLocality", "addressRegion",
                                                   "postalCode", "addressCountry") if addr.get(k))
    all_text = " ".join(p.get("text", "") for p in (data.get("pages") or {}).values())
    m = _LEGAL.search(all_text)
    legal = m.group(1).strip(" ,.") if m else ""
    licensed = ("Independent retailer — not affiliated with, endorsed by, or licensed by any league, team or athlete."
                if _NOT_LICENSED.search(all_text) else "")
    return {
        "brand_name": name,
        "legal_name": legal,
        "licensed_note": licensed,
        "bio_short": (data.get("meta_description") or sm.get("description") or "")[:160],
        "logo_path": data.get("logo") or "",
        "email_public": jl.get("email") or (data.get("emails") or [""])[0],
        "phone": jl.get("telephone") or (data.get("phones") or [""])[0],
        "address": addr or "",
        "categories": ", ".join(data.get("categories") or []),
        "ships_to": ", ".join(ships) if isinstance(ships, list) else (ships or ""),
        "about_source": about[:2000],
    }
