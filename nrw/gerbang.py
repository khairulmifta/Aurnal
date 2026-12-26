# -*- coding: utf-8 -*-
"""Gerbang sebelum unduh (tahap 3b -> 4).

Hanya entri berkeputusan Y yang boleh diunduh. Entri R (ragu) TIDAK dibuang permanen. Pilihan:
  1) unduh Y saja,  2) unduh Y dan R,  3) cek manual R lalu unduh Y,  4) cek AI online R lalu unduh Y
  (cek AI: berkas prompt dan jawaban; Anda menempel sendiri, tidak ada unggahan otomatis).
Entri yang belum di-screening tidak diunduh. Semua keputusan ditulis sebagai baris baru di SCREENING_LOG.jsonl.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import screen as S
from . import ui
from .common import Ctx, WorkbenchError
from .search import load_master

NAMA_AI_R = ("GERBANG_R_PROMPT_AI_ONLINE.txt", "GERBANG_R_SAMPEL_AI_ONLINE.txt", "GERBANG_R_JAWABAN_AI_ONLINE.txt")


def status_keputusan(project: Path) -> dict:
    """record_id -> Y/T/R, atau 'belum' jika belum ada keputusan screening."""
    keps = S.muat_keputusan(project)
    out = {}
    for r in load_master(project):
        rid = r.get("record_id", "")
        out[rid] = keps[rid]["keputusan"] if rid in keps else "belum"
    return out


def _entri_r(project: Path) -> list:
    st = status_keputusan(project)
    return [r for r in load_master(project) if st.get(r.get("record_id", "")) == "R" and (r.get("abstract") or r.get("title"))]


def _cek_manual_r(ctx: Ctx, project: Path, rows: list) -> None:
    ctx.say("Tombol: y = unduh, t = tidak (alasan opsional), r = tetap ragu, s = lewati, q = berhenti.")
    n = 0
    for i, r in enumerate(rows, 1):
        ctx.say(f"\n[{i}/{len(rows)}] {r.get('year','')} | {r.get('title','')}")
        ctx.say((r.get("abstract") or "(tanpa abstrak)")[:900])
        ans = ctx.ask("Keputusan [y/t/r/s/q]: ").strip().lower()
        if ans == "q":
            break
        if ans not in ("y", "t", "r"):
            continue
        d = {"y": "Y", "t": "T", "r": "R"}[ans]
        alasan = ctx.ask("Alasan singkat (boleh kosong): ").strip() if d == "T" else ""
        S.catat(ctx, project, S._entri(r["record_id"], d, "gerbang_manual_r", alasan))
        n += 1
    ctx.say(ui.sukses(f"Tersimpan {n} keputusan manual untuk entri R."))


def _cek_ai_online_r(ctx: Ctx, project: Path, rows: list) -> None:
    sampel = [(0, r) for r in rows]
    try:
        hasil = S._kalibrasi_ai_online(ctx, project, sampel, S.kriteria(ctx, project).strip(), nama=NAMA_AI_R)
    except WorkbenchError as e:
        ctx.say(ui.peringatan(str(e)) + " Entri R tetap R dan tidak akan diunduh.")
        return
    cnt = Counter(hasil.values())
    for rid, d in hasil.items():
        S.catat(ctx, project, S._entri(rid, d, "gerbang_ai_online_r", "jawaban AI online (ditempel manual)"))
    ctx.say(ui.sukses(f"Jawaban AI online tersimpan: Y={cnt['Y']} T={cnt['T']} R={cnt['R']}."))


def gerbang_unduh(ctx: Ctx, project: Path) -> list:
    """Mengembalikan daftar record_id yang akan diunduh. Entri R TIDAK pernah dibuang permanen:
    statusnya tetap R kecuali Anda memberi keputusan manual atau AI (dicatat di log)."""
    st = status_keputusan(project)
    jml = Counter(st.values())
    ctx.say("\n" + ui.judul("Gerbang sebelum unduh"))
    ctx.say(f"Y (boleh diunduh): {jml['Y']}   R (ragu): {jml['R']}   T (tidak diunduh): {jml['T']}   belum di-screening: {jml['belum']}")
    if jml["belum"]:
        ctx.say(ui.info(f"{jml['belum']} entri belum di-screening dan tidak akan diunduh. Jalankan menu Screening jika ingin memprosesnya."))
    if jml["R"]:
        ctx.say("\n".join(ui.menu([
            ("1", "Unduh Y saja (R tetap R, tidak diunduh)"),
            ("2", "Unduh Y dan R (R tetap R di catatan)"),
            ("3", "Cek manual R dulu, lalu unduh Y"),
            ("4", "Cek AI online untuk R dulu, lalu unduh Y"),
            ("", ""),
            ("0", "Batal, kembali ke menu"),
        ])))
        pilih = ctx.ask("Pilih > ").strip()
        if pilih == "0":
            return []
        rows = _entri_r(project)
        if pilih == "3":
            _cek_manual_r(ctx, project, rows)
        elif pilih == "4":
            _cek_ai_online_r(ctx, project, rows)
        elif pilih not in ("1", "2"):
            ctx.say(ui.peringatan("Pilihan tidak dikenal. Dibatalkan."))
            return []
        st = status_keputusan(project)
        if pilih == "2":
            boleh = [rid for rid, d in st.items() if d in ("Y", "R")]
        else:
            boleh = [rid for rid, d in st.items() if d == "Y"]
    else:
        boleh = [rid for rid, d in st.items() if d == "Y"]
    ctx.say(ui.info(f"Akan diunduh: {len(boleh)} entri."))
    return boleh
