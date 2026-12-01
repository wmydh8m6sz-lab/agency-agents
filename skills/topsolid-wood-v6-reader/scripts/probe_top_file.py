#!/usr/bin/env python3
"""Read-only structural probe of a TopSolid v6 .TOP file (stage 0 / reconnaissance).

Never writes to the input file. Opens it in 'rb' mode only and recommends
working on a COPY. Produces a JSON report used to decide whether direct
parsing of .TOP is feasible.

Usage:
    python -I probe_top_file.py COPY_OF_FILE.top [--out report.json] [--strings 400]

Pure standard library; runs on Windows and Linux.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import zlib
from collections import Counter
from pathlib import Path

OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
KNOWN_MAGICS = {
    OLE_MAGIC: "OLE2 Compound File (structured storage)",
    b"PK\x03\x04": "ZIP container",
    b"\x1f\x8b": "gzip",
    b"7z\xbc\xaf\x27\x1c": "7-Zip",
    b"BZh": "bzip2",
    b"\x89PNG": "PNG",
    b"\xff\xd8\xff": "JPEG",
    b"BM": "BMP (possible thumbnail)",
    b"**ABS**": "Parasolid text?",
    b"PS-": "Parasolid partition?",
}
# Keywords seen in woodworking CAD data (FR/EN/PL) - presence hints only.
KEYWORDS = [
    "TopSolid", "Missler", "TOPSOLID", "Wood", "Panneau", "Panel", "Chant", "Placage",
    "Edge", "Banding", "Matiere", "Matière", "Material", "Quincaillerie", "Hardware",
    "Percage", "Perçage", "Drilling", "Usinage", "Machining", "Debit", "Débit",
    "Epaisseur", "Thickness", "Longueur", "Largeur", "Length", "Width", "Parametre",
    "Paramètre", "Parameter", "Nomenclature", "BOM", "Fil", "Grain", "Parasolid",
    "Dowel", "Tourillon", "Minifix", "Blum", "Hettich", "Rainure", "Groove",
]


def entropy(block: bytes) -> float:
    if not block:
        return 0.0
    counts = Counter(block)
    n = len(block)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def ascii_strings(data: bytes, min_len: int):
    for m in re.finditer(rb"[\x20-\x7e]{%d,}" % min_len, data):
        yield m.start(), m.group().decode("ascii")


def utf16_strings(data: bytes, min_len: int):
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){%d,}" % min_len, data):
        yield m.start(), m.group().decode("utf-16-le")


def find_zlib_streams(data: bytes, limit: int = 200):
    found = []
    for m in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", data):
        off = m.start()
        try:
            d = zlib.decompressobj()
            out = d.decompress(data[off:off + 4_000_000], 2_000_000)
            if len(out) >= 64:
                found.append({"offset": off, "decompressed_len": len(out),
                              "consumed": len(data[off:off + 4_000_000]) - len(d.unused_data),
                              "head_hex": out[:32].hex()})
        except zlib.error:
            continue
        if len(found) >= limit:
            break
    return found


def ole_info(path: Path):
    try:
        import olefile  # optional: pip install olefile
    except ImportError:
        return {"note": "OLE2 detected; install 'olefile' for stream listing"}
    with olefile.OleFileIO(str(path)) as ole:
        streams = []
        for entry in ole.listdir(streams=True, storages=False):
            name = "/".join(entry)
            streams.append({"stream": name, "size": ole.get_size(name)})
        meta = ole.get_metadata()
        return {"streams": streams,
                "metadata": {k: str(getattr(meta, k)) for k in
                             ("title", "author", "creating_application", "create_time",
                              "last_saved_time") if getattr(meta, k, None)}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--strings", type=int, default=300, help="max strings to keep")
    ap.add_argument("--min-len", type=int, default=5)
    a = ap.parse_args()

    data = a.file.read_bytes()  # read-only
    rep: dict = {
        "file": a.file.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "head_hex": data[:64].hex(" "),
        "head_ascii": "".join(chr(b) if 32 <= b < 127 else "." for b in data[:64]),
        "container": [desc for magic, desc in KNOWN_MAGICS.items() if data.startswith(magic)],
        "embedded_signatures": {},
        "entropy_by_64k": [round(entropy(data[i:i + 65536]), 2) for i in range(0, len(data), 65536)][:200],
    }
    for magic, desc in KNOWN_MAGICS.items():
        offs = [m.start() for m in re.finditer(re.escape(magic), data)][:20]
        if offs:
            rep["embedded_signatures"][desc] = offs
    if data.startswith(OLE_MAGIC):
        rep["ole"] = ole_info(a.file)
    rep["zlib_streams"] = find_zlib_streams(data)

    a_str = list(ascii_strings(data, a.min_len))
    u_str = list(utf16_strings(data, a.min_len))
    rep["string_counts"] = {"ascii": len(a_str), "utf16le": len(u_str)}
    rep["strings_ascii_sample"] = [f"{o:#x}: {s[:120]}" for o, s in a_str[:a.strings]]
    rep["strings_utf16_sample"] = [f"{o:#x}: {s[:120]}" for o, s in u_str[:a.strings]]
    text = "\n".join(s for _, s in a_str + u_str).lower()
    rep["keyword_hits"] = {k: text.count(k.lower()) for k in KEYWORDS if k.lower() in text}

    out = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        a.out.write_text(out, encoding="utf-8")
        print(f"report written to {a.out}")
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
