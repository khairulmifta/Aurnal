# -*- coding: utf-8 -*-
"""Aurnal: dari pencarian literatur sampai naskah narrative review. Menu interaktif dan baris perintah.
Inti program hanya memakai pustaka standar Python. Pustaka tambahan dipakai bila ada (lihat requirements.txt)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from nrw import NAMA, __version__  # noqa: E402
from nrw.common import TEMPLATES, Ctx, WorkbenchError, list_projects  # noqa: E402

TEMPLATE_NASKAH = "TEMPLATE_NASKAH.docx"


def need_project(ctx: Ctx, args) -> Path:
    from nrw import project as P
    if getattr(args, "project", None):
        p = P.select_project(ctx, args.project)
    elif ctx.project:
        p = ctx.project
    else:
        projs = list_projects(ctx.root)
        if len(projs) == 1:
            p = projs[0]
        elif not projs:
            raise WorkbenchError(f"Belum ada proyek di {ctx.root}. Buat dulu lewat menu Proyek baru.")
        else:
            ctx.say("Pilih proyek:")
            for i, q in enumerate(projs, 1):
                ctx.say(f"  [{i}] {q.name}")
            p = P.select_project(ctx, ctx.ask("Nomor proyek: "))
    ctx.project = p.resolve()
    P.ensure_layout(ctx, p) if not ctx.dry_run else None
    return ctx.project


# ---------------------------------------------------------------- perintah
def cmd_diagnose(ctx, a):
    from nrw import diagnose
    diagnose.run(ctx, write=not ctx.dry_run)


def cmd_new_project(ctx, a):
    from nrw import project as P
    title = a.title or ctx.ask("Judul/topik proyek: ")
    p = P.create_project(ctx, title, a.scope or "", a.language)
    ctx.say(f"Proyek dibuat: {p}")


def cmd_keywords(ctx, a):
    from nrw import keywords
    p = need_project(ctx, a)
    r = keywords.generate(ctx, p, title=a.title, domain=a.domain or "", force=a.force)
    ctx.say(f"{len(r['queries'])} query dibuat. Lihat 02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md")


def cmd_search(ctx, a):
    from nrw import search
    p = need_project(ctx, a)
    r = search.run_search(ctx, p, sources=a.sources.split(",") if a.sources else None, year_from=a.year_from, year_to=a.year_to,
                          language=a.language or "", article_type=a.article_type, per_query=a.rows)
    ctx.say(f"Mentah {r['raw']} -> unik {r['unique_run']}; master {r['master']}. Lihat 02_LITERATURE_MAP/SEARCH_RESULTS.md")


def cmd_download(ctx, a):
    from nrw import access, gerbang, ui
    p = need_project(ctx, a)
    boleh = gerbang.gerbang_unduh(ctx, p)
    if not boleh:
        ctx.say(ui.peringatan("Tidak ada entri Y yang boleh diunduh. Tidak ada yang diunduh."))
        return
    ctx.say(f"Proyek: {p.name}")
    access.download_candidates(ctx, p, limit=a.limit, record_ids=boleh, use_unpaywall=not a.no_unpaywall)


def cmd_manual(ctx, a):
    from nrw import access
    p = need_project(ctx, a)
    access.run_manual_queue(ctx, p, only_id=a.record, limit=a.limit)


def cmd_rob(ctx, a):
    from nrw import rob
    p = need_project(ctx, a)
    rob.menu(ctx, p, Path(__file__).resolve().parent)


def cmd_extract_data(ctx, a):
    from nrw import ekstraksi
    p = need_project(ctx, a)
    ekstraksi.menu(ctx, p, Path(__file__).resolve().parent)


def cmd_extract(ctx, a):
    from nrw import pdfextract
    p = need_project(ctx, a)
    if a.pdf:
        r = [pdfextract.extract_pdf(ctx, Path(a.pdf), p / "04_EXTRACTION", a.paths, a.ocr)]
    else:
        r = pdfextract.extract_project(ctx, p, a.paths, a.ocr)
    ctx.say(f"{len(r)} PDF diproses. Lihat 04_EXTRACTION/EXTRACTION_REPORT.md")


def cmd_table_template(ctx, a):
    from nrw import tables
    p = need_project(ctx, a)
    paths = tables.write_template_files(ctx, p / "05_OUTLINE")
    for x in paths:
        ctx.say(f"Template: {x}")


def _load_validate(ctx, a, p):
    from nrw import tables
    from nrw import ekstraksi
    src = Path(a.input) if a.input else p / "05_OUTLINE" / "TABLE_EXTRACTION_F26B.csv"
    if not a.input and not src.exists() and any((p / ekstraksi.FOLDER).glob("R*.json")):
        ekstraksi.bangun_tabel(p)                    # belum ada matriks manual: pakai hasil ekstraksi otomatis
        src = p / ekstraksi.TABEL
        ctx.say(f"Memakai tabel hasil ekstraksi otomatis: {src.relative_to(p)}")
    m = tables.load_matrix(src, Path(a.meta) if getattr(a, "meta", None) else None, sheet=getattr(a, "sheet", None), decimal_comma=ctx.config.get("decimal_comma", True))
    tables.validate(m, only_verified=getattr(a, "only_verified", False))
    return m


def cmd_table_validate(ctx, a):
    from nrw import tables
    p = need_project(ctx, a)
    m = _load_validate(ctx, a, p)
    s = tables.summarize(m)
    from nrw import docx_f26b
    blocks, unk, extra = docx_f26b.prepare_blocks(m, ctx.wb_dir, only_verified=a.only_verified)
    ctx.write_text(p / "05_OUTLINE" / "TABLE_VALIDATION_REPORT.md", tables.validation_report_md(m, s, unk))
    tables.write_clean_csv(ctx, m, p / "05_OUTLINE" / "TABLE_EXTRACTION_F26B_clean.csv")
    tables.write_rendered_csv(ctx, m, p / "05_OUTLINE" / "TABLE_RENDERED_PREVIEW.csv")
    ctx.say(f"Validasi: ERROR {len(m.errors)}, WARN {len(m.warnings)}. Laporan: 05_OUTLINE/TABLE_VALIDATION_REPORT.md")
    return 1 if m.errors else 0


def cmd_table_build(ctx, a):
    from nrw import docx_f26b
    p = need_project(ctx, a)
    m = _load_validate(ctx, a, p)
    if m.errors and not a.force:
        ctx.say(f"{len(m.errors)} ERROR pada matriks; DOCX tidak dibuat. Perbaiki dahulu (lihat table-validate) atau gunakan --force.")
        for i in m.errors[:15]:
            ctx.say("  " + i.fmt())
        return 1
    blocks, unk, extra = docx_f26b.prepare_blocks(m, ctx.wb_dir, merge_cells=a.merge_cells, only_verified=a.only_verified)
    if unk:
        ctx.say("Singkatan tidak dikenal (placeholder [LENGKAPI...] di legenda): " + "; ".join(f"{k}: {v}" for k, v in unk.items()))
    base = Path(a.template) if a.template else ctx.wb_dir / TEMPLATES / TEMPLATE_NASKAH
    out_dir = p / "09_DOCX"
    if a.draft:
        out, placed, missing = docx_f26b.insert_into_draft(ctx, Path(a.draft), out_dir / f"{Path(a.draft).stem}_dengan_tabel.docx", blocks, append_unplaced=a.append_unplaced)
        ctx.say(f"Ditempatkan: {placed}; penanda tidak ditemukan: {missing}")
    else:
        out = docx_f26b.build_docx_tables_only(ctx, base, out_dir / "TABEL_F26B.docx", blocks)
    if out:
        probs = docx_f26b.self_check_docx(out)
        ctx.say(f"DOCX: {out}" + (f" | masalah: {probs}" if probs else " | pemeriksaan struktur OK"))
    return 0


def cmd_otomasi(ctx, a):
    from nrw import otomasi
    p = need_project(ctx, a)
    tahap = otomasi.URUTAN if a.tahap == "semua" else (a.tahap,)
    otomasi.jalankan(ctx, p, ctx.wb_dir, tahap, a.cara)
    return 0


def cmd_naskah(ctx, a):
    from nrw import narasi
    p = need_project(ctx, a)
    narasi.menu(ctx, p, ctx.wb_dir)


def cmd_matriks(ctx, a):
    from nrw import editor, sintesis, ui
    p = need_project(ctx, a)
    try:
        r = sintesis.buat(p)
    except ValueError as e:
        ctx.say(ui.peringatan(str(e)))
        return 2
    ctx.say(ui.sukses(f"Matriks sintesis: {r['docx'].relative_to(p)} ({r['ekstraksi']} baris data, {r['risiko_bias']} studi dengan risiko bias)"))
    editor.buka(r["docx"])
    return 0


def cmd_cara_ai(ctx, a):
    """Pilih cara kerja AI online dan uji penutupan tab VS Code."""
    from nrw import editor, jalur_ai, rob, ui
    p = need_project(ctx, a)
    s = rob.Sesi(ctx, p, ctx.wb_dir)
    try:
        jalur = jalur_ai.pilih(s)
        ctx.say(ui.sukses(f"Cara bawaan proyek ini: {jalur_ai.NAMA[jalur]}. Bisa diganti setiap kali menjalankan tahap AI."))
        if s.pilih("Uji buka dan tutup tab VS Code?", [("Ya, uji sekarang", "Sekitar 10 detik. Satu tab uji dibuka lalu ditutup. Jangan menekan apa pun."), ("Tidak", "Kembali ke halaman utama.")], "2") == 1:
            ok, pesan = editor.uji(p / rob.OUTBOX)
            ctx.say((ui.sukses if ok else ui.galat)(pesan))
            ctx.log("uji_tab", berhasil=ok, pesan=pesan)
    except rob.KeluarRob:
        pass
    return 0


def cmd_ekspor(ctx, a):
    from nrw import ekspor, ui
    p = need_project(ctx, a)
    try:
        r = ekspor.bangun(p, ctx)
    except ValueError as e:
        ctx.say(ui.peringatan(str(e)))
        return 2
    ctx.say(f"Naskah DOCX: {r['docx']}")
    ctx.say(f"Referensi: {r['referensi']} | studi tanpa metadata master: {len(r['tanpa_metadata'])} | galat sitasi: {r['sitasi_galat']}")
    if r["kurang"]:
        ctx.say("Masih harus dilengkapi dari PDF (ditandai [LENGKAPI ...] di naskah):")
        for rid, kurang in r["kurang"].items():
            ctx.say(f"  - {rid}: {', '.join(kurang)}")
    ctx.say(f"Laporan sitasi: {r['laporan']}")
    return 1 if r["sitasi_galat"] else 0


def cmd_arsip(ctx, a):
    from nrw import arsip, ui
    p = need_project(ctx, a)
    r = arsip.bangun(p, dry_run=ctx.dry_run)
    ctx.say(f"Arsip: {r['folder']}")
    ctx.say(f"Berkas: {len(r['baris'])} | dilewati (belum ada): {len(r['dilewati'])} | salinan tidak cocok: {len(r['rusak'])}")
    if r["rusak"]:
        ctx.say(ui.galat("Ada salinan yang hash-nya tidak cocok. Ulangi arsip; berkas asli tidak diubah."))
        return 1
    return 0


def cmd_citation(ctx, a):
    from nrw import vancouver
    src = Path(a.docx.strip().strip('"'))
    if not src.is_file():
        ctx.say(f"File tidak ditemukan: {src}")
        ctx.say("Isi dengan path lengkap naskah (.docx, .txt, atau .md).")
        return 2
    p = need_project(ctx, a) if (a.project or ctx.project) else None
    try:
        hasil = vancouver.periksa_file(src)
    except PermissionError as e:
        ctx.say(f"Tidak bisa membaca file (izin ditolak). Tutup file di Word jika sedang terbuka. Detail: {e}")
        return 2
    out_dir = (p / "07_AUDIT") if p else ctx.wb_dir / "logs"
    stem = src.stem
    ctx.write_text(out_dir / f"SITASI_VANCOUVER_{stem}.md", vancouver.tulis_laporan_md(hasil))
    vancouver.tulis_csv(hasil, out_dir / f"SITASI_VANCOUVER_{stem}.csv")
    j = hasil["jumlah"]
    ctx.say(f"Referensi: {hasil['referensi']} | sitasi unik: {hasil['sitasi_unik']} | galat {j['ERROR']}, peringatan {j['WARN']}, info {j['INFO']}")
    for lvl, kode, pesan in hasil["temuan"][:40]:
        ctx.say(f"  {lvl}: {pesan}")
    if len(hasil["temuan"]) > 40:
        ctx.say(f"  ... {len(hasil['temuan']) - 40} temuan lain ada di laporan.")
    ctx.say(f"Laporan: {out_dir / ('SITASI_VANCOUVER_' + stem + '.md')}")
    return 1 if j["ERROR"] else 0


def cmd_audit(ctx, a):
    from nrw import docx_audit
    src = Path(a.docx.strip().strip('"'))
    if src.is_dir():
        found = sorted(src.glob("*.docx"))
        ctx.say(f"Yang dimasukkan adalah FOLDER, bukan file DOCX: {src}")
        if found:
            ctx.say("File .docx yang ada di folder itu (salin salah satu namanya):")
            for f in found:
                ctx.say(f"  - {f.name}")
            ctx.say(f"Contoh: ketik path lengkap, misalnya {found[0]}")
        else:
            ctx.say("Tidak ada file .docx di folder itu.")
        return 2
    if not src.is_file():
        ctx.say(f"File tidak ditemukan: {src}")
        ctx.say("Periksa ejaan path. Gunakan path lengkap file .docx, misalnya D:\\Naskah\\draf.docx")
        return 2
    p = need_project(ctx, a) if (a.project or ctx.project) else None
    try:
        res = docx_audit.audit_file(ctx, src, render=a.render)
    except PermissionError as e:
        ctx.say(f"Tidak bisa membaca file (izin ditolak). Tutup file di Word jika sedang terbuka, lalu coba lagi. Detail: {e}")
        return 2
    out_dir = (p / "07_AUDIT") if p else ctx.wb_dir / "logs"
    stem = Path(a.docx).stem
    ctx.write_text(out_dir / f"DOCX_AUDIT_{stem}.md", docx_audit.report_md(res, Path(a.docx)))
    ctx.write_text(out_dir / f"DOCX_AUDIT_{stem}.json", docx_audit.to_json(res))
    cnt = {l: sum(1 for f in res["findings"] if f[0] == l) for l in ("ERROR", "WARN", "INFO")}
    ctx.say(f"Audit: {cnt}. Laporan: {out_dir / ('DOCX_AUDIT_' + stem + '.md')}")
    return 1 if cnt["ERROR"] else 0


def cmd_similarity(ctx, a):
    from nrw import similarity
    p = need_project(ctx, a)
    srcs = [Path(x) for x in a.against] if a.against else sorted((p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY").glob("*.txt"))
    if a.old_dir:
        srcs += sorted(Path(a.old_dir).glob("*.docx")) + sorted(Path(a.old_dir).glob("*.md")) + sorted(Path(a.old_dir).glob("*.txt"))
    if not srcs:
        ctx.say("Tidak ada pembanding. Ekstrak PDF dahulu atau gunakan --against.")
        return 1
    s = similarity.check(ctx, Path(a.manuscript), srcs)
    for r in s["results"][:10]:
        ctx.say(f"  {r['source']}: frasa {r['phrase_cover'] * 100:.1f}% | n-gram {r['ngram']['overlap_of_A'] * 100:.1f}%")
    ctx.say("Ingat: ini bukan Turnitin dan bukan jaminan bebas plagiarisme.")


def cmd_handover(ctx, a):
    from nrw import handover
    p = need_project(ctx, a)
    r = handover.build(ctx, p, make_zip=a.zip)
    ctx.say(f"Handover dibuat. Fase berikutnya: {r['next']}. File di AI_OUTBOX/ (diunggah SENDIRI oleh Anda; program tidak mengunggah).")


def cmd_screen(ctx, a):
    from nrw import screen as S
    p = need_project(ctx, a)
    aksi = a.aksi
    if not aksi:
        from nrw import ui
        ctx.say("\n" + ui.judul("Screening sebelum unduh"))
        ctx.say("\n".join(ui.menu([(str(i), label) for i, (k, label) in enumerate(S.AKSI, 1)])))
        pilih = ctx.ask("\nPilih nomor tahap > ").strip()
        if not pilih.isdigit() or not (1 <= int(pilih) <= len(S.AKSI)):
            ctx.say("Dibatalkan.")
            return 0
        aksi = S.AKSI[int(pilih) - 1][0]
    return S.jalankan(ctx, p, aksi, workers=a.workers, paksa=a.paksa, n=a.n)


def cmd_keys(ctx, a):
    from nrw import keys as K
    K.run(ctx)
    return 0


def cmd_lokasi(ctx, a):
    from nrw import lokasi, ui
    if a.folder:
        ctx.say(ui.sukses(f"Proyek disimpan di {lokasi.pakai(ctx, Path(a.folder))}"))
    else:
        lokasi.atur(ctx)
    return 0


def cmd_buat_zip(ctx, a):
    from nrw import paket
    paket.menu(ctx, a.jenis or "")
    return 0


def cmd_ikon(ctx, a):
    from nrw import pasang, ui
    ok, pesan = pasang.buat_ikon(ctx)
    ctx.say((ui.sukses if ok else ui.peringatan)(pesan))
    ctx.log("ikon", berhasil=ok, pesan=pesan)
    return 0 if ok else 1


def cmd_pasang(ctx, a):
    from nrw import pasang
    return pasang.jalankan(ctx)


def cmd_selftest(ctx, a):
    import runpy
    sys.argv = ["run_tests.py"]
    try:
        runpy.run_path(str(HERE / "tests" / "run_tests.py"), run_name="__main__")
    except SystemExit as e:  # run_tests memanggil sys.exit; jangan menutup menu
        ctx.say(f"\nUji mandiri selesai (kode {e.code}). Hasil tersimpan: {HERE / 'logs' / 'HASIL_SELFTEST.md'}")


def build_parser():
    ap = argparse.ArgumentParser(prog="aurnal", description=f"{NAMA} {__version__}: dari pencarian literatur sampai naskah narrative review")
    ap.add_argument("--folder-proyek", "--root", dest="root", default="", help="folder tempat semua proyek; kosong = pengaturan komputer ini")
    ap.add_argument("--project", help="nama/nomor proyek")
    ap.add_argument("--dry-run", action="store_true", help="tampilkan tindakan tanpa menulis/menjalankan jaringan")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("menu", help="menu interaktif")
    sub.add_parser("diagnose", help="cek dependency")
    s = sub.add_parser("new-project"); s.add_argument("--title"); s.add_argument("--scope"); s.add_argument("--language", default="Indonesia")
    s = sub.add_parser("keywords"); s.add_argument("--title"); s.add_argument("--domain"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("search"); s.add_argument("--sources", help="Crossref,OpenAlex,EuropePMC,PubMed,Preprints,SemanticScholar,DOAJ,Zenodo (kosong = semua)"); s.add_argument("--year-from", type=int); s.add_argument("--year-to", type=int)
    s.add_argument("--language"); s.add_argument("--article-type", default="any", choices=["any", "article", "review"]); s.add_argument("--rows", type=int)
    s = sub.add_parser("download"); s.add_argument("--limit", type=int, default=50); s.add_argument("--no-unpaywall", action="store_true")
    s = sub.add_parser("manual"); s.add_argument("--record"); s.add_argument("--limit", type=int, default=20)
    s = sub.add_parser("extract"); s.add_argument("--pdf"); s.add_argument("--paths", default="auto", help="auto | A | B | C | AB | ABC"); s.add_argument("--ocr", default="auto", choices=["auto", "off"])
    sub.add_parser("rob")
    sub.add_parser("extract-data")
    sub.add_parser("table-template")
    for nm in ("table-validate", "table-build"):
        s = sub.add_parser(nm); s.add_argument("--input"); s.add_argument("--meta"); s.add_argument("--sheet"); s.add_argument("--only-verified", action="store_true")
        if nm == "table-build":
            s.add_argument("--template"); s.add_argument("--draft"); s.add_argument("--merge-cells", action="store_true"); s.add_argument("--append-unplaced", action="store_true"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("audit-docx"); s.add_argument("docx"); s.add_argument("--render", default="auto", choices=["auto", "off"])
    s = sub.add_parser("otomasi", help="jalankan otomatis sisa pekerjaan (risiko bias, ekstraksi, naskah); AI online bawaan")
    s.add_argument("--tahap", default="semua", choices=["semua", "ekstraksi", "rob", "naskah"])
    s.add_argument("--cara", choices=["satu", "paket", "folder"], help="cara kerja AI online; kosong = ditanyakan")
    sub.add_parser("naskah", help="tahap 9: kerangka, tema, dan draf")
    sub.add_parser("matriks", help="tahap 8: matriks sintesis DOCX")
    sub.add_parser("cara-ai", help="pilih cara kerja AI online dan uji tab VS Code")
    sub.add_parser("ekspor-naskah", help="tahap 11: naskah DOCX prosa dengan sitasi Vancouver dari draf pembahasan")
    sub.add_parser("arsip", help="tahap 12: salin keluaran final ke folder arsip baru + manifest SHA-256 (tidak menghapus)")
    s = sub.add_parser("citation-check", help="tahap 10: periksa sitasi Vancouver (nomor, urutan, daftar pustaka, format)"); s.add_argument("docx")
    s = sub.add_parser("similarity"); s.add_argument("manuscript"); s.add_argument("--against", nargs="*"); s.add_argument("--old-dir")
    s = sub.add_parser("handover"); s.add_argument("--zip", action="store_true")
    s = sub.add_parser("screen", help="screening sebelum unduh: aturan, AI lokal (model di konfigurasi), kalibrasi, manual, ekspor")
    s.add_argument("--aksi", choices=["kriteria", "aturan", "uji", "kalibrasi-cepat", "kalibrasi-cek", "ai", "manual", "ekspor"])
    s.add_argument("--paksa", action="store_true", help="jalankan AI walau kalibrasi belum lulus (tidak disarankan)")
    s.add_argument("--n", type=int, default=0, help="jumlah entri (uji/kalibrasi)")
    s.add_argument("--workers", type=int, default=0, help="jumlah pekerja paralel untuk AI (0 = dari config)")
    sub.add_parser("keys", help="pengaturan kunci Semantic Scholar dan email kontak")
    s = sub.add_parser("lokasi", help="lihat atau ganti folder penyimpanan proyek"); s.add_argument("--folder")
    s = sub.add_parser("buat-zip", help="buat ZIP Aurnal untuk laptop lain atau GitHub"); s.add_argument("--jenis", choices=["lengkap", "ringan", "keduanya"])
    sub.add_parser("ikon", help="buat ikon Aurnal di Desktop")
    sub.add_parser("pasang", help="pemasangan pertama: pustaka Python, folder proyek, ikon")
    sub.add_parser("selftest")
    return ap


COMMANDS = {"diagnose": cmd_diagnose, "new-project": cmd_new_project, "keywords": cmd_keywords, "search": cmd_search, "download": cmd_download,
            "manual": cmd_manual, "extract": cmd_extract, "rob": cmd_rob, "extract-data": cmd_extract_data, "table-template": cmd_table_template, "table-validate": cmd_table_validate,
            "table-build": cmd_table_build, "audit-docx": cmd_audit, "citation-check": cmd_citation,
            "ekspor-naskah": cmd_ekspor, "arsip": cmd_arsip, "otomasi": cmd_otomasi, "naskah": cmd_naskah, "matriks": cmd_matriks, "cara-ai": cmd_cara_ai, "similarity": cmd_similarity, "handover": cmd_handover, "selftest": cmd_selftest,
            "screen": cmd_screen, "keys": cmd_keys,
            "lokasi": cmd_lokasi, "buat-zip": cmd_buat_zip, "ikon": cmd_ikon, "pasang": cmd_pasang}

# Halaman utama: perintah -> (nama pendek, penjelasan). Urutannya diatur GRUP_MENU.
MENU = {
    "new-project": ("Proyek baru", "Buat folder untuk satu topik review."),
    "ganti-proyek": ("Ganti proyek", "Pilih proyek yang dikerjakan di sesi ini."),
    "keywords": ("Kata kunci", "Susun kata kunci dan kombinasi query dari judul."),
    "keys": ("Kunci dan email", "Kunci Semantic Scholar dan email kontak. Boleh dilewati."),
    "search": ("Cari literatur", "Delapan basis data sekaligus, duplikat digabung otomatis."),
    "screen": ("Screening", "Saring judul dan abstrak menjadi Y (dipakai), R (ditinjau), atau T (ditolak)."),
    "download": ("Unduh PDF", "PDF open access yang sah untuk studi Y."),
    "manual": ("Browser manual", "Untuk PDF yang butuh login atau CAPTCHA. Anda yang mengunduh, program yang merapikan."),
    "extract": ("Baca teks PDF", "Ubah PDF menjadi teks, termasuk hasil pindai (OCR)."),
    "otomasi": ("Otomasi", "Kerjakan semua yang tersisa, dari risiko bias sampai naskah. Disarankan."),
    "rob": ("Risiko bias", "Nilai mutu studi, lihat tabelnya, buat DOCX dan grafik."),
    "extract-data": ("Ekstraksi data", "Salin hasil penelitian ke tabel F26b. Angka dicek ke PDF."),
    "matriks": ("Matriks sintesis", "Satu DOCX berisi semua hasil dan risiko bias."),
    "table-template": ("Template tabel", "Tabel F26b kosong untuk diisi sendiri di Excel."),
    "table-validate": ("Validasi tabel", "Periksa kelengkapan dan format tabel F26b."),
    "table-build": ("Bangun tabel DOCX", "Tabel F26b siap publikasi."),
    "naskah": ("Tema dan draf", "Kerangka, tema, dan draf pembahasan, berurutan."),
    "ekspor-naskah": ("Ekspor naskah", "Naskah DOCX dengan sitasi Vancouver dan daftar pustaka."),
    "citation-check": ("Cek sitasi", "Periksa nomor, urutan, dan format sitasi naskah Anda."),
    "audit-docx": ("Audit format", "Periksa font, margin, tabel, dan heading naskah."),
    "similarity": ("Cek kemiripan", "Bandingkan dengan PDF dan naskah lama. Bukan pengganti Turnitin."),
    "arsip": ("Arsip", "Salin semua hasil akhir ke folder arsip. Tidak menghapus apa pun."),
    "cara-ai": ("Cara kerja AI", "Pilih satu per satu, paket berkas, atau akses folder. Ada uji tab VS Code."),
    "handover": ("Paket konteks AI", "Ringkasan proyek untuk dilanjutkan di percakapan AI lain."),
    "lokasi": ("Lokasi proyek", "Lihat atau ganti folder tempat semua proyek disimpan."),
    "buat-zip": ("Buat ZIP", "Salinan Aurnal untuk laptop lain atau GitHub. Proyek Anda tidak ikut."),
    "ikon": ("Ikon Desktop", "Buat atau perbaiki ikon Aurnal di Desktop."),
    "pasang": ("Pasang pelengkap", "Pasang pustaka yang belum ada. Selalu bertanya dulu."),
    "diagnose": ("Cek alat", "Lihat fitur mana yang aktif di komputer ini."),
    "selftest": ("Uji mandiri", "Jalankan tes bawaan program."),
}

GRUP_MENU = [
    ("PERSIAPAN", "tahap 0 sampai 2", ["new-project", "ganti-proyek", "keywords"]),
    ("PENCARIAN DAN SCREENING", "tahap 3", ["keys", "search", "screen"]),
    ("PDF SUMBER", "tahap 4 dan 5", ["download", "manual", "extract"]),
    ("ANALISIS", "tahap 7 dan 8", ["otomasi", "rob", "extract-data", "matriks", "table-template", "table-validate", "table-build"]),
    ("NASKAH", "tahap 9 sampai 12", ["naskah", "ekspor-naskah", "citation-check", "audit-docx", "similarity", "arsip"]),
    ("BANTUAN AI", "", ["cara-ai", "handover"]),
    ("SISTEM AURNAL", "", ["lokasi", "buat-zip", "ikon", "pasang", "diagnose", "selftest"]),
]

# Nomor tampilan dihitung dari urutan di atas, jadi selalu berurutan.
NOMOR_MENU = {str(i): c for i, c in enumerate((c for _, _, cmds in GRUP_MENU for c in cmds), 1)}
NOMOR_DARI_CMD = {c: n for n, c in NOMOR_MENU.items()}
TEKS_BELUM_PROYEK = "(belum dipilih, lihat menu " + NOMOR_DARI_CMD["ganti-proyek"] + ")"


def render_menu_utama() -> str:
    from nrw import ui
    baris = []
    for judul, ket, cmds in GRUP_MENU:
        baris.append(("#", judul, ket))
        baris += [(NOMOR_DARI_CMD[c], *MENU[c]) for c in cmds]
    baris += [("", ""), ("0", "Keluar", "Progres selalu tersimpan.")]
    return "\n".join(ui.menu(baris))


def render_status(ctx: Ctx) -> tuple[str, str]:
    """(panel status proyek, perintah yang disarankan). Kosong bila belum ada proyek atau datanya tidak terbaca."""
    from nrw import status, ui
    if not ctx.project:
        return "", ""
    try:
        d = status.data(ctx.project)
        cmd, alasan = status.langkah_berikut(d)
        saran = f"\n  {ui.warnai('Langkah berikutnya:', 'bold', 'hijau')} {ui.warnai(f'[{NOMOR_DARI_CMD[cmd]}] {MENU[cmd][0]}', 'bold')}\n" + "\n".join(ui.redup(b) for b in ui.bungkus(alasan, "  "))
        return status.panel(ctx.project, d) + "\n" + saran, cmd
    except Exception as e:  # noqa: BLE001 - panel status tidak boleh menghalangi menu
        ctx.log("error", cmd="status", error=f"{type(e).__name__}: {e}")
        return "", ""


def pilih_proyek_aktif(ctx: Ctx) -> bool:
    """Tampilkan daftar proyek dan tetapkan proyek aktif. Enter = proyek paling baru."""
    from nrw import project as P
    projs = list_projects(ctx.root)
    if not projs:
        ctx.say(ui_peringatan("Belum ada proyek. Buat dahulu lewat menu 1."))
        return False
    ctx.say("Daftar proyek (paling baru di atas):")
    for i, q in enumerate(projs, 1):
        tanda = "  <- aktif" if ctx.project and Path(ctx.project).resolve() == q.resolve() else ""
        ctx.say(f"  [{i}] {q.name}{tanda}")
    jawab = ctx.ask("Nomor proyek (Enter = [1]): ").strip() or "1"
    ctx.project = P.select_project(ctx, jawab).resolve()
    ctx.say(f"Proyek aktif: {ctx.project.name}")
    return True


def ui_peringatan(msg: str) -> str:
    from nrw import ui
    return ui.peringatan(msg)


def interactive(ctx: Ctx, ap):
    from nrw import lokasi, pasang, ui
    ui.init_konsol()
    ctx.say(ui.logo())
    ctx.say(ui.judul(f"Dari pencarian literatur sampai naskah  |  versi {__version__}"))
    try:
        baru = False if ctx.dry_run else lokasi.siapkan(ctx)
        ctx.say(ui.redup(f"  Proyek disimpan di: {ctx.root}" + ("  (folder baru dibuat)" if baru else "")))
    except WorkbenchError as e:
        ctx.say(ui.peringatan(str(e)))
    ctx.say(ui.redup("  Program tidak mengunggah apa pun. CAPTCHA dan paywall tidak dilewati."))
    pasang.tawarkan_ikon(ctx)
    if not ctx.project:
        projs = list_projects(ctx.root)
        if len(projs) == 1:
            ctx.project = projs[0].resolve()
        elif projs:
            ctx.say(ui.bagian("Pilih proyek aktif untuk sesi ini"))
            pilih_proyek_aktif(ctx)
    while True:
        ctx.say(f"\n  {ui.redup('Proyek:')} {ui.warnai(ctx.project.name.removeprefix('Jurnal Narrative Review - ') if ctx.project else TEKS_BELUM_PROYEK, 'bold')}")
        panel, saran = render_status(ctx)
        if panel:
            ctx.say(panel)
        ctx.say(render_menu_utama())
        ch = ctx.ask(f"\nPilih nomor{f' (Enter = {NOMOR_DARI_CMD[saran]}, {MENU[saran][0]})' if saran else ''}: ").strip()
        if ch == "0":
            return 0
        cmd = NOMOR_MENU.get(ch) or (saran if not ch else "")
        if not cmd:
            ctx.say(ui.peringatan("Ketik salah satu nomor di atas."))
            continue
        ctx.say(f"\n  {ui.warnai(MENU[cmd][0], 'bold')}: {ui.redup(MENU[cmd][1])}")
        if cmd == "lokasi":
            try:
                lokasi.atur(ctx)
            except WorkbenchError as e:
                ctx.say("\n" + ui.galat(str(e)))
            if not ctx.project:
                pilih_proyek_aktif(ctx)
            continue
        if cmd == "ganti-proyek":
            pilih_proyek_aktif(ctx)
            continue
        extra: list[str] = []
        if cmd == "audit-docx":
            extra = [ctx.ask("Path file DOCX: ").strip().strip('"')]
        elif cmd == "similarity":
            extra = [ctx.ask("Path naskah (DOCX/MD/TXT): ").strip().strip('"')]
            old = ctx.ask("Folder versi lama untuk dibandingkan (kosong = lewati): ").strip().strip('"')
            if old:
                extra += ["--old-dir", old]
        elif cmd == "citation-check":
            extra = [ctx.ask("Path naskah (.docx/.md/.txt): ").strip().strip('"')]
        elif cmd in ("table-validate", "table-build"):
            f = ctx.ask("Path CSV/XLSX (kosong = matriks proyek atau hasil ekstraksi otomatis): ").strip().strip('"')
            if f:
                extra = ["--input", f]
        elif cmd == "search":
            y = ctx.ask("Tahun awal (kosong = semua): ").strip()
            if y.isdigit():
                extra = ["--year-from", y]
            y2 = ctx.ask("Tahun akhir (kosong = semua): ").strip()
            if y2.isdigit():
                extra += ["--year-to", y2]
        try:
            args = ap.parse_args((["--dry-run"] if ctx.dry_run else []) + [cmd] + extra)
            COMMANDS[cmd](ctx, args)
        except WorkbenchError as e:
            ctx.say("\n" + ui.galat(str(e)))
        except KeyboardInterrupt:
            ctx.say("\n" + ui.peringatan("Dibatalkan."))
        except Exception as e:  # noqa: BLE001
            ctx.say("\n" + ui.galat(f"Tak terduga: {type(e).__name__}: {e}  (lihat logs/workbench_log.jsonl)"))
            ctx.log("error", cmd=cmd, error=f"{type(e).__name__}: {e}")
        try:
            ctx.ask("\nTekan Enter untuk kembali ke menu... ")
        except EOFError:
            pass
        ctx.say("")


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    from nrw.lokasi import folder_proyek
    ctx = Ctx(Path(a.root) if a.root else folder_proyek(HERE), dry_run=a.dry_run)
    if a.cmd in (None, "menu"):
        if a.project:
            from nrw import project as P
            try:
                ctx.project = P.select_project(ctx, a.project)
            except WorkbenchError as e:
                print(f"[GALAT] {e}", file=sys.stderr)
                return 2
        return interactive(ctx, ap)
    try:
        rc = COMMANDS[a.cmd](ctx, a)
        return int(rc or 0)
    except WorkbenchError as e:
        print(f"[GALAT] {e}", file=sys.stderr)
        ctx.log("error", cmd=a.cmd, error=str(e))
        return 2
    except (KeyboardInterrupt, EOFError):
        print("Dibatalkan / input tidak tersedia.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        print("Python 3.9+ diperlukan.")
        sys.exit(3)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    sys.exit(main())
