# -*- coding: utf-8 -*-
"""Ekstraksi PDF multi-jalur dengan hasil terpisah dan laporan perbandingan.

Jalur A: Poppler  `pdftotext -layout` + `pdfimages`
Jalur B: PyMuPDF  teks per halaman/blok, tabel sederhana, gambar, OCR per halaman bila Tesseract tersedia
Jalur C: OCRmyPDF + Tesseract (+ Ghostscript) -> PDF searchable -> teks diekstrak ulang (pdftotext/PyMuPDF)
Tidak ada instalasi diam-diam. Alat yang tidak ada dicatat sebagai 'tidak tersedia' pada laporan.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from . import berkas, ui
from .common import Ctx, WorkbenchError, find_exe, md_table, now_iso, py_module_available, safe_filename, sha256_file

CAPTION_RE = re.compile(r"^\s*((?:Table|Tabel|Fig(?:ure)?\.?|Gambar)\s*\d+[A-Za-z]?\s*[.:|]?)\s*(.{0,160})", re.I)
PAGE_MARK = "[[PAGE {n}]]"


def _import_fitz():
    try:
        import pymupdf as fitz  # type: ignore
        return fitz
    except ImportError:
        try:
            import fitz  # type: ignore
            return fitz
        except ImportError:
            return None


def tools_status(ctx: Ctx) -> dict:
    wb = ctx.wb_dir
    return {"pdftotext": find_exe("pdftotext", wb), "pdfimages": find_exe("pdfimages", wb), "pdfinfo": find_exe("pdfinfo", wb),
            "tesseract": find_exe("tesseract", wb), "ocrmypdf": find_exe("ocrmypdf", wb) or (None),
            "ghostscript": find_exe("gswin64c", wb) or find_exe("gs", wb), "pymupdf": bool(_import_fitz()),
            "ocrmypdf_module": py_module_available("ocrmypdf")}


def _run(cmd: list[str], timeout: int = 300, env: Optional[dict] = None) -> tuple[int, str, str, float]:
    t = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)
        return p.returncode, p.stdout.decode("utf-8", "ignore"), p.stderr.decode("utf-8", "ignore"), time.time() - t
    except subprocess.TimeoutExpired:
        return 124, "", "timeout", time.time() - t
    except OSError as e:
        return 127, "", str(e), time.time() - t


# ---------------------------------------------------------------- metrik
_WORD = re.compile(r"[^\W\d_]{2,}", re.U)


def text_metrics(text: str, pages: int) -> dict:
    words = text.split()
    alpha = _WORD.findall(text)
    weird = 0
    for w in alpha:
        wl = w.lower()
        if len(w) >= 6 and not re.search(r"[aeiouy]", wl):
            weird += 1
        elif re.search(r"(.)\1{3,}", wl):
            weird += 1
    repl = text.count("\ufffd")
    noise = len(re.findall(r"[^\w\s.,;:()\[\]%/+\-–—=<>≤≥±μµ°'\"’“”·×αβγδκλ]", text))
    # indikator kolom bercampur pada layout: baris dengan celah >=4 spasi di tengah
    gap_lines = sum(1 for ln in text.splitlines() if re.search(r"\S {4,}\S", ln))
    total_lines = max(1, sum(1 for ln in text.splitlines() if ln.strip()))
    caps = [m.group(1).strip() for m in (CAPTION_RE.match(l) for l in text.splitlines()) if m]
    return {"chars": len(text), "words": len(words), "pages": pages,
            "chars_per_page": round(len(text) / pages, 1) if pages else 0,
            "weird_token_ratio": round(weird / max(1, len(alpha)), 4), "replacement_chars": repl, "noise_chars": noise,
            "column_gap_line_ratio": round(gap_lines / total_lines, 3), "captions": len(caps), "caption_list": caps[:40]}


def vocab(text: str) -> set:
    return {w.lower() for w in _WORD.findall(text) if len(w) >= 4}


# ---------------------------------------------------------------- jalur A
def path_a(ctx: Ctx, pdf: Path, out: Path) -> dict:
    res = {"path": "A_poppler", "status": "tidak tersedia", "time_s": 0.0, "text_file": "", "images": 0, "note": ""}
    tx, im = find_exe("pdftotext", ctx.wb_dir), find_exe("pdfimages", ctx.wb_dir)
    if not tx:
        res["note"] = "pdftotext (Poppler) tidak ditemukan"
        return res
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    txt = out / "text_layout.txt"
    rc, _, err, _ = _run([tx, "-layout", "-enc", "UTF-8", str(pdf), str(txt)])
    if rc != 0 or not txt.exists():
        res.update(status="gagal", note=err[:200])
        return res
    raw = txt.read_text(encoding="utf-8", errors="replace")
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    # tambahkan penanda halaman
    marked = "\n".join(f"{PAGE_MARK.format(n=i)}\n{p}" for i, p in enumerate(pages, start=1))
    (out / "text_marked.txt").write_text(marked, encoding="utf-8")
    res.update(status="selesai", text_file="text_marked.txt", pages=len(pages), text=raw)
    if im:
        imgdir = out / "images"
        imgdir.mkdir(exist_ok=True)
        rc2, lst, err2, _ = _run([im, "-list", str(pdf)])
        n_list = max(0, len([l for l in lst.splitlines() if l.strip()]) - 2)
        _run([im, "-png", str(pdf), str(imgdir / "img")], timeout=300)
        res["images"] = len(list(imgdir.glob("*")))
        res["images_listed"] = n_list
    else:
        res["note"] = "pdfimages tidak ditemukan; gambar dilewati"
    res["time_s"] = round(time.time() - t0, 2)
    return res


# ---------------------------------------------------------------- jalur B
def _ocr_page_image(ctx: Ctx, png: Path, lang: str) -> str:
    tess = find_exe("tesseract", ctx.wb_dir)
    if not tess:
        return ""
    rc, so, se, _ = _run([tess, str(png), "stdout", "-l", lang, "--psm", "3"], timeout=180)
    return so if rc == 0 else ""


def tesseract_lang(ctx: Ctx, preferred: str = "eng+ind") -> str:
    tess = find_exe("tesseract", ctx.wb_dir)
    if not tess:
        return "eng"
    rc, so, se, _ = _run([tess, "--list-langs"], timeout=30)
    have = set((so + se).split())
    langs = [l for l in preferred.split("+") if l in have]
    return "+".join(langs) or ("eng" if "eng" in have else (sorted(have - {"osd"}) or ["eng"])[0])


def path_b(ctx: Ctx, pdf: Path, out: Path, ocr: str = "auto") -> dict:
    res = {"path": "B_pymupdf", "status": "tidak tersedia", "time_s": 0.0, "text_file": "", "images": 0, "tables": 0, "ocr_pages": 0, "note": ""}
    fitz = _import_fitz()
    if not fitz:
        res["note"] = "PyMuPDF belum terpasang (pip install pymupdf)"
        return res
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    (out / "images").mkdir(exist_ok=True)
    (out / "tables").mkdir(exist_ok=True)
    doc = fitz.open(pdf)
    min_chars = int(ctx.config.get("extract_ocr_min_chars_per_page", 60))
    lang = tesseract_lang(ctx)
    parts, blocks_dump, captions = [], [], []
    n_img = n_tab = ocr_pages = 0
    seen_xref = set()
    for pno in range(doc.page_count):
        page = doc[pno]
        try:
            blocks = page.get_text("blocks", sort=True)
        except TypeError:
            blocks = sorted(page.get_text("blocks"), key=lambda b: (round(b[1] / 10), b[0]))
        text = "\n".join(b[4].strip() for b in blocks if b[6] == 0 and b[4].strip())
        blocks_dump.append({"page": pno + 1, "blocks": [{"bbox": [round(x, 1) for x in b[:4]], "text": b[4].strip()[:300]} for b in blocks if b[6] == 0][:200]})
        used_ocr = False
        if ocr != "off" and len(text.strip()) < min_chars and find_exe("tesseract", ctx.wb_dir):
            pix = page.get_pixmap(dpi=250)
            png = out / f"_ocr_p{pno + 1}.png"
            pix.save(png)
            otext = _ocr_page_image(ctx, png, lang)
            png.unlink(missing_ok=True)
            if len(otext.strip()) > len(text.strip()):
                text, used_ocr = otext.strip(), True
                ocr_pages += 1
        parts.append(f"{PAGE_MARK.format(n=pno + 1)}\n{text}" + ("\n[[OCR]]" if used_ocr else ""))
        for ln in text.splitlines():
            m = CAPTION_RE.match(ln)
            if m:
                captions.append({"page": pno + 1, "label": m.group(1).strip(), "text": m.group(2).strip()})
        # gambar
        for img in page.get_images(full=True):
            xref = img[0]
            if xref in seen_xref:
                continue
            seen_xref.add(xref)
            try:
                pm = fitz.Pixmap(doc, xref)
                if pm.n - pm.alpha >= 4:
                    pm = fitz.Pixmap(fitz.csRGB, pm)
                if pm.width * pm.height < 2500:
                    continue
                pm.save(out / "images" / f"p{pno + 1:03d}_x{xref}.png")
                n_img += 1
            except Exception:  # noqa: BLE001
                continue
        # tabel sederhana
        try:
            tabs = page.find_tables()
            for ti, tab in enumerate(tabs.tables, start=1):
                data = tab.extract()
                if data and len(data) >= 2 and len(data[0]) >= 2:
                    with open(out / "tables" / f"p{pno + 1:03d}_t{ti}.csv", "w", encoding="utf-8-sig", newline="") as f:
                        csv.writer(f).writerows([[("" if c is None else str(c).replace("\n", " ")) for c in row] for row in data])
                    n_tab += 1
        except Exception:  # noqa: BLE001
            pass
    pages = doc.page_count
    doc.close()
    full = "\n".join(parts)
    (out / "text_marked.txt").write_text(full, encoding="utf-8")
    (out / "blocks.json").write_text(json.dumps(blocks_dump, ensure_ascii=False), encoding="utf-8")
    with open(out / "captions.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["page", "label", "text"])
        w.writeheader()
        w.writerows(captions)
    res.update(status="selesai", text_file="text_marked.txt", images=n_img, tables=n_tab, ocr_pages=ocr_pages, pages=pages,
               text=re.sub(r"\[\[(?:PAGE \d+|OCR)\]\]\n?", "", full), captions=captions, ocr_lang=lang if ocr_pages else "")
    res["time_s"] = round(time.time() - t0, 2)
    return res


# ---------------------------------------------------------------- jalur C
def _env_ocr(ctx: Ctx) -> dict:
    """OCRmyPDF mencari Tesseract dan Ghostscript di PATH, jadi alat portabel di folder tools ditambahkan untuk proses itu saja."""
    alat = [find_exe("tesseract", ctx.wb_dir), find_exe("gswin64c", ctx.wb_dir) or find_exe("gs", ctx.wb_dir)]
    folder = [str(Path(a).parent) for a in alat if a]
    return {**os.environ, "PATH": os.pathsep.join([*folder, os.environ.get("PATH", "")])}


def path_c(ctx: Ctx, pdf: Path, out: Path) -> dict:
    res = {"path": "C_ocrmypdf", "status": "tidak tersedia", "time_s": 0.0, "text_file": "", "note": "", "ocr": ""}
    exe = find_exe("ocrmypdf", ctx.wb_dir)
    cmd_base = [exe] if exe else (["python", "-m", "ocrmypdf"] if py_module_available("ocrmypdf") else None)
    if not cmd_base:
        res["note"] = "OCRmyPDF belum terpasang (pip install ocrmypdf; butuh Tesseract + Ghostscript)"
        return res
    if not find_exe("tesseract", ctx.wb_dir):
        res["note"] = "Tesseract tidak ditemukan"
        return res
    import sys
    if cmd_base[0] == "python":
        cmd_base = [sys.executable, "-m", "ocrmypdf"]
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    searchable = out / "searchable.pdf"
    lang = tesseract_lang(ctx)
    rc, so, se, _ = _run(cmd_base + ["--skip-text", "--output-type", "pdf", "-l", lang, "--jobs", "2", "--sidecar", str(out / "sidecar.txt"), str(pdf), str(searchable)], timeout=900, env=_env_ocr(ctx))
    if rc not in (0, 6) or not searchable.exists():  # 6 = sudah ada teks (skip-text)
        res.update(status="gagal", note=(se or so)[-300:], ocr=f"rc={rc}")
        return res
    text, pages = "", 0
    tx = find_exe("pdftotext", ctx.wb_dir)
    if tx:
        rc2, _, _, _ = _run([tx, "-layout", "-enc", "UTF-8", str(searchable), str(out / "text_layout.txt")])
        if rc2 == 0:
            text = (out / "text_layout.txt").read_text(encoding="utf-8", errors="replace")
            pg = text.split("\f")
            pages = len(pg) - (1 if pg and not pg[-1].strip() else 0)
            (out / "text_marked.txt").write_text("\n".join(f"{PAGE_MARK.format(n=i)}\n{p}" for i, p in enumerate(pg[:pages], start=1)), encoding="utf-8")
    if not text:
        fitz = _import_fitz()
        if fitz:
            d = fitz.open(searchable)
            pages = d.page_count
            text = "\n".join(f"{PAGE_MARK.format(n=i + 1)}\n{d[i].get_text()}" for i in range(pages))
            d.close()
            (out / "text_marked.txt").write_text(text, encoding="utf-8")
            text = re.sub(r"\[\[PAGE \d+\]\]\n?", "", text)
    res.update(status="selesai", text_file="text_marked.txt", pages=pages, text=text, ocr=f"rc={rc}; lang={lang}")
    res["time_s"] = round(time.time() - t0, 2)
    return res


# ---------------------------------------------------------------- orkestrasi
def pdf_pages(ctx: Ctx, pdf: Path) -> int:
    fitz = _import_fitz()
    if fitz:
        try:
            with fitz.open(pdf) as d:
                return d.page_count
        except Exception:  # noqa: BLE001
            pass
    info = find_exe("pdfinfo", ctx.wb_dir)
    if info:
        rc, so, _, _ = _run([info, str(pdf)], timeout=30)
        m = re.search(r"Pages:\s+(\d+)", so)
        if m:
            return int(m.group(1))
    return 0


def extract_pdf(ctx: Ctx, pdf: Path, out_root: Path, paths: str = "auto", ocr: str = "auto", nama: str = "") -> dict:
    """nama = ID studi bila diketahui, supaya folder dan berkas teksnya pendek dan satu studi hanya punya satu teks."""
    pdf = Path(pdf)
    stem = nama or safe_filename(pdf.stem, 70)
    base = Path(out_root) / stem
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan mengekstrak {pdf.name} -> {base} (jalur {paths})")
        return {"pdf": str(pdf), "stem": stem, "results": [], "dry_run": True}
    ctx._check_writable(base)
    base.mkdir(parents=True, exist_ok=True)
    npages = pdf_pages(ctx, pdf)
    results = []
    wanted = {"A", "B"} if paths == "auto" else set(paths.upper().replace(",", ""))
    ra = path_a(ctx, pdf, base / "path_A_poppler") if "A" in wanted else None
    rb = path_b(ctx, pdf, base / "path_B_pymupdf", ocr=ocr) if "B" in wanted else None
    results = [r for r in (ra, rb) if r]
    scanned = False
    for r in results:
        if r.get("status") == "selesai":
            m = text_metrics(r["text"], r.get("pages") or npages)
            if m["chars_per_page"] < int(ctx.config.get("extract_ocr_min_chars_per_page", 60)):
                scanned = True
    run_c = ("C" in wanted) or (paths == "auto" and scanned and ocr != "off")
    if run_c:
        rc_ = path_c(ctx, pdf, base / "path_C_ocrmypdf")
        results.append(rc_)
    elif paths == "auto":
        results.append({"path": "C_ocrmypdf", "status": "tidak dijalankan", "note": "PDF memiliki lapisan teks; jalur C hanya otomatis untuk PDF scan (paksa dengan --paths ABC)", "time_s": 0, "pages": npages})
    for r in results:
        if r.get("status") == "selesai":
            r["metrics"] = text_metrics(r["text"], r.get("pages") or npages)
    cmp = compare(results)
    best = cmp.get("best")
    best_text = next((r["text"] for r in results if r["path"] == best), "") if best else ""
    result = {"pdf": str(pdf), "stem": stem, "sha256": sha256_file(pdf), "pages": npages, "scanned_suspect": scanned,
              "results": [{k: v for k, v in r.items() if k != "text"} for r in results], "comparison": cmp}
    if best_text:
        d = Path(out_root) / "TEXT_FOR_SIMILARITY"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{stem}.txt").write_text(best_text, encoding="utf-8")
        result["similarity_text"] = str(d / f"{stem}.txt")
    (base / "COMPARISON.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (base / "COMPARISON.md").write_text(comparison_md(result, results), encoding="utf-8")
    ctx.log("extract", pdf=pdf.name, best=best, scanned=scanned)
    return result


def compare(results: list[dict]) -> dict:
    ok = [r for r in results if r.get("status") == "selesai"]
    out: dict = {"missing_words": {}, "best": None, "notes": []}
    if not ok:
        out["notes"].append("Tidak ada jalur yang berhasil. Jalankan menu Diagnosis dependency.")
        return out
    vocs = {r["path"]: vocab(r["text"]) for r in ok}
    for a in vocs:
        for b in vocs:
            if a != b:
                diff = sorted(vocs[a] - vocs[b])
                out["missing_words"][f"ada_di_{a}_tidak_di_{b}"] = {"jumlah": len(diff), "contoh": diff[:15]}

    def score(r):
        m = r["metrics"] if "metrics" in r else text_metrics(r["text"], r.get("pages") or 1)
        return m["words"] * (1 - min(0.9, m["weird_token_ratio"] * 5)) - m["replacement_chars"] * 5 - m["noise_chars"] * 0.2
    best = max(ok, key=score)
    # Aturan prioritas: jalur B (PyMuPDF, urutan geometris) diutamakan agar kolom jurnal dua kolom tidak tercampur.
    # Jalur A (Poppler, mode layout) dipakai hanya bila B tidak ada atau jumlah katanya < 80% dari jalur terbaik lain.
    b = next((r for r in ok if r["path"] == "B_pymupdf"), None)
    if b is not None:
        kata_b = (b["metrics"] if "metrics" in b else text_metrics(b["text"], b.get("pages") or 1))["words"]
        lainnya = [r for r in ok if r["path"] != "B_pymupdf"]
        kata_lain = max(((r["metrics"] if "metrics" in r else text_metrics(r["text"], r.get("pages") or 1))["words"] for r in lainnya), default=0)
        if kata_b >= 0.8 * kata_lain:
            best = b
            out["notes"].append("Jalur B dipilih: urutan geometris menjaga kolom jurnal dua kolom. Jalur A hanya cadangan.")
        else:
            out["notes"].append("Jalur B tertinggal jauh dari jalur lain (kurang dari 80% jumlah kata); jalur dengan skor tertinggi dipilih.")
    out["best"] = best["path"]
    out["notes"].append("Pilihan 'best' bersifat heuristik; verifikasi manual tetap diperlukan untuk angka dan tabel.")
    return out


def comparison_md(result: dict, results: list[dict]) -> str:
    L = [f"# Perbandingan ekstraksi — {Path(result['pdf']).name}", "", f"Dibuat: {now_iso()}", f"SHA-256 PDF: `{result.get('sha256', '')[:16]}…` | Halaman: {result['pages']} | Dugaan scan: {'ya' if result['scanned_suspect'] else 'tidak'}", ""]
    rows = []
    for r in results:
        m = r.get("metrics") or {}
        rows.append([r["path"], r.get("status"), r.get("time_s"), m.get("pages", r.get("pages", "")), m.get("chars", ""), m.get("words", ""),
                     m.get("weird_token_ratio", ""), m.get("replacement_chars", ""), m.get("column_gap_line_ratio", ""), m.get("captions", ""),
                     r.get("images", ""), r.get("tables", ""), r.get("ocr_pages", r.get("ocr", "")), r.get("note", "")])
    L.append(md_table(["Jalur", "Status", "Waktu (s)", "Hal.", "Karakter", "Kata", "Rasio token aneh", "Karakter ganti", "Rasio baris celah-kolom", "Caption", "Gambar", "Tabel (B)", "OCR", "Catatan"], rows))
    L += ["", "## Perbedaan kosakata (kata ≥4 huruf)"]
    for k, v in result["comparison"].get("missing_words", {}).items():
        L.append(f"- {k}: {v['jumlah']} kata; contoh: {', '.join(v['contoh'][:12])}")
    L += ["", f"## Jalur terpilih untuk pemeriksaan kemiripan: **{result['comparison'].get('best')}**"]
    L += [f"- {n}" for n in result["comparison"].get("notes", [])]
    L += ["", "## Caption terdeteksi"]
    for r in results:
        m = r.get("metrics") or {}
        if m.get("caption_list"):
            L.append(f"- {r['path']}: " + " | ".join(m["caption_list"][:12]))
    L += ["", "> Indikator 'urutan kolom': rasio baris layout dengan celah ≥4 spasi tinggi menandakan risiko kolom bercampur pada jalur A; jalur B mengurutkan blok secara geometris. Ini heuristik, bukan bukti."]
    return "\n".join(L) + "\n"


def daftar_pdf(project: Path) -> list[tuple[str, Path]]:
    """[(ID studi atau '', PDF)]. Satu PDF per studi; salinan ganda, arsip, dan folder titipan dilewati."""
    src, ada = Path(project) / "03_SOURCES", berkas.indeks_pdf(project)
    milik = {f.resolve() for f in ada.values()}
    lain = [f for f in sorted(src.rglob("*.pdf")) if f.resolve() not in milik and not berkas.ID.search(f.name)
            and not {berkas.ARSIP_PDF.name, berkas.KOTAK.name} & set(f.parts)]
    isi = {sha256_file(f) for f in ada.values()} if lain else set()
    return [*sorted(ada.items()), *(("", f) for f in lain if sha256_file(f) not in isi)]


def extract_project(ctx: Ctx, project: Path, paths: str = "auto", ocr: str = "auto", only: Optional[list[str]] = None, ulang: bool = False) -> list[dict]:
    """Baca teks semua PDF. PDF yang teksnya sudah ada dan tidak berubah dilewati, kecuali ulang=True."""
    project = Path(project)
    pdfs = [(rid, f) for rid, f in daftar_pdf(project) if not only or any(o in f.name or o == rid for o in only)]
    out_root = project / "04_EXTRACTION"
    results: list[dict] = []
    if not pdfs:
        ctx.say("Tidak ada PDF di 03_SOURCES.")
    kerja = []
    for rid, f in pdfs:
        teks = berkas.cari_teks_file(project, rid) if rid else out_root / "TEXT_FOR_SIMILARITY" / f"{safe_filename(f.stem, 70)}.txt"
        if ulang or not teks or not teks.exists() or teks.stat().st_mtime < f.stat().st_mtime:
            kerja.append((rid, f))
    if pdfs and len(kerja) < len(pdfs):
        ctx.say(ui.info(f"{len(pdfs) - len(kerja)} PDF sudah dibaca dan dilewati."))
    try:
        for i, (rid, f) in enumerate(kerja, 1):
            ctx.say(f"  [{i}/{len(kerja)}] {f.name}")
            try:
                results.append(extract_pdf(ctx, f, out_root, paths, ocr, rid))
            except Exception as e:  # noqa: BLE001 - satu PDF rusak tidak boleh menghentikan yang lain
                ctx.say(ui.peringatan(f"Tidak bisa dibaca: {type(e).__name__}: {e}"))
                ctx.log("extract_gagal", pdf=f.name, galat=str(e))
    except KeyboardInterrupt:
        ctx.say("\n" + ui.info("Dihentikan. Yang sudah dibaca tetap tersimpan. Pilih menu ini lagi untuk melanjutkan."))
    if results and not ctx.dry_run:
        L = ["# Laporan ekstraksi PDF", "", f"Dibuat: {now_iso()}", f"PDF diproses: {len(results)}", ""]
        rows = []
        for r in results:
            by = {x["path"]: x for x in r["results"]}
            def cell(k):
                x = by.get(k)
                if not x:
                    return "-"
                m = x.get("metrics") or {}
                return f"{x['status']}; {m.get('words', 0)} kata; {x.get('time_s', 0)} s"
            rows.append([Path(r["pdf"]).name, r["pages"], "ya" if r["scanned_suspect"] else "tidak", cell("A_poppler"), cell("B_pymupdf"), cell("C_ocrmypdf"), r["comparison"].get("best")])
        L.append(md_table(["PDF", "Hal.", "Scan?", "Jalur A", "Jalur B", "Jalur C", "Terpilih"], rows))
        L += ["", "Rincian: `04_EXTRACTION/<nama>/COMPARISON.md`. Teks terpilih untuk kemiripan: `04_EXTRACTION/TEXT_FOR_SIMILARITY/`.",
              "Status `fulltext_read` pada register TIDAK diubah otomatis: ekstraksi bukan bukti bahwa sumber sudah dibaca/diverifikasi."]
        ctx.write_text(out_root / "EXTRACTION_REPORT.md", "\n".join(L) + "\n")
    return results


def find_terms(ctx: Ctx, project: Path, terms: list[str], context: int = 80) -> list[dict]:
    """Cari istilah pada teks jalur terpilih; kembalikan nama berkas + halaman (membantu LOKASI_SUMBER)."""
    out = []
    folder = Path(project) / "04_EXTRACTION"
    for f in sorted(folder.glob("*/path_B_pymupdf/text_marked.txt")) + sorted(folder.glob("*/path_A_poppler/text_marked.txt")):
        txt = f.read_text(encoding="utf-8", errors="replace")
        for pm in re.split(r"(?=\[\[PAGE \d+\]\])", txt):
            m = re.match(r"\[\[PAGE (\d+)\]\]", pm)
            page = int(m.group(1)) if m else 0
            for t in terms:
                for hit in re.finditer(re.escape(t), pm, re.I):
                    s = max(0, hit.start() - context)
                    out.append({"pdf": f.parent.parent.name, "jalur": f.parent.name, "page": page, "term": t, "context": pm[s:hit.end() + context].replace("\n", " ")})
    return out
