"""Kiểm tra từng placement: trang còn sống, còn link về web, rel, và (nếu có token) đã index chưa."""
from __future__ import annotations

import os
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from app.db import connect

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def _host(url: str) -> str:
    h = urlparse(url if "://" in url else "https://" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


class _LinkFinder(HTMLParser):
    def __init__(self, target_host: str):
        super().__init__()
        self.target_host = target_host
        self.found: list[str] = []  # danh sách rel của các link trỏ về web

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        a = dict(attrs)
        href = a.get("href") or ""
        if self.target_host and self.target_host in href.lower():
            self.found.append((a.get("rel") or "dofollow").lower())


def check_link(source_url: str, target_url: str) -> dict:
    """Trả về http_status, link_found, rel, error."""
    try:
        r = httpx.get(source_url, headers={"User-Agent": UA}, timeout=25, follow_redirects=True)
    except httpx.HTTPError as e:
        return {"http_status": None, "link_found": None, "rel": None, "error": str(e)[:200]}
    finder = _LinkFinder(_host(target_url))
    try:
        finder.feed(r.text)
    except Exception:  # HTML hỏng
        pass
    if finder.found:
        rels = finder.found
        rel = "dofollow" if any("nofollow" not in x and "ugc" not in x and "sponsored" not in x for x in rels) \
            else ("ugc" if any("ugc" in x for x in rels) else "sponsored" if any("sponsored" in x for x in rels) else "nofollow")
        return {"http_status": r.status_code, "link_found": 1, "rel": rel, "error": None}
    # Mạng xã hội render bằng JavaScript: HTML thô thường không có link → không kết luận được
    return {"http_status": r.status_code, "link_found": 0, "rel": None,
            "error": "Không thấy link trong HTML (có thể trang render bằng JS)"}


def check_indexed(source_url: str) -> int | None:
    """Kiểm tra index qua treg.to. Trả None nếu chưa cấu hình."""
    from app.providers import treg
    if not treg.configured():
        return None
    return treg.is_indexed(source_url)


def run_all(property_id: int | None = None, with_index: bool = True) -> dict:
    sql = "SELECT id, source_url, target_url FROM placement WHERE status != 'removed'"
    args: tuple = ()
    if property_id:
        sql += " AND property_id = ?"
        args = (property_id,)
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    return _check_rows(rows, with_index)


def run_batch(batch_id: int) -> dict:
    """Kiểm tra lại toàn bộ link của một đợt index."""
    with connect() as conn:
        rows = conn.execute("SELECT id, source_url, target_url FROM placement WHERE index_batch_id=?",
                            (batch_id,)).fetchall()
    return _check_rows(rows, True)


def _check_rows(rows, with_index: bool) -> dict:
    stats = {"checked": 0, "live": 0, "lost": 0, "indexed": 0}
    for row in rows:
        res = check_link(row["source_url"], row["target_url"])
        idx = check_indexed(row["source_url"]) if with_index else None
        code = res["http_status"]
        ok = code is not None and code < 400
        blocked = code in (401, 403, 429, 503)  # bị chặn bot, không kết luận là mất link
        status = None if blocked else ("live" if ok else "lost")
        with connect() as conn:
            conn.execute(
                """UPDATE placement SET http_status=?, link_found=?, rel=COALESCE(?, rel), status=COALESCE(?, status),
                       last_checked=datetime('now'),
                       indexed=COALESCE(?, indexed),
                       last_index_check=CASE WHEN ? IS NULL THEN last_index_check ELSE datetime('now') END
                   WHERE id=?""",
                (res["http_status"], res["link_found"], res["rel"], status, idx, idx, row["id"]))
            conn.execute(
                "INSERT INTO check_log (placement_id, http_status, link_found, rel, indexed, error) VALUES (?,?,?,?,?,?)",
                (row["id"], res["http_status"], res["link_found"], res["rel"], idx, res["error"]))
        stats["checked"] += 1
        if status:
            stats[status] += 1
        else:
            stats["blocked"] = stats.get("blocked", 0) + 1
        stats["indexed"] += 1 if idx else 0
    return stats


if __name__ == "__main__":
    print(run_all(with_index=os.getenv("SKIP_INDEX") != "1"))
