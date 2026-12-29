# cadangin

Backup otomatis untuk PostgreSQL, MySQL, MariaDB, MongoDB, Redis, SQLite, Turso, dan Cloudflare D1. Semua database dicadangkan tiap hari, dicek, dienkripsi, lalu dikirim ke Telegram.

Berjalan di GitHub Actions, jadi tidak perlu server sendiri dan tidak ada paket Python yang harus dipasang. Jadwalnya jam 02:07 WIB lewat Cloudflare Worker cron (`worker/`) yang memicu `workflow_dispatch`, karena jadwal bawaan GitHub bisa telat beberapa jam.

```
dump → cek isi → gzip → enkripsi AES256 → (pecah kalau > 49 MB) → Telegram
```

- **Satu gagal, yang lain jalan terus.** Hasilnya dirangkum dalam satu pesan Telegram.
- **Dump dicek sebelum dikirim.** Dump SQLite, Turso, dan D1 benar-benar di-restore dulu.
- **Aman di repo public.** Log publik hanya berisi nama DB dan alasan singkat. Detail galat dikirim ke Telegram, dengan password disensor.

## Database yang didukung

| Jenis | Awalan URL | Contoh layanan | Yang dicek sebelum dikirim |
|---|---|---|---|
| PostgreSQL | `postgresql://` | Supabase, Neon, RDS, Railway, Render, Aiven | seluruh arsip dibaca `pg_restore` |
| MySQL, MariaDB | `mysql://` `mariadb://` | RDS, Railway, Aiven, server sendiri | dump selesai sampai baris terakhir |
| MongoDB | `mongodb://` `mongodb+srv://` | Atlas, server sendiri | pembuka dan penutup arsip |
| Redis, Valkey | `redis://` `rediss://` `valkey://` | Upstash, Redis Cloud, ElastiCache (non-cluster) | seluruh perintah dibaca ulang |
| Turso, libSQL | `libsql://` | Turso | restore sungguhan |
| Cloudflare D1 | `d1://` | Cloudflare | restore sungguhan |
| SQLite | `sqlite://` | file di mesin yang menjalankan | `integrity_check` |

Yang dites otomatis adalah jenis databasenya. Nama layanan di atas memakai protokol yang sama, tapi tidak dites satu per satu.

Belum didukung: SQL Server, Oracle, ClickHouse, Elasticsearch, Firestore, DynamoDB, Cassandra, Redis Cluster.

## Setup

1. Buat bot di [@BotFather](https://t.me/BotFather), simpan tokennya, lalu kirim `/start` ke bot itu.
2. Buka `https://api.telegram.org/bot<TOKEN>/getUpdates`, ambil angka di `chat.id`.
3. Push folder ini ke repo GitHub. Kalau repo-nya public, `keepalive.yml` membuat commit kosong tiap bulan supaya jadwalnya tidak dimatikan GitHub setelah 60 hari tanpa aktivitas. Nama DB dan log backup ikut terlihat publik.
4. Isi di Settings > Secrets and variables > Actions:

| Secret | Isi |
|---|---|
| `DATABASES` | satu baris per DB, lihat di bawah |
| `BACKUP_PASSWORD` | password enkripsi, **simpan juga di password manager** |
| `TELEGRAM_BOT_TOKEN` | token dari BotFather |
| `TELEGRAM_CHAT_ID` | angka dari langkah 2 |

5. Tes: tab Actions > Backup DB > Run workflow.

### Pemicu jadwal (Cloudflare Worker)

Workflow `backup.yml` hanya punya `workflow_dispatch`; jadwal harian dipicu Worker di folder `worker/` (cron `7 19 * * *` = 02:07 WIB).

1. Buat fine-grained PAT untuk repo ini dengan izin **Actions: Read and write**.
2. Di folder `worker/`, simpan tokennya: `npx wrangler secret put GITHUB_TOKEN`
3. Deploy: `npx wrangler deploy`

Tanpa Worker, backup tetap bisa dijalankan manual dari tab Actions.

### Isi `DATABASES`

`nama|url`, atau `nama|url|token` untuk Turso dan D1. Baris yang diawali `#` dilewati.

```
lament|libsql://lament-xxx.turso.io|TOKEN
pantau|d1://ACCOUNT_ID/DATABASE_ID|TOKEN
toko|postgresql://user:password@host:5432/toko?sslmode=require
blog|mysql://user:password@host:3306/blog?ssl-mode=REQUIRED
app|mongodb+srv://user:password@cluster0.xxx.mongodb.net/app
cache|rediss://default:password@host:6379
```

Karakter khusus di password URL harus di-encode: `@` jadi `%40`, `#` jadi `%23`, `/` jadi `%2F`, `|` jadi `%7C`.

- **Turso**: `turso db tokens create <nama-db> --read-only`. URL-nya: `turso db show <nama-db> --url`.
- **D1**: API token dengan izin **D1 > Edit** (export butuh izin tulis). Account ID: `npx wrangler whoami`. Database ID: `npx wrangler d1 info <nama-db>`.
- **Supabase**: pakai URL **Session pooler** (port 5432). Koneksi langsungnya IPv6, sedangkan runner GitHub hanya IPv4.
- **Neon**: pakai URL langsung, yang host-nya tanpa `-pooler`.
- **MongoDB**: tanpa nama database di URL, semua database ikut. Buka akses jaringannya untuk runner GitHub, yang IP-nya berubah-ubah.
- **Redis**: tanpa nomor DB di URL, semua DB ikut. Key dibaca bertahap, jadi hasilnya bukan potret satu titik waktu kalau datanya sedang ditulis.

## Restore

Lihat [DOCS.md](DOCS.md).

## Tes

```bash
python -m unittest                    # layanan palsu, butuh gpg
TES_POSTGRES=postgresql://user:pass@localhost:5432 python -m unittest tests.test_asli
```

`tests/test_asli.py` mengisi database, mem-backup, me-restore ke database kedua, lalu membandingkan keduanya. Di GitHub Actions ini berjalan untuk PostgreSQL, MySQL, MariaDB, MongoDB, Redis, dan Valkey.

## Menambah jenis database

Satu fungsi dump, satu fungsi cek, dan satu baris di `ENGINES` (`cadangin/engines.py`), ditambah satu kelas di `tests/test_asli.py`.
