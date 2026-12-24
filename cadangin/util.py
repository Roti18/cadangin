"""Yang dipakai bersama: galat, HTTP dengan coba ulang, dan menjalankan alat dump."""
import http.client
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request


class Gagal(Exception):
    """`alasan` boleh muncul di log publik. `detail` bisa memuat nama host, jadi hanya dikirim ke Telegram."""

    def __init__(self, alasan, detail=""):
        super().__init__(alasan)
        self.alasan, self.detail = alasan, detail


def http_request(url, data=None, headers={}, token=None, out=None, timeout=600):
    """Kembalikan isi jawaban, atau tulis ke file `out`."""
    if isinstance(data, dict):
        data, headers = json.dumps(data).encode(), {"Content-Type": "application/json"} | headers
    for percobaan in range(4):
        req = urllib.request.Request(url, data, headers)
        if token:  # "unredirected": token tidak ikut terkirim kalau server mengalihkan ke host lain
            req.add_unredirected_header("Authorization", f"Bearer {token}")
        jeda = 2 ** percobaan
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                if out is None:
                    return res.read()
                with open(out, "wb") as f:
                    shutil.copyfileobj(res, f)
                    # copyfileobj diam saja kalau koneksi putus di tengah, jadi ukurannya dicocokkan sendiri.
                    if res.headers["Content-Length"] not in (None, str(f.tell())):
                        raise ConnectionError("unduhan terpotong")
                return None
        except urllib.error.HTTPError as e:
            galat = Gagal(f"HTTP {e.code}", e.read(300).decode(errors="replace"))
            if e.code != 429 and e.code < 500:
                raise galat from None
            if (e.headers["Retry-After"] or "").isdigit():
                jeda = min(int(e.headers["Retry-After"]), 60)
        except (OSError, http.client.HTTPException) as e:
            galat = Gagal("koneksi gagal", str(e))
        if percobaan < 3:
            time.sleep(jeda)
    raise galat


def cari_alat(nama):
    path = shutil.which(nama)
    if not path:
        raise Gagal(f"{nama} belum terpasang")
    return path


def jalankan(nama, *args, env={}, timeout=1800):
    try:
        hasil = subprocess.run([cari_alat(nama), *map(str, args)], env=os.environ | env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Gagal(f"{nama} kelamaan") from None
    if hasil.returncode:
        raise Gagal(f"{nama} gagal", hasil.stderr.decode(errors="replace").strip()[-600:])
