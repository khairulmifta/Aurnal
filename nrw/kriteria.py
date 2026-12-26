# -*- coding: utf-8 -*-
"""Wizard kriteria inklusi di cmd. Pilihan diambil dari judul dan abstrak hasil pencarian (CANDIDATES_MASTER.csv),
lengkap dengan jumlah kemunculan. Hasil: 01_SCOPE/KRITERIA_INKLUSI.txt dan KRITERIA.json. Hanya pustaka standar."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .common import Ctx, WorkbenchError, now_iso
from .search import load_master

KRITERIA_TXT = "KRITERIA_INKLUSI.txt"
KRITERIA_JSON = "KRITERIA.json"

# (kelompok, label untuk ditampilkan, pola regex). Pola dicocokkan pada judul + abstrak (huruf besar/kecil tidak dibedakan).
KELOMPOK = [
    ("sumber", "Sumber sel / populasi (pilih yang relevan)", [
        ("dental pulp stem cells (DPSC)", r"dental pulp stem|\bDPSCs?\b|dental pulp-derived"),
        ("dental pulp (umum)", r"dental pulp"),
        ("SHED / gigi susu", r"\bSHED\b|exfoliated deciduous"),
        ("periodontal ligament stem cells", r"periodontal ligament stem|\bPDLSCs?\b"),
        ("gingival stem cells", r"gingiva\w* (?:stem|mesenchymal)|\bGMSCs?\b"),
        ("bone marrow MSC", r"bone marrow (?:mesenchymal|stromal)|\bBM-?MSCs?\b"),
        ("adipose-derived MSC", r"adipose[- ]derived|\bADSCs?\b"),
        ("umbilical cord MSC", r"umbilical cord"),
    ]),
    ("konsep", "Konsep / intervensi", [
        ("exosome", r"exosome"),
        ("extracellular vesicle (EV/sEV)", r"extracellular vesicle|\bsEVs?\b|\bEVs?\b"),
        ("secretome", r"secretome"),
        ("conditioned medium", r"conditioned medium"),
    ]),
    ("konteks", "Konteks / outcome", [
        ("periodontal", r"periodont\w*"),
        ("regenerasi pulpa", r"pulp (?:regenerat\w*|repair)|dentin[- ]pulp"),
        ("regenerasi tulang", r"bone (?:regenerat\w*|formation|defect)|osteogen\w*"),
        ("angiogenesis", r"angiogen\w*"),
        ("inflamasi", r"inflammat\w*"),
        ("penyembuhan luka", r"wound healing"),
    ]),
    ("studi", "Jenis studi yang diterima", [
        ("in vitro", r"in vitro"),
        ("in vivo / model hewan", r"in vivo|animal model"),
        ("tikus / mencit", r"\brats?\b|\bmice\b|\bmouse\b"),
        ("kelinci / babi / anjing", r"rabbit|\bpigs?\b|\bdogs?\b|minipig"),
        ("uji klinis / manusia", r"clinical trial|randomi[sz]ed|\bpatients?\b|\bparticipants?\b"),
        ("review / meta-analisis", r"\breview\b|meta-analysis"),
    ]),
    ("eksklusi", "Eksklusi: topik yang dibuang bila dominan (pilih yang sesuai)", [
        ("kanker / tumor", r"cancer|tumou?r|carcinoma|oncolog\w*"),
        ("COVID-19", r"COVID|SARS-CoV-2"),
        ("kardiovaskular", r"cardiac|myocard\w*"),
        ("saraf / otak", r"neuron\w*|\bbrain\b|spinal cord"),
        ("ginjal / hati", r"kidney|renal|hepat\w*|\bliver\b"),
        ("diabetes", r"diabet\w*"),
    ]),
]

STOP = set("""a about above after again against all also although am an and any are as at be because been before being below between both
but by can could did do does doing down during each few for from further had has have having he her here hers him his how however i if in
into is it its itself just let may me might more most much must my no nor not now of off on once only or other our out over own same she should
so some such than that the their theirs them then there these they this those through to too under until up very was we were what when where
which while who whom why will with within without would yes yet study studies results result effects effect using used use showed shown group
groups analysis cells cell data method methods related based models model found different significant significantly levels level increased
decreased compared human humans article paper present presented potential role roles possible evidence therapeutic new novel approach approaches
first two three high low type types well way ways use uses aim aims background objective objectives conclusion conclusions materials
experimental control controls treatment treatments expression expressed activity process processes known research review reviews""".split())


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


def _pilih_nomor(ctx: Ctx, teks: str, maks: int) -> list[int]:
    return _nomor_dari(ctx.ask(teks).strip(), maks)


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


def run(ctx: Ctx, project: Path) -> dict:
    records = load_master(project)
    if not records:
        raise WorkbenchError("Belum ada hasil pencarian. Jalankan menu Cari literatur dahulu, lalu wizard ini.")
    ctx.say(f"\nWizard kriteria. Dasar pilihan: {len(records)} entri hasil pencarian. Angka di kurung = jumlah entri yang memuat istilah itu.")
    ctx.say("Jawab dengan nomor (contoh: 1,3 atau 1-4). Kosong = lewati. Ketik  + kata1, kata2  untuk menambah istilah sendiri.\n")
    pilihan: dict = {}
    for kode, judul, opsi in KELOMPOK:
        tampil = [(label, pola, hitung(records, pola)) for label, pola in opsi]
        tampil = [t for t in tampil if t[2] > 0]
        ctx.say(f"--- {judul} ---")
        if not tampil:
            ctx.say("  (tidak ada istilah yang cocok dengan hasil pencarian)")
        for i, (label, _, k) in enumerate(tampil, 1):
            ctx.say(f"  [{i}] {label}  ({k})")
        terpilih = []
        while True:
            jawab = ctx.ask("Pilih nomor / + kata tambahan (kosong = lewati): ").strip()
            if jawab.startswith("+"):
                for kata in [x.strip() for x in jawab[1:].split(",") if x.strip()]:
                    terpilih.append((kata, re.escape(kata), hitung(records, re.escape(kata))))
                    ctx.say(f"    ditambahkan: {kata} ({terpilih[-1][2]})")
                continue
            for n in _nomor_dari(jawab, len(tampil)):
                terpilih.append((tampil[n - 1][0], tampil[n - 1][1], tampil[n - 1][2]))
            break
        pilihan[kode] = [{"label": l, "pola": p, "jumlah": k} for l, p, k in terpilih]
        ctx.say("")

    ctx.say("--- Kata yang sering muncul di judul dan abstrak (di luar kata umum) ---")
    kata = kata_sering(records)
    for i, (w, k) in enumerate(kata, 1):
        ctx.say(f"  [{i}] {w}  ({k})")
    tambahan = [kata[n - 1][0] for n in _pilih_nomor(ctx, "Pilih nomor kata yang ingin dijadikan kata kunci tambahan (kosong = lewati): ", len(kata))]
    pilihan["tambahan"] = [{"label": w, "pola": re.escape(w), "jumlah": hitung(records, re.escape(w))} for w in tambahan]

    ctx.say("\n--- Rentang tahun dan bahasa ---")
    y1 = ctx.ask(f"Tahun awal (kosong = {ctx.config.get('screen_tahun_awal') or 'semua'}): ").strip()
    y2 = ctx.ask(f"Tahun akhir (kosong = {ctx.config.get('screen_tahun_akhir') or 'semua'}): ").strip()
    pilihan["tahun"] = {"awal": int(y1) if y1.isdigit() else ctx.config.get("screen_tahun_awal"),
                        "akhir": int(y2) if y2.isdigit() else ctx.config.get("screen_tahun_akhir")}

    teks = format_kriteria(pilihan)
    ctx.say("\n=== Pratinjau kriteria ===\n" + teks)
    if ctx.ask("Simpan kriteria ini? (y/n): ").strip().lower() != "y":
        ctx.say("Tidak disimpan.")
        return pilihan
    p = Path(project) / "01_SCOPE"
    ctx.write_text(p / KRITERIA_TXT, teks)
    ctx.write_text(p / KRITERIA_JSON, json.dumps({"dibuat": now_iso(), "dasar_entri": len(records), **pilihan}, ensure_ascii=False, indent=2))
    ctx.say(f"Disimpan: {p / KRITERIA_TXT}. Keputusan AI berikutnya memakai kriteria ini.")
    return pilihan


def format_kriteria(pilihan: dict) -> str:
    baris = ["# Kriteria inklusi (dibuat wizard)", "",
             "A record is included only if it matches at least one term in every group below that has terms.", ""]
    nama = {"sumber": "Cell source / population", "konsep": "Concept / intervention", "konteks": "Context / outcome",
            "studi": "Study types accepted", "eksklusi": "Exclude if the abstract is mainly about"}
    for kode in ("sumber", "konsep", "konteks", "studi", "eksklusi"):
        isi = [x["label"] for x in pilihan.get(kode, [])]
        if kode == "eksklusi":
            baris.append(f"- {nama[kode]}: " + (", ".join(isi) if isi else "(tidak ada)"))
        else:
            baris.append(f"- {nama[kode]}: " + (", ".join(isi) if isi else "(tidak dibatasi)"))
    tb = [x["label"] for x in pilihan.get("tambahan", [])]
    if tb:
        baris.append("- Additional keywords: " + ", ".join(tb))
    t = pilihan.get("tahun", {})
    if t.get("awal") or t.get("akhir"):
        baris.append(f"- Years: {t.get('awal') or 'any'} to {t.get('akhir') or 'any'}")
    baris.append("- Language: English")
    return "\n".join(baris) + "\n"
