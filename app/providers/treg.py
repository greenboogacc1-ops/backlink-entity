"""Adapter cho treg.to (cổng API trả theo lượt gọi).

Cấu hình trong .env:
  TREG_TOKEN=...            token treg.to
  TREG_MONTHLY_BUDGET=20    trần chi phí mỗi tháng (USD); vượt thì ngừng gọi

Kiểm tra index = tìm "site:<url>" trên Google rồi xem URL có trong kết quả không.
  Chính:  litescrape.google.serp.organic   ~$0.00015/lần, GET, kết quả ở organic_results[].link
          (tỉ lệ thành công quan sát ~62%, chậm; lỗi không bị tính phí)
  Dự phòng: crawl4ai.google.serp.organic   ~$0.00038/lần, GET, kết quả ở data.rows[].url
Giá theo catalog treg.to ngày 2026-12-10, có thể thay đổi.

CHƯA XÁC MINH: cách treg nhận tham số cho endpoint GET qua /call/<id>. Ở đây gửi
GET /call/<id>?q=...; nếu treg báo lỗi, xem https://treg.to/docs và sửa _request().
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx

from app.db import connect

BASE = "https://treg.to"

INDEX_PROVIDERS = [
    # (endpoint id, giá USD/lần, hàm tạo tham số, hàm lấy danh sách URL kết quả)
    ("litescrape.google.serp.organic", 0.00015,
     lambda q: {"q": q, "hl": "en", "gl": "us", "num": 10},
     lambda d: [r.get("link", "") for r in (d.get("organic_results") or [])]),
    ("crawl4ai.google.serp.organic", 0.00038,
     lambda q: {"q": q, "country": "us", "language": "en", "num": 10},
     lambda d: [r.get("url", "") for r in ((d.get("data") or {}).get("rows") or [])]),
]


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def configured() -> bool:
    return bool(_env("TREG_TOKEN"))


def month_spend() -> float:
    with connect() as conn:
        v = conn.execute(
            "SELECT COALESCE(SUM(cost_usd),0) FROM api_call_log "
            "WHERE provider='treg' AND strftime('%Y-%m', called_at)=strftime('%Y-%m','now')").fetchone()[0]
    return float(v)


def _request(endpoint_id: str, method: str, payload: dict) -> httpx.Response:
    headers = {"X-Treg-Token": _env("TREG_TOKEN")}
    url = f"{BASE}/call/{endpoint_id}"
    if method == "GET":
        return httpx.get(url, params=payload, headers=headers, timeout=90)
    return httpx.post(url, json=payload, headers=headers, timeout=90)


def call(endpoint_id: str, payload: dict, cost: float, method: str = "POST",
         property_id: int | None = None) -> dict:
    budget = float(_env("TREG_MONTHLY_BUDGET", "20"))
    if month_spend() + cost > budget:
        raise RuntimeError(f"Đã chạm trần ngân sách treg tháng này (${budget})")
    ok = 0
    try:
        r = _request(endpoint_id, method, payload)
        r.raise_for_status()
        data = r.json()
        ok = 1
        return data
    finally:
        with connect() as conn:  # lỗi không bị tính phí
            conn.execute("INSERT INTO api_call_log (provider, endpoint, property_id, cost_usd, ok) VALUES (?,?,?,?,?)",
                         ("treg", endpoint_id, property_id, cost if ok else 0, ok))


def _norm(url: str) -> str:
    p = urlparse(url if "://" in url else "https://" + url)
    host = p.netloc.lower().removeprefix("www.")
    return host + p.path.rstrip("/").lower()


def is_indexed(url: str) -> int | None:
    """1 = có trên Google, 0 = không thấy, None = không kiểm tra được (thử lại lần sau)."""
    target = _norm(url)
    query = "site:" + url.split("://", 1)[-1].rstrip("/")
    for endpoint_id, cost, build, extract in INDEX_PROVIDERS:
        for _attempt in range(2):  # litescrape hay lỗi → thử lại 1 lần
            try:
                data = call(endpoint_id, build(query), cost, method="GET")
            except RuntimeError:
                return None  # hết ngân sách
            except Exception:
                continue
            links = [_norm(x) for x in extract(data) if x]
            return 1 if target in links else 0
    return None
