# -*- coding: utf-8 -*-
"""Ekstraksi hasil studi ke tabel F26b (format panjang: satu baris per hasil).

Aturan:
  - Hanya studi Y dengan teks.
  - Angka disalin persis dari teks; program mengecek setiap angka ke teks sumber.
  - Angka yang tidak ditemukan di teks -> STATUS 'needs_check' (tidak pernah diubah otomatis).
  - Nilai STATUS memakai kosakata validator F26b: 'verified' / 'needs_check'.
  - Tabel dibangun dari hasil yang tersimpan SEBELUM validasi.
Mode: B (AI lokal Ollama), C (AI online, batch lewat file), D (manual).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from argparse import Namespace
from pathlib import Path

from nrw import keputusan, rob, tables, ui

KOLOM = ["TABLE_ID", "ROW_ID", "STUDY_ID", "PENULIS_TAHUN", "MODEL_STUDI", "SAMPEL_N", "INTERVENSI", "DOSIS_DURASI",
         "PEMBANDING", "PARAMETER", "SATUAN", "NILAI_SAMPEL", "NILAI_PEMBANDING", "P_VALUE", "SIGNIFIKANSI",
         "RESULT_TYPE", "HASIL_DESKRIPTIF", "LOKASI_SUMBER", "STATUS_VERIFIKASI", "CATATAN_TABEL"]
ISIAN = ["MODEL_STUDI", "SAMPEL_N", "INTERVENSI", "DOSIS_DURASI", "PEMBANDING", "PARAMETER", "SATUAN",
         "NILAI_SAMPEL", "NILAI_PEMBANDING", "P_VALUE", "SIGNIFIKANSI", "RESULT_TYPE", "HASIL_DESKRIPTIF", "LOKASI_SUMBER"]
ISIAN_AI = ISIAN + ["KUTIPAN"]                             # KUTIPAN disimpan di JSON sebagai bukti, tidak masuk tabel F26b
NUMERIK = ["SAMPEL_N", "NILAI_SAMPEL", "NILAI_PEMBANDING", "P_VALUE"]
ST_OK, ST_CEK = "verified", "needs_check"
FOLDER = Path("04_EXTRACTION") / "DATA_EKSTRAKSI"
TABEL = Path("05_OUTLINE") / "TABEL_EKSTRAKSI_OTOMATIS.csv"
BATAS_BATCH = 120_000   # karakter per prompt batch untuk AI online; bisa diubah
SISTEM = ("Anda mengekstrak hasil penelitian dari teks. Hanya tulis hasil yang tertulis eksplisit di teks. "
          "Salin angka persis seperti tertulis (termasuk koma, titik, <, >). Jangan menghitung, menebak, atau mengarang. "
          "Baca teksnya dan isi setiap baris sendiri; jangan memakai skrip atau pencarian pola. "
          "Jika tidak ada hasil, kembalikan daftar kosong.")
FORMAT_SATU = 'Keluarkan hanya JSON: {"baris": [ {...}, ... ]}.'
FORMAT_BATCH = ('Keluarkan hanya satu objek JSON. Kuncinya adalah record_id tiap studi (misalnya "R0000001"), '
                'nilainya {"baris": [ {...}, ... ]}. Sertakan SEMUA studi yang diberikan, walau hasilnya kosong.')
ATURAN_KOLOM = ('Satu baris = satu parameter, satu kelompok perlakuan, satu pembanding. '
                'INTERVENSI: bahan yang diberikan, bukan judul artikel. '
                'PEMBANDING: kelompok kontrol atau pembanding, misalnya "klorheksidin 0,2%" atau "kontrol negatif", bukan potongan kalimat. '
                'PARAMETER: yang diukur, misalnya "zona hambat S. mutans". SATUAN: satuannya saja, misalnya "mm". '
                'RESULT_TYPE: tulis "numeric" bila NILAI_SAMPEL berisi angka, selain itu "descriptive". '
                'SIGNIFIKANSI: "signifikan", "tidak signifikan", atau "NR". '
                'SAMPEL_N: deskripsi sampel lalu jumlah dalam kurung, contoh "tikus Wistar (6)" atau "S. mutans, ulangan (3)". '
                'MODEL_STUDI, SAMPEL_N, INTERVENSI, DOSIS_DURASI, PEMBANDING: tulis "NR" bila teks memang tidak melaporkannya. '
                'P_VALUE: hanya nilainya, contoh "<0,05", "=0,032", atau "=6,87x10^-18" (pangkat ditulis dengan ^). Cari di seluruh teks, termasuk tabel, keterangan tabel, dan bagian "Kalimat yang memuat nilai p" di akhir bahan; satu nilai p boleh dipakai untuk beberapa baris bila memang berlaku untuk semuanya. '
                'KUTIPAN: kalimat atau baris tabel persis dari teks yang memuat angkanya, paling banyak 40 kata. '
                'HASIL_DESKRIPTIF: satu kalimat ringkas dengan kata Anda sendiri. '
                'Hanya luaran penelitian ini, bukan angka dari pustaka lain, dan paling banyak 40 baris. Kolom lain yang tidak ada di teks dikosongkan.\n')
MAKS_BARIS = 80
WAJIB_NR = ["MODEL_STUDI", "SAMPEL_N", "INTERVENSI", "DOSIS_DURASI", "PEMBANDING", "HASIL_DESKRIPTIF"]
PENANDA_PROMPT = ("TEKS STUDI:", "=== STUDI ")


# ------------------------------------------------------------ pengecekan angka
def varian(nilai: str) -> list[str]:
    n = re.sub(r"^[<>=≤≥]\s*", "", (nilai or "").strip())
    if not n:
        return []
    return list({n, n.replace(",", "."), n.replace(".", ","), n.replace(" ", "")})


def _pola_longgar(nilai: str) -> str:
    """Pola yang menerima beda spasi dan koma/titik desimal: 'p<0,05' cocok dengan 'p < 0.05'. Angkanya harus sama persis."""
    bagian = re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+|[^\w\s]", nilai or "")
    return r"\s*".join(re.sub(r"\\?[.,]", "[.,]", re.escape(b)) if b[0].isdigit() else re.escape(b) for b in bagian)


def ada_di_teks(nilai: str, teks: str) -> bool:
    """Angka utuh harus ada di teks. '12' tidak dianggap ada bila teks hanya memuat '12,5' atau '120'."""
    bersih = re.sub(r"\s+", " ", teks)
    akhir = r"(?!\d|[.,]\d)"
    if any(re.search(r"(?<![\d.,])" + re.escape(v) + akhir, bersih) for v in varian(nilai)):
        return True
    pola = _pola_longgar(nilai)
    return bool(pola) and bool(re.search(r"(?<![\w.,])" + pola + akhir, bersih, re.I))


def status_baku(status: str) -> str:
    """Hasil sesi lama memakai 'terverifikasi'/'perlu cek'; validator F26b memakai 'verified'/'needs_check'."""
    s = (status or "").strip().lower()
    return {"terverifikasi": ST_OK, "perlu cek": ST_CEK, "perlu dicek": ST_CEK}.get(s, s)


def angka_dalam(nilai: str) -> list[str]:
    """Semua angka utuh di dalam isian: '46,7 ± 2,1' -> ['46,7', '2,1']."""
    return re.findall(r"\d+(?:[.,]\d+)*", nilai or "")


def nilai_ada(kolom: str, nilai: str, teks: str) -> bool:
    """Isian dianggap ada bila tertulis persis, atau bila setiap angkanya ada di teks.
    SAMPEL_N berformat 'deskripsi (n)': yang dicek hanya angka dalam kurung terakhir, mis. '(6 per group)' atau '(13,327)'."""
    if kolom == "SAMPEL_N":
        kurung = re.search(r"\(([^()]*)\)\s*$", nilai)
        if kurung:
            return all(ada_di_teks(a, teks) for a in angka_dalam(kurung.group(1)))
    if ada_di_teks(nilai, teks):
        return True
    angka = angka_dalam(nilai)
    return len(angka) > 1 and all(ada_di_teks(a, teks) for a in angka)


def verifikasi(baris: dict, teks: str, manual: bool = False) -> tuple[str, str]:
    """(status, catatan). ST_OK hanya bila semua angka ada di teks, lokasinya jelas, dan kutipannya memuat angka hasilnya.
    Angka yang ada di teks saja belum cukup, karena bisa dipasangkan dengan parameter yang salah. manual = diisi pengguna sendiri."""
    catatan = []
    kut = (baris.get("KUTIPAN") or "").strip()
    if kut.upper().startswith("[GRAFIK"):
        return "graph_estimate", "dibaca dari grafik, nilai perkiraan; cek ke PDF"
    if kut.upper().startswith("[GAMBAR"):
        return ST_CEK, "dibaca dari tabel berbentuk gambar; cek ke PDF"
    if not manual:
        if not kut:
            catatan.append("tanpa kutipan sumber")
        elif not rob.kutipan_ada(kut, teks) and not all(ada_di_teks(a, teks) for a in angka_dalam(kut) or ["-"]):
            catatan.append("kutipan tidak ditemukan di teks")
        else:
            luar = [a for k in ("NILAI_SAMPEL", "P_VALUE") for a in angka_dalam(baris.get(k) or "") if (baris.get(k) or "").upper() != "NR" and not ada_di_teks(a, kut)]
            if luar:
                catatan.append(f"angka {', '.join(luar[:3])} tidak ada di kutipannya")
    for k in NUMERIK:
        nilai = (baris.get(k) or "").strip()
        if nilai and nilai.upper() not in ("NR", "NA") and not nilai_ada(k, nilai, teks):
            catatan.append(f"{k}='{nilai}' tidak ditemukan di teks")
    if not (baris.get("LOKASI_SUMBER") or "").strip():
        catatan.append("lokasi sumber kosong")
    if not any(re.search(r"\d", baris.get(k) or "") for k in NUMERIK):
        catatan.append("tidak ada angka")
    return (ST_CEK if catatan else ST_OK), "; ".join(catatan)


def verifikasi_ulang(p: Path) -> int:
    """Cek ulang angka hasil AI yang tersimpan dengan aturan terbaru. Isi tidak diubah, hanya status dan catatannya.
    Kembalikan jumlah baris yang statusnya berubah. Data manual (D) tidak disentuh."""
    berubah = 0
    for f in sorted((p / FOLDER).glob("R*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        teks = "" if str(d.get("sumber", "")).startswith("D") else rob.cari_teks(p, f.stem)[0]
        if not teks:
            continue
        n = 0
        for b in d.get("baris", []):
            status, catatan = verifikasi(b, teks)
            if (status, catatan) != (status_baku(b.get("STATUS_VERIFIKASI", "")), b.get("CATATAN_TABEL", "")):
                b.update({"STATUS_VERIFIKASI": status, "CATATAN_TABEL": catatan})
                n += 1
        if n:
            _cadangkan(p, f.stem)
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            berubah += n
    return berubah


# ------------------------------------------------------------ prompt & parsing
def _bagian_teks(teks: str) -> str:
    teks = rob.tanpa_pustaka(teks)
    potong = len(teks) > rob.MAKS_TEKS
    return teks[:rob.MAKS_TEKS] + ("\n[TEKS DIPOTONG]" if potong else "")


def bangun_prompt(meta: dict, teks: str) -> tuple[str, bool]:
    kunci = ", ".join(ISIAN_AI)
    prompt = (f"Studi: {meta.get('penulis_tahun', '')}\nJudul: {meta.get('judul', '')}\n\n"
              f"Setiap baris memuat kunci: {kunci}.\n{ATURAN_KOLOM}"
              "LOKASI_SUMBER: halaman, nomor tabel, atau nomor gambar tempat angka tertulis.\n"
              f"{FORMAT_SATU}\n\nTEKS STUDI:\n{_bagian_teks(teks)}\n{bagian_nilai_p(teks)}")
    return prompt, "[TEKS DIPOTONG]" in prompt


def bangun_batch(bagian: list[tuple[str, dict, str]]) -> str:
    """bagian: [(rid, meta, teks)]. Satu teks prompt berisi banyak studi."""
    kunci = ", ".join(ISIAN_AI)
    isi = [f"{SISTEM}\n\nSetiap baris memuat kunci: {kunci}.\n{ATURAN_KOLOM}"
           f"LOKASI_SUMBER: halaman, nomor tabel, atau nomor gambar tempat angka tertulis.\n{FORMAT_BATCH}\n"]
    for rid, meta, teks in bagian:
        isi.append(f"\n=== STUDI {rid} | {meta.get('penulis_tahun', '')} ===\nJudul: {meta.get('judul', '')}\n"
                   f"TEKS STUDI:\n{_bagian_teks(teks)}\n{bagian_nilai_p(teks)}\n=== AKHIR STUDI {rid} ===")
    return "\n".join(isi)


def bagi_batch(ada_teks: list[tuple[str, dict, str]]) -> list[list[tuple[str, dict, str]]]:
    """Bagi studi ke beberapa batch agar tiap prompt tidak melebihi BATAS_BATCH karakter."""
    grup, sisa, ukuran = [], [], 0
    for item in ada_teks:
        panjang = len(_bagian_teks(item[2]))
        if grup and ukuran + panjang > BATAS_BATCH:
            sisa.append(grup)
            grup, ukuran = [], 0
        grup.append(item)
        ukuran += panjang
    if grup:
        sisa.append(grup)
    return sisa


def dari_json(raw: str, teks: str, meta: dict) -> list[dict]:
    d = rob.ekstrak_json(raw)
    if d is None or not isinstance(d.get("baris"), list):
        raise ValueError("Jawaban tidak berisi JSON dengan kunci 'baris'.")
    hasil = []
    for b in d["baris"]:
        if not isinstance(b, dict):
            continue
        row = {k: str(b.get(k, "") or "").strip() for k in ISIAN_AI}
        status, catatan = verifikasi(row, teks)
        row.update({"STATUS_VERIFIKASI": status, "CATATAN_TABEL": catatan})
        hasil.append(row)
    return hasil


def clipboard_adalah_prompt(raw: str) -> bool:
    """True bila clipboard masih berisi prompt yang dibuat program (belum jawaban AI)."""
    return any(penanda in raw for penanda in PENANDA_PROMPT)


def parse_batch(raw: str, bagian: list[tuple[str, dict, str]]) -> tuple[dict[str, list[dict]], list[str]]:
    """Kembalikan (hasil per rid, daftar rid yang hilang dari jawaban)."""
    d = rob.ekstrak_json(raw)
    if d is None:
        raise ValueError("Jawaban tidak berisi objek JSON.")
    hasil, hilang = {}, []
    for rid, meta, teks in bagian:
        obj = d.get(rid)
        if not isinstance(obj, dict) or not isinstance(obj.get("baris"), list):
            hilang.append(rid)
            continue
        hasil[rid] = dari_json(json.dumps(obj, ensure_ascii=False), teks, meta)
    return hasil, hilang


# ------------------------------------------------------------ penyimpanan & tabel
def bagian_nilai_p(teks: str) -> str:
    """Daftar kalimat yang memuat nilai p, ditambahkan di akhir bahan supaya tidak terlewat oleh AI."""
    k = kalimat_p(teks)
    if not k:
        return ""
    return ("\n## Kalimat yang memuat nilai p\n\nDitandai otomatis dari teks di atas. Pasangkan setiap nilai dengan baris hasilnya. "
            "Bila tidak berlaku untuk satu baris pun (misalnya uji normalitas), tulis kodenya di `p_tidak_dipakai` beserta alasannya.\n\n"
            + "\n".join(f"- P{i}: {b}" for i, (_, b) in enumerate(k, 1)) + "\n")


_P = re.compile(r"(?:\bp[\s-]*(?:values?|nilai)?|\bnilai[\s-]*p|\bsig(?:nifikansi|nificance|\.)?(?:\s*\(2-tailed\))?)\s*(?:of|was|were|is|sebesar|adalah|yaitu|:)?\s*"
                r"([<>=\u2264\u2265]\s*[<>=]?\s*0?[.,]\d+|0[.,]\d{2,})", re.I)


def kalimat_p(teks: str, maks: int = 40) -> list[tuple[str, str]]:
    """[(nilai p, kalimatnya)] tanpa pengulangan. Daftar pustaka tidak ikut."""
    t = re.sub(r"\s+", " ", rob.tanpa_pustaka(teks or ""))
    hasil, sudah = [], set()
    for m in _P.finditer(t):
        nilai = re.sub(r"\s+", "", m.group(1))
        awal = max(t.rfind(". ", 0, m.start()) + 2, m.start() - 260, 0)
        akhir = t.find(". ", m.end())
        potong = t[awal:min(akhir + 1 if akhir > 0 else len(t), m.end() + 160)].strip()
        kunci = (nilai.replace(",", "."), rob.norm(potong)[:80])
        if kunci not in sudah:
            sudah.add(kunci)
            hasil.append((nilai, potong))
    return hasil[:maks]


def _angka_p(nilai: str) -> str:
    m = re.search(r"\d*[.,]\d+", nilai or "")
    return ("0" + m.group(0).lstrip("0").replace(",", ".")).rstrip("0") if m else ""


def periksa_isi(baris: list[dict], teks: str, meta: dict, dilewati=None, kosong: str = "") -> list[str]:
    """Masalah yang membuat jawaban ditolak: tanda jawaban dibuat skrip, dan nilai p di teks yang tidak dipakai."""
    if not baris:
        return [] if len(teks) < 3000 or str(kosong or "").strip() else ['"baris" kosong. Bila bahan memang tidak memuat hasil sendiri (misalnya artikel review), jelaskan di "alasan_kosong"']
    n, masalah = len(baris), []

    def bagian(syarat) -> float: return sum(1 for b in baris if syarat(b)) / n
    aneh = [f"baris {i}: '{b.get('P_VALUE', '')[:50]}'" for i, b in enumerate(baris, 1) if tables.parse_p(b.get("P_VALUE", ""))[0] == "invalid"]
    if aneh:
        masalah.append("P_VALUE tidak terbaca pada " + "; ".join(aneh[:5]) + ". Tulis hanya nilainya, misalnya '<0,05', '=0,032', atau '=6,87x10^-18'. Bila angka dan keterangannya bertentangan di artikel, tulis NR dan jelaskan di HASIL_DESKRIPTIF")
    judul = rob.norm(meta.get("judul", ""))[:40]
    if judul and bagian(lambda b: rob.norm(b.get("INTERVENSI", "")).startswith(judul)) > 0.5:
        masalah.append("INTERVENSI berisi judul artikel. Tulis bahan yang diberikan, misalnya 'ekstrak etanol daun gambir'")
    potongan = re.compile(r"^(?:the|a|an|this|these|in|on|of|results?|table|tabel|figure|retention|difference|bacteria concentration|concentration zone|extract type|duration)\b", re.I)
    if n >= 3 and bagian(lambda b: bool(potongan.match(b.get("PEMBANDING", "")))) > 0.3:
        masalah.append("PEMBANDING berisi potongan kalimat atau kepala tabel. Tulis kelompok pembandingnya, atau NR")
    if n >= 5:
        awal = [" ".join(rob.norm(b.get("HASIL_DESKRIPTIF", "")).split()[:3]) for b in baris]
        if max(awal.count(x) for x in set(awal) if x or True) / n > 0.7 and awal[0]:
            masalah.append("HASIL_DESKRIPTIF hampir semua diawali kata yang sama. Tulis ringkasan tiap hasil dengan kalimat sendiri")
    if any(re.match(r"^ph\b", b.get("PARAMETER", ""), re.I) and re.search(r"%|\bmm\b", b.get("NILAI_SAMPEL", "") + b.get("SATUAN", "")) for b in baris):
        masalah.append("Ada PARAMETER pH dengan satuan % atau mm. Periksa pasangan parameter dan nilainya")
    if n > MAKS_BARIS:
        masalah.append(f"{n} baris terlalu banyak. Pilih luaran utama penelitian ini, paling banyak 40 baris")
    if n >= 3 and bagian(lambda b: not b.get("KUTIPAN")) > 0.5:
        masalah.append("KUTIPAN kosong pada sebagian besar baris. Isi dengan kalimat atau baris tabel persis dari bahan")
    dipakai = {_angka_p(x) for b in baris for x in re.findall(r"\d*[.,]\d+", f"{b.get('P_VALUE', '')} {b.get('HASIL_DESKRIPTIF', '')}")}
    alasan = {str(x.get("kode", x) if isinstance(x, dict) else x).strip().upper()[:4].rstrip(":") for x in dilewati or []}
    kurang = [f"P{i} ({v})" for i, (v, _) in enumerate(kalimat_p(teks), 1) if _angka_p(v) not in dipakai and f"P{i}" not in alasan]
    if kurang:
        masalah.append(f"Nilai p ini ada di teks tetapi belum dipakai: {', '.join(kurang[:8])}. Isi di P_VALUE baris yang sesuai, atau sebutkan di p_tidak_dipakai dengan alasannya")
    return masalah


def _cadangkan(p: Path, rid: str) -> None:
    """Hasil lama disalin ke DATA_EKSTRAKSI/cadangan sebelum ditulis ulang."""
    lama = p / FOLDER / f"{rid}.json"
    if lama.exists():
        dst = p / FOLDER / "cadangan"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(lama, dst / f"{rid}_{time.strftime('%Y%m%d_%H%M%S')}.json")


def simpan(p: Path, rid: str, meta: dict, baris: list[dict], sumber: str) -> None:
    (p / FOLDER).mkdir(parents=True, exist_ok=True)
    _cadangkan(p, rid)
    data = {"record_id": rid, "penulis_tahun": meta.get("penulis_tahun", ""), "sumber": sumber, "baris": baris}
    (p / FOLDER / f"{rid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def baku_f26b(b: dict) -> dict:
    """Sesuaikan satu baris hasil AI dengan kosakata validator F26b. Berkas JSON asal tidak diubah.
    Kolom wajib yang kosong ditulis NR, dan barisnya diturunkan ke 'needs_check' karena kosong belum tentu tidak dilaporkan."""
    row = {k: str(b.get(k, "") or "").strip() for k in ISIAN}
    status, catatan = status_baku(b.get("STATUS_VERIFIKASI", "")), [str(b.get("CATATAN_TABEL", "") or "").strip()]
    row["RESULT_TYPE"] = "numeric" if re.search(r"(?<![\w-])[<>=~]?\s*-?\d", row["NILAI_SAMPEL"]) else "descriptive"   # 'dpsc-3924' adalah nama sampel
    row["SIGNIFIKANSI"] = {"yes": "signifikan", "significant": "signifikan", "ya": "signifikan", "no": "tidak signifikan", "tidak": "tidak signifikan",
                           "not significant": "tidak signifikan"}.get(row["SIGNIFIKANSI"].lower(), row["SIGNIFIKANSI"])
    if row["P_VALUE"]:
        if tables.parse_p(row["P_VALUE"])[0] == "invalid":          # kalimat atau nilai bertentangan: tidak boleh menghentikan pembuatan tabel
            status = ST_CEK
            catatan.append(f"nilai p di sumber tidak jelas: '{row['P_VALUE'][:60]}'")
            row["P_VALUE"] = "NR"
        else:
            row["P_VALUE"] = tables.rapikan_p(row["P_VALUE"])
    if row["RESULT_TYPE"] == "numeric" and not row["P_VALUE"]:
        row["P_VALUE"] = "NR"
    diisi = [k for k in WAJIB_NR if not row[k]]
    for k in diisi:
        row[k] = "NR"
    if diisi:
        status = ST_CEK
        catatan.append(f"NR otomatis, cek ke PDF: {', '.join(diisi)}")
    row.update({"STATUS_VERIFIKASI": status or ST_CEK, "CATATAN_TABEL": "; ".join(x for x in catatan if x)})
    return row


# Kelas desain untuk tabel: (tulisan di kolom Model studi, judul tabel)
KELAS = {"manusia": ("Klinis", "studi pada manusia"), "hewan": ("In vivo", "studi hewan (in vivo)"), "in vitro": ("In vitro", "studi in vitro"),
         "in silico": ("In silico", "studi in silico"), "analisis bahan": ("Analisis bahan", "analisis dan formulasi bahan"), "review": ("Review", "artikel review"), "lainnya": ("Lainnya", "studi lain")}
_KE_KELAS = {"RCT": "manusia", "non-RCT": "manusia", "diagnostik": "manusia", "prediksi": "manusia", "review sistematik": "review", "review naratif": "review"}


def kelas_desain(p: Path, rid: str) -> str:
    """Kelas desain baku dari penilaian desain studi. 'lainnya' bila desainnya belum ditentukan."""
    d = (rob.muat_studi_json(p, rid) or {}).get("desain", "")
    return _KE_KELAS.get(d, d if d in KELAS else "lainnya")


def tanpa_data(p: Path) -> list[str]:
    """Studi aktif yang sudah diekstrak tetapi tidak menghasilkan satu baris pun."""
    return [f.stem for f in keputusan.berkas_aktif(p, FOLDER) if not json.loads(f.read_text(encoding="utf-8")).get("baris")]


def bangun_tabel(p: Path) -> dict:
    """Bangun TABEL dari semua studi yang sudah diekstrak. Dijalankan SEBELUM validasi."""
    folder = p / FOLDER
    files = keputusan.berkas_aktif(p, FOLDER) if folder.exists() else []
    desain = {}
    (p / TABEL).parent.mkdir(parents=True, exist_ok=True)
    baris_tabel, ringkas = [], []
    for nomor, f in enumerate(files, 1):
        d = json.loads(f.read_text(encoding="utf-8"))
        d["baris"] = [baku_f26b(b) for b in d.get("baris", [])]
        sid = f"S{nomor:03d}"
        kelas = kelas_desain(p, f.stem)
        if d["baris"]:
            desain[kelas] = desain.get(kelas, 0) + 1
        for i, b in enumerate(d.get("baris", []), 1):
            row = {k: "" for k in KOLOM}
            row.update({"TABLE_ID": f"T{list(KELAS).index(kelas) + 1}", "ROW_ID": f"{sid}-{i:03d}", "STUDY_ID": sid, "PENULIS_TAHUN": d.get("penulis_tahun", "")})
            row.update({k: b.get(k, "") for k in ISIAN})
            row["MODEL_STUDI"] = KELAS[kelas][0] if kelas != "lainnya" else row["MODEL_STUDI"]
            row["STATUS_VERIFIKASI"] = b.get("STATUS_VERIFIKASI", "")
            row["CATATAN_TABEL"] = b.get("CATATAN_TABEL", "")
            baris_tabel.append(row)
        ringkas.append({"record_id": d.get("record_id", f.stem), "penulis_tahun": d.get("penulis_tahun", ""),
                        "study_id": sid, "jumlah_baris": len(d.get("baris", [])),
                        "verified": sum(1 for b in d.get("baris", []) if b.get("STATUS_VERIFIKASI") == ST_OK),
                        "needs_check": sum(1 for b in d.get("baris", []) if b.get("STATUS_VERIFIKASI") == ST_CEK),
                        "sumber": d.get("sumber", "")})
    urut = {t: i for i, t in enumerate(sorted({r["TABLE_ID"] for r in baris_tabel}), 1)}       # nomor tabel selalu berurutan
    kelas_nomor = {f"T{i}": k for i, k in enumerate(KELAS, 1)}
    judul = [{"TABLE_ID": f"T{i}", "JUDUL": f"Hasil ekstraksi: {KELAS[kelas_nomor[t]][1]} ({desain[kelas_nomor[t]]} studi)", "SINGKATAN": "", "CATATAN": ""} for t, i in urut.items()]
    for r in baris_tabel:
        r["TABLE_ID"] = f"T{urut[r['TABLE_ID']]}"
    baris_tabel.sort(key=lambda r: (int(r["TABLE_ID"][1:]), r["ROW_ID"]))
    tabel_f = rob.tulis_csv(p / TABEL, KOLOM, baris_tabel)
    rob.tulis_csv(p / TABEL.parent / (TABEL.stem + "_META_TABEL.csv"), ["TABLE_ID", "JUDUL", "SINGKATAN", "CATATAN"], judul)
    rob.tulis_csv(p / TABEL.parent / "TABEL_EKSTRAKSI_OTOMATIS_STUDI.csv",
                  ["record_id", "penulis_tahun", "study_id", "jumlah_baris", "verified", "needs_check", "sumber"], ringkas)
    return {"tabel": tabel_f, "studi": len(ringkas), "baris": len(baris_tabel),
            "verified": sum(1 for r in baris_tabel if r["STATUS_VERIFIKASI"] == ST_OK),
            "needs_check": sum(1 for r in baris_tabel if r["STATUS_VERIFIKASI"] == ST_CEK)}


def _studi_y(p: Path) -> list[tuple[str, dict, str]]:
    log = rob.muat_log_terbaru(p)
    master = rob.muat_master(p)
    hasil = []
    for rid in sorted(k for k, v in log.items() if v["keputusan"] == "Y"):
        teks, _ = rob.cari_teks(p, rid)
        m = master.get(rid, {})
        meta = {"penulis_tahun": f"{(m.get('authors') or '').split(',')[0].strip()} ({m.get('year', '')})",
                "judul": m.get("title", "")}
        hasil.append((rid, meta, teks))
    return hasil


def _tanya_baris(s: "rob.Sesi") -> dict:
    s.cetak(ui.warnai("  Isi satu hasil. Kosongkan jika tidak ada.", "bold", "magenta"))
    return {k: s.tanya(f"    {k}: ") for k in ISIAN}


def _tampil_tabel(s: "rob.Sesi", p: Path, lebar: int = 16) -> None:
    rows = rob.baca_csv(p / TABEL)
    if not rows:
        s.cetak(ui.peringatan("Tabel masih kosong. Jalankan ekstraksi dulu."))
        return
    kolom = ["STUDY_ID", "PENULIS_TAHUN", "PARAMETER", "SATUAN", "NILAI_SAMPEL", "NILAI_PEMBANDING", "P_VALUE", "LOKASI_SUMBER", "STATUS_VERIFIKASI"]
    s.cetak("")
    s.cetak(ui.warnai(f"  Tabel ekstraksi F26b ({len(rows)} baris)", "bold", "magenta"))
    s.cetak("  " + " | ".join(ui.warnai(k[:lebar].ljust(lebar), "bold", "cyan") for k in kolom))
    for r in rows:
        status = r.get("STATUS_VERIFIKASI", "")
        warna = "hijau" if status == ST_OK else "kuning"
        isi = [str(r.get(k, ""))[:lebar].ljust(lebar) for k in kolom[:-1]] + [ui.warnai(status, "bold", warna)]
        s.cetak("  " + " | ".join(isi))
    s.cetak(ui.info(f"File lengkap: {p / TABEL}"))


def _buka(path: Path) -> None:
    if sys.platform.startswith("win"):
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError:
            pass


def buat_docx_f26b(ctx, p: Path) -> None:
    """DOCX F26b dibuat lewat jalur tabel yang sudah ada (validasi dulu, lalu bangun)."""
    import aurnal
    bangun_tabel(p)
    a = Namespace(input=str(p / TABEL), meta=None, sheet=None, force=False, merge_cells=False, only_verified=False,
                  template=None, draft=None, append_unplaced=False)
    aurnal.cmd_table_build(ctx, a)


# ------------------------------------------------------------ mode
def _jalankan_c(s: "rob.Sesi", p: Path, ada_teks: list, ctx) -> None:
    """Cara 'satu per satu': beberapa studi per prompt, satu tab jawaban per kiriman."""
    from nrw import jalur_ai
    raw_dir = p / FOLDER / "raw"
    potongan = bagi_batch(ada_teks)
    try:
        for nomor, bagian in enumerate(potongan, 1):
            nama = f"EKSTRAKSI_BATCH_{nomor:02d}"
            prompt = f"{SISTEM}\n\n" + bangun_batch(bagian) + "\n" + rob.INSTRUKSI_JSON + "\n"

            def baca(raw, bagian=bagian):
                hasil, hilang = parse_batch(raw, bagian)
                masalah = [f"{r}: belum ada di jawaban (kunci harus ID studi persis)" for r in hilang]
                objek = rob.ekstrak_json(raw) or {}
                for rid, meta, teks in bagian:
                    salah = periksa_isi(hasil[rid], teks, meta, objek.get(rid, {}).get("p_tidak_dipakai"), objek.get(rid, {}).get("alasan_kosong")) if rid in hasil else []
                    if salah:
                        hasil.pop(rid)
                        masalah += [f"{rid}: {m}" for m in salah]
                return hasil, masalah, not masalah, []

            isi = f"{len(bagian)} studi: " + "; ".join(f"{meta.get('penulis_tahun', '')} [{rid}]" for rid, meta, _ in bagian)
            hasil, _ = jalur_ai.putaran_satu(s, nama, prompt, baca, "ekstraksi data", isi, nomor, len(potongan))
            raw_dir.mkdir(parents=True, exist_ok=True)
            jawab_f = p / rob.OUTBOX / f"JAWABAN_{nama}.txt"
            if jawab_f.exists():
                (raw_dir / f"{nama}_terakhir.txt").write_text(jawab_f.read_text(encoding="utf-8-sig", errors="replace"), encoding="utf-8")
            for rid, meta, _ in bagian:
                if rid in hasil:
                    simpan(p, rid, meta, hasil[rid], "C_online_batch")
            s.cetak(ui.sukses(f"Tersimpan {len(hasil)} studi."))
    except KeyboardInterrupt:
        raise rob.KeluarRob()


def arahan_paket() -> str:
    return f"""## Format jawaban: ekstraksi data

```json
{{"tag": "EKSTRAKSI_...", "baris": [{{{', '.join(f'"{k}": "..."' for k in ISIAN_AI)}}}],
 "p_tidak_dipakai": [{{"kode": "P3", "alasan": "uji normalitas"}}]}}
```

- Satu baris untuk setiap hasil (satu parameter, satu pembanding). Ambil semua hasil yang tertulis eksplisit di bahan.
- {ATURAN_KOLOM.strip().replace('. ', '.' + chr(10) + '- ')}
- Salin angka persis seperti tertulis, termasuk koma, titik, dan tanda < atau >.
- LOKASI_SUMBER: halaman, nomor tabel, atau nomor gambar tempat angka tertulis.
- HASIL_DESKRIPTIF: satu kalimat ringkas dalam bahasa Indonesia. Nama istilah boleh tetap dalam bahasa aslinya.
- Bila ada berkas `STUDI_<kode>_HALxx.jpg`, itu gambar halaman yang memuat tabel atau grafik. Pakai untuk membaca tabel yang berantakan di teks dan pangkat pada nilai p.
- Angka dari tabel dalam gambar: KUTIPAN diawali `[GAMBAR HAL xx]` lalu isi baris tabelnya. Angka yang dibaca dari tinggi batang atau titik grafik: KUTIPAN diawali `[GRAFIK HAL xx]`, dan nilainya ditulis sebagai perkiraan apa adanya. Keduanya ditandai untuk diperiksa penulis.
- Jangan menghitung angka baru. Bila bahan tidak memuat hasil sama sekali, isi `"baris": []` dan jelaskan di `"alasan_kosong"`."""


MAKS_GAMBAR = 4


def gambar_studi(p: Path, rid: str) -> dict:
    """{nama: JPEG} halaman PDF yang memuat tabel atau grafik hasil, supaya AI yang bisa melihat gambar tidak hanya bergantung pada teks."""
    from nrw import berkas
    from nrw.common import modul_pdf
    lib, f = modul_pdf(), berkas.indeks_pdf(p).get(rid)
    if not lib or not f:
        return {}
    hasil = {}
    try:
        with lib.open(str(f)) as d:
            calon = []
            for i in range(d.page_count):
                t = d[i].get_text("text")
                judul = len(re.findall(r"^\s*(?:Table|Tabel|Fig(?:ure)?|Gambar)\s*\.?\s*\d", t, re.I | re.M))
                pindai = len(t.strip()) < 100
                if judul or pindai:
                    calon.append((-(judul + bool(d[i].get_images()) + (2 if pindai and i else 0)), i))
            for _, i in sorted(sorted(calon)[:MAKS_GAMBAR], key=lambda x: x[1]):
                hasil[f"STUDI_{rid}_HAL{i + 1:02d}.jpg"] = d[i].get_pixmap(dpi=110).tobytes("jpeg")
    except Exception:  # noqa: BLE001 - PDF rusak: teksnya tetap dipakai
        return hasil
    return hasil


def tugas_paket(p: Path, ada: list) -> list:
    """Satu tugas per studi untuk cara 'paket' dan 'folder'."""
    from nrw import jalur_ai
    hasil = []
    for rid, meta, teks in ada:
        def baca(obj: dict, rid=rid, meta=meta, teks=teks):
            if not isinstance(obj.get("baris"), list):
                return None, ['kunci "baris" harus ada dan berupa daftar'], []
            baris = dari_json(json.dumps(obj, ensure_ascii=False), teks, meta)
            masalah = periksa_isi(baris, teks, meta, obj.get("p_tidak_dipakai"), obj.get("alasan_kosong"))
            if masalah:
                return None, masalah, []
            return baris, [], [f"{b['PARAMETER'][:40]}: {b['CATATAN_TABEL']}" for b in baris if "tidak ditemukan" in b["CATATAN_TABEL"]]

        hasil.append(jalur_ai.Tugas(
            tag=f"EKSTRAKSI_{rid}", jenis="Ekstraksi", judul=meta.get("penulis_tahun", rid), arahan=[("EKSTRAKSI", arahan_paket())],
            bahan=jalur_ai.bahan_studi(rid, meta.get("penulis_tahun", ""), meta.get("judul", ""), teks),
            baca=baca, simpan=lambda b, rid=rid, meta=meta: simpan(p, rid, meta, b, "C_online_paket"), gambar=lambda rid=rid: gambar_studi(p, rid)))
    return hasil


def ekstrak_online(s: "rob.Sesi", p: Path, ada: list, ctx) -> None:
    """Ekstraksi dengan AI online, memakai cara yang dipilih pengguna."""
    from nrw import jalur_ai
    tugas = tugas_paket(p, ada)
    jalur = jalur_ai.pilih(s, {jalur_ai.SATU: len(bagi_batch(ada)), jalur_ai.PAKET: jalur_ai.jumlah_paket(tugas), jalur_ai.FOLDER: 1})
    if jalur == jalur_ai.SATU:
        _jalankan_c(s, p, ada, ctx)
    else:
        jalur_ai.kerjakan(s, tugas, jalur)


def jalankan(ctx, p: Path, wb_dir: Path, clip_fn=None) -> None:
    s = rob.Sesi(ctx, p, wb_dir, clip_fn)
    ctx.say(ui.bagian("Menjalankan ekstraksi"))
    ctx.say(ui.redup("  Hanya studi Y yang punya teks. Ketik 0 kapan saja untuk keluar; progres tersimpan."))
    try:
        semua = _studi_y(p)
        ada_teks = [(rid, meta, teks) for rid, meta, teks in semua if teks]
        ctx.say(ui.info(f"Studi Y: {len(semua)}. Dengan teks: {len(ada_teks)}. Tanpa teks: {len(semua) - len(ada_teks)} (dilewati)."))
        if not ada_teks:
            ctx.say(ui.peringatan("Tidak ada studi Y yang punya teks. Isi PDF dulu (menu unduh / manual)."))
            return
        belum = [x for x in ada_teks if not (p / FOLDER / f"{x[0]}.json").exists()]
        if not belum:
            if s.pilih(f"Semua {len(ada_teks)} studi sudah diekstrak.", ["Kembali", "Ulangi semua dari awal (hasil lama dicadangkan)"], "1") == 1:
                return
        elif len(belum) < len(ada_teks):
            if s.pilih(f"{len(ada_teks) - len(belum)} studi sudah diekstrak, {len(belum)} belum:",
                       ["Lanjutkan yang tersisa (bawaan)", "Ulangi semua dari awal (hasil lama dicadangkan)"], "1") == 1:
                ada_teks = belum
        j = s.pilih("Siapa yang mengekstrak data?", [
            ("B  AI lokal (Ollama)", "Otomatis penuh di komputer ini. Lambat di CPU."),
            ("C  AI online (bawaan)", "Satu per satu, paket berkas, atau akses folder. Dipilih setelah ini."),
            ("D  Manual", "Isi sendiri per hasil. Bisa berhenti kapan saja.")], "2")
        if j == 1:
            modelnya = rob.daftar_model()
            if not modelnya:
                ctx.say(ui.galat("Ollama tidak merespons di 127.0.0.1:11434. Jalankan Ollama lalu coba lagi."))
                return
            model = modelnya[s.pilih("Pilih model:", modelnya) - 1]
            for rid, meta, teks in ada_teks:
                ctx.say(ui.warnai(f"{meta['penulis_tahun']}  [{rid}]", "bold", "biru"))
                prompt, _ = bangun_prompt(meta, teks)
                try:
                    baris = dari_json(rob.panggil_ollama(model, prompt, SISTEM + " " + FORMAT_SATU), teks, meta)
                except (RuntimeError, ValueError) as e:
                    ctx.say(ui.galat(f"{rid}: {e}"))
                    continue
                simpan(p, rid, meta, baris, f"B_ollama:{model}")
                ctx.say(ui.sukses(f"Tersimpan: {rid} ({len(baris)} hasil)"))
        elif j == 2:
            ekstrak_online(s, p, ada_teks, ctx)
        else:
            for ke, (rid, meta, teks) in enumerate(ada_teks, 1):
                ctx.say(ui.entri(ke, len(ada_teks), meta["judul"], f"{meta['penulis_tahun']} | {rid}"))
                baris_final = []
                while True:
                    isi = _tanya_baris(s)
                    status, catatan = verifikasi(isi, teks, manual=True)
                    isi.update({"STATUS_VERIFIKASI": status, "CATATAN_TABEL": catatan})
                    if any(isi[k] for k in ISIAN):
                        baris_final.append(isi)
                    if s.pilih("Hasil berikutnya?", ["Tambah hasil lain", "Selesai untuk studi ini"], "2") == 2:
                        break
                simpan(p, rid, meta, baris_final, "D_manual")
                ctx.say(ui.sukses(f"Tersimpan: {rid}"))
    except rob.KeluarRob:
        ctx.say(ui.info("Keluar. Progres tersimpan di 04_EXTRACTION\\DATA_EKSTRAKSI."))
    finally:
        ringkas = bangun_tabel(p)
        ctx.say(ui.sukses(f"Tabel dibangun: {ringkas['tabel'].relative_to(p)}  ({ringkas['baris']} baris, "
                          f"{ringkas['verified']} terverifikasi, {ringkas['needs_check']} perlu cek)"))


def sunting_sel(s: "rob.Sesi", p: Path) -> None:
    """Ubah satu sel tabel langsung di data ekstraksi. Nilai lama tetap tercatat di catatan dan di folder cadangan."""
    bangun_tabel(p)
    ragu = []
    for f in keputusan.berkas_aktif(p, FOLDER):
        d = json.loads(f.read_text(encoding="utf-8"))
        ragu += [(f, i, d.get("penulis_tahun", ""), b.get("PARAMETER", ""), b["P_VALUE"]) for i, b in enumerate(d.get("baris", [])) if b.get("P_VALUE") and tables.parse_p(b["P_VALUE"])[0] == "invalid"]
    if ragu:
        s.cetak(ui.peringatan(f"{len(ragu)} nilai p di sumber tidak jelas dan sementara ditulis NR:"))
        for n, (f, i, a, par, v) in enumerate(ragu, 1):
            s.cetak(f"  [{n:>2}] {a[:24]:<24} {par[:30]:<30} {v[:40]}")
    peta = {r["ROW_ID"]: r for r in rob.baca_csv(p / TABEL)}
    berkas_ = {f"S{n:03d}": f for n, f in enumerate(keputusan.berkas_aktif(p, FOLDER), 1)}
    while True:
        q = s.tanya("\nNomor di atas, atau ROW_ID dari tabel, contoh S011-005 (Enter = selesai): ").strip().upper()
        if not q:
            break
        if q.isdigit() and 1 <= int(q) <= len(ragu):
            f, i = ragu[int(q) - 1][:2]
        elif q in peta:
            f, i = berkas_[q.split("-")[0]], int(q.split("-")[1]) - 1
        else:
            s.cetak(ui.peringatan("Tidak ditemukan."))
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        b = d["baris"][i]
        s.cetak("\n".join(f"  [{n:>2}] {k}: {str(b.get(k, ''))[:90]}" for n, k in enumerate(ISIAN, 1)))
        k = s.tanya("Nomor kolom (Enter = P_VALUE): ").strip() or str(ISIAN.index("P_VALUE") + 1)
        if not k.isdigit() or not 1 <= int(k) <= len(ISIAN):
            continue
        k = ISIAN[int(k) - 1]
        v = s.tanya(f"{k} baru (kosong = batal): ").strip()
        if not v:
            continue
        if k == "P_VALUE" and tables.parse_p(v)[0] == "invalid":
            s.cetak(ui.peringatan("Nilai p tidak terbaca. Contoh: <0,05  =0,032  6,87x10^-18  NR"))
            continue
        _cadangkan(p, f.stem)
        b["CATATAN_TABEL"] = "; ".join(x for x in (b.get("CATATAN_TABEL", ""), f"{k} diubah penulis, semula '{b.get(k, '')}'") if x)
        b[k] = v
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        s.cetak(ui.sukses("Tersimpan."))
    bangun_tabel(p)


def menu(ctx, p: Path, wb_dir: Path) -> None:
    """Halaman ekstraksi data (tahap 7)."""
    s = rob.Sesi(ctx, p, wb_dir)
    try:
        while True:
            n = len(list((p / FOLDER).glob("R*.json")))
            ctx.say(ui.judul("EKSTRAKSI DATA KE TABEL F26b"))
            ctx.say(ui.redup(f"  {n} studi sudah diekstrak. Setiap angka dari AI dicek ke teks PDF."))
            j = s.pilih("Pilih:", [
                ("Jalankan ekstraksi", "Ambil hasil penelitian dari teks PDF ke tabel, dengan AI lokal, AI online, atau manual."),
                ("Lihat tabel hasil", "Tampil di sini dan dibuka di Excel."),
                ("Cek ulang angka", "Cocokkan lagi semua angka tersimpan ke teks PDF dengan aturan terbaru. Isinya tidak diubah."),
                ("Buat DOCX tabel F26b", "Satu tabel per desain studi. Divalidasi dulu, baru dibangun."),
                ("Perbaiki isi sel", "Ubah nilai yang salah, misalnya nilai p. Perubahan disimpan di data sumbernya, jadi tidak hilang saat tabel dibangun ulang."),
            ])
            if j == 1:
                jalankan(ctx, p, wb_dir)
            elif j == 2:
                _tampil_tabel(s, p)
                _buka(p / TABEL)
            elif j == 3:
                n = verifikasi_ulang(p)
                r = bangun_tabel(p)
                ctx.say(ui.sukses(f"{n} baris berubah status. Sekarang {r['verified']} terverifikasi dan {r['needs_check']} perlu cek."))
            elif j == 5:
                sunting_sel(s, p)
            else:
                try:
                    buat_docx_f26b(ctx, p)
                except Exception as e:  # noqa: BLE001 - tampilkan, lalu kembali ke menu
                    ctx.say(ui.galat(f"DOCX F26b gagal dibuat: {e}"))
    except rob.KeluarRob:
        return
