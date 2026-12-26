# -*- coding: utf-8 -*-
"""DOCX tabel sederhana (landscape, berbingkai) tanpa template. Dipakai untuk tabel risiko bias."""
from __future__ import annotations

import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
       '</Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
         '</Relationships>')
_BORDER = ('<w:tblBorders>' + "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
           for s in ("top", "left", "bottom", "right", "insideH", "insideV")) + '</w:tblBorders>')


def _run(teks: str, sz: int = 16, bold: bool = False) -> str:
    rpr = f'<w:rPr>{"<w:b/>" if bold else ""}<w:sz w:val="{sz}"/></w:rPr>'
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(teks)}</w:t></w:r>'


def _para(teks: str, sz: int = 20, bold: bool = False) -> str:
    return f'<w:p>{_run(teks, sz, bold)}</w:p>'


def _sel(teks: str, lebar: int, header: bool, isi: str | None = None, sz: int = 16) -> str:
    if header:
        shade = '<w:shd w:val="clear" w:color="auto" w:fill="D9E2F3"/>'
    elif isi:
        shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{isi}"/>'
    else:
        shade = ""
    return (f'<w:tc><w:tcPr><w:tcW w:w="{lebar}" w:type="dxa"/>{shade}</w:tcPr>'
            f'<w:p>{_run(teks, sz, header)}</w:p></w:tc>')


def _tabel_xml(headers: list[str], rows: list[list[str]], warna: dict | None, sz: int = 16,
               bobot: list[float] | None = None) -> str:
    """Satu tabel. warna = {(indeks_baris, indeks_kolom): 'RRGGBB'} untuk sel isi (bukan header).
    bobot = lebar relatif per kolom (opsional); tanpa bobot, semua kolom sama lebar."""
    total = 16838 - 2 * 567
    if bobot and len(bobot) == len(headers) and sum(bobot) > 0:
        ukuran = [max(400, int(total * b / sum(bobot))) for b in bobot]
    else:
        ukuran = [max(400, total // max(1, len(headers)))] * len(headers)
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in ukuran)
    warna = warna or {}
    baris_xml = [f'<w:tr><w:trPr><w:tblHeader/></w:trPr>{"".join(_sel(h, ukuran[j], True, sz=sz) for j, h in enumerate(headers))}</w:tr>']
    for i, r in enumerate(rows):
        sel = "".join(_sel(str(c), ukuran[j], False, warna.get((i, j)), sz) for j, c in enumerate(r))
        baris_xml.append(f"<w:tr>{sel}</w:tr>")
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(ukuran)}" w:type="dxa"/>{_BORDER}'
            f'<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(baris_xml)}</w:tbl>')


def versi_baru(out: Path) -> Path:
    """Nama yang belum dipakai: NASKAH.docx -> NASKAH_v2.docx. Untuk dokumen yang mungkin sudah disunting penulis."""
    kandidat, n = out, 2
    while kandidat.exists():
        kandidat = out.with_name(f"{out.stem}_v{n}{out.suffix}")
        n += 1
    return kandidat


def _para_naskah(teks: str, bold: bool = False, gantung: bool = False) -> str:
    """Paragraf naskah: Times New Roman 12, spasi 1,5, rata kiri-kanan. gantung = indentasi daftar pustaka."""
    ppr = (f'<w:pPr>{"<w:keepNext/>" if bold else ""}<w:spacing w:before="{240 if bold else 0}" w:after="120" w:line="360" w:lineRule="auto"/>'
           f'{"<w:ind w:left=" + chr(34) + "425" + chr(34) + " w:hanging=" + chr(34) + "425" + chr(34) + "/>" if gantung else ""}'
           f'<w:jc w:val="{"left" if bold or gantung else "both"}"/></w:pPr>')
    rpr = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
           f'{"<w:b/>" if bold else ""}<w:sz w:val="24"/></w:rPr>')
    return f'<w:p>{ppr}<w:r>{rpr}<w:t xml:space="preserve">{escape(teks)}</w:t></w:r></w:p>'


# Ukuran dan margin halaman sama dengan dua naskah acuan penulis (A4 tegak).
_SECT_NASKAH = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1786" w:right="1417" w:bottom="1417" w:left="1843" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>')


def ganti(tmp: Path, out: Path) -> Path:
    """Pasang berkas baru. Bila tujuannya sedang dibuka di Word, simpan dengan nama lain supaya hasilnya tetap ada."""
    try:
        tmp.replace(out)
    except PermissionError:
        out = out.with_name(f"{out.stem}_{time.strftime('%H%M%S')}{out.suffix}")
        tmp.replace(out)
    return out


def _bungkus(out: Path, isi: str, naskah: bool = False) -> Path:
    sect = _SECT_NASKAH if naskah else ('<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
            '<w:pgMar w:top="567" w:right="567" w:bottom="567" w:left="567" w:header="284" w:footer="284" w:gutter="0"/></w:sectPr>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{isi}{sect}</w:body></w:document>')
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.docx")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", doc)
    return ganti(tmp, out)


def tulis_docx_banyak(out: Path, bagian: list[dict]) -> Path:
    """Beberapa tabel dalam satu DOCX. Tiap bagian: judul, headers, rows, warna (opsional), catatan (opsional)."""
    isi = ""
    for b in bagian:
        isi += _para(b["judul"], 24, True)
        isi += _tabel_xml(b["headers"], b["rows"], b.get("warna"), bobot=b.get("bobot"))
        if b.get("catatan"):
            isi += _para(b["catatan"], 16)
        isi += _para("", 8)
    return _bungkus(out, isi)


def tulis_docx(out: Path, judul: str, headers: list[str], rows: list[list[str]], catatan: str = "") -> Path:
    """Tulis tabel ke DOCX. Lebar kolom dibagi rata pada area landscape (A4, margin 1 cm)."""
    isi = _para(judul, 28, True) + _tabel_xml(headers, rows, None) + (_para(catatan, 16) if catatan else "")
    return _bungkus(out, isi)


def periksa(path: Path) -> list[str]:
    """Pemeriksaan struktur sederhana: zip valid, XML terbaca, ada tabel."""
    import xml.dom.minidom
    masalah = []
    try:
        with zipfile.ZipFile(path) as z:
            xml_doc = z.read("word/document.xml").decode("utf-8")
        xml.dom.minidom.parseString(xml_doc.encode("utf-8"))
        if "<w:tbl>" not in xml_doc:
            masalah.append("tabel tidak ditemukan")
    except (zipfile.BadZipFile, KeyError, Exception) as e:  # noqa: BLE001
        masalah.append(f"struktur DOCX rusak: {e}")
    return masalah
