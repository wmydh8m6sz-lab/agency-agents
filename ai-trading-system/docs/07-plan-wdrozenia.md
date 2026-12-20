# 07. Plan wdrożenia (etapy)

Legenda: ✅ zrobione · 🟢 w toku · 🔶 czeka na Twoją decyzję · ⏳ do wykonania · 🔒 wymaga Twojej odrębnej zgody

| # | Etap | Status | Rezultat i kryterium ukończenia |
|---|---|---|---|
| 1 | Research GitHub i audyt bibliotek | ✅ | [01-research-github.md](01-research-github.md) |
| 2 | Porównanie brokerów (rezydent PL) | ✅ | [02-porownanie-brokerow.md](02-porownanie-brokerow.md). **Zatwierdzone przez właściciela 2026-12-17: IBKR Ireland (docelowo LIVE), Alpaca paper (paper trading)** |
| 3 | Architektura i bezpieczeństwo | ✅ | [03-architektura.md](03-architektura.md), [05-bezpieczenstwo.md](05-bezpieczenstwo.md) |
| 4 | Rdzeń: konfiguracja, baza, audyt, silnik ryzyka, kill switch, tryby | ✅ | Testy jednostkowe zielone |
| 5 | Brokerzy (paper, Alpaca, IBKR) i OMS | ✅ / ⏳ | Paper i Alpaca gotowe. **Adapter IBKR napisany, ale nieprzetestowany** na koncie paper IBKR (etap 10). |
| 6 | 12 agentów (SKILL.md) i proces 13 kroków | ✅ | Działa z LLM i bez (tryb ilościowy). Test z atrapą API. |
| 7 | Backtesty (walk-forward, koszty, kryzysy, PLN) | ✅ | [06-backtest-raport.md](06-backtest-raport.md), [06a-interpretacja-backtestow.md](06a-interpretacja-backtestow.md) |
| 8 | Panel (PL, jasny i ciemny, iPhone), 2FA, harmonogram, watchdog, Docker | ✅ | `docker compose up` uruchamia api, scheduler, watchdog i postgres (sprawdzone) |
| 9 | **Paper trading z danymi rzeczywistymi** | 🟢 start zatwierdzony 2026-12-17 | Instrukcja: [09-serwer-z-telefonu.md](09-serwer-z-telefonu.md) (VPS Hetzner + Tailscale, obsługa z iPhone'a, serwer uruchomiony 2026-12-20). **2026-12-20 właściciel zatwierdził Claude API (Opus 5.5, budżet 60 USD/mies.)**: AI decyduje, reguły ilościowe liczą „w cieniu”, raport tygodniowy porównuje oba podejścia. Czas: min. 4–8 tygodni. Kryteria: brak incydentów OMS, raporty tygodniowe, porównanie z benchmarkiem i z regułami ilościowymi. |
| 10 | Konto IBKR: paper i test adaptera | 🔶 | Otwarcie rachunku IBKR IE (Cash), użytkownik API bez wypłat, IB Gateway w profilu `ibkr`, testy integracyjne na porcie 4002. |
| 11 | Przegląd przed LIVE | ⏳ | Lista kontrolna z [05-bezpieczenstwo.md](05-bezpieczenstwo.md) §8. Raport z paper tradingu. Ustalenie sufitów kapitału. |
| 12 | **LIVE APPROVAL** (każda transakcja zatwierdzana przez Ciebie) | 🔒 | Tylko po Twojej jednoznacznej zgodzie: `ATS_ENV=prod`, `ATS_LIVE_TRADING_ENABLED=true`, następnie 2FA i fraza w panelu. Start z małym kapitałem. |
| 13 | LIVE AUTOMATIC (w mandacie) | 🔒 | Najwcześniej po kilku miesiącach LIVE APPROVAL. Zatwierdzenie treści `config/mandate.yaml` kodem 2FA. |

## Co dalej, krok po kroku (etap 9)

1. Załóż darmowe konto na alpaca.markets (wystarczy e-mail). W panelu **Paper Trading** wygeneruj klucz API.
2. Wpisz klucz do `secrets/alpaca_api_key` i `secrets/alpaca_api_secret`.
3. 💳 Po Twojej zgodzie: klucz Claude API do `secrets/anthropic_api_key` (budżet 60 USD/mies. pilnowany w kodzie).
4. Wpisz do `secrets/ats_sec_user_agent` np. `ATS research twoj-email@example.com` (wymóg SEC dla EDGAR).
5. `docker compose up -d --build`, zaloguj się do panelu i sprawdź tryb **PAPER** (niebieski pasek „PIENIĄDZE WIRTUALNE”).
6. Opcjonalnie: `ATS_BROKER=alpaca`, czyli paper u Alpaca zamiast wbudowanego symulatora (realistyczne wypełnienia).

## Otwarte pytania (z porównania brokerów)

1. W jakiej walucie ma być prowadzony rachunek (USD czy PLN z przewalutowaniem przy transakcji)? Wpływa to na koszty FX i ryzyko kursowe.
2. Czy trzymać gotówkę w PLN, czy w USD? Backtest pokazał istotny wpływ kursu USD/PLN (zob. 06a).
3. Rynki: tylko USA, czy także ETF UCITS (LSE/Xetra) i GPW? PRIIPs blokuje zakup amerykańskich ETF-ów (SPY, QQQ) u brokera z UE.
4. Docelowy poziom autonomii: czy LIVE AUTOMATIC ma być kiedykolwiek używany?
5. Kapitał początkowy LIVE i akceptowalne maksymalne obsunięcie (obecnie sufit 15%).
