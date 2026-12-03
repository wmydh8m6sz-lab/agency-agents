# paczka2bom — paczka TopSolid 6.21 → BOM, okucia, lakier

## Windows (najprościej)
1. Zainstaluj Pythona 3 z python.org (zaznacz „Add python.exe to PATH”).
2. Skopiuj folder `app` na dysk, np. `C:\paczka2bom`.
3. Przeciągnij paczkę zip od projektanta (albo folder z `toc.dat`) na `uruchom.bat`.
   Za pierwszym razem doinstaluje `numpy` i `openpyxl`. Wyniki: folder `wyniki` obok paczki.
   Tydzień TK jest podpowiadany z daty projektu; inny podasz z wiersza poleceń: `py paczka2bom.py 256.zip --tk 47`.

```
pip install numpy openpyxl reportlab pillow
python paczka2bom.py 256.zip [--tk 46] [--out wyniki]
```
Wejście: zip „Pack and Go” od projektanta (albo rozpakowany folder z `toc.dat`). Pliki źródłowe są tylko czytane.

Wyjście:
- `TK<tk>_<projekt>.CSV` — BOM do formatyzacji (układ eksportu TopSolid, `;`, cp1250),
- `TK<tk>_<projekt>_OKUCIA.pdf` — lista okuć w układzie „Akcesoria” z IMOS (zdjęcia z folderu `zdjecia/`, nazwa pliku = kod
  okucia, logo `_LOGO.jpg`; folder nie jest w repozytorium — dostarczany razem z aplikacją),
- `TK<tk>_<projekt>_OKUCIA.xlsx` — arkusze „Okucia” (katalog `config/katalog_okuc.json`, wagi, waga paczki),
  „Lakier” (m², kg) i „Uwagi” (notatki z rysunku + rzeczy do sprawdzenia).

Reguły: `../REGULY_OKUCIA_BOM.md`, format plików: `../FORMAT_TOP_V6.md`.

Walidacja względem CSV z TopSolid: 256 — 41/41, 242 — 23/23, 243 — 74/74 formatek (indeks, nazwa, wymiary, materiał, okleiny),
lakier 243 = 19,35 m² → 6,5 kg. Różnice celowe: grubości zamiast dat, cokół P oklejany dookoła, lakierowane → PCV_2MM,
„HDF biały” → HDF_03_BIAŁY. Formatki bez ramy rozkroju (np. DF w 242) mają DL/SZER z reguły i są wypisane w „Uwagach”.
