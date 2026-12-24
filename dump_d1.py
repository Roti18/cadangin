"""Export satu DB Cloudflare D1 ke file SQL.  D1_TOKEN=... python3 dump_d1.py d1://ACCOUNT_ID/DATABASE_ID dump.sql"""
import json
import os
import re
import sys
import time
import urllib.request

API = os.environ.get("CLOUDFLARE_API", "https://api.cloudflare.com/client/v4")
DEADLINE = time.monotonic() + 600


def export(account, database, token):
    # D1 membatalkan export yang berhenti ditanya, jadi ditanya terus sampai selesai.
    bookmark = None
    while time.monotonic() < DEADLINE:
        body = {"output_format": "polling"} | ({"current_bookmark": bookmark} if bookmark else {})
        req = urllib.request.Request(f"{API}/accounts/{account}/d1/database/{database}/export", json.dumps(body).encode(),
                                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as res:
            result = json.load(res)["result"]
        if result.get("status") == "complete":
            return result["result"]["signed_url"]
        if result.get("status") == "error" or not result.get("success"):
            sys.exit(f"export D1 gagal: {result.get('error')}")
        bookmark = result.get("at_bookmark")
        time.sleep(1)
    sys.exit("export D1 kelamaan")


if __name__ == "__main__":
    ids = re.fullmatch(r"d1://([0-9a-f]{32})/([0-9a-f-]{36})", sys.argv[1])
    if not ids:
        sys.exit("alamat D1 harus d1://ACCOUNT_ID/DATABASE_ID")
    # signed_url sudah berisi izinnya sendiri: tokennya jangan ikut dikirim.
    with urllib.request.urlopen(export(*ids.groups(), os.environ["D1_TOKEN"]), timeout=600) as res:
        sql = res.read()  # gagal sendiri kalau unduhannya terpotong
    if b"CREATE TABLE" not in sql:
        sys.exit("dump kosong")
    with open(sys.argv[2], "wb") as f:
        f.write(sql)
