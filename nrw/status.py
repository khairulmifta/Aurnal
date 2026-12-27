"""Ringkasan keadaan proyek untuk halaman utama, dan langkah berikutnya yang disarankan. Hanya membaca berkas."""
from __future__ import annotations

import re
from pathlib import Path

from nrw.search import load_master
from nrw import access, berkas, ekstraksi, narasi, prisma, rob, ui

_ID = re.compile(r"R[0-9A-F]{8}")


def _ribuan(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def data(p: Path) -> dict:
    log = rob.muat_log_terbaru(p)
    hitung = {k: sum(1 for v in log.values() if v["keputusan"] == k) for k in ("Y", "R", "T")}
    y = {k for k, v in log.items() if v["keputusan"] == "Y"}
    teks = {m for f in (p / rob.TEKS_DIR).glob("*.txt") for m in _ID.findall(f.name)} & y
    pdf = (set(berkas.indeks_pdf(p)) & y) | teks
    buntu = {k for k, v in access.baca_status(p).items() if v.get("kode") in access.AKHIR} & (y - pdf)
    rob_ok = set()
    for rid in teks:
        d = rob.muat_studi_json(p, rid)
        if d and d.get("domain") and not rob.pertanyaan_kurang(d):
            rob_ok.add(rid)
    tema, draf = narasi.muat_tema(p), narasi.muat_draf(p)
    naskah = berkas.naskah_terbaru(p)
    belum = sum(1 for r in load_master(p) if r["record_id"] not in log)
    arsip = sorted((p / "12_ARSIP").glob("*/ARSIP_MANIFEST.csv")) if (p / "12_ARSIP").exists() else []
    return {"query": (p / "02_LITERATURE_MAP" / "KEYWORDS_AND_QUERY_PLAN.md").exists(), "master": (p / rob.MASTER).exists(), "disaring": len(log), "belum": belum, **hitung, "pdf": len(pdf), "buntu": len(buntu), "prisma": (p / prisma.FOLDER / "PRISMA_2020_ID.docx").exists(),
            "teks": len(teks), "rob": len(rob_ok), "ekstraksi": sum(1 for r in teks if (p / ekstraksi.FOLDER / f"{r}.json").exists()),
            "kosong": len(ekstraksi.tanpa_data(p)), "basi": narasi.tema_basi(p), "tema": len(tema), "draf": sum(1 for t in tema if draf.get(t["judul"])), "naskah": naskah.name if naskah else "",
            "arsip": arsip[-1].parent.name if arsip else ""}


def baris(d: dict) -> list[tuple[str, str, str, str]]:
    """[(tahap, nama, keadaan, keterangan)]. keadaan: selesai | berjalan | belum."""
    def k(n: int, dari: int) -> str:
        return "belum" if not n else "selesai" if n >= dari else "berjalan"
    return [
        ("2", "Query", "selesai" if d["query"] else "belum", "tersusun" if d["query"] else "belum dibuat"),
        ("3", "Pencarian, screening", "belum" if not d["disaring"] else "berjalan" if d["R"] or d["belum"] else "selesai",
         f"{_ribuan(d['Y'])} dipakai, {_ribuan(d['R'])} menunggu tinjauan, {_ribuan(d['T'])} ditolak" + (f", {_ribuan(d['belum'])} belum dinilai" if d["belum"] else "")
         if d["disaring"] else "belum disaring" if d["master"] else "belum dicari"),
        ("4", "Unduh PDF", k(d["pdf"], d["Y"] - d["buntu"]), f"{d['pdf']} dari {d['Y']} studi" + (f", {d['buntu']} tidak tersedia" if d["buntu"] else "")),
        ("5", "Baca teks PDF", k(d["teks"], d["pdf"]), f"{d['teks']} dari {d['pdf']} PDF"),
        ("7", "Ekstraksi data", k(d["ekstraksi"], d["teks"]), f"{d['ekstraksi']} dari {d['teks']} studi yang teksnya terbaca" + (f", {d['kosong']} tanpa data hasil" if d.get("kosong") else "")),
        ("7", "Risiko bias", k(d["rob"], d["teks"]), f"{d['rob']} dari {d['teks']} studi yang teksnya terbaca"),
        ("9", "Tema dan draf", k(d["draf"], max(1, d["tema"])), (f"{d['tema']} tema, {d['draf']} punya draf" if d["tema"] else "belum ada") + (", perlu diperbarui" if d.get("basi") else "")),
        ("11", "Naskah", "selesai" if d["naskah"] else "belum", d["naskah"] or "belum diekspor"),
        ("12", "Arsip", "selesai" if d["arsip"] else "belum", d["arsip"] or "belum ada"),
    ]


def langkah_berikut(d: dict) -> tuple[str, str]:
    """(perintah, alasan) yang paling masuk akal sekarang, mengikuti urutan tahap."""
    if not d["query"]:
        return "keywords", "Kata kunci belum disusun."
    if not d["master"]:
        return "search", "Literatur belum dicari."
    if not d["Y"] or d["belum"] or d["R"]:
        return "screen", (f"{_ribuan(d['belum'])} hasil belum dinilai." if d["belum"] else f"{_ribuan(d['R'])} hasil masih ragu dan perlu Anda putuskan." if d["R"] else "Belum ada studi yang lolos screening.")
    kurang_pdf = d["Y"] - d["pdf"] - d["buntu"]
    if not d["pdf"]:
        return "download", f"{d['Y']} studi lolos, tetapi belum ada PDF-nya."
    if d["teks"] < d["pdf"]:
        return "extract", f"{d['pdf'] - d['teks']} PDF belum dibaca teksnya."
    if kurang_pdf > 0 and not d["ekstraksi"]:
        return "manual", f"{kurang_pdf} studi belum punya PDF. Ambil lewat browser, atau isi alasannya bila tidak tersedia."
    if d["ekstraksi"] < d["teks"]:
        return "extract-data", f"{d['teks'] - d['ekstraksi']} studi belum diekstrak."
    if d["rob"] < d["teks"]:
        return "rob", f"{d['teks'] - d['rob']} studi belum dinilai risiko biasnya."
    if d["basi"]:
        return "lanjut", "Studi berubah sejak naskah ditulis: " + "; ".join(d["basi"]) + "."
    if not d["tema"] or d["draf"] < d["tema"]:
        return "naskah", "Data lengkap. Tinggal tema dan draf."
    if not d["naskah"]:
        return "ekspor-naskah", "Semua tema sudah punya draf."
    if kurang_pdf > 0:
        return "manual", f"{kurang_pdf} studi yang lolos belum punya PDF, jadi naskahnya belum lengkap."
    if not d["arsip"]:
        return "citation-check", "Naskah sudah ada. Setelah Anda sunting, periksa sitasinya."
    return "arsip", "Arsipkan lagi bila naskah berubah."


def panel(p: Path, d: dict) -> str:
    nama = {"selesai": "selesai", "berjalan": "berjalan", "belum": "belum"}
    b = [ui.bagian("Tahapan proyek")]
    for tahap, judul, keadaan, ket in baris(d):
        b.append(f"  {ui.titik(keadaan)} {ui.redup(f'{tahap:>4}')}  {judul:<22}{ui.warnai(f'{nama[keadaan]:<10}', {'selesai': 'hijau', 'berjalan': 'kuning'}.get(keadaan, 'abu'))}{ui.redup(ket)}")
    return "\n".join(b)
