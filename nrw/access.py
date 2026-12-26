# -*- coding: utf-8 -*-
"""Akses open access yang sah + alih-akses manual ke browser.

TIDAK ADA bypass: CAPTCHA, login, paywall, kebijakan robots.txt, dan kontrol akses lain tidak pernah dilewati.
Bila sebuah URL meminta interaksi manusia, program membuka browser default, memberi instruksi, menunggu Enter,
lalu mencatat hasil. Program tidak membaca, menebak, atau menyelesaikan CAPTCHA.
"""
from __future__ import annotations

import csv
import io
import os
import re
import shutil
import time
import urllib.parse
import urllib.robotparser
from pathlib import Path
from typing import Optional

from .common import Ctx, WorkbenchError, now_iso, read_csv_rows, safe_filename, sha256_file
from . import search as S
from . import ui

MANUAL_LOG_FIELDS = ["time", "record_id", "url", "event", "outcome", "pdf_path", "reason", "note"]
DL_LOG_FIELDS = ["time", "record_id", "title", "url", "result", "reason", "path", "bytes", "sha256"]
BLOCK_MARKERS = [b"captcha", b"g-recaptcha", b"h-captcha", b"cf-chl", b"just a moment", b"attention required", b"cloudflare",
                 b"are you a robot", b"verify you are human", b"access denied", b"sign in", b"log in to", b"login", b"institutional access",
                 b"purchase", b"subscribe", b"paywall", b"proof of work", b"pow challenge"]


def robots_allows(ctx: Ctx, url: str) -> tuple[bool, str]:
    if not ctx.config.get("respect_robots_txt", True):
        return True, ""
    u = urllib.parse.urlparse(url)
    host = f"{u.scheme}://{u.netloc}"
    rp = ctx._robots_cache.get(host)
    if rp is None:
        rp = urllib.robotparser.RobotFileParser()
        status, _, body, _, err = ctx.http_get(host + "/robots.txt", accept="text/plain", retries=0, timeout=15)
        if status == 200:
            rp.parse(body.decode("utf-8", "ignore").splitlines())
        elif status in (401, 403):
            rp.disallow_all = True
        else:
            rp.allow_all = True  # robots.txt tidak ada/tak terjangkau
        ctx._robots_cache[host] = rp
    ok = rp.can_fetch(ctx.user_agent(), url) or rp.can_fetch("*", url)
    return ok, "" if ok else "robots.txt melarang pengambilan otomatis"


def classify_response(status: int, ctype: str, body: bytes, err: str) -> tuple[str, str]:
    """Kembalikan (hasil, alasan): 'pdf' | 'manual' | 'failed'."""
    if body[:5] == b"%PDF-":
        return "pdf", ""
    if status in (401, 402, 403, 429) or status == 407:
        return "manual", f"HTTP {status} (butuh akses/interaksi manual atau pembatasan laju)"
    head = body[:6000].lower()
    if status == 200 and ("html" in (ctype or "").lower() or head.lstrip().startswith(b"<")):
        hits = [m.decode() for m in BLOCK_MARKERS if m in head]
        if hits:
            return "manual", f"halaman HTML berisi penanda pemeriksaan/login/paywall: {', '.join(hits[:3])}"
        return "manual", "URL mengembalikan halaman HTML, bukan PDF langsung (kemungkinan halaman landing; buka manual)"
    if status == 0:
        return "failed", err or "tidak ada respons"
    return "failed", err or f"HTTP {status}, bukan PDF"


def candidate_urls(ctx: Ctx, rec: dict, use_unpaywall: bool = True) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if rec.get("oa_pdf_url"):
        urls.append((rec["oa_pdf_url"], rec.get("oa_pdf_source") or "metadata"))
    for u in (rec.get("extra_pdf_urls") or "").split("|"):
        if u and u not in [x[0] for x in urls] and rec.get("oa_status") in ("gold", "green", "hybrid", "bronze", "diamond", "open"):
            urls.append((u, "openalex.locations"))
    if use_unpaywall and rec.get("doi") and not urls and not ctx.dry_run:
        mail = ctx.contact_email()
        if mail:
            status, _, body, _, err = ctx.http_get(f"https://api.unpaywall.org/v2/{urllib.parse.quote(rec['doi'])}", {"email": mail})
            if status == 200:
                import json
                try:
                    d = json.loads(body.decode("utf-8", "ignore"))
                    loc = d.get("best_oa_location") or {}
                    if loc.get("url_for_pdf"):
                        urls.append((loc["url_for_pdf"], "unpaywall"))
                except ValueError:
                    pass
        else:
            ctx.say("   (Unpaywall dilewati: layanan itu mewajibkan email. Isi lewat menu Kunci dan email.)")
    return urls


def nama_harvard(nomor, rec: dict) -> str:
    """Nama berkas gaya Harvard, bernomor seragam: '001 Surname et al. (2020) Judul.pdf'."""
    authors = (rec.get("authors") or "").strip()
    first = authors.split(",")[0].strip() if authors else ""
    toks = first.split()
    if len(toks) >= 2 and len(toks[-1].rstrip(".")) <= 2:
        surname = toks[0]  # format Crossref: "Family I" (inisial di belakang)
    else:
        surname = toks[-1] if toks else "Anon"  # format nama lengkap: "Given Family"
    penulis = surname + (" et al." if "et al" in authors else "")
    tahun = str(rec.get("year") or "n.d.")
    judul = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", rec.get("title") or "Tanpa judul")
    judul = re.sub(r"\s+", " ", judul).strip(" .")[:90]
    nama = f"{int(nomor):03d} {penulis} ({tahun}) {judul}.pdf"
    return re.sub(r"[^\w\s().,&'\-]", "", nama)


def pdf_dest(project: Path, rec: dict, folder: str = "DOWNLOADED_OA", nomor: Optional[int] = None) -> Path:
    if nomor is not None:
        name = nama_harvard(nomor, rec)
    else:
        first = (rec.get("authors") or "anon").split(",")[0].split()[0] if rec.get("authors") else "anon"
        name = f"{safe_filename(first, 20)}_{rec.get('year') or 'nd'}_{rec['record_id']}.pdf"
    return Path(project) / "03_SOURCES" / folder / name


def download_one(ctx: Ctx, project: Path, rec: dict, url: str, folder: str = "DOWNLOADED_OA", nomor: Optional[int] = None) -> tuple[str, str, Optional[Path]]:
    dest = pdf_dest(project, rec, folder, nomor)
    if dest.exists():
        return "downloaded", "sudah ada (tidak diunduh ulang)", dest
    ok, why = robots_allows(ctx, url)
    if not ok:
        return "manual", why, None
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan mengunduh {url} -> {dest}")
        return "dry_run", "", None
    max_mb = int(ctx.config.get("max_download_mb", 80))
    status, ctype, body, final, err = ctx.http_get(url, accept="application/pdf,*/*;q=0.5", max_bytes=max_mb * 1024 * 1024, timeout=60)
    res, reason = classify_response(status, ctype, body, err)
    if res != "pdf":
        return res, reason, None
    ctx.write_bytes(dest, body, backup=False)
    return "downloaded", "", dest


def append_csv(ctx: Ctx, path: Path, fields: list[str], rows: list[dict]) -> None:
    existing: list[dict] = []
    if Path(path).exists() and not ctx.dry_run:
        _, existing = read_csv_rows(path)
    ctx.write_csv(path, fields, existing + rows)


def buka_folder(ctx: Ctx, folder: Path) -> None:
    """Membuka folder di Windows Explorer. Di sistem lain hanya menampilkan lokasinya."""
    ctx.say(f"Folder: {folder}")
    if ctx.dry_run or os.name != "nt":
        return
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
    except OSError as e:
        ctx.say(f"(folder tidak bisa dibuka otomatis: {e})")


def download_candidates(ctx: Ctx, project: Path, limit: int = 50, record_ids: Optional[list[str]] = None, use_unpaywall: bool = True) -> dict:
    """Unduh hanya PDF langsung yang sah. Kegagalan/penghalang dicatat, tidak ada upaya bypass.
    Setiap sesi unduh memakai folder sendiri (03_SOURCES/DOWNLOADED_OA/SESI_<waktu>)."""
    project = Path(project)
    master = S.load_master(project)
    if not master:
        raise WorkbenchError("CANDIDATES_MASTER.csv belum ada. Jalankan pencarian dahulu.")
    nomor_map = {r["record_id"]: i + 1 for i, r in enumerate(master)}
    sesi = time.strftime("SESI_%Y%m%d_%H%M%S")
    folder = f"DOWNLOADED_OA/{sesi}"

    def eligible(r: dict) -> bool:
        if record_ids:
            return r["record_id"] in record_ids
        if r["access_status"] in ("oa_pdf_candidate", "pmc_fulltext_candidate"):
            return True
        return r["access_status"] == "metadata_only" and use_unpaywall and bool(r.get("doi")) and bool(ctx.contact_email())
    todo = [r for r in master if eligible(r)][:limit]
    log: list[dict] = []
    gagal: list[dict] = []
    summary = {"downloaded": 0, "manual": 0, "failed": 0, "skipped": 0}
    for r in todo:
        urls = candidate_urls(ctx, r, use_unpaywall)
        if not urls:
            summary["skipped"] += 1
            gagal.append({"record_id": r["record_id"], "judul": r["title"], "doi": r.get("doi", ""), "url": "", "status": "tidak ada tautan PDF", "alasan": "metadata tidak memuat tautan PDF langsung"})
            continue
        ctx.say(f"- {r['record_id']} {r['title'][:70]}")
        outcome, reason, path, used = "failed", "tidak ada URL", None, ""
        for url, src in urls:
            outcome, reason, path = download_one(ctx, project, r, url, folder, nomor_map.get(r["record_id"]))
            used = url
            if outcome in ("downloaded", "manual", "dry_run"):
                break
        log.append({"time": now_iso(), "record_id": r["record_id"], "title": r["title"][:120], "url": used, "result": outcome, "reason": reason,
                    "path": str(path or ""), "bytes": path.stat().st_size if path and path.exists() else "", "sha256": sha256_file(path) if path and path.exists() else ""})
        if outcome == "downloaded":
            r["access_status"] = "downloaded"
            r["pdf_path"] = str(path.relative_to(project)) if path else ""
            summary["downloaded"] += 1
        else:
            r["notes"] = (r.get("notes", "") + f" [{now_iso()}] {outcome}: {reason}").strip()
            if outcome == "manual":
                r["access_status"] = "manual_access_required"
                summary["manual"] += 1
            elif outcome == "failed":
                summary["failed"] += 1
            gagal.append({"record_id": r["record_id"], "judul": r["title"], "doi": r.get("doi", ""), "url": used,
                          "status": {"manual": "perlu unduh manual", "failed": "gagal"}.get(outcome, outcome), "alasan": reason})
        time.sleep(0 if ctx.dry_run else 1.0)  # jeda sopan antarunduhan
    if not ctx.dry_run:
        S.save_master(ctx, project, master)
    dest_sesi = project / "03_SOURCES" / folder
    append_csv(ctx, project / "03_SOURCES" / "OA_DOWNLOAD_LOG.csv", DL_LOG_FIELDS, log)
    if gagal and not ctx.dry_run:
        dest_sesi.mkdir(parents=True, exist_ok=True)
        ctx.write_csv(dest_sesi / "TIDAK_TERUNDUH.csv", ["record_id", "judul", "doi", "url", "status", "alasan"], gagal)
    md = ["# Log unduhan OA", "", f"Dibuat: {now_iso()}", "",
          "Program hanya mengunduh tautan PDF langsung yang disediakan metadata. Program tidak melewati CAPTCHA, login, paywall, robots.txt, atau kontrol akses lain.",
          f"Sesi: {sesi}", f"Berhasil: {summary['downloaded']} | Perlu unduh manual: {summary['manual']} | Gagal: {summary['failed']} | Tanpa tautan: {summary['skipped']}"]
    if not ctx.dry_run:
        ctx.write_text(project / "03_SOURCES" / "OA_DOWNLOAD_README.md", "\n".join(md) + "\n", backup=True)
    ctx.say(ringkas_hasil(summary))
    if summary["downloaded"] and not ctx.dry_run:
        buka_folder(ctx, dest_sesi)
    if gagal:
        ctx.say(f"Tidak terunduh: {len(gagal)} entri, dicatat di {dest_sesi / 'TIDAK_TERUNDUH.csv'}")
    return {**summary, "folder": str(dest_sesi), "tidak_terunduh": len(gagal)}


def ringkas_hasil(s: dict) -> str:
    return (f"Hasil sesi unduh: berhasil {s['downloaded']}, perlu unduh manual {s['manual']}, "
            f"gagal {s['failed']}, tanpa tautan {s['skipped']}.")


def perlu_manual(master: list[dict], project: Path) -> list[dict]:
    """Rekaman yang perlu diambil lewat browser: yang ditandai manual, ditambah semua studi Y yang belum punya PDF.
    Tanpa ini, studi Y yang hanya punya metadata tidak pernah ditawarkan di menu mana pun."""
    from . import rob
    y = {k for k, v in rob.muat_log_terbaru(project).items() if v["keputusan"] == "Y"}
    antre = [r for r in master if r["access_status"] == "manual_access_required" or (r["record_id"] in y and r["access_status"] != "downloaded")]
    return sorted(antre, key=lambda r: r["record_id"] not in y)          # studi Y lebih dulu


def manual_queue(project: Path) -> list[dict]:
    return perlu_manual(S.load_master(project), project)


def best_manual_url(rec: dict) -> str:
    if rec.get("doi"):
        return f"https://doi.org/{rec['doi']}"
    for k in ("oa_fulltext_url", "landing_url", "oa_pdf_url"):
        if rec.get(k):
            return rec[k]
    return ""


_STOP = {"with", "from", "that", "this", "their", "study", "review", "effect", "effects", "using", "based",
         "among", "between", "into", "analysis", "clinical", "trial", "trials", "patients", "the", "and", "for"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def cocok_pdf(nama_file: str, antrean: list[dict]) -> tuple[Optional[dict], float]:
    """Cocokkan nama berkas PDF ke rekaman antrean: DOI (paling kuat) lalu kemiripan judul.
    Mengembalikan (rekaman, skor). Rekaman None jika ambigu atau skor rendah."""
    fn_compact = re.sub(r"[^a-z0-9]", "", nama_file.lower())
    fn_words = set(_norm(Path(nama_file).stem).split())
    skor_terbaik, rec_terbaik, skor_kedua = 0.0, None, 0.0
    for r in antrean:
        doi_c = re.sub(r"[^a-z0-9]", "", (r.get("doi") or "").lower())
        if doi_c and len(doi_c) >= 8 and doi_c in fn_compact:
            s = 1.0
        else:
            kata = {w for w in _norm(r.get("title", "")).split() if len(w) > 3 and w not in _STOP}
            s = len(kata & fn_words) / len(kata) if kata else 0.0
        if s > skor_terbaik:
            skor_kedua, skor_terbaik, rec_terbaik = skor_terbaik, s, r
        elif s > skor_kedua:
            skor_kedua = s
    if rec_terbaik is not None and skor_terbaik >= 0.6 and (skor_terbaik - skor_kedua >= 0.1 or skor_terbaik == 1.0):
        return rec_terbaik, skor_terbaik
    return None, skor_terbaik


def _pdf_baru(folder: Path, sejak: float) -> list[Path]:
    hasil = []
    for p in sorted(Path(folder).glob("*.pdf")):
        try:
            if p.stat().st_mtime >= sejak and p.stat().st_size > 0:
                with open(p, "rb") as f:
                    if f.read(5) == b"%PDF-":
                        hasil.append(p)
        except OSError:
            continue
    return hasil


def _tanya_mode(ctx: Ctx) -> str:
    ctx.say("\n".join(ui.menu([
        ("1", "Satu per satu: browser dibuka per rekaman, Anda tekan Enter setelah selesai"),
        ("2", "Pindai folder Unduhan otomatis: buka semua, tekan Enter sekali di akhir"),
        ("", ""),
        ("0", "Batal"),
    ])))
    return ctx.ask("Pilih cara mengambil PDF manual [0-2]: ").strip()


def run_manual_queue(ctx: Ctx, project: Path, only_id: Optional[str] = None, limit: int = 10,
                     mode: Optional[str] = None, folder: Optional[str] = None) -> int:
    """Antrean akses manual. Mode dan folder ditanyakan SEKALI di awal; tidak ada pertanyaan per rekaman
    selain Enter (mode 1). PDF baru di folder dicocokkan otomatis, disalin, dan diberi nama Harvard.
    Rekaman yang tidak terambil dicatat di TIDAK_TERUNDUH.csv (sesi ini)."""
    project = Path(project)
    master = S.load_master(project)
    nomor_map = {r["record_id"]: i + 1 for i, r in enumerate(master)}
    queue = [r for r in perlu_manual(master, project) if not only_id or r["record_id"] == only_id]
    if only_id and not queue:
        queue = [r for r in master if r["record_id"] == only_id]
    if not queue:
        ctx.say("Antrean browser manual kosong.")
        return 0
    queue = queue[:limit]
    mode = mode if mode is not None else _tanya_mode(ctx)
    if mode == "0" or mode == "":
        ctx.say(ui.info("Dibatalkan. Antrean tetap."))
        return 0
    if mode not in ("1", "2"):
        ctx.say(ui.peringatan("Pilihan tidak dikenal. Antrean tetap."))
        return 0
    default = str(Path.home() / "Downloads")
    if folder is None:
        folder = ctx.ask(f"Folder tempat browser menyimpan unduhan [{default}]: ").strip().strip('"') or default
    folder_p = Path(folder)
    sesi = time.strftime("SESI_%Y%m%d_%H%M%S")
    tujuan = f"MANUAL_DOWNLOADS/{sesi}"
    ctx.say(f"{len(queue)} rekaman diproses. Folder pindai: {folder_p}")
    mulai = time.time()
    for i, r in enumerate(queue, 1):
        url = best_manual_url(r)
        ctx.say(f"\n[{i}/{len(queue)}] {r.get('record_id')} — {r.get('title', '')[:90]}")
        ctx.say(f"URL: {url or '(tidak ada URL)'}")
        if url and not ctx.dry_run:
            ctx.open_url(url)
        if mode == "1" and not ctx.dry_run:
            ctx.ask("Selesaikan di browser (CAPTCHA/login/persetujuan Anda sendiri), lalu tekan Enter... ")
    if mode == "2" and not ctx.dry_run:
        ctx.ask("\nSelesaikan semua di browser, lalu tekan Enter sekali untuk memindai folder... ")
    if ctx.dry_run:
        ctx.say("[DRY-RUN] pemindaian folder dan pencocokan dilewati.")
        return len(queue)

    baru = _pdf_baru(folder_p, mulai - 5)
    sisa = {r["record_id"]: r for r in queue}
    catatan: list[dict] = []
    tidak_cocok: list[Path] = []
    for p in baru:
        rec, skor = cocok_pdf(p.name, list(sisa.values()))
        if rec is None:
            tidak_cocok.append(p)
            continue
        outcome, pdf_path, reason = _adopt_pdf(ctx, project, rec, p, tujuan, nomor_map.get(rec["record_id"]))
        catatan.append({"time": now_iso(), "record_id": rec["record_id"], "url": best_manual_url(rec), "event": f"pindai {folder_p.name}; cocok skor {skor:.2f}",
                        "outcome": outcome, "pdf_path": pdf_path, "reason": reason, "note": f"berkas asli: {p.name}"})
        if outcome == "downloaded":
            sisa.pop(rec["record_id"], None)
            ctx.say(ui.sukses(f"{rec['record_id']} <- {p.name}"))
        else:
            ctx.say(ui.peringatan(f"{p.name}: {reason}"))
    for p in tidak_cocok:
        ctx.say(ui.info(f"Tidak cocok otomatis: {p.name}"))
        jawab = ctx.ask(f"  Ketik ID rekaman untuk '{p.name}', atau Enter untuk lewati: ").strip()
        if jawab and jawab in sisa:
            rec = sisa[jawab]
            outcome, pdf_path, reason = _adopt_pdf(ctx, project, rec, p, tujuan, nomor_map.get(jawab))
            catatan.append({"time": now_iso(), "record_id": jawab, "url": best_manual_url(rec), "event": "dipilih pengguna",
                            "outcome": outcome, "pdf_path": pdf_path, "reason": reason, "note": f"berkas asli: {p.name}"})
            if outcome == "downloaded":
                sisa.pop(jawab, None)
    gagal: list[dict] = []
    for r in queue:
        if r["record_id"] in sisa:
            alasan = "PDF tidak terdeteksi di folder unduhan (akses tidak tersedia atau belum diunduh)"
            catatan.append({"time": now_iso(), "record_id": r["record_id"], "url": best_manual_url(r), "event": "pindai",
                            "outcome": "manual_access_required", "pdf_path": "", "reason": alasan, "note": ""})
            gagal.append({"record_id": r["record_id"], "judul": r.get("title", ""), "doi": r.get("doi", ""), "url": best_manual_url(r),
                          "status": "belum terambil", "alasan": alasan})
        r["notes"] = (r.get("notes", "") + f" [{now_iso()}] pindai manual: {'diambil' if r['record_id'] not in sisa else 'belum'}").strip()
    if catatan:
        append_csv(ctx, project / "03_SOURCES" / "MANUAL_ACCESS_LOG.csv", MANUAL_LOG_FIELDS, catatan)
    dest = project / "03_SOURCES" / tujuan
    if gagal:
        dest.mkdir(parents=True, exist_ok=True)
        ctx.write_csv(dest / "TIDAK_TERUNDUH.csv", ["record_id", "judul", "doi", "url", "status", "alasan"], gagal)
    S.save_master(ctx, project, master)
    diambil = len(queue) - len(sisa)
    ctx.say(ui.sukses(f"Manual: {diambil} diambil, {len(sisa)} belum terambil."))
    if gagal:
        ctx.say(ui.info(f"Daftar belum terambil: {dest / 'TIDAK_TERUNDUH.csv'}"))
    if diambil:
        buka_folder(ctx, dest)
    return len(queue)


def _adopt_pdf(ctx: Ctx, project: Path, rec: dict, p: Path, tujuan: str = "MANUAL_DOWNLOADS",
               nomor: Optional[int] = None) -> tuple[str, str, str]:
    """Salin PDF pengguna ke folder sesi dengan nama Harvard (berkas asli tidak diubah atau dipindah)."""
    if not p.exists() or p.suffix.lower() != ".pdf":
        return "manual_access_required", "", f"file tidak ditemukan atau bukan PDF: {p}"
    with open(p, "rb") as f:
        if f.read(5) != b"%PDF-":
            return "manual_access_required", "", "file tidak berisi header PDF yang valid"
    dest = pdf_dest(project, rec, tujuan, nomor)
    if dest.exists():
        return "downloaded", str(dest.relative_to(project)), "sudah ada"
    ctx.mkdir(dest.parent)
    ctx.copy_file(p, dest)
    rec["access_status"] = "downloaded"
    rec["pdf_path"] = str(dest.relative_to(project)) if not ctx.dry_run else str(dest)
    return "downloaded", rec["pdf_path"], ""
