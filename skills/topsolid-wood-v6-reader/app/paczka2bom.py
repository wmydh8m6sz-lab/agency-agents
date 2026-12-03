#!/usr/bin/env python3
"""paczka2bom — z paczki TopSolid 6.21 (zip „Pack and Go” od projektanta) tworzy:
  1. BOM do formatyzacji  TK<tydz>_<projekt>.CSV   (ten sam układ co eksport TopSolid, cp1250, ';')
  2. Arkusz okuć          TK<tydz>_<projekt>_OKUCIA.xlsx  (katalog itodi: kody, ilości, wagi, waga paczki)
     + arkusz „Lakier” (m², kg) i „Uwagi” (co ustalono regułą / do sprawdzenia)
Pliki źródłowe są tylko czytane.

Użycie:
    python paczka2bom.py PACZKA.zip [--tk 46] [--out WYNIKI]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import topsolid6 as ts  # noqa: E402

CFG = Path(__file__).resolve().parent / "config"
DRAWER = {"BOKI", "CC_P", "CC_T", "DOL"}
FRONTS = {"FR", "DF", "DRZWI", "FRONT"}
FREZ = re.compile(r"(?i)\bG\d{1,3}\b|frez")      # kod wzoru frezu na froncie, np. „G25”
ONE_LONG_EDGE = {"CC_P", "CC_T"}
NO_EDGE = {"DOL"}
THREE_EDGES = {"listwa blendy"}
EDGE_STD, EDGE_LACQ = "PCV_1MM_1", "PCV_2MM"
KG_PER_M2 = 1 / 3          # 1 kg lakieru ≈ 3 m²


# ------------------------------------------------------------ wejście -------
def open_package(path: Path, workdir: Path):
    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for m in z.infolist():
                target = (workdir / m.filename).resolve()
                if not str(target).startswith(str(workdir.resolve())):
                    raise ValueError(f"niebezpieczna ścieżka w zip: {m.filename}")
            z.extractall(workdir)
        root = workdir
    else:
        root = path
    tocs = list(root.rglob("toc.dat"))
    if not tocs:
        raise FileNotFoundError("brak toc.dat w paczce")
    toc = tocs[0]
    text = toc.read_bytes().decode("utf-16", "replace")
    m = re.search(r"\$PROJECT_TOC_PATH\t([^\r\n]+)", text)
    dft = (toc.parent / m.group(1).strip().replace("\\", "/")).resolve() if m else None
    if not dft or not dft.exists():
        dfts = list(root.rglob("*.dft"))
        dft = dfts[0] if dfts else None
    top = dft.with_suffix(".top") if dft else None
    if not top or not top.exists():
        tops = sorted(root.rglob("*.top"), key=lambda p: p.stat().st_size, reverse=True)
        top = tops[0]
    return top, dft


# ------------------------------------------------------------ reguły --------
def decor_code(finish: str) -> str | None:
    m = re.match(r"\s*([A-Z]{0,3}\d{3,5}[A-Z]?)\b", finish or "")
    return m.group(1) if m else None


def is_lacquered(e) -> bool:
    if re.search(r"(?i)\bNCS\b|\bRAL\b|lakier", e.finish or ""):
        return True
    return not e.finish and "MDF" in e.base_material.upper() and e.thickness >= 16


def material_code(e, main_decor: str | None) -> str:
    t = int(round(e.thickness))
    fin = (e.finish or "").strip()
    if is_lacquered(e):
        return f"MDF_{t}_L"
    if "HDF" in fin.upper() or t <= 4:
        colour = re.sub(r"(?i)hdf|\d+\s*mm", "", fin).strip().upper() or "BIAŁY"
        return f"HDF_{t:02d}_{colour}"
    code = decor_code(fin)
    if fin.startswith("#") or not fin:           # część komponentu bez dekoru → dekor projektu
        if t <= 10:
            return f"MDF_{t}_L"
        code = main_decor
    return f"ED {code} {t}" if code else fin


def is_milled_front(e) -> bool:
    """Front lakierowany frezowany (kod wzoru frezu w opisie) — bez okleiny. Gładki lakierowany → PCV_2MM."""
    return e.designation.upper() in FRONTS and bool(FREZ.search(e.finish or ""))


def edges(des: str, lacq: bool, t: float, milled: bool = False):
    if lacq:
        return [""] * 4 if milled else [EDGE_LACQ] * 4
    if des in NO_EDGE or t <= 4:
        return [""] * 4
    if des in ONE_LONG_EDGE:
        return [EDGE_STD, "", "", ""]
    if des in THREE_EDGES:
        return [EDGE_STD] * 3 + [""]
    return [EDGE_STD] * 4


def length_width(e):
    """DL/SZER. Reguła (39/41 zgodnych w 256): pion = DL; szuflady: dłuższy = DL."""
    dx, dy, dz = e.box
    thin = min(range(3), key=lambda i: e.box[i])
    if e.grain_axis is not None and e.grain_axis != thin:
        other = next(i for i in range(3) if i not in (thin, e.grain_axis))
        return e.box[e.grain_axis], e.box[other]
    thin = min(range(3), key=lambda i: e.box[i])
    if e.designation in DRAWER:
        a, b = sorted([v for i, v in enumerate(e.box) if i != thin], reverse=True)
        return a, b
    if thin == 2:
        return dx, dy
    if thin == 0:
        return dz, dy
    return dz, dx


# ------------------------------------------------------------ BOM -----------
def build_bom(panels, project, tk):
    decors = Counter(decor_code(e.finish) for e in panels if decor_code(e.finish))
    main_decor = decors.most_common(1)[0][0] if decors else None
    rows = []
    for e in panels:
        lacq = is_lacquered(e)
        dl, sz = length_width(e)
        gr = e.thickness
        ob = edges(e.designation, lacq, gr, lacq and is_milled_front(e))
        fmt = lambda v: f"{v:g}"  # noqa: E731
        rows.append({
            "NAZWA": f"{e.designation}_{e.eid}_A", "INDEKS_ELEMENTU": e.eid, "KOLEKCJA": f"{e.designation} ",
            "NAZWA_PRODUKTU": f"TK{tk}_{project}", "KOMENTARZ": "", "DL": fmt(dl), "SZER": fmt(sz), "GR": fmt(gr),
            "MATERIAL": material_code(e, main_decor), "ILOSC": 1, "SLOJE": "TAK",
            "OB1": ob[0], "OB2": ob[1], "OB3": ob[2], "OB4": ob[3], "DLN": fmt(dl), "SZERN": fmt(sz),
            "CAM_FILE_NAME": "", "CAM_FILE_NAME2": "", "_lakier": lacq,
            "_L": dl, "_W": sz, "_T": gr,
        })
    rows.sort(key=lambda r: r["NAZWA"])
    return rows


# ------------------------------------------------------------ okucia --------
def build_hardware(hw, parts, notes, panels, catalogue, codes=()):
    cat = {c["lp"]: c for c in catalogue}
    q = Counter()          # lp -> ilość
    src, extra, uwagi = {}, {}, []
    notes_l = " ".join(notes).lower()
    tipon = any(re.search(r"(?i)tip.?on", n) for n, _ in hw) or "push to open" in notes_l
    n_cokol = sum(1 for e in panels if e.designation == "P")

    def add(lp, n, how, l=None):
        q[lp] += n
        src[lp] = how
        if l:
            extra[lp] = l

    hinge_type, hinges, plates = None, 0, 0
    for name, n in hw:
        u = name.upper()
        if "MIMOSROD FI15" in u or u.startswith("MIMOŚRÓD") and "PODW" not in u:
            add(1, n, "model")
        elif "TRZPIEN EURO" in u or "TRZPIEŃ EURO" in u:
            add(2, n, "model")
        elif "PODWOJNY" in u or "PODWÓJNY" in u:
            add(4, n, "model")
        elif "RAFIX" in u:
            nikiel = any("RAFIX" in c.upper() and "NIKIEL" in c.upper() for c in codes)
            add(6 if nikiel else 5, n, "model")
            add(8, n, "model (trzpień do Rafix)")
        elif "DOWEL" in u or "KOŁEK" in u or "KOLEK" in u:
            add(18, n, "model")
        elif re.search(r"TIP.?ON", u):
            add(9, n, "model")
            add(10, n, "model")
        elif m := re.search(r"TANDEM\s*(\d+)", u):
            add(21 if tipon else 22, n, "model", f"L={m.group(1)}")
        elif "173L8100" in u:
            plates += n
        elif "173L8130" in u:
            add(25, n, "model")
        elif re.search(r"71T3750|70T3750|WPUSZCZ", u):
            hinge_type, hinges = "wpuszczane", hinges + n
        elif re.search(r"71T3550|71B3550|70T3550|NAKŁAD|NAKLAD", u):
            hinge_type, hinges = "nakładane", hinges + n
        elif re.search(r"71T3650|71B3650|BLIŹN|BLIZN", u):
            hinge_type, hinges = "bliźniacze", hinges + n
        elif "NS45" in u or "NS-45" in u:
            add(80, n, "model")
        elif m := re.search(r"DR[AĄ]ŻEK.*?(\d{3,4})", u):
            add(49, n, "model", f"L={m.group(1)}")
        elif "MOCOWANIE DRĄŻKA" in u or "MOCOWANIE DRAZKA" in u:
            uwagi.append(f"„{name}” ({n}) — wsporniki są w komplecie drążka (poz. 49), pominięto")
        elif u in ("RF",):
            uwagi.append("„rf” (4) — element ABS skrzynki szuflady, nie jest okuciem do paczki, pominięto")
        elif u.startswith("UCHWYT") or "HEXA" in u or "HEXI" in u or "NYXA" in u or "BAGIO" in u:
            lp = match_handle(name + " " + notes_l, catalogue)
            if lp:
                add(lp, n, "model")
            else:
                uwagi.append(f"Nie rozpoznano uchwytu „{name}” ({n}) — dopisz do konfiguracji")
        else:
            uwagi.append(f"Nierozpoznane okucie z rysunku: „{name}” = {n}")

    # zawiasy i prowadniki
    if plates and not hinges:
        hinges, hinge_type = plates, "nakładane"
        uwagi.append("Typ zawiasu nie występuje w tabeli rysunku — przyjęto NAKŁADANE (do sprawdzenia)")
    if hinges:
        lp = {("nakładane", False): 26, ("bliźniacze", False): 27, ("wpuszczane", False): 28,
              ("nakładane", True): 29, ("bliźniacze", True): 30, ("wpuszczane", True): 31}[(hinge_type, tipon)]
        add(lp, hinges, "model" + (" (TIP-ON → bez sprężyny)" if tipon else ""))
    if plates:
        add(24, plates - q[25], "model")

    # przelotki / podzłożenia z tabeli części
    for r in parts:
        d = str(r.get("DESIGNATION", "")).upper()
        if "MERIDA" in d and re.search(r"80\s*[X×]\s*80", d):
            add(40, r["NB_OCCURRENCES"], "model (tabela części)")
        elif "MERIDA" in d and re.search(r"51\s*[X×]\s*180", d):
            add(44, r["NB_OCCURRENCES"], "model (tabela części)")

    # pozycje pochodne (formuły z arkusza itodi)
    if q[4]:   # łączenie blatów: każdy trzpień podwójny łączy 2 złączki, których nie ma wśród mimośrodów modelu
        add(1, 2 * q[4], f"model + 2 × trzpień podwójny ({q[4]}) — łączenie blatów")
    if q[1]:
        add(3, q[1], "tyle co złączek (decyzja: zaślepka do każdej złączki)")
    # kołki 8×35: formuła użytkownika (256) jako minimum; model bywa niepełny, ale może zawierać więcej (blendy, listwy)
    cnt = Counter(e.designation for e in panels)
    backs18 = sum(1 for e in panels if e.designation == "B" and e.thickness >= 16)
    drawers, joints = q[21] + q[22], q[4] // 3
    blend = sum(max(1, round(max(e.box) / 400)) for e in panels if e.designation.lower() == "listwa blendy")
    f_dowel = 6 * (cnt["OP"] + cnt["MP"]) + 8 * drawers + 4 * joints + 4 * backs18 + 4 * n_cokol + blend
    if f_dowel or q[18]:
        model_dowel = q[18]
        q[18] = 0
        add(18, max(model_dowel, f_dowel), f"max(model {model_dowel}, formuła {f_dowel})")
        uwagi.append(f"Kołki 8×35: model {model_dowel}, formuła {f_dowel} = 6×boki({cnt['OP'] + cnt['MP']}) + 8×szuflady({drawers})"
                     f" + 4×łączenia blatów({joints}) + 4×plecy 18 mm({backs18}) + 4×cokoły({n_cokol})"
                     f" + blendy co ~40 cm({blend}) → wzięto większą")
    pairs = q[21] + q[22]
    if pairs:
        add(34, 2 * pairs, "formuła: 2 × para prowadnic")
        add(39, 6 * pairs, "formuła: 6 × para prowadnic")
    small_handles = sum(q[lp] for lp in range(51, 60))
    screws = 2 * q[10] + 2 * sum(q[lp] for lp in range(26, 32)) + 2 * small_handles
    if screws:
        add(36, screws, "formuła: 2×(adaptery TIP-ON + zawiasy + uchwyty)")
    if 42 in q:
        add(36, 2 * q[42], "formuła: + 2 × poz. 42")
    legs = 2 * (q[73] + q[86]) + 3 * sum(q[lp] for lp in range(76, 81)) + q[81] + q[82]
    if legs:
        add(46, legs, "formuła: nóżki (2×poz.73,86 + 3×poz.76–80 + poz.81–82)")
        add(47, legs, "formuła: tyle co mufy M8")
    legs_screws = 4 * (q[74] + q[75]) + 3 * sum(q[lp] for lp in range(83, 86))
    if legs_screws:
        add(35, legs_screws, "formuła: 4×poz.74–75 + 3×poz.83–85")
    add(87, 1, "stała")

    tandem_w = {21: {250: 1390, 270: 805, 300: 870, 350: 978, 400: 1108, 450: 1208, 500: 1316, 550: 1425},
                22: {250: 640, 270: 685, 300: 754, 350: 869, 400: 995, 450: 1115, 500: 1241, 550: 1367}}
    out, total = [], 0.0
    for c in catalogue:
        lp = c["lp"]
        if lp == 88:
            continue
        n = q.get(lp, 0)
        w = c["waga_g"]
        if lp in tandem_w and lp in extra:
            w = tandem_w[lp].get(int(extra[lp][2:]), w)
        if lp == 49 and lp in extra:
            w = round(w * int(extra[lp][2:]), 1)
        wt = (w or 0) * n if lp != 87 else 200 * n
        total += wt
        out.append({"lp": lp, "nazwa": c["nazwa"], "kod": extra.get(lp) or c["kod"], "producent": c["producent"],
                    "ilosc": n or "", "waga_szt": w, "waga": round(wt, 2) if n else "", "zrodlo": src.get(lp, "")})
    return out, round(total / 1000, 2), uwagi


def match_handle(text: str, catalogue):
    t = text.upper()
    best, score = None, 0
    for c in catalogue:
        if not c["nazwa"].upper().startswith("UCHWYT"):
            continue
        keys = [k for k in re.split(r"[\s\-–/,.]+", c["nazwa"].upper()) if len(k) >= 4 and k not in ("UCHWYT",)]
        s = sum(k in t for k in keys)
        if s > score:
            best, score = c["lp"], s
    return best


# ------------------------------------------------------------ lakier --------
def build_lacquer(bom, notes):
    colour = next((n for n in notes if re.search(r"(?i)\bNCS\b|\bRAL\b|lakier", n)), "")
    rows, tot = Counter(), 0.0
    for r in bom:
        if not r["_lakier"]:
            continue
        a = (2 * r["_L"] * r["_W"] + 2 * (r["_L"] + r["_W"]) * r["_T"]) / 1e6
        rows[r["KOLEKCJA"].strip()] += a
        tot += a
    kg = math.ceil(tot * KG_PER_M2 * 10) / 10
    return colour, rows, round(tot, 2), kg


# ------------------------------------------------------------ zapis ---------
COLS = ["NAZWA", "INDEKS_ELEMENTU", "KOLEKCJA", "NAZWA_PRODUKTU", "KOMENTARZ", "DL", "SZER", "GR", "MATERIAL",
        "ILOSC", "SLOJE", "OB1", "OB2", "OB3", "OB4", "DLN", "SZERN", "CAM_FILE_NAME", "CAM_FILE_NAME2"]


def write_outputs(out: Path, stem, bom, hw_rows, weight, uwagi, lacq, notes):
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{stem}.CSV", "w", newline="", encoding="cp1250", errors="replace") as f:
        w = csv.DictWriter(f, COLS, delimiter=";", extrasaction="ignore", lineterminator="\r\n")
        w.writeheader()
        w.writerows(bom)
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Okucia"
    ws.append([f"Okucia — {stem}"])
    ws.append(["L.P.", "NAZWA", "KOD", "PRODUCENT", "ILOŚĆ", "ZAPAS", "WAGA [g]/szt", "WAGA [g]", "ŹRÓDŁO"])
    for c in ws[2]:
        c.font = Font(bold=True)
    for r in hw_rows:
        if not r["ilosc"]:          # tylko pozycje występujące w projekcie
            continue
        ws.append([r["lp"], r["nazwa"], r["kod"], r["producent"], r["ilosc"], "", r["waga_szt"], r["waga"], r["zrodlo"]])
    ws.append([])
    ws.append(["", "WAGA PACZKI Z OKUCIAMI [kg]", "", "", "", "", "", weight])
    for col, wdt in zip("ABCDEFGHI", (5, 48, 14, 12, 8, 7, 12, 10, 44)):
        ws.column_dimensions[col].width = wdt
    colour, groups, m2, kg = lacq
    wl = wb.create_sheet("Lakier")
    if groups:
        wl.append(["Kolor / opis z rysunku", colour])
        wl.append(["Element", "m² (2 strony + krawędzie)"])
        for g, a in groups.items():
            wl.append([g, round(a, 2)])
        wl.append(["RAZEM m²", m2])
        wl.append(["Lakier [kg] (1 kg ≈ 3 m²)", kg])
    else:
        wl.append(["Brak elementów lakierowanych w projekcie"])
    wu = wb.create_sheet("Uwagi")
    wu.append(["Notatki z rysunku"])
    for n in notes:
        wu.append([n])
    wu.append([])
    wu.append(["Uwagi aplikacji"])
    for u in uwagi:
        wu.append([u])
    wu.column_dimensions["A"].width = 110
    wb.save(out / f"{stem}_OKUCIA.xlsx")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paczka", type=Path, help="zip od projektanta albo rozpakowany folder")
    ap.add_argument("--tk", help="tydzień kalendarzowy (domyślnie z daty utworzenia projektu)")
    ap.add_argument("--out", type=Path, default=Path("wyniki"))
    a = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        top, dft = open_package(a.paczka, Path(tmp))
        project = (dft or top).stem
        top_raw = ts.decompress(top.read_bytes())
        top_str = ts.strings(top_raw)
        dft_raw = ts.decompress(dft.read_bytes()) if dft else b""
        des_map, hw, notes = ts.dft_tables(ts.dft_texts(dft_raw)) if dft else ({}, [], [])
        parts = ts.parts_table(top_raw)
        codes = sorted({t for _, t in top_str if t.startswith("$Variant=")})
        panels = ts.panel_elements(ts.elements(top_raw, top_str), des_map, [h for h, _ in hw])
        ts.assign_grain(top_raw, top_str, panels)

    tk = a.tk
    cdate = ts.creation_date(top_str)
    if not tk and cdate:
        try:
            tk = str(dt.datetime.strptime(cdate, "%d/%m/%Y").isocalendar()[1])
        except ValueError:
            pass
    tk = tk or "XX"
    stem = f"TK{tk}_{project}"
    bom = build_bom(panels, project, tk)
    catalogue = json.loads((CFG / "katalog_okuc.json").read_text(encoding="utf-8"))
    hw_rows, weight, uwagi = build_hardware(hw, parts, notes, panels, catalogue, codes)
    lacq = build_lacquer(bom, notes)
    uwagi.insert(0, f"TK{tk} podpowiedziane z daty utworzenia projektu {cdate} — zmień parametrem --tk" if not a.tk else f"TK{tk} podane ręcznie")
    assumed = sorted(f"{e.designation}_{e.eid}_A" for e in panels if "#oznaczenie_przypisane" in e.props)
    if assumed:
        uwagi.append("Oznaczenie przypisane po podobieństwie (brak na rysunku) — sprawdź: " + ", ".join(assumed))
    guessed = sorted(f"{e.designation}_{e.eid}_A" for e in panels if e.grain_axis is None)
    if guessed:
        uwagi.append("Kierunek słojów nieodczytany z pliku (DL/SZER regułą — sprawdź): " + ", ".join(guessed))
    write_outputs(a.out, stem, bom, hw_rows, weight, uwagi, lacq, notes)
    print(f"{stem}: {len(bom)} formatek, okucia {sum(1 for r in hw_rows if r['ilosc'])} pozycji, "
          f"waga paczki {weight} kg, lakier {lacq[2]} m² / {lacq[3]} kg -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
