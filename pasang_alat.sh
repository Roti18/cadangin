#!/usr/bin/env bash
# Pasang alat dump yang dibutuhkan isi $DATABASES saja (Ubuntu / runner GitHub Actions).
# Turso, D1, SQLite, dan Redis tidak butuh alat apa pun. mysqldump sudah ada di runner GitHub.
set -euo pipefail
butuh() { grep -qE "^[^#|]*\|($1)://" <<<"$(tr -d ' \t\r' <<<"${DATABASES:-}")"; }

if butuh 'postgres|postgresql'; then
  # pg_dump menolak server yang lebih baru darinya, jadi pakai versi terakhir dari repo resmi PostgreSQL.
  sudo apt-get install -yqq postgresql-common >/dev/null
  sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y >/dev/null
  sudo apt-get install -yqq postgresql-client >/dev/null
  # /usr/bin/pg_dump hanya pembungkus yang bisa memilih versi lama, jadi versi terbaru ditaruh di depan PATH.
  bin=$(ls -d /usr/lib/postgresql/*/bin | sort -V | tail -n 1)
  echo "$bin" >>"${GITHUB_PATH:-/dev/null}"
  "$bin/pg_dump" --version
fi

if butuh 'mysql|mariadb' && ! command -v mysqldump >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -yqq mysql-client >/dev/null
fi

if butuh 'mongodb|mongodb\+srv'; then
  deb=$(mktemp --suffix=.deb)
  curl -fsSL --retry 3 -o "$deb" https://fastdl.mongodb.org/tools/db/mongodb-database-tools-ubuntu2404-x86_64-100.20.1.deb
  echo "96a9c32b5ea4492a2533151f420e41d5b762559951a1ec916eb3a72886734021  $deb" | sha256sum -c --quiet
  sudo apt-get install -yqq "$deb" >/dev/null
  mongodump --version | head -n 1
fi
