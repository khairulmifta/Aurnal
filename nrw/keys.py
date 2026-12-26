# -*- coding: utf-8 -*-
"""Pengaturan kunci dan email lewat cmd. Nilai disimpan sebagai VARIABEL LINGKUNGAN Windows (setx, tingkat pengguna),
bukan di kode atau berkas proyek. Nilai tidak pernah dicetak utuh dan tidak masuk log (log hanya mencatat nama)."""
from __future__ import annotations

import getpass
import os
import subprocess
import sys

from .common import Ctx

KUNCI = {
    "SEMANTIC_SCHOLAR_API_KEY": "Kunci API Semantic Scholar (opsional; mempercepat dan mengurangi 429)",
    "NRW_CONTACT_EMAIL": "Email kontak untuk OpenAlex dan Crossref (hanya dipakai di header permintaan)",
}


def _maskers(nilai: str) -> str:
    if not nilai:
        return "belum diisi"
    return "terisi (…" + nilai[-4:] + ")" if len(nilai) > 8 else "terisi"


def status() -> dict:
    return {nama: os.environ.get(nama, "") for nama in KUNCI}


def _simpan(ctx: Ctx, nama: str, nilai: str) -> None:
    if sys.platform.startswith("win"):
        if ctx.dry_run:
            ctx.say(f"[DRY-RUN] akan menyimpan {nama} ke variabel lingkungan pengguna (setx).")
        else:
            hasil = subprocess.run(["setx", nama, nilai], capture_output=True, text=True)
            if hasil.returncode != 0:
                raise RuntimeError(f"setx gagal untuk {nama} (kode {hasil.returncode}).")
    os.environ[nama] = nilai
    ctx.log("kunci_disimpan", nama=nama)  # hanya nama, tidak pernah nilainya


def _hapus(ctx: Ctx, nama: str) -> None:
    if sys.platform.startswith("win") and not ctx.dry_run:
        subprocess.run(["reg", "delete", r"HKCU\Environment", "/v", nama, "/f"], capture_output=True, text=True)
    os.environ.pop(nama, None)
    ctx.log("kunci_dihapus", nama=nama)


def run(ctx: Ctx) -> None:
    while True:
        st = status()
        ctx.say("\n=== Pengaturan kunci dan email ===")
        ctx.say(f"  Semantic Scholar : {_maskers(st['SEMANTIC_SCHOLAR_API_KEY'])}")
        ctx.say(f"  Email kontak     : {st['NRW_CONTACT_EMAIL'] or 'belum diisi'}")
        ctx.say("  [1] Masukkan / ganti kunci Semantic Scholar (tidak tampak saat diketik)")
        ctx.say("  [2] Masukkan / ganti email kontak")
        ctx.say("  [3] Hapus kunci Semantic Scholar")
        ctx.say("  [4] Hapus email kontak")
        ctx.say("  [0] Kembali")
        ch = ctx.ask("Pilihan: ").strip()
        if ch == "0" or ch == "":
            return
        if ch == "1":
            nilai = getpass.getpass("Tempel kunci lalu Enter (tidak tampak): ").strip()
            if len(nilai) < 10 or " " in nilai:
                ctx.say("Kunci tidak valid (terlalu pendek atau mengandung spasi). Tidak disimpan.")
                continue
            _simpan(ctx, "SEMANTIC_SCHOLAR_API_KEY", nilai)
            ctx.say("Kunci Semantic Scholar disimpan. Berlaku untuk proses baru (tutup lalu buka lagi Aurnal).")
        elif ch == "2":
            email = ctx.ask("Email kontak: ").strip()
            if "@" not in email or "." not in email.split("@")[-1]:
                ctx.say("Format email tidak valid. Tidak disimpan.")
                continue
            _simpan(ctx, "NRW_CONTACT_EMAIL", email)
            ctx.say("Email kontak disimpan.")
        elif ch == "3":
            _hapus(ctx, "SEMANTIC_SCHOLAR_API_KEY")
            ctx.say("Kunci Semantic Scholar dihapus.")
        elif ch == "4":
            _hapus(ctx, "NRW_CONTACT_EMAIL")
            ctx.say("Email kontak dihapus.")
        else:
            ctx.say("Pilihan tidak dikenal.")
