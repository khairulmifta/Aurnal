# -*- coding: utf-8 -*-
"""Pemasangan pertama di sebuah komputer: pustaka Python, folder proyek, dan ikon. Tidak ada yang dipasang tanpa persetujuan."""
from __future__ import annotations

import base64
import importlib
import os
import subprocess
import sys
from pathlib import Path

from . import NAMA, editor, lokasi, ui
from .common import Ctx, WorkbenchError, find_exe, py_module_available

PUSTAKA = [("fitz", "pymupdf", "Membaca teks, tabel, dan gambar dari PDF"),
           ("ocrmypdf", "ocrmypdf", "Membaca PDF hasil pindai (OCR)"),
           ("sklearn", "scikit-learn", "Cek kemiripan yang lebih peka")]
ALAT = [("pdftotext", "Poppler", "Baca teks PDF"), ("tesseract", "Tesseract", "OCR"), ("gswin64c", "Ghostscript", "OCR")]
PROGRAM = [("code", "VS Code", "Tempat menempel jawaban AI", "code.visualstudio.com"),
           ("ollama", "Ollama", "AI lokal, boleh dilewati", "ollama.com"),
           ("Rscript", "R dan robvis", "Grafik risiko bias, boleh dilewati", "cran.r-project.org"),
           ("soffice", "LibreOffice", "Cek tampilan DOCX, boleh dilewati", "libreoffice.org")]
_SKRIP_IKON = r"""
$ErrorActionPreference='Stop'
$w=New-Object -ComObject WScript.Shell
foreach($d in @([Environment]::GetFolderPath('Desktop'),$env:AURNAL_DIR)){
  $s=$w.CreateShortcut((Join-Path $d 'Aurnal.lnk'))
  $s.TargetPath=Join-Path $env:AURNAL_DIR 'Aurnal.bat'
  $s.WorkingDirectory=$env:AURNAL_DIR
  $s.IconLocation=(Join-Path $env:AURNAL_DIR 'ikon\aurnal.ico')+',0'
  $s.Description='Aurnal: dari pencarian literatur sampai naskah'
  $s.Save()
  [Console]::Out.WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($s.FullName)))
}
"""


def _ya(ctx: Ctx, tanya: str) -> bool:
    return ctx.ask(f"{tanya} [Enter = ya, T = tidak]: ").strip().lower() not in ("t", "tidak", "n", "no")


# ------------------------------------------------------------ ikon
def _ikon_folder(wb: Path) -> None:
    """Beri folder sistem ikon Aurnal di File Explorer (desktop.ini)."""
    import ctypes
    atur = ctypes.windll.kernel32.SetFileAttributesW  # type: ignore[attr-defined]
    f = wb / "desktop.ini"
    if f.exists():
        atur(str(f), 0x80)                         # biasa, supaya bisa ditulis ulang
    f.write_text("[.ShellClassInfo]\nIconResource=ikon\\aurnal.ico,0\nInfoTip=Aurnal\n", encoding="ascii")
    atur(str(f), 0x02 | 0x04)                      # tersembunyi dan sistem
    atur(str(wb), 0x01)                            # syarat Windows supaya desktop.ini dibaca; isi folder tetap bisa diubah


def buat_ikon(ctx: Ctx) -> tuple:
    """Buat pintasan Aurnal di Desktop dan di folder sistem. (berhasil, penjelasan)."""
    if not editor.di_windows():
        return False, "Ikon hanya bisa dibuat di Windows."
    if ctx.dry_run:
        return True, "[DRY-RUN] ikon tidak dibuat."
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", _SKRIP_IKON], capture_output=True, text=True, errors="replace",
                           timeout=60, env=dict(os.environ, AURNAL_DIR=str(ctx.wb_dir)))
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"PowerShell tidak bisa dijalankan ({type(e).__name__})."
    if r.returncode:
        baris = [b.strip() for b in r.stderr.splitlines() if b.strip()]
        return False, "Ikon tidak bisa dibuat: " + (baris[0] if baris else f"kode {r.returncode}")
    dibuat = []
    for b in r.stdout.split():
        try:
            dibuat.append(Path(base64.b64decode(b, validate=True).decode("utf-8")))
        except ValueError:                         # baris lain dari PowerShell
            continue
    if not dibuat or not all(f.is_file() for f in dibuat):
        return False, "Ikon tidak ditemukan setelah dibuat. Aurnal tetap bisa dibuka lewat Aurnal.bat."
    try:
        _ikon_folder(ctx.wb_dir)
    except Exception as e:  # noqa: BLE001 - ikon folder hanya hiasan
        ctx.log("ikon_folder", error=f"{type(e).__name__}: {e}")
    return True, f"Ikon Aurnal ada di Desktop ({dibuat[0].parent}). Klik dua kali untuk membuka program."


def tawarkan_ikon(ctx: Ctx) -> None:
    """Ditanyakan satu kali, saat program pertama kali dibuka di komputer ini."""
    if not editor.di_windows() or ctx.dry_run or ctx.config.get("ikon_ditanya"):
        return
    ctx.say("")
    if _ya(ctx, "Buat ikon Aurnal di Desktop?"):
        ok, pesan = buat_ikon(ctx)
        ctx.say((ui.sukses if ok else ui.peringatan)(pesan))
        ctx.log("ikon", berhasil=ok, pesan=pesan)
    else:
        ctx.say(ui.info("Dilewati. Bisa dibuat nanti lewat menu Ikon Desktop."))
    lokasi.simpan_lokal(ctx, ikon_ditanya=True)


# ------------------------------------------------------------ pustaka Python
def pasang_pustaka(ctx: Ctx) -> list:
    """Tawarkan pustaka yang belum ada. Kembalikan nama yang masih belum terpasang."""
    kurang = [x for x in PUSTAKA if not py_module_available(x[0])]
    for mod, nama, guna in PUSTAKA:
        ada = (mod, nama, guna) not in kurang
        ctx.say(f"  {ui.titik('selesai' if ada else 'belum')} {nama:<14}{'ada   ' if ada else 'belum '}  {ui.redup(guna)}")
    if not kurang:
        ctx.say(ui.sukses("Semua pustaka sudah ada."))
        return []
    ctx.say("")
    if not _ya(ctx, f"Pasang {', '.join(x[1] for x in kurang)} dari pypi.org? Perlu internet"):
        ctx.say(ui.info("Dilewati. Fitur yang memerlukannya tidak aktif; fitur lain tetap jalan."))
        return [x[1] for x in kurang]
    if ctx.dry_run:
        ctx.say("[DRY-RUN] pustaka tidak dipasang.")
        return [x[1] for x in kurang]
    for mod, nama, _ in kurang:                    # satu per satu, supaya satu kegagalan tidak membatalkan yang lain
        ctx.say(f"\n  Memasang {nama}...")
        try:
            kode = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--quiet", nama], timeout=1200).returncode
        except (OSError, subprocess.SubprocessError) as e:
            kode = type(e).__name__
        importlib.invalidate_caches()
        if kode == 0 and py_module_available(mod):
            ctx.say(ui.sukses(f"{nama} terpasang."))
        else:
            ctx.say(ui.peringatan(f"{nama} belum terpasang ({kode}). Periksa internet, lalu jalankan pemasangan lagi."))
    return [x[1] for x in PUSTAKA if not py_module_available(x[0])]


def _pilih_folder(ctx: Ctx) -> None:
    ctx.say(f"  Folder bawaan: {ui.warnai(str(ctx.root), 'bold')}")
    ch = ctx.ask("Enter = pakai folder itu, G = ganti: ").strip().lower()
    if ch == "g":
        lokasi.atur(ctx)
    baru = lokasi.siapkan(ctx) if not ctx.dry_run else False
    ctx.say(ui.sukses(f"Proyek disimpan di {ctx.root}" + (" (folder baru dibuat)." if baru else ".")))


def jalankan(ctx: Ctx) -> int:
    ui.init_konsol()
    ctx.say(ui.logo())
    ctx.say(ui.judul(f"PEMASANGAN {NAMA.upper()}"))
    ctx.say(ui.redup("  Empat langkah singkat. Tidak ada yang dipasang tanpa persetujuan Anda. Aman diulang."))
    ctx.say(ui.langkah(1, 4, "Pustaka Python", f"Python {sys.version.split()[0]} sudah ada. Pustaka ini menambah kemampuan membaca PDF."))
    kurang = pasang_pustaka(ctx)
    ctx.say(ui.langkah(2, 4, "Folder proyek", "Data penelitian disimpan terpisah dari program, supaya program mudah diperbarui."))
    try:
        _pilih_folder(ctx)
    except WorkbenchError as e:
        ctx.say(ui.peringatan(str(e)))
    ctx.say(ui.langkah(3, 4, "Ikon Desktop", "Supaya Aurnal bisa dibuka seperti aplikasi lain."))
    if _ya(ctx, "Buat ikon Aurnal di Desktop?"):
        ok, pesan = buat_ikon(ctx)
        ctx.say((ui.sukses if ok else ui.peringatan)(pesan))
    lokasi.simpan_lokal(ctx, ikon_ditanya=True)
    ctx.say(ui.langkah(4, 4, "Pemeriksaan akhir", "Yang belum ada tidak menghalangi program. Hanya fiturnya yang tidak aktif."))
    for exe, nama, guna in ALAT:
        ada = bool(find_exe(exe, ctx.wb_dir))
        ctx.say(f"  {ui.titik('selesai' if ada else 'belum')} {nama:<14}{'ada   ' if ada else 'belum '}  {ui.redup(guna + ('' if ada else '. Ikut di ZIP lengkap'))}")
    for exe, nama, guna, situs in PROGRAM:
        if exe == "Rscript":
            from .tabel_instrumen import _cari_rscript
            ada = bool(_cari_rscript())
        else:
            ada = bool(find_exe(exe, ctx.wb_dir))
        ctx.say(f"  {ui.titik('selesai' if ada else 'belum')} {nama:<14}{'ada   ' if ada else 'belum '}  {ui.redup(guna + ('' if ada else f'. Unduh di {situs}'))}")
    ctx.say(ui.judul("SELESAI"))
    ctx.say(ui.arahan("Langkah berikutnya", ["Buka Aurnal lewat ikon di Desktop, atau klik dua kali Aurnal.bat.",
                                            "Pilih menu Proyek baru untuk memulai topik review pertama."]))
    ctx.log("pasang", kurang=kurang)
    return 0
