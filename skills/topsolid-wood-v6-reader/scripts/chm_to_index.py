#!/usr/bin/env python3
"""Turn a decompiled TopSolidAPI.chm (v6) into a searchable JSON index.

Step 1 (Windows, read-only on the .chm - work on a copy):
    hh.exe -decompile C:\\work\\chm_out "C:\\work\\TopSolidAPI.chm"
  or 7-Zip:
    7z x "C:\\work\\TopSolidAPI.chm" -oC:\\work\\chm_out
  (on Linux: `7z x` or `extract_chmLib` from chmlib)

Step 2:
    python -I chm_to_index.py C:\\work\\chm_out --out topsolid_v6_api_index.json

Makes NO assumption about the HTML generator (v6 docs predate Sandcastle):
it records title, headings, plain text, code/pre blocks and identifiers that
look like API calls (Foo.Bar(, TopXxx, IXxx, ProgIDs), plus the .hhc table
of contents if present. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

IDENT = re.compile(r"\b(?:[A-Z][A-Za-z0-9_]*\.)+[A-Za-z_][A-Za-z0-9_]*\s*\(|\b(?:Top|Ts|I)[A-Z][A-Za-z0-9_]{2,}\b")


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.heads, self.text, self.code = "", [], [], []
        self._stack: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        self._stack.append(tag)
        if tag in ("pre", "code", "h1", "h2", "h3", "h4", "title"):
            self._buf = []

    def handle_endtag(self, tag):
        txt = " ".join("".join(self._buf).split())
        if tag == "title":
            self.title = txt
        elif tag in ("h1", "h2", "h3", "h4") and txt:
            self.heads.append(txt)
        elif tag in ("pre", "code") and txt:
            self.code.append("".join(self._buf).strip())
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, data):
        if self._stack and self._stack[-1] in ("script", "style"):
            return
        self._buf.append(data)
        self.text.append(data)


def parse_hhc(path: Path):
    toc = []
    raw = path.read_text(encoding="latin-1", errors="replace")
    for obj in re.findall(r"<OBJECT[^>]*>(.*?)</OBJECT>", raw, flags=re.S | re.I):
        name = re.search(r'name="Name"\s+value="([^"]*)"', obj, re.I)
        local = re.search(r'name="Local"\s+value="([^"]*)"', obj, re.I)
        if name:
            toc.append({"name": name.group(1), "local": local.group(1) if local else None})
    return toc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=Path("topsolid_v6_api_index.json"))
    a = ap.parse_args()

    pages, idents = [], {}
    for f in sorted(a.folder.rglob("*")):
        if f.suffix.lower() not in (".htm", ".html"):
            continue
        p = Page()
        p.feed(f.read_bytes().decode("utf-8", errors="replace") if b"utf-8" in f.read_bytes()[:400].lower()
               else f.read_text(encoding="cp1252", errors="replace"))
        text = " ".join("".join(p.text).split())
        rel = str(f.relative_to(a.folder))
        for m in IDENT.findall(text + " " + " ".join(p.code)):
            idents.setdefault(m.rstrip("( ").strip(), set()).add(rel)
        pages.append({"file": rel, "title": p.title, "headings": p.heads,
                      "code": p.code[:20], "text": text[:4000]})
    toc = [x for h in a.folder.rglob("*.hhc") for x in parse_hhc(h)]
    out = {"pages": pages, "toc": toc,
           "identifiers": {k: sorted(v)[:10] for k, v in sorted(idents.items())}}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(pages)} pages, {len(toc)} TOC entries, {len(idents)} identifiers -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
