# cadangin

Backup harian semua DB Turso dan Cloudflare D1 ke Telegram lewat GitHub Actions, sekitar jam 02:07 WIB.
Tiap DB jadi satu file `nama_tanggal.sql.gz.gpg`, terenkripsi AES256.

## Setup

1. Buat bot di [@BotFather](https://t.me/BotFather), simpan tokennya, lalu kirim `/start` ke bot itu.
2. Buka `https://api.telegram.org/bot<TOKEN>/getUpdates`, ambil angka di `chat.id`.
3. Buat token tiap DB: `turso db tokens create <nama-db> --read-only`. URL-nya: `turso db show <nama-db> --url`.
   Untuk Cloudflare D1: buat API token dengan izin **D1 > Edit** (export butuh izin tulis). Account ID: `npx wrangler whoami`. Database ID: `npx wrangler d1 info <nama-db>`.
4. Push folder ini ke repo GitHub. Kalau repo-nya public, `keepalive.yml` membuat commit kosong tiap bulan supaya jadwalnya tidak dimatikan GitHub setelah 60 hari tanpa aktivitas. Nama DB dan log backup ikut terlihat publik.
5. Isi di Settings > Secrets and variables > Actions:

| Secret | Isi |
|---|---|
| `DATABASES` | satu baris per DB: `nama\|libsql://host\|token` atau `nama\|d1://ACCOUNT_ID/DATABASE_ID\|token` |
| `BACKUP_PASSWORD` | password enkripsi, **simpan juga di password manager** |
| `TELEGRAM_BOT_TOKEN` | token dari BotFather |
| `TELEGRAM_CHAT_ID` | angka dari langkah 2 |

Contoh `DATABASES`:

```
lament|libsql://lament-xxx.turso.io|TOKEN
parsys|libsql://parsys-xxx.turso.io|TOKEN
pantau|d1://ACCOUNT_ID/DATABASE_ID|TOKEN
```

6. Tes: tab Actions > Backup DB > Run workflow.

## Restore

Di Git Bash atau Linux:

```bash
gpg -d parsys_2026-12-24.sql.gz.gpg | gunzip > parsys.sql
turso db create parsys-restore --from-dump parsys.sql
```

Untuk D1: `npx wrangler d1 create pantau-restore`, lalu `npx wrangler d1 execute pantau-restore --remote --file pantau.sql`.

Restore ke DB baru dulu, cek isinya, baru arahkan aplikasinya ke sana.

## Tes

`python test_backup.py`
