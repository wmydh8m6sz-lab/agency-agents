# 02 – Porównanie brokerów z API dla polskiego rezydenta podatkowego

> Stan wiedzy: **2026-12-06** (data zebrania informacji). Przy każdym fakcie podano źródło; daty w nawiasach to data strony/dokumentu, jeśli była widoczna.
> Zakres: osoba fizyczna, klient detaliczny, polska rezydencja podatkowa; **tylko akcje i ETF-y za gotówkę** (bez dźwigni, CFD, futures, opcji, krypto).
> Oznaczenie **„do weryfikacji”** = nie udało się potwierdzić w źródle pierwotnym albo źródła są sprzeczne. Liczb nie zgadywano.

---

## 1. Podsumowanie (TL;DR)

- **Produkcja: Interactive Brokers Ireland (IBKR IE)** – jedyny broker z listy, który jednocześnie: (a) jest regulowany w UE i bez wątpliwości obsługuje polskich rezydentów, (b) daje dojrzałe, pełne API do składania zleceń (TWS API + Web API), (c) ma dostęp do USA, Xetra, LSE **i GPW**, (d) ma bardzo niskie koszty FX (0,20 bp, min. 2 USD). Wada: brak PIT-8C, złożone API, uwierzytelnianie loginem/hasłem (brak kluczy API z zakresami dla klientów indywidualnych).
- **Development / testy: Alpaca – konto paper** (dostępne dla każdego na świecie po rejestracji e-mailem, 100 000 USD wirtualnie, oficjalny serwer MCP). **Uwaga:** to, czy Polak może otworzyć *realne* konto w Alpaca Securities LLC (USA), **nie jest potwierdzone** – Alpaca odsyła do supportu. Alpaca Europe to oferta B2B (Broker API), nie dla osób fizycznych.
- **Ważne zastrzeżenie do rekomendacji:** Alpaca paper ≠ IBKR (inne API, inne typy zleceń, tylko rynek USA, brak PRIIPs). Testy na Alpaca nie zastąpią testów na **koncie paper IBKR**, które i tak trzeba będzie zrobić przed produkcją. Rozważ: Alpaca jako szybki sandbox dla logiki strategii, IBKR paper jako sandbox integracyjny.
- **XTB odpada** – xAPI wyłączone 14.03.2025, bez zastępstwa (potwierdzone na stronie pomocy XTB aktualizowanej w 2026).
- **Polscy brokerzy z PIT-8C** (XTB, mBank, Bossa) praktycznie nie dają dziś użytecznego API dla akcji (wyjątek: bossaAPI/FIX – status **do weryfikacji**).
- **Alternatywa nr 2: Saxo** (OpenAPI REST + streaming, oficjalny dostęp dla klientów detalicznych do użytku własnego) – droższe prowizje i FX niż IBKR.
- **Alternatywa „lekka”: Trading 212** – API beta v0, działa na koncie Invest, 0 prowizji, FX 0,15%, ale: beta, nieidempotentne zlecenia, zlecenia tylko w walucie głównej rachunku, ostre limity zapytań.

---

## 2. Tabela główna – regulacja, dostępność, koszty

| Broker (podmiot dla PL) | Regulator / ochrona inwestora | Dla polskiego rezydenta? | Akcje USA – prowizja | Akcje UE / GPW – prowizja | Koszt FX | Min. depozyt / opłaty stałe |
|---|---|---|---|---|---|---|
| **IBKR Ireland** (Interactive Brokers Ireland Ltd) | Central Bank of Ireland; Irish ICS: 90% straty, maks. **20 000 EUR** [1][2] | **Tak** | Fixed: **0,005 USD/akcję, min 1,00 USD**, maks. 1% wartości; Tiered: od 0,0035 USD/akcję, min 0,35 USD + opłaty giełd/clearing [3] | Xetra: 0,05%, min **EUR 3,00** (fixed) / EUR 1,25 (tiered); LSE: 0,05%, min GBP 3 (fixed) / GBP 1 (tiered); **GPW: fixed 0,1% min PLN 15; tiered 0,05% min PLN 5, maks. PLN 125** [3] | **0,20 bp (0,002%) × wartość, min 2,00 USD** (Tier I) [4] | Brak minimum konta [3]; brak opłaty za nieaktywność – **do weryfikacji** (wg wiedzy zniesiona w 2021) |
| **Alpaca Securities LLC** (USA) | SEC/FINRA, SIPC (członkostwo – **do weryfikacji** w aktualnym disclosure) | **Niepotwierdzone** – Alpaca: „195+ krajów, ale nie wszystkie; skontaktuj się z supportem” (2026-03) [5][6] | 0 prowizji dla kont gotówkowych self-directed przez API (+ opłaty regulacyjne SEC/FINRA przy sprzedaży) [5] | Brak GPW. Docs „Global Stocks” wspominają Xetra/Euronext/LSE – dla kont indywidualnych **do weryfikacji** [7] | **do weryfikacji**; wpłaty lokalne (Currencycloud) 1,5%, maks. 40 USD [8] | Od 1 USD [6]; przelew wych. międzynarodowy 50 USD (forum, niedatowane – **do weryfikacji**) [9] |
| **Saxo** (Saxo Bank A/S, oddział w PL) | Duński FSA; system gwarancyjny – **do weryfikacji** | Tak | Classic: 0,08%, min 1 USD (źródło wtórne, 2026-05) [10] | Classic: 0,08%, min 2 EUR (Euronext) / 3 EUR (Xetra) – źródła wtórne [10]; GPW – **do weryfikacji** | 0,25% (strona Saxo, „general fees”); źródła wtórne podają 0,5% – sprzeczne [10] | Brak opłaty subskrypcyjnej; opłata custody – sprzeczne źródła [10] |
| **Trading 212** (Trading 212 Markets Ltd, Cypr) | CySEC, licencja 398/21 [11]; ICF Cypr (20 000 EUR – **do weryfikacji**) | Tak | 0 prowizji (Invest) [12] | 0 prowizji; GPW – **do weryfikacji** | **0,15%** [12] | Brak stałych opłat [12] |
| **XTB** | KNF; KDPW/Fundusz Rekompensat – **do weryfikacji kwoty** | Tak | 0% do 100 000 EUR obrotu/mies., potem 0,2% min 10 EUR [13] | j.w. (w tym GPW) [13] | 0,5% [13] | – |
| **Bossa** (DM BOŚ / BOŚ Bank) | KNF | Tak | **do weryfikacji** | GPW – **do weryfikacji** | **do weryfikacji** | **do weryfikacji** |
| **mBank eMakler** | KNF | Tak | **do weryfikacji** | GPW | **do weryfikacji** | – |
| **Exante** | (Malta/Cypr – **do weryfikacji**) | Prawdopodobnie tak – **do weryfikacji** | ~0,02% (agregator, niepotwierdzone) [14] | **do weryfikacji** | **do weryfikacji** | Min. ~10 000 EUR (recenzje); **live API dopiero od 50 000 EUR wartości konta** [14] |
| **Freedom24** (Freedom Finance Europe Ltd, Cypr) | CySEC (nr licencji **do weryfikacji**) | Tak (EU) – **do weryfikacji** | **do weryfikacji** | **do weryfikacji** | **do weryfikacji** | **do weryfikacji** |
| **Lightyear** | (Estonia/UK) | Tak | – | – | – | **Brak publicznego API** [15] |
| **DEGIRO** | (BaFin/AFM – flatexDEGIRO) | Tak | – | – | – | **Brak oficjalnego API**; nieoficjalne biblioteki = ryzyko blokady konta [16] |
| **Tradier** (USA) | SEC/FINRA | Niejasne – strona supportu sprzeczna (wymaga obywatelstwa/rezydencji USA vs „150 krajów”) [17] | – | – | – | Recenzja: 20 USD/mies. przy < 2 transakcjach (**do weryfikacji**) [17] |

---

## 3. Tabela API

| Broker | Typ API | Oficjalne SDK / biblioteki | Sandbox / paper | Typy zleceń (akcje) | Limity zapytań | Uprawnienia klucza (bez wypłat?) | MCP |
|---|---|---|---|---|---|---|---|
| **IBKR** | (1) **TWS API** – gniazdo TCP do lokalnie uruchomionego TWS/IB Gateway; (2) **Web API** (dawniej Client Portal API) – REST + WebSocket przez lokalny *Client Portal Gateway* (Java) [18] | Oficjalne: Python, Java, C++, C#, (VB/Excel) dla TWS API – **do weryfikacji listy**; społeczność: **ib_async** (następca ib_insync) | Konto paper dla klientów (po otwarciu konta) – **do weryfikacji warunków** | Bardzo szeroki zestaw (LMT, MKT, STP, trailing, algo IBKR itd.) | TWS API ~50 msg/s, Web API ~10 req/s – **do weryfikacji** | Brak kluczy z zakresami. Dla klientów indywidualnych Web API = **login+hasło** przez Gateway; OAuth tylko dla wybranych FA/IBroker/third-party [18]. Można dodać **drugiego użytkownika** z ograniczonymi prawami (trading bez wypłat – wniosek z modelu uprawnień, **do weryfikacji** checkboxów) [19]. Tylko **jedna sesja brokerska na użytkownika** naraz [18] – dlatego osobny user dla bota | **Oficjalny** konektor MCP (lipiec 2026): `https://api.ibkr.com/v1/api/mcp-public` – dostęp do danych konta, **AI tylko przygotowuje instrukcję, zlecenie wprowadza człowiek** [20]. Plus nieoficjalne: code-rabi/interactive-brokers-mcp, ib-blade-mcp [21] |
| **Alpaca** | REST + WebSocket (strumień danych i zleceń) | Oficjalne SDK m.in. `alpaca-py` (Python) | **Paper dla każdego na świecie** (rejestracja e-mail, 100 000 USD, tylko dane IEX; brak symulacji dywidend, poślizgu, wpływu na rynek) [22] | Market, Limit, Stop, Stop-Limit, Trailing Stop, Bracket, OCO, OTO, aukcje otwarcia/zamknięcia; ułamkowe – tylko market (wg docs) [23] | **200 req/min** na konto (Trading API) [23] | Klucz API nie służy do wypłat (wypłaty przez dashboard) – **do weryfikacji w aktualnych docs** | **Oficjalny** `alpacahq/alpaca-mcp-server` (PyPI `alpaca-mcp-server`, `uvx`), ~43 funkcje Trading API [24] |
| **Saxo** | OpenAPI: REST + streaming (WebSocket) | Przykłady/SDK na GitHub Saxo – **do weryfikacji** | **SIM** – token 24h z portalu deweloperskiego [25] | Szeroki zestaw – **do weryfikacji** | **do weryfikacji** | Live wymaga **wniosku o application key/secret**; klient detaliczny może używać do celów osobistych [25][26]; zlecenia wymagają uprawnienia „Write”; tokeny krótkotrwałe (np. 1200 s w SIM) – trzeba odświeżać | Brak oficjalnego – **do weryfikacji** |
| **Trading 212** | REST (v0, **beta**) [27] | Brak oficjalnego SDK; nieoficjalne (np. bennycode/trading212-api) | **Demo**: `demo.trading212.com/api/v0` (osobne klucze) [27] | Market, Limit, Stop, Stop-Limit (docs ogólne); wcześniejsza strona docs: live tylko Market – **sprzeczne, do weryfikacji** [27][28]; tylko w **walucie głównej** rachunku; brak zleceń „za kwotę” | Per konto, np. podsumowanie 1/5 s, pozycje 1/1 s, 50 oczekujących zleceń/ticker [27] | Basic auth (key + secret), opcjonalna whitelista IP [27]; zakresy uprawnień – **do weryfikacji**; **zlecenia nieidempotentne** (ryzyko duplikatów) [28] | Brak oficjalnego |
| **XTB** | **Brak** – xAPI wyłączone 14.03.2025, „nie wróci” [29][30] | – | – | – | – | – | – |
| **Bossa** | **bossaAPI** – protokół FIX, od 2010, przez aplikację NOL3 [31] | NOLWrapper (.NET) | **do weryfikacji** | GPW | **do weryfikacji** | **do weryfikacji** | – |
| **mBank** | **Brak** publicznego API dla eMaklera (API tylko CompanyConnect dla firm) [32] | – | – | – | – | – | – |
| **Exante** | FIX 4.4 + HTTP API (REST + stream) [14] | – | Demo | – | – | Zarządzanie kluczami HTTP API [14] | – |
| **Freedom24** | Tradernet API (klucze HMAC) – dokumentacja oficjalna nie została otwarta, **do weryfikacji** [33] | Nieoficjalne `tradernet-sdk` (PyPI) | **do weryfikacji** | – | – | – | Raport o integracji z narzędziami AI (Claude Code, Cursor) [34] |
| **Tradier** | REST + streaming | – | Sandbox | – | – | – | – |
| **DEGIRO / Lightyear** | Brak | – | – | – | – | – | – |

---

## 4. Podatki w Polsce (dotyczy wszystkich)

- Zyski kapitałowe i dywidendy: **19% („podatek Belki”)**, rozliczenie w **PIT-38** do 30 kwietnia.
- **PIT-8C wystawiają tylko polskie domy maklerskie** (XTB, Bossa, mBank) [35]. **IBKR, Alpaca, Saxo, Trading 212, Exante, Freedom24, DEGIRO – brak PIT-8C** → samodzielne wyliczenie przychodów/kosztów w PLN (kurs NBP z dnia roboczego poprzedzającego) i PIT-38; przy dochodach zagranicznych zwykle załącznik **PIT/ZG** – zakres obowiązku **do potwierdzenia z doradcą podatkowym**.
- **Dla systemu AI o dużej liczbie transakcji to istotny koszt operacyjny**: trzeba zbudować własny moduł rozliczeń (np. z raportów Flex Query IBKR) – warto to wpisać do zakresu projektu.
- **W-8BEN**: IBKR i Alpaca (W-8BEN przy onboardingu [6]) → podatek u źródła od dywidend USA **15%**; w PL dopłata do 19% (4 p.p.). Trading 212/Saxo – W-8BEN również, **do weryfikacji**.
- Saxo w PL – czy wystawia PIT-8C przez oddział: **do weryfikacji** (prawdopodobnie nie).

## 5. Ograniczenia prawne

- **PRIIPs/KID**: broker z UE nie może sprzedać klientowi detalicznemu produktu bez KID – amerykańskie ETF-y (np. SPY, QQQ) ich nie mają [36][37]. **U IBKR IE, Saxo, T212 – kupujemy ETF-y UCITS** (np. notowane na LSE/Xetra, w USD/EUR). Można trzymać/sprzedawać posiadane US ETF-y [37]. Status „klient profesjonalny” znosi ograniczenie – wymaga spełnienia kryteriów MiFID.
- **Alpaca (USA)**: PRIIPs dotyczy firm z UE; czy Alpaca blokuje US ETF-y polskim klientom – **do weryfikacji**. Konsekwencja: strategia testowana na Alpaca na SPY/QQQ **nie przeniesie się 1:1** na IBKR IE – od początku warto testować na odpowiednikach UCITS albo na akcjach.
- **PDT (Pattern Day Trader)**: SEC zatwierdziła (kwiecień 2026) zastąpienie reguły PDT i progu 25 000 USD nowymi standardami marży śróddziennej FINRA; **wejście w życie 4.06.2026, okres przejściowy do 20.10.2027** – brokerzy wdrażają w różnym tempie [38]. Na **rachunku gotówkowym** PDT i tak nie dotyczy, ale obowiązują zasady rozliczenia (T+1, „good faith violations” przy handlu nierozliczoną gotówką) – istotne dla bota z dużą rotacją. Alpaca (2026-03) wciąż pisała, że PDT dotyczy nierezydentów [6] – sprawdzić aktualną politykę.
- **Rachunek gotówkowy bez dźwigni**: przy IBKR wybrać typ konta **Cash** (nie Margin) – blokuje dźwignię na poziomie brokera, co jest dobrym zabezpieczeniem dla systemu AI.

## 6. Szczegóły IBKR (kandydat produkcyjny)

- **Dane rynkowe (non-pro)**: „US Securities Snapshot and Futures Value Bundle” **10 USD/mies.**, zwolnienie przy ≥ **30 USD** prowizji/mies. [39]. Dodatkowe strumieniowanie USA (US Equity and Options Add-On Streaming Bundle) – cena **do weryfikacji**. **GPW (L1) PLN 11,00/mies.**, Xetra (L1) EUR 16,25 (wartość non-pro wg kolumny – **do weryfikacji**) [39]. Dane opóźnione GPW: 15 min [39].
- **Przykład kosztu (USA, fixed)**: 100 akcji × 25 USD = 1,00 USD prowizji [3]; do tego FX PLN→USD min. 2 USD za konwersję – opłaca się konwertować większe kwoty raz i trzymać saldo w USD.
- **Ułamkowe akcje**: dostępne (USA, część rynków UE – np. Niemcy/UK z tą samą stawką %) [3].
- **API w praktyce**: Web API wymaga uruchomionego lokalnie Client Portal Gateway i okresowego (codziennego) logowania z 2FA; TWS API wymaga TWS/IB Gateway (narzędzia typu IBC do automatyzacji logowania – nieoficjalne). To **główny koszt inżynierski** wyboru IBKR.
- **Bezpieczeństwo**: dedykowany drugi użytkownik dla bota z prawami tylko do handlu (bez wypłat/przelewów) – do skonfigurowania w Client Portal → Settings → Users & Access Rights; przetwarzanie do 2 dni roboczych [19].
- **Oficjalny MCP IBKR** (07.2026) celowo **nie składa zleceń** – AI tylko przygotowuje instrukcje [20]. Nadaje się do analizy portfela, nie do automatycznej egzekucji. Egzekucja → TWS API / Web API (ewentualnie własny serwer MCP nad ib_async).

## 7. Ocena kandydatów (dla automatycznego handlu akcjami/ETF z PL)

| Broker | API do zleceń | Rynki (USA/UE/GPW) | Koszty | PIT-8C | Ryzyko/dojrzałość | Ocena |
|---|---|---|---|---|---|---|
| IBKR IE | ✔ pełne, dojrzałe | ✔/✔/✔ | Bardzo niskie | ✘ | Niskie; złożone uwierzytelnianie | **Rekomendacja – produkcja** |
| Alpaca | ✔ najlepsze DX, MCP | ✔/? /✘ | 0 prowizji | ✘ | Live dla PL niepotwierdzone | **Rekomendacja – paper/dev** |
| Saxo | ✔ REST/stream | ✔/✔/? | Średnie (0,08%, FX 0,25%) | ✘ (?) | Wymaga wniosku o klucz live | Alternatywa nr 1 |
| Trading 212 | ✔ beta | ✔/✔/? | 0 + FX 0,15% | ✘ | Beta, nieidempotentne zlecenia, limity | Alternatywa nr 2 (mały kapitał) |
| Bossa | FIX (?) | ✘/✘/✔ | ? | ✔ | Status API do weryfikacji, wymaga NOL3 | Tylko jeśli GPW + PIT-8C kluczowe |
| Exante | ✔ FIX/HTTP | ✔/✔/? | ? | ✘ | Live API od 50 000 EUR | Tylko przy dużym kapitale |
| Freedom24 | ✔ (Tradernet) | ✔/✔/? | ? | ✘ | Słabo udokumentowane | Niezalecany bez dalszej weryfikacji |
| XTB, mBank, DEGIRO, Lightyear | ✘ | – | – | XTB/mBank ✔ | – | Odpadają |
| Tradier | ✔ | ✔/✘/✘ | ? | ✘ | Dostępność dla PL niejasna | Odpada |

## 8. Rekomendacja

1. **Broker produkcyjny: Interactive Brokers Ireland**, konto **Cash**, waluta bazowa PLN lub USD/EUR (decyzja), dedykowany użytkownik API bez praw do wypłat, egzekucja przez **TWS API/IB Gateway + ib_async** (dojrzalsze dla automatów) lub Web API (prostsze HTTP, ale też wymaga Gateway). Fakty potwierdzają tę hipotezę: regulacja UE + ICS 20 000 EUR, GPW i USA, najniższe koszty FX, pełne API.
2. **Sandbox deweloperski: Alpaca paper** (szybki start, oficjalny MCP, 200 req/min, bez KYC) **+ obowiązkowo konto paper IBKR** jako środowisko integracyjne przed produkcją.
3. **Elementy przeczące / komplikujące hipotezę** (do świadomej akceptacji):
   - IBKR nie daje kluczy API z zakresami – bot działa na loginie/haśle użytkownika i wymaga regularnego logowania z 2FA.
   - Alpaca paper symuluje rynek USA z danymi IEX i bez PRIIPs; IBKR IE wymaga UCITS ETF → różnice uniwersum instrumentów.
   - Brak PIT-8C → trzeba zbudować/kupić moduł rozliczenia PIT-38 (przy częstym handlu to realna praca).
   - Ochrona ICS to tylko 20 000 EUR (90% straty) – inna niż SIPC 500 000 USD w USA.
4. **Plan B**: Saxo (jeśli IBKR odrzuci konto lub uwierzytelnianie okaże się blokerem). **Plan C (mały kapitał, tylko proste zlecenia)**: Trading 212 API – z zabezpieczeniem przed duplikatami zleceń.

## 9. Otwarte pytania / decyzje dla użytkownika

1. **Akceptacja IBKR IE jako brokera produkcyjnego** (vs Saxo / Trading 212)?
2. **Rynki docelowe**: tylko USA, czy też GPW/Xetra/LSE? (wpływa na koszty danych i wybór brokera; GPW → IBKR lub Bossa).
3. **Kapitał startowy i częstotliwość handlu** – determinuje, czy prowizja IBKR (min. 1 USD / 15 PLN na GPW w fixed) i opłaty za dane (10 USD/mies. przy < 30 USD prowizji) mają znaczenie; **tiered vs fixed**.
4. **Waluta bazowa konta** (PLN vs USD) i polityka konwersji FX (rzadko, większe kwoty).
5. **Rozliczenia podatkowe**: budujemy moduł PIT-38 z raportów Flex Query, kupujemy narzędzie, czy księgowy? Czy brak PIT-8C jest akceptowalny?
6. **Czy wymagany jest PIT-8C** (wtedy tylko polscy brokerzy – a z API realnie jedynie Bossa, status **do weryfikacji**)?
7. **Uniwersum ETF**: zgoda na UCITS zamiast US ETF (PRIIPs)? Czy ewentualnie wnioskować o status klienta profesjonalnego (raczej nie)?
8. **Poziom autonomii AI**: pełna automatyczna egzekucja czy zatwierdzanie przez człowieka (oficjalny MCP IBKR wymusza ręczne zatwierdzanie; własny MCP/ib_async – pełna automatyzacja)?
9. **Ścieżka API IBKR**: TWS API (ib_async) vs Web API – i gdzie będzie działał Gateway (VPS, domowy serwer)?
10. **Weryfikacje do zrobienia przed decyzją** (kontakt z brokerami):
    - Alpaca: czy Polak może otworzyć konto live (support) – tylko jeśli chcemy Alpaca także produkcyjnie;
    - IBKR: dokładne checkboxy praw drugiego użytkownika (bez wypłat), warunki konta paper, limity API, brak opłaty za nieaktywność;
    - Trading 212: aktualne typy zleceń na live, zakresy uprawnień klucza, dostępność GPW;
    - Bossa: czy bossaAPI nadal działa po zmianach organizacyjnych DM BOŚ / BOŚ Bank;
    - Saxo: cennik dla klientów z PL, dostępność GPW, system gwarancyjny.

---

## Źródła (dostęp 2026-12-06)

1. IBKR – How is my IBKR Ireland account protected?: https://www.interactivebrokers.com/support/faq/content/126537062
2. CCPC – ICS protection: https://www.ccpc.ie/consumers/money/investing/ics-protection ; IBKR IE Client Protection: https://www.interactivebrokers.ie/en/general/security-investor-protection.php
3. IBKR IE – Commissions Stocks (USA, Europa, Polska): https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php , https://www.interactivebrokers.ie/en/pricing/commissions-stocks.php
4. IBKR IE – Commissions Spot Currencies: https://www.interactivebrokers.ie/en/pricing/commissions-spot-currencies.php
5. Alpaca – Countries Alpaca is available (2026-02): https://alpaca.markets/support/countries-alpaca-is-available ; Commission/clearing fees: https://alpaca.markets/support/commission-clearing-fees
6. Alpaca – How to Open a Live Trading Account as a Non-US Resident (aktual. 2026-03-11): https://alpaca.markets/learn/live-trading-account-non-us
7. Alpaca – Global Stocks: https://docs.alpaca.markets/docs/global-stocks ; Alpaca Europe (B2B): https://alpaca.markets/eu , https://alpaca.markets/blog/alpaca-completes-eea-passporting-to-29-countries-expanding-access-to-regulated-investment-services-across-europe/
8. Alpaca – Local Currency Transfer: https://alpaca.markets/support/currencycloud-transfer-questions
9. Alpaca forum – Pricing and fees: https://forum.alpaca.markets/t/pricing-and-fees/2309
10. Saxo PL – opłaty akcje: https://www.home.saxo/pl-pl/rates-and-conditions/stocks/commissions ; opłaty ogólne: https://www.home.saxo/pl-pl/rates-and-conditions/commissions-charges-and-margin-schedule/overview ; wtórne: https://quantroutine.com/brokers/saxo-bank-fees-explained/ , https://freenance.io/products/saxo-bank-review-european-investors-2026/
11. Trading 212 – Invest Terms PL: https://www.trading212.com/legal-documentation/cy/invest/Invest-Terms_PL.pdf
12. Trading 212 – multi-currency / FX 0,15%: https://www.trading212.com/multi-currency ; https://community.trading212.com/t/introduction-of-fx-conversion-fee/46787
13. XTB – tabela opłat (03.2026): https://xas-new-cdn.xtb.com/file/0104/37/3186d493-08e0-4942-93f4-2c029ad7a088/06-tabela-oplat-i-prowizji-pl-clean.pdf ; https://www.xtb.com/pl/konto-i-oplaty
14. Exante – API for automated trading: https://support.exante.eu/en/articles/114036-api-for-automated-trading ; HTTP API keys: https://support.exante.eu/en/articles/234193-http-api-access-and-api-keys-management ; kontomaniak: https://www.kontomaniak.pl/konta-maklerskie/exante-rachunek-handlowy
15. API Tracker – Lightyear: https://www.apitracker.io/a/lightyear-one/developers
16. BrokerChooser – DEGIRO automated trading (2026-05): https://brokerchooser.com/broker-reviews/degiro-review/automated-trading-systems
17. Tradier support: https://support.tradier.com/are-there-any-requirements-to-open-an-account-at-tradier-brokerage ; BrokerChooser: https://brokerchooser.com/broker-reviews/tradier-review
18. IBKR Web API – Trading Access for Individuals: https://www.interactivebrokers.com/docs/web-api/trading/getting-started/trading-access-for-individuals ; sesje: https://www.interactivebrokers.com/docs/web-api/authentication/sessions ; FAQ REST Web API: https://www.interactivebrokers.com/support/faq/content/apply-rest-web-api-29950119
19. IBKR – Adding users to an individual account: https://ibkb.interactivebrokers.com/node/1001 ; https://ibkb.interactivebrokers.com/node/1004/ ; https://www.interactivebrokers.com/campus/trading-lessons/adding-users-and-access-rights/
20. IBKR MCP (komunikat 07.2026, via Webull/BusinessWire): https://www.webull.com/news/15305283409486848
21. Nieoficjalne MCP IBKR: https://glama.ai/mcp/servers/code-rabi/interactive-brokers-mcp , https://pypi.org/project/ib-blade-mcp/
22. Alpaca – Paper Trading: https://docs.alpaca.markets/docs/paper-trading
23. Alpaca – Rate limits: https://docs.alpaca.markets/docs/rate-limits ; Orders: https://alpaca.markets/docs/trading/orders ; Trading API: https://alpaca.markets/trading-api
24. Alpaca MCP Server: https://github.com/alpacahq/alpaca-mcp-server ; https://docs.alpaca.markets/docs/alpaca-mcp-server
25. Saxo Developer – security / environments: https://www.developer.saxo/openapi/learn/security , https://www.developer.saxo/openapi/learn/environments ; live credentials: https://developer.saxo/openapi/learn/direct-clients-request-for-openapi-application-credentials-for-the-live-environ
26. Saxo – Can I use OpenAPI for personal use: https://saxobank.zendesk.com/hc/en-us/articles/4416505486481-Can-I-use-OpenAPI-for-personal-use
27. Trading 212 Public API: https://docs.trading212.com/api.md ; limity: https://docs.trading212.com/api/section/general-information/api-limitations
28. Trading 212 – equity orders: https://docs.trading212.com/api/equity-orders ; forum: https://community.trading212.com/t/trading-212-api-update/87988?page=8
29. XTB – Do you offer API?: https://www.xtb.com/int/help-center/our-platforms-1/do-you-offer-api-1
30. TradersUnion – XTB shutdown of API: https://tradersunion.com/news/brokers-news/show/4215856-xtb-ends-external-api-and/
31. bank.pl – DM BOŚ automaty transakcyjne: https://bank.pl/rok-2011-w-dm-bo-sa-pod-znakiem-automatow-transakcyjnych/
32. mBank – tabela funkcjonalności eMakler: https://www.mbank.pl/indywidualny/inwestycje/pytania-i-odpowiedzi/tabela-funkcjonalnosci-emakler/
33. TradesViz – Freedom24 auto import: https://www.tradesviz.com/blog/auto-import-freedom24/ ; https://pypi.org/project/tradernet-sdk/
34. Finance Magnates – Freedom24 AI access / MCP: https://www.financemagnates.com/forex/freedom24-brings-ai-access-to-tradernet-as-thinkmarkets-ctrader-adopt-mcp/
35. XTB – PIT-8C podstawowe informacje: https://www.xtb.com/pl/centrum-pomocy/rozliczenie-podatkowe-5/pit-8c-podstawowe-informacje ; podatki.gov.pl PIT-38: https://www.podatki.gov.pl/twoj-e-pit/en-pit-38-za-2025-rok
36. IBKR – PRIIPs overview: https://www.interactivebrokers.com/support/faq/content/priips-overview-1117389637
37. justETF – US-domiciled ETFs: https://www.justetf.com/news/etf/us-domiciled-etfs.html ; PE E-9-2021-004745: https://www.europarl.europa.eu/doceo/document/E-9-2021-004745_EN.html
38. FINRA Regulatory Notice 26-10: https://www.finra.org/rules-guidance/notices/26-10 ; Federal Register 2026-07485: https://www.federalregister.gov/documents/2026/04/17/2026-07485/
39. IBKR IE – Market Data pricing: https://www.interactivebrokers.ie/en/pricing/research-news-marketdata.php
