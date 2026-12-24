"""Daftar jenis database. Menambah jenis baru = satu fungsi dump, satu fungsi cek, satu baris di ENGINES."""
import json
import os
import re
from typing import Callable, NamedTuple
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import redis, sqlite
from .util import Gagal, jalankan


def dump_postgres(url, token, out):
    u = urlsplit(url)
    if not u.path.strip("/"):
        raise Gagal("nama database belum ada di URL")
    # Password lewat environment supaya tidak terlihat di daftar proses.
    akun, at, host = u.netloc.rpartition("@")
    env = {"PGPASSWORD": unquote(u.password)} if u.password else {}
    # Pemilik dan izin ikut disimpan; dipakai atau tidaknya dipilih saat pg_restore.
    jalankan("pg_dump", "-Fc", "-Z0", "-w", "-f", out, "-d", u._replace(netloc=akun.partition(":")[0] + at + host).geturl(), env=env)


def cek_postgres(path):
    jalankan("pg_restore", "-f", os.devnull, path)  # membaca seluruh arsip sampai habis


def dump_mysql(url, token, out):
    u = urlsplit(url)
    db = unquote(u.path.strip("/"))
    if not db:
        raise Gagal("nama database belum ada di URL")
    opsi = {"host": u.hostname, "port": u.port or 3306, "user": unquote(u.username or ""), "password": unquote(u.password or "")}
    if mode := parse_qs(u.query).get("ssl-mode"):
        opsi["ssl-mode"] = mode[0]
    if any(c in str(v) for v in opsi.values() for c in "\r\n"):
        raise Gagal("format baris salah")
    cnf = f"{out}.cnf"
    with open(cnf, "w", encoding="utf-8", newline="\n") as f:
        f.write("[client]\n")
        f.writelines('{}="{}"\n'.format(k, str(v).replace("\\", "\\\\")) for k, v in opsi.items())
        # Awalan loose_: dilewati oleh mysqldump versi MariaDB yang tidak mengenalnya.
        f.write("[mysqldump]\nloose_column-statistics=0\nloose_set-gtid-purged=OFF\n")
    try:
        jalankan("mysqldump", f"--defaults-file={cnf}", "--single-transaction", "--quick", "--routines", "--triggers", "--events",
                 "--hex-blob", "--no-tablespaces", "--default-character-set=utf8mb4", f"--result-file={out}", "--", db)
    finally:
        os.remove(cnf)


def cek_mysql(path):
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 200))
        if b"-- Dump completed" not in f.read():
            raise Gagal("dump terpotong")


def dump_mongo(url, token, out):
    cfg = f"{out}.yaml"
    with open(cfg, "w", encoding="utf-8") as f:
        f.write(f"uri: {json.dumps(url)}\n")  # lewat file supaya password tidak terlihat di daftar proses
    try:
        jalankan("mongodump", f"--config={cfg}", f"--archive={out}")
    finally:
        os.remove(cfg)


def cek_mongo(path):
    with open(path, "rb") as f:
        awal = f.read(4)
        f.seek(max(0, os.path.getsize(path) - 4))
        # Arsip dibuka dengan angka ajaib mongodump dan ditutup dengan penanda akhir.
        if awal != b"\x6d\xe2\x99\x81" or f.read() != b"\xff\xff\xff\xff":
            raise Gagal("arsip MongoDB rusak")


class Engine(NamedTuple):
    dump: Callable  # (url, token, file tujuan)
    cek: Callable  # (file) -> Gagal kalau tidak bisa dipakai restore
    ekstensi: str
    pakai_token: bool = False  # True: kredensial di kolom ketiga, bukan di dalam URL


TURSO = Engine(sqlite.dump_turso, sqlite.cek_sql, "sql", True)
POSTGRES = Engine(dump_postgres, cek_postgres, "pgdump")
MYSQL = Engine(dump_mysql, cek_mysql, "mysql.sql")
MONGO = Engine(dump_mongo, cek_mongo, "mongo")
REDIS = Engine(lambda url, token, out: redis.dump(url, out), redis.cek, "redis")

ENGINES = {
    "libsql": TURSO, "https": TURSO, "http": TURSO,
    "d1": Engine(sqlite.dump_d1, sqlite.cek_sql, "sql", True),
    "sqlite": Engine(sqlite.dump_file, sqlite.cek_file, "db"),
    "postgres": POSTGRES, "postgresql": POSTGRES,
    "mysql": MYSQL, "mariadb": MYSQL,
    "mongodb": MONGO, "mongodb+srv": MONGO,
    "redis": REDIS, "rediss": REDIS, "valkey": REDIS, "valkeys": REDIS,
}


def url_sah(url):
    """Password yang lupa di-encode (/, ?, #) membuat URL salah terurai, dan potongannya bisa muncul di pesan galat."""
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    return bool(u.netloc) and "@" not in u.path + u.query + u.fragment


def rahasia(url, token):
    """Semua bentuk kredensial yang harus ditutup sebelum pesan galat dikirim."""
    pw = (re.search(r"://[^:@/]*:(.*)@", url) or ["", ""])[1]
    return sorted({url, token, pw, unquote(pw), quote(unquote(pw), safe="")} - {""}, key=len, reverse=True)
