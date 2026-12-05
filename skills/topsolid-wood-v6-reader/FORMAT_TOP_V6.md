# Format plików TopSolid v6.21 (.top / .dft) — notatki z inżynierii wstecznej

Stan: 2026-12-03, wersja dokumentu TopSolid 620248, projekt testowy 256 (paczka „Pack and Go”).
Wszystkie ustalenia zweryfikowane na referencyjnym BOM z TopSolid (41/41 elementów).

## Paczka
- `toc.dat` (UTF-16, TAB): `$PROJECT_TOC_PATH` → główny `.dft`; `.top` o tej samej nazwie obok.
  Biblioteki komponentów: `$PROJECT_TOC_USER_COMPONENT`. Wersja: `$TOPSOLID_PROJECT_TOC_VERSION`.
- `materials/topmaterials.xml` — materiały użytkownika (np. `##%MOJE%MDF_18_L`, `HDF_03_BIAŁY`).
- `*.cat` — katalogi wariantów (UTF-16, TAB).

## Kontener
`TOPCOMPRESS_V1.0` + bloki `[u32 raw_size][u32 packed_size][zlib]`, raw 128 KiB.
Napisy: `[u32 liczba_znaków][UTF-16LE]`. Liczby: double LE w **metrach**.

## .top — złożenie
1. **Tabela części** (początek pliku): 22 kolumny (OBJECT_TYPE, TEMPLATE_PATH, COMPO_*, NB_OCCURRENCES,
   DESIGNATION, REFERENCE, MATTER, COATING, SUPPLIER…), wartości typowane (1 = string, 2 = u32).
   TYPE_PART = formatka, TYPE_STD = okucie z biblioteki, TYPE_SA = podzłożenie.
2. **Rekordy elementów**: napis klasy `D_ELT`, za nim typ (`#part`, `#shape`, `#drilling operation`…).
   **Identyfikator elementu (INDEKS_ELEMENTU z BOM) = u32 pod offsetem +18 od początku napisu `D_ELT`.**
   - `#part` — formatka korpusu (31 w projekcie 256).
   - `#shape` z `$property_bom_image` i `$designation` — formatka z komponentu (np. skrzynka szuflady).
   - kolejne napisy rekordu: materiał bazowy (`$acer`, `##$wood%mdf_mel_white`, `##%MOJE%MDF_18_L`),
     wykończenie (`PU1802 ochre`, `HDF biały 3mm`), `$designation` (+ wartość, jeśli lokalna).
3. **Gabaryt**: 6 double (xmin,xmax,ymin,ymax,zmin,zmax) w układzie złożenia, w obrębie rekordu
   (także w `$enclosing_XY_surface`, `$valorisation_property`, `$nesting_info_property`).
4. **Rama rozkroju** `$sawing-up_frame_property` leży w rekordzie **przed** rekordem D_ELT formatki.
   58 B za początkiem nazwy: origin(3) + oś X(3) + oś Y(3) double. **Oś X ramy = kierunek DL (słoje).**
   Zweryfikowane: 256 41/41, 242 21/23, 243 68/74 (pozostałe bez ramy → reguła + ostrzeżenie).
4a. **Oznaczenie formatki**: inline `$designation`, tabela OZNACZENIE/IDENTYFIKATOR_ELEMENTU w .dft,
   etykiety strzałek w .dft (pary „OZN”, „indeks”), `#shape` tuż przed `#part` o tym samym przekroju,
   ostatecznie inna formatka o tym samym wykończeniu i przekroju.
4b. Wykończenie (dekor) to pierwszy napis rekordu pasujący do kodu dekoru (`U504 ST9…`) — przed nim bywa `Aspect`.
5. Parametry `D_PARAM*`: nazwa systemowa, `$designation`, wartość double.
6. Okucia: `$STD=<biblioteka>\<rodzina>\<typ>#V=<wariant>#I=<wersja>#R=NR.top`, właściwości `$reference`,
   `$supplier`, `$matter`, `$Variant=…;$Code=…`.

## .dft — rysunek
Ten sam kontener. Teksty jako `R_TEXT` → wartość → nazwa czcionki:
- tabela „OZNACZENIE / IDENTYFIKATOR_ELEMENTU” (kolumnami) → **oznaczenie każdej formatki po indeksie**,
- tabela „NAZWA / ILOŚĆ” → okucia z ilościami,
- notatki (Arial) → materiały/kolory/lakiery („korpus: PU1802 ochre”, „nogi: NS45…”),
- etykiety strzałek (IsonormD) → pary oznaczenie + indeks, wymiary.

## Czego nie ma w paczce (konfiguracja stacji TopSolid / szablon eksportu)
- kody materiału w BOM (`ED PU1802 18`), okleiny (`PCV_1MM_1`), numer `TK46` → potrzebna tabela mapowań.

## Lista formatek BOM: rekordy D_SH_OP_ROOT (202)
Każda formatka BOM ma rekord `D_SH_OP_ROOT`, po którym idą `$property_bom_image`, `##…materiał bazowy`, wykończenie;
id elementu = u32 pod offsetem +41 od początku napisu `D_SH_OP_ROOT` (`topsolid6.bom_roots`). Elementy z komponentów
(np. `PLECY#V=ST_wpust_x2`) mają tylko ten rekord, bez `D_ELT` i bez gabarytu w pobliżu — aplikacja wypisuje je w uwagach
„FORMATKI BEZ WYMIARU” (202: B 6317, 8061, 8064).
Okucia/elementy kupowane z `$designation` (uchwyt drewniany, „Mocowanie drążka”, DOWEL, TRZPIEŃ, `$steel`) są odrzucane
z formatek (`_NOT_PANEL`). Sieroty bez oznaczenia o przekroju pasującym do dwóch oznaczeń (blenda i cokół 50×18) dostają
oznaczenie elementu o najbliższym numerze.
