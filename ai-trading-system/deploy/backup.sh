#!/bin/bash
# Codzienna kopia bazy danych (Postgres) na dysku serwera. Instalowana przez update.sh w /etc/cron.d.
# Kopia zawiera historię decyzji, zleceń i dziennik audytowy — NIE zawiera kluczy API (są w docker secrets).
# Przechowywanie: 14 ostatnich dni, katalog dostępny tylko dla roota.
set -euo pipefail
APP=/opt/agency-agents/ai-trading-system
DEST=/opt/ats-backups
KEEP_DAYS=14
umask 077
fail() {
  url=$(grep -E '^ATS_NTFY_URL=' "$APP/.env" 2>/dev/null | cut -d= -f2- || true)
  [ -n "$url" ] && curl -s -m 20 -H "Title: Kopia zapasowa bazy NIEUDANA" -H "Priority: high" \
      -d "$1 $(date -u)" "$url" >/dev/null || true
  echo "BLAD kopii: $1" >&2
  exit 1
}
mkdir -p "$DEST"
cd "$APP"
f="$DEST/ats-$(date -u +%Y%m%d-%H%M).sql.gz"
if docker compose exec -T postgres pg_dump -U ats --no-owner ats | gzip -9 > "$f.part" \
   && [ "$(gzip -dc "$f.part" | head -c 100000 | grep -c 'PostgreSQL database dump')" -ge 1 ]; then
  mv "$f.part" "$f"
  find "$DEST" -name 'ats-*.sql.gz' -mtime +"$KEEP_DAYS" -delete
  echo "OK $f $(du -h "$f" | cut -f1)"
  # Kopia poza serwerem (opcjonalna, po deploy/offsite-setup.sh): szyfrowanie AES-256 przed wysłaniem,
  # zdalny katalog odzwierciedla lokalne zaszyfrowane kopie z ostatnich 14 dni.
  if [ -f /root/.ats-offsite ] && [ -f /root/.ats-backup-key ]; then
    . /root/.ats-offsite
    mkdir -p "$DEST/offsite"
    openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass file:/root/.ats-backup-key \
      -in "$f" -out "$DEST/offsite/$(basename "$f").enc"
    find "$DEST/offsite" -name '*.enc' -mtime +"$KEEP_DAYS" -delete
    if rsync -a --delete -e "ssh -p 23 -i /root/.ssh/ats_backup -o BatchMode=yes" "$DEST/offsite/" "$OFFSITE_TARGET:ats/"; then
      echo "OK offsite $OFFSITE_TARGET"
    else
      fail "wysyłka kopii poza serwer nie powiodła się"
    fi
  fi
else
  rm -f "$f.part"
  fail "pg_dump nie powiodl sie"
fi
