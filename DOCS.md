# Cek file backup

Semua perintah dijalankan di **PowerShell**. Python dan `gpg` harus sudah terpasang.

Download dulu file `.sql.gz.gpg` dari chat bot Telegram ke folder Downloads.

## 1. Pilih file

Ganti nama DB dan tanggalnya sesuai file yang mau dicek:

```powershell
cd $HOME\Downloads
$f = "lament_2026-12-24"
```

## 2. Buka kunci

Ketik `BACKUP_PASSWORD` waktu diminta (hurufnya memang tidak kelihatan):

```powershell
gpg --pinentry-mode loopback -o "$f.sql.gz" -d "$f.sql.gz.gpg"
```

## 3. Extract jadi .sql

```powershell
python -m gzip -d "$f.sql.gz"
```

## 4. Tes restore

Tidak muncul apa-apa berarti lolos:

```powershell
python D:\project\backupin\cek_dump.py "$f.sql"
```

Kalau folder project sudah di-rename, sesuaikan path-nya.

## 5. Hitung isi

Satu tabel (ganti `tracks` dengan nama tabel lain kalau perlu):

```powershell
python -c "import sqlite3; db=sqlite3.connect(':memory:'); db.executescript(open('$f.sql',encoding='utf-8').read()); print('tracks:', db.execute('select count(*) from tracks').fetchone()[0])"
```

Semua tabel:

```powershell
python -c "import sqlite3; db=sqlite3.connect(':memory:'); db.executescript(open('$f.sql',encoding='utf-8').read()); [print(t+':', db.execute('select count(*) from ['+t+']').fetchone()[0]) for (t,) in db.execute('select name from sqlite_master where type=?',('table',)).fetchall() if '_fts' not in t]"
```

## 6. Hapus file yang tidak terkunci

```powershell
Remove-Item "$f.sql", "$f.sql.gz"
```

## Kalau error

| Pesan | Artinya |
|---|---|
| `decryption failed: Bad session key` | password salah |
| `No such file or directory` | nama di `$f` salah atau PowerShell ada di folder lain |
| `UNIQUE constraint failed: lyrics_fts_data.id` | langkah 4 belum dijalankan |

Ukuran file di Telegram jauh lebih kecil dari database-nya karena sudah dikompres.
