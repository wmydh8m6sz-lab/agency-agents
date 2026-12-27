#!/bin/bash
# Aktualizacja do najnowszej wersji z gałęzi (uruchamiana ręcznie przez właściciela, np. przez Tailscale SSH).
# Harmonogram przy starcie wykonuje rekonsyliację zleceń; dane i sekrety (wolumeny) zostają.
set -euo pipefail
cd /opt/agency-agents/ai-trading-system
git fetch --depth 20 origin
git log --oneline HEAD..FETCH_HEAD   # przegląd zmian przed wdrożeniem
git merge --ff-only FETCH_HEAD
docker compose up -d --build
# Codzienna kopia bazy o 23:15 UTC (po raporcie dziennym), 14 dni wstecz w /opt/ats-backups.
cron=/etc/cron.d/ats-backup
want="15 23 * * * root /opt/agency-agents/ai-trading-system/deploy/backup.sh >> /var/log/ats-backup.log 2>&1"
if [ "$(cat "$cron" 2>/dev/null)" != "$want" ]; then echo "$want" > "$cron"; chmod 644 "$cron"; echo "Zainstalowano kopię zapasową: $cron"; fi
docker compose ps
