# Smart Dining

Hệ thống gợi ý địa điểm ăn uống theo vị trí kết hợp chat AI, bản đồ GPS, bộ lọc đa điều kiện, đánh giá nhà hàng và quản trị dữ liệu.

## Mục lục

- [Tính năng](#tính-năng)
- [Kiến trúc](#kiến-trúc)
- [Công nghệ](#công-nghệ)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Yêu cầu hệ thống](#yêu-cầu-hệ-thống)
- [Cài đặt và chạy bằng SQLite](#cài-đặt-và-chạy-bằng-sqlite)
- [Cài đặt và chạy bằng Docker](#cài-đặt-và-chạy-bằng-docker)
- [Biến môi trường](#biến-môi-trường)
- [Tài khoản mặc định](#tài-khoản-mặc-định)
- [Đường dẫn giao diện](#đường-dẫn-giao-diện)
- [API chính](#api-chính)
- [Chạy kiểm thử](#chạy-kiểm-thử)
- [Dữ liệu mẫu và seed](#dữ-liệu-mẫu-và-seed)
- [Xử lý lỗi thường gặp](#xử-lý-lỗi-thường-gặp)

## Tính năng

### Người dùng

- Tìm nhà hàng theo từ khóa và câu hỏi tự nhiên.
- Định vị GPS hoặc chọn vị trí thủ công.
- Tìm kiếm theo bán kính, loại món, ngân sách và đánh giá.
- Lọc theo tiện ích: bãi đỗ, phòng riêng, ngoài trời, thú cưng và món chay.
- Xem nhà hàng trên bản đồ và đồng bộ danh sách với ghim bản đồ.
- Trò chuyện với trợ lý AI để phân tích tiêu chí tìm kiếm.
- Lưu nhà hàng yêu thích và xem lịch sử tìm kiếm.
- Xem thực đơn, đánh giá và nhận xét nhà hàng.
- Cập nhật hồ sơ, sở thích và vị trí mặc định.

### Quản trị

- Quản lý người dùng, vai trò và trạng thái tài khoản.
- Quản lý nhà hàng, thực đơn, món ăn và hình ảnh.
- Kiểm duyệt đánh giá và nhận xét.
- Xem thống kê và dữ liệu hoạt động hệ thống.

## Kiến trúc

Dự án sử dụng kiến trúc 3 tầng:

```text
Trình duyệt / Mobile
        |
        | HTTP REST
        v
FastAPI Backend
  - Router
  - Schema
  - Service
  - RBAC / Authentication
        |
        | SQLAlchemy
        v
SQLite hoặc MySQL
```

Giao diện là HTML, CSS và JavaScript tĩnh được FastAPI phục vụ trực tiếp.

## Công nghệ

- Backend: Python 3.11+, FastAPI, Uvicorn
- ORM: SQLAlchemy
- Cơ sở dữ liệu: SQLite hoặc MySQL 8
- Xác thực: JWT và bcrypt
- Frontend: HTML, CSS, JavaScript
- Bản đồ: Leaflet
- Kiểm thử: pytest
- Triển khai: Docker và Docker Compose

## Cấu trúc thư mục

```text
food-recommendation/
├── app/
│   ├── core/          # Database, security, RBAC, email, prompt
│   ├── models/        # SQLAlchemy models
│   ├── routers/       # REST API và trang quản trị
│   ├── schemas/       # Pydantic schemas
│   ├── services/      # Logic xử lý nghiệp vụ
│   └── main.py        # Khởi tạo ứng dụng và seed dữ liệu
├── frontend/
│   ├── html/          # Trang thực tế FastAPI đang phục vụ
│   ├── css/           # Giao diện CSS
│   ├── js/            # JavaScript API, map và chat
│   └── *.html         # Các trang giao diện nguồn
├── database/
│   ├── init_db.sql
│   ├── seed_restaurants.sql
│   └── seed_restaurants.py
├── docs/              # Tài liệu, ERD và handover
├── tests/             # Bộ kiểm thử pytest
├── .env               # Biến môi trường cục bộ
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── run.py
```

## Yêu cầu hệ thống

- Python 3.11 hoặc 3.12
- pip và python-venv
- Trình duyệt hỗ trợ JavaScript và GPS
- Docker và Docker Compose nếu chạy bằng container

## Cài đặt và chạy bằng SQLite

Chạy toàn bộ lệnh tại thư mục gốc của dự án.

### Linux

```bash
cd /home/thienphu/thienphu/rikkei/smart-dining/food-recommendation

sudo apt update
sudo apt install -y python3-pip python3-venv

python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Tạo file `.env`:

```env
DATABASE_URL=sqlite:///./smart_dining.db
```

Khởi động ứng dụng:

```bash
python run.py
```

Hoặc chạy bằng Uvicorn:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Dừng server bằng `Ctrl+C`.

## Cài đặt và chạy bằng Docker

Docker Compose khởi tạo MySQL 8, nạp schema và seed dữ liệu:

```bash
docker compose up --build -d
```

Xem trạng thái:

```bash
docker compose ps
```

Xem log:

```bash
docker compose logs -f web
docker compose logs -f db
```

Dừng và giữ dữ liệu:

```bash
docker compose down
```

Dừng và xóa volume dữ liệu:

```bash
docker compose down -v
```

Cấu hình MySQL trong Docker:

- Host nội bộ: `db`
- Cổng host: `3307`
- Database: `food_recommendation`
- Root password: `rootpassword`

## Biến môi trường

### SQLite

```env
DATABASE_URL=sqlite:///./smart_dining.db
PORT=8000
UVICORN_RELOAD=false
```

### MySQL

```env
DATABASE_URL=mysql+pymysql://root:rootpassword@127.0.0.1:3307/food_recommendation
PORT=8000
UVICORN_RELOAD=false
```

| Biến | Mô tả | Mặc định |
|---|---|---|
| `DATABASE_URL` | Chuỗi kết nối SQLAlchemy | Bắt buộc |
| `PORT` | Cổng Uvicorn | `8000` |
| `UVICORN_RELOAD` | Bật reload khi phát triển | `false` |

## Tài khoản mặc định

| Vai trò | Email | Mật khẩu |
|---|---|---|
| Quản trị viên | `admin@smartdining.vn` | `123456` |
| Người dùng | `sinhvien@example.com` | `123456` |

Tài khoản seed được tạo tự động khi ứng dụng khởi động lần đầu.

## Đường dẫn giao diện

| Trang | Đường dẫn |
|---|---|
| Trang chủ | http://127.0.0.1:8000/ |
| Swagger API | http://127.0.0.1:8000/docs |
| ReDoc | http://127.0.0.1:8000/redoc |
| Đăng nhập | http://127.0.0.1:8000/login |
| Đăng ký | http://127.0.0.1:8000/register |
| Hồ sơ | http://127.0.0.1:8000/profile |
| Sở thích | http://127.0.0.1:8000/preferences |
| Yêu thích và lịch sử | http://127.0.0.1:8000/favorites-history |
| Quản trị | http://127.0.0.1:8000/admin |
| Quản lý nhà hàng | http://127.0.0.1:8000/admin-restaurants |
| Quản lý thực đơn | http://127.0.0.1:8000/admin/menu |
| Quản lý hình ảnh | http://127.0.0.1:8000/admin/images |
| Quản lý người dùng và đánh giá | http://127.0.0.1:8000/admin-users-reviews |

## API chính

- `/api/auth` - đăng ký, đăng nhập và xác thực.
- `/api/restaurants` - danh sách, chi tiết và bộ lọc nhà hàng.
- `/api/search` - lịch sử tìm kiếm và tiêu chí AI.
- `/api/chat` - hội thoại và gợi ý nhà hàng.
- `/api/geo` - tìm kiếm địa lý và tính khoảng cách.
- `/api/favorites` - danh sách nhà hàng yêu thích.
- `/api/reviews` - đánh giá và bình luận.
- `/api/notifications` - thông báo người dùng.
- `/api/preferences` - sở thích cá nhân.
- `/api/users` - hồ sơ và người dùng.
- `/api/admin` - quản trị hệ thống.

Danh sách đầy đủ và schema dữ liệu xem tại `/docs`.

## Chạy kiểm thử

Kích hoạt môi trường ảo:

```bash
source .venv/bin/activate
```

Chạy toàn bộ test:

```bash
pytest -q
```

Chạy một file test:

```bash
pytest -q tests/test_auth.py
```

Chạy test liên quan bản đồ:

```bash
pytest -q tests/test_geo.py tests/test_geocoding.py tests/test_map_markers_radius_popup.py
```

Chạy test giao diện và xác thực:

```bash
pytest -q tests/test_ui_and_auth.py tests/test_restaurant_detail_api_ui.py
```

## Dữ liệu mẫu và seed

Khi khởi động, ứng dụng tạo bảng và tài khoản mẫu nếu chưa tồn tại. Nếu số lượng nhà hàng dưới 50, hệ thống tự gọi seed dữ liệu nhà hàng.

Seed thủ công bằng Python:

```bash
python database/seed_restaurants.py
```

Seed SQL qua MySQL Docker được nạp từ:

- `database/init_db.sql`
- `database/seed_restaurants.sql`

## Xử lý lỗi thường gặp

### Thiếu biến DATABASE_URL

Tạo `.env` tại thư mục gốc:

```env
DATABASE_URL=sqlite:///./smart_dining.db
```

Sau đó chạy lại ứng dụng.

### Cổng 8000 đã được sử dụng

Tìm tiến trình:

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

Dừng tiến trình đang chiếm cổng:

```bash
kill <PID>
```

Hoặc đổi cổng:

```bash
PORT=8001 python run.py
```

Sau đó truy cập http://127.0.0.1:8001/

### No module named pip hoặc thiếu thư viện

Cài pip và tạo lại môi trường:

```bash
sudo apt install -y python3-pip python3-venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Docker không kết nối được database

Kiểm tra container:

```bash
docker compose ps
```

Khởi tạo lại từ đầu nếu dữ liệu local bị lỗi:

```bash
docker compose down -v
docker compose up --build -d
```

## Phát triển giao diện

- File được FastAPI phục vụ cho trang chủ: `frontend/html/index.html`.
- CSS inline nằm trong phần `<style>` của từng file HTML.
- JavaScript chung nằm trong `frontend/js/`.
- Mobile được thiết kế theo breakpoint `768px`.
- Khi thay đổi HTML/CSS, reload trình duyệt hoặc dùng URL cache-buster để tránh cache.