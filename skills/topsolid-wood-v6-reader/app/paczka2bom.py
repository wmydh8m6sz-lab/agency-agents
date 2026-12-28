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
import os
import re
import struct
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import topsolid6 as ts  # noqa: E402

CFG = Path(__file__).resolve().parent / "config"
ZDJECIA = Path(__file__).resolve().parent / "zdjecia"   # zdjęcia okuć (nazwa pliku = kod) + _LOGO
DRAWER = {"BOKI", "CC_P", "CC_T", "DOL"}
FRONTS = {"FR", "DF", "DRZWI", "FRONT"}
FREZ = re.compile(r"(?i)frez")                  # słowo w opisie; główny sygnał to ramka (pocket) w modelu
ONE_LONG_EDGE = {"CC_P", "CC_T"}
NO_EDGE = {"DOL"}
THREE_EDGES = {"listwa blendy"}
EDGE_STD, EDGE_LACQ = "PCV_1MM_1", "PCV_2MM"


# ------------------------------------------------------------ wejście -------
def _long(p: Path) -> Path:
    """Windows: prefiks długiej ścieżki omija limit 260 znaków ścieżki (paczki z WeTransfer mają długie nazwy bibliotek)."""
    if os.name == "nt" and not str(p).startswith("\\\\?\\"):
        return Path("\\\\?\\" + str(p.resolve()))
    return p


def open_packages(path: Path, workdir: Path):
    """[(top, dft)] — po jednym na każdy toc.dat (zip od WeTransfer bywa z dwiema paczkami)."""
    if path.is_file() and path.suffix.lower() == ".zip":
        wd = workdir.resolve()
        with zipfile.ZipFile(path) as z:
            for m in z.infolist():
                low = m.filename.lower()
                # potrzebne tylko toc.dat, rysunek i model — bez bibliotek/obrazków (krótsze ścieżki, szybciej)
                if m.is_dir() or not (low.endswith(("toc.dat", ".dft", ".top")) and "/libraries/" not in "/" + low):
                    continue
                target = (wd / m.filename).resolve()
                if not str(target).startswith(str(wd)):
                    raise ValueError(f"niebezpieczna ścieżka w zip: {m.filename}")
                z.extract(m, _long(wd))
        root = wd
    else:
        root = path
    tocs = sorted(root.rglob("toc.dat"))
    if not tocs:
        raise FileNotFoundError("brak toc.dat w paczce — to nie jest paczka Pack&Go z TopSolid")
    out = []
    for toc in tocs:
        pkg = toc.parent
        text = _long(toc).read_bytes().decode("utf-16", "replace")
        m = re.search(r"\$PROJECT_TOC_PATH\t([^\r\n]+)", text)
        dft = None
        if m:
            rel = m.group(1).strip().strip('"').replace("\\", "/")
            dft = (pkg / rel).resolve()
        if not dft or not dft.exists():
            dfts = sorted((p for p in pkg.rglob("*.dft") if "libraries" not in p.relative_to(pkg).parts),
                          key=lambda p: p.stat().st_size, reverse=True)
            dft = dfts[0] if dfts else None
        top = dft.with_suffix(".top") if dft else None
        if not top or not top.exists():
            tops = sorted((p for p in pkg.rglob("*.top") if "libraries" not in p.relative_to(pkg).parts),
                          key=lambda p: p.stat().st_size, reverse=True)
            if not tops:
                continue
            top = tops[0]
        out.append((top, dft, pkg))
    if not out:
        raise FileNotFoundError("w paczce nie ma modelu .top")
    return out


# ------------------------------------------------------------ reguły --------
def decor_code(finish: str) -> str | None:
    m = re.match(r"\s*([A-Z]{0,3}\d{3,5}[A-Z]?)\b", finish or "")
    return m.group(1) if m else None


# ---- materiały z notatek rysunku („korpus: U504 …”, „plecy za szufladami: HDF biały 3mm”, „fronty i blendy: MDF NCS …”)
LACQ_RX = re.compile(r"(?i)\bNCS\b|\bRAL\b|lakier")


def parse_notes(notes):
    """[(zbiór słów-kluczy części, opis materiału)] z notatek „część: materiał”."""
    out = []
    for n in notes:
        if ":" not in n:
            continue
        k, v = n.split(":", 1)
        keys = {w.strip().lower() for w in re.split(r",|/|\bi\b|\boraz\b", k) if w.strip()}
        out.append((keys, v.strip()))
    return out


def _category(des: str) -> list[str]:
    d = des.lower()
    if d in ("fr", "df") or d.startswith(("front", "drzwi", "szuflad")):
        return ["front", "drzwi"]
    if "blend" in d:
        return ["blend", "front"]
    if d == "b" or d.startswith("plec"):
        return ["plecy"]
    if d == "p" or d.startswith("cok"):
        return ["cokół", "cokol", "korpus"]
    return ["korpus"]


def note_for(e, nmap) -> str | None:
    for cat in _category(e.designation):
        cand = [v for keys, v in nmap if any(cat in k for k in keys)]
        if not cand:
            continue
        if cat == "plecy" and len(cand) > 1:
            thin = e.thickness <= 4
            pick = [v for v in cand if bool(re.search(r"(?i)hdf|\b3\s*mm", v)) == thin]
            cand = pick or cand
        return cand[0]
    return None


def material_from_text(txt: str, t: int) -> str | None:
    if not txt:
        return None
    if LACQ_RX.search(txt):
        return f"MDF_{t}_L"
    if re.search(r"(?i)hdf", txt) or t <= 4:
        col = next((c for w, c in (("bia", "BIAŁY"), ("czarn", "CZARNY"), ("szar", "SZARY")) if w in txt.lower()), "BIAŁY")
        return f"HDF_{t:02d}_{col}"
    m = re.search(r"\b([A-Z]{1,3}\d{3,5}[A-Z]?)\b", txt)
    return f"ED {m.group(1)} {t}" if m else None


def is_lacquered(e, note: str | None = None) -> bool:
    if LACQ_RX.search(e.finish or ""):
        return True
    if not decor_code(e.finish) and note and LACQ_RX.search(note) and e.thickness >= 16:
        return True
    return not e.finish and "MDF" in e.base_material.upper() and e.thickness >= 16


def material_code(e, main_decor: str | None, note: str | None = None) -> tuple[str, str]:
    """(kod materiału, źródło: model | rysunek | domyślny | '')."""
    m = _material_model(e, main_decor if not note else None, note)
    if m and re.match(r"(ED \S+|HDF_|MDF_)", m):
        return m, "model"
    n = material_from_text(note, int(round(e.thickness)))
    if n:
        return n, "rysunek"
    if main_decor and e.thickness >= 16:
        return f"ED {main_decor} {int(round(e.thickness))}", "domyślny"
    return m or "", ""


def _material_model(e, main_decor: str | None, note: str | None) -> str:
    t = int(round(e.thickness))
    fin = (e.finish or "").strip()
    if is_lacquered(e, note):
        return f"MDF_{t}_L"
    if re.match(r"HDF_\d+_\S+", fin):          # model ma już kod materiału (np. HDF_03_BIAŁY)
        return fin
    if "HDF" in fin.upper() or t <= 4:
        colour = re.sub(r"(?i)hdf|\d+\s*mm", "", fin).strip().upper() or "BIAŁY"
        return f"HDF_{t:02d}_{colour}"
    code = decor_code(fin)
    if fin.startswith("#") or not fin:           # część komponentu bez dekoru → rysunek / dekor projektu
        if t <= 10:
            return f"MDF_{t}_L"
        if note:
            return ""
        code = main_decor
    return f"ED {code} {t}" if code else fin


def is_milled_front(e) -> bool:
    """Front frezowany (ramka = operacja kieszeni w modelu) — bez okleiny. Gładki lakierowany → PCV_2MM.
    „G25” to stopień połysku (półmat), nie frez."""
    return e.designation.upper() in FRONTS and (e.pocket or bool(FREZ.search(e.finish or "")))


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
def build_bom(panels, project, tk, notes=()):
    decors = Counter(decor_code(e.finish) for e in panels if decor_code(e.finish))
    main_decor = decors.most_common(1)[0][0] if decors else None
    nmap = parse_notes(notes)
    rows = []
    for e in panels:
        note = note_for(e, nmap)
        lacq = is_lacquered(e, note)
        mat, msrc = material_code(e, main_decor, note)
        dl, sz = length_width(e)
        gr = e.thickness
        ob = edges(e.designation, lacq, gr, lacq and is_milled_front(e))
        if re.search(r"(?i)fornir", mat or ""):     # fornir (plecy w części otwartej) — bez PCV
            ob = [""] * 4
        fmt = lambda v: f"{v:g}"  # noqa: E731
        rows.append({
            "NAZWA": f"{e.designation}_{e.eid}_A", "INDEKS_ELEMENTU": e.eid, "KOLEKCJA": f"{e.designation} ",
            "NAZWA_PRODUKTU": f"TK{tk}_{project}", "KOMENTARZ": "", "DL": fmt(dl), "SZER": fmt(sz), "GR": fmt(gr),
            "MATERIAL": mat, "_msrc": msrc, "ILOSC": 1, "SLOJE": "TAK",
            "OB1": ob[0], "OB2": ob[1], "OB3": ob[2], "OB4": ob[3], "DLN": fmt(dl), "SZERN": fmt(sz),
            "CAM_FILE_NAME": "", "CAM_FILE_NAME2": "", "_lakier": lacq,
            "_L": dl, "_W": sz, "_T": gr,
        })
    # blendy z płyty (nie lakierowane): blenda 3 krawędzie, listwa blendy schowana za nią — bez okleiny (202);
    # blenda lakierowana: PCV_2MM dookoła, listwa w innym kolorze widoczna — 3 krawędzie (243)
    for r in rows:
        d = r["KOLEKCJA"].strip()
        if d == "blenda" and not r["_lakier"]:
            r["OB1"], r["OB2"], r["OB3"], r["OB4"] = EDGE_STD, EDGE_STD, EDGE_STD, ""
    if not any(r["KOLEKCJA"].strip() == "blenda" and r["_lakier"] for r in rows):
        for r in rows:
            if r["KOLEKCJA"].strip() == "listwa blendy" and not r["_lakier"]:
                r["OB1"] = r["OB2"] = r["OB3"] = r["OB4"] = ""
    rows.sort(key=lambda r: r["NAZWA"])
    return rows


# ------------------------------------------------------------ reguły KondorApp (lista_okuc.py, lakiery.py) --
ZASL = {"biała": ("MINIFIX 15 ZAŚLEPKA BIAŁA", "262.24.751"), "jasnoszara": ("MINIFIX 15 ZAŚLEPKA JASNOSZARA", ""),
        "ciemnoszara": ("MINIFIX 15 ZAŚLEPKA CIEMNOSZARA", ""), "czarna": ("MINIFIX 15 ZAŚLEPKA CZARNA", "262.24.359")}
G_ZASL = 0.25
ZASL_KOL = [("biała", r"W ?1000|W ?1100|8685|MPX CPL Weiss|MEL Weiss|RAL[ -]?90(03|10|16|01|02)|RAL[ -]?1019|biel|bia[łl]|bielon"),
            ("czarna", r"PU ?1802|U ?504|U ?702|U ?899|RAL[ -]?(9005|8022|5021)|czarn"),
            ("jasnoszara", r"U ?775|U ?732|U ?156|U ?216|U ?211|RAL[ -]?70(44|47|32|36)|buk|d[ąa]b natur|H ?3395|H ?3165|RAL[ -]?(5024|6019|6034|1015)"),
            ("ciemnoszara", r"U ?960|U ?604|U ?335|RAL[ -]?70(16|24|01)|H ?3734|H ?3043|mahoń|RAL[ -]?(5001|5007|5014|6021|4010|3031|2003|1023)")]
R_ = r"RAL[ -]?"
RAFIX = {"biały": ("RAFIX 20 ZŁĄCZKA BIAŁA 7/16", "263.10.703", 5.25), "niklowany": ("RAFIX 20 ZŁĄCZKA NIKIEL 7/16", "263.11.703", 12.57),
         "czarny": ("RAFIX 20/16, CZARNY", "", 5.25), "szary metaliczny": ("RAFIX 20/16, SZARY METALICZNY", "", 5.25),
         "brązowy": ("RAFIX 20/16, BRĄZOWY", "", 5.25), "kremowy": ("RAFIX 20/16, KREMOWY", "", 5.25),
         "beżowy": ("RAFIX 20/16, BEŻOWY", "", 5.25)}
RAFIX_REG = [("niklowany", r"^\s*(Fornir|D[ąa]b|Buk|Klon|Orzech|Jesion|Mahoń)"),
             ("beżowy", r"U ?115|be[żz]ow"),                           # 267: Egger Carat beżowy U115
             ("brązowy", r"H ?3734|" + R_ + r"80\d\d"),
             ("kremowy", r"D[ąa]b bia|H ?3165|H ?3395|U ?211|U ?156|" + R_ + r"(9001|1021|1006)"),
             ("szary metaliczny", r"U ?732|U ?502|U ?604|" + R_ + r"(7032|7035|7047|5024)"),
             ("czarny", r"PU ?1802|U ?504|U ?702|U ?899|" + R_ + r"(9005|9004|7016)"),
             ("biały", r"W ?1000|W ?1100|8685|U ?775|" + R_ + r"(9003|9010|9016|1019)|Multipleks bia|MDF bia|Bia[łl]y|Biel"),
             ("niklowany", r"U ?960|RAL")]
# lakier
ODBOJ_CO = 600                                # mm — odbojnik co 60 cm dłuższego boku frontu, min. 2
WKR_TABELA = {270: 8, 300: 6, 350: 6, 400: 8, 450: 8, 500: 6, 550: 6, 600: 8}   # wkręty na parę prowadnic (lista_okuc.py)
WYDAJ = {"M": 3.0, "HG": 2.0}                 # m²/kg: mat/półmat (np. G25) 3, połysk 2
NA_STANIE = {"9005", "9003"}                  # RAL na stanie — nie zamawiamy
KATALIZATOR, ROZPUSZCZALNIK, KROK_KG = 0.50, 0.20, 0.5
BAZA_BIALA = {"9001", "9002", "9003", "9005", "9010", "9016", "7009", "7016", "7024", "7032", "7044", "7047", "1019", "4009",
              "5014", "6019", "6021", "6034"}
NCS_BAZA = {"S 2005-Y60": "biała"}
BAZA_BEZB = {"1016", "1018", "1021", "3003", "3004", "3016", "3028", "5003", "6004", "6011", "6039"}


def _pick(rules, txt, default):
    for k, rx in rules:
        if re.search(rx, txt or "", re.I):
            return k, False
    return default, True


def korpus_text(notes, panels) -> str:
    for keys, v in parse_notes(notes):
        if any("korpus" in k for k in keys):
            return v
    decors = Counter(e.finish for e in panels if decor_code(e.finish))
    return decors.most_common(1)[0][0] if decors else ""


# ------------------------------------------------------------ okucia --------
def drill_diameters(top_raw: bytes) -> Counter:
    """Średnice otworów [mm] z operacji wiercenia w modelu (rekordy DEPTH_TOL$DrillName$hole)."""
    pat = "DEPTH_TOL$DrillName$hole".encode("utf-16le")
    c = Counter()
    for m in re.finditer(re.escape(pat), top_raw):
        seg = top_raw[m.end():m.end() + 400]
        for i in range(len(seg) - 8):
            v = struct.unpack_from("<d", seg, i)[0]
            if 0.0019 < v < 0.0201 and abs(v * 2000 - round(v * 2000)) < 1e-9:
                c[round(v * 1000, 1)] += 1
    return c


_DRZWI = {"dz": "nakładane", "db": "bliźniacze", "dw": "wpuszczane"}


def zawiasy_na_drzwi(variants) -> dict:
    """Komponent DRZWICZKI: $Variant=Dz|Db|dw;…;nz=5 — nz = liczba zawiasów na skrzydło. -> typ -> Counter(nz -> wpisy).
    Liczby wpisów to nie liczba drzwi (komponent zapisuje się kilka razy), pewne są tylko same wartości nz."""
    out = {}
    for v in variants:
        if m := re.match(r"(?i)\$Variant=(dz|db|dw);.*?;nz=(\d+)", v):
            if int(m.group(2)):
                out.setdefault(_DRZWI[m.group(1).lower()], Counter())[int(m.group(2))] += 1
    return out


def ile_z_hamulcem(n: int, nz: Counter) -> tuple[int, bool]:
    """Ulotka ITODI „Zawiasy w Twoim meblu”: na każdych drzwiach co drugi zawias z hamulcem, od pierwszego
    (2→1, 3→2, 4→2, 5→3, 6→3). Szukamy podziału n zawiasów na drzwi po nz sztuk. -> (z hamulcem, czy pewne)"""
    sol = []

    def szukaj(rest, vals, got):
        if not vals:
            if not rest:
                sol.append(got)
            return
        for k in range(rest // vals[0] + 1):
            szukaj(rest - k * vals[0], vals[1:], {**got, vals[0]: k})
    szukaj(n, sorted(nz), {})
    if not nz or not sol:
        return (n + 1) // 2, False
    bm = lambda g: sum(k * ((v + 1) // 2) for v, k in g.items())
    tot = sum(nz.values())
    best = min(sol, key=lambda g: sum(abs(k / max(1, sum(g.values())) - nz[v] / tot) for v, k in g.items()))
    return bm(best), len({bm(g) for g in sol}) == 1


def build_hardware(hw, parts, notes, panels, catalogue, codes=(), holes=None, swiatla=None, nz=None):
    cat = {c["lp"]: c for c in catalogue}
    q = Counter()          # lp -> ilość
    src, extra, uwagi = {}, {}, []
    notes_l = " ".join(notes).lower()
    korpus = korpus_text(notes, panels)
    over = {}                                   # lp -> (nazwa, kod, waga) zamiast katalogu
    prod = {39: ""}                             # lp -> producent zamiast katalogu
    tipon = any(re.search(r"(?i)tip.?on", n) for n, _ in hw) or "push to open" in notes_l
    n_cokol = sum(1 for e in panels if e.designation == "P")

    def add(lp, n, how, l=None):
        q[lp] += n
        src[lp] = f"{src[lp]} + {how}" if lp in (35, 36) and lp in src else how
        if l:
            extra[lp] = l

    dlug = {21: Counter(), 22: Counter(), 49: Counter()}   # lp -> długość -> ilość (w meblu bywa kilka długości)
    dodatki, wsporniki = [], 0                # okucia spoza katalogu: (nazwa, kod, ilość) — muszą być NA LIŚCIE
    hinge_by, plates = Counter(), 0          # typ zawiasu -> ilość (w jednym meblu bywają różne)
    for name, n in hw:
        u = name.upper()
        if "MIMOSROD FI15" in u or u.startswith("MIMOŚRÓD") and "PODW" not in u:
            add(1, n, "model")
        elif "TRZPIEN EURO" in u or "TRZPIEŃ EURO" in u:
            add(2, n, "model")
        elif "PODWOJNY" in u or "PODWÓJNY" in u:
            add(4, n, "model")
        elif "RAFIX" in u:
            rk, rdef = _pick(RAFIX_REG, korpus, "niklowany")
            lp_r = 5 if rk != "niklowany" else 6
            add(lp_r, n, f"model; kolor {rk} wg korpusu „{korpus}”" + (" (reguła domyślna)" if rdef else ""))
            over[lp_r] = RAFIX[rk]
            if rdef:
                uwagi.append(f"Rafix: dekor korpusu „{korpus}” nie ma reguły koloru — przyjęto NIKLOWANY, sprawdź")
            add(8, n, "model (trzpień do Rafix)")
        elif m := re.search(r"290\.54\.90([01])", u):
            # zawieszka boku Häfele/Camar (290.54.900 prawa / .901 lewa) — komplet: zawieszka + płytka 290.54.909
            # + 3 kołki rozporowe 8×60 + 3 wkręty 5×60 (lista_okuc.py: 3 kołki + 3 wkręty na zawieszkę)
            add(11 if m.group(1) == "0" else 12, n, "model")
            add(13, n, "1 płytka na zawieszkę")
            add(92, 3 * n, "3 na zawieszkę")
            add(93, 3 * n, "3 na zawieszkę")
            add(94, 2 * n, "2 na zawieszkę (przykręcenie do boku; jedzie wkręcone, 0 g)")
        elif "DOWEL" in u or "KOŁEK" in u or "KOLEK" in u:
            add(18, n, "model")
        elif re.search(r"TIP.?ON", u):
            add(9, n, "model")
            add(10, n, "model")
        elif m := re.search(r"TANDEM\s*(\d+)", u):
            add(21 if tipon else 22, n, "model")
            dlug[21 if tipon else 22][int(m.group(1))] += n
        elif "173L8100" in u:
            plates += n
        elif "173L8130" in u:
            add(25, n, "model")
        elif re.search(r"71T3750|70T3750|WPUSZCZ", u):
            hinge_by["wpuszczane"] += n
        elif re.search(r"71T3550|71B3550|70T3550|NAKŁAD|NAKLAD", u):
            hinge_by["nakładane"] += n
        elif re.search(r"71T3650|71B3650|BLIŹN|BLIZN", u):
            hinge_by["bliźniacze"] += n
        elif "NS45" in u or "NS-45" in u:
            add(80, n, "model")
        elif "SEKURA" in u or "282.24.720" in u:
            add(19, n, "model")
        elif re.search(r"ERI[CK]+SON", u):
            add(95, n, "model")
        elif "KONFIRMAT" in u:
            add(96, n, "model")
        elif re.search(r"WIESZAK D[EĘ]BOWY", u):
            add(75, n, "model")
        elif "637.24.025" in u:
            add(17, n, "model")
        elif re.search(r"OGRANICZNIK FRONTU|STOPER.?FRONTU", u):
            add(43, n, "model")
        elif re.search(r"MERIDA.*80\s*[X×]\s*80", u):
            add(40, n, "model")
        elif re.search(r"MERIDA.*(51\s*[X×]\s*180|180\s*[X×]\s*51)", u):
            add(44, n, "model")
        elif m := re.search(r"SPR[EĘ][ZŻ]YNA W (D[OÓ][LŁ]|G[OÓ]R)", u):
            add(72 if m.group(1)[0] == "D" else 71, n, "model (sprężyna gazowa klapy)")
        elif re.fullmatch(r"MOCOWANIE (FRONT|KORPUS)", u):
            uwagi.append(f"„{name}” ({n}) — mocowania siłownika klapy, przyjęto w komplecie z siłownikiem, sprawdź")
        elif "PRZEPUST FREZ" in u:
            uwagi.append(f"„{name}” ({n}) — przepust frezowany w płycie, nie jest okuciem, pominięto")
        elif re.search(r"DR[AĄ][ZŻ]EK\s+WYSUWANY", u):
            dodatki.append((name, "", n))
        elif m := re.search(r"DR[AĄ][ZŻ]EK.*?(\d{3,4})", u):
            add(49, n, "model")
            dlug[49][int(m.group(1))] += n
        elif re.search(r"MOCOWANIE DR[AĄ][ZŻ]KA", u):
            wsporniki += n
        elif u in ("RF",):
            uwagi.append(f"„rf” ({n}) — element ABS skrzynki szuflady, nie jest okuciem do paczki, pominięto")
        elif u.startswith("UCHWYT") or re.search(r"HEXA|HEXI|NYXA|BAGIO|VIEFE|COMO", u):
            lp = match_handle(name + " " + notes_l, catalogue)
            opis = next((x.split(":", 1)[1].strip() for x in notes if x.lower().startswith("uchwyt")), "")
            if lp:
                add(lp, n, "model")
                if opis:          # kolor/rozstaw z rysunku bywa inny niż w nazwie z katalogu (320, 265A)
                    over[lp] = (f"UCHWYT wg rysunku: {opis} (katalog: {cat[lp]['nazwa']})",
                                "" if cat[lp]["kod"].startswith("L=") and re.search(r"\d{2}", opis) else cat[lp]["kod"], cat[lp]["waga_g"])
            else:
                dodatki.append((name + (f" ({opis})" if opis else ""), "", n))
        else:
            dodatki.append((name, "", n))

    if wsporniki and not q[49]:
        dodatki.append(("Mocowanie drążka", "", wsporniki))
    elif wsporniki and wsporniki != 2 * q[49]:
        uwagi.append(f"Mocowania drążka: na rysunku {wsporniki}, a drążków {q[49]} (komplet = drążek + 2 wsporniki) — sprawdź")
    if re.search(r"dr[aą][zż]k.*wkr[eę]t.*euro", notes_l):
        uwagi.append("Rysunek: mocowania drążka na krótkie wkręty euro — wkrętów NIE doliczono, dołóż ręcznie")
    if dodatki:
        uwagi.append("Okucia spoza katalogu — są na liście z nazwą z rysunku, bez kodu i wagi, uzupełnij: "
                     + "; ".join(f"{a} {k}" for a, _, k in dodatki))

    if q[11] != q[12]:
        uwagi.append(f"Zawieszki boków: prawych (290.54.900) {q[11]}, lewych (290.54.901) {q[12]} — zwykle po równo, sprawdź w modelu")
    # zawiasy i prowadniki
    if plates and not hinge_by:
        hinge_by["nakładane"] = plates
        uwagi.append("Typ zawiasu nie występuje w tabeli rysunku — przyjęto NAKŁADANE (do sprawdzenia)")
    if hinge_by and sum(hinge_by.values()) != plates:
        uwagi.append(f"Zawiasów {sum(hinge_by.values())}, a prowadników {plates} — powinno być po równo, sprawdź na rysunku")
    for hinge_type, hinges in hinge_by.items():
        i = ("nakładane", "bliźniacze", "wpuszczane").index(hinge_type)
        if tipon:
            add(29 + i, hinges, "model (TIP-ON → bez sprężyny)")
            continue
        nzt = (nz or {}).get(hinge_type) or sum((nz or {}).values(), Counter())
        bm, pewne = ile_z_hamulcem(hinges, nzt)
        add(26 + i, bm, "co drugi zawias na drzwiach z hamulcem")
        add(97 + i, hinges - bm, "co drugi zawias na drzwiach bez hamulca")
        if not pewne:
            uwagi.append(f"Zawiasy {hinge_type}: {hinges} szt., podział {bm} z hamulcem / {hinges - bm} bez jest przybliżony"
                         f" (zawiasów na drzwi wg modelu: {', '.join(map(str, sorted(nzt))) or 'nie odczytano'}) — policz na drzwiach")
    if plates:
        add(24, plates - q[25], "model")

    # przelotki / podzłożenia z tabeli części
    for r in parts:
        d = str(r.get("DESIGNATION", "")).upper()
        if "MERIDA" in d and not q[40] and re.search(r"80\s*[X×]\s*80", d):
            add(40, r["NB_OCCURRENCES"], "model (tabela części)")
        elif "MERIDA" in d and not q[44] and re.search(r"51\s*[X×]\s*180", d):
            add(44, r["NB_OCCURRENCES"], "model (tabela części)")

    # pozycje pochodne (formuły z arkusza itodi)
    if q[4]:   # łączenie blatów: każdy trzpień podwójny łączy 2 złączki, których nie ma wśród mimośrodów modelu
        add(1, 2 * q[4], f"model + 2 × trzpień podwójny ({q[4]}) — łączenie blatów")
    # zaślepek do minifix nie dajemy wcale (decyzja Rafała 04.12.2026) — reguły kolorów ZASL_KOL zostają nieużywane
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
    screw_for = []
    if pairs:
        # regulator frontu 295.1000 — nie dajemy (decyzja Rafała 04.12.2026)
        n_eu = sum(WKR_TABELA.get(L, 6) * k for lp in (21, 22) for L, k in dlug[lp].items()) or 6 * pairs
        add(36, n_eu, "prowadnice → wkręt 3,5×16 (decyzja Rafała 04.12.2026, bez eurowkrętów); ilość wg długości")
        screw_for.append("prowadnice")
        add(89, 2 * pairs, "formuła: 2 (lewe + prawe) × szuflada")
        if q[21]:   # TIP-ON: reling synchronizacji 3/4 na szufladę, długość = światło szuflady − 39 mm
            dl = sorted((round(sw) - 39 for sw, k in (swiatla or Counter()).items() for _ in range(k)), reverse=True)
            if len(dl) != q[21]:
                uwagi.append(f"Reling synchronizacji: szuflad TIP-ON {q[21]}, odczytanych świateł {len(dl)}"
                             f" ({', '.join(map(str, dl)) or 'brak'}) — sprawdź długości")
                dl = (dl + [dl[-1] if dl else 0] * q[21])[:q[21]]
            add(23, q[21], "1 na szufladę TIP-ON; długość = światło − 39 mm",
                ", ".join(f"L={d}" + (f" ×{dl.count(d)}" if len(set(dl)) > 1 else "") for d in sorted(set(dl), reverse=True)))
        add(90, 2 * pairs, "formuła: 2 × szuflada (śruby do regulatorów montowanych we froncie)")
    # stabilizator pleców: plecy HDF 3 mm, co 30 cm po obwodzie
    hdf = [e for e in panels if e.designation.upper() == "B" and e.thickness <= 4]
    if hdf:
        n_st = sum(math.ceil(2 * sum(sorted(e.box)[1:]) / 300) for e in hdf)
        add(41, n_st, f"plecy HDF 3 mm ({len(hdf)} szt.): co 30 cm po obwodzie")
    # odbojniki: fronty nakładane (drzwi FR, fronty szuflad DF): co 60 cm dłuższego boku, min. 2 na front
    nakl = (hinge_by["nakładane"] + hinge_by["bliźniacze"] > 0) if hinge_by else None
    if nakl is None:
        if re.search(r"wpuszcz", notes_l):
            nakl = False
        else:
            nakl = True
            if any(e.designation.upper() in ("FR", "DF") for e in panels):
                uwagi.append("Odbojniki: brak zawiasów i opisu — przyjęto fronty NAKŁADANE, sprawdź")
    fr = [e for e in panels if e.designation.upper() in ("FR", "DF")]
    if nakl and fr:
        n_od = sum(max(2, math.ceil(max(e.box) / ODBOJ_CO)) for e in fr)
        add(91, n_od, f"fronty nakładane ({len(fr)} szt.): co {ODBOJ_CO} mm dłuższego boku, min. 2 na front")
    small_handles = sum(q[lp] for lp in range(51, 60))
    screws = 2 * q[10] + 2 * sum(q[lp] for lp in (*range(26, 32), 97, 98, 99))
    if screws:   # zawiasy i TIP-ON: wkręt 3,5×16 (jak w IMOS, 017.35.637)
        add(36, screws, "2 × (zawiasy + adaptery TIP-ON)")
        screw_for[:0] = ["zawiasy"] + (["TIP-ON"] if q[10] else [])
    if q[80]:    # nóżka NS-45: 3 wkręty 3,5×16 na sztukę (bez muf)
        add(36, 3 * q[80], "3 × nóżka NS-45")
        screw_for.append("nóżki")
    if q[36]:
        over[36] = (f"WKRĘT 3,5X16 ({', '.join(screw_for)})", "017.35.637", 1.0)
        prod[36] = "Häfele"
    h_screws = 2 * small_handles + 2 * q[42]
    if h_screws:
        add(35, h_screws, "2 × (uchwyty + poz. 42)")
    # arkusz itodi: =F77*2+F90*2+SUM(F80:F84)*3+SUM(F85:F86) — po dopisaniu uchwytów Como (poz. 76–77) zakres
    # F80:F84 przesunął się na uchwyty; liczymy katarzynki 3B04/3291 (poz. 78–79) ×3, NS-45 (poz. 80) bez muf
    legs = 2 * (q[73] + q[86]) + 3 * (q[78] + q[79]) + q[81] + q[82]
    if legs:
        add(46, legs, "formuła: nóżki (2×poz.73,86 + 3×poz.78–79 + poz.81–82)")
        add(47, legs, "formuła: tyle co mufy M8")
    legs_screws = 4 * (q[74] + q[75]) + 3 * sum(q[lp] for lp in range(83, 86))
    if legs_screws:
        add(35, legs_screws, "formuła: 4×poz.74–75 + 3×poz.83–85")
    add(87, 1, "stała")

    tandem_w = {21: {250: 1390, 270: 805, 300: 870, 350: 978, 400: 1108, 450: 1208, 500: 1316, 550: 1425},
                22: {250: 640, 270: 685, 300: 754, 350: 869, 400: 995, 450: 1115, 500: 1241, 550: 1367}}
    # okucia skrzynek szuflad (osobna tabelka): minifix 8 kpl. + kołki 8 na szufladę, odjęte od głównej listy
    szuf = {lp: min(q[lp], 8 * pairs) for lp in (1, 2, 18)} if pairs else {}
    out, total = [], 0.0
    for c in catalogue:
        lp = c["lp"]
        if lp == 88:
            continue
        n = q.get(lp, 0)
        w = c["waga_g"]
        c = dict(c)
        if dlug.get(lp):          # prowadnice i drążki: osobny wiersz na każdą długość
            for L, k in sorted(dlug[lp].items(), reverse=True):
                w1 = round(w * L, 1) if lp == 49 else tandem_w[lp].get(L, w)
                wt = (w1 or 0) * k
                total += wt
                out.append({"lp": lp, "nazwa": c["nazwa"], "kod": f"L={L}", "producent": c["producent"], "ilosc": k,
                            "waga_szt": w1, "waga": round(wt, 2), "zrodlo": src.get(lp, ""), "grupa": ""})
            continue
        if lp in over:
            c["nazwa"], c["kod"], w = over[lp]
        if lp in prod:
            c["producent"] = prod[lp]
        for grupa, k in (("", n - szuf.get(lp, 0)), ("szuflady", szuf.get(lp, 0))):
            if grupa and not k:
                continue
            wt = (w or 0) * k
            total += wt
            how = f"8 × szuflada ({pairs})" if grupa else src.get(lp, "")
            if not grupa and lp in szuf and szuf[lp]:
                how += f"; minus {szuf[lp]} do szuflad (osobna tabelka)"
            out.append({"lp": lp, "nazwa": c["nazwa"], "kod": extra.get(lp) or c["kod"], "producent": c["producent"],
                        "ilosc": k or "", "waga_szt": w, "waga": round(wt, 2) if k else "", "zrodlo": how,
                        "grupa": grupa})
    for name, kod, n in dodatki:
        out.append({"lp": "", "nazwa": name, "kod": kod, "producent": "", "ilosc": n, "waga_szt": None, "waga": "",
                    "zrodlo": "z tabeli rysunku (spoza katalogu)", "grupa": ""})
    bez_wagi = [r["nazwa"] for r in out if r["ilosc"] and r["waga_szt"] is None]
    if bez_wagi:
        uwagi.append("Brak wagi w katalogu (liczone jako 0 g) — uzupełnij waga_g w config/katalog_okuc.json: "
                     + "; ".join(dict.fromkeys(bez_wagi)))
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
    """Wg lakiery.py: m² dookoła (2 strony + krawędzie); mat/półmat 3 m²/kg, połysk 2 m²/kg; zamówienie w górę co 0,5 kg;
    katalizator 50 %, rozpuszczalnik 20 %; RAL 9005/9003 na stanie."""
    colour = next((n for n in notes if LACQ_RX.search(n)), "")
    rows, tot = Counter(), 0.0
    for r in bom:
        if not r["_lakier"]:
            continue
        a = (2 * r["_L"] * r["_W"] + 2 * (r["_L"] + r["_W"]) * r["_T"]) / 1e6
        rows[r["KOLEKCJA"].strip()] += a
        tot += a
    m = re.search(r"(?i)\b(NCS|RAL)\s*((?:S\s*)?[0-9]{4}(?:-[A-Z0-9]+)?|[0-9]{4})", colour)
    system, kod = (m.group(1).upper(), m.group(2).upper()) if m else ("", "")
    wyk = "HG" if re.search(r"(?i)po[lł]ysk|high ?gloss|\bHG\b|\bG\s*[7-9]\d\b", colour) else "M"
    g = re.search(r"\bG\s*(\d{1,3})\b", colour)
    wyk_txt = ("połysk" if wyk == "HG" else "półmat" if g else "mat") + (f" G{g.group(1)}" if g else "")
    if system == "RAL":
        baza = "biała" if kod in BAZA_BIALA else "bezbarwna" if kod in BAZA_BEZB else "bezbarwna ?"
    else:
        baza = NCS_BAZA.get(kod, "? (NCS — dopisz bazę w NCS_BAZA)") if system == "NCS" else "?"
    kg = tot / WYDAJ[wyk]
    na_stanie = system == "RAL" and kod in NA_STANIE
    zam = 0.0 if na_stanie else math.ceil(kg / KROK_KG - 1e-9) * KROK_KG
    return {"opis": colour, "kolor": f"{system} {kod}".strip(), "wyk": wyk_txt, "baza": baza, "grupy": rows,
            "m2": round(tot, 2), "kg": round(kg, 2), "zam": zam, "kat": round(zam * KATALIZATOR, 2),
            "rozp": round(zam * ROZPUSZCZALNIK, 2), "na_stanie": na_stanie, "wydaj": WYDAJ[wyk]}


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
    main_rows = [r for r in hw_rows if r["ilosc"] and not r.get("grupa")]      # tylko pozycje występujące w projekcie
    szuf_rows = [r for r in hw_rows if r["ilosc"] and r.get("grupa") == "szuflady"]
    for r in main_rows:
        ws.append([r["lp"], r["nazwa"], r["kod"], r["producent"], r["ilosc"], "", r["waga_szt"], r["waga"], r["zrodlo"]])
    if szuf_rows:
        ws.append([])
        ws.append(["", "OKUCIA DO SZUFLAD (skrzynki)"])
        ws[ws.max_row][1].font = Font(bold=True)
        for r in szuf_rows:
            ws.append([r["lp"], r["nazwa"], r["kod"], r["producent"], r["ilosc"], "", r["waga_szt"], r["waga"],
                       r["zrodlo"]])
    ws.append([])
    ws.append(["", "WAGA PACZKI Z OKUCIAMI [kg]", "", "", "", "", "", weight])
    for col, wdt in zip("ABCDEFGHI", (5, 48, 14, 12, 8, 7, 12, 10, 44)):
        ws.column_dimensions[col].width = wdt
    L = lacq
    wl = wb.create_sheet("Lakier")
    if L["grupy"]:
        wl.append(["Opis z rysunku", L["opis"]])
        wl.append(["Kolor", L["kolor"]])
        wl.append(["Wykończenie", L["wyk"]])
        wl.append(["Baza", L["baza"]])
        wl.append([])
        wl.append(["Element", "m² (2 strony + krawędzie)"])
        for g, a in L["grupy"].items():
            wl.append([g, round(a, 2)])
        wl.append(["RAZEM m²", L["m2"]])
        wl.append([f"Zużycie [kg] ({L['wydaj']:g} m²/kg)", L["kg"]])
        wl.append([])
        if L["na_stanie"]:
            wl.append(["ZAMÓWIENIE", "kolor na stanie — nie zamawiać"])
        else:
            wl.append(["ZAMÓWIENIE lakier [kg] (w górę co 0,5)", L["zam"]])
            wl.append(["Katalizator 50 % [kg]", L["kat"]])
            wl.append(["Rozpuszczalnik 20 % [kg]", L["rozp"]])
        wl.column_dimensions["A"].width = 40
        wl.column_dimensions["B"].width = 50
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
    try:
        from pdf_okucia import write_pdf
        tk, _, proj = stem.partition("_")
        u_ok = [u for u in uwagi if not u.startswith(("TK", "Materiał", "Kierunek", "Oznaczenie", "BRAK MATERIAŁU",
                                                        "FORMATKI BEZ"))]
        write_pdf(out / f"{stem}_OKUCIA.pdf", stem, proj, tk, main_rows, weight, u_ok, ZDJECIA, szuf_rows)
    except ImportError as ex:
        print(f"PDF okuć pominięty (brak biblioteki: {ex.name}) — pip install reportlab pillow")


_HW_PATH = re.compile(r"(?i)[\\/](libraries|OKUCIA|PROWADNICE)[\\/]|^\$STD=")


_ZNANE = re.compile(r"(?i)^(7[01][tb]3\d50|173l81\d0|290\.54|sekura|eri[ck]+son|konfirmat|rafix|tip.?on$|mimosrod|trzpien euro"
                    r"|ko[łl]ek fi|dowel|tandem \d|ogranicznik frontu|gtv |viefe|uchwyt|mocowanie dr|dr[aą][zż]ek|nozka)")
# w podzespole bez ścieżki biblioteki: tylko nazwy jednoznaczne — uchwyt, nóżka czy przelotka zawiera w swoim
# pliku samą siebie i policzyłaby się dwa razy (320, 202B: uchwyty ×2)
_RECZNE = re.compile(r"(?i)^(sekura|eri[ck]+son|konfirmat|ogranicznik frontu|mocowanie dr|dr[aą][zż]ek)")


def _is_hw(r) -> bool:
    """Wiersz tabeli części jest okuciem: z biblioteki albo wstawiony ręcznie (bez ścieżki), rozpoznany po nazwie
    (202B: „Drążek ubraniowy 579mm”, „Mocowanie drążka” w podzespołach — TYPE_PART bez TEMPLATE_PATH)."""
    if _HW_PATH.search(str(r.get("TEMPLATE_PATH", ""))) or r.get("OBJECT_TYPE") == "TYPE_STD":
        return True
    return r.get("OBJECT_TYPE") != "TYPE_SA" and bool(_RECZNE.search(str(r.get("DESIGNATION", "")).strip()))


def subassembly_hw(parts, pkg: Path, mult: int = 1, depth: int = 0, seen=()):
    """Okucia z podzespołów TYPE_SA (np. „Podstawa” z szablonu) — TopSolid liczy je w tabeli części i na rysunku
    jako 1 sztukę i NIE rozwija ich okuć. Plik podzespołu jest w paczce: czytamy jego tabelę części i mnożymy
    przez liczbę wystąpień. Formatki podzespołu są już w modelu głównym (D_ELT), więc tu tylko okucia."""
    hw, info = [], []
    for r in parts:
        if r.get("OBJECT_TYPE") != "TYPE_SA" or depth > 4 or _HW_PATH.search(str(r.get("TEMPLATE_PATH", ""))):
            continue          # okucie biblioteczne zapisane jako złożenie (Rafix, kołek) — liczone niżej, nie rozwijamy
        n = int(r.get("NB_OCCURRENCES") or 1) * mult
        name = str(r.get("TEMPLATE_PATH", "")).replace("\\", "/").rsplit("/", 1)[-1]
        des = r.get("DESIGNATION") or name
        f = next((x for x in sorted(pkg.rglob("*.top")) if x.name.lower() == name.lower()), None) if name else None
        if not f or f in seen:
            info.append(f"Podzespół „{des}” ({n} szt.) — brak pliku {name or '?'} w paczce, jego okuć NIE policzono, sprawdź")
            continue
        sub = ts.parts_table(ts.decompress(_long(f).read_bytes()))
        got = []
        for s in sub:
            k = int(s.get("NB_OCCURRENCES") or 0) * n
            if s.get("OBJECT_TYPE") == "TYPE_SA" and not _HW_PATH.search(str(s.get("TEMPLATE_PATH", ""))):
                continue
            if k and _is_hw(s):
                hw.append((s["DESIGNATION"], k))
                got.append(f"{s['DESIGNATION']} {k}")
        h2, i2 = subassembly_hw(sub, pkg, n, depth + 1, (*seen, f))
        hw += h2
        info += i2
        if got:
            agg = Counter()
            for d, k in ((s["DESIGNATION"], int(s.get("NB_OCCURRENCES") or 0) * n) for s in sub if _is_hw(s)):
                agg[d] += k
            got = [f"{d} {k}" for d, k in agg.items() if k]
            info.append(f"Podzespół „{des}” ({n} szt., {name}) — dodano okucia spoza tabeli rysunku: " + ", ".join(got))
    return hw, info


def _hw_key(name: str) -> str:
    u = re.sub(r"\s+", " ", name.upper()).strip()
    if re.search(r"8\s*X\s*35", u) and re.search(r"KO[ŁL]EK|DOWEL", u):
        return "KOŁEK 8x35"          # rysunek „DOWEL 8x35”, model „KOŁEK FI 8x35 MM”
    return u


def sa_not_in_dft(dft_hw, parts, sa_hw):
    """Tabela okuć na rysunku bywa z rozwiniętymi podzespołami (265A, 268 — szafa z korpusów „ZŁOŻENIE …”),
    a bywa tylko z poziomu głównego (266 — podstawa). Na każdą pozycję: rysunek − część główna modelu = to, co
    rysunek już ma z podzespołów; dodajemy tylko brakującą resztę. Bez tabeli na rysunku (202B) — wszystko."""
    if not dft_hw or not sa_hw:
        return sa_hw, []
    d, m, sa, nm = Counter(), Counter(), Counter(), {}
    for n, k in dft_hw:
        d[_hw_key(n)] += k
    for r in parts:
        if r.get("OBJECT_TYPE") != "TYPE_SA" or _HW_PATH.search(str(r.get("TEMPLATE_PATH", ""))):
            m[_hw_key(str(r.get("DESIGNATION", "")))] += int(r.get("NB_OCCURRENCES") or 0)
    for n, k in sa_hw:
        sa[_hw_key(n)] += k
        nm.setdefault(_hw_key(n), n)
    out, skip = [], []
    for k, n in sa.items():
        add = max(0, n - max(0, d[k] - m[k]))
        if add:
            out.append((nm[k], add))
        if add < n:
            skip.append(f"{nm[k]} {n - add}")
    return out, skip


def missing_in_dft(dft_hw, parts):
    """Okucia z modelu głównego, których tabela rysunku w ogóle nie wymienia (281A: 8 zawiasów 71t3650)."""
    d = {_hw_key(n) for n, _ in dft_hw}
    out = Counter()
    for r in parts:
        n = str(r.get("DESIGNATION", "")).strip()
        if _ZNANE.search(n) and _hw_key(n) not in d:
            out[n] += int(r.get("NB_OCCURRENCES") or 0)
    return [(n, k) for n, k in out.items() if k]


def run_one(top: Path, dft, tk_arg, out: Path, pkg: Path | None = None):
    project = (dft or top).stem
    top_raw = ts.decompress(_long(top).read_bytes())
    top_str = ts.strings(top_raw)
    dft_raw = ts.decompress(_long(dft).read_bytes()) if dft else b""
    des_map, hw, notes = ts.dft_tables(ts.dft_texts(dft_raw)) if dft else ({}, [], [])
    parts = ts.parts_table(top_raw)
    sa_hw, sa_info = subassembly_hw(parts, pkg or top.parent)
    sa_hw, sa_skip = sa_not_in_dft(hw, parts, sa_hw)
    if sa_skip:
        sa_info = [i for i in sa_info if not i.startswith("Podzespół") or "NIE policzono" in i]
        sa_info.append("Okucia podzespołów są już w tabeli na rysunku — nie dodano drugi raz: " + ", ".join(sa_skip))
    braki = missing_in_dft(hw, parts)
    if braki:
        sa_info.append("W tabeli na rysunku brakuje okuć, które są w modelu — dodano z modelu: "
                       + ", ".join(f"{n} {k}" for n, k in braki))
    szt = sorted({t.strip() for t, _ in (ts.dft_texts(dft_raw) if dft else []) if re.fullmatch(r"(?i)\s*([2-9]|\d\d)\s*(x\s*)?szt\.?.*", t)})
    if szt:
        sa_info.append(f"Na rysunku jest napis „{', '.join(szt)}” — okucia policzono na 1 mebel, sprawdź czy nie trzeba pomnożyć")
    hw = list(hw) + sa_hw + braki
    codes = sorted({t for _, t in top_str if t.startswith("$Variant=")})
    ts_elems = ts.elements(top_raw, top_str)
    panels = ts.panel_elements(ts_elems, des_map, [h for h, _ in hw])
    ts.assign_grain(top_raw, top_str, panels)
    ts.mark_pockets(top_str, ts_elems, panels)
    roots = ts.bom_roots(top_raw, top_str)

    tk = tk_arg
    cdate = ts.creation_date(top_str)
    if not tk and cdate:
        try:
            tk = str(dt.datetime.strptime(cdate, "%d/%m/%Y").isocalendar()[1])
        except ValueError:
            pass
    tk = tk or "XX"
    stem = f"TK{tk}_{project}"
    bom = build_bom(panels, project, tk, notes)
    catalogue = json.loads((CFG / "katalog_okuc.json").read_text(encoding="utf-8"))
    swiatla = Counter()    # światło szuflady (SW) z komponentu TANDEM#V=1: każde wstawienie zapisane 2×
    for v, k in Counter(t for _, t in top_str if t.startswith("$Variant=")).items():
        if m := re.search(r"[;]SW=([\d.]+)", v):
            swiatla[float(m.group(1)) * 1000] += max(1, k // 2)
    hw_rows, weight, uwagi = build_hardware(hw, parts, notes, panels, catalogue, codes,
                                            drill_diameters(top_raw), swiatla,
                                            zawiasy_na_drzwi(t for _, t in top_str))
    uwagi.extend(sa_info)
    lacq = build_lacquer(bom, notes)
    uwagi.insert(0, f"TK{tk} podpowiedziane z daty utworzenia projektu {cdate} — zmień parametrem --tk" if not tk_arg else f"TK{tk} podane ręcznie")
    assumed = sorted(f"{e.designation}_{e.eid}_A" for e in panels if "#oznaczenie_przypisane" in e.props)
    if assumed:
        uwagi.append("Oznaczenie przypisane po podobieństwie (brak na rysunku) — sprawdź: " + ", ".join(assumed))
    z_rys = sorted(r["NAZWA"] for r in bom if r["_msrc"] in ("rysunek", "domyślny"))
    if z_rys:
        uwagi.append("Materiał wzięty z opisu na rysunku / dekoru projektu (brak w modelu) — sprawdź: " + ", ".join(z_rys))
    brak = sorted(r["NAZWA"] for r in bom if not r["MATERIAL"])
    if brak:
        uwagi.append("BRAK MATERIAŁU — uzupełnij ręcznie: " + ", ".join(brak))
    got = {e.eid for e in panels}
    brak_wym = sorted(f"{des_map.get(i, '?')}_{i}_A ({fin})" for i, _, fin in roots if i not in got and i in des_map)
    if brak_wym:
        uwagi.append("FORMATKI BEZ WYMIARU — są w modelu (komponent, np. plecy z wpustem), ale wymiaru nie da się odczytać,"
                     " NIE MA ICH W CSV, dopisz ręcznie: " + ", ".join(brak_wym))
    guessed = sorted(f"{e.designation}_{e.eid}_A" for e in panels if e.grain_axis is None)
    if guessed:
        uwagi.append("Kierunek słojów nieodczytany z pliku (DL/SZER regułą — sprawdź): " + ", ".join(guessed))
    write_outputs(out, stem, bom, hw_rows, weight, uwagi, lacq, notes)
    print(f"{stem}: {len(bom)} formatek, okucia {sum(1 for r in hw_rows if r['ilosc'])} pozycji, "
          f"waga paczki {weight} kg, lakier {lacq['m2']} m² / zamówić {lacq['zam']} kg -> {out}")
    return stem, hw_rows, weight


def write_zbiorcze(out: Path, wyniki: list, bledy: list):
    """Suma okuć z wielu mebli: ZBIORCZE_OKUCIA.xlsx (suma + rozbicie na meble) i ZBIORCZE_OKUCIA.pdf."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    out.mkdir(parents=True, exist_ok=True)
    stems = [s for s, _, _ in wyniki]
    suma, per = {}, {}
    for stem, rows, _ in wyniki:
        for r in rows:
            if not r["ilosc"]:
                continue
            if r["lp"] == 36:       # te same wkręty, w nazwie tylko zastosowanie — jeden wiersz do zamówienia
                r = dict(r, nazwa="WKRĘT 3,5X16")
            k = (r.get("grupa") or "", r["lp"], r["nazwa"], r["kod"])
            if k not in suma:
                suma[k] = dict(r, ilosc=0, waga=0, zrodlo="")
            suma[k]["ilosc"] += r["ilosc"]
            suma[k]["waga"] += r["waga"] or 0
            per.setdefault(k, Counter())[stem] += r["ilosc"]
    srt = sorted(suma, key=lambda k: (k[0], k[1] if isinstance(k[1], (int, float)) else 9999, k[2]))
    for k in srt:
        suma[k]["waga"] = round(suma[k]["waga"], 1)
        suma[k]["zrodlo"] = ", ".join(f"{s.partition('_')[2] or s}: {n:g}" for s, n in per[k].items())
    main_rows = [suma[k] for k in srt if not k[0]]
    szuf_rows = [suma[k] for k in srt if k[0] == "szuflady"]
    waga = round(sum(w for _, _, w in wyniki), 2)
    tks = sorted({s.partition("_")[0] for s in stems})
    nazwa = f"ZBIORCZE — {len(wyniki)} mebli"

    wb = Workbook()
    ws = wb.active
    ws.title = "Suma"
    ws.append([f"Okucia zbiorcze — {len(wyniki)} mebli: " + ", ".join(stems)])
    ws.append(["L.P.", "NAZWA", "KOD", "PRODUCENT", "ILOŚĆ", "WAGA [g]/szt", "WAGA [g]", "MEBLE (ilość)"])
    for c in ws[2]:
        c.font = Font(bold=True)
    for grp, rows in (("", main_rows), ("OKUCIA DO SZUFLAD (skrzynki)", szuf_rows)):
        if grp and rows:
            ws.append([])
            ws.append(["", grp])
            ws[ws.max_row][1].font = Font(bold=True)
        for r in rows:
            ws.append([r["lp"], r["nazwa"], r["kod"], r["producent"], r["ilosc"], r["waga_szt"], r["waga"], r["zrodlo"]])
    ws.append([])
    ws.append(["", "WAGA OKUĆ RAZEM [kg]", "", "", "", "", waga])
    for col, wdt in zip("ABCDEFGH", (5, 48, 14, 12, 8, 12, 10, 60)):
        ws.column_dimensions[col].width = wdt
    wm = wb.create_sheet("Rozbicie na meble")
    wm.append(["L.P.", "NAZWA", "KOD"] + stems + ["SUMA"])
    for c in wm[1]:
        c.font = Font(bold=True)
    for k in srt:
        wm.append([k[1], (k[2] + "  [szuflady]") if k[0] else k[2], k[3]] + [per[k].get(s, 0) for s in stems]
                  + [suma[k]["ilosc"]])
    wm.append(["", "WAGA [kg]", ""] + [w for _, _, w in wyniki] + [waga])
    wm.column_dimensions["B"].width = 48
    wm.column_dimensions["C"].width = 14
    wb.save(out / "ZBIORCZE_OKUCIA.xlsx")
    uwagi = ["Meble w zestawieniu (waga okuć): " + ", ".join(f"{s} ({w:g} kg)" for s, _, w in wyniki)]
    uwagi += [f"NIE POLICZONO — błąd przy {b}" for b in bledy]
    try:
        from pdf_okucia import write_pdf
        write_pdf(out / "ZBIORCZE_OKUCIA.pdf", nazwa, f"{len(wyniki)} mebli", ", ".join(tks), main_rows, waga,
                  uwagi, ZDJECIA, szuf_rows)
    except Exception as e:
        print(f"PDF zbiorczy nie powstał ({e}) — jest ZBIORCZE_OKUCIA.xlsx")
    print(f"\nZBIORCZE: {len(wyniki)} mebli, {len(main_rows) + len(szuf_rows)} pozycji, waga okuć {waga} kg -> {out}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paczka", type=Path, nargs="+", help="zip od projektanta albo rozpakowany folder (można kilka)")
    ap.add_argument("--tk", help="tydzień kalendarzowy (domyślnie z daty utworzenia projektu)")
    ap.add_argument("--out", type=Path, help="folder wyników (domyślnie 'wyniki' obok paczki)")
    a = ap.parse_args()

    wyniki, bledy = [], []
    for paczka in a.paczka:
        base = a.out or paczka.resolve().parent / "wyniki"
        print(f"\n=== {paczka.name}")
        try:
            if not paczka.exists():
                raise FileNotFoundError(f"nie ma takiego pliku/folderu: {paczka}")
            base.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="p2b") as tmp:
                pkgs = open_packages(paczka, Path(tmp))
                for top, dft, pkg in pkgs:
                    out = base / (dft or top).stem if len(pkgs) > 1 else base
                    wyniki.append(run_one(top, dft, a.tk, out, pkg))
        except Exception:
            import traceback
            err = traceback.format_exc()
            bledy.append(paczka.name)
            print(f"\n!!! BŁĄD przy {paczka.name} — wyślij ten tekst albo plik BLAD.txt z folderu wyniki:\n" + err)
            try:
                base.mkdir(parents=True, exist_ok=True)
                (base / f"BLAD_{paczka.stem}.txt").write_text(str(paczka) + "\n\n" + err, encoding="utf-8")
            except Exception:
                pass
    if len(wyniki) > 1:
        write_zbiorcze(a.out or a.paczka[0].resolve().parent / "wyniki", wyniki, bledy)
    if bledy:
        print("\n!!! NIE POLICZONO: " + ", ".join(bledy))
    return 1 if bledy else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        err = traceback.format_exc()
        print("\nBŁĄD — wyślij ten tekst (albo plik BLAD.txt z folderu wyniki):\n" + err)
        try:
            o = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path("wyniki")
            o.mkdir(parents=True, exist_ok=True)
            (o / "BLAD.txt").write_text(" ".join(sys.argv) + "\n\n" + err, encoding="utf-8")
        except Exception:
            pass
        sys.exit(1)
