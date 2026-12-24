"""Export Redis/Valkey lewat SCAN + DUMP.

Dipilih daripada `redis-cli --rdb` karena layanan managed umumnya memblokir perintah replikasi.
Hasilnya deretan perintah RESTORE yang bisa langsung dimasukkan ke `redis-cli --pipe`.
"""
import re
import socket
import ssl
import time
from urllib.parse import unquote, urlsplit

from .util import Gagal


def encode(*args):
    args = [a if isinstance(a, bytes) else str(a).encode() for a in args]
    return b"*%d\r\n" % len(args) + b"".join(b"$%d\r\n%s\r\n" % (len(a), a) for a in args)


def baca(f):
    baris = f.readline()
    if not baris.endswith(b"\r\n"):
        raise Gagal("koneksi Redis putus")
    jenis, isi = baris[:1], baris[1:-2]
    if jenis == b"+":
        return isi
    if jenis == b"-":
        return Gagal("Redis menolak perintah", isi.decode(errors="replace"))
    if jenis == b":":
        return int(isi)
    if jenis == b"$":
        if isi == b"-1":
            return None
        data = f.read(int(isi) + 2)
        if len(data) != int(isi) + 2:
            raise Gagal("koneksi Redis putus")
        return data[:-2]
    if jenis == b"*":
        return [baca(f) for _ in range(int(isi))]
    raise Gagal("jawaban Redis tidak dikenal")


class Koneksi:
    def __init__(self, url):
        u = urlsplit(url)
        self.sock = socket.create_connection((u.hostname, u.port or 6379), timeout=60)
        if u.scheme in ("rediss", "valkeys"):
            self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=u.hostname)
        self.f = self.sock.makefile("rb")
        if u.password:
            self.satu("AUTH", *([unquote(u.username)] if u.username else []), unquote(u.password))

    def banyak(self, perintah):
        self.sock.sendall(b"".join(encode(*p) for p in perintah))
        jawaban = [baca(self.f) for _ in perintah]
        for j in jawaban:
            if isinstance(j, Gagal):
                raise j
        return jawaban

    def satu(self, *perintah):
        return self.banyak([perintah])[0]

    def tutup(self):
        self.f.close()
        self.sock.close()


def dump(url, out):
    r = Koneksi(url)
    try:
        info = r.satu("INFO").decode(errors="replace")
        if "cluster_enabled:1" in info:  # SCAN hanya melihat satu node, hasilnya diam-diam tidak lengkap
            raise Gagal("Redis Cluster belum didukung")
        pilihan = urlsplit(url).path.strip("/")
        nomor = [pilihan] if pilihan else re.findall(r"^db(\d+):", info, re.M) or ["0"]
        with open(out, "wb") as f:
            for db in nomor:
                if db != "0":
                    r.satu("SELECT", db)
                f.write(encode("SELECT", db))
                kursor = None
                while kursor != b"0":
                    kursor, kunci = r.satu("SCAN", kursor or "0", "COUNT", 200)
                    isi = r.banyak([p for k in kunci for p in (("PTTL", k), ("DUMP", k))])
                    kini = int(time.time() * 1000)
                    for k, ttl, data in zip(kunci, isi[::2], isi[1::2]):
                        if data is None:  # kedaluwarsa di antara SCAN dan DUMP
                            continue
                        # ABSTTL: waktu kedaluwarsa tetap yang asli, bukan dihitung ulang saat restore.
                        umur = (kini + ttl, data, "REPLACE", "ABSTTL") if ttl > 0 else (0, data, "REPLACE")
                        f.write(encode("RESTORE", k, *umur))
    finally:
        r.tutup()


def cek(path):
    with open(path, "rb") as f:
        while f.peek(1):
            perintah = baca(f)
            if not isinstance(perintah, list) or perintah[0] not in (b"SELECT", b"RESTORE"):
                raise Gagal("isi dump Redis rusak")
