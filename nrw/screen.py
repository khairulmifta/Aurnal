# -*- coding: utf-8 -*-
"""Screening judul dan abstrak sebelum unduh.

Urutan: (1) aturan pasti dari kriteria, tanpa AI; (2) penilaian judul dan abstrak dengan AI online, AI lokal (Ollama), atau manual;
(3) tinjauan entri ragu, penilai kedua, dan publikasi ganda; (4) ekspor dan diagram PRISMA.
Keputusan disimpan append-only di SCREENING_LOG.jsonl dan dibaca lewat nrw/keputusan.py. Program tidak mengirim apa pun ke internet,
kecuali DOI ke OpenAlex bila Anda meminta abstrak yang kosong dicarikan."""
from __future__ import annotations

import hashlib
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import keputusan as K
from . import proses, ui
from .common import Ctx, WorkbenchError, now_iso, progress, read_csv_rows, read_text_any
from .search import load_master

LOG_NAME = "SCREENING_LOG.jsonl"
HASIL_NAME = "SCREENING_HASIL.csv"
SAMPEL_NAME = "KALIBRASI_SAMPEL.csv"
REFERENSI_NAME = "KALIBRASI_REFERENSI.txt"
LATAR_NAME = "LATAR_BELAKANG.csv"
PENILAI2 = "PENILAI_2.jsonl"
SEPAKAT_NAME = "KESEPAKATAN_PENILAI.txt"
KALIB_HASIL = "KALIBRASI_HASIL.txt"
KRITERIA_NAME = "KRITERIA_INKLUSI.txt"
KRITERIA_JSON = "KRITERIA.json"
HASIL_HEADER = ["record_id", "title", "year", "relevance", "keputusan", "tahap", "kode", "alasan", "kutipan", "model", "waktu"]
SAMPEL_HEADER = ["asal", "record_id", "title", "year", "abstract", "ai_keputusan", "ai_kutipan", "manual_keputusan"]

SYSTEM_PROMPT = """You screen records for a literature review.
Use only the title and abstract provided. Do not use outside knowledge.
Answer with JSON only: {"decision": "Y" or "T" or "R", "quote": "..."}
- Y: the record meets all inclusion criteria.
- T: the record clearly fails at least one inclusion criterion.
- R: the abstract is not enough to decide.
- quote: copy a short phrase of at most 8 words from the abstract that supports your decision. If there is no supporting phrase, use an empty string."""

USER_TEMPLATE = "Inclusion criteria:\n{criteria}\n\nTitle: {title}\nYear: {year}\nAbstract: {abstract}"

DEFAULT_KRITERIA = """# Kriteria inklusi (contoh; jalankan menu Kriteria sebelum screening)
- Main topic (REQUIRED): (belum diisi)
- Study types accepted: any original study
"""

NON_ARTIKEL = re.compile(r"\b(erratum|corrigendum|retraction|retracted|correction|isbn|springerreference|encyclopedia|book review|dataset)\b", re.I)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost tidak lewat proxy
_LOCK = threading.Lock()
MENU = [
    ("kriteria", "Kriteria", "Topik wajib, jenis studi, review, bahasa, tahun, dan artikel tanpa abstrak. Akibatnya langsung dihitung."),
    ("jalankan", "Jalankan screening", "Aturan otomatis, lalu AI online, AI lokal, atau manual. Selalu melanjutkan yang tersisa."),
    ("tinjau", "Tinjau hasil", "Entri ragu, penilai kedua, publikasi ganda, ubah keputusan, dan diagram PRISMA."),
    ("lanjutan", "Lanjutan", "Kalibrasi, uji kecepatan, dan benchmark AI lokal."),
]
LANJUTAN = [
    ("kalibrasi-cepat", "Kalibrasi AI lokal", "Nilai sampel kecil dulu, lalu bandingkan dengan AI lokal. Wajib sebelum memakai AI lokal."),
    ("uji", "Uji kecepatan AI lokal", "Sepuluh entri. Hasilnya tidak disimpan."),
    ("benchmark", "Benchmark model AI lokal", "Bandingkan semua model yang terpasang."),
]
AKSI_CLI = ["kriteria", "jalankan", "tinjau", "aturan", "abstrak", "ai", "ai-online", "manual", "penilai2", "ganda", "ekspor", "prisma", "uji", "kalibrasi-cepat", "kalibrasi-cek", "benchmark"]


# ------------------------------------------------------------------ util
def _lit(project: Path) -> Path:
    return Path(project) / "02_LITERATURE_MAP"


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())


def _tahun(cfg: dict, kunci: str):
    v = cfg.get(kunci)
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def kriteria(ctx: Ctx, project: Path) -> str:
    p = Path(project) / "01_SCOPE" / KRITERIA_NAME
    if not p.exists():
        ctx.write_text(p, DEFAULT_KRITERIA, backup=False)
    return read_text_any(p) if p.exists() else DEFAULT_KRITERIA


def _baca_kr(project: Path):
    """Pilihan kriteria (KRITERIA.json). None bila belum ada."""
    from .kriteria import muat
    return muat(project)


def _sidik(project: Path) -> str:
    from .kriteria import sidik
    kr = _baca_kr(project)
    return sidik(kr) if kr else ""


def prompt_hash(criteria: str) -> str:
    return hashlib.sha256((SYSTEM_PROMPT + "\n" + criteria).encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------------ keputusan (append-only)
def muat_keputusan(project: Path) -> dict:
    return dict(K.terbaru(project))


def catat(ctx: Ctx, project: Path, entry: dict) -> None:
    if ctx.dry_run:
        return
    p = _lit(project) / LOG_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _entri(rid: str, d: str, tahap: str, alasan: str = "", kutipan: str = "", model: str = "", ph: str = "", detik=None,
           kode: str = "", kriteria: str = "") -> dict:
    e = {"record_id": rid, "keputusan": d, "tahap": tahap, "kode": kode, "alasan": alasan, "kutipan": kutipan,
         "model": model, "prompt_hash": ph, "kriteria": kriteria, "waktu": now_iso()}
    if detik is not None:
        e["detik"] = detik
    return e


def catat_banyak(ctx: Ctx, project: Path, entri: list) -> None:
    if ctx.dry_run or not entri:
        return
    p = _lit(project) / LOG_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, open(p, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entri))


# ------------------------------------------------------------------ tahap 1: aturan pasti
NAMA_KELOMPOK = {"sumber": "topik utama", "konsep": "intervensi atau konsep", "konteks": "konteks atau luaran"}


def _grup_tidak_cocok(kr, text: str, hanya=None):
    """Nama kelompok wajib yang istilahnya tidak ada di teks, atau None. Kriteria lama tanpa daftar 'wajib' memakai sumber dan konsep."""
    for kel in hanya or (kr or {}).get("wajib") or ("sumber", "konsep"):
        pola = [x.get("pola") for x in (kr or {}).get(kel, []) if x.get("pola")]
        if pola and not any(re.search(p, text, re.I) for p in pola):
            return NAMA_KELOMPOK[kel]
    return None


def aturan(cfg: dict, r: dict, kr=None, tanpa_abstrak=None):
    """(keputusan, kode, alasan). Keputusan None = perlu dinilai AI atau manual."""
    from .bahasa import NAMA, bahasa_artikel
    from .kriteria import adalah_review
    kr = kr or {}
    title, abstrak = r.get("title", "") or "", (r.get("abstract") or "").strip()
    y, tw = str(r.get("year", "") or "").strip(), kr.get("tahun") or {}
    y1 = _tahun(tw, "awal") if tw else _tahun(cfg, "screen_tahun_awal")
    y2 = _tahun(tw, "akhir") if tw else _tahun(cfg, "screen_tahun_akhir")
    if y.isdigit() and ((y1 and int(y) < y1) or (y2 and int(y) > y2)):
        return "T", "TAHUN", f"tahun {y} di luar rentang"
    if NON_ARTIKEL.search(title) or NON_ARTIKEL.search(r.get("doc_type", "") or ""):
        return "T", "DOKUMEN", "bukan artikel penelitian (erratum, buku, dataset, dan sejenisnya)"
    if kr.get("bahasa"):
        kode, yakin = bahasa_artikel(r)
        if kode and yakin and kode not in kr["bahasa"]:
            return "T", "BAHASA", f"bahasa {NAMA.get(kode, kode)} tidak termasuk kriteria"
    review = adalah_review(r) and kr.get("review", "ikut") != "ikut"
    if not abstrak:
        pilihan = tanpa_abstrak or kr.get("tanpa_abstrak") or cfg.get("tanpa_abstrak_default", "kirim_manual")
        if pilihan == "tolak_t":
            return "T", "TANPA_ABSTRAK", "tidak ada abstrak (pilihan Anda: tolak)"
        kel = _grup_tidak_cocok(kr, title, ("sumber",)) if pilihan == "judul" else None
        if kel:
            return "T", "ISTILAH", f"judul tidak memuat istilah {kel} dan tidak ada abstrak"
        if not review:
            return "R", "TANPA_ABSTRAK", "tidak ada abstrak; perlu ditinjau"
    else:
        kel = _grup_tidak_cocok(kr, f"{title} {abstrak}")
        if kel:
            return "T", "ISTILAH", f"tidak memuat istilah {kel}"
    if review:                                             # diperiksa terakhir: daftar latar belakang hanya berisi review yang relevan
        return "T", "REVIEW", "artikel review" + (" (disimpan untuk latar belakang)" if kr["review"] == "latar" else "")
    if (r.get("relevance") or "") == "rendah" and not any(kr.get(k) for k in NAMA_KELOMPOK):
        return "T", "RELEVANSI", "relevansi rendah (judul dan abstrak)"
    return None, "", ""


def aturan_pasti(cfg: dict, r: dict, kr=None, tanpa_abstrak=None):
    d, _, alasan = aturan(cfg, r, kr, tanpa_abstrak)
    return d, alasan


def jalankan_aturan(ctx: Ctx, project: Path, tulis: bool = True, tanpa_abstrak=None, ringkas: bool = True):
    """Terapkan aturan pada entri yang belum diputuskan. Mengembalikan entri yang masih perlu dinilai."""
    from collections import Counter
    from .prisma import ALASAN
    keps, kr = muat_keputusan(project), _baca_kr(project)
    sidik, sisa, hitung, baru = _sidik(project), [], Counter(), []
    for r in load_master(project):
        rid = r.get("record_id", "")
        if rid in keps:
            continue
        d, kode, alasan = aturan(ctx.config, r, kr, tanpa_abstrak)
        if d is None:
            sisa.append(r)
            continue
        hitung[(d, kode)] += 1
        baru.append(_entri(rid, d, "aturan", alasan, kode=kode, kriteria=sidik))
    if tulis and baru:
        catat_banyak(ctx, project, baru)
    n_t, n_r = (sum(n for (d, _), n in hitung.items() if d == x) for x in "TR")
    if ringkas:
        ctx.say(ui.info(f"Aturan otomatis: {n_t} ditolak, {n_r} disimpan untuk ditinjau (R), {len(sisa)} lanjut dinilai."))
        for (d, kode), n in hitung.most_common():
            ctx.say(ui.redup(f"       {n:>6}  {'R' if d == 'R' else 'T'}  {ALASAN[kode][0]}"))
        if not kr:
            ctx.say(ui.peringatan("Kriteria belum dibuat. Tanpa kriteria, hampir semua entri lolos. Pilih menu Kriteria dulu."))
    if tulis and baru:
        proses.catat(ctx, project, "Screening", "Aturan otomatis", f"{n_t} ditolak, {n_r} ragu, {len(sisa)} lanjut dinilai")
    return sisa


def cari_abstrak(ctx: Ctx, project: Path, rows: list) -> int:
    """Cari abstrak yang kosong di OpenAlex, 50 DOI per permintaan. Hanya DOI yang dikirim. Abstrak yang ditemukan disimpan di master."""
    from . import search as S
    perlu = {r["doi"]: r["record_id"] for r in rows if r.get("doi") and not (r.get("abstract") or "").strip()}
    dois, isi, mulai = list(perlu), {}, time.monotonic()
    S._TL.source = "OpenAlex"
    for i in range(0, len(dois), 50):
        params = {"filter": "doi:" + "|".join(d for d in dois[i:i + 50] if not re.search(r"[|,\s]", d)), "per-page": 50, "select": "doi,abstract_inverted_index"}
        if ctx.contact_email():
            params["mailto"] = ctx.contact_email()
        status, _, body, _, _ = S._get(ctx, "https://api.openalex.org/works", params)
        if status == 200:
            try:
                for w in json.loads(body.decode("utf-8", "ignore")).get("results", []):
                    teks = S._oa_abstract(w.get("abstract_inverted_index"))
                    if teks:
                        isi[perlu.get(S.norm_doi(w.get("doi") or ""), "")] = teks
            except (ValueError, AttributeError):
                pass
        progress(ctx, min(i + 50, len(dois)), len(dois), "mencari abstrak", mulai)
    isi.pop("", None)
    if isi and not ctx.dry_run:
        master = load_master(project)
        for r in master:
            r["abstract"] = isi.get(r["record_id"], r["abstract"])
        S.save_master(ctx, project, master)
    proses.catat(ctx, project, "Screening", "Abstrak kosong dicari di OpenAlex", f"{len(isi)} dari {len(perlu)} ditemukan")
    return len(isi)


# ------------------------------------------------------------------ tahap 2: Ollama (model lokal dari konfigurasi)
def daftar_model_terpasang(cfg: dict) -> list:
    """Semua model yang terpasang di Ollama (dari /api/tags). Kosong jika Ollama tidak merespons."""
    try:
        data = _ollama_get(cfg, "/api/tags")
    except WorkbenchError:
        return []
    return sorted(m.get("name", "") for m in data.get("models", []) if m.get("name"))


def pilih_model_lokal(ctx: Ctx, bawaan: str) -> str:
    """Menampilkan semua model terpasang dan meminta pilihan. Enter = model bawaan dari konfigurasi."""
    terpasang = daftar_model_terpasang(ctx.config)
    if not terpasang:
        ctx.say(ui.peringatan(f"Daftar model tidak bisa dibaca dari Ollama. Dipakai model bawaan: {bawaan}."))
        return bawaan
    ctx.say(ui.bagian("Model AI lokal yang terpasang"))
    baris = [(str(i), m + ("   <- bawaan" if m == bawaan else "")) for i, m in enumerate(terpasang, 1)]
    ctx.say("\n".join(ui.menu(baris + [("0", "Batal")])))
    t = ctx.ask(f"Pilih nomor atau nama model (Enter = {bawaan}): ").strip()
    if t == "0":
        raise WorkbenchError("Dibatalkan. Tidak ada yang dijalankan.")
    if not t:
        return bawaan
    if t.isdigit() and 1 <= int(t) <= len(terpasang):
        return terpasang[int(t) - 1]
    if t in terpasang:
        return t
    ctx.say(ui.peringatan(f"'{t}' tidak terpasang. Dipakai model bawaan: {bawaan}."))
    return bawaan


def _ollama_get(cfg: dict, path: str, timeout: float = 10):
    host = str(cfg["ollama_host"]).rstrip("/")
    try:
        with _OPENER.open(urllib.request.Request(host + path), timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise WorkbenchError(f"Ollama tidak merespons di {host} ({e}). Buka aplikasi Ollama, lalu coba lagi.")


def cek_model(cfg: dict) -> None:
    tags = _ollama_get(cfg, "/api/tags")
    nama = {m.get("name", "") for m in tags.get("models", [])}
    model = str(cfg["ollama_model"])
    if model not in nama and (model + ":latest") not in nama:
        raise WorkbenchError(f"Model {model} belum ada di Ollama. Jalankan di cmd: ollama pull {model}")


SCHEMA = {"type": "object", "properties": {"decision": {"type": "string", "enum": ["Y", "T", "R"]},
                                           "quote": {"type": "string"}}, "required": ["decision", "quote"]}


def _ollama_chat(cfg: dict, user: str) -> dict:
    host = str(cfg["ollama_host"]).rstrip("/")
    body = {"model": cfg["ollama_model"], "stream": False, "format": SCHEMA,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "options": {"temperature": 0, "num_predict": int(cfg["ollama_num_predict"]),
                        "num_ctx": int(cfg["ollama_num_ctx"]), "num_thread": int(cfg["ollama_num_thread"])},
            "keep_alive": cfg["ollama_keep_alive"]}
    data = json.dumps(body).encode("utf-8")
    last = None
    for _ in range(1 + int(cfg["ollama_retries"])):
        req = urllib.request.Request(host + "/api/chat", data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with _OPENER.open(req, timeout=float(cfg["ollama_timeout_s"])) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = e
            time.sleep(3)
    raise WorkbenchError(f"Permintaan ke Ollama gagal setelah percobaan ulang ({last}).")


def _kutipan_cocok(q: str, abstrak: str) -> bool:
    """Kutipan dianggap cocok bila persis ada, atau minimal 80% katanya ada di abstrak (untuk kutipan >= 3 kata)."""
    qn = _norm(q)
    if not qn:
        return False
    an = _norm(abstrak)
    if qn in an:
        return True
    kata = qn.split()
    if len(kata) < 3:
        return False
    himpunan = set(an.split())
    return sum(1 for t in kata if t in himpunan) / len(kata) >= 0.8


def ai_nilai(cfg: dict, criteria: str, r: dict) -> dict:
    abstrak = (r.get("abstract") or "").strip()
    maks = int(cfg["screen_abstrak_maks_karakter"])
    potong = abstrak[:maks] + (" ..." if len(abstrak) > maks else "")
    user = USER_TEMPLATE.format(criteria=criteria.strip(), title=r.get("title", ""), year=r.get("year", ""), abstract=potong)
    t0 = time.perf_counter()
    res = _ollama_chat(cfg, user)
    detik = round(time.perf_counter() - t0, 2)
    content = (res.get("message") or {}).get("content", "")
    alasan = ""
    try:
        j = json.loads(content)
        d = str(j.get("decision", "")).strip().upper()
        q = str(j.get("quote", "") or "").strip()
    except (ValueError, AttributeError):
        d, q = "R", ""
        alasan = ("jawaban terpotong (batas token keluar, ollama_num_predict)" if res.get("done_reason") == "length"
                  else "format jawaban model tidak valid")
    if d not in ("Y", "T", "R"):
        d, alasan = "R", alasan or "keputusan tidak dikenali"
    cocok = _kutipan_cocok(q, abstrak) if (q and abstrak) else False
    if d == "T" and not cocok:
        d, alasan = "R", "kutipan tidak cocok dengan abstrak; dialihkan ke manual"
    elif d == "Y" and not cocok:
        alasan = "kutipan tidak cocok dengan abstrak; periksa manual"
    return {"keputusan": d, "kutipan": q, "alasan": alasan, "detik": detik, "kutipan_cocok": cocok,
            "token_masuk": res.get("prompt_eval_count", 0), "token_keluar": res.get("eval_count", 0)}


def _jalan_paralel(cfg: dict, criteria: str, daftar: list, workers: int, on_hasil):
    """Jalankan AI untuk daftar entri. Hasil diteruskan ke on_hasil(r, hasil) saat selesai."""
    def kerja(r):
        return r, ai_nilai(cfg, criteria, r)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(kerja, r) for r in daftar]
        try:
            for fut in as_completed(futs):
                r, hasil = fut.result()
                on_hasil(r, hasil)
        except (WorkbenchError, KeyboardInterrupt):
            ex.shutdown(wait=False, cancel_futures=True)
            raise


def kalibrasi_lulus(project: Path) -> bool:
    p = _lit(project) / KALIB_HASIL
    return p.exists() and "STATUS: LULUS" in read_text_any(p)


def jalankan_ai(ctx: Ctx, project: Path, workers: int = 0, paksa: bool = False, batas: int = 0) -> None:
    cfg = dict(ctx.config)
    if not paksa and not kalibrasi_lulus(project):
        raise WorkbenchError("AI lokal belum lulus kalibrasi. Jalankan menu Lanjutan > Kalibrasi, atau pakai AI online yang tidak memerlukan kalibrasi.")
    if not ctx.dry_run:
        cfg["ollama_model"] = pilih_model_lokal(ctx, ctx.config["ollama_model"])
    sisa = jalankan_aturan(ctx, project, tulis=not ctx.dry_run, ringkas=False)
    if batas:
        sisa = sisa[:batas]
    crit = kriteria(ctx, project)
    ph = prompt_hash(crit)
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] {len(sisa)} entri akan dinilai AI ({cfg['ollama_model']}, {workers or cfg['ollama_paralel']} pekerja).")
        return
    if not sisa:
        ctx.say("Tidak ada entri yang perlu AI.")
        return
    cek_model(cfg)
    w = workers or int(cfg["ollama_paralel"])
    mulai = time.monotonic()
    cnt = {"Y": 0, "T": 0, "R": 0}
    selesai, sidik = [0], _sidik(project)

    def simpan(r, h):
        cnt[h["keputusan"]] += 1
        catat(ctx, project, _entri(r.get("record_id", ""), h["keputusan"], "ai_qwen", h["alasan"], h["kutipan"],
                                   cfg["ollama_model"], ph, h["detik"], kriteria=sidik))
        selesai[0] += 1
        progress(ctx, selesai[0], len(sisa), f"AI {cfg['ollama_model']} | Y={cnt['Y']} T={cnt['T']} R={cnt['R']}", mulai)
        ctx.log("screen_ai", record_id=r.get("record_id", ""), keputusan=h["keputusan"], detik=h["detik"], cocok=h["kutipan_cocok"])

    try:
        _jalan_paralel(cfg, crit, sisa, w, simpan)
    except KeyboardInterrupt:
        ctx.say("\n" + ui.info(f"Dihentikan. {selesai[0]} keputusan sudah tersimpan; sisanya bisa dilanjutkan."))
    ctx.say(f"AI selesai: Y={cnt['Y']}, T={cnt['T']}, R={cnt['R']}. Waktu {(time.monotonic()-mulai)/60:.1f} menit.")


def _tulis_config(ctx: Ctx, updates: dict) -> None:
    from .lokasi import simpan_lokal
    simpan_lokal(ctx, **updates)


def uji_kecepatan(ctx: Ctx, project: Path, n: int = 10) -> None:
    cfg = dict(ctx.config)
    if not ctx.dry_run:
        cfg["ollama_model"] = pilih_model_lokal(ctx, ctx.config["ollama_model"])
    crit = kriteria(ctx, project)
    keps = muat_keputusan(project)
    kr = _baca_kr(project)
    pool = []
    for r in load_master(project):
        if r.get("record_id", "") in keps:
            continue
        d, _ = aturan_pasti(cfg, r, kr)
        if d is None:
            pool.append(r)
    contoh = pool[:n]
    if ctx.dry_run or not contoh:
        ctx.say(f"[DRY-RUN] uji akan memakai {len(contoh)} entri; tidak ada yang disimpan.")
        return
    cek_model(cfg)
    total_thread = int(cfg.get("cpu_thread_total", 6))
    ctx.say("Catatan: mengganti jumlah thread memuat ulang model, jadi setiap kombinasi diberi pemanasan dulu (tidak dihitung).")
    hasil_uji = []
    for w in (1, 2, 3, 4):
        t = max(1, total_thread // w)
        cfg_w = dict(cfg, ollama_num_thread=t)
        ai_nilai(cfg_w, crit, contoh[0])  # pemanasan: muat ulang model, tidak dihitung
        hasil_w = []
        mulai = time.monotonic()
        label = f"pekerja={w} thread={t}"
        _jalan_paralel(cfg_w, crit, contoh, w, lambda r, h: (hasil_w.append(h), progress(ctx, len(hasil_w), len(contoh), label, mulai)))
        total = time.monotonic() - mulai
        hasil_uji.append((total, w, t))
        ctx.say(f"Pekerja={w}, thread={t}: {len(contoh)} entri dalam {total:.1f} detik ({total/len(contoh):.1f} detik/entri, "
                f"{len(contoh)/total*60:.1f} entri/menit)")
    _, bw, bt = min(hasil_uji)
    ctx.say(f"\nTercepat: pekerja={bw}, thread={bt}.")
    jawab = ctx.ask(f"Tulis ollama_paralel={bw} dan ollama_num_thread={bt} ke config? [y/n] (Enter = n): ").strip().lower()
    if jawab == "y":
        _tulis_config(ctx, {"ollama_paralel": bw, "ollama_num_thread": bt})
        ctx.say("Config diperbarui (salinan lama disimpan sebagai cadangan).")
    else:
        ctx.say("Config tidak diubah.")
    ctx.say("Catatan: jika pekerja lebih banyak dari OLLAMA_NUM_PARALLEL di server Ollama, permintaan akan antre.")


# ------------------------------------------------------------------ kalibrasi cepat
def _sampel_kalibrasi(ctx: Ctx, project: Path, n_ai: int, n_aturan: int):
    cfg = ctx.config
    keps = muat_keputusan(project)
    kr = _baca_kr(project)
    pool_ai, pool_t = [], []
    for r in load_master(project):
        if r.get("record_id", "") in keps:
            continue
        d, _ = aturan_pasti(cfg, r, kr)
        if d is None:
            pool_ai.append(r)
        elif d == "T":
            pool_t.append(r)
    rng = random.Random(ctx.run_id)
    sampel = [("ai_pool", r) for r in rng.sample(pool_ai, min(n_ai, len(pool_ai)))]
    sampel += [("aturan_T", r) for r in rng.sample(pool_t, min(n_aturan, len(pool_t)))]
    return sampel


def _pilih_referensi(ctx: Ctx) -> str:
    if ctx.dry_run:
        return "manual"
    ctx.say("\nReferensi pembanding untuk kalibrasi (pilih satu):\n"
            "  1) manual di CMD\n"
            "  2) AI online (prompt disalin otomatis, jawaban dibaca otomatis)")
    ans = ctx.ask("Pilih [1/2] (Enter = 1): ").strip()
    return "ai_online" if ans == "2" else "manual"


def _kalibrasi_manual(ctx: Ctx, sampel) -> dict:
    ctx.say(ui.info(f"Nilai {len(sampel)} entri.  y = ikut, t = tidak, r = ragu, q = batal."))
    manual: dict = {}
    for i, (asal, r) in enumerate(sampel, 1):
        ctx.say(ui.entri(i, len(sampel), r.get("title", ""), str(r.get("year", "")), r.get("abstract") or "(tanpa abstrak)", 900))
        while True:
            ans = ctx.ask("Keputusan [y/t/r/q]: ").strip().lower()
            if ans == "q":
                raise WorkbenchError("Kalibrasi dibatalkan. Tidak ada yang disimpan.")
            if ans in ("y", "t", "r"):
                manual[r.get("record_id", "")] = ans.upper()
                break
            ctx.say("Ketik y, t, r, atau q.")
    return manual


def _kalibrasi_ai_online(ctx: Ctx, project: Path, sampel, crit: str) -> dict:
    """AI online menilai sampel lewat clipboard, paket, atau folder. Jawabannya menjadi pembanding."""
    from .saring_online import nilai
    hasil: dict = {}
    nilai(ctx, project, [r for _, r in sampel], crit, lambda h: hasil.update({k: v["d"] for k, v in h.items()}), "kalibrasi")
    if not hasil:
        raise WorkbenchError("Kalibrasi dibatalkan. Tidak ada yang disimpan.")
    return hasil


def _baca_jawaban_ai(p: Path, ids) -> tuple:
    """Membaca baris 'ID,y|t|r' (dipakai benchmark). Mengembalikan (dict keputusan, daftar ID yang belum dijawab)."""
    from .saring_online import baca_baris
    hasil = {k: v["d"] for k, v in baca_baris(read_text_any(p), [{"record_id": i} for i in ids]).items()}
    return hasil, [i for i in ids if i not in hasil]


def _label_terakhir(project: Path):
    p = _lit(project) / SAMPEL_NAME
    if not p.exists():
        return None
    _, rows = read_csv_rows(p)
    rows = [r for r in rows if (r.get("manual_keputusan") or "").strip().upper() in ("Y", "T", "R")]
    return rows or None


def kalibrasi_cepat(ctx: Ctx, project: Path, n_ai: int = 0, n_aturan: int = 0) -> bool:
    cfg = ctx.config
    n_ai = n_ai or int(cfg["kalibrasi_n_ai"])
    n_aturan = n_aturan or int(cfg["kalibrasi_n_aturan_t"])
    terakhir = _label_terakhir(project)
    pakai_ulang = False
    if terakhir and not ctx.dry_run:
        ctx.say(f"Ada sampel dan label terakhir: {len(terakhir)} entri.")
        ans = ctx.ask("Pakai ulang sampel dan label itu (untuk membandingkan model)? [y/n] (Enter = n): ").strip().lower()
        pakai_ulang = ans == "y"
    if pakai_ulang:
        master = {r.get("record_id", ""): r for r in load_master(project)}
        sampel = [(row.get("asal", ""), master[row["record_id"]]) for row in terakhir if row.get("record_id") in master]
        manual = {row["record_id"]: row["manual_keputusan"].strip().upper() for row in terakhir if row.get("record_id") in master}
        rp = _lit(project) / REFERENSI_NAME
        ref = read_text_any(rp).strip() if rp.exists() else "tidak tercatat"
        ctx.say(f"Memakai {len(sampel)} entri yang sama (referensi: {ref}). Penilaian manual tidak diulang.")
    else:
        sampel = _sampel_kalibrasi(ctx, project, n_ai, n_aturan)
        if ctx.dry_run or not sampel:
            ctx.say(f"[DRY-RUN] sampel kalibrasi: {len(sampel)} entri. Tidak ada file yang ditulis." if sampel else "Tidak ada kandidat untuk kalibrasi.")
            return False
        crit = kriteria(ctx, project)
        ref = _pilih_referensi(ctx)
        if ref == "ai_online":
            manual = _kalibrasi_ai_online(ctx, project, sampel, crit)
            sampel = [x for x in sampel if x[1].get("record_id") in manual]
        else:
            manual = _kalibrasi_manual(ctx, sampel)
        _lit(project).mkdir(parents=True, exist_ok=True)
        ctx.write_text(_lit(project) / REFERENSI_NAME, ref + "\n", backup=False)
    # Langkah 2: AI lokal menilai sampel yang sama, hanya setelah pengguna memilih model dan menyetujui
    cfg = dict(cfg)
    cfg["ollama_model"] = pilih_model_lokal(ctx, cfg["ollama_model"])
    ctx.say(f"\nAI lokal yang akan menilai {len(sampel)} entri: {cfg['ollama_model']}.")
    if ctx.ask("Jalankan AI lokal ini sekarang? [y/n] (Enter = y): ").strip().lower() == "n":
        ctx.write_csv(_lit(project) / SAMPEL_NAME, SAMPEL_HEADER,
                      [{"asal": asal, "record_id": r.get("record_id", ""), "title": r.get("title", ""), "year": r.get("year", ""),
                        "abstract": (r.get("abstract") or "")[:700], "ai_keputusan": "", "ai_kutipan": "",
                        "manual_keputusan": manual.get(r.get("record_id", ""), "")} for asal, r in sampel])
        ctx.say(ui.info("AI lokal dilewati. Label manual sudah disimpan; jalankan lagi lewat 'Pakai ulang sampel'."))
        return False
    cek_model(cfg)
    crit = kriteria(ctx, project)
    hasil_map: dict = {}
    mulai = time.monotonic()
    ctx.say("\nAI menilai sampel yang sama.")
    _jalan_paralel(cfg, crit, [r for _, r in sampel], int(cfg["ollama_paralel"]),
                   lambda r, h: (hasil_map.__setitem__(r.get("record_id", ""), h),
                                 progress(ctx, len(hasil_map), len(sampel), f"AI {cfg['ollama_model']}", mulai)))
    # Langkah 3: tulis berkas dan hitung
    rows = []
    for asal, r in sampel:
        rid = r.get("record_id", "")
        h = hasil_map.get(rid, {"keputusan": "", "kutipan": ""})
        rows.append({"asal": asal, "record_id": rid, "title": r.get("title", ""), "year": r.get("year", ""),
                     "abstract": (r.get("abstract") or "")[:700], "ai_keputusan": h["keputusan"], "ai_kutipan": h["kutipan"],
                     "manual_keputusan": manual.get(rid, "")})
    ctx.write_csv(_lit(project) / SAMPEL_NAME, SAMPEL_HEADER, rows)
    ctx.say("\nHasil kalibrasi.")
    return kalibrasi_cek(ctx, project, referensi=ref)


def kalibrasi_cek(ctx: Ctx, project: Path, referensi: str | None = None) -> bool:
    cfg = ctx.config
    if referensi is None:
        rp = _lit(project) / REFERENSI_NAME
        referensi = read_text_any(rp).strip() if rp.exists() else "tidak tercatat"
    p = _lit(project) / SAMPEL_NAME
    if not p.exists():
        raise WorkbenchError("Sampel belum ada. Jalankan 'kalibrasi-cepat' dulu.")
    _, rows = read_csv_rows(p)
    diisi = [r for r in rows if (r.get("manual_keputusan") or "").strip().upper() in ("Y", "T", "R")]
    if not diisi:
        raise WorkbenchError("Kolom manual_keputusan masih kosong. Jalankan 'kalibrasi-cepat' atau isi kolom itu.")
    sepakat = sum(1 for r in diisi if r["ai_keputusan"] == r["manual_keputusan"].strip().upper())
    kesepakatan = sepakat / len(diisi)
    terlewat_ai = sum(1 for r in diisi if r["asal"] == "ai_pool" and r["ai_keputusan"] == "T" and r["manual_keputusan"].strip().upper() == "Y")
    terlewat_aturan = sum(1 for r in diisi if r["asal"] == "aturan_T" and r["manual_keputusan"].strip().upper() == "Y")
    terlewat = terlewat_ai + terlewat_aturan
    identik = len(diisi) >= 20 and sepakat == len(diisi)
    tegas = [r for r in diisi if r["ai_keputusan"] in ("Y", "T") and r["manual_keputusan"].strip().upper() in ("Y", "T")]
    cocok_tegas = sum(1 for r in tegas if r["ai_keputusan"] == r["manual_keputusan"].strip().upper()) / len(tegas) if tegas else 0.0
    batas = float(cfg["kalibrasi_min_kesepakatan"])
    lulus = (not identik) and terlewat <= int(cfg["kalibrasi_maks_terlewat"]) and cocok_tegas >= batas
    ai_r = sum(1 for r in diisi if r["ai_keputusan"] == "R")
    if identik:
        status = "TIDAK SAH"
        catatan = "Kolom manual identik dengan AI pada semua entri. Kemungkinan tersalin dari kolom AI. Ulangi penilaian manual."
    else:
        status = "LULUS" if lulus else "BELUM LULUS"
        catatan = ""
    teks = (f"Syarat LULUS: keputusan tegas (Y atau T) cocok minimal {batas*100:.0f}%, dan studi relevan yang terbuang paling banyak {int(cfg['kalibrasi_maks_terlewat'])}.\n"
            f"STATUS: {status}\nWaktu: {now_iso()}\nReferensi pembanding: {referensi}\nJumlah dinilai: {len(diisi)}\n"
            f"Kecocokan keputusan tegas: {cocok_tegas*100:.1f}% dari {len(tegas)} entri\n"
            f"Kesepakatan termasuk R: {kesepakatan*100:.1f}%\n"
            f"AI memberi R (ragu): {ai_r} dari {len(diisi)} ({ai_r*100/len(diisi):.1f}%). R dikirim ke manual, bukan dihitung salah.\n"
            f"Studi yang ternyata relevan (manual Y) tetapi dibuang AI (T): {terlewat_ai}\n"
            f"Studi yang ternyata relevan (manual Y) tetapi dibuang aturan pasti: {terlewat_aturan}\n"
            f"Batas toleransi terlewat: {int(cfg['kalibrasi_maks_terlewat'])}\n"
            + (f"Catatan: {catatan}\n" if catatan else ""))
    ctx.write_text(_lit(project) / KALIB_HASIL, teks)
    ctx.say(teks)
    if not lulus and not identik:
        ctx.say(ui.peringatan("Model ini belum bisa dipercaya untuk topik ini. Coba model lain, atau pakai AI online untuk screening."))
    proses.catat(ctx, project, "Screening", "Kalibrasi AI lokal", f"{status}; kecocokan tegas {cocok_tegas*100:.0f}%")
    return lulus


# ------------------------------------------------------------------ penilaian manual
KODE_MANUAL = ["TOPIK", "POPULASI", "INTERVENSI", "LUARAN", "DESAIN", "REVIEW", "DATA", "LAIN"]


def _salin(ctx: Ctx, r: dict, kriteria_: str) -> None:
    """Judul, abstrak, dan pertanyaannya langsung siap ditempel ke AI."""
    from .editor import salin_teks
    teks = (f"Apakah artikel ini memenuhi kriteria di bawah? Jawab ikut, tidak, atau ragu, beserta alasan singkat dan kutipannya.\n\n"
            f"Judul: {r.get('title', '')}\nTahun: {r.get('year', '')}\nDOI: {r.get('doi', '') or '-'}\nAbstrak: {r.get('abstract') or '(tidak ada)'}\n\nKRITERIA\n{kriteria_}")
    if salin_teks(teks):
        ctx.say(ui.redup("  Judul, abstrak, dan pertanyaannya sudah disalin. Tempel ke AI dengan Ctrl+V bila perlu pendapat."))


def _alasan(ctx: Ctx) -> tuple[str, str]:
    """(kode, alasan). Boleh nomor, tulisan sendiri, atau kosong."""
    from .prisma import ALASAN
    ctx.say("  Alasan: " + "  ".join(f"{i}={ALASAN[k][0]}" for i, k in enumerate(KODE_MANUAL, 1)))
    j = ctx.ask("Alasan (nomor atau tulis sendiri, Enter = tanpa alasan): ").strip()
    if j.isdigit() and 1 <= int(j) <= len(KODE_MANUAL):
        return KODE_MANUAL[int(j) - 1], ALASAN[KODE_MANUAL[int(j) - 1]][0].lower()
    return ("LAIN" if j else ""), j


def nilai_manual(ctx: Ctx, project: Path, rows: list, tahap: str = "manual", simpan=None, keps: dict | None = None) -> int:
    """Satu per satu dengan abstrak lengkap. Setiap jawaban langsung tersimpan. Mengembalikan jumlah yang dinilai."""
    crit, sidik, n = kriteria(ctx, project), _sidik(project), 0
    ctx.say(ui.tombol([("y", "ikut"), ("t", "tidak"), ("r", "ragu"), ("s", "lewati"), ("q", "berhenti, sisanya bisa dilanjutkan")]))
    for i, r in enumerate(rows, 1):
        lama = (keps or {}).get(r["record_id"], {})
        ctx.say(ui.entri(i, len(rows), r.get("title", ""), " | ".join(str(x) for x in (r.get("year"), r.get("journal"), r["record_id"]) if x), r.get("abstract") or "(tidak ada abstrak)"))
        if lama.get("alasan") or lama.get("kutipan"):
            ctx.say(ui.redup(f"  Catatan sebelumnya: {lama.get('alasan', '')} {lama.get('kutipan', '')}".rstrip()))
        _salin(ctx, r, crit)
        ans = ctx.ask("Keputusan [y/t/r/s/q]: ").strip().lower()
        if ans == "q":
            break
        if ans not in ("y", "t", "r"):
            continue
        kode, alasan = _alasan(ctx) if ans == "t" else ("", "")
        e = _entri(r["record_id"], ans.upper(), tahap, alasan, kode=kode, kriteria=sidik)
        (simpan or (lambda x: catat(ctx, project, x)))(e)
        n += 1
    ctx.say(ui.sukses(f"Tersimpan {n} keputusan. Sisa {len(rows) - n}."))
    return n


def tinjauan_manual(ctx: Ctx, project: Path) -> None:
    rows = kandidat(ctx, project)
    if not rows:
        ctx.say("Tidak ada entri yang menunggu tinjauan.")
        return
    nilai_manual(ctx, project, rows, keps=muat_keputusan(project))


def kandidat(ctx: Ctx, project: Path) -> list:
    """Yang masih harus dinilai: belum diputuskan, ditambah entri tanpa abstrak yang disimpan aturan sebagai R."""
    sisa = jalankan_aturan(ctx, project, tulis=not ctx.dry_run, ringkas=False)
    keps = muat_keputusan(project)
    r_aturan = [r for r in load_master(project) if keps.get(r["record_id"], {}).get("keputusan") == "R" and keps[r["record_id"]].get("tahap") == "aturan"]
    urut = {"tinggi": 0, "sedang": 1, "rendah": 2}
    return sorted(sisa, key=lambda r: urut.get(r.get("relevance", ""), 3)) + r_aturan


def nilai_ai_online(ctx: Ctx, project: Path, rows: list, tahap: str = "ai_online", label: str = "screening") -> int:
    from .prisma import ALASAN
    from .saring_online import nilai
    sidik = _sidik(project)

    def simpan(hasil: dict) -> None:
        catat_banyak(ctx, project, [_entri(rid, h["d"], tahap, ALASAN[h["kode"]][0].lower() if h["kode"] else "", h["kutipan"], "ai_online",
                                           kode=h["kode"], kriteria=sidik) for rid, h in hasil.items()])
    n = nilai(ctx, project, rows, kriteria(ctx, project), simpan, label)
    proses.catat(ctx, project, "Screening", f"AI online: {label}", f"{n} dari {len(rows)} dinilai")
    return n


# ------------------------------------------------------------------ alur utama
def _pilih(ctx: Ctx, judul: str, pilihan: list, bawaan: str = "1") -> str:
    """Pilihan bernomor dengan penjelasan. '0' = batal."""
    ctx.say(ui.bagian(judul))
    for i, (nama, ket) in enumerate(pilihan, 1):
        ctx.say(f"  {ui.warnai(f'[{i}]', 'bold', 'cyan')} {ui.warnai(nama, 'bold')}")
        for b in ui.bungkus(ket, "      ") if ket else []:
            ctx.say(ui.redup(b))
    ctx.say(f"  {ui.warnai('[0]', 'bold', 'cyan')} {ui.redup('Kembali')}")
    while True:
        j = ctx.ask(f"Pilih nomor (Enter = {bawaan}): ").strip() or bawaan
        if j.isdigit() and 0 <= int(j) <= len(pilihan):
            return j
        ctx.say(ui.peringatan("Ketik salah satu nomor di atas."))


def _tawarkan_nilai_ulang(ctx: Ctx, project: Path) -> bool:
    """Kriteria berubah setelah keputusan dibuat: tawarkan menilai ulang. False = pengguna membatalkan."""
    kr = _baca_kr(project)
    lama = K.basi(project, _sidik(project), (kr or {}).get("dibuat", "")) if kr else []
    if not lama:
        return True
    ctx.say(ui.peringatan(f"{len(lama)} keputusan otomatis dibuat dengan kriteria yang berbeda dari kriteria sekarang."))
    j = _pilih(ctx, "Apa yang dilakukan dengan keputusan lama itu?", [
        ("Nilai ulang dengan kriteria sekarang (disarankan)", "Keputusan otomatis lama tidak dipakai lagi, tetapi tetap ada di log. Keputusan yang Anda buat sendiri dipertahankan."),
        ("Pertahankan", "Hanya entri baru yang memakai kriteria sekarang. Hasilnya bisa tidak konsisten.")])
    if j == "1":
        catat(ctx, project, {"peristiwa": "nilai_ulang", "kriteria": _sidik(project), "jumlah": len(lama), "waktu": now_iso()})
        proses.catat(ctx, project, "Screening", "Nilai ulang karena kriteria berubah", f"{len(lama)} keputusan otomatis lama tidak dipakai")
    elif j == "2":
        proses.catat(ctx, project, "Screening", "Keputusan dari kriteria lama dipertahankan", f"{len(lama)} keputusan")
    return j != "0"


def alur(ctx: Ctx, project: Path) -> None:
    """Satu tombol untuk seluruh screening. Selalu melanjutkan yang tersisa."""
    if not load_master(project):
        raise WorkbenchError("Belum ada hasil pencarian. Jalankan menu Cari literatur dahulu.")
    if not _baca_kr(project):
        ctx.say(ui.info("Kriteria belum ada, jadi dibuat dulu."))
        from .kriteria import run
        run(ctx, project)
        if not _baca_kr(project):
            return
    if not _tawarkan_nilai_ulang(ctx, project):
        return
    jalankan_aturan(ctx, project, tulis=not ctx.dry_run)
    kosong = [r for r in kandidat(ctx, project) if not (r.get("abstract") or "").strip() and r.get("doi")]
    if kosong and ctx.ask(f"\n{len(kosong)} artikel tanpa abstrak punya DOI. Cari abstraknya di OpenAlex? [y/n] (Enter = y): ").strip().lower() != "n":
        n = cari_abstrak(ctx, project, kosong)
        ctx.say(ui.sukses(f"{n} abstrak ditemukan."))
        if n:                                              # nilai lagi dengan aturan, sekarang abstraknya ada
            punya = {r["record_id"]: r for r in load_master(project) if (r.get("abstract") or "").strip()}
            kr, sidik, baru = _baca_kr(project), _sidik(project), []
            for r in kosong:
                if r["record_id"] in punya:
                    d, kode, alasan = aturan(ctx.config, punya[r["record_id"]], kr)
                    baru.append(_entri(r["record_id"], d or "R", "aturan", alasan or "abstrak ditemukan; menunggu penilaian", kode=kode, kriteria=sidik))
            catat_banyak(ctx, project, baru)
    rows = kandidat(ctx, project)
    if rows:
        sudah = sum(1 for e in muat_keputusan(project).values() if e.get("tahap") not in ("aturan",))
        j = _pilih(ctx, f"{len(rows)} artikel menunggu penilaian judul dan abstrak" + (f" ({sudah} sudah dinilai)" if sudah else ""), [
            ("AI online (disarankan)", f"Sekitar {-(-len(rows) // 40)} kiriman berisi 40 artikel. Bisa ditempel satu per satu, dikirim sebagai paket berkas, atau lewat akses folder. Tidak perlu kalibrasi."),
            ("AI lokal (Ollama)", "Berjalan sendiri di komputer ini, tetapi lambat dan sering keliru pada model kecil. Harus lulus kalibrasi dulu."),
            ("Manual", "Baca satu per satu di sini, lengkap dengan abstraknya. Bisa berhenti kapan saja.")])
        if j == "1":
            nilai_ai_online(ctx, project, rows)
        elif j == "2":
            jalankan_ai(ctx, project)
        elif j == "3":
            nilai_manual(ctx, project, rows, keps=muat_keputusan(project))
        else:
            return
    ringkasan(ctx, project)
    ekspor(ctx, project)


def hitung(project: Path) -> dict:
    keps = muat_keputusan(project)
    h = {k: sum(1 for e in keps.values() if e["keputusan"] == k) for k in "YRT"}
    h["belum"] = sum(1 for r in load_master(project) if r["record_id"] not in keps)
    return h


def ringkasan(ctx: Ctx, project: Path) -> None:
    h = hitung(project)
    ctx.say(ui.bagian("Hasil screening"))
    ctx.say(f"  {ui.warnai(str(h['Y']), 'bold', 'hijau')} lolos   {ui.warnai(str(h['R']), 'bold', 'kuning')} ragu   {h['T']} ditolak   {h['belum']} belum dinilai")
    if h["R"]:
        ctx.say(ui.redup("  Entri ragu diselesaikan lewat menu Tinjau hasil. Tidak ada yang dibuang."))


# ------------------------------------------------------------------ tinjau hasil
def _rows(project: Path, ids) -> list:
    ids = set(ids)
    return [r for r in load_master(project) if r["record_id"] in ids]


def selesaikan_ragu(ctx: Ctx, project: Path) -> None:
    keps = muat_keputusan(project)
    rows = _rows(project, [k for k, e in keps.items() if e["keputusan"] == "R"])
    if not rows:
        ctx.say(ui.sukses("Tidak ada entri ragu."))
        return
    j = _pilih(ctx, f"{len(rows)} entri ragu", [("Baca sendiri", "Judul dan abstrak lengkap, satu per satu. Disarankan, karena AI sudah ragu."), ("AI online", "Sekaligus, dengan alasan dan kutipan.")])
    if j == "1":
        nilai_manual(ctx, project, rows, "konflik_selesai", keps=keps)
    elif j == "2":
        nilai_ai_online(ctx, project, rows, "gerbang_ai_online_r", "ragu")


def _baca_penilai2(project: Path) -> dict:
    p, out = _lit(project) / PENILAI2, {}
    for b in read_text_any(p).splitlines() if p.exists() else []:
        try:
            e = json.loads(b)
            out[e["record_id"]] = e
        except (ValueError, KeyError):
            continue
    return out


def kappa(pasangan: list) -> float:
    """Cohen's kappa untuk daftar (penilai 1, penilai 2)."""
    n = len(pasangan)
    if not n:
        return 0.0
    po = sum(a == b for a, b in pasangan) / n
    pe = sum((sum(a == k for a, _ in pasangan) / n) * (sum(b == k for _, b in pasangan) / n) for k in "YTR")
    return 1.0 if pe >= 1 else (po - pe) / (1 - pe)


def penilai_kedua(ctx: Ctx, project: Path) -> None:
    """Penilai kedua menilai tanpa melihat keputusan pertama. Perbedaan menjadi R dan diputuskan oleh Anda."""
    keps, dua, sidik = muat_keputusan(project), _baca_penilai2(project), _sidik(project)
    dinilai = [k for k, e in keps.items() if e.get("tahap") not in ("aturan", "duplikat", "konflik", "konflik_selesai", *K.TAHAP_PENUH)]
    rows = _rows(project, [k for k in dinilai if dua.get(k, {}).get("kriteria") != sidik or not dua.get(k)])
    ctx.say(ui.redup("  Tinjauan sistematis memerlukan dua penilai yang bekerja terpisah. Yang dinilai ulang hanya artikel yang sudah lolos aturan otomatis."))

    def simpan(entri: list) -> None:
        with open(_lit(project) / PENILAI2, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entri))
    if rows:
        j = _pilih(ctx, f"Penilai kedua: {len(rows)} artikel belum dinilai", [
            ("AI online", "Pakai percakapan baru, sebaiknya AI yang berbeda dari penilai pertama."), ("Manual", "Anda atau rekan, tanpa melihat keputusan pertama.")])
        if j == "0":
            return
        if j == "1":
            from .saring_online import nilai
            nilai(ctx, project, rows, kriteria(ctx, project), lambda h: simpan([_entri(k, v["d"], "penilai_2", "", v["kutipan"], "ai_online", kode=v["kode"], kriteria=sidik) for k, v in h.items()]), "penilai2")
        else:
            nilai_manual(ctx, project, rows, "penilai_2", simpan=lambda e: simpan([e]))
    dua = _baca_penilai2(project)
    pasang = [(keps[k]["keputusan"], dua[k]["keputusan"]) for k in dinilai if k in dua]
    if not pasang:
        return
    beda = [k for k in dinilai if k in dua and keps[k]["keputusan"] != dua[k]["keputusan"]]
    k_ = kappa(pasang)
    teks = (f"Waktu: {now_iso()}\nDinilai dua penilai: {len(pasang)}\nSepakat: {len(pasang) - len(beda)} ({(len(pasang) - len(beda)) * 100 / len(pasang):.1f}%)\n"
            f"Cohen's kappa: {k_:.2f}\nBerbeda dan diputuskan manusia: {len(beda)}\n")
    ctx.write_text(_lit(project) / SEPAKAT_NAME, teks)
    ctx.say(ui.bagian("Kesepakatan dua penilai"))
    ctx.say("\n".join("  " + b for b in teks.splitlines()[1:]))
    proses.catat(ctx, project, "Screening", "Penilai kedua", f"{len(pasang)} artikel, kappa {k_:.2f}, {len(beda)} berbeda")
    if beda:
        catat_banyak(ctx, project, [_entri(k, "R", "konflik", f"penilai 1: {keps[k]['keputusan']} {keps[k].get('alasan', '')}; penilai 2: {dua[k]['keputusan']} {dua[k].get('kode', '')}".strip(), dua[k].get("kutipan", ""), kriteria=sidik) for k in beda])
        ctx.say(ui.info(f"{len(beda)} artikel yang berbeda ditandai R. Selesaikan lewat Entri ragu."))


def cari_ganda(rows: list) -> list[list[dict]]:
    """Kelompok artikel dengan judul yang sama atau hampir sama, misalnya preprint dan versi terbitnya."""
    import difflib
    from .search import norm_title
    grup: list = []
    for r in rows:
        t = norm_title(r.get("title", ""))
        for g in grup:
            u = norm_title(g[0].get("title", ""))
            if t and u and (t == u or (min(len(t), len(u)) >= 40 and difflib.SequenceMatcher(None, t, u).ratio() >= 0.95)):
                g.append(r)
                break
        else:
            grup.append([r])
    return [g for g in grup if len(g) > 1]


def tinjau_ganda(ctx: Ctx, project: Path) -> None:
    grup = cari_ganda(_rows(project, [k for k, e in muat_keputusan(project).items() if e["keputusan"] == "Y"]))
    if not grup:
        ctx.say(ui.sukses("Tidak ada publikasi ganda di antara studi yang lolos."))
        return
    for i, g in enumerate(grup, 1):
        ctx.say(ui.entri(i, len(grup), g[0]["title"], "Pilih versi yang dipakai. Versi terbit biasanya lebih baik daripada preprint."))
        for n, r in enumerate(g, 1):
            ctx.say(f"  [{n}] {r['title'][:70]}\n      {r.get('year', '')} | {r.get('doc_type', '') or '-'} | {r.get('journal', '') or '-'} | {r.get('doi', '') or 'tanpa DOI'}")
        j = ctx.ask("Nomor yang dipakai (Enter = pakai semua, q = berhenti): ").strip().lower()
        if j == "q":
            return
        if j.isdigit() and 1 <= int(j) <= len(g):
            pakai = g[int(j) - 1]["record_id"]
            catat_banyak(ctx, project, [_entri(r["record_id"], "T", "duplikat", f"publikasi ganda dari {pakai}", kode="DUPLIKAT") for r in g if r["record_id"] != pakai])
            ctx.say(ui.sukses(f"{pakai} dipakai."))


def ubah_keputusan(ctx: Ctx, project: Path) -> None:
    """Ubah satu studi, termasuk mengeluarkannya setelah teks lengkap dibaca (masuk kotak terakhir PRISMA)."""
    from .berkas import cari_teks_file
    keps, master = muat_keputusan(project), load_master(project)
    while True:
        q = ctx.ask("\nID studi atau beberapa kata dari judulnya (Enter = selesai): ").strip()
        if not q:
            return
        kata = q.lower().split()
        cocok = [r for r in master if r["record_id"] == q.upper()] or sorted(
            (r for r in master if all(k in r["title"].lower() for k in kata)), key=lambda r: "YRT".find(keps.get(r["record_id"], {}).get("keputusan", "T")))[:15]
        if not cocok:
            ctx.say(ui.peringatan("Tidak ditemukan."))
            continue
        for i, r in enumerate(cocok, 1):
            e = keps.get(r["record_id"], {})
            ctx.say(f"  [{i:>2}] {e.get('keputusan', '-')}  {r['record_id']}  {r['title'][:ui.lebar() - 24]}")
        j = ctx.ask("Nomor (Enter = 1): ").strip() if len(cocok) > 1 else "1"
        r = cocok[int(j or 1) - 1] if (j or "1").isdigit() and 1 <= int(j or 1) <= len(cocok) else None
        if not r:
            continue
        ctx.say(ui.entri(1, 1, r["title"], f"{r.get('year', '')} | {r['record_id']} | sekarang: {keps.get(r['record_id'], {}).get('keputusan', 'belum')}", r.get("abstract") or "(tidak ada abstrak)", 900))
        ada_teks = bool(cari_teks_file(project, r["record_id"]))
        j = _pilih(ctx, "Jadikan", [("Ikut", ""), ("Keluarkan", "Sesudah teks lengkap dibaca: masuk kotak 'laporan dikeluarkan' di PRISMA." if ada_teks else "Dari judul dan abstrak."), ("Ragu", "")], "2")
        if j == "0":
            continue
        d, penuh = "YTR"[int(j) - 1], j == "2" and ada_teks
        kode, alasan = _alasan(ctx) if d == "T" else ("", "")
        catat(ctx, project, _entri(r["record_id"], d, "teks_lengkap" if penuh else "manual", alasan, kode=kode, kriteria=_sidik(project)))
        keps = muat_keputusan(project)
        ctx.say(ui.sukses(f"{r['record_id']} sekarang {d}."))


def tinjau(ctx: Ctx, project: Path) -> None:
    while True:
        h, dua = hitung(project), _baca_penilai2(project)
        ganda = len(cari_ganda(_rows(project, [k for k, e in muat_keputusan(project).items() if e["keputusan"] == "Y"])))
        ringkasan(ctx, project)
        j = _pilih(ctx, "Tinjau hasil", [
            (f"Entri ragu ({h['R']})", "Putuskan yang masih R, termasuk perbedaan antara dua penilai."),
            ("Penilai kedua" + (f" ({len(dua)} sudah dinilai)" if dua else ""), "Penilaian terpisah, kesepakatan, dan Cohen's kappa. Diperlukan untuk tinjauan sistematis."),
            (f"Publikasi ganda ({ganda})", "Artikel yang sama terbit dua kali, misalnya preprint dan versi jurnalnya."),
            ("Ubah keputusan satu studi", "Termasuk mengeluarkan studi setelah teks lengkapnya dibaca."),
            ("Diagram PRISMA dan ekspor", "Diagram DOCX dan gambar dalam bahasa Indonesia dan Inggris, serta tabel hasil screening.")], "1" if h["R"] else "5")
        if j == "0":
            return
        [None, selesaikan_ragu, penilai_kedua, tinjau_ganda, ubah_keputusan, _prisma][int(j)](ctx, project)


def _prisma(ctx: Ctx, project: Path) -> None:
    from . import prisma
    from .editor import buka
    ekspor(ctx, project, diam=True)
    r = prisma.buat(project)
    d = r["data"]
    ctx.say(ui.sukses(f"PRISMA 2020: {d['teridentifikasi']} teridentifikasi, {d['disaring']} disaring, {d['dicari']} dicari, {d['diikutkan']} diikutkan."))
    if prisma.sementara(d):
        ctx.say(ui.peringatan(f"Masih SEMENTARA: {d['ragu'] + d['belum']} rekaman belum diputuskan."))
    if n := d["dikeluarkan_alasan"].get("TANPA_ALASAN", 0):
        ctx.say(ui.peringatan(f"{n} artikel dikeluarkan tanpa alasan tertulis. Peninjau jurnal akan menanyakannya; nilai ulang artikel itu lewat menu Screening supaya alasannya tercatat."))
    ctx.say(f"  Folder: {r['folder'].relative_to(project)}")
    buka(r["folder"])


# ------------------------------------------------------------------ ekspor
def ekspor(ctx: Ctx, project: Path, diam: bool = False) -> None:
    from . import prisma
    from .rob import tulis_csv
    keps, rows, latar = muat_keputusan(project), [], []
    for r in load_master(project):
        e = keps.get(r["record_id"], {})
        rows.append({"record_id": r["record_id"], "title": r["title"], "year": r["year"], "relevance": r.get("relevance", ""), "keputusan": e.get("keputusan", "belum"),
                     **{k: e.get(k, "") for k in ("tahap", "kode", "alasan", "kutipan", "model", "waktu")}})
        if e.get("kode") == "REVIEW" and e["keputusan"] == "T":
            latar.append({k: r.get(k, "") for k in ("record_id", "title", "year", "authors", "journal", "doi", "landing_url")})
    if ctx.dry_run:
        return
    f = tulis_csv(_lit(project) / HASIL_NAME, HASIL_HEADER, rows)
    if latar:
        tulis_csv(_lit(project) / LATAR_NAME, ["record_id", "title", "year", "authors", "journal", "doi", "landing_url"], latar)
    prisma.perbarui(ctx, project)
    if not diam:
        ctx.say(ui.info(f"Tabel hasil: 02_LITERATURE_MAP\\{f.name}. Diagram: {prisma.FOLDER}." + (f" {len(latar)} review ada di {LATAR_NAME}." if latar else "")))


# ------------------------------------------------------------------ menu dan perintah
def menu(ctx: Ctx, project: Path) -> int:
    while True:
        h = hitung(project)
        ctx.say(ui.judul("Screening judul dan abstrak"))
        ctx.say(ui.redup(f"  {h['Y']} lolos, {h['R']} ragu, {h['T']} ditolak, {h['belum']} belum dinilai"))
        ctx.say("")
        ctx.say("\n".join(ui.menu([(str(i), n, k) for i, (_, n, k) in enumerate(MENU, 1)] + [("0", "Kembali", "")], 1)))
        bawaan = "1" if not _baca_kr(project) else "2" if h["belum"] else "3"
        j = ctx.ask(f"\nPilih nomor (Enter = {bawaan}): ").strip() or bawaan
        if j == "0":
            return 0
        if not j.isdigit() or int(j) > len(MENU):
            ctx.say(ui.peringatan("Ketik salah satu nomor di atas."))
            continue
        try:
            aksi = MENU[int(j) - 1][0]
            if aksi == "lanjutan":
                k = _pilih(ctx, "Lanjutan", [(n, t) for _, n, t in LANJUTAN])
                if k == "0":
                    continue
                aksi = LANJUTAN[int(k) - 1][0]
            jalankan(ctx, project, aksi)
        except WorkbenchError as e:
            ctx.say(ui.peringatan(str(e)))
        except KeyboardInterrupt:
            ctx.say("\n" + ui.info("Dihentikan. Yang sudah tersimpan tetap ada."))


def jalankan(ctx: Ctx, project: Path, aksi: str, workers: int = 0, paksa: bool = False, n: int = 0) -> int:
    if aksi == "kriteria":
        from .kriteria import run as wizard
        wizard(ctx, project)
    elif aksi == "jalankan":
        alur(ctx, project)
    elif aksi == "tinjau":
        tinjau(ctx, project)
    elif aksi == "aturan":
        jalankan_aturan(ctx, project, tulis=not ctx.dry_run)
    elif aksi == "abstrak":
        ctx.say(f"{cari_abstrak(ctx, project, load_master(project))} abstrak ditemukan.")
    elif aksi == "uji":
        uji_kecepatan(ctx, project, n or 10)
    elif aksi == "kalibrasi-cepat":
        kalibrasi_cepat(ctx, project, n_ai=n)
    elif aksi == "kalibrasi-cek":
        kalibrasi_cek(ctx, project)
    elif aksi == "ai":
        jalankan_ai(ctx, project, workers=workers, paksa=paksa)
    elif aksi == "ai-online":
        nilai_ai_online(ctx, project, kandidat(ctx, project))
    elif aksi == "manual":
        tinjauan_manual(ctx, project)
    elif aksi == "penilai2":
        penilai_kedua(ctx, project)
    elif aksi == "ganda":
        tinjau_ganda(ctx, project)
    elif aksi == "ekspor":
        ekspor(ctx, project)
    elif aksi == "prisma":
        _prisma(ctx, project)
    elif aksi == "benchmark":
        from . import benchmark as B
        B.run_menu(ctx, project)
    else:
        raise WorkbenchError(f"Aksi tidak dikenal: {aksi}")
    return 0
