"""Porównanie dwóch BOM-ów (CSV z TopSolid / paczka2bom): co zmieniło wymiar, co doszło, co wypadło.

    python porownaj.py STARY.CSV NOWY.CSV [--out PLIK.xlsx]

Kolejność plików nie musi się zgadzać: za NOWY uznawany jest plik z „popraw” w nazwie, a jeśli żaden go nie ma — młodszy.
Dopasowanie elementów: najpierw po numerze (INDEKS_ELEMENTU), potem elementy z nowym numerem po oznaczeniu + wymiarach
(„bez zmian, nowy numer”), a pozostałe z tym samym oznaczeniem zestawiane jako prawdopodobna zmiana wymiaru.
Sprawdza też typowe błędy w CSV (materiał przeciągnięty w Excelu, okleina na plecach, KOLEKCJA „ASSEMBLY”).
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

POLA = ("DL", "SZER", "GR", "MATERIAL", "OB1", "OB2", "OB3", "OB4")
OB = ("OB1", "OB2", "OB3", "OB4")


def wczytaj(p: Path) -> list[dict]:
    for enc in ("cp1250", "utf-8-sig"):
        try:
            txt = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    rows = []
    for r in csv.DictReader(txt.splitlines(), delimiter=";"):
        if not (r.get("NAZWA") or "").strip():
            continue
        r = {k: (v or "").strip() for k, v in r.items() if k}
        r["OZN"] = r["NAZWA"].rsplit("_", 2)[0]
        rows.append(r)
    return rows


def _num(v):
    try:
        return float(v.replace(",", "."))
    except ValueError:
        return v


def wym(r) -> str:
    f = lambda v: f"{_num(v):g}" if isinstance(_num(v), float) else v
    return f"{f(r['DL'])}×{f(r['SZER'])}×{f(r['GR'])}"


def roznice(a, b) -> list[str]:
    out = []
    if sorted([_num(a["DL"]), _num(a["SZER"])], key=str) != sorted([_num(b["DL"]), _num(b["SZER"])], key=str) \
            or _num(a["GR"]) != _num(b["GR"]):
        out.append(f"wymiar {wym(a)} → {wym(b)}")
    elif (_num(a["DL"]), _num(a["SZER"])) != (_num(b["DL"]), _num(b["SZER"])):
        out.append(f"zamienione DL/SZER {wym(a)} → {wym(b)} (kierunek słojów)")
    if a.get("MATERIAL") != b.get("MATERIAL"):
        out.append(f"materiał {a.get('MATERIAL')} → {b.get('MATERIAL')}")
    oa, ob = [a.get(k, "") for k in OB], [b.get(k, "") for k in OB]
    if oa != ob:
        out.append(f"okleiny {'/'.join(x or '-' for x in oa)} → {'/'.join(x or '-' for x in ob)}")
    return out


def klucz(r):
    """Oznaczenie + wymiar (bez materiału — materiał porównywany osobno)."""
    return r["OZN"], tuple(sorted([_num(r["DL"]), _num(r["SZER"])], key=str)), _num(r["GR"])


def _id(r) -> int:
    return int(r["INDEKS_ELEMENTU"]) if r["INDEKS_ELEMENTU"].isdigit() else 0


def _koszt(s, n, kotwice):
    """Czy nowy element n może zastępować stary s: to samo oznaczenie i grubość, wspólny jeden wymiar płyty.
    Koszt = odległość numeru starego od zmienionego modułu + różnica drugiego wymiaru (mm)."""
    if s["OZN"] != n["OZN"] or _num(s["GR"]) != _num(n["GR"]):
        return None
    a, b = [_num(s["DL"]), _num(s["SZER"])], [_num(n["DL"]), _num(n["SZER"])]
    if not all(isinstance(x, float) for x in a + b):
        return None
    wsp = [x for x in a if x in b]
    if not wsp:
        return None
    ra = a[:]; ra.remove(wsp[0])
    rb = b[:]; rb.remove(wsp[0])
    odl = min((abs(_id(s) - k) for k in kotwice), default=0)
    return odl + abs(ra[0] - rb[0])


def sprawdz(rows, nazwa) -> list[str]:
    u = []
    mats = [r.get("MATERIAL", "") for r in rows]
    # materiał przeciągnięty w Excelu: ten sam rdzeń z kolejnymi liczbami (ED W1000 18, 19, 20 …)
    rdzen = defaultdict(set)
    for m in mats:
        mm = re.match(r"(.*?)(\d+)$", m)
        if mm:
            rdzen[mm.group(1)].add(int(mm.group(2)))
    for k, nums in rdzen.items():
        if len(nums) >= 4 and max(nums) - min(nums) == len(nums) - 1:
            u.append(f"{nazwa}: materiał „{k}…” ma kolejne liczby {min(nums)}–{max(nums)} — wygląda na przeciągnięcie "
                     f"komórki w Excelu (pewnie wszędzie ma być {k}{min(nums)})")
    for r in rows:
        if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", r["GR"]) or re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", r["DL"] + r["SZER"]):
            u.append(f"{nazwa}: {r['NAZWA']} — wymiar zamieniony na datę ({r['DL']}×{r['SZER']}×{r['GR']}), Excel")
        gr0 = _num(r["GR"])
        cienkie = (isinstance(gr0, float) and gr0 <= 4) or "FORNIR" in r.get("MATERIAL", "").upper() \
            or "HDF" in r.get("MATERIAL", "").upper()
        if r["OZN"] == "B" and cienkie and any(r.get(k) for k in OB):
            u.append(f"{nazwa}: {r['NAZWA']} — plecy z okleiną ({'/'.join(r.get(k) or '-' for k in OB)}), sprawdź")
        gr = _num(r["GR"])
        mm = re.search(r"(\d+)\s*$", r.get("MATERIAL", ""))
        if isinstance(gr, float) and mm and r.get("MATERIAL", "").startswith(("ED ", "MDF_")) and abs(int(mm.group(1)) - gr) > 1:
            u.append(f"{nazwa}: {r['NAZWA']} — grubość {gr:g} a materiał {r['MATERIAL']}")
        if not r.get("MATERIAL"):
            u.append(f"{nazwa}: {r['NAZWA']} — brak materiału")
    if any(r.get("NAZWA_PRODUKTU") == "ASSEMBLY" for r in rows):
        u.append(f"{nazwa}: NAZWA_PRODUKTU = „ASSEMBLY” — eksport nie z szablonu projektu, sprawdź materiały i okleiny")
    return u


def porownaj(stary, nowy):
    S = {r["INDEKS_ELEMENTU"]: r for r in stary}
    N = {r["INDEKS_ELEMENTU"]: r for r in nowy}
    zmienione, bez_zmian = [], []          # zmienione: (stary, nowy, różnice, sposób dopasowania)
    for k in S.keys() & N.keys():
        d = roznice(S[k], N[k])
        if d:
            zmienione.append((S[k], N[k], d, "ten sam numer"))
        else:
            bez_zmian.append((S[k], N[k], d, ""))
    tylko_s = sorted((S[k] for k in S.keys() - N.keys()), key=_id)
    tylko_n = sorted((N[k] for k in N.keys() - S.keys()), key=_id)
    # 1) nowy numer, ten sam wymiar
    pula = defaultdict(list)
    for r in tylko_s:
        pula[klucz(r)].append(r)
    nowy_nr, reszta_n = [], []
    for r in tylko_n:
        if pula[klucz(r)]:
            s = pula[klucz(r)].pop(0)
            nowy_nr.append((s, r, roznice(s, r)))
        else:
            reszta_n.append(r)
    reszta_s = [r for v in pula.values() for r in v]
    # 2) wymiar, który już był w starym (np. dodatkowe boki tego samego rozmiaru) → dodane, nie „zmiana”
    stare_klucze = {klucz(r) for r in stary}
    dodane = [n for n in reszta_n if klucz(n) in stare_klucze]
    reszta_n = [n for n in reszta_n if klucz(n) not in stare_klucze]
    kotwice = [_id(s) for s, _, _ in nowy_nr] + [_id(s) for s, _, _, _ in zmienione]
    uzyte_n, uzyte_s = set(), set()
    # 3) podział elementu na dwa (np. korpus 1004 → 620 + 348 + boki): suma nowych + do 60 mm = stary
    trojki = []
    for s in reszta_s:
        for i, n1 in enumerate(reszta_n):
            for n2 in reszta_n[i + 1:]:
                k1, k2 = _koszt(s, n1, kotwice), _koszt(s, n2, kotwice)
                if k1 is None or k2 is None:
                    continue
                a = [_num(s["DL"]), _num(s["SZER"])]
                w1, w2 = ([_num(n["DL"]), _num(n["SZER"])] for n in (n1, n2))
                for wsp in a:
                    if wsp in w1 and wsp in w2:
                        st = [x for x in a if x != wsp] or [wsp]
                        r1 = [x for x in w1 if x != wsp] or [wsp]
                        r2 = [x for x in w2 if x != wsp] or [wsp]
                        luz = st[0] - r1[0] - r2[0]
                        if 0 <= luz <= 60:
                            odl = min((abs(_id(s) - k) for k in kotwice), default=0)
                            trojki.append((odl + luz, s["INDEKS_ELEMENTU"], n1["INDEKS_ELEMENTU"], n2["INDEKS_ELEMENTU"]))
    for _, ks, k1, k2 in sorted(trojki):
        if ks in uzyte_s or k1 in uzyte_n or k2 in uzyte_n:
            continue
        uzyte_s.add(ks)
        for kn in (k1, k2):
            uzyte_n.add(kn)
            zmienione.append((S[ks], N[kn], roznice(S[ks], N[kn]), "podział elementu na dwa (nowy numer)"))
    # 4) pozostałe: jeden do jednego, ten sam moduł (bliskie numery) i wspólny wymiar
    pary = []
    for n in reszta_n:
        if n["INDEKS_ELEMENTU"] in uzyte_n:
            continue
        for s in reszta_s:
            if s["INDEKS_ELEMENTU"] in uzyte_s:
                continue
            k = _koszt(s, n, kotwice)
            if k is not None:
                pary.append((k, n["INDEKS_ELEMENTU"], s["INDEKS_ELEMENTU"]))
    for _, kn, ks in sorted(pary):
        if kn in uzyte_n or ks in uzyte_s:
            continue
        uzyte_n.add(kn)
        uzyte_s.add(ks)
        zmienione.append((S[ks], N[kn], roznice(S[ks], N[kn]), "dopasowane po wymiarze (nowy numer)"))
    dodane += [n for n in reszta_n if n["INDEKS_ELEMENTU"] not in uzyte_n]
    usuniete = [s for s in reszta_s if s["INDEKS_ELEMENTU"] not in uzyte_s]
    czesciowy = len(nowy) < 0.6 * len(stary) and len(S.keys() & N.keys()) < 0.5 * len(nowy)
    return zmienione, bez_zmian, nowy_nr, dodane, usuniete, czesciowy


def wybierz_kolejnosc(a: Path, b: Path):
    pa, pb = "popraw" in a.name.lower(), "popraw" in b.name.lower()
    if pa != pb:
        return (b, a) if pa else (a, b)
    return (a, b) if a.stat().st_mtime <= b.stat().st_mtime else (b, a)


def zapisz(out: Path, ps: Path, pn: Path, stary, nowy, wynik, uwagi):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    zmienione, bez_zmian, nowy_nr, dodane, usuniete, czesciowy = wynik
    wb = Workbook()
    ws = wb.active
    ws.title = "Podsumowanie"
    B = Font(bold=True)
    rows = [("STARY", ps.name, len(stary)), ("NOWY", pn.name, len(nowy)), (),
            ("Zmieniony wymiar / materiał / okleina (ten sam numer)", len(zmienione)),
            ("Ten sam wymiar, nowy numer", len(nowy_nr)),
            ("Dodane (bez odpowiednika w starym)", len(dodane)),
            ("Usunięte" if not czesciowy else "Nieobecne w nowym BOM (BOM częściowy — niekoniecznie usunięte)",
             len(usuniete)),
            ("Bez zmian", len(bez_zmian))]
    for r in rows:
        ws.append(list(r))
    if czesciowy:
        ws.append([])
        ws.append(["UWAGA: nowy BOM zawiera tylko część elementów (np. sama poprawka). Lista „Nieobecne” to elementy,"
                   " których nie ma w poprawce — zwykle zostają bez zmian (albo wypadają, np. przegroda dzielonego korpusu)."])
        ws.cell(ws.max_row, 1).font = Font(bold=True, color="B36B00")
    ws.column_dimensions["A"].width = 70
    ws.column_dimensions["B"].width = 40

    def arkusz(tytul, naglowek, dane, kolor=None):
        a = wb.create_sheet(tytul)
        a.append(naglowek)
        for c in a[1]:
            c.font = B
        for d in dane:
            a.append(d)
            if kolor:
                for c in a[a.max_row]:
                    c.fill = PatternFill("solid", fgColor=kolor)
        for i, w in enumerate((7, 18, 16, 18, 16, 60, 32)):
            a.column_dimensions["ABCDEFG"[i]].width = w
        return a

    srt = lambda r: (r["OZN"], _id(r))
    arkusz("Zmienione", ["Ozn.", "Stary element", "Stary wymiar", "Nowy element", "Nowy wymiar", "Co się zmieniło",
                         "Dopasowanie"],
           [[s["OZN"], s["NAZWA"], wym(s), n["NAZWA"], wym(n), "; ".join(d), how]
            for s, n, d, how in sorted(zmienione, key=lambda x: srt(x[1]))], "FFF2CC")
    arkusz("Dodane", ["Ozn.", "Element", "Wymiar", "Materiał"],
           [[n["OZN"], n["NAZWA"], wym(n), n.get("MATERIAL", "")] for n in sorted(dodane, key=srt)], "E2EFDA")
    arkusz("Nieobecne w nowym" if czesciowy else "Usunięte", ["Ozn.", "Element", "Wymiar", "Materiał"],
           [[s["OZN"], s["NAZWA"], wym(s), s.get("MATERIAL", "")] for s in sorted(usuniete, key=srt)],
           None if czesciowy else "FCE4D6")
    arkusz("Nowy numer", ["Ozn.", "Stary element", "Nowy element", "Wymiar", "Inne różnice"],
           [[s["OZN"], s["NAZWA"], n["NAZWA"], wym(n), "; ".join(d)] for s, n, d in nowy_nr])
    arkusz("Bez zmian", ["Ozn.", "Element", "Wymiar", "Materiał"],
           [[s["OZN"], s["NAZWA"], wym(s), s.get("MATERIAL", "")] for s, n, d, _ in sorted(bez_zmian, key=lambda x: srt(x[0]))])
    u = wb.create_sheet("Uwagi")
    u.append(["Błędy / rzeczy do sprawdzenia w plikach CSV"])
    u["A1"].font = B
    for x in uwagi or ["brak"]:
        u.append([x])
    u.column_dimensions["A"].width = 130
    wb.save(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pliki", nargs=2, type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    ps, pn = wybierz_kolejnosc(*a.pliki)
    stary, nowy = wczytaj(ps), wczytaj(pn)
    wynik = porownaj(stary, nowy)
    uwagi = sprawdz(stary, "STARY") + sprawdz(nowy, "NOWY")
    out = a.out or pn.with_name(f"POROWNANIE_{ps.stem}_vs_{pn.stem}.xlsx")
    zapisz(out, ps, pn, stary, nowy, wynik, uwagi)
    zmienione, bez_zmian, nowy_nr, dodane, usuniete, czesciowy = wynik
    print(f"STARY: {ps.name} ({len(stary)})   NOWY: {pn.name} ({len(nowy)})" + ("   [nowy BOM częściowy]" if czesciowy else ""))
    print(f"zmienione {len(zmienione)}, nowy numer {len(nowy_nr)}, dodane {len(dodane)}, "
          f"{'nieobecne' if czesciowy else 'usunięte'} {len(usuniete)}, bez zmian {len(bez_zmian)}, uwagi {len(uwagi)}")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
