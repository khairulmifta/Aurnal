# -*- coding: utf-8 -*-
"""Lokasi folder proyek dan pengaturan milik komputer ini.

Folder sistem (berisi kode) dan folder proyek (berisi data) sengaja dipisah. Dengan begitu sistem bisa disalin,
diperbarui, atau diunggah tanpa membawa data proyek. Bawaannya bersebelahan:

    D:\\Aurnal            sistem
    D:\\Aurnal Proyek     proyek

Pilihan pengguna disimpan di config/lokal.json. Berkas itu tidak ikut ke ZIP dan tidak ikut ke GitHub."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .common import LOKAL, Ctx, WorkbenchError, baca_lokal

NAMA_FOLDER = "Aurnal Proyek"


def bawaan(wb_dir: Path) -> Path:
    return Path(wb_dir).resolve().parent / NAMA_FOLDER


def folder_proyek(wb_dir: Path) -> Path:
    """Urutan: variabel AURNAL_PROYEK, pilihan di config/lokal.json, lalu folder bawaan."""
    pilihan = os.environ.get("AURNAL_PROYEK") or baca_lokal(wb_dir).get("folder_proyek") or ""
    return Path(pilihan) if pilihan else bawaan(wb_dir)


def simpan_lokal(ctx: Ctx, **isi) -> None:
    """Ubah config/lokal.json. Nilai None menghapus kuncinya."""
    f = ctx.wb_dir / LOKAL
    data = {**baca_lokal(ctx.wb_dir), **isi}
    data = {k: v for k, v in data.items() if v is not None}
    ctx.config.update({k: v for k, v in isi.items() if v is not None})
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan menyimpan pengaturan {', '.join(isi)} ke {f}")
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def periksa(ctx: Ctx, folder: Path) -> Path:
    """Folder proyek harus bisa ditulis dan berada di luar folder sistem."""
    folder = Path(folder).expanduser()
    if not folder.is_absolute():
        raise WorkbenchError("Tulis alamat folder lengkap, misalnya D:\\Aurnal Proyek.")
    sistem = ctx.wb_dir.resolve()
    tujuan = folder.resolve()
    if tujuan == sistem or sistem in tujuan.parents:
        raise WorkbenchError("Folder proyek tidak boleh berada di dalam folder sistem Aurnal. Pilih folder lain.")
    return tujuan


def pakai(ctx: Ctx, folder: Path) -> Path:
    """Tetapkan folder proyek. Folder dibuat bila belum ada. Isi folder lama tidak dipindahkan."""
    tujuan = periksa(ctx, folder)
    if not ctx.dry_run:
        try:
            tujuan.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise WorkbenchError(f"Folder tidak bisa dibuat: {tujuan} ({e.strerror or e})") from e
    simpan_lokal(ctx, folder_proyek=None if tujuan == bawaan(ctx.wb_dir) else str(tujuan))
    ctx.root, ctx.project = tujuan, None
    return tujuan


def siapkan(ctx: Ctx) -> bool:
    """Buat folder proyek saat pertama kali dipakai. True bila baru dibuat."""
    if ctx.root.is_dir():
        return False
    try:
        ctx.root.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise WorkbenchError(f"Folder proyek tidak ditemukan dan tidak bisa dibuat: {ctx.root}. "
                             "Drive-nya mungkin belum terpasang. Ubah lewat menu Lokasi proyek.") from e
    return True


def pilih_lewat_jendela(awal: Path) -> str:
    """Jendela pemilih folder. Kosong bila dibatalkan atau tidak tersedia."""
    try:
        import tkinter
        from tkinter import filedialog
        akar = tkinter.Tk()
        akar.withdraw()
        akar.attributes("-topmost", True)
        try:
            return filedialog.askdirectory(parent=akar, title="Pilih folder untuk semua proyek Aurnal", initialdir=str(awal)) or ""
        finally:
            akar.destroy()
    except Exception:  # noqa: BLE001 - tanpa tkinter atau tanpa layar: pengguna mengetik alamatnya
        return ""


def atur(ctx: Ctx) -> None:
    """Menu Lokasi proyek."""
    from . import ui
    from .common import list_projects
    n = len(list_projects(ctx.root)) if ctx.root.is_dir() else 0
    ctx.say(ui.bagian("Lokasi proyek"))
    ctx.say(f"  Sekarang : {ctx.root}  ({n} proyek)")
    ctx.say(f"  Sistem   : {ctx.wb_dir}")
    for b in ui.bungkus("Mengganti lokasi tidak memindahkan proyek yang sudah ada. Bila ingin ikut pindah, pindahkan foldernya lewat File Explorer.", "  "):
        ctx.say(ui.redup(b))
    ctx.say("\n".join(ui.menu([("1", "Pilih folder", "Membuka jendela pemilih folder."), ("2", "Ketik alamat", "Tempel alamat folder."),
                              ("3", "Pakai bawaan", str(bawaan(ctx.wb_dir))), ("0", "Kembali", "Tidak ada yang berubah.")])))
    ch = ctx.ask("\nPilih nomor: ").strip()
    if ch == "1":
        jawab = pilih_lewat_jendela(ctx.root if ctx.root.is_dir() else ctx.wb_dir.parent)
        if not jawab:
            ctx.say(ui.peringatan("Tidak ada folder yang dipilih."))
            jawab = ctx.ask("Ketik alamat folder (kosong = batal): ").strip().strip('"')
    elif ch == "2":
        jawab = ctx.ask("Alamat folder (kosong = batal): ").strip().strip('"')
    elif ch == "3":
        jawab = str(bawaan(ctx.wb_dir))
    else:
        return
    if not jawab:
        ctx.say(ui.info("Dibatalkan. Lokasi tetap."))
        return
    tujuan = pakai(ctx, Path(jawab))
    ctx.say(ui.sukses(f"Proyek sekarang disimpan di {tujuan} ({len(list_projects(tujuan)) if tujuan.is_dir() else 0} proyek ditemukan)."))
