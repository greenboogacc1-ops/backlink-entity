"""Ghi một hồ sơ đã tạo vào app.

  python scripts\\add_placement.py <domain> "<tên nền tảng>" <url>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import connect, init_db  # noqa: E402

domain, plat_name, url = sys.argv[1].lower().removeprefix("www."), sys.argv[2], sys.argv[3]
init_db()
with connect() as conn:
    prop = conn.execute("SELECT * FROM property WHERE domain=?", (domain,)).fetchone()
    if not prop:
        sys.exit(f"Không có web {domain}")
    rows = conn.execute("SELECT id, name FROM platform WHERE lower(name) LIKE ? ORDER BY entity_tier IS NULL, id",
                        (f"%{plat_name.lower()}%",)).fetchall()
    if not rows:
        sys.exit(f"Không thấy nền tảng '{plat_name}'")
    pid = rows[0]["id"]
    conn.execute("""INSERT INTO placement (property_id, platform_id, source_url, target_url, status)
                    VALUES (?,?,?,?, 'live')
                    ON CONFLICT(property_id, source_url) DO UPDATE SET status='live', platform_id=excluded.platform_id""",
                 (prop["id"], pid, url, f"https://{prop['domain']}/"))
    print(f"Đã ghi: {rows[0]['name']} -> {url}")
