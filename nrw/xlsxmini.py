# -*- coding: utf-8 -*-
"""Pembaca dan penulis XLSX minimal (stdlib saja) untuk antarmuka input matriks ekstraksi.

Pembaca: sharedStrings, inlineStr, numerik, boolean, rich text. Tidak mengevaluasi rumus (memakai nilai tersimpan).
Penulis: satu atau beberapa lembar, header tebal, freeze pane, lebar kolom, kolom teks, validasi daftar.
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _fmt_number(raw: str, decimal_comma: bool) -> str:
    try:
        f = float(raw)
    except ValueError:
        return raw
    if f == int(f) and "e" not in raw.lower() and abs(f) < 1e15:
        s = str(int(f))
    else:
        s = repr(f) if "e" in raw.lower() else raw
    return s.replace(".", ",") if decimal_comma else s


def list_sheets(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        return [s.get("name") for s in wb.find("m:sheets", NS)]


def read_xlsx(path: Path, sheet: str | None = None, decimal_comma: bool = True) -> tuple[str, list[list[str]]]:
    """Kembalikan (nama_lembar, baris[list of list str]). Sel numerik dikonversi ke teks (koma desimal bila diminta)."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        relmap = {r.get("Id"): r.get("Target") for r in rels}
        sheets = [(s.get("name"), relmap.get(s.get(_REL))) for s in wb.find("m:sheets", NS)]
        if not sheets:
            raise ValueError("Berkas XLSX tidak memiliki lembar.")
        if sheet:
            match = [s for s in sheets if s[0].lower() == sheet.lower()]
            if not match:
                raise KeyError(sheet)
            name, target = match[0]
        else:
            name, target = sheets[0]
        target = target.lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            sst = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in sst.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
        root = ET.fromstring(z.read(target))
        rows: list[list[str]] = []
        for row in root.iter("{%s}row" % NS["m"]):
            if row.get("hidden") == "1":
                continue
            cells: dict[int, str] = {}
            for c in row.findall("m:c", NS):
                idx = _col_index(c.get("r"))
                t = c.get("t")
                v = c.find("m:v", NS)
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
                elif v is None or v.text is None:
                    val = ""
                elif t == "s":
                    val = shared[int(v.text)]
                elif t == "b":
                    val = "TRUE" if v.text == "1" else "FALSE"
                elif t in ("str", "e"):
                    val = v.text
                else:
                    val = _fmt_number(v.text, decimal_comma)
                cells[idx] = val
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
            else:
                rows.append([])
        return name, rows


def write_xlsx(path: Path, sheets: list[dict]) -> None:
    """sheets: [{name, header:[...], rows:[[...]], widths:[...], text_cols:True, validations:{col_index:[opsi]}}]"""
    path = Path(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
                   + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(s["name"])}" sheetId="{i+1}" r:id="rId{i+1}"/>' for i, s in enumerate(sheets))
                   + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i+1}.xml"/>' for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>')
        # style 0 normal, 1 header tebal+wrap, 2 teks (numFmt 49 '@'), 3 wrap teks
        z.writestr("xl/styles.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FFD9E1F2"/><bgColor indexed="64"/></patternFill></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1" applyAlignment="1"><alignment wrapText="1" vertical="center"/></xf>'
                   '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf></cellXfs>'
                   '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
                   '</styleSheet>')
        for i, s in enumerate(sheets):
            header = s["header"]
            rows = s.get("rows", [])
            widths = s.get("widths") or [18] * len(header)
            ncols = len(header)
            xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                   '<cols>' + "".join(f'<col min="{j+1}" max="{j+1}" width="{w}" customWidth="1" style="2"/>' for j, w in enumerate(widths)) + '</cols><sheetData>']

            def cell(r, c, text, style):
                return f'<c r="{_col_letter(c)}{r}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(str(text))}</t></is></c>'
            xml.append('<row r="1">' + "".join(cell(1, c, h, 1) for c, h in enumerate(header)) + '</row>')
            for ri, row in enumerate(rows, start=2):
                xml.append(f'<row r="{ri}">' + "".join(cell(ri, c, v, 2) for c, v in enumerate(row) if v != "") + '</row>')
            xml.append('</sheetData>')
            vals = s.get("validations") or {}
            if vals:
                maxrow = max(200, len(rows) + 100)
                xml.append(f'<dataValidations count="{len(vals)}">')
                for col, opts in vals.items():
                    lst = ",".join(opts)
                    ref = f"{_col_letter(col)}2:{_col_letter(col)}{maxrow}"
                    xml.append(f'<dataValidation type="list" allowBlank="1" showErrorMessage="0" sqref="{ref}"><formula1>"{escape(lst)}"</formula1></dataValidation>')
                xml.append('</dataValidations>')
            xml.append('</worksheet>')
            z.writestr(f"xl/worksheets/sheet{i+1}.xml", "".join(xml))
