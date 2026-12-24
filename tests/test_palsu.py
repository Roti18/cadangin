"""Tanpa server database: Turso, D1, dan Telegram dipalsukan."""
import os
import random
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from tests import ACC, DB, PASSWORD, Palsu, cadangin

DUMP = b"PRAGMA foreign_keys=OFF;\nBEGIN TRANSACTION;\nCREATE TABLE t(a);\nINSERT INTO t VALUES('halo');\nCOMMIT;\n"
RUSAK = b"CREATE TABLE t(a PRIMARY KEY);\nINSERT INTO t VALUES(1);\nINSERT INTO t VALUES(1);\nCOMMIT;\n"
D1 = b"PRAGMA defer_foreign_keys=TRUE;\nCREATE TABLE t(a);\nINSERT INTO t VALUES('halo');\n"  # tanpa COMMIT


def dump_fts():
    """Meniru dump Turso asli: tabel bayangan FTS5 ditulis dua kali."""
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE VIRTUAL TABLE t_fts USING fts5(a); INSERT INTO t_fts VALUES('halo dunia');")
    out = ["BEGIN TRANSACTION;", "PRAGMA writable_schema=ON;", "INSERT INTO sqlite_schema(type,name,tbl_name,rootpage,sql) "
           "VALUES('table','t_fts','t_fts',0,'CREATE VIRTUAL TABLE t_fts USING fts5(a)');"]
    for nama, sql in db.execute("SELECT name, sql FROM sqlite_schema WHERE name LIKE 't_fts_%'").fetchall():
        bagian = [sql.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1) + ";"]
        for baris in db.execute(f"SELECT * FROM {nama}"):
            bagian.append(f"INSERT INTO {nama} VALUES(" + ",".join(db.execute("SELECT quote(?)", (v,)).fetchone()[0] for v in baris) + ");")
        out += bagian * (2 if nama == "t_fts_data" else 1)
    db.close()
    return "\n".join(out + ["PRAGMA writable_schema=OFF;", "COMMIT;"]).encode() + b"\n"


TURSO = {"/dump": DUMP, "/potong/dump": DUMP[:-9], "/rusak/dump": RUSAK, "/fts/dump": dump_fts()}


def isi_sql(path, query):
    with tempfile.TemporaryDirectory() as tmp:
        with closing(sqlite3.connect(f"{tmp}/x.db")) as db:
            db.executescript(Path(path).read_text(encoding="utf-8"))
        with closing(sqlite3.connect(f"{tmp}/x.db")) as db:
            return db.execute(query).fetchall()


class TesPalsu(unittest.TestCase):
    def setUp(self):
        self.p = self.enterContext(Palsu(TURSO, D1))
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())

    def test_crlf_baris_kosong_dan_komentar(self):
        self.assertEqual(self.p.backup(f"satu|{self.p.url}|tok\r\n\r\n# catatan\r\ndua|{self.p.url}/|tok\r\n"), 0, self.p.pesan)
        self.assertEqual(sorted(n.split("_")[0] for n in self.p.docs), ["dua", "satu"])
        self.assertIn("2/2 berhasil", self.p.pesan[0])

    def test_turso_bisa_restore(self):
        self.assertEqual(self.p.backup(f"a|{self.p.url}|tok"), 0, self.p.pesan)
        self.assertNotIn(b"halo", *self.p.docs.values())
        self.assertRegex(*self.p.docs, r"^a_\d{4}-\d\d-\d\d\.sql\.gz\.gpg$")
        self.assertEqual(isi_sql(self.p.buka(self.tmp), "SELECT a FROM t"), [("halo",)])

    def test_fts_dobel_dirapikan(self):
        self.assertEqual(self.p.backup(f"f|{self.p.url}/fts|tok"), 0, self.p.pesan)
        self.assertEqual(isi_sql(self.p.buka(self.tmp), "SELECT a FROM t_fts WHERE t_fts MATCH 'dunia'"), [("halo dunia",)])

    def test_dump_rusak_tetap_terkirim_tapi_dilaporkan(self):
        self.assertEqual(self.p.backup(f"r|{self.p.url}/rusak|tok"), 1)
        self.assertEqual(len(self.p.docs), 1)
        self.assertIn("gagal tes restore", self.p.pesan[0])

    def test_d1(self):
        self.assertEqual(self.p.backup(f"d1|d1://{ACC}/{DB}|tok"), 0, self.p.pesan)
        self.assertEqual(isi_sql(self.p.buka(self.tmp), "SELECT a FROM t"), [("halo",)])

    def test_d1_salah(self):
        self.assertEqual(self.p.backup(f"x|d1://{ACC}/{DB}|salah\ny|d1://ngawur|tok"), 1)
        self.assertFalse(self.p.docs)
        self.assertIn("0/2 berhasil", self.p.pesan[0])

    def test_yang_gagal_tidak_menghalangi_yang_lain(self):
        u = self.p.url
        self.assertEqual(self.p.backup(f"a|{u}|salah\nb|{u}/potong|tok\n../c|{u}|tok\nd|{u}|tok\ne|{u}\nf|oracle://h/x"), 1)
        self.assertEqual([n.split("_")[0] for n in self.p.docs], ["d"])
        for s in ("1/6 berhasil", "a: dump gagal (HTTP 401)", "b: dump terpotong", "../c: format baris salah",
                  "e: format baris salah", "f: jenis database tidak dikenal"):
            self.assertIn(s, self.p.pesan[0])

    def test_password_lupa_encode_tidak_bocor(self):
        url = ["postgresql://u:RHS/x@h/d", "mysql://u:RHS#x@h/d", "redis://u:RHS?x@h", "postgresql://u:RHS[x@h/d", "mongodb://u:RHS/x@h/d"]
        baris = [f"n{i}|{u}" for i, u in enumerate(url)] + [f"ok|{self.p.url}|tok"]
        self.assertEqual(self.p.backup("\n".join(baris)), 1)
        self.assertIn("1/6 berhasil", self.p.pesan[0])
        self.assertEqual(self.p.pesan[0].count("harus di-encode"), 5)
        self.assertNotIn("RHS", self.p.pesan[0] + self.p.log.stdout + self.p.log.stderr)

    def test_kosong(self):
        self.assertEqual(self.p.backup("# kosong"), 1)
        self.assertIn("0/0", self.p.pesan[0])

    def test_file_besar_dipecah(self):
        self.assertEqual(self.p.backup(f"a|{self.p.url}|tok", MAX_BYTES="100"), 0, self.p.pesan)
        self.assertGreater(len(self.p.docs), 1)
        self.assertTrue(all(len(isi) <= 100 for isi in self.p.docs.values()))
        self.assertEqual(isi_sql(self.p.buka(self.tmp), "SELECT a FROM t"), [("halo",)])

    def test_potongan_hilang_dan_password_salah_ditolak(self):
        self.p.backup(f"a|{self.p.url}|tok", MAX_BYTES="100")
        for nama, isi in self.p.docs.items():
            Path(self.tmp, nama).write_bytes(isi)
        kurang = cadangin({"BACKUP_PASSWORD": PASSWORD}, "buka", *list(self.p.docs)[:-1], cwd=self.tmp)
        salah = cadangin({"BACKUP_PASSWORD": "bukan"}, "buka", *self.p.docs, cwd=self.tmp)
        self.assertTrue(kurang.returncode and salah.returncode)
        self.assertFalse([f for f in os.listdir(self.tmp) if not f.endswith(tuple("0123456789"))])

    def test_file_sqlite(self):
        asal = Path(self.tmp, "asal data.db")
        with closing(sqlite3.connect(asal)) as db:
            db.execute("CREATE TABLE t(a)")
            db.execute("INSERT INTO t VALUES(?)", (random.randbytes(5000),))
            db.commit()
            harap = db.execute("SELECT a FROM t").fetchall()
        url = "sqlite://" + "/" * (os.name == "nt") + asal.as_posix().replace(" ", "%20")
        self.assertEqual(self.p.backup(f"s|{url}\nhilang|sqlite:///tidak/ada.db"), 1)
        self.assertIn("1/2 berhasil", self.p.pesan[0])
        with closing(sqlite3.connect(self.p.buka(self.tmp))) as db:
            self.assertEqual(db.execute("SELECT a FROM t").fetchall(), harap)


if __name__ == "__main__":
    unittest.main()
