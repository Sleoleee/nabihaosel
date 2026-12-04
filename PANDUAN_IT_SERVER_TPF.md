# Panduan Pemasangan — Sales Dashboard di Server TPF

Panduan ini memindahkan Sales Dashboard sepenuhnya ke server TPF:

1. **Database** pindah dari Supabase ke **PostgreSQL di server TPF** (tidak ada lagi layanan pihak ketiga).
2. **API back end** wajib login: token JWT, password ter-hash, hak akses per peran dicek di server, CORS dibatasi.

Kode ada di branch **`production`** repo `Sleoleee/nabihaosel`.
Back end: Python (FastAPI), entry `backend/passenger_wsgi.py` (cPanel) / `backend/main.py` (uvicorn).
Front end: React + Vite, hasil build statis di `frontend/dist`.

---

## 1. Siapkan database PostgreSQL

Buat 1 database + 1 user khusus aplikasi (contoh nama; di cPanel nama biasanya diberi prefix akun):

```sql
CREATE DATABASE sales_dashboard;
CREATE USER sales_app WITH PASSWORD '<password-kuat>';
GRANT ALL PRIVILEGES ON DATABASE sales_dashboard TO sales_app;
\c sales_dashboard
GRANT ALL ON SCHEMA public TO sales_app;
```

Versi PostgreSQL 13 ke atas sudah cukup (diuji di 16).

## 2. Ambil kode terbaru

Di folder repo pada server:

```bash
git checkout -- frontend/dist frontend/node_modules 2>/dev/null   # kembalikan folder build lama (sekali saja)
git pull origin production
```

> Mulai versi ini `frontend/dist` dan `frontend/node_modules` **tidak lagi disimpan di GitHub**
> (dibuat oleh `npm install` / `npm run build`). Pull pertama akan menghapus folder lama itu —
> langsung lanjut ke langkah build di bawah. Pull berikutnya tidak akan bentrok lagi.

## 3. Konfigurasi back end — file `backend/.env`

```ini
# Database PostgreSQL TPF
DATABASE_URL=postgresql://sales_app:<password-kuat>@localhost:5432/sales_dashboard

# Kunci penandatangan token login (WAJIB, rahasia, min. 32 karakter). Buat dengan:
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
AUTH_SECRET=<hasil-perintah-di-atas>

# Domain front end yang boleh memanggil API (pisahkan koma bila lebih dari satu)
ALLOWED_ORIGINS=https://sandbox-sales.tigapilarfamilia.com

# SEMENTARA, hanya untuk menyalin data dari Supabase (langkah 5). Hapus setelah selesai.
SUPABASE_URL=<dikirim terpisah oleh Osel>
SUPABASE_SERVICE_KEY=<dikirim terpisah oleh Osel>
```

> Bila password database mengandung karakter `@ : / ? # %`, tulis dalam bentuk URL-encode
> (mis. `@` → `%40`) di dalam `DATABASE_URL`.
> File `.env` jangan pernah di-commit (sudah ada di `.gitignore`).

## 4. Install library Python

Di virtualenv aplikasi Python (cPanel: *Setup Python App* → environment aplikasi ini):

```bash
cd backend
pip install -r requirements.txt
```

Library baru di versi ini: `psycopg[binary]` (driver PostgreSQL) dan `PyJWT` (token login).

## 5. Buat tabel & salin data dari Supabase

```bash
cd backend
python setup_postgres.py          # buat semua tabel (aman diulang, tidak menghapus data)
python migrate_from_supabase.py   # salin SELURUH data dari Supabase (Supabase hanya dibaca)
```

Hasil yang benar di akhir `migrate_from_supabase.py`:

```
✓ SEMUA TABEL COCOK.
```

(Script membandingkan jumlah baris & total revenue tiap tabel Supabase vs PostgreSQL.)

## 6. Buat akun login

```bash
cd backend
python manage_users.py seed
```

- Membuat semua akun (Editor, BoE, Manager, SPV, Sales) dengan **password baru acak**, ter-hash di tabel `app_users`.
- Daftar username + password tersimpan di **`backend/akun_login.csv`** → kirim ke Osel secara pribadi,
  lalu **hapus file tersebut dari server**.
- Kelola akun berikutnya:
  `python manage_users.py list | reset <username> | disable <username> | enable <username> | add ...`

## 7. Restart back end

- cPanel / Passenger: tombol **Restart** di *Setup Python App* (atau `touch tmp/restart.txt`).
- uvicorn: restart service.

## 8. Build ulang front end

```bash
cd frontend
npm install
npm run build
```

`frontend/.env` (berisi `VITE_API_URL=https://sandbox-apisales.tigapilarfamilia.com`) **tidak perlu diubah**.
Document root web server tetap ke `frontend/dist`.

## 9. Verifikasi

| Cek | Hasil yang benar |
|---|---|
| Buka `https://<api>/api/analytics/filters` di browser (tanpa login) | `{"detail":"Butuh login (token tidak ada)."}` — **API sudah terkunci** |
| Buka dashboard → login dengan akun dari `akun_login.csv` | Masuk, angka tampil |
| Login sebagai akun SP | Tidak ada menu Overview; Sales Performance hanya dirinya |
| Log back end saat start | `[config] ... AUTH_SECRET: OK \| database: PostgreSQL (DATABASE_URL)` |

## 10. Setelah semua cocok

1. Hapus baris `SUPABASE_URL` dan `SUPABASE_SERVICE_KEY` dari `backend/.env`, restart back end.
2. Kabari Osel → project Supabase akan dihapus dan kuncinya dicabut.
3. Disarankan: backup harian database, mis. `pg_dump -Fc sales_dashboard > backup_$(date +%F).dump`.

---

## Catatan: pembaruan data rutin

Data penjualan baru diolah dari file Excel oleh script `backend/build_analytics.py` lalu ditulis ke database.
Saat ini script dijalankan dari laptop Osel. Setelah database ada di server TPF, perlu disepakati salah satu:

- **(a)** akses VPN dari laptop Osel ke PostgreSQL server TPF (alur kerja tidak berubah), atau
- **(b)** script dijalankan di server TPF (file Excel + data mentah SQLite diletakkan di server).

## Ringkasan perubahan keamanan

- Semua endpoint `/api/*` menolak request tanpa token sah (401).
- Login `POST /api/auth/login` → token JWT (HS256, berlaku 12 jam); 5x salah → akun dikunci 5 menit.
- Password disimpan ter-hash PBKDF2-SHA256; tidak ada lagi username/password di kode front end.
- Hak akses dicek di server: Setting/Mapping/Upload/Report hanya Editor; SPV & Sales tidak bisa membuka Overview;
  channel K25 dipaksa untuk Manager/SPV/Sales; SPV hanya data timnya, Sales hanya dirinya (termasuk bila API dipanggil langsung).
- CORS hanya domain di `ALLOWED_ORIGINS`.
