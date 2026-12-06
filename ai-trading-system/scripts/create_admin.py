#!/usr/bin/env python3
"""Tworzy dane logowania właściciela: hash hasła (argon2) + sekret TOTP (2FA) + sekret sesji.

Wynik zapisuje do katalogu sekretów (domyślnie ./secrets, uprawnienia 600) — NIE do repozytorium.
Użycie: python scripts/create_admin.py [--dir secrets]
"""

import argparse
import getpass
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pyotp  # noqa: E402

from trading.api.auth import hash_password  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="secrets")
    ap.add_argument("--user", default="admin")
    a = ap.parse_args()
    d = Path(a.dir)
    d.mkdir(mode=0o700, exist_ok=True)
    pw = getpass.getpass("Nowe hasło (min. 14 znaków): ")
    if len(pw) < 14 or pw != getpass.getpass("Powtórz hasło: "):
        sys.exit("Hasło za krótkie lub niezgodne.")
    totp = pyotp.random_base32()
    files = {"ats_admin_password_hash": hash_password(pw), "ats_admin_totp_secret": totp,
             "ats_session_secret": secrets.token_urlsafe(48)}
    for name, val in files.items():
        p = d / name
        p.write_text(val)
        os.chmod(p, 0o600)
    uri = pyotp.TOTP(totp).provisioning_uri(name=a.user, issuer_name="ATS")
    print(f"Zapisano sekrety w {d}/ (uprawnienia 600).")
    print("Dodaj konto 2FA w aplikacji (np. Apple Passwords, 1Password, Authy) — wpisz klucz ręcznie:")
    print(f"  klucz: {totp}\n  URI:   {uri}")
    print("Po dodaniu wyczyść historię terminala. Klucz nie jest przechowywany nigdzie poza katalogiem sekretów.")


if __name__ == "__main__":
    main()
