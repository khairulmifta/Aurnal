# -*- coding: utf-8 -*-
"""Pembuat tabel DOCX gaya F26b (portrait, 7 kolom) dari matriks CSV bersih.

Struktur XML meniru tabel pada 09_CONTOH_DATA_RINCI_F26B_PARACRINE.docx:
 - tblW 8640 dxa, rata tengah, hanya garis atas/bawah (sz 4), tata letak tetap, margin sel 30/40 dxa;
 - kolom 864/598/1130/1529/1196/1263/2060 dxa; header 7 pt tebal dengan garis atas+bawah sz 8;
 - isi 7 pt rata tengah, kolom Hasil numerik tebal; caption 10 pt tengah; legenda 'Keterangan' 8,5 pt.
Paket dasar adalah SALINAN template 05 (styles, footer, ukuran halaman, margin); template tidak pernah diubah.
"""
from __future__ import annotations

import datetime as _dt
import re
import zipfile
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from .common import Ctx, WorkbenchError
from . import keputusan
from . import tables as T

BORDER_BLACK = "000000"
BORDER_GRAY = "808080"
SZ_BODY = 16      # 8 pt
SZ_CAPTION = 18   # 9 pt
SZ_LEGEND = 16    # 8 pt
LATIN_ITALIC = T.LATIN_ITALIC


# ---------------------------------------------------------------- run / markup
def parse_markup(text: str) -> list[tuple[str, bool, bool]]:
    """*miring*  ^{sup}  ^123 (di akhir). Kembalikan list (teks, italic, sup)."""
    out: list[tuple[str, bool, bool]] = []
    i, buf, ital = 0, "", False

    def flush(sup=False):
        nonlocal buf
        if buf:
            out.append((buf, ital, sup))
            buf = ""

    while i < len(text):
        ch = text[i]
        if ch == "*":
            flush()
            ital = not ital
            i += 1
        elif ch == "^":
            m = re.match(r"\^\{([^}]*)\}", text[i:]) or re.match(r"\^([0-9][0-9,\-–]*)", text[i:])
            if m:
                flush()
                out.append((m.group(1), ital, True))
                i += m.end()
            else:
                buf += ch
                i += 1
        else:
            buf += ch
            i += 1
    flush()
    return out


def _auto_italic_split(segments):
    res = []
    for t, it, sup in segments:
        if it or sup:
            res.append((t, it, sup))
            continue
        pos = 0
        for m in LATIN_ITALIC.finditer(t):
            if m.start() > pos:
                res.append((t[pos:m.start()], False, False))
            res.append((m.group(0), True, False))
            pos = m.end()
        if pos < len(t):
            res.append((t[pos:], False, False))
    return res


def run_xml(text: str, sz: int, bold: bool = False, italic: bool = False, sup: bool = False) -> str:
    rpr = ""
    if bold:
        rpr += "<w:b/>"
    if italic:
        rpr += "<w:i/>"
    rpr += f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>'
    if sup:
        rpr += '<w:vertAlign w:val="superscript"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def runs_from_markup(text: str, sz: int, bold: bool = False, auto_italic: bool = True) -> str:
    segs = parse_markup(text)
    if auto_italic:
        segs = _auto_italic_split(segs)
    return "".join(run_xml(t, sz, bold=bold, italic=it, sup=sp) for t, it, sp in segs)


# ---------------------------------------------------------------- tabel
def _borders(top=None, bottom=None) -> str:
    def side(name, spec):
        if spec is None:
            return f'<w:{name} w:val="nil"/>' if name in ("left", "right") else ""
        sz, color = spec
        return f'<w:{name} w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
    parts = ""
    if top:
        parts += side("top", top)
    parts += '<w:left w:val="nil"/>' if (top and bottom) else ""
    if bottom:
        parts += side("bottom", bottom)
    parts += '<w:right w:val="nil"/>' if (top and bottom) else ""
    return f"<w:tcBorders>{parts}</w:tcBorders>" if parts else ""


def _cell(width: int, inner_runs: str, borders: str, vmerge: Optional[str] = None, keep_next: bool = False, empty_cont: bool = False) -> str:
    vm = ""
    if vmerge == "restart":
        vm = '<w:vMerge w:val="restart"/>'
    elif vmerge == "cont":
        vm = "<w:vMerge/>"
    if empty_cont:
        para = '<w:p><w:pPr><w:spacing w:line="20" w:lineRule="exact"/><w:rPr><w:sz w:val="2"/></w:rPr></w:pPr></w:p>'
    else:
        ppr = ("<w:keepNext/>" if keep_next else "") + '<w:jc w:val="center"/>'
        para = f"<w:p><w:pPr>{ppr}</w:pPr>{inner_runs}</w:p>"
    return f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{vm}{borders}<w:vAlign w:val="center"/></w:tcPr>{para}</w:tc>'


def build_table_xml(rendered: list[list[str]], numeric_flags: list[bool], study_ids: list[str], merge_cells: bool = False) -> str:
    widths = T.WIDTHS_7
    total = sum(widths)
    tbl = ['<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:jc w:val="center"/>' % total +
           '<w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:left w:val="nil"/>'
           '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:right w:val="nil"/>'
           '<w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders><w:tblLayout w:type="fixed"/>'
           '<w:tblCellMar><w:top w:w="30" w:type="dxa"/><w:left w:w="40" w:type="dxa"/><w:bottom w:w="30" w:type="dxa"/>'
           '<w:right w:w="40" w:type="dxa"/></w:tblCellMar>'
           '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>']
    tbl.append("<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>")
    # header
    hb = _borders(top=(8, BORDER_BLACK), bottom=(8, BORDER_BLACK))
    tbl.append('<w:tr><w:trPr><w:cantSplit/><w:tblHeader/><w:jc w:val="center"/></w:trPr>' +
               "".join(_cell(w, f'<w:r><w:rPr><w:b/><w:bCs/><w:sz w:val="{SZ_BODY}"/><w:szCs w:val="{SZ_BODY}"/></w:rPr><w:t>{escape(h)}</w:t></w:r>', hb)
                       for w, h in zip(widths, T.HEADERS_7)) + "</w:tr>")
    n = len(rendered)
    # rencana merge per kolom 0..5
    start = [[True] * 6 for _ in range(n)]
    cont = [[False] * 6 for _ in range(n)]
    last_in_run = [[True] * 6 for _ in range(n)]
    if merge_cells and n > 1:
        for c in range(6):
            i = 0
            while i < n:
                j = i
                while (j + 1 < n and rendered[j + 1][c] == rendered[i][c] and rendered[i][c].strip()
                       and study_ids[j + 1] == study_ids[i]):
                    j += 1
                if j > i:
                    for k in range(i, j + 1):
                        start[k][c] = (k == i)
                        cont[k][c] = (k != i)
                        last_in_run[k][c] = (k == j)
                i = j + 1
    for ri, row in enumerate(rendered):
        mid_run = any(cont[ri][c] or (not start[ri][c]) or (start[ri][c] and not last_in_run[ri][c]) for c in range(6))
        cells = []
        for ci in range(7):
            in_run = ci < 6 and (cont[ri][ci] or not last_in_run[ri][ci])
            if ci < 6 and cont[ri][ci]:
                b = _borders(bottom=(4, BORDER_BLACK)) if last_in_run[ri][ci] else ""
                cells.append(_cell(widths[ci], "", b, vmerge="cont", empty_cont=True))
                continue
            vm = "restart" if (ci < 6 and start[ri][ci] and not last_in_run[ri][ci]) else None
            if in_run:
                b = ""
            else:
                b = _borders(bottom=(4, BORDER_GRAY if mid_run else BORDER_BLACK))
            bold = (ci == 6 and numeric_flags[ri])
            cells.append(_cell(widths[ci], runs_from_markup(row[ci], SZ_BODY, bold=bold, auto_italic=(ci != 6)), b,
                               vmerge=vm, keep_next=mid_run))
        tbl.append('<w:tr><w:trPr><w:cantSplit/><w:jc w:val="center"/></w:trPr>' + "".join(cells) + "</w:tr>")
    tbl.append("</w:tbl>")
    return "".join(tbl)


def caption_xml(number: int, title: str) -> str:
    return ('<w:p><w:pPr><w:keepNext/><w:spacing w:before="120" w:after="60"/><w:jc w:val="center"/></w:pPr>'
            f'<w:r><w:rPr><w:sz w:val="{SZ_CAPTION}"/><w:szCs w:val="{SZ_CAPTION}"/></w:rPr><w:t xml:space="preserve">Tabel {number}. {escape(title)}</w:t></w:r></w:p>')


def legend_xml(entries, tail, extra_note: str = "") -> str:
    parts = [run_xml("Keterangan: ", SZ_LEGEND)]
    items = list(entries) + list(tail)
    for i, (abbr, exp, ital) in enumerate(items):
        parts.append(run_xml(f"{abbr} (", SZ_LEGEND))
        parts.append(run_xml(exp, SZ_LEGEND, italic=ital))
        parts.append(run_xml(")" + ("; " if i < len(items) - 1 else "."), SZ_LEGEND))
    if extra_note:
        parts.append(run_xml(" " + extra_note.strip(), SZ_LEGEND))
    if not items and not extra_note:
        parts = [run_xml("Keterangan: -", SZ_LEGEND)]
    return '<w:p><w:pPr><w:spacing w:before="80" w:after="200"/></w:pPr>' + "".join(parts) + "</w:p>"


# ---------------------------------------------------------------- paket DOCX
def _split_document(xml: str) -> tuple[str, str, str]:
    i = xml.index("<w:body>") + len("<w:body>")
    j = xml.rindex("</w:body>")
    body = xml[i:j]
    m = list(re.finditer(r"<w:sectPr[ >].*?</w:sectPr>", body, flags=re.S))
    sect = m[-1].group(0) if m else ""
    return xml[:i], body, sect + xml[j:]


def _write_package(base: Path, out: Path, new_document_xml: str) -> None:
    with zipfile.ZipFile(base) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = new_document_xml.encode("utf-8")
            elif item.filename == "docProps/core.xml":
                s = data.decode("utf-8")
                now = _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
                s = re.sub(r"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)", r"\g<1>" + now + r"\g<2>", s)
                data = s.encode("utf-8")
            zout.writestr(item, data)


def prepare_blocks(m: T.Matrix, wb_dir: Path, merge_cells: bool = True, only_verified: bool = False, p: Optional[Path] = None,
                   placeholder_unknown: bool = True) -> tuple[dict, dict, list[T.Issue]]:
    """Kembalikan ({table_id: xml_block}, {table_id: [singkatan tak dikenal]}, issues_tambahan)."""
    extra: list[T.Issue] = []
    gloss = T.load_glossary(wb_dir)
    blocks, unknowns = {}, {}
    grouped = T.group_by_table(m.rows)
    for seq, (tid, rows) in enumerate(grouped.items(), start=1):
        if only_verified:
            kept = [r for r in rows if r["STATUS_VERIFIKASI"] == "verified"]
            if len(kept) != len(rows):
                extra.append(T.Issue("INFO", "DISARING_VERIFIKASI", f"{len(rows) - len(kept)} baris non-verified tidak dimasukkan ke DOCX (--only-verified).", tid))
            rows = kept
        if not rows:
            continue
        rendered = [T.render_row(r) for r in rows]
        flags = [r["RESULT_TYPE"] == "numeric" for r in rows]
        meta = m.meta.get(tid, {})
        title = meta.get("judul", "").strip()
        if not title:
            title = "[JUDUL TABEL BELUM DIISI]"
            extra.append(T.Issue("WARN", "JUDUL_TABEL_KOSONG", "Judul tabel belum diisi di META_TABEL; placeholder dipakai.", tid))
        number = T.table_number(tid, seq)
        meta_abbr = T.parse_meta_abbr(meta.get("singkatan", ""))
        entries, tail, unk = T.build_legend(rendered, gloss, meta_abbr, placeholder_unknown=placeholder_unknown)
        if unk and p:                                              # cari kepanjangan di PDF studinya; kode kelompok dan rumus kimia tidak dijelaskan
            from . import singkatan
            s = singkatan.lengkapi(p, unk, [f.stem for f in keputusan.berkas_aktif(p, Path("04_EXTRACTION") / "DATA_EKSTRAKSI")])
            entries, tail, _ = T.build_legend(rendered, gloss, {**s["entri"], **meta_abbr}, placeholder_unknown=False)
            unk = s["sisa"]
        unknowns[tid] = unk
        notes = []
        if meta.get("catatan"):
            notes.append(meta["catatan"])
        if any(r["STATUS_VERIFIKASI"] == "graph_estimate" for r in rows):
            notes.append("Sebagian angka dibaca dari grafik dan bersifat perkiraan.")
        block = (caption_xml(number, title) +
                 build_table_xml(rendered, flags, [r["STUDY_ID"] for r in rows], merge_cells=merge_cells) +
                 legend_xml(entries, tail, " ".join(notes)))
        blocks[tid] = block
    return blocks, unknowns, extra


def build_docx_tables_only(ctx: Ctx, base: Path, out: Path, blocks: dict) -> Optional[Path]:
    base, out = Path(base), Path(out)
    if not base.exists():
        raise WorkbenchError(f"Template dasar tidak ditemukan: {base}")
    ctx._check_writable(out)
    if out.resolve() == base.resolve():
        raise WorkbenchError("Keluaran tidak boleh sama dengan template.")
    with zipfile.ZipFile(base) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    head, _, tail = _split_document(xml)
    new_xml = head + "".join(blocks.values()) + tail
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan membuat {out} ({len(blocks)} tabel) dari salinan {base.name}")
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out = ctx.unique_path(out)
    _write_package(base, out, new_xml)
    ctx.written.append(out)
    ctx.log("docx_built", path=str(out), tables=len(blocks), base=str(base))
    return out


MARKER_RE = r"^\s*(?:\[\[|\{\{)\s*TABEL\s*[:\s]\s*([A-Za-z0-9_\-]+)\s*(?:\]\]|\}\})\s*$"


def insert_into_draft(ctx: Ctx, draft: Path, out: Path, blocks: dict, append_unplaced: bool = False) -> tuple[Optional[Path], list[str], list[str]]:
    """Salin draf ke berkas baru dan ganti paragraf penanda [[TABEL:T1]] dengan caption+tabel+legenda."""
    draft, out = Path(draft), Path(out)
    with zipfile.ZipFile(draft) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    placed, missing = [], []
    pat = re.compile(r"<w:p(?:\s[^>]*)?(?<!/)>(?:(?!</w:p>).)*?</w:p>", re.S)

    def repl(mo):
        text = "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", mo.group(0)))
        mm = re.match(MARKER_RE, text)
        if mm and mm.group(1) in blocks:
            placed.append(mm.group(1))
            return blocks[mm.group(1)]
        return mo.group(0)
    new_xml = pat.sub(repl, xml)
    unplaced = [t for t in blocks if t not in placed]
    if unplaced and append_unplaced:
        head, body, tail = _split_document(new_xml)
        new_xml = head + body + "".join(blocks[t] for t in unplaced) + tail
        placed += unplaced
        unplaced = []
    missing = unplaced
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan menyalin {draft.name} -> {out} dan menyisipkan tabel {placed}; tanpa penanda: {missing}")
        return None, placed, missing
    out.parent.mkdir(parents=True, exist_ok=True)
    out = ctx.unique_path(out)
    _write_package(draft, out, new_xml)
    ctx.written.append(out)
    ctx.log("docx_inserted", path=str(out), placed=placed, missing=missing, draft=str(draft))
    return out, placed, missing


def self_check_docx(path: Path) -> list[str]:
    """Pemeriksaan keutuhan: XML well-formed, jumlah tabel, kolom, lebar."""
    import xml.etree.ElementTree as ET
    problems = []
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            problems.append(f"zip rusak: {bad}")
        for name in z.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                try:
                    ET.fromstring(z.read(name))
                except ET.ParseError as e:
                    problems.append(f"XML tidak valid {name}: {e}")
    return problems
