#!/bin/bash
# Instalacja ATS na świeżym serwerze Ubuntu 24.04 (np. Hetzner CX22), uruchamiana z cloud-init.
# Wymaga zmiennej TS_AUTHKEY (jednorazowy klucz Tailscale). Panel będzie dostępny WYŁĄCZNIE
# w Twojej prywatnej sieci Tailscale: https://ats.<twoja-sieć>.ts.net — publiczne porty zamknięte.
# Log: /var/log/ats-bootstrap.log
set -euo pipefail
exec >>/var/log/ats-bootstrap.log 2>&1
echo "== start $(date -u +%FT%TZ)"

REPO=https://github.com/wmydh8m6sz-lab/agency-agents.git
BRANCH=claude/autonomous-ai-trading-system-sqhoz2
DIR=/opt/agency-agents
: "${TS_AUTHKEY:?brak TS_AUTHKEY}"
export DEBIAN_FRONTEND=noninteractive

apt-get update -y
apt-get install -y git ufw ca-certificates curl python3 unattended-upgrades

# 1. Zapora: nic z internetu; ruch przychodzący tylko przez Tailscale (także SSH).
ufw default deny incoming
ufw default allow outgoing
ufw allow in on tailscale0
ufw allow 41641/udp   # bezpośrednie połączenia Tailscale (szybsze; bez tego działa przez przekaźnik)
ufw --force enable

# 2. Docker i Tailscale z oficjalnych repozytoriów producentów.
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
tailscale up --auth-key="$TS_AUTHKEY" --hostname=ats --ssh
unset TS_AUTHKEY

# 3. Kod i konfiguracja (domyślnie: TEST + PAPER + Alpaca, AI wyłączone).
[ -d "$DIR" ] || git clone --depth 20 -b "$BRANCH" "$REPO" "$DIR"
cd "$DIR/ai-trading-system"
[ -f .env ] || cp .env.example .env
python3 scripts/init_secrets.py --dir secrets

# 4. Start usług (api, scheduler, watchdog, postgres) — restartują się same po awarii i restarcie serwera.
docker compose up -d --build

# 5. HTTPS w sieci Tailscale (certyfikat *.ts.net). Wymaga włączenia „HTTPS Certificates”
#    w panelu Tailscale (DNS) — ponawiamy do ok. 30 min, gdyby jeszcze nie było włączone.
for _ in $(seq 1 90); do
  if tailscale serve --bg 8000; then break; fi
  sleep 20
done
tailscale serve status || true
echo "== gotowe $(date -u +%FT%TZ)"
