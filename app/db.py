"""SQLite storage. One file: data/backlink.db"""
import sqlite3
from pathlib import Path

from app import config  # noqa: F401  (nạp .env)

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "backlink.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS property (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    domain        TEXT NOT NULL UNIQUE,
    niche         TEXT DEFAULT 'sports jerseys',
    geo           TEXT DEFAULT 'US',          -- US | EU | UK | US,EU
    gmail         TEXT,                       -- Gmail dùng cho web này
    chrome_profile TEXT,                      -- tên Chrome profile tương ứng
    ga_id         TEXT,                       -- để cảnh báo footprint
    notes         TEXT,
    created_at    TEXT DEFAULT (datetime('now'))
);

-- Hồ sơ entity chuẩn cho mỗi web (dùng lại khi điền mọi nền tảng)
CREATE TABLE IF NOT EXISTS entity (
    id            INTEGER PRIMARY KEY,
    property_id   INTEGER NOT NULL REFERENCES property(id) ON DELETE CASCADE,
    schema_type   TEXT DEFAULT 'OnlineStore', -- Organization | OnlineStore | LocalBusiness
    brand_name    TEXT NOT NULL,
    tagline       TEXT,
    bio_short     TEXT,                       -- <= 160 ký tự
    bio_long      TEXT,                       -- 300-600 ký tự
    logo_path     TEXT,
    cover_path    TEXT,
    email_public  TEXT,
    phone         TEXT,
    address       TEXT,
    founded       TEXT,
    UNIQUE(property_id)
);

-- Catalog nền tảng (entity + backlink)
CREATE TABLE IF NOT EXISTS platform (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,
    submit_url    TEXT,
    kind          TEXT NOT NULL,              -- social | review | profile | directory | launch | ugc_blog | community | forum | qa
                                              -- | outreach | pr | deals | shopping
    group_name    TEXT DEFAULT 'backlink',    -- entity | backlink
    language      TEXT DEFAULT 'en',
    geo           TEXT DEFAULT 'global',
    topics        TEXT,                       -- csv
    priority      INTEGER DEFAULT 50,
    google_signup INTEGER DEFAULT 0,          -- hỗ trợ "Sign up with Google"
    rel_expected  TEXT DEFAULT 'unknown',     -- dofollow | nofollow | unknown
    rules         TEXT,
    needs_review  INTEGER DEFAULT 0,
    source        TEXT,                       -- launchpad | curated
    active        INTEGER DEFAULT 1
);

-- Link/hồ sơ đã đặt
CREATE TABLE IF NOT EXISTS placement (
    id            INTEGER PRIMARY KEY,
    property_id   INTEGER NOT NULL REFERENCES property(id) ON DELETE CASCADE,
    platform_id   INTEGER REFERENCES platform(id),
    source_url    TEXT NOT NULL,              -- URL hồ sơ/bài chứa link
    target_url    TEXT NOT NULL,              -- URL web của bạn
    anchor        TEXT,
    status        TEXT DEFAULT 'planned',     -- planned | live | lost | removed
    rel           TEXT,                       -- dofollow | nofollow | ugc | sponsored
    http_status   INTEGER,
    link_found    INTEGER,
    indexed       INTEGER,                    -- NULL = chưa kiểm tra
    last_checked  TEXT,
    last_index_check TEXT,
    created_at    TEXT DEFAULT (datetime('now')),
    UNIQUE(property_id, source_url)
);

-- Lịch sử kiểm tra (để vẽ xu hướng)
CREATE TABLE IF NOT EXISTS check_log (
    id            INTEGER PRIMARY KEY,
    placement_id  INTEGER NOT NULL REFERENCES placement(id) ON DELETE CASCADE,
    checked_at    TEXT DEFAULT (datetime('now')),
    http_status   INTEGER,
    link_found    INTEGER,
    rel           TEXT,
    indexed       INTEGER,
    error         TEXT
);

-- Nhật ký chi phí API (treg.to …)
CREATE TABLE IF NOT EXISTS api_call_log (
    id            INTEGER PRIMARY KEY,
    called_at     TEXT DEFAULT (datetime('now')),
    provider      TEXT,
    endpoint      TEXT,
    property_id   INTEGER,
    cost_usd      REAL,
    ok            INTEGER
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


MIGRATIONS = [
    # (bảng, cột, định nghĩa)
    # Backlink: mức liên quan chủ đề với ngách áo đấu: high | medium | none
    ("platform", "relevance", "TEXT DEFAULT 'none'"),
    # Entity: hạng uy tín của nền tảng để đặt hồ sơ thương hiệu, không xét chủ đề.
    #   A = nguồn lớn Google dùng để nhận diện thương hiệu; B = uy tín vừa, hồ sơ thường được index;
    #   C = web 2.0 / bookmark nhỏ, làm sau cùng; NULL = không dùng cho entity
    ("platform", "entity_tier", "TEXT"),
    ("platform", "needs_address", "INTEGER DEFAULT 0"),  # cần địa chỉ kinh doanh thật
    # Hồ sơ thương hiệu chuẩn
    ("entity", "handle", "TEXT"),            # username thống nhất, vd brandjerseys
    ("entity", "legal_name", "TEXT"),
    ("entity", "licensed_note", "TEXT"),     # câu về cấp phép, đúng theo giấy phép
    ("entity", "categories", "TEXT"),        # NFL, NBA, MLB…
    ("entity", "ships_to", "TEXT"),
    ("entity", "about_source", "TEXT"),      # đoạn About lấy từ web (để viết bio)
    ("entity", "bio_variants", "TEXT"),      # JSON: các phiên bản bio dài
    ("entity", "locked", "INTEGER DEFAULT 0"),  # 1 = đã duyệt, không tự ghi đè
    # Đợt index
    ("placement", "index_batch_id", "INTEGER"),
]

EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS site_snapshot (
    id           INTEGER PRIMARY KEY,
    property_id  INTEGER NOT NULL REFERENCES property(id) ON DELETE CASCADE,
    fetched_at   TEXT DEFAULT (datetime('now')),
    platform     TEXT,          -- shopify | bigcommerce | unknown
    data         TEXT           -- JSON kết quả trích xuất
);
CREATE TABLE IF NOT EXISTS index_batch (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    created_at   TEXT DEFAULT (datetime('now')),
    submitted_at TEXT,          -- ngày bạn gửi đi index
    notes        TEXT
);
"""


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.executescript(EXTRA_SCHEMA)
        for table, col, ddl in MIGRATIONS:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


if __name__ == "__main__":
    init_db()
    print(f"OK: {DB_PATH}")
