"""Keluarga SQLite: file lokal, Turso/libSQL, dan Cloudflare D1."""
import json
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote

from .util import Gagal, http_request


def dump_file(url, token, out):
    path = unquote(url.removeprefix("sqlite://"))
    path = Path(path[1:] if re.match(r"/[A-Za-z]:", path) else path).absolute()  # sqlite:///C:/data.db
    if not path.is_file():
        raise Gagal("file SQLite tidak ada", str(path))
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as asal, closing(sqlite3.connect(out)) as salinan:
        asal.backup(salinan)  # aman walau aplikasinya sedang menulis


def dump_turso(url, token, out):
    alamat = re.sub("^libsql:", "https:", url).split("?")[0].rstrip("/")
    http_request(f"{alamat}/dump", token=token, out=out)
    # Dump Turso yang utuh selalu ditutup COMMIT; tanpa itu berarti terpotong.
    with open(out, "rb") as f:
        f.seek(max(0, os.path.getsize(out) - 100))
        if f.read().rstrip(b"\n").split(b"\n")[-1] != b"COMMIT;":
            raise Gagal("dump terpotong")


def dump_d1(url, token, out):
    ids = re.fullmatch(r"d1://([0-9a-f]{32})/([0-9a-f-]{36})", url)
    if not ids:
        raise Gagal("alamat D1 harus d1://ACCOUNT_ID/DATABASE_ID")
    api = os.environ.get("CLOUDFLARE_API", "https://api.cloudflare.com/client/v4")
    alamat = "{}/accounts/{}/d1/database/{}/export".format(api, *ids.groups())
    # D1 membatalkan export yang berhenti ditanya, jadi ditanya terus sampai selesai.
    batas, penanda = time.monotonic() + 600, {}
    while time.monotonic() < batas:
        hasil = json.loads(http_request(alamat, {"output_format": "polling"} | penanda, token=token, timeout=60))["result"]
        if hasil.get("status") == "complete":
            # signed_url sudah berisi izinnya sendiri: tokennya jangan ikut dikirim.
            http_request(hasil["result"]["signed_url"], out=out)
            if b"CREATE TABLE" not in Path(out).read_bytes():
                raise Gagal("dump kosong")
            return
        if hasil.get("status") == "error" or not hasil.get("success"):
            raise Gagal("export D1 gagal", str(hasil.get("error")))
        penanda = {"current_bookmark": hasil["at_bookmark"]} if hasil.get("at_bookmark") else {}
        time.sleep(1)
    raise Gagal("export D1 kelamaan")


def buang_dobel(baris_dump):
    # Turso kadang menulis tabel bayangan FTS5 dua kali. Yang dibuang hanya baris yang persis sama;
    # kalau isinya beda, baris dibiarkan supaya tes restore di bawah yang gagal.
    tabel, isi, ulang = set(), set(), False
    for baris in baris_dump:
        if baris.startswith("CREATE TABLE IF NOT EXISTS "):
            ulang = baris in tabel
            tabel.add(baris)
            if ulang:
                continue
        elif not baris.startswith("INSERT INTO "):
            ulang = False
        elif ulang and baris in isi:
            continue
        else:
            isi.add(baris)
        yield baris


def cek_file(path):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise Gagal("integrity_check gagal")


def cek_sql(path):
    """Rapikan dump di tempat, lalu restore sungguhan ke DB sementara."""
    with open(path, encoding="utf-8", newline="\n") as f:
        sql = "".join(buang_dobel(f))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(sql)
    with tempfile.TemporaryDirectory() as tmp:
        coba = os.path.join(tmp, "tes.db")
        with closing(sqlite3.connect(coba)) as db:
            db.executescript(sql)
        cek_file(coba)  # dibuka ulang supaya tabel FTS ikut terbaca
