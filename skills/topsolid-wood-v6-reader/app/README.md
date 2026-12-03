# paczka2bom — paczka TopSolid 6.21 → BOM, okucia, lakier

```
pip install numpy openpyxl
python paczka2bom.py 256.zip [--tk 46] [--out wyniki]
```
Wejście: zip „Pack and Go” od projektanta (albo rozpakowany folder z `toc.dat`). Pliki źródłowe są tylko czytane.

Wyjście:
- `TK<tk>_<projekt>.CSV` — BOM do formatyzacji (układ eksportu TopSolid, `;`, cp1250),
- `TK<tk>_<projekt>_OKUCIA.xlsx` — arkusze „Okucia” (katalog `config/katalog_okuc.json`, wagi, waga paczki),
  „Lakier” (m², kg) i „Uwagi” (notatki z rysunku + rzeczy do sprawdzenia).

Reguły: `../REGULY_OKUCIA_BOM.md`, format plików: `../FORMAT_TOP_V6.md`.

Walidacja (projekt 256): 41/41 formatek, materiały i okleiny zgodne z CSV TopSolid; 2 fronty z poziomym usłojeniem
mają zamienione DL/SZER (kierunek słojów jeszcze nieodczytany z pliku — patrz arkusz „Uwagi”).
