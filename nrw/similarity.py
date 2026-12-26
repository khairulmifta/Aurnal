# -*- coding: utf-8 -*-
"""Pemeriksaan kemiripan LOKAL. Bukan Turnitin, bukan sertifikat bebas plagiarisme.
Tingkat 1: frasa identik 8-12 kata; Tingkat 2: overlap n-gram kata; Tingkat 3: TF-IDF kosinus (bila scikit-learn ada).
Daftar pustaka dikeluarkan. Pembanding: teks hasil ekstraksi sumber + versi naskah lama (opsional)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

from .common import Ctx, WorkbenchError, md_table, now_iso, py_module_available, read_text_any

DISCLAIMER = ("**Penafian:** pemeriksaan ini hanya perbandingan lokal terhadap berkas yang tersedia di komputer ini. "
              "Hasilnya BUKAN skor Turnitin/iThenticate dan BUKAN jaminan bebas plagiarisme. Frasa umum, nama istilah, "
              "metode baku, dan kutipan yang sah dapat muncul sebagai kecocokan. Penilaian akhir tetap manual dan memakai alat institusi.")
REF_HEAD = re.compile(r"^\s*(daftar\s+pustaka|referensi|references|bibliography|daftar\s+referensi)\s*:?\s*$", re.I | re.M)


def docx_text(path: Path) -> str:
    import zipfile
    from xml.etree import ElementTree as ET
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(W + "p"):
        paras.append("".join(t.text or "" for t in p.iter(W + "t")))
    return "\n".join(paras)


def load_text(path: Path) -> str:
    path = Path(path)
    if path.suffix.lower() == ".docx":
        return docx_text(path)
    if path.suffix.lower() == ".pdf":
        raise WorkbenchError(f"{path.name}: ekstrak PDF dahulu (menu Ekstraksi); gunakan teks di 04_EXTRACTION/TEXT_FOR_SIMILARITY.")
    return read_text_any(path)


def strip_references(text: str) -> tuple[str, bool]:
    ms = list(REF_HEAD.finditer(text))
    if ms:
        m = ms[-1]
        if m.start() > len(text) * 0.3:
            return text[:m.start()], True
    return text, False


def tokenize(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"\[\[(?:page \d+|ocr)\]\]", " ", t)
    t = re.sub(r"\[\d+(?:[,\u2013\-]\s*\d+)*\]|\(\s*\d+\s*\)|\^\d+", " ", t)  # nomor sitasi
    return re.findall(r"[^\W_]+(?:[-'][^\W_]+)*", t, re.U)


def ngrams(tokens: list[str], n: int) -> list[tuple]:
    return [tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def shared_phrases(a: list[str], b: list[str], min_words: int, max_report: int = 60) -> list[dict]:
    """Rentang identik terpanjang (maksimal-run) >= min_words, via indeks n-gram."""
    if len(a) < min_words or len(b) < min_words:
        return []
    idx: dict[tuple, list[int]] = {}
    for j, g in enumerate(ngrams(b, min_words)):
        idx.setdefault(g, []).append(j)
    out, i, covered_until = [], 0, -1
    n = min_words
    grams = ngrams(a, n)
    while i < len(grams):
        g = grams[i]
        if g in idx:
            best = (0, 0)
            for j in idx[g]:
                k = n
                while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                    k += 1
                if k > best[0]:
                    best = (k, j)
            k, j = best
            out.append({"words": k, "a_pos": i, "b_pos": j, "text": " ".join(a[i:i + k])})
            i += max(1, k - n + 1)
        else:
            i += 1
    out.sort(key=lambda d: -d["words"])
    return out[:max_report]


def ngram_overlap(a: list[str], b: list[str], n: int) -> dict:
    ga, gb = set(ngrams(a, n)), set(ngrams(b, n))
    if not ga:
        return {"n": n, "overlap_of_A": 0.0, "shared": 0, "grams_A": 0}
    sh = ga & gb
    return {"n": n, "overlap_of_A": round(len(sh) / len(ga), 4), "shared": len(sh), "grams_A": len(ga)}


def tfidf_cosine(texts: list[str]) -> Optional[list[list[float]]]:
    if not py_module_available("sklearn"):
        return None
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    vec = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=1, sublinear_tf=True)
    X = vec.fit_transform(texts)
    return cosine_similarity(X).tolist()


BATAS = (0.05, 0.15)                              # di bawah 5% hijau, 5 sampai 15% kuning, di atasnya merah


def saring_ganda(sources: list[Path]) -> tuple[list[Path], int]:
    """Satu teks per studi: berkas dengan ID studi yang sama atau isi yang sama hanya dipakai sekali."""
    hasil, lihat = [], set()
    for f in sorted(map(Path, sources), key=lambda f: (not re.search(r"R[0-9A-F]{8}", f.name), len(f.name))):         # '<ID>.txt' didahulukan dari nama panjang versi lama
        m = re.search(r"R[0-9A-F]{8}", f.name)
        try:
            isi = hashlib.sha256(" ".join(load_text(f).split()).encode("utf-8", "ignore")).hexdigest()
        except (WorkbenchError, OSError):
            isi = f.name
        if (m and m.group(0) in lihat) or isi in lihat:
            continue
        lihat |= {isi, m.group(0)} if m else {isi}
        hasil.append(f)
    return hasil, len(sources) - len(hasil)


def kesimpulan(s: dict) -> tuple[str, str]:
    """(hijau | kuning | merah, kalimat untuk pengguna)."""
    c, teratas = s["total_cover"], max((r["phrase_cover"] for r in s["results"]), default=0)
    if not c:
        return "hijau", "Tidak ada frasa yang sama dengan sumber mana pun yang dibandingkan."
    if c < BATAS[0]:
        return "hijau", "Rendah. Tidak ada tindakan khusus; cukup lihat frasa terpanjangnya."
    if c < BATAS[1] and teratas < BATAS[1] / 2:
        return "kuning", "Sedang. Baca frasa yang sama di laporan, lalu tulis ulang yang bukan istilah atau nama metode baku."
    return "merah", "Tinggi. Tulis ulang bagian yang sama dengan sumbernya sebelum diajukan."


def check(ctx: Ctx, manuscript: Path, sources: list[Path], out_dir: Optional[Path] = None, label: str = "", judul: Optional[dict] = None) -> dict:
    """judul = {ID studi: judul}, supaya laporan menampilkan judul artikel, bukan nama berkas."""
    manuscript = Path(manuscript)
    cfg = ctx.config
    n_phrase = max(8, min(12, int(cfg.get("similarity_phrase_words", 10))))
    n_gram = int(cfg.get("similarity_ngram", 4))
    raw = load_text(manuscript)
    body, had_refs = strip_references(raw)
    ta = tokenize(body)
    results, texts, semua = [], [" ".join(ta)], set()
    sources, ganda = saring_ganda(sources)
    warn = []
    if not ta:
        raise WorkbenchError("Naskah kosong setelah pembersihan.")
    for s in sources:
        s = Path(s)
        if s.resolve() == manuscript.resolve():
            continue
        try:
            sb, _ = strip_references(load_text(s))
        except WorkbenchError as e:
            warn.append(str(e))
            continue
        tb = tokenize(sb)
        ph = shared_phrases(ta, tb, n_phrase)
        covered = set()
        for p in ph:
            covered.update(range(p["a_pos"], p["a_pos"] + p["words"]))
        semua |= covered
        m = re.search(r"R[0-9A-F]{8}", s.name)
        results.append({"source": (judul or {}).get(m.group(0) if m else "", "") or s.name, "berkas": s.name, "words_source": len(tb), "phrases": ph, "phrase_cover": round(len(covered) / len(ta), 4),
                        "ngram": ngram_overlap(ta, tb, n_gram), "tfidf": None})
        texts.append(" ".join(tb))
    sims = tfidf_cosine(texts) if len(texts) > 1 else None
    if sims:
        for i, r in enumerate(results, start=1):
            r["tfidf"] = round(sims[0][i], 4)
    results.sort(key=lambda r: (-r["phrase_cover"], -r["ngram"]["overlap_of_A"]))
    summary = {"manuscript": manuscript.name, "words": len(ta), "references_removed": had_refs, "n_phrase": n_phrase, "n_gram": n_gram,
               "total_cover": round(len(semua) / len(ta), 4), "ganda": ganda, "tfidf_available": sims is not None, "results": results, "warnings": warn, "time": now_iso()}
    summary["warna"], summary["kesimpulan"] = kesimpulan(summary)
    md = report_md(summary)
    out_dir = Path(out_dir) if out_dir else (ctx.project / "09_SIMILARITY" if ctx.project else ctx.wb_dir / "logs")
    ctx.write_text(out_dir / f"SIMILARITY_REPORT{('_' + label) if label else ''}.md", md)
    import json as _j
    ctx.write_text(out_dir / f"SIMILARITY_REPORT{('_' + label) if label else ''}.json", _j.dumps(summary, ensure_ascii=False, indent=1))
    ctx.log("similarity", manuscript=manuscript.name, sources=len(results))
    return summary


def report_md(s: dict) -> str:
    L = ["# Laporan kemiripan lokal", "", DISCLAIMER, "", f"Naskah: `{s['manuscript']}` ({s['words']} kata dianalisis); daftar pustaka dikeluarkan: {'ya' if s['references_removed'] else 'tidak terdeteksi (periksa manual)'}.",
         f"Parameter: frasa identik ≥ {s['n_phrase']} kata; n-gram = {s['n_gram']}; TF-IDF: {'aktif' if s['tfidf_available'] else 'tidak tersedia (scikit-learn belum terpasang)'}.", ""]
    if "kesimpulan" in s:
        L += [f"**Kemiripan total: {s['total_cover'] * 100:.1f}%** dari {len(s['results'])} sumber. {s['kesimpulan']}", ""]
    if s["warnings"]:
        L += ["## Peringatan"] + [f"- {w}" for w in s["warnings"]] + [""]
    L.append("## Ringkasan per sumber")
    L.append(md_table(["Sumber", "Cakupan frasa identik", f"Overlap {s['n_gram']}-gram", "TF-IDF kosinus", "Jumlah frasa"],
                      [[r["source"], f"{r['phrase_cover'] * 100:.1f}%", f"{r['ngram']['overlap_of_A'] * 100:.1f}%", "" if r["tfidf"] is None else r["tfidf"], len(r["phrases"])] for r in s["results"]]))
    L += ["", "## Frasa identik terpanjang (tingkat 1)"]
    any_ = False
    for r in s["results"]:
        if r["phrases"]:
            any_ = True
            L += ["", f"### {r['source']}"]
            for p in r["phrases"][:15]:
                L.append(f"- {p['words']} kata: “{p['text'][:300]}”")
    if not any_:
        L.append("Tidak ditemukan frasa identik pada ambang yang dipakai.")
    L += ["", "## Cara membaca", "- Cakupan frasa = proporsi kata naskah yang berada dalam rangkaian identik ≥ ambang terhadap sumber tersebut.",
          "- Kecocokan pada nama metode, istilah baku, atau kutipan bertanda kutip perlu dinilai manual; parafrase ulang bila kalimat disalin terlalu dekat."]
    return "\n".join(L) + "\n"
