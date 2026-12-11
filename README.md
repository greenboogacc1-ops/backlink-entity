# Entity & Backlink Manager (local)

App chạy trên máy Windows để quản lý entity link và backlink cho ~10 web áo đấu (US/EU, tiếng Anh).
Roadmap: [ROADMAP.md](ROADMAP.md)

## Cài trên máy mới
Cần: Python 3.13, Git, Google Chrome.
```powershell
git clone https://github.com/<tài-khoản>/<tên-kho>.git "E:\backlink entity"
cd "E:\backlink entity"
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env
```
Rồi điền `TREG_TOKEN` trong `.env`. Thư mục `browser_profiles` (phiên Chrome đã đăng nhập) **không có trên GitHub**:
đăng nhập lại từng tài khoản trên máy mới.

## Đồng bộ giữa các máy
Trước khi làm: `git pull`. Làm xong: tắt app rồi
```powershell
git add -A; git commit -m "cap nhat"; git push
```
Không mở app trên 2 máy cùng lúc (file `data/backlink.db` sẽ xung đột).

## Chạy app
```powershell
cd "E:\backlink entity"
.\.venv\Scripts\python.exe -X utf8 -m uvicorn app.main:app --port 8765
```
Mở http://localhost:8765

## Nạp / cập nhật danh sách nền tảng
```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\import_catalog.py
```
- `data/entity_platforms.json`: 26 nền tảng entity tự soạn (sửa trực tiếp file này rồi chạy lại lệnh).
- Catalog backlink-launchpad (MIT, © Wriai): chỉ giữ site tiếng Anh. Phần lớn là directory cho SaaS/AI, nhiều mục không hợp ngách áo đấu → lọc bằng ô tìm kiếm.

## Kiểm tra link hằng ngày
```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\daily_check.py
```
Đặt lịch 8h sáng mỗi ngày (chạy một lần):
```powershell
schtasks /Create /SC DAILY /ST 08:00 /TN "BacklinkDailyCheck" /TR "\"E:\backlink entity\.venv\Scripts\python.exe\" -X utf8 \"E:\backlink entity\scripts\daily_check.py\""
```
- Trang trả 401/403/429/503 (chặn bot) được ghi là "blocked", không bị đánh dấu mất link.
- Mạng xã hội render bằng JavaScript (Instagram, TikTok, Facebook) thường không thấy link trong HTML → cột "Có link" sẽ là "Không thấy" dù link vẫn có.
- Kiểm tra index chỉ chạy khi đã điền `TREG_TOKEN` trong `.env`. Dùng Google SERP qua treg.to (litescrape ~$0.00015/lần, dự phòng crawl4ai ~$0.00038/lần); trần $20/tháng (`TREG_MONTHLY_BUDGET`).

## Đi hồ sơ entity (bán tự động)
Chuẩn bị trong app (trang của web): bấm **Lấy thông tin từ web** → điền **handle**, **bio ngắn**, **bio dài**,
vài **phiên bản bio** → tick **Đã duyệt, khoá hồ sơ** → Lưu.

**Cách nhanh (tự động 4 nền tảng: Pinterest, WordPress.com, Vimeo, Blogger):**
```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\auto_profiles.py <domain> --dry
```
```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\auto_profiles.py <domain>
```
- Lệnh đầu chỉ kiểm tra (nền tảng nào đã có, nào sẽ tạo). Lệnh sau tạo thật.
- Cần: hồ sơ entity đã có handle + bio, và Gmail của web đã đăng nhập trong Chrome riêng của web.
- Gặp CAPTCHA, mật khẩu Google hay xác minh: máy kêu "bíp" và script dừng chờ; bạn xử lý trong Chrome là nó tự chạy tiếp.
- Lỗi ở nền tảng nào: ảnh chụp ở `data\shots\<nền tảng>.png`, các nền tảng khác vẫn chạy.
- Chỉ chạy vài nền tảng: thêm `--only pinterest,vimeo`.

Cách bán tự động (mọi nền tảng hạng A; đóng các cửa sổ Chrome *của script* cho web khác trước nếu dùng cùng cổng):
```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\entity_runner.py vaileudecor.com --tier A
```
- Mỗi web một Chrome riêng: `browser_profiles\<domain>` (không đụng Chrome hằng ngày). Lần đầu: đăng nhập Gmail của web.
- Từng nền tảng: script mở trang đăng ký → **bạn** tạo tài khoản (Google sign-up, mật khẩu, CAPTCHA, mã xác minh)
  → Enter → script mở trang sửa hồ sơ, điền tên/handle/bio/website, hỏi có gán logo không, tô vàng nút Lưu
  → **bạn** kiểm tra và bấm Lưu → Enter → nhập/xác nhận URL hồ sơ → script ghi vào app (trạng thái live).
- Phím: `s` bỏ qua nền tảng, `q` dừng, `f` điền lại trang đang mở (khi form nằm ở trang khác).
- Chỉ chạy vài nền tảng: `--only "pinterest,x (twitter)"`. Hạng khác: `--tier B`.
- Công thức từng nền tảng: `data/recipes.json` (URL đăng ký, trang sửa hồ sơ, mẫu URL công khai). Hạng B/C chưa có công thức:
  script vẫn mở trang và điền theo nhãn ô, bạn tự mở trang sửa hồ sơ rồi bấm `f`.
- Script **không** bấm Lưu/Gửi/Đăng ký, không nhập mật khẩu, không giải CAPTCHA, không tick điều khoản.
- Không chia sẻ thư mục `browser_profiles` (chứa phiên đăng nhập).

## Cấu trúc
```
app/db.py            schema SQLite (data/backlink.db)
app/main.py          giao diện web
app/checker.py       kiểm tra live / link / rel / index
app/providers/treg.py adapter treg.to + sổ chi phí + trần ngân sách
app/site_extract.py  đọc web Shopify/BigCommerce để điền hồ sơ
app/autofill.py      nhận diện & điền ô form (không bấm gửi)
scripts/entity_runner.py  đi hồ sơ entity theo hạng
data/recipes.json    công thức từng nền tảng
scripts/             import catalog, kiểm tra hằng ngày
```
