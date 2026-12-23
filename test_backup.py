"""Jalankan: python test_backup.py  (Turso dan Telegram dipalsukan di localhost)"""
import gzip, os, re, shutil, sqlite3, subprocess, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DUMP = b"PRAGMA foreign_keys=OFF;\nBEGIN TRANSACTION;\nCREATE TABLE t(a);\nINSERT INTO t VALUES('halo');\nCOMMIT;\n"
docs, messages = {}, []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, body=b"{}"):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers["Authorization"] != "Bearer tok":
            return self.reply(401)
        self.reply(200, DUMP[:-9] if "potong" in self.path else DUMP)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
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
                            TELEGRAM_CHAT_ID="1", TELEGRAM_API=base) | extra
    here = os.path.dirname(os.path.abspath(__file__))
    return subprocess.run([shutil.which("bash"), "backup.sh"], cwd=here, env=env, capture_output=True).returncode


# Beberapa DB sekaligus, termasuk CRLF, baris kosong, dan komentar
assert run(f"satu|{base}|tok\r\n\r\n# catatan\r\ndua|{base}/|tok\r\n") == 0
assert sorted(n.split("_")[0] for n in docs) == ["dua", "satu"], docs.keys()
assert "2/2 berhasil" in messages[0]

# Hasilnya benar-benar bisa di-restore
for blob in docs.values():
    assert b"halo" not in blob
    out = subprocess.run([shutil.which("gpg"), "--batch", "--quiet", "--pinentry-mode", "loopback",
                          "--passphrase", "ra ha$ia", "-d"], input=blob, capture_output=True, check=True).stdout
    db = sqlite3.connect(":memory:")
    db.executescript(gzip.decompress(out).decode())
    assert db.execute("SELECT a FROM t").fetchall() == [("halo",)]

# Yang gagal dilaporkan, yang lain tetap terkirim, exit code gagal
assert run(f"a|{base}|salah\nb|{base}/potong|tok\n../c|{base}|tok\nd|{base}|tok") == 1
assert [n.split("_")[0] for n in docs] == ["d"]
for s in ("1/4 berhasil", "a: dump gagal", "b: dump terpotong", "../c: format baris salah"):
    assert s in messages[0], messages

assert run(f"a|{base}|tok", MAX_BYTES="10") == 1 and not docs and "50 MB" in messages[0]
assert run("# kosong") == 1 and "0/0" in messages[0]
print("semua tes lolos")
