"""Tests for imos_files.analyzers using synthetic data (no imos install needed)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from imos_files import analyzers as A  # noqa: E402


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return tmp_path


def _box_solid(msp, x, y, z, lx, ly, lz, layer):
    """Create a 3DSOLID box via ezdxf's ACIS builder."""
    from ezdxf.acis import api as acis
    from ezdxf.render import forms

    mesh = forms.cube().scale(lx, ly, lz).translate(x + lx / 2, y + ly / 2, z + lz / 2)
    body = acis.body_from_mesh(mesh)
    solid = msp.add_3dsolid(dxfattribs={"layer": layer})
    acis.export_dxf(solid, [body])
    return solid


def make_dxf(path: Path) -> None:
    import ezdxf

    doc = ezdxf.new("R2013")
    doc.appids.add("IMOS")
    msp = doc.modelspace()
    s = _box_solid(msp, 0, 0, 0, 18, 560, 720, "CARCASS")  # side
    s.set_xdata("IMOS", [(1000, "PART=SIDE_L"), (1040, 18.0)])
    _box_solid(msp, 582, 0, 0, 18, 560, 720, "CARCASS")  # side
    _box_solid(msp, 18, 0, 0, 564, 560, 18, "CARCASS")  # bottom
    for x in (37, 69, 101):
        msp.add_circle((x, 100), radius=2.5, dxfattribs={"layer": "DRILL_5"})
    msp.add_circle((22.5, 100), radius=17.5, dxfattribs={"layer": "DRILL_35"})
    doc.saveas(path)


def test_policy_blocks_outside(root: Path, tmp_path_factory):
    other = tmp_path_factory.mktemp("other") / "x.txt"
    other.write_text("x")
    pol = A.PathPolicy([root.resolve()])
    with pytest.raises(A.PolicyError):
        pol.check(str(other))
    with pytest.raises(A.PolicyError):
        pol.check(str(root / ".." / other.parent.name / "x.txt"))
    with pytest.raises(A.PolicyError):
        A.PathPolicy([]).check(str(other))


def test_dxf_summary_panels_holes(root: Path):
    p = root / "order.dxf"
    make_dxf(p)
    s = A.dxf_summary(p)
    assert s["entity_types"]["3DSOLID"] == 3
    assert s["entity_types"]["CIRCLE"] == 4
    assert s["xdata_apps"].get("IMOS") == 1

    panels = A.dxf_panels(p, layer_regex="CARCASS")
    assert panels["panel_count"] == 3
    sizes = {(d["length"], d["width"], d["thickness"]): d["qty"] for d in panels["distinct_sizes"]}
    assert sizes[(720.0, 560.0, 18.0)] == 2
    assert sizes[(564.0, 560.0, 18.0)] == 1

    holes = A.dxf_holes(p)
    by = {(g["layer"], g["diameter"]): g["count"] for g in holes["groups"]}
    assert by[("DRILL_5", 5.0)] == 3 and by[("DRILL_35", 35.0)] == 1

    h = next(x["handle"] for x in panels["panels"] if x["xdata_apps"])
    data = A.dxf_entity_data(p, h)
    assert ["1000", "PART=SIDE_L"] in [[str(c), v] for c, v in data["xdata"]["IMOS"]]


def test_xml_outline_and_records(root: Path):
    p = root / "order.xml"
    p.write_text(
        """<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>
        <Order xmlns="urn:test" No="Z-1001"><Article Name="Szafka 60">
        <Part Id="1"><Name>Bok &e;</Name><L>720</L><W>560</W><T>18</T></Part>
        <Part Id="2"><Name>Wieniec</Name><L>564</L><W>560</W><T>18</T></Part>
        </Article></Order>""",
        encoding="utf-8",
    )
    o = A.xml_outline(p)
    paths = {x["path"]: x for x in o["paths"]}
    assert paths["/Order/Article/Part"]["count"] == 2
    rows = A.xml_records(p, "Part")
    assert rows[0]["@Id"] == "1" and rows[1]["L"] == "564"
    assert "root:" not in rows[0]["Name"]  # external entity NOT resolved


DESIGN = """Teil-Nr;Bezeichnung;Länge;Breite;Dicke;Anzahl;Material;Kante1;Kante2;Kante3;Kante4
1;Seite;720;560;18;2;W980 SM;ABS2;-;-;-
2;Boden;564;560;18;1;W980 SM;ABS2;-;-;-
3;Rückwand;716;596;3;1;HDF;-;-;-;-
"""
ORDER = """Lp;Nazwa;Dł;Szer;Gr;Ilość;Płyta;OK1;OK2;OK3;OK4
1;Bok;560;720;18;2;W980 SM;ABS2;-;-;-
2;Wieniec;564;560;18;2;W980 SM;ABS2;-;-;-
"""


def test_compare_parts(root: Path):
    d, o = root / "design.csv", root / "order.csv"
    d.write_text(DESIGN, encoding="cp1250")
    o.write_text(ORDER, encoding="utf-8")
    hd, rd = A.read_table(d)
    ho, ro = A.read_table(o)
    md, mo = A.map_columns(hd), A.map_columns(ho, {"length": "Dł", "width": "Szer"})
    assert md["length"] == "Länge" and mo["qty"] == "Ilość"
    res = A.compare_parts(A.normalize_parts(rd, md), A.normalize_parts(ro, mo))
    assert res["status"] == "DIFFERENCES"
    assert len(res["only_in_design"]) == 1 and res["only_in_design"][0]["material"] == "hdf"
    assert res["quantity_differences"][0]["design_qty"] == 1.0
    assert res["quantity_differences"][0]["order_qty"] == 2.0


def test_rules(root: Path):
    d = root / "design.csv"
    d.write_text(DESIGN, encoding="utf-8")
    h, r = A.read_table(d)
    parts = A.normalize_parts(r, A.map_columns(h))
    issues = A.check_parts_rules(parts, {"allowed_thickness": [18], "require_edges_for_material_regex": "^W"})
    codes = {(i["part"], i["code"]) for i in issues}
    assert ("3", "THICKNESS") in codes
    assert not any(c == "NO_EDGE" for _, c in codes)


def test_nc_summary_mpr(root: Path):
    p = root / "part.mpr"
    p.write_text(
        '[H\nVERSION="4.0 Alpha"\nUP="0"\n[001\nL="720"\nB="560"\nD="18"\n'
        '<100 \\WerkStck\\\nLA="L"\n<102 \\BohrVert\\\nXA="37"\n<102 \\BohrVert\\\nXA="69"\n'
        '<105 \\Konturfraesen\\\n!\n',
        encoding="cp1252",
    )
    s = A.nc_summary(p)
    assert s["panel"]["L"] == "720"
    assert s["operations"]["102 BohrVert"] == 2


def test_collisions(root: Path):
    import ezdxf
    p = root / "c.dxf"
    make_dxf(p)
    assert A.dxf_collisions(p)["status"] == "OK"  # touching faces only
    doc = ezdxf.readfile(p)
    _box_solid(doc.modelspace(), 300, 0, 10, 18, 560, 400, "SHELF")  # pierces the bottom
    doc.saveas(p)
    res = A.dxf_collisions(p)
    assert res["status"] == "COLLISIONS" and len(res["collisions"]) == 1
