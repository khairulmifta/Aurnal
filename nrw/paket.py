# -*- coding: utf-8 -*-
"""Pembuat ZIP Aurnal untuk laptop lain atau GitHub.

Memakai daftar izin: hanya berkas yang disebut di sini yang ikut. Berkas lain, termasuk proyek, log, dan
pengaturan pribadi, tidak pernah ikut walaupun berada di folder sistem. Setiap berkas teks juga diperiksa
supaya kunci API, email, dan alamat folder pribadi tidak terbawa."""
from __future__ import annotations

import fnmatch
import os
import re
import zipfile
from pathlib import Path

from . import NAMA, __version__
from .common import Ctx, WorkbenchError, baca_lokal

KELUARAN = "RILIS"
AKAR = ["README.md", "CARA_PASANG.txt", "LICENSE", "requirements.txt", ".gitignore", ".gitattributes",
        "aurnal.py", "Aurnal.bat", "PASANG_AURNAL.bat", "BUAT_ZIP.bat"]
FOLDER = {"nrw": ("*.py",), "config": ("*.json", "*.csv"), "templates": ("*",), "tests": ("*.py", "*.csv"),
          "dokumen": ("*.md",), "ikon": ("aurnal.ico", "aurnal.png")}
TIDAK_IKUT = {"config/rumus_humanisasi.json", "config/identitas.json", "config/logo_sampul.png", "config/logo_sampul.jpg", "config/logo_sampul.jpeg", "config/lokal.json", "config/terjemahan_cache.json"}
WAJIB = ["README.md", "CARA_PASANG.txt", "aurnal.py", "Aurnal.bat", "PASANG_AURNAL.bat", "nrw/common.py", "config/aurnal_config.json",
         "templates/TEMPLATE_NASKAH.docx", "ikon/aurnal.ico"]
# Bagian alat yang benar-benar dipakai program. Bahasa OCR: Inggris dan Indonesia.
ALAT = ["tools/tesseract/tesseract.exe", "tools/tesseract/*.dll", "tools/tesseract/doc/*",
        "tools/tesseract/tessdata/eng.traineddata", "tools/tesseract/tessdata/ind.traineddata", "tools/tesseract/tessdata/osd.traineddata",
        "tools/tesseract/tessdata/pdf.ttf", "tools/tesseract/tessdata/configs/*", "tools/tesseract/tessdata/tessconfigs/*",
        "tools/poppler/*/Library/bin/*.dll", "tools/poppler/*/Library/bin/pdftotext.exe", "tools/poppler/*/Library/bin/pdfimages.exe",
        "tools/poppler/*/Library/bin/pdfinfo.exe", "tools/poppler/*/share/*",
        "tools/ghostscript/*/bin/gswin64c.exe", "tools/ghostscript/*/bin/gsdll64.dll", "tools/ghostscript/*/lib/*",
        "tools/ghostscript/*/Resource/*", "tools/ghostscript/*/iccprofiles/*", "tools/ghostscript/*/doc/COPYING"]
TEKS = {".py", ".md", ".txt", ".json", ".csv", ".bat", ".ps1", ""}
POLA_RAHASIA = [(re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AIza[0-9A-Za-z_-]{30,})"), "kunci API"),
                (re.compile(r"[A-Za-z]:\\+Users\\+(?!Public\b|<|nama)[^\\\s\"'`]+", re.I), "alamat folder pengguna Windows")]


def berkas_sistem(wb: Path) -> list:
    """Berkas yang boleh dibagikan, relatif ke folder sistem."""
    wb = Path(wb)
    hasil = [n for n in AKAR if (wb / n).is_file()]
    for folder, pola in FOLDER.items():
        for f in sorted((wb / folder).rglob("*")) if (wb / folder).is_dir() else []:
            rel = f.relative_to(wb).as_posix()
            if f.is_file() and "__pycache__" not in f.parts and rel not in TIDAK_IKUT and any(fnmatch.fnmatch(f.name, p) for p in pola):
                hasil.append(rel)
    return hasil


def berkas_alat(wb: Path) -> list:
    wb = Path(wb)
    if not (wb / "tools").is_dir():
        return []
    semua = sorted(f.relative_to(wb).as_posix() for f in (wb / "tools").rglob("*") if f.is_file())
    return [r for r in semua if any(fnmatch.fnmatch(r, p) for p in ALAT)]


def periksa_rahasia(wb: Path, daftar: list) -> list:
    """[(berkas, jenis temuan)]. Isi temuannya sengaja tidak ditampilkan."""
    nilai = [(os.environ.get("SEMANTIC_SCHOLAR_API_KEY", ""), "kunci Semantic Scholar"), (os.environ.get("NRW_CONTACT_EMAIL", ""), "email kontak"),
             (str(baca_lokal(wb).get("folder_proyek") or ""), "alamat folder proyek")]
    temuan = []
    for rel in daftar:
        f = Path(wb) / rel
        if f.suffix.lower() not in TEKS and not f.name.startswith(".git"):
            continue
        isi = f.read_text(encoding="utf-8", errors="ignore")
        temuan += [(rel, ket) for v, ket in nilai if len(v) >= 6 and v in isi]
        temuan += [(rel, ket) for pola, ket in POLA_RAHASIA if pola.search(isi)]
    return temuan


def buat(ctx: Ctx, lengkap: bool, kabar=None) -> dict:
    """Buat satu ZIP. Kembalikan {"zip", "berkas", "mb"}. ZIP versi yang sama diganti dengan yang baru."""
    wb = ctx.wb_dir
    sistem = berkas_sistem(wb)
    hilang = [n for n in WAJIB if n not in sistem]
    if hilang:
        raise WorkbenchError("Berkas sistem ini tidak ditemukan, jadi ZIP tidak dibuat: " + ", ".join(hilang))
    temuan = periksa_rahasia(wb, sistem)
    if temuan:
        raise WorkbenchError("ZIP tidak dibuat karena ada data pribadi di berkas sistem:\n" + "\n".join(f"       {r}: {k}" for r, k in temuan))
    alat = berkas_alat(wb) if lengkap else []
    if lengkap and not alat:
        raise WorkbenchError("Folder tools tidak ada di sini, jadi ZIP lengkap tidak bisa dibuat. Buat ZIP ringan saja.")
    tujuan = wb / KELUARAN / f"{NAMA}-{__version__}-{'lengkap' if lengkap else 'ringan'}.zip"
    semua = sistem + alat
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan membuat {tujuan} ({len(semua)} berkas)")
        return {"zip": tujuan, "berkas": len(semua), "mb": 0.0}
    tujuan.parent.mkdir(parents=True, exist_ok=True)
    sementara = tujuan.with_suffix(".tmp")
    with zipfile.ZipFile(sementara, "w", zipfile.ZIP_DEFLATED, compresslevel=6, strict_timestamps=False) as z:
        for i, rel in enumerate(semua, 1):
            z.write(wb / rel, f"{NAMA}/{rel}")
            if kabar and (i % 25 == 0 or i == len(semua)):
                kabar(i, len(semua))
    with zipfile.ZipFile(sementara) as z:
        rusak = z.testzip()
        jumlah = len(z.namelist())
    if rusak or jumlah != len(semua):
        raise WorkbenchError(f"ZIP rusak saat ditulis ({rusak or 'jumlah berkas tidak cocok'}). Coba lagi.")
    try:
        os.replace(sementara, tujuan)
    except OSError as e:
        raise WorkbenchError(f"ZIP lama sedang dibuka program lain: {tujuan.name}. Tutup dulu, lalu ulangi.") from e
    ctx.log("buat_zip", zip=tujuan.name, berkas=jumlah)
    return {"zip": tujuan, "berkas": jumlah, "mb": tujuan.stat().st_size / 1e6}


def menu(ctx: Ctx, jenis: str = "") -> list:
    """Tanya jenis ZIP, buat, lalu tampilkan foldernya."""
    from . import editor, ui
    if not jenis:
        ctx.say(ui.bagian("Buat ZIP Aurnal"))
        ctx.say(ui.redup("  Proyek, PDF, naskah, kunci API, email, dan log tidak ikut."))
        ctx.say("\n".join(ui.menu([
            ("1", "Lengkap", "Untuk laptop lain. Sudah berisi alat baca PDF dan OCR. Lebih dari 100 MB."),
            ("2", "Ringan", "Untuk GitHub atau dikirim lewat chat. Kurang dari 1 MB, tanpa alat OCR."),
            ("3", "Keduanya", "Membuat dua ZIP sekaligus."), ("0", "Kembali", "")])))
        jenis = {"": "lengkap", "1": "lengkap", "2": "ringan", "3": "keduanya"}.get(ctx.ask("\nPilih nomor (Enter = 1): ").strip(), "")
        if not jenis:
            return []
    hasil = []
    daftar = ["lengkap", "ringan"] if jenis == "keduanya" else [jenis]
    if jenis == "keduanya" and not (ctx.wb_dir / "tools").is_dir():
        ctx.say(ui.info("Folder tools tidak ada di sini, jadi hanya ZIP ringan yang dibuat."))
        daftar = ["ringan"]
    for nama in daftar:
        ctx.say(f"\n  Membuat ZIP {nama}...")

        def kabar(i: int, n: int) -> None:
            if ui.warna_aktif():
                print(f"\r  {ui.kemajuan(i, n)} berkas", end="" if i < n else "\n", flush=True)
        r = buat(ctx, nama == "lengkap", kabar)
        hasil.append(r)
        ctx.say(ui.sukses(f"{r['zip'].name} ({r['berkas']} berkas, {r['mb']:.1f} MB)"))
    ctx.say(ui.arahan("Cara memakainya di laptop lain", [
        f"Salin {hasil[0]['zip'].name} ke laptop itu, misalnya dengan flashdisk." + ("" if "lengkap" in daftar else " ZIP ini tidak membawa alat OCR."), "Klik kanan ZIP, pilih Extract All, lalu pilih folder tujuan.",
        "Buka folder Aurnal hasil ekstrak, lalu klik dua kali PASANG_AURNAL.bat."]))
    ctx.say(f"\n  Folder ZIP: {ctx.wb_dir / KELUARAN}")
    if not ctx.dry_run:
        editor.buka(ctx.wb_dir / KELUARAN)
    return hasil
