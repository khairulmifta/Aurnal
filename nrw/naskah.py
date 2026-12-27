"""Tahap 11: naskah DOCX lengkap, dari sampul sampai lampiran.

Bentuknya mengikuti jurnal acuan Skeleton: sampul, halaman judul, ABSTRACT, ABSTRAK, PENDAHULUAN, METODE, PEMBAHASAN, KESIMPULAN, DAFTAR PUSTAKA.
Tinjauan sistematis dan cakupan ditambah bab HASIL (PRISMA, karakteristik studi, risiko bias, luaran) dan LAMPIRAN.

Yang ditulis AI : abstrak, pendahuluan, keterbatasan, arah penelitian, kesimpulan (BAGIAN.json), dan pembahasan per tema.
Yang dihitung program: metode, hasil seleksi, semua tabel, nomor sitasi, daftar pustaka, dan lampiran.
Bagian yang belum ada diberi sorotan kuning [LENGKAPI ...], tidak pernah dikarang."""
from __future__ import annotations

import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from . import docx_f26b as F, docx_ringkas, ekspor, ekstraksi, gambar, keputusan, metadata, narasi, prisma, rob, singkatan, tabel_instrumen as TI, tables, vancouver
from .common import TEMPLATES, baca_lokal, jenis_review, read_csv_rows

BAGIAN_F = narasi.FOLDER / "BAGIAN.json"
IDENTITAS_F = narasi.FOLDER / "IDENTITAS.json"
LOGO = ("logo_sampul.png", "logo_sampul.jpg", "logo_sampul.jpeg")
LABEL = {"sistematis": "SYSTEMATIC REVIEW", "cakupan": "SCOPING REVIEW", "naratif": "LITERATURE REVIEW"}
LEBAR = 8641
GENUS = "Uncaria|Streptococcus|Staphylococcus|Escherichia|Candida|Porphyromonas|Pseudomonas|Enterococcus|Fusobacterium|Aggregatibacter|Klebsiella|Salmonella|Bacillus|Lactobacillus|Actinomyces|Prevotella|Terminalia|Curcuma|Camellia|Rattus"
LATIN = re.compile(rf"\b(?:{GENUS})\s+[a-z]{{4,}}\b|\b[A-Z]\.\s(?:aureus|coli|mutans|albicans|gingivalis|aeruginosa|faecalis|nucleatum|epidermidis|subtilis|cereus|typhi\w*|gambir|pneumoniae|sanguinis|sobrinus)\b")
BARIS_PER_STUDI = 3
IDENTITAS = {"judul": "", "judul_inggris": "", "pembimbing": "", "penulis": [], "afiliasi_penulis": "", "afiliasi_pembimbing": "", "email": "", "departemen": "", "fakultas": "", "universitas": "", "kota": "", "tahun": "",
             "registrasi": "", "penilai": "", "dukungan": "", "konflik": ""}


# ------------------------------------------------------------ identitas
def baca_identitas(p: Path) -> dict:
    """Identitas proyek. Isian lembaga diambil dari proyek terakhir bila belum diisi."""
    wb = Path(__file__).resolve().parent.parent
    d = dict(IDENTITAS)
    for f in (wb / "config" / "identitas.json", Path(p) / IDENTITAS_F):
        try:
            d.update({k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if v})
        except (OSError, ValueError):
            continue
    if not d["judul"]:
        try:
            d["judul"] = json.loads((Path(p) / "PROJECT_MANIFEST.json").read_text(encoding="utf-8")).get("title", "")
        except (OSError, ValueError):
            pass
    return d


def simpan_identitas(p: Path, d: dict) -> None:
    f = Path(p) / IDENTITAS_F
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    umum = Path(__file__).resolve().parent.parent / "config" / "identitas.json"
    umum.write_text(json.dumps({k: d.get(k) for k in ("departemen", "fakultas", "universitas", "kota", "afiliasi_penulis", "afiliasi_pembimbing")}, ensure_ascii=False, indent=1), encoding="utf-8")


def isi_identitas(ctx, p: Path) -> dict:
    d = baca_identitas(p)
    ctx.say("  Enter = biarkan. Yang kosong tampil kuning di naskah dan bisa diisi di Word.")
    tanya = [("judul", "Judul"), ("judul_inggris", "Judul bahasa Inggris (boleh kosong)"), ("pembimbing", "Nama pembimbing"), ("departemen", "Departemen"), ("fakultas", "Fakultas"), ("universitas", "Universitas"), ("kota", "Kota"), ("tahun", "Tahun"),
             ("afiliasi_penulis", "Afiliasi penulis, lengkap"), ("afiliasi_pembimbing", "Afiliasi pembimbing, lengkap"), ("email", "Email korespondensi")]
    if jenis_review(p) != "naratif":
        tanya += [("registrasi", "Registrasi protokol (contoh: PROSPERO CRD..., atau: tidak diregistrasi)"), ("penilai", "Penilai (contoh: dua penilai, A.B. dan C.D.; perbedaan diputuskan lewat diskusi)"), ("dukungan", "Sumber dana"), ("konflik", "Konflik kepentingan")]
    for k, t in tanya:
        j = ctx.ask(f"{t} [{str(d[k])[:60]}]: ").strip()
        d[k] = j or d[k]
    j = ctx.ask(f"Penulis dan NIM, contoh: Nama Satu = NIM1; Nama Dua = NIM2 [{len(d['penulis'])} orang]: ").strip()
    if j:
        d["penulis"] = [[x.strip() for x in (b + "=").split("=")[:2]] for b in j.split(";") if b.strip()]
    simpan_identitas(p, d)
    return d


# ------------------------------------------------------------ XML
def runs(teks: str, u: int = 0, tebal=False, miring=False, garis=False, kecil=False) -> str:
    """*miring*, ^{superskrip}, **tebal**, dan [LENGKAPI ...] berwarna kuning."""
    hasil = []
    for potong in re.split(r"(\*\*.+?\*\*|\[(?:LENGKAPI|Nama|NIM|alamat)[^\]]*\])", teks):
        if not potong:
            continue
        b, kuning = tebal, potong.startswith("[") and bool(re.match(r"\[(?:LENGKAPI|Nama|NIM|alamat)", potong))
        if potong.startswith("**"):
            b, potong = True, potong.strip("*")
        for t, it, sup in F._auto_italic_split(F.parse_markup(potong if "*" in potong else LATIN.sub(lambda m: f"*{m.group(0)}*", potong))):
            rpr = ("<w:b/><w:bCs/>" if b else "") + ("<w:i/><w:iCs/>" if it != miring else "") + ('<w:u w:val="single"/>' if garis else "") + ('<w:position w:val="6"/>' if kecil else "")
            rpr += (f'<w:sz w:val="{u}"/><w:szCs w:val="{u}"/>' if u else "") + ('<w:highlight w:val="yellow"/>' if kuning else "") + ('<w:vertAlign w:val="superscript"/>' if sup else "")
            hasil.append(f'<w:r>{f"<w:rPr>{rpr}</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{escape(t)}</w:t></w:r>')
    return "".join(hasil)


def par(teks: str, gaya: str = "", rata: str = "", pra: str = "", **k) -> str:
    """Satu paragraf. pra = properti tambahan sebelum rata, sudah berurutan menurut skema."""
    ppr = (f'<w:pStyle w:val="{gaya}"/>' if gaya else "") + pra + (f'<w:jc w:val="{rata}"/>' if rata else "")
    return f'<w:p>{f"<w:pPr>{ppr}</w:pPr>" if ppr else ""}{runs(teks, **k) if teks else ""}</w:p>'


def bab(judul: str, baru=True) -> str:
    return par(judul, "MainHeading", pra="<w:pageBreakBefore/>" if baru else "")


def sub(judul: str) -> str:
    return par(judul, "SubHeading")


def isi(teks: str, masuk=True) -> str:
    return par(teks, "IsiNaskah", pra="" if masuk else '<w:ind w:firstLine="0"/>')


def kosong(n: int = 1) -> str:
    return "<w:p/>" * n


def tabel(kepala: list[str], baris: list[list[str]], lebar: list[int], u: int = 16) -> str:
    """Tabel tiga garis seperti jurnal acuan."""
    def sel(t, w, kep, akhir):
        b = '<w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>' if kep else ""
        b += f'<w:bottom w:val="single" w:sz="{6 if kep or akhir else 4}" w:space="0" w:color="{"000000" if kep or akhir else "BFBFBF"}"/>'
        return f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/><w:tcBorders>{b}</w:tcBorders><w:vAlign w:val="center"/></w:tcPr><w:p><w:pPr><w:jc w:val="center"/></w:pPr>{runs(str(t), u, tebal=kep)}</w:p></w:tc>'
    b = ["<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" + "".join(sel(t, w, True, False) for t, w in zip(kepala, lebar)) + "</w:tr>"]
    b += ["<w:tr><w:trPr><w:cantSplit/></w:trPr>" + "".join(sel(t, w, False, i == len(baris)) for t, w in zip(r, lebar)) + "</w:tr>" for i, r in enumerate(baris, 1)]
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(lebar)}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="57" w:type="dxa"/><w:right w:w="57" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{w}{chr(34)}/>" for w in lebar)}</w:tblGrid>{"".join(b)}</w:tbl>')


def keterangan(teks: str) -> str:
    return par("Keterangan: " + teks, u=16) + kosong()


# ------------------------------------------------------------ bagian yang ditulis AI
ARAHAN = f"""## Format jawaban: bagian naskah

```json
{{"tag": "BAGIAN",
 "judul_inggris": "...",
 "pendahuluan": [{{"teks": "...", "studi": ["R0BD55D2B"]}}],
 "keterbatasan": [{{"teks": "...", "studi": []}}],
 "arah": [{{"teks": "...", "studi": []}}],
 "kesimpulan": "...",
 "abstrak": {{"latar_belakang": "...", "tujuan": "...", "metode": "...", "hasil": "...", "kesimpulan": "..."}},
 "kata_kunci": ["...", "..."],
 "abstract": {{"background": "...", "objective": "...", "methods": "...", "results": "...", "conclusion": "..."}},
 "keywords": ["...", "..."]}}
```

- `pendahuluan`: 3 paragraf, masing-masing 60 sampai 150 kata: masalah dan bebannya; bahan yang ditinjau dan sifatnya; celah pengetahuan lalu tujuan tinjauan. Pakai kode studi dalam tanda kurung untuk setiap klaim, hanya dari bahan.
- `keterbatasan` dan `arah`: masing-masing 1 paragraf, 80 sampai 110 kata.
- `kesimpulan`: 1 paragraf, 70 sampai 100 kata, tanpa sitasi, menyebut batas bukti.
- `abstrak` dan `abstract`: jumlah seluruh bagiannya 200 sampai 250 kata, isinya sama. Angka hanya dari bahan. Jumlah studi harus sama dengan bahan METODE.
- 5 sampai 6 kata kunci.
{narasi.ARAHAN_PARAGRAF}"""


def baca_bagian(p: Path) -> dict:
    try:
        return json.loads((Path(p) / BAGIAN_F).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def periksa_bagian(obj: dict, sumber: str, ids: set) -> list[str]:
    masalah = []
    for k in ("pendahuluan", "keterbatasan", "arah"):
        if not isinstance(obj.get(k), list) or not obj[k]:
            masalah.append(f"{k}: harus berupa daftar paragraf yang tidak kosong")
            continue
        for i, x in enumerate(obj[k], 1):
            t = str(x.get("teks", "")) if isinstance(x, dict) else str(x)
            asing = [r for r in narasi.ID_STUDI.findall(t) if r not in ids]
            masalah += [f"{k} {i}: kode studi tidak dikenal: {', '.join(asing)}"] if asing else []
    if isinstance(obj.get("pendahuluan"), list) and obj["pendahuluan"] and not narasi.ID_STUDI.search(json.dumps(obj["pendahuluan"])):
        masalah.append("pendahuluan: belum menyebut satu pun kode studi")
    for k, kunci in (("abstrak", ("latar_belakang", "tujuan", "metode", "hasil", "kesimpulan")), ("abstract", ("background", "objective", "methods", "results", "conclusion"))):
        a = obj.get(k)
        if not isinstance(a, dict) or any(not str(a.get(x, "")).strip() for x in kunci):
            masalah.append(f"{k}: lengkapi {', '.join(kunci)}")
            continue
        n = sum(len(str(a[x]).split()) for x in kunci)
        if not 150 <= n <= 270:
            masalah.append(f"{k}: {n} kata, seharusnya 200 sampai 250")
    if not str(obj.get("kesimpulan", "")).strip():
        masalah.append("kesimpulan kosong")
    semua = narasi.ID_STUDI.sub("", json.dumps({k: v for k, v in obj.items() if k not in ("tag", "judul_inggris")}, ensure_ascii=False))
    tak = sorted({a for a in narasi.ANGKA.findall(semua) if not narasi._angka_ada(a, sumber)})
    if tak:
        masalah.append(f"angka tidak ada di bahan: {', '.join(tak[:12])}")
    return masalah


def tugas_bagian(p: Path) -> list:
    """Satu tugas AI untuk abstrak, pendahuluan, keterbatasan, arah penelitian, dan kesimpulan. Dikerjakan setelah draf pembahasan ada."""
    from . import jalur_ai
    data, draf = narasi.muat_data(p), narasi.muat_draf(p)
    d = baca_identitas(p)
    teks_draf = "\n\n".join(f"## {j}\n\n" + "\n\n".join(x["teks"] for x in ps) for j, ps in draf.items())
    metode = f"# Metode dan jumlah studi\n\nJudul: {d['judul']}\nJenis: {jenis_review(p)}\n\n" + "\n\n".join(f"## {j}\n\n" + "\n\n".join(t) for j, t in teks_metode(p, d)) + "\n\n## Hasil seleksi\n\n" + "\n\n".join(teks_seleksi(p))
    bahan = {"METODE.md": metode + "\n", "PEMBAHASAN.md": "# Pembahasan yang sudah ditulis\n\n" + teks_draf + "\n", **narasi._bahan_data(data)}
    sumber = " ".join(" ".join(bahan.values()).split())

    def baca(obj):
        m = periksa_bagian(obj, sumber, set(data))
        return (None if m else obj), m, []

    def simpan(obj):
        f = Path(p) / BAGIAN_F
        narasi._cadangkan(f)
        f.write_text(json.dumps({**obj, "dasar": narasi.sidik_dasar(p)}, ensure_ascii=False, indent=1), encoding="utf-8")
    return [jalur_ai.Tugas("BAGIAN", "Bagian naskah", "abstrak, pendahuluan, kesimpulan", [("BAGIAN", ARAHAN)], bahan, baca, simpan)]


# ------------------------------------------------------------ bagian yang dihitung program
def _log_cari(p: Path) -> list[dict]:
    f = Path(p) / "02_LITERATURE_MAP" / "SEARCH_RUN_LOG.csv"
    return read_csv_rows(f)[1] if f.exists() else []


BULAN = "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()


def _tanggal(t: str) -> str:
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", t or "")
    return f"{int(m.group(3))} {BULAN[int(m.group(2)) - 1]} {m.group(1)}" if m else "[LENGKAPI tanggal]"


NAMA_SUMBER = {"EuropePMC": "Europe PMC", "SemanticScholar": "Semantic Scholar", "DOAJ": "*Directory of Open Access Journals* (DOAJ)", "PubMed": "PubMed/*National Library of Medicine* (NLM)", "Preprints": "Europe PMC (pracetak)"}


def _daftar(x: list[str], dan="dan") -> str:
    x = [str(i) for i in x]
    return x[0] if len(x) == 1 else f"{x[0]} {dan} {x[1]}" if len(x) == 2 else ", ".join(x[:-1]) + f", {dan} {x[-1]}" if x else "[LENGKAPI]"


def teks_metode(p: Path, d: dict) -> list[tuple[str, list[str]]]:
    """[(subjudul, [paragraf])] dari log dan kriteria yang tersimpan."""
    from . import kriteria as KR, versi
    from .rob import muat_katalog  # noqa: F401 - memastikan katalog bisa dimuat
    jenis, log = jenis_review(p), _log_cari(p)
    sumber = [NAMA_SUMBER.get(s, s) for s in dict.fromkeys(r.get("source", "") for r in log) if s]
    tgl = sorted({r["time"][:10] for r in log if r.get("time")})
    blok_f = Path(p) / "02_LITERATURE_MAP" / "KEYWORD_BLOCKS.json"
    blok = json.loads(blok_f.read_text(encoding="utf-8")).get("blocks", {}) if blok_f.exists() else {}
    kata = [f"\u201c{t}\u201d" for v in blok.values() for t in v[:4]][:14]
    cari = (f"Penelusuran dilakukan pada {_tanggal(tgl[0])}" + (f" sampai {_tanggal(tgl[-1])}" if len(tgl) > 1 else "") if tgl else "Penelusuran dilakukan pada [LENGKAPI tanggal]") + f" melalui {_daftar(sumber)}. "
    cari += f"Kata kunci mencakup {_daftar(kata)}. " if kata else ""
    cari += "Istilah di dalam satu kelompok digabung dengan OR, sedangkan antarkelompok digabung dengan AND. Duplikat dihapus berdasarkan DOI, nomor PubMed, dan judul."
    kr = KR.muat(p) or {}

    def lab(k): return [x.get("label", str(x)) if isinstance(x, dict) else str(x) for x in kr.get(k) or []]
    th = kr.get("tahun") or {}
    inkl = []
    for k, nama in (("sumber", "populasi atau sampel"), ("konsep", "bahan atau intervensi"), ("konteks", "topik atau luaran")):
        if lab(k):
            inkl.append(f"menyebut {nama} yang ditinjau ({_daftar(lab(k)[:8], 'atau')})")
    if lab("studi"):
        inkl.append(f"berdesain {_daftar(lab('studi'), 'atau')}")
    if th.get("awal"):
        inkl.append(f"terbit mulai {th['awal']}" + (f" sampai {th['akhir']}" if th.get("akhir") else ""))
    layak = "Artikel diikutkan bila " + "; ".join(f"{i}) {t}" for i, t in enumerate(inkl, 1)) + "." if inkl else "[LENGKAPI kriteria inklusi dan eksklusi]"
    if lab("eksklusi"):
        layak += f" Artikel yang membahas {_daftar(lab('eksklusi'))} dikeluarkan."
    sempit = [s for s in versi.baca_set(p) if s.get("syarat")]
    ubah = [f"Setelah penyaringan awal, cakupan dipersempit pada {_tanggal(s['waktu'])} karena {s['alasan'].rstrip('.')}. Perubahan ini tidak didasarkan pada arah hasil studi dan dicatat sebagai perubahan protokol." for s in {x["alasan"]: x for x in sempit}.values()]
    penilai = f"Penilaian dilakukan oleh {d['penilai'].rstrip('.')}." if d.get("penilai") else "[LENGKAPI jumlah penilai dan cara menyelesaikan perbedaan]"
    ai = any(json.loads(f.read_text(encoding="utf-8")).get("sumber", "")[:2] in ("B_", "C_") for f in keputusan.berkas_aktif(p, ekstraksi.FOLDER)) or prisma.data(p)["dikeluarkan_ai"] > 0
    seleksi = "Judul dan abstrak disaring menurut kriteria, lalu teks lengkap diperiksa. " + penilai
    if ai:
        seleksi += " Penyaringan dan penyalinan data dibantu kecerdasan buatan. [LENGKAPI nama dan versi AI, serta cara penulis memeriksa hasilnya]"
    ekstr = "Data yang diambil meliputi penulis, tahun, desain, sampel, intervensi, dosis dan durasi, pembanding, parameter, hasil, dan nilai p. Angka disalin dari artikel dan dicocokkan kembali dengan teks sumbernya. Data yang tidak dilaporkan ditandai NR (*not reported*)."
    sint = "Temuan disintesis secara naratif menurut tema dan desain studi. Bukti *in vitro*, hewan, dan manusia dipisahkan. Hasil studi primer dirangkum dalam tabel. " + ("Meta-analisis tidak dilakukan karena bahan, model, dan satuan luarannya beragam." if jenis != "naratif" else "")
    if jenis == "naratif":
        return [("Jenis Tinjauan dan Cakupan", ["Tinjauan ini disusun sebagai *narrative review* dengan penelusuran yang terstruktur dan transparan."] + ubah), ("Penelusuran Literatur", [cari]),
                ("Seleksi dan Ekstraksi", [layak + " " + ekstr]), ("Sintesis dan Penyajian Data", [sint.strip()])]
    alat = Counter(rob.NAMA_ALAT.get(a, a) for f in keputusan.berkas_aktif(p, rob.KERJA) if (a := (rob.muat_studi_json(p, f.stem) or {}).get("alat")))
    arti = {"QUIN": "QUIN untuk studi *in vitro*", "SYRCLE RoB": "SYRCLE untuk studi hewan", "SANRA": "SANRA untuk tinjauan naratif", "AMSTAR 2": "AMSTAR 2 untuk tinjauan sistematis", "RoB 2": "RoB 2 untuk uji acak", "ROBINS-I": "ROBINS-I untuk studi tanpa pengacakan"}
    bias = [f"Risiko bias dinilai menurut desain studi, yaitu dengan {_daftar([arti.get(a, a.lower()) for a in alat])}. Hasil penilaian tidak dipakai untuk mengeluarkan studi, tetapi dipertimbangkan saat menafsirkan temuan."] if alat else ["[LENGKAPI penilaian risiko bias]"]
    pedoman = "*Preferred Reporting Items for Systematic Reviews and Meta-Analyses* (PRISMA) 2020" if jenis == "sistematis" else "*PRISMA Extension for Scoping Reviews* (PRISMA-ScR)"
    reg = f"Registrasi protokol: {d['registrasi'].rstrip('.')}." if d.get("registrasi") else "[LENGKAPI nomor registrasi protokol, atau tulis bahwa protokol tidak diregistrasi]"
    return [("Pedoman dan Protokol", [f"Tinjauan ini disusun sebagai *{LABEL[jenis].lower()}* menurut {pedoman}. {reg}"]), ("Kriteria Kelayakan", [layak] + ubah), ("Sumber Informasi dan Strategi Pencarian", [cari + " Strategi lengkapnya disajikan pada Lampiran 1."]),
            ("Seleksi Studi", [seleksi]), ("Ekstraksi Data", [ekstr]), ("Penilaian Risiko Bias", bias), ("Sintesis Data", [sint])]


def teks_seleksi(p: Path) -> list[str]:
    d = prisma.data(p)
    if not d["unik"]:
        return ["[LENGKAPI hasil seleksi]"]

    def n(x): return f"{x:,}".replace(",", ".")
    t = f"Penelusuran menghasilkan {n(d['teridentifikasi'])} rekaman. Sebanyak {n(d['duplikat'])} duplikat dan {n(d['alat'])} rekaman yang tidak memenuhi syarat dasar dihapus, sehingga {n(d['disaring'])} rekaman disaring dari judul dan abstraknya. "
    t += f"Dari jumlah itu, {n(d['dikeluarkan'])} dikeluarkan dan {n(d['dicari'])} dicari teks lengkapnya. " + (f"Sebanyak {n(d['tidak_diperoleh'])} laporan tidak diperoleh. " if d["tidak_diperoleh"] else "")
    t += (f"Setelah teks lengkap dinilai, {n(d['keluar_penuh'])} laporan dikeluarkan. " if d["keluar_penuh"] else "") + f"Tinjauan ini mengikutkan {n(d['diikutkan'])} studi. Alurnya disajikan pada Gambar 1."
    return [t]


def _pendek(p: Path, rid: str) -> str:
    """'Ifora dkk., 2022'"""
    d = rob.muat_studi_json(p, rid) or {}
    m = rob.muat_master(p).get(rid, {})
    lab = TI._label_studi({"record_id": rid, "studi": d.get("studi") or f"{m.get('authors', '')} ({m.get('year', '')})", "judul": m.get("title", "")})
    if "," in (m.get("authors") or "") and "dkk" not in lab:
        lab = lab.replace(" (", " dkk. (", 1)
    return re.sub(r"\s*\((\d{4}[a-z]?)\)$", r", \1", lab)


def pilih_baris(p: Path, tema: dict, paras: list[dict], data: dict, sudah: set) -> list[tuple[str, dict]]:
    """Baris tabel satu tema: studi yang disitasi di pembahasannya, paling banyak BARIS_PER_STUDI per studi.
    Didahulukan yang angkanya dibahas di teks, sudah terverifikasi, dan punya nilai p."""
    teks = " ".join(x["teks"] for x in paras)
    ids = [r for r in dict.fromkeys(narasi.ID_STUDI.findall(teks)) if r in data] or [r for r in tema["studi"] if r in data]
    maks = int(baca_lokal(Path(__file__).resolve().parent.parent).get("baris_per_studi") or BARIS_PER_STUDI)
    hasil = []
    for rid in ids:
        nilai = []
        for i, b in enumerate(data[rid].get("baris", [])):
            if (rid, i) in sudah:
                continue
            b = ekstraksi.baku_f26b(b)
            v = b["NILAI_SAMPEL"]
            s = 4 * bool(v and any(narasi._angka_ada(a, teks) for a in ekstraksi.angka_dalam(v)[:1])) + 2 * (b["STATUS_VERIFIKASI"] == ekstraksi.ST_OK) + (b["P_VALUE"] not in ("NR", "NA", "")) + bool(b["NILAI_PEMBANDING"] not in ("NR", ""))
            nilai.append((-s, i, b))
        for _, i, b in sorted(sorted(nilai, key=lambda x: x[:2])[:maks], key=lambda x: x[1]):
            sudah.add((rid, i))
            hasil.append((rid, b))
    urut = list(ekstraksi.KELAS)
    return sorted(hasil, key=lambda x: urut.index(ekstraksi.kelas_desain(p, x[0])))


def _ringkas_sel(nilai: list[str], n: int) -> str:
    x = list(dict.fromkeys(v.strip() for v in nilai if v and v.strip() and v.strip().upper() != "NR"))
    return "; ".join(gambar_potong(v) for v in x[:n]) + ("; dan lainnya" if len(x) > n else "") if x else "NR"


def gambar_potong(t: str, n: int = 12) -> str:
    k = t.split()
    return t if len(k) <= n else " ".join(k[:n]).rstrip(",;(") + " \u2026"


class Penyusun:
    """Menyusun badan naskah berurutan, sehingga nomor sitasi mengikuti kemunculan pertama."""

    def __init__(self, p: Path, wb: Path):
        self.p, self.wb, self.x, self.urut, self.n_tabel = Path(p), wb, [], [], 0
        self.data, self.lewat, self.belum = narasi.muat_data(p), [], []
        self.glos = tables.load_glossary(wb)
        self.tak_dikenal: set = set()

    def nomor(self, rid: str) -> int:
        if rid not in self.urut:
            self.urut.append(rid)
        return self.urut.index(rid) + 1

    def sitasi(self, teks: str) -> str:
        """(R..., R...). -> .^{1,2-4} : superskrip setelah tanda baca, seperti jurnal acuan."""
        def rapat(ids):
            n, out = sorted({self.nomor(i) for i in ids}), []
            for x in n:
                if out and x == out[-1][1] + 1:
                    out[-1][1] = x
                else:
                    out.append([x, x])
            return "^{" + ",".join(str(a) if a == b else f"{a},{b}" if b == a + 1 else f"{a}-{b}" for a, b in out) + "}"
        teks = re.sub(r"\s*\(((?:\s*R[0-9A-F]{8}\s*[,;]?)+)\)([.,;:]?)", lambda m: m.group(2) + rapat(re.findall(r"R[0-9A-F]{8}", m.group(1))), teks)
        return narasi.ID_STUDI.sub(lambda m: rapat([m.group(0)]), teks)

    def paragraf(self, paras, tanda="") -> None:
        ok = 0
        for x in paras or []:
            t = str(x.get("teks", "")) if isinstance(x, dict) else str(x)
            if hilang := [r for r in narasi.ID_STUDI.findall(t) if r not in self.data]:      # studinya sudah dikeluarkan atau datanya dilepas
                self.lewat.append((tanda, sorted(set(hilang))))
                continue
            self.x.append(isi(self.sitasi(t)))
            ok += 1
        if not ok:
            self.belum.append(tanda)
            self.x.append(isi(f"[LENGKAPI {tanda}]"))

    def tabel_data(self, judul: str, baris: list[tuple[str, dict]]) -> int:
        self.n_tabel += 1
        rendered, ids = [], []
        for rid, b in baris:
            r = tables.render_row({**b, "PENULIS_TAHUN": "", "RESULT_TYPE": b["RESULT_TYPE"]})
            r[0] = f"{_pendek(self.p, rid)}^{{{self.nomor(rid)}}}"
            r[1] = ekstraksi.KELAS[ekstraksi.kelas_desain(self.p, rid)][0]
            r[2:6] = [gambar_potong(v, 16) for v in r[2:6]]
            r[6] = gambar_potong(r[6], 22)
            rendered.append(r)
            ids.append(rid)
        _, _, unk = tables.build_legend(rendered, self.glos, {}, placeholder_unknown=False)
        s = singkatan.lengkapi(self.p, unk, list(dict.fromkeys(ids))) if unk else {"entri": {}, "sisa": []}
        self.tak_dikenal |= set(s["sisa"])
        entri, ekor, _ = tables.build_legend(rendered, {"entries": {**self.glos.get("entries", {}), **s["entri"]}, "tail": self.glos.get("tail", {})}, {}, placeholder_unknown=False)
        self.x += [F.caption_xml(self.n_tabel, judul), F.build_table_xml(rendered, [bool(re.search(r"p[<=]\s*0,0[0-4]|p<0,05", r[6])) for r in rendered], ids, merge_cells=True),
                   F.legend_xml(entri, ekor, "Cetak tebal menandai p<0,05."), kosong()]
        return self.n_tabel

    # ---- bab
    def sampul(self, d: dict, jenis: str, logo: str) -> None:
        def v(k, ganti): return d.get(k) or f"[{ganti}]"
        x = self.x
        x.append(par(LABEL[jenis], rata="right", tebal=True, miring=True, garis=True))
        x.append(par(v("judul", "LENGKAPI judul"), rata="center", pra='<w:spacing w:before="720" w:after="360" w:line="276" w:lineRule="auto"/>', u=28, tebal=True))
        x.append(logo or par("[LENGKAPI logo]", rata="center", pra='<w:spacing w:before="1200" w:after="1200"/>'))
        x.append(par("Pembimbing:", rata="center", pra='<w:spacing w:before="240" w:after="60"/>', tebal=True))
        x += [par(v("pembimbing", "Nama Pembimbing"), rata="center"), kosong(2), par("Disusun oleh:", rata="center", pra='<w:spacing w:after="240"/>', tebal=True)]
        for i, (nama, nim) in enumerate(d.get("penulis") or [["", ""], ["", ""]], 1):
            r = runs(f"{i}.  {nama or '[Nama Penulis]'}", tebal=True) + "<w:r><w:tab/></w:r>" + runs(nim or "[NIM]", tebal=True)
            x.append(f'<w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="7500"/></w:tabs><w:spacing w:after="120"/><w:ind w:left="1134"/><w:jc w:val="left"/></w:pPr>{r}</w:p>')
        x.append(par("", pra='<w:spacing w:line="360" w:lineRule="auto"/>') * max(3, 8 - len(d.get("penulis") or [1, 1])))
        baris = [f"DEPARTEMEN {d['departemen'].upper()}" if d.get("departemen") else "[LENGKAPI departemen]", (d.get("fakultas") or "[LENGKAPI fakultas]").upper(), (d.get("universitas") or "[LENGKAPI universitas]").upper(), (d.get("kota") or "[LENGKAPI kota]").upper(), str(d.get("tahun") or "[LENGKAPI tahun]")]
        x.append('<w:p><w:pPr><w:spacing w:line="360" w:lineRule="auto"/><w:jc w:val="center"/></w:pPr>' + "<w:r><w:br/></w:r>".join(runs(b.replace("[LENGKAPI ", "[LENGKAPI "), tebal=True) for b in baris) + "</w:p>")

    def halaman_judul(self, d: dict, b: dict) -> None:
        x = self.x
        x.append(par(d.get("judul") or "[LENGKAPI judul]", "ManuscriptTitle", "both", '<w:pageBreakBefore/><w:spacing w:after="60"/>'))
        r = ""
        for nama, _ in d.get("penulis") or [["", ""]]:
            r += runs(nama or "[Nama Penulis]") + runs("1", 16, kecil=True) + runs(", ")
        x.append(f'<w:p><w:pPr><w:spacing w:after="80"/><w:jc w:val="left"/></w:pPr>{r}{runs(d.get("pembimbing") or "[Nama Pembimbing]")}{runs("2*", 16, kecil=True)}</w:p>'.replace("<w:i/><w:iCs/>", ""))
        for n, k in (("1", "afiliasi_penulis"), ("2", "afiliasi_pembimbing")):
            x.append(f'<w:p><w:pPr><w:spacing w:after="20"/><w:jc w:val="left"/></w:pPr>{runs(n, 16, miring=True, kecil=True)}{runs(" " + (d.get(k) or "[LENGKAPI afiliasi]"), 20, miring=True)}</w:p>')
        x.append(f'<w:p><w:pPr><w:jc w:val="left"/></w:pPr>{runs("Penulis korespondensi", 20, tebal=True)}{runs(" (*Corresponding Author*): " + (d.get("pembimbing") or "[Nama Pembimbing]"), 20)}</w:p>')
        x += [par("Email: " + (d.get("email") or "[alamat email]"), rata="left", u=20), kosong()]
        for judul, k, kunci, kk, lab in (("ABSTRACT", "abstract", [("background", "Background"), ("objective", "Objective"), ("methods", "Methods"), ("results", "Results"), ("conclusion", "Conclusion")], "keywords", "Keywords"),
                                         ("ABSTRAK", "abstrak", [("latar_belakang", "Latar belakang"), ("tujuan", "Tujuan"), ("metode", "Metode"), ("hasil", "Hasil"), ("kesimpulan", "Kesimpulan")], "kata_kunci", "Kata kunci")):
            x.append(bab(judul, judul == "ABSTRAK"))
            a = b.get(k) or {}
            if not a:
                self.belum.append(judul)
            x.append(isi(" ".join(f"**{n}:** {str(a.get(q) or '[LENGKAPI]').strip()}" for q, n in kunci), False))
            x.append(par(f"**{lab}:** " + ("; ".join(b.get(kk) or []) or "[LENGKAPI kata kunci]"), "IsiNaskah", "left", '<w:ind w:firstLine="0"/>'))

    def karakteristik(self) -> None:
        ids = sorted(self.data, key=lambda r: (list(ekstraksi.KELAS).index(ekstraksi.kelas_desain(self.p, r)), _pendek(self.p, r).lower()))
        kelas = Counter(ekstraksi.kelas_desain(self.p, r) for r in ids)
        tahun = sorted(int(t) for r in ids if (t := _pendek(self.p, r)[-5:].strip(" abcdefgh")).isdigit())
        t = f"Data hasil diekstrak dari {len(ids)} studi" + (f" yang terbit pada {tahun[0]}" + (f" sampai {tahun[-1]}" if tahun[-1] != tahun[0] else "") if tahun else "") + ". "
        t += "Menurut desainnya, terdapat " + _daftar([f"{n} {ekstraksi.KELAS[k][1]}" for k, n in kelas.most_common()]) + ". "
        kosong_ = ekstraksi.tanpa_data(self.p)
        t += (f"Sebanyak {len(kosong_)} studi lain tidak memuat data hasil yang bisa diekstrak. " if kosong_ else "") + f"Karakteristik studi dirangkum pada Tabel {self.n_tabel + 1}."
        self.x += [sub("Karakteristik Studi"), isi(t)]
        self.n_tabel += 1
        baris = []
        for r in ids:
            b = self.data[r].get("baris", [])
            baris.append([f"{_pendek(self.p, r)}^{{{self.nomor(r)}}}", ekstraksi.KELAS[ekstraksi.kelas_desain(self.p, r)][0], _ringkas_sel([z.get("SAMPEL_N", "") for z in b], 2), _ringkas_sel([z.get("INTERVENSI", "") for z in b], 2), _ringkas_sel([z.get("PARAMETER", "") for z in b], 3)])
        self.x += [F.caption_xml(self.n_tabel, "Karakteristik studi yang diikutkan"), tabel(["Penulis, tahun", "Desain", "Sampel atau model", "Intervensi", "Luaran yang diukur"], baris, [1500, 1050, 1900, 2091, 2100]), keterangan("NR (*not reported*).")]

    def risiko_bias(self) -> None:
        kel = TI.kelompok_alat(self.p)
        self.x.append(sub("Risiko Bias"))
        if not kel:
            self.x.append(isi("[LENGKAPI penilaian risiko bias]"))
            self.belum.append("risiko bias")
            return
        kal = []
        for k in kel:
            c = Counter(b[2] for b in k["baris"] if b[2])
            if k["alat"] == "SANRA":
                s = sorted(int(b[2].split("/")[0]) for b in k["baris"] if re.match(r"\d+/", b[2]))
                kal.append(f"Pada {len(k['baris'])} artikel review, skor SANRA berkisar {s[0]} sampai {s[-1]} dari 12." if s else "")
            else:
                kal.append(f"Dengan {k['nama']}, {len(k['baris'])} studi dinilai: " + _daftar([f"{n} {a.lower()}" for a, n in c.most_common()]) + ".")
        self.x.append(isi(" ".join(x for x in kal if x) + f" Rinciannya disajikan pada Tabel {self.n_tabel + 1}" + (f" sampai Tabel {self.n_tabel + len(kel)}" if len(kel) > 1 else "") + " dan Lampiran 3."))
        for k in kel:
            self.n_tabel += 1
            no = list(k["domain"])
            ls, la = 2300, 1241
            ld = (LEBAR - ls - la) // max(1, len(no))
            hit = "000000"
            kep = TI._sel("Penulis, tahun", ls, tebal=True, garis=hit, u=16) + "".join(TI._sel(f"D{n}", ld, tebal=True, garis=hit, u=16) for n in no) + TI._sel("Keseluruhan", la, tebal=True, garis=hit, u=16)
            br = [f"<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>{kep}</w:tr>"]
            for lab, nilai, akhir in k["baris"]:
                s = TI._sel(lab, ls, garis="BFBFBF", u=16)
                for n in no:
                    c = TI.warna_untuk(nilai.get(n, ""), k["alat"])
                    s += TI._sel(TI.TANDA[c] if c else nilai.get(n, "") or "\u2013", ld, {TI.HIJAU: "A9D18E", TI.KUNING: "FFE699", TI.MERAH: "FF9F9F", TI.ABU: "D9D9D9"}.get(c, ""), garis="" if c else "BFBFBF", u=16)
                br.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{s}{TI._sel(akhir or 'belum lengkap', la, garis='BFBFBF', u=16)}</w:tr>")
            w = [ls] + [ld] * len(no) + [la]
            t = (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(w)}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{i}{chr(34)}/>" for i in w)}</w:tblGrid>{"".join(br)}</w:tbl>').replace("Arial", "Times New Roman")
            self.x += [F.caption_xml(self.n_tabel, f"Risiko bias: {k['nama']}"), t, keterangan("; ".join(f"D{n}, {a.lower() if not a.isupper() else a}" for n, a in k["domain"].items() if a) + ". Tanda: " + TI.LEGENDA.get(k["alat"], "+ rendah; \u00d7 tinggi; ? tidak jelas") + ".")]

    def lampiran(self, d: dict, jenis: str) -> None:
        log = _log_cari(self.p)
        per: dict = {}
        for r in log:
            per.setdefault(r.get("query", ""), {})[r.get("source", "")] = max(int(r.get("results") or 0), per.get(r.get("query", ""), {}).get(r.get("source", ""), 0))
        self.x += [bab("LAMPIRAN"), sub("Lampiran 1. Strategi pencarian"), tabel(["No", "Query", "Hasil per basis data"], [[str(i), q, "; ".join(f"{s} {n}" for s, n in h.items())] for i, (q, h) in enumerate(per.items(), 1)] or [["-", "[LENGKAPI]", ""]], [500, 5141, 3000]), kosong()]
        m, t = rob.muat_master(self.p), keputusan.terbaru(self.p)
        keluar = [(r, e) for r, e in t.items() if e.get("tahap") in keputusan.TAHAP_PENUH and e["keputusan"] == "T"]
        self.x += [sub("Lampiran 2. Laporan yang dikeluarkan setelah teks lengkap diperoleh"), tabel(["No", "Artikel", "Alasan"], [[str(i), f"{_pendek(self.p, r)}. {m.get(r, {}).get('title', '')}", prisma.ALASAN[prisma.kode_alasan(e)][0] + (f": {e['alasan'].split(';')[0]}" if e.get("alasan") else "")] for i, (r, e) in enumerate(sorted(keluar), 1)] or [["-", "Tidak ada laporan yang dikeluarkan pada tahap ini", "-"]], [500, 5441, 2700]), kosong()]
        self.x += [sub("Lampiran 3. Risiko bias rinci"), isi("Jawaban setiap pertanyaan dan kutipan sumbernya ada di berkas LAMPIRAN_RISIKO_BIAS.docx.", False), sub("Lampiran 4. Data ekstraksi lengkap"), isi("Semua data hasil, dipisah menurut desain studi, ada di berkas LAMPIRAN_DATA_EKSTRAKSI.docx.", False)]
        if jenis == "sistematis":
            L = "[LENGKAPI, atau tulis tidak dilakukan beserta alasannya]"
            butir = [("Judul", "Sampul"), ("Abstrak", "ABSTRAK"), ("Rasional", "PENDAHULUAN"), ("Tujuan", "PENDAHULUAN"), ("Kriteria kelayakan", "METODE"), ("Sumber informasi", "METODE"), ("Strategi pencarian", "METODE, Lampiran 1"), ("Proses seleksi", "METODE"), ("Proses pengumpulan data", "METODE"), ("Butir data", "METODE"),
                     ("Penilaian risiko bias studi", "METODE"), ("Ukuran efek", L), ("Metode sintesis", "METODE"), ("Penilaian bias pelaporan", L), ("Penilaian kepastian bukti", L), ("Seleksi studi", "HASIL, Gambar 1, Lampiran 2"), ("Karakteristik studi", "HASIL, Tabel 1"), ("Risiko bias dalam studi", "HASIL, Lampiran 3"),
                     ("Hasil tiap studi", "HASIL, Lampiran 4"), ("Hasil sintesis", "HASIL"), ("Bias pelaporan", L), ("Kepastian bukti", L), ("Diskusi", "PEMBAHASAN"), ("Registrasi dan protokol", "METODE"), ("Dukungan", d.get("dukungan") or "[LENGKAPI sumber dana]"), ("Konflik kepentingan", d.get("konflik") or "[LENGKAPI konflik kepentingan]"), ("Ketersediaan data", "Lampiran 3 dan 4")]
            self.x += [kosong(), sub("Lampiran 5. Daftar periksa PRISMA 2020"), tabel(["No", "Butir", "Letak di naskah"], [[str(i), a, b] for i, (a, b) in enumerate(butir, 1)], [600, 4041, 4000])]


def _logo(wb: Path) -> tuple[Path | None, str]:
    f = next((wb / "config" / n for n in LOGO if (wb / "config" / n).exists()), None)
    if not f:
        return None, ""
    b = f.read_bytes()
    lebar = tinggi = 1
    if b[:4] == b"\x89PNG":
        lebar, tinggi = int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    else:
        i = 2
        while i < len(b) - 9:
            if b[i] == 0xFF and b[i + 1] in (0xC0, 0xC1, 0xC2):
                tinggi, lebar = int.from_bytes(b[i + 5:i + 7], "big"), int.from_bytes(b[i + 7:i + 9], "big")
                break
            i += 2 + int.from_bytes(b[i + 2:i + 4], "big") if b[i] == 0xFF else 1
    cx = 1512000
    cy = int(cx * tinggi / lebar)
    x = (f'<w:p><w:pPr><w:spacing w:before="120" w:after="240"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
         f'<wp:docPr id="1" name="Logo" descr="Logo lembaga"/><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
         f'<pic:nvPicPr><pic:cNvPr id="1" name="Logo"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:embed="rIdLogo"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
         f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
    return f, x


def _paket(wb: Path, out: Path, badan: str, logo: Path | None) -> Path:
    """Tulis DOCX dari TEMPLATE_NASKAH.docx (gaya, nomor halaman, margin). Sampul tidak bernomor halaman."""
    dasar = wb / TEMPLATES / "TEMPLATE_NASKAH.docx"
    tmp = out.with_suffix(".tmp.docx")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dasar) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zi.namelist():
            b = zi.read(n)
            if n == "word/document.xml":
                kepala, _, ekor = F._split_document(b.decode("utf-8"))
                b = (kepala + badan + ekor.replace('<w:cols w:space="720"/>', '<w:cols w:space="720"/><w:titlePg/>')).encode("utf-8")
            elif logo and n == "word/_rels/document.xml.rels":
                b = b.decode("utf-8").replace("</Relationships>", f'<Relationship Id="rIdLogo" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/logo{logo.suffix}"/></Relationships>').encode("utf-8")
            elif logo and n == "[Content_Types].xml" and f'Extension="{logo.suffix[1:]}"' not in b.decode("utf-8"):
                b = re.sub(r"(<Types[^>]*>)", rf'\1<Default Extension="{logo.suffix[1:]}" ContentType="image/{"png" if logo.suffix == ".png" else "jpeg"}"/>', b.decode("utf-8"), count=1).encode("utf-8")
            zo.writestr(n, b)
        if logo:
            zo.write(logo, f"word/media/logo{logo.suffix}")
    return docx_ringkas.ganti(tmp, out)


def bangun(p: Path, ctx=None) -> dict:
    """Naskah lengkap. Nama berkas selalu baru, jadi suntingan Anda tidak pernah ditimpa."""
    from . import search
    p, wb = Path(p), Path(__file__).resolve().parent.parent
    jenis, d, b = jenis_review(p), baca_identitas(p), baca_bagian(p)
    tema, draf = narasi.muat_tema(p), narasi.muat_draf(p)
    if not draf:
        raise ValueError("Belum ada draf pembahasan. Jalankan 'Tulis draf pembahasan' dulu.")
    s, (logo_f, logo_x) = Penyusun(p, wb), _logo(wb)
    s.sampul(d, jenis, logo_x)
    s.halaman_judul(d, b)
    s.x.append(bab("PENDAHULUAN"))
    s.paragraf(b.get("pendahuluan"), "PENDAHULUAN")
    s.x.append(bab("METODE"))
    for judul, teks in teks_metode(p, d):
        s.x += [sub(judul)] + [isi(t) for t in teks]
    sudah: set = set()
    aktif = [{**t, "studi": [r for r in t["studi"] if r in s.data]} for t in tema] or [{"judul": k, "studi": []} for k in draf]
    if jenis != "naratif":
        s.x += [bab("HASIL"), sub("Hasil Pencarian")] + [isi(t) for t in teks_seleksi(p)]
        pd = prisma.data(p)
        if pd["unik"]:
            s.x += [prisma._diagram_docx(pd, "id", (520, 160, 3640, 520, 3801)).replace("Arial", "Times New Roman"), par("Gambar 1. Diagram alir PRISMA 2020", rata="center", pra='<w:spacing w:before="120" w:after="120"/>', u=18)]
        s.karakteristik()
        s.risiko_bias()
        s.x.append(sub("Luaran Studi"))
        for t in aktif:
            baris = pilih_baris(p, t, draf.get(t["judul"], []), s.data, sudah)
            if baris:
                k = Counter(ekstraksi.KELAS[ekstraksi.kelas_desain(p, r)][1] for r in dict.fromkeys(r for r, _ in baris))
                s.x.append(isi(f"{t['judul'].split(':')[0]} dilaporkan dalam {sum(k.values())} studi, yaitu {_daftar([f'{n} {a}' for a, n in k.most_common()])}. Temuan utamanya dirangkum pada Tabel {s.n_tabel + 1}."))
                s.tabel_data(t["judul"].split(":")[0], baris)
    s.x.append(bab("PEMBAHASAN"))
    for t in aktif:
        s.x.append(sub(t["judul"]))
        s.paragraf(draf.get(t["judul"]), f"pembahasan {t['judul']}")
        if jenis == "naratif" and (baris := pilih_baris(p, t, draf.get(t["judul"], []), s.data, sudah)):
            s.x.append(isi(f"Data utamanya dirangkum pada Tabel {s.n_tabel + 1}."))
            s.tabel_data(t["judul"].split(":")[0], baris)
    for judul, k in (("Keterbatasan", "keterbatasan"), ("Arah Penelitian Selanjutnya", "arah")):
        s.x.append(sub(judul))
        s.paragraf(b.get(k), judul)
    s.x.append(bab("KESIMPULAN"))
    s.paragraf([b["kesimpulan"]] if b.get("kesimpulan") else [], "KESIMPULAN")
    master = {r["record_id"]: r for r in search.load_master(p)}
    rujukan, kurang = metadata.ambil(ctx, p, s.urut, master), {}
    s.x.append(bab("DAFTAR PUSTAKA"))
    for i, rid in enumerate(s.urut, 1):
        t, k = ekspor.entri_vancouver(rid, master.get(rid), rujukan.get(rid))
        if k:
            kurang[rid] = k
        s.x.append(par(f"{i}. {t}", "Reference"))
    if jenis != "naratif":
        s.lampiran(d, jenis)
    out = _paket(wb, docx_ringkas.versi_baru(p / ekspor.KELUARAN), "".join(s.x), logo_f)
    if jenis != "naratif":
        lampiran_data(ctx, p)
        try:
            TI.buat_rinci(p)
        except (ValueError, OSError):
            pass
    cek = vancouver.periksa_file(out)
    lap = p / ekspor.LAPORAN / f"SITASI_VANCOUVER_{out.stem}.md"
    lap.parent.mkdir(parents=True, exist_ok=True)
    lap.write_text(vancouver.tulis_laporan_md(cek), encoding="utf-8")
    return {"docx": out, "referensi": len(s.urut), "tanpa_metadata": [r for r in s.urut if r not in master], "kurang": kurang, "sitasi_galat": cek["jumlah"]["ERROR"], "laporan": lap,
            "tabel": s.n_tabel, "belum": s.belum, "dilewati": s.lewat, "singkatan": sorted(s.tak_dikenal)}


def lampiran_data(ctx, p: Path) -> Path | None:
    """LAMPIRAN_DATA_EKSTRAKSI.docx: semua baris, satu tabel per desain studi."""
    from .common import Ctx
    ekstraksi.bangun_tabel(p)
    m = tables.validate(tables.load_matrix(p / ekstraksi.TABEL))
    blok, _, _ = F.prepare_blocks(m, Path(__file__).resolve().parent.parent, merge_cells=True, p=p)
    out = p / narasi.FOLDER / "LAMPIRAN_DATA_EKSTRAKSI.docx"
    narasi._cadangkan(out)
    c = ctx or Ctx(p.parent, project=p, quiet=True)
    wb = Path(__file__).resolve().parent.parent
    return _paket(wb, out, bab("LAMPIRAN 4. DATA EKSTRAKSI LENGKAP", False) + "".join(blok.values()), None) if not c.dry_run else None


# ------------------------------------------------------------ kelengkapan
def periksa_lengkap(f: Path, jenis: str) -> list[str]:
    """Bagian wajib yang tidak ada atau belum terisi. Dipakai audit format."""
    with zipfile.ZipFile(f) as z:
        x = z.read("word/document.xml").decode("utf-8")
    ps = [("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", t)), (re.search(r'w:pStyle w:val="([^"]+)"', t) or [0, ""])[1]) for t in re.findall(r"<w:p[ >].*?</w:p>", x, re.S)]
    judul = [t.strip().upper() for t, g in ps if g in ("MainHeading", "SubHeading")]
    wajib = ["ABSTRACT", "ABSTRAK", "PENDAHULUAN", "METODE", *(["HASIL"] if jenis != "naratif" else []), "PEMBAHASAN", "KESIMPULAN", "DAFTAR PUSTAKA", *(["LAMPIRAN"] if jenis != "naratif" else [])]
    m = [f"Bab {w} tidak ada" for w in wajib if w not in judul]
    if not any(re.fullmatch(r"(SYSTEMATIC|SCOPING|LITERATURE) REVIEW", t.strip()) for t, _ in ps[:3]):
        m.append("Sampul tidak ada")
    if x.count("<w:tbl>") + x.count("<w:tbl ") < 2:
        m.append("Tabel hasil belum ada di naskah")
    if not re.search(r"vertAlign w:val=.superscript", x):
        m.append("Sitasi belum berbentuk superskrip")
    n = len(re.findall(r'w:val="yellow"', x))
    return m + ([f"{n} isian kuning [LENGKAPI] belum diisi"] if n else [])
