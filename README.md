# Lament of Stars

Aplikasi web matchmaking berbasis FastAPI, Neon Postgres, Jinja2, dan
model Logistic Regression. Pengguna dapat mengelola profil, menerima rekomendasi kecocokan,
dan berkomunikasi melalui chat; administrator memiliki halaman terpisah untuk
mengelola profil, antrean kartu, prediksi AI, dan log keamanan.

> **Catatan:** skor AI adalah probabilitas dari model yang dilatih pada fitur
> heuristik proyek. Skor bukan ukuran ilmiah atau jaminan keberhasilan hubungan.

## Struktur proyek

```text
.
├── main.py                         # Aplikasi FastAPI, aturan bisnis, dan route
├── database.py                     # Koneksi PostgreSQL Neon
├── neon/schema.sql                 # Skema PostgreSQL aplikasi
├── database.sql                    # Skema MySQL lama untuk migrasi historis
├── migrate_mysql_to_neon.py        # Salin data amour_fatal_db ke Neon
├── chat_encryption.py              # Enkripsi/dekripsi pesan chat
├── migrate_chat_encryption.py      # Migrasi pesan lama ke format terenkripsi
├── migrate_match_scores.py         # Hitung ulang skor historis yang datanya cukup
├── seed_demo_data.py               # Seed akun/profil/kartu lokal untuk demo
├── requirements.txt                # Dependency Python runtime (Vercel & lokal)
├── requirements-dev.txt            # Dependency pengujian lokal (pytest)
├── vercel.json                     # Konfigurasi deployment Python di Vercel
├── .vercelignore                   # Pengecualian file saat deploy ke Vercel
├── package.json                    # Konfigurasi CLI Neon (@neon/config, @neon/env)
├── neon.ts                         # Konfigurasi branch Neon
├── migrations/                     # Migrasi SQL (termasuk penyimpanan foto di DB)
├── model/                          # Kode, data, dan artefak AI
├── templates/                      # Halaman HTML Jinja2
├── static/                         # CSS, JavaScript, dan upload foto
├── test_*.py                       # Tes unit
└── .azure/                         # Metadata workflow editor; bukan runtime aplikasi
```

### Modul dan file utama

| Bagian | Fungsi |
|---|---|
| `main.py` | Membuat aplikasi FastAPI, mengakses Neon Postgres, memuat artefak model, menjalankan autentikasi aplikasi, analisis profil, matchmaking, chat, notifikasi, halaman admin, dan validasi data. |
| `chat_encryption.py` | Menyediakan `encrypt_message`, `decrypt_message`, dan validasi key Fernet. Pesan dienkripsi saat disimpan dan hanya dapat dibaca oleh peserta chat yang berwenang. |
| `migrate_chat_encryption.py` | Mengenkripsi baris chat lama di dalam transaksi. Memerlukan kolom `encryption_version` dan `CHAT_ENCRYPTION_KEY` yang sama dengan key runtime. |
| `migrate_match_scores.py` | Menghitung ulang skor `user_matches` memakai model aktif. Baris tanpa data profil pasangan yang cukup dilewati dan dilaporkan. |
| `seed_demo_data.py` | Membuat hingga 50 akun dan profil demo serta 30 kartu `PENDING`. Ditujukan untuk database lokal/pengembangan, bukan produksi. |
| `database.py` | Membuka koneksi pooled Neon Postgres memakai `DATABASE_URL` dari environment atau file env lokal. |
| `neon/schema.sql` | Membuat tabel, relasi, indeks, trigger batas koneksi, lookup MBTI, dan kandidat demo. |
| `migrate_mysql_to_neon.py` | Memindahkan seluruh tabel `amour_fatal_db` dari MySQL lama; membatalkan operasi jika target berisi data non-seed. |
| `database.sql`, `migrations/` | Skema historis dan migrasi SQL tambahan (termasuk `006_profile_photo_storage.sql` untuk menyimpan foto profil di `foto_data`). |
| `vercel.json`, `.vercelignore` | Konfigurasi deployment FastAPI di Vercel serta pengecualian file non-runtime. |
| `requirements.txt`, `requirements-dev.txt` | Daftar dependency runtime aplikasi dan dependency pengujian lokal. |

### Alur aplikasi

1. Pengguna mendaftar dan masuk; sesi menyimpan identitas serta role akun.
2. Profil pemilik akun disimpan di `user_profiles`, terpisah dari snapshot
   profil yang tersimpan di `user_matches`.
3. Saat pencarian dijalankan, kandidat yang memenuhi aturan aplikasi dinilai
   dengan model v2 dan diurutkan. Jika belum ada kandidat yang dapat dipakai,
   sistem menyimpan kartu `PENDING`.
4. Koneksi Trial Match memiliki batas waktu 24 jam. Pengguna dapat
   mempromosikannya menjadi koneksi tetap; worker berkala menangani Trial
   Match yang kedaluwarsa.
5. Administrator menggunakan halaman terpisah untuk mengelola profil,
   memeriksa antrean pending, menghitung ranking AI, dan meninjau/mengekspor
   log keamanan. Admin tidak memperoleh akses ke isi chat.

### Fungsi penting di `main.py`

- **Database dan keamanan:** `get_db`, `hash_password`,
  `password_policy_error`, `log_security_event`, dan `accessible_match`
  menangani koneksi, autentikasi, audit, serta pemeriksaan akses match.
- **Siklus chat:** `purge_expired_chats` mengakhiri Trial Match yang kedaluwarsa
  dan menghapus pesan terkait. Worker aplikasi menjalankannya berkala.
- **Analisis profil:** `parse_birth_date`, `build_profile_insights`,
  `hitung_matrix_destiny`, dan `build_compatibility_map` membentuk insight
  astrologi/MBTI/Life Path/Matrix yang digunakan sebagai fitur atau penjelasan.
- **Prediksi dan pencarian:** `predict_match_percentage` membuat fitur v2 lalu
  mengambil probabilitas kelas positif dari model; `rank_candidates` mengurutkan
  kandidat; `run_matching_for_profile` mengelola antrean dan koneksi match.
- **Profil dan admin:** fungsi validasi memeriksa perubahan profil; route admin
  menyediakan CRUD profil, daftar kartu pending, prediksi AI, serta audit log.
- **Email:** `send_match_email` mengirim notifikasi Trial Match jika konfigurasi
  SMTP tersedia; tanpa SMTP, notifikasi aplikasi tetap digunakan.

## AI matchmaking

Semua komponen AI berada di [`model/`](./model/). Untuk detail training, lihat
[`model/README.md`](./model/README.md).

| File | Fungsi |
|---|---|
| `model/matching_features.py` | Membuat tujuh fitur dalam urutan yang dipakai model: `mbti_compat`, `goldar_compat`, `zodiac_compat`, `lifepath_compat`, `matrix_diff`, `hobi_sim`, dan `ideal_type_sim`. |
| `model/goldar_compat.py` | Menyimpan tabel skor pasangan golongan darah dan arketipe hiburan yang ditampilkan sebagai penjelasan kompatibilitas. |
| `model/train_model.py` | Memvalidasi dataset v2, membagi data train/test, melatih pipeline `StandardScaler` + `LogisticRegression`, mencetak metrik, dan menyimpan artefak serta grafik evaluasi. |
| `model/lament_of_stars_dataset_v2.csv` | Dataset v2 yang dipakai skrip training. |
| `model/destiny_match_model.joblib` | Artefak aktif yang dimuat aplikasi saat startup. |
| `model/training_evaluation_report.png` | Grafik hasil evaluasi training. |
| `model/amour_fatal_dataset.csv`, `model/model_match.pkl` | Artefak lama yang disimpan untuk arsip; tidak dipakai oleh runtime atau training v2. |

Fitur teks memakai kemiripan Jaccard. Fitur `goldar_compat` runtime memakai
tabel di `model/goldar_compat.py` (skor 5–8). Dataset v2 hanya menyimpan nilai
fitur numerik dan tidak memiliki pasangan golongan darah sumber, jadi nilainya
tidak direkonstruksi atau diubah secara spekulatif. Fitur MBTI, golongan darah, zodiak,
Life Path, dan Matrix merupakan aturan heuristik aplikasi. Aplikasi memeriksa
bahwa kolom model sesuai dengan `FEATURE_COLUMNS` sebelum menerima prediksi.
Halaman admin `/admin/ai-predictions` menghitung peringkat untuk profil yang
aktif mencari tanpa menyimpan skor baru atau membaca isi chat.

## Halaman dan tampilan

### Template

| File | Halaman/komponen |
|---|---|
| `templates/index.html` | Beranda. |
| `templates/register.html`, `templates/login.html` | Registrasi dan login. |
| `templates/match.html` | Ruang rekomendasi dan kartu match pengguna. |
| `templates/profile.html` | Profil pengguna. |
| `templates/chat.html` | Daftar/konten chat pengguna. |
| `templates/contact.html` | Halaman kontak. |
| `templates/admin.html` | Dashboard administrator. |
| `templates/admin_profiles.html` | Direktori dan pengelolaan profil pengguna. |
| `templates/card_list.html` | Antrean kartu pengguna berstatus pending. |
| `templates/admin_ai_predictions.html` | Ranking prediksi kecocokan AI untuk admin. |
| `templates/admin_logs.html` | Log keamanan dengan filter dan ekspor CSV. |
| `templates/components/navbar.html` | Navigasi; menu admin hanya ditampilkan untuk role admin. |
| `templates/components/logo.html` | Logo bersama. |
| `templates/components/match_card.html` | Kartu match yang digunakan ulang. |
| `templates/components/chat_modal.html` | Modal chat bersama. |

### Aset statis

- `static/style.css`, `static/animations.css`, `static/tilt-cards.css`:
  layout, tema, komponen, dan animasi.
- `static/animations.js`, `static/tilt-cards.js`: efek animasi dan tilt kartu.
- `static/theme-switcher.js`, `static/language-switcher.js`: tema dan pilihan
  bahasa di navigasi.
- `static/admin-dashboard.js`, `static/admin-profiles.js`,
  `static/admin-card-list.js`, `static/admin-avatar-fallback.js`: interaksi
  dashboard, direktori profil, antrean kartu, dan fallback avatar admin.
- `static/uploads/`: foto profil yang diunggah dan aset gambar terkait.

## Route aplikasi

Semua route didefinisikan di `main.py`. Route admin memeriksa role
administrator; route chat membatasi akses ke peserta match.

| Route | Kegunaan |
|---|---|
| `GET /` | Beranda. |
| `GET/POST /register` | Form dan pembuatan akun. |
| `GET/POST /login`, `GET /logout` | Sesi login/logout. |
| `GET /match`, `POST /match/create` | Ruang match dan pembuatan/pencarian match. |
| `GET /profile` | Profil pengguna. |
| `GET /chat` | Halaman chat pengguna. |
| `GET/POST /api/chat/{match_id}` | Membaca dan mengirim pesan chat. |
| `POST /api/match/{match_id}/promote` | Mengubah Trial Match menjadi koneksi tetap. |
| `POST /api/match/{match_id}/contact` | Membagikan kontak sesuai aturan koneksi. |
| `GET/PUT/PATCH/OPTIONS/DELETE /api/match/{match_id}` | Membaca, memperbarui, menghapus, atau memeriksa opsi match. |
| `GET /admin` | Dashboard admin. |
| `GET /admin/profiles` | Direktori profil pengguna. |
| `POST /admin/profiles/create`, `PATCH/DELETE /api/admin/profiles/{profile_id}` | CRUD profil oleh admin. |
| `GET /admin/card-list` | Daftar kartu berstatus pending. |
| `POST /admin/card/create` | Membuat kartu match melalui panel admin. |
| `GET /admin/ai-predictions` | Ranking prediksi AI untuk profil aktif yang dipilih. |
| `GET /admin/logs`, `GET /admin/logs/export` | Filter/paginasi log dan ekspor CSV admin-only. |
| `GET /contact` | Halaman kontak. |

## Database dan alur data

Neon menyimpan tabel-tabel aplikasi yang sebelumnya berada di MySQL
`amour_fatal_db` pada schema `public` (database Neon bernama `neondb`):

- `users`: akun dan role (`user` atau `admin`).
- `user_profiles`: profil pemilik akun, terpisah dari kartu match.
- `mbti_types`: lookup tipe MBTI.
- `candidates_pool`: kandidat demo untuk pencarian match.
- `user_matches`: snapshot profil, pasangan, skor, dan status (`PENDING`,
  `TRIAL`, `FIXED`, atau status historis lain).
- `chat_messages`: pesan dengan penanda versi enkripsi.
- `notifications`: notifikasi pengguna.
- `security_logs`: catatan audit administrator.

Trigger database membatasi koneksi `TRIAL`/`FIXED` aktif. Chat Trial Match
memiliki masa berlaku 24 jam; pesan pada Trial Match yang kedaluwarsa dihapus
oleh worker. Chat tersimpan terenkripsi (*at rest*), bukan
end-to-end encryption; server memproses dekripsi untuk peserta yang berwenang.
Route admin tidak menyediakan akses ke isi chat.

### Migrasi Neon dan data MySQL lama

Skema aktif berada di [`neon/schema.sql`](./neon/schema.sql). Jalankan skrip
itu sekali pada branch Neon tujuan. Aplikasi tetap memakai tabel `users`
miliknya; Neon Auth dan object storage tidak diaktifkan.

Untuk menyalin data dari MySQL lokal lama:

1. Pastikan MySQL lama berisi database `amour_fatal_db` dan Neon CLI sudah
   tertaut ke project/branch tujuan. Terapkan `neon/schema.sql` ke branch itu.
   `neon env pull` menyimpan `DATABASE_URL` (pooled) dan
   `DATABASE_URL_UNPOOLED` (direct) ke `.env.local` jika `.env` tidak ada.
2. Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, dan
   `MYSQL_DATABASE` untuk database sumber (`amour_fatal_db`). Jika timezone
   komputer migrasi berbeda dari timezone saat MySQL lama menyimpan
   `trial_expires_at`, atur juga `MYSQL_DATETIME_TIMEZONE` (misalnya `+07:00`
   atau `Asia/Jakarta`), lalu jalankan:

   ```powershell
   $env:MYSQL_USER = "root"
   $env:MYSQL_PASSWORD = ""
   python migrate_mysql_to_neon.py
   ```

   Script mempertahankan ID dan seluruh baris. Pesan chat lama yang belum
   terenkripsi dienkripsi saat disalin memakai `CHAT_ENCRYPTION_KEY` lokal.
   Simpan key itu dengan aman dan atur nilai yang sama pada hosting aplikasi.
   Proses dibatalkan bila tabel target berisi data non-seed; backup database
   sumber sebelum migrasi.

File di `migrations/` adalah migrasi bertahap MySQL historis dan jangan
dijalankan pada Neon. `database.sql` juga hanya untuk instalasi MySQL lama.

## Menjalankan aplikasi (Windows/PowerShell)

1. Pasang Python, lalu buat virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Jalankan `neon/schema.sql` pada branch Neon tujuan. Setelah `neon env pull`,
   `database.py` membaca `.env` yang sudah ada atau `.env.local` secara lokal.
   Aplikasi memakai URL pooled `DATABASE_URL`; migrasi memakai URL langsung
   `DATABASE_URL_UNPOOLED`.

   Sambungan mewajibkan SSL secara default; jika perlu, atur
   `DATABASE_SSLMODE`. File `.env` dan `.env.local` di-ignore Git.

3. Jalankan aplikasi dari root proyek:

   ```powershell
   python -m uvicorn main:app --reload
   ```

4. Buka `http://127.0.0.1:8000`.

Model aktif harus tersedia di `model/destiny_match_model.joblib`; aplikasi
memuat dan memvalidasi model saat startup. Untuk membuat ulang model:

```powershell
python -m model.train_model
```

### Seed data demo

Untuk mengisi database lokal dengan data sintetis:

```powershell
python seed_demo_data.py
```

Skrip ini idempoten untuk akun dengan prefix `demo_member_`, membuat 50 akun
dan profil, serta 30 kartu pending. Password bersama akun demo adalah
`DemoAmour!2026`. Gunakan hanya untuk data lokal/pengujian; jangan gunakan
akun seed atau konfigurasi koneksi bawaan untuk produksi.

### Konfigurasi chat dan email opsional

- `CHAT_ENCRYPTION_KEY`: key Fernet yang valid dan stabil; diperlukan untuk
  membaca/menulis pesan chat terenkripsi. Buat key dengan
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
  lalu simpan sebagai environment variable/secret di lingkungan aplikasi.
- SMTP opsional: `SMTP_HOST`, `SMTP_FROM`, `SMTP_PORT`, `SMTP_TIMEOUT`,
  `SMTP_USE_SSL`, `SMTP_STARTTLS`, `SMTP_USER`, `SMTP_PASSWORD`, dan
  `APP_BASE_URL`.
- `SESSION_SECRET`: secret acak untuk menandatangani sesi login; wajib
  dikonfigurasi melalui environment atau file env lokal. Jangan gunakan nilai
  default yang dibagikan antar-instalasi.

### Environment production Vercel

Tambahkan secret berikut pada **Vercel Project Settings → Environment Variables**
untuk environment Production, lalu redeploy:

- `SESSION_SECRET`: wajib agar aplikasi dapat start dan sesi login ditandatangani.
- `DATABASE_URL`: URL Neon pooled (`-pooler`) untuk koneksi aplikasi.
- `CHAT_ENCRYPTION_KEY`: key Fernet yang sama dengan key yang dipakai saat
  mengenkripsi/migrasikan chat. Jangan menggantinya jika ingin membaca chat lama.

`DATABASE_URL_UNPOOLED` hanya diperlukan untuk migrasi atau tugas administrasi
database, bukan untuk request aplikasi biasa. Jangan masukkan nilai secret ke Git
atau kirimkan melalui chat.

Jangan menyimpan key enkripsi atau kredensial SMTP di source control.

## Pengujian

Jalankan semua tes dari root proyek:

```powershell
python -m unittest discover
```

| File tes | Fokus |
|---|---|
| `test_matching_features.py` | Validasi fitur v2 dan kasus input profil. |
| `test_goldar_compat.py` | Skor semua pasangan golongan darah, normalisasi, fallback, dan arketipe. |
| `test_match_model_runtime.py` | Skema fitur, probabilitas kelas positif, dan artefak model runtime. |
| `test_compatibility_map.py` | Penjelasan kompatibilitas MBTI, zodiak, darah, Life Path, dan Matrix. |
| `test_chat_encryption.py` | Enkripsi, dekripsi, key, dan kegagalan fail-closed. |
| `test_data_migrations.py` | Migrasi skor dan pesan lama dengan transaksi. |
| `test_neon_migration.py` | Konversi timezone, boolean, dan enkripsi chat saat migrasi ke Neon. |
| `test_admin_ai_predictions.py` | Akses admin dan pengurutan hasil prediksi AI. |
| `test_admin_profiles.py` | CRUD profil, validasi, serta pemisahan direktori profil dan antrean kartu. |
| `test_admin_logs.py` | Filter/paginasi log, otorisasi, ekspor CSV, dan mitigasi formula CSV. |
| `test_admin_separation.py` | Pemisahan data dashboard admin dari area sensitif. |

## Catatan keamanan sebelum produksi

- Simpan `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `CHAT_ENCRYPTION_KEY`, dan
  kredensial sumber MySQL sebagai secret; jangan
  masukkan connection string ke source control.
- Database awal berisi akun demo dan aplikasi memakai hashing SHA-256 sederhana
  untuk password. Ganti akun demo dan gunakan password hashing khusus password
  yang lebih kuat sebelum digunakan oleh pengguna nyata.
- Atur `SESSION_SECRET`, aktifkan HTTPS, atur backup database, dan simpan
  `CHAT_ENCRYPTION_KEY` secara aman.
