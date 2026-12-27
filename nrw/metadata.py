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
VERSI_SUMBER = 2                                       # naikkan bila sumber ditambah, supaya yang belum lengkap dicoba lagi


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
    penulis = [x for x in penulis if x and not re.search(r"\b(?:Departe?ment|Departemen|Faculty|Fakultas|Universit\w+|Institut\w*|Program Stud[iy])\b", x)]      # afiliasi yang salah tercatat sebagai penulis
    return {"penulis": penulis, "judul": (m.get("title") or [""])[0], "jurnal": (m.get("container-title") or [""])[0],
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


PENTING = ("penulis", "jurnal", "tahun", "volume", "halaman")


def dari_pubmed(m: dict) -> dict:
    h = m.get("result") or {}
    d = h.get((h.get("uids") or [""])[0]) or {}
    return {"penulis": [a["name"] for a in d.get("authors", []) if a.get("authtype") == "Author"], "judul": d.get("title", ""), "jurnal": d.get("source", ""), "tahun": str(d.get("pubdate", ""))[:4],
            "volume": d.get("volume", ""), "nomor": d.get("issue", ""), "halaman": d.get("pages", ""), "sumber": "PubMed"}


def dari_doaj(m: dict) -> dict:
    b = ((m.get("results") or [{}])[0]).get("bibjson") or {}
    j = b.get("journal") or {}
    penulis = [f"{k[-1]} {inisial(' '.join(k[:-1]))}".strip() for a in b.get("author", []) if (k := str(a.get("name", "")).split())]
    return {"penulis": penulis, "judul": b.get("title", ""), "jurnal": j.get("title", ""), "tahun": str(b.get("year", "")), "volume": str(j.get("volume", "") or ""), "nomor": str(j.get("number", "") or ""),
            "halaman": _halaman(b.get("start_page"), b.get("end_page")), "sumber": "DOAJ"}


def dari_halaman(html: str) -> dict:
    """Metadata yang ditulis jurnal di halaman artikelnya (meta citation_*)."""
    import html as H

    def ambil(n):
        return [H.unescape(x).strip() for m in re.finditer(r"<meta[^>]+>", html, re.I) if re.search(rf"name=[\"']citation_{n}[\"']", m.group(0), re.I) for x in re.findall(r"content=[\"']([^\"']*)", m.group(0))]

    def satu(n): return (ambil(n) or [""])[0]
    penulis = []
    for a in ambil("author"):
        if "," in a:
            x, y = a.split(",", 1)
            penulis.append(f"{x.strip()} {inisial(y)}".strip())
        elif k := a.split():
            penulis.append(f"{k[-1]} {inisial(' '.join(k[:-1]))}".strip())
    return {"penulis": penulis, "judul": satu("title"), "jurnal": satu("journal_title"), "tahun": (re.findall(r"(?:19|20)\d\d", satu("publication_date") or satu("date")) or [""])[0], "volume": satu("volume"), "nomor": satu("issue"),
            "halaman": _halaman(satu("firstpage"), satu("lastpage")), "sumber": "halaman jurnal"}


def kurang(m: dict | None) -> bool:
    return not m or any(not m.get(k) for k in PENTING)


def ambil_satu(ctx, doi: str, judul: str, alamat: str = "") -> dict | None:
    """Gabungan beberapa sumber: yang pertama didahulukan, sumber berikutnya hanya mengisi yang kosong."""
    aman, hasil = urllib.parse.quote((doi or "").strip(), safe="/"), None

    def pakai(baru):
        nonlocal hasil
        if not baru or not baru.get("judul"):
            return
        if not judul_cocok(judul, baru["judul"]):
            ctx.say(f"  Metadata {baru['sumber']} untuk {doi or judul[:40]} berjudul lain dan tidak dipakai: {baru['judul'][:80]}")
            return
        if hasil is None:
            hasil = baru
        else:
            isi = [k for k in (*PENTING, "nomor") if not hasil.get(k) and baru.get(k)]
            hasil.update({k: baru[k] for k in isi})
            hasil["sumber"] += f", {baru['sumber']}" if isi else ""
    if aman:
        for url, baca in ((f"https://api.crossref.org/works/{aman}", lambda d: dari_crossref(d.get("message") or {})), (f"https://api.openalex.org/works/doi:{aman}", dari_openalex)):
            if kurang(hasil) and isinstance(d := _minta(ctx, url), dict):
                pakai(baca(d))
        if kurang(hasil):
            d = _minta(ctx, f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&retmode=json&term={urllib.parse.quote(doi)}[doi]")
            pid = ((d or {}).get("esearchresult") or {}).get("idlist") or [] if isinstance(d, dict) else []
            if len(pid) == 1 and isinstance(d := _minta(ctx, f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&retmode=json&id={pid[0]}"), dict):
                pakai(dari_pubmed(d))
        if kurang(hasil) and isinstance(d := _minta(ctx, f"https://doaj.org/api/search/articles/doi:{urllib.parse.quote(doi, safe='')}"), dict) and d.get("results"):
            pakai(dari_doaj(d))
    elif judul and isinstance(d := _minta(ctx, f"https://api.crossref.org/works?rows=1&query.bibliographic={urllib.parse.quote(judul[:200])}"), dict):
        for x in (d.get("message") or {}).get("items", [])[:1]:
            m = dari_crossref(x)
            from nrw.rob import norm
            if difflib.SequenceMatcher(None, norm(judul), norm(m["judul"])).ratio() >= 0.92:      # tanpa DOI: judulnya harus hampir sama persis
                pakai({**m, "doi": x.get("DOI", "")})
    halaman = alamat or (f"https://doi.org/{aman}" if aman else "")
    if kurang(hasil) and halaman and "api." not in halaman:
        from nrw.access import robots_allows
        if robots_allows(ctx, halaman)[0]:
            status, _, body, _, err = ctx.http_get(halaman, accept="text/html", retries=0, timeout=20)
            ctx.log("metadata", url=halaman, status=status, error=err)
            if status == 200:
                pakai(dari_halaman(body[:300000].decode("utf-8", "ignore")))
    return hasil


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
        if rid in data and (not kurang(data[rid]) or data[rid].get("dicoba") == VERSI_SUMBER):
            continue
        hasil = ambil_satu(ctx, m.get("doi", ""), m.get("title", ""), m.get("landing_url", ""))
        if hasil:
            data[rid] = {**{k: v for k, v in data.get(rid, {}).items() if v}, **{k: v for k, v in hasil.items() if v}, "dicoba": VERSI_SUMBER}
            berubah = True
    if berubah:
        (p / CACHE).parent.mkdir(parents=True, exist_ok=True)
        (p / CACHE).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data
