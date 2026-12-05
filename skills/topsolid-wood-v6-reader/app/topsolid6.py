"""Read-only reader for TopSolid v6.21 (TopSolid'Wood 2020) .top / .dft files.

No TopSolid installation needed. Nothing is ever written back to the source files.
Format notes: ../FORMAT_TOP_V6.md
"""
from __future__ import annotations

import bisect
import math
import re
import struct
import zlib
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

MAGIC = b"TOPCOMPRESS_V1.0"
_U16 = re.compile(rb"(?:[\x20-\x7e\xa0-\xff]\x00|[\x00-\x7f][\x01\x20\x21])+")


def decompress(data: bytes) -> bytes:
    """TOPCOMPRESS_V1.0 + blocks of [u32 raw][u32 packed][zlib]."""
    if not data.startswith(MAGIC):
        return data
    pos, out = len(MAGIC), bytearray()
    while pos + 8 <= len(data):
        _raw, packed = struct.unpack_from("<II", data, pos)
        pos += 8
        out += zlib.decompress(data[pos:pos + packed])
        pos += packed
    return bytes(out)


def strings(raw: bytes) -> list[tuple[int, str]]:
    """Length-prefixed UTF-16LE strings: [(offset, text)]."""
    out = []
    for m in _U16.finditer(raw):
        s = m.start()
        n = (m.end() - s) // 2
        if s >= 4:
            ln = struct.unpack_from("<I", raw, s - 4)[0]
            if 1 <= ln <= n:
                out.append((s, raw[s:s + 2 * ln].decode("utf-16-le", "replace")))
    return out


# ---------------------------------------------------------------- .top ------
def parts_table(raw: bytes) -> list[dict]:
    """Document parts table (OBJECT_TYPE, DESIGNATION, NB_OCCURRENCES, ...)."""
    u32 = lambda p: struct.unpack_from("<I", raw, p)[0]  # noqa: E731
    k = raw.find("OBJECT_TYPE".encode("utf-16-le"))
    if k < 0:
        return []
    p = k - 8
    ncols, p = u32(p), p + 4
    cols = []
    for _ in range(ncols):
        n = u32(p)
        cols.append(raw[p + 4:p + 4 + 2 * n].decode("utf-16-le"))
        p += 4 + 2 * n + 4
    nrows, p = u32(p), p + 4
    rows = []
    for _ in range(nrows):
        if u32(p) != ncols:
            break
        p += 4
        vals = []
        for _ in range(ncols):
            t = u32(p)
            if t == 1:
                n = u32(p + 4)
                vals.append(raw[p + 8:p + 8 + 2 * n].decode("utf-16-le"))
                p += 8 + 2 * n
            elif t == 2:
                vals.append(u32(p + 4))
                p += 8
            else:
                raise ValueError(f"value type {t} at {p:#x}")
        rows.append(dict(zip(cols, vals)))
    return rows


def _boxes(seg: bytes, base: int):
    """All axis-aligned boxes (6 doubles min/max) in seg -> [(abs_offset, (dx,dy,dz) mm)]."""
    res = []
    for a in range(8):
        n = (len(seg) - a) // 8
        if n < 6:
            continue
        x = np.frombuffer(seg, dtype="<f8", count=n, offset=a)
        with np.errstate(all="ignore"):
            ok = np.isfinite(x) & (np.abs(x) < 10)
            m = ok[:-5] & ok[1:-4] & ok[2:-3] & ok[3:-2] & ok[4:-1] & ok[5:]
            e0, e1, e2 = x[1:-4] - x[:-5], x[3:-2] - x[2:-3], x[5:] - x[4:-1]
            m &= (e0 > 0) & (e1 > 0) & (e2 > 0)
        for i in np.nonzero(m)[0]:
            ext = (round(e0[i] * 1000, 1), round(e1[i] * 1000, 1), round(e2[i] * 1000, 1))
            srt = sorted(ext)
            if srt[0] >= 2.9 and srt[1] >= 20 and srt[2] < 5000 and 1000.0 not in ext:
                res.append((base + a + 8 * i, ext))
    return sorted(res)


_DECOR = re.compile(r"\s*[A-Z]{0,3}\d{3,5}[A-Z]?\b")


def _is_key(t: str) -> bool:
    """Property keys look like '$designation', '$property_bom_image'; materials like '$acer' are short."""
    return t.startswith("$") and ("_" in t or t in ("$designation", "$reference", "$supplier", "$tool", "$hole", "$SET", "$CAM"))


@dataclass
class Element:
    eid: int
    kind: str                 # '#part' | '#shape'
    offset: int
    base_material: str = ""
    finish: str = ""
    designation: str = ""
    has_bom: bool = False
    box: tuple | None = None  # (dx, dy, dz) mm in assembly frame
    pocket: bool = False      # operacja kieszeni (frez) w rekordzie — ramka na froncie frezowanym
    grain_axis: int | None = None  # 0/1/2 = X/Y/Z złożenia; oś X ramy rozkroju (= kierunek DL)
    props: list = field(default_factory=list)

    @property
    def thickness(self):
        return min(self.box) if self.box else None


def elements(raw: bytes, strs=None) -> list[Element]:
    strs = strs or strings(raw)
    idx = [i for i, (_, t) in enumerate(strs)
           if t == "D_ELT" and i + 1 < len(strs) and strs[i + 1][1] in ("#part", "#shape")]
    out = []
    for n, i in enumerate(idx):
        off = strs[i][0]
        nxt_i = idx[n + 1] if n + 1 < len(idx) else len(strs)
        nxt_off = strs[nxt_i][0] if nxt_i < len(strs) else len(raw)
        # next D_ELT of any kind bounds the property list
        j = i + 1
        while j < len(strs) and strs[j][1] != "D_ELT":
            j += 1
        props = [t for _, t in strs[i + 1:j]]
        e = Element(eid=struct.unpack_from("<I", raw, off + 18)[0], kind=strs[i + 1][1], offset=off,
                    props=props, has_bom="$property_bom_image" in props)
        if len(props) > 1 and not _is_key(props[1]):
            e.base_material = props[1]
            cand = [t for t in props[2:8] if not t.startswith(("$", "%", "R_")) and len(t) > 1]
            dec = [t for t in cand if _DECOR.match(t) or "HDF" in t.upper()]
            e.finish = dec[0] if dec else (props[2] if len(props) > 2 and not props[2].startswith("$") else "")
        if "$designation" in props:
            k = props.index("$designation")
            if k + 1 < len(props) and not props[k + 1].startswith("$"):
                e.designation = props[k + 1].strip()
        seg_end = min(max(nxt_off, off + 0x400), off + 0x8000)
        bx = _boxes(raw[off:seg_end], off)
        if bx:
            e.box = Counter(b for _, b in bx).most_common(1)[0][0]
        out.append(e)
    return out


def _frame_x_axis(raw: bytes, off: int):
    """$sawing-up_frame_property: origin(3) + oś X(3) + oś Y(3) jako double; zwykle 58 B za początkiem nazwy."""
    for st in [58] + list(range(0, 0x300)):
        p = off + st
        if p + 72 > len(raw):
            return None
        v = struct.unpack_from("<9d", raw, p)
        a, b = v[3:6], v[6:9]
        if all(map(math.isfinite, v)) and abs(sum(x * x for x in a) - 1) < 1e-9 and abs(sum(x * x for x in b) - 1) < 1e-9 \
                and abs(sum(x * y for x, y in zip(a, b))) < 1e-9 and max(abs(x) for x in v[:3]) < 20:
            return max(range(3), key=lambda i: abs(a[i]))
    return None


def assign_grain(raw: bytes, strs, panels: list[Element]) -> None:
    """Rama rozkroju formatki leży przed jej rekordem D_ELT (między poprzednią formatką a nią)."""
    frames = [o for o, t in strs if t == "$sawing-up_frame_property"]
    prev = 0
    for e in sorted(panels, key=lambda e: e.offset):
        k = bisect.bisect_left(frames, e.offset) - 1
        if k >= 0 and frames[k] > prev:
            e.grain_axis = _frame_x_axis(raw, frames[k])
        prev = e.offset


def mark_pockets(strs, elems: list[Element], panels: list[Element]) -> None:
    """Frezowanie frontu (ramka) = $pocket_machining_property w rekordzie formatki lub tuż przed nim
    (243: 6/6 frontów frezowanych; 256, 242: 0 frontów gładkich)."""
    eo = sorted(e.offset for e in elems)
    po = [o for o, t in strs if t.startswith("$pocket_machining_property")]
    for e in panels:
        k = bisect.bisect_left(eo, e.offset)
        start = eo[k - 1] if k > 0 else 0
        end = eo[k + 1] if k + 1 < len(eo) else float("inf")
        i = bisect.bisect_left(po, start)
        e.pocket = i < len(po) and po[i] < end


def creation_date(strs) -> str | None:
    for k, (_, t) in enumerate(strs[:400]):
        if t == "$CREATION_DATE" and k + 1 < len(strs):
            return strs[k + 1][1]
    return None


# ---------------------------------------------------------------- .dft ------
def dft_texts(raw: bytes, strs=None) -> list[tuple[str, str]]:
    """Drawing texts in file order: [(text, font)]."""
    strs = strs or strings(raw)
    return [(strs[k + 1][1], strs[k + 2][1]) for k, (_, t) in enumerate(strs[:-2]) if t == "R_TEXT"]


def _column(texts, header, stop_pred):
    vals = []
    try:
        k = [t for t, _ in texts].index(header)
    except ValueError:
        return vals, -1
    for t, _ in texts[k + 1:]:
        if stop_pred(t):
            break
        vals.append(t)
    return vals, k


def dft_tables(texts):
    """Returns ({index: designation}, [(hardware name, qty)], notes)."""
    words = [t for t, _ in texts]
    des_map = {}
    if "OZNACZENIE" in words and "IDENTYFIKATOR_ELEMENTU" in words:
        k1, k2 = words.index("OZNACZENIE"), words.index("IDENTYFIKATOR_ELEMENTU")
        des = words[k1 + 1:k2]
        ids = words[k2 + 1:k2 + 1 + len(des)]
        for d, i in zip(des, ids):
            if i.isdigit():
                des_map[int(i)] = d.strip()
    hw = []
    if "NAZWA" in words:
        k = words.index("NAZWA")
        q = next((j for j in range(k + 1, len(words)) if words[j].upper().startswith("ILO")), None)
        if q:
            names = words[k + 1:q]
            qtys = words[q + 1:q + 1 + len(names)]
            for nm, qt in zip(names, qtys):
                try:
                    hw.append((nm.strip(), int(float(qt.replace(",", ".")))))
                except ValueError:
                    pass
    # etykiety strzałek: pary „OZNACZENIE”, „INDEKS” (rysunki bez tabeli OZNACZENIE/IDENTYFIKATOR)
    for (a, fa), (b, _) in zip(texts, texts[1:]):
        if fa == "IsonormD" and b.isdigit() and re.fullmatch(r"[A-Z][A-Z0-9_]{0,11}", a.strip()):
            des_map.setdefault(int(b), a.strip())
    notes = [t.strip() for t, f in texts
             if ":" in t and len(t) > 8 and not t.lower().startswith(("data:", "rewizja:")) and "<" not in t]
    return des_map, hw, list(dict.fromkeys(notes))


_PANEL_MAT = re.compile(r"(?i)mdf|hdf|wood%|\$acer|pb_|mel|%moje%|plyt|płyt|sklejk|ply")


# oznaczenia, które są okuciem / elementem kupowanym, a nie formatką (202: uchwyty drewniane, mocowanie drążka, kołki)
_NOT_PANEL = re.compile(r"(?i)^(uchwyt|mocowanie|dowel|ko[łl]ek|trzpie|mimo[sś]r|minifix|rafix|wkr[eę]t|zawias|prowadn|"
                        r"tandem|n[oó][żz]k|drą[żz]ek|dr[aą]zek|\d{4}_\d\d_\d\d)")


def bom_roots(raw: bytes, strs=None) -> list[tuple[int, str, str]]:
    """Formatki wg rekordów D_SH_OP_ROOT z $property_bom_image (id, materiał bazowy, wykończenie).
    Obejmuje też elementy z komponentów (np. plecy z wpustem), które nie mają własnego D_ELT."""
    strs = strs or strings(raw)
    out = []
    for k, (o, t) in enumerate(strs):
        if t != "D_SH_OP_ROOT" or k + 3 >= len(strs):
            continue
        nx = [x for _, x in strs[k + 1:k + 4]]
        if nx[0] == "$property_bom_image" and nx[1].startswith("##"):
            out.append((struct.unpack_from("<I", raw, o + 41)[0], nx[1], nx[2]))
    return out


def panel_elements(elems: list[Element], dft_designations: dict[int, str], hardware_names=()) -> list[Element]:
    """Elements that are formatki in the cutting BOM (verified 41/41 on project 256)."""
    hw = {h.lower() for h in hardware_names}
    out, orphans = [], []
    for k, e in enumerate(elems):
        e.designation = e.designation or dft_designations.get(e.eid, "")
        if not e.designation and e.kind == "#part":   # oznaczenie na poprzedzającym #shape o tym samym gabarycie
            for p in elems[max(0, k - 3):k][::-1]:
                if p.designation and p.box and e.box and sorted(p.box)[:2] == sorted(e.box)[:2]:  # długość bywa „modyfikowana”
                    e.designation = p.designation
                    break
        if not e.designation and e.kind == "#part" and e.box and "$property_bom_image" in e.props[:4]:
            orphans.append(e)
            continue
        if not e.designation or e.designation.lower() in hw or not e.box or _NOT_PANEL.match(e.designation) \
                or e.base_material in ("$steel", "$aluminium", "$plastic"):
            continue
        head = e.props[:6]
        if e.kind == "#part":
            ok = True
        else:
            ok = "$property_bom_image" in head and "$designation" in head and bool(_PANEL_MAT.search(e.base_material))
        if ok:
            out.append(e)
    # formatka bez oznaczenia: jednoznaczne oznaczenie innej formatki o tym samym wykończeniu i przekroju
    for e in orphans:
        cand = [o for o in out if o.finish == e.finish and sorted(o.box)[:2] == sorted(e.box)[:2]]
        names = {o.designation for o in cand}
        if len(names) > 1:   # np. blenda i cokół 50×18: weź oznaczenie elementu o najbliższym numerze (ten sam moduł)
            names = {min(cand, key=lambda o: abs(o.eid - e.eid)).designation}
        if len(names) == 1:
            e.designation = names.pop()
            e.props = e.props + ["#oznaczenie_przypisane"]
            out.append(e)
    return out
