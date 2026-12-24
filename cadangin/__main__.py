"""python -m cadangin            backup semua DB di $DATABASES ke Telegram
python -m cadangin buka FILE   buka kunci file backup (semua potongannya sekaligus), lalu cek isinya"""
import getpass
import glob
import gzip
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .engines import ENGINES, rahasia, url_sah
from .util import Gagal, cari_alat, http_request

MAX_BYTES = int(os.environ.get("MAX_BYTES", 49_000_000))  # sendDocument Bot API menolak di atas 50 MB
GPG = ["--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", "0"]


def gpg(args, password, sumber, tujuan):
    """Baris pertama stdin = password, sisanya data. Password tidak pernah muncul di argumen."""
    p = subprocess.Popen([cari_alat("gpg"), *GPG, *args], stdin=subprocess.PIPE, stdout=tujuan, stderr=subprocess.PIPE)
    try:
        with p.stdin:
            p.stdin.write(password.split("\n")[0].encode() + b"\n")
            sumber(p.stdin)
    except OSError:
        pass  # gpg berhenti duluan; sebabnya ada di stderr
    galat = p.stderr.read().decode(errors="replace").strip()
    p.stderr.close()
    if p.wait():
        raise Gagal("gpg gagal", galat)


def kunci(dump, tujuan, password):
    def isi(stdin):
        with open(dump, "rb") as f, gzip.GzipFile(fileobj=stdin, mode="wb", filename="", compresslevel=6) as gz:
            shutil.copyfileobj(f, gz)
    with open(tujuan, "wb") as f:
        gpg(["--symmetric", "--cipher-algo", "AES256", "-z", "0"], password, isi, f)


def telegram(metode, **kolom):
    """Nilai (nama_file, bytes) dikirim sebagai file."""
    api = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
    batas, badan = uuid.uuid4().hex, b""
    for nama, nilai in ({"chat_id": os.environ["TELEGRAM_CHAT_ID"]} | kolom).items():
        file = f'; filename="{nilai[0]}"' if isinstance(nilai, tuple) else ""
        isi = nilai[1] if file else nilai.encode()
        badan += f'--{batas}\r\nContent-Disposition: form-data; name="{nama}"{file}\r\n\r\n'.encode() + isi + b"\r\n"
    http_request(f"{api}/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{metode}", badan + f"--{batas}--\r\n".encode(),
                 {"Content-Type": f"multipart/form-data; boundary={batas}"})


def kirim(path):
    jumlah = -(-path.stat().st_size // MAX_BYTES)
    with open(path, "rb") as f:
        for i in range(1, jumlah + 1):
            nama = path.name if jumlah == 1 else f"{path.name}.{i:03}"
            telegram("sendDocument", document=(nama, f.read(MAX_BYTES)), **({"caption": f"{i}/{jumlah}"} if jumlah > 1 else {}))


def backup_satu(nama, url, token, tanggal, kerja):
    engine = ENGINES.get(url.partition("://")[0].lower())
    if not re.fullmatch(r"[A-Za-z0-9_-]+", nama) or not url:
        raise Gagal("format baris salah")
    if not engine:
        raise Gagal("jenis database tidak dikenal")
    if engine.pakai_token != bool(token):
        raise Gagal("format baris salah")
    if not url.startswith("sqlite:") and not url_sah(url):
        raise Gagal("URL tidak valid, karakter khusus di password harus di-encode")

    dump, file = kerja / "dump", kerja / f"{nama}_{tanggal}.{engine.ekstensi}.gz.gpg"
    try:
        engine.dump(url, token, dump)
    except Gagal as e:
        raise Gagal(e.alasan if e.alasan.startswith("dump") else f"dump gagal ({e.alasan})", e.detail) from None

    # Gagal tes restore tetap dikirim: backup yang perlu diperbaiki lebih baik daripada tidak ada.
    rusak = None
    try:
        engine.cek(dump)
    except Exception as e:
        rusak = Gagal("terkirim, tapi gagal tes restore", getattr(e, "detail", "") or str(e))

    kunci(dump, file, os.environ["BACKUP_PASSWORD"])
    dump.unlink()
    try:
        kirim(file)
    except Gagal as e:
        raise Gagal(f"kirim ke Telegram gagal ({e.alasan})", e.detail) from None
    if rusak:
        raise rusak


def backup():
    for nama in ("DATABASES", "BACKUP_PASSWORD", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        if not os.environ.get(nama):
            sys.exit(f"{nama} belum diisi")
    tanggal = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")  # WIB
    total, laporan = 0, []
    for baris in re.sub(r"[ \t\r]", "", os.environ["DATABASES"]).split("\n"):
        if not baris or baris.startswith("#"):
            continue
        total += 1
        nama, url, token = (baris.split("|", 2) + ["", ""])[:3]
        try:
            with tempfile.TemporaryDirectory() as kerja:
                backup_satu(nama, url, token, tanggal, Path(kerja))
            print(f"OK    {nama}", flush=True)
            continue
        except Gagal as e:
            alasan, detail = e.alasan, e.detail
        except Exception as e:  # satu DB yang aneh tidak boleh menggagalkan DB lainnya
            alasan, detail = f"galat tak terduga ({type(e).__name__})", str(e)
        for r in rahasia(url, token):
            detail = detail.replace(r, "***")
        print(f"GAGAL {nama}: {alasan}", flush=True)
        laporan.append(f"\n- {nama}: {alasan}" + (f"\n  {detail[-300:]}" if detail else ""))

    ok = total - len(laporan)
    beres = total > 0 and ok == total
    pesan = f"{'✅' if beres else '❌'} Backup {tanggal}: {ok}/{total} berhasil" + "".join(laporan)
    try:
        telegram("sendMessage", text=pesan[:4000])
    except Gagal as e:
        sys.exit(f"laporan ke Telegram gagal: {e.alasan}")
    return 0 if beres else 1


def buka(pola):
    potongan = sorted({f for p in pola for f in glob.glob(p) or [p]})
    if not potongan:
        sys.exit(__doc__)
    asal = re.fullmatch(r"(.+)\.gz\.gpg(\.\d{3})?", potongan[0])
    if not asal or any(re.sub(r"\.\d{3}$", "", p) != f"{asal[1]}.gz.gpg" for p in potongan):
        sys.exit("beri satu file .gz.gpg, atau semua potongan (.001, .002, ...) dari backup yang sama")
    if os.path.exists(asal[1]):
        sys.exit(f"{asal[1]} sudah ada")
    password = os.environ.get("BACKUP_PASSWORD") or getpass.getpass("BACKUP_PASSWORD: ")

    def isi(stdin):
        for p in potongan:
            with open(p, "rb") as f:
                shutil.copyfileobj(f, stdin)
    with tempfile.TemporaryFile() as gz:
        gpg(["-d"], password, isi, gz)
        gz.seek(0)
        with open(asal[1], "xb") as f:
            shutil.copyfileobj(gzip.GzipFile(fileobj=gz), f)
    print(f"terbuka: {asal[1]}")
    for ekstensi, cek in {e.ekstensi: e.cek for e in ENGINES.values()}.items():
        if re.search(rf"_\d{{4}}-\d\d-\d\d\.{re.escape(ekstensi)}$", asal[1]):
            try:
                cek(asal[1])
            except Exception as e:
                raise Gagal("cek isi: GAGAL, filenya tetap disimpan", getattr(e, "detail", "") or str(e)) from None
            print("cek isi: lolos")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if len(sys.argv) == 1:
            sys.exit(backup())
        if sys.argv[1] == "buka":
            sys.exit(buka(sys.argv[2:]))
        sys.exit(__doc__)
    except Gagal as e:
        sys.exit(f"{e.alasan}\n{e.detail}".strip())
