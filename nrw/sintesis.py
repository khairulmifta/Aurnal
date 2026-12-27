# -*- coding: utf-8 -*-
"""Tahap 8: matriks sintesis dalam satu DOCX.
Bagian 1: matriks ekstraksi data per parameter (warna = status verifikasi).
Bagian 2: risiko bias keseluruhan per studi (warna = kategori).
Sumber: 04_EXTRACTION/DATA_EKSTRAKSI/R*.json dan 04_EXTRACTION/RISIKO_BIAS/R*.json. Tidak ada jaringan."""
from __future__ import annotations

import json
from pathlib import Path

from nrw import docx_ringkas, ekstraksi, tabel_instrumen as T
from nrw import keputusan

KELUARAN = Path("05_OUTLINE") / "MATRIKS_SINTESIS.docx"
HIJAU, KUNING = "C6EFCE", "FFEB9C"
KOLOM_EKSTRAKSI = ["Studi", "Parameter", "Satuan", "Sampel (n)", "Nilai sampel", "Nilai pembanding",
                   "P", "Signifikansi", "Hasil deskriptif", "Lokasi sumber", "Status"]
_BOBOT = {"Studi": 12, "Parameter": 18, "Satuan": 6, "Sampel (n)": 13, "Nilai sampel": 8,
          "Nilai pembanding": 8, "P": 8, "Signifikansi": 9, "Hasil deskriptif": 30, "Lokasi sumber": 11, "Status": 9}
WAJIB = {"Studi", "Parameter", "Hasil deskriptif", "Lokasi sumber", "Status"}
# Status ditulis AI dalam dua bahasa; keduanya dikenali.
HIJAU_STATUS = {"verified", "terverifikasi"}
KUNING_STATUS = {"needs_check", "perlu cek", "perlu dicek"}


def _warna_status(status: str) -> str | None:
    s = status.strip().lower()
    if s in HIJAU_STATUS:
        return HIJAU
    if s in KUNING_STATUS:
        return KUNING
    return None


def _baca_ekstraksi(p: Path) -> list[dict]:
    hasil = []
    for f in keputusan.berkas_aktif(p, ekstraksi.FOLDER):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        hasil.append(d)
    return hasil


def _matriks_ekstraksi(p: Path) -> tuple[list[str], list[list[str]], dict]:
    """Baris per parameter. Kolom yang kosong di semua baris dibuang agar tabel tidak sempit."""
    penuh, status_tiap = [], []
    for d in _baca_ekstraksi(p):
        studi = str(d.get("penulis_tahun") or d.get("record_id", ""))
        for b in d.get("baris", []):
            penuh.append([studi, b.get("PARAMETER", ""), b.get("SATUAN", ""), b.get("SAMPEL_N", ""),
                          b.get("NILAI_SAMPEL", ""), b.get("NILAI_PEMBANDING", ""), b.get("P_VALUE", ""),
                          b.get("SIGNIFIKANSI", ""), b.get("HASIL_DESKRIPTIF", ""), b.get("LOKASI_SUMBER", ""),
                          str(b.get("STATUS_VERIFIKASI", ""))])
    if not penuh:
        return [], [], {}
    pakai = [j for j, k in enumerate(KOLOM_EKSTRAKSI)
             if k in WAJIB or any(str(r[j]).strip() for r in penuh)]
    headers = [KOLOM_EKSTRAKSI[j] for j in pakai]
    rows = [[r[j] for j in pakai] for r in penuh]
    j_status = pakai.index(KOLOM_EKSTRAKSI.index("Status"))
    warna = {}
    for i, r in enumerate(penuh):
        c = _warna_status(r[-1])
        if c:
            warna[(i, j_status)] = c
    return headers, rows, warna


def _matriks_rob(p: Path) -> tuple[list[list[str]], dict]:
    rows, warna = [], {}
    for d in T._baca_studi(p):
        i = len(rows)
        keseluruhan = str(d.get("penilaian_keseluruhan", "")).strip()
        rows.append([T._label_studi(d), str(d.get("alat") or ""), keseluruhan])
        c = T.warna_untuk(keseluruhan, str(d.get("alat") or ""), True)
        if c:
            warna[(i, 2)] = c
    return rows, warna


def buat(p: Path) -> dict:
    """Buat MATRIKS_SINTESIS.docx. Melempar ValueError bila tidak ada data sama sekali."""
    headers_e, rows_e, warna_e = _matriks_ekstraksi(p)
    rows_r, warna_r = _matriks_rob(p)
    if not rows_e and not rows_r:
        raise ValueError("Belum ada data ekstraksi atau penilaian risiko bias. Jalankan tahap 7 dulu.")
    bobot_e = [_BOBOT.get(h, 10) for h in headers_e]
    bagian = [
        {"judul": f"Matriks ekstraksi data ({len(rows_e)} baris)", "headers": headers_e, "bobot": bobot_e,
         "rows": rows_e, "warna": warna_e,
         "catatan": "Status: hijau = terverifikasi (sudah dicek ke teks), kuning = perlu cek. Kolom kosong di semua baris disembunyikan."},
        {"judul": f"Risiko bias keseluruhan per studi ({len(rows_r)} studi)",
         "headers": ["Studi", "Alat", "Keseluruhan"], "rows": rows_r, "warna": warna_r, "bobot": [40, 30, 30],
         "catatan": "Warna: hijau = baik (risiko bias rendah, atau kepercayaan tinggi untuk AMSTAR 2), kuning = sedang, merah = buruk."},
    ]
    out = docx_ringkas.tulis_docx_banyak(p / KELUARAN, bagian)
    return {"docx": out, "ekstraksi": len(rows_e), "risiko_bias": len(rows_r)}
