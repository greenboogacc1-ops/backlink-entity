"""Web UI: chạy bằng  .venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8765"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import checker, site_extract
from app.db import connect, init_db

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))
app = FastAPI(title="Entity & Backlink Manager")
init_db()


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    with connect() as conn:
        n_entity = conn.execute("SELECT COUNT(*) FROM platform WHERE entity_tier IS NOT NULL AND active=1").fetchone()[0]
        props = conn.execute("""
            SELECT p.*,
              (SELECT COUNT(DISTINCT pl.platform_id) FROM placement pl JOIN platform f ON f.id=pl.platform_id
                 WHERE pl.property_id=p.id AND f.entity_tier IS NOT NULL AND pl.status='live') AS entity_live,
              (SELECT COUNT(*) FROM placement WHERE property_id=p.id AND status='live') AS live,
              (SELECT COUNT(*) FROM placement WHERE property_id=p.id AND status='lost') AS lost,
              (SELECT COUNT(*) FROM placement WHERE property_id=p.id AND indexed=1) AS indexed,
              (SELECT COUNT(*) FROM placement WHERE property_id=p.id AND status='planned') AS planned
            FROM property p ORDER BY p.name""").fetchall()
        spend = conn.execute("SELECT COALESCE(SUM(cost_usd),0) FROM api_call_log "
                             "WHERE strftime('%Y-%m', called_at)=strftime('%Y-%m','now')").fetchone()[0]
    return templates.TemplateResponse(request, "dashboard.html",
                                      {"props": props, "n_entity": n_entity, "spend": spend})


@app.post("/property")
def add_property(name: str = Form(...), domain: str = Form(...), geo: str = Form("US"),
                 gmail: str = Form(""), chrome_profile: str = Form("")):
    domain = domain.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    with connect() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO property (name, domain, geo, gmail, chrome_profile) VALUES (?,?,?,?,?)",
                           (name.strip(), domain, geo, gmail.strip(), chrome_profile.strip()))
        pid = cur.lastrowid or conn.execute("SELECT id FROM property WHERE domain=?", (domain,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO entity (property_id, brand_name) VALUES (?,?)", (pid, name.strip()))
    return _redirect(f"/property/{pid}")


def _same_as(prop, entity, placements) -> str:
    same_as = sorted({p["source_url"] for p in placements if p["status"] == "live" and p["entity_tier"]})
    data = {
        "@context": "https://schema.org",
        "@type": (entity["schema_type"] if entity else "OnlineStore"),
        "name": entity["brand_name"] if entity else prop["name"],
        "url": f"https://{prop['domain']}/",
    }
    if entity:
        if entity["bio_long"] or entity["bio_short"]:
            data["description"] = entity["bio_long"] or entity["bio_short"]
        if entity["logo_path"]:
            data["logo"] = entity["logo_path"]
        if entity["email_public"]:
            data["email"] = entity["email_public"]
        if entity["phone"]:
            data["telephone"] = entity["phone"]
    data["sameAs"] = same_as
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2, ensure_ascii=False) + "\n</script>"


@app.get("/property/{pid}", response_class=HTMLResponse)
def property_view(request: Request, pid: int):
    with connect() as conn:
        prop = conn.execute("SELECT * FROM property WHERE id=?", (pid,)).fetchone()
        if not prop:
            return _redirect("/")
        entity = conn.execute("SELECT * FROM entity WHERE property_id=?", (pid,)).fetchone()
        placements = conn.execute("""
            SELECT pl.*, f.name AS platform_name, f.entity_tier
            FROM placement pl LEFT JOIN platform f ON f.id=pl.platform_id
            WHERE pl.property_id=? ORDER BY pl.created_at DESC""", (pid,)).fetchall()
        checklist = conn.execute("""
            SELECT f.*, (SELECT status FROM placement WHERE property_id=? AND platform_id=f.id
                         ORDER BY id DESC LIMIT 1) AS pstatus
            FROM platform f WHERE f.entity_tier IS NOT NULL AND f.active=1
            ORDER BY f.entity_tier, f.priority DESC""", (pid,)).fetchall()
        platforms = conn.execute(
            "SELECT id, name, entity_tier, relevance FROM platform WHERE active=1 "
            "AND (entity_tier IS NOT NULL OR relevance != 'none') "
            "ORDER BY COALESCE(entity_tier,'Z'), priority DESC, name").fetchall()
        snap = conn.execute("SELECT * FROM site_snapshot WHERE property_id=? ORDER BY id DESC LIMIT 1",
                            (pid,)).fetchone()
    snapshot = json.loads(snap["data"]) if snap else None
    return templates.TemplateResponse(request, "property.html", {
        "prop": prop, "entity": entity, "placements": placements, "checklist": checklist,
        "platforms": platforms, "jsonld": _same_as(prop, entity, placements),
        "snapshot": snapshot, "snap_at": snap["fetched_at"] if snap else None,
        "warnings": _trademark_warnings(entity)})


# Từ dễ gây vi phạm thương hiệu / bị gỡ hồ sơ khi xuất hiện trong tên, handle, bio
_TM_WORDS = re.compile(r"\b(NFL|NBA|MLB|NHL|MLS|NCAA|official(?:ly)?|licensed|authentic|genuine)\b", re.I)


def _trademark_warnings(entity) -> list[str]:
    if not entity:
        return []
    out = []
    labels = {"brand_name": "Tên thương hiệu", "handle": "Handle", "tagline": "Tagline", "bio_short": "Bio ngắn",
              "bio_long": "Bio dài", "bio_variants": "Phiên bản bio"}
    not_licensed = "not" in (entity["licensed_note"] or "").lower()
    for f, label in labels.items():
        text = entity[f] or ""
        hits = sorted({m.group(0) for m in _TM_WORDS.finditer(text)}, key=str.lower)
        # "not officially licensed" trong câu miễn trừ thì không tính
        if not_licensed:
            hits = [h for h in hits if not re.search(rf"not (?:officially )?{h}", text, re.I)]
        if hits:
            out.append(f"{label} chứa: {', '.join(hits)}")
    return out


ENTITY_FIELDS = ["brand_name", "schema_type", "tagline", "bio_short", "bio_long", "logo_path", "email_public",
                 "phone", "address", "handle", "legal_name", "licensed_note", "categories", "ships_to",
                 "bio_variants"]


@app.post("/property/{pid}/entity")
async def save_entity(pid: int, request: Request):
    form = await request.form()
    vals = {f: str(form.get(f, "")).strip() for f in ENTITY_FIELDS}
    vals["brand_name"] = vals["brand_name"] or "?"
    locked = 1 if form.get("locked") else 0
    cols = ", ".join(ENTITY_FIELDS)
    sets = ", ".join(f"{f}=excluded.{f}" for f in ENTITY_FIELDS)
    with connect() as conn:
        conn.execute(f"""INSERT INTO entity (property_id, {cols}, locked) VALUES (?, {', '.join('?' * len(ENTITY_FIELDS))}, ?)
                         ON CONFLICT(property_id) DO UPDATE SET {sets}, locked=excluded.locked""",
                     (pid, *[vals[f] for f in ENTITY_FIELDS], locked))
        conn.execute("UPDATE property SET gmail=?, chrome_profile=?, ga_id=? WHERE id=?",
                     (str(form.get("gmail", "")), str(form.get("chrome_profile", "")), str(form.get("ga_id", "")), pid))
    return _redirect(f"/property/{pid}")


@app.post("/property/{pid}/fetch")
def fetch_site(pid: int):
    """Đọc web công khai → lưu snapshot → điền các ô hồ sơ còn trống → ghi nhận mạng xã hội đã có."""
    with connect() as conn:
        prop = conn.execute("SELECT * FROM property WHERE id=?", (pid,)).fetchone()
    data = site_extract.extract(prop["domain"])
    sug = site_extract.suggestions(data) if not data.get("errors") else {}
    with connect() as conn:
        conn.execute("INSERT INTO site_snapshot (property_id, platform, data) VALUES (?,?,?)",
                     (pid, data.get("platform", "unknown"), json.dumps(data, ensure_ascii=False)))
        ent = conn.execute("SELECT * FROM entity WHERE property_id=?", (pid,)).fetchone()
        if not ent:
            conn.execute("INSERT INTO entity (property_id, brand_name) VALUES (?,?)", (pid, prop["name"]))
            ent = conn.execute("SELECT * FROM entity WHERE property_id=?", (pid,)).fetchone()
        if not ent["locked"]:
            for field, value in sug.items():
                # chỉ điền ô trống; tên thương hiệu mặc định (= tên web) cũng được thay
                current = ent[field]
                if value and (not current or (field == "brand_name" and current == prop["name"])):
                    conn.execute(f"UPDATE entity SET {field}=? WHERE property_id=?", (value, pid))
        # Mạng xã hội đã có trên web → ghi nhận là entity link đang live
        for pname, url in (data.get("socials") or {}).items():
            plat = conn.execute("SELECT id FROM platform WHERE name=?", (pname,)).fetchone()
            conn.execute("""INSERT OR IGNORE INTO placement (property_id, platform_id, source_url, target_url, status)
                            VALUES (?,?,?,?, 'live')""",
                         (pid, plat["id"] if plat else None, url, f"https://{prop['domain']}/"))
    return _redirect(f"/property/{pid}?fetched=1")


# ---------------- Đợt index ----------------

@app.get("/index-batches", response_class=HTMLResponse)
def index_batches(request: Request):
    with connect() as conn:
        batches = conn.execute("""
            SELECT b.*, COUNT(p.id) AS total,
                   SUM(CASE WHEN p.indexed=1 THEN 1 ELSE 0 END) AS indexed,
                   SUM(CASE WHEN p.indexed=0 THEN 1 ELSE 0 END) AS not_indexed,
                   SUM(CASE WHEN p.indexed IS NULL THEN 1 ELSE 0 END) AS unchecked
            FROM index_batch b LEFT JOIN placement p ON p.index_batch_id=b.id
            GROUP BY b.id ORDER BY b.id DESC""").fetchall()
        waiting = conn.execute("""
            SELECT pr.id, pr.name, COUNT(p.id) AS n FROM property pr
            JOIN placement p ON p.property_id=pr.id
            WHERE p.status='live' AND p.index_batch_id IS NULL AND COALESCE(p.indexed,0)=0
            GROUP BY pr.id ORDER BY pr.name""").fetchall()
    return templates.TemplateResponse(request, "index_batches.html",
                                      {"batches": batches, "waiting": waiting})


@app.post("/index-batches")
def create_batch(name: str = Form(""), property_id: str = Form(""), limit: int = Form(50)):
    sql = ("SELECT p.id FROM placement p LEFT JOIN platform f ON f.id=p.platform_id "
           "WHERE p.status='live' AND p.index_batch_id IS NULL AND COALESCE(p.indexed,0)=0")
    args: list = []
    if property_id:
        sql += " AND p.property_id=?"; args.append(int(property_id))
    sql += " ORDER BY COALESCE(f.entity_tier,'Z'), p.created_at LIMIT ?"; args.append(max(1, limit))
    with connect() as conn:
        ids = [r[0] for r in conn.execute(sql, args)]
        if not ids:
            return _redirect("/index-batches")
        n = conn.execute("SELECT COUNT(*) FROM index_batch").fetchone()[0] + 1
        cur = conn.execute("INSERT INTO index_batch (name) VALUES (?)", (name.strip() or f"Đợt {n}",))
        conn.executemany("UPDATE placement SET index_batch_id=? WHERE id=?", [(cur.lastrowid, i) for i in ids])
    return _redirect(f"/index-batches/{cur.lastrowid}")


@app.get("/index-batches/{bid}", response_class=HTMLResponse)
def batch_view(request: Request, bid: int):
    with connect() as conn:
        batch = conn.execute("SELECT * FROM index_batch WHERE id=?", (bid,)).fetchone()
        rows = conn.execute("""
            SELECT p.*, pr.name AS prop_name, f.name AS platform_name, f.entity_tier
            FROM placement p JOIN property pr ON pr.id=p.property_id LEFT JOIN platform f ON f.id=p.platform_id
            WHERE p.index_batch_id=? ORDER BY pr.name, f.entity_tier""", (bid,)).fetchall()
    return templates.TemplateResponse(request, "index_batch.html", {"batch": batch, "rows": rows})


@app.get("/index-batches/{bid}/urls.txt", response_class=PlainTextResponse)
def batch_txt(bid: int):
    with connect() as conn:
        urls = [r[0] for r in conn.execute("SELECT source_url FROM placement WHERE index_batch_id=?", (bid,))]
    return "\n".join(urls) + "\n"


@app.post("/index-batches/{bid}/submitted")
def batch_submitted(bid: int):
    with connect() as conn:
        conn.execute("UPDATE index_batch SET submitted_at=datetime('now') WHERE id=?", (bid,))
    return _redirect(f"/index-batches/{bid}")


@app.post("/index-batches/{bid}/check")
def batch_check(bid: int, bg: BackgroundTasks):
    bg.add_task(checker.run_batch, bid)
    return _redirect(f"/index-batches/{bid}?checking=1")


@app.post("/property/{pid}/placement")
def add_placement(pid: int, source_url: str = Form(...), platform_id: str = Form(""),
                  target_url: str = Form(""), anchor: str = Form(""), status: str = Form("live")):
    with connect() as conn:
        domain = conn.execute("SELECT domain FROM property WHERE id=?", (pid,)).fetchone()[0]
        conn.execute("""INSERT OR IGNORE INTO placement (property_id, platform_id, source_url, target_url, anchor, status)
                        VALUES (?,?,?,?,?,?)""",
                     (pid, int(platform_id) if platform_id else None, source_url.strip(),
                      target_url.strip() or f"https://{domain}/", anchor.strip(), status))
    return _redirect(f"/property/{pid}")


@app.post("/placement/{plid}/delete")
def delete_placement(plid: int):
    with connect() as conn:
        pid = conn.execute("SELECT property_id FROM placement WHERE id=?", (plid,)).fetchone()[0]
        conn.execute("DELETE FROM placement WHERE id=?", (plid,))
    return _redirect(f"/property/{pid}")


@app.post("/property/{pid}/check")
def check_now(pid: int, bg: BackgroundTasks):
    bg.add_task(checker.run_all, pid)
    return _redirect(f"/property/{pid}?checking=1")


@app.get("/platforms", response_class=HTMLResponse)
def platforms(request: Request, group: str = "entity", kind: str = "", q: str = "",
              rel: str = "useful", tier: str = ""):
    """group=entity: chấm theo hạng uy tín (tier). group=backlink: chấm theo mức liên quan chủ đề (rel)."""
    sql = "SELECT * FROM platform WHERE active=1"
    args: list = []
    if group == "entity":
        sql += " AND entity_tier IS NOT NULL"
        if tier in ("A", "B", "C"):
            sql += " AND entity_tier=?"; args.append(tier)
        order = "entity_tier, priority DESC, name"
    else:
        if rel == "useful":
            sql += " AND relevance IN ('high','medium')"
        elif rel in ("high", "medium", "none"):
            sql += " AND relevance=?"; args.append(rel)
        order = "CASE relevance WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, priority DESC, name"
    if kind:
        sql += " AND kind=?"; args.append(kind)
    if q:
        sql += " AND (name LIKE ? OR topics LIKE ? OR rules LIKE ?)"; args += [f"%{q}%"] * 3
    sql += f" ORDER BY {order} LIMIT 600"
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
        kinds = [r[0] for r in conn.execute("SELECT DISTINCT kind FROM platform ORDER BY 1")]
    return templates.TemplateResponse(request, "platforms.html",
                                      {"rows": rows, "group": group, "kind": kind, "q": q, "kinds": kinds, "rel": rel, "tier": tier})
