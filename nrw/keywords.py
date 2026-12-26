# -*- coding: utf-8 -*-
"""Generator keyword, sinonim, blok keyword (dapat diedit manusia), dan kombinasi query otomatis."""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path
from typing import Optional

from .common import Ctx, WorkbenchError, read_text_any, now_iso

STOP = set("""a an the of in on for and or to with without by from as at is are be been into between among during using use
yang dan atau di ke dari untuk pada dengan tanpa oleh dalam terhadap antara sebagai adalah suatu para serta sebuah
novel strategy review narrative critical literature study studies approach role effect effects potential therapeutic
controlling modulation modulating mekanisme peran pengaruh tinjauan strategi baru efek terhadap dalam kajian studi hubungan sel jenis berbagai potensi kemampuan tipe
sistematis sistematik systematic scoping meta-analisis meta-analysis metaanalisis cakupan literatur aktivitas activity perbaikan peningkatan penggunaan pemanfaatan roxb linn var spp""".split())
CORE_BLOCK_NAMES = ["Konsep_A", "Konsep_B", "Konsep_C", "Konsep_D"]


def _quote(t: str) -> str:
    return f'"{t}"' if re.search(r"\s", t) and not t.startswith('"') else t


def _or_group(terms: list[str]) -> str:
    terms = [_quote(t) for t in dict.fromkeys(terms)]
    return terms[0] if len(terms) == 1 else "(" + " OR ".join(terms) + ")"


def load_synonyms(wb_dir: Path) -> dict:
    p = Path(wb_dir) / "config" / "synonyms.json"
    d = json.loads(read_text_any(p)) if p.exists() else {}
    return {k: v for k, v in d.items() if not k.startswith("_")}


def extract_title(project: Path) -> str:
    brief = project / "00_PROJECT_BRIEF.md"
    if brief.exists():
        m = re.search(r"(?mi)^[\-\*\s]*Judul(?:/topik)?(?: kerja)?\s*:\s*(.+)$", read_text_any(brief))
        if m:
            return m.group(1).strip()
    return ""


def auto_blocks(title: str, syn: dict) -> dict:
    """Bentuk blok konsep dari judul: frasa dipecah pada pemisah (: , - dan kata hubung), tiap blok = istilah + sinonim."""
    cleaned = re.sub(r"[\(\)\[\]]", " ", title)
    # pecah menjadi kandidat frasa pada tanda baca dan kata hubung
    parts = [p.strip() for p in re.split(r"[:;,]|\b(?:and|dan|with|dengan|between|antara|of|pada|in)\b", cleaned, flags=re.I) if p.strip()]
    tokens = [t for t in re.split(r"[^A-Za-z0-9\-]+", cleaned) if len(t) >= 2]
    blocks: dict[str, list[str]] = {}
    used = set()
    for t in tokens:
        low = t.lower()
        if low in STOP or low in used:
            continue
        if low in syn:
            used.add(low)
            blocks[f"Blok_{t}"] = list(dict.fromkeys([t] + syn[low]))
    # token penting tanpa sinonim: kelompokkan sebagai blok frasa
    leftovers = [t for t in tokens if t.lower() not in STOP and t.lower() not in used and len(t) >= 4]
    for t in leftovers[:6]:
        blocks[f"Blok_{t}"] = [t]
    # gabungkan hanya blok yang daftar sinonimnya persis sama (mis. dpsc & dpscs); blok berbeda tidak digabung
    merged: dict[str, list[str]] = {}
    sig_seen: dict[frozenset, str] = {}
    for name, terms in blocks.items():
        key = frozenset(x.lower() for x in terms)
        if key in sig_seen:
            merged[sig_seen[key]] = list(dict.fromkeys(merged[sig_seen[key]] + terms))
            continue
        sig_seen[key] = name
        merged[name] = terms
    out = {}
    for name, terms in merged.items():  # tanpa batas jumlah blok; sinonim dibatasi 30 per blok (bukan 10)
        out[name] = terms[:30]
    return out


def build_queries_all(blocks: dict, extra_domain: str = "") -> list[str]:
    """Semua kombinasi, berurutan prioritas: semua blok; inti x tiap blok (menjamin setiap blok dicari); inti x pasangan lain.
    Blok inti = blok pertama dan ada di setiap query, supaya hasilnya tidak dipenuhi artikel di luar topik."""
    names = list(blocks)
    groups = {n: _or_group(blocks[n]) for n in names}
    qs: list[str] = []
    if len(names) >= 2:
        qs.append(" AND ".join(groups[n] for n in names))
        core = names[0]
        for b in names[1:]:
            qs.append(f"{groups[core]} AND {groups[b]}")
        for a, b in itertools.combinations(names[1:], 2):
            qs.append(f"{groups[core]} AND {groups[a]} AND {groups[b]}")
    elif names:
        qs.append(groups[names[0]])
    # varian presisi: istilah utama saja (tanpa sinonim)
    prim = [_quote(blocks[n][0]) for n in names[:3]]
    if len(prim) >= 2:
        qs.append(" AND ".join(prim))
    if extra_domain:
        qs = [f"({q}) AND {_quote(extra_domain)}" if " AND " in q or " OR " in q else f"{q} AND {_quote(extra_domain)}" for q in qs]
    return list(dict.fromkeys(qs))


def build_queries(blocks: dict, extra_domain: str = "", max_queries: int = 80) -> list[str]:
    return build_queries_all(blocks, extra_domain)[:max_queries]


def generate(ctx: Ctx, project: Path, title: Optional[str] = None, domain: str = "", force: bool = False, pilih_inti=None) -> dict:
    """pilih_inti(nama blok -> istilah) mengembalikan nama blok inti. Tanpa itu, blok pertama yang dipakai."""
    project = Path(project)
    lit = project / "02_LITERATURE_MAP"
    title = (title or extract_title(project) or "").strip()
    if not title:
        title = ctx.ask("Masukkan judul/topik: ").strip()
    if not title:
        raise WorkbenchError("Judul kosong; tidak ada keyword yang dapat dibuat.")
    blocks_path = lit / "KEYWORD_BLOCKS.json"
    syn = load_synonyms(ctx.wb_dir)
    found: dict = {}
    missing: list = []
    # istilah Indonesia yang belum ada di kamus: coba terjemahkan (cache + API terjemahan, bisa dimatikan di config)
    from .translate import lookup
    unknown = [t for t in re.split(r"[^A-Za-z0-9\-]+", title) if len(t) >= 3 and t.lower() not in STOP and t.lower() not in syn]
    found = lookup(ctx, unknown)
    syn = {**syn, **found}
    missing = [t for t in dict.fromkeys(x.lower() for x in unknown) if t not in found]
    blocks = auto_blocks(title, syn)
    inti = pilih_inti(blocks) if pilih_inti and len(blocks) > 1 else ""
    if inti in blocks:
        blocks = {inti: blocks[inti], **blocks}
    data = {"_petunjuk": "Blok dibuat ulang setiap kali 'keywords' dijalankan. Versi lama otomatis dipindah ke ARCHIVE/riwayat_<waktu>/ (tidak dihapus). Untuk memakai blok hasil sunting, salin dari ARCHIVE kembali ke sini.",
            "judul": title, "dibuat": now_iso(), "blocks": blocks}
    ctx.archive_move(blocks_path, "riwayat_keywords")
    ctx.write_text(blocks_path, json.dumps(data, ensure_ascii=False, indent=1), backup=False)
    origin = "otomatis dari judul + config/synonyms.json"
    all_queries = build_queries_all(blocks, domain)
    queries = all_queries[:80]
    L = ["# Keyword Matrix dan Rencana Query", "", f"Judul/topik: {title}", f"Sumber blok: {origin}", f"Dibuat: {now_iso()}", "",
         "Program hanya menyusun kombinasi mekanis. Relevansi ilmiah diputuskan manusia.", "", "## Blok konsep (OR di dalam blok, AND antarblok)"]
    for n, terms in blocks.items():
        L.append(f"- **{n}**: " + "; ".join(terms))
    L += ["", "## Catatan terjemahan"]
    if found:
        L.append("- Terjemahan MESIN (MyMemory) untuk istilah tanpa kamus: " + "; ".join(f"{k} -> {', '.join(v)}" for k, v in found.items()) + ". Periksa sebelum dipakai.")
    if missing:
        L.append("- Belum ada padanan Inggris (tetap bahasa Indonesia, tambahkan ke config/synonyms.json bila perlu): " + ", ".join(missing))
    if not found and not missing:
        L.append("- Tidak ada istilah yang perlu diterjemahkan.")
    L += ["", "## Kombinasi query otomatis"]
    if len(all_queries) > len(queries):
        L.append(f"Catatan: {len(all_queries)} kombinasi dibuat, {len(all_queries) - len(queries)} tidak ditampilkan (batas 80).")
    L.append(f"Jumlah blok: {len(blocks)}; setiap blok ikut di minimal satu query (inti x blok). Blok inti yang selalu ada: {next(iter(blocks), '-')}.")
    for i, q in enumerate(queries, start=1):
        L.append(f"{i}. `{q}`")
    L += ["", "## Catatan dialek per layanan",
          "- Europe PMC dan OpenAlex memahami AND/OR/tanda kutip/kurung.",
          "- Crossref memakai pencarian teks bebas; program otomatis meratakan query menjadi kata kunci biasa.",
          "- Salin query yang disetujui ke `02_LITERATURE_MAP/SEARCH_QUERIES.txt` (satu per baris; baris berawalan # diabaikan)."]
    plan = lit / "KEYWORDS_AND_QUERY_PLAN.md"
    ctx.archive_move(plan, "riwayat_keywords")
    ctx.write_text(plan, "\n".join(L) + "\n", backup=False)
    qfile = lit / "SEARCH_QUERIES.txt"
    ctx.archive_move(qfile, "riwayat_keywords")  # versi lama dipindah ke ARCHIVE, lalu query baru ditulis
    ctx.write_text(qfile, "# Satu query per baris. Baris berawalan # diabaikan. Hasil kombinasi otomatis; sunting sesukanya.\n" + "\n".join(queries) + "\n", backup=False)
    ctx.log("keywords", title=title, blocks=len(blocks), queries=len(queries))
    return {"title": title, "blocks": blocks, "queries": queries}
