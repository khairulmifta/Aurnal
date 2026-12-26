"""Ringkasan keadaan proyek untuk halaman utama, dan langkah berikutnya yang disarankan. Hanya membaca berkas."""
from __future__ import annotations

import re
from pathlib import Path

from nrw import ekstraksi, narasi, rob, ui

_ID = re.compile(r"R[0-9A-F]{8}")


def _ribuan(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def data(p: Path) -> dict:
    log = rob.muat_log_terbaru(p)
    hitung = {k: sum(1 for v in log.values() if v["keputusan"] == k) for k in ("Y", "R", "T")}
    y = {k for k, v in log.items() if v["keputusan"] == "Y"}
    teks = {m for f in (p / rob.TEKS_DIR).glob("*.txt") for m in _ID.findall(f.name)} & y
    rob_ok = set()
    for rid in teks:
        d = rob.muat_studi_json(p, rid)
        if d and d.get("domain") and not rob.pertanyaan_kurang(d):
            rob_ok.add(rid)
    tema, draf = narasi.muat_tema(p), narasi.muat_draf(p)
    naskah = sorted((p / narasi.FOLDER).glob("NASKAH_VANCOUVER*.docx"), key=lambda f: f.stat().st_mtime)
    arsip = sorted((p / "12_ARSIP").glob("*/ARSIP_MANIFEST.csv")) if (p / "12_ARSIP").exists() else []
    return {"query": (p / "02_LITERATURE_MAP" / "KEYWORDS_AND_QUERY_PLAN.md").exists(), "master": (p / rob.MASTER).exists(), "disaring": len(log), **hitung,
            "teks": len(teks), "rob": len(rob_ok), "ekstraksi": sum(1 for r in teks if (p / ekstraksi.FOLDER / f"{r}.json").exists()),
            "tema": len(tema), "draf": sum(1 for t in tema if draf.get(t["judul"])), "naskah": naskah[-1].name if naskah else "",
            "arsip": arsip[-1].parent.name if arsip else ""}


def baris(d: dict) -> list[tuple[str, str, str, str]]:
    """[(tahap, nama, keadaan, keterangan)]. keadaan: selesai | berjalan | belum."""
    def k(n: int, dari: int) -> str:
        return "belum" if not n else "selesai" if n >= dari else "berjalan"
    return [
        ("2", "Query", "selesai" if d["query"] else "belum", "tersusun" if d["query"] else "belum dibuat"),
        ("3", "Pencarian, screening", "belum" if not d["disaring"] else "berjalan" if d["R"] else "selesai",
         f"{_ribuan(d['Y'])} dipakai, {_ribuan(d['R'])} menunggu tinjauan, {_ribuan(d['T'])} ditolak" if d["disaring"] else "belum disaring" if d["master"] else "belum dicari"),
        ("4-5", "PDF dan teks", k(d["teks"], d["Y"]), f"{d['teks']} dari {d['Y']} studi"),
        ("7", "Risiko bias", k(d["rob"], d["teks"]), f"{d['rob']} dari {d['teks']} studi yang punya PDF"),
        ("7", "Ekstraksi data", k(d["ekstraksi"], d["teks"]), f"{d['ekstraksi']} dari {d['teks']} studi yang punya PDF"),
        ("9", "Tema dan draf", k(d["draf"], max(1, d["tema"])), f"{d['tema']} tema, {d['draf']} punya draf" if d["tema"] else "belum ada"),
        ("11", "Naskah", "selesai" if d["naskah"] else "belum", d["naskah"] or "belum diekspor"),
        ("12", "Arsip", "selesai" if d["arsip"] else "belum", d["arsip"] or "belum ada"),
    ]


def langkah_berikut(d: dict) -> tuple[str, str]:
    """(perintah, alasan) yang paling masuk akal sekarang."""
    if not d["query"]:
        return "keywords", "Kata kunci belum disusun."
    if not d["master"]:
        return "search", "Literatur belum dicari."
    if not d["Y"]:
        return "screen", "Belum ada studi yang lolos screening."
    if not d["teks"]:
        return "download", f"{d['Y']} studi lolos, tetapi belum ada PDF-nya."
    kurang = [f"{d['teks'] - d[k]} studi belum {arti}" for k, arti in (("rob", "dinilai"), ("ekstraksi", "diekstrak")) if d[k] < d["teks"]]
    if kurang:
        return "otomasi", ", ".join(kurang) + "."
    if not d["tema"] or d["draf"] < d["tema"] or not d["naskah"]:
        return "otomasi", "Data lengkap. Tinggal tema, draf, dan naskah."
    if d["Y"] > d["teks"]:
        return "manual", f"{d['Y'] - d['teks']} studi yang lolos belum punya PDF, jadi naskahnya belum lengkap."
    if not d["arsip"]:
        return "citation-check", "Naskah sudah ada. Setelah Anda sunting, periksa sitasinya."
    return "arsip", "Arsipkan lagi bila naskah berubah."


def panel(p: Path, d: dict) -> str:
    nama = {"selesai": "selesai", "berjalan": "berjalan", "belum": "belum"}
    b = [ui.bagian("Tahapan proyek")]
    for tahap, judul, keadaan, ket in baris(d):
        b.append(f"  {ui.titik(keadaan)} {ui.redup(f'{tahap:>4}')}  {judul:<22}{ui.warnai(f'{nama[keadaan]:<10}', {'selesai': 'hijau', 'berjalan': 'kuning'}.get(keadaan, 'abu'))}{ui.redup(ket)}")
    if d["Y"] > d["teks"] and d["teks"]:
        b.append(ui.redup(f"         {d['Y'] - d['teks']} studi yang lolos belum punya PDF, jadi belum ikut dianalisis."))
    return "\n".join(b)
