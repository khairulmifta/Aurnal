"""Diagram alur dan tabel PRISMA 2020, dihitung dari log pencarian, screening, unduhan, dan pembacaan teks lengkap.

Cara menghitung:
  teridentifikasi        jumlah hasil tiap pasangan basis data dan query (pencarian yang diulang tidak dihitung dua kali)
  duplikat               teridentifikasi dikurangi rekaman unik
  tidak memenuhi (alat)  ditolak aturan pasti sebelum screening: tahun, bahasa, istilah wajib, jenis dokumen
  disaring               dinilai dari judul dan abstrak oleh AI atau Anda
  dicari                 lolos judul dan abstrak
  tidak diperoleh        lolos, tetapi teks lengkapnya belum atau tidak didapat
  dinilai kelayakannya   punya teks lengkap
  diikutkan              punya teks lengkap dan tidak dikeluarkan setelah dibaca
"""
from __future__ import annotations

import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from . import berkas, keputusan
from .common import now_iso, read_csv_rows
from .gambar import Kanvas, bungkus

FOLDER = Path("02_LITERATURE_MAP") / "PRISMA"
KUNING, BIRU, GELAP = "FFC000", "9CC2E5", "7F6000"
ALASAN = {"TAHUN": ("Di luar rentang tahun", "Outside the year range"), "BAHASA": ("Bahasa tidak sesuai", "Language not eligible"),
          "DOKUMEN": ("Bukan artikel penelitian", "Not a research article"), "ISTILAH": ("Tidak memuat istilah wajib", "Required terms absent"),
          "TANPA_ABSTRAK": ("Tanpa abstrak", "No abstract"), "RELEVANSI": ("Relevansi rendah", "Low relevance"),
          "REVIEW": ("Artikel review", "Review article"), "TOPIK": ("Topik tidak sesuai", "Wrong topic"),
          "POPULASI": ("Populasi atau sampel tidak sesuai", "Wrong population or sample"), "INTERVENSI": ("Intervensi tidak sesuai", "Wrong intervention"),
          "LUARAN": ("Luaran tidak sesuai", "Wrong outcome"), "DESAIN": ("Desain studi tidak sesuai", "Wrong study design"),
          "DATA": ("Data tidak lengkap", "Insufficient data"), "DUPLIKAT": ("Publikasi ganda", "Duplicate publication"),
          "LAIN": ("Alasan lain", "Other reasons"), "TANPA_ALASAN": ("Tanpa alasan tertulis", "Reason not recorded")}
_POLA = [("TAHUN", r"^tahun \d+"), ("BAHASA", r"bahasa"), ("DOKUMEN", r"bukan artikel"), ("TANPA_ABSTRAK", r"^tidak ada abstrak"), ("ISTILAH", r"tidak memuat istilah"),
         ("RELEVANSI", r"relevansi rendah"), ("REVIEW", r"review|tinjauan"), ("DUPLIKAT", r"duplikat|ganda")]
TEKS = {
    "id": dict(judul="Identifikasi studi melalui basis data dan register", sisi=("Identifikasi", "Penyaringan", "Diikutkan"),
               id="Rekaman teridentifikasi dari", hapus="Rekaman dikeluarkan sebelum penyaringan", dup="Duplikat", alat="Tidak memenuhi syarat menurut alat otomatis",
               saring="Rekaman disaring", keluar="Rekaman dikeluarkan", cari="Laporan dicari teks lengkapnya", tak="Laporan tidak diperoleh",
               nilai="Laporan dinilai kelayakannya", keluar2="Laporan dikeluarkan", masuk="Studi diikutkan dalam tinjauan", ai="oleh AI", orang="oleh penilai manusia",
               sementara="SEMENTARA", tunda="belum diputuskan"),
    "en": dict(judul="Identification of studies via databases and registers", sisi=("Identification", "Screening", "Included"),
               id="Records identified from", hapus="Records removed before screening", dup="Duplicate records", alat="Marked as ineligible by automation tools",
               saring="Records screened", keluar="Records excluded", cari="Reports sought for retrieval", tak="Reports not retrieved",
               nilai="Reports assessed for eligibility", keluar2="Reports excluded", masuk="Studies included in review", ai="by AI", orang="by a human",
               sementara="PROVISIONAL", tunda="undecided"),
}


def kode_alasan(e: dict) -> str:
    if e.get("kode") in ALASAN:
        return e["kode"]
    teks = str(e.get("alasan", "")).lower()
    return next((k for k, pola in _POLA if re.search(pola, teks)), "TANPA_ALASAN" if not teks or "jawaban ai online" in teks else "LAIN")


TAK_DIPEROLEH = {"BERBAYAR": ("Berbayar", "Paywalled"), "TIDAK_ADA": ("Tidak tersedia", "Not available"), "SITUS_MATI": ("Situs tidak aktif", "Website unavailable"),
                 "SALAH_ARTIKEL": ("Tautan salah", "Wrong link")}


def data(p: Path) -> dict:
    """Semua angka diagram. Hanya membaca."""
    from .search import master_path
    p = Path(p)
    log_f = p / "02_LITERATURE_MAP" / "SEARCH_RUN_LOG.csv"
    per_query: dict = {}
    for r in read_csv_rows(log_f)[1] if log_f.exists() else []:
        k, n = (r.get("source", ""), r.get("query", "")), int(r.get("results") or 0)
        per_query[k] = max(n, per_query.get(k, 0))
    sumber: Counter = Counter()
    for (s, _), n in per_query.items():
        sumber[s] += n
    mp = master_path(p)
    ids = {r["record_id"] for r in read_csv_rows(mp)[1]} if mp.exists() else set()
    kep = {k: v for k, v in keputusan.terbaru(p).items() if k in ids or not ids}
    pdf = berkas.indeks_pdf(p)
    d = {"sumber": dict(sumber.most_common()), "teridentifikasi": sum(sumber.values()), "unik": len(ids)}
    d["duplikat"] = max(0, d["teridentifikasi"] - d["unik"])
    aturan = [e for e in kep.values() if e.get("tahap") == "aturan" and e["keputusan"] == "T"]
    penuh = [e for e in kep.values() if e.get("tahap") in keputusan.TAHAP_PENUH and e["keputusan"] == "T"]
    ganda = [e for e in kep.values() if e.get("tahap") == "duplikat"]
    d["duplikat"] += len(ganda)
    tolak = [e for e in kep.values() if e["keputusan"] == "T" and e.get("tahap") not in {"aturan", "duplikat", *keputusan.TAHAP_PENUH}]
    lolos = {k for k, e in kep.items() if e["keputusan"] == "Y"} | {e["record_id"] for e in penuh}
    d["alat"], d["alat_alasan"] = len(aturan), dict(Counter(kode_alasan(e) for e in aturan).most_common())
    d["ragu"] = sum(1 for e in kep.values() if e["keputusan"] == "R")
    d["belum"] = len(ids - set(kep))
    d["disaring"] = len(tolak) + len(lolos) + d["ragu"]
    d["dikeluarkan"], d["dikeluarkan_alasan"] = len(tolak), dict(Counter(kode_alasan(e) for e in tolak).most_common())
    d["dikeluarkan_ai"] = sum(1 for e in tolak if e.get("tahap") not in keputusan.TAHAP_MANUAL)
    d["dicari"] = len(lolos)
    ada = {k for k in lolos if k in pdf or berkas.cari_teks_file(p, k)} | {e["record_id"] for e in penuh}
    d["tidak_diperoleh"], d["dinilai"] = len(lolos) - len(ada), len(ada)
    from .access import baca_status
    status = baca_status(p)
    d["tidak_alasan"] = dict(Counter(status[k]["kode"] for k in lolos - ada if k in status and status[k].get("kode") in TAK_DIPEROLEH).most_common())
    d["keluar_penuh"], d["keluar_penuh_alasan"] = len(penuh), dict(Counter(kode_alasan(e) for e in penuh).most_common())
    d["diikutkan"] = len(ada) - len(penuh)
    return d


def sementara(d: dict) -> bool:
    return bool(d["ragu"] or d["belum"] or not d["disaring"])


def _n(n: int, bhs: str) -> str:
    return f"{n:,}".replace(",", "." if bhs == "id" else ",")


def _isi(d: dict, bhs: str) -> dict:
    """Teks tiap kotak: [(kiri, kanan)] berurutan dari atas ke bawah."""
    t, i = TEKS[bhs], 0 if bhs == "id" else 1

    def n(x): return f"(n\u00a0=\u00a0{_n(x, bhs)})"
    def alasan(a): return "".join(f"\n   {ALASAN[k][i]} {n(v)}" for k, v in a.items())
    kanan2 = f"{t['keluar']} {n(d['dikeluarkan'])}" + alasan(d["dikeluarkan_alasan"])
    if d["dikeluarkan"]:
        kanan2 += f"\n   {t['ai']}: {_n(d['dikeluarkan_ai'], bhs)}; {t['orang']}: {_n(d['dikeluarkan'] - d['dikeluarkan_ai'], bhs)}"
    return {
        "id": (f"{t['id']}: {n(d['teridentifikasi'])}" + "".join(f"\n   {s} {n(v)}" for s, v in d["sumber"].items()),
               f"{t['hapus']}:\n   {t['dup']} {n(d['duplikat'])}\n   {t['alat']} {n(d['alat'])}" + alasan(d["alat_alasan"]).replace("\n   ", "\n   - ")),
        "saring": (f"{t['saring']}\n{n(d['disaring'])}" + (f"\n{t['tunda']}: {_n(d['ragu'] + d['belum'], bhs)}" if d["ragu"] + d["belum"] else ""), kanan2),
        "cari": (f"{t['cari']}\n{n(d['dicari'])}", f"{t['tak']}\n{n(d['tidak_diperoleh'])}" + "".join(f"\n   {TAK_DIPEROLEH[k][i]} {n(v)}" for k, v in d["tidak_alasan"].items())),
        "nilai": (f"{t['nilai']}\n{n(d['dinilai'])}", f"{t['keluar2']} {n(d['keluar_penuh'])}" + alasan(d["keluar_penuh_alasan"])),
        "masuk": (f"{t['masuk']}\n{n(d['diikutkan'])}", ""),
    }


def gambar(d: dict, bhs: str = "id") -> Kanvas:
    t, isi, u = TEKS[bhs], _isi(d, bhs), 10.5
    xs, ls, x1, l1, x2, l2 = 20, 26, 62, 265, 375, 285
    baris = {k: (bungkus(a, l1 - 20, u), bungkus(b, l2 - 20, u) if b else []) for k, (a, b) in isi.items()}
    tinggi = {k: max(46, max(len(a), len(b)) * u * 1.32 + 18) for k, (a, b) in baris.items()}
    jarak, atas = 26, 62
    k = Kanvas(x2 + l2 + 20, atas + sum(tinggi.values()) + jarak * 4 + 30 + (16 if sementara(d) else 0))
    k.kotak(x1, 18, x2 + l2 - x1, 28, "#" + KUNING, "#" + GELAP, 1, 5)
    k.teks((x1 + x2 + l2) / 2, 36, t["judul"], 12, True, rata="tengah")
    y, ys = atas, {}
    for nama in isi:
        h = tinggi[nama]
        ys[nama] = (y, h)
        k.kotak(x1, y, l1, h)
        k.paragraf(x1 + 10, y + 9, baris[nama][0], u)
        if baris[nama][1]:
            k.kotak(x2, y, l2, h)
            k.paragraf(x2 + 10, y + 9, baris[nama][1], u)
            k.panah(x1 + l1, y + h / 2, x2, y + h / 2)
        if nama != "masuk":
            k.panah(x1 + l1 / 2, y + h, x1 + l1 / 2, y + h + jarak)
        y += h + jarak
    for label, a, b in ((t["sisi"][0], "id", "id"), (t["sisi"][1], "saring", "nilai"), (t["sisi"][2], "masuk", "masuk")):
        y0, y9 = ys[a][0], ys[b][0] + ys[b][1]
        k.kotak(xs, y0, ls, y9 - y0, "#" + BIRU, "#1F4E79", 1, 5)
        k.teks(xs + ls / 2 + 3.6, (y0 + y9) / 2, label, 10.5 if y9 - y0 > 78 else 9, True, rata="tengah", putar=True)
    if sementara(d):
        k.teks(x1, y - jarak + 18, f"{t['sementara']}: {_n(d['ragu'] + d['belum'], bhs)} {t['tunda']}.", 9.5, True, "#C00000")
    return k


# ------------------------------------------------------------ DOCX: diagram berupa tabel Word, semua tulisannya bisa disunting
def _p(teks: str, tebal=False, u=18, rata="left") -> str:
    masuk = teks.startswith("   ")
    return (f'<w:p><w:pPr><w:spacing w:before="0" w:after="20"/>{"<w:ind w:left=" + chr(34) + "200" + chr(34) + "/>" if masuk else ""}<w:jc w:val="{rata}"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>{"<w:b/>" if tebal else ""}<w:sz w:val="{u}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(teks.strip())}</w:t></w:r></w:p>')


def _tc(lebar: int, isi: str, bingkai=False, warna="", gabung="", tegak=False, rentang=1) -> str:
    b = "".join(f'<w:{s} w:val="{"single" if bingkai else "nil"}" w:sz="8" w:space="0" w:color="333333"/>' for s in ("top", "left", "bottom", "right"))
    return (f'<w:tc><w:tcPr><w:tcW w:w="{lebar}" w:type="dxa"/>{f"<w:gridSpan w:val={chr(34)}{rentang}{chr(34)}/>" if rentang > 1 else ""}'
            f'{f"<w:vMerge w:val={chr(34)}restart{chr(34)}/>" if gabung == "awal" else "<w:vMerge/>" if gabung else ""}<w:tcBorders>{b}</w:tcBorders>'
            f'{f"<w:shd w:val={chr(34)}clear{chr(34)} w:color={chr(34)}auto{chr(34)} w:fill={chr(34)}{warna}{chr(34)}/>" if warna else ""}'
            f'{"<w:textDirection w:val=" + chr(34) + "btLr" + chr(34) + "/>" if tegak else ""}<w:vAlign w:val="center"/></w:tcPr>{isi}</w:tc>')


def _diagram_docx(d: dict, bhs: str, L: tuple = (560, 200, 3900, 640, 4000)) -> str:
    t, isi = TEKS[bhs], _isi(d, bhs)
    kosong = _p("", u=8)

    def kotak(teks): return "".join(_p(b) for b in teks.split("\n"))
    def tr(sel, tinggi=0): return f'<w:tr><w:trPr><w:cantSplit/>{f"<w:trHeight w:val={chr(34)}{tinggi}{chr(34)} w:hRule={chr(34)}atLeast{chr(34)}/>" if tinggi else ""}</w:trPr>{sel}</w:tr>'
    baris = [tr(_tc(L[0], kosong) + _tc(L[1], kosong) + _tc(sum(L[2:]), _p(t["judul"], True, 20, "center"), True, KUNING, rentang=3), 380),
             tr("".join(_tc(x, kosong) for x in L), 160)]
    sisi = {"id": (t["sisi"][0], "awal"), "saring": (t["sisi"][1], "awal"), "cari": ("", "lanjut"), "nilai": ("", "lanjut"), "masuk": (t["sisi"][2], "awal")}
    for nama, (kiri, kanan) in isi.items():
        label, gab = sisi[nama]
        s = _tc(L[0], _p(label, True, 18, "center") if label else kosong, True, BIRU, gab, True)
        s += _tc(L[1], kosong) + _tc(L[2], kotak(kiri), True)
        s += _tc(L[3], _p("\u2192" if kanan else "", True, 28, "center")) + _tc(L[4], kotak(kanan) if kanan else kosong, bool(kanan))
        baris.append(tr(s, 1300 if nama == "masuk" else 800))
        if nama != "masuk":
            lanjut = nama in ("saring", "cari")
            baris.append(tr(_tc(L[0], kosong, lanjut, BIRU if lanjut else "", "lanjut" if lanjut else "", lanjut) + _tc(L[1], kosong)
                            + _tc(L[2], _p("\u2193", True, 24, "center")) + _tc(L[3], kosong) + _tc(L[4], kosong)))
    grid = "".join(f'<w:gridCol w:w="{x}"/>' for x in L)
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(L)}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/>'
            f'<w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(baris)}</w:tbl>')


def tabel_angka(d: dict, bhs: str = "id") -> list[list[str]]:
    t, i = TEKS[bhs], 0 if bhs == "id" else 1
    b = [[t["id"], str(d["teridentifikasi"])]] + [[f"   {s}", str(v)] for s, v in d["sumber"].items()]
    b += [[t["dup"], str(d["duplikat"])], [t["alat"], str(d["alat"])]] + [[f"   {ALASAN[k][i]}", str(v)] for k, v in d["alat_alasan"].items()]
    b += [[t["saring"], str(d["disaring"])], [t["keluar"], str(d["dikeluarkan"])]] + [[f"   {ALASAN[k][i]}", str(v)] for k, v in d["dikeluarkan_alasan"].items()]
    b += [[t["cari"], str(d["dicari"])], [t["tak"], str(d["tidak_diperoleh"])], [t["nilai"], str(d["dinilai"])], [t["keluar2"], str(d["keluar_penuh"])]]
    b += [[f"   {ALASAN[k][i]}", str(v)] for k, v in d["keluar_penuh_alasan"].items()] + [[t["masuk"], str(d["diikutkan"])]]
    return b + ([[t["tunda"], str(d["ragu"] + d["belum"])]] if d["ragu"] + d["belum"] else [])


def buat(p: Path) -> dict:
    """Tulis diagram (DOCX, PNG, SVG) dua bahasa dan tabel angkanya. Versi lama ditimpa karena semuanya dihitung ulang dari log."""
    from .rob import tulis_csv
    d = data(p)
    if not d["unik"]:
        raise ValueError("Belum ada hasil pencarian, jadi diagram PRISMA belum bisa dibuat.")
    folder = Path(p) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    hasil = {"data": d, "folder": folder, "docx": [], "gambar": []}
    for bhs in ("id", "en"):
        catatan = ("Sumber: Page MJ, et al. The PRISMA 2020 statement. BMJ 2021;372:n71. Angka dihitung dari log Aurnal." if bhs == "id" else
                   "From: Page MJ, et al. The PRISMA 2020 statement. BMJ 2021;372:n71. Counts are taken from the Aurnal log.")
        isi = (_p(TEKS[bhs]["sementara"], True, 20) if sementara(d) else "") + _diagram_docx(d, bhs) + _p("", u=8) + _p(catatan, u=16)
        hasil["docx"].append(_tulis(folder / f"PRISMA_2020_{bhs.upper()}.docx", isi))
        hasil["gambar"] += gambar(d, bhs).simpan(folder / f"PRISMA_2020_{bhs.upper()}")
    hasil["csv"] = tulis_csv(folder / "PRISMA_ANGKA.csv", ["tahap", "jumlah"], [{"tahap": a, "jumlah": b} for a, b in tabel_angka(d)])
    return hasil


def _tulis(out: Path, isi: str) -> Path:
    from . import docx_ringkas as D
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="500" w:footer="500" w:gutter="0"/></w:sectPr>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{isi}{sect}</w:body></w:document>')
    tmp = out.with_suffix(".tmp.docx")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", D._CT)
        z.writestr("_rels/.rels", D._RELS)
        z.writestr("word/document.xml", doc)
    return D.ganti(tmp, out)


def perbarui(ctx, p: Path) -> None:
    """Dipanggil di akhir setiap tahap. Kegagalan diagram tidak boleh mengganggu pekerjaan utama."""
    if getattr(ctx, "dry_run", False):
        return
    try:
        d = buat(p)["data"]
        ctx.log("prisma", waktu=now_iso(), diikutkan=d["diikutkan"], sementara=sementara(d))
    except Exception as e:  # noqa: BLE001
        ctx.log("prisma_gagal", galat=f"{type(e).__name__}: {e}")
