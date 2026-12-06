# 05. Bezpieczeństwo

## 1. Sekrety

| Zasada | Realizacja |
|---|---|
| Sekrety tylko w magazynie sekretów | Docker secrets: pliki w `./secrets/` montowane jako `/run/secrets/<nazwa>`. Lokalnie dopuszczalne są zmienne środowiskowe. Kod czyta przez `Settings.secret()`. |
| Nigdy w repozytorium | `secrets/`, `.env`, `var/` i `*.db` są w `.gitignore`. `.env.example` nie zawiera wartości. Hasło bazy danych też jest sekretem (placeholder `{db_password}` w URL). |
| Nigdy w logach | `audit.redact()` maskuje klucze typu `key`, `secret`, `token`, `password`, `totp`. Powiadomienia są redagowane. Wyjątki logują typ błędu, nie treść żądań. |
| Nigdy w instrukcjach agentów | SKILL.md i prompty nie zawierają sekretów. Agenci nie mają dostępu do zmiennych środowiskowych, plików ani narzędzi. |
| Uprawnienia | Katalog `secrets/` ma tryb 750, pliki 640 z grupą użytkownika kontenera (uid/gid 10001). Kontenery: `read_only`, `cap_drop: ALL`, `no-new-privileges`, użytkownik bez roota. |
| Rotacja | Klucze brokera i API: co 90 dni lub natychmiast po podejrzeniu wycieku. Procedura w [RUNBOOK.md](RUNBOOK.md). |

## 2. Separacja środowisk

- `ATS_ENV=test`: `live_trading_enabled` jest **zawsze** wymuszane na `False`. Działają wyłącznie broker paper lub Alpaca paper.
- `ATS_ENV=prod`: osobny serwer, osobna baza i osobne klucze. Dane demonstracyjne są zablokowane (błąd przy starcie).
- Klucze paper i live mają różne nazwy sekretów (`alpaca_api_key` lub `alpaca_live_api_key`). IBKR ma różne porty (4002 paper, 4001 live), a adapter odrzuca niezgodność trybu i portu.

## 3. Minimalne uprawnienia u brokera

**IBKR (zalecane przed LIVE):**
1. Utwórz **drugiego użytkownika** (Settings → Users & Access Rights) wyłącznie do API.
2. Nadaj mu uprawnienia handlowe tylko dla akcji i ETF. **Nie nadawaj** uprawnień do wypłat, przelewów, opcji,
   futures, FX margin ani krypto.
3. Typ rachunku: **Cash** (nie Margin). Wyklucza to dźwignię i short selling po stronie brokera.
4. Włącz IBKR Mobile Authentication (2FA) dla użytkownika głównego. Użytkownik API loguje się przez IB Gateway.
5. Włącz alerty e-mail i SMS o transakcjach i wypłatach.
6. W TWS/Gateway ustaw „Read-Only API” = **ON** na etapie testów połączenia, a **OFF** dopiero po zgodzie na LIVE.
   Ogranicz Trusted IPs do sieci Dockera.

**Alpaca:** klucze paper do rozwoju. `harden_account` ustawia `no_shorting=true` i `max_margin_multiplier=1`.

**Interfejs `Broker` w kodzie nie ma metod wypłat ani przelewów.** Nawet przejęcie procesu aplikacji
nie daje tej możliwości przez ten kod.

## 4. Panel — uwierzytelnianie

- Hasło (argon2id) plus **obowiązkowe TOTP** (aplikacja uwierzytelniająca). Każdy kod jest jednorazowy (ochrona przed odtworzeniem).
- Limit prób logowania. Podpisane ciasteczko sesji `HttpOnly`, `Secure`, `SameSite=Strict`, ważne 8 h.
- CSRF: wymagany nagłówek `X-ATS-Request` przy żądaniach zmieniających stan.
- Nagłówki: CSP `default-src 'self'` (bez inline JS i CSS), `X-Frame-Options: DENY`, `Referrer-Policy`, HSTS za proxy TLS.
- Operacje krytyczne (zatwierdzenie LIVE, zmiana trybu, poluzowanie limitów, zwolnienie kill switcha, mandat)
  wymagają **ponownego kodu 2FA**. Zaostrzenie limitów i kill switch działają **bez** 2FA (kierunek bezpieczny).
- Panel nasłuchuje na `127.0.0.1`. Dostęp zdalny wyłącznie przez Tailscale/WireGuard lub reverse proxy z TLS.

## 5. Ochrona przed prompt injection

Wiadomości, opisy, dokumenty i strony to **dane niezaufane**.

1. **Sanitizacja** (`agents/sanitize.py`): normalizacja Unicode, usunięcie znaków sterujących, zero-width i bidi,
   usunięcie tagów XML i HTML imitujących strukturę promptu, limit długości.
2. **Detekcja** wzorców („ignore previous instructions”, „jesteś teraz…”, „system:”, żądania zleceń lub kluczy) w tekście
   surowym i oczyszczonym. Wykryte fragmenty są oznaczane w danych i zapisywane w audycie.
3. **Izolacja:** dane trafiają wyłącznie do bloku `<untrusted_data>` w treści użytkownika. Prompt systemowy
   (zasady wspólne i SKILL.md) nakazuje traktować go wyłącznie jako materiał do analizy.
4. **Brak uprawnień:** agenci nie mają narzędzi. Nawet udana manipulacja modelem daje co najwyżej inną *opinię*.
5. **Walidacja wyjścia:** schemat Pydantic, zakresy liczb, odrzucenie przy niezgodności.
6. **Kontrola w kodzie:** silnik ryzyka, limity, mandat i tryb są niezależne od treści odpowiedzi modelu.
   Manipulacja nie może zwiększyć pozycji ponad limit, zmienić instrumentu spoza uniwersum ani włączyć LIVE.

## 6. Dziennik audytowy

- Tabela `audit_events` z łańcuchem hashy SHA-256 (każdy wpis zawiera hash poprzedniego). Kopia w `var/audit.jsonl`.
- Weryfikacja integralności w panelu (Audyt → status łańcucha) i w przeglądach agenta Auditor.
- Zapisywane są: każde wywołanie agenta (bez sekretów), decyzje silnika ryzyka, zmiany trybu i limitów,
  kill switch, zlecenia z każdą zmianą statusu, logowania i błędy.
- Zalecenie dla prod: codzienny eksport `audit.jsonl` do magazynu tylko do dopisywania (np. S3 z Object Lock).

## 7. Łańcuch dostaw

- Przypięte wersje (`requirements.txt`). Brak frameworków agentowych i brak npm (panel w czystym JS).
- Audyt statyczny bibliotek brokerskich przed dopuszczeniem (zob. [01-research-github.md](01-research-github.md)).
- Obraz IB Gateway: przed użyciem przypnij digest `@sha256:` po przeglądzie.

## 8. Lista kontrolna przed LIVE

- [ ] Wszystkie testy zielone (`make test`), lint czysty (`make lint`).
- [ ] Co najmniej 4–8 tygodni paper tradingu bez incydentów OMS (brak `UNKNOWN`, brak duplikatów).
- [ ] Test kill switcha i odzyskiwania po restarcie na koncie paper IBKR.
- [ ] Użytkownik API IBKR bez uprawnień do wypłat. Rachunek typu Cash.
- [ ] Panel dostępny tylko przez VPN lub TLS. Działające 2FA. Powiadomienia skonfigurowane.
- [ ] Kopie zapasowe bazy i dziennika audytowego.
- [ ] Sufity w `config/risk_limits.yaml` ustawione na kwoty, których utratę akceptujesz.
- [ ] **Twoja odrębna, jednoznaczna zgoda** na uruchomienie trybu LIVE.
