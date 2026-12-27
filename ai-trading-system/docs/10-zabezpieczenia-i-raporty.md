# Zabezpieczenia, alerty i raporty (grudzień 2026)

Wszystkie poniższe reguły liczy **kod**, nie AI — agent nie może ich zmienić ani obejść.

## Reguły przed zakupem (blokują „KUP”)
| Reguła | Wartość | Gdzie |
|---|---|---|
| Publikacja wyników kwartalnych w ciągu 7 dni | szacunek z historii 8-K w SEC | `agents/pipeline.py` |
| Dzień decyzji Fed o stopach | kalendarz federalreserve.gov | `agents/guards.py` |
| Ponowny zakup po zamknięciu pozycji ZE STRATĄ (stop-loss) | 14 dni przerwy; po take-profit bez przerwy | `agents/guards.py` |
| Korelacja z posiadaną pozycją | > 0,85 = blokada | `agents/guards.py` |
| Stres rynkowy (Nasdaq < SMA200 i VIX > 30 lub szybki wzrost spreadów) | pozycja o połowę mniejsza | `agents/guards.py` |
| Złoto łącznie | maks. 10% portfela | `config/risk_limits.yaml` |
| Obligacje łącznie | maks. 30% portfela | `config/risk_limits.yaml` |

## Decyzje AI
- **Druga opinia CIO**: przy „KUP” CIO ocenia sprawę drugi raz niezależnie; zakup tylko przy zgodzie obu.
- **Anonimowy analityk techniczny**: dostaje wykres bez nazwy spółki (ceny jako indeks), żeby nie „pamiętał” jej historii.
- **Budżet AI rozłożony na miesiąc**: dzienna liczba pełnych analiz = pozostały budżet / pozostałe sesje / średni koszt
  (1–3 dziennie; przegląd posiadanych pozycji ma pierwszeństwo).

## Po zakupie
- **Podciąganie stop-lossa** (codziennie po sesji): przy zysku 1,5 R stop na cenę zakupu, od 2 R stop podąża
  3×ATR za najwyższym zamknięciem. Nigdy w dół. Każda zmiana w dzienniku audytowym i powiadomieniu.
- **Przegląd posiadanych pozycji**: pełna analiza co najmniej co 14 dni (albo wcześniej przy słabym wyniku).

## Alerty (ntfy)
- ruch posiadanej spółki ≥ 5% w trakcie sesji,
- wyniki kwartalne posiadanej spółki w ciągu 5 dni (raport przed sesją),
- zamknięcie pozycji (stop-loss / cel / sprzedaż),
- klucz Claude API wygasa w ciągu 14 dni (`ATS_ANTHROPIC_KEY_EXPIRES`, domyślnie 2027-03-20),
- nieudana kopia zapasowa bazy.

## Raporty
- tygodniowy: AI vs reguły, skutki decyzji (vs S&P 500), statystyki zamkniętych transakcji,
- miesięczny: lista kontrolna gotowości do handlu rzeczywistego (sama niczego nie włącza),
- panel → Backtesty → **Podatki (PIT-38)**: plik CSV, FIFO, kursy NBP z dnia przed transakcją, dywidendy z podatkiem z USA.

## Kopia zapasowa bazy
`update.sh` instaluje codzienną kopię (23:15 UTC) do `/opt/ats-backups` (14 dni, tylko root).
Ręcznie: `bash /opt/agency-agents/ai-trading-system/deploy/backup.sh`

Odtworzenie (zatrzymuje system — tylko w razie awarii):
```bash
cd /opt/agency-agents/ai-trading-system
docker compose stop api scheduler watchdog
gunzip -c /opt/ats-backups/ats-RRRRMMDD-HHMM.sql.gz | docker compose exec -T postgres psql -U ats -d ats
docker compose up -d
```
Kopia lokalna chroni przed błędem w danych, nie przed utratą serwera — do tego służy kopia poza serwerem.

### Kopia poza serwerem (Hetzner Storage Box, ok. 3–4 €/mies.)
1. W konsoli Hetzner zamów **Storage Box** (najmniejszy wystarczy), w ustawieniach włącz **SSH support**
   i ustaw hasło. Zanotuj adres w postaci `u123456@u123456.your-storagebox.de`.
2. Na serwerze: `bash /opt/agency-agents/ai-trading-system/deploy/offsite-setup.sh u123456@u123456.your-storagebox.de`
   — poprosi raz o hasło Storage Box i wypisze **klucz szyfrujący: zapisz go w menedżerze haseł**.
3. Sprawdź: `bash /opt/agency-agents/ai-trading-system/deploy/backup.sh` → `OK offsite …`.

Kopie są szyfrowane (AES-256) na serwerze przed wysłaniem; Hetzner widzi tylko zaszyfrowane pliki.
Odtworzenie z kopii zdalnej (klucz z menedżera haseł zapisany w pliku `klucz`):
```bash
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass file:klucz -in ats-RRRRMMDD-HHMM.sql.gz.enc | gunzip > ats.sql
```
