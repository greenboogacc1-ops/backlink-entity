"""Nạp catalog nền tảng vào SQLite, chấm theo 2 tiêu chí độc lập:

  entity_tier (A/B/C/NULL): độ uy tín để đặt HỒ SƠ THƯƠNG HIỆU — không xét chủ đề.
  relevance (high/medium/none): mức LIÊN QUAN CHỦ ĐỀ áo đấu — dùng cho BACKLINK.

Nguồn:
  data/entity_platforms.json   nền tảng entity tự soạn (có tier)
  data/sports_sources.json     nguồn backlink ngách thể thao (relevance=high, có thể kèm entity_tier)
  data/launchpad_scoring.json  chấm điểm cho catalog BoxiBoxi/backlink-launchpad (MIT)
  catalog launchpad            chỉ giữ language == "en"

Chạy:  .venv\\Scripts\\python.exe -X utf8 scripts\\import_catalog.py
"""
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.db import connect, init_db  # noqa: E402

LAUNCHPAD_URL = "https://raw.githubusercontent.com/BoxiBoxi/backlink-launchpad/main/catalog/sites.json"
RAW_FILE = ROOT / "data" / "raw" / "launchpad_sites.json"
CURATED = ROOT / "data" / "entity_platforms.json"
SPORTS = ROOT / "data" / "sports_sources.json"
SCORING = ROOT / "data" / "launchpad_scoring.json"

ALLOWED_KINDS = {"directory", "launch", "ugc_blog", "community", "forum", "qa"}


def fetch_launchpad() -> list[dict]:
    if not RAW_FILE.exists():
        RAW_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = httpx.get(LAUNCHPAD_URL, timeout=60, follow_redirects=True)
        r.raise_for_status()
        RAW_FILE.write_bytes(r.content)
    data = json.loads(RAW_FILE.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("sites", [])
    return data


UPSERT = """
INSERT INTO platform (name, url, submit_url, kind, group_name, language, geo, topics, priority,
                      google_signup, rules, needs_review, source, relevance, entity_tier, needs_address)
VALUES (:name, :url, :submit_url, :kind, :group_name, 'en', :geo, :topics, :priority,
        :google_signup, :rules, :needs_review, :source, :relevance, :entity_tier, :needs_address)
ON CONFLICT(url) DO UPDATE SET
    name=excluded.name, submit_url=excluded.submit_url, kind=excluded.kind, group_name=excluded.group_name,
    geo=excluded.geo, topics=excluded.topics, priority=excluded.priority,
    google_signup=excluded.google_signup, rules=excluded.rules, needs_review=excluded.needs_review,
    source=excluded.source, relevance=excluded.relevance, entity_tier=excluded.entity_tier,
    needs_address=excluded.needs_address, active=1
"""


def row(**kw) -> dict:
    base = {"submit_url": None, "geo": "global", "topics": "", "priority": 50, "google_signup": 0,
            "rules": "", "needs_review": 0, "relevance": "none", "entity_tier": None, "needs_address": 0}
    base.update(kw)
    # group_name = mục đích chính (để tương thích): entity nếu có tier và không phải nguồn chủ đề cao
    base["group_name"] = "entity" if base["entity_tier"] and base["relevance"] != "high" else "backlink"
    return base


def main() -> None:
    init_db()
    curated = json.loads(CURATED.read_text(encoding="utf-8-sig"))
    sports = json.loads(SPORTS.read_text(encoding="utf-8-sig"))
    scoring = json.loads(SCORING.read_text(encoding="utf-8-sig"))
    tier_of = {url: (t, note) for t, m in scoring["entity_tier"].items() for url, note in m.items()}
    rel_of = {url: (lvl, note) for lvl, m in scoring["relevance"].items() for url, note in m.items()}

    kept = dropped_lang = 0
    with connect() as conn:
        # 1) Launchpad
        for s in fetch_launchpad():
            if not isinstance(s, dict) or not s.get("url") or not s.get("name"):
                continue
            if s.get("language", "en") != "en":
                dropped_lang += 1
                continue
            url = str(s["url"])
            kind = s.get("type", "directory")
            kind = kind if kind in ALLOWED_KINDS else "directory"
            rules = str(s.get("rules") or "")
            notes = []
            tier = None
            if url in tier_of:
                tier, n = tier_of[url]
                notes.append(f"[Entity {tier}] {n}")
            rel = "none"
            if url in rel_of:
                rel, n = rel_of[url]
                notes.append(f"[Backlink] {n}")
            conn.execute(UPSERT, row(
                name=str(s["name"])[:200], url=url, submit_url=s.get("submitUrl"), kind=kind,
                topics=",".join(map(str, s.get("topics") or [])), priority=int(s.get("priority") or 50),
                rules=" ".join(notes + [rules]).strip(), needs_review=1 if s.get("needsReview") else 0,
                source="launchpad", relevance=rel, entity_tier=tier))
            rl = rules.lower()
            relx = "dofollow" if "reportedly dofollow" in rl else "nofollow" if "nofollow" in rl else "unknown"
            conn.execute("UPDATE platform SET rel_expected=? WHERE url=?", (relx, url))
            kept += 1

        # 2) Nguồn ngách thể thao (tắt các nguồn đã bị bỏ khỏi file)
        keep = [p["url"] for p in sports]
        conn.execute(f"UPDATE platform SET active=0 WHERE source='curated-sports' "
                     f"AND url NOT IN ({','.join('?' * len(keep))})", keep)
        for p in sports:
            conn.execute(UPSERT, row(
                name=p["name"], url=p["url"], submit_url=p.get("submit_url"), kind=p["kind"], geo="US,EU",
                topics=p.get("topics", ""), priority=p.get("priority", 50), rules=p.get("rules", ""),
                needs_review=1, source="curated-sports", relevance="high", entity_tier=p.get("entity_tier")))

        # 3) Entity tự soạn — nạp sau cùng để ghi đè URL trùng
        for p in curated:
            conn.execute(UPSERT, row(
                name=p["name"], url=p["url"], submit_url=p.get("submit_url"), kind=p["kind"],
                topics="brand,ecommerce", priority=p.get("priority", 50),
                google_signup=p.get("google_signup", 0), rules=p.get("rules", ""), source="curated",
                relevance="medium" if p["kind"] == "ugc_blog" else "none",  # blog tự đăng bài chủ đề
                entity_tier=p["tier"], needs_address=p.get("needs_address", 0)))

        tiers = dict(conn.execute("SELECT COALESCE(entity_tier,'-'), COUNT(*) FROM platform GROUP BY 1").fetchall())
        rels = dict(conn.execute("SELECT relevance, COUNT(*) FROM platform GROUP BY 1").fetchall())
        total = conn.execute("SELECT COUNT(*) FROM platform").fetchone()[0]

    print(f"Launchpad: giữ {kept}, bỏ {dropped_lang} site không phải tiếng Anh")
    print(f"Entity tự soạn: {len(curated)} · Nguồn thể thao: {len(sports)}")
    print(f"Entity theo hạng: {tiers}")
    print(f"Backlink theo mức liên quan: {rels}")
    print(f"Tổng: {total}")


if __name__ == "__main__":
    main()

