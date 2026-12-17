# ATS — wieloagentowy system inwestycyjny

System analizy rynku i handlu akcjami/ETF oparty o 12 agentów AI (Claude) z **deterministycznym silnikiem ryzyka
w kodzie**, który egzekwuje limity niezależnie od modelu.

> ⚠️ **Domyślnie: PAPER TRADING (pieniądze wirtualne).** Handel rzeczywisty jest technicznie zablokowany
> w środowisku testowym. Jego włączenie wymaga zmiany konfiguracji serwera przez właściciela, kodu 2FA
> i frazy potwierdzającej. Wyniki historyczne nie gwarantują przyszłych. System nie jest doradztwem inwestycyjnym.

## Najważniejsze cechy

- **12 agentów** z własnymi `skills/<agent>/SKILL.md`: CIO, analitycy (fundamentalny, techniczny, wiadomości, sentyment, makro),
  Bull/Bear, Portfolio Manager, Risk Manager (weto), Execution, Auditor.
- **Proces 13 kroków.** HOLD jest domyślny, więc system nie wymusza transakcji. Zgodność agentów nie jest traktowana jako gwarancja.
- **Silnik ryzyka w kodzie:**
  - ponad 20 kontroli każdego zlecenia;
  - twarde zakazy: dźwignia, CFD, futures, opcje, short, krypto, wypłaty;
  - sufity limitów niezmienialne z panelu;
  - kill switch i automatyczne wstrzymanie.
- **4 tryby:** RESEARCH, PAPER, LIVE APPROVAL, LIVE AUTOMATIC (mandat zatwierdzany hashem i 2FA).
- **OMS:**
  - idempotentne zlecenia;
  - zapis przed wysyłką;
  - kontrolowane ponowienia;
  - stan niepewny powoduje wstrzymanie.
- **Panel po polsku** (jasny i ciemny, iPhone):
  - portfel w USD i PLN;
  - porównanie z S&P 500 i NASDAQ 100;
  - propozycje z opiniami agentów, zatwierdzanie i odrzucanie;
  - limity, kill switch, audyt, koszty.
- **Backtesty walk-forward** po kosztach: trend, momentum, mean reversion, value, growth, mieszana. Kryzysy, widok PLN, test przeuczenia.
- **Praca 24/7:**
  - harmonogram: raport przed sesją, cykl decyzyjny, monitoring, raporty dzienne, tygodniowe i miesięczne;
  - niezależny watchdog;
  - powiadomienia ntfy i Telegram.
- **Bezpieczeństwo:**
  - Docker secrets, 2FA, CSP;
  - dziennik audytowy z łańcuchem hashy;
  - ochrona przed prompt injection (agenci bez narzędzi).

## Dokumentacja

| Dokument | Zawartość |
|---|---|
| [docs/01-research-github.md](docs/01-research-github.md) | Przegląd projektów GitHub, licencje, aktywność, audyt bibliotek |
| [docs/02-porownanie-brokerow.md](docs/02-porownanie-brokerow.md) | Brokerzy dla rezydenta PL: koszty, FX, podatki, rekomendacja |
| [docs/03-architektura.md](docs/03-architektura.md) | Architektura, kontrole ryzyka, tryby, odporność na błędy |
| [docs/04-koszty.md](docs/04-koszty.md) | Miesięczne koszty: API, dane, VPS, prowizje |
| [docs/05-bezpieczenstwo.md](docs/05-bezpieczenstwo.md) | Sekrety, uprawnienia brokera, 2FA, prompt injection, lista kontrolna przed LIVE |
| [docs/06-backtest-raport.md](docs/06-backtest-raport.md) · [06a](docs/06a-interpretacja-backtestow.md) | Wyniki backtestów i ich interpretacja |
| [docs/07-plan-wdrozenia.md](docs/07-plan-wdrozenia.md) | Etapy, status, kolejne kroki, otwarte pytania |
| [docs/08-start-paper-trading.md](docs/08-start-paper-trading.md) | **Start paper tradingu na Alpaca: konto, klucze, uruchomienie** |
| [docs/09-serwer-z-telefonu.md](docs/09-serwer-z-telefonu.md) | **Serwer 24/7 obsługiwany z iPhone'a (Hetzner + Tailscale), kreator w panelu** |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | Kill switch, wstrzymania, restart, kopie, rotacja kluczy |

## Szybki start

### Podgląd panelu bez kluczy (dane syntetyczne)

```bash
make venv
make demo        # http://localhost:8000 — wcześniej: make secrets (hasło + 2FA)
```

Przy `make demo` zmienne sekretów ustaw w środowisku albo uruchom najpierw `make secrets`
i wyeksportuj `ATS_ADMIN_PASSWORD_HASH`, `ATS_ADMIN_TOTP_SECRET` i `ATS_SESSION_SECRET` z plików w `secrets/`.

### Docker (paper trading)

```bash
cp .env.example .env
make secrets                       # hasło + 2FA właściciela, hasło bazy, puste pliki na klucze
# uzupełnij secrets/alpaca_api_key, secrets/alpaca_api_secret (konto paper), opcjonalnie anthropic_api_key
docker compose up -d --build       # api, scheduler, watchdog, postgres
```

Panel nasłuchuje na `127.0.0.1:8000`. Dostęp zdalny tylko przez VPN (Tailscale/WireGuard) lub reverse proxy z TLS.
Za proxy z niestandardowym CA (np. firmowym): `docker build --secret id=pip_ca,src=ca.crt -t ats:latest .`.

### Testy i jakość

```bash
make test        # pytest
make lint        # ruff
make backtest    # regeneracja raportu backtestów (dane publiczne: FRED, Shiller, NBP)
```

## Struktura

```
config/        sufity limitów, mandat LIVE_AUTO, uniwersum instrumentów (tylko do odczytu w kontenerach)
skills/        SKILL.md 12 agentów + zasady wspólne
trading/       kod: risk/, execution/, brokers/, agents/, data/, backtest/, scheduler/, api/, audit/, notify/
web/           panel (HTML/CSS/JS bez zależności)
scripts/       create_admin, init_secrets, demo_seed, watchdog
tests/         testy silnika ryzyka, OMS, pipeline'u, backtestu
docs/          dokumentacja
```
