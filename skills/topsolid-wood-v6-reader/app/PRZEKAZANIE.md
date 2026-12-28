# Przekazanie pracy — paczka2bom (stan 28.12.2026)

Dla Claude Code w lokalnej sesji na komputerze Rafała. Przeczytaj w całości przed pracą.

## Co to jest
`paczka2bom.py` czyta paczki Pack&Go TopSolid Wood v6 od projektanta (Łukasz) i robi:
CSV formatek (BOM do cięcia), listę okuć xlsx + PDF w układzie IMOS „Akcesoria”, raport lakieru.
Uruchamianie: przeciągnij zip/folder paczki na `uruchom.bat` → folder `wyniki` obok paczki. Kilka paczek naraz → dodatkowo `ZBIORCZE_OKUCIA.pdf/.xlsx`.
`porownaj.bat` — porównanie dwóch CSV (stary / poprawka).

Pliki: `paczka2bom.py` (reguły, okucia, BOM), `topsolid6.py` (czytnik formatu .top/.dft),
`pdf_okucia.py` (PDF), `config/katalog_okuc.json` (katalog okuć, wagi), `zdjecia/` (zdjęcia do PDF),
`porownaj.py`. Reguły biznesowe: `REGULY_OKUCIA_BOM.md` (w paczce zip obok tego pliku; poniżej najważniejsze).
Repozytorium: GitHub `wmydh8m6sz-lab/agency-agents`, gałąź `claude/topsolid-wood-reader-skill-q5wqes`,
katalog `skills/topsolid-wood-v6-reader/` (tam też `FORMAT_TOP_V6.md` — opis formatu pliku).

Rozmawiaj z Rafałem po polsku, na „ty”, krótko.

## ZADANIE 1 (najważniejsze) — ręczne poprawki Rafała w liście zbiorczej
Folder `K:\PROJEKTY\ITODI\DOKUMENTY\WYNIKI_OBL_VII_TURA_OKUCIA` (wyniki aplikacji dla VII tury) i `K:\PROJEKTY\ITODI\DOKUMENTY`.
Jest tam plik zbiorczy, w którym Rafał ręcznie poprawiał okucia — błędów jest dużo. Sesja w chmurze nie miała dostępu do K:.
1. Znajdź plik zbiorczy i wersję niepoprawioną (daty, nazwy, kopie). K: tylko CZYTAJ — niczego tam nie zmieniaj ani nie kasuj.
2. Wypisz każdą różnicę: mebel, pozycja, ilość z aplikacji, ilość po poprawce. Sprawdź też kolory/komentarze/dopiski w Excelu.
3. Ustal, którą wersją aplikacji to policzono. Błędy naprawione 23–28.12 (niżej) oddziel od nowych — najlepiej przelicz
   te same paczki obecną wersją i dopiero wtedy porównuj.
4. Dla każdej pozostałej różnicy znajdź przyczynę w modelu / tabeli rysunku. Czego nie rozumiesz — ZAPYTAJ, nie zgaduj.
5. Dopiero potem popraw reguły i zrób regresję.

## Naprawione 23–28.12.2026
- 265A/268: okucia podzespołów liczone podwójnie (`sa_not_in_dft`). 268 i 265A nie były sprawdzone na całej paczce
  (za duże dla chmury) — sprawdź: 265A+265B = 25 prowadników, 268 Rafix = 78.
- Sekura, Ericson, ograniczniki frontu, siłowniki, konfirmaty, drążki z podzespołów (202B) są na liście. Okucie spoza katalogu
  trafia na listę z nazwą z rysunku. Okucie z modelu, którego brak w tabeli rysunku, jest dodawane (281A: 8 zawiasów).
- Zawiasy bez TIP-ON: co drugi na drzwiach z hamulcem (2→1/1, 3→2/1, 4→2/2, 5→3/2, 6→3/3), liczba na drzwi = parametr `nz`.

## Pytania bez odpowiedzi (zapytaj przy okazji)
- Ericson: kod 267.05.702 wzięty tylko z nazwy pliku modelu, waga nieznana.
- Sprzęgło Tandem: listy z Google Drive mają 1 na szufladę, aplikacja 2 (lewe + prawe).
- Ile krótkich wkrętów euro na mocowanie drążka (265A).
- Zawias bez hamulca: czy 71T3550/3650/3750, jaka waga.
- 202B: kontrola z 29.11 ma 131 minifixów, aplikacja 138 — przyczyna nieznana.

## Druga otwarta sprawa — kołki z bryły
Rafał chce liczenia okuć z modelu, nie formuł. Kołki 8×35: obecnie max(model, formuła z arkusza itodi) —
Rafał zgodził się „niech będzie więcej niż mniej”. W 266 w podstawie fizycznie 10 kołków, w modelu
tylko 4 obiekty kołków + 10 operacji wiercenia Ø8,5 (otwory bez kołków). Liczenie z otworów nie zgadza się
na innych meblach (duplikaty operacji). Nie wdrażać formuł „na sztywno” (np. 10 na podstawę) — Rafał odrzucił.

## Najważniejsze reguły (szczegóły w REGULY_OKUCIA_BOM.md)
- Okucia szuflad (minifix, trzpień, kołek: 8 na szufladę) w osobnej tabelce PDF. Bez zaślepek minifix w ogóle.
- Regulator frontu nie na liście (montowany we froncie), ale śruba M4×25: 2 na szufladę. Sprzęgło Tandem 2 na szufladę.
- Prowadnice zawsze na wkrętach 3,5×16 (nie eurowkręty). NS-45: 3 wkręty 3,5×16, bez muf. Opakowanie 220 g.
- Plecy HDF 3 mm: stabilizator WZ-SCTYLPR-WK co 30 cm obwodu. Odbojniki 356.22.420 na fronty nakładane: co 60 cm dłuższego boku, min. 2.
- Rafix: kolor obudowy wg dekoru korpusu (RAFIX_REG; beżowy = U115).
- Zawieszki boków 290.54.900/901: komplet = zawieszka + płytka 290.54.909 + 3 kołki rozporowe 8×60 + 3 wkręty 5×60
  + 2 wkręty 4×40; zawieszki i 4×40 0 g (jadą wkręcone).
- TIP-ON: reling synchronizacji 3/4 na szufladę, długość = światło (SW komponentu TANDEM) − 39 mm.
- Mufy M8 tylko do katarzynek (formuła arkusza przesunięta po dopisaniu uchwytów Como).

## Zasady pracy
- Nie commituj danych klienta (paczek, CSV, PDF) ani pakietu aplikacji IMOS (KondorApp — zawiera loginy).
- `zdjecia/` nie idzie do repozytorium (gitignore).
- Po każdej zmianie: regresja na znanych paczkach, potem nowy wynik dla Rafała.
