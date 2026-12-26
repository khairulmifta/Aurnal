"""Menemukan dan mengenali berkas proyek: PDF milik satu studi, isi halaman pertama PDF, dan berkas terbaru.

PDF baru disimpan di 03_SOURCES/PDF dengan nama pendek '<ID> <penulis> <tahun> <judul>.pdf', supaya alamatnya tidak melebihi
batas 260 karakter Windows. PDF dari versi lama tetap ditemukan lewat log unduhan dan kolom pdf_path."""
from __future__ import annotations

import csv
import re
import subprocess
import unicodedata
from pathlib import Path, PureWindowsPath

PDF_DIR = Path("03_SOURCES") / "PDF"
KOTAK = Path("03_SOURCES") / "TARUH_PDF_DI_SINI"
ARSIP_PDF = Path("03_SOURCES") / "PDF_ARSIP"
TEKS_DIR = Path("04_EXTRACTION") / "TEXT_FOR_SIMILARITY"
MAKS_ALAMAT = 240                                          # batas aman; Windows menolak alamat 260 karakter atau lebih
ID = re.compile(r"R[0-9A-F]{8}")


def _polos(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode("ascii")


def marga(penulis: str) -> str:
    """Nama belakang penulis pertama. 'Efendi M' dan 'Muhammad Efendi' sama-sama menjadi 'Efendi'."""
    kata = re.sub(r"\bet al\.?|^[\d*\W]+", "", penulis or "").split(",")[0].split()
    if not kata:
        return ""
    if len(kata) > 1 and len(kata[-1].rstrip(".")) <= 2:       # bentuk 'Marga Inisial'
        return " ".join(k for k in kata[:-1] if len(k.rstrip(".")) > 1) or kata[0]
    return kata[-1]


def nama_pdf(rec: dict, maks: int = 80) -> str:
    """'R7C77725A Satria 2021 A Mini Review of Antibacterial Activities.pdf'"""
    judul = " ".join(re.sub(r"[^A-Za-z0-9 -]+", " ", _polos(rec.get("title", ""))).split())
    dasar = " ".join(x for x in (rec["record_id"], re.sub(r"[^A-Za-z-]", "", _polos(marga(rec.get("authors") or ""))) or "Anon", str(rec.get("year") or "nd"), judul) if x)
    return dasar[:maks - 4].strip(" -") + ".pdf"


def tujuan_pdf(p: Path, rec: dict) -> Path:
    """Alamat simpan PDF. Nama dipendekkan bila folder proyek sudah dalam; ID selalu utuh."""
    folder = Path(p) / PDF_DIR
    return folder / nama_pdf(rec, max(24, min(80, MAKS_ALAMAT - len(str(folder)) - 1)))


def _baris(f: Path) -> list[dict]:
    if not f.exists():
        return []
    try:
        with f.open(encoding="utf-8-sig", newline="") as h:
            return list(csv.DictReader(h))
    except (OSError, csv.Error):
        return []


def _lokal(p: Path, alamat: str) -> Path | None:
    """Alamat di log lama bisa berupa alamat Windows penuh dari tempat lain; yang dipakai bagian setelah 03_SOURCES."""
    bagian = PureWindowsPath(alamat).parts
    if "03_SOURCES" in bagian:
        return Path(p).joinpath(*bagian[bagian.index("03_SOURCES"):])
    return Path(alamat) if alamat else None


def indeks_pdf(p: Path) -> dict[str, Path]:
    """record_id -> PDF. Folder baru didahulukan, lalu log unduhan manual, lalu log unduhan otomatis."""
    p, hasil = Path(p), {}
    for f in sorted((p / PDF_DIR).glob("*.pdf")) if (p / PDF_DIR).is_dir() else []:
        m = ID.match(f.name)
        if m:
            hasil[m.group(0)] = f
    for log, kolom in (("MANUAL_ACCESS_LOG.csv", "pdf_path"), ("OA_DOWNLOAD_LOG.csv", "path")):
        for r in reversed(_baris(p / "03_SOURCES" / log)):
            rid, f = r.get("record_id", ""), _lokal(p, r.get(kolom, ""))
            if rid and rid not in hasil and f and "downloaded" in (r.get("outcome"), r.get("result")) and f.is_file():
                hasil[rid] = f
    for f in (p / "03_SOURCES").rglob("*.pdf") if (p / "03_SOURCES").is_dir() else []:
        m = ID.search(f.name)
        if m and m.group(0) not in hasil and ARSIP_PDF.name not in f.parts:
            hasil[m.group(0)] = f
    return hasil


def cari_teks_file(p: Path, rid: str) -> Path | None:
    folder = Path(p) / TEKS_DIR
    if (folder / f"{rid}.txt").exists():
        return folder / f"{rid}.txt"
    lain = sorted(folder.glob(f"*{rid}*.txt")) if folder.is_dir() else []
    return lain[0] if lain else None


# ------------------------------------------------------------ mengenali isi PDF
def halaman_awal(pdf: Path, n: int = 2) -> str:
    """Teks beberapa halaman pertama. Kosong bila PDF hasil pindai atau rusak."""
    from .common import find_exe, modul_pdf
    pustaka = modul_pdf()
    if pustaka:
        try:
            with pustaka.open(str(pdf)) as d:
                return "\n".join(d[i].get_text("text") for i in range(min(n, d.page_count)))
        except Exception:  # noqa: BLE001 - PDF rusak
            return ""
    alat = find_exe("pdftotext", Path(__file__).resolve().parent.parent)
    if not alat:
        return ""
    try:
        return subprocess.run([alat, "-l", str(n), "-enc", "UTF-8", str(pdf), "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
    except (OSError, subprocess.SubprocessError):
        return ""


_UMUM = set("with from that this their using based among between into the and for terhadap dengan pada untuk dari dan yang sebagai secara dalam".split())


def _kata(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", _polos(s).lower()).split()


def skor_isi(teks: str, rec: dict) -> float:
    """Kecocokan isi PDF dengan satu rekaman. 0 sampai 0,95 = bagian kata judul yang ada; di atas 1 = judulnya tertulis utuh
    (judul yang lebih panjang lebih meyakinkan); 2 = DOI-nya juga sama."""
    judul = [w for w in _kata(rec.get("title", "")) if len(w) > 3 and w not in _UMUM]
    rapat, utuh = "".join(_kata(teks[:6000])), "".join(_kata(rec.get("title", "")))
    skor = 0.0
    if judul:
        ada = set(_kata(teks[:6000]))
        skor = 0.95 * sum(w in ada or (len(w) > 5 and w in rapat) for w in judul) / len(judul)
        if len(judul) >= 3 and utuh[:120] in rapat:
            skor = 1 + min(len(utuh), 200) / 400
    doi = re.sub(r"[^a-z0-9]", "", (rec.get("doi") or "").lower())
    if len(doi) >= 8 and doi in rapat and skor >= 0.3:
        skor = 2.0
    return skor


def kenali(teks: str, antrean: list[dict]) -> list[tuple[float, dict]]:
    """Rekaman yang paling cocok dengan isi PDF, terbaik lebih dulu."""
    return sorted(((skor_isi(teks, r), r) for r in antrean), key=lambda x: -x[0])[:5] if teks.strip() else []


def yakin(calon: list[tuple[float, dict]]) -> dict | None:
    """Rekaman yang bisa dipasangkan tanpa bertanya: skornya tinggi dan jelas di atas calon kedua."""
    if not calon or calon[0][0] < 0.8:
        return None
    selisih = calon[0][0] - calon[1][0] if len(calon) > 1 else 1
    return calon[0][1] if selisih >= (0.02 if calon[0][0] > 1 else 0.15) else None


# ------------------------------------------------------------ berkas terbaru
def naskah_terbaru(p: Path) -> Path | None:
    """Naskah DOCX yang paling baru diubah di 09_NASKAH. Kerangka, draf mentah, dan berkas sementara Word dilewati."""
    calon = [f for f in (Path(p) / "09_NASKAH").glob("*.docx") if not f.name.startswith(("~$", "KERANGKA", "PEMBAHASAN_DRAFT"))]
    return max(calon, key=lambda f: f.stat().st_mtime, default=None)
