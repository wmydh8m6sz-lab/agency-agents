# Reguły biznesowe: BOM formatek i okucia (itodi / KONDOR)

Źródła: projekty 256 (TK46) i 242 (TK44): CSV z TopSolid, arkusz `*_TODI_OKUCIA_WAGA_ZAPAS.ods`, rysunki PDF; projekt 243 (tylko PDF).

## BOM do formatyzacji (format CSV z TopSolid, `;`, cp1250)
Kolumny: NAZWA;INDEKS_ELEMENTU;KOLEKCJA;NAZWA_PRODUKTU;KOMENTARZ;DL;SZER;GR;MATERIAL;ILOSC;SLOJE;OB1;OB2;OB3;OB4;DLN;SZERN;CAM_FILE_NAME;CAM_FILE_NAME2
- NAZWA = `<OZN>_<INDEKS>_A`, KOLEKCJA = `<OZN> `, NAZWA_PRODUKTU = `TK<tydzień>_<nr projektu>`.
- TK = tydzień kalendarzowy nadawany przez projektanta (256: utworzono 09/11/2026 → ISO tydz. 46 = TK46).
- ILOSC = 1 (każdy element osobno), SLOJE = TAK, DLN/SZERN = DL/SZER.
- **Okleiny (potwierdzone przez użytkownika):** CC_T, CC_P → OB1 (jedna długa krawędź); HDF i DOL (dna) → brak;
  reszta → OB1–OB4 dookoła. W 242 cokół P ma tylko OB1 (do potwierdzenia jako reguła).
- Okleina = PCV_1MM_1; materiał: `ED <dekor> 18` dla płyt dekoracyjnych 18 mm (PU1802, U504…), `HDF_03_<kolor>`, `MDF_10_L`.
- Uwaga: w CSV 242 grubości 3 i 10 mm są uszkodzone jako daty („1.03.2000”, „1.10.2000”) — aplikacja ma pisać liczby.

## Lakier
Opis na rysunku w notatce materiałowej, np. 243: „fronty i blendy: MDF NCS S 2005-Y60, G25”.
Lakierowane = elementy z grup wskazanych w notatce (fronty, blendy) gdy materiał to MDF + kolor NCS/RAL.

## Arkusz okuć — zrekonstruowana logika (kolumny J–N „RODZAJ”)
Dane wejściowe: COKÓŁ (liczba cokołów), WANDE (liczba ścianek), ILOŚĆ/SZT dla MINIFIX i KOŁEK,
DRZWICZKI, UCHWYTY, KOŁKI POD ŁĄCZNIK, ŁĄCZNIK MINIFIX, PROWADNIK H3/BLIŹNIACZY, WYSOKOŚĆ/SZEROKOŚĆ/Plecy (SEKURA).
- Minifix złączka = cokół×3 + ścianki×(minifix/ściankę) + łącznik_minifix×2
- Minifix trzpień = złączka − łącznik×2; zaślepka = złączka − minifix_cokołu; trzpień podwójny = łącznik
- Rafix trzpień = Rafix biała + Rafix nikiel
- Tip-ON długi = Tip-ON adapter = drzwiczki − uchwyty
- Kołek 8×35 = cokół×4 + ścianki×6 + kołki pod łącznik
- Prowadnik 173L8100 = Σ zawiasów − H3 − bliźniacze; 173L8130 = bliźniacze
- Regulator frontu = 2 × (pary prowadnic Tandem TIP-ON + BM); wkręt euro 6×10 = 6 × pary prowadnic
- Wkręt 4×16 = adapter TIP-ON×2 + zawiasy×2 + kątownik×2 + uchwyty×2
- Waga: waga jednostkowa × ilość; prowadnice Tandem wg długości (tabela IFS); opakowanie wg liczby paczek.
- Zawiasy: wpuszczane + TIP-ON → 70T3750.TL (bez sprężyny); nakładane z BM → 71B3550.

## Rozbieżności model ↔ arkusz (do wyjaśnienia)
| | 256 model | 256 arkusz | 242 model | 242 arkusz |
|---|---|---|---|---|
| Mimośród / złączka Minifix | 58 | 54 | 30 | 6 |
| Trzpień | 58 | 42 | 30 | 6 |
| Kołek 8×35 | 86 | 74 (ręcznie; formuła 50) | 36 | 20 |
| Rafix | 36 | 36 | 8 | 0 |
| Przelotka 80×80 | 6 | 5 | – | – |
