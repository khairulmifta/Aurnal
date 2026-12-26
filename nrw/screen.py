# -*- coding: utf-8 -*-
"""Screening sebelum unduh.
Tahap: (1) aturan pasti tanpa AI, memakai istilah dari wizard kriteria; (2) AI lokal lewat Ollama (model diatur di konfigurasi: ollama_model);
(3) kalibrasi cepat: sampel acak dinilai manual di cmd lalu oleh AI, hasilnya dibandingkan otomatis;
(4) tinjauan manual; (5) ekspor. Hanya pustaka standar. Tidak ada pengiriman ke layanan online.
Keputusan disimpan append-only di SCREENING_LOG.jsonl (tidak pernah ditimpa); keputusan terakhir per record yang berlaku."""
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

from . import ui
from .common import Ctx, WorkbenchError, now_iso, progress, read_csv_rows, read_text_any
from .search import load_master

LOG_NAME = "SCREENING_LOG.jsonl"
HASIL_NAME = "SCREENING_HASIL.csv"
SAMPEL_NAME = "KALIBRASI_SAMPEL.csv"
REFERENSI_NAME = "KALIBRASI_REFERENSI.txt"
PROMPT_AI_NAME = "KALIBRASI_PROMPT_AI_ONLINE.txt"
SAMPEL_AI_NAME = "KALIBRASI_SAMPEL_AI_ONLINE.txt"
JAWAB_AI_NAME = "KALIBRASI_JAWABAN_AI_ONLINE.txt"
KALIB_HASIL = "KALIBRASI_HASIL.txt"
KRITERIA_NAME = "KRITERIA_INKLUSI.txt"
KRITERIA_JSON = "KRITERIA.json"
HASIL_HEADER = ["record_id", "title", "year", "relevance", "keputusan", "tahap", "alasan", "kutipan", "model", "waktu"]
SAMPEL_HEADER = ["asal", "record_id", "title", "year", "abstract", "ai_keputusan", "ai_kutipan", "manual_keputusan"]

SYSTEM_PROMPT = """You screen records for a narrative review.
Use only the title and abstract provided. Do not use outside knowledge.
Answer with JSON only: {"decision": "Y" or "T" or "R", "quote": "..."}
- Y: the record meets all inclusion criteria.
- T: the record clearly fails at least one inclusion criterion.
- R: the abstract is not enough to decide.
- quote: copy a short phrase of at most 8 words from the abstract that supports your decision. If there is no supporting phrase, use an empty string."""

USER_TEMPLATE = "Inclusion criteria:\n{criteria}\n\nTitle: {title}\nYear: {year}\nAbstract: {abstract}"

DEFAULT_KRITERIA = """# Kriteria inklusi (contoh; GANTI sesuai scope Anda sebelum screening)
- Topik: exosome, extracellular vesicle, atau secretome dari sel punca pulpa gigi atau sel punca turunan gigi lain.
- Relevansi: regenerasi jaringan periodontal, pulpa, atau jaringan gigi/mulut, atau mekanisme yang relevan dengannya.
- Jenis: studi primer (in vitro, hewan, klinis) atau review naratif/sistematik tentang topik ini.
- Eksklusi: topik lain, studi kanker saja, tulisan opini tanpa data (kecuali review).
"""

NON_ARTIKEL = re.compile(r"\b(erratum|corrigendum|retraction|retracted|correction|isbn|springerreference|encyclopedia|book review|dataset)\b", re.I)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost tidak lewat proxy
_LOCK = threading.Lock()
AKSI = [
    ("kriteria", "Wizard kriteria inklusi (pilihan dari judul dan abstrak hasil pencarian)"),
    ("aturan", "Terapkan aturan pasti (tanpa AI)"),
    ("uji", "Uji kecepatan AI lokal: 10 entri (pilih model), hasil TIDAK disimpan"),
    ("kalibrasi-cepat", "Kalibrasi cepat: nilai sampel acak (manual atau AI online), lalu AI lokal (pilih model, dengan persetujuan)"),
    ("kalibrasi-cek", "Cek ulang kalibrasi dari file KALIBRASI_SAMPEL.csv"),
    ("ai", "Jalankan AI lokal (pilih model terpasang) pada kandidat yang tersisa"),
    ("manual", "Tinjauan manual di cmd (y = ikut, t = tidak, r = ragu)"),
    ("ekspor", "Ekspor hasil screening ke SCREENING_HASIL.csv"),
    ("benchmark", "Benchmark model AI lokal (pilih dari semua model terpasang, riwayat, pembanding GPT-6)"),
]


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
    """Pilihan wizard (KRITERIA.json). None bila belum ada."""
    p = Path(project) / "01_SCOPE" / KRITERIA_JSON
    if not p.exists():
        return None
    try:
        return json.loads(read_text_any(p))
    except ValueError:
        return None


def prompt_hash(criteria: str) -> str:
    return hashlib.sha256((SYSTEM_PROMPT + "\n" + criteria).encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------------ keputusan (append-only)
def muat_keputusan(project: Path) -> dict:
    p = _lit(project) / LOG_NAME
    out: dict = {}
    if p.exists():
        for line in read_text_any(p).splitlines():
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            out[e.get("record_id", "")] = e
    return out


def catat(ctx: Ctx, project: Path, entry: dict) -> None:
    if ctx.dry_run:
        return
    p = _lit(project) / LOG_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _entri(rid: str, d: str, tahap: str, alasan: str = "", kutipan: str = "", model: str = "", ph: str = "", detik=None) -> dict:
    e = {"record_id": rid, "keputusan": d, "tahap": tahap, "alasan": alasan, "kutipan": kutipan,
         "model": model, "prompt_hash": ph, "waktu": now_iso()}
    if detik is not None:
        e["detik"] = detik
    return e


# ------------------------------------------------------------------ tahap 1: aturan pasti
def _grup_tidak_cocok(kr, text: str):
    """Istilah wajib dari wizard: sumber sel dan konsep. Mengembalikan nama kelompok yang tidak cocok, atau None."""
    if not kr:
        return None
    for kel in ("sumber", "konsep"):
        pola = [x.get("pola") for x in kr.get(kel, []) if x.get("pola")]
        if pola and not any(re.search(p, text, re.I) for p in pola):
            return kel
    return None


def aturan_pasti(cfg: dict, r: dict, kr=None, tanpa_abstrak=None):
    """Mengembalikan (keputusan, alasan) atau (None, '') bila entri perlu AI/manual.
    tanpa_abstrak: 'tolak_t' (default) atau 'kirim_manual' untuk entri yang tidak punya abstrak."""
    pilihan = tanpa_abstrak or cfg.get("tanpa_abstrak_default", "tolak_t")
    title = r.get("title", "") or ""
    abstrak = (r.get("abstract") or "").strip()
    y = str(r.get("year", "") or "").strip()
    tw = (kr or {}).get("tahun") or {}
    if tw:
        y1, y2 = _tahun(tw, "awal"), _tahun(tw, "akhir")
    else:
        y1, y2 = _tahun(cfg, "screen_tahun_awal"), _tahun(cfg, "screen_tahun_akhir")
    if y.isdigit():
        yi = int(y)
        if (y1 and yi < y1) or (y2 and yi > y2):
            return "T", f"tahun {yi} di luar rentang"
    if NON_ARTIKEL.search(title) or NON_ARTIKEL.search(r.get("doc_type", "") or ""):
        return "T", "bukan artikel primer/review (erratum, buku, dataset, dll.)"
    if not abstrak:
        kel = _grup_tidak_cocok(kr, title)
        if kel:
            return "T", f"judul tidak memuat istilah {kel} (wizard) dan tidak ada abstrak"
        if pilihan == "kirim_manual":
            return "R", "tidak ada abstrak; dikirim ke tinjauan manual (pilihan)"
        return "T", "tidak ada abstrak (pilihan: tolak)"
    kel = _grup_tidak_cocok(kr, f"{title} {abstrak}")
    if kel:
        return "T", f"tidak memuat istilah {kel} (wizard kriteria)"
    if (r.get("relevance") or "") == "rendah":
        return "T", "relevansi rendah (judul dan abstrak)"
    return None, ""


def _tanya_tanpa_abstrak(ctx: Ctx) -> str:
    """Tanya sekali per menjalankan aturan: entri tanpa abstrak ditolak T atau dikirim ke manual R."""
    dasar = ctx.config.get("tanpa_abstrak_default", "tolak_t")
    if ctx.dry_run:
        return dasar
    nomor_dasar = "1" if dasar == "tolak_t" else "2"
    ctx.say("\nEntri tanpa abstrak (hanya judul), pilih cara:\n"
            "  1) tolak T (langsung dibuang)\n"
            "  2) kirim ke tinjauan manual R")
    ans = ctx.ask(f"Pilih [1/2] (Enter = {nomor_dasar}): ").strip()
    if ans == "":
        return dasar
    if ans == "1":
        return "tolak_t"
    if ans == "2":
        return "kirim_manual"
    ctx.say("Pilihan tidak dikenal; memakai default.")
    return dasar


def jalankan_aturan(ctx: Ctx, project: Path, tulis: bool = True, tanpa_abstrak=None):
    """Terapkan aturan pasti pada entri yang belum punya keputusan. Mengembalikan daftar yang masih tersisa."""
    keps = muat_keputusan(project)
    kr = _baca_kr(project)
    pilihan = tanpa_abstrak or ctx.config.get("tanpa_abstrak_default", "tolak_t")
    sisa, n_t, n_r = [], 0, 0
    for r in load_master(project):
        rid = r.get("record_id", "")
        if rid in keps:
            continue
        d, alasan = aturan_pasti(ctx.config, r, kr, tanpa_abstrak=pilihan)
        if d is None:
            sisa.append(r)
            continue
        if d == "T":
            n_t += 1
        else:
            n_r += 1
        if tulis:
            catat(ctx, project, _entri(rid, d, "aturan", alasan))
    ctx.say(f"Aturan pasti (tanpa abstrak: {'tolak T' if pilihan == 'tolak_t' else 'kirim ke manual R'}): "
            f"{n_t} entri dibuang (T), {n_r} perlu manual (R), {len(sisa)} lanjut ke tahap AI/manual."
            + ("" if kr else "  [Belum ada KRITERIA.json: jalankan wizard dulu (aksi 1)]"))
    return sisa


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
    ctx.say("\n".join(ui.menu(baris)))
    t = ctx.ask(f"Pilih nomor atau nama model (Enter = {bawaan}): ").strip()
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
        except WorkbenchError:
            ex.shutdown(wait=False, cancel_futures=True)
            raise


def kalibrasi_lulus(project: Path) -> bool:
    p = _lit(project) / KALIB_HASIL
    return p.exists() and "STATUS: LULUS" in read_text_any(p)


def jalankan_ai(ctx: Ctx, project: Path, workers: int = 0, paksa: bool = False, batas: int = 0) -> None:
    cfg = ctx.config
    if not ctx.dry_run:
        cfg = dict(ctx.config)
        cfg["ollama_model"] = pilih_model_lokal(ctx, ctx.config["ollama_model"])
    if not paksa and not kalibrasi_lulus(project):
        raise WorkbenchError("Kalibrasi belum lulus. Jalankan 'kalibrasi-cepat' lalu 'kalibrasi-cek'. "
                             "Untuk melewati (tidak disarankan), jalankan dengan --paksa.")
    sisa = jalankan_aturan(ctx, project, tulis=not ctx.dry_run)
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
    selesai = [0]

    def simpan(r, h):
        cnt[h["keputusan"]] += 1
        catat(ctx, project, _entri(r.get("record_id", ""), h["keputusan"], "ai_qwen", h["alasan"], h["kutipan"],
                                   cfg["ollama_model"], ph, h["detik"]))
        selesai[0] += 1
        progress(ctx, selesai[0], len(sisa), f"AI {cfg['ollama_model']} | Y={cnt['Y']} T={cnt['T']} R={cnt['R']}", mulai)
        ctx.log("screen_ai", record_id=r.get("record_id", ""), keputusan=h["keputusan"], detik=h["detik"], cocok=h["kutipan_cocok"])

    _jalan_paralel(cfg, crit, sisa, w, simpan)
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
            "  2) AI-online (program membuat file prompt; Anda salin ke AI online)")
    ans = ctx.ask("Pilih [1/2] (Enter = 1): ").strip()
    return "ai_online" if ans == "2" else "manual"


def _kalibrasi_manual(ctx: Ctx, sampel) -> dict:
    ctx.say(f"Nilai {len(sampel)} entri secara manual.  y = ikut, t = tidak, r = ragu, q = batal.")
    manual: dict = {}
    for i, (asal, r) in enumerate(sampel, 1):
        ctx.say(f"\n[{i}/{len(sampel)}] {r.get('year','')} | {r.get('title','')}")
        ctx.say((r.get("abstract") or "(tanpa abstrak)")[:600])
        while True:
            ans = ctx.ask("Keputusan [y/t/r/q]: ").strip().lower()
            if ans == "q":
                raise WorkbenchError("Kalibrasi dibatalkan. Tidak ada yang disimpan.")
            if ans in ("y", "t", "r"):
                manual[r.get("record_id", "")] = {"y": "Y", "t": "T", "r": "R"}[ans]
                break
            ctx.say("Ketik y, t, r, atau q.")
    return manual


def _baca_jawaban_ai(p: Path, ids) -> tuple:
    """Membaca baris 'ID,y|t|r'. Mengembalikan (dict keputusan, daftar ID yang belum dijawab)."""
    manual: dict = {}
    for line in read_text_any(p).splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^\s*\[?([^,;\s\]]+)\]?\s*[,;\s]\s*([ytrYTR])\b", s)
        if m and m.group(1) in ids:
            manual[m.group(1)] = {"y": "Y", "t": "T", "r": "R"}[m.group(2).lower()]
    return manual, [i for i in ids if i not in manual]


def _kalibrasi_ai_online(ctx: Ctx, project: Path, sampel, crit: str, nama=None) -> dict:
    """Berkas prompt/sampel/jawaban untuk AI online yang Anda tempel sendiri. nama = (prompt, sampel, jawaban)."""
    folder = _lit(project)
    folder.mkdir(parents=True, exist_ok=True)
    np_, ns_, nj_ = nama or (PROMPT_AI_NAME, SAMPEL_AI_NAME, JAWAB_AI_NAME)
    prompt_p, sampel_p, jawab_p = folder / np_, folder / ns_, folder / nj_
    daftar = []
    for i, (asal, r) in enumerate(sampel, 1):
        daftar.append(f"[{i}] ID: {r.get('record_id','')} | {r.get('year','')} | {r.get('title','')}\n"
                      f"Abstrak: {(r.get('abstract') or '(tanpa abstrak)')[:700]}\n")
    instruksi = ("You are helping screen studies for a narrative review.\n"
                 "Judge each entry ONLY by the inclusion criteria below, using only its title and abstract.\n"
                 "Reply with ONLY one line per entry, in the format: ID,decision\n"
                 "decision: y = include, t = exclude, r = unsure (needs manual check).\n"
                 "Example: R001,y\n\nINCLUSION CRITERIA:\n" + crit + "\n")
    ctx.write_text(prompt_p, instruksi, backup=False)
    ctx.write_text(sampel_p, "\n".join(daftar), backup=False)
    if not jawab_p.exists():
        ctx.write_text(jawab_p, "# Tempel jawaban AI-online di sini: satu baris per entri, format ID,y|t|r\n", backup=False)
    ids = [r.get("record_id", "") for _, r in sampel]
    ctx.say(f"\nBerkas dibuat di folder 02_LITERATURE_MAP:\n"
            f"  1. {prompt_p.name}  (prompt)\n"
            f"  2. {sampel_p.name}  (daftar {len(ids)} entri, judul dan abstrak saja)\n"
            f"Langkah:\n"
            f"  a. Buka berkas 1 dan 2, salin isinya ke AI online.\n"
            f"  b. Simpan jawaban AI ke {jawab_p.name}, satu baris per entri: ID,y|t|r\n"
            f"  c. Kembali ke sini.\n"
            f"Program hanya membaca berkas jawaban; tidak ada yang diunggah otomatis.")
    while True:
        ans = ctx.ask("Sudah diisi? Enter = baca jawaban, q = batal: ").strip().lower()
        if ans == "q":
            raise WorkbenchError("Kalibrasi dibatalkan. Tidak ada yang disimpan.")
        manual, belum = _baca_jawaban_ai(jawab_p, ids)
        if not belum:
            return manual
        ctx.say(f"Belum lengkap: {len(belum)} entri belum dijawab (contoh: {', '.join(belum[:5])}). "
                f"Lengkapi {jawab_p.name}, lalu tekan Enter lagi.")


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
    lulus = (not identik) and terlewat <= int(cfg["kalibrasi_maks_terlewat"])
    ai_r = sum(1 for r in diisi if r["ai_keputusan"] == "R")
    if identik:
        status = "TIDAK SAH"
        catatan = "Kolom manual identik dengan AI pada semua entri. Kemungkinan tersalin dari kolom AI. Ulangi penilaian manual."
    else:
        status = "LULUS" if lulus else "BELUM LULUS"
        catatan = ""
    teks = (f"Aturan LULUS: tidak ada studi relevan (manual Y) yang dibuang AI atau aturan, lebih dari batas toleransi.\n"
            f"STATUS: {status}\nWaktu: {now_iso()}\nReferensi pembanding: {referensi}\nJumlah dinilai: {len(diisi)}\n"
            f"Kesepakatan AI-manual (info, tidak menentukan LULUS): {kesepakatan*100:.1f}%\n"
            f"AI memberi R (ragu): {ai_r} dari {len(diisi)} ({ai_r*100/len(diisi):.1f}%). R dikirim ke manual, bukan dihitung salah.\n"
            f"Studi yang ternyata relevan (manual Y) tetapi dibuang AI (T): {terlewat_ai}\n"
            f"Studi yang ternyata relevan (manual Y) tetapi dibuang aturan pasti: {terlewat_aturan}\n"
            f"Batas toleransi terlewat: {int(cfg['kalibrasi_maks_terlewat'])}\n"
            + (f"Catatan: {catatan}\n" if catatan else ""))
    ctx.write_text(_lit(project) / KALIB_HASIL, teks)
    ctx.say(teks)
    return lulus


# ------------------------------------------------------------------ tinjauan manual
def tinjauan_manual(ctx: Ctx, project: Path) -> None:
    sisa = jalankan_aturan(ctx, project, tulis=not ctx.dry_run)
    if not sisa:
        ctx.say("Tidak ada entri yang menunggu tinjauan.")
        return
    urut = {"tinggi": 0, "sedang": 1, "rendah": 2}
    sisa.sort(key=lambda r: urut.get(r.get("relevance", ""), 3))
    ctx.say("Tombol: y = ikut, t = tidak (alasan opsional), r = ragu, s = lewati, q = keluar.")
    n = 0
    for i, r in enumerate(sisa, 1):
        ctx.say(f"\n[{i}/{len(sisa)}] ({r.get('relevance','-')}) {r.get('year','')} | {r.get('title','')}")
        ctx.say((r.get("abstract") or "(tanpa abstrak)")[:900])
        ans = ctx.ask("Keputusan [y/t/r/s/q]: ").strip().lower()
        if ans == "q":
            break
        if ans == "s" or ans not in ("y", "t", "r"):
            continue
        d = {"y": "Y", "t": "T", "r": "R"}[ans]
        alasan = ctx.ask("Alasan singkat (boleh kosong): ").strip() if d == "T" else ""
        catat(ctx, project, _entri(r.get("record_id", ""), d, "manual", alasan))
        n += 1
    ctx.say(f"Tersimpan {n} keputusan manual.")


# ------------------------------------------------------------------ ekspor
def ekspor(ctx: Ctx, project: Path) -> None:
    keps = muat_keputusan(project)
    rows, hitung = [], {}
    for r in load_master(project):
        rid = r.get("record_id", "")
        e = keps.get(rid)
        d = e["keputusan"] if e else "belum"
        hitung[d] = hitung.get(d, 0) + 1
        rows.append({"record_id": rid, "title": r.get("title", ""), "year": r.get("year", ""), "relevance": r.get("relevance", ""),
                     "keputusan": d, "tahap": e.get("tahap", "") if e else "", "alasan": e.get("alasan", "") if e else "",
                     "kutipan": e.get("kutipan", "") if e else "", "model": e.get("model", "") if e else "",
                     "waktu": e.get("waktu", "") if e else ""})
    ctx.write_csv(_lit(project) / HASIL_NAME, HASIL_HEADER, rows)
    ctx.say("Ringkasan keputusan: " + ", ".join(f"{k}={v}" for k, v in sorted(hitung.items())))
    ctx.say(f"Ditulis: {_lit(project) / HASIL_NAME}. Hanya entri 'Y' yang boleh diunduh pada tahap 4.")


# ------------------------------------------------------------------ dispatcher
def jalankan(ctx: Ctx, project: Path, aksi: str, workers: int = 0, paksa: bool = False, n: int = 0) -> int:
    if aksi == "kriteria":
        from .kriteria import run as wizard
        wizard(ctx, project)
    elif aksi == "aturan":
        jalankan_aturan(ctx, project, tulis=not ctx.dry_run, tanpa_abstrak=_tanya_tanpa_abstrak(ctx))
    elif aksi == "uji":
        uji_kecepatan(ctx, project, n or 10)
    elif aksi == "kalibrasi-cepat":
        kalibrasi_cepat(ctx, project, n_ai=n)
    elif aksi == "kalibrasi-cek":
        kalibrasi_cek(ctx, project)
    elif aksi == "ai":
        jalankan_ai(ctx, project, workers=workers, paksa=paksa)
    elif aksi == "manual":
        tinjauan_manual(ctx, project)
    elif aksi == "ekspor":
        ekspor(ctx, project)
    elif aksi == "benchmark":
        from . import benchmark as B
        B.run_menu(ctx, project)
    else:
        raise WorkbenchError(f"Aksi tidak dikenal: {aksi}")
    return 0
