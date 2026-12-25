# Buka dan restore backup

Perintah di bawah dijalankan di **PowerShell** dari folder project ini. Python dan `gpg` harus sudah terpasang.

## 1. Buka kunci

Download file `.gz.gpg` dari chat bot Telegram ke folder Downloads, lalu:

```powershell
python -m cadangin buka "$HOME\Downloads\lament_2026-12-24.sql.gz.gpg"
```

Ketik `BACKUP_PASSWORD` waktu diminta (hurufnya memang tidak kelihatan). File terbuka muncul di folder yang sama, dan isinya langsung dicek.

Kalau backup-nya terpecah jadi `.001`, `.002`, dan seterusnya, download semuanya lalu pakai `*`:

```powershell
python -m cadangin buka "$HOME\Downloads\toko_2026-12-24.pgdump.gz.gpg.*"
```

## 2. Restore

Restore ke database **baru** dulu, cek isinya, baru arahkan aplikasinya ke sana.

| Jenis | Perintah |
|---|---|
| Turso | `turso db create lament-restore --from-dump lament_2026-12-24.sql` |
| D1 | `npx wrangler d1 create pantau-restore`, lalu `npx wrangler d1 execute pantau-restore --remote --file pantau_2026-12-24.sql` |
| PostgreSQL | `pg_restore --no-owner --no-privileges -d "postgresql://..." toko_2026-12-24.pgdump` |
| MySQL, MariaDB | `mysql -h HOST -u USER -p DB_BARU -e "source blog_2026-12-24.mysql.sql"` |
| MongoDB | `mongorestore --uri "mongodb://..." --archive=app_2026-12-24.mongo` |
| Redis, Valkey | Git Bash atau Linux: `redis-cli -u "redis://..." --pipe < cache_2026-12-24.redis` |
| SQLite | sqlite3 pantau.db ".read pantau_2026-12-25.sql" |

- **PostgreSQL**: `pg_restore` harus sama atau lebih baru dari versi yang membuat backup. Hapus `--no-owner --no-privileges` kalau role di server tujuan sama dengan aslinya. Di server versi 16 ke bawah, pesan `transaction_timeout` boleh diabaikan.
- **MongoDB**: untuk mencoba tanpa menyentuh data asli, tambahkan `--nsFrom="app.*" --nsTo="app_coba.*"`.
- **Redis**: key yang waktunya sudah lewat tidak dihidupkan lagi, dan key bernama sama akan ditimpa.

## 3. Hapus file yang tidak terkunci

```powershell
Remove-Item "$HOME\Downloads\lament_2026-12-24.sql"
```

## Kalau error

| Pesan | Artinya |
|---|---|
| `gpg gagal` + `Bad session key` | password salah |
| `gpg gagal` + pesan lain | file rusak, atau ada potongan yang belum di-download |
| `gpg belum terpasang` | pasang [Gpg4win](https://gpg4win.org), lalu buka ulang PowerShell |
| `... sudah ada` | file hasil sebelumnya masih ada, hapus atau pindahkan dulu |
| `cek isi: GAGAL` | file terbuka tapi isinya bermasalah, jangan langsung dipakai restore |

Backup dari sebelum versi ini (`nama_tanggal.sql.gz.gpg`) tetap bisa dibuka dengan perintah yang sama.
