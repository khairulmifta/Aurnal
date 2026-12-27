"""Tahap 10: pemeriksa sitasi gaya Vancouver untuk naskah DOCX (atau TXT/MD).

Yang diperiksa (tanpa jaringan, tanpa mengarang data):
- sitasi dalam teks memakai nomor: [1], [1,3], [2-4], atau superskrip (vertAlign superscript di DOCX);
- nomor dipakai sesuai urutan kemunculan pertama (1, 2, 3, ...);
- setiap nomor sitasi ada di daftar pustaka, dan setiap referensi disitasi;
- format entri jurnal: Penulis AB, ... Judul. Jurnal. Tahun;Vol(Nomor):Halaman. doi:...
- gaya Harvard/APA (contoh "Qiao dkk., 2023" atau "(2023)") ditandai sebagai galat;
- referensi ganda (DOI atau judul sama) ditandai.

Hasil hanya saran untuk diperiksa penulis. Program tidak memperbaiki naskah dan tidak mengambil metadata dari internet.
"""
from __future__ import annotations

import csv
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
DI_TABEL = "\x03"                       # paragraf di dalam tabel: "Ifora dkk., 2022" di kolom penulis bukan sitasi Harvard
SUP_A, SUP_B = "\x01", "\x02"          # penanda awal/akhir teks superskrip
JUDUL_DAFTAR = re.compile(r"^\s*(daftar\s+pustaka|referensi|references|daftar\s+referensi|bibliography)\s*:?\s*$", re.I)
ENTRI = re.compile(r"^\s*(\d{1,3})[\.\)]\s+(.+)$")
SITASI_KURUNG = re.compile(r"\[(\d[\d,\s\u2013\-]*)\]")
SITASI_SUP = re.compile(SUP_A + r"(\d[\d,\s\u2013\-]*)" + SUP_B)
HARVARD_TEKS = re.compile(r"\b[A-Z][A-Za-z'\-]+(?: dkk\.| et al\.| dan [A-Z][a-z]+)?,\s*(?:19|20)\d{2}[a-z]?(?=" + SUP_A + r"|[\s;,.)]|$)")
TAHUN_SUP = re.compile(r"(?:19|20)\d{2}" + SUP_A)   # tahun langsung diikuti nomor superskrip
HARVARD_TAHUN_MENEMPEL = re.compile(r"\b(?:19|20)\d{2}(\d{1,3})\b")   # "202319": tahun + nomor sitasi menempel
TAHUN = re.compile(r"\b(19|20)\d{2}\b")
JURNAL_BARU = re.compile(r"\b(19|20)\d{2}\s*;\s*\d+")                 # Tahun;Volume
DOI = re.compile(r"\b(?:doi:\s*|https?://doi\.org/)(10\.\d{4,9}/\S+)", re.I)


def _teks_paragraf_docx(p) -> str:
    bagian = []
    for r in p.iter(f"{{{NS['w']}}}r"):
        t = "".join(x.text or "" for x in r.iter(f"{{{NS['w']}}}t"))
        if not t:
            continue
        sup = r.find("w:rPr/w:vertAlign", NS)
        if sup is not None and sup.get(f"{{{NS['w']}}}val") == "superscript":
            bagian.append(f"{SUP_A}{t}{SUP_B}")
        else:
            bagian.append(t)
    return "".join(bagian)


def baca_paragraf(path: Path) -> list[str]:
    """Paragraf teks dari DOCX (dengan penanda superskrip), TXT, atau MD."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
        w = f"{{{NS['w']}}}"
        di_tabel = {id(p) for t in root.iter(w + "tbl") for p in t.iter(w + "p")}
        return [(DI_TABEL if id(p) in di_tabel else "") + _teks_paragraf_docx(p) for p in root.iter(w + "p")]
    return path.read_text(encoding="utf-8-sig").splitlines()


def pisah_naskah(paragraf: list[str]) -> tuple[list[str], list[str]]:
    """Bagi menjadi (teks isi, daftar pustaka). Daftar pustaka dimulai dari judul 'Daftar Pustaka'."""
    for i, p in enumerate(paragraf):
        if JUDUL_DAFTAR.match(re.sub(SUP_A + "|" + SUP_B, "", p)):
            sisa = paragraf[i + 1:]
            akhir = next((j for j, x in enumerate(sisa) if re.match(r"^\s*LAMPIRAN\b", x)), len(sisa))
            return paragraf[:i], sisa[:akhir]
    return paragraf, []


def bersihkan(s: str) -> str:
    return s.replace(DI_TABEL, "").replace(SUP_A, "").replace(SUP_B, "")


def ambil_daftar(bagian_pustaka: list[str]) -> tuple[dict[int, str], list[str]]:
    """Kembalikan ({nomor: teks entri}, baris yang tidak berbentuk entri bernomor)."""
    entri: dict[int, str] = {}
    lain: list[str] = []
    terakhir = None
    for baris in bagian_pustaka:
        t = bersihkan(baris).strip()
        if not t:
            continue
        m = ENTRI.match(t)
        if m and int(m.group(1)) not in entri:
            terakhir = int(m.group(1))
            entri[terakhir] = m.group(2).strip()
        elif terakhir is not None and m is None and entri:
            entri[terakhir] += " " + t          # entri yang terbelah dua paragraf
        else:
            lain.append(t)
    return entri, lain


def angka_dari_sitasi(isi: str) -> list[int]:
    angka: list[int] = []
    for m in SITASI_KURUNG.finditer(isi):
        angka += _rentang(m.group(1))
    for m in SITASI_SUP.finditer(isi):
        angka += _rentang(m.group(1))
    return angka


def _rentang(teks: str) -> list[int]:
    hasil: list[int] = []
    for bagian in re.split(r",", teks):
        bagian = bagian.strip().replace("\u2013", "-")
        if not bagian:
            continue
        if "-" in bagian:
            a, _, b = bagian.partition("-")
            if a.strip().isdigit() and b.strip().isdigit() and int(a) <= int(b) <= int(a) + 200:
                hasil += list(range(int(a), int(b) + 1))
        elif bagian.isdigit():
            hasil.append(int(bagian))
    return hasil


def urutan_pertama(isi: list[str]) -> list[int]:
    urut: list[int] = []
    for p in isi:
        for n in _urutan_dalam_paragraf(p):
            if n not in urut:
                urut.append(n)
    return urut


def _urutan_dalam_paragraf(p: str) -> list[int]:
    pos = []
    for m in SITASI_KURUNG.finditer(p):
        pos += [(m.start(), n) for n in _rentang(m.group(1))]
    for m in SITASI_SUP.finditer(p):
        pos += [(m.start(), n) for n in _rentang(m.group(1))]
    return [n for _, n in sorted(pos)]


def periksa_entri(nomor: int, teks: str) -> list[tuple[str, str, str]]:
    """Daftar (tingkat, kode, pesan) untuk satu entri referensi."""
    temuan: list[tuple[str, str, str]] = []
    if re.search(r"\(\s*(19|20)\d{2}[a-z]?\s*\)", teks) or re.search(r"\bdkk\.?\b", teks, re.I):
        temuan.append(("ERROR", "GAYA_HARVARD", "Entri memakai gaya Harvard/APA (tahun dalam kurung atau 'dkk.'). Vancouver memakai 'Penulis AB, ...' dengan tahun tanpa kurung."))
    bagian = teks.split(". ")
    if not teks.rstrip().endswith(".") and not re.search(r"(?:doi:\s*|doi\.org/)\S+$", teks.rstrip(), re.I):
        temuan.append(("WARN", "TITIK_AKHIR", "Entri tidak diakhiri titik."))
    if not TAHUN.search(teks):
        temuan.append(("ERROR", "TAHUN_HILANG", "Tahun terbit tidak ditemukan."))
    sebelum = re.split(r",?\s*\bet al\b", teks, maxsplit=1, flags=re.I)[0]
    if re.search(r"\bet al\.?", teks, re.I) and sebelum.count(",") + 1 != 6:
        temuan.append(("INFO", "ET_AL", "Entri memakai 'et al.'. Vancouver mencantumkan enam penulis pertama lalu 'et al.' (periksa jumlah penulis)."))
    jumlah_penulis = len([b for b in re.split(r",\s*", bagian[0]) if re.match(r"^[A-Z][A-Za-z'\-]+(?: [A-Za-z'\-]+)?\s+[A-Z]{1,4}$", b.strip())]) if bagian else 0
    if jumlah_penulis > 6 and not re.search(r"\bet al\.?", teks, re.I):
        temuan.append(("ERROR", "PENULIS_LEBIH_6", f"Ada {jumlah_penulis} penulis tanpa 'et al.'. Vancouver: enam penulis pertama, lalu 'et al.'."))
    if re.search(r"\b[A-Z][a-z]+ [A-Z]\.[A-Z]\.", teks):
        temuan.append(("WARN", "INISIAL_TITIK", "Inisial memakai titik (contoh 'A.B.'). Vancouver menulis inisial tanpa titik: 'AB'."))
    if JURNAL_BARU.search(teks):
        if not re.search(r":\s*\d+[\-\u2013]?\d*", teks) and not re.search(r"\be\d{4,}", teks):
            temuan.append(("WARN", "HALAMAN", "Halaman tidak terbaca (format 'Tahun;Vol(No):hal'). Periksa halaman atau nomor elektronik."))
    elif "LENGKAPI" in teks or ((re.search(r"\(\s*\d+\s*\)", teks) or ";" in teks) and not DOI.search(teks)):
        temuan.append(("WARN", "FORMAT_JURNAL", "Format 'Tahun;Vol(Nomor):Halaman' tidak terbaca. Periksa pola jurnal."))
    if not DOI.search(teks):
        temuan.append(("INFO", "DOI_TIDAK_ADA", "DOI tidak ditemukan. Tambahkan jika artikel punya DOI (disarankan)."))
    return temuan


def _kunci_duplikat(teks: str) -> str:
    m = DOI.search(teks)
    if m:
        return "doi:" + m.group(1).lower().rstrip(".")
    return "judul:" + re.sub(r"[^a-z0-9]", "", teks.lower())[:60]


def periksa_file(path: Path) -> dict:
    paragraf = baca_paragraf(path)
    isi, pustaka = pisah_naskah(paragraf)
    refs, lain = ambil_daftar(pustaka)
    isi_teks = [bersihkan(p) for p in isi]
    cites_urut = urutan_pertama(isi)
    semua_sitasi = [n for p in isi for n in _urutan_dalam_paragraf(p)]
    temuan: list[tuple[str, str, str]] = []

    if not pustaka:
        temuan.append(("ERROR", "DAFTAR_TIDAK_ADA", "Judul 'Daftar Pustaka' tidak ditemukan. Tambahkan judul itu sebelum daftar referensi."))
    if not semua_sitasi:
        temuan.append(("ERROR", "SITASI_TIDAK_ADA", "Tidak ada sitasi bernomor dalam teks (format [1] atau superskrip)."))
    for p in isi:                                   # teks mentah, dengan penanda superskrip
        if p.startswith(DI_TABEL):
            continue
        for m in HARVARD_TEKS.finditer(p):
            sup = "" if not TAHUN_SUP.search(p[m.start():m.end() + 8]) else " diikuti nomor superskrip"
            temuan.append(("ERROR", "SITASI_HARVARD", f"Sitasi gaya Harvard dalam teks: '{bersihkan(m.group(0))}'{sup}. Vancouver memakai nomor sitasi saja."))
        if TAHUN_SUP.search(p) and not HARVARD_TEKS.search(p):
            m = TAHUN_SUP.search(p)
            temuan.append(("WARN", "NOMOR_MENEMPEL_TAHUN", f"Nomor superskrip menempel pada tahun ('{bersihkan(m.group(0))}'). Periksa apakah itu sitasi."))
    if lain:
        temuan.append(("INFO", "BARIS_LAIN", f"{len(lain)} baris di bagian daftar pustaka tidak bernomor (diabaikan, periksa manual)."))

    nomor_ada = sorted(refs)
    if nomor_ada and nomor_ada != list(range(1, len(nomor_ada) + 1)):
        temuan.append(("ERROR", "NOMOR_DAFTAR", f"Nomor daftar pustaka tidak berurutan 1..{len(nomor_ada)}: {nomor_ada}"))
    for n in sorted(set(semua_sitasi) - set(refs)):
        temuan.append(("ERROR", "SITASI_TANPA_DAFTAR", f"Sitasi [{n}] tidak punya entri di daftar pustaka."))
    for n in sorted(set(refs) - set(semua_sitasi)):
        temuan.append(("WARN", "DAFTAR_TIDAK_DISITASI", f"Referensi {n} tidak pernah disitasi dalam teks."))
    harap = 1
    for n in cites_urut:
        if n == harap:
            harap += 1
            continue
        temuan.append(("ERROR", "URUTAN_SITASI", f"Sitasi [{n}] muncul pertama kali ketika seharusnya [{harap}]. Nomor sitasi harus dinomori menurut kemunculan pertama dalam teks."))
        break

    baris: list[dict] = []
    kunci: dict[str, int] = {}
    for n in sorted(refs):
        t = refs[n]
        t_temuan = periksa_entri(n, t)
        k = _kunci_duplikat(t)
        if k in kunci:
            t_temuan.append(("WARN", "DUPLIKAT", f"Sama dengan referensi {kunci[k]} (DOI atau judul sama)."))
        else:
            kunci[k] = n
        for lvl, kode, pesan in t_temuan:
            temuan.append((lvl, kode, f"[{n}] {pesan}"))
        status = "ERROR" if any(l == "ERROR" for l, _, _ in t_temuan) else ("WARN" if any(l == "WARN" for l, _, _ in t_temuan) else "OK")
        baris.append({"nomor": n, "status": status, "disitasi": n in semua_sitasi, "teks": t,
                      "masalah": "; ".join(p for _, _, p in t_temuan)})
    cnt = {l: sum(1 for x in temuan if x[0] == l) for l in ("ERROR", "WARN", "INFO")}
    return {"file": str(path), "referensi": len(refs), "sitasi_unik": len(set(semua_sitasi)),
            "urutan": cites_urut, "temuan": temuan, "baris": baris, "jumlah": cnt}


def tulis_csv(hasil: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["nomor", "status", "disitasi", "masalah", "teks"])
        w.writeheader()
        for b in hasil["baris"]:
            w.writerow(b)
    return out


def tulis_laporan_md(hasil: dict) -> str:
    j = hasil["jumlah"]
    out = [f"# Pemeriksaan sitasi Vancouver", "", f"File: {hasil['file']}", "",
           f"- Referensi: {hasil['referensi']}", f"- Nomor sitasi unik dalam teks: {hasil['sitasi_unik']}",
           f"- Urutan kemunculan pertama: {hasil['urutan']}",
           f"- Galat: {j['ERROR']}, peringatan: {j['WARN']}, info: {j['INFO']}", "", "## Temuan", ""]
    if not hasil["temuan"]:
        out.append("Tidak ada temuan.")
    for lvl, kode, pesan in hasil["temuan"]:
        out.append(f"- **{lvl}** `{kode}`: {pesan}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------ perbaikan
def perbaiki(ctx, src: Path, p: Path | None = None) -> dict:
    """Perbaiki daftar pustaka dan nomor sitasi, lalu simpan sebagai berkas baru. Teks naskah lain tidak disentuh.
    Entri yang bermasalah ditulis ulang dari metadata DOI atau judulnya; nomor diurutkan menurut kemunculan pertama."""
    from . import docx_ringkas, ekspor, metadata
    with zipfile.ZipFile(src) as z:
        x = z.read("word/document.xml").decode("utf-8")
    pola = re.compile(r"<w:p(?: [^>]*)?(?<!/)>.*?</w:p>", re.S)

    def polos(s): return "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", s))
    from xml.sax.saxutils import escape, unescape
    ps = list(pola.finditer(x))
    awal = next((i for i, m in enumerate(ps) if JUDUL_DAFTAR.match(unescape(polos(m.group(0))))), None)
    if awal is None:
        raise ValueError("Judul 'Daftar Pustaka' tidak ditemukan.")
    entri = {}
    for m in ps[awal + 1:]:
        t = unescape(polos(m.group(0))).strip()
        if re.match(r"^LAMPIRAN\b", t):
            break
        if e := ENTRI.match(t):
            entri[int(e.group(1))] = (m, e.group(2))
    isi_akhir = ps[awal].start()
    # nomor baru menurut kemunculan pertama
    isi = [p_ for p_ in pisah_naskah(baca_paragraf(src))[0]]
    urut = [n for n in urutan_pertama(isi) if n in entri]
    peta = {n: i for i, n in enumerate(urut + [n for n in sorted(entri) if n not in urut], 1)}

    def nomor(s: str) -> str:
        n, out = sorted({peta[k] for k in _rentang(s) if k in peta}), []
        for k in n:
            if out and k == out[-1][1] + 1:
                out[-1][1] = k
            else:
                out.append([k, k])
        return ",".join(str(a) if a == b else f"{a},{b}" if b == a + 1 else f"{a}-{b}" for a, b in out) or s

    def run(m):
        r = m.group(0)
        if "superscript" in r:
            return re.sub(r"(<w:t(?: [^>]*)?>)(\s*\d[\d,\s\u2013-]*)(</w:t>)", lambda k: k.group(1) + nomor(k.group(2)) + k.group(3), r)
        return re.sub(r"\[(\d[\d,\s\u2013-]*)\]", lambda k: f"[{nomor(k.group(1))}]", r)
    berubah = any(a != b for a, b in peta.items())
    badan = re.sub(r"<w:r(?: [^>]*)?>.*?</w:r>", run, x[:isi_akhir], flags=re.S) if berubah else x[:isi_akhir]
    diperbaiki, sisa, baru = [], [], {}
    for n, (m, teks) in entri.items():
        masalah = [k for l, k, _ in periksa_entri(n, teks) if l in ("ERROR", "WARN") or k in ("ET_AL", "DOI_TIDAK_ADA")]
        t = teks
        if masalah or "LENGKAPI" in teks:
            d = DOI.search(teks)
            bagian = [b for b in teks.split(". ") if b]
            judul = bagian[1] if len(bagian) > 1 and len(bagian[1]) > 15 else max(bagian[1:3], key=len, default=teks[:200])
            meta = metadata.ambil_satu(ctx, d.group(1).rstrip(".") if d else "", judul)
            if meta:
                th, _ = ekspor.entri_vancouver("", {"title": judul, "doi": d.group(1).rstrip(".") if d else meta.get("doi", ""), "authors": ""}, meta)
                if "LENGKAPI" not in th or "LENGKAPI" in teks:
                    t = th
            (diperbaiki if t != teks and "LENGKAPI" not in t else sisa if masalah or "LENGKAPI" in t else []).append(n)
        rpr = (re.search(r"<w:rPr>.*?</w:rPr>", re.sub(r"<w:pPr>.*?</w:pPr>", "", m.group(0), flags=re.S), re.S) or [""])[0]
        ppr = (re.search(r"<w:pPr>.*?</w:pPr>", m.group(0), re.S) or [""])[0]
        baru[peta[n]] = m.group(0) if t == teks and peta[n] == n else f'<w:p>{ppr}<w:r>{rpr}<w:t xml:space="preserve">{escape(f"{peta[n]}. {t}")}</w:t></w:r></w:p>'
    if entri:
        a, b = min(m.start() for m, _ in entri.values()), max(m.end() for m, _ in entri.values())
        ekor = x[isi_akhir:a] + "".join(baru[i] for i in sorted(baru)) + x[b:]
    else:
        ekor = x[isi_akhir:]
    out = docx_ringkas.versi_baru(src.with_name(re.sub(r"_sitasi$", "", src.stem) + "_sitasi.docx"))
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            zo.writestr(i, (badan + ekor).encode("utf-8") if i.filename == "word/document.xml" else zi.read(i.filename))
    return {"docx": out, "diperbaiki": diperbaiki, "sisa": sisa, "diurutkan": berubah, "tak_disitasi": [n for n in sorted(entri) if n not in urut]}
