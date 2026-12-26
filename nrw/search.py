# -*- coding: utf-8 -*-
"""Pencarian metadata Crossref, OpenAlex, Europe PMC; normalisasi; deduplikasi DOI/PMID/PMCID/OpenAlex ID/judul;
register kandidat dengan status akses. Hanya metadata: tidak ada klaim bahwa full text sudah dibaca."""
from __future__ import annotations

import concurrent.futures as cf
import csv
import threading
import urllib.parse
import io
import base64
import hashlib
import json
import os
import re
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .common import Ctx, WorkbenchError, md_table, now_iso, read_csv_rows, read_text_any

STATUS_VALUES = ["metadata_only", "oa_pdf_candidate", "pmc_fulltext_candidate", "manual_access_required", "downloaded"]
STATUS_RANK = {"downloaded": 5, "manual_access_required": 4, "oa_pdf_candidate": 3, "pmc_fulltext_candidate": 2, "metadata_only": 1}
REC_FIELDS = ["record_id", "title", "year", "authors", "journal", "doc_type", "language", "doi", "pmid", "pmcid", "openalex_id",
              "landing_url", "oa_pdf_url", "oa_fulltext_url", "oa_status", "access_status", "fulltext_read", "pdf_path",
              "sources", "queries", "first_seen", "last_seen", "notes", "extra_pdf_urls", "oa_pdf_source", "abstract", "relevance"]
SEARCH_LOG_FIELDS = ["time", "source", "query", "query_sent", "results", "http_status", "error", "year_from", "year_to", "language", "article_type"]


# ------------------------------------------------------------------ normalisasi kunci
def norm_doi(d: str) -> str:
    d = (d or "").strip().lower()
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi:\s*", "", d)
    d = d.strip().rstrip(".,;")
    d = re.sub(r"/fig-?\d+[a-z]?$", "", d)  # gambar: induk = artikel
    d = re.sub(r"\.s\d{2,3}$", "", d)      # berkas suplemen: induk = artikel
    return d


def norm_pmcid(p: str) -> str:
    m = re.search(r"(?i)pmc\s*(\d+)", p or "")
    return f"PMC{m.group(1)}" if m else ""


def norm_pmid(p: str) -> str:
    m = re.search(r"\d+", str(p or ""))
    return m.group(0) if m else ""


def norm_oa_id(o: str) -> str:
    m = re.search(r"(W\d+)", o or "")
    return m.group(1) if m else ""


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[^a-z0-9]+", "", t)
    return t


def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def record_id(rec: dict) -> str:
    key = rec.get("doi") or rec.get("pmcid") or rec.get("pmid") or rec.get("openalex_id") or norm_title(rec.get("title", ""))
    return "R" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8].upper()


# ------------------------------------------------------------------ pembuatan query per layanan
def split_groups(q: str) -> list[list[str]]:
    """Pecah query boolean sederhana 'A AND (b OR c) AND "d e"' menjadi grup-grup OR."""
    depth, cur, parts = 0, "", []
    toks = re.findall(r'"[^"]*"|\(|\)|\bAND\b|\bOR\b|[^\s()]+', q)
    groups, grp, in_paren = [], [], False
    for t in toks:
        if t == "(":
            in_paren = True
            grp = []
        elif t == ")":
            in_paren = False
            groups.append(grp)
            grp = []
        elif t == "AND":
            if not in_paren and grp:
                groups.append(grp)
                grp = []
        elif t == "OR":
            continue
        else:
            term = t.strip('"')
            if in_paren:
                grp.append(term)
            else:
                grp.append(term)
    if grp:
        groups.append(grp)
    return [g for g in groups if g]


# ------------------------------------------------------------------ query Inggris saja + relevansi
# Istilah Indonesia tidak dikirim ke database Inggris (menghasilkan noise: "Pulpa Tamarindorum", "Angklung", dst).
INDONESIAN_TERMS = {"punca", "pulpa", "gigi", "jaringan", "regenerasi", "vesikel", "sekretom", "makrofag",
                    "inflamasi", "tulang", "parakrin", "interaksi"}
# Istilah terlalu umum atau ambigu; dibuang hanya jika grupnya masih punya istilah lain.
NOISY_TERMS = {"ev", "tissue"}


def _clean_term(t: str) -> str:
    return t.strip().strip('"').strip()


def english_groups(q: str) -> list[list[str]]:
    out = []
    for g in split_groups(q):
        terms = [t for t in (_clean_term(x) for x in g) if t]
        keep = [t for t in terms if t.lower() not in INDONESIAN_TERMS and t.lower() not in NOISY_TERMS]
        if keep:
            out.append(keep)
        elif terms:
            out.append(terms)  # grup yang hanya berisi istilah Indonesia tetap dipakai agar tidak melebar diam-diam
    return out


def groups_to_query(groups: list[list[str]]) -> str:
    parts = []
    for g in groups:
        items = [f'"{t}"' if " " in t else t for t in g]
        parts.append("(" + " OR ".join(items) + ")" if len(items) > 1 else items[0])
    return " AND ".join(parts)


def english_query(q: str) -> str:
    gs = english_groups(q)
    return groups_to_query(gs) if gs else q


_TERM_RE: dict[str, "re.Pattern"] = {}


def _term_hit(term: str, title: str) -> bool:
    pat = _TERM_RE.get(term)
    if pat is None:
        flags = re.I if len(term) > 3 else 0
        pat = re.compile(r"\b" + re.escape(term) + r"(s|es)?\b", flags)
        _TERM_RE[term] = pat
    return bool(pat.search(title or ""))


def relevance_label(r: dict) -> str:
    """Label dari judul saja (Europe PMC lite dan OpenAlex tanpa abstrak di daftar ini).
    tinggi = judul memuat istilah dari semua grup query; sedang = minimal separuh; rendah = sisanya."""
    best = 0.0
    for q in (r.get("queries") or "").split(" || "):
        gs = english_groups(q) if q.strip() else []
        if not gs:
            continue
        text = f"{r.get('title', '') or ''} {r.get('abstract', '') or ''}"
        hits = sum(1 for g in gs if any(_term_hit(t, text) for t in g))
        best = max(best, hits / len(gs))
    if best >= 1:
        return "tinggi"
    if best >= 0.5:
        return "sedang"
    return "rendah"


def flag_nonartikel(r: dict) -> None:
    doi = r.get("doi", "") or ""
    if re.search(r"springerreference|isbn", doi, re.I) and "bab buku/referensi" not in (r.get("notes") or ""):
        r["notes"] = ((r.get("notes") or "") + "; kemungkinan bab buku/entri referensi").lstrip("; ")


_TL = threading.local()
# jarak minimum antar-permintaan per layanan (detik); aman tanpa kunci API
INTERVAL_S = {"Crossref": 0.1, "OpenAlex": 0.2, "EuropePMC": 0.35, "PubMed": 0.4, "Preprints": 0.35,
              "SemanticScholar": 1.1, "DOAJ": 0.5, "Zenodo": 0.5}
GATE_GROUP = {"Preprints": "EuropePMC"}  # bioRxiv/medRxiv lewat Europe PMC: host sama
_GATE_LOCK = threading.Lock()
_NEXT_AT: dict = {}


def _gate(source) -> None:
    """Pembatas laju bersama: permintaan ke layanan yang sama diberi jarak minimum, walau dari banyak thread."""
    if not source:
        return
    source = GATE_GROUP.get(source, source)  # layanan dengan host yang sama berbagi satu gerbang
    iv = INTERVAL_S.get(source, 0.5)
    with _GATE_LOCK:
        now = time.monotonic()
        t = max(now, _NEXT_AT.get(source, 0.0))
        _NEXT_AT[source] = t + iv
    if t > now:
        time.sleep(t - now)


def _year_ok(year, y1, y2) -> bool:
    if not (y1 or y2):
        return True
    try:
        yi = int(str(year)[:4])
    except ValueError:
        return True
    return (not y1 or yi >= y1) and (not y2 or yi <= y2)


def _cache_dir(ctx: Ctx):
    """Cache respons 200 per query dan sumber. Mati bila cache_pencarian_hari <= 0 atau belum ada proyek."""
    if not ctx.project or int(ctx.config.get("cache_pencarian_hari", 0) or 0) <= 0:
        return None
    return Path(ctx.project) / "10_QA" / "cache_pencarian"


def _cache_read(cdir: Path, key: str, ttl_hari: int):
    f = cdir / (key + ".json")
    if not f.exists() or (time.time() - f.stat().st_mtime) > ttl_hari * 86400:
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return int(d["status"]), d["ctype"], base64.b64decode(d["body"]), d["final_url"], d["err"]
    except (ValueError, KeyError, OSError):
        return None


def _cache_write(ctx: Ctx, cdir: Path, key: str, res: tuple) -> None:
    if ctx.dry_run:
        return
    cdir.mkdir(parents=True, exist_ok=True)
    f = cdir / (key + ".json")
    tmp = f.with_suffix(".tmp")
    data = {"status": res[0], "ctype": res[1], "body": base64.b64encode(res[2] or b"").decode("ascii"),
            "final_url": res[3], "err": res[4]}
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, f)


def _get(ctx: Ctx, url: str, params=None, headers=None, retries=None) -> tuple:
    """http_get dengan cache lokal (respons 200 saja) dan satu coba ulang untuk gangguan jaringan sementara."""
    cdir = _cache_dir(ctx)
    key = None
    if cdir is not None:
        key = hashlib.sha256(json.dumps([url, params or {}], sort_keys=True, default=str).encode("utf-8")).hexdigest()
        hit = _cache_read(cdir, key, int(ctx.config.get("cache_pencarian_hari", 7)))
        if hit is not None:
            ctx.log("cache_hit", url=url)
            return hit
    _gate(getattr(_TL, "source", None))
    kw = {}
    if headers:
        kw["headers"] = headers
    if retries is not None:
        kw["retries"] = retries
    res = ctx.http_get(url, params, **kw)
    if res[0] == 0 and res[4]:
        time.sleep(float(ctx.config.get("jeda_ulang_jaringan_s", 5)))
        res = ctx.http_get(url, params, **kw)
    if cdir is not None and key and res[0] == 200:
        _cache_write(ctx, cdir, key, res)
    return res


def plain_query(q: str) -> str:
    """Untuk Crossref (teks bebas): ambil istilah Inggris pertama tiap grup."""
    groups = english_groups(q)[:2]  # Crossref: dua konsep utama saja (pencariannya longgar)
    if not groups:
        return re.sub(r"[\"()]|\bAND\b|\bOR\b", " ", q)
    return " ".join(g[0] for g in groups)


# ------------------------------------------------------------------ pemetaan hasil API -> rekaman
def _blank() -> dict:
    return {k: "" for k in REC_FIELDS}


def map_crossref(item: dict) -> dict:
    r = _blank()
    r["abstract"] = strip_tags(item.get("abstract") or "")
    r["title"] = strip_tags((item.get("title") or [""])[0])
    dp = (item.get("issued") or item.get("published") or {}).get("date-parts") or [[None]]
    r["year"] = str(dp[0][0]) if dp and dp[0] and dp[0][0] else ""
    auth = item.get("author") or []
    names = [f"{a.get('family', '')} {a.get('given', '')[:1]}".strip() for a in auth[:3]]
    r["authors"] = ", ".join(n for n in names if n) + (" et al." if len(auth) > 3 else "")
    r["journal"] = (item.get("container-title") or [""])[0]
    r["doi"] = norm_doi(item.get("DOI", ""))
    r["landing_url"] = item.get("URL", "")
    r["doc_type"] = item.get("type", "")
    r["language"] = item.get("language", "") or ""
    pdfs = [l["URL"] for l in (item.get("link") or []) if "pdf" in (l.get("content-type") or "").lower() and l.get("intended-application") in ("text-mining", "similarity-checking", None, "unspecified") and l.get("URL")]
    r["extra_pdf_urls"] = "|".join(pdfs[:2])  # tautan TDM penerbit: bukan jaminan akses terbuka; hanya dicatat
    return r


def _oa_abstract(inv) -> str:
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


def map_openalex(w: dict) -> dict:
    r = _blank()
    r["title"] = strip_tags(w.get("title") or w.get("display_name") or "")
    r["year"] = str(w.get("publication_year") or "")
    auths = [a.get("author", {}).get("display_name", "") for a in (w.get("authorships") or [])]
    r["authors"] = ", ".join(a for a in auths[:3] if a) + (" et al." if len(auths) > 3 else "")
    pl = w.get("primary_location") or {}
    src = pl.get("source") or {}
    r["journal"] = src.get("display_name", "") or ""
    r["doi"] = norm_doi(w.get("doi") or "")
    r["openalex_id"] = norm_oa_id(w.get("id", ""))
    ids = w.get("ids") or {}
    r["pmid"] = norm_pmid(ids.get("pmid", ""))
    r["pmcid"] = norm_pmcid(ids.get("pmcid", ""))
    r["landing_url"] = pl.get("landing_page_url") or ""
    r["abstract"] = _oa_abstract(w.get("abstract_inverted_index"))
    r["doc_type"] = w.get("type", "")
    r["language"] = w.get("language") or ""
    oa = w.get("open_access") or {}
    r["oa_status"] = oa.get("oa_status", "") or ""
    best = w.get("best_oa_location") or {}
    pdf = best.get("pdf_url") or ""
    landing = best.get("landing_page_url") or oa.get("oa_url") or ""
    r["oa_pdf_url"] = pdf or ""
    r["oa_fulltext_url"] = landing if (oa.get("is_oa") and landing and not pdf) else ""
    r["oa_pdf_source"] = "openalex.best_oa_location" if pdf else ""
    others = []
    for loc in w.get("locations") or []:
        u = loc.get("pdf_url")
        if u and u != pdf and loc.get("is_oa"):
            others.append(u)
    r["extra_pdf_urls"] = "|".join(others[:3])
    return r


def map_europepmc(w: dict) -> dict:
    r = _blank()
    r["title"] = strip_tags(w.get("title", ""))
    r["abstract"] = strip_tags(w.get("abstractText", "") or "")
    r["year"] = str(w.get("pubYear", "") or "")
    r["authors"] = w.get("authorString", "") or ""
    if r["authors"].count(",") >= 3:
        r["authors"] = ", ".join(r["authors"].split(", ")[:3]) + " et al."
    r["journal"] = w.get("journalTitle", "") or (w.get("journalInfo") or {}).get("journal", {}).get("title", "") or ""
    r["doi"] = norm_doi(w.get("doi", ""))
    r["pmid"] = norm_pmid(w.get("pmid", "")) if (w.get("source") == "MED") else norm_pmid(w.get("pmid", ""))
    r["pmcid"] = norm_pmcid(w.get("pmcid", ""))
    r["language"] = w.get("language", "") or ""
    r["doc_type"] = (w.get("pubTypeList") or {}).get("pubType", [""])[0] if isinstance(w.get("pubTypeList"), dict) else ""
    src, aid = w.get("source", ""), w.get("id", "")
    r["landing_url"] = f"https://europepmc.org/article/{src}/{aid}" if src and aid else ""
    r["oa_status"] = "open" if w.get("isOpenAccess") == "Y" else ""
    if r["pmcid"] and w.get("isOpenAccess") == "Y":
        r["oa_fulltext_url"] = f"https://europepmc.org/article/PMC/{r['pmcid']}"
        r["oa_pdf_url"] = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={r['pmcid']}&blobtype=pdf"
        r["oa_pdf_source"] = "europepmc.ptpmcrender"
    elif r["pmcid"]:
        r["oa_fulltext_url"] = f"https://europepmc.org/article/PMC/{r['pmcid']}"
    return r


def classify_status(r: dict) -> str:
    if r.get("access_status") in ("downloaded", "manual_access_required"):
        return r["access_status"]
    if r.get("oa_pdf_url"):
        return "oa_pdf_candidate"
    if r.get("pmcid") and r.get("oa_fulltext_url"):
        return "pmc_fulltext_candidate"
    return "metadata_only"


# ------------------------------------------------------------------ deduplikasi
class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _merge_into(base: dict, other: dict) -> dict:
    for k in REC_FIELDS:
        if k in ("sources", "queries"):
            continue
        if not base.get(k) and other.get(k):
            base[k] = other[k]
    # status dan OA: pilih yang lebih kuat
    if other.get("oa_pdf_url") and not base.get("oa_pdf_url"):
        base["oa_pdf_url"] = other["oa_pdf_url"]
        base["oa_pdf_source"] = other.get("oa_pdf_source", "")
    for k in ("sources", "queries"):
        items = [x for x in (base.get(k, "").split(" || ") + other.get(k, "").split(" || ")) if x]
        base[k] = " || ".join(OrderedDict.fromkeys(items))
    base["first_seen"] = min(filter(None, [base.get("first_seen"), other.get("first_seen")]), default="")
    base["last_seen"] = max(filter(None, [base.get("last_seen"), other.get("last_seen")]), default="")
    if STATUS_RANK.get(other.get("access_status", ""), 0) > STATUS_RANK.get(base.get("access_status", ""), 0) and other.get("access_status") in ("downloaded", "manual_access_required"):
        base["access_status"] = other["access_status"]
    for k in ("fulltext_read", "pdf_path", "notes"):
        if other.get(k) and not base.get(k):
            base[k] = other[k]
    return base


def dedupe(records: list[dict]) -> tuple[list[dict], dict]:
    """Union-find berdasarkan DOI, PMID, PMCID, OpenAlex ID, dan judul ternormalisasi (+ tahun kompatibel)."""
    n = len(records)
    uf = _UF(n)
    keys: dict[tuple, int] = {}
    stats = {"input": n, "by_doi": 0, "by_pmid": 0, "by_pmcid": 0, "by_openalex": 0, "by_title": 0}
    for i, r in enumerate(records):
        cand = []
        if r.get("doi"):
            cand.append(("doi", norm_doi(r["doi"])))
        if r.get("pmid"):
            cand.append(("pmid", norm_pmid(r["pmid"])))
        if r.get("pmcid"):
            cand.append(("pmcid", norm_pmcid(r["pmcid"])))
        if r.get("openalex_id"):
            cand.append(("oa", norm_oa_id(r["openalex_id"])))
        nt = norm_title(r.get("title", ""))
        if len(nt) >= 25:
            cand.append(("title", nt))
        for kind, v in cand:
            if not v:
                continue
            k = (kind, v)
            if k in keys:
                j = keys[k]
                if kind == "title":
                    ya, yb = records[i].get("year"), records[j].get("year")
                    if ya and yb and abs(int(ya) - int(yb)) > 1:
                        continue
                    # judul sama tetapi DOI berbeda -> bukan duplikat (mis. erratum/terjemahan)
                    da, db = norm_doi(records[i].get("doi", "")), norm_doi(records[j].get("doi", ""))
                    if da and db and da != db:
                        continue
                if uf.find(i) != uf.find(j):
                    stats["by_" + {"oa": "openalex"}.get(kind, kind)] += 1
                uf.union(j, i)
            else:
                keys[k] = i
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)
    out = []
    for root, idxs in groups.items():
        merged = dict(records[idxs[0]])
        for j in idxs[1:]:
            merged = _merge_into(merged, records[j])
        out.append(merged)
    stats["output"] = len(out)
    return out, stats


# ------------------------------------------------------------------ pemanggilan API
def _filters_ok(r: dict, language: str, article_type: str) -> bool:
    return True


def search_crossref(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    sent = plain_query(q)
    params = {"query.bibliographic": sent, "rows": rows,
              "select": "DOI,title,author,issued,container-title,URL,link,type,abstract"}
    flt = []
    if y1:
        flt.append(f"from-pub-date:{y1}")
    if y2:
        flt.append(f"until-pub-date:{y2}")
    if atype in ("article", "journal-article"):
        flt.append("type:journal-article")
    if flt:
        params["filter"] = ",".join(flt)
    mail = ctx.contact_email()
    if mail:
        params["mailto"] = mail
    status, ctype, body, url, err = _get(ctx, "https://api.crossref.org/works", params)
    info = {"query_sent": sent, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        items = json.loads(body.decode("utf-8", "ignore"))["message"]["items"]
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    recs = [map_crossref(i) for i in items]
    if language:
        recs = [r for r in recs if not r["language"] or r["language"].lower().startswith(language[:2].lower())]
    return recs, info


def search_openalex(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    params = {"search": q, "per-page": min(rows, 100)}
    flt = []
    if y1:
        flt.append(f"from_publication_date:{y1}-01-01")
    if y2:
        flt.append(f"to_publication_date:{y2}-12-31")
    if language:
        flt.append(f"language:{language[:2].lower()}")
    if atype == "article":
        flt.append("type:article")
    elif atype == "review":
        flt.append("type:review")
    if flt:
        params["filter"] = ",".join(flt)
    mail = ctx.contact_email()
    if mail:
        params["mailto"] = mail
    status, ctype, body, url, err = _get(ctx, "https://api.openalex.org/works", params)
    info = {"query_sent": q, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        results = json.loads(body.decode("utf-8", "ignore"))["results"]
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    return [map_openalex(w) for w in results], info


def search_europepmc(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    qq = f"({q})"
    if y1 or y2:
        qq += f" AND (PUB_YEAR:[{y1 or 1900} TO {y2 or 2100}])"
    if language:
        lang3 = {"en": "eng", "id": "ind", "de": "ger", "fr": "fre", "es": "spa", "ja": "jpn", "zh": "chi"}.get(language[:2].lower(), language)
        qq += f" AND (LANG:{lang3})"
    if atype == "review":
        qq += ' AND (PUB_TYPE:"Review")'
    params = {"query": qq, "format": "json", "pageSize": min(rows, 100), "resultType": "core"}
    status, ctype, body, url, err = _get(ctx, "https://www.ebi.ac.uk/europepmc/webservices/rest/search", params)
    info = {"query_sent": qq, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        results = json.loads(body.decode("utf-8", "ignore"))["resultList"]["result"]
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    return [map_europepmc(w) for w in results], info


# ------------------------------------------------------------------ sumber tambahan (PubMed, preprint, Semantic Scholar)
PUBMED_LANG = {"en": "english", "id": "indonesian", "de": "german", "fr": "french", "es": "spanish", "ja": "japanese", "zh": "chinese"}
PUBMED_ISO3 = {"eng": "en", "ind": "id", "ger": "de", "fre": "fr", "spa": "es", "jpn": "ja", "chi": "zh"}


def search_pubmed(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    """PubMed via NCBI E-utilities (esearch lalu esummary). Sintaks boolean PubMed dipakai langsung."""
    term = q
    if language and language[:2].lower() in PUBMED_LANG:
        term += f" AND {PUBMED_LANG[language[:2].lower()]}[lang]"
    if atype == "review":
        term += " AND review[pt]"
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    params = {"db": "pubmed", "term": term, "retmax": min(rows, 200), "retmode": "json"}
    if y1 or y2:
        params.update({"datetype": "pdat", "mindate": y1 or 1800, "maxdate": y2 or 2100})
    ctx_common = _ncbi_common(ctx)
    params.update(ctx_common)
    status, ctype, body, url, err = _get(ctx, base + "esearch.fcgi", params)
    info = {"query_sent": term, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        ids = json.loads(body.decode("utf-8", "ignore"))["esearchresult"]["idlist"]
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    if not ids:
        return [], info
    _polite_pause(ctx)
    status2, _c, body2, _u, err2 = _get(ctx, base + "esummary.fcgi", {"db": "pubmed", "id": ",".join(ids), "retmode": "json", **ctx_common})
    if status2 != 200:
        info["error"] = f"esummary HTTP {status2} {err2}"
        return [], info
    try:
        result = json.loads(body2.decode("utf-8", "ignore"))["result"]
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON esummary: {e}"
        return [], info
    recs = [map_pubmed(result[u]) for u in result.get("uids", ids) if u in result]
    absmap = _pubmed_abstracts(ctx, ids, ctx_common)
    for rr in recs:
        rr["abstract"] = absmap.get(rr["pmid"], "")
    return recs, info


def _ncbi_common(ctx: Ctx) -> dict:
    d = {"tool": "Aurnal"}
    mail = ctx.contact_email()
    if mail:
        d["email"] = mail
    return d


def _pubmed_abstracts(ctx: Ctx, ids: list, common: dict) -> dict:
    """Abstrak PubMed lewat efetch (esummary tidak memuat abstrak). Gagal = kosong, tidak menggagalkan pencarian."""
    import xml.etree.ElementTree as ET
    out: dict = {}
    status, _c, body, _u, err = _get(ctx, "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                                     {"db": "pubmed", "id": ",".join(ids), "retmode": "xml", "rettype": "abstract", **common})
    if status != 200 or not body:
        return out
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return out
    for art in root.iter("PubmedArticle"):
        pmid = norm_pmid((art.findtext(".//MedlineCitation/PMID") or "").strip())
        texts = ["".join(at.itertext()).strip() for at in art.iter("AbstractText")]
        if pmid:
            out[pmid] = " ".join(t for t in texts if t)
    return out


def _polite_pause(ctx: Ctx) -> None:
    """NCBI membatasi laju permintaan tanpa API key (sekitar 3 per detik)."""
    import time
    return  # jarak permintaan diatur oleh _gate


def map_pubmed(d: dict) -> dict:
    r = _blank()
    r["title"] = strip_tags(d.get("title", "")).rstrip(".")
    pd = d.get("pubdate", "") or d.get("epubdate", "")
    m = re.search(r"(19|20)\d{2}", pd)
    r["year"] = m.group(0) if m else ""
    auth = [a.get("name", "") for a in (d.get("authors") or []) if a.get("authtype", "Author") == "Author"]
    r["authors"] = ", ".join(a for a in auth[:3] if a) + (" et al." if len(auth) > 3 else "")
    r["journal"] = d.get("fulljournalname") or d.get("source") or ""
    r["pmid"] = norm_pmid(d.get("uid", ""))
    for ai in d.get("articleids") or []:
        if ai.get("idtype") == "doi" and not r["doi"]:
            r["doi"] = norm_doi(ai.get("value", ""))
        if ai.get("idtype") == "pmc":
            r["pmcid"] = norm_pmcid(ai.get("value", ""))
    langs = d.get("lang") or []
    code = (langs[0] if langs else "").lower()
    r["language"] = PUBMED_ISO3.get(code, code[:2])
    r["doc_type"] = ", ".join((d.get("pubtype") or [])[:3])[:120]
    r["landing_url"] = f"https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/" if r["pmid"] else ""
    if r["pmcid"]:
        r["oa_fulltext_url"] = f"https://europepmc.org/article/PMC/{r['pmcid']}"
    return r


def search_preprints(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    """bioRxiv dan medRxiv lewat indeks preprint Europe PMC (SRC:PPR). API resmi bioRxiv tidak mendukung kata kunci.
    Dicoba dari query paling ketat ke yang lebih longgar (maks. 3 permintaan); hanya DOI prefiks 10.1101 yang diambil."""
    gs = english_groups(q)
    cands = [gs]
    if len(gs) > 2:
        cands.append(gs[:2])
    if len(gs) > 1:
        cands.append(gs[:1])
    kept: list[dict] = []
    info: dict = {"query_sent": "", "http_status": "", "error": ""}
    for cand in cands:
        qs = groups_to_query(cand) + " AND SRC:PPR"
        recs, info = search_europepmc(ctx, qs, rows, y1, y2, language, "any")
        kept = [r for r in recs if r.get("doi", "").startswith("10.1101/")]
        for r in kept:
            r["doc_type"] = "preprint"
            r["notes"] = "preprint bioRxiv/medRxiv (DOI 10.1101): belum melalui peer review"
        info["query_sent"] = (info.get("query_sent") or "") + " [filter DOI 10.1101]"
        if kept or info.get("error"):
            break
    if not kept and not info.get("error"):
        info["error"] = "tidak ada preprint bioRxiv/medRxiv pada hasil ini"
    return kept, info


def search_semanticscholar(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    """Semantic Scholar Graph API. Kunci API opsional dari variabel lingkungan SEMANTIC_SCHOLAR_API_KEY (tidak disimpan di kode)."""
    import os
    sent = plain_query(q)
    params = {"query": sent, "limit": min(rows, 100),
              "fields": "title,year,authors,venue,externalIds,openAccessPdf,publicationTypes,url,abstract"}
    if y1 or y2:
        params["year"] = f"{y1 or ''}-{y2 or ''}"
    headers = {}
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY", "").strip()
    if key:
        headers["x-api-key"] = key
    status, ctype, body, url, err = 0, "", b"", "", ""
    # tanpa kunci: satu coba saja (mundur 6-24 detik terbukti memperlambat tanpa hasil); dengan kunci: mundur singkat
    for wait in ((0, 2, 4, 8) if key else (0,)):
        time.sleep(wait)
        status, ctype, body, url, err = _get(ctx, "https://api.semanticscholar.org/graph/v1/paper/search", params, headers=headers, retries=0)
        if status != 429:
            break
    info = {"query_sent": sent, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        items = json.loads(body.decode("utf-8", "ignore")).get("data") or []
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    return [map_semantic(i) for i in items], info


def map_semantic(d: dict) -> dict:
    r = _blank()
    r["title"] = strip_tags(d.get("title") or "")
    r["abstract"] = strip_tags(d.get("abstract") or "")
    r["year"] = str(d.get("year") or "")
    auth = [a.get("name", "") for a in (d.get("authors") or [])]
    r["authors"] = ", ".join(a for a in auth[:3] if a) + (" et al." if len(auth) > 3 else "")
    r["journal"] = d.get("venue") or ""
    ext = d.get("externalIds") or {}
    r["doi"] = norm_doi(ext.get("DOI", "") or "")
    r["pmid"] = norm_pmid(ext.get("PubMed", "") or "")
    r["pmcid"] = norm_pmcid("PMC" + str(ext.get("PubMedCentral"))) if ext.get("PubMedCentral") else ""
    pt = d.get("publicationTypes") or []
    r["doc_type"] = ", ".join(pt[:3])[:120] if isinstance(pt, list) else ""
    r["landing_url"] = d.get("url") or ""
    oa = d.get("openAccessPdf") or {}
    if oa.get("url"):
        r["oa_pdf_url"] = oa["url"]
        r["oa_pdf_source"] = "semanticscholar.openAccessPdf"
    return r


def search_doaj(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    """DOAJ: indeks jurnal open access. API publik tanpa kunci. Filter tahun dilakukan di sisi program."""
    url = "https://doaj.org/api/search/articles/" + urllib.parse.quote(q, safe="")
    status, ctype, body, u, err = _get(ctx, url, {"page": 1, "pageSize": min(rows, 100)})
    info = {"query_sent": q, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        items = json.loads(body.decode("utf-8", "ignore")).get("results") or []
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    recs = [map_doaj(i) for i in items]
    return [r for r in recs if _year_ok(r.get("year"), y1, y2)], info


def map_doaj(d: dict) -> dict:
    b = d.get("bibjson") or {}
    r = _blank()
    r["title"] = strip_tags(b.get("title") or "")
    r["abstract"] = strip_tags(b.get("abstract") or "")
    r["year"] = str(b.get("year") or "")
    au = [a.get("name", "") for a in (b.get("author") or [])]
    r["authors"] = ", ".join(x for x in au[:3] if x) + (" et al." if len(au) > 3 else "")
    r["journal"] = (b.get("journal") or {}).get("title", "") or ""
    for i in b.get("identifier") or []:
        if str(i.get("type", "")).lower() == "doi" and not r["doi"]:
            r["doi"] = norm_doi(i.get("id", ""))
    links = [l.get("url", "") for l in (b.get("link") or []) if l.get("url")]
    r["landing_url"] = links[0] if links else ""
    r["doc_type"] = "journal article"
    r["oa_status"] = "open"  # DOAJ hanya memuat jurnal open access
    return r


def search_zenodo(ctx: Ctx, q: str, rows: int, y1: Optional[int], y2: Optional[int], language: str, atype: str) -> tuple[list[dict], dict]:
    """Zenodo: repositori terbuka (publikasi, preprint, data). API publik tanpa kunci. Filter tahun di sisi program."""
    status, ctype, body, u, err = _get(ctx, "https://zenodo.org/api/records", {"q": q, "size": min(rows, 100)})
    info = {"query_sent": q, "http_status": status, "error": err}
    if status != 200:
        return [], info
    try:
        hits = json.loads(body.decode("utf-8", "ignore")).get("hits", {}).get("hits") or []
    except (ValueError, KeyError) as e:
        info["error"] = f"JSON: {e}"
        return [], info
    recs = [map_zenodo(h) for h in hits]
    return [r for r in recs if _year_ok(r.get("year"), y1, y2)], info


def map_zenodo(h: dict) -> dict:
    m = h.get("metadata") or {}
    r = _blank()
    r["title"] = strip_tags(m.get("title") or "")
    r["abstract"] = strip_tags(m.get("description") or "")
    r["year"] = str((m.get("publication_date") or "")[:4])
    cr = [c.get("name", "") for c in (m.get("creators") or [])]
    r["authors"] = ", ".join(x for x in cr[:3] if x) + (" et al." if len(cr) > 3 else "")
    r["journal"] = (m.get("journal") or {}).get("title", "") or ""
    r["doi"] = norm_doi(m.get("doi") or h.get("doi") or "")
    r["doc_type"] = (m.get("resource_type") or {}).get("type", "")
    r["landing_url"] = (h.get("links") or {}).get("self_html", "") or (h.get("links") or {}).get("html", "")
    return r


APIS = OrderedDict([("Crossref", search_crossref), ("OpenAlex", search_openalex), ("EuropePMC", search_europepmc),
                    ("PubMed", search_pubmed), ("Preprints", search_preprints), ("SemanticScholar", search_semanticscholar),
                    ("DOAJ", search_doaj), ("Zenodo", search_zenodo)])


def load_queries(project: Path) -> list[str]:
    qf = Path(project) / "02_LITERATURE_MAP" / "SEARCH_QUERIES.txt"
    if not qf.exists():
        return []
    return [l.strip() for l in read_text_any(qf).splitlines() if l.strip() and not l.strip().startswith("#")]


# ------------------------------------------------------------------ master register
def master_path(project: Path) -> Path:
    return Path(project) / "02_LITERATURE_MAP" / "CANDIDATES_MASTER.csv"


_MASTER_BACA: dict = {}


def load_master(project: Path) -> list[dict]:
    """Daftar kandidat. Hasil baca disimpan di memori selama berkasnya tidak berubah; yang dikembalikan selalu salinan."""
    p = master_path(project)
    if not p.exists():
        return []
    st = p.stat()
    kunci = (str(p), st.st_mtime_ns, st.st_size)
    if _MASTER_BACA.get("kunci") != kunci:
        _, rows = read_csv_rows(p)
        out = []
        for r in rows:
            d = _blank()
            d.update({k: (v or "") for k, v in r.items() if k in REC_FIELDS})
            out.append(d)
        _MASTER_BACA.update(kunci=kunci, isi=out)
    return [dict(r) for r in _MASTER_BACA["isi"]]


def save_master(ctx: Ctx, project: Path, records: list[dict]) -> None:
    recs = sorted(records, key=lambda r: (-STATUS_RANK.get(r.get("access_status") or classify_status(r), 0), r.get("year", ""), r.get("title", "")))
    ctx.write_csv(master_path(project), REC_FIELDS, recs)


def run_search(ctx: Ctx, project: Path, queries: Optional[list[str]] = None, sources: Optional[list[str]] = None,
               year_from: Optional[int] = None, year_to: Optional[int] = None, language: str = "", article_type: str = "any",
               per_query: Optional[int] = None) -> dict:
    project = Path(project)
    queries = queries or load_queries(project)
    if not queries:
        raise WorkbenchError("Tidak ada query. Jalankan 'keywords' dahulu atau isi 02_LITERATURE_MAP/SEARCH_QUERIES.txt.")
    sources = sources or list(APIS)
    off = set(ctx.config.get("sumber_nonaktif") or [])
    if off & set(sources):
        ctx.say(f"Dilewati (sumber_nonaktif di config): {', '.join(sorted(off & set(sources)))}")
    sources = [s for s in sources if s not in off]
    rows = per_query or int(ctx.config.get("rows_per_query", 25))
    collected: list[dict] = []
    logrows: list[dict] = []
    t0 = now_iso()
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] {len(queries)} query x {len(sources)} layanan; tidak ada permintaan jaringan dan tidak ada berkas ditulis.")
        for q in queries:
            for name in sources:
                sent = plain_query(q) if name == "Crossref" else q
                ctx.say(f"[DRY-RUN] {name}: {sent[:150]}")
        return {"raw": 0, "unique_run": 0, "master": len(load_master(project)), "dedupe": {}, "log": []}
    per_src = max(1, int(ctx.config.get("paralel_per_sumber", 3)))
    sems = {name: threading.BoundedSemaphore(per_src) for name in sources}

    def _job(name: str, q: str):
        with sems[name]:
            _TL.source = name
            try:
                recs, info = APIS[name](ctx, english_query(q), rows, year_from, year_to, language, article_type)
            except Exception as e:  # noqa: BLE001 - satu sumber gagal tidak menghentikan yang lain
                recs, info = [], {"query_sent": q, "http_status": "", "error": f"{type(e).__name__}: {e}"}
            return name, q, recs, info, datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]  # waktu respons, milidetik

    pairs = [(name, q) for q in queries for name in sources]
    done = []
    from .common import progress
    mulai = time.monotonic()
    with cf.ThreadPoolExecutor(max_workers=per_src * len(sources)) as ex:
        for fut in cf.as_completed([ex.submit(_job, n, q) for n, q in pairs]):
            done.append(fut.result())
            progress(ctx, len(done), len(pairs), "pencarian", mulai)
    # urutan tetap (sesuai pasangan sumber-kueri), bukan urutan selesai: hasil deterministik
    urut = {(n, q): i for i, (n, q) in enumerate(pairs)}
    done.sort(key=lambda x: urut.get((x[0], x[1]), 0))
    for name, q, recs, info, tjob in done:
        now = tjob
        for r in recs:
            r["sources"] = f"{name}"
            r["queries"] = q
            r["first_seen"] = r["last_seen"] = now
            r["access_status"] = ""
            collected.append(r)
        logrows.append({"time": now, "source": name, "query": q, "query_sent": info.get("query_sent", ""), "results": len(recs),
                        "http_status": info.get("http_status", ""), "error": info.get("error", ""), "year_from": year_from or "",
                        "year_to": year_to or "", "language": language, "article_type": article_type})
        if info.get("error"):
            ctx.say(f"   ! {name}: {info['error']}")
    deduped, stats = dedupe(collected)
    for r in deduped:
        r["record_id"] = record_id(r)
    # gabung dengan master lama (menjaga status unduhan/manual dan flag fulltext_read)
    master = load_master(project)
    for r in master:
        r["record_id"] = r.get("record_id") or record_id(r)
    merged, stats2 = dedupe(master + deduped)
    for r in merged:
        r["record_id"] = record_id(r) if not r.get("record_id") else r["record_id"]
        r["fulltext_read"] = r.get("fulltext_read") or "no"
        r["access_status"] = classify_status(r)
    for r in list(deduped) + list(merged):
        flag_nonartikel(r)
        r["relevance"] = relevance_label(r)
    snap_fields = REC_FIELDS
    tag = ctx.run_id
    ctx.write_csv(project / "02_LITERATURE_MAP" / "SEARCH_RESULTS.csv", snap_fields, sorted(deduped, key=lambda r: (r.get("year", ""), r.get("title", "")), reverse=True))
    save_master(ctx, project, merged)
    # log API
    lp = project / "02_LITERATURE_MAP" / "SEARCH_RUN_LOG.csv"
    existing = []
    if lp.exists() and not ctx.dry_run:
        _, existing = read_csv_rows(lp)
    ctx.write_csv(lp, SEARCH_LOG_FIELDS, existing + logrows)
    ctx.write_text(project / "02_LITERATURE_MAP" / "SEARCH_RESULTS.md", results_md(merged, stats, stats2, logrows, t0))
    ctx.log("search", queries=len(queries), sources=sources, raw=len(collected), unique_run=len(deduped), master=len(merged))
    return {"raw": len(collected), "unique_run": len(deduped), "master": len(merged), "dedupe": stats, "log": logrows}


def results_md(master: list[dict], stats: dict, stats2: dict, logrows: list[dict], t0: str) -> str:
    L = ["# Hasil pencarian (kandidat metadata)", "",
         f"Dijalankan: {t0}. **Daftar ini hanya metadata kandidat; belum ada sumber yang dianggap dibaca full text.** Relevansi dan verifikasi tetap manual.", "",
         f"Dedup: {stats['input']} rekaman mentah -> {stats['output']} unik (DOI {stats['by_doi']}, PMID {stats['by_pmid']}, PMCID {stats['by_pmcid']}, OpenAlex {stats['by_openalex']}, judul {stats['by_title']}). Master kumulatif: {len(master)}.", "",
         "## Ringkasan per API/query"]
    L.append(md_table(["Waktu", "API", "Hasil", "HTTP", "Galat", "Query (dikirim)"], [[l["time"], l["source"], l["results"], l["http_status"], l["error"], l["query_sent"]] for l in logrows]))
    for st in STATUS_VALUES:
        items = [r for r in master if r.get("access_status") == st]
        L += ["", f"## {st} ({len(items)})"]
        for i, r in enumerate(items, start=1):
            ids = " ".join(x for x in (f"DOI:{r['doi']}" if r.get("doi") else "", f"PMID:{r['pmid']}" if r.get("pmid") else "", f"{r['pmcid']}" if r.get("pmcid") else "") if x)
            L.append(f"{i}. `{r['record_id']}` **{r['title']}** ({r['year']}) — {r['authors']}; {r['journal']}; {ids}; sumber: {r['sources']}; fulltext_read: {r.get('fulltext_read') or 'no'}")
    return "\n".join(L) + "\n"
