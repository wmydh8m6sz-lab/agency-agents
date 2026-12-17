# 08. Start paper tradingu (Alpaca paper)

> Decyzja właściciela z 2026-12-17: **IBKR Ireland** (docelowo LIVE) i **Alpaca paper** (paper trading).
> Ten etap to wyłącznie **pieniądze wirtualne**. Handel rzeczywisty pozostaje zablokowany (`ATS_ENV=test`).
> AI (Claude API) jest **wyłączone** do czasu Twojej osobnej zgody na ten koszt. System działa wtedy w trybie
> ilościowym: deterministyczne reguły, wszystkie limity i kontrole bez zmian, 0 USD za API.

## 1. Konto Alpaca paper (ok. 5 min, bezpłatne)

1. Zarejestruj się na **alpaca.markets** (e-mail i hasło). Do konta paper nie trzeba weryfikacji tożsamości ani wpłaty.
2. Włącz 2FA w ustawieniach konta Alpaca.
3. Przełącz na **Paper Trading** (przełącznik w lewym górnym rogu panelu Alpaca).
4. **Zresetuj konto paper na kwotę zbliżoną do planowanego kapitału LIVE**, np. 10 000 USD
   (Paper Account → Reset). Domyślne 100 000 USD zawyża wyniki procentowe i omija realne problemy
   (minimalne prowizje, całkowita liczba akcji).
5. **API Keys → Generate New Keys.** Klucz paper zaczyna się od `PK`. Sekret jest pokazywany **tylko raz**.

**Nie wysyłaj kluczy na czacie ani e-mailem.** Wpisz je bezpośrednio do plików (krok 3).
System odrzuca klucz rzeczywisty (`AK…`) w trybie paper.

## 2. Gdzie uruchomić

Harmonogram musi działać w godzinach sesji USA: **15:30–22:00 czasu polskiego** (pon.–pt.),
a monitoring najlepiej przez całą dobę.

| Opcja | Koszt | Uwagi |
|---|---|---|
| A. Twój komputer (Mac/PC z Docker Desktop) | 0 | Dobre na start. Komputer musi być włączony i nieuśpiony w godzinach sesji. Po wybudzeniu harmonogram sam wykona rekonsyliację. |
| **B. VPS w UE (Hetzner CX22) — wybrane 2026-12-17** | 💳 ok. 5–6 EUR/mies. | 24/7, obsługa wyłącznie z iPhone'a: **[09-serwer-z-telefonu.md](09-serwer-z-telefonu.md)** (bez terminala; poniższe kroki 3–4 nie są wtedy potrzebne). |

## 3. Instalacja (na wybranej maszynie)

Wymagane: Git, Docker (Docker Desktop na Macu lub Windowsie), Python 3.12+ (tylko do `make secrets`).

```bash
git clone -b claude/autonomous-ai-trading-system-sqhoz2 https://github.com/wmydh8m6sz-lab/agency-agents.git
cd agency-agents/ai-trading-system
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env              # domyślnie: ATS_ENV=test, ATS_BROKER=alpaca, ATS_LLM_ENABLED=false
make secrets                      # hasło do panelu + 2FA (dodaj klucz do aplikacji uwierzytelniającej)
```

Wpisz klucze Alpaca do plików, bez spacji i nowych linii (edytor albo polecenia poniżej):

```bash
printf '%s' 'PK...twój-klucz...'  > secrets/alpaca_api_key
printf '%s' '...twój-sekret...'   > secrets/alpaca_api_secret
printf '%s' 'ATS research twoj-adres@example.com' > secrets/ats_sec_user_agent   # wymóg SEC (dane fundamentalne)
.venv/bin/python scripts/init_secrets.py   # poprawia uprawnienia plików
```

Opcjonalnie, dla powiadomień na telefon: aplikacja **ntfy** i w `.env` wpis `ATS_NTFY_URL=https://ntfy.sh/<długi-losowy-ciąg>`.

## 4. Weryfikacja i start

```bash
docker compose build
make check-alpaca                 # sprawdza klucze, rachunek, dane i ustawia: bez shortu, bez dźwigni
docker compose up -d              # api, scheduler, watchdog, postgres
docker compose ps                 # wszystkie usługi „Up”, api „healthy”
```

Panel: **http://127.0.0.1:8000**. Zaloguj się hasłem i kodem 2FA. Sprawdź:
- niebieski pasek **„PIENIĄDZE WIRTUALNE · Paper trading”**,
- etykietę **„Środowisko testowe · alpaca”**,
- kapitał zgodny z kontem paper w Alpaca.

> Jeśli usługi wystartowały, zanim wpisałeś klucze, system bezpiecznie **wstrzymał handel**
> („Brak kluczy ALPACA…”). Po uzupełnieniu kluczy: `docker compose restart scheduler`, a potem w panelu
> **Tryb pracy → kod 2FA → Wznów handel**.

> Safari na Macu: jeśli po zalogowaniu panel wraca do ekranu logowania, ustaw w `.env`
> `ATS_COOKIE_SECURE=false` (tylko przy dostępie przez `127.0.0.1`), a potem `docker compose up -d`.

## 5. Co się dzieje automatycznie (czas polski)

| Godzina (pon.–pt.) | Zadanie |
|---|---|
| 14:35 | Raport przed sesją (reżim rynku: trend, VIX, krzywa) — powiadomienie |
| 15:50 | Cykl decyzyjny: screening uniwersum, analiza maks. 3 kandydatów, zlecenia paper (limit + stop-loss + take-profit) |
| co 5 min w sesji, co godzinę poza nią | Monitoring: statusy zleceń, limity strat, świeżość danych, wygaszanie niewypełnionych zleceń po 4 h |
| 22:20 | Raport dzienny i audyt |
| pt. 23:05 | Raport tygodniowy |
| 1. dzień miesiąca, 13:10 | Raport miesięczny |

Godziny podano dla czasu zimowego. Harmonogram liczy czas Nowego Jorku, więc zmiany czasu uwzględnia sam.

## 6. Kryteria zakończenia etapu (4–8 tygodni)

- Brak zleceń `UNKNOWN`, brak duplikatów, brak rozjazdów między panelem a kontem Alpaca.
- Kill switch i restart przetestowane w trakcie (procedury w [RUNBOOK.md](RUNBOOK.md)).
- Raporty tygodniowe: wynik po kosztach vs S&P 500 / NASDAQ 100, obsunięcie, liczba i jakość decyzji.
- Decyzja o włączeniu AI (Claude) i porównanie jakości propozycji z trybem ilościowym.

## 7. Ograniczenia tego etapu

- Alpaca obsługuje tylko rynek USA. ETF-y UCITS z uniwersum (CSPX, CNDX, LSE) są pomijane i zostaną
  przetestowane na koncie paper IBKR (etap 10).
- Darmowy feed IEX to ok. 2–3% obrotu rynku. Ceny są wiarygodne dla dużych spółek, ale wolumen zaniżony,
  przez co limit płynności działa ostrożniej.
- Wypełnienia w Alpaca paper są uproszczone (brak kolejki i realistycznych częściowych wypełnień).
- Alpaca nie pobiera prowizji, więc wynik paper jest zawyżony o koszty IBKR: ok. 1 USD za zlecenie na akcje US,
  plus przewalutowanie PLN↔USD. Silnik ryzyka i tak sprawdza każde zlecenie według modelu kosztów IBKR.
