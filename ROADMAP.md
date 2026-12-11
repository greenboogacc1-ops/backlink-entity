# Roadmap: App quản lý Entity Link & Backlink (thị trường Global)

> Ngày lập: 2026-12-10 · Trạng thái: bản nháp, chờ chốt trước khi code

---

## 0. Tóm tắt nghiên cứu đầu vào

### 0.1 BoxiBoxi/backlink-launchpad (MIT, Wriai)
| Mục | Hiện trạng | Ý nghĩa với dự án mình |
|---|---|---|
| Kiến trúc | Electron + React 19 + TS + SQLite (drizzle) + playwright-core + extension MV3 | Là app **desktop 1 người, 1 dự án launch**. Mình cần **đa web, chạy job nền 24/7** → nên làm web app server, **tái sử dụng** catalog + ý tưởng, không fork nguyên khối |
| Catalog | `catalog/sites.json` ~400–500 site; field: `name, url, submitUrl, type, language (en/vi), priority, format, topics, rules, maxLength, needsReview` | Import được. **Lọc bỏ `language = "vi"`** (~30 site: Viblo, Tinh tế, VOZ, Spiderum, Webtretho…) |
| Thiếu trong catalog | Không có field dofollow, country, DR (license Ahrefs cấm lưu bulk) | Phải bổ sung: `link_rel_observed`, `country/geo`, `niche`, `cost`, `account_required`, `captcha`… |
| Tính năng hay nên học | AI viết bài theo từng site, queue "Start session", **Link monitor** (live / có link / rel / anchor), extension điền form + "form recipes" | Giữ lại cả 4 |
| Ranh giới tự động | App **không tự bấm submit, không giải CAPTCHA, không tự tạo account** — người dùng review & bấm | Nên giữ nguyên nguyên tắc này (xem mục 3) |
| Nhiều site `needsReview` | Submit URL/chính sách chưa xác minh | Cần job kiểm tra sống/chết + quy trình duyệt catalog |

### 0.2 treg.to
- **Là gì:** cổng API trả theo lượt gọi ("OpenRouter cho tool & data"), proxy tới ~4.300 endpoint của nhiều nhà cung cấp. Mã nguồn mở: `superdesigndev/treg`.
- **Không phải:** dịch vụ đi link, index link, rút gọn link hay tạo profile. → Dùng làm **lớp dữ liệu SEO**, không phải lớp "đi backlink".
- **SEO data có sẵn:** backlink summary/list, anchor text, link-gap/intersect, competitor overlap, "check referring sites" từ **Moz, DataForSEO, SE Ranking, Serpstat, Majestic, Semrush** (Majestic/Semrush cần key riêng).
- **API:** `POST https://treg.to/call/<endpoint-id>`, header `X-Treg-Token`; tra endpoint qua `GET /catalog/search?q=...` (không cần token); có `/openapi.json`, MCP `https://treg.to/mcp`.
- **Giá:** prepaid, không phí tháng, tuyên bố 0% markup; $1 free. Ví dụ: Serpstat summary ~$0.0025/call, Moz summary ~$0.013/target, DataForSEO ~$0.024/call, SE Ranking list ~$0.00018/dòng. BYOK (dùng key riêng) không bị tính phí.
- **Lưu ý:** treg **không tự failover** giữa provider (trừ routed tools); chưa rõ rate limit; chưa đọc Terms → cần kiểm tra trước khi dùng cho production.

---

## 1. Mục tiêu sản phẩm

1. **Dashboard quản trị nhiều website** (portfolio) — mỗi web là 1 "Property" với entity, mục tiêu từ khóa, ngân sách link.
2. **Quản lý Entity Link**: hồ sơ thương hiệu/tổ chức nhất quán trên các nền tảng uy tín, sinh `sameAs` schema, theo dõi tính nhất quán NAP.
3. **Quản lý Backlink**: kho cơ hội → hàng đợi → đặt link → giám sát → báo cáo.
4. **Bán tự động** việc đi link (AI soạn nội dung, extension điền form, tự lưu URL bài đăng) — người duyệt cuối cùng.
5. **Chiến lược dựa trên dữ liệu** từ API trả phí (qua treg.to hoặc BYOK) + Google Search Console (miễn phí).

---

## 2. Cần bổ sung gì? (những thứ chưa có trong yêu cầu ban đầu)

| # | Bổ sung | Vì sao quan trọng |
|---|---|---|
| 1 | **Entity Hub** riêng cho mỗi web: Organization/Person/LocalBusiness, logo, mô tả chuẩn (short/long), NAP, founder, social handles | Entity link khác backlink: mục tiêu là **nhất quán & được Google nhận diện** (Knowledge Graph), không phải số lượng |
| 2 | **Sinh JSON-LD `sameAs`** tự động từ các entity link đã live | Đóng vòng lặp: profile tạo ra → khai báo ngược trên web |
| 3 | **Chống footprint giữa các web của bạn** (cảnh báo dùng chung IP/hosting, GA ID, template, interlink chéo dày đặc, anchor trùng) | Sở hữu nhiều web = rủi ro bị Google coi là link network/PBN; 1 web dính manual action có thể kéo cả cụm |
| 4 | **Phân bổ anchor text & velocity** (tỷ lệ brand / URL / generic / exact-match, số link/tuần) | Tránh over-optimization – nguyên nhân phạt phổ biến nhất |
| 5 | **Google Search Console + GA4 API** | Miễn phí, dữ liệu thật về link Google đã thấy, index, traffic — đo hiệu quả backlink |
| 6 | **Kiểm tra index của trang chứa link** | Link nằm trên trang không được index ≈ không giá trị |
| 7 | **Quản lý chi phí API** (budget/tháng mỗi web, cache kết quả, log từng call & giá) | Pay-per-call dễ đội chi phí nếu job chạy dày |
| 8 | **Toxic link & disavow** (gắn cờ, xuất file disavow.txt) | Bảo vệ khi bị negative SEO |
| 9 | **Vault tài khoản** (mã hoá, ai tạo, email nào, 2FA ở đâu) | Hàng trăm profile × nhiều web – không quản được bằng Excel |
| 10 | **Phân quyền & nhiều người dùng** (Owner / SEO / CTV) + audit log | Nếu thuê CTV đi link |
| 11 | **Mở rộng catalog Global**: theo `niche`, `country/geo`, `language` (en, es, de, fr…), `link_type` (profile, directory, guest post, PR, citation, Q&A, podcast…) | Catalog gốc thiên về SaaS/AI launch |
| 12 | **Kênh link chất lượng cao**: guest post/outreach CRM, digital PR (HARO-type/Qwoted/Featured), unlinked brand mentions, broken-link building | Directory/profile chỉ là nền; tăng trưởng thật đến từ các kênh này |
| 13 | **Báo cáo định kỳ** (PDF/email hàng tuần) theo web | Xem nhanh sức khoẻ portfolio |

---

## 3. Nguyên tắc tự động hoá (ranh giới nên giữ)

**Tự động hoàn toàn:** kéo dữ liệu API, tìm cơ hội, chấm điểm, AI soạn nội dung, tạo hàng đợi, giám sát link, kiểm tra index, cảnh báo, báo cáo, sinh schema.

**Bán tự động (người bấm cuối):** đăng ký tài khoản, điền & submit form, đăng bài — extension điền sẵn, người review rồi bấm.

**Không xây:** giải/vượt CAPTCHA, tạo account hàng loạt bằng email ảo, spin nội dung hàng loạt, tool "auto-post" vô diện. Lý do thực tế: vi phạm ToS các nền tảng (bị ban hàng loạt, mất luôn entity link đã xây), và rơi vào **Google link spam policies** → rủi ro cho cả hệ thống web. Mục tiêu là **tốc độ xử lý của con người tăng 5–10×**, không phải thay thế hoàn toàn.

---

## 4. Kiến trúc đề xuất

```
┌──────────────── Web App (Next.js + TS) ───────────────┐
│ Dashboard portfolio · Entity Hub · Opportunities ·    │
│ Queue · Link Monitor · Reports · Settings/Budget      │
└──────────────┬─────────────────────────────┬──────────┘
               │ API (tRPC/REST)             │
┌──────────────▼─────────┐     ┌─────────────▼──────────┐
│ Backend (Node/TS)       │     │ Browser Extension MV3   │
│ - PostgreSQL (Drizzle)  │◄────┤ - điền form theo recipe │
│ - Redis + BullMQ (jobs) │     │ - bắt URL bài đã đăng   │
│ - Provider adapters ────┼──►  treg.to / DataForSEO / Moz / Ahrefs (BYOK)
│ - GSC / GA4 / Indexing  │──►  Google APIs
│ - AI (Claude API)       │──►  soạn bio, bài, mô tả theo site
│ - Crawler kiểm tra link │     (Playwright/HTTP fetch)
└─────────────────────────┘
```

- **Self-host**: 1 VPS (Docker Compose: app + Postgres + Redis + worker). Có thể chạy local trước.
- **Provider adapter layer**: interface chung `getBacklinkSummary / listBacklinks / linkGap / checkReferring` → cài đặt cho treg.to, gọi thẳng DataForSEO, v.v. Đổi nhà cung cấp không ảnh hưởng UI; tự làm failover mà treg không làm.
- Tái sử dụng từ launchpad (MIT, giữ ghi chú bản quyền): `sites.json`, logic `linkAnalysis/postDetect`, ý tưởng form recipes.

### Data model chính
- `property` (web của bạn): domain, niche, geo, ngôn ngữ, GSC link, budget API, hosting/IP (cho cảnh báo footprint)
- `entity` (1–n / property): loại schema, tên, mô tả chuẩn, NAP, logo, handles
- `platform` (catalog): url, submit_url, type, link_type, niche[], geo[], lang, rel_observed, authority (DR/DA cache), cost, captcha, account_required, status, last_checked
- `account` (vault): platform × entity, username, email, secret mã hoá, 2FA note
- `opportunity`: nguồn (catalog / link-gap / mention / broken-link), điểm, trạng thái
- `placement` (link đã đặt): source_url, target_url, anchor, rel, live, indexed, first_seen, last_checked, cost
- `content`: bản nháp AI theo platform, phiên bản, người duyệt
- `api_call_log`: provider, endpoint, property, cost, cache_key
- `alert`, `report`, `user/role`, `audit_log`

---

## 5. Roadmap theo giai đoạn

> **Tiến độ 2026-12-10:** Phase 0 + phần lõi Phase 1 đã có bản chạy local (Python/FastAPI/SQLite thay cho Next.js vì máy chưa có Node): dashboard, hồ sơ entity, checklist 26 nền tảng entity, nhập link, kiểm tra live/link/rel, JSON-LD sameAs, adapter treg.to có trần ngân sách. Chưa làm: chọn endpoint SERP thật cho kiểm tra index, đặt lịch chạy hằng ngày.

> **Catalog (2026-12-10): chấm theo 2 tiêu chí độc lập**
> - **Entity** (`entity_tier` A/B/C): độ uy tín để đặt hồ sơ thương hiệu, không xét chủ đề. 104 nền tảng: A 15, B 36, C 53 (48 tự soạn + 47 từ launchpad + 9 diễn đàn thể thao). Làm A → B → C; nền tảng cần địa chỉ thật được đánh dấu.
> - **Backlink** (`relevance`): mức liên quan chủ đề thể thao. 22 cao (diễn đàn, contributor, PR) + 8 trung bình (blog tự đăng bài chủ đề).
> - Một nền tảng có thể thuộc cả hai (vd: diễn đàn thể thao = hồ sơ entity + nơi được nhắc tên).
> - Nguồn link mạnh chưa đưa vào catalog vì không có URL chung: tài trợ đội/giải trẻ địa phương, bài dữ liệu cho digital PR.

> **Hồ sơ & index (2026-12-10):** nút "Lấy thông tin từ web" (Shopify đã thử với shop thật; BigCommerce chưa thử được); hồ sơ chuẩn có handle, tên pháp lý, danh mục, thị trường giao hàng, câu cấp phép, nhiều phiên bản bio, khoá sau khi duyệt. Trang "Đợt index": gom link live chưa index theo đợt (A→B→C), xuất .txt, đánh dấu ngày gửi, theo dõi tỉ lệ index. Người dùng chọn tạo đủ hồ sơ A/B/C trong 1 ngày/web và index theo đợt.

### Phase 0 — Chuẩn bị (1 tuần)
- Chốt stack, khởi tạo repo, Docker Compose, CI.
- Mở tài khoản treg.to ($1 free) + test 3–5 endpoint backlink; đọc Terms & rate limit.
- So sánh chi phí treg vs DataForSEO trực tiếp cho khối lượng dự kiến.
- Import `sites.json`, lọc bỏ `vi`, bổ sung field mới, đánh dấu `needsReview`.
- **Deliverable:** repo chạy được, catalog sạch, bảng ước tính chi phí API/tháng.

### Phase 1 — MVP: Portfolio + Entity Hub + Tracking (3–4 tuần)
- CRUD Property, Entity, Platform, Account vault (mã hoá).
- Checklist entity link theo loại entity (Organization/Person/LocalBusiness) với nền tảng ưu tiên Global.
- Nhập link thủ công/CSV → **Link Monitor** (live, có link, rel, anchor) chạy job định kỳ.
- Sinh JSON-LD `sameAs` + kiểm tra nhất quán NAP/mô tả.
- Dashboard tổng: số entity link live, backlink live/lost, cảnh báo.
- **Deliverable:** quản lý toàn bộ entity/backlink hiện có của tất cả web tại 1 chỗ.

### Phase 2 — Dữ liệu & Chiến lược (3 tuần)
- Provider adapter: treg.to (Serpstat/SE Ranking cho chi phí thấp, Moz/DataForSEO khi cần sâu).
- Kéo backlink profile từng web + 3–5 đối thủ/web → **link-gap** → tự tạo Opportunity.
- Kết nối GSC (links, index coverage, query) + GA4.
- Anchor distribution, velocity, cảnh báo over-optimization; **cảnh báo footprint** giữa các web.
- Budget guard + cache (VD: profile đối thủ cache 30 ngày).
- **Deliverable:** mỗi web có "kế hoạch link tháng" gợi ý tự động.

### Phase 3 — Bán tự động đi link (4 tuần)
- AI (Claude API) soạn bio/description/bài theo từng platform, giữ giọng thương hiệu, nhiều biến thể, không trùng lặp.
- Queue theo ưu tiên, "Start session" như launchpad.
- Extension MV3: điền form theo recipe, upload logo/ảnh, người bấm submit; tự bắt URL bài đăng → tạo Placement.
- Kiểm tra index trang chứa link (GSC URL Inspection cho trang của bạn; với trang bên ngoài dùng API SERP qua treg).
- **Deliverable:** 1 người xử lý 30–50 platform/ngày cho nhiều web.

### Phase 4 — Kênh link chất lượng & Báo cáo (3–4 tuần)
- Outreach CRM: tìm site guest post/niche edits, contact, trạng thái, follow-up (gửi mail cần người duyệt).
- Unlinked brand mentions, broken-link opportunities.
- Toxic link scoring + xuất disavow.
- Báo cáo PDF/email tuần, phân quyền CTV, audit log.

### Phase 5 — Tối ưu (liên tục)
- Đo tương quan link mới ↔ thứ hạng/traffic để chấm lại điểm platform.
- MCP server nội bộ để hỏi Claude trực tiếp về portfolio.
- Mở rộng catalog đa ngôn ngữ theo thị trường đang bán.

**Tổng thời gian MVP dùng được (Phase 0–2): ~7–8 tuần** (1 dev full-time).

---

## 6. Ước tính chi phí vận hành (tham khảo, cần xác minh)
| Hạng mục | Ước tính |
|---|---|
| VPS (4GB RAM) | ~$10–25/tháng |
| Data SEO qua treg (VD 10 web × 5 đối thủ, refresh tháng, summary + 1.000 dòng list) | ~$5–30/tháng tuỳ provider |
| AI nội dung (Claude API) | ~$10–50/tháng tuỳ khối lượng |
| GSC / GA4 | Miễn phí |

---

## 7. Quyết định đã chốt (2026-12-10)
| Câu hỏi | Trả lời | Ảnh hưởng thiết kế |
|---|---|---|
| Số web | ~10 | Postgres + 1 VPS dư sức; không cần multi-tenant phức tạp |
| Thị trường | US, EU — chỉ tiếng Anh | Catalog chỉ giữ `lang = en`; thêm `geo` (US/UK/EU) để ưu tiên citation/directory theo vùng; trang/biểu mẫu cần lưu ý GDPR khi lưu dữ liệu người liên hệ outreach EU |
| API key riêng | Chưa có | **Dùng treg.to làm nguồn dữ liệu chính** (1 token, nạp trước). Ưu tiên provider rẻ (Serpstat, SE Ranking); Moz/DataForSEO khi cần sâu. Bỏ qua Majestic/Semrush (bắt buộc key riêng) |
| Hosting | Không dùng chung | Rủi ro footprint thấp; module cảnh báo footprint vẫn giữ nhưng chỉ kiểm tra GA/GTM ID, template, interlink chéo và anchor trùng |

| Hạ tầng | **Không dùng VPS** — chạy local trên máy Windows | SQLite thay Postgres/Redis; job kiểm tra index chạy 1 lần/ngày bằng scheduled task khi máy bật |
| Cách đi link | Claude điều khiển Chrome (Claude in Chrome), mỗi web = 1 Chrome profile + 1 Gmail riêng | Phase 3 đổi từ "extension tự viết" sang "Claude in Chrome + checklist"; người dùng xử lý mật khẩu, CAPTCHA, mã xác minh, màn hình cấp quyền Google |
| Niche | Áo custom in tên/số theo phong cách bóng bầu dục, bóng chày, bóng rổ, bóng đá — **cả 10 web là shop độc lập, không cấp phép** (xác nhận 2026-12-10; Shopify, vd vaileudecor.com) | Hồ sơ/bio không dùng tên giải đấu, đội, "official/licensed/authentic" (app cảnh báo). Merchant Center, Meta, Pinterest rủi ro khiếu nại IP. Backlink hướng vào cá nhân hoá, quà tặng, đội phong trào, fantasy league thay vì diễn đàn fan/sưu tầm hàng chính hãng |

### Còn cần chốt
1. Hàng chính hãng/đại lý được cấp phép hay không?
2. Một mình dùng hay có CTV/đội SEO?
3. Ngân sách API tối đa/tháng (gợi ý khởi điểm $20–30 cho 10 web)?
4. Niche của 10 web (để lọc catalog và chọn đối thủ)?
