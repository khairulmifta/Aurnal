# -*- coding: utf-8 -*-
"""Gerbang sebelum unduh. Hanya studi berkeputusan Y yang diunduh. Entri R tidak pernah dibuang: statusnya tetap R
sampai Anda atau AI memberi keputusan, dan semuanya tercatat di log."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import keputusan as K
from . import screen as S
from . import ui
from .common import Ctx
from .search import load_master


def status_keputusan(project: Path) -> dict:
    """record_id -> Y/T/R, atau 'belum' jika belum ada keputusan screening."""
    keps = K.terbaru(project)
    return {r["record_id"]: keps[r["record_id"]]["keputusan"] if r["record_id"] in keps else "belum" for r in load_master(project)}


def gerbang_unduh(ctx: Ctx, project: Path) -> list:
    """Daftar record_id yang akan diunduh. Kosong = batal."""
    jml = Counter(status_keputusan(project).values())
    ctx.say(ui.bagian("Studi yang akan diunduh"))
    ctx.say(f"  {jml['Y']} lolos (Y)   {jml['R']} ragu (R)   {jml['T']} ditolak (T)   {jml['belum']} belum dinilai")
    if jml["belum"]:
        ctx.say(ui.info(f"{jml['belum']} artikel belum dinilai dan tidak ikut diunduh."))
    ikut = {"Y"}
    if jml["R"]:
        j = S._pilih(ctx, f"Bagaimana dengan {jml['R']} entri ragu?", [
            ("Unduh yang lolos saja", "Entri ragu tetap ragu."), ("Unduh yang lolos dan yang ragu", "Keputusannya diambil setelah teksnya dibaca."),
            ("Baca entri ragu dulu", "Satu per satu, lengkap dengan abstraknya."), ("Nilai entri ragu dengan AI online dulu", "Sekaligus, dengan alasan dan kutipan.")])
        if j == "0":
            return []
        rows = S._rows(project, [k for k, d in status_keputusan(project).items() if d == "R"])
        if j == "2":
            ikut = {"Y", "R"}
        elif j == "3":
            S.nilai_manual(ctx, project, rows, "gerbang_manual_r", keps=K.terbaru(project))
        elif j == "4":
            S.nilai_ai_online(ctx, project, rows, "gerbang_ai_online_r", "ragu")
    return [rid for rid, d in status_keputusan(project).items() if d in ikut]
