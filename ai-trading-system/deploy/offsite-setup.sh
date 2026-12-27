#!/bin/bash
# Jednorazowa konfiguracja kopii poza serwerem (Hetzner Storage Box, SSH port 23).
# Użycie: bash deploy/offsite-setup.sh uXXXXXX@uXXXXXX.your-storagebox.de
# Tworzy: klucz SSH tylko do kopii, klucz szyfrujący kopie (AES-256) i plik konfiguracji.
set -euo pipefail
target="${1:?Podaj adres Storage Box, np. u123456@u123456.your-storagebox.de}"
[[ "$target" =~ ^u[0-9]+(-sub[0-9]+)?@u[0-9]+(-sub[0-9]+)?\.your-storagebox\.de$ ]] || { echo "Nieoczekiwany adres: $target"; exit 1; }
umask 077
mkdir -p /root/.ssh
[ -f /root/.ssh/ats_backup ] || ssh-keygen -t ed25519 -N "" -C "ats-backup" -f /root/.ssh/ats_backup >/dev/null
[ -f /root/.ats-backup-key ] || openssl rand -base64 48 > /root/.ats-backup-key
echo "OFFSITE_TARGET=$target" > /root/.ats-offsite
echo "1) Teraz wpisz hasło Storage Box (jednorazowo), żeby zainstalować klucz SSH:"
ssh -p 23 -o StrictHostKeyChecking=accept-new "$target" install-ssh-key < /root/.ssh/ats_backup.pub
ssh -p 23 -i /root/.ssh/ats_backup "$target" mkdir -p ats 2>/dev/null || true
echo
echo "2) ZAPISZ ten klucz szyfrujący w menedżerze haseł (bez niego kopii nie da się odczytać,"
echo "   a po utracie serwera jest to jedyna kopia klucza):"
echo
cat /root/.ats-backup-key
echo
echo "3) Sprawdź: bash /opt/agency-agents/ai-trading-system/deploy/backup.sh"
