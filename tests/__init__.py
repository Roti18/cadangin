"""Alat bantu tes: Turso, D1, dan Telegram palsu di localhost, plus cara menjalankan backup sungguhan."""
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
PASSWORD = "ra ha$ia"
ACC, DB = "a" * 32, "0" * 8 + "-0000-0000-0000-" + "0" * 12


class Palsu:
    """Satu set layanan palsu per tes, jadi tes bisa jalan bersamaan."""

    def __init__(self, dump_turso={}, dump_d1=b""):
        self.docs, self.pesan, palsu = {}, [], self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def jawab(self, kode, isi=b"{}"):
                self.send_response(kode)
                self.send_header("Content-Length", str(len(isi)))
                self.end_headers()
                self.wfile.write(isi)

            def do_GET(self):
                if self.path == "/unduh-d1":  # token tidak boleh bocor ke signed_url
                    return self.jawab(400 if self.headers["Authorization"] else 200, dump_d1)
                if self.headers["Authorization"] != "Bearer tok":
                    return self.jawab(401)
                self.jawab(200, dump_turso[self.path])

            def do_POST(self):
                isi = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.endswith("/export"):
                    if self.headers["Authorization"] != "Bearer tok" or self.path != f"/accounts/{ACC}/d1/database/{DB}/export":
                        return self.jawab(403)
                    selesai = json.loads(isi).get("current_bookmark") == "b1"  # selesai di pertanyaan kedua
                    hasil = {"success": True, "status": "complete", "result": {"signed_url": f"{palsu.url}/unduh-d1"}} if selesai \
                        else {"success": True, "status": "active", "at_bookmark": "b1"}
                    return self.jawab(200, json.dumps({"result": hasil}).encode())
                if self.path.endswith("/sendDocument"):
                    m = re.search(rb'filename="([^"]+)"\r\n\r\n(.*?)\r\n--' + isi[2:34], isi, re.S)
                    palsu.docs[m[1].decode()] = m[2]
                else:
                    palsu.pesan.append(isi.decode())
                self.jawab(200)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()

    def backup(self, databases, **env):
        env = dict(DATABASES=databases, BACKUP_PASSWORD=PASSWORD, TELEGRAM_BOT_TOKEN="1:x", TELEGRAM_CHAT_ID="1",
                   TELEGRAM_API=self.url, CLOUDFLARE_API=self.url) | env
        self.log = cadangin(env)
        return self.log.returncode

    def buka(self, folder):
        """Simpan kiriman Telegram ke folder, buka dengan perintah `buka`, kembalikan path hasilnya."""
        for nama, isi in self.docs.items():
            (Path(folder) / nama).write_bytes(isi)
        hasil = cadangin({"BACKUP_PASSWORD": PASSWORD}, "buka", *self.docs, cwd=folder)
        assert hasil.returncode == 0 and "cek isi: lolos" in hasil.stdout, hasil
        return Path(folder) / re.sub(r"\.gz\.gpg.*", "", next(iter(self.docs)))


def cadangin(env, *args, cwd=AKAR):
    return subprocess.run([sys.executable, "-m", "cadangin", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          env=os.environ | {"PYTHONPATH": str(AKAR), "PYTHONUTF8": "1"} | env)
