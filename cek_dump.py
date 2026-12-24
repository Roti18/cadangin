"""Buang tabel dobel dari dump Turso, lalu coba restore.  python3 cek_dump.py dump.sql"""
import os
import sqlite3
import sys
import tempfile


def dedupe(lines):
    # Turso kadang menulis tabel bayangan FTS5 dua kali. Yang dibuang hanya baris yang persis sama;
    # kalau isinya beda, baris dibiarkan supaya tes restore di bawah yang gagal.
    tables, rows, repeat = set(), set(), False
    for line in lines:
        if line.startswith("CREATE TABLE IF NOT EXISTS "):
            repeat = line in tables
            tables.add(line)
            if repeat:
                continue
        elif not line.startswith("INSERT INTO "):
            repeat = False
        elif repeat and line in rows:
            continue
        else:
            rows.add(line)
        yield line


def restore(sql, path):
    db = sqlite3.connect(path)
    db.executescript(sql)
    db.close()
    db = sqlite3.connect(path)  # dibuka ulang supaya tabel FTS ikut terbaca
    result = db.execute("PRAGMA integrity_check").fetchall()
    db.close()
    if result != [("ok",)]:
        sys.exit("integrity_check gagal")


if __name__ == "__main__":
    dump = sys.argv[1]
    with open(dump, encoding="utf-8", newline="\n") as f:
        sql = "".join(dedupe(f))
    with open(dump, "w", encoding="utf-8", newline="\n") as f:
        f.write(sql)
    with tempfile.TemporaryDirectory() as tmp:
        restore(sql, os.path.join(tmp, "tes.db"))
