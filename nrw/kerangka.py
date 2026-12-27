# -*- coding: utf-8 -*-
"""Tahap 9: kerangka naskah menurut jenis tinjauannya. Tinjauan sistematis dan cakupan memakai susunan PRISMA 2020 (ada bagian HASIL),
tinjauan naratif memakai Pendahuluan, Metode, Pembahasan, Kesimpulan.
Bagian yang belum ada isinya diberi penanda [BELUM DITULIS]. Tabel memakai data ekstraksi yang sudah ada.
Sumber: 04_EXTRACTION/DATA_EKSTRAKSI/R*.json. Tidak ada jaringan."""
from __future__ import annotations

import json
from pathlib import Path

from nrw import docx_ringkas, ekstraksi, keputusan
from nrw.common import JENIS, jenis_review

KELUARAN = Path("09_NASKAH") / "KERANGKA_NASKAH.docx"
BELUM = "[BELUM DITULIS]"

SUB_METODE = ["Jenis Tinjauan dan Cakupan", "Penelusuran Literatur", "Seleksi dan Ekstraksi", "Sintesis dan Penyajian Data"]
SUB_METODE_PRISMA = ["Protokol dan Registrasi", "Kriteria Kelayakan", "Sumber Informasi dan Strategi Pencarian", "Proses Seleksi", "Ekstraksi Data", "Penilaian Risiko Bias", "Metode Sintesis"]
SUB_HASIL = ["Seleksi Studi", "Karakteristik Studi", "Risiko Bias", "Hasil Sintesis"]
SUB_PEMBAHASAN_AKHIR = ["Sintesis Terapeutik", "Keterbatasan", "Arah Penelitian Selanjutnya"]
HEADERS_TABEL = ["Penulis, tahun", "Model studi", "Sampel (n)", "Intervensi (dosis, durasi)",
                 "Pembanding", "Parameter uji (satuan)", "Hasil (Sampel vs Pembanding)"]


def _muat_ekstraksi(p: Path) -> list[dict]:
    hasil = []
    for f in keputusan.berkas_aktif(p, ekstraksi.FOLDER):
        try:
            hasil.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return hasil


def _hasil(b: dict) -> str:
    a, c = str(b.get("NILAI_SAMPEL", "")).strip(), str(b.get("NILAI_PEMBANDING", "")).strip()
    pv = str(b.get("P_VALUE", "")).strip()
    if a or c:
        teks = f"{a or '-'} vs {c or '-'}"
        return f"{teks} ({pv})" if pv else teks
    if str(b.get("HASIL_DESKRIPTIF", "")).strip():
        return str(b["HASIL_DESKRIPTIF"]).strip()
    return pv or "NR"


def _baris_tabel(d: dict) -> list[list[str]]:
    rows = []
    for b in d.get("baris", []):
        intervensi = " ".join(x for x in [str(b.get("INTERVENSI", "")).strip(), str(b.get("DOSIS_DURASI", "")).strip()] if x)
        parameter = " ".join(x for x in [str(b.get("PARAMETER", "")).strip(), str(b.get("SATUAN", "")).strip()] if x)
        rows.append([
            str(d.get("penulis_tahun", "")),
            str(b.get("MODEL_STUDI", "")) or "NR",
            str(b.get("SAMPEL_N", "")) or "NR",
            intervensi or "NR",
            str(b.get("PEMBANDING", "")) or "NR",
            parameter or "NR",
            _hasil(b),
        ])
    return rows


def _kalimat_seleksi(p: Path) -> str:
    """Angka seleksi dari log, supaya bagian Hasil sama dengan diagram PRISMA."""
    from nrw import prisma
    d = prisma.data(p)
    if not d["unik"]:
        return BELUM
    return (f"Angka dari log Aurnal: {d['teridentifikasi']} rekaman teridentifikasi, {d['duplikat']} duplikat dihapus, {d['disaring']} disaring, "
            f"{d['dicari']} laporan dicari, {d['diikutkan']} studi diikutkan. Lihat 02_LITERATURE_MAP/PRISMA. {BELUM}")


def buat(p: Path) -> dict:
    jenis = jenis_review(p)
    prisma_ = jenis != "naratif"
    bab_data = "HASIL" if prisma_ else "PEMBAHASAN"
    data = _muat_ekstraksi(p)
    bagian = []
    def teks(judul, catatan=BELUM):
        bagian.append({"judul": judul, "headers": ["Keterangan"], "rows": [[catatan]], "catatan": ""})

    bagian.append({"judul": "Judul: [BELUM DITULIS]", "headers": ["Bagian naskah"], "rows": [[f"Jenis: {JENIS[jenis][0]}. Sebutkan jenisnya di judul."], ["Abstract dan Abstrak [BELUM DITULIS]; kata kunci [BELUM DITULIS]"]], "catatan": ""})
    teks("PENDAHULUAN")
    teks("METODE: " + "; ".join(SUB_METODE_PRISMA if prisma_ else SUB_METODE), "Isi tiap sub-bagian metode [BELUM DITULIS]. Cakupan, basis data, kriteria inklusi, dan proses ekstraksi harus sesuai dengan yang benar-benar dilakukan.")
    if prisma_:
        teks("HASIL: " + "; ".join(SUB_HASIL), _kalimat_seleksi(p))
    if data:
        baris = [r for d in data for r in _baris_tabel(d)]
        bagian.append({"judul": f"{bab_data}: Tabel 1. Hasil ekstraksi sementara ({len(data)} studi, {len(baris)} baris)",
                       "headers": HEADERS_TABEL, "rows": baris,
                       "catatan": "Tabel sementara. Setelah semua studi selesai, kelompokkan per tema dan beri judul tema pada tiap tabel. NR = tidak dilaporkan."})
    else:
        teks(f"{bab_data}: Tabel 1 (ekstraksi) [BELUM ADA DATA]")
    teks("PEMBAHASAN: tema per tema [BELUM DITULIS]", "Susun tema setelah ekstraksi lengkap. Tiap tema: jabarkan temuan, bandingkan antar-studi, dan rujuk tabel yang sesuai.")
    teks("PEMBAHASAN: " + "; ".join(SUB_PEMBAHASAN_AKHIR), "Isi sub-bagian ini [BELUM DITULIS].")
    teks("KESIMPULAN")
    daftar = [f"{d.get('penulis_tahun', '')} ({d.get('record_id', '')})" for d in data]
    bagian.append({"judul": "DAFTAR PUSTAKA (sementara, dari studi yang sudah diekstrak)",
                   "headers": ["Studi"], "rows": [[x] for x in daftar] or [["[BELUM ADA]"]],
                   "catatan": "Format sitasi dan daftar pustaka final [BELUM DITULIS]. Periksa setiap sitasi di tahap 10."})
    out = docx_ringkas.tulis_docx_banyak(docx_ringkas.versi_baru(p / KELUARAN), bagian)
    return {"docx": out, "studi": len(data), "baris": sum(len(d.get("baris", [])) for d in data)}
