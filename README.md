# Djayaraya Coffee POS API

REST API backend mandiri untuk sistem kasir (Point of Sale) UMKM Coffee Shop **Djayaraya Coffee**, dibangun dengan **Django**, **Django Ninja**, **MariaDB 11**, **Redis 7**, dan **Docker Compose**.

## Tech Stack
- **Backend:** Python 3.12, Django 5, Django Ninja (OpenAPI/Swagger)
- **Database:** MariaDB 11 (`dj-database-url` + `mysqlclient`, 100% ORM portabel, `DecimalField(max_digits=12, decimal_places=2)`, `TZ=Asia/Jakarta`)
- **Cache:** Redis 7 untuk caching `GET /api/products` & `GET /api/reports/summary` dengan invalidasi otomatis
- **Autentikasi & RBAC:** JWT Bearer Token (`PyJWT`) dengan 2 role (`owner`, `kasir`)
- **Infrastruktur:** Docker, Docker Compose, Gunicorn, WhiteNoise, phpMyAdmin

---

## Menjalankan dengan Docker (Direkomendasikan)

1. Salin file environment:
   ```bash
   cp .env.example .env
   ```
   Sesuaikan `SECRET_KEY` dan kredensial database pada `.env`.

2. Build dan jalankan seluruh service (`web`, `db`, `redis`, `phpmyadmin`):
   ```bash
   docker compose up --build -d
   ```

3. Isi data demo awal (idempoten / aman dijalankan berulang kali):
   ```bash
   docker compose exec web python manage.py seed_demo
   ```

4. Akses layanan:
   - **Health Check:** http://localhost:8000/api/health
   - **Swagger / OpenAPI UI:** http://localhost:8000/api/docs
   - **Django Admin:** http://localhost:8000/admin
   - **phpMyAdmin:** http://localhost:8080

---

## Menjalankan Secara Lokal (Tanpa Docker untuk Web)

1. Buat virtual environment & install dependency:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```
2. Pastikan MariaDB 11 & Redis berjalan, lalu sesuaikan `DATABASE_URL` dan `REDIS_URL` di `.env` (ganti host `db` & `redis` ke `127.0.0.1`).
3. Jalankan migrasi, seeder, dan server:
   ```bash
   python manage.py migrate
   python manage.py seed_demo
   python manage.py runserver 0.0.0.0:8000
   ```

---

## Akun Demo (`seed_demo`)

| Role | Username | Password | Hak Akses |
| :--- | :--- | :--- | :--- |
| `owner` | `owner` | `owner123` | Akses penuh (Kategori, Produk, Restock, Pesanan, Bayar, Void, Laporan) |
| `kasir` | `kasir` | `kasir123` | Lihat Kategori/Produk, Buat Pesanan, Bayar, Riwayat Pesanan |

Data demo yang otomatis dibuat oleh `seed_demo`:
- **3 Kategori:** `Coffee`, `Non-Coffee`, `Pastry`
- **12 Produk** dengan harga dan stok realistis
- **4 Transaksi Demo:** `ORD-DEMO-0001` (`paid` Cash), `ORD-DEMO-0002` (`paid` QRIS), `ORD-DEMO-0003` (`open`), `ORD-DEMO-0004` (`void`)

---

## Ringkasan Endpoint API

Base URL: `/api`

- **System & Auth**
  - `GET /api/health` (Publik) — Cek status server & koneksi database
  - `POST /api/auth/login` (Publik) — Login & dapatkan JWT `access_token`
  - `GET /api/auth/me` (Owner, Kasir) — Profil user aktif
- **Categories**
  - `GET /api/categories?search=` (Owner, Kasir)
  - `POST /api/categories` (Owner)
  - `PUT /api/categories/{id}` (Owner)
  - `DELETE /api/categories/{id}` (Owner — `409` jika masih memiliki produk)
- **Products**
  - `GET /api/products?search=&category_id=&is_active=` (Owner, Kasir — Redis cached)
  - `GET /api/products/{id}` (Owner, Kasir)
  - `POST /api/products` (Owner)
  - `PUT /api/products/{id}` (Owner)
  - `PATCH /api/products/{id}/restock` (Owner — `quantity > 0`, atomic)
  - `DELETE /api/products/{id}` (Owner — `409` jika pernah masuk `order_items`)
- **Orders & Payments**
  - `GET /api/orders?status=&order_type=&search=&start_date=&end_date=` (Owner, Kasir)
  - `GET /api/orders/{id}` (Owner, Kasir)
  - `POST /api/orders` (Owner, Kasir — validasi stok & diskon, atomic)
  - `POST /api/orders/{id}/pay` (Owner, Kasir — `cash`/`qris`, kurangi stok, atomic)
  - `POST /api/orders/{id}/void` (Owner — wajib `void_reason`, kembalikan stok jika `paid`, atomic)
- **Reports**
  - `GET /api/reports/summary?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` (Owner — hanya hitung `paid`, Redis cached)

---

## Pengujian dengan Postman

1. Import file `postman_collection.json` ke Postman.
2. Pastikan variabel koleksi `base_url` bernilai `http://localhost:8000`.
3. Jalankan request **Login Owner** dan **Login Kasir** terlebih dahulu — script test akan otomatis menyimpan token ke `{{token}}` dan `{{kasir_token}}`.
4. Jalankan seluruh koleksi menggunakan **Collection Runner** untuk menguji skenario sukses maupun gagal (`400`, `401`, `403`, `409`).

---

## Panduan Deployment VPS (Ubuntu/Debian)

1. **Install Docker & Docker Compose Plugin** di VPS:
   ```bash
   sudo apt update && sudo apt install -y ca-certificates curl gnupg nginx certbot python3-certbot-nginx
   curl -fsSL https://get.docker.com | sh
   sudo usermod -aG docker $USER
   ```
2. **Clone repository & siapkan `.env` production:**
   ```bash
   git clone <repo-url> djayaraya-pos
   cd djayaraya-pos
   cp .env.example .env
   nano .env
   ```
   Pastikan pada `.env` production:
   - `DEBUG=False`
   - `SECRET_KEY` diisi string acak kuat minimal 50 karakter
   - `ALLOWED_HOSTS=api.domainanda.com,localhost,127.0.0.1`
   - Password MariaDB diganti dengan password kuat
   - (Opsional) Hapus/nonaktifkan service `phpmyadmin` di server production atau batasi hanya pada `127.0.0.1:8080:80`.

3. **Jalankan container & seeder:**
   ```bash
   docker compose up --build -d
   docker compose exec web python manage.py seed_demo
   ```

4. **Konfigurasi Nginx Reverse Proxy** (`/etc/nginx/sites-available/djayaraya-pos`):
   ```nginx
   server {
       listen 80;
       server_name api.domainanda.com;

       location / {
           proxy_pass http://127.0.0.1:8000;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
   Aktifkan konfigurasi dan pasang SSL Let's Encrypt:
   ```bash
   sudo ln -s /etc/nginx/sites-available/djayaraya-pos /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   sudo certbot --nginx -d api.domainanda.com
   ```
