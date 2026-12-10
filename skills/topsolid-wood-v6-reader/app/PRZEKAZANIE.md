# Przekazanie pracy — paczka2bom (stan 07.12.2026)

Dla Claude Code w lokalnej sesji na komputerze Rafała. Przeczytaj w całości przed pracą.

## Co to jest
`paczka2bom.py` czyta paczki Pack&Go TopSolid Wood v6 od projektanta (Łukasz) i robi:
CSV formatek (BOM do cięcia), listę okuć xlsx + PDF w układzie IMOS „Akcesoria”, raport lakieru.
Uruchamianie: przeciągnij zip/folder paczki na `uruchom.bat` → folder `wyniki` obok paczki. Kilka paczek naraz → dodatkowo `ZBIORCZE_OKUCIA.pdf/.xlsx`.
`porownaj.bat` — porównanie dwóch CSV (stary / poprawka).

Pliki: `paczka2bom.py` (reguły, okucia, BOM), `topsolid6.py` (czytnik formatu .top/.dft),
`pdf_okucia.py` (PDF), `config/katalog_okuc.json` (katalog okuć, wagi), `zdjecia/` (zdjęcia do PDF),
`porownaj.py`. Reguły biznesowe: `REGULY_OKUCIA_BOM.md` w repozytorium (poniżej najważniejsze).
Repozytorium: GitHub `wmydh8m6sz-lab/agency-agents`, gałąź `claude/topsolid-wood-reader-skill-q5wqes`,
katalog `skills/topsolid-wood-v6-reader/` (tam też `FORMAT_TOP_V6.md` — opis formatu pliku).

Rozmawiaj z Rafałem po polsku, na „ty”, krótko.

## ZADANIE OTWARTE — projekt 268: podwójne okucia z podzespołów
Funkcja `subassembly_hw()` w `paczka2bom.py` rozwija podzespoły `TYPE_SA` z tabeli części (otwiera ich plik .top
z paczki, mnoży okucia przez liczbę wystąpień) i DOKŁADA je do okuć z tabeli rysunku (`hw` z `ts.dft_tables`).
- 266 (podstawa z szablonu `_szablony/podstawa u.top`): tabela rysunku NIE zawiera okuć podstawy → dodanie
  4 minifixów było dobre (korpus 20, szuflady 32 — potwierdzone przez Rafała).
- 202B: rysunek bez tabeli okuć → wszystko z podzespołów, dobrze.
- 268: tabela rysunku JUŻ zawiera okucia podzespołów s1/s2/s3 („ZŁOŻENIE mcn=2 … p1=930mm”) → program
  liczy je drugi raz: Rafix 156 zamiast 78, minifix 174 zamiast 90, kołki, zawiasy, prowadniki, Tandem też podwójnie.
Do zrobienia: rozpoznać, kiedy tabela rysunku/tabela części już zawiera zawartość podzespołu (porównaj 266 i 268:
liczby w `hw` vs `ts.parts_table` vs suma z podzespołów; flagi typu `$show_bom_detail` / `$is_transparent_from_bom`
przy podzespole) i dodawać tylko to, czego brakuje. Sprawdzić regresję: 256, 242, 243, 202B, 266, 267 bez zmian.
Paczka 268: folder `TK46_268_K` na tym komputerze. Pozostałe paczki Rafał ma lokalnie lub na Google Drive.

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
