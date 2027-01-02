# -*- coding: utf-8 -*-
"""Aurnal: dari pencarian literatur sampai naskah review (sistematis, cakupan, atau naratif). Menu interaktif dan baris perintah.
Inti program hanya memakai pustaka standar Python. Pustaka tambahan dipakai bila ada (lihat requirements.txt)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from nrw import NAMA, __version__  # noqa: E402
from nrw.common import TEMPLATES, Ctx, WorkbenchError, list_projects, nama_pendek  # noqa: E402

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
    jenis = a.jenis
    if not jenis:
        from nrw.screen import _pilih
        from nrw.versi import PILIHAN_JENIS
        j = _pilih(ctx, "Jenis review (bisa diganti nanti)", [(n, k) for _, n, k in PILIHAN_JENIS])
        if j == "0":
            return
        jenis = PILIHAN_JENIS[int(j) - 1][0]
    p = P.create_project(ctx, title, a.scope or "", a.language, jenis)
    ctx.project = p.resolve()
    ctx.say(f"Proyek dibuat: {p}")


def cmd_keywords(ctx, a):
    from nrw import keywords
    p = need_project(ctx, a)
    if not (a.title or a.inti or a.domain or a.force) and (p / "02_LITERATURE_MAP" / "KEYWORD_BLOCKS.json").exists():
        from nrw.screen import _pilih
        from nrw import versi
        j = _pilih(ctx, "Kata kunci sudah ada", [("Ubah sebagian", "Tambah atau matikan istilah tertentu. Hanya query baru yang dicari; hasil lama tetap."), ("Susun ulang dari judul", "Kata kunci lama dipindah ke arsip.")])
        if j == "0":
            return
        if j == "1":
            versi.menu_kata(ctx, p)
            return

    def pilih_inti(blocks: dict) -> str:
        nama = list(blocks)
        if a.inti:
            return next((n for n in nama if a.inti.lower() in n.lower() or a.inti.lower() in [t.lower() for t in blocks[n]]), "")
        from nrw.screen import _pilih
        try:
            j = _pilih(ctx, "Konsep mana yang wajib ada di setiap artikel?", [(n.removeprefix("Blok_"), "; ".join(blocks[n][:6])) for n in nama])
        except EOFError:                                             # dijalankan tanpa layar: pakai blok pertama
            return ""
        return nama[int(j) - 1] if j != "0" else ""
    r = keywords.generate(ctx, p, title=a.title, domain=a.domain or "", force=a.force, pilih_inti=pilih_inti)
    ctx.say(f"{len(r['queries'])} query dibuat. Lihat 02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md")


def cmd_search(ctx, a):
    from nrw import search
    p = need_project(ctx, a)
    r = search.run_search(ctx, p, sources=a.sources.split(",") if a.sources else None, year_from=a.year_from, year_to=a.year_to,
                          language=a.language or "", article_type=a.article_type, per_query=a.rows)
    ctx.say(f"Mentah {r['raw']} -> unik {r['unique_run']}; master {r['master']}. Lihat 02_LITERATURE_MAP/SEARCH_RESULTS.md")


def cmd_duplikat(ctx, a):
    from nrw import project as P, ui, versi
    p = need_project(ctx, a)
    v = a.nama or (ctx.ask(f"Nama versi (Enter = {versi.versi_berikut(p)}): ").strip() if not a.ya else "")
    baru = versi.duplikat(ctx, p, v)
    if ctx.dry_run:
        return 0
    ctx.project = baru.resolve()
    P.ensure_layout(ctx, baru)
    ctx.say(ui.sukses(f"Versi baru: {baru.name}. Sekarang ini proyek aktifnya. Proyek asal tidak berubah."))
    ctx.say(ui.redup("  Berikutnya: Persempit studi atau Kata kunci, lalu Lanjutkan otomatis."))
    return 0


def cmd_persempit(ctx, a):
    import re
    from nrw import ui, versi
    p = need_project(ctx, a)
    if a.set:
        s = next((x for x in versi.baca_set(p) if x["nama"].lower() == a.set.lower()), None)
        if not s:
            raise WorkbenchError(f"Susunan '{a.set}' tidak ada. Yang tersimpan: {', '.join(x['nama'] for x in versi.baca_set(p)) or 'belum ada'}")
        ctx.say(ui.sukses("Susunan dipakai: %d masuk, %d keluar." % versi.pakai_set(ctx, p, s)))
        return 0
    th = re.findall(r"\d{4}", a.tahun or "")
    syarat = {k: v for k, v in {"topik": a.topik, "tanpa": a.tanpa, "jurnal": a.jurnal, "desain": [x.strip() for x in a.desain.split(",")] if a.desain else None, "data": a.data,
                                "tahun": [int(th[0]), int(th[1]) if len(th) > 1 else None] if th else None}.items() if v}
    if not syarat:
        versi.menu_persempit(ctx, p)
        return 0
    h = versi.saring(p, syarat)
    ctx.say(ui.info(f"{len(h['tetap'])} tetap, {len(h['keluar'])} keluar."))
    if not a.simpan:
        ctx.say(ui.redup("  Belum disimpan. Tambahkan --simpan --alasan \"...\" untuk memakainya."))
        return 0
    if not h["keluar"]:
        ctx.say(ui.info("Tidak ada yang berubah."))
        return 0
    if not a.alasan or not h["tetap"]:
        raise WorkbenchError("Alasan wajib diisi (--alasan), dan harus ada studi yang tersisa.")
    versi.terapkan(ctx, p, h, syarat, a.nama or f"Set {len(versi.baca_set(p)) or 1}", a.alasan)
    return 0


def cmd_jenis(ctx, a):
    from nrw import versi
    versi.menu_jenis(ctx, need_project(ctx, a), a.jenis or "")
    return 0


def cmd_identitas(ctx, a):
    from nrw import naskah, ui
    naskah.isi_identitas(ctx, need_project(ctx, a))
    ctx.say(ui.sukses("Tersimpan. Dipakai saat Ekspor naskah. Logo sampul: simpan sebagai config\\logo_sampul.png atau .jpg."))
    return 0


def cmd_banding(ctx, a):
    from nrw import versi
    versi.banding(ctx, need_project(ctx, a))
    return 0


def cmd_pasangan(ctx, a):
    from nrw import access
    access.periksa_pasangan(ctx, need_project(ctx, a))
    return 0


def _pastikan_benar(ctx, p) -> None:
    """Sebelum data dipakai: PDF yang tertukar dan artikel ganda dibereskan dulu."""
    from nrw import access, screen, ui
    salah = access.pasangan_salah(p)
    if salah:
        ctx.say(ui.peringatan(f"{len(salah)} PDF tidak cocok dengan judul studinya."))
        access.periksa_pasangan(ctx, p)
    ganda = screen.cari_ganda(screen._rows(p, [k for k, e in screen.muat_keputusan(p).items() if e["keputusan"] == "Y"]))
    if ganda:
        ctx.say(ui.peringatan(f"{len(ganda)} pasang artikel berjudul sama. Pilih satu versi supaya tidak dihitung dua kali."))
        screen.tinjau_ganda(ctx, p)


def cmd_lanjut(ctx, a):
    """Setelah studi berubah: kerjakan hanya yang kurang, dari PDF sampai DOCX."""
    from nrw import access, berkas, ekstraksi, gerbang, keputusan, narasi, otomasi, pdfextract, screen, status, ui, versi
    p = need_project(ctx, a)
    if ctx.dry_run:
        otomasi.jalankan(ctx, p, ctx.wb_dir, otomasi.URUTAN, a.cara)
        return 0
    _pastikan_benar(ctx, p)
    d = status.data(p)
    ctx.say(ui.bagian("Rencana"))
    ctx.say(f"  {d['Y']} studi aktif. PDF {d['pdf']}, teks {d['teks']}, ekstraksi {d['ekstraksi']}, risiko bias {d['rob']}. Yang sudah ada dipakai lagi.")
    for b in narasi.tema_basi(p):
        ctx.say(ui.info("Tema dan tulisan perlu diperbarui: " + b + "."))
    if d["belum"] or d["R"]:
        ctx.say(ui.peringatan(f"{d['belum'] + d['R']} artikel belum diputuskan dan belum ikut. Selesaikan di menu Screening."))
    ada, coba = berkas.indeks_pdf(p), access.baca_status(p)
    baru = [r for r in access.studi_lolos(p) if r not in ada and r not in coba and not berkas.cari_teks_file(p, r)]
    if baru:
        access.download_candidates(ctx, p, record_ids=baru)
    if any(not berkas.cari_teks_file(p, r) for r in (keputusan.aktif(p) or set()) & set(berkas.indeks_pdf(p))):
        pdfextract.extract_project(ctx, p, "auto", "auto")
    otomasi.jalankan(ctx, p, ctx.wb_dir, otomasi.URUTAN, a.cara)
    if versi.asal(p):
        versi.banding(ctx, p)
    return 0


def cmd_download(ctx, a):
    from nrw import access, gerbang, ui
    p = need_project(ctx, a)
    boleh = gerbang.gerbang_unduh(ctx, p)
    if not boleh:
        ctx.say(ui.peringatan("Tidak ada entri Y yang boleh diunduh. Tidak ada yang diunduh."))
        return
    ctx.say(f"Proyek: {p.name}")
    access.unduh(ctx, p, boleh, use_unpaywall=not a.no_unpaywall, limit=a.limit)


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
        r = pdfextract.extract_project(ctx, p, a.paths, a.ocr, ulang=a.ulang)
    ctx.say(f"{len(r)} PDF diproses. Lihat 04_EXTRACTION/EXTRACTION_REPORT.md")


def cmd_table_template(ctx, a):
    from nrw import tables
    p = need_project(ctx, a)
    paths = tables.write_template_files(ctx, p / "05_OUTLINE")
    for x in paths:
        ctx.say(f"Template: {x}")


def _tabel_berisi(f: Path) -> bool:
    """True bila CSV punya setidaknya satu baris data, bukan hanya judul kolom atau baris contoh kosong."""
    from nrw.common import read_csv_rows
    if not f.exists():
        return False
    return any(sum(bool(str(v or "").strip()) for k, v in r.items() if k) >= 4 for r in read_csv_rows(f)[1])


def _naskah(ctx, a, p, atribut: str = "docx") -> Path:
    """Naskah yang diperiksa: yang disebut pengguna, atau naskah terbaru di proyek bila dikosongkan."""
    isi = (getattr(a, atribut, "") or "").strip().strip('"')
    if isi:
        return Path(isi)
    from nrw import berkas, ui
    f = berkas.naskah_terbaru(p) if p else None
    if not f:
        raise WorkbenchError("Belum ada naskah di 09_NASKAH. Jalankan Ekspor naskah, atau isi alamat berkasnya.")
    ctx.say(ui.info(f"Naskah: {f.name}"))
    return f


def _load_validate(ctx, a, p):
    from nrw import tables
    from nrw import ekstraksi
    src = Path(a.input) if a.input else p / "05_OUTLINE" / "TABLE_EXTRACTION_F26B.csv"
    if not a.input and not _tabel_berisi(src):       # matriks manual belum diisi: pakai hasil ekstraksi
        if not any((p / ekstraksi.FOLDER).glob("R*.json")):
            raise WorkbenchError("Tabel F26b masih kosong dan belum ada hasil ekstraksi. Jalankan menu Ekstraksi data, atau isi 05_OUTLINE/TABLE_EXTRACTION_F26B.csv.")
        ekstraksi.bangun_tabel(p)
        src = p / ekstraksi.TABEL
    ctx.say(f"Tabel yang dipakai: {src}")
    m = tables.load_matrix(src, Path(a.meta) if getattr(a, "meta", None) else None, sheet=getattr(a, "sheet", None), decimal_comma=ctx.config.get("decimal_comma", True))
    tables.validate(m, only_verified=getattr(a, "only_verified", False))
    return m


def cmd_table_validate(ctx, a):
    from nrw import tables
    p = need_project(ctx, a)
    m = _load_validate(ctx, a, p)
    s = tables.summarize(m)
    from nrw import docx_f26b
    blocks, unk, extra = docx_f26b.prepare_blocks(m, ctx.wb_dir, only_verified=a.only_verified, p=p)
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
        for i in m.errors[:40]:
            ctx.say("  " + i.fmt())
        ctx.say("Perbaiki lewat menu Ekstraksi data, Perbaiki isi sel. Suntingan di CSV tidak bertahan karena CSV dibuat ulang dari data ekstraksi.")
        return 1
    blocks, unk, extra = docx_f26b.prepare_blocks(m, ctx.wb_dir, merge_cells=not a.tanpa_gabung, only_verified=a.only_verified, p=p)
    sisa = sorted({x for v in unk.values() for x in v})
    if sisa:
        ctx.say(f"{len(sisa)} singkatan belum ditemukan kepanjangannya: {', '.join(sisa[:20])}. Isi di 05_OUTLINE/SINGKATAN.csv, lalu bangun lagi.")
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
    _pastikan_benar(ctx, p) if not ctx.dry_run else None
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
    from nrw import access, naskah, otomasi, ui
    p = need_project(ctx, a)
    if access.pasangan_salah(p):
        ctx.say(ui.peringatan("Ada PDF yang tidak cocok dengan judul studinya. Datanya akan salah sitasi."))
        access.periksa_pasangan(ctx, p)
        if access.pasangan_salah(p):
            ctx.say(ui.peringatan("Naskah belum dibuat karena masih ada pasangan yang belum diputuskan."))
            return 2
    if not naskah.baca_identitas(p)["penulis"] and not ctx.dry_run and ctx.ask("Isi identitas sampul sekarang? [y/n] (Enter = n, bisa diisi di Word): ").strip().lower() == "y":
        naskah.isi_identitas(ctx, p)
    try:
        r = naskah.bangun(p, ctx)
    except ValueError as e:
        ctx.say(ui.peringatan(str(e)))
        return 2
    ctx.say(f"Naskah DOCX: {r['docx']}")
    ctx.say(f"Referensi: {r['referensi']} | studi tanpa metadata master: {len(r['tanpa_metadata'])} | galat sitasi: {r['sitasi_galat']}")
    otomasi.laporkan(ctx.say, r)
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
    p = need_project(ctx, a) if (a.project or ctx.project or not a.docx) else None
    src = _naskah(ctx, a, p)
    if not src.is_file():
        ctx.say(f"File tidak ditemukan: {src}")
        ctx.say("Isi dengan path lengkap naskah (.docx, .txt, atau .md).")
        return 2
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
    if src.suffix.lower() == ".docx" and (j["ERROR"] or j["WARN"] or j["INFO"]) and not ctx.dry_run:
        from nrw import ui
        if a.perbaiki or (not a.docx or ctx.input_fn is not input or sys.stdin.isatty()) and ctx.ask("Perbaiki otomatis dan simpan sebagai berkas baru? [y/n] (Enter = y): ").strip().lower() in ("", "y"):
            try:
                r = vancouver.perbaiki(ctx, src, p)
            except ValueError as e:
                ctx.say(ui.peringatan(str(e)))
                return 1
            ctx.say(ui.sukses(f"{r['docx'].name}: {len(r['diperbaiki'])} rujukan diperbaiki" + (", nomor sitasi diurutkan" if r["diurutkan"] else "") + "."))
            if r["sisa"]:
                ctx.say(ui.peringatan(f"Belum bisa dilengkapi otomatis: rujukan {', '.join(map(str, r['sisa']))}. Datanya tidak ada di Crossref, OpenAlex, PubMed, DOAJ, atau halaman jurnalnya."))
            if r["tak_disitasi"]:
                ctx.say(ui.info(f"Tidak pernah disitasi di teks: {', '.join(map(str, r['tak_disitasi']))}."))
    return 1 if j["ERROR"] else 0


def cmd_audit(ctx, a):
    from nrw import docx_audit
    p = need_project(ctx, a) if (a.project or ctx.project or not a.docx) else None
    src = _naskah(ctx, a, p)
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
    try:
        res = docx_audit.audit_file(ctx, src, render=a.render)
    except PermissionError as e:
        ctx.say(f"Tidak bisa membaca file (izin ditolak). Tutup file di Word jika sedang terbuka, lalu coba lagi. Detail: {e}")
        return 2
    out_dir = (p / "07_AUDIT") if p else ctx.wb_dir / "logs"
    stem = src.stem
    ctx.write_text(out_dir / f"DOCX_AUDIT_{stem}.md", docx_audit.report_md(res, src))
    ctx.write_text(out_dir / f"DOCX_AUDIT_{stem}.json", docx_audit.to_json(res))
    cnt = {l: sum(1 for f in res["findings"] if f[0] == l) for l in ("ERROR", "WARN", "INFO")}
    from nrw import naskah, ui
    from nrw.common import jenis_review
    kurang = naskah.periksa_lengkap(src, jenis_review(p) if p else "naratif")
    ctx.say(f"Audit: {cnt}. Laporan: {out_dir / ('DOCX_AUDIT_' + stem + '.md')}")
    for k in kurang:
        ctx.say(ui.peringatan(k))
    if not kurang:
        ctx.say(ui.sukses("Semua bagian wajib ada, sesuai jurnal acuan."))
    return 1 if cnt["ERROR"] or kurang else 0


def cmd_similarity(ctx, a):
    from nrw import similarity
    p = need_project(ctx, a)
    srcs = [Path(x) for x in a.against] if a.against else sorted((p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY").glob("*.txt"))
    if a.old_dir:
        srcs += sorted(Path(a.old_dir).glob("*.docx")) + sorted(Path(a.old_dir).glob("*.md")) + sorted(Path(a.old_dir).glob("*.txt"))
    if not srcs:
        ctx.say("Tidak ada pembanding. Jalankan menu Baca teks PDF dulu.")
        return 1
    from nrw import ui
    from nrw.search import load_master
    naskah = _naskah(ctx, a, p, "manuscript")
    s = similarity.check(ctx, naskah, srcs, judul={r["record_id"]: r["title"] for r in load_master(p)})
    n, sama = len(s["results"]), [r for r in s["results"] if r["phrases"]]
    ctx.say(ui.bagian("Hasil cek kemiripan"))
    ctx.say(f"  Dibandingkan dengan {n} sumber" + (f" ({s['ganda']} salinan ganda dilewati)." if s["ganda"] else "."))
    ctx.say(f"  {len(sama)} sumber punya frasa yang sama, {n - len(sama)} tidak." + (" Teratas:" if sama else ""))
    for i, r in enumerate(sama[:10], 1):
        c = r["phrase_cover"]
        ctx.say(f"  {i:>2}. {ui.warnai(f'{c * 100:>5.1f}%', 'hijau' if c < 0.02 else 'kuning' if c < 0.05 else 'merah')}  {r['source'][:ui.lebar() - 16]}")
    if len(sama) > 10:
        ctx.say(ui.redup(f"      dan {len(sama) - 10} sumber lain, lihat laporan."))
    ctx.say(f"\n  Kemiripan total: {ui.warnai(f'''{s['total_cover'] * 100:.1f}%''', 'bold', s['warna'])}")
    for b in ui.bungkus("Kesimpulan: " + s["kesimpulan"], "  "):
        ctx.say(ui.warnai(b, "bold", s["warna"]))
    ctx.say(ui.redup("  Hijau di bawah 5%, kuning 5 sampai 15%, merah di atasnya. Batas ini pedoman Aurnal, bukan skor Turnitin."))
    ctx.say(f"  Laporan: 09_SIMILARITY{chr(92)}SIMILARITY_REPORT.md")


def cmd_handover(ctx, a):
    from nrw import handover
    p = need_project(ctx, a)
    r = handover.build(ctx, p, make_zip=a.zip)
    ctx.say(f"Handover dibuat. Fase berikutnya: {r['next']}. File di AI_OUTBOX/ (diunggah SENDIRI oleh Anda; program tidak mengunggah).")


def cmd_screen(ctx, a):
    from nrw import screen as S
    p = need_project(ctx, a)
    if not a.aksi:
        return S.menu(ctx, p)
    return S.jalankan(ctx, p, a.aksi, workers=a.workers, paksa=a.paksa, n=a.n)


def cmd_prisma(ctx, a):
    from nrw import screen as S
    p = need_project(ctx, a)
    try:
        S._prisma(ctx, p)
    except ValueError as e:
        raise WorkbenchError(str(e))
    return 0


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


def cmd_revisi(ctx, a):
    from nrw import revisi
    if not a.aksi:
        return revisi.menu(ctx)
    return revisi.jalankan(ctx, a.aksi, a.berkas, a.paksa, a.alat, a.untuk)


def cmd_humanisasi(ctx, a):
    from nrw import humanisasi
    if not a.aksi:
        return humanisasi.menu(ctx)
    return humanisasi.jalankan(ctx, a.aksi, a.berkas)


def build_parser():
    from nrw.screen import AKSI_CLI
    ap = argparse.ArgumentParser(prog="aurnal", description=f"{NAMA} {__version__}: dari pencarian literatur sampai naskah review")
    ap.add_argument("--folder-proyek", "--root", dest="root", default="", help="folder tempat semua proyek; kosong = pengaturan komputer ini")
    ap.add_argument("--project", help="nama/nomor proyek")
    ap.add_argument("--dry-run", action="store_true", help="tampilkan tindakan tanpa menulis/menjalankan jaringan")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("menu", help="menu interaktif")
    sub.add_parser("diagnose", help="cek dependency")
    s = sub.add_parser("new-project"); s.add_argument("--title"); s.add_argument("--scope"); s.add_argument("--language", default="Indonesia"); s.add_argument("--jenis", choices=["sistematis", "cakupan", "naratif"])
    s = sub.add_parser("keywords"); s.add_argument("--title"); s.add_argument("--domain"); s.add_argument("--inti", help="konsep yang wajib ada di setiap query"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("duplikat-proyek", help="salin proyek menjadi versi baru; proyek asal tidak diubah"); s.add_argument("--nama", help="misalnya v2"); s.add_argument("--ya", action="store_true", help="tanpa bertanya")
    s = sub.add_parser("persempit", help="ambil sebagian studi yang sudah lolos; tanpa pilihan membuka menunya")
    s.add_argument("--topik", help="'gambir,uncaria; gigi,mulut': titik koma = DAN, koma = ATAU"); s.add_argument("--tanpa", help="kata yang membuat studi dikeluarkan"); s.add_argument("--desain", help="in vitro,hewan,manusia,in silico,analisis bahan,review")
    s.add_argument("--tahun", help="2021-2026"); s.add_argument("--jurnal"); s.add_argument("--data", action="store_true", help="hanya yang punya data hasil"); s.add_argument("--set", help="kembalikan susunan tersimpan, misalnya Awal")
    s.add_argument("--nama"); s.add_argument("--alasan"); s.add_argument("--simpan", action="store_true")
    s = sub.add_parser("jenis-review", help="lihat atau ganti jenis review"); s.add_argument("--jenis", choices=["sistematis", "cakupan", "naratif"])
    sub.add_parser("identitas", help="judul, penulis, NIM, pembimbing, dan lembaga untuk sampul")
    sub.add_parser("banding", help="studi yang masuk dan keluar dibandingkan proyek asalnya")
    sub.add_parser("cek-pasangan", help="cari dan perbaiki PDF yang tertukar")
    s = sub.add_parser("lanjut", help="setelah studi berubah: kerjakan yang kurang sampai DOCX"); s.add_argument("--cara", choices=["satu", "paket", "folder"])
    s = sub.add_parser("search"); s.add_argument("--sources", help="Crossref,OpenAlex,EuropePMC,PubMed,Preprints,SemanticScholar,DOAJ,Zenodo (kosong = semua)"); s.add_argument("--year-from", type=int); s.add_argument("--year-to", type=int)
    s.add_argument("--language"); s.add_argument("--article-type", default="any", choices=["any", "article", "review"]); s.add_argument("--rows", type=int)
    s = sub.add_parser("download"); s.add_argument("--limit", type=int, default=0, help="0 = semua"); s.add_argument("--no-unpaywall", action="store_true")
    s = sub.add_parser("manual"); s.add_argument("--record"); s.add_argument("--limit", type=int, default=0, help="0 = semua")
    s = sub.add_parser("extract"); s.add_argument("--pdf"); s.add_argument("--paths", default="auto", help="auto | A | B | C | AB | ABC"); s.add_argument("--ocr", default="auto", choices=["auto", "off"]); s.add_argument("--ulang", action="store_true", help="baca lagi PDF yang teksnya sudah ada")
    sub.add_parser("rob")
    sub.add_parser("extract-data")
    sub.add_parser("table-template")
    for nm in ("table-validate", "table-build"):
        s = sub.add_parser(nm); s.add_argument("--input"); s.add_argument("--meta"); s.add_argument("--sheet"); s.add_argument("--only-verified", action="store_true")
        if nm == "table-build":
            s.add_argument("--template"); s.add_argument("--draft"); s.add_argument("--tanpa-gabung", action="store_true", help="jangan gabungkan sel yang isinya sama"); s.add_argument("--append-unplaced", action="store_true"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("audit-docx"); s.add_argument("docx", nargs="?", default="", help="kosong = naskah terbaru"); s.add_argument("--render", default="auto", choices=["auto", "off"])
    s = sub.add_parser("otomasi", help="jalankan otomatis sisa pekerjaan (risiko bias, ekstraksi, naskah); AI online bawaan")
    s.add_argument("--tahap", default="semua", choices=["semua", "ekstraksi", "rob", "naskah"])
    s.add_argument("--cara", choices=["satu", "paket", "folder"], help="cara kerja AI online; kosong = ditanyakan")
    sub.add_parser("naskah", help="tahap 9: kerangka, tema, dan draf")
    sub.add_parser("matriks", help="tahap 8: matriks sintesis DOCX")
    sub.add_parser("cara-ai", help="pilih cara kerja AI online dan uji tab VS Code")
    sub.add_parser("ekspor-naskah", help="tahap 11: naskah DOCX prosa dengan sitasi Vancouver dari draf pembahasan")
    sub.add_parser("arsip", help="tahap 12: salin keluaran final ke folder arsip baru + manifest SHA-256 (tidak menghapus)")
    s = sub.add_parser("citation-check", help="tahap 10: periksa sitasi Vancouver (nomor, urutan, daftar pustaka, format)"); s.add_argument("docx", nargs="?", default="", help="kosong = naskah terbaru"); s.add_argument("--perbaiki", action="store_true", help="langsung perbaiki dan simpan sebagai berkas baru")
    s = sub.add_parser("similarity"); s.add_argument("manuscript", nargs="?", default="", help="kosong = naskah terbaru"); s.add_argument("--against", nargs="*"); s.add_argument("--old-dir")
    s = sub.add_parser("revisi", help="bantu revisi: skor per versi, pemeriksa keutuhan, kalimat kuning, pernyataan AI")
    s.add_argument("aksi", nargs="?", choices=["catat", "riwayat", "periksa", "kuning", "pernyataan"])
    s.add_argument("berkas", nargs="*", help="catat: LAPORAN.pdf NASKAH.docx; riwayat: NASKAH.docx; periksa: ASLI.docx REVISI.docx; kuning: LAPORAN.pdf; pernyataan: [folder]")
    s.add_argument("--paksa", action="store_true"); s.add_argument("--alat", default=""); s.add_argument("--untuk", default="")
    s = sub.add_parser("humanisasi", help="tandai dan ubah kalimat berpola risiko tinggi menurut rumus dari data sendiri")
    s.add_argument("aksi", nargs="?", choices=["periksa", "ubah", "paket", "terapkan", "rumus"])
    s.add_argument("berkas", nargs="*", help="NASKAH.docx; untuk terapkan: NASKAH.docx JAWABAN.json")
    s = sub.add_parser("handover"); s.add_argument("--zip", action="store_true")
    s = sub.add_parser("screen", help="screening judul dan abstrak; tanpa --aksi membuka menunya")
    s.add_argument("--aksi", choices=AKSI_CLI)
    s.add_argument("--paksa", action="store_true", help="jalankan AI walau kalibrasi belum lulus (tidak disarankan)")
    s.add_argument("--n", type=int, default=0, help="jumlah entri (uji/kalibrasi)")
    s.add_argument("--workers", type=int, default=0, help="jumlah pekerja paralel untuk AI (0 = dari config)")
    sub.add_parser("prisma", help="diagram alir PRISMA 2020 (DOCX, PNG, SVG) dari log")
    sub.add_parser("keys", help="pengaturan kunci Semantic Scholar dan email kontak")
    s = sub.add_parser("lokasi", help="lihat atau ganti folder penyimpanan proyek"); s.add_argument("--folder")
    s = sub.add_parser("buat-zip", help="buat ZIP Aurnal untuk laptop lain atau GitHub"); s.add_argument("--jenis", choices=["lengkap", "ringan", "keduanya"])
    sub.add_parser("ikon", help="buat ikon Aurnal di Desktop")
    sub.add_parser("pasang", help="pemasangan pertama: pustaka Python, folder proyek, ikon")
    sub.add_parser("selftest")
    return ap


COMMANDS = {"humanisasi": cmd_humanisasi, "revisi": cmd_revisi, "duplikat-proyek": cmd_duplikat, "persempit": cmd_persempit, "jenis-review": cmd_jenis, "identitas": cmd_identitas, "banding": cmd_banding, "cek-pasangan": cmd_pasangan, "lanjut": cmd_lanjut,
            "diagnose": cmd_diagnose, "new-project": cmd_new_project, "keywords": cmd_keywords, "search": cmd_search, "download": cmd_download,
            "manual": cmd_manual, "extract": cmd_extract, "rob": cmd_rob, "extract-data": cmd_extract_data, "table-template": cmd_table_template, "table-validate": cmd_table_validate,
            "table-build": cmd_table_build, "audit-docx": cmd_audit, "citation-check": cmd_citation,
            "ekspor-naskah": cmd_ekspor, "arsip": cmd_arsip, "otomasi": cmd_otomasi, "naskah": cmd_naskah, "matriks": cmd_matriks, "cara-ai": cmd_cara_ai, "similarity": cmd_similarity, "handover": cmd_handover, "selftest": cmd_selftest,
            "screen": cmd_screen, "prisma": cmd_prisma, "keys": cmd_keys,
            "lokasi": cmd_lokasi, "buat-zip": cmd_buat_zip, "ikon": cmd_ikon, "pasang": cmd_pasang}

# Halaman utama: perintah -> (nama pendek, penjelasan). Urutannya diatur GRUP_MENU.
MENU = {
    "new-project": ("Proyek baru", "Buat folder untuk satu topik review: sistematis, cakupan, atau naratif."),
    "ganti-proyek": ("Ganti proyek", "Pilih proyek yang dikerjakan di sesi ini."),
    "duplikat-proyek": ("Duplikat proyek", "Salin menjadi versi 2, lalu ubah kata kunci atau studinya. Versi asal tidak berubah."),
    "jenis-review": ("Jenis review", "Sistematis, cakupan, atau naratif. Ada saran sesuai isi proyek."),
    "persempit": ("Persempit studi", "Ambil sebagian studi yang sudah lolos: topik, desain, tahun, atau jurnal. Bisa dikembalikan."),
    "cek-pasangan": ("Cek PDF tertukar", "Cocokkan setiap PDF dengan judul studinya, lalu perbaiki yang tertukar."),
    "lanjut": ("Lanjutkan otomatis", "Setelah studi berubah: kerjakan yang kurang saja, dari PDF sampai naskah DOCX."),
    "identitas": ("Identitas sampul", "Judul, penulis, NIM, pembimbing, lembaga, registrasi, dan penilai."),
    "banding": ("Bandingkan versi", "Studi yang masuk dan keluar dibandingkan proyek asalnya."),
    "keywords": ("Kata kunci", "Susun dari judul, atau ubah sebagian istilah tanpa mengulang pencarian lama."),
    "keys": ("Kunci dan email", "Kunci Semantic Scholar dan email kontak. Boleh dilewati."),
    "search": ("Cari literatur", "Delapan basis data sekaligus, duplikat digabung otomatis."),
    "screen": ("Screening", "Saring judul dan abstrak: lolos, ragu, atau ditolak. AI online bisa menilai semuanya sekaligus."),
    "download": ("Unduh PDF", "PDF open access untuk semua studi yang lolos. Bisa dilanjutkan kapan saja."),
    "manual": ("Unduh manual", "Untuk PDF yang harus dibuka di browser. Anda yang mengunduh, program mengenali isinya. Ada daftar yang belum ada."),
    "extract": ("Baca teks PDF", "Ubah PDF menjadi teks, termasuk hasil pindai (OCR). Yang sudah dibaca dilewati."),
    "otomasi": ("Otomasi", "Kerjakan semua yang tersisa sekaligus, dari risiko bias sampai naskah."),
    "rob": ("Risiko bias", "Nilai mutu studi. Tabel lampu lalu lintas dan gambarnya langsung jadi."),
    "extract-data": ("Ekstraksi data", "Salin hasil penelitian ke tabel F26b. Angka dicek ke PDF."),
    "matriks": ("Matriks sintesis", "Satu DOCX berisi semua hasil dan risiko bias."),
    "prisma": ("Diagram PRISMA", "PRISMA 2020 dalam DOCX dan PNG, dihitung otomatis dari log. Bahasa Indonesia dan Inggris."),
    "table-template": ("Template tabel", "Tabel F26b kosong untuk diisi sendiri di Excel."),
    "table-validate": ("Validasi tabel", "Periksa kelengkapan dan format tabel F26b."),
    "table-build": ("Bangun tabel DOCX", "Tabel F26b siap publikasi."),
    "naskah": ("Tema dan draf", "Kerangka, tema, dan draf pembahasan, berurutan."),
    "ekspor-naskah": ("Ekspor naskah", "Naskah lengkap dari sampul sampai lampiran, mengikuti jurnal acuan."),
    "citation-check": ("Cek dan perbaiki sitasi", "Periksa nomor dan daftar pustaka, lalu lengkapi otomatis ke berkas baru."),
    "audit-docx": ("Audit format", "Periksa kelengkapan bagian, font, margin, tabel, dan heading naskah."),
    "similarity": ("Cek kemiripan", "Bandingkan dengan PDF dan naskah lama. Bukan pengganti Turnitin."),
    "humanisasi": ("Humanisasi", "Tandai kalimat berpola risiko tinggi, ubah yang aman, atau susun paket tulis ulang untuk AI."),
    "revisi": ("Bantu revisi", "Skor GPTZero per versi, pemeriksa angka dan sitasi, kalimat kuning, pernyataan AI. Tidak menulis ulang."),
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
    ("PERSIAPAN", "tahap 0 sampai 2", ["new-project", "ganti-proyek", "duplikat-proyek", "jenis-review", "keywords"]),
    ("PENCARIAN DAN SCREENING", "tahap 3", ["keys", "search", "screen", "persempit", "prisma"]),
    ("PDF SUMBER", "tahap 4 dan 5", ["download", "manual", "cek-pasangan", "extract"]),
    ("ANALISIS", "tahap 7 dan 8", ["extract-data", "table-template", "table-validate", "table-build", "rob", "matriks", "otomasi", "lanjut"]),
    ("NASKAH", "tahap 9 sampai 12", ["naskah", "identitas", "ekspor-naskah", "citation-check", "audit-docx", "similarity", "banding", "humanisasi", "revisi", "arsip"]),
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


def _tanya_naskah(ctx: Ctx) -> str:
    from nrw import berkas
    f = berkas.naskah_terbaru(ctx.project) if ctx.project else None
    return f"Alamat naskah (Enter = {f.name}): " if f else "Alamat naskah (.docx): "


def jalankan_perintah(ctx: Ctx, cmd: str, args) -> int:
    """Jalankan satu perintah, lalu catat di log proses dan perbarui diagram PRISMA bila tahapnya mengubah angkanya."""
    from nrw import prisma, proses, status
    rc = COMMANDS[cmd](ctx, args)
    if ctx.project and not ctx.dry_run and cmd in CATAT:
        try:
            d = {nama: ket for _, nama, _, ket in status.baris(status.data(ctx.project))}
            proses.catat(ctx, ctx.project, MENU[cmd][0], "Selesai dijalankan" if not rc else "Dijalankan, ada yang perlu diperiksa", d.get(CATAT[cmd], ""))
        except Exception as e:  # noqa: BLE001 - log tidak boleh mengganggu pekerjaan
            ctx.log("error", cmd="proses", error=f"{type(e).__name__}: {e}")
        if cmd in ("search", "screen", "download", "manual", "rob", "persempit", "cek-pasangan"):
            prisma.perbarui(ctx, ctx.project)
    return rc


# perintah -> baris status yang dicatat sebagai hasilnya
CATAT = {"persempit": "Pencarian, screening", "lanjut": "Naskah", "keywords": "Query", "search": "Pencarian, screening", "screen": "Pencarian, screening", "download": "Unduh PDF", "manual": "Unduh PDF", "extract": "Baca teks PDF",
         "rob": "Risiko bias", "extract-data": "Ekstraksi data", "matriks": "Ekstraksi data", "table-build": "Ekstraksi data", "otomasi": "Tema dan draf", "naskah": "Tema dan draf",
         "ekspor-naskah": "Naskah", "citation-check": "Naskah", "audit-docx": "Naskah", "similarity": "Naskah", "arsip": "Arsip"}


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
        ctx.say(f"\n  {ui.redup('Proyek:')} {ui.warnai(nama_pendek(ctx.project) if ctx.project else TEKS_BELUM_PROYEK, 'bold')}")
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
            extra = [ctx.ask(_tanya_naskah(ctx)).strip().strip('"')]
        elif cmd == "similarity":
            extra = [ctx.ask(_tanya_naskah(ctx)).strip().strip('"')]
            old = ctx.ask("Folder versi lama untuk dibandingkan (kosong = lewati): ").strip().strip('"')
            if old:
                extra += ["--old-dir", old]
        elif cmd == "citation-check":
            extra = [ctx.ask(_tanya_naskah(ctx)).strip().strip('"')]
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
            jalankan_perintah(ctx, cmd, args)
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
        rc = jalankan_perintah(ctx, a.cmd, a)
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
