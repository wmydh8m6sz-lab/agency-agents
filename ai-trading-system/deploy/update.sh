#!/bin/bash
# Aktualizacja do najnowszej wersji z gałęzi (uruchamiana ręcznie przez właściciela, np. przez Tailscale SSH).
# Harmonogram przy starcie wykonuje rekonsyliację zleceń; dane i sekrety (wolumeny) zostają.
set -euo pipefail
cd /opt/agency-agents/ai-trading-system
git fetch --depth 20 origin
git log --oneline HEAD..FETCH_HEAD   # przegląd zmian przed wdrożeniem
git merge --ff-only FETCH_HEAD
docker compose up -d --build
docker compose ps
