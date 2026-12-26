"""Metadata rujukan otomatis (penulis lengkap, volume, nomor, halaman) berdasarkan DOI.

- Sumber: Crossref, lalu OpenAlex bila Crossref tidak punya. Tanpa kunci API. Yang dikirim hanya DOI.
- Timeout dan jumlah percobaan mengikuti konfigurasi (ctx.http_get). Setiap permintaan dicatat di log.
- Hasil disimpan di 09_NASKAH/METADATA_RUJUKAN.json, sehingga tidak diminta ulang.
- Nilai yang tidak ada di sumber dibiarkan kosong. Program tidak menebak.
"""
from __future__ import annotations

import difflib
import json
import re
import urllib.parse
from pathlib import Path

CACHE = Path("09_NASKAH") / "METADATA_RUJUKAN.json"
MIN_MIRIP_JUDUL = 0.6


def inisial(depan: str) -> str:
    """'Sylva Dinie' -> 'SD'; 'D. A.' -> 'DA'; 'Xiao-Ling' -> 'XL'."""
    return "".join(b[0].upper() for b in re.split(r"[\s.\-\u2010\u2011]+", depan or "") if b and b[0].isalpha())


def _halaman(awal, akhir="") -> str:
    a, b = str(awal or "").strip(), str(akhir or "").strip()
    return f"{a}-{b}" if a and b and a != b else a


def _nomor_saja(nilai) -> str:
    """'Volume 16' -> '16'."""
    return re.sub(r"^(?:volume|vol|issue|number|no)\b\.?\s*", "", str(nilai or "").strip(), flags=re.I)


def dari_crossref(m: dict) -> dict:
    penulis = [f"{a['family']} {inisial(a.get('given', ''))}".strip() if a.get("family") else str(a.get("name", "")).strip()
               for a in m.get("author", [])]
    tanggal = ((m.get("published") or m.get("issued") or {}).get("date-parts") or [[None]])[0]
    return {"penulis": [x for x in penulis if x], "judul": (m.get("title") or [""])[0], "jurnal": (m.get("container-title") or [""])[0],
            "tahun": str(tanggal[0] or "") if tanggal else "", "volume": _nomor_saja(m.get("volume")), "nomor": _nomor_saja(m.get("issue")),
            "halaman": str(m.get("page") or m.get("article-number") or ""), "sumber": "Crossref"}


def dari_openalex(m: dict) -> dict:
    penulis = []
    for a in m.get("authorships", []):
        kata = str((a.get("author") or {}).get("display_name") or "").split()
        if kata:
            penulis.append(f"{kata[-1]} {inisial(' '.join(kata[:-1]))}".strip())
    b = m.get("biblio") or {}
    return {"penulis": penulis, "judul": m.get("title") or "", "jurnal": ((m.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
            "tahun": str(m.get("publication_year") or ""), "volume": str(b.get("volume") or ""), "nomor": str(b.get("issue") or ""),
            "halaman": _halaman(b.get("first_page"), b.get("last_page")), "sumber": "OpenAlex"}


def judul_cocok(a: str, b: str) -> bool:
    """False bila DOI ternyata menunjuk artikel lain. Judul dalam aksara berbeda tidak bisa dibandingkan, jadi diterima."""
    from nrw.rob import norm
    x, y = norm(a), norm(b)
    if not x or not y or x.isascii() != y.isascii():
        return True
    return x in y or y in x or difflib.SequenceMatcher(None, x, y).ratio() >= MIN_MIRIP_JUDUL


def _minta(ctx, url: str):
    status, _, body, _, err = ctx.http_get(url, accept="application/json")
    ctx.log("metadata", url=url, status=status, error=err)
    if status != 200:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def ambil_satu(ctx, doi: str, judul: str) -> dict | None:
    aman = urllib.parse.quote(doi.strip(), safe="/")
    for url, baca in ((f"https://api.crossref.org/works/{aman}", lambda d: dari_crossref(d.get("message") or {})),
                      (f"https://api.openalex.org/works/doi:{aman}", dari_openalex)):
        d = _minta(ctx, url)
        if not isinstance(d, dict):
            continue
        hasil = baca(d)
        if judul_cocok(judul, hasil["judul"]):
            return hasil
        ctx.say(f"  Metadata {hasil['sumber']} untuk {doi} berjudul lain dan tidak dipakai: {hasil['judul'][:80]}")
    return None


def muat(p: Path) -> dict:
    f = p / CACHE
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def ambil(ctx, p: Path, rids: list[str], master: dict) -> dict:
    """Lengkapi metadata untuk rids. Tanpa jaringan atau pada dry-run, hanya memakai yang sudah tersimpan."""
    data = muat(p)
    if ctx is None or ctx.dry_run:
        return data
    berubah = False
    for rid in rids:
        m = master.get(rid) or {}
        if rid in data or not (m.get("doi") or "").strip():
            continue
        hasil = ambil_satu(ctx, m["doi"], m.get("title", ""))
        if hasil:
            data[rid] = hasil
            berubah = True
    if berubah:
        (p / CACHE).parent.mkdir(parents=True, exist_ok=True)
        (p / CACHE).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data
