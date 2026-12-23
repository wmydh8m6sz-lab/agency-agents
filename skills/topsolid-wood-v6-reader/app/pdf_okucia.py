"""Lista okuć w PDF — układ jak „Akcesoria” z IMOS (Kondor): nagłówek z logo, tabela Lp / Nazwa / Symbol /
Producent / Ilość / Waga (g) / zdjęcie, RAZEM, a pod tabelą uwagi do sprawdzenia.

Zdjęcia: folder `zdjecia` obok programu (pliki nazwane kodem okucia, np. 262.26.034.png; logo _LOGO_ITODI.png, zapasowo _LOGO.jpg/png).
Bez zdjęć PDF też powstaje — kolumna zdjęć zostaje pusta.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rlcanvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

# zdjęcie dla pozycji bez kodu lub z innym kodem niż plik (lp -> kandydaci nazw plików bez rozszerzenia)
ZDJ_LP = {2: ["262.27.680"], 3: ["262.24.359"], 4: ["262.28.786"], 9: ["956A1004", "956A1004_bia_y"],
          10: ["956A1201", "956A1201_bia_y"], 18: ["Holzd_bel_08x35"], 36: ["017.35.637"], 87: ["INSTRUKCJA"],
          41: ["WZ-SCTYLPR-_WK"], 91: ["Anschlagpuffer_selbstklebend_aus_Silikon"],
          23: ["Synchro_Halbrundwelle_f_r_TANDEM"], 92: ["8x60mm_Multifunctional_Dowel"], 93: ["018.20.189"], 94: ["Wkr_t_do_zawieszek_4x40"]}
ZDJ_KOD = {"262.24.751": "262.24.751", "262.24.359": "262.24.359"}


def _fonts():
    for reg, bold in ((r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
                      ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
        if os.path.exists(reg) and os.path.exists(bold):
            pdfmetrics.registerFont(TTFont("D", reg))
            pdfmetrics.registerFont(TTFont("DB", bold))
            return "D", "DB"
    return "Helvetica", "Helvetica-Bold"


def _find(zdj: Path, names) -> str | None:
    if not zdj or not zdj.is_dir():
        return None
    for n in names:
        if not n:
            continue
        n = re.sub(r"[^A-Za-z0-9._-]+", "_", n)
        for ext in (".png", ".jpg", ".jpeg", ".gif"):
            p = zdj / (n + ext)
            if p.exists():
                return str(p)
    return None


def _flat(path: str | None, tmp: Path) -> str | None:
    """PNG z przezroczystością → JPG na białym tle (reportlab inaczej rysuje czarne tło)."""
    if not path or not path.lower().endswith((".png", ".gif")):
        return path
    try:
        from PIL import Image as PI
    except ImportError:
        return path
    out = tmp / ("_flat_" + Path(path).stem + ".jpg")
    if not out.exists():
        im = PI.open(path).convert("RGBA")
        bg = PI.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        bg.save(out, quality=92)
    return str(out)


class _Num(rlcanvas.Canvas):
    """Numeracja stron „n/N” w stopce."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._pages)
        for st in self._pages:
            self.__dict__.update(st)
            self.setFont(self._fn, 9)
            self.drawRightString(A4[0] - 40, 25, f"{self._pageNumber}/{n}")
            super().showPage()
        super().save()


def write_pdf(out: Path, zlecenie: str, projekt: str, tydzien: str, rows: list[dict], waga_kg: float,
              uwagi: list[str], zdj: Path | None, szuf_rows: list[dict] | None = None):
    F, FB = _fonts()
    _Num._fn = F
    tmp = out.parent / f".zdjecia_tmp_{os.getpid()}"
    tmp.mkdir(exist_ok=True)
    logo = _flat(_find(zdj, ["_LOGO_ITODI", "_LOGO"]), tmp)
    today = f"{dt.date.today():%d.%m.%Y}"

    def page(c, doc):
        W, H = A4
        c.saveState()
        c.setFont(FB, 16)
        c.drawString(40, H - 62, "Akcesoria")
        if logo:
            c.drawImage(logo, 374, H - 70, 162, 24, mask="auto", preserveAspectRatio=True, anchor="e")
        c.setFont(FB, 9)
        for i, (a, b) in enumerate((("Zlecenie:", zlecenie), ("Projekt TopSolid:", projekt), ("Tydzień:", tydzien))):
            c.drawString(40, H - 82 - i * 11, a)
            c.drawString(160, H - 82 - i * 11, b)
        c.drawRightString(W - 40, H - 82, f"Data: {today}")
        c.setFont(F, 9)
        c.drawString(40, 25, today)
        c.restoreState()

    hs = ParagraphStyle("h", fontName=FB, fontSize=9, leading=11)
    ns = ParagraphStyle("n", fontName=F, fontSize=9, leading=11)
    ss = ParagraphStyle("s", fontName=F, fontSize=8, leading=10)
    rz = ParagraphStyle("rz", fontName=FB, fontSize=9, alignment=2)

    def table(rows, razem_label):
        data = [["", Paragraph("Nazwa", hs), Paragraph("Symbol:", hs), Paragraph("Producent", hs),
                 Paragraph("Ilość", hs), Paragraph("Waga (g):", hs), ""]]
        for i, r in enumerate(rows, 1):
            names = [r.get("kod")] + ZDJ_LP.get(r["lp"], []) + [r["nazwa"]]
            m = re.match(r"L=(\d{3})", r.get("kod") or "")
            if r["lp"] in (21, 22) and m:          # Tandem: zdjęcie wg długości (560F4000C / 560F4000B)
                names += [f"560F{int(m.group(1)) * 10:04d}{x}" for x in ("CB" if r["lp"] == 21 else "BC")]
            img = _flat(_find(zdj, names), tmp)
            im = ""
            if img:
                try:
                    im = Image(img)
                    k = min(70 / im.imageWidth, 46 / im.imageHeight)
                    im.drawWidth, im.drawHeight = im.imageWidth * k, im.imageHeight * k
                except Exception:
                    im = ""
            data.append([str(i), Paragraph(r["nazwa"], ns), Paragraph(r.get("kod") or "", ss),
                         Paragraph(r.get("producent") or "", ss), str(r["ilosc"]),
                         f"{r['waga']:.0f}" if isinstance(r.get("waga"), (int, float)) else "", im])
        suma = sum(r["waga"] for r in rows if isinstance(r.get("waga"), (int, float)))
        data.append(["", "", "", Paragraph(razem_label, rz), "", f"{suma:.0f}", ""])
        t = Table(data, colWidths=[22, 170, 82, 70, 38, 48, 85],
                  rowHeights=[20] + [54] * len(rows) + [20], repeatRows=1)
        t.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, -1), F, 9), ("GRID", (0, 0), (-1, len(rows)), 0.5, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6E6E6")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (0, -1), "CENTER"), ("ALIGN", (3, 1), (5, -1), "RIGHT"),
            ("ALIGN", (6, 0), (6, -1), "CENTER"), ("FONT", (5, -1), (5, -1), FB, 9)]))
        return t

    story = [table(rows, "RAZEM:" if not szuf_rows else "SUMA:")]
    if szuf_rows:
        story += [Spacer(1, 14), KeepTogether([
                      Paragraph("Okucia do szuflad", ParagraphStyle("sz", fontName=FB, fontSize=12, leading=15)),
                      Spacer(1, 4), table(szuf_rows, "SUMA:")]), Spacer(1, 8),
                  Paragraph(f"RAZEM waga paczki: {waga_kg * 1000:.0f} g", ParagraphStyle("rr", fontName=FB, fontSize=10,
                                                                                       alignment=2))]
    if uwagi:
        us = ParagraphStyle("u", fontName=F, fontSize=9, leading=11.5)
        box = Table([[Paragraph("Uwagi – do sprawdzenia", ParagraphStyle("ut", fontName=FB, fontSize=11, leading=14,
                                                                          textColor=colors.HexColor("#B36B00")))]] +
                    [[Paragraph("• " + u, us)] for u in uwagi], colWidths=[515])
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 2, colors.HexColor("#B36B00"))]))
        story += [Spacer(1, 12), KeepTogether(box)]
    doc = BaseDocTemplate(str(out), pagesize=A4, leftMargin=40, rightMargin=40, topMargin=110, bottomMargin=45,
                          title="Lista okuć", author="paczka2bom")
    doc.addPageTemplates([PageTemplate(frames=[Frame(40, 45, A4[0] - 80, A4[1] - 155, id="f")], onPage=page)])
    doc.build(story, canvasmaker=_Num)
    for f in tmp.glob("*"):
        f.unlink()
    tmp.rmdir()
