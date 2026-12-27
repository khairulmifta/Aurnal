"""Memilah kode di tabel (singkatan, kode kelompok, rumus kimia, angka Romawi, merek) dan mencari kepanjangan singkatan.

Urutan pencarian: glosarium (config/abbreviations.json), berkas yang Anda isi (05_OUTLINE/SINGKATAN.csv), lalu teks PDF studinya dengan pola
'kepanjangan (SINGKATAN)'. Yang tidak ketemu dicatat di SINGKATAN.csv untuk diisi, bukan ditebak."""
from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

ISI = Path("05_OUTLINE") / "SINGKATAN.csv"
UNSUR = set("H He Li Be B C N O F Na Mg Al Si P S Cl K Ca Ti V Cr Mn Fe Co Ni Cu Zn Ga As Se Br Ag Cd Sn Sb I Ba Pt Au Hg Pb Bi".split())
RUMUS = {"NaOH", "KOH", "HCl", "ZnO", "CaO", "MgO", "CuO", "NaCl", "KCl", "KBr", "AgCl", "NiCr", "NiFe", "NiAl", "FeO", "TiO"}
MEREK = {"ZEISS", "SPSS", "ATCC", "BCRC", "DSMZ", "DMST", "TISTR", "PASS", "SNI", "ASTM", "ISO"}


def jenis(k: str) -> str:
    """'singkatan' | 'kode' (kelompok, formula, galur) | 'rumus' | 'lewati'."""
    if k in MEREK or re.fullmatch(r"[IVX]+", k):
        return "lewati"
    inti = re.split(r"[-\u2013/]", k)[0]
    bagian = re.findall(r"([A-Z][a-z]?)(\d*)", inti)
    if "".join(a + b for a, b in bagian) == inti and all(a in UNSUR for a, _ in bagian) and (inti in RUMUS or (len(bagian) > 1 and any(b for _, b in bagian) and any(len(a) == 2 or a in "HONSC" for a, _ in bagian) and not re.fullmatch(r"[A-Z]{1,2}\d{1,2}", inti))):
        return "rumus"
    if re.search(r"[A-Za-z]{2,}[-\u2013](?:[A-Z]{2,}\d+|\d+|native)$", k) and not re.match(r"(?:IL|COX|MMP|TIMP|CD|MCF|NIH|RAW)-", k) and k not in ("FTIR-ATR",):
        return "kode"                                              # sediaan bernomor: AgNPs-TEA2, ZnO-12
    if re.fullmatch(r"(?:[A-Z]{1,3}\d{1,4}(?:U\d+)?){1,2}(?:[-\u2013][A-Z]*\d+)?|[FPK][IVX]{1,4}|[A-Z]\d{3}|U\d.*", k) and k not in ("IC50", "MIC50", "EC50", "LD50", "LC50"):
        return "kode"
    return "singkatan"


def dari_teks(s: str, teks: str) -> str:
    """Kepanjangan dari pola 'minimum inhibitory concentration (MIC)' atau 'MIC (minimum ...)'. Huruf singkatan harus cocok berurutan."""
    huruf = re.sub(r"[^A-Za-z0-9]", "", s).lower()
    calon: Counter = Counter()
    for m in re.finditer(r"\(\s*" + re.escape(s) + r"s?\s*[);,]", teks):
        kata = re.findall(r"[^\s()]+", teks[max(0, m.start() - 160):m.start()])[-(len(huruf) + 5):]
        for i in range(len(kata) - 1, -1, -1):                     # terpendek dulu, mulai dengan huruf pertama singkatan
            frasa = " ".join(kata[i:])
            if kata[i][:1].lower() == huruf[:1] and _cocok(huruf, frasa):
                calon[frasa.strip(" ,;:.").lower()] += 1
                break
    for m in re.finditer(r"(?<!\w)" + re.escape(s) + r"\s*(?:\(|=|:)\s*([A-Za-z][^();=:.\d]{4,80})", teks):
        frasa = m.group(1).strip(" ,;")
        if _cocok(huruf, frasa) and frasa[:1].lower() == huruf[:1] and len(frasa.split()) <= len(huruf) + 3:
            calon[frasa.lower()] += 1
    return calon.most_common(1)[0][0] if calon else ""


def _cocok(huruf: str, frasa: str) -> bool:
    """Setiap huruf singkatan muncul berurutan, dan sebagian besar di awal kata."""
    f, i = frasa.lower(), 0
    for h in huruf:
        if h.isdigit():
            continue
        i = f.find(h, i)
        if i < 0:
            return False
        i += 1
    kata = [w for w in re.split(r"[\s\-\u2010,]+", f) if w and w not in ("of", "the", "and", "in", "by", "for", "dan", "yang")]
    awal, abjad = "".join(w[0] for w in kata), {h for h in huruf if h.isalpha()}
    return len(frasa) > len(huruf) + 2 and len(kata) <= len(huruf) + 1 and sum(h in awal for h in abjad) >= max(1, -(-len(abjad) * 3 // 4) if len(kata) >= len(abjad) else len(abjad) // 2)


def baca_isian(p: Path) -> dict:
    f = Path(p) / ISI
    if not f.exists():
        return {}
    with f.open(encoding="utf-8-sig", newline="") as h:
        return {r["singkatan"]: r["kepanjangan"].strip() for r in csv.DictReader(h) if (r.get("kepanjangan") or "").strip()}


def lengkapi(p: Path, tak_dikenal: list[str], rids: list[str]) -> dict:
    """{"entri": {singkatan: {expansion, italic}}, "sisa": [...], "dilewati": n}. Menulis SINGKATAN.csv."""
    from . import rob, tables
    punya, entri, baris, lewat = baca_isian(p), {}, [], 0
    teks = None
    glos = tables.load_glossary(Path(__file__).resolve().parent.parent).get("entries", {})
    for dasar in dict.fromkeys(x for k in tak_dikenal for x in re.split(r"/(?:g|mL|ml|L|kg)$|/", k) if x):       # CFU/mL, AST/SGOT: tiap bagian dijelaskan sendiri
        if dasar in glos:
            entri[dasar] = glos[dasar]
            continue
        j = jenis(dasar)
        if j != "singkatan":
            lewat += 1
            continue
        if dasar in entri or any(b["singkatan"] == dasar for b in baris):
            continue
        arti, sumber = punya.get(dasar, ""), "diisi penulis"
        if not arti:
            teks = teks if teks is not None else re.sub(r"-\s*\n\s*", "", "\n".join(rob.cari_teks(p, r)[0] for r in rids)).replace("\n", " ")
            arti, sumber = dari_teks(dasar, teks), "teks PDF"
        if arti:
            entri[dasar] = {"expansion": arti, "italic": True}
        baris.append({"singkatan": dasar, "kepanjangan": arti, "sumber": sumber if arti else "BELUM ADA, isi kolom kepanjangan"})
    if baris:
        f = Path(p) / ISI
        baru = {b["singkatan"] for b in baris}
        baris += [r for r in (rob.baca_csv(f) if f.exists() else []) if r.get("singkatan") not in baru]      # tabel lain dan isian Anda tetap ada
        rob.tulis_csv(Path(p) / ISI, ["singkatan", "kepanjangan", "sumber"], sorted(baris, key=lambda b: (bool(b["kepanjangan"]), b["singkatan"])))
    return {"entri": entri, "sisa": [b["singkatan"] for b in baris if not b["kepanjangan"] and b["singkatan"] in {x for k in tak_dikenal for x in k.split("/")}], "dilewati": lewat}
