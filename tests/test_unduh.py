"""Unduhan: tanpa batas tersembunyi, tidak menimpa yang sudah ada, bisa dilanjutkan. PDF manual dikenali dari isinya."""
import csv

from bantu import ctx, pdf, proyek, rec
from nrw import access as A, berkas, pdfextract, search as S

JUDUL = ["Antibacterial activity of Uncaria gambir against Enterococcus faecalis", "Catechin content of gambir leaves dried at different temperatures",
         "Wound healing effect of gambir gel in diabetic rats"]
REK = [rec(f"R0000000{i}", j, "a", authors="Budi Santoso, Ani W", doi=f"10.1234/uji.{i}", access_status="oa_pdf_candidate", oa_pdf_url=f"https://jurnal.example/{i}.pdf", landing_url=f"https://jurnal.example/a{i}")
       for i, j in enumerate(JUDUL, 1)]
Y = [r["record_id"] for r in REK]


def http(url, headers=None, **k):
    return (404, "", b"", url, "") if url.endswith("robots.txt") else (200, "application/pdf", b"%PDF-1.4\n" + url.encode() + b"x" * 400, url, "")


def siap(tmp_path, n=3):
    p = proyek(tmp_path, REK[:n], y=Y[:n])
    c = ctx(p)
    c.http_get = http
    c._http_get = http
    return p, c


def test_semua_diunduh_dan_tidak_diulang(tmp_path):
    p = proyek(tmp_path, [rec(f"R{i:08X}", f"Judul studi nomor {i}", oa_pdf_url=f"https://jurnal.example/{i}.pdf", access_status="oa_pdf_candidate") for i in range(1, 76)])
    c = ctx(p)
    c.http_get = c._http_get = http
    assert A.download_candidates(c, p, use_unpaywall=False)["downloaded"] == 75        # versi 1.0 berhenti di 50 tanpa memberi tahu
    r = A.download_candidates(c, p, record_ids=[x["record_id"] for x in S.load_master(p)], use_unpaywall=False)
    assert r["downloaded"] == 0 and len(list((p / berkas.PDF_DIR).glob("*.pdf"))) == 75


def test_pdf_manual_tidak_dianggap_belum_ada(tmp_path):
    p, c = siap(tmp_path)
    (p / berkas.PDF_DIR).mkdir(parents=True)
    berkas.tujuan_pdf(p, REK[0]).write_bytes(b"%PDF-1.4 manual")
    c.http_get = lambda url, *a, **k: (404, "", b"", url, "") if url.endswith("robots.txt") else (403, "text/html", b"", url, "HTTP 403")
    A.download_candidates(c, p, record_ids=Y, use_unpaywall=False)
    m = {r["record_id"]: r for r in S.load_master(p)}
    assert m[Y[0]]["access_status"] == "downloaded" and m[Y[1]]["access_status"] == "manual_access_required"
    assert berkas.tujuan_pdf(p, REK[0]).read_bytes() == b"%PDF-1.4 manual"
    with (p / A.BELUM_F).open(encoding="utf-8-sig") as f:
        belum = list(csv.DictReader(f))
    assert [r["record_id"] for r in belum] == Y[1:] and "akses" in belum[0]["keterangan"]


def test_dihentikan_lalu_dilanjutkan(tmp_path):
    p, c = siap(tmp_path)
    n = [0]

    def putus(url, *a, **k):
        if not url.endswith("robots.txt"):
            n[0] += 1
            if n[0] == 2:
                raise KeyboardInterrupt
        return http(url)
    c.http_get = putus
    assert A.download_candidates(c, p, record_ids=Y, use_unpaywall=False)["downloaded"] == 1
    c.http_get = http
    assert A.download_candidates(c, p, record_ids=Y, use_unpaywall=False)["downloaded"] == 2


def test_pdf_dari_halaman_artikel(tmp_path):
    p, c = siap(tmp_path, 1)
    html = b'<html><meta name="citation_pdf_url" content="/unduh/9.pdf"></html>'
    c.http_get = lambda url, *a, **k: (200, "text/html", html, url, "") if url.endswith("/a1") or url.endswith("1.pdf") else http(url)
    assert A.download_candidates(c, p, record_ids=Y[:1], use_unpaywall=False)["downloaded"] == 1


def test_nama_pendek_untuk_folder_yang_dalam(tmp_path):
    r = {**REK[0], "title": "x" * 300}
    dalam = tmp_path / ("folder panjang " * 9)
    assert len(str(berkas.tujuan_pdf(dalam, r))) <= berkas.MAKS_ALAMAT or len(berkas.tujuan_pdf(dalam, r).name) <= 24
    assert berkas.nama_pdf(REK[0]).startswith("R00000001 Santoso 2021 Antibacterial") and len(berkas.nama_pdf(r)) <= 80
    assert (berkas.marga("Efendi M"), berkas.marga("Muhammad Efendi, Ani"), berkas.marga("")) == ("Efendi", "Efendi", "")


def test_pdf_dikenali_dari_isi_bukan_nama(tmp_path):
    p, c = siap(tmp_path)
    dl = tmp_path / "Unduhan"
    pdf(dl / "download (3).pdf", f"Jurnal Uji\n{JUDUL[1]}\nBudi Santoso\ndoi: 10.1234/uji.2")
    pdf(dl / "s41598.pdf", f"Jurnal Uji\n{JUDUL[0].upper()}\nBudi Santoso")
    pdf(dl / f"{JUDUL[2]}.pdf", "Laporan keuangan tahunan perusahaan. " * 20)            # namanya cocok, isinya bukan
    pdf(dl / "tagihan.pdf", "Tagihan listrik bulan Desember. " * 20)
    assert A.run_manual_queue(c, p, mode="3", folder=str(dl)) == 3
    ada = berkas.indeks_pdf(p)
    assert set(ada) == {Y[0], Y[1]} and "Catechin" in ada[Y[1]].name and "Antibacterial" in ada[Y[0]].name
    assert len(list(dl.glob("*.pdf"))) == 4                                             # berkas asli tidak dipindah
    assert [r["record_id"] for r in A.belum_punya(p)] == [Y[2]]


def test_alasan_tidak_tersedia_dan_daftar(tmp_path):
    p, c = siap(tmp_path, 2)
    c = ctx(p, ["2", "", "3"])                                                          # berbayar; berikutnya; tidak tersedia
    A.run_manual_queue(c, p, mode="5", folder=str(tmp_path))
    assert [r["kode"] for r in A.belum_punya(p)] == ["BERBAYAR", "TIDAK_ADA"]
    c = ctx(p)
    A.run_manual_queue(c, p, mode="4", folder=str(tmp_path))
    teks = "\n".join(c.tampil)
    assert JUDUL[0] in teks and "10.1234/uji.1" in teks and "Berbayar" in teks
    from nrw import prisma
    assert prisma.data(p)["tidak_alasan"] == {"BERBAYAR": 1, "TIDAK_ADA": 1}


def test_pasangan_salah_diperbaiki_dan_yang_lama_diarsipkan(tmp_path):
    p, c = siap(tmp_path, 2)
    salah = berkas.tujuan_pdf(p, REK[0])
    pdf(salah, f"{JUDUL[1]}\nBudi Santoso. doi: 10.1234/uji.2\n" + "Kandungan katekin daun gambir diukur pada beberapa suhu pengeringan. " * 12)
    A._simpan_master(c, p, [])
    assert [(r["record_id"], b["record_id"]) for r, _, b in A.pasangan_salah(p)] == [(Y[0], Y[1])]
    assert A.periksa_pasangan(ctx(p), p) == 1
    assert set(berkas.indeks_pdf(p)) == {Y[1]} and (p / berkas.ARSIP_PDF / salah.name).exists()


def test_teks_dibaca_sekali(tmp_path):
    p, c = siap(tmp_path, 1)
    pdf(berkas.tujuan_pdf(p, REK[0]), JUDUL[0] + " hasil penelitian " * 40)
    assert len(pdfextract.extract_project(c, p)) == 1 and berkas.cari_teks_file(p, Y[0]).name == f"{Y[0]}.txt"
    assert pdfextract.extract_project(c, p) == [] and len(pdfextract.extract_project(c, p, ulang=True)) == 1
