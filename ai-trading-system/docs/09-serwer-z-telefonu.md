# 09. Serwer 24/7 obsługiwany wyłącznie z iPhone'a

Wybór właściciela z 2026-12-17: system działa non stop na serwerze VPS, a obsługa odbywa się z telefonu.
Całość robisz w Safari i trzech darmowych aplikacjach. Nie potrzebujesz komputera ani terminala.

| Element | Do czego | Koszt |
|---|---|---|
| **Hetzner Cloud** (serwer CX22, UE) | Tu działa program 24/7 | 💳 ok. 5–6 EUR/mies. z VAT, płatne bezpośrednio u Hetznera |
| **Tailscale** (aplikacja) | Prywatna, szyfrowana sieć: panel widzisz tylko Ty, serwer nie ma żadnych otwartych portów w internecie | 0 (plan osobisty) |
| **Hasła** (wbudowana w iOS) | Kody 2FA do logowania | 0 |
| **ntfy** (aplikacja) | Powiadomienia push: transakcje, raporty, alarmy | 0 |
| **Alpaca** (konto paper) | Wirtualne pieniądze i dane rynkowe | 0 |

Czas: ok. 30 minut, plus ok. 10 minut instalacji, która przebiega sama.

## Krok 1. Alpaca: konto paper i klucze

1. Safari → **alpaca.markets** → Sign up (e-mail i hasło). Włącz 2FA w ustawieniach konta.
2. Przełącz na **Paper Trading** (lewy górny róg).
3. Zresetuj konto paper na kwotę zbliżoną do planowanego kapitału, np. **10 000 USD** (Account → Reset).
4. **API Keys → Generate New Keys.** Zostaw tę kartę otwartą: klucze wkleisz w kroku 5. Sekret jest pokazywany tylko raz.
   Jeśli go zgubisz, po prostu wygeneruj nowe klucze.

## Krok 2. Tailscale: prywatna sieć

1. App Store → **Tailscale** → zaloguj się (Apple lub Google) → włącz VPN.
2. Safari → **login.tailscale.com/admin**:
   - **DNS** → upewnij się, że **MagicDNS** jest włączone → włącz **HTTPS Certificates**.
   - **Settings → Keys → Generate auth key**: zostaw *Reusable* wyłączone, *Expiration* ustaw na 1 dzień → **Generate** → **skopiuj** klucz `tskey-auth-…`.

## Krok 3. Hetzner: serwer

1. Safari → **console.hetzner.cloud** → załóż konto. Hetzner może poprosić o weryfikację tożsamości lub płatności.
2. **New project** → **Add server**:
   - **Location:** Falkenstein, Nuremberg albo Helsinki (UE).
   - **Image:** Ubuntu 24.04.
   - **Type:** Shared vCPU → x86 → **CX22** (2 vCPU, 4 GB RAM).
   - **Networking:** zostaw Public IPv4 i IPv6.
   - **SSH keys:** pomiń. Logowanie z internetu i tak będzie zablokowane przez zaporę.
   - **Backups:** opcjonalnie (+20% ceny), zalecane.
   - **Cloud config:** wklej poniższy tekst i zamień `tskey-auth-WKLEJ-TUTAJ` na klucz z kroku 2:

```yaml
#cloud-config
runcmd:
  - export TS_AUTHKEY="tskey-auth-WKLEJ-TUTAJ"; curl -fsSL https://raw.githubusercontent.com/wmydh8m6sz-lab/agency-agents/claude/autonomous-ai-trading-system-sqhoz2/ai-trading-system/deploy/bootstrap.sh | bash
```

3. **Name:** `ats` → **Create & Buy now**.

Serwer sam:
- zamknie wszystkie porty od strony internetu;
- zainstaluje Dockera i Tailscale;
- pobierze ten projekt;
- uruchomi panel, harmonogram, watchdog i bazę;
- włączy HTTPS w Twojej sieci Tailscale.

Skrypt: [deploy/bootstrap.sh](../deploy/bootstrap.sh).

## Krok 4. Otwórz panel (po ok. 10 minutach)

1. Aplikacja Tailscale → na liście pojawi się urządzenie **ats** → dotknij → skopiuj nazwę (np. `ats.tail1234.ts.net`).
2. Safari → `https://ats.tail1234.ts.net` (użyj swojej nazwy). Panel działa tylko przy włączonym VPN Tailscale.
3. **Udostępnij → Do ekranu początkowego.** Panel będzie działał jak aplikacja.

Jeśli strona się nie otwiera:
- odczekaj jeszcze 10–15 minut, bo pierwsza instalacja trwa;
- sprawdź, czy w kroku 2 włączono **HTTPS Certificates**.

## Krok 5. Kreator pierwszego uruchomienia (w panelu)

1. **Utwórz klucz 2FA** → **Dodaj do Hasła / aplikacji 2FA**. iOS dodaje kod w aplikacji Hasła.
2. Ustaw **hasło do panelu** (min. 12 znaków; Safari może je zapamiętać) i przepisz **6-cyfrowy kod** z aplikacji Hasła.
3. Wklej **API Key** i **Secret Key** z Alpaca (karta z kroku 1).
4. Zostaw zaznaczone powiadomienia → **Zakończ konfigurację**.
5. Zainstaluj **ntfy** z App Store → „+” → wklej pokazaną nazwę tematu.
6. **Przejdź do logowania**: użytkownik **admin**, hasło i kod z aplikacji Hasła.

Pułapki zauważone przy pierwszej instalacji:
- Safari potrafi wpisać hasło panelu w pole Secret Key albo podstawić użytkownika `ats`. Sprawdź pola przed wysłaniem.
- Każde „Utwórz nowy klucz 2FA” unieważnia kod zapisany wcześniej w aplikacji Hasła.
- Klucze Alpaca muszą pochodzić z jednego generowania: API Key zaczyna się od **PK**, a Secret to dłuższy, mieszany ciąg.
- Jeśli wcześniej brakowało kluczy, po ich zapisaniu trzeba zdjąć blokadę: **Tryb pracy → Kod 2FA → Wznów handel**.

Kreator działa tylko raz. Po zakończeniu nie da się go ponownie użyć, więc nikt nie może nadpisać Twojego hasła.
Klucze Alpaca wymienisz później w zakładce **Tryb pracy** (wymaga kodu 2FA).
Tam też jest karta **Sztuczna inteligencja (Claude API)**: zapis klucza (2FA, sprawdzany bez kosztów), włączanie i wyłączanie AI.
Oraz karta **Powiadomienia (ntfy)**: pokazuje temat po podaniu kodu 2FA i wysyła powiadomienie testowe.

## Codzienna obsługa z telefonu

- **Panel** (ikona na ekranie początkowym, przy włączonym Tailscale): portfel, transakcje, propozycje, ryzyko.
- **Powiadomienia ntfy**: raport przed sesją (ok. 14:35), transakcje, raport po sesji (ok. 22:20), alarmy. Przychodzą także bez VPN.
- **STOP**: czerwony przycisk w panelu natychmiast blokuje nowe zlecenia.
- **Awaria**: alarm „Harmonogram nie odpowiada” albo brak raportu po sesji (22:20) w dzień roboczy → Hetzner Console → serwer `ats` → **Power cycle (Reset)**.
  Po restarcie system sam wykona rekonsyliację zleceń, a przy niepewnym stanie wstrzyma handel.

## Aktualizacja serwera z telefonu

1. Zainstaluj **Termius** (App Store). Dodaj host: adres IP urządzenia `ats` z aplikacji Tailscale, użytkownik `root`, bez hasła.
   Logowanie zapewnia Tailscale SSH (przy włączonym VPN).
2. Przy pierwszym połączeniu system każe zmienić hasło startowe z maila Hetznera.
   Nowe hasło zapisz w aplikacji Hasła: przydaje się tylko w konsoli awaryjnej Hetznera.
3. Wklejaj przez przytrzymanie palca na terminalu → **Paste** (przycisk „Paste” przy polu AI wkleja w złe miejsce).
4. Uruchom:
   ```
   bash /opt/agency-agents/ai-trading-system/deploy/update.sh
   ```
   Po 1–5 minutach pojawi się tabela usług ze statusem `Up`. Dane i sekrety zostają.
   Sprawdzenie wersji: `git -C /opt/agency-agents log --oneline -1`.

## Bezpieczeństwo tej konfiguracji

- Serwer nie przyjmuje żadnych połączeń z internetu (zapora `ufw`). Panel i SSH są dostępne wyłącznie w Twojej sieci Tailscale.
- Połączenie z panelem: HTTPS (certyfikat `*.ts.net`) wewnątrz szyfrowanego tunelu WireGuard.
- Logowanie: hasło i obowiązkowe 2FA. Sekrety są zapisane na serwerze w plikach z prawami tylko dla aplikacji, nie w repozytorium.
- Klucz Tailscale z cloud-config jest jednorazowy i wygasa po dniu.
- Kod projektu jest w **publicznym** repozytorium GitHub. Nie zawiera żadnych sekretów, ale zasady i limity strategii są jawne.
- Aktualizacje nie instalują się same (ochrona przed niezweryfikowanymi zmianami). Gdy przygotuję poprawkę, wdrożysz ją przez
  [deploy/update.sh](../deploy/update.sh): Tailscale SSH (np. aplikacja Termius) albo konsola Hetznera.
