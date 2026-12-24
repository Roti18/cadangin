"""Jalankan: python test_backup.py  (Turso, D1, dan Telegram dipalsukan di localhost)"""
import gzip, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DUMP = b"PRAGMA foreign_keys=OFF;\nBEGIN TRANSACTION;\nCREATE TABLE t(a);\nINSERT INTO t VALUES('halo');\nCOMMIT;\n"
# Meniru dump Turso asli: tabel bayangan FTS5 ditulis dua kali
_db = sqlite3.connect(":memory:")
_db.executescript("CREATE VIRTUAL TABLE t_fts USING fts5(a); INSERT INTO t_fts VALUES('halo dunia');")
_out = ["BEGIN TRANSACTION;", "PRAGMA writable_schema=ON;", "INSERT INTO sqlite_schema(type,name,tbl_name,rootpage,sql) "
        "VALUES('table','t_fts','t_fts',0,'CREATE VIRTUAL TABLE t_fts USING fts5(a)');"]
for _name, _sql in _db.execute("SELECT name, sql FROM sqlite_schema WHERE name LIKE 't_fts_%'").fetchall():
    _part = [_sql.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1) + ";"]
    for _row in _db.execute(f"SELECT * FROM {_name}"):
        _part.append(f"INSERT INTO {_name} VALUES(" + ",".join(_db.execute("SELECT quote(?)", (v,)).fetchone()[0] for v in _row) + ");")
    _out += _part * (2 if _name == "t_fts_data" else 1)
FTS = "\n".join(_out + ["PRAGMA writable_schema=OFF;", "COMMIT;"]).encode() + b"\n"
RUSAK = b"CREATE TABLE t(a PRIMARY KEY);\nINSERT INTO t VALUES(1);\nINSERT INTO t VALUES(1);\nCOMMIT;\n"

D1 = b"PRAGMA defer_foreign_keys=TRUE;\nCREATE TABLE t(a);\nINSERT INTO t VALUES('halo');\n"  # D1 tidak menutup dengan COMMIT
ACC, DB = "a" * 32, "0" * 8 + "-0000-0000-0000-" + "0" * 12

docs, messages = {}, []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, body=b"{}"):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/unduh-d1":
            return self.reply(400 if self.headers["Authorization"] else 200, D1)
        if self.headers["Authorization"] != "Bearer tok":
            return self.reply(401)
        self.reply(200, {"/potong": DUMP[:-9], "/fts": FTS, "/rusak": RUSAK}.get(self.path[:-5], DUMP))

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.endswith("/export"):
            if self.headers["Authorization"] != "Bearer tok":
                return self.reply(403)
            assert self.path == f"/accounts/{ACC}/d1/database/{DB}/export"
            done = json.loads(body).get("current_bookmark") == "b1"  # selesai di pertanyaan kedua
            result = {"success": True, "status": "complete", "result": {"signed_url": f"{base}/unduh-d1"}} if done else \
                {"success": True, "status": "active", "at_bookmark": "b1"}
            return self.reply(200, json.dumps({"success": True, "result": result}).encode())
        if self.path.endswith("/sendDocument"):
            m = re.search(rb'filename="([^"]+)".*?\r\n\r\n(.*)\r\n--', body, re.S)
            docs[m[1].decode()] = m[2]
        else:
            messages.append(body.decode())
        self.reply(200)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"


def run(databases, **extra):
    docs.clear(), messages.clear()
    env = os.environ | dict(DATABASES=databases, BACKUP_PASSWORD="ra ha$ia", TELEGRAM_BOT_TOKEN="1:x",
                            TELEGRAM_CHAT_ID="1", TELEGRAM_API=base, CLOUDFLARE_API=base, PYTHON=sys.executable) | extra
    here = os.path.dirname(os.path.abspath(__file__))
    return subprocess.run([shutil.which("bash"), "backup.sh"], cwd=here, env=env, capture_output=True).returncode


# Beberapa DB sekaligus, termasuk CRLF, baris kosong, dan komentar
assert run(f"satu|{base}|tok\r\n\r\n# catatan\r\ndua|{base}/|tok\r\n") == 0
assert sorted(n.split("_")[0] for n in docs) == ["dua", "satu"], docs.keys()
assert "2/2 berhasil" in messages[0]


def buka(blob):
    assert b"halo" not in blob
    out = subprocess.run([shutil.which("gpg"), "--batch", "--quiet", "--pinentry-mode", "loopback",
                          "--passphrase", "ra ha$ia", "-d"], input=blob, capture_output=True, check=True).stdout
    return gzip.decompress(out).decode()


# Hasilnya benar-benar bisa di-restore
for blob in docs.values():
    db = sqlite3.connect(":memory:")
    db.executescript(buka(blob))
    assert db.execute("SELECT a FROM t").fetchall() == [("halo",)]

# Tabel FTS yang dobel dirapikan, pencariannya tetap jalan
assert run(f"f|{base}/fts|tok") == 0, messages
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "f.db")
    for sql in (buka(*docs.values()), "SELECT 1;"):
        db = sqlite3.connect(path)
        db.executescript(sql)
        found = db.execute("SELECT a FROM t_fts WHERE t_fts MATCH 'dunia'").fetchall() if sql == "SELECT 1;" else None
        db.close()
    assert found == [("halo dunia",)]

# Tidak bisa di-restore: tetap terkirim, tapi dilaporkan
assert run(f"r|{base}/rusak|tok") == 1 and len(docs) == 1 and "gagal tes restore" in messages[0]

# D1 bareng Turso, token salah dan alamat salah dilaporkan
assert run(f"satu|{base}|tok\nd1|d1://{ACC}/{DB}|tok") == 0, messages
d1 = sqlite3.connect(":memory:")
d1.executescript(buka(next(v for k, v in docs.items() if k.startswith("d1_"))))
assert d1.execute("SELECT a FROM t").fetchall() == [("halo",)]
assert run(f"x|d1://{ACC}/{DB}|salah\ny|d1://ngawur|tok") == 1 and not docs and "0/2 berhasil" in messages[0]

# Yang gagal dilaporkan, yang lain tetap terkirim, exit code gagal
assert run(f"a|{base}|salah\nb|{base}/potong|tok\n../c|{base}|tok\nd|{base}|tok") == 1
assert [n.split("_")[0] for n in docs] == ["d"]
for s in ("1/4 berhasil", "a: dump gagal", "b: dump terpotong", "../c: format baris salah"):
    assert s in messages[0], messages

assert run(f"a|{base}|tok", MAX_BYTES="10") == 1 and not docs and "50 MB" in messages[0]
assert run("# kosong") == 1 and "0/0" in messages[0]
print("semua tes lolos")
