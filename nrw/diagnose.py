# -*- coding: utf-8 -*-
"""Diagnosis dependency. TIDAK memasang apa pun; hanya melaporkan dan memberi perintah instalasi yang dapat dijalankan manual."""
from __future__ import annotations

import platform
import subprocess
import sys

from .common import Ctx, find_exe, md_table, now_iso, py_module_available

PY_MODS = [("fitz", "pymupdf", "Ekstraksi jalur B (blok/tabel/gambar/OCR halaman)", "opsional"),
           ("ocrmypdf", "ocrmypdf", "Jalur C (OCR PDF scan)", "opsional"),
           ("sklearn", "scikit-learn", "TF-IDF kemiripan", "opsional"),
           ("docx", "python-docx", "Tidak wajib (inti memakai XML langsung)", "opsional"),
           ("openpyxl", "openpyxl", "Tidak wajib (inti membaca/menulis XLSX sendiri)", "opsional"),
           ("lxml", "lxml", "Tidak wajib", "opsional")]
EXES = [("pdftotext", "Poppler (jalur A)", "opsional*"), ("pdfimages", "Poppler (jalur A)", "opsional*"), ("pdfinfo", "Poppler", "opsional"),
        ("tesseract", "Tesseract OCR (jalur B/C)", "opsional"), ("gswin64c", "Ghostscript (jalur C)", "opsional"), ("gs", "Ghostscript (Linux/mac)", "opsional"),
        ("soffice", "LibreOffice (render audit DOCX)", "opsional"), ("ocrmypdf", "OCRmyPDF CLI", "opsional"), ("qpdf", "qpdf (OCRmyPDF)", "opsional")]


def run(ctx: Ctx, write: bool = True) -> dict:
    rows_py, rows_exe = [], []
    for mod, pipname, why, kind in PY_MODS:
        ok = py_module_available(mod)
        rows_py.append([mod, "ADA" if ok else "tidak ada", kind, why, "" if ok else f"py -m pip install {pipname}"])
    for exe, why, kind in EXES:
        p = find_exe(exe, ctx.wb_dir)
        rows_exe.append([exe, p or "tidak ditemukan", kind, why])
    net = ctx.http_get("https://api.crossref.org/works", {"rows": 0}) if not ctx.dry_run else (0, "", b"", "", "dry-run")
    L = ["# Laporan diagnosis dependency", "", f"Dibuat: {now_iso()}", f"Python: {sys.version.split()[0]} ({sys.executable}); OS: {platform.platform()}", "",
         "Program inti hanya memakai pustaka standar Python 3.9+. Tidak ada yang dipasang otomatis.", "",
         "## Modul Python", md_table(["Modul", "Status", "Jenis", "Fungsi", "Perintah instal (manual)"], rows_py), "",
         "## Program eksternal", md_table(["Program", "Lokasi", "Jenis", "Fungsi"], rows_exe), "",
         "## Jaringan", f"Crossref HTTP: {net[0]} {net[4]}", "",
         "## Fitur yang tersedia", "- Selalu: proyek, keyword, pencarian API, dedup, validasi matriks, DOCX F26b, audit DOCX (struktur), kemiripan n-gram, handover.",
         f"- Ekstraksi jalur A: {'ya' if find_exe('pdftotext', ctx.wb_dir) else 'TIDAK (butuh Poppler)'}",
         f"- Ekstraksi jalur B: {'ya' if py_module_available('fitz') else 'TIDAK (butuh PyMuPDF)'}",
         f"- Ekstraksi jalur C: {'ya' if (find_exe('ocrmypdf', ctx.wb_dir) or py_module_available('ocrmypdf')) and find_exe('tesseract', ctx.wb_dir) else 'TIDAK (butuh OCRmyPDF + Tesseract + Ghostscript)'}",
         f"- TF-IDF: {'ya' if py_module_available('sklearn') else 'TIDAK (butuh scikit-learn); tingkat 1-2 tetap jalan'}",
         f"- Render audit DOCX: {'ya' if find_exe('soffice', ctx.wb_dir) else 'tidak (audit struktur tetap jalan)'}",
         "", "Alat portabel dapat diletakkan di folder `tools/<nama>/bin` di dalam folder Aurnal, tanpa instalasi sistem."]
    text = "\n".join(L) + "\n"
    ctx.say(text)
    if write:
        ctx.write_text(ctx.wb_dir / "logs" / "DEPENDENCY_REPORT.md", text)
    return {"report": text}
