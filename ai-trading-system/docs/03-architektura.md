# 03. Architektura systemu

## 1. Zasada naczelna

> **AI doradza, kod decyduje o tym, co wolno.**

Modele językowe (agenci) produkują wyłącznie **ustrukturyzowane opinie** (JSON wg schematu Pydantic).
Nie mają narzędzi, dostępu do brokera, bazy ani konfiguracji. Każde zlecenie przechodzi przez
deterministyczny **silnik ryzyka** i **OMS** (Order Management System) w kodzie Pythona.
Tych zabezpieczeń żaden agent nie może zmienić ani pominąć.

```
                 ┌──────────────────────────── dane niezaufane ────────────────────────────┐
                 │  wiadomości, opisy spółek → sanitizacja + <untrusted_data> + detekcja    │
                 ▼                                                                          │
 Dane (kod) ─► Agenci analityczni (LLM, bez narzędzi) ─► Bull/Bear ─► Risk Manager (weto)  │
 FRED, SEC,      fundamental · technical · news ·                     ▲                     │
 NBP, Alpaca     sentiment · macro                                    │                     │
                                                                      │                     │
               Silnik ryzyka (KOD, twarde limity) ────────────────────┘                     │
                         │                                                                  │
                         ▼                                                                  │
               Portfolio Manager (może tylko ZMNIEJSZYĆ rozmiar) ─► CIO (decyzja/HOLD)      │
                         │                                                                  │
                         ▼                                                                  │
               Bramka trybu: RESEARCH │ PAPER │ LIVE_APPROVAL (2FA) │ LIVE_AUTO (mandat)    │
                         │                                                                  │
                         ▼                                                                  │
               Silnik ryzyka — PONOWNA kontrola tuż przed wysłaniem (świeże notowanie)      │
                         │                                                                  │
                         ▼                                                                  │
               OMS: idempotentny client_order_id, zapis „SUBMITTING” przed wysyłką,         │
                    ograniczone ponowienia, status UNKNOWN ⇒ wstrzymanie handlu             │
                         │                                                                  │
                         ▼                                                                  │
               Broker: Paper (wbudowany) │ Alpaca (paper) │ IBKR (IB Gateway)               │
                                                                                            │
 Dziennik audytowy (łańcuch hashy SHA-256) ◄── każdy etap ──────────────────────────────────┘
```

## 2. Komponenty

| Moduł | Odpowiedzialność |
|---|---|
| `trading/config.py` | Konfiguracja (`ATS_*`) i sekrety (`/run/secrets`). `ATS_ENV=test` wymusza `live_trading_enabled=False`. |
| `trading/risk/limits.py` | `HARD_PROHIBITIONS` w kodzie: dźwignia, CFD, futures, opcje, short, krypto, wypłaty, przelewy, zwiększanie kapitału. Sufity limitów z YAML (montowane tylko do odczytu). Nadpisania z panelu są **przycinane do sufitu**. |
| `trading/risk/engine.py` | `RiskEngine.evaluate()`: ponad 20 kontroli każdego zlecenia (szczegóły w punkcie 3). `portfolio_state_checks()` sprawdza straty dzienne i tygodniowe oraz obsunięcie portfela. |
| `trading/risk/state.py` | Kill switch (flaga w DB **i** plik — działa przy awarii bazy). Wstrzymanie handlu, tryby pracy, bramka LIVE, mandat. |
| `trading/execution/oms.py` | Składanie, synchronizacja i rekonsyliacja zleceń. Wyłącznie typy `limit`, `stop`, `stop_limit` (brak `market`). |
| `trading/brokers/*` | Adaptery. Interfejs `Broker` **nie ma metod wypłat ani przelewów**. Alpaca: `harden_account` wyłącza short i margin. IBKR: kontrola portu paper/live i braku dźwigni. |
| `trading/agents/*` | 12 agentów: pipeline, wywołania LLM, schematy, sanitizacja, tryb ilościowy bez LLM. |
| `skills/*/SKILL.md` | Kompetencje i ograniczenia każdego agenta oraz wspólne zasady (`skills/_shared`). |
| `trading/backtest/*` | Silnik backtestu, strategie, walk-forward, raport. |
| `trading/scheduler/jobs.py` | Harmonogram 24/7 z dzierżawą (jedna instancja), heartbeatem i odzyskiwaniem po restarcie. |
| `scripts/watchdog.py` | Niezależny nadzorca. Wykrywa brak heartbeatu, niedostępne API lub DB. Działa tylko w stronę bezpieczną: alarmuje i wstrzymuje handel. |
| `trading/api/*` + `web/*` | Panel (FastAPI i statyczny SPA): logowanie hasłem z obowiązkowym 2FA (TOTP), CSRF i CSP. |
| `trading/audit/*` | Dziennik z łańcuchem hashy i redakcją sekretów. Kopia JSONL. Przeglądy dzienne, tygodniowe i miesięczne (agent Auditor). |

## 3. Kontrole silnika ryzyka (każde zlecenie)

1. Instrument w zatwierdzonym uniwersum (`config/universe.yaml`).
2. Klasa aktywów dozwolona: akcje i ETF UCITS. Brak dźwigni.
3. Waluta zgodna z instrumentem. Typ zlecenia z listy dozwolonych.
4. Ilość całkowita, dodatnia i w granicach.
5. Notowanie świeże (≤ `max_quote_age_seconds`). Cena limitu w paśmie wokół rynku (ochrona przed „grubym palcem”).
6. Wartość zlecenia zgodna z ilością × cena. Nie większa niż `max_order_value`.
7. Liczba transakcji dziennie. Płynność (udział w średnim dziennym obrocie).
8. Duplikaty (otwarte zlecenie na ten sam instrument w tym samym kierunku).
9. Koszty transakcyjne (prowizja, FX, połowa spreadu) poniżej limitu procentowego.
10. **SELL:** tylko posiadane ilości (zakaz short selling).
11. **BUY:**
    - limity strat dziennej i tygodniowej oraz obsunięcia,
    - udział pozycji i sektora,
    - gotówka bez kredytu, rezerwa gotówkowa, limit zainwestowanego kapitału,
    - **obowiązkowy stop-loss** w dozwolonym zakresie.
12. Naruszenie limitu strat lub obsunięcia: **automatyczne wstrzymanie handlu** (`halt_trading`), które może zdjąć tylko właściciel z 2FA.

## 4. Tryby pracy

| Tryb | Co się dzieje | Warunki włączenia |
|---|---|---|
| RESEARCH | Analizy i propozycje bez zleceń | zawsze |
| **PAPER** (domyślny) | Zlecenia na koncie wirtualnym (wbudowany symulator lub Alpaca paper) | zawsze |
| LIVE_APPROVAL | Propozycja czeka na zatwierdzenie właściciela z kodem 2FA. Wygasa po TTL. | `ATS_ENV=prod` i `ATS_LIVE_TRADING_ENABLED=true` (konfiguracja serwera), do tego 2FA i fraza „WŁĄCZAM HANDEL RZECZYWISTY” w panelu |
| LIVE_AUTO | Automatyczne zlecenia **tylko w ramach mandatu** (`config/mandate.yaml`): min. pewność, przewaga bull/bear, limit nowych pozycji tygodniowo, termin ważności | jak wyżej oraz zatwierdzenie hasha SHA-256 bieżącej wersji mandatu kodem 2FA. Każda zmiana pliku unieważnia zgodę. |

Agent nie może zmienić trybu. Endpoint `/api/mode` przyjmuje tylko aktora `user:*` z ważną sesją i 2FA.

## 5. Agenci i proces 13 kroków

Szczegóły kroków są w `trading/agents/pipeline.py`, a kompetencje agentów w `skills/<agent>/SKILL.md`.

- Agenci analityczni (fundamental, technical, news, sentiment, macro) działają na `effort=low`.
  Risk Manager i CIO działają na `medium`. Prompt systemowy (zasady wspólne i SKILL.md) jest cache'owany.
- **HOLD jest domyślny.** CIO nie musi niczego kupować. Kupno wymaga przewagi argumentów.
- Weto Risk Managera lub negatywny wynik silnika ryzyka zamienia BUY w HOLD w kodzie.
- Rozmiar pozycji liczy kod: ryzyko 1% kapitału na transakcję, stop = 2×ATR przycięty do limitów,
  liczba akcji zaokrąglana w dół. Portfolio Manager może go tylko zmniejszyć.
- Bez klucza API (lub po przekroczeniu budżetu LLM) system przechodzi w **tryb ilościowy**:
  deterministyczne reguły, wyraźnie oznaczone w panelu.

## 6. Odporność na błędy (wymagania z sekcji 10)

| Ryzyko | Zabezpieczenie |
|---|---|
| Podwójne zlecenie | Deterministyczny `client_order_id` (SHA-256 intencji), unikalny w DB i u brokera. Duplikat 422 od brokera jest traktowany jako „już złożone”. |
| Niekontrolowane ponowienia | Maks. 3 próby z backoffem, tylko dla błędów oznaczonych `retryable`. Przy niepewnym wyniku najpierw zapytanie o status po `client_order_id`. |
| Niepewny stan | Status `UNKNOWN` lub `SUBMITTING` po restarcie wstrzymuje handel i wysyła powiadomienie. |
| Błąd ilości | Ilość całkowita. Spójność wartości. Limit wartości zlecenia. Pasmo ceny. |
| Błąd walutowy | Kontrola waluty instrumentu i rachunku. Koszty FX w estymacji. Raport w PLN wg NBP. |
| Nieaktualne dane | Wiek notowania i monitor świeżości w sesji. Przekroczenie wstrzymuje handel. |
| Awaria API brokera | Wyjątek w monitoringu wstrzymuje handel. Zlecenia stop-loss leżą u brokera, więc działają niezależnie od systemu. |
| Awaria harmonogramu | Watchdog: brak heartbeatu przez ponad 5 min daje alarm, a w trybie LIVE wstrzymuje handel. |
| Prompt injection | Opisany w [05-bezpieczenstwo.md](05-bezpieczenstwo.md). |

## 7. Wybór technologii

| Wybór | Uzasadnienie |
|---|---|
| Python 3.13, FastAPI, SQLAlchemy 2 | Ekosystem danych i finansów. Typowanie i walidacja przez Pydantic. |
| PostgreSQL (prod), SQLite (dev/testy) | Transakcyjność i unikalność `client_order_id`. |
| Messages API (`anthropic`) zamiast Agent SDK lub LangGraph | Agenci nie potrzebują narzędzi. Liniowy, deterministyczny przepływ jest łatwiejszy w audycie i tańszy. |
| APScheduler i osobny watchdog | Prosto, bez brokera kolejek. Dzierżawa w DB zapobiega dublowaniu. |
| SPA w czystym JS zamiast Next.js | Brak setek zależności npm (mniejsza powierzchnia ataku łańcucha dostaw). CSP `script-src 'self'`. |
| Docker Compose | Izolacja usług, sekrety jako pliki, kontenery read-only, `cap_drop: ALL`, wewnętrzna sieć dla bazy. |
