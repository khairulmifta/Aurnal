# -*- coding: utf-8 -*-
"""Kriteria inklusi di cmd, untuk topik apa pun. Pilihan diambil dari kata kunci proyek dan hasil pencarian, lengkap dengan jumlahnya.

Logikanya: istilah di dalam satu kelompok digabung ATAU, antar-kelompok digabung DAN.
Hasil: 01_SCOPE/KRITERIA_INKLUSI.txt (dibaca AI) dan KRITERIA.json (dibaca aturan otomatis)."""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from . import proses, ui
from .common import Ctx, WorkbenchError, now_iso, read_text_any
from .search import load_master

KRITERIA_TXT = "KRITERIA_INKLUSI.txt"
KRITERIA_JSON = "KRITERIA.json"
KELOMPOK_ISTILAH = ("sumber", "konsep", "konteks")

# (kode, nama, penjelasan, istilah siap pakai). Istilah siap pakai hanya tampil bila sering muncul di hasil pencarian.
KELOMPOK = [
    ("sumber", "Topik utama", "Bahan, zat, sel, alat, atau penyakit yang harus dibahas setiap artikel. Contoh: gambir, Uncaria gambir.", [
        ("dental pulp stem cells (DPSC)", r"dental pulp stem|\bDPSCs?\b|dental pulp-derived"),
        ("SHED / gigi susu", r"\bSHED\b|exfoliated deciduous"),
        ("periodontal ligament stem cells", r"periodontal ligament stem|\bPDLSCs?\b"),
        ("bone marrow MSC", r"bone marrow (?:mesenchymal|stromal)|\bBM-?MSCs?\b"),
        ("adipose-derived MSC", r"adipose[- ]derived|\bADSCs?\b"),
    ]),
    ("konsep", "Intervensi atau konsep", "Yang diuji atau diteliti. Contoh: antibakteri, ekstrak, exosome. Boleh dikosongkan.", [
        ("exosome", r"exosome"),
        ("extracellular vesicle (EV/sEV)", r"extracellular vesicle|\bsEVs?\b|\bEVs?\b"),
        ("secretome", r"secretome"),
        ("antibakteri / antimikroba", r"anti-?(?:bacterial|microbial|fungal|biofilm)|anti-?(?:bakteri|mikroba|jamur)|daya hambat"),
        ("antiinflamasi", r"anti-?inflam\w*"),
        ("antioksidan", r"anti-?ox\w*|anti-?oks\w*"),
    ]),
    ("konteks", "Konteks, populasi, atau luaran", "Tempat atau hasil yang diukur. Contoh: gigi dan mulut, penyembuhan luka. Boleh dikosongkan.", [
        ("gigi dan mulut", r"\boral (?:health|hygiene|cavity|care|mucos\w*|ulcer\w*|bacteri\w*|pathogen\w*)|\bdental\b|dentist\w*|\btooth|\bteeth\b|\bgigi\b|\bmulut\b|gingiv\w*|mouthwash|toothpaste|stomatitis|obat kumur"),
        ("periodontal", r"periodont\w*"),
        ("endodontik / saluran akar", r"endodont\w*|root canal|saluran akar"),
        ("karies / plak", r"\bcaries\b|\bkaries\b|\bplaque\b|\bplak\b|cariogenic|streptococcus mutans"),
        ("penyembuhan luka", r"wound healing|penyembuhan luka|re-?epitheli\w*"),
        ("regenerasi jaringan / tulang", r"tissue (?:regenerat\w*|repair)|bone (?:regenerat\w*|formation|defect)|osteogen\w*"),
        ("inflamasi", r"inflam\w*"),
    ]),
]
JENIS_STUDI = [
    ("uji klinis / manusia", r"clinical trial|randomi[sz]ed|\bpatients?\b|\bparticipants?\b|\bpasien\b|\bresponden\b"),
    ("in vivo / model hewan", r"in vivo|animal model|\brats?\b|\bmice\b|\bmouse\b|\brabbits?\b|\btikus\b|\bmencit\b|\bkelinci\b"),
    ("in vitro / laboratorium", r"in vitro|inhibition zone|\bMIC\b|zona hambat|daya hambat|cell line|cell culture"),
    ("in silico / komputasi", r"in silico|molecular docking|molecular dynamics"),
    ("observasional", r"cross[- ]sectional|cohort|case[- ]control|survey|potong lintang"),
]
EKSKLUSI = [
    ("kanker / tumor", r"cancer|tumou?r|carcinoma|oncolog\w*|kanker"), ("COVID-19", r"COVID|SARS-CoV-2"),
    ("kardiovaskular", r"cardiac|myocard\w*"), ("saraf / otak", r"neuron\w*|\bbrain\b|spinal cord"),
    ("ginjal / hati", r"kidney|renal|hepat\w*|\bliver\b"), ("diabetes", r"diabet\w*"),
    ("pertanian / budidaya", r"agricultur\w*|cultivation|farmer|petani|budidaya|pestisida|pesticide"),
    ("pangan / teknik material", r"\bfood packaging\b|composite|tribolog\w*|mechanical propert\w*|photocatal\w*"),
]
REVIEW = re.compile(r"\breview\b|meta-?analys[ie]s|\btinjauan (?:pustaka|literatur|sistematis|naratif)|\bkajian (?:pustaka|literatur)|\bstudi (?:pustaka|literatur)", re.I)
BAHASA = [("Inggris dan Indonesia", ["en", "id"]), ("Inggris saja", ["en"]), ("Indonesia saja", ["id"]), ("Semua bahasa", [])]
PILIHAN_REVIEW = [("latar", "Pisahkan untuk latar belakang", "Tidak dianalisis dan tidak dinilai, tetapi daftarnya disimpan di LATAR_BELAKANG.csv. Disarankan untuk tinjauan sistematis."),
                  ("tolak", "Tolak", "Dikeluarkan dengan alasan 'artikel review'."),
                  ("ikut", "Ikutkan sebagai studi", "Dinilai seperti studi lain. Cocok untuk tinjauan naratif atau tinjauan payung.")]
PILIHAN_ABSTRAK = [("kirim_manual", "Simpan semuanya untuk ditinjau (R)", "Tidak ada yang dibuang hanya karena abstraknya kosong."),
                   ("judul", "Simpan yang judulnya memuat topik utama", "Yang judulnya tidak menyebut topik utama ditolak."),
                   ("tolak_t", "Tolak semuanya", "Hanya bila Anda memang tidak ingin meninjaunya.")]

STOP = set("""a about above after again against all also although am an and any are as at be because been before being below between both
but by can could did do does doing down during each few for from further had has have having he her here hers him his how however i if in
into is it its itself just let may me might more most much must my no nor not now of off on once only or other our out over own same she should
so some such than that the their theirs them then there these they this those through to too under until up very was we were what when where
which while who whom why will with within without would yes yet study studies results result effects effect using used use showed shown group
groups analysis cells cell data method methods related based models model found different significant significantly levels level increased
decreased compared human humans article paper present presented potential role roles possible evidence therapeutic new novel approach approaches
first two three high low type types well way ways uses aim aims background objective objectives conclusion conclusions materials
experimental control controls treatment treatments expression expressed activity process processes known research review reviews
yang dan atau dengan untuk pada dari dalam adalah ini itu tidak oleh sebagai terhadap hasil penelitian menggunakan dapat antara serta memiliki""".split())


def _texto(r: dict) -> str:
    return f"{r.get('title', '')} {r.get('abstract', '') or ''}"


def hitung(records: list[dict], pola: str) -> int:
    rx = re.compile(pola, re.I)
    return sum(1 for r in records if rx.search(_texto(r)))


def kata_sering(records: list[dict], minimal_dokumen: int = 3, n: int = 25) -> list[tuple[str, int]]:
    cnt: Counter = Counter()
    for r in records:
        toks = set(re.findall(r"[a-z][a-z\-]{3,}", _texto(r).lower()))
        cnt.update(t for t in toks if t not in STOP)
    return [(k, v) for k, v in cnt.most_common(400) if v >= minimal_dokumen][:n]


def ejaan_mirip(kata: str, kosakata: Counter) -> list[tuple[str, int]]:
    """Ejaan lain yang benar-benar muncul di judul, misalnya gambir -> gambier. Bentuk jamak tidak perlu, karena sudah tercakup."""
    k = kata.lower().split()[-1]
    if len(k) < 5:
        return []
    return [(m, kosakata[m]) for m in difflib.get_close_matches(k, list(kosakata), n=6, cutoff=0.86) if k not in m and m not in k and kosakata[m] >= 3]


def _nomor_dari(jawab: str, maks: int) -> list[int]:
    if not jawab:
        return []
    out = []
    for bagian in re.split(r"[,\s]+", jawab):
        if re.fullmatch(r"\d+-\d+", bagian):
            a, b = map(int, bagian.split("-"))
            out += list(range(a, b + 1))
        elif bagian.isdigit():
            out.append(int(bagian))
    return sorted({n for n in out if 1 <= n <= maks})


def istilah(kata: str) -> tuple[str, str]:
    """(label, pola). Istilah pendek dicocokkan sebagai kata utuh, supaya 'oral' tidak cocok dengan 'temporal'."""
    k = " ".join(kata.split())
    return k, r"\b" + re.escape(k).replace(r"\ ", r"[\s-]+") + (r"\b" if len(k) <= 4 else "")


def muat(p: Path) -> dict | None:
    f = Path(p) / "01_SCOPE" / KRITERIA_JSON
    if not f.exists():
        return None
    try:
        return json.loads(read_text_any(f))
    except ValueError:
        return None


def sidik(kr: dict | None) -> str:
    """Penanda isi kriteria. Berubah bila kriterianya berubah, sehingga keputusan lama bisa dikenali."""
    isi = {k: v for k, v in (kr or {}).items() if k not in ("dibuat", "dasar_entri")}
    return hashlib.sha256(json.dumps(isi, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------ pertanyaan
def _satu(ctx: Ctx, judul: str, pilihan: list, bawaan: int = 1) -> int:
    ctx.say(ui.bagian(judul))
    for i, (_, nama, ket) in enumerate(pilihan, 1):
        ctx.say(f"  {ui.warnai(f'[{i}]', 'bold', 'cyan')} {ui.warnai(nama, 'bold')}" + (ui.redup("  (bawaan)") if i == bawaan else ""))
        for b in ui.bungkus(ket, "      ") if ket else []:
            ctx.say(ui.redup(b))
    j = ctx.ask(f"Pilih nomor (Enter = {bawaan}): ").strip()
    return int(j) if j.isdigit() and 1 <= int(j) <= len(pilihan) else bawaan


def _kelompok(ctx: Ctx, records: list, judul: str, ket: str, opsi: list, kosakata: Counter | None = None) -> list[dict]:
    """Satu kelompok istilah. Jawaban boleh nomor, kata yang diketik langsung, atau keduanya bergantian."""
    ctx.say(ui.bagian(judul))
    for b in ui.bungkus(ket, "  "):
        ctx.say(ui.redup(b))
    for i, (label, _, k) in enumerate(opsi, 1):
        ctx.say(f"  {ui.warnai(f'[{i:>2}]', 'bold', 'cyan')} {label}  {ui.redup(f'({k})')}")
    terpilih: list = []
    while True:
        j = ctx.ask("Nomor (contoh 1,3) atau ketik kata sendiri dipisah koma. Enter = " + ("selesai: " if terpilih else "lewati: ")).strip()
        if not j:
            break
        if re.fullmatch(r"[\d,\s-]+", j):
            terpilih += [opsi[n - 1] for n in _nomor_dari(j, len(opsi))]
            break
        for kata in (x.strip() for x in j.lstrip("+").split(",") if x.strip()):
            label, pola = istilah(kata)
            terpilih.append((label, pola, hitung(records, pola)))
            ctx.say(f"    + {label} ({terpilih[-1][2]})")
            mirip = ejaan_mirip(kata, kosakata) if kosakata else []
            if mirip and ctx.ask(f"      Ejaan mirip juga muncul: {', '.join(f'{m} ({n})' for m, n in mirip)}. Ikutkan? [y/n] (Enter = y): ").strip().lower() != "n":
                terpilih += [(m, istilah(m)[1], n) for m, n in mirip]
    unik = {l: {"label": l, "pola": q, "jumlah": n} for l, q, n in terpilih}
    return list(unik.values())


def _opsi_istilah(records: list, kunci: list[str], siap: list) -> list:
    """Kata kunci proyek lebih dulu, lalu istilah siap pakai yang muncul di minimal 2% hasil."""
    batas = max(1, len(records) // 50)
    hasil = {}
    for label, pola in [istilah(k) for k in kunci] + siap:
        n = hitung(records, pola)
        if n >= (1 if (label, pola) not in siap else batas):
            hasil.setdefault(label.lower(), (label, pola, n))
    return list(hasil.values())[:18]


def kata_kunci(p: Path) -> list[str]:
    try:
        blok = json.loads(read_text_any(Path(p) / "02_LITERATURE_MAP" / "KEYWORD_BLOCKS.json")).get("blocks", {})
    except (OSError, ValueError):
        return []
    return list(dict.fromkeys(t for b in blok.values() for t in b if len(t) > 3))[:14]


# ------------------------------------------------------------ pratinjau
def pratinjau(ctx: Ctx, records: list, kr: dict) -> Counter:
    """Akibat kriteria pada hasil pencarian, dihitung tanpa menyimpan apa pun."""
    from .prisma import ALASAN
    from .screen import aturan
    hasil: Counter = Counter()
    contoh = []
    utama = [x["pola"] for x in kr.get("sumber", [])]
    for r in records:
        d, kode, _ = aturan(ctx.config, r, kr)
        hasil[(d or "LANJUT", kode)] += 1
        if d == "T" and kode == "ISTILAH" and any(re.search(q, r.get("title", ""), re.I) for q in utama):
            contoh.append(r["title"])
    lanjut = sum(n for (d, _), n in hasil.items() if d == "LANJUT")
    ctx.say(ui.bagian("Akibatnya pada hasil pencarian"))
    ctx.say(f"  {ui.warnai(f'{lanjut:>7}', 'bold', 'hijau')}  lanjut dinilai dari judul dan abstrak")
    for (d, kode), n in hasil.most_common():
        if d != "LANJUT":
            ctx.say(f"  {n:>7}  {'ditinjau (R)' if d == 'R' else 'ditolak'}: {ALASAN.get(kode, (kode,))[0].lower()}")
    if contoh:
        ctx.say(ui.peringatan(f"{len(contoh)} artikel menyebut topik utama di judul, tetapi ditolak karena kelompok lain tidak ada. Contoh:"))
        for t in contoh[:5]:
            ctx.say(ui.redup(f"         {t[:lebar_judul()]}"))
    return hasil


def lebar_judul() -> int:
    return ui.lebar() - 12


def _bandingkan(ctx: Ctx, records: list, kr: dict, isi: list[str]) -> list[str]:
    """Perbandingan jumlah bila kelompok tertentu diwajibkan. Pengguna memilih, bukan program."""
    from .screen import aturan
    nama = {k: j for k, j, _, _ in KELOMPOK}
    if len(isi) < 2:
        return isi
    pilihan = [isi] + [[isi[0], k] for k in isi[1:] if len(isi) > 2] + [[isi[0]]]
    ctx.say(ui.bagian("Kelompok mana yang wajib ada?"))
    ctx.say(ui.redup("  Artikel harus memuat minimal satu istilah dari setiap kelompok wajib. Kelompok lain tetap dibaca AI."))
    for i, w in enumerate(pilihan, 1):
        n = sum(1 for r in records if aturan(ctx.config, r, {**kr, "wajib": w})[0] != "T")
        ctx.say(f"  {ui.warnai(f'[{i}]', 'bold', 'cyan')} {' DAN '.join(nama[k] for k in w)}  {ui.warnai(f'{n} artikel lolos aturan', 'hijau')}")
    j = ctx.ask("Pilih nomor (Enter = 1): ").strip()
    return pilihan[int(j) - 1] if j.isdigit() and 1 <= int(j) <= len(pilihan) else pilihan[0]


def run(ctx: Ctx, project: Path) -> dict:
    records = load_master(project)
    if not records:
        raise WorkbenchError("Belum ada hasil pencarian. Jalankan menu Cari literatur dahulu, lalu kriteria.")
    ctx.say(ui.judul("Kriteria inklusi"))
    ctx.say(f"  Dasar pilihan: {len(records)} hasil pencarian. Angka di kurung = jumlah artikel yang memuat istilah itu.")
    ctx.say("  Di dalam satu kelompok cukup salah satu istilah (ATAU). Antar-kelompok harus terpenuhi semua (DAN).")
    kosakata = Counter(w for r in records for w in set(re.findall(r"[a-z]{5,}", r.get("title", "").lower())))
    kunci = kata_kunci(project)
    kr: dict = {}
    for kode, judul, ket, siap in KELOMPOK:
        kr[kode] = _kelompok(ctx, records, judul, ket, _opsi_istilah(records, kunci, siap), kosakata)
    isi = [k for k in KELOMPOK_ISTILAH if kr[k]]
    kr["studi"] = _kelompok(ctx, records, "Jenis studi yang diterima", "Dipakai AI saat menilai. Kosong = semua jenis.",
                            [(l, q, n) for l, q, n in ((l, q, hitung(records, q)) for l, q in JENIS_STUDI) if n])
    kr["eksklusi"] = _kelompok(ctx, records, "Topik yang dikeluarkan bila dominan", "Dipakai AI saat menilai. Boleh dikosongkan.",
                               [(l, q, n) for l, q, n in ((l, q, hitung(records, q)) for l, q in EKSKLUSI) if n])
    n_rev = sum(1 for r in records if adalah_review(r))
    kr["review"] = PILIHAN_REVIEW[_satu(ctx, f"Artikel review ({n_rev} ditemukan)", PILIHAN_REVIEW) - 1][0]
    kr["bahasa"] = BAHASA[_satu(ctx, "Bahasa artikel (dibaca dari judul dan abstrak, bukan hanya metadata)", [("", n, "") for n, _ in BAHASA]) - 1][1]
    y1, y2 = ctx.ask("\nTahun awal (Enter = semua): ").strip(), ctx.ask("Tahun akhir (Enter = semua): ").strip()
    kr["tahun"] = {"awal": int(y1) if y1.isdigit() else ctx.config.get("screen_tahun_awal"), "akhir": int(y2) if y2.isdigit() else ctx.config.get("screen_tahun_akhir")}
    n_abs = sum(1 for r in records if not (r.get("abstract") or "").strip())
    kr["tanpa_abstrak"] = PILIHAN_ABSTRAK[_satu(ctx, f"Artikel tanpa abstrak ({n_abs} ditemukan)", PILIHAN_ABSTRAK) - 1][0] if n_abs else "kirim_manual"
    kr["wajib"] = _bandingkan(ctx, records, kr, isi)
    pratinjau(ctx, records, kr)
    teks = format_kriteria(kr)
    if ctx.ask("\nSimpan kriteria ini? [y/n] (Enter = y): ").strip().lower() == "n":
        ctx.say(ui.info("Tidak disimpan. Kriteria lama tetap berlaku."))
        return kr
    d = Path(project) / "01_SCOPE"
    ctx.write_text(d / KRITERIA_TXT, teks)
    ctx.write_text(d / KRITERIA_JSON, json.dumps({"dibuat": now_iso(), "dasar_entri": len(records), **kr}, ensure_ascii=False, indent=2))
    ctx.say(ui.sukses(f"Disimpan di 01_SCOPE\\{KRITERIA_TXT}."))
    proses.catat(ctx, project, "Screening", "Kriteria disimpan", "; ".join(f"{k}: {', '.join(x['label'] for x in kr[k])}" for k in KELOMPOK_ISTILAH if kr[k]))
    return kr


def adalah_review(r: dict) -> bool:
    return bool(re.search(r"\breview\b|meta-?analysis", r.get("doc_type", "") or "", re.I) or REVIEW.search(r.get("title", "") or ""))


def format_kriteria(kr: dict) -> str:
    def daftar(k): return ", ".join(x["label"] for x in kr.get(k, []))
    nama = {"sumber": "Main topic", "konsep": "Intervention / concept", "konteks": "Context / population / outcome"}
    wajib = [k for k in KELOMPOK_ISTILAH if kr.get(k) and k in kr.get("wajib", KELOMPOK_ISTILAH)]
    b = ["# Kriteria inklusi", "",
         "Include a record only if it satisfies EVERY required group. Within a group, one term is enough; accept synonyms, spelling variants, and translations.",
         "A term that is only mentioned in passing does not count: the record must actually be about it.", ""]
    b += [f"- {nama[k]} ({'REQUIRED' if k in wajib else 'supporting'}): {daftar(k)}" for k in KELOMPOK_ISTILAH if kr.get(k)]
    b.append("- Study types accepted: " + (daftar("studi") or "any original study"))
    b.append({"ikut": "- Review articles: accepted", "tolak": "- Review articles: exclude (code REVIEW)", "latar": "- Review articles: exclude (code REVIEW); they are kept separately as background"}
             .get(kr.get("review", "ikut")))
    if kr.get("eksklusi"):
        b.append("- Exclude if mainly about: " + daftar("eksklusi"))
    t = kr.get("tahun") or {}
    if t.get("awal") or t.get("akhir"):
        b.append(f"- Years: {t.get('awal') or 'any'} to {t.get('akhir') or 'any'}")
    if kr.get("bahasa"):
        b.append("- Full-text language: " + " or ".join({"en": "English", "id": "Indonesian"}.get(x, x) for x in kr["bahasa"]))
    return "\n".join(b) + "\n"
