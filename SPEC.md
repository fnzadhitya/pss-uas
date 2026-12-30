# Spesifikasi Teknis Backend — Djayaraya Coffee POS API

## 1. Ringkasan Proyek
REST API backend mandiri untuk sistem kasir (Point of Sale) UMKM Coffee Shop **Djayaraya Coffee**. Pengujian dan demonstrasi dilakukan melalui OpenAPI/Swagger (`/api/docs`) dan koleksi Postman.

## 2. Tech Stack & Aturan Teknis
- **Framework:** Python 3.12, Django, Django Ninja
- **Database:** MariaDB 11 (relasional) via `dj-database-url` dan `mysqlclient` (atau `PyMySQL`)
- **Portabilitas Database:** Dilarang menggunakan field atau raw SQL khusus satu vendor database. Gunakan hanya field standar Django ORM. Semua nilai uang wajib menggunakan `DecimalField(max_digits=12, decimal_places=2)`. Timezone diatur ke `Asia/Jakarta`.
- **Autentikasi:** JWT Bearer Token (access token memuat `user_id` dan `role`).
- **Infrastruktur:** Docker, Docker Compose (service `web` dengan Gunicorn dan `db` menggunakan image `mariadb:11` + named volume persisten `mariadb_data` pada `/var/lib/mysql`), konfigurasi via `.env`.
- **Opsional (Nilai Tambah):** Redis untuk caching endpoint daftar produk (`GET /api/products`) dan ringkasan laporan (`GET /api/reports/summary`), dengan invalidasi cache otomatis saat ada perubahan data.

## 3. Role & Hak Akses (RBAC)
Terdapat 2 role pengguna:
1. **`owner`**: Akses penuh — CRUD kategori & produk, restock produk, melihat & membuat pesanan, memproses pembayaran, membatalkan (`void`) pesanan, serta mengakses laporan penjualan.
2. **`kasir`**: Akses terbatas — melihat daftar kategori & produk, membuat pesanan, memproses pembayaran, dan melihat riwayat pesanan. **Dilarang** membuat/mengubah/menghapus kategori & produk, melakukan `void`, atau mengakses laporan.

Aturan status respons autentikasi & otorisasi:
- Tanpa token / token tidak valid / kedaluwarsa -> `401 Unauthorized`
- Token valid tetapi role tidak memiliki izin -> `403 Forbidden`

## 4. Rancangan Database (6 Tabel Berelasi)
1. **`users`** (Custom User model extend `AbstractUser`)
   - `id`, `username` (unique), `email`, `password`, `role` (`owner` | `kasir`), `is_active`, `created_at`
2. **`categories`**
   - `id`, `name` (unique), `description` (nullable), `created_at`
3. **`products`**
   - `id`, `category_id` (FK -> `categories`, `PROTECT`), `name`, `price` (Decimal), `stock` (Integer, default 0), `is_active` (Boolean, default True), `created_at`, `updated_at`
4. **`orders`**
   - `id`, `cashier_id` (FK -> `users`, `PROTECT`), `order_number` (unique, misal `ORD-YYYYMMDD-0001`), `order_type` (`dine_in` | `take_away`), `subtotal` (Decimal), `discount` (Decimal, default 0), `total` (Decimal), `status` (`open` | `paid` | `void`, default `open`), `void_reason` (Text, nullable), `created_at`, `updated_at`
5. **`order_items`**
   - `id`, `order_id` (FK -> `orders`, `CASCADE`), `product_id` (FK -> `products`, `PROTECT`), `quantity` (Integer), `unit_price` (Decimal), `subtotal` (Decimal)
6. **`payments`**
   - `id`, `order_id` (OneToOneField -> `orders`, `CASCADE`), `method` (`cash` | `qris`), `amount_paid` (Decimal), `change_amount` (Decimal), `paid_at` (DateTime)

## 5. Daftar Endpoint API
Base prefix: `/api`

### Sistem & Auth
- `GET /api/health` (Publik) — Cek status server & koneksi database.
- `POST /api/auth/login` (Publik) — Login dengan `username` & `password`, mengembalikan `access_token` dan detail user (`id`, `username`, `role`).
- `GET /api/auth/me` (Owner, Kasir) — Mengambil profil user yang sedang login.

### Kategori
- `GET /api/categories` (Owner, Kasir) — Daftar kategori (support `?search=`).
- `POST /api/categories` (Owner) — Tambah kategori.
- `PUT /api/categories/{id}` (Owner) — Ubah kategori.
- `DELETE /api/categories/{id}` (Owner) — Hapus kategori.

### Produk
- `GET /api/products` (Owner, Kasir) — Daftar produk (support `?search=`, `?category_id=`, `?is_active=`).
- `GET /api/products/{id}` (Owner, Kasir) — Detail produk.
- `POST /api/products` (Owner) — Tambah produk.
- `PUT /api/products/{id}` (Owner) — Ubah produk.
- `PATCH /api/products/{id}/restock` (Owner) — Tambah stok produk (`quantity > 0`).
- `DELETE /api/products/{id}` (Owner) — Hapus produk.

### Pesanan & Pembayaran
- `GET /api/orders` (Owner, Kasir) — Riwayat pesanan (support filter `?status=`, `?order_type=`, `?search=`, `?start_date=`, `?end_date=`).
- `GET /api/orders/{id}` (Owner, Kasir) — Detail pesanan beserta daftar `items` dan data `payment`.
- `POST /api/orders` (Owner, Kasir) — Buat pesanan baru (status awal `open`). Input: `order_type`, `discount`, `items: [{product_id, quantity}]`.
- `POST /api/orders/{id}/pay` (Owner, Kasir) — Bayar pesanan `open`. Input: `method` (`cash`/`qris`), `amount_paid`. Mengubah status menjadi `paid` dan mengurangi stok produk.
- `POST /api/orders/{id}/void` (Owner) — Membatalkan pesanan dengan wajib menyertakan `void_reason`. Jika pesanan sebelumnya `paid`, stok produk dikembalikan.

### Laporan
- `GET /api/reports/summary` (Owner) — Ringkasan penjualan (filter opsional `?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`). Mengembalikan: total transaksi `paid`, total omzet bersih, total diskon, rekap per metode pembayaran, dan 5 produk terlaris. Transaksi `void` dan `open` **tidak** dihitung.

## 6. Aturan Bisnis & Validasi Wajib
Semua error validasi mengembalikan JSON yang jelas dengan field `detail` dan status HTTP yang sesuai (`400`, `404`, `409`, atau `422`):
1. **Stok tidak mencukupi:** Saat membuat atau membayar pesanan, jika `quantity > product.stock`, tolak (`400`) dan sebutkan sisa stok yang tersedia.
2. **Diskon tidak valid:** Jika `discount < 0` atau `discount > subtotal`, tolak (`400`).
3. **Pembayaran tunai kurang:** Jika `method == 'cash'` dan `amount_paid < order.total`, tolak (`400`). Jika `qris`, `amount_paid` harus sama dengan `order.total` (`change_amount = 0`).
4. **Pembayaran ganda:** Pesanan yang sudah `paid` atau `void` tidak bisa dibayar lagi (`400`/`409`).
5. **Void tanpa alasan:** `POST /api/orders/{id}/void` dengan `void_reason` kosong wajib ditolak (`400`/`422`).
6. **Proteksi hapus kategori:** Kategori yang masih memiliki produk tidak boleh dihapus (`409 Conflict`).
7. **Proteksi hapus produk:** Produk yang sudah pernah masuk `order_items` tidak boleh dihapus (`409 Conflict`).
8. **Transaksi atomic:** Proses pembuatan pesanan, pembayaran (pengurangan stok), dan void (pengembalian stok) wajib dibungkus `django.db.transaction.atomic()`.

## 7. Data Seeder Demo
Sediakan custom management command `python manage.py seed_demo` (idempoten / aman dijalankan berulang kali) yang membuat:
- 2 Akun demo:
  - Owner: `owner` / `owner123`
  - Kasir: `kasir` / `kasir123`
- Minimal 3 kategori (misal: `Coffee`, `Non-Coffee`, `Pastry`)
- Minimal 10 produk dengan harga dan stok realistis
- Minimal 3 contoh transaksi (`paid`, `open`, `void`) untuk kebutuhan demo laporan.

## 8. Deliverable Tambahan
- Dokumentasi OpenAPI/Swagger aktif di `/api/docs`.
- File `postman_collection.json` dengan variabel `{{base_url}}` dan `{{token}}` (auto-save token dari script login), mencakup skenario sukses dan skenario gagal.
- File `README.md` lengkap berisi panduan lokal, Docker, akun demo, dan deployment VPS.