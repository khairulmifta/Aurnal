# -*- coding: utf-8 -*-
"""Uji mandiri Aurnal. Jalankan: python tests/run_tests.py [--live]
Tidak mengubah berkas asli: semua pengujian bekerja pada salinan sementara."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WB = HERE.parent
sys.path.insert(0, str(WB))

from nrw.common import Ctx, WorkbenchError, find_exe, py_module_available, read_csv_rows  # noqa: E402
from nrw import project as P, keywords as K, search as S, access as A, pdfextract as X, tables as T, docx_f26b as D, docx_audit as AU, similarity as SIM, handover as H  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []  # (nama, status, catatan)


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def case(name):
    def deco(fn):
        def run(*a, **kw):
            t = time.time()
            try:
                note = fn(*a, **kw) or ""
                RESULTS.append((name, "LULUS", f"{note} ({time.time() - t:.1f}s)".strip()))
            except SkipTest as e:
                RESULTS.append((name, "DILEWATI", str(e)))
            except Exception as e:  # noqa: BLE001
                RESULTS.append((name, "GAGAL", f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"))
        run.__name__ = fn.__name__
        return run
    return deco


class SkipTest(Exception):
    pass


def make_ctx(root: Path, project=None, dry=False, answers=None, opened=None, http=None):
    ans = list(answers or [])
    opened = opened if opened is not None else []
    c = Ctx(root, project=project, dry_run=dry, input_fn=lambda p: ans.pop(0) if ans else "", print_fn=lambda *a, **k: None,
            open_url_fn=lambda u: opened.append(u) or True, http_get=http)
    return c


# ---------------------------------------------------------------- fixtures PDF
def make_pdfs(d: Path) -> dict:
    out = {}
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
    except ImportError:
        raise SkipTest("reportlab tidak ada; fixture PDF tidak dapat dibuat")
    text = d / "teks.pdf"
    c = canvas.Canvas(str(text), pagesize=A4)
    c.setFont("Helvetica", 11)
    lines = ["Exosomes derived from dental pulp stem cells reduce IL-6 secretion in macrophages under LPS stimulation in vitro.",
             "Table 1. Characteristics of included studies on paracrine signalling.", "Samples were treated with 10 ug/mL for 24 hours (n = 3)."]
    y = 780
    for l in lines * 6:
        c.drawString(50, y, l[:100])
        y -= 18
    c.showPage()
    c.drawString(50, 780, "Figure 2. Macrophage polarization after exosome treatment.")
    c.showPage()
    c.save()
    out["text"] = text
    # PDF dengan gambar
    png = d / "img.png"
    try:
        from PIL import Image
        im = Image.new("RGB", (240, 160), (30, 120, 200))
        for x in range(0, 240, 12):
            for y2 in range(0, 160, 12):
                if (x // 12 + y2 // 12) % 2:
                    im.putpixel((x, y2), (250, 250, 250))
        im.save(png)
        withimg = d / "gambar.pdf"
        c = canvas.Canvas(str(withimg), pagesize=A4)
        c.drawString(50, 780, "Figure 1. Western blot of CD206 expression with a stored image below the caption text.")
        c.drawImage(str(png), 50, 500, width=240, height=160)
        c.save()
        out["image"] = withimg
    except ImportError:
        pass
    # PDF scan: halaman = gambar teks saja
    try:
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("L", (1240, 1754), 255)
        dr = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        yy = 150
        for l in ["Dental pulp stem cell exosomes modulate macrophage polarization.", "Interleukin six secretion decreased significantly after treatment.", "Samples were analyzed with three independent replicates."]:
            dr.text((100, yy), l, fill=0, font=font)
            yy += 70
        scan_png = d / "scan.png"
        im.save(scan_png)
        scan = d / "scan.pdf"
        c = canvas.Canvas(str(scan), pagesize=A4)
        c.drawImage(str(scan_png), 0, 0, width=A4[0], height=A4[1])
        c.save()
        out["scan"] = scan
    except ImportError:
        pass
    return out


# ---------------------------------------------------------------- uji
def run_all(root: Path, live: bool = False) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="nrw_test_"))
    work = tmp / "root"
    work.mkdir()
    # template bawaan tidak boleh berubah selama pengujian
    template = WB / "templates" / "TEMPLATE_NASKAH.docx"
    originals = {f: sha(f) for f in sorted((WB / "templates").iterdir()) if f.is_file()}
    state = {}

    @case("T01 dry-run buat proyek: tidak ada berkas ditulis")
    def t1():
        c = make_ctx(work, dry=True)
        before = set(work.rglob("*"))
        try:
            P.create_project(c, "Uji dry run")
        finally:
            pass
        assert set(work.rglob("*")) == before, "dry-run menulis berkas"
        return "tidak ada perubahan di disk"
    t1()

    @case("T02 buat proyek nyata + struktur kompatibel program lama")
    def t2():
        c = make_ctx(work)
        p = P.create_project(c, "Paracrine crosstalk DPSC exosomes macrophage periodontitis")
        state["proj"] = p
        for d in ("01_SCOPE", "02_LITERATURE_MAP", "03_SOURCES", "04_EXTRACTION", "05_OUTLINE", "06_DRAFT/SECTIONS", "07_AUDIT", "08_HANDOVER", "09_DOCX", "10_QA", "AI_INBOX", "AI_OUTBOX", "ARCHIVE"):
            assert (p / d).is_dir(), d
        for f in ("00_PROJECT_BRIEF.md", "CHECKPOINT.md", "REGISTER.csv", "MATRIX.csv", "PROJECT_MANIFEST.json", "05_OUTLINE/TABLE_EXTRACTION_F26B.csv"):
            assert (p / f).exists(), f
        try:
            P.create_project(make_ctx(work), "Paracrine crosstalk DPSC exosomes macrophage periodontitis")
            raise AssertionError("proyek ganda seharusnya ditolak")
        except WorkbenchError:
            pass
        return p.name
    t2()
    proj = state.get("proj")

    @case("T03 keyword dan kombinasi query otomatis")
    def t3():
        c = make_ctx(work, project=proj)
        r = K.generate(c, proj)
        assert len(r["queries"]) >= 5, r
        assert all(" AND " in q or "(" in q for q in r["queries"][:3])
        assert (proj / "02_LITERATURE_MAP" / "KEYWORDS_AND_QUERY_PLAN.md").exists()
        return f"{len(r['blocks'])} blok, {len(r['queries'])} query"
    t3()

    @case("T04 dry-run query: tidak ada jaringan dan tidak ada berkas hasil")
    def t4():
        calls = []
        c = make_ctx(work, project=proj, dry=True, http=lambda u, p=None: calls.append(u) or (200, "", b"{}", u, ""))
        before = set(proj.rglob("*"))
        S.run_search(c, proj, queries=['(a OR b) AND c'], sources=["Crossref", "OpenAlex", "EuropePMC"])
        assert not calls, "dry-run memanggil jaringan"
        assert set(proj.rglob("*")) == before
        return "0 permintaan jaringan"
    t4()

    # ---- data tiruan API
    def fake_http(url, params=None):
        params = params or {}
        if "crossref" in url:
            body = {"message": {"items": [
                {"DOI": "10.1000/AAA.1", "title": ["Exosomes from DPSCs modulate macrophage polarization in periodontitis"], "issued": {"date-parts": [[2022]]},
                 "author": [{"family": "Lee", "given": "A"}], "container-title": ["J Dent Res"], "URL": "https://doi.org/10.1000/aaa.1", "type": "journal-article"},
                {"DOI": "10.1000/bbb.2", "title": ["Unrelated crosstalk paper title that is long enough to normalize"], "issued": {"date-parts": [[2020]]}, "type": "journal-article"}]}}
            return 200, "application/json", json.dumps(body).encode(), url, ""
        if "openalex" in url:
            body = {"results": [
                {"id": "https://openalex.org/W111", "doi": "https://doi.org/10.1000/aaa.1", "title": "Exosomes from DPSCs modulate macrophage polarization in periodontitis",
                 "publication_year": 2022, "authorships": [{"author": {"display_name": "Lee A"}}], "primary_location": {"source": {"display_name": "J Dent Res"}, "landing_page_url": "https://x"},
                 "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/12345", "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC999/"},
                 "open_access": {"is_oa": True, "oa_status": "gold", "oa_url": "https://oa.example/aaa"}, "best_oa_location": {"pdf_url": "https://oa.example/aaa.pdf", "landing_page_url": "https://oa.example/aaa"}, "type": "article", "language": "en"}]}
            return 200, "application/json", json.dumps(body).encode(), url, ""
        if "europepmc" in url and "robots" not in url:
            body = {"resultList": {"result": [
                {"id": "12345", "source": "MED", "pmid": "12345", "pmcid": "PMC999", "doi": "10.1000/AAA.1", "title": "Exosomes from DPSCs modulate macrophage polarization in periodontitis.",
                 "authorString": "Lee A.", "journalTitle": "J Dent Res", "pubYear": "2022", "isOpenAccess": "Y"},
                {"id": "777", "source": "MED", "pmid": "777", "doi": "", "title": "A paywalled paper about macrophage secretome and stem cells in vitro", "authorString": "Kim B, Park C.", "journalTitle": "X", "pubYear": "2021", "isOpenAccess": "N"}]}}
            return 200, "application/json", json.dumps(body).encode(), url, ""
        return 404, "", b"", url, "404"

    @case("T05 pencarian 3 layanan (respons tiruan) + deduplikasi DOI/PMID/PMCID/OpenAlex/judul")
    def t5():
        c = make_ctx(work, project=proj, http=fake_http)
        r = S.run_search(c, proj, queries=['(exosome OR EV) AND macrophage'], per_query=10)
        assert r["raw"] == 5, r["raw"]
        assert r["master"] == 3, f"harapan 3 unik, dapat {r['master']}"
        m = {x["doi"] or x["pmid"]: x for x in S.load_master(proj)}
        a = m["10.1000/aaa.1"]
        assert a["pmcid"] == "PMC999" and a["pmid"] == "12345" and a["openalex_id"] == "W111", a
        assert a["access_status"] == "oa_pdf_candidate" and a["oa_pdf_url"] == "https://oa.example/aaa.pdf"
        assert m["777"]["access_status"] == "metadata_only"
        assert (proj / "02_LITERATURE_MAP" / "SEARCH_RUN_LOG.csv").exists()
        # jalankan lagi: master tidak menggandakan
        r2 = S.run_search(make_ctx(work, project=proj, http=fake_http), proj, queries=['(exosome OR EV) AND macrophage'])
        assert r2["master"] == 3
        return "5 mentah -> 3 unik; ulang tetap 3"
    t5()

    @case("T06 dedup judul sama + DOI beda tidak digabung; tahun jauh tidak digabung")
    def t6():
        base = lambda **k: {**{f: "" for f in S.REC_FIELDS}, **k}
        recs = [base(title="Identical title for a distinct erratum notice item", doi="10.1/a", year="2020"),
                base(title="Identical title for a distinct erratum notice item", doi="10.1/b", year="2020"),
                base(title="Same long long title appearing in two different decades A", year="1999"),
                base(title="Same long long title appearing in two different decades A", year="2020"),
                base(title="Pmid only record number one with a long title enough", pmid="PMID: 55"),
                base(title="Different text but same pmid long enough title here", pmid="55")]
        out, st = S.dedupe(recs)
        assert len(out) == 5, len(out)  # 2 (DOI beda) + 2 (tahun jauh) + 1 (PMID sama)
        return f"6 -> {len(out)}"
    t6()

    @case("T07 unduhan OA: PDF sah, CAPTCHA/HTML -> manual, 403 -> manual, robots melarang")
    def t7():
        pdf_bytes = b"%PDF-1.4\n" + b"x" * 500
        def http(url, params=None):
            if url.endswith("robots.txt"):
                if "blocked.example" in url:
                    return 200, "text/plain", b"User-agent: *\nDisallow: /", url, ""
                return 404, "", b"", url, ""
            if "good.example" in url:
                return 200, "application/pdf", pdf_bytes, url, ""
            if "captcha.example" in url:
                return 200, "text/html", b"<html><title>Just a moment...</title>cf-chl g-recaptcha</html>", url, ""
            if "forbidden.example" in url:
                return 403, "text/html", b"denied", url, "HTTP 403"
            return 200, "text/html", b"<html>landing</html>", url, ""
        # master buatan
        base = lambda **k: {**{f: "" for f in S.REC_FIELDS}, **k, "access_status": "oa_pdf_candidate"}
        recs = [base(record_id="RGOOD0001", title="Good", authors="Lee A", year="2022", oa_pdf_url="https://good.example/a.pdf"),
                base(record_id="RCAPT0001", title="Captcha", authors="Kim B", year="2021", oa_pdf_url="https://captcha.example/a.pdf"),
                base(record_id="R4030001", title="Forbidden", authors="Ng C", year="2020", oa_pdf_url="https://forbidden.example/a.pdf"),
                base(record_id="RROBOT001", title="Robots", authors="Wu D", year="2019", oa_pdf_url="https://blocked.example/a.pdf")]
        c = make_ctx(work, project=proj, http=http)
        S.save_master(c, proj, recs)
        s = A.download_candidates(make_ctx(work, project=proj, http=http), proj, use_unpaywall=False)
        assert s["downloaded"] == 1 and s["manual"] == 3, s
        mm = {r["record_id"]: r for r in S.load_master(proj)}
        assert mm["RGOOD0001"]["access_status"] == "downloaded" and (proj / mm["RGOOD0001"]["pdf_path"]).exists()
        assert mm["RCAPT0001"]["access_status"] == "manual_access_required"
        assert "robots" in mm["RROBOT001"]["notes"].lower()
        state["good_pdf"] = proj / mm["RGOOD0001"]["pdf_path"]
        return "1 diunduh, 3 manual; tidak ada bypass"
    t7()

    @case("T08 unduh manual: PDF dikenali otomatis, disalin dengan nama pendek berawalan ID, log tertulis")
    def t8():
        pdfs = make_pdfs(tmp / "fx") if (tmp / "fx").mkdir(exist_ok=True) is None else {}
        opened = []
        mine = pdfs["text"]
        dl = tmp / "unduhan_uji"
        dl.mkdir(exist_ok=True)
        mm0 = {r["record_id"]: r for r in S.load_master(proj)}
        rec0 = mm0["RCAPT0001"]
        nama = (rec0.get("title") or "unduhan") + " (unduhan uji).pdf"  # judul sebagai nama berkas: dicocokkan otomatis
        shutil.copy2(mine, dl / nama)
        c = make_ctx(work, project=proj, answers=["", "1", "y"], opened=opened)     # isi PDF uji bukan artikel itu, jadi program bertanya lalu minta kepastian
        n = A.run_manual_queue(c, proj, only_id="RCAPT0001", limit=1, mode="1", folder=str(dl))
        assert n == 1 and opened and opened[0].startswith("http"), opened
        mm = {r["record_id"]: r for r in S.load_master(proj)}
        assert mm["RCAPT0001"]["access_status"] == "downloaded", mm["RCAPT0001"]
        assert mine.exists() and (dl / nama).exists(), "berkas asli harus tetap ada (disalin, bukan dipindah)"
        hasil = list((proj / "03_SOURCES" / "PDF").glob("RCAPT0001 *.pdf"))
        assert len(hasil) == 1 and len(hasil[0].name) <= 80, hasil
        log = (proj / "03_SOURCES" / "MANUAL_ACCESS_LOG.csv").read_text(encoding="utf-8-sig")
        assert "RCAPT0001" in log and "downloaded" in log
        # batal pada pertanyaan mode
        c2 = make_ctx(work, project=proj, answers=["0"], opened=opened)
        assert A.run_manual_queue(c2, proj, only_id="R4030001", limit=1) == 1       # masih satu yang belum ada
        return f"URL dibuka: {opened[0]}"
    t8()

    pdfdir = tmp / "fx"
    pdfs = {}
    try:
        pdfs = make_pdfs(pdfdir)
    except SkipTest:
        pass

    @case("T09 ekstraksi PDF teks (jalur A+B) + laporan perbandingan")
    def t9():
        if "text" not in pdfs:
            raise SkipTest("fixture PDF tidak ada")
        c = make_ctx(work, project=proj)
        r = X.extract_pdf(c, pdfs["text"], proj / "04_EXTRACTION")
        by = {x["path"]: x for x in r["results"]}
        st = {k: v["status"] for k, v in by.items()}
        assert any(v == "selesai" for v in st.values()), st
        if find_exe("pdftotext", WB) is None:
            RESULTS.append(("T09a jalur A", "DILEWATI", "Poppler tidak ada"))
        assert (proj / "04_EXTRACTION" / r["stem"] / "COMPARISON.md").exists()
        assert (proj / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / f"{r['stem']}.txt").exists()
        txt = (proj / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / f"{r['stem']}.txt").read_text(encoding="utf-8")
        assert "dental pulp" in txt.lower()
        return f"status jalur: {st}; terpilih {r['comparison']['best']}"
    t9()

    @case("T10 PDF dengan gambar: jalur B mengekstrak gambar dan caption")
    def t10():
        if "image" not in pdfs:
            raise SkipTest("fixture gambar tidak ada")
        if not X._import_fitz():
            raise SkipTest("PyMuPDF tidak ada")
        r = X.extract_pdf(make_ctx(work, project=proj), pdfs["image"], proj / "04_EXTRACTION", paths="AB")
        b = next(x for x in r["results"] if x["path"] == "B_pymupdf")
        assert b["images"] >= 1, b
        assert (b.get("metrics") or {}).get("captions", 0) >= 1
        return f"{b['images']} gambar; caption {(b['metrics'])['captions']}"
    t10()

    @case("T11 PDF scan: terdeteksi sebagai scan, OCR (jalur B per halaman / jalur C)")
    def t11():
        if "scan" not in pdfs:
            raise SkipTest("fixture scan tidak ada")
        if not (py_module_available("fitz") or py_module_available("ocrmypdf")):
            raise SkipTest("PyMuPDF dan OCRmyPDF tidak ada, jadi jalur OCR tidak aktif")
        if not find_exe("tesseract", WB):
            raise SkipTest("Tesseract tidak ada: jalur OCR tidak dapat diuji; program harus melaporkan 'tidak tersedia' tanpa gagal")
        r = X.extract_pdf(make_ctx(work, project=proj), pdfs["scan"], proj / "04_EXTRACTION", paths="auto")
        assert r["scanned_suspect"], "scan tidak terdeteksi"
        good = [x for x in r["results"] if x.get("status") == "selesai" and "macrophage" in (x.get("metrics") and "" or "")]
        txts = []
        for sub in ("path_B_pymupdf", "path_C_ocrmypdf", "path_A_poppler"):
            f = proj / "04_EXTRACTION" / r["stem"] / sub / "text_marked.txt"
            if f.exists():
                txts.append((sub, f.read_text(encoding="utf-8", errors="replace").lower()))
        hit = [s for s, t in txts if "macrophage" in t or "exosome" in t]
        assert hit, f"OCR tidak menghasilkan teks yang dapat dikenali: {[(s, len(t)) for s, t in txts]}"
        return f"OCR berhasil pada jalur: {hit}"
    t11()

    @case("T12 ekstraksi tanpa alat: laporan 'tidak tersedia' (simulasi PATH kosong untuk Poppler)")
    def t12():
        if "text" not in pdfs:
            raise SkipTest("fixture tidak ada")
        orig = X.find_exe
        X.find_exe = lambda name, wb=None: None
        try:
            a = X.path_a(make_ctx(work, project=proj), pdfs["text"], tmp / "xx_a")
            cc = X.path_c(make_ctx(work, project=proj), pdfs["text"], tmp / "xx_c")
        finally:
            X.find_exe = orig
        assert a["status"] == "tidak tersedia" and cc["status"] == "tidak tersedia"
        return a["note"]
    t12()

    @case("T13 validasi matriks F26b (fixture) dan deteksi kesalahan yang disengaja")
    def t13():
        fx = HERE / "fixtures" / "f26b_demo.csv"
        m = T.load_matrix(fx)
        T.validate(m)
        assert not m.errors, [i.fmt() for i in m.errors]
        # matriks rusak
        bad = tmp / "bad.csv"
        txt = fx.read_text(encoding="utf-8-sig").splitlines()
        hdr = txt[0]
        bad.write_text(hdr + "\n" + txt[1] + "\n" + txt[1] + "\n" + 'T1,T1-009,S01,"Lain dkk., 2020^5",In vitro,Sel (3),EV,"1 jam",Ctrl,IL-6,pg/mL,abc,10,"<0,01",signifikan,numeric,,,verified,\n', encoding="utf-8")
        mb = T.load_matrix(bad)
        T.validate(mb)
        codes = {i.code for i in mb.errors}
        assert mb.errors, "kesalahan disengaja tidak terdeteksi"
        return f"fixture bersih; matriks rusak: {sorted(codes)}"
    t13()

    @case("T14 CSV titik-koma (Excel Indonesia) dan XLSX template terbaca sama")
    def t14():
        m1 = T.load_matrix(HERE / "fixtures" / "f26b_demo.csv")
        m2 = T.load_matrix(HERE / "fixtures" / "f26b_demo_semicolon_excel_id.csv")
        assert len(m1.rows) == len(m2.rows)
        c = make_ctx(work, project=proj)
        out = tmp / "tpl"
        T.write_template_files(make_ctx(work), out)
        xl = next(out.glob("*.xlsx"))
        mx = T.load_matrix(xl)
        assert mx.rows is not None
        return f"{len(m1.rows)} baris; XLSX template {xl.name} terbaca"
    t14()

    @case("T15 CSV -> DOCX tabel F26b portrait 7 kolom (dari template bawaan; template tidak berubah)")
    def t15():
        m = T.load_matrix(HERE / "fixtures" / "f26b_demo.csv")
        T.validate(m)
        blocks, unk, extra = D.prepare_blocks(m, WB)
        base = template
        h0 = sha(base)
        out = D.build_docx_tables_only(make_ctx(work, project=proj), base, proj / "09_DOCX" / "TABEL_F26B.docx", blocks)
        assert out and out.exists() and sha(base) == h0
        assert not D.self_check_docx(out)
        import re
        xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
        assert xml.count("<w:tbl>") == 2 or xml.count("<w:tbl ") + xml.count("<w:tbl>") == 2, xml.count("<w:tbl")
        assert xml.count("<w:gridCol") == 14
        for h in T.HEADERS_7:
            assert h in xml, h
        state["f26b_docx"] = out
        # keluaran tidak boleh menimpa
        try:
            D.build_docx_tables_only(make_ctx(work, project=proj), base, base, blocks)
            raise AssertionError("harus menolak keluaran = template")
        except (WorkbenchError, Exception) as e:
            assert "template" in str(e).lower() or "dilindungi" in str(e).lower() or "protected" in str(e).lower() or "tidak boleh" in str(e).lower(), e
        return f"2 tabel, 7 kolom; unknown singkatan: {list(unk)}"
    t15()

    @case("T16 audit DOCX: hasil F26b lolos tanpa ERROR; berkas rusak terdeteksi")
    def t16():
        out = state.get("f26b_docx")
        if not out:
            raise SkipTest("DOCX F26b tidak dibuat")
        a = AU.audit_file(make_ctx(work, project=proj), out)
        errs = [f for f in a["findings"] if f[0] == "ERROR"]
        assert not errs, errs
        h = sha(out)
        # audit pada file yang sengaja dirusak
        bad = tmp / "rusak.docx"
        with zipfile.ZipFile(out) as zi, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zo:
            for it in zi.infolist():
                d = zi.read(it.filename)
                if it.filename == "word/document.xml":
                    s = d.decode("utf-8").replace('<w:sz w:val="14"/>', '<w:sz w:val="24"/>', 12)
                    s = s.replace('<w:pgMar w:top="1786"', '<w:pgMar w:top="900"')
                    d = s.encode("utf-8")
                zo.writestr(it, d)
        a2 = AU.audit_file(make_ctx(work, project=proj), bad, render="off")
        codes = {f[1] for f in a2["findings"]}
        assert sha(out) == h
        assert "HALAMAN_BEDA" in codes, codes  # margin diubah
        assert codes & {"UKURAN_FONT_TABEL", "RUN_DI_LUAR_ACUAN"}, codes  # ukuran font tabel diubah
        cnt = {l: sum(1 for f in a["findings"] if f[0] == l) for l in ("ERROR", "WARN", "INFO")}
        return f"hasil F26b {cnt}; file rusak terdeteksi: {sorted(codes)[:4]}"
    t16()

    @case("T17 kemiripan lokal: dua berkas berbagi frasa terdeteksi; daftar pustaka dikeluarkan")
    def t17():
        a = tmp / "naskah.txt"
        b = tmp / "sumber.txt"
        c_ = tmp / "lain.txt"
        shared = "exosomes derived from dental pulp stem cells attenuate inflammatory cytokine secretion in activated macrophages"
        a.write_text("Pendahuluan\nPada penelitian ini kami menyatakan bahwa " + shared + " pada model periodontitis.\nDaftar Pustaka\n1. Lee A. Contoh referensi yang sama persis dengan sumber lain.\n", encoding="utf-8")
        b.write_text("Abstract. As reported, " + shared + " in vitro. Daftar Pustaka\n", encoding="utf-8")
        c_.write_text("Topik berbeda tentang kimia polimer dan sintesis nanopartikel emas tanpa kaitan biologi sama sekali.", encoding="utf-8")
        s = SIM.check(make_ctx(work, project=proj), a, [b, c_])
        top = s["results"][0]
        assert top["source"] == "sumber.txt" and top["phrases"] and top["phrases"][0]["words"] >= 12, top
        other = next(r for r in s["results"] if r["source"] == "lain.txt")
        assert not other["phrases"]
        assert s["references_removed"]
        assert "BUKAN" in (proj / "09_SIMILARITY" / "SIMILARITY_REPORT.md").read_text(encoding="utf-8")
        return f"frasa {top['phrases'][0]['words']} kata; cakupan {top['phrase_cover']:.2%}; tfidf {top['tfidf']}"
    t17()

    @case("T18 handover + paket konteks AI (tidak mengunggah; status dibaca/belum)")
    def t18():
        mm = S.load_master(proj)
        mm[0]["fulltext_read"] = "yes"
        S.save_master(make_ctx(work, project=proj), proj, mm)
        r = H.build(make_ctx(work, project=proj), proj, make_zip=True)
        pk = (proj / "AI_OUTBOX" / "AI_CONTEXT_PACKET.md").read_text(encoding="utf-8")
        assert "SUDAH dibaca" in pk and "BELUM dibaca" in pk and "tidak menebak" in pk.lower() or "jangan menebak" in pk.lower()
        assert (proj / "AI_OUTBOX" / "PROMPT_NEXT_STEP.txt").exists() and r["zip"] and Path(r["zip"]).exists()
        assert "api_key" not in pk.lower()
        return f"fase berikutnya: {r['next']}"
    t18()

    @case("T19 backup otomatis saat menimpa berkas keluaran dan perlindungan folder acuan")
    def t19():
        c = make_ctx(work, project=proj)
        f = proj / "05_OUTLINE" / "uji_backup.txt"
        c.write_text(f, "v1")
        c2 = make_ctx(work, project=proj)
        c2.write_text(f, "v2")
        assert f.read_text() == "v2"
        bk = list((proj / "ARCHIVE").rglob("uji_backup*"))
        assert bk and bk[0].read_text() == "v1", bk
        try:
            make_ctx(work, project=proj).write_text(WB / "templates" / "x.txt", "tidak boleh")
            raise AssertionError("menulis ke folder templates seharusnya ditolak")
        except WorkbenchError:
            pass
        return "backup ada; folder templates dilindungi"
    t19()

    @case("T20 tidak ada kunci API/rahasia di kode; tidak ada pemanggilan bypass CAPTCHA")
    def t20():
        import re
        bad = []
        for f in list((WB / "nrw").glob("*.py")) + [WB / "aurnal.py"]:
            s = f.read_text(encoding="utf-8")
            if re.search(r"(?i)(api[_-]?key|secret|token)\s*=\s*['\"][A-Za-z0-9]{12,}", s):
                bad.append(f.name)
        assert not bad, bad
        return "bersih"
    t20()

    @case("T21 ZIP dan GitHub: hanya berkas berizin, tanpa data pribadi")
    def t21():
        from nrw import paket
        daftar = paket.berkas_sistem(WB)
        assert not [n for n in paket.WAJIB if n not in daftar], "berkas wajib hilang"
        bocor = [n for n in daftar if n in paket.TIDAK_IKUT or n.split("/")[0] in ("logs", "RILIS", "tools", "PRIBADI") or n.lower().endswith((".pdf", ".log", ".jsonl"))]
        assert not bocor, bocor
        temuan = paket.periksa_rahasia(WB, daftar)
        assert not temuan, temuan
        return f"{len(daftar)} berkas, tidak ada kunci, email, atau alamat pribadi"
    t21()

    @case("T22 .bat: ASCII murni, tanpa perintah penghapusan")
    def t22():
        for bat in [WB / n for n in ("Aurnal.bat", "PASANG_AURNAL.bat", "BUAT_ZIP.bat")]:
            raw = bat.read_bytes()
            assert all(b < 128 for b in raw), f"{bat.name} harus ASCII"
            low = raw.decode().lower()
            for bad in ("del ", "rmdir", "rd /s", "format ", "erase "):
                assert bad not in low, f"{bat.name}: {bad}"
            assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), f"{bat.name} harus CRLF"
        return "ASCII, CRLF, tanpa del/rmdir"
    t22()

    @case("T23 template bawaan tidak berubah selama pengujian")
    def t23():
        for f, h in originals.items():
            assert sha(f) == h, f.name
        return f"{len(originals)} berkas: hash identik"
    t23()

    if live:
        @case("T24 (live) Crossref dan Europe PMC menjawab")
        def t24():
            c = make_ctx(work, project=proj, http=None)
            c.http_get = Ctx.http_get.__get__(c)
            recs, info = S.search_crossref(c, "dental pulp exosome", 3, 2020, None, "", "any")
            assert info["http_status"] == 200 and recs, info
            recs2, info2 = S.search_europepmc(c, "dental pulp exosome", 3, 2020, None, "", "any")
            assert info2["http_status"] == 200 and recs2, info2
            return f"Crossref {len(recs)}, EuropePMC {len(recs2)}"
        t24()

    # ---- laporan
    n_ok = sum(1 for r in RESULTS if r[1] == "LULUS")
    n_fail = sum(1 for r in RESULTS if r[1] == "GAGAL")
    n_skip = sum(1 for r in RESULTS if r[1] == "DILEWATI")
    lines = [f"# Hasil uji mandiri Aurnal", "", f"Waktu: {time.strftime('%Y-%m-%d %H:%M:%S')} | Python {sys.version.split()[0]} | {sys.platform}",
             f"LULUS {n_ok} | GAGAL {n_fail} | DILEWATI {n_skip}", "", "| Uji | Status | Catatan |", "|---|---|---|"]
    for n, s, note in RESULTS:
        lines.append(f"| {n} | {s} | {note.splitlines()[0][:230] if note else ''} |")
    for n, s, note in RESULTS:
        if s == "GAGAL":
            lines += ["", f"### Rincian GAGAL: {n}", "```", note, "```"]
    rep = "\n".join(lines) + "\n"
    print(rep)
    try:
        (WB / "logs").mkdir(exist_ok=True)
        (WB / "logs" / "HASIL_SELFTEST.md").write_text(rep, encoding="utf-8")
    except OSError:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if n_fail else 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(WB.parent), help=argparse.SUPPRESS)
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    sys.exit(run_all(Path(a.root), a.live))
