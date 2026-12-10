# paczka2bom — paczka TopSolid 6.21 → BOM, okucia, lakier

## Windows (najprościej)
1. Zainstaluj Pythona 3 z python.org (zaznacz „Add python.exe to PATH”).
2. Skopiuj folder `app` na dysk, np. `C:\paczka2bom`.
3. Przeciągnij paczkę zip od projektanta (albo folder z `toc.dat`) na `uruchom.bat`.
   Za pierwszym razem doinstaluje `numpy` i `openpyxl`. Wyniki: folder `wyniki` obok paczki.
   Można przeciągnąć kilka/kilkanaście paczek naraz (zaznacz wszystkie zipy → przeciągnij na `uruchom.bat`):
   każdy mebel dostaje swoje pliki, a dodatkowo powstaje `ZBIORCZE_OKUCIA.pdf` i `ZBIORCZE_OKUCIA.xlsx`
   (suma okuć wszystkich mebli + arkusz „Rozbicie na meble”). Błąd w jednej paczce nie zatrzymuje pozostałych
   (opis błędu w `BLAD_<paczka>.txt`, a w zbiorczym PDF uwaga „NIE POLICZONO”).
   Tydzień TK jest podpowiadany z daty projektu; inny podasz z wiersza poleceń: `py paczka2bom.py 256.zip --tk 47`.

```
pip install numpy openpyxl reportlab pillow
python paczka2bom.py 256.zip [267.zip ...] [--tk 46] [--out wyniki]
```
Wejście: zip „Pack and Go” od projektanta (albo rozpakowany folder z `toc.dat`). Pliki źródłowe są tylko czytane.

Wyjście:
- `TK<tk>_<projekt>.CSV` — BOM do formatyzacji (układ eksportu TopSolid, `;`, cp1250),
- `TK<tk>_<projekt>_OKUCIA.pdf` — lista okuć w układzie „Akcesoria” z IMOS (zdjęcia z folderu `zdjecia/`, nazwa pliku = kod
  okucia, logo `_LOGO.jpg`; folder nie jest w repozytorium — dostarczany razem z aplikacją),
- `TK<tk>_<projekt>_OKUCIA.xlsx` — arkusze „Okucia” (katalog `config/katalog_okuc.json`, wagi, waga paczki),
  „Lakier” (m², kg) i „Uwagi” (notatki z rysunku + rzeczy do sprawdzenia).

## Porównanie dwóch BOM-ów (poprawki)
Zaznacz dwa pliki CSV (stary i nowy, np. od Łukasza) i przeciągnij je **razem** na `porownaj.bat`
(albo `python porownaj.py STARY.CSV NOWY.CSV`). Za nowy uznawany jest plik z „popraw” w nazwie, inaczej młodszy.
Wynik `POROWNANIE_<stary>_vs_<nowy>.xlsx` obok nowego pliku, arkusze:
- **Zmienione** — inny wymiar / materiał / okleiny; też elementy z nowym numerem dopasowane po oznaczeniu i wymiarze,
  w tym podział elementu na dwa (np. wieniec 1004 → 620 + 348),
- **Dodane**, **Usunięte** (przy BOM-ie samej poprawki: „Nieobecne w nowym” — zwykle bez zmian),
- **Nowy numer** (ten sam wymiar), **Bez zmian**,
- **Uwagi** — błędy w CSV: materiał przeciągnięty w Excelu (ED W1000 18, 19, 20…), okleina na plecach, „ASSEMBLY”.

Reguły: `../REGULY_OKUCIA_BOM.md`, format plików: `../FORMAT_TOP_V6.md`.

Walidacja względem CSV z TopSolid: 256 — 41/41, 242 — 23/23, 243 — 74/74, 202 — 77/80 formatek (3 plecy z komponentu
bez wymiaru → uwagi) (indeks, nazwa, wymiary, materiał, okleiny),
lakier 243 = 19,35 m² → 6,5 kg. Różnice celowe: grubości zamiast dat, cokół P oklejany dookoła, lakierowane → PCV_2MM,
„HDF biały” → HDF_03_BIAŁY. Formatki bez ramy rozkroju (np. DF w 242) mają DL/SZER z reguły i są wypisane w „Uwagach”.
