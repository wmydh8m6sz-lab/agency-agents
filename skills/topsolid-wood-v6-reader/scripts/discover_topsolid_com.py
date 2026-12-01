#!/usr/bin/env python3
"""Read-only discovery of the TopSolid v6 automation surface on a Windows PC.

What it does (nothing is written to the registry, to TopSolid or to any .TOP file):
  1. Scans HKEY_CLASSES_ROOT for ProgIDs / CLSIDs / TypeLibs whose name mentions
     TopSolid / Missler / Top (configurable regex).
  2. Lists *.tlb / *.olb / *.chm / *.dll with embedded type libraries in the
     TopSolid installation folder (passed with --install-dir, e.g. C:\\Missler\\V621).
  3. Dumps every found type library (interfaces, methods, properties, args)
     to JSON using pythoncom.LoadTypeLib - no TopSolid process needed.
  4. Optional --attach: tries win32com.client.GetActiveObject(<ProgID>) on
     each discovered ProgID ONLY to attach to an ALREADY RUNNING TopSolid
     (it never launches TopSolid, never opens/saves documents) and reports
     the top-level members it exposes.

Requirements: Windows, Python 3.x **with the same bitness as TopSolid**
(32-bit vs 64-bit matters for in-process COM), `pip install pywin32`.

Usage:
    py -I discover_topsolid_com.py --install-dir "C:\\Missler\\V621" --out com_report.json [--attach]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

if sys.platform != "win32":
    sys.exit("This script must run on the Windows PC where TopSolid 6.21 is installed.")

import winreg  # noqa: E402

import pythoncom  # noqa: E402  (pywin32)
import win32com.client  # noqa: E402

TKIND = {0: "enum", 1: "record", 2: "module", 3: "interface", 4: "dispatch",
         5: "coclass", 6: "alias", 7: "union"}
INVKIND = {1: "method", 2: "propget", 4: "propput", 8: "propputref"}


def reg_subkeys(root, path):
    try:
        with winreg.OpenKey(root, path) as k:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(k, i)
                except OSError:
                    return
                i += 1
    except OSError:
        return


def reg_default(root, path):
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, "")[0]
    except OSError:
        return None


def scan_registry(pattern: re.Pattern):
    progids, clsids, typelibs = [], [], []
    for name in reg_subkeys(winreg.HKEY_CLASSES_ROOT, ""):
        if pattern.search(name) and not name.startswith("."):
            clsid = reg_default(winreg.HKEY_CLASSES_ROOT, name + r"\CLSID")
            if clsid:
                progids.append({"progid": name, "clsid": clsid,
                                "description": reg_default(winreg.HKEY_CLASSES_ROOT, name)})
    for ext in (".top", ".TOP", ".dft", ".DFT"):
        v = reg_default(winreg.HKEY_CLASSES_ROOT, ext)
        if v:
            progids.append({"file_extension": ext, "progid": v})
    for clsid in reg_subkeys(winreg.HKEY_CLASSES_ROOT, "CLSID"):
        desc = reg_default(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}") or ""
        if pattern.search(desc):
            clsids.append({
                "clsid": clsid, "description": desc,
                "localserver32": reg_default(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32"),
                "inprocserver32": reg_default(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\InprocServer32"),
                "progid": reg_default(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\ProgID"),
                "typelib": reg_default(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\TypeLib"),
            })
    for libid in reg_subkeys(winreg.HKEY_CLASSES_ROOT, "TypeLib"):
        for ver in reg_subkeys(winreg.HKEY_CLASSES_ROOT, rf"TypeLib\{libid}"):
            desc = reg_default(winreg.HKEY_CLASSES_ROOT, rf"TypeLib\{libid}\{ver}") or ""
            if pattern.search(desc):
                paths = {}
                for lcid in reg_subkeys(winreg.HKEY_CLASSES_ROOT, rf"TypeLib\{libid}\{ver}"):
                    for plat in ("win32", "win64"):
                        p = reg_default(winreg.HKEY_CLASSES_ROOT, rf"TypeLib\{libid}\{ver}\{lcid}\{plat}")
                        if p:
                            paths[f"{lcid}/{plat}"] = p
                typelibs.append({"libid": libid, "version": ver, "description": desc, "paths": paths})
    return progids, clsids, typelibs


def dump_typelib(path: str):
    tlb = pythoncom.LoadTypeLib(path)
    out = {"path": path, "name": tlb.GetDocumentation(-1)[0], "types": []}
    for i in range(tlb.GetTypeInfoCount()):
        ti = tlb.GetTypeInfo(i)
        attr = ti.GetTypeAttr()
        name, doc, _, _ = tlb.GetDocumentation(i)
        t = {"name": name, "kind": TKIND.get(attr.typekind, attr.typekind), "doc": doc,
             "guid": str(attr.iid), "members": []}
        for f in range(attr.cFuncs):
            fd = ti.GetFuncDesc(f)
            names = ti.GetNames(fd.memid, fd.cParams + 1)
            t["members"].append({"name": names[0], "invkind": INVKIND.get(fd.invkind, fd.invkind),
                                 "params": list(names[1:]), "dispid": fd.memid,
                                 "doc": ti.GetDocumentation(fd.memid)[1]})
        for v in range(attr.cVars):
            vd = ti.GetVarDesc(v)
            t["members"].append({"name": ti.GetNames(vd.memid)[0], "invkind": "var",
                                 "value": getattr(vd, "value", None)})
        out["types"].append(t)
    return out


def scan_install_dir(d: Path):
    exts = {".tlb", ".olb", ".chm", ".hlp", ".exe", ".dll", ".h", ".bas", ".vb", ".def", ".lib"}
    hits = []
    for p in d.rglob("*"):
        if p.suffix.lower() in exts and p.is_file():
            n = p.name.lower()
            if p.suffix.lower() in {".tlb", ".olb", ".chm", ".hlp", ".h", ".bas", ".def"} or "api" in n or "auto" in n:
                hits.append({"path": str(p), "size": p.stat().st_size})
    return hits


def try_attach(progid: str):
    try:
        obj = win32com.client.GetActiveObject(progid)  # attach only, never launches
    except pythoncom.com_error as e:
        return {"progid": progid, "attached": False, "error": str(e)}
    info = {"progid": progid, "attached": True, "members": []}
    try:
        ti = obj._oleobj_.GetTypeInfo()
        attr = ti.GetTypeAttr()
        for f in range(attr.cFuncs):
            fd = ti.GetFuncDesc(f)
            info["members"].append(ti.GetNames(fd.memid)[0])
    except pythoncom.com_error as e:
        info["typeinfo_error"] = str(e)
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install-dir", type=Path, help=r"TopSolid v6 folder, e.g. C:\Missler\V621")
    ap.add_argument("--pattern", default=r"(?i)topsolid|missler|\btop\b|topwood|tswood")
    ap.add_argument("--attach", action="store_true", help="attach to an already running TopSolid")
    ap.add_argument("--out", type=Path, default=Path("topsolid_com_report.json"))
    a = ap.parse_args()

    pat = re.compile(a.pattern)
    rep = {"python": sys.version, "bits": 64 if sys.maxsize > 2**32 else 32}
    rep["progids"], rep["clsids"], rep["typelibs"] = scan_registry(pat)
    rep["install_files"] = scan_install_dir(a.install_dir) if a.install_dir else []

    tlb_paths = {p for t in rep["typelibs"] for p in t["paths"].values()}
    tlb_paths |= {f["path"] for f in rep["install_files"] if f["path"].lower().endswith((".tlb", ".olb"))}
    rep["typelib_dumps"], rep["typelib_errors"] = [], []
    for p in sorted(tlb_paths):
        try:
            rep["typelib_dumps"].append(dump_typelib(os.path.expandvars(p)))
        except pythoncom.com_error as e:
            rep["typelib_errors"].append({"path": p, "error": str(e)})

    if a.attach:
        rep["attach"] = [try_attach(p["progid"]) for p in rep["progids"] if "clsid" in p]

    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"ProgIDs: {len(rep['progids'])}  CLSIDs: {len(rep['clsids'])}  TypeLibs: {len(rep['typelibs'])}  "
          f"install files: {len(rep['install_files'])}  -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
