# Runbook — procedury operacyjne

## Awaryjne zatrzymanie (KILL SWITCH)

Wybierz najszybszą dostępną drogę:
1. **Panel:** czerwony przycisk **STOP** → potwierdź. Blokuje nowe zlecenia i anuluje oczekujące zlecenia kupna.
   Zlecenia ochronne (stop-loss) zostają.
2. **Serwer** (gdy panel nie działa): `make kill` albo
   `docker compose exec api python -c "from trading.config import get_settings as g; g().kill_switch_file.write_text('manual')"`.
   Plik-flaga działa nawet przy awarii bazy danych.
3. **U brokera** (ostateczność): aplikacja IBKR lub Alpaca, gdzie ręcznie anulujesz zlecenia i ewentualnie zamkniesz pozycje.
   W IBKR możesz też wyłączyć API: Account Settings → API.

Zwolnienie: panel → **Tryb pracy** → kod 2FA → „Zwolnij kill switch”. Plik-flagę usuwasz ręcznie na serwerze
(`docker compose exec api rm /app/var/KILL_SWITCH`) po wyjaśnieniu przyczyny.

## Handel wstrzymany automatycznie

Przyczyny (zakładka **Tryb pracy** → „Wstrzymanie”):

| Przyczyna | Działanie |
|---|---|
| Przekroczony limit straty lub obsunięcia | Przeanalizuj pozycje. Wznowienie wymaga kodu 2FA. Rozważ zaostrzenie limitów. |
| Nieaktualne dane rynkowe | Sprawdź dostawcę danych (klucz Alpaca, status API). Wznów po przywróceniu notowań. |
| Zlecenia `UNKNOWN` lub `SUBMITTING` po restarcie | Porównaj zlecenia w panelu z kontem u brokera. Status zostanie zsynchronizowany przy następnym monitoringu. Wznów dopiero po zgodności. |
| Brak heartbeatu (watchdog) | `docker compose ps`, `docker compose logs scheduler`. Uruchom ponownie: `docker compose restart scheduler`. |
| Błąd monitoringu | `docker compose logs scheduler`. Szczegóły w tabeli `job_runs`. |

## Restart i aktualizacja

```bash
git pull                        # po przeglądzie zmian
make test && make lint
docker compose up -d --build    # harmonogram przy starcie wykona rekonsyliację zleceń
docker compose logs -f --tail=50 scheduler
```

## Kopie zapasowe

```bash
docker compose exec -T postgres pg_dump -U ats ats | gzip > backup-$(date +%F).sql.gz
docker compose cp api:/app/var/audit.jsonl audit-$(date +%F).jsonl
```

Przechowuj je zaszyfrowane (np. `age` lub `gpg`) poza serwerem.

## Rotacja kluczy

1. Wygeneruj nowy klucz u dostawcy (Alpaca, Anthropic) albo zmień hasło użytkownika API w IBKR.
2. Nadpisz plik w `secrets/`, a następnie `docker compose up -d --force-recreate api scheduler watchdog`.
3. Unieważnij stary klucz u dostawcy.
4. Podejrzenie wycieku: **najpierw kill switch**, potem rotacja, potem przegląd dziennika audytowego.

## Zmiana limitów

- **Zaostrzenie:** panel → Ryzyko i limity. Działa natychmiast.
- **Poluzowanie w granicach sufitu:** panel z kodem 2FA. W trybie LIVE obowiązuje 24 h karencji.
- **Zmiana sufitu:** wyłącznie edycja `config/risk_limits.yaml` na serwerze (montowany tylko do odczytu w kontenerach),
  potem `docker compose restart api scheduler`. Odnotuj zmianę (data i powód) — plik jest poza kontrolą aplikacji.

## Nowe hasło lub 2FA właściciela

```bash
make secrets      # nowy hash hasła i sekret TOTP; dodaj wypisany URI otpauth:// do aplikacji 2FA
docker compose up -d --force-recreate api
```
