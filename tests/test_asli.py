"""Server sungguhan: isi DB, backup, buka, restore ke DB kedua, lalu bandingkan.

Tiap kelas dilewati kalau URL-nya tidak diisi. URL menunjuk ke server TES; DB cadangin_a dan cadangin_b di sana dihapus.
  TES_POSTGRES=postgresql://user:pass@host:port   TES_MYSQL=mysql://...   TES_MARIADB=...   TES_MONGO=mongodb://...   TES_REDIS=redis://...
"""
import json
import os
import subprocess
import tempfile
import time
import unittest
from urllib.parse import unquote, urlsplit

from cadangin.redis import Koneksi, baca, encode
from tests import Palsu


def alat(*args, stdin=None, env={}):
    hasil = subprocess.run([str(a) for a in args], input=stdin, capture_output=True, env=os.environ | env)
    assert hasil.returncode == 0, hasil
    return hasil.stdout.replace(b"\r\n", b"\n")


class Dasar:
    env = ""

    def setUp(self):
        self.url = os.environ.get(self.env)
        if not self.url:
            self.skipTest(f"{self.env} tidak diisi")
        self.u = urlsplit(self.url)
        self.pw = unquote(self.u.password or "")
        self.p = self.enterContext(Palsu())
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())

    def sukses(self, url):
        self.assertEqual(self.p.backup(f"db|{url}"), 0, (self.p.pesan, self.p.log))
        return self.p.buka(self.tmp)

    def bocor(self, url_salah):
        """Password dan nama host tidak boleh muncul di log publik; password juga tidak di Telegram."""
        self.assertEqual(self.p.backup(f"db|{url_salah}"), 1)
        self.assertFalse(self.p.docs)
        log = self.p.log.stdout + self.p.log.stderr
        for rahasia in ("SALAHpw", self.u.hostname):
            self.assertNotIn(rahasia, log)
        self.assertNotIn("SALAHpw", self.p.pesan[0])
        self.assertIn("0/1 berhasil", self.p.pesan[0])

    def ganti_pw(self, akhiran=""):
        return self.url.replace(self.u.netloc, f"{self.u.username or ''}:SALAHpw@{self.u.netloc.rpartition('@')[2]}") + akhiran


class TesPostgres(Dasar, unittest.TestCase):
    env = "TES_POSTGRES"

    def sql(self, db, sql):
        return alat("psql", "-XAtqw", "-v", "ON_ERROR_STOP=1", "-h", self.u.hostname, "-p", self.u.port, "-U", self.u.username, "-d", db,
                    stdin=sql.encode(), env={"PGPASSWORD": self.pw, "PGCLIENTENCODING": "UTF8"})

    def test_bolak_balik(self):
        for db in "ab":
            self.sql("postgres", f"DROP DATABASE IF EXISTS cadangin_{db}")
            self.sql("postgres", f"CREATE DATABASE cadangin_{db}")
        self.sql("cadangin_a", """
            CREATE SCHEMA toko; CREATE TYPE toko.status AS ENUM ('baru', 'lunas');
            CREATE TABLE toko.pesanan(id serial PRIMARY KEY, s toko.status, isi jsonb, b bytea, t timestamptz, n text);
            INSERT INTO toko.pesanan(s, isi, b, t, n) SELECT 'lunas', '{"nama": "Ñandú 🦜"}', '\\x00ff0a', now(), CASE WHEN i % 2 = 0 THEN 'a''b' END
                FROM generate_series(1, 5000) i;
            CREATE INDEX ON toko.pesanan(n); CREATE VIEW toko.v AS SELECT count(*) c FROM toko.pesanan;
            CREATE FUNCTION toko.f() RETURNS int LANGUAGE sql AS 'SELECT 7';""")
        file = self.sukses(f"{self.url}/cadangin_a")
        alat("pg_restore", "--exit-on-error", "-h", self.u.hostname, "-p", self.u.port, "-U", self.u.username, "-d", "cadangin_b", file,
             env={"PGPASSWORD": self.pw})
        for q in ("SELECT md5(string_agg(p::text, '|' ORDER BY id)) FROM toko.pesanan p", "SELECT c, toko.f() FROM toko.v",
                  "SELECT nextval('toko.pesanan_id_seq')", "SELECT indexdef FROM pg_indexes WHERE schemaname = 'toko' ORDER BY 1"):
            self.assertEqual(self.sql("cadangin_a", q), self.sql("cadangin_b", q), q)
        self.assertEqual(self.sql("cadangin_b", "SELECT c, toko.f() FROM toko.v").strip(), b"5000|7")

    def test_password_salah(self):
        self.bocor(self.ganti_pw("/postgres"))


class TesMySQL(Dasar, unittest.TestCase):
    env = "TES_MYSQL"

    def sql(self, sql, db="", stdin=None):
        return alat("mysql", "-N", "-h", self.u.hostname, "-P", self.u.port, "-u", self.u.username, "--default-character-set=utf8mb4",
                    *(["-e", sql] if sql else []), *([db] if db else []), stdin=stdin, env={"MYSQL_PWD": self.pw})

    def test_bolak_balik(self):
        for db in "ab":
            self.sql(f"DROP DATABASE IF EXISTS cadangin_{db}; CREATE DATABASE cadangin_{db} CHARACTER SET utf8mb4")
        self.sql(None, "cadangin_a", """
            CREATE TABLE t(id INT AUTO_INCREMENT PRIMARY KEY, n VARCHAR(50), b BLOB, d DATETIME(3), KEY(n));
            CREATE TABLE anak(id INT PRIMARY KEY, t_id INT, FOREIGN KEY (t_id) REFERENCES t(id));
            INSERT INTO t(n, b, d) VALUES ('Ñandú 🦜', x'00ff0a27', '2026-12-25 01:02:03.456'), (NULL, NULL, NULL), ('a''b\\\\c', '', NOW(3));
            INSERT INTO anak VALUES (1, 1);
            CREATE VIEW v AS SELECT count(*) c FROM t;
            CREATE TRIGGER tr BEFORE INSERT ON anak FOR EACH ROW SET NEW.t_id = 2;
            CREATE EVENT ev ON SCHEDULE EVERY 1 DAY DO DELETE FROM anak;
            DELIMITER //
            CREATE PROCEDURE p() BEGIN SELECT 7; END//
            """.encode())
        self.sql(None, "cadangin_b", self.sukses(f"{self.url}/cadangin_a").read_bytes())
        for q in ("SELECT id, HEX(n), HEX(b), d FROM t ORDER BY id", "SELECT * FROM v", "CALL p()", "SELECT * FROM anak",
                  "INSERT INTO anak VALUES (9, 1); SELECT * FROM anak"):
            self.assertEqual(self.sql(q, "cadangin_a"), self.sql(q, "cadangin_b"), q)
        self.assertEqual(self.sql("SELECT * FROM v; CALL p(); SELECT t_id FROM anak WHERE id = 9", "cadangin_b").split(), [b"3", b"7", b"2"])
        self.assertIn(b"ev", self.sql("SHOW EVENTS", "cadangin_b"))

    def test_password_salah(self):
        self.bocor(self.ganti_pw("/mysql"))


class TesMariaDB(TesMySQL):
    env = "TES_MARIADB"


class TesMongo(Dasar, unittest.TestCase):
    env = "TES_MONGO"

    def uri(self, db):
        return f"{self.url}/{db}" + ("?authSource=admin" if self.pw else "")

    def test_bolak_balik(self):
        dokumen = [{"_id": i, "s": "Ñandú 🦜", "n": {"$numberLong": str(2 ** 60 + i)}, "d": {"$date": "2026-12-25T01:02:03.456Z"},
                    "b": {"$binary": {"base64": "AP8K", "subType": "00"}}, "a": [None, {"x": 1.5}]} for i in range(3000)]
        alat("mongoimport", "--uri", self.uri("cadangin_a"), "-c", "t", "--drop", stdin="\n".join(map(json.dumps, dokumen)).encode())
        file = self.sukses(self.uri("cadangin_a"))
        alat("mongorestore", "--uri", self.uri(""), f"--archive={file}", "--drop", "--nsFrom=cadangin_a.*", "--nsTo=cadangin_b.*")
        a, b = (alat("mongoexport", "--uri", self.uri(f"cadangin_{x}"), "-c", "t", "--sort", '{"_id": 1}', "--jsonFormat=canonical") for x in "ab")
        self.assertEqual(a.count(b"\n"), 3000)
        self.assertEqual(a, b)

    def test_server_mati(self):
        self.bocor("mongodb://u:SALAHpw@127.0.0.1:1/x?serverSelectionTimeoutMS=500")


class TesRedis(Dasar, unittest.TestCase):
    env = "TES_REDIS"

    def test_bolak_balik(self):
        r = Koneksi(self.url)
        self.addCleanup(r.tutup)
        r.satu("FLUSHALL")
        r.banyak([("SET", f"k{i}", i) for i in range(1000)])
        r.banyak([("SET", b"biner\x00\r\n\xff", b"\x00\r\n\xff"), ("HSET", "h", "a", "1"), ("RPUSH", "l", "x", "y"), ("SADD", "s", "x"),
                  ("ZADD", "z", "1.5", "x"), ("XADD", "st", "1-1", "a", "b"), ("SET", "umur", "x", "PX", "600000"), ("SET", "sebentar", "x", "PX", "1500"),
                  ("SELECT", "3"), ("SET", "lain", "db3")])
        file = self.sukses(self.url)

        def isi():
            out = {}
            for db in (0, 3):
                r.satu("SELECT", db)
                kunci = sorted(r.satu("KEYS", "*"))
                out |= {(db, k): v for k, v in zip(kunci, r.banyak([("DUMP", k) for k in kunci]))}
            return out

        time.sleep(1.5)  # "sebentar" kedaluwarsa; restore tidak boleh menghidupkannya lagi
        asal = isi()
        self.assertEqual(len(asal), 1000 + 8)
        r.satu("FLUSHALL")
        r.sock.sendall(file.read_bytes() + encode("PING"))  # sama dengan `redis-cli --pipe`
        while (j := baca(r.f)) != b"PONG":
            self.assertEqual(j, b"OK")
        self.assertEqual(isi(), asal)
        r.satu("SELECT", 0)
        self.assertTrue(590_000 < r.satu("PTTL", "umur") < 600_000)

        self.p.docs.clear()
        self.assertEqual(self.p.backup(f"db|{self.url}/3"), 0)  # nomor DB di URL: hanya DB itu
        self.assertNotIn(b"k999", self.p.buka(tempfile.mkdtemp(dir=self.tmp)).read_bytes())

    def test_password_salah(self):
        self.bocor(self.ganti_pw())


if __name__ == "__main__":
    unittest.main()
