#!/usr/bin/env python3
"""Uzupełnia katalog sekretów: losowe hasło bazy + puste pliki na klucze (do ręcznego wypełnienia).

Istniejących plików nie nadpisuje. Uprawnienia: katalog 750, pliki 640 z grupą 10001
(użytkownik `ats` w kontenerze — pliki Docker secrets w compose zachowują uprawnienia hosta).
Użycie: python scripts/init_secrets.py [--dir secrets]
"""

import argparse
import os
import secrets
import sys
from pathlib import Path

APP_GID = 10001  # grupa użytkownika `ats` w obrazie (Dockerfile)
# Puste pliki = wartość ustawiana później (dane logowania i klucze Alpaca — w kreatorze panelu).
OPTIONAL = ["ats_session_secret", "ats_admin_password_hash", "ats_admin_totp_secret", "anthropic_api_key", "alpaca_api_key", "alpaca_api_secret", "ats_sec_user_agent",
            "telegram_bot_token", "ibkr_username", "ibkr_password"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="secrets")
    d = Path(ap.parse_args().dir)
    d.mkdir(mode=0o700, exist_ok=True)
    pg = d / "postgres_password"
    if not pg.exists() or not pg.read_text().strip():
        pg.write_text(secrets.token_urlsafe(32))
    for name in OPTIONAL:
        (d / name).touch(exist_ok=True)
    if sys.platform == "darwin":
        # Docker Desktop (macOS) montuje pliki z uprawnieniami hosta, a grupa 10001 nie istnieje na Macu:
        # katalog 700 (tylko Ty), pliki 644 (czytelne dla procesu w kontenerze).
        os.chmod(d, 0o700)
        for p in d.iterdir():
            os.chmod(p, 0o644)
    else:
        _linux_perms(d)
    empty = [p.name for p in sorted(d.iterdir()) if not p.read_text().strip()]
    print(f"Sekrety w {d}/ gotowe. Puste (funkcje wyłączone do czasu uzupełnienia): {', '.join(empty) or 'brak'}")


def _linux_perms(d: Path) -> None:
    try:
        for p in [d, *d.iterdir()]:
            os.chown(p, -1, APP_GID)
            os.chmod(p, 0o750 if p.is_dir() else 0o640)
    except PermissionError:
        print(f"Uruchom jako root lub: sudo chgrp -R {APP_GID} {d} && sudo chmod 750 {d} && sudo chmod 640 {d}/*")


if __name__ == "__main__":
    main()
