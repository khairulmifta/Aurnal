# -*- coding: utf-8 -*-
"""Benchmark model AI lokal (Ollama) untuk screening judul+abstrak.

Prinsip:
- Semua model menerima prompt, kriteria, abstrak PENUH (tanpa pemotongan), dan opsi yang sama.
  Satu-satunya perkecualian: Qwen3 diberi think=false (dicatat di snapshot).
- Referensi utama = label manual dari sampel kalibrasi. Pembanding GPT-6 Extra High dipakai terpisah.
- Jawaban tidak valid TIDAK dibuang diam-diam: dicatat sebagai INVALID/ERROR dan dihitung sebagai R (ragu),
  bukan sebagai T (buang).
- Data screening asli tidak disentuh. Semua hasil benchmark ada di 02_LITERATURE_MAP/BENCHMARK/RUN_<waktu>/.
- Berurutan (satu model dalam satu waktu), agar tidak berebut memori/CPU."""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import statistics
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import screen as S
from . import ui
from .common import Ctx, WorkbenchError, now_iso, progress, read_csv_rows, read_text_any
from .search import load_master

MODEL_DAFTAR = ["gemma3:270m", "gemma3:1b", "qwen2.5:1.5b", "qwen2.5:3b",
                "qwen3:0.6b", "qwen3:1.7b", "deepseek-r1:1.5b", "llama3.2:1b"]
BENCH_DIR = "BENCHMARK"
PEMBANDING = "GPT6_PEMBANDING"
POOL_DIR = "GPT6_POOL"
POOL_BATCH = 25
POOL_RELEVAN_PCT = 60  # persen pool diambil dari relevansi tinggi/sedang
MIN_Y_PERINGKAT = 10  # di bawah ini, sensitivitas tidak bisa diandalkan sehingga peringkat ditunda
MIN_SAMPEL = 20


def prompt_hash() -> str:
    return hashlib.sha256((S.SYSTEM_PROMPT + "\n---\n" + S.USER_TEMPLATE).encode("utf-8")).hexdigest()[:16]


def _slug(model: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")


def _chat(cfg: dict, model: str, user: str) -> dict:
    """Satu permintaan /api/chat. Mengembalikan respons mentah Ollama (termasuk durasi)."""
    host = str(cfg["ollama_host"]).rstrip("/")
    body = {"model": model, "stream": False, "format": S.SCHEMA,
            "messages": [{"role": "system", "content": S.SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "options": {"temperature": 0, "num_predict": int(cfg.get("benchmark_num_predict", 512)),
                        "num_ctx": int(cfg["ollama_num_ctx"]), "num_thread": int(cfg["ollama_num_thread"])},
            "keep_alive": cfg["ollama_keep_alive"]}
    if model.lower().startswith("qwen3"):
        body["think"] = False  # satu-satunya perkecualian: nonaktifkan proses berpikir Qwen3
    req = urllib.request.Request(host + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with S._OPENER.open(req, timeout=float(cfg["ollama_timeout_s"])) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _nilai_jawaban(res: dict) -> tuple:
    """(keputusan Y/T/R/INVALID, kutipan, status, isi_mentah)."""
    isi = (res.get("message") or {}).get("content", "") or ""
    terpotong = res.get("done_reason") == "length"
    try:
        j = json.loads(isi)
        d = str(j.get("decision", "")).strip().upper()
        q = str(j.get("quote", "") or "").strip()
    except (ValueError, AttributeError):
        return "INVALID", "", ("terpotong" if terpotong else "format_salah"), isi
    if d not in ("Y", "T", "R"):
        return "INVALID", q, "format_salah", isi
    return d, q, ("terpotong" if terpotong else "ok"), isi


def _ms(ns) -> float:
    return round(float(ns or 0) / 1e6, 1)


def model_tersedia(cfg: dict) -> set:
    data = S._ollama_get(cfg, "/api/tags")
    return {m.get("name", "") for m in data.get("models", [])}


def sampel_berlabel(project: Path):
    """Sampel dengan label manual dari KALIBRASI_SAMPEL.csv. Mengembalikan (daftar baris, sumber referensi)."""
    p = S._lit(project) / S.SAMPEL_NAME
    if not p.exists():
        return [], ""
    _, rows = read_csv_rows(p)
    rows = [r for r in rows if (r.get("manual_keputusan") or "").strip().upper() in ("Y", "T", "R")]
    rp = S._lit(project) / S.REFERENSI_NAME
    ref = read_text_any(rp).strip() if rp.exists() else "tidak tercatat"
    return rows, ref


# ------------------------------------------------------------------ pool GPT-6 (label dari GPT-6, diambil acak per run)
def _instruksi_gpt(crit: str) -> str:
    return ("You are helping screen studies for a literature review.\n"
            "Judge each entry ONLY by the inclusion criteria below, using only its title and abstract.\n"
            "Reply with ONLY one line per entry, in the format: ID,decision\n"
            "decision: y = include, t = exclude, r = unsure (needs manual check).\n"
            "Example: R001,y\n\nINCLUSION CRITERIA:\n" + crit + "\n")


def _folder_pool(project: Path) -> Path:
    return S._lit(project) / BENCH_DIR / POOL_DIR


def siapkan_pool(ctx: Ctx, project: Path, n: int, seed: int) -> tuple:
    """Memilih n entri berabstrak secara acak (seed dicatat), lalu menulis batch untuk GPT-6. Mengembalikan (folder, jumlah batch)."""
    master = [r for r in load_master(project) if (r.get("abstract") or "").strip()]
    if not master:
        raise WorkbenchError("Belum ada entri berabstrak. Jalankan pencarian dahulu.")
    rnd = random.Random(seed)
    jumlah = min(n, len(master))
    utama = [r for r in master if r.get("relevance") in ("tinggi", "sedang")]
    pilih = rnd.sample(utama, min(len(utama), round(jumlah * POOL_RELEVAN_PCT / 100)))
    ids_terpilih = {r["record_id"] for r in pilih}
    lainnya = [r for r in master if r["record_id"] not in ids_terpilih]
    pilih += rnd.sample(lainnya, jumlah - len(pilih))
    rnd.shuffle(pilih)
    folder = _folder_pool(project)
    if (folder / "POOL_INFO.json").exists():
        raise WorkbenchError(f"Pool GPT-6 lama masih ada di {folder}. Ganti namanya dulu (mis. GPT6_POOL_lama) "
                             "agar jawaban lama tidak terbaca untuk pool baru.")
    folder.mkdir(parents=True, exist_ok=True)
    crit = S.kriteria(ctx, project).strip()
    info = {"dibuat": now_iso(), "seed": seed, "n": len(pilih), "ids": [r["record_id"] for r in pilih],
            "relevan_dari_pool_persen": POOL_RELEVAN_PCT,
            "catatan": "Pool ini dilabeli GPT-6 Extra High. Label GPT-6 bukan kebenaran mutlak."}
    ctx.write_text(folder / "POOL_INFO.json", json.dumps(info, ensure_ascii=False, indent=2) + "\n", backup=False)
    jumlah_batch = 0
    for b in range(0, len(pilih), POOL_BATCH):
        jumlah_batch += 1
        potong = pilih[b:b + POOL_BATCH]
        daftar = "\n".join(f"[{i}] ID: {r['record_id']} | {r.get('year', '')} | {r.get('title', '')}\nAbstrak: {r.get('abstract', '')}\n"
                           for i, r in enumerate(potong, 1))
        ctx.write_text(folder / f"BATCH_{jumlah_batch:02d}.txt", _instruksi_gpt(crit) + "\nENTRI:\n" + daftar, backup=False)
        jawab = folder / f"JAWABAN_{jumlah_batch:02d}.txt"
        if not jawab.exists():
            ctx.write_text(jawab, "# Tempel jawaban GPT-6 Extra High untuk batch ini: satu baris per entri, format ID,y|t|r\n", backup=False)
    return folder, jumlah_batch


def baca_pool(ctx: Ctx, project: Path) -> tuple:
    """Membaca semua JAWABAN_xx.txt, menulis LABEL_GPT6.csv. Mengembalikan (jumlah per label, ID yang belum dijawab)."""
    folder = _folder_pool(project)
    info_p = folder / "POOL_INFO.json"
    if not info_p.exists():
        raise WorkbenchError("Pool GPT-6 belum dibuat. Pilih 'Siapkan pool entri untuk GPT-6' dulu.")
    info = json.loads(read_text_any(info_p))
    ids = set(info["ids"])
    label: dict = {}
    for jf in sorted(folder.glob("JAWABAN_*.txt")):
        manual, _ = S._baca_jawaban_ai(jf, ids)
        label.update(manual)
    belum = [i for i in info["ids"] if i not in label]
    ctx.write_csv(folder / "LABEL_GPT6.csv", ["record_id", "label"], [{"record_id": k, "label": v} for k, v in sorted(label.items())])
    jumlah = {k: sum(1 for v in label.values() if v == k) for k in ("Y", "T", "R")}
    return jumlah, belum


def label_pool(project: Path) -> dict:
    p = _folder_pool(project) / "LABEL_GPT6.csv"
    if not p.exists():
        return {}
    _, rows = read_csv_rows(p)
    return {r["record_id"]: r["label"].strip().upper() for r in rows if r.get("label", "").strip().upper() in ("Y", "T", "R")}


def ambil_acak(label: dict, n: int, prop: tuple, seed: int) -> tuple:
    """Mengambil n entri acak sesuai proporsi Y:T:R (persen). Mengembalikan (daftar (id, label), target per kelas, kekurangan per kelas)."""
    py, pt, _ = prop
    target = {"Y": round(n * py / 100), "T": round(n * pt / 100)}
    target["R"] = n - target["Y"] - target["T"]
    rnd = random.Random(seed)
    pilihan, kurang = [], {}
    for k in ("Y", "T", "R"):
        kelas = sorted(rid for rid, lb in label.items() if lb == k)
        ambil = min(target[k], len(kelas))
        if ambil < target[k]:
            kurang[k] = target[k] - ambil
        pilihan += [(rid, k) for rid in rnd.sample(kelas, ambil)]
    return pilihan, target, kurang



def buat_run(ctx: Ctx, project: Path, models: list, repeat: int, sumber: str = "manual", n: int = 50,
             prop: tuple = (20, 60, 20), seed=None) -> Path:
    """sumber = "manual" (label kalibrasi) atau "gpt6" (acak dari pool GPT-6 dengan proporsi Y:T:R)."""
    if sumber == "gpt6":
        label = label_pool(project)
        if not label:
            raise WorkbenchError("Jawaban GPT-6 untuk pool belum dibaca. Jalankan 'Baca jawaban GPT-6 (pool)' dulu.")
        seed = seed if seed is not None else random.SystemRandom().randrange(1, 10 ** 6)
        pilihan, target, kurang = ambil_acak(label, n, prop, seed)
        rows = [{"record_id": rid, "manual_keputusan": k} for rid, k in pilihan]
        if sum(1 for _, k in pilihan if k == "Y") < MIN_Y_PERINGKAT:
            ctx.say(ui.peringatan(f"Sampel hanya memuat {sum(1 for _, k in pilihan if k == 'Y')} entri Y (minimal {MIN_Y_PERINGKAT} untuk peringkat). "
                                  "Sensitivitas belum bisa dinilai. Perbesar pool atau naikkan proporsi Y."))
        ref = (f"GPT-6 Extra High (pool, acak seed={seed}, proporsi Y:T:R={prop[0]}:{prop[1]}:{prop[2]}, "
               f"target {target}; bukan kebenaran mutlak)")
        if kurang:
            ref += f"; kekurangan dari pool: {kurang}"
    else:
        rows, ref = sampel_berlabel(project)
    if len(rows) < MIN_SAMPEL:
        raise WorkbenchError(f"Sampel berlabel hanya {len(rows)} entri (minimal {MIN_SAMPEL}). "
                             "Tambah label manual (kalibrasi) atau pakai label GPT-6 dengan jumlah lebih besar.")
    master = {r.get("record_id", ""): r for r in load_master(project)}
    dasar = datetime.now().strftime("RUN_%Y%m%d_%H%M%S")
    d = S._lit(project) / BENCH_DIR / dasar
    n = 1
    while d.exists():  # nama harus unik: run baru tidak boleh melanjutkan run lama
        d = S._lit(project) / BENCH_DIR / f"{dasar}_{n}"
        n += 1
    (d / "raw").mkdir(parents=True, exist_ok=True)
    samp = []
    for row in rows:
        rid = row.get("record_id", "")
        m = master.get(rid, {})
        samp.append({"record_id": rid, "year": m.get("year", row.get("year", "")), "title": m.get("title", row.get("title", "")),
                     "abstract": m.get("abstract", "") or "", "referensi_manual": row["manual_keputusan"].strip().upper()})
    ctx.write_csv(d / "sampel.csv", ["record_id", "year", "title", "abstract", "referensi_manual"], samp)
    cfg = ctx.config
    snap = {"dibuat": now_iso(), "model": models, "ulangan": repeat, "versi_prompt": prompt_hash(),
            "num_predict": int(cfg.get("benchmark_num_predict", 512)), "num_ctx": int(cfg["ollama_num_ctx"]),
            "num_thread": int(cfg["ollama_num_thread"]), "keep_alive": cfg["ollama_keep_alive"],
            "abstrak": "penuh (tanpa pemotongan)", "sampel_n": len(samp), "sumber_referensi": ref,
            "catatan": "Qwen3: think=false. Lainnya: opsi sama untuk semua model.", "seed_sampel": seed}
    ctx.write_text(d / "config_snapshot.json", json.dumps(snap, ensure_ascii=False, indent=2) + "\n", backup=False)
    return d


def _baca_sampel_run(d: Path) -> list:
    _, rows = read_csv_rows(d / "sampel.csv")
    return rows


def jalankan(ctx: Ctx, project: Path, d: Path, models: list, repeat: int) -> None:
    cfg = ctx.config
    crit = S.kriteria(ctx, project).strip()
    sampel = _baca_sampel_run(d)
    ph = prompt_hash()
    tersedia = model_tersedia(cfg)
    for m in models:
        if m not in tersedia:
            ctx.say(ui.peringatan(f"{m} tidak terpasang di Ollama (lihat 'ollama list'). Dilewati; tidak diganti model lain."))
            continue
        ctx.say(ui.bagian(f"Model: {m}"))
        for k in range(1, repeat + 1):
            raw_p = d / "raw" / f"{_slug(m)}__r{k}.jsonl"
            selesai = set()
            if raw_p.exists():
                for line in read_text_any(raw_p).splitlines():
                    if line.strip():
                        selesai.add(json.loads(line).get("record_id"))
            todo = [r for r in sampel if r["record_id"] not in selesai]
            if not todo:
                ctx.say(ui.info(f"ulangan {k}: sudah lengkap, dilewati (lanjutan)."))
                continue
            mulai = time.monotonic()
            with open(raw_p, "a", encoding="utf-8") as f:
                for i, r in enumerate(todo, 1):
                    user = S.USER_TEMPLATE.format(criteria=crit, title=r["title"], year=r["year"], abstract=r["abstract"])
                    e = {"run": d.name, "model": m, "ulangan": k, "record_id": r["record_id"], "versi_prompt": ph,
                         "waktu": now_iso()}
                    try:
                        res = _chat(cfg, m, user)
                        d_, q, status, isi = _nilai_jawaban(res)
                        e.update(keputusan=d_, status=status, kutipan=q, isi_mentah=isi, error="",
                                 total_ms=_ms(res.get("total_duration")), load_ms=_ms(res.get("load_duration")),
                                 eval_ms=_ms(res.get("eval_duration")), token_masuk=res.get("prompt_eval_count", 0),
                                 token_keluar=res.get("eval_count", 0))
                    except Exception as ex:  # noqa: BLE001 - dicatat, tidak dibuang diam-diam
                        e.update(keputusan="ERROR", status="gagal", kutipan="", isi_mentah="", error=f"{type(ex).__name__}: {ex}",
                                 total_ms=0, load_ms=0, eval_ms=0, token_masuk=0, token_keluar=0)
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
                    f.flush()
                    progress(ctx, i, len(todo), f"{m} r{k}", mulai)


def _baca_raw(d: Path) -> dict:
    """{model: {ulangan: {record_id: entri}}} (entri terakhir menang bila ada duplikat)."""
    out: dict = {}
    for p in sorted((d / "raw").glob("*.jsonl")):
        for line in read_text_any(p).splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            out.setdefault(e["model"], {}).setdefault(e["ulangan"], {})[e["record_id"]] = e
    return out


def _kappa(pasangan: list) -> float | None:
    n = len(pasangan)
    if not n:
        return None
    lbl = ("Y", "T", "R")
    po = sum(1 for a, b in pasangan if a == b) / n
    pe = sum((sum(1 for a, _ in pasangan if a == l) / n) * (sum(1 for _, b in pasangan if b == l) / n) for l in lbl)
    return 1.0 if pe == 1 and po == 1 else (0.0 if pe == 1 else (po - pe) / (1 - pe))


def _p95(v: list) -> float | None:
    if not v:
        return None
    s = sorted(v)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def hitung(d: Path) -> dict:
    """Metrik per model. Referensi = label manual di sampel.csv. Jawaban tidak valid/gagal dihitung sebagai R."""
    sampel = {r["record_id"]: r["referensi_manual"] for r in _baca_sampel_run(d)}
    raw = _baca_raw(d)
    gpt = None
    gp = d / PEMBANDING / "JAWABAN.txt"
    if gp.exists():
        man, _ = S._baca_jawaban_ai(gp, list(sampel.keys()))
        gpt = man
    hasil = {}
    for m, per_ulangan in raw.items():
        u1 = per_ulangan.get(min(per_ulangan.keys()), {})
        pasangan, inferensi, load, n_inv, n_err, n_pot = [], [], [], 0, 0, 0
        tp = fn_r = fn_t = fp = tn = 0
        ny = nt = nr = 0
        for rid, ref in sampel.items():
            e = u1.get(rid)
            if e is None:
                continue
            pred_raw = e.get("keputusan", "ERROR")
            if pred_raw == "INVALID":
                n_inv += 1
            if pred_raw == "ERROR":
                n_err += 1
            if e.get("status") == "terpotong":
                n_pot += 1
            pred = pred_raw if pred_raw in ("Y", "T", "R") else "R"
            pasangan.append((ref, pred))
            if e.get("status") == "ok" or e.get("status") == "terpotong":
                inferensi.append(max(0.0, float(e.get("total_ms", 0)) - float(e.get("load_ms", 0))))
            load.append(float(e.get("load_ms", 0)))
            if ref == "Y":
                ny += 1
                if pred == "Y": tp += 1
                elif pred == "R": fn_r += 1
                else: fn_t += 1
            if ref == "T":
                nt += 1
                if pred == "T": tn += 1
                if pred == "Y": fp += 1
            if ref == "R":
                nr += 1
        n = len(pasangan)
        benar = sum(1 for a, b in pasangan if a == b)
        prec_den = tp + fp
        prec = tp / prec_den if prec_den else None
        rec = tp / ny if ny else None
        f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else None
        # konsistensi antar-ulangan
        konsis = None
        if len(per_ulangan) >= 2:
            ids = [rid for rid in sampel if all(rid in per_ulangan[k] for k in per_ulangan)]
            if ids:
                sama = sum(1 for rid in ids if len({per_ulangan[k][rid].get("keputusan") for k in per_ulangan}) == 1)
                konsis = sama / len(ids)
        med = statistics.median(inferensi) if inferensi else None
        hasil[m] = {
            "n": n, "akurasi": benar / n if n else None,
            "sensitivitas_Y": rec, "retensi_YR": ((tp + fn_r) / ny) if ny else None,
            "spesifisitas_T": (tn / nt) if nt else None, "presisi_Y": prec, "f1_Y": f1,
            "y_terbuang": fn_t, "laju_terbuang": (fn_t / ny) if ny else None, "y_ke_r": fn_r, "y_dipertahankan": tp + fn_r,
            "total_y": ny, "total_t": nt, "total_r": nr,
            "kappa_manual": _kappa(pasangan), "konsistensi": konsis,
            "median_ms": med, "p95_ms": _p95(inferensi),
            "rata_ms": (sum(inferensi) / len(inferensi)) if inferensi else None,
            "artikel_per_menit": (len(inferensi) / sum(inferensi) * 60000) if inferensi and sum(inferensi) else None,
            "muat_maks_ms": max(load) if load else 0, "gagal": n - len(inferensi) if n else 0,
            "format_error": n_inv, "terpotong": n_pot, "error": n_err,
        }
        if gpt:
            gp_pairs = [(gpt[rid], (u1[rid].get("keputusan") if u1[rid].get("keputusan") in ("Y", "T", "R") else "R"))
                        for rid in sampel if rid in gpt and rid in u1]
            hasil[m]["kappa_gpt6"] = _kappa(gp_pairs)
            hasil[m]["sepakat_gpt6"] = (sum(1 for a, b in gp_pairs if a == b) / len(gp_pairs)) if gp_pairs else None
    return hasil


def _urut(hasil: dict) -> list:
    """Peringkat transparan: retensi Y+R (tertinggi), lalu Y terbuang (terendah), F1 (tertinggi), median waktu (terendah), konsistensi (tertinggi)."""
    def kunci(m):
        h = hasil[m]
        belum = h["retensi_YR"] is None  # tidak ada Y di referensi: retensi tidak bisa diukur
        return (belum, -(h["retensi_YR"] or 0), h["y_terbuang"], -(h["f1_Y"] or 0), h["median_ms"] or float("inf"), -(h["konsistensi"] or 0))
    return sorted(hasil, key=kunci)


def _f(x, pct=False, nd=3):
    if x is None:
        return "-"
    return f"{x*100:.1f}%" if pct else f"{x:.{nd}f}"


def ringkasan_sampel(d: Path) -> dict:
    cnt = {"Y": 0, "T": 0, "R": 0}
    for r in _baca_sampel_run(d):
        k = (r.get("referensi_manual") or "").strip().upper()
        if k in cnt:
            cnt[k] += 1
    return cnt


def _sumber_ref(d: Path) -> str:
    try:
        return json.loads(read_text_any(d / "config_snapshot.json")).get("sumber_referensi") or "tidak tercatat"
    except (OSError, ValueError):
        return "tidak tercatat"


def laporan(ctx: Ctx, d: Path, tampilkan: bool = True) -> str:
    hasil = hitung(d)
    if not hasil:
        return "Belum ada hasil untuk run ini."
    urut = _urut(hasil)
    rows1 = [[m, _f(hasil[m]["akurasi"], True), _f(hasil[m]["sensitivitas_Y"], True), _f(hasil[m]["retensi_YR"], True),
              _f(hasil[m]["spesifisitas_T"], True), _f(hasil[m]["presisi_Y"], True), _f(hasil[m]["f1_Y"]),
              _f(hasil[m]["rata_ms"] and hasil[m]["rata_ms"] / 1000, nd=1), _f(hasil[m]["artikel_per_menit"], nd=1)] for m in urut]
    rows2 = [[m, hasil[m]["y_terbuang"], _f(hasil[m]["laju_terbuang"], True), hasil[m]["y_dipertahankan"], hasil[m]["y_ke_r"]] for m in urut]
    rows3 = [[m, _f((hasil[m]["rata_ms"] or 0) * hasil[m]["n"] / 60000, nd=1), _f(hasil[m]["median_ms"] and hasil[m]["median_ms"] / 1000, nd=1),
              _f(hasil[m]["p95_ms"] and hasil[m]["p95_ms"] / 1000, nd=1), hasil[m]["gagal"], hasil[m]["format_error"],
              _f(hasil[m]["muat_maks_ms"] / 1000, nd=1)] for m in urut]
    rows4 = [[i + 1, m, _f(hasil[m]["retensi_YR"], True), hasil[m]["y_terbuang"], _f(hasil[m]["f1_Y"]),
              _f(hasil[m]["median_ms"] and hasil[m]["median_ms"] / 1000, nd=1), _f(hasil[m]["konsistensi"], True)] for i, m in enumerate(urut)]
    ref = _sumber_ref(d)
    kom = ringkasan_sampel(d)
    blok = [f"Sampel: {sum(kom.values())} entri (Y={kom['Y']}, T={kom['T']}, R={kom['R']})"]
    blok.append(ui.bagian(f"Tabel 1. Performa keseluruhan (referensi: {ref})") if tampilkan else "== Tabel 1. Performa keseluruhan ==")
    blok += ui.tabel(["Model", "Akurasi", "Sensitivitas Y", "Retensi Y+R", "Spesifisitas T", "Presisi Y", "F1 Y", "Detik/artikel", "Artikel/menit"], rows1)
    blok.append(ui.bagian("Tabel 2. Analisis penyaringan keliru") if tampilkan else "== Tabel 2. Analisis penyaringan keliru ==")
    blok += ui.tabel(["Model", "Y dibuang (T)", "Laju dibuang", "Y dipertahankan (Y+R)", "Y jadi R"], rows2)
    blok.append(ui.bagian("Tabel 3. Performa operasional") if tampilkan else "== Tabel 3. Performa operasional ==")
    blok += ui.tabel(["Model", "Total inferensi (mnt)", "Median (dtk)", "P95 (dtk)", "Gagal", "Format salah", "Muat maks (dtk)"], rows3)
    if kom["Y"] < MIN_Y_PERINGKAT:
        blok.append(ui.bagian("Tabel 4. Peringkat") if tampilkan else "== Tabel 4. Peringkat ==")
        blok.append(f"Peringkat DITUNDA: sampel hanya memuat {kom['Y']} entri Y (minimal {MIN_Y_PERINGKAT}).")
        blok.append("Angka sensitivitas pada entri Y yang sangat sedikit tidak bisa dijadikan dasar memilih model.")
    else:
        blok.append(ui.bagian("Tabel 4. Peringkat") if tampilkan else "== Tabel 4. Peringkat ==")
        blok += ui.tabel(["No", "Model", "Retensi Y+R", "Y dibuang", "F1 Y", "Median (dtk)", "Konsistensi"], rows4)
    blok.append("")
    blok.append("Cara peringkat: (1) retensi Y+R tertinggi; (2) Y dibuang terendah; (3) F1 Y tertinggi;")
    blok.append("(4) median waktu terendah; (5) konsistensi antar-ulangan tertinggi.")
    blok.append("Jawaban tidak valid atau gagal dihitung sebagai R (ragu), bukan T. Referensi: " + ref + ".")
    if any(hasil[m]["retensi_YR"] is None for m in hasil):
        blok.append("'-' pada retensi berarti sampel referensi tidak memuat Y, sehingga model itu TIDAK BISA diperingkat; diletakkan di bawah.")
    if any(hasil[m].get("kappa_gpt6") is not None for m in hasil):
        blok.append("Pembanding GPT-6 Extra High: kesepakatan dan kappa dihitung terpisah; bukan akurasi.")
    teks = "\n".join(blok)
    (d / "LAPORAN_BENCHMARK.txt").write_text(re.sub(r"\x1b\[[0-9;]*m", "", teks) + "\n", encoding="utf-8")
    import csv
    with open(d / "REKAP_MODEL.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model"] + list(next(iter(hasil.values())).keys()))
        for m in urut:
            w.writerow([m] + [hasil[m][k] if hasil[m][k] is not None else "" for k in hasil[m]])
    if tampilkan:
        ctx.say(teks)
    return teks


def siapkan_pembanding(ctx: Ctx, project: Path, d: Path) -> None:
    """Membuat prompt dan daftar sampel untuk GPT-6 Extra High. Jawaban disimpan lagi ke JAWABAN.txt."""
    folder = d / PEMBANDING
    folder.mkdir(exist_ok=True)
    crit = S.kriteria(ctx, project).strip()
    sampel = _baca_sampel_run(d)
    daftar = [f"[{i}] ID: {r['record_id']} | {r['year']} | {r['title']}\nAbstrak: {r['abstract']}\n" for i, r in enumerate(sampel, 1)]
    instruksi = ("You are helping screen studies for a literature review.\n"
                 "Judge each entry ONLY by the inclusion criteria below, using only its title and abstract.\n"
                 "Reply with ONLY one line per entry, in the format: ID,decision\n"
                 "decision: y = include, t = exclude, r = unsure (needs manual check).\n"
                 "Example: R001,y\n\nINCLUSION CRITERIA:\n" + crit + "\n")
    ctx.write_text(folder / "PROMPT.txt", instruksi, backup=False)
    ctx.write_text(folder / "SAMPEL.txt", "\n".join(daftar), backup=False)
    if not (folder / "JAWABAN.txt").exists():
        ctx.write_text(folder / "JAWABAN.txt", "# Tempel jawaban GPT-6 Extra High di sini: satu baris per entri, ID,y|t|r\n", backup=False)
    ctx.say(ui.info("Berkas dibuat di: " + str(folder)))
    ctx.say("  1. PROMPT.txt  (prompt)   2. SAMPEL.txt  (daftar entri)")
    ctx.say("  Salin keduanya ke GPT-6 Extra High, lalu simpan jawabannya di JAWABAN.txt (ID,y|t|r).")
    ids = [r["record_id"] for r in sampel]
    while True:
        ans = ctx.ask("Sudah diisi? Enter = baca jawaban, q = batal: ").strip().lower()
        if ans == "q":
            return
        _, belum = S._baca_jawaban_ai(folder / "JAWABAN.txt", ids)
        if not belum:
            ctx.say(ui.sukses("Jawaban lengkap. Laporan akan memuat kesepakatan dengan GPT-6."))
            return
        ctx.say(ui.peringatan(f"Belum lengkap: {len(belum)} entri (contoh: {', '.join(belum[:5])})."))


def _daftar_run(project: Path) -> list:
    p = S._lit(project) / BENCH_DIR
    if not p.exists():
        return []
    return sorted([x for x in p.iterdir() if x.is_dir() and x.name.startswith("RUN_")], reverse=True)


def _pilih_run(ctx: Ctx, project: Path):
    runs = _daftar_run(project)
    if not runs:
        ctx.say(ui.peringatan("Belum ada run benchmark."))
        return None
    ctx.say(ui.bagian("Run benchmark"))
    ctx.say("\n".join(ui.menu([(str(i), r.name) for i, r in enumerate(runs, 1)])))
    pilih = ctx.ask("Nomor run (Enter = terbaru): ").strip()
    if pilih == "":
        return runs[0]
    if pilih.isdigit() and 1 <= int(pilih) <= len(runs):
        return runs[int(pilih) - 1]
    ctx.say(ui.peringatan("Nomor tidak dikenal."))
    return None


def _pilih_model(ctx: Ctx) -> list:
    """Memilih model dari SEMUA model yang terpasang di Ollama. 8 model rekomendasi ditandai, tidak dibatasi."""
    terpasang = S.daftar_model_terpasang(ctx.config)
    if not terpasang:
        ctx.say(ui.peringatan("Tidak ada model yang terbaca dari Ollama. Buka Ollama lalu coba lagi."))
        return []
    rekom = [m for m in MODEL_DAFTAR if m in terpasang]
    lainnya = [m for m in terpasang if m not in MODEL_DAFTAR]
    urut = rekom + lainnya
    ctx.say(ui.bagian("Model yang terpasang"))
    baris = [(str(i), m + ("   (rekomendasi)" if m in MODEL_DAFTAR else "")) for i, m in enumerate(urut, 1)]
    ctx.say("\n".join(ui.menu(baris)))
    ctx.say(ui.info(f"{len(terpasang)} model terpasang. Rekomendasi terpasang: {len(rekom)} dari {len(MODEL_DAFTAR)}."))
    t = ctx.ask("Nomor dipisah koma, atau 'semua', atau 'rek' (rekomendasi saja). Enter = rek: ").strip().lower()
    if t in ("", "rek"):
        return rekom
    if t == "semua":
        return urut
    out = []
    for x in t.replace(" ", "").split(","):
        if x.isdigit() and 1 <= int(x) <= len(urut):
            out.append(urut[int(x) - 1])
        elif x in urut:
            out.append(x)
    return list(dict.fromkeys(out))


def run_menu(ctx: Ctx, project: Path) -> None:
    """Submenu benchmark. Setelah setiap aksi, kembali ke submenu ini (bukan ke menu utama)."""
    ctx.say("\n" + ui.judul("Benchmark model AI lokal"))
    if ctx.dry_run:
        ctx.say(ui.info("Mode dry-run: benchmark tidak dijalankan."))
        return
    while True:
        if _menu_sekali(ctx, project) is False:
            return
        ctx.ask("\nTekan Enter untuk kembali ke menu benchmark... ")
        ctx.say("\n" + ui.judul("Benchmark model AI lokal"))


def _tanya_angka(ctx: Ctx, tanya: str, default: int) -> int:
    t = ctx.ask(tanya).strip()
    if t.isdigit() and int(t) > 0:
        return int(t)
    return default


def _tanya_seed(ctx: Ctx) -> int:
    t = ctx.ask("Seed acak (Enter = acak baru, catat angkanya agar bisa diulang): ").strip()
    if t.lstrip("-").isdigit():
        return int(t)
    return random.SystemRandom().randrange(1, 10 ** 6)


def _tanya_sampel_gpt(ctx: Ctx):
    n = _tanya_angka(ctx, "Jumlah entri sampel run (Enter = 50): ", 50)
    prop = (20, 60, 20)
    t = ctx.ask("Proporsi Y:T:R dalam persen, misal 20:60:20 (Enter = 20:60:20): ").strip()
    if t:
        bagian = re.findall(r"\d+", t)
        if len(bagian) == 3 and sum(map(int, bagian)) == 100:
            prop = tuple(map(int, bagian))
        else:
            ctx.say(ui.peringatan("Proporsi harus tiga angka berjumlah 100. Dipakai 20:60:20."))
    seed = _tanya_seed(ctx)
    return n, prop, seed


def _menu_sekali(ctx: Ctx, project: Path):
    """Satu tampilan submenu. Mengembalikan False jika pengguna memilih 0 (kembali)."""
    ctx.say("\n".join(ui.menu([
        ("1", "Buat run baru (pilih model, ulangan, sumber label sampel)"),
        ("2", "Lanjutkan run yang belum selesai"),
        ("3", "Riwayat dan laporan run"),
        ("4", "Pilih model aktif untuk screening"),
        ("5", "Pembanding GPT-6 untuk sampel satu run (opsional)"),
        ("6", "Siapkan pool entri untuk dilabeli GPT-6 (batch 25)"),
        ("7", "Baca jawaban GPT-6 dari pool"),
        ("", ""),
        ("0", "Kembali"),
    ])))
    pilih = ctx.ask("\nPilih nomor > ").strip()
    if pilih == "1":
        models = _pilih_model(ctx)
        if not models:
            ctx.say(ui.peringatan("Tidak ada model yang dipilih."))
            return
        ul = ctx.ask("Jumlah ulangan 1 atau 2 (Enter = 1): ").strip()
        repeat = 2 if ul == "2" else 1
        sumber = ctx.ask("Sumber label sampel: 1 = label manual (kalibrasi), 2 = label GPT-6 dari pool (Enter = 1): ").strip()
        try:
            if sumber == "2":
                n, prop, seed = _tanya_sampel_gpt(ctx)
                d = buat_run(ctx, project, models, repeat, sumber="gpt6", n=n, prop=prop, seed=seed)
            else:
                d = buat_run(ctx, project, models, repeat)
        except WorkbenchError as e:
            ctx.say(ui.galat(str(e)))
            return
        ctx.say(ui.info(f"Run dibuat: {d.name}. Model: {', '.join(models)}. Ulangan: {repeat}."))
        if ctx.ask("Mulai sekarang? [y/n] (Enter = n): ").strip().lower() == "y":
            jalankan(ctx, project, d, models, repeat)
            laporan(ctx, d)
    elif pilih == "2":
        d = _pilih_run(ctx, project)
        if d:
            snap = json.loads(read_text_any(d / "config_snapshot.json"))
            jalankan(ctx, project, d, snap["model"], int(snap["ulangan"]))
            laporan(ctx, d)
    elif pilih == "3":
        d = _pilih_run(ctx, project)
        if d:
            laporan(ctx, d)
    elif pilih == "4":
        d = _pilih_run(ctx, project)
        if d:
            hasil = hitung(d)
            if not hasil:
                ctx.say(ui.peringatan("Run ini belum punya hasil."))
                return
            urut = _urut(hasil)
            ctx.say("\n".join(ui.menu([(str(i), m) for i, m in enumerate(urut, 1)])))
            p = ctx.ask("Nomor model yang dipakai untuk screening (Enter = batal): ").strip()
            if p.isdigit() and 1 <= int(p) <= len(urut):
                m = urut[int(p) - 1]
                if ctx.ask(f"Ubah ollama_model ke {m}? [y/n] (Enter = n): ").strip().lower() == "y":
                    S._tulis_config(ctx, {"ollama_model": m})
                    ctx.say(ui.sukses(f"Model aktif: {m}. Config diperbarui (cadangan disimpan)."))
    elif pilih == "5":
        d = _pilih_run(ctx, project)
        if d:
            siapkan_pembanding(ctx, project, d)
            laporan(ctx, d)
    elif pilih == "6":
        n = _tanya_angka(ctx, "Jumlah entri dalam pool (Enter = 200): ", 200)
        seed = _tanya_seed(ctx)
        folder, jml = siapkan_pool(ctx, project, n, seed)
        ctx.say(ui.sukses(f"Pool dibuat: {n} entri (seed {seed}) dalam {jml} batch di:"))
        ctx.say(f"  {folder}")
        ctx.say("Langkah:")
        ctx.say("  a. Salin isi BATCH_01.txt ke GPT-6 Extra High (satu batch per permintaan).")
        ctx.say("  b. Simpan jawabannya di JAWABAN_01.txt (format ID,y|t|r). Ulangi untuk batch berikutnya.")
        ctx.say("  c. Kembali ke menu ini, pilih 7 untuk membaca semua jawaban.")
    elif pilih == "7":
        jml, belum = baca_pool(ctx, project)
        ctx.say(ui.sukses(f"Label GPT-6 terbaca: Y={jml['Y']}  T={jml['T']}  R={jml['R']}"))
        if belum:
            ctx.say(ui.peringatan(f"{len(belum)} entri belum dijawab (contoh: {', '.join(belum[:5])})."))
    elif pilih == "0" or pilih == "":
        return False
    else:
        ctx.say(ui.peringatan("Pilihan tidak dikenal."))
