#!/usr/bin/env python3
"""Read-only extractor for TopSolid v6 (TopSolid'Wood 2020, 6.21) .top / .dft files.

Findings (reverse engineered from real 6.21 files, version tag 620248):
  * File = b"TOPCOMPRESS_V1.0" + blocks of [u32 raw_size][u32 packed_size][zlib].
    Raw blocks are 128 KiB; concatenated they give the native document.
  * Strings inside are length-prefixed UTF-16LE (u32 char count).
  * Near the start of an assembly .top there is the document "parts table":
      u32 ncols, ncols x ([u32 n][utf16 name][u32 0]), u32 nrows,
      nrows x (u32 ncols, ncols x typed value)   type 1 = [u32 n][utf16], type 2 = u32
    with columns OBJECT_TYPE, TEMPLATE_PATH, COMPO_*, NB_OCCURRENCES,
    DESIGNATION, REFERENCE, MATTER, COATING, COMMENT, SUPPLIER, ...
    TYPE_PART = manufactured part (panel), TYPE_STD = library component
    (hardware), TYPE_SA = sub-assembly.

Usage:
    python -I top_extract.py FILE.top --out-dir OUT   (writes parts.json, parts.csv, raw.bin optional)
"""
from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"TOPCOMPRESS_V1.0"


def decompress(data: bytes) -> bytes:
    if not data.startswith(MAGIC):
        return data  # already raw / uncompressed variant
    pos, out = len(MAGIC), bytearray()
    while pos + 8 <= len(data):
        raw_size, packed = struct.unpack_from("<II", data, pos)
        pos += 8
        out += zlib.decompress(data[pos:pos + packed])
        if len(out) % 131072 and raw_size == 131072 and pos + packed < len(data):
            pass
        pos += packed
    return bytes(out)


class Reader:
    def __init__(self, d: bytes):
        self.d = d

    def u32(self, p):
        return struct.unpack_from("<I", self.d, p)[0]

    def wstr(self, p):
        n = self.u32(p)
        return self.d[p + 4:p + 4 + 2 * n].decode("utf-16-le"), p + 4 + 2 * n

    def typed(self, p):
        t = self.u32(p)
        if t == 1:
            return self.wstr(p + 4)
        if t == 2:
            return self.u32(p + 4), p + 8
        raise ValueError(f"unknown value type {t} at {p:#x}")


def parts_table(raw: bytes):
    r = Reader(raw)
    k = raw.find("OBJECT_TYPE".encode("utf-16-le"))
    if k < 0:
        return []
    p = k - 8
    ncols = r.u32(p)
    p += 4
    cols = []
    for _ in range(ncols):
        name, p = r.wstr(p)
        cols.append(name)
        p += 4
    nrows = r.u32(p)
    p += 4
    rows = []
    for _ in range(nrows):
        if r.u32(p) != ncols:
            break
        p += 4
        vals = []
        for _ in range(ncols):
            v, p = r.typed(p)
            vals.append(v)
        row = dict(zip(cols, vals))
        row["TEMPLATE_NAME"] = str(row.get("TEMPLATE_PATH", "")).split("\\")[-1]
        rows.append(row)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--out-dir", type=Path, default=Path("."))
    ap.add_argument("--dump-raw", action="store_true")
    a = ap.parse_args()
    raw = decompress(a.file.read_bytes())
    a.out_dir.mkdir(parents=True, exist_ok=True)
    if a.dump_raw:
        (a.out_dir / (a.file.stem + ".raw.bin")).write_bytes(raw)
    rows = parts_table(raw)
    (a.out_dir / "parts.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    keep = ["OBJECT_TYPE", "DESIGNATION", "NB_OCCURRENCES", "MATTER", "COATING", "REFERENCE",
            "SUPPLIER", "COMPO_STANDARD", "COMPO_FAMILY", "COMPO_VARIANT", "COMMENT", "TEMPLATE_NAME"]
    with open(a.out_dir / "parts.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, keep, extrasaction="ignore", delimiter=";")
        w.writeheader()
        w.writerows(rows)
    print(f"raw {len(raw)} bytes, {len(rows)} table rows -> {a.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
