"""Konfiguracja aplikacji.

Sekrety (klucze API, hasła) są czytane WYŁĄCZNIE ze zmiennych środowiskowych
lub plików Docker secrets (/run/secrets/*). Nigdy nie są logowane ani
zapisywane w repozytorium. Patrz docs/05-bezpieczenstwo.md.
"""

from __future__ import annotations

import enum
import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Environment(str, enum.Enum):
    TEST = "test"  # środowisko testowe / paper — nigdy nie łączy się z rachunkiem rzeczywistym
    PROD = "prod"  # środowisko produkcyjne — jedyne, w którym technicznie możliwy jest handel realny


class TradingMode(str, enum.Enum):
    RESEARCH = "RESEARCH"
    PAPER = "PAPER"
    LIVE_APPROVAL = "LIVE_APPROVAL"
    LIVE_AUTO = "LIVE_AUTO"

    @property
    def is_live(self) -> bool:
        return self in (TradingMode.LIVE_APPROVAL, TradingMode.LIVE_AUTO)

    @property
    def label_pl(self) -> str:
        return {
            "RESEARCH": "Analiza (bez transakcji)",
            "PAPER": "Paper trading — pieniądze wirtualne",
            "LIVE_APPROVAL": "LIVE — pieniądze rzeczywiste, po zatwierdzeniu",
            "LIVE_AUTO": "LIVE — pieniądze rzeczywiste, automatycznie w mandacie",
        }[self.value]


def _secret_file(name: str) -> str | None:
    """Docker secrets: /run/secrets/<name> (pusty plik = brak sekretu)."""
    p = Path("/run/secrets") / name
    if p.is_file():
        return p.read_text().strip() or None
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATS_", env_file=None, extra="ignore")

    env: Environment = Environment.TEST
    database_url: str = f"sqlite:///{ROOT / 'var' / 'ats.db'}"
    risk_limits_file: Path = ROOT / "config" / "risk_limits.yaml"
    mandate_file: Path = ROOT / "config" / "mandate.yaml"
    universe_file: Path = ROOT / "config" / "universe.yaml"
    skills_dir: Path = ROOT / "skills"
    # Plik-flaga kill switcha — działa nawet przy awarii bazy danych.
    kill_switch_file: Path = ROOT / "var" / "KILL_SWITCH"

    # Bramka handlu rzeczywistego na poziomie serwera. Domyślnie wyłączona.
    # Włączenie wymaga zmiany konfiguracji serwera przez właściciela ORAZ
    # potwierdzenia 2FA w panelu. Agent AI nie ma dostępu do tej zmiennej.
    live_trading_enabled: bool = False

    broker: str = "paper"  # paper | alpaca | ibkr
    base_currency: str = "USD"  # waluta rachunku maklerskiego
    report_currency: str = "PLN"

    # LLM
    llm_enabled: bool = True
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"
    llm_max_tokens: int = 16000
    llm_monthly_budget_usd: float = 60.0
    # Data wygaśnięcia klucza Claude API (RRRR-MM-DD) — przypomnienie w raporcie dziennym na 14 dni przed.
    anthropic_key_expires: str = "2027-03-20"

    # Panel
    session_secret: SecretStr = SecretStr("")
    admin_username: str = "admin"
    admin_password_hash: str = ""  # argon2
    admin_totp_secret: SecretStr = SecretStr("")
    cookie_secure: bool = True
    allowed_origins: list[str] = Field(default_factory=list)

    # Powiadomienia
    ntfy_url: str = ""  # np. https://ntfy.sh/<losowy-temat> albo własny serwer
    telegram_chat_id: str = ""

    # Dane
    # Dane demonstracyjne (syntetyczne) — tylko do podglądu panelu bez kluczy API; zablokowane w PROD.
    demo_data: bool = False
    max_quote_age_seconds: int = 900
    data_dir: Path = ROOT / "var" / "data"
    # Sekrety zapisane przez kreator pierwszego uruchomienia w panelu (wolumen var/, pliki 600).
    secrets_dir: Path = ROOT / "var" / "secrets"

    def secret(self, name: str) -> str | None:
        """Sekret z /run/secrets (Docker secrets), z var/secrets (kreator w panelu) lub ze zmiennej środowiskowej."""
        local = self.secrets_dir / name.lower()
        from_local = local.read_text().strip() if local.is_file() else ""
        return _secret_file(name.lower()) or from_local or os.environ.get(name.upper()) or None

    def write_secret(self, name: str, value: str) -> None:
        """Zapisuje sekret do var/secrets (tylko kreator i formularze panelu chronione 2FA)."""
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.secrets_dir, 0o700)
        p = self.secrets_dir / name.lower()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(value)
        os.chmod(tmp, 0o600)
        tmp.replace(p)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.session_secret.get_secret_value():
        sec = s.secret("ATS_SESSION_SECRET")
        if sec:
            s.session_secret = SecretStr(sec)
    if not s.admin_totp_secret.get_secret_value():
        sec = s.secret("ATS_ADMIN_TOTP_SECRET")
        if sec:
            s.admin_totp_secret = SecretStr(sec)
    if not s.admin_password_hash:
        s.admin_password_hash = s.secret("ATS_ADMIN_PASSWORD_HASH") or ""
    if not s.ntfy_url:
        s.ntfy_url = s.secret("ATS_NTFY_URL") or ""
    # Twarda reguła: środowisko TEST nigdy nie dopuszcza handlu rzeczywistego.
    if s.env == Environment.TEST:
        s.live_trading_enabled = False
    if s.env == Environment.PROD and s.demo_data:
        raise RuntimeError("ATS_DEMO_DATA jest niedozwolone w środowisku produkcyjnym")
    (ROOT / "var").mkdir(exist_ok=True)
    return s
