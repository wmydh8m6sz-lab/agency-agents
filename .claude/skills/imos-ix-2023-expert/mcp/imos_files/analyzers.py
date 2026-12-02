"""Read-only analyzers for files produced by imos iX 2023.

Pure functions (no MCP dependency) so they can be unit-tested and reused from
scripts. Nothing here ever writes to a source file. Every path goes through
``PathPolicy`` which restricts access to configured root folders.

Covered formats
---------------
* DXF   - layers, blocks, XDATA app ids, 3DSOLID panels (bbox), drill circles
* XML   - structural outline of unknown schemas (orders, imos XML exports)
* CSV / XLSX parts lists - normalisation + comparison with order documents
* NC    - woodWOP .mpr (Homag) and Biesse .cix: header + operation summary
"""
from __future__ import annotations

import csv
import io
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

MAX_FILE_BYTES = int(os.environ.get("IMOS_FILES_MAX_BYTES", 200 * 1024 * 1024))


# --------------------------------------------------------------------------- #
# Path policy
# --------------------------------------------------------------------------- #
class PolicyError(ValueError):
    """Raised when a path is outside the allowed roots or otherwise refused."""


@dataclass
class PathPolicy:
    roots: list[Path] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> "PathPolicy":
        raw = os.environ.get("IMOS_FILES_ROOTS", "")
        roots = [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p.strip()]
        return cls(roots)

    def check(self, path: str) -> Path:
        if not self.roots:
            raise PolicyError("IMOS_FILES_ROOTS is not configured - no folder is readable.")
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = self.roots[0] / p
        p = p.resolve()
        if not any(p == r or r in p.parents for r in self.roots):
            raise PolicyError(f"Path outside allowed roots: {p}")
        if not p.exists():
            raise PolicyError(f"File not found: {p}")
        if p.is_file() and p.stat().st_size > MAX_FILE_BYTES:
            raise PolicyError(f"File too large ({p.stat().st_size} bytes): {p}")
        return p


# --------------------------------------------------------------------------- #
# Folder listing
# --------------------------------------------------------------------------- #
def list_files(root: Path, pattern: str = "*", limit: int = 500) -> list[dict[str, Any]]:
    out = []
    for p in sorted(root.rglob(pattern)):
        if p.is_file():
            st = p.stat()
            out.append({"path": str(p), "size": st.st_size, "modified": int(st.st_mtime)})
            if len(out) >= limit:
                break
    return out


# --------------------------------------------------------------------------- #
# DXF
# --------------------------------------------------------------------------- #
def _load_dxf(path: Path):
    import ezdxf
    from ezdxf import recover

    try:
        return ezdxf.readfile(path)
    except ezdxf.DXFStructureError:
        doc, _auditor = recover.readfile(path)
        return doc


def dxf_summary(path: Path) -> dict[str, Any]:
    """Layers, entity statistics, blocks, XDATA application ids, extents."""
    from ezdxf import bbox

    doc = _load_dxf(path)
    msp = doc.modelspace()
    by_type = Counter()
    by_layer: dict[str, Counter] = defaultdict(Counter)
    xdata_apps = Counter()
    ext_dict_count = 0
    for e in msp:
        t = e.dxftype()
        by_type[t] += 1
        by_layer[e.dxf.get("layer", "0")][t] += 1
        if e.xdata:
            for app in e.xdata.data.keys():
                xdata_apps[app] += 1
        if e.has_extension_dict:
            ext_dict_count += 1
    ext = bbox.extents(msp, fast=True)
    blocks = [
        {"name": b.name, "entities": len(b)}
        for b in doc.blocks
        if not b.name.startswith("*")
    ]
    return {
        "file": str(path),
        "dxfversion": doc.dxfversion,
        "units": doc.header.get("$INSUNITS"),
        "extents": (
            {"min": list(ext.extmin), "max": list(ext.extmax), "size": list(ext.size)}
            if ext.has_data
            else None
        ),
        "entity_types": dict(by_type.most_common()),
        "layers": {
            name: {"entities": dict(c), "total": sum(c.values())}
            for name, c in sorted(by_layer.items())
        },
        "layer_table": [l.dxf.name for l in doc.layers],
        "blocks": blocks[:300],
        "xdata_apps": dict(xdata_apps),
        "entities_with_extension_dict": ext_dict_count,
        "registered_appids": [a.dxf.name for a in doc.appids],
    }


def _solid_bbox(entity) -> tuple[list[float], list[float]] | None:
    """Axis-aligned bbox of a 3DSOLID from its ACIS body (flat faces only)."""
    from ezdxf.acis import api as acis

    try:
        bodies = acis.load_dxf(entity)
    except Exception:
        return None
    pts = []
    for body in bodies:
        try:
            for mesh in acis.mesh_from_body(body):
                pts.extend(mesh.vertices)
        except Exception:
            continue
    if not pts:
        return None
    xs, ys, zs = zip(*((p[0], p[1], p[2]) for p in pts))
    return [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]


def dxf_panels(path: Path, layer_regex: str | None = None, limit: int = 2000) -> dict[str, Any]:
    """Approximate panel list from 3DSOLIDs (and INSERTs of blocks with solids).

    Dimensions are the sorted bbox sides: length >= width >= thickness.
    Only reliable for axis-aligned, box-like panels (the common case).
    """
    doc = _load_dxf(path)
    msp = doc.modelspace()
    rx = re.compile(layer_regex) if layer_regex else None
    panels, skipped = [], 0

    def handle(e, layer_override=None):
        nonlocal skipped
        layer = layer_override or e.dxf.get("layer", "0")
        if rx and not rx.search(layer):
            return
        bb = _solid_bbox(e)
        if bb is None:
            skipped += 1
            return
        size = sorted((round(bb[1][i] - bb[0][i], 2) for i in range(3)), reverse=True)
        panels.append(
            {
                "handle": e.dxf.handle,
                "layer": layer,
                "length": size[0],
                "width": size[1],
                "thickness": size[2],
                "min": [round(v, 2) for v in bb[0]],
                "max": [round(v, 2) for v in bb[1]],
                "xdata_apps": list(e.xdata.data.keys()) if e.xdata else [],
            }
        )

    for e in msp:
        if len(panels) >= limit:
            break
        t = e.dxftype()
        if t == "3DSOLID":
            handle(e)
        elif t == "INSERT":
            try:
                for ve in e.virtual_entities():
                    if ve.dxftype() == "3DSOLID":
                        handle(ve, e.dxf.get("layer", "0"))
            except Exception:
                skipped += 1
    groups = Counter((p["length"], p["width"], p["thickness"]) for p in panels)
    return {
        "file": str(path),
        "panel_count": len(panels),
        "unreadable_solids": skipped,
        "distinct_sizes": [
            {"length": k[0], "width": k[1], "thickness": k[2], "qty": v}
            for k, v in groups.most_common()
        ],
        "panels": panels,
        "note": "bbox-based; curved/rotated solids are approximate. Verify against imos parts list.",
    }


def dxf_collisions(path: Path, layer_regex: str | None = None, min_overlap_mm: float = 0.1) -> dict[str, Any]:
    """Pairwise AABB interference of 3DSOLID panels.

    A pair is reported when the boxes overlap by more than ``min_overlap_mm`` on
    ALL three axes (touching faces - normal for carcass joints - are ignored).
    Axis-aligned approximation: rotated/curved parts can give false positives;
    final verdict belongs to the imos collision check in CAD.
    """
    data = dxf_panels(path, layer_regex)
    panels = data["panels"]
    hits = []
    for i in range(len(panels)):
        a = panels[i]
        for j in range(i + 1, len(panels)):
            b = panels[j]
            ov = [min(a["max"][k], b["max"][k]) - max(a["min"][k], b["min"][k]) for k in range(3)]
            if all(o > min_overlap_mm for o in ov):
                hits.append({
                    "a": a["handle"], "b": b["handle"], "layers": [a["layer"], b["layer"]],
                    "overlap_xyz": [round(o, 2) for o in ov],
                    "overlap_volume_cm3": round(ov[0] * ov[1] * ov[2] / 1000, 2),
                })
    return {"file": str(path), "panels": len(panels), "collisions": hits,
            "status": "OK" if not hits else "COLLISIONS",
            "note": "AABB approximation; confirm in imos (collision check) before acting."}


def dxf_holes(path: Path, layer_regex: str | None = None) -> dict[str, Any]:
    """Circles grouped by layer and diameter (typical drilling representation)."""
    doc = _load_dxf(path)
    rx = re.compile(layer_regex) if layer_regex else None
    groups: dict[tuple[str, float], list] = defaultdict(list)
    for e in doc.modelspace().query("CIRCLE"):
        layer = e.dxf.layer
        if rx and not rx.search(layer):
            continue
        d = round(e.dxf.radius * 2, 2)
        c = e.dxf.center
        groups[(layer, d)].append([round(c.x, 2), round(c.y, 2), round(c.z, 2)])
    return {
        "file": str(path),
        "groups": [
            {"layer": k[0], "diameter": k[1], "count": len(v), "centers": v[:200]}
            for k, v in sorted(groups.items())
        ],
    }


def dxf_entity_data(path: Path, handle: str) -> dict[str, Any]:
    """All DXF attributes, XDATA and extension-dictionary content of one entity."""
    doc = _load_dxf(path)
    e = doc.entitydb.get(handle.upper())
    if e is None:
        raise PolicyError(f"Entity handle not found: {handle}")
    out: dict[str, Any] = {
        "handle": e.dxf.handle,
        "type": e.dxftype(),
        "attribs": {k: str(v) for k, v in e.dxf.all_existing_dxf_attribs().items()},
        "xdata": {},
        "extension_dict": {},
    }
    if e.xdata:
        for app, tags in e.xdata.data.items():
            out["xdata"][app] = [[t.code, str(t.value)] for t in tags][:500]
    if e.has_extension_dict:
        xd = e.get_extension_dict()
        for key, obj in xd.items():
            try:
                tags = obj.tags if hasattr(obj, "tags") else None
                out["extension_dict"][key] = (
                    [[t.code, str(t.value)] for t in tags][:500] if tags else obj.dxftype()
                )
            except Exception as exc:  # pragma: no cover - defensive
                out["extension_dict"][key] = f"<unreadable: {exc}>"
    return out


# --------------------------------------------------------------------------- #
# XML
# --------------------------------------------------------------------------- #
def _safe_xml_parser():
    from lxml import etree

    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)


def xml_outline(path: Path, max_paths: int = 400) -> dict[str, Any]:
    """Tag-path statistics with attribute names and sample values.

    Used to reverse-engineer unknown order / imos XML formats before writing a
    dedicated parser.
    """
    from lxml import etree

    tree = etree.parse(str(path), _safe_xml_parser())
    root = tree.getroot()
    stats: dict[str, dict[str, Any]] = {}

    def strip(tag: Any) -> str:
        return tag.split("}", 1)[-1] if isinstance(tag, str) else str(tag)

    def walk(el, prefix: str):
        if not isinstance(el.tag, str):
            return
        p = f"{prefix}/{strip(el.tag)}"
        s = stats.setdefault(p, {"count": 0, "attributes": Counter(), "sample_text": None, "sample_attrs": None})
        s["count"] += 1
        s["attributes"].update(strip(a) for a in el.attrib.keys())
        txt = (el.text or "").strip()
        if txt and s["sample_text"] is None:
            s["sample_text"] = txt[:120]
        if el.attrib and s["sample_attrs"] is None:
            s["sample_attrs"] = {strip(k): v[:80] for k, v in list(el.attrib.items())[:15]}
        for ch in el:
            walk(ch, p)

    walk(root, "")
    items = list(stats.items())[:max_paths]
    return {
        "file": str(path),
        "root": strip(root.tag),
        "namespaces": {k or "": v for k, v in (root.nsmap or {}).items()},
        "distinct_paths": len(stats),
        "paths": [
            {
                "path": k,
                "count": v["count"],
                "attributes": sorted(v["attributes"]),
                "sample_text": v["sample_text"],
                "sample_attrs": v["sample_attrs"],
            }
            for k, v in items
        ],
    }


def xml_records(path: Path, record_xpath: str, limit: int = 1000) -> list[dict[str, Any]]:
    """Flatten repeating XML elements (e.g. every <Part>) into dict rows.

    Child elements with text and attributes become columns. Namespace-agnostic:
    use local-name() XPath or the plain tag (namespaces stripped automatically).
    """
    from lxml import etree

    tree = etree.parse(str(path), _safe_xml_parser())
    xp = record_xpath
    if not xp.startswith(("/", ".")) and "(" not in xp:
        xp = f"//*[local-name()='{xp}']"
    rows = []
    for el in tree.xpath(xp)[:limit]:
        row: dict[str, Any] = {}
        for k, v in el.attrib.items():
            row["@" + k.split("}", 1)[-1]] = v
        for ch in el:
            if not isinstance(ch.tag, str):
                continue
            name = ch.tag.split("}", 1)[-1]
            if not any(isinstance(c.tag, str) for c in ch):
                row[name] = "".join(t for t in ch.itertext()).strip()
            for k, v in ch.attrib.items():
                row[f"{name}@{k.split('}', 1)[-1]}"] = v
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# Parts lists (CSV / XLSX) and comparison with order documentation (Auftrag)
# --------------------------------------------------------------------------- #
# Synonyms seen in imos lists, German order docs and Polish shop-floor sheets.
COLUMN_SYNONYMS: dict[str, list[str]] = {
    "id": ["id", "teilenr", "teil-nr", "partno", "part_no", "pos", "position", "nr", "lp", "id_czesci", "barcode"],
    "name": ["name", "bezeichnung", "description", "opis", "nazwa", "partname", "teilname"],
    "length": ["length", "laenge", "länge", "l", "dlugosc", "długość", "dl", "fin_length", "cut_length"],
    "width": ["width", "breite", "b", "w", "szerokosc", "szerokość", "szer", "fin_width", "cut_width"],
    "thickness": ["thickness", "dicke", "staerke", "stärke", "t", "grubosc", "grubość", "gr"],
    "qty": ["qty", "quantity", "anzahl", "menge", "ilosc", "ilość", "szt", "count", "stk"],
    "material": ["material", "werkstoff", "plyta", "płyta", "dekor", "decor", "mat", "matname"],
    "grain": ["grain", "maserung", "faserrichtung", "rotation", "uslojenie", "usłojenie", "slój", "sloj"],
    "edge_front": ["edge_front", "kante_vorne", "kante1", "k1", "obrzeze_przod", "edge1", "okleina1", "ok1"],
    "edge_back": ["edge_back", "kante_hinten", "kante2", "k2", "obrzeze_tyl", "edge2", "okleina2", "ok2"],
    "edge_left": ["edge_left", "kante_links", "kante3", "k3", "obrzeze_lewe", "edge3", "okleina3", "ok3"],
    "edge_right": ["edge_right", "kante_rechts", "kante4", "k4", "obrzeze_prawe", "edge4", "okleina4", "ok4"],
    "order": ["order", "auftrag", "auftragsnr", "zlecenie", "nr_zlecenia", "ordername", "orderno"],
    "article": ["article", "artikel", "artikelnr", "mebel", "szafka", "korpus", "cabinet"],
}


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.]+", "_", s.strip().lower())


def map_columns(headers: Iterable[str], overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Map raw headers -> canonical names. ``overrides``: canonical -> raw header."""
    mapping: dict[str, str] = {}
    normalized = {_norm(h): h for h in headers}
    for canon, syns in COLUMN_SYNONYMS.items():
        for s in syns:
            if _norm(s) in normalized:
                mapping[canon] = normalized[_norm(s)]
                break
    for canon, raw in (overrides or {}).items():
        mapping[canon] = raw
    return mapping


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def read_table(path: Path, sheet: str | None = None, delimiter: str | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    """Read CSV/TXT or XLSX into (headers, rows). Encoding sniffed (utf-8, cp1250, cp1252)."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        headers = [str(h) if h is not None else f"col{i}" for i, h in enumerate(next(it))]
        rows = [dict(zip(headers, r)) for r in it if any(c is not None for c in r)]
        wb.close()
        return headers, rows
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1250", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=";,\t|").delimiter
        except csv.Error:
            delimiter = ";"
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    rows = [dict(r) for r in reader]
    return list(reader.fieldnames or []), rows


def normalize_parts(rows: list[dict[str, Any]], mapping: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        p: dict[str, Any] = {}
        for canon, raw in mapping.items():
            v = r.get(raw)
            if canon in ("length", "width", "thickness", "qty"):
                p[canon] = _to_float(v)
            else:
                p[canon] = None if v is None else str(v).strip()
        if p.get("qty") is None:
            p["qty"] = 1.0
        out.append(p)
    return out


def _dim_key(p: dict[str, Any], tol: float, ignore_rotation: bool) -> tuple:
    def q(v):
        return None if v is None else round(v / tol) * tol if tol > 0 else v

    l, w = q(p.get("length")), q(p.get("width"))
    if ignore_rotation and l is not None and w is not None and w > l:
        l, w = w, l
    return (
        (p.get("material") or "").strip().lower(),
        l,
        w,
        q(p.get("thickness")),
    )


def compare_parts(
    design: list[dict[str, Any]],
    order: list[dict[str, Any]],
    tolerance_mm: float = 0.5,
    ignore_rotation: bool = True,
    compare_edges: bool = True,
) -> dict[str, Any]:
    """Compare two normalised part lists (e.g. imos export vs Auftrag document).

    Matching key: material + L + W (+ T), quantised to ``tolerance_mm``.
    Reports missing / extra / quantity differences and edge-banding mismatches.
    """
    def agg(parts):
        m: dict[tuple, dict[str, Any]] = {}
        for p in parts:
            k = _dim_key(p, tolerance_mm, ignore_rotation)
            e = m.setdefault(k, {"qty": 0.0, "ids": [], "edges": Counter(), "names": set()})
            e["qty"] += p.get("qty") or 0
            if p.get("id"):
                e["ids"].append(p["id"])
            if p.get("name"):
                e["names"].add(p["name"])
            edges = tuple(sorted((p.get(f"edge_{s}") or "-") for s in ("front", "back", "left", "right")))
            e["edges"][edges] += p.get("qty") or 0
        return m

    a, b = agg(design), agg(order)

    def fmt(k):
        return {"material": k[0], "length": k[1], "width": k[2], "thickness": k[3]}

    missing, extra, qty_diff, edge_diff = [], [], [], []
    for k in sorted(set(a) | set(b), key=str):
        if k not in b:
            extra.append({**fmt(k), "design_qty": a[k]["qty"], "ids": a[k]["ids"][:20], "names": sorted(a[k]["names"])[:5]})
        elif k not in a:
            missing.append({**fmt(k), "order_qty": b[k]["qty"], "ids": b[k]["ids"][:20], "names": sorted(b[k]["names"])[:5]})
        else:
            if abs(a[k]["qty"] - b[k]["qty"]) > 1e-9:
                qty_diff.append({**fmt(k), "design_qty": a[k]["qty"], "order_qty": b[k]["qty"]})
            if compare_edges and a[k]["edges"] != b[k]["edges"]:
                edge_diff.append({**fmt(k), "design_edges": {"/".join(e): q for e, q in a[k]["edges"].items()},
                                  "order_edges": {"/".join(e): q for e, q in b[k]["edges"].items()}})
    ok = not (missing or extra or qty_diff or edge_diff)
    return {
        "status": "MATCH" if ok else "DIFFERENCES",
        "design_parts": sum(v["qty"] for v in a.values()),
        "order_parts": sum(v["qty"] for v in b.values()),
        "only_in_design": extra,
        "only_in_order": missing,
        "quantity_differences": qty_diff,
        "edge_differences": edge_diff,
        "parameters": {"tolerance_mm": tolerance_mm, "ignore_rotation": ignore_rotation, "compare_edges": compare_edges},
    }


def check_parts_rules(parts: list[dict[str, Any]], rules: dict[str, Any]) -> list[dict[str, Any]]:
    """Generic shop-floor rule checks on a normalised parts list.

    rules keys (all optional):
      min_length, min_width, max_length, max_width   (mm, finished size)
      allowed_thickness: [16, 18, 19, 25]
      require_edges_for_material_regex: "^(?!HDF).*"  -> part must have >=1 edge
      allowed_edges: ["ABS 2mm biały", ...]
      material_regex_allowed: "..."
    """
    issues = []
    for p in parts:
        pid = p.get("id") or p.get("name") or "?"
        L, W, T = p.get("length"), p.get("width"), p.get("thickness")
        def add(code, msg):
            issues.append({"part": pid, "code": code, "message": msg})
        if L is not None and rules.get("min_length") and L < rules["min_length"]:
            add("TOO_SHORT", f"length {L} < {rules['min_length']}")
        if W is not None and rules.get("min_width") and W < rules["min_width"]:
            add("TOO_NARROW", f"width {W} < {rules['min_width']}")
        if L is not None and rules.get("max_length") and L > rules["max_length"]:
            add("TOO_LONG", f"length {L} > {rules['max_length']}")
        if W is not None and rules.get("max_width") and W > rules["max_width"]:
            add("TOO_WIDE", f"width {W} > {rules['max_width']}")
        if T is not None and rules.get("allowed_thickness") and T not in rules["allowed_thickness"]:
            add("THICKNESS", f"thickness {T} not in {rules['allowed_thickness']}")
        edges = [p.get(f"edge_{s}") for s in ("front", "back", "left", "right")]
        edges = [e for e in edges if e and e not in ("-", "0", "brak", "none")]
        rx = rules.get("require_edges_for_material_regex")
        if rx and re.search(rx, p.get("material") or "") and not edges:
            add("NO_EDGE", f"material {p.get('material')} requires edge banding")
        if rules.get("allowed_edges"):
            for e in edges:
                if e not in rules["allowed_edges"]:
                    add("EDGE_UNKNOWN", f"edge '{e}' not in allowed list")
        mrx = rules.get("material_regex_allowed")
        if mrx and p.get("material") and not re.search(mrx, p["material"]):
            add("MATERIAL", f"material '{p['material']}' not allowed")
    return issues


# --------------------------------------------------------------------------- #
# NC programs
# --------------------------------------------------------------------------- #
_MPR_SECTION = re.compile(r"^<(\d+)\s*\\?([^\\\r\n]*)\\?\s*$")


def nc_summary(path: Path) -> dict[str, Any]:
    """Summarise a CNC program without interpreting machine motion.

    * woodWOP .mpr: header vars (LA/BR/DI = panel L/W/T), operation blocks
      (<102 BohrVert, <103 BohrHoriz, <105 Konturfraesen, <109 Nuten, ...)
    * Biesse .cix : BEGIN MACRO NAME=... blocks and PAN=LPX/LPY/LPZ
    * others      : first lines + line count
    """
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            pass
    assert text is not None
    lines = text.splitlines()
    suf = path.suffix.lower()
    res: dict[str, Any] = {"file": str(path), "format": suf.lstrip("."), "lines": len(lines)}
    if suf == ".mpr":
        ops = Counter()
        header: dict[str, str] = {}
        variables: dict[str, str] = {}
        section = None
        for ln in lines:
            m = _MPR_SECTION.match(ln.strip())
            if ln.startswith("[H"):
                section = "H"
                continue
            if ln.startswith("[001"):
                section = "VARS"
                continue
            if m:
                section = "OP"
                ops[f"{m.group(1)} {m.group(2).strip()}".strip()] += 1
                continue
            if "=" in ln and section in ("H", "VARS"):
                k, _, v = ln.partition("=")
                (header if section == "H" else variables)[k.strip()] = v.strip().strip('"')
        res.update(
            {
                "panel": {k: variables.get(k) or header.get(k) for k in ("L", "B", "D", "LA", "BR", "DI")},
                "header": dict(list(header.items())[:40]),
                "variables": dict(list(variables.items())[:60]),
                "operations": dict(ops),
            }
        )
    elif suf == ".cix":
        macros = Counter(re.findall(r"NAME\s*=\s*([A-Z_0-9]+)", text))
        pan = dict(re.findall(r"PARAM,NAME=(LPX|LPY|LPZ|ORLST|SIMMETRY),VALUE=([^\r\n]+)", text))
        res.update({"panel": pan, "macros": dict(macros)})
    else:
        res["head"] = lines[:40]
    return res
