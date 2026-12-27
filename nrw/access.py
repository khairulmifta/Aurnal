# -*- coding: utf-8 -*-
"""Unduhan PDF open access yang sah, dan bantuan untuk PDF yang harus diambil lewat browser.

TIDAK ADA bypass: CAPTCHA, login, paywall, robots.txt, dan kontrol akses lain tidak pernah dilewati.
Semua PDF disimpan di satu folder (03_SOURCES/PDF) dengan nama pendek berawalan ID studi. PDF yang diambil sendiri dikenali dari
isinya (DOI dan judul di halaman pertama), bukan dari nama berkasnya. Setiap langkah aman dihentikan dan dilanjutkan."""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.robotparser
from pathlib import Path
from typing import Optional

from .common import Ctx, WorkbenchError, now_iso, sha256_file
from . import berkas, keputusan, proses, ui
from . import search as S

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
    if use_unpaywall and rec.get("doi") and not ctx.dry_run and ctx.contact_email():
        status, _, body, _, _ = ctx.http_get(f"https://api.unpaywall.org/v2/{urllib.parse.quote(rec['doi'])}", {"email": ctx.contact_email()})
        if status == 200:
            try:
                d = json.loads(body.decode("utf-8", "ignore"))
                for loc in [d.get("best_oa_location") or {}, *(d.get("oa_locations") or [])]:
                    if loc.get("url_for_pdf") and loc["url_for_pdf"] not in [x[0] for x in urls]:
                        urls.append((loc["url_for_pdf"], "unpaywall"))
            except ValueError:
                pass
    halaman = rec.get("oa_fulltext_url") or rec.get("landing_url") or (f"https://doi.org/{rec['doi']}" if rec.get("doi") else "")
    if halaman and "pubmed.ncbi" not in halaman and (rec.get("oa_status") not in ("closed", "") or not urls):
        urls.append((halaman, "halaman artikel"))              # banyak jurnal OJS menyebut alamat PDF-nya di halaman artikel
    return urls[:5]


def pdf_di_halaman(body: bytes, alamat: str) -> str:
    """Alamat PDF yang dinyatakan jurnal sendiri di halaman artikelnya (meta citation_pdf_url). Kosong bila tidak ada."""
    m = re.search(rb"<meta[^>]+name=[\"']citation_pdf_url[\"'][^>]*content=[\"']([^\"']+)", body, re.I) or \
        re.search(rb"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*name=[\"']citation_pdf_url", body, re.I)
    return urllib.parse.urljoin(alamat, m.group(1).decode("utf-8", "ignore").replace("&amp;", "&")) if m else ""


def download_one(ctx: Ctx, project: Path, rec: dict, url: str) -> tuple[str, str, Optional[Path]]:
    dest = berkas.tujuan_pdf(project, rec)
    if dest.exists():
        return "downloaded", "sudah ada", dest
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan mengunduh {url} -> {dest}")
        return "dry_run", "", None
    batas = int(ctx.config.get("max_download_mb", 80)) * 1024 * 1024
    for langkah in range(2):                                     # alamat dari metadata, lalu alamat PDF yang disebut halamannya
        ok, why = robots_allows(ctx, url)
        if not ok:
            return "manual", why, None
        status, ctype, body, final, err = ctx.http_get(url, accept="application/pdf,*/*;q=0.5", max_bytes=batas, timeout=60)
        res, reason = classify_response(status, ctype, body, err)
        if res == "pdf":
            ctx.write_bytes(dest, body, backup=False)
            return "downloaded", "", dest
        lain = pdf_di_halaman(body, final or url) if status == 200 and langkah == 0 else ""
        if not lain or lain == url:
            return res, reason, None
        url = lain
    return res, reason, None


# (kode, keterangan untuk pengguna, pola di alasan teknis)
SEBAB = [("SITUS_MATI", "Situs tidak bisa dihubungi", r"getaddrinfo|WinError|timed? ?out|URLError|HTTP 5\d\d|tidak ada respons|RemoteDisconnected|Connection"),
         ("SERTIFIKAT", "Sertifikat keamanan situs bermasalah, buka lewat browser", r"CERTIFICATE"),
         ("ROBOTS", "Situs melarang unduhan otomatis, buka lewat browser", r"robots"),
         ("AKSES", "Situs meminta akses, login, atau pemeriksaan manusia", r"HTTP 40[1-37]|HTTP 429|penanda pemeriksaan"),
         ("HALAMAN", "Tautannya menuju halaman artikel, bukan PDF", r"halaman HTML"),
         ("HILANG", "PDF tidak ditemukan di alamatnya", r"HTTP 404|HTTP 410"), ("TANPA_TAUTAN", "Tidak ada tautan PDF di metadata", r"tidak (?:ada|memuat) .*(?:URL|tautan)")]
ALASAN_PENGGUNA = [("SITUS_MATI", "Situsnya mati"), ("BERBAYAR", "Berbayar atau butuh langganan"), ("TIDAK_ADA", "PDF-nya tidak tersedia di mana pun"),
                   ("SALAH_ARTIKEL", "Tautannya menuju artikel lain"), ("NANTI", "Belum sempat, coba lagi nanti"), ("LAIN", "Alasan lain")]
AKHIR = {"BERBAYAR", "TIDAK_ADA"}                                 # tidak ditawarkan lagi, kecuali diminta
STATUS_F = Path("03_SOURCES") / "STATUS_PDF.jsonl"
BELUM_F = Path("03_SOURCES") / "BELUM_ADA_PDF.csv"


def sebab(alasan: str) -> tuple[str, str]:
    """Alasan teknis menjadi (kode, kalimat yang bisa dimengerti)."""
    pola = sorted(SEBAB, key=lambda x: x[0] != "SERTIFIKAT")
    return next(((k, t) for k, t, p in pola if re.search(p, alasan or "", re.I)), ("LAIN", alasan or "alasan tidak diketahui"))


def catat_status(ctx: Ctx, p: Path, rid: str, kode: str, ket: str, oleh: str) -> None:
    if ctx.dry_run:
        return
    f = Path(p) / STATUS_F
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as h:
        h.write(json.dumps({"waktu": now_iso(), "record_id": rid, "kode": kode, "keterangan": ket, "oleh": oleh}, ensure_ascii=False) + "\n")


def baca_status(p: Path) -> dict:
    f, out = Path(p) / STATUS_F, {}
    for b in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        try:
            e = json.loads(b)
            out[e["record_id"]] = e
        except (ValueError, KeyError):
            continue
    return out


def studi_lolos(p: Path) -> list[str]:
    return [k for k, v in keputusan.terbaru(p).items() if v["keputusan"] == "Y"]


def belum_punya(p: Path) -> list[dict]:
    """Studi yang lolos tetapi belum punya PDF maupun teks, dengan alasan terakhirnya. Selalu dihitung dari isi folder."""
    ada, status, hasil = berkas.indeks_pdf(p), baca_status(p), []
    y = set(studi_lolos(p))
    for r in S.load_master(p):
        rid = r["record_id"]
        if rid in y and rid not in ada and not berkas.cari_teks_file(p, rid):
            e = status.get(rid, {})
            hasil.append({**r, "url": best_manual_url(r), "kode": e.get("kode", "BELUM"), "keterangan": e.get("keterangan", "Belum dicoba"), "oleh": e.get("oleh", "")})
    return hasil


def tulis_belum(ctx: Ctx, p: Path) -> list[dict]:
    """Perbarui BELUM_ADA_PDF.csv: satu daftar yang selalu sesuai keadaan sekarang."""
    from .rob import tulis_csv
    sisa = belum_punya(p)
    if not ctx.dry_run:
        tulis_csv(Path(p) / BELUM_F, ["record_id", "title", "authors", "year", "doi", "url", "keterangan"], sisa)
    return sisa


def tambah_csv(ctx: Ctx, path: Path, fields: list[str], rows: list[dict]) -> None:
    """Tambah baris tanpa menulis ulang seluruh berkas. Log yang sedang terbuka di Excel tidak menghentikan unduhan."""
    if ctx.dry_run or not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    baru = not path.exists()
    try:
        with path.open("a", encoding="utf-8-sig" if baru else "utf-8", newline="") as h:
            w = csv.DictWriter(h, fieldnames=fields, extrasaction="ignore")
            if baru:
                w.writeheader()
            w.writerows(rows)
    except PermissionError:
        ctx.say(ui.peringatan(f"{path.name} sedang dibuka di program lain, jadi barisnya tidak tercatat di sana."))


def buka_folder(ctx: Ctx, folder: Path) -> None:
    """Membuka folder di Windows Explorer. Di sistem lain hanya menampilkan lokasinya."""
    ctx.say(f"Folder: {folder}")
    if ctx.dry_run or os.name != "nt":
        return
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
    except OSError as e:
        ctx.say(f"(folder tidak bisa dibuka otomatis: {e})")


def _sesuaikan_master(ctx: Ctx, p: Path, master: list[dict]) -> int:
    """Samakan status di master dengan isi folder. PDF yang ada di disk tidak pernah dianggap belum ada."""
    ada, n = berkas.indeks_pdf(p), 0
    for r in master:
        f = ada.get(r["record_id"])
        if f:
            rel = str(f.relative_to(p)) if Path(p) in f.parents else str(f)
            if r["access_status"] != "downloaded" or r["pdf_path"] != rel:
                r["access_status"], r["pdf_path"], n = "downloaded", rel, n + 1
        elif r["access_status"] == "downloaded":
            r["access_status"], n = "manual_access_required", n + 1
    return n


def download_candidates(ctx: Ctx, project: Path, limit: int = 0, record_ids: Optional[list[str]] = None, use_unpaywall: bool = True) -> dict:
    """Unduh PDF langsung yang sah untuk studi yang diminta. limit 0 = semua. Yang sudah punya PDF dilewati.
    Hasil dicatat setelah setiap studi, jadi bisa dihentikan dengan Ctrl+C dan dilanjutkan."""
    project = Path(project)
    master = S.load_master(project)
    if not master:
        raise WorkbenchError("CANDIDATES_MASTER.csv belum ada. Jalankan pencarian dahulu.")
    ada, minta = berkas.indeks_pdf(project), set(record_ids or [])
    if minta:
        todo = [r for r in master if r["record_id"] in minta and r["record_id"] not in ada]
    else:
        todo = [r for r in master if r["access_status"] in ("oa_pdf_candidate", "pmc_fulltext_candidate") and r["record_id"] not in ada]
    todo = todo[:limit] if limit else todo
    if use_unpaywall and todo and not ctx.contact_email():
        ctx.say(ui.info("Unpaywall dilewati karena email kontak belum diisi (menu Kunci dan email). Mengisinya menambah peluang PDF ditemukan."))
    s = {"downloaded": 0, "manual": 0, "failed": 0, "skipped": 0}
    try:
        for i, r in enumerate(todo, 1):
            ctx.say(f"\n{ui.warnai(f'[{i}/{len(todo)}]', 'bold', 'cyan')} {r['title'][:ui.lebar() - 14]}")
            outcome, reason, path, used = "skipped", "tidak ada tautan PDF di metadata", None, ""
            for url, _ in candidate_urls(ctx, r, use_unpaywall):
                hasil, alasan, path = download_one(ctx, project, r, url)
                if hasil == "downloaded" or outcome != "manual":     # alasan yang bisa ditindaklanjuti didahulukan
                    outcome, reason, used = hasil, alasan, url
                if hasil in ("downloaded", "dry_run"):
                    break
            tambah_csv(ctx, project / "03_SOURCES" / "OA_DOWNLOAD_LOG.csv", DL_LOG_FIELDS, [{
                "time": now_iso(), "record_id": r["record_id"], "title": r["title"][:120], "url": used, "result": outcome, "reason": reason,
                "path": str(path or ""), "bytes": path.stat().st_size if path else "", "sha256": sha256_file(path) if path else ""}])
            if outcome == "dry_run":
                continue
            s[outcome] = s.get(outcome, 0) + 1
            if outcome == "downloaded":
                r["access_status"], r["pdf_path"] = "downloaded", str(path.relative_to(project))
                ctx.say("       " + ui.warnai("terunduh", "hijau"))
            else:
                kode, ket = sebab(reason)
                r["notes"] = (r.get("notes", "") + f" [{now_iso()}] {outcome}: {reason}").strip()
                r["access_status"] = "manual_access_required"
                catat_status(ctx, project, r["record_id"], kode, ket, "program")
                ctx.say("       " + ui.warnai("belum: ", "kuning") + ui.redup(ket))
            time.sleep(0 if ctx.dry_run or ctx._http_get else 1.0)    # jeda sopan antarunduhan
    except KeyboardInterrupt:
        ctx.say("\n" + ui.info("Dihentikan. Yang sudah terunduh tetap tersimpan. Pilih menu ini lagi untuk melanjutkan."))
    finally:
        if not ctx.dry_run:
            _sesuaikan_master(ctx, project, master)
            S.save_master(ctx, project, master)
    sisa = tulis_belum(ctx, project)
    ctx.say(ui.bagian("Hasil unduhan"))
    ctx.say(ringkas_hasil(s))
    if sisa:
        ctx.say(ui.info(f"{len(sisa)} studi yang lolos masih belum punya PDF. Daftar judul, DOI, dan alasannya: {BELUM_F}"))
    if not ctx.dry_run:
        proses.catat(ctx, project, "Unduh PDF", "Unduhan otomatis", ringkas_hasil(s).strip() + f" Sisa {len(sisa)}.")
    return {**s, "folder": str(project / berkas.PDF_DIR), "tidak_terunduh": s["manual"] + s["failed"] + s["skipped"], "sisa": len(sisa)}


def ringkas_hasil(s: dict) -> str:
    return f"  {s['downloaded']} terunduh, {s['manual']} perlu dibuka di browser, {s['failed']} gagal, {s['skipped']} tanpa tautan."


def unduh(ctx: Ctx, p: Path, boleh: list[str], use_unpaywall: bool = True, limit: int = 0) -> None:
    """Menu unduh: selalu menampilkan apa yang sudah ada, dan menawarkan melanjutkan sisanya."""
    ada = berkas.indeks_pdf(p)
    kurang = [r for r in boleh if r not in ada]
    status = baca_status(p)
    baru = [r for r in kurang if r not in status]
    ctx.say(ui.info(f"{len(boleh)} studi dipilih: {len(boleh) - len(kurang)} sudah punya PDF, {len(baru)} belum dicoba, {len(kurang) - len(baru)} pernah gagal."))
    if not kurang:
        ctx.say(ui.sukses("Semua studi sudah punya PDF."))
        return
    if baru and len(baru) < len(kurang):
        from .screen import _pilih
        j = _pilih(ctx, "Unduh yang mana?", [(f"Lanjutkan {len(baru)} yang belum dicoba", ""), (f"Coba semua {len(kurang)} yang belum ada", "Termasuk yang pernah gagal, misalnya karena situsnya sedang mati.")])
        if j == "0":
            return
        kurang = baru if j == "1" else kurang
    ctx.say(ui.redup("  Tekan Ctrl+C kapan saja untuk berhenti. Lanjutkan lewat menu yang sama."))
    download_candidates(ctx, p, limit=limit, record_ids=kurang, use_unpaywall=use_unpaywall)
    buka_folder(ctx, p / berkas.PDF_DIR)


def best_manual_url(rec: dict) -> str:
    if rec.get("doi"):
        return f"https://doi.org/{rec['doi']}"
    for k in ("oa_fulltext_url", "landing_url", "oa_pdf_url"):
        if rec.get(k):
            return rec[k]
    return ""


# ------------------------------------------------------------ PDF yang diambil sendiri
def _folder_unduhan(ctx: Ctx, p: Path) -> Path:
    """Folder Unduhan browser: yang terakhir dipakai, atau yang diatur di Windows."""
    from .jalur_ai import folder_unduhan
    f = proses.ambil(p, "folder_unduhan")
    return Path(f) if f and Path(f).is_dir() else folder_unduhan()


def folder_pantau(unduhan: Path, kotak: Path) -> list[Path]:
    """Folder yang diperiksa: pilihan pengguna, folder Unduhan bawaan Windows, dan folder taruh PDF di proyek."""
    from .jalur_ai import folder_unduhan
    return list(dict.fromkeys([unduhan, folder_unduhan(), kotak]))


def _adopt_pdf(ctx: Ctx, project: Path, rec: dict, pdf: Path) -> tuple[str, str, str]:
    """Salin PDF ke folder proyek dengan nama studi. Berkas asli tidak diubah atau dipindah."""
    try:
        with open(pdf, "rb") as f:
            if f.read(5) != b"%PDF-":
                return "manual_access_required", "", "bukan PDF yang sah"
    except OSError as e:
        return "manual_access_required", "", f"tidak bisa dibaca: {e}"
    dest = berkas.tujuan_pdf(project, rec)
    if not dest.exists():
        ctx.mkdir(dest.parent)
        ctx.copy_file(pdf, dest)
    rec["access_status"], rec["pdf_path"] = "downloaded", str(dest.relative_to(project))
    return "downloaded", rec["pdf_path"], ""


def periksa_folder(ctx: Ctx, p: Path, folder: list[Path], antrean: list[dict], tanya: bool = True, berkas_langsung=None) -> dict:
    """Cocokkan semua PDF di folder dengan studi yang belum punya PDF, memakai isi halaman pertamanya.
    Kembalikan {"masuk": [(rid, nama)], "ganda": [...], "lain": n}. PDF yang sudah pernah diperiksa dan bukan milik studi mana pun dilewati."""
    from .common import sha256_file as sha
    sudah = set(proses.ambil(p, "pdf_bukan", []))
    milik = {sha(f, 1 << 20): rid for rid, f in berkas.indeks_pdf(p).items() if f.exists()}
    sisa, log = {r["record_id"]: r for r in antrean}, []
    hasil: dict = {"masuk": [], "ganda": [], "lain": 0}
    semua = sorted({f.resolve() for d in folder if d.is_dir() for f in d.glob("*.pdf")} | {Path(f).resolve() for f in (berkas_langsung or [])}, key=lambda f: -f.stat().st_mtime)
    langsung = {Path(f).resolve() for f in (berkas_langsung or [])}
    per_id = {r["record_id"]: r for r in S.load_master(p)}
    ragu = []
    for f in semua:
        try:
            if not _utuh(f):                                     # masih diunduh browser; jangan pernah dicap "bukan milik siapa pun"
                continue
            tanda = sha(f, 1 << 20)
        except OSError:
            continue
        if tanda in milik:
            pindah = _salah_milik(per_id.get(milik[tanda]), berkas.halaman_awal(f), sisa) if sisa else None
            if not pindah:
                hasil["ganda"].append((milik[tanda], f.name))
                continue
            ctx.say(ui.peringatan(f"{f.name} selama ini terpasang ke studi lain: {per_id[milik[tanda]]['title'][:70]}"))
            ctx.say(ui.info(f"Isinya adalah: {pindah['title'][:80]}. Pasangannya diperbaiki."))
            lepaskan(ctx, p, per_id[milik[tanda]])
            _terima(ctx, p, pindah, f, "pasangan diperbaiki dari isi PDF", hasil, sisa, log, milik, tanda)
            continue
        if (tanda in sudah and f not in langsung) or not sisa:
            continue
        teks = berkas.halaman_awal(f)
        calon = berkas.kenali(teks, list(sisa.values()))
        rec = berkas.yakin(calon)
        if rec is None:
            nama = berkas.kenali(re.sub(r"[_+.-]+", " ", f.stem), list(sisa.values()))
            cocok_nama = berkas.yakin(nama)
            if cocok_nama and len(teks.strip()) < 300:           # hasil pindai: isinya tidak terbaca, nama berkasnya jelas
                rec = cocok_nama
            elif cocok_nama or (calon and calon[0][0] >= 0.5):   # nama atau isinya mirip, tetapi belum pasti: tanya pengguna
                ragu.append((f, tanda, nama if cocok_nama else calon))
                continue
            if rec is None:
                pindai = not calon and time.time() - f.stat().st_mtime < 86400        # PDF pindai yang baru: mungkin milik studi, tanyakan
                if pindai:
                    ragu.append((f, tanda, []))
                else:
                    hasil["lain"] += 1
                    sudah.add(tanda)
                continue
        _terima(ctx, p, rec, f, "dikenali dari isi PDF", hasil, sisa, log, milik, tanda)
    for f, tanda, calon in ragu if tanya else []:
        calon = [(k, r) for k, r in calon if r["record_id"] in sisa and k >= 0.3]
        ctx.say(ui.entri(1, 1, f.name, "Program belum yakin PDF ini milik studi yang mana."))
        pilihan = [r for _, r in calon] or list(sisa.values())[:30]
        for i, r in enumerate(pilihan, 1):
            ctx.say(f"  [{i:>2}] {r['title'][:ui.lebar() - 8]}")
        j = ctx.ask("Nomor studinya (Enter = bukan salah satunya, b = buka PDF): ").strip().lower()
        if j == "b":
            from .editor import buka
            buka(f)
            j = ctx.ask("Nomor studinya (Enter = bukan salah satunya): ").strip()
        if j.isdigit() and 1 <= int(j) <= len(pilihan):
            isi = berkas.halaman_awal(f)
            if len(isi) > 400 and berkas.skor_isi(isi, pilihan[int(j) - 1]) < 0.35:
                ctx.say(ui.peringatan("Judul studi itu tidak ditemukan di halaman pertama PDF. Isi PDF: " + " ".join(isi.split())[:160]))
                if ctx.ask("Tetap pasangkan? [y/n] (Enter = n): ").strip().lower() != "y":
                    continue
            _terima(ctx, p, pilihan[int(j) - 1], f, "dipilih pengguna", hasil, sisa, log, milik, tanda)
        else:
            sudah.add(tanda)
    if not ctx.dry_run:
        proses.simpan(p, pdf_bukan=sorted(sudah)[-3000:])
        tambah_csv(ctx, p / "03_SOURCES" / "MANUAL_ACCESS_LOG.csv", MANUAL_LOG_FIELDS, log)
    return hasil


def _utuh(f: Path) -> bool:
    """PDF selesai diunduh: ada kepala dan penutupnya."""
    with open(f, "rb") as h:
        kepala = h.read(1024)
        h.seek(max(0, f.stat().st_size - 4096))
        return b"%PDF-" in kepala and b"%%EOF" in h.read()


def _salah_milik(pemilik: dict | None, teks: str, sisa: dict) -> dict | None:
    """Studi yang sebenarnya memiliki PDF ini, bila pasangan yang tercatat jelas keliru."""
    if len(teks) < 400 or not pemilik or berkas.skor_isi(teks, pemilik) >= 0.6:
        return None
    return berkas.yakin(berkas.kenali(teks, list(sisa.values())))


def lepaskan(ctx: Ctx, p: Path, r: dict) -> None:
    """Lepaskan PDF dari studi. PDF, teks, penilaian, dan ekstraksinya dipindah ke arsip, tidak dihapus."""
    arsip = p / berkas.ARSIP_PDF
    arsip.mkdir(parents=True, exist_ok=True)
    rid, f = r["record_id"], berkas.indeks_pdf(p).get(r["record_id"])
    for x in (f, berkas.cari_teks_file(p, rid)):
        if x and x.exists():
            shutil.move(str(x), str(ctx.unique_path(arsip / x.name)))
    for d in ("DATA_EKSTRAKSI", "RISIKO_BIAS"):                  # penilaian dan data dari PDF yang salah tidak boleh dipakai
        x = p / "04_EXTRACTION" / d / f"{rid}.json"
        if x.exists():
            (x.parent / "cadangan").mkdir(exist_ok=True)
            shutil.move(str(x), str(ctx.unique_path(x.parent / "cadangan" / x.name)))
    catat_status(ctx, p, rid, "SALAH_ARTIKEL", "PDF sebelumnya milik artikel lain", "program")


def _terima(ctx, p, rec, f, cara, hasil, sisa, log, milik, tanda) -> None:
    outcome, path, alasan = _adopt_pdf(ctx, p, rec, f)
    log.append({"time": now_iso(), "record_id": rec["record_id"], "url": best_manual_url(rec), "event": cara, "outcome": outcome, "pdf_path": path, "reason": alasan, "note": f"berkas asli: {f.name}"})
    if outcome == "downloaded":
        sisa.pop(rec["record_id"], None)
        milik[tanda] = rec["record_id"]
        hasil["masuk"].append((rec["record_id"], f.name))
        ctx.say(ui.sukses(f"{f.name[:46]}  ->  {rec['title'][:ui.lebar() - 62]}"))
    else:
        ctx.say(ui.peringatan(f"{f.name}: {alasan}"))


def _simpan_master(ctx: Ctx, p: Path, antrean: list[dict]) -> None:
    master = S.load_master(p)
    if _sesuaikan_master(ctx, p, master):
        S.save_master(ctx, p, master)
    tulis_belum(ctx, p)


def _tanya_alasan(ctx: Ctx, p: Path, r: dict) -> None:
    for i, (_, t) in enumerate(ALASAN_PENGGUNA, 1):
        ctx.say(f"  [{i}] {t}")
    j = ctx.ask("Alasannya (nomor atau tulis sendiri, Enter = lewati): ").strip()
    if j.isdigit() and 1 <= int(j) <= len(ALASAN_PENGGUNA):
        catat_status(ctx, p, r["record_id"], *ALASAN_PENGGUNA[int(j) - 1], "Anda")
    elif j:
        catat_status(ctx, p, r["record_id"], "LAIN", j, "Anda")


def daftar_belum(ctx: Ctx, p: Path, rows: list[dict], maks: int = 0) -> None:
    for i, r in enumerate(rows[:maks] if maks else rows, 1):
        ctx.say(f"\n  {ui.warnai(f'{i:>3}.', 'bold', 'cyan')} {ui.warnai(r['title'][:ui.lebar() - 8], 'bold')}")
        ctx.say(f"       DOI: {r['doi'] or '(tidak ada)'}" + (f"   {r['url']}" if not r["doi"] and r["url"] else ""))
        ctx.say(ui.redup(f"       {r['keterangan']}" + (" (menurut Anda)" if r["oleh"] == "Anda" else "")))
    if maks and len(rows) > maks:
        ctx.say(ui.redup(f"\n       dan {len(rows) - maks} lainnya, lihat {BELUM_F}"))


def run_manual_queue(ctx: Ctx, project: Path, only_id: Optional[str] = None, limit: int = 0, mode: Optional[str] = None, folder: Optional[str] = None) -> int:
    """PDF yang harus diambil lewat browser. Pasangan yang keliru diperiksa lebih dulu. Mengembalikan jumlah studi yang masih belum punya PDF saat menu dibuka."""
    p = Path(project)
    _simpan_master(ctx, p, [])
    kotak = p / berkas.KOTAK
    if not ctx.dry_run:
        kotak.mkdir(parents=True, exist_ok=True)
    if mode is None and not only_id and pasangan_salah(p):
        ctx.say(ui.peringatan("Ada PDF yang tidak cocok dengan judul studinya. Perbaiki dulu supaya unduhan berikutnya dikenali."))
        periksa_pasangan(ctx, p)
    awal = None
    while True:
        rows = [r for r in belum_punya(p) if not only_id or r["record_id"] == only_id]
        if only_id and not rows:
            rows = [{**r, "url": best_manual_url(r), "keterangan": "", "oleh": "", "kode": ""} for r in S.load_master(p) if r["record_id"] == only_id and only_id not in berkas.indeks_pdf(p)]
        awal = len(rows) if awal is None else awal
        if not rows:
            ctx.say(ui.sukses("Semua studi yang lolos sudah punya PDF."))
            return awal
        aktif = [r for r in rows if r["kode"] not in AKHIR] or rows
        unduhan = Path(folder) if folder else _folder_unduhan(ctx, p)
        if mode is None:
            from .screen import _pilih
            ctx.say(ui.judul("Unduh manual"))
            ctx.say(f"  {len(rows)} studi belum punya PDF" + (f", {len(rows) - len(aktif)} di antaranya Anda tandai tidak tersedia." if len(aktif) < len(rows) else "."))
            ctx.say(ui.redup(f"  Folder yang diperiksa: {unduhan}  dan  {berkas.KOTAK}"))
            j = _pilih(ctx, "Cara mengambil", [
                ("Satu per satu", f"Browser dibuka untuk satu studi. Setelah diunduh, tekan Enter: PDF-nya dikenali sendiri, lalu lanjut ke berikutnya. Mulai dari yang tersisa ({len(aktif)})."),
                ("Beberapa sekaligus", "Sepuluh tab dibuka bersama. Tekan Enter sekali setelah semuanya diunduh."),
                ("Cek folder lagi", "Tidak membuka browser. Program memeriksa semua PDF di folder dan memasangkannya dari isinya."),
                ("Lihat daftar yang belum ada", "Judul, DOI, dan alasannya. Daftarnya juga disalin ke clipboard dan disimpan sebagai CSV."),
                ("Isi alasan tidak tersedia", "Misalnya situsnya mati atau berbayar. Masuk hitungan PRISMA sebagai tidak diperoleh."),
                ("Periksa pasangan PDF", "Pastikan setiap PDF benar milik studinya, dan perbaiki yang tertukar."),
                ("Ganti folder unduhan", str(unduhan))], "1")
        else:
            j = mode
        if j == "0":
            return awal
        batas = limit or None
        if j == "1":
            _satu_per_satu(ctx, p, aktif[:batas], folder_pantau(unduhan, kotak))
        elif j == "2":
            for i in range(0, len(aktif[:batas]), 10):
                g = aktif[:batas][i:i + 10]
                for r in g:
                    ctx.say(f"  {r['title'][:ui.lebar() - 4]}\n{ui.redup('    ' + (r['url'] or '(tidak ada alamat)'))}")
                    if r["url"]:
                        ctx.open_url(r["url"])
                k = ctx.ask(f"\nUnduh {len(g)} PDF di atas, lalu tekan Enter (q = berhenti): ").strip().lower()
                periksa_folder(ctx, p, folder_pantau(unduhan, kotak), belum_punya(p))
                if k == "q":
                    break
        elif j == "3":
            r = periksa_folder(ctx, p, folder_pantau(unduhan, kotak), rows)
            ctx.say(ui.info(f"{len(r['masuk'])} PDF baru dipasangkan, {len(r['ganda'])} sudah pernah masuk, {r['lain']} bukan milik studi yang belum punya PDF."))
        elif j == "4":
            daftar_belum(ctx, p, rows)
            from .editor import salin_teks
            if salin_teks("\n\n".join(f"{i}. {r['title']}\nDOI: {r['doi'] or '-'}\n{r['url']}" for i, r in enumerate(rows, 1))):
                ctx.say(ui.sukses("Daftar judul dan DOI sudah disalin."))
        elif j == "5":
            for i, r in enumerate(aktif, 1):
                ctx.say(ui.entri(i, len(aktif), r["title"], f"{r['doi'] or r['url']} | sekarang: {r['keterangan']}"))
                _tanya_alasan(ctx, p, r)
                if i < len(aktif) and ctx.ask("Enter = berikutnya, q = selesai: ").strip().lower() == "q":
                    break
        elif j == "6":
            periksa_pasangan(ctx, p)
        elif j == "7":
            f = ctx.ask(f"Folder tempat browser menyimpan unduhan (Enter = {unduhan}): ").strip().strip('"')
            if f and Path(f).is_dir():
                proses.simpan(p, folder_unduhan=f)
            elif f:
                ctx.say(ui.peringatan("Folder itu tidak ditemukan. Tidak diganti."))
        else:
            ctx.say(ui.peringatan("Pilihan tidak dikenal."))
        _simpan_master(ctx, p, [])
        sisa = belum_punya(p)
        ctx.say(ui.info(f"Sekarang {len(sisa)} studi belum punya PDF." if sisa else "Semua studi yang lolos sudah punya PDF."))
        proses.catat(ctx, p, "Unduh PDF", "Unduhan manual", f"{awal - len(sisa) if awal > len(sisa) else 0} PDF masuk, sisa {len(sisa)}")
        if mode is not None:
            return awal


def _alamat_pdf(teks: str) -> Path | None:
    """Alamat berkas yang diketik atau diseret ke jendela, dengan atau tanpa tanda kutip."""
    f = Path(teks.strip().strip('"\'& ').strip())
    return f if teks.strip() and f.suffix.lower() == ".pdf" and f.is_file() else None


def _tunggu(ctx: Ctx, tanya: str, folder: list[Path]) -> str:
    """Tunggu ketikan sambil memantau folder. PDF baru yang selesai diunduh langsung diperiksa tanpa menekan Enter."""
    from .rob import _ketikan_siap
    if ctx.input_fn is not input or os.name != "nt":
        return ctx.ask(tanya).strip()

    def isi():
        return {(str(f), f.stat().st_size) for d in folder if d.is_dir() for f in d.glob("*.pdf") if f.stat().st_size}
    ctx.print_fn(tanya, end="", flush=True)
    awal, lihat, buf = isi(), None, []
    while True:
        k = _ketikan_siap(buf)
        if k is not None:
            return k
        time.sleep(0.4)
        try:
            kini = isi()
        except OSError:
            continue
        if kini - awal and kini == lihat and not buf:            # berkas baru dan ukurannya sudah tetap
            ctx.say("")
            return ""
        lihat = kini


def _satu_per_satu(ctx: Ctx, p: Path, rows: list[dict], folder: list[Path]) -> None:
    """Antrean yang bisa maju, mundur, dan ditunda. Folder dipantau terus; PDF milik studi lain di antrean juga diterima."""
    ctx.say(ui.redup("  Folder yang dipantau: " + "  |  ".join(str(d) for d in folder)))
    ctx.say(ui.tombol([("Enter", "periksa sekarang"), ("k", "kembali ke studi sebelumnya"), ("t", "tunda, situsnya lambat"), ("a", "tidak bisa, isi alasannya"), ("s", "lewati"), ("q", "berhenti")]))
    ctx.say(ui.redup("  PDF tersimpan di tempat lain? Seret berkasnya ke jendela ini, lalu tekan Enter."))
    i, tunda, dibuka = 0, [], set()
    while i < len(rows) or tunda:
        if i >= len(rows):
            ada = berkas.indeks_pdf(p)
            tunda = [r for r in tunda if r["record_id"] not in ada]
            if not tunda or ctx.ask(f"\n{len(tunda)} studi ditunda. Buka lagi sekarang? [y/n] (Enter = y): ").strip().lower() == "n":
                return
            rows, tunda, i = tunda, [], 0
            dibuka.clear()
        r = rows[i]
        if r["record_id"] in berkas.indeks_pdf(p):
            i += 1
            continue
        ctx.say(ui.entri(i + 1, len(rows), r["title"], f"{r['url'] or '(tidak ada alamat)'} | {r['keterangan']}" + (f" | {len(tunda)} ditunda" if tunda else "")))
        if r["url"] and r["record_id"] not in dibuka:
            ctx.open_url(r["url"])
            dibuka.add(r["record_id"])
        while True:
            j = _tunggu(ctx, "Unduh di browser. Program memantau sendiri: ", folder)
            k = j.lower()
            if k == "q":
                return
            if k == "k":
                i = max(0, i - 1)
                while i and rows[i]["record_id"] in berkas.indeks_pdf(p):
                    i -= 1
                break
            if k == "t":
                catat_status(ctx, p, r["record_id"], "NANTI", "Ditunda, situsnya lambat", "Anda")
                tunda.append(r)
            if k == "a":
                _tanya_alasan(ctx, p, r)
            if k in ("a", "s", "t"):
                i += 1
                break
            pdf = _alamat_pdf(j)
            if j and not pdf:
                ctx.say(ui.peringatan("Tombol tidak dikenal, atau berkas PDF itu tidak ditemukan."))
                continue
            h = periksa_folder(ctx, p, folder, belum_punya(p) or rows, berkas_langsung=[pdf] if pdf else None)
            if r["record_id"] in {x for x, _ in h["masuk"]} or r["record_id"] in berkas.indeks_pdf(p):
                i += 1
                break
            if pdf and ctx.ask(f"Program tidak mengenali {pdf.name} sebagai studi ini. Pasangkan ke studi ini? [y/n] (Enter = n): ").strip().lower() == "y":
                _adopt_pdf(ctx, p, r, pdf)
                i += 1
                break
            _jelaskan(ctx, p, folder, h)


def _jelaskan(ctx: Ctx, p: Path, folder: list[Path], h: dict) -> None:
    """Kenapa PDF yang baru diunduh belum diterima. Tidak pernah diam."""
    judul = {r["record_id"]: r["title"] for r in S.load_master(p)}
    baru = sorted((f for d in folder if d.is_dir() for f in d.glob("*.pdf")), key=lambda f: -f.stat().st_mtime)[:3]
    ctx.say(ui.peringatan("PDF studi ini belum terlihat."))
    ganda = {n: rid for rid, n in h["ganda"]}
    for f in baru:
        ket = f"sudah terpasang ke: {judul.get(ganda[f.name], '')[:60]}" if f.name in ganda else "masih diunduh" if not _utuh(f) else "isinya bukan studi yang sedang dicari"
        ctx.say(ui.redup(f"       {f.name[:60]}: {ket}"))
    if not baru:
        ctx.say(ui.redup("       Tidak ada PDF di folder yang dipantau. Ganti foldernya lewat menu ini, atau seret berkasnya ke sini."))


# ------------------------------------------------------------ memeriksa pasangan yang sudah ada
def pasangan_salah(p: Path) -> list[tuple[dict, Path, dict | None]]:
    """[(studi, PDF, studi sebenarnya atau None)] untuk PDF yang isinya jelas bukan artikel studi itu."""
    y = set(studi_lolos(p))
    lolos = [r for r in S.load_master(p) if r["record_id"] in y]
    per, hasil, benar_kata_pengguna = {r["record_id"]: r for r in lolos}, [], set(proses.ambil(p, "pasangan_benar", []))
    for rid, f in berkas.indeks_pdf(p).items():
        if rid not in per or rid in benar_kata_pengguna:
            continue
        teks = berkas.halaman_awal(f, 3)
        if len(teks) < 400 and (t := berkas.cari_teks_file(p, rid)):         # PDF pindai: pakai hasil OCR-nya
            teks = t.read_text(encoding="utf-8", errors="replace")[:8000]
        if len(teks) < 400 or berkas.skor_isi(teks, per[rid]) >= 0.6:       # PDF pindai tidak bisa dinilai dari teksnya
            continue
        benar = berkas.yakin(berkas.kenali(teks, [r for r in lolos if r["record_id"] != rid]))
        if benar or berkas.skor_isi(teks, per[rid]) < 0.35:
            hasil.append((per[rid], f, benar))
    return hasil


def periksa_pasangan(ctx: Ctx, p: Path) -> int:
    """Tampilkan PDF yang tertukar dan perbaiki setelah disetujui. PDF dan teks lama dipindah ke arsip, tidak dihapus."""
    ctx.say(ui.redup("  Membaca halaman pertama setiap PDF..."))
    salah = pasangan_salah(p)
    if not salah:
        ctx.say(ui.sukses("Semua PDF yang bisa dibaca cocok dengan studinya."))
        return 0
    pilih = []
    for i, (r, f, benar) in enumerate(salah, 1):
        ctx.say(ui.entri(i, len(salah), r["title"], f"PDF-nya: {f.name}"))
        ctx.say(f"  Isi PDF sebenarnya: {ui.warnai(benar['title'], 'bold', 'kuning')}" if benar else "  Isi PDF bukan artikel ini, dan bukan milik studi lain yang lolos.")
        j = ctx.ask("[Enter] perbaiki, [l] lepaskan saja, [b] pasangan ini memang benar, [s] lewati: ").strip().lower()
        if j == "b":
            proses.simpan(p, pasangan_benar=sorted({*proses.ambil(p, "pasangan_benar", []), r["record_id"]}))
            continue
        if j in ("s", "n"):
            continue
        pilih.append((r, f, benar if j != "l" else None))
    with tempfile.TemporaryDirectory() as tmp:                     # semua dilepas dulu, baru dipasang, supaya yang tertukar dua arah juga benar
        salinan = [Path(shutil.copy2(f, Path(tmp) / f"{r['record_id']}.pdf")) for r, f, _ in pilih]
        for r, _, _ in pilih:
            lepaskan(ctx, p, r)
        for (_, _, benar), s in zip(pilih, salinan):
            if benar and benar["record_id"] not in berkas.indeks_pdf(p):
                _adopt_pdf(ctx, p, benar, s)
    n = len(pilih)
    _simpan_master(ctx, p, [])
    ctx.say(ui.sukses(f"{n} pasangan diperbaiki. Berkas lamanya ada di {berkas.ARSIP_PDF}."))
    proses.catat(ctx, p, "Unduh PDF", "Pasangan PDF diperiksa", f"{n} dari {len(salah)} diperbaiki")
    return n
