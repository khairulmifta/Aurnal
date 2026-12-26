# -*- coding: utf-8 -*-
"""Tabel risiko bias per jenis instrumen (berwarna) dan CSV siap pakai robvis (RoB 2).

Sumber: KERJA/R<ID>.json. Tidak ada jaringan, tidak ada dependency baru.
"""
from __future__ import annotations

import csv
import glob
import json
import re
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from nrw import docx_ringkas, rob

KERJA = Path("04_EXTRACTION") / "RISIKO_BIAS"
BERKAS_RID = re.compile(r"^R[0-9A-Fa-f]+\.json$")

HIJAU, KUNING, MERAH, ABU = "C6EFCE", "FFEB9C", "FFC7CE", "D9D9D9"

# Kata penilaian (huruf kecil) -> warna. Hanya kata yang dikenal; lainnya tanpa warna.
_PETA = {
    # RoB 2
    "low": HIJAU, "some concerns": KUNING, "high": MERAH,
    # ROBINS-I (dan Low/Moderate/Serious/Critical)
    "moderate": KUNING, "serious": MERAH, "critical": MERAH,
    # AMSTAR 2 dan Indonesia
    "ya": HIJAU, "sebagian ya": KUNING, "tidak": MERAH, "rendah": HIJAU,
    "sebagian kekhawatiran": KUNING, "tinggi": MERAH, "kritis": MERAH,
    "critically low": MERAH, "kritis rendah": MERAH, "tidak ada": ABU, "tidak jelas": ABU,
    # tidak ada informasi
    "no information": ABU, "ni": ABU, "tidak ada informasi": ABU, "tidak dapat dinilai": ABU,
}


# AMSTAR 2 menilai KEPERCAYAAN pada review: tinggi = baik, rendah = buruk. Kebalikan dari alat risiko bias.
_PETA_AMSTAR = {"high": HIJAU, "tinggi": HIJAU, "moderate": KUNING, "sedang": KUNING, "low": MERAH, "rendah": MERAH,
                "critically low": MERAH, "sangat rendah": MERAH, "kritis rendah": MERAH}
_PETA_MUTU = {"baik": HIJAU, "sedang": KUNING, "sebagian": KUNING, "kurang": MERAH, "unclear": ABU, "na": ABU, "tidak berlaku": ABU}


def warna_untuk(teks: str, alat: str = "", keseluruhan: bool = False) -> str | None:
    s = re.sub(r"\s+risk(?: of bias)?$", "", str(teks).strip().lower())
    if alat == "SANRA" and not keseluruhan:                        # skor per item: 2 baik, 1 sebagian, 0 kurang
        return {"2": HIJAU, "1": KUNING, "0": MERAH}.get(s)
    if alat == "AMSTAR 2" and keseluruhan:
        return _PETA_AMSTAR.get(s)
    return _PETA.get(s) or _PETA_MUTU.get(s)


def _baca_studi(p: Path) -> list[dict]:
    hasil = []
    folder = p / KERJA
    for f in sorted(folder.glob("R*.json")):
        if not BERKAS_RID.match(f.name):
            continue
        try:
            d = rob.rapikan_studi(json.loads(f.read_text(encoding="utf-8-sig")))
        except (OSError, json.JSONDecodeError):
            continue
        ada_nilai = bool(d.get("penilaian_keseluruhan")) or any(
            dom.get("penilaian_domain") for dom in d.get("domain", []) if isinstance(dom, dict))
        if ada_nilai:
            hasil.append(d)
    return hasil


def _label_studi(d: dict) -> str:
    """Label pendek: penulis pertama (+ et al.) dan tahun, misalnya 'Dyanitha YS et al. (2026)'."""
    s = str(d.get("studi") or d.get("record_id", "")).strip()
    m = re.search(r"\((\d{4})\)", s)
    tahun = m.group(1) if m else ""
    depan = s.split("(")[0].strip().rstrip(",").strip()
    penulis = depan.split(",")[0].strip()
    if "," in depan:
        penulis += " et al."
    return f"{penulis} ({tahun})" if tahun else (penulis or str(d.get("record_id", "")))


def _tabel_terbalik(bagian: list, alat: str, daftar: list, doms: dict, urut: list) -> None:
    """Untuk instrumen dengan banyak item (mis. AMSTAR 2): item di baris, studi di kolom."""
    headers = ["Item / domain"] + [_label_studi(d) for d in daftar]
    rows, warna = [], {}
    per_studi = [{int(dom["domain_no"]): dom for dom in d.get("domain", [])
                  if isinstance(dom, dict) and dom.get("domain_no") is not None} for d in daftar]
    for i, n in enumerate(urut):
        nama = doms[n] or f"Item {n}"
        baris = [f"D{n}. {nama}"]
        for j, per in enumerate(per_studi, 1):
            nilai = str(per.get(n, {}).get("penilaian_domain", "")).strip() or "-"
            baris.append(nilai)
            c = warna_untuk(nilai, alat)
            if c:
                warna[(i, j)] = c
        rows.append(baris)
    ik = len(urut)
    rows.append(["Keseluruhan"] + [str(d.get("penilaian_keseluruhan", "")).strip() or "-" for d in daftar])
    for j, d in enumerate(daftar, 1):
        c = warna_untuk(str(d.get("penilaian_keseluruhan", "")).strip(), alat, True)
        if c:
            warna[(ik, j)] = c
    bagian.append({"judul": f"Penilaian risiko bias: {alat} ({len(daftar)} studi)", "headers": headers, "rows": rows, "warna": warna,
                   "catatan": "Warna item: hijau = ya, kuning = sebagian, merah = tidak, abu = tidak jelas atau tidak berlaku."
                              + (" Baris keseluruhan adalah tingkat kepercayaan: hijau = tinggi, kuning = sedang, merah = rendah." if alat == "AMSTAR 2" else "")})


def buat(p: Path) -> dict:
    """Buat DOCX tabel per instrumen dan CSV robvis RoB 2. Kembalikan ringkasan untuk ditampilkan."""
    studi = _baca_studi(p)
    if not studi:
        raise ValueError("Belum ada studi yang punya penilaian. Jalankan penilaian dulu.")
    kelompok: dict[str, list[dict]] = defaultdict(list)
    for d in studi:
        kelompok[str(d.get("alat") or "lainnya")].append(d)

    bagian = []
    for alat in sorted(kelompok):
        daftar = sorted(kelompok[alat], key=lambda d: str(d.get("record_id", "")))
        doms: dict[int, str] = {}
        for d in daftar:
            for dom in d.get("domain", []):
                if isinstance(dom, dict) and dom.get("domain_no") is not None:
                    doms.setdefault(int(dom["domain_no"]), str(dom.get("nama", "")))
        urut = sorted(doms)
        if len(urut) > 8:
            _tabel_terbalik(bagian, alat, daftar, doms, urut)
            continue
        headers = ["Studi"] + [f"D{n}" for n in urut] + ["Keseluruhan"]
        rows, warna = [], {}
        for i, d in enumerate(daftar):
            per = {int(dom["domain_no"]): dom for dom in d.get("domain", [])
                   if isinstance(dom, dict) and dom.get("domain_no") is not None}
            baris = [_label_studi(d)]
            for j, n in enumerate(urut, 1):
                nilai = str(per.get(n, {}).get("penilaian_domain", "")).strip() or "-"
                baris.append(nilai)
                c = warna_untuk(nilai, alat)
                if c:
                    warna[(i, j)] = c
            keseluruhan = str(d.get("penilaian_keseluruhan", "")).strip() or "-"
            baris.append(keseluruhan)
            c = warna_untuk(keseluruhan, alat, True)
            if c:
                warna[(i, len(urut) + 1)] = c
            rows.append(baris)
        nama_domain = "; ".join(f"D{n} = {doms[n]}" for n in urut if doms[n])
        bagian.append({
            "judul": f"Penilaian risiko bias: {alat} ({len(daftar)} studi)",
            "headers": headers, "rows": rows, "warna": warna,
            "catatan": (nama_domain + ". Warna: hijau = rendah/ya, kuning = sebagian/perlu perhatian, merah = tinggi/serius/kritis, abu = tidak ada informasi.") if nama_domain else "",
        })

    out = p / KERJA / "RISIKO_BIAS_PER_INSTRUMEN.docx"
    out = docx_ringkas.tulis_docx_banyak(out, bagian)

    csv_out = None
    rob2 = kelompok.get("RoB 2", [])
    lama = p / KERJA / "RISIKO_BIAS_ROBVIS_ROB2.csv"
    if lama.exists():                              # CSV dari penilaian sebelumnya tidak boleh dipakai lagi untuk grafik
        dst = p / KERJA / "cadangan"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.move(str(lama), str(dst / f"{lama.stem}_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
    if rob2:
        daftar = sorted(rob2, key=lambda d: str(d.get("record_id", "")))
        doms = sorted({int(dom["domain_no"]) for d in daftar for dom in d.get("domain", [])
                       if isinstance(dom, dict) and dom.get("domain_no") is not None})
        if len(doms) == 5:
            csv_out = p / KERJA / "RISIKO_BIAS_ROBVIS_ROB2.csv"
            with csv_out.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["Study", "D1", "D2", "D3", "D4", "D5", "Overall", "Weight"])
                for d in daftar:
                    per = {int(dom["domain_no"]): dom for dom in d.get("domain", []) if isinstance(dom, dict)}
                    nilai = [str(per.get(n, {}).get("penilaian_domain", "")).strip() for n in range(1, 6)]
                    w.writerow([_label_studi(d)] + nilai + [str(d.get("penilaian_keseluruhan", "")).strip(), 1])
    return {"docx": out, "csv": csv_out, "jumlah_studi": len(studi),
            "kelompok": {k: len(v) for k, v in kelompok.items()}}


# ------------------------------------------------------------ grafik robvis otomatis (butuh R + paket robvis)
def _cari_rscript() -> str | None:
    """Cari Rscript: dari PATH, lalu lokasi instalasi R standar di Windows (versi terbaru lebih dulu)."""
    rs = shutil.which("Rscript")
    if rs:
        return rs
    kandidat = (glob.glob(r"C:\Program Files\R\R-*\bin\Rscript.exe")
                + glob.glob(r"C:\Program Files\R\R-*\bin\x64\Rscript.exe")
                + glob.glob(r"C:\Program Files (x86)\R\R-*\bin\Rscript.exe"))
    return sorted(kandidat, reverse=True)[0] if kandidat else None


def _r_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace('"', '\\"')


def tulis_skrip_robvis(p: Path) -> tuple[Path, list[Path]]:
    """Tulis skrip R yang membaca CSV robvis dan menyimpan dua PNG. Kembalikan (skrip, daftar PNG)."""
    csv_f = p / KERJA / "RISIKO_BIAS_ROBVIS_ROB2.csv"
    png_ringkas = p / KERJA / "RISIKO_BIAS_ROBVIS_ROB2_ringkas.png"
    png_traffic = p / KERJA / "RISIKO_BIAS_ROBVIS_ROB2_traffic_light.png"
    skrip = p / KERJA / "robvis_rob2.R"
    isi = "\n".join([
        '# Dibuat otomatis oleh AURNAL. Jangan diedit manual.',
        'if (!requireNamespace("robvis", quietly = TRUE)) {',
        '  cat("ERROR: paket robvis belum terpasang. Jalankan sekali di R: install.packages(\\"robvis\\")\\n")',
        '  quit(status = 2)',
        '}',
        'library(robvis)',
        f'dat <- read.csv("{_r_path(csv_f)}", stringsAsFactors = FALSE, check.names = FALSE)',
        'ringkas <- rob_summary(dat, tool = "ROB2")',
        'traffic <- rob_traffic_light(dat, tool = "ROB2")',
        f'ggplot2::ggsave("{_r_path(png_ringkas)}", ringkas, width = 8, height = 4, dpi = 200)',
        f'ggplot2::ggsave("{_r_path(png_traffic)}", traffic, width = 8, height = 4, dpi = 200)',
        'cat("OK\\n")',
    ]) + "\n"
    skrip.write_text(isi, encoding="utf-8")
    return skrip, [png_ringkas, png_traffic]


def buat_grafik_robvis(p: Path) -> dict:
    """Buat PNG robvis otomatis lewat Rscript. Melempar ValueError dengan pesan yang bisa dibaca orang awam."""
    if not buat(p)["csv"]:                         # selalu dibangun ulang dari penilaian terbaru
        raise ValueError("Grafik robvis hanya untuk studi yang dinilai dengan RoB 2 (uji acak pada manusia) dengan lima domain. "
                         "Saat ini tidak ada studi seperti itu. Tabel berwarna untuk alat lain ada di RISIKO_BIAS_PER_INSTRUMEN.docx.")
    rs = _cari_rscript()
    if not rs:
        raise ValueError("Rscript tidak ditemukan. Pasang R dari cran.r-project.org, lalu coba lagi. "
                         "Jika sudah terpasang, pastikan folder bin R ada di PATH.")
    skrip, png = tulis_skrip_robvis(p)
    try:
        hasil = subprocess.run([rs, "--vanilla", str(skrip)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError(f"Gagal menjalankan R: {e}") from e
    if hasil.returncode != 0 or not all(f.exists() for f in png):
        ekor = "\n".join((hasil.stdout + hasil.stderr).strip().splitlines()[-8:])
        if "robvis belum terpasang" in ekor or "robvis" in ekor and "there is no package" in ekor:
            raise ValueError("Paket robvis belum terpasang di R. Jalankan sekali di R: install.packages(\"robvis\"), lalu coba lagi.")
        raise ValueError("R gagal membuat grafik. Keluaran terakhir:\n" + ekor)
    return {"png": png, "rscript": rs}
