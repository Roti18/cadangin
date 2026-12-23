# cadangin

Backup harian semua DB Turso ke Telegram lewat GitHub Actions, sekitar jam 02:07 WIB.
Tiap DB jadi satu file `nama_tanggal.sql.gz.gpg`, terenkripsi AES256.

## Setup

1. Buat bot di [@BotFather](https://t.me/BotFather), simpan tokennya, lalu kirim `/start` ke bot itu.
2. Buka `https://api.telegram.org/bot<TOKEN>/getUpdates`, ambil angka di `chat.id`.
3. Buat token tiap DB: `turso db tokens create <nama-db> --read-only`. URL-nya: `turso db show <nama-db> --url`.
4. Push folder ini ke repo GitHub **private**.
5. Isi di Settings > Secrets and variables > Actions:

| Secret | Isi |
|---|---|
| `DATABASES` | satu baris per DB: `nama\|libsql://host\|token` |
| `BACKUP_PASSWORD` | password enkripsi, **simpan juga di password manager** |
| `TELEGRAM_BOT_TOKEN` | token dari BotFather |
| `TELEGRAM_CHAT_ID` | angka dari langkah 2 |

Contoh `DATABASES`:

```
lament|libsql://lament-xxx.turso.io|TOKEN
parsys|libsql://parsys-xxx.turso.io|TOKEN
```

6. Tes: tab Actions > Backup DB > Run workflow.

## Restore

Di Git Bash atau Linux:

```bash
gpg -d parsys_2026-12-24.sql.gz.gpg | gunzip > parsys.sql
turso db create parsys-restore --from-dump parsys.sql
```

Restore ke DB baru dulu, cek isinya, baru arahkan aplikasinya ke sana.

## Tes

`python test_backup.py`
