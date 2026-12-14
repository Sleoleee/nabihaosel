# Panduan Pemasangan Sales Dashboard di Server TPF

Dokumen ini berisi langkah pemasangan versi terbaru Sales Dashboard di server TPF. Ada dua perubahan utama di versi ini, sesuai masukan dari hasil review sebelumnya.

Pertama, database tidak lagi memakai Supabase. Semua data sekarang disimpan di PostgreSQL milik server TPF sendiri.

Kedua, API back end sekarang wajib login. Setiap permintaan data harus membawa token yang didapat setelah login, password disimpan dalam bentuk ter-hash, dan hak akses tiap pengguna diperiksa di server.

Kodenya ada di branch `production` pada repo `Sleoleee/nabihaosel`. Back end memakai Python (FastAPI) dengan file utama `backend/passenger_wsgi.py` untuk cPanel, atau `backend/main.py` bila dijalankan dengan uvicorn. Front end memakai React + Vite, dan hasil build-nya berada di folder `frontend/dist`.

## 1. Menyiapkan database PostgreSQL

Mohon dibuatkan satu database dan satu user khusus untuk aplikasi ini. Nama di bawah hanya contoh. Di cPanel biasanya nama database dan user otomatis diberi awalan nama akun, jadi silakan disesuaikan.

```sql
CREATE DATABASE sales_dashboard;
CREATE USER sales_app WITH PASSWORD '<password-kuat>';
GRANT ALL PRIVILEGES ON DATABASE sales_dashboard TO sales_app;
\c sales_dashboard
GRANT ALL ON SCHEMA public TO sales_app;
```

PostgreSQL versi 13 ke atas sudah cukup.

## 2. Mengambil kode terbaru

Jalankan di folder repo pada server:

```bash
git checkout -- frontend/dist frontend/node_modules 2>/dev/null   # kembalikan folder build lama (sekali saja)
git pull origin production
```

Mulai versi ini, folder `frontend/dist` dan `frontend/node_modules` sudah tidak disimpan di GitHub karena keduanya dibuat ulang saat `npm install` dan `npm run build`. Pada pull pertama kedua folder lama itu akan terhapus, jadi setelahnya langsung lanjut ke langkah build di bawah. Untuk pull berikutnya tidak akan ada bentrok lagi.

## 3. Mengisi konfigurasi back end

Buat atau ubah file `backend/.env` dengan isi berikut:

```ini
# Database PostgreSQL TPF
DATABASE_URL=postgresql://sales_app:<password-kuat>@localhost:5432/sales_dashboard

# Kunci penandatangan token login (WAJIB, rahasia, min. 32 karakter). Buat dengan:
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
AUTH_SECRET=<hasil-perintah-di-atas>

# Domain front end yang boleh memanggil API (pisahkan koma bila lebih dari satu)
ALLOWED_ORIGINS=https://sandbox-sales.tigapilarfamilia.com
```

Beberapa catatan:

- Variabel `SUPABASE_URL` dan `SUPABASE_SERVICE_KEY` tidak dipakai lagi, jadi boleh dihapus kalau masih ada.
- Kalau password database mengandung karakter `@ : / ? # %`, karakter tersebut perlu ditulis dalam bentuk URL-encode di dalam `DATABASE_URL`. Contohnya `@` ditulis `%40`.
- File `.env` berisi data rahasia, jadi mohon jangan di-commit ke GitHub. File ini sudah masuk `.gitignore`.

## 4. Memasang library Python

Jalankan di virtualenv aplikasi Python. Di cPanel, ini adalah environment dari aplikasi di menu Setup Python App.

```bash
cd backend
pip install -r requirements.txt
```

Ada dua library baru di versi ini, yaitu `psycopg[binary]` sebagai driver PostgreSQL dan `PyJWT` untuk token login.

## 5. Memulihkan tabel dan data

Datanya akan saya kirim terpisah lewat jalur pribadi dalam bentuk satu file bernama `sales_dashboard.sql`. File ini berisi struktur tabel sekaligus datanya, dalam format teks SQL sehingga bisa dibaca PostgreSQL versi berapa pun. Isinya sudah saya cocokkan dan sama persis dengan data lama.

Silakan pulihkan ke database yang dibuat di langkah 1, selagi database tersebut masih kosong:

```bash
psql -U sales_app -h localhost -d sales_dashboard -f /path/ke/sales_dashboard.sql
cd backend
python setup_postgres.py      # melengkapi tabel/index yang belum ada (aman diulang, tidak menghapus data)
```

Kalau psql menampilkan pesan `invalid command \restrict` atau `unrecognized configuration parameter "transaction_timeout"`, pesan tersebut bisa diabaikan. Itu hanya baris pengaturan dari pg_dump versi baru, dan tabel serta datanya tetap masuk. Kalau muncul pesan lain seperti `permission denied`, biasanya user `sales_app` belum mendapat hak di schema `public` (lihat langkah 1).

Untuk memastikan data sudah masuk, kedua query berikut seharusnya menghasilkan angka di atas nol:

```sql
SELECT COUNT(*) FROM dim_customer;
SELECT COUNT(*), SUM(revenue) FROM agg_customer_month;
```

Setelah selesai, file `sales_dashboard.sql` mohon dihapus dari server, atau disimpan di lokasi backup yang aman.

## 6. Membuat akun login

```bash
cd backend
python manage_users.py seed
```

Perintah ini membuat semua akun pengguna dashboard (Editor, BoE, Manager, SPV, dan tim Sales) dengan password baru yang dibuat acak. Password disimpan dalam bentuk ter-hash di tabel `app_users`.

Daftar username dan password-nya tersimpan di file `backend/akun_login.csv`. Mohon file ini dikirimkan ke saya secara pribadi agar bisa saya bagikan ke masing-masing pengguna, lalu dihapus dari server.

Untuk pengelolaan akun selanjutnya, tersedia perintah berikut:

```bash
python manage_users.py list                  # lihat semua akun
python manage_users.py reset <username>      # password baru utk 1 akun
python manage_users.py disable <username>    # nonaktifkan akun
python manage_users.py enable <username>     # aktifkan kembali
```

## 7. Merestart back end

Kalau memakai cPanel/Passenger, cukup tekan tombol Restart di menu Setup Python App (atau jalankan `touch tmp/restart.txt`). Kalau memakai uvicorn, restart service-nya seperti biasa.

## 8. Build ulang front end

```bash
cd frontend
npm install
npm run build
```

File `frontend/.env` yang berisi `VITE_API_URL=https://sandbox-apisales.tigapilarfamilia.com` tidak perlu diubah, dan document root web server tetap mengarah ke `frontend/dist`.

## 9. Pengecekan

Setelah semua langkah di atas selesai, ada beberapa hal yang bisa dicek:

1. Buka `https://<alamat-api>/api/analytics/filters` langsung di browser tanpa login. Hasilnya seharusnya ditolak dengan pesan `{"detail":"Butuh login (token tidak ada)."}`. Artinya API sudah terkunci.
2. Buka dashboard dan login dengan salah satu akun dari `akun_login.csv`. Dashboard seharusnya terbuka dan angka-angkanya tampil.
3. Login dengan akun tim Sales. Menu Overview seharusnya tidak muncul, dan di halaman Sales Performance hanya terlihat data orang tersebut.
4. Di log back end saat dijalankan, akan muncul baris seperti `[config] ... AUTH_SECRET: OK | database: PostgreSQL (DATABASE_URL)`.

## 10. Setelah semuanya berjalan

Mohon dikabari kalau semua pengecekan di atas sudah sesuai, supaya project Supabase lama (yang saat ini sudah dinonaktifkan) bisa saya hapus permanen.

Saya juga menyarankan backup database dijadwalkan rutin, misalnya harian:

```bash
pg_dump -Fc sales_dashboard > backup_$(date +%F).dump
```

## Catatan soal pembaruan data rutin

Saat ini data penjualan diolah dari file Excel menggunakan script `backend/build_analytics.py` yang saya jalankan dari laptop, lalu hasilnya ditulis ke database. Setelah database pindah ke server TPF, kita perlu menyepakati salah satu dari dua cara berikut:

- Saya diberi akses VPN dari laptop ke PostgreSQL di server TPF, sehingga alur kerjanya tetap seperti sekarang.
- Proses pengolahan data dijalankan langsung di server TPF, dengan file Excel dan data mentahnya diletakkan di server.

## Ringkasan perubahan keamanan

Sebagai rangkuman, berikut perubahan keamanan di versi ini:

- Semua endpoint `/api/*` menolak permintaan yang tidak membawa token login yang sah.
- Login dilakukan lewat `POST /api/auth/login` dan menghasilkan token JWT yang berlaku 12 jam. Kalau password salah lima kali berturut-turut, akun dikunci selama lima menit.
- Password disimpan dalam bentuk ter-hash (PBKDF2-SHA256), dan tidak ada lagi username atau password di dalam kode front end.
- Hak akses diperiksa di server. Menu Setting, Mapping, Upload, dan Report hanya untuk Editor. SPV dan tim Sales tidak bisa membuka Overview. Manager, SPV, dan tim Sales hanya melihat channel K25. SPV hanya bisa melihat data timnya dan tim Sales hanya data dirinya sendiri, termasuk bila API dipanggil secara langsung.
- Akses API dari browser hanya diizinkan untuk domain yang tercantum di `ALLOWED_ORIGINS`.
