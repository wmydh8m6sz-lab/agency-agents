# Reguły biznesowe: BOM formatek i okucia (itodi / KONDOR)

Źródła: projekty 256 (TK46) i 242 (TK44): CSV z TopSolid, arkusz `*_TODI_OKUCIA_WAGA_ZAPAS.ods`, rysunki PDF; projekt 243 (tylko PDF).

## BOM do formatyzacji (format CSV z TopSolid, `;`, cp1250)
Kolumny: NAZWA;INDEKS_ELEMENTU;KOLEKCJA;NAZWA_PRODUKTU;KOMENTARZ;DL;SZER;GR;MATERIAL;ILOSC;SLOJE;OB1;OB2;OB3;OB4;DLN;SZERN;CAM_FILE_NAME;CAM_FILE_NAME2
- NAZWA = `<OZN>_<INDEKS>_A`, KOLEKCJA = `<OZN> `, NAZWA_PRODUKTU = `TK<tydzień>_<nr projektu>`.
- TK = tydzień kalendarzowy nadawany przez projektanta; aplikacja tylko podpowiada (256: utworzono 09/11/2026 → ISO tydz. 46 = TK46).
- ILOSC = 1 (każdy element osobno), SLOJE = TAK, DLN/SZERN = DL/SZER.
- **Okleiny (potwierdzone przez użytkownika):** CC_T, CC_P → OB1 (jedna długa krawędź); HDF i DOL (dna) → brak;
  reszta (w tym cokół P) → OB1–OB4 dookoła (potwierdzone; CSV 242 z P tylko OB1 traktujemy jako wyjątek/błąd).
- 243: fronty FR z MDF_18_L (lakierowane) — bez okleiny; blenda MDF_18_L → PCV_2MM dookoła; listwa blendy → 3 krawędzie.
- Okleina = PCV_1MM_1; materiał: `ED <dekor> 18` dla płyt dekoracyjnych 18 mm (PU1802, U504…), `HDF_03_<kolor>`, `MDF_10_L`.
- Uwaga: w CSV 242 grubości 3 i 10 mm są uszkodzone jako daty („1.03.2000”, „1.10.2000”) — aplikacja ma pisać liczby.

## Lakier (potwierdzone przez użytkownika)
Opis na rysunku w notatce materiałowej, np. 243: „fronty i blendy: MDF NCS S 2005-Y60, G25”.
Lakierowane = surowe MDF bez dekoru (materiał MDF_<gr>_L) lub kolor NCS/RAL.
- lakierujemy **dwustronnie + krawędzie**; wydajność **1 kg ≈ 3 m²**,
- elementy lakierowane **gładkie** (np. blenda) mają okleinę **PCV_2MM** dookoła,
- fronty lakierowane **frezowane** — **bez okleiny**; rozpoznanie: oznaczenie frontu (FR/DF) + kod wzoru frezu
  w opisie materiału (np. „MDF NCS S 2005-Y60, **G25**”). Potwierdzone przez użytkownika, zgodne z CSV 243.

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

## Ilości okuć: obowiązuje model (potwierdzone: „powinno być 30 minifix” w 242)
Aplikacja bierze ilości z tabeli NAZWA/ILOŚĆ rysunku i z tabeli części `.top`, a pozycje pochodne liczy formułami arkusza:
zaślepka = złączki − 3×cokół; trzpień Rafix = Rafix; Rafix NIKIEL, gdy `$Code=` komponentu zawiera „Nikiel”;
mufa M8 = wkręt M6 = 2×(poz.73, 86) + 3×(poz.76–79) + poz.81–82 (NS-45, poz.80, bez muf — patrz niżej);
wkręt 4×16 nóżki = 4×(poz.74–75) + 3×(poz.83–85).

## Minifix (potwierdzone przez użytkownika na 256)
256: 7 boków × 6 + 2 szuflady × 8 + 2 łączenia blatów × 6 (po 3 trzpienie podwójne).
Model: MIMOSROD 58 (boki + szuflady), TRZPIEN 58, podwójny 6 → **złączki = MIMOSROD + 2 × podwójny = 70**,
trzpienie pojedyncze = TRZPIEN = 58, podwójne = 6. Dawny arkusz (54/42) pomijał szuflady.

## Zaślepki, kołki, przelotki (potwierdzone przez użytkownika)
- Zaślepka Minifix = liczba złączek (decyzja magazynowa: wyprzedać zapas).
- Kołek 8×35 (256): 6/bok + 8/szuflada + 4/łączenie blatów + 4/plecy 18 mm (+ 4/cokół z arkusza) = 90.
  243 (użytkownik): 4/cokół, 6/bok (wieniec w tym), blendy 21 szt. → listwa blendy: round(L/400) kołków (2560→6, 2300→6, 1150→3).
  Aplikacja bierze max(model, formuła): 256 → 90 (model 86), 242 → 36, 243 → 153 (= model = formuła).
- Przelotki: z modelu — 256: 6 × 80×80 (plecy) + 4 × 51×180 (blaty).

## Rozbieżności model ↔ arkusz (do wyjaśnienia)
| | 256 model | 256 arkusz | 242 model | 242 arkusz |
|---|---|---|---|---|
| Mimośród / złączka Minifix | 58 | 54 | 30 | 6 |
| Trzpień | 58 | 42 | 30 | 6 |
| Kołek 8×35 | 86 | 74 (ręcznie; formuła 50) | 36 | 20 |
| Rafix | 36 | 36 | 8 | 0 |
| Przelotka 80×80 | 6 | 5 | – | – |

## Projekt 243 — arkusz zgodny z modelem
Model (tabela z rysunku): mimośród 143, trzpień 143, Rafix20 90, 173l8100 30, dowel 153, drążek 5, uchwyt 6.
Arkusz: złączka 143 (=11×3+2 + 18 ścianek×6), trzpień 143, Rafix 90, 173L8100 30, zawias 71B3550 30, kołek 166.
Wniosek roboczy: blok J–N służy do dopasowania arkusza do ilości z modelu (poprawki +2/+3).
Lakier 243: materiał MDF_18_L = do lakieru (kolor z notatki rysunku: NCS S 2005-Y60, G25);
FR 6 szt. 17,32 m² (2 strony) + 0,67 m² obrzeży, blenda 4 szt. 1,04 m² + 0,32 m²; razem 19,35 m².

## Materiał z rysunku
Gdy model nie daje materiału (część komponentu z „#18”, „Aspect”, pusty opis), materiał brany z notatek rysunku
„część: opis”: FR/DF → „fronty/drzwi”, blendy → „blend…”, B → „plecy…” (3 mm → wpis z HDF), P → „cokół” lub „korpus”,
reszta → „korpus”. Opis → kod: NCS/RAL → MDF_<gr>_L, HDF + kolor → HDF_03_<KOLOR>, dekor (U702, PU1802) → ED <dekor> <gr>.
Każde takie przypisanie i każdy brak materiału trafia do „Uwag”.

## Reguły przejęte z KondorApp (lista_okuc.py, lakiery.py)
- Zaślepka Minifix: kolor wg dekoru korpusu (biała 262.24.751, czarna 262.24.359, jasno-/ciemnoszara — bez kodu);
  dekor bez reguły → ciemnoszara + uwaga. Dekory itodi (PU1802, U504, U702) nie mają jeszcze reguł.
- Rafix 20/16: kolor obudowy wg dekoru korpusu (biały 263.10.703 5,25 g, niklowany 263.11.703 12,57 g, czarny,
  szary metaliczny, brązowy, kremowy); brak reguły → niklowany + uwaga.
- Lakier: mat/półmat (np. G25) 3 m²/kg, połysk 2 m²/kg; zamówienie w górę co 0,5 kg; katalizator 50 %, rozpuszczalnik 20 %;
  baza biała/bezbarwna wg RAL (NCS — do uzupełnienia); RAL 9005 i 9003 na stanie (nie zamawiać).
- „G25” = półmat (stopień połysku), NIE frez.
- Front frezowany: na rysunku ramka na froncie; w modelu operacja kieszeni `$pocket_machining_property` w rekordzie frontu
  (243: 6/6 FR; 256, 242: 0 frontów gładkich). Frezowany → bez okleiny; gładki lakierowany → PCV_2MM.
- Dekory itodi PU1802, U504, U702 → zaślepki CZARNE, Rafix CZARNY (użytkownik). Zaślepki jasno-/ciemnoszare: sam kolor, bez kodu.
- NCS S 2005-Y60 → baza biała.
- Prowadnice Tandem: zawsze wkręt 3,5×16 (zmiana 04.12.2026, bez eurowkrętów); ilość na parę wg długości
  (270:8, 300:6, 350:6, 400:8, 450:8, 500:6, 550:6, 600:8 — tabela z lista_okuc.py).
- Wkręty do zawiasów i adapterów TIP-ON: **3,5×16 (017.35.637)**, 2 na zawias i 2 na adapter (jak w IMOS).
  Wkręty 4×16 tylko do uchwytów (2/uchwyt) i nóżek.
- Lista okuć w PDF w układzie IMOS „Akcesoria” (pdf_okucia.py).

## Uwagi Rafała do 256 (04.12.2026)
- Sprzęgło TANDEM T51.1700.04 (Blum): 2 szt. (lewe + prawe) na szufladę.
- Regulatora frontu 295.1000 nie dajemy do okuć — regulatory są montowane we fronty na produkcji (04.12.2026). Śruba M4×25 łeb podkładkowy (022.35.252) zostaje: 2 na szufladę.
- Nóżka NS-45: 3 wkręty 3,5×16 na sztukę (10 nóżek → 30), bez muf M8 / wkrętów M6.
- Wkręt 3,5×16 zbiorczo: zawiasy, adaptery TIP-ON, prowadnice (gdy fi3), nóżki NS-45.
- Opakowanie + instrukcja + dodatki: 220 g.
- Okucia skrzynek szuflad w osobnej tabelce (tylko minifix i kołki): złączka + trzpień 8 szt. i kołki 8×35 8 szt. na
  szufladę — odjęte od listy głównej. Do szuflad NIE dajemy zaślepek: zaślepki = wszystkie złączki − złączki w szufladach
  (256: 70 − 16 = 54).
- Sprzęgło TANDEM waży 0 g (jak w KondorApp, BEZ_WAGI).
- Pozycje bez wagi w katalogu trafiają do uwag „Brak wagi…”.
- **Zaślepek do minifix nie dajemy wcale** (zmiana 04.12.2026, zastępuje „zaślepki = złączki”).
- Stabilizator ściany tylnej GTV WZ-SCTYLPR-WK: na plecy HDF 3 mm, co 30 cm po obwodzie — ceil(2×(DL+SZER)/300) na plecy.
- Odbojnik samoprzylepny przezroczysty 10×3 mm (Häfele 356.22.420): tylko fronty NAKŁADANE (drzwi FR i fronty szuflad DF);
  na front ceil(dłuższy bok / 600 mm), min. 2 (stała ODBOJ_CO); np. 2527 mm → 5 szt. Nakładane/wpuszczane wg typu zawiasów,
  bez zawiasów wg opisu na rysunku; gdy brak — nakładane z uwagą.

## BOM — uzupełnienia z projektu 202 (05.12.2026)
- Blenda z płyty (nie lakierowana): 3 krawędzie PCV_1MM_1, listwa blendy (schowana) bez okleiny. Blenda lakierowana:
  PCV_2MM dookoła, listwa blendy 3 krawędzie (243).
- Plecy z forniru (FORNIR_19_MDF): bez okleiny PCV.
- Materiał z modelu w postaci kodu (HDF_03_BIAŁY) przepisywany bez zmian.
- 202 vs CSV Łukasza: 77/80 formatek, różnice tylko cokoły (u nas dookoła — celowo); 3 plecy z komponentu bez wymiaru w uwagach.

## Okucia z podzespołów (266, 07.12.2026)
- Podzespoły `TYPE_SA` w tabeli części (np. „Podstawa” z `_szablony/podstawa u.top`, ramy blend, „ZŁOŻENIE mcn=…”,
  „nastawka”) TopSolid liczy jako 1 sztukę — ani tabela części, ani tabela okuć na rysunku NIE zawiera ich okuć.
  Aplikacja otwiera plik podzespołu z paczki, bierze jego tabelę części (rekurencyjnie) i dolicza okucia × liczba wystąpień.
  Formatki podzespołu są już w modelu głównym. Okucia biblioteczne zapisane jako złożenie (`$STD=…RAFIX…`, kołki) są liczone
  jako okucia, nie rozwijane. Każdy podzespół dostaje wpis w uwagach; brak pliku w paczce → uwaga „NIE policzono”.
- 266: korpus 16 + 4 minifixy z podstawy = 20 (zgodnie z Rafałem), szuflady 32.
- 202B (rysunek bez tabeli okuć): okucia w całości z podzespołów.
- Kilka typów zawiasów w jednym meblu liczone osobno (202B: nakładane 25, bliźniacze 14, wpuszczane 7 = 46 prowadników).
- Uchwyt „Viefe Como” z tabeli rysunku rozpoznawany (poz. 76).
- Mufy M8 / wkręty M6: formuła arkusza itodi (=F77*2+F90*2+SUM(F80:F84)*3+SUM(F85:F86)) po dopisaniu uchwytów Como
  łapała poz. 76–77 (uchwyty) jako nóżki. Teraz: 2×(poz.73, 86) + 3×(poz.78–79) + poz.81–82; NS-45 bez muf.


## Rafix beżowy, zawieszki boków, reling synchronizacji (267, 07.12.2026)
- Kolor obudowy Rafix wg korpusu — reguły z KondorApp (lista_okuc.py, RAFIX_REG) + nowy kolor **beżowy**: U115 / „beżowy”
  (267: Egger Carat beżowy U115 St9).
- Zawieszka boku Häfele 290.54.900 (prawa) / 290.54.901 (lewa) z tabeli rysunku („290.54.90x+290.54.909”) — komplet na
  zawieszkę: zawieszka + płytka montażowa 290.54.909 + 3 kołki rozporowe 8×60 + 3 wkręty 5×60 (018.20.189)
  + 2 wkręty 4×40 do przykręcenia zawieszki do boku. Zawieszki i wkręty 4×40 0 g (jadą wkręcone w meblu).
  (KondorApp: „Camar: 3 kołki + 3 wkręty na zawieszkę”). Różna liczba lewych i prawych → uwaga.
- Prowadnice Tandem z TIP-ON → reling synchronizacji 3/4, 1 na szufladę, długość = światło szuflady − 39 mm.
  Światło = parametr SW komponentu TANDEM#V=1 (267: SW=0,928 → 889 mm; 256: 495 → 456 mm).
- Kołki 8×35: zostaje większa z liczb model / formuła („niech będzie więcej niż mniej”, Rafał 07.12.2026).

## Podzespoły a tabela okuć na rysunku (265A, 268)
Tabela okuć na rysunku bywa z rozwiniętymi podzespołami (szafa złożona z korpusów „ZŁOŻENIE …” — 265A, 268),
a bywa tylko z poziomu głównego (266 — „Podstawa”). Na każdą pozycję: `rysunek − część główna modelu` = ilość
z podzespołów, którą rysunek już ma; z podzespołu dodajemy tylko brakującą resztę. Gdy rysunek nie ma tabeli
okuć (202B) — dodajemy wszystko z podzespołów. Nazwy „DOWEL 8x35” (rysunek) i „KOŁEK FI 8x35 MM” (model) = ta sama pozycja.

## Okucia, które wypadały z listy (zgłoszenie pracowników, 23.12.2026)
- Sekura 282.24.720 (podpórka półki) → poz. 19; „Ericson kpl.” (łączenie dwóch korpusów, 265A: 6) → poz. 95. Kod Ericson
  267.05.702 pochodzi tylko z nazwy modelu w bibliotece okuć — do potwierdzenia, waga nieznana.
- Ogranicznik frontu → 43, Merida 80×80 / 180×51 → 40 / 44, sprężyna gazowa „w dół” → 72 (mocowania front/korpus
  przyjęte w komplecie), wieszak dębowy → 75, konfirmat → 96.
- Zasada: okucie z tabeli rysunku, którego nie ma w katalogu, trafia NA LISTĘ z nazwą z rysunku (bez kodu i wagi) + uwaga.
  Nic nie może zniknąć tylko do uwag. Wyjątki: „rf”, przepust frezowany, regulator frontu, mocowania w komplecie.
- Okucie jest w modelu, a tabela rysunku go nie wymienia (281A: 8 zawiasów 71t3650) → dodane z modelu + uwaga.
  Liczba zawiasów ≠ liczba prowadników → uwaga.
- Kilka długości prowadnic / drążków w jednym meblu → osobny wiersz na długość (266: 3 × 350 + 1 × 300).
- Uchwyt: nazwa z opisu na rysunku na początku, bo kolor/rozstaw bywa inny niż w katalogu.
- Podzespoły: okucia wstawione ręcznie (TYPE_PART bez ścieżki biblioteki) liczone po nazwie — drążek, mocowanie drążka,
  Sekura, Ericson, konfirmat, ogranicznik (202B: 5 drążków). Uchwyty/nóżki/przelotki NIE — komponent zawiera sam siebie.

## Zawiasy z hamulcem i bez (ulotka ITODI „Zawiasy w Twoim meblu”, 28.12.2026)
- Na każdych drzwiach co drugi zawias z hamulcem BLUMOTION, od pierwszego: 2→1/1, 3→2/1, 4→2/2, 5→3/2, 6→3/3 (z / bez).
  Z hamulcem 71B3x50 (poz. 26–28), bez hamulca ze sprężyną 71T3x50 (poz. 97–99). TIP-ON bez zmian: wszystkie 70T….TL.
- Liczba zawiasów na skrzydło = parametr `nz` komponentu DRZWICZKI (`$Variant=Dz|Db|dw;…;nz=5`): Dz nakładane, Db bliźniacze,
  dw wpuszczane. Sprawdzone: 243 6×5=30, 320 4+2=6, 316B 4×2=8. Wpisy `$Variant` się powtarzają — z nich bierzemy tylko
  wartości nz. Gdy podział nie jest jednoznaczny (202B: 2 i 5 zawiasów na drzwi) → uwaga „przybliżony”.
