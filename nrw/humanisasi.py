# -*- coding: utf-8 -*-
"""Humanisasi berbasis rumus: mengenali pola kalimat yang pada data penulis lebih sering disorot kuning oleh GPTZero,
lalu membantu mengubahnya. Naskah asli tidak pernah ditimpa; setiap perubahan diperiksa keutuhannya per kalimat."""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape, unescape

from . import pola, revisi
from .common import WorkbenchError

RUMUS = Path(__file__).resolve().parent.parent / "config" / "rumus_humanisasi.json"

NAMA_FITUR = {
    "pola:yaitu_yakni": "kalimat memakai 'yaitu' atau 'yakni'", "pola:tetapi_namun_tengah": "ada ', tetapi' atau ', namun' di tengah kalimat",
    "pola:serta": "kalimat memakai 'serta'", "pola:berpotensi_sebagai": "kalimat memakai 'potensi' atau 'berpotensi'",
    "pola:sehingga": "kalimat memakai 'sehingga'", "pola:deret_tiga": "ada deret tiga unsur (A, B, dan C)", "pola:pasif_di": "ada kata kerja pasif 'di-'",
    "pola:menunjukkan_bahwa": "memakai 'menunjukkan/melaporkan bahwa'", "pola:melalui": "kalimat memakai 'melalui'", "pola:titik_dua": "kalimat memakai titik dua",
    "koma:0": "kalimat tanpa koma", "koma:4+": "kalimat berkoma empat atau lebih", "bagian:kesimpulan": "kalimat berada di Kesimpulan",
    "antarkalimat:tanpa_istilah_bersama": "tidak ada istilah yang diulang dari kalimat sebelumnya",
    "antarkalimat:kata_awal_sama": "kata pertama sama dengan kalimat sebelumnya", "posisi:pembuka": "kalimat pembuka paragraf",
}


def nama_fitur(x: str) -> str:
    if x in NAMA_FITUR:
        return NAMA_FITUR[x]
    jenis, _, v = x.partition(":")
    return {"kata": f"kalimat memakai kata '{v}'", "panjang": f"panjang kalimat {v} kata", "awal": f"kalimat diawali '{v}'",
            "bagian": f"kalimat berada di bagian {v}", "posisi": f"posisi {v} dalam paragraf"}.get(jenis, f"{jenis}: {v.replace('_', ' ')}")


def muat(path: Path | None = None) -> dict:
    f = Path(path or RUMUS)
    if not f.is_file():
        raise WorkbenchError(f"Daftar rumus belum ada ({f.name} di folder config). Rumus dibuat dari data Anda sendiri.")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        d["rumus"], d["ambang"]
    except (json.JSONDecodeError, KeyError) as e:
        raise WorkbenchError(f"{f.name} rusak atau bukan daftar rumus.") from e
    return d


def kalimat_rumus(r: dict) -> str:
    akibat = "lebih sering disorot kuning (risiko tinggi)" if r["arah"] == "tinggi" else "lebih jarang disorot kuning (risiko rendah)"
    return (f"Jika {nama_fitur(r['fitur'])}, menunjukkan kalimat {akibat}: {r['pct_kuning_dengan']}% vs {r['pct_kuning_tanpa']}%, "
            f"{r['n']} kalimat, searah di {r['naskah_setuju']} dari {r['naskah_diuji']} naskah, artikel terbit: {r['artikel_terbit']}.")


# ---------------------------------------------------------------- menilai naskah
def _id(teks: str) -> str:
    return "K" + hashlib.sha1(pola.rata(teks).encode()).hexdigest()[:8]


def nilai(naskah: Path, data: dict) -> list[dict]:
    """Semua kalimat isi dengan skor risiko dan rumus yang cocok."""
    aktif = [r for r in data["rumus"] if r["tingkat"] != "dugaan"]
    out = []
    for s in pola.kalimat_docx(revisi._docx(naskah)["isi"]):
        f = pola.fitur(s) | {"kata:" + w for w in re.findall(r"[a-z]{3,}", s["teks"].lower())}
        cocok = [r for r in aktif if r["fitur"] in f]
        # fitur 'pola:x' dan 'kata:x' yang sama hanya dihitung sekali
        unik = {}
        for r in cocok:
            unik.setdefault((r["n"], r["pct_kuning_dengan"], r["selisih_rerata"]), r)
        cocok = list(unik.values())
        skor = sum(r["lr"] for r in cocok)
        out.append(dict(s, id=_id(s["teks"]), skor=round(skor, 3), rumus=cocok, tinggi=skor > data["ambang"]))
    return out


def laporan(ctx, naskah: Path, data: dict | None = None) -> Path | None:
    from .docx_ringkas import tulis_docx
    data = data or muat()
    semua = nilai(naskah, data)
    tinggi = sorted((s for s in semua if s["tinggi"]), key=lambda s: -s["skor"])
    ctx.say(f"{len(tinggi)} dari {len(semua)} kalimat berpola risiko tinggi.")
    if ctx.dry_run or not tinggi:
        return None
    rows = [[s["id"], s["bagian"], s["teks"],
             "; ".join(nama_fitur(r["fitur"]) for r in sorted(s["rumus"], key=lambda r: -r["lr"]) if r["arah"] == "tinggi")]
            for s in tinggi]
    out = _baru(naskah, "_risiko", ".docx")
    tulis_docx(out, "Kalimat berpola risiko tinggi", ["ID", "Bagian", "Kalimat", "Rumus yang cocok"], rows,
               "Urut dari skor tertinggi. Rumus berasal dari data Anda dan hanya menebak lemah sampai sedang; "
               "tidak memperkirakan skor GPTZero dan tidak membuktikan asal tulisan.")
    ctx.say(f"Laporan: {out}")
    return out


def _baru(src: Path, akhiran: str, ext: str) -> Path:
    src = Path(src)
    out = src.with_name(src.stem + akhiran + ext)
    i = 2
    while out.exists():
        out = src.with_name(f"{src.stem}{akhiran}{i}{ext}")
        i += 1
    return out


# ---------------------------------------------------------------- pengubahan
def _huruf_besar(s: str) -> str:
    return s[:1].upper() + s[1:]


def usul_otomatis(s: dict, aktif: set[str]) -> str:
    """Perubahan aman tanpa AI, hanya untuk pola yang memang ada di daftar rumus risiko tinggi."""
    t = s["teks"]

    def belah(t, rx, sambung):
        m = re.search(rx, t)
        if not m:
            return t
        kiri, kanan = t[:m.start()], t[m.end():]
        if kiri.count("(") > kiri.count(")") or min(len(kiri.split()), len(kanan.split())) < 6:
            return t
        if re.search(r"\b(bukan|tidak hanya|tidak saja|meski\w*|walau\w*|jika|bila|apabila)\b", kiri, re.I):
            return t
        return f"{kiri}. {sambung}, {kanan}"
    if "pola:tetapi_namun_tengah" in aktif:
        t = belah(t, r", (tetapi|namun) ", "Namun")
    if "pola:sehingga" in aktif:
        t = belah(t, r", sehingga ", "Dengan demikian")
    if "pola:titik_dua" in aktif:
        m = re.search(r": (?=[a-z])", t)
        butir = t[m.end():].split(",")[0] if m else ""  # hanya untuk daftar, bukan klausa penjelas atau alasan
        daftar = len(butir.split()) <= 6 and not re.search(r"\b(tidak|bukan|belum|me\w{3,}|ber\w{3,}|di\w{4,})\b", butir)
        if m and daftar and len(t[:m.start()].split()) >= 5 and "," in t[m.end():] and t[:m.start()].count("(") == t[:m.start()].count(")"):
            t = t[:m.start()] + ", yaitu " + t[m.end():]
    return _huruf_besar(t)


ARAH_BEBAS = {"dapat"}  # 'dapat' boleh berubah hanya bila tetap ada penanda kemungkinan lain


def _utuh(lama: str, baru: str, miring: set[str]) -> list[str]:
    """Alasan menolak satu kalimat ubahan. Kosong = lolos."""
    alasan = []
    for nama, rx in (("angka", r"\d+(?:[.,]\d+)*"), ("sitasi/kurung", r"\[[^\]]*\]|\([^()]*\)"), ("kata arah atau negasi", revisi.ARAH.pattern)):
        a, b = (Counter(m.group(0).lower() for m in re.finditer(rx, x if nama != "kata arah atau negasi" else x.lower())) for x in (lama, baru))
        if a != b:
            alasan.append(nama)
    nama_diri = lambda x: {w.lower() for w in re.findall(r"(?<![.!?]\s)(?<!^)\b\w*[A-Z]\w*", x)}
    if nama_diri(lama) - {w.lower() for w in re.findall(r"\w+", baru)}:
        alasan.append("nama atau singkatan hilang")
    if any(m in lama.lower() and m not in baru.lower() for m in miring):
        alasan.append("istilah miring hilang")
    if not 0.7 <= len(baru.split()) / max(len(lama.split()), 1) <= 1.4:
        alasan.append("panjang berubah terlalu jauh")
    return alasan


RUN = re.compile(r"<w:r(?: [^>]*)?(?<!/)>.*?</w:r>", re.S)
PAR = re.compile(r"<w:p(?: [^>]*)?(?<!/)>.*?</w:p>", re.S)
TEKS_RUN = re.compile(r"<w:t(?: [^>]*)?>([^<]*)</w:t>|<w:(tab|br)\b[^>]*/>")
SEDERHANA = re.compile(r"<w:r(?: [^>]*)?>(?:<w:rPr>.*?</w:rPr>|<w:rPr/>)?(?:<w:t(?: [^>]*)?>[^<]*</w:t>|<w:lastRenderedPageBreak/>)*</w:r>", re.S)
ISTIMEWA = re.compile(r"<w:i/>|<w:i w:val=\"(?:1|true|on)\"/>|superscript|subscript")


def _ganti_di_paragraf(p: str, lama: str, baru: str) -> str | None:
    """Ganti satu kalimat di XML paragraf. Hanya huruf yang berubah yang disentuh, jadi format, tautan, dan
    nomor sitasi di bagian lain tetap utuh. None bila perubahan mengenai tautan, bidang, atau format khusus."""
    runs = []  # (awal_xml, akhir_xml, teks, rPr, boleh_diubah)
    for m in RUN.finditer(p):
        r = m.group(0)
        teks = "".join(unescape(k.group(1), {"&quot;": '"', "&apos;": "'"}) if k.group(1) is not None else " " for k in TEKS_RUN.finditer(r))
        rpr = re.search(r"<w:rPr>.*?</w:rPr>", r, re.S)
        depan = p[:m.start()]
        dikunci = any(len(re.findall(rf"<w:{t}\b[^>]*(?<!/)>", depan)) > depan.count(f"</w:{t}>") for t in ("hyperlink", "sdt", "ins", "del", "fldSimple"))
        dikunci |= depan.count('fldCharType="begin"') > depan.count('fldCharType="end"')
        runs.append((m.start(), m.end(), teks, rpr.group(0) if rpr else "", bool(SEDERHANA.fullmatch(r)) and not dikunci))
    penuh = "".join(r[2] for r in runs)
    a = penuh.find(lama)
    if a < 0:
        return None
    posisi, pos = [], 0
    for r in runs:
        posisi.append((pos, pos + len(r[2])))
        pos += len(r[2])
    rpr_huruf = [r[3] for r in runs for _ in r[2]]
    biasa = Counter(f for f in rpr_huruf[a:a + len(lama)] if not ISTIMEWA.search(f)).most_common(1)
    dasar = biasa[0][0] if biasa else ""
    khusus = {}  # potongan miring/superskrip yang bila ditulis ulang harus tetap berformat
    for r, (x, y) in zip(runs, posisi):
        if ISTIMEWA.search(r[3]) and r[2].strip() and x < a + len(lama) and y > a:
            khusus[r[2].strip()] = r[3]
    pecah = lambda s: re.findall(r"\w+|\W", s)
    A, B = pecah(lama), pecah(baru)
    ofs_a, ofs_b = [0], [0]
    for t in A:
        ofs_a.append(ofs_a[-1] + len(t))
    for t in B:
        ofs_b.append(ofs_b[-1] + len(t))
    ubah = []  # (awal, akhir, teks baru) dalam posisi paragraf
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if tag != "equal":
            ubah.append((a + ofs_a[i1], a + ofs_a[i2], baru[ofs_b[j1]:ofs_b[j2]]))
    potongan = {}  # indeks run -> daftar (awal_lokal, akhir_lokal, teks, rPr)
    for u, v, teks in ubah:
        if u < v:
            kena = [i for i, (x, y) in enumerate(posisi) if x < v and y > u and y > x]
        else:  # sisipan murni: tempel ke run sebelumnya, atau sesudahnya bila yang sebelumnya terkunci
            kena = [i for i, (x, y) in enumerate(posisi) if x < u <= y and runs[i][4]] or [i for i, (x, y) in enumerate(posisi) if x <= u < y]
            kena = kena[:1]
        if not kena or not all(runs[i][4] for i in kena):
            return None
        for i, j in zip(kena, kena[1:]):
            if re.sub(r"<w:(proofErr|bookmarkStart|bookmarkEnd)\b[^>]*/>|\s", "", p[runs[i][1]:runs[j][0]]):
                return None
        if ISTIMEWA.search(runs[kena[0]][3]) and any(ch.isdigit() for ch in penuh[u:v]) and penuh[u:v] not in teks:
            return None  # nomor sitasi superskrip tidak dipindah
        for n, i in enumerate(kena):
            x, y = posisi[i]
            potongan.setdefault(i, []).append((max(u - x, 0), min(v, y) - x, teks if n == 0 else "", dasar))

    def run(rpr, teks):
        return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(teks)}</w:t></w:r>' if teks else ""

    def sisipan(teks):
        if not khusus:
            return run(dasar, teks)
        rx = "(" + "|".join(re.escape(k) for k in sorted(khusus, key=len, reverse=True)) + ")"
        return "".join(run(khusus.get(s, dasar), s) for s in re.split(rx, teks) if s)
    for i in sorted(potongan, reverse=True):
        mulai, akhir, teks, rpr, _ = runs[i]
        isi, k = "", 0
        for u, v, ganti, _d in sorted(potongan[i]):
            isi += run(rpr, teks[k:u]) + sisipan(ganti)
            k = v
        isi += run(rpr, teks[k:])
        p = p[:mulai] + isi + p[akhir:]
    return p


def terapkan(ctx, naskah: Path, ganti: dict, data: dict | None = None, akhiran: str = "_humanisasi") -> dict:
    """ganti = {id: kalimat baru}. Tulis berkas baru; kalimat yang tidak lolos pemeriksaan tidak diubah."""
    data = data or muat()
    naskah = Path(naskah)
    daftar = {s["id"]: s for s in nilai(naskah, data)}
    miring = set(revisi._docx(naskah)["miring"])
    with zipfile.ZipFile(naskah) as z:
        x = z.read("word/document.xml").decode("utf-8")
    tabel = [m.span() for m in re.finditer(r"<w:tbl>.*?</w:tbl>", x, re.S)]
    diubah, ditolak, antre = [], [], []
    for kid, baru in ganti.items():
        s = daftar.get(kid)
        baru = " ".join(str(baru).split())
        if not s:
            ditolak.append((kid, "", "ID tidak ada di naskah ini"))
        elif baru and baru != s["teks"]:
            alasan = _utuh(s["teks"], baru, miring)
            if alasan:
                ditolak.append((kid, s["teks"], ", ".join(alasan)))
            else:
                antre.append((kid, s["teks"], baru))
    for kid, lama, baru in antre:
        for m in PAR.finditer(x):
            p = m.group(0)
            if any(a <= m.start() < b for a, b in tabel) or "<w:txbxContent" in p:
                continue
            hasil = _ganti_di_paragraf(p, lama, baru)
            if hasil:
                x = x[:m.start()] + hasil + x[m.end():]
                diubah.append((kid, lama, baru))
                break
        else:
            ditolak.append((kid, lama, "letaknya memuat tautan, bidang sitasi, atau format yang tidak aman diubah"))
    out = None
    if diubah and not ctx.dry_run:
        out = _baru(naskah, akhiran, ".docx")
        with zipfile.ZipFile(naskah) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
            for i in zi.infolist():
                zo.writestr(i, x.encode("utf-8") if i.filename == "word/document.xml" else zi.read(i.filename))
        beda = revisi.periksa(naskah, out)
        catatan = [f"# Perubahan pada {naskah.name}", "",
                   "Pemeriksa keutuhan: " + ("LOLOS" if not beda else "PERIKSA\n- " + "\n- ".join(beda)), ""]
        for kid, lama, baru in diubah:
            catatan += [f"## {kid}", f"- Lama: {lama}", f"- Baru: {baru}", ""]
        for kid, lama, al in ditolak:
            catatan += [f"## {kid} (tidak diubah: {al})", f"- {lama}", ""]
        out.with_suffix(".perubahan.md").write_text("\n".join(catatan), encoding="utf-8")
        ctx.say(f"Berkas baru: {out}\nDaftar perubahan: {out.with_suffix('.perubahan.md').name}")
        ctx.say("Pemeriksa keutuhan: " + ("LOLOS" if not beda else "ADA PERBEDAAN, baca daftar perubahan"))
    ctx.say(f"{len(diubah)} kalimat diubah, {len(ditolak)} ditolak. Baca hasilnya: makna tidak bisa dinilai program.")
    return {"docx": out, "diubah": diubah, "ditolak": ditolak}


def otomatis(ctx, naskah: Path, data: dict | None = None) -> dict:
    data = data or muat()
    aktif = {r["fitur"] for r in data["rumus"] if r["arah"] == "tinggi" and r["tingkat"] != "dugaan"}
    ganti = {}
    for s in nilai(naskah, data):
        if s["tinggi"]:
            u = usul_otomatis(s, aktif)
            if u != s["teks"]:
                ganti[s["id"]] = u
    if not ganti:
        ctx.say("Tidak ada kalimat yang bisa diubah dengan aman tanpa AI. Pakai 'paket' untuk penulisan ulang.")
        return {"docx": None, "diubah": [], "ditolak": []}
    return terapkan(ctx, naskah, ganti, data)


def paket(ctx, naskah: Path, data: dict | None = None, maks: int = 0) -> Path | None:
    """Berkas tugas untuk AI online: rumus, contoh templat risiko rendah, dan kalimat berisiko."""
    data = data or muat()
    tinggi = sorted((s for s in nilai(naskah, data) if s["tinggi"]), key=lambda s: -s["skor"])[:maks or None]  # semua: uji 1-1-2027, dosis kecil nyaris tak menggeser skor
    if not tinggi:
        ctx.say("Tidak ada kalimat berpola risiko tinggi.")
        return None
    baris = ["# Tugas: tulis ulang kalimat naskah ilmiah mengikuti pola penulis sendiri", "",
             "Aturan wajib: jangan mengubah angka, satuan, sitasi, isi kurung, nama, istilah ilmiah, arah temuan, negasi, atau tingkat "
             "kepastian (dapat, mungkin, berpotensi tetap ada). Jangan menambah fakta. Bahasa Indonesia baku. "
             "Kalau sebuah kalimat tidak bisa diubah tanpa melanggar ini, jangan sertakan.", "",
             'Jawab hanya JSON: {"ID": "kalimat baru", ...}. Satu nilai boleh berisi dua kalimat.', "", "## Pola yang dihindari"]
    baris += [f"- {nama_fitur(r['fitur'])}" for r in data["rumus"] if r["arah"] == "tinggi" and r["tingkat"] == "kuat" and not r["fitur"].startswith(("bagian:", "antarkalimat:tanpa"))]
    baris += ["", "## Pola yang disarankan (bila wajar)"]
    baris += [f"- {nama_fitur(r['fitur'])}" for r in data["rumus"] if r["arah"] == "rendah" and r["tingkat"] != "dugaan" and r["fitur"] != "posisi:pembuka"]
    baris += ["", "## Contoh templat kalimat penulis yang berisiko rendah (tiru bentuknya, bukan isinya)"]
    for bg in dict.fromkeys(s["bagian"] for s in tinggi):
        contoh = data.get("contoh_rendah", {}).get(bg, [])[:5]
        if contoh:
            baris += [f"### {bg}"] + [f"- {c}" for c in contoh]
    baris += ["", "## Kalimat yang ditulis ulang"]
    for s in tinggi:
        baris += [f"{s['id']} [{s['bagian']}] {s['teks']}"]
    if ctx.dry_run:
        ctx.say(f"[dry-run] {len(tinggi)} kalimat akan dimasukkan ke paket.")
        return None
    out = _baru(naskah, "_paket_AI", ".md")
    out.write_text("\n".join(baris) + "\n", encoding="utf-8")
    ctx.say(f"Paket untuk AI ({len(tinggi)} kalimat): {out}\nLampirkan ke AI, simpan jawabannya sebagai berkas .json, lalu pilih 'terapkan'.")
    return out


def baca_jawaban(f: Path) -> dict:
    f = Path(f)
    if not f.is_file():
        raise WorkbenchError(f"Berkas jawaban tidak ditemukan: {f}")
    t = f.read_text(encoding="utf-8-sig", errors="replace")
    m = re.search(r"\{.*\}", t, re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        d = None
    if not isinstance(d, dict):
        raise WorkbenchError('Jawaban bukan JSON {"ID": "kalimat baru"}.')
    return d


def daftar_rumus(ctx, data: dict | None = None, tingkat: tuple = ("kuat", "sedang", "dugaan")) -> None:
    data = data or muat()
    for t in tingkat:
        ctx.say(f"\n[{t.upper()}]")
        for r in data["rumus"]:
            if r["tingkat"] == t:
                ctx.say("  " + kalimat_rumus(r))


def menu(ctx) -> None:
    ctx.say("  [1] Periksa naskah: tandai kalimat berpola risiko tinggi\n  [2] Ubah otomatis (perubahan aman saja)\n"
            "  [3] Buat paket tulis ulang untuk AI\n  [4] Terapkan jawaban AI\n  [5] Lihat daftar rumus\n  [0] Kembali")
    p = ctx.ask("Nomor: ").strip()
    tanya = lambda s: ctx.ask(s).strip().strip('"')
    aksi = {"1": "periksa", "2": "ubah", "3": "paket", "4": "terapkan", "5": "rumus"}.get(p)
    if not aksi:
        return
    berkas = [] if aksi == "rumus" else [tanya("Naskah (.docx): ")]
    if aksi == "terapkan":
        berkas.append(tanya("Jawaban AI (.json): "))
    jalankan(ctx, aksi, berkas)


def jalankan(ctx, aksi: str, berkas: list[str]) -> int:
    perlu = {"periksa": 1, "ubah": 1, "paket": 1, "terapkan": 2, "rumus": 0}[aksi]
    if len([b for b in berkas if b]) < perlu:
        raise WorkbenchError(f"Aksi '{aksi}' perlu {perlu} berkas.")
    if aksi == "rumus":
        daftar_rumus(ctx)
    elif aksi == "periksa":
        laporan(ctx, Path(berkas[0]))
    elif aksi == "ubah":
        otomatis(ctx, Path(berkas[0]))
    elif aksi == "paket":
        paket(ctx, Path(berkas[0]))
    else:
        terapkan(ctx, Path(berkas[0]), baca_jawaban(Path(berkas[1])))
    return 0
