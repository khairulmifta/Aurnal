# -*- coding: utf-8 -*-
"""Pembuatan/pemilihan proyek. Struktur kompatibel dengan proyek yang dibuat program lama."""
from __future__ import annotations

import json
from pathlib import Path

from . import NAMA, __version__
from .common import JENIS, PROJECT_PREFIX, TEMPLATES, Ctx, WorkbenchError, list_projects, now_iso, slugify
from .tables import SCHEMA

DIRS = ["01_SCOPE", "02_LITERATURE_MAP", "03_SOURCES", "03_SOURCES/PDF", "03_SOURCES/TARUH_PDF_DI_SINI", "04_EXTRACTION",
        "05_OUTLINE", "06_DRAFT", "06_DRAFT/SECTIONS", "07_AUDIT", "08_HANDOVER", "09_DOCX", "09_SIMILARITY", "10_QA", "AI_INBOX", "AI_OUTBOX", "ARCHIVE"]
REGISTER_HEADER = "ID,Penulis_Tahun,Judul,Jurnal,DOI_URL,Desain,Model,Sampel,Intervensi,Pembanding,Luaran,Hasil,Batas,Status_Akses,Status_Verifikasi,Dipakai_Pada"
MATRIX_HEADER = "ID,Parameter,Nilai,Satuan,Sumber,Lokasi_Sumber,Status_Verifikasi,Catatan"


def create_project(ctx: Ctx, title: str, scope: str = "", language: str = "Indonesia", jenis: str = "sistematis") -> Path:
    if not title.strip():
        raise WorkbenchError("Judul/topik proyek tidak boleh kosong.")
    if jenis not in JENIS:
        raise WorkbenchError(f"Jenis tinjauan harus salah satu dari: {', '.join(JENIS)}.")
    name = f"{PROJECT_PREFIX}{slugify(title, 40)}"          # pendek, supaya alamat berkas di Windows tidak terlalu panjang
    proj = ctx.root / name
    if proj.exists():
        raise WorkbenchError(f"Proyek sudah ada: {proj.name} (tidak ditimpa). Pilih judul lain atau buka proyek tersebut.")
    for d in DIRS:
        ctx.mkdir(proj / d)
    brief = f"""# Project brief

- Judul/topik kerja: {title}
- Jenis tinjauan: {JENIS[jenis][0]}
- Bahasa naskah: {language}
- Dibuat: {now_iso()} oleh {NAMA} {__version__}
- Cakupan awal: {scope or '(isi di 01_SCOPE/F01_SCOPE.md)'}

## Acuan format (di folder sistem Aurnal, hanya dibaca)
- Naskah Word: templates/TEMPLATE_NASKAH.docx
- Tabel F26b: templates/ATURAN_TABEL_F26B.md
"""
    ctx.write_text(proj / "00_PROJECT_BRIEF.md", brief)
    ctx.write_text(proj / "01_SCOPE" / "F01_SCOPE.md", f"# F01 Scope\n\nTopik: {title}\n\nPertanyaan tinjauan:\n- \n\nKriteria inklusi/eksklusi:\n- \n\nRentang tahun / bahasa / tipe artikel:\n- \n")
    ctx.write_text(proj / "01_SCOPE" / "F01_STYLE_CARD.md", "# F01 Style card\n\n- Format: ikuti template naskah Aurnal; tabel F26b.\n- Bahasa alami, tanpa klaim yang tidak ada di sumber.\n- NR = tidak dilaporkan; jangan menebak angka.\n")
    ctx.write_text(proj / "CHECKPOINT.md", f"# CHECKPOINT\n\n- Fase: 0 (proyek baru)\n- Terakhir diperbarui: {now_iso()}\n- Berikutnya: kata kunci, cari literatur, screening, unduh PDF, baca teks, risiko bias, ekstraksi, lalu naskah\n")
    ctx.write_text(proj / "REGISTER.csv", REGISTER_HEADER + "\n", encoding="utf-8-sig")
    ctx.write_text(proj / "MATRIX.csv", MATRIX_HEADER + "\n", encoding="utf-8-sig")
    ctx.write_text(proj / "08_HANDOVER" / "HANDOVER_AKTIF.md", "# Handover aktif\n\n(Dibuat oleh menu Handover.)\n")
    ctx.write_text(proj / "AI_OUTBOX" / "README.md", "# AI_OUTBOX\n\nFolder ini untuk paket yang Anda unggah SENDIRI ke layanan AI. Program tidak mengunggah apa pun.\n")
    ctx.write_text(proj / "AI_INBOX" / "README.md", "# AI_INBOX\n\nTempatkan hasil dari AI di sini untuk ditinjau manual sebelum dipakai. Tidak ada yang otomatis masuk ke naskah.\n")
    from .tables import write_template_files
    made = write_template_files(ctx, proj / "05_OUTLINE")
    tpl13 = ctx.wb_dir / TEMPLATES / "TEMPLATE_EKSTRAKSI_TABEL_F26B.csv"
    target = proj / "05_OUTLINE" / "TABLE_EXTRACTION_F26B.csv"
    if tpl13.exists():
        ctx.copy_file(tpl13, target)  # salinan; berkas acuan tidak berubah
    else:
        csv_t = next((x for x in made if str(x).lower().endswith(".csv") and "META" not in str(x).upper()), None)
        if csv_t is not None and not ctx.dry_run:
            ctx.copy_file(csv_t, target)
    manifest = {"name": name, "title": title, "language": language, "jenis_review": jenis, "created": now_iso(), "aurnal": __version__, "layout": DIRS}
    ctx.write_text(proj / "PROJECT_MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    ctx.write_text(proj / "README_PROYEK.md", f"# {name}\n\nBuka Aurnal, pilih proyek ini, lalu ikuti langkah yang disarankan di halaman utama. Semua keluaran disimpan di sini.\n")
    ctx.log("new_project", project=name)
    return proj


def select_project(ctx: Ctx, name_or_index: str) -> Path:
    projs = list_projects(ctx.root)
    if not projs:
        raise WorkbenchError(f"Belum ada proyek di {ctx.root}. Buat dulu lewat menu Proyek baru.")
    s = name_or_index.strip()
    if s.isdigit() and 1 <= int(s) <= len(projs):
        return projs[int(s) - 1]
    for p in projs:
        if p.name == s or Path(s).resolve() == p.resolve():
            return p
    needle = s.lower().replace(" ", "-")
    cand = [p for p in projs if s.lower() in p.name.lower() or needle in p.name.lower()]
    if len(cand) == 1:
        return cand[0]
    raise WorkbenchError(f"Proyek '{s}' tidak ditemukan/ambigu.")


def ensure_layout(ctx: Ctx, proj: Path) -> None:
    """Lengkapi folder baru pada proyek lama (tanpa menyentuh isi)."""
    for d in DIRS:
        if not (proj / d).exists():
            ctx.mkdir(proj / d)
