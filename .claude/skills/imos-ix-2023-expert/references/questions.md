# Czego potrzebujemy od zakładu (checklista)

## A. Środowisko i licencje
1. Edycja: **iX CAD AC 2023** (na pełnym AutoCAD 2024) czy **iX CAD 2023** (OEM)? Ile stanowisk?
   Szybki test w AutoCAD: wpisz `(getvar "PRODUCT")` i `(getvar "ACADVER")` lub zrób zrzut z *Pomoc → Informacje*.
2. Build imos (np. 16.0.02.593 SR2) i lista modułów z licencji (iXCAM, Production Manager,
   Integration Server, SIM, iX Connect, rendering).
3. Czy Integration Server działa? Na jakim serwerze, jakie iBoty/konektory są skonfigurowane?
4. Czy istnieje środowisko TEST imos (osobna baza + licencja)? Jeśli nie – czy dystrybutor
   może je udostępnić?
5. Kontakt do dystrybutora imos / dostęp do iX Support Center i Academy (dokumentacja komend,
   schemat SIM XML).

## B. Dane do analizy (kopie, nie oryginały)
6. Raport z `Invoke-ImosInventory.ps1 -DeepDotNet` (stacja CAD) i bez `-DeepDotNet` (serwer IS) –
   folder `imos-inventory-*` spakowany.
7. 3–5 reprezentatywnych zleceń: kuchnia, szafa, zabudowa z szufladami i cokołem; każde jako
   kompletny folder zlecenia (DWG, FXF, PNG, `XML\`) + **dokumentacja Auftrag** (PDF/XLSX) +
   wygenerowane listy cięcia, etykiety, programy CNC.
8. 1 zlecenie z **celowym błędem** (zła okleina, kolizja, brakujący zawias) – do testu kontroli.
9. Przykładowy plik importu zamówień (XML dla SIM lub format z ERP/sklepu).
10. **Formatyzacja 5**: co to za program (producent, wersja), przykładowy plik wejściowy i opis
    pól; jak dziś przenosicie do niego dane?

## C. Baza SQL
11. Nazwa serwera/instancji i nazwa bazy imos; wersja SQL Server.
12. Zgoda IT na: snapshot lub odtworzoną kopię + login RO (skrypty w `tools/sql/`).
13. Czy dopuszczalne jest wysyłanie wyników zapytań (bez danych osobowych) do Claude?

## D. Reguły technologiczne zakładu
14. Park maszyn: piła (model), okleiniarka (min. wymiary formatki, grubości oklein),
    CNC (Homag/Biesse/SCM…, postprocesor w iXCAM).
15. Standardy: grubości płyt, plecy (HDF we wpust/nakładane), cokół (wysokość, cofnięcie),
    podcięcia, luzy frontów, zawiasy i prowadnice (producent, typy), system wierceń.
16. Lista najczęstszych błędów, które dziś wyłapuje człowiek przy kontroli zlecenia.

## E. Organizacja
17. Kto zatwierdza instalacje i przejścia faz (imię, rola)?
18. Czy Claude ma docelowo pracować na stacji CAD (Remote Control / Claude Desktop), czy na
    serwerze z dostępem do udziałów sieciowych?
