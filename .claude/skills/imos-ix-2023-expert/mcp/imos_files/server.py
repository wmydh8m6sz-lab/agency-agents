"""imos-files MCP server - READ-ONLY analysis of imos iX 2023 files.

Run:  python -m imos_files.server            (stdio transport)
Env:  IMOS_FILES_ROOTS   folders the server may read, separated by os.pathsep
                         (";" on Windows), e.g. "D:\\imorder;D:\\imos\\export"
      IMOS_FILES_MAX_BYTES   per-file size cap (default 200 MB)

No tool in this server writes, renames or deletes anything.
"""
from __future__ import annotations

import functools
import json
from typing import Any

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server  # type: ignore

try:
    from mcp.types import ToolAnnotations
    RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
except Exception:  # pragma: no cover
    RO = None

from . import analyzers as A

policy = A.PathPolicy.from_env()
mcp = _Server(
    "imos-files",
    instructions=(
        "Read-only analysis of imos iX 2023 exports and order folders: DXF drawings, "
        "XML order/export files, CSV/XLSX parts lists, CNC programs (.mpr/.cix). "
        "Only folders listed in IMOS_FILES_ROOTS are readable. Start with list_allowed_roots."
    ),
)


def _tool(**kw):
    return mcp.tool(annotations=RO, **kw) if RO else mcp.tool(**kw)


def _guard(fn):
    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except A.PolicyError as e:
            return {"error": str(e)}
        except Exception as e:  # never leak stack traces to the agent
            return {"error": f"{type(e).__name__}: {e}"}
    return wrapper


@_tool()
@_guard
def list_allowed_roots() -> dict[str, Any]:
    """List the folders this server is allowed to read (IMOS_FILES_ROOTS)."""
    return {"roots": [str(r) for r in policy.roots]}


@_tool()
@_guard
def list_files(folder: str, pattern: str = "*", limit: int = 500) -> dict[str, Any]:
    """List files under an allowed folder (recursive glob, e.g. '*.dxf', '*.mpr', '**/XML/*.xml')."""
    root = policy.check(folder)
    return {"files": A.list_files(root, pattern, min(limit, 5000))}


@_tool()
@_guard
def dxf_summary(path: str) -> dict[str, Any]:
    """Overview of a DXF exported from imos: layers with entity counts, blocks,
    XDATA application ids (imos metadata), extents, units. Use first on any DXF."""
    return A.dxf_summary(policy.check(path))


@_tool()
@_guard
def dxf_panels(path: str, layer_regex: str | None = None, limit: int = 2000) -> dict[str, Any]:
    """Approximate panel list from 3DSOLIDs (L x W x T from bounding box) grouped by size.
    Use for recognising carcass parts in a 3D DXF; verify against the imos parts list."""
    return A.dxf_panels(policy.check(path), layer_regex, limit)


@_tool()
@_guard
def dxf_holes(path: str, layer_regex: str | None = None) -> dict[str, Any]:
    """Drill holes (CIRCLE entities) grouped by layer and diameter, with centres.
    Useful for checking hinge cups (35 mm), System-32 rows (5 mm), dowels (8 mm)."""
    return A.dxf_holes(policy.check(path), layer_regex)


@_tool()
@_guard
def dxf_collisions(path: str, layer_regex: str | None = None, min_overlap_mm: float = 0.1) -> dict[str, Any]:
    """Find interfering 3DSOLID panels (bounding-box overlap on all 3 axes; touching
    faces ignored). Quick pre-check of a 3D DXF export - not a replacement for imos CAD."""
    return A.dxf_collisions(policy.check(path), layer_regex, min_overlap_mm)


@_tool()
@_guard
def dxf_entity_data(path: str, handle: str) -> dict[str, Any]:
    """Full attributes + XDATA + extension dictionary of one DXF entity (by handle)."""
    return A.dxf_entity_data(policy.check(path), handle)


@_tool()
@_guard
def xml_outline(path: str, max_paths: int = 400) -> dict[str, Any]:
    """Structure of an unknown XML file (order import, SIM, imos export): every tag path
    with counts, attribute names and sample values. Use before xml_records."""
    return A.xml_outline(policy.check(path), max_paths)


@_tool()
@_guard
def xml_records(path: str, record_element: str, limit: int = 1000) -> dict[str, Any]:
    """Flatten repeating XML elements (e.g. 'Part', 'Article', or an XPath) into rows."""
    rows = A.xml_records(policy.check(path), record_element, min(limit, 10000))
    return {"count": len(rows), "rows": rows}


@_tool()
@_guard
def read_parts_list(path: str, sheet: str | None = None, column_map_json: str | None = None, limit: int = 2000) -> dict[str, Any]:
    """Read a CSV/XLSX parts list (imos report, Auftrag document, saw list) and normalise
    columns to id/name/length/width/thickness/qty/material/edge_*.
    column_map_json overrides detection, e.g. '{"length":"Dł. formatki"}'."""
    p = policy.check(path)
    headers, rows = A.read_table(p, sheet)
    mapping = A.map_columns(headers, json.loads(column_map_json) if column_map_json else None)
    parts = A.normalize_parts(rows, mapping)
    return {"headers": headers, "mapping": mapping, "count": len(parts), "parts": parts[:limit]}


@_tool()
@_guard
def compare_parts_lists(
    design_path: str,
    order_path: str,
    design_map_json: str | None = None,
    order_map_json: str | None = None,
    tolerance_mm: float = 0.5,
    ignore_rotation: bool = True,
    compare_edges: bool = True,
) -> dict[str, Any]:
    """Compare the imos design parts list with the order documentation (Auftrag):
    parts only in design, only in order, quantity and edge-banding differences."""
    def load(path, mj):
        h, r = A.read_table(policy.check(path))
        return A.normalize_parts(r, A.map_columns(h, json.loads(mj) if mj else None))
    return A.compare_parts(load(design_path, design_map_json), load(order_path, order_map_json),
                           tolerance_mm, ignore_rotation, compare_edges)


@_tool()
@_guard
def check_parts_rules(path: str, rules_json: str, column_map_json: str | None = None) -> dict[str, Any]:
    """Check a parts list against shop rules (min/max sizes, allowed thickness,
    mandatory edge banding, allowed edges/materials). rules_json example:
    '{"min_length":50,"min_width":30,"allowed_thickness":[3,16,18,25],
      "require_edges_for_material_regex":"^(?!HDF)"}'"""
    h, r = A.read_table(policy.check(path))
    parts = A.normalize_parts(r, A.map_columns(h, json.loads(column_map_json) if column_map_json else None))
    issues = A.check_parts_rules(parts, json.loads(rules_json))
    return {"parts": len(parts), "issues": issues, "status": "OK" if not issues else "ISSUES"}


@_tool()
@_guard
def nc_summary(path: str) -> dict[str, Any]:
    """Summarise a CNC program generated by iXCAM (woodWOP .mpr, Biesse .cix, other):
    panel size, operation counts. Never sends anything to a machine."""
    return A.nc_summary(policy.check(path))


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
