# -*- coding: utf-8 -*-
"""Tabel dan gambar risiko bias untuk naskah: satu tabel lampu lalu lintas per alat (DOCX), gambarnya (PNG dan SVG),
lampiran rinci per studi, dan CSV robvis untuk RoB 2. Sumber: KERJA/R<ID>.json. Tidak ada jaringan."""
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

from nrw import berkas, docx_ringkas, gambar, keputusan, rob

KERJA = Path("04_EXTRACTION") / "RISIKO_BIAS"
BERKAS_RID = re.compile(r"^R[0-9A-Fa-f]+\.json$")

HIJAU, KUNING, MERAH, ABU = "2E9E5B", "F2B134", "D64545", "9AA5B1"
TANDA = {HIJAU: "+", KUNING: "\u2013", MERAH: "\u00d7", ABU: "?"}      # arti warna tetap terbaca bila dicetak hitam putih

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
_PETA_MUTU = {"baik": HIJAU, "sedang": KUNING, "sebagian": KUNING, "kurang": MERAH, "memadai": HIJAU, "sebagian memadai": KUNING, "kurang memadai": KUNING, "tidak memadai": MERAH, "yes": HIJAU, "partly": KUNING, "partially": KUNING, "no": MERAH, "ada": HIJAU, "unclear": ABU, "na": ABU, "tidak berlaku": ABU}


def warna_untuk(teks: str, alat: str = "", keseluruhan: bool = False) -> str | None:
    s = re.sub(r"\s+risk(?: of bias)?$", "", str(teks).strip().lower())
    if alat in ("SANRA", "QUIN") and not keseluruhan:                        # skor per item: 2 baik, 1 sebagian, 0 kurang
        return {"2": HIJAU, "1": KUNING, "0": MERAH}.get(s, ABU if alat == "QUIN" and s in ("na", "tidak berlaku") else None)
    if alat == "AMSTAR 2" and keseluruhan:
        return _PETA_AMSTAR.get(s)
    return _PETA.get(s) or _PETA_MUTU.get(s)


def _baca_studi(p: Path) -> list[dict]:
    hasil = []
    for f in keputusan.berkas_aktif(p, KERJA):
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
    """Label pendek: nama belakang penulis pertama dan tahun, misalnya 'Efendi dkk. (2022)'."""
    s = str(d.get("studi") or d.get("record_id", "")).strip()
    m = re.search(r"\((\d{4})\)", s)
    depan = s.split("(")[0].strip().rstrip(",").strip()
    nama = berkas.marga(depan) if len(depan.replace("et al.", "").split(",")[0].split()) <= 7 else ""      # lebih dari itu biasanya judul, bukan nama orang
    if not nama:                                     # metadata tanpa penulis: pakai awal judulnya
        nama = " ".join(str(d.get("judul") or d.get("record_id", "")).split()[:4])
    if "," in depan or "et al" in depan:
        nama += " dkk."
    return f"{nama} ({m.group(1)})" if m else (nama or str(d.get("record_id", "")))


LEGENDA = {"QUIN": "+ skor 2; \u2013 skor 1; \u00d7 skor 0; ? tidak berlaku", "SANRA": "+ skor 2; \u2013 skor 1; \u00d7 skor 0", "AMSTAR 2": "+ ya; \u2013 sebagian ya; \u00d7 tidak; ? tidak berlaku",
           "RoB 2": "+ rendah; \u2013 ada kekhawatiran; \u00d7 tinggi; ? tidak ada informasi", "ROBINS-I": "+ rendah; \u2013 sedang; \u00d7 serius atau kritis; ? tidak ada informasi",
           "Daftar mutu kustom": "+ ya; \u2013 sebagian; \u00d7 tidak; ? tidak jelas atau tidak berlaku", "Daftar mutu umum": "+ ya; \u2013 sebagian; \u00d7 tidak; ? tidak jelas atau tidak berlaku"}
NAMA_ALAT = rob.NAMA_ALAT


def label_unik(studi: list[dict]) -> dict[str, str]:
    """record_id -> label. Penulis dan tahun yang sama dibedakan dengan huruf: 2024a, 2024b."""
    per = defaultdict(list)
    for d in sorted(studi, key=lambda d: str(d.get("record_id", ""))):
        per[_label_studi(d)].append(str(d.get("record_id", "")))
    return {rid: re.sub(r"\)$", f"{chr(97 + i)})", label) if len(ids) > 1 and i < 26 else label for label, ids in per.items() for i, rid in enumerate(ids)}


def kelompok_alat(p: Path) -> list[dict]:
    """[{alat, domain: {no: nama}, baris: [(label, {no: nilai}, keseluruhan)]}] dari semua studi yang sudah dinilai."""
    kel: dict = defaultdict(list)
    studi = _baca_studi(p)
    label = label_unik(studi)
    for d in studi:
        kel[str(d.get("alat") or "lainnya")].append(d)
    hasil = []
    for alat in sorted(kel):
        doms: dict = {}
        baris = []
        for d in sorted(kel[alat], key=lambda d: _label_studi(d).lower()):
            nilai = {}
            for dom in d.get("domain", []):
                if isinstance(dom, dict) and str(dom.get("domain_no", "")).isdigit():
                    doms.setdefault(int(dom["domain_no"]), str(dom.get("nama", "")))
                    nilai[int(dom["domain_no"])] = str(dom.get("penilaian_domain", "") or "").strip()
            baris.append((label.get(str(d.get("record_id", "")), _label_studi(d)), nilai, str(d.get("penilaian_keseluruhan") or "").strip()))
        hasil.append({"alat": alat, "nama": NAMA_ALAT.get(alat, alat), "domain": dict(sorted(doms.items())), "baris": baris})
    return hasil


# ------------------------------------------------------------ DOCX
def _sel(teks: str, lebar: int, isi: str = "", tebal=False, warna="222222", rata="center", u=18, garis="") -> str:
    b = "".join(f'<w:{s} w:val="{"single" if garis or isi else "nil"}" w:sz="{12 if isi else 4}" w:space="0" w:color="{"FFFFFF" if isi else garis}"/>' for s in ("top", "left", "bottom", "right"))
    if garis and not isi:
        b = f'<w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="{garis}"/><w:right w:val="nil"/>'
    return (f'<w:tc><w:tcPr><w:tcW w:w="{lebar}" w:type="dxa"/><w:tcBorders>{b}</w:tcBorders>{f"<w:shd w:val={chr(34)}clear{chr(34)} w:color={chr(34)}auto{chr(34)} w:fill={chr(34)}{isi}{chr(34)}/>" if isi else ""}'
            f'<w:vAlign w:val="center"/></w:tcPr><w:p><w:pPr><w:spacing w:before="30" w:after="30"/><w:jc w:val="{rata}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
            f'{"<w:b/>" if tebal else ""}<w:color w:val="{warna}"/><w:sz w:val="{u}"/></w:rPr><w:t xml:space="preserve">{docx_ringkas.escape(teks)}</w:t></w:r></w:p></w:tc>')


def _p(teks: str, u=18, tebal=False, setelah=60, lanjut=False) -> str:
    return (f'<w:p><w:pPr>{"<w:keepNext/>" if lanjut else ""}<w:spacing w:before="60" w:after="{setelah}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
            f'{"<w:b/>" if tebal else ""}<w:sz w:val="{u}"/></w:rPr><w:t xml:space="preserve">{docx_ringkas.escape(teks)}</w:t></w:r></w:p>')


def _tabel_ubin(k: dict, nomor: int) -> str:
    """Satu tabel: studi di baris, domain di kolom, setiap sel berwarna dengan tanda."""
    alat, no = k["alat"], list(k["domain"])
    l_studi, l_akhir = 3000, 1900
    l_dom = min(780, (15600 - l_studi - l_akhir) // max(1, len(no)))
    kolom = [l_studi] + [l_dom] * len(no) + [l_akhir]
    garis = "BFC5CC"
    kepala = _sel("Studi", l_studi, tebal=True, rata="left", garis="333333") + "".join(_sel(f"D{n}", l_dom, tebal=True, garis="333333") for n in no) + _sel("Keseluruhan", l_akhir, tebal=True, garis="333333")
    baris = [f'<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>{kepala}</w:tr>']
    for label, nilai, akhir in k["baris"]:
        sel = _sel(label, l_studi, rata="left", garis=garis)
        for n in no:
            c = warna_untuk(nilai.get(n, ""), alat)
            sel += _sel(TANDA[c], l_dom, c, True, "FFFFFF", u=20) if c else _sel(nilai.get(n, "") or "\u2013", l_dom, garis=garis)
        c = warna_untuk(akhir, alat, True)
        sel += _sel(akhir or "belum lengkap", l_akhir, c or "", bool(c), "FFFFFF" if c else "222222", garis="" if c else garis)
        baris.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{sel}</w:tr>")
    grid = "".join(f'<w:gridCol w:w="{x}"/>' for x in kolom)
    dom = "; ".join(f"D{n}: {nama}" for n, nama in k["domain"].items() if nama)
    return (_p(f"Tabel {nomor}. Penilaian risiko bias: {k['nama']} ({len(k['baris'])} studi)", 20, True, 80, True)
            + f'<w:tbl><w:tblPr><w:tblW w:w="{sum(kolom)}" w:type="dxa"/><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(baris)}</w:tbl>'
            + _p(f"Tanda: {LEGENDA.get(alat, '+ rendah; ? tidak jelas; ' + chr(215) + ' tinggi')}.", 16, setelah=20) + _p(dom + ".", 16, setelah=320))


# ------------------------------------------------------------ gambar
def _gambar(k: dict) -> gambar.Kanvas:
    """Gambar lampu lalu lintas dan ringkasan persentase per domain, untuk satu alat."""
    alat, no, n = k["alat"], list(k["domain"]), len(k["baris"])
    kiri = max(120, max(gambar.lebar_teks(b[0], 10) for b in k["baris"]) + 24)
    lk, lb, atas = 34, 22, 58
    akhir_x = kiri + lk * len(no) + 58
    lebar = max(akhir_x + 70, 520)
    ket = [b for m, nama in k["domain"].items() for b in gambar.bungkus(f"D{m}: {nama}", lebar - 30, 9)]
    y_bar = atas + lb * n + 34
    tinggi_bar = 18 * (len(no) + any(warna_untuk(b[2], alat, True) for b in k["baris"])) + 26
    g = gambar.Kanvas(lebar, y_bar + tinggi_bar + 24 + 13 * (len(ket) + 1) + 16)
    g.teks(15, 24, f"{k['nama']} (n = {n})", 13, True)
    for j, m in enumerate(no):
        g.teks(kiri + lk * (j + 0.5), atas - 8, f"D{m}", 10, True, rata="tengah")
    g.teks(akhir_x, atas - 8, "Keseluruhan", 10, True, rata="tengah")
    for i, (label, nilai, akhir) in enumerate(k["baris"]):
        y = atas + lb * i
        if i % 2 == 0:
            g.kotak(10, y, lebar - 20, lb, "#F4F6F8", "#F4F6F8", 0)
        g.teks(15, y + 15, label, 10)
        for j, m in enumerate(no):
            c = warna_untuk(nilai.get(m, ""), alat)
            if c:
                g.bulat(kiri + lk * (j + 0.5), y + lb / 2, 8, "#" + c)
                g.teks(kiri + lk * (j + 0.5), y + lb / 2 + 4, TANDA[c], 11, True, "#FFFFFF", "tengah")
        c = warna_untuk(akhir, alat, True)
        if c:
            g.kotak(akhir_x - 42, y + 3, 84, lb - 6, "#" + c, "#" + c, 0, 7)
        g.teks(akhir_x, y + 15, akhir or "belum lengkap", 9, bool(c), "#FFFFFF" if c else "#444444", "tengah")
    g.teks(15, y_bar, "Persentase studi per domain", 10.5, True)
    x0, lw = 105, lebar - 125
    ada_akhir = any(warna_untuk(b[2], alat, True) for b in k["baris"])
    for i, m in enumerate([*no, None] if ada_akhir else no):
        y, x = y_bar + 10 + 18 * i, x0
        g.teks(15, y + 11, f"D{m}" if m else "Keseluruhan", 9.5, m is None)
        nilai = [warna_untuk(b[1].get(m, "") if m else b[2], alat, m is None) for b in k["baris"]]
        for c in (HIJAU, KUNING, ABU, MERAH):
            w = lw * nilai.count(c) / n
            if w:
                g.kotak(x, y, w, 13, "#" + c, "#FFFFFF", 0.8)
                if w > 30:
                    g.teks(x + w / 2, y + 10, f"{nilai.count(c) * 100 / n:.0f}%", 8.5, True, "#FFFFFF", "tengah")
                x += w
    y = y_bar + tinggi_bar + 14
    g.teks(15, y, "Tanda: " + LEGENDA.get(alat, "+ rendah; ? tidak jelas; \u00d7 tinggi"), 9, warna="#333333")
    for i, b in enumerate(ket, 1):
        g.teks(15, y + 13 * i, b, 9, warna="#333333")
    return g


def buat_rinci(p: Path) -> Path:
    """Lampiran: setiap studi menjadi satu tabel berisi pertanyaan, jawaban, dan kutipannya."""
    studi = [d for d in _baca_studi(p) if rob.d_pertanyaan(d)]
    if not studi:
        raise ValueError("Belum ada studi yang dinilai.")
    bagian = []
    for d in sorted(studi, key=lambda d: (str(d.get("alat")), _label_studi(d).lower())):
        rows, warna = [], {}
        for q in rob.d_pertanyaan(d):
            c = warna_untuk(q.get("jawaban", ""), d["alat"]) or {"y": HIJAU, "py": HIJAU, "pn": MERAH, "n": MERAH, "ni": ABU, "na": ABU}.get(str(q.get("jawaban", "")).lower())
            if c:
                warna[(len(rows), 2)] = {HIJAU: "DDF1E4", KUNING: "FCEFD2", MERAH: "F8DCDC", ABU: "E9ECEF"}[c]
            kut = q.get("kutipan") or ""
            rows.append([q.get("no", ""), q.get("teks", ""), q.get("jawaban", ""), (f"\u201c{kut}\u201d" + ("" if q.get("kutipan_terverifikasi") == "ya" else " (tidak ditemukan persis di teks)")) if kut else "\u2013", q.get("catatan", "")])
        bagian.append({"judul": f"{_label_studi(d)}. {d.get('judul', '')}", "headers": ["No", "Pertanyaan", "Jawaban", "Kutipan dari artikel", "Catatan"], "rows": rows, "warna": warna,
                       "bobot": [5, 28, 11, 34, 22], "catatan": f"Alat: {d['alat']}. Desain: {d.get('desain', '')}. Keseluruhan: {d.get('penilaian_keseluruhan') or 'belum lengkap'}."})
    return docx_ringkas.tulis_docx_banyak(p / KERJA / "LAMPIRAN_RISIKO_BIAS.docx", bagian)


def buat(p: Path) -> dict:
    """DOCX satu tabel per alat, gambar PNG dan SVG per alat, dan CSV robvis untuk RoB 2."""
    kel = kelompok_alat(p)
    if not kel:
        raise ValueError("Belum ada studi yang punya penilaian. Jalankan penilaian dulu.")
    kelompok: dict = defaultdict(list)
    for d in _baca_studi(p):
        kelompok[str(d.get("alat") or "lainnya")].append(d)
    lama = [f for n in ("RISIKO_BIAS_RINGKAS.docx", "RISIKO_BIAS_DETAIL.docx", "RISIKO_BIAS_PER_INSTRUMEN.docx") if (f := p / KERJA / n).exists()]
    for f in lama:                                   # tabel dari versi 1.0 dipindah ke cadangan, tidak dihapus
        (p / KERJA / "cadangan").mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(f), str(p / KERJA / "cadangan" / f"{f.stem}_{time.strftime('%Y%m%d_%H%M%S')}.docx"))
        except OSError:
            pass
    jumlah = sum(len(k["baris"]) for k in kel)
    hasil_gambar = [f for k in kel for f in _gambar(k).simpan(p / KERJA / "GAMBAR" / f"RISIKO_BIAS_{re.sub(r'[^A-Z0-9]+', '_', k['nama'].upper())}")[:1]]
    out = docx_ringkas._bungkus(p / KERJA / "TABEL_RISIKO_BIAS.docx", "".join(_tabel_ubin(k, i) for i, k in enumerate(kel, 1)))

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
    return {"docx": out, "csv": csv_out, "gambar": hasil_gambar, "jumlah_studi": jumlah,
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
                         "Saat ini tidak ada studi seperti itu. Tabel berwarna untuk alat lain ada di TABEL_RISIKO_BIAS.docx.")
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
