#!/usr/bin/env bash
# Dump semua DB Turso dan Cloudflare D1 di $DATABASES -> gzip -> enkripsi -> kirim ke Telegram.
# Format DATABASES, satu baris per DB:  nama|libsql://host|token  atau  nama|d1://ACCOUNT_ID/DATABASE_ID|token
set -uo pipefail

: "${DATABASES:?belum diisi}" "${BACKUP_PASSWORD:?belum diisi}"
: "${TELEGRAM_BOT_TOKEN:?belum diisi}" "${TELEGRAM_CHAT_ID:?belum diisi}"
api="${TELEGRAM_API:-https://api.telegram.org}/bot$TELEGRAM_BOT_TOKEN"
max_bytes="${MAX_BYTES:-50000000}" # batas sendDocument Bot API

root=$(cd "$(dirname "$0")" && pwd)
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit 1
today=$(TZ=WIB-7 date +%F)

backup_one() { # nama url token; kalau gagal, alasannya di $reason
  local name=$1 url=${2/#libsql:/https:} token=$3 file="$1_$today.sql.gz.gpg" restorable=1
  url=${url%%\?*}
  url=${url%/}

  [[ $name =~ ^[A-Za-z0-9_-]+$ && -n $url && -n $token ]] ||
    { reason="format baris salah"; return 1; }

  if [[ $url == d1://* ]]; then
    D1_TOKEN=$token "${PYTHON:-python3}" "$root/dump_d1.py" "$url" dump.sql || { reason="dump gagal"; return 1; }
  else
    curl -fsS --retry 3 --retry-all-errors --max-time 600 -H "Authorization: Bearer $token" \
      -o dump.sql "$url/dump" || { reason="dump gagal"; return 1; }

    # Dump Turso yang utuh selalu ditutup COMMIT; tanpa itu berarti terpotong.
    [[ $(tail -n 1 dump.sql) == "COMMIT;" ]] || { reason="dump terpotong"; return 1; }
  fi

  # Gagal tes restore tetap dikirim: backup yang perlu diperbaiki lebih baik daripada tidak ada.
  "${PYTHON:-python3}" "$root/cek_dump.py" dump.sql || restorable=0

  gzip -9c dump.sql | gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 3 \
    --symmetric --cipher-algo AES256 -o "$file" 3<<<"$BACKUP_PASSWORD" ||
    { reason="enkripsi gagal"; return 1; }

  # ponytail: >50 MB dianggap gagal; pecah pakai `split` kalau DB sudah sebesar itu.
  (($(wc -c <"$file") <= max_bytes)) || { reason="file lebih dari 50 MB"; return 1; }

  curl -fsS --retry 3 --retry-all-errors --max-time 600 -o /dev/null --form-string "chat_id=$TELEGRAM_CHAT_ID" \
    -F "document=@$file" "$api/sendDocument" || { reason="kirim ke Telegram gagal"; return 1; }

  ((restorable)) || { reason="terkirim, tapi gagal tes restore"; return 1; }
}

total=0 ok=0 failed=""
while IFS='|' read -r name url token; do
  [[ -z $name || $name == \#* ]] && continue
  total=$((total + 1))
  if backup_one "$name" "$url" "$token"; then
    ok=$((ok + 1))
    echo "OK    $name"
  else
    failed+=$'\n'"- $name: $reason"
    echo "GAGAL $name: $reason"
  fi
  rm -f -- dump.sql ./*.gpg
done <<<"$(tr -d ' \t\r' <<<"$DATABASES")"

icon="✅"
((total > 0 && ok == total)) || icon="❌"
curl -fsS --retry 3 --retry-all-errors --max-time 60 -o /dev/null --form-string "chat_id=$TELEGRAM_CHAT_ID" \
  --form-string "text=$icon Backup $today: $ok/$total berhasil$failed" "$api/sendMessage" || exit 1
[[ $icon == "✅" ]]
