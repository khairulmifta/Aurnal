"""Perintah utama: tabel kosong dilewati, naskah terbaru dipakai, kemiripan tanpa salinan ganda, log proses."""
import json
import os

import pytest

import aurnal
from bantu import ctx, proyek, rec
from nrw import ekstraksi, keywords, proses, similarity, status
from nrw.common import WorkbenchError


def jalan(c, *argv):
    return aurnal.jalankan_perintah(c, argv[0], aurnal.build_parser().parse_args(list(argv)))


def test_template_kosong_dilewati(tmp_path):
    p = proyek(tmp_path)
    f = p / "05_OUTLINE" / "TABLE_EXTRACTION_F26B.csv"
    f.parent.mkdir()
    f.write_text("TABLE_ID,ROW_ID,PARAMETER,NILAI_SAMPEL\n,,,\n", encoding="utf-8")
    with pytest.raises(WorkbenchError, match="masih kosong"):
        jalan(ctx(p), "table-validate")
    ekstraksi.simpan(p, "R00000001", {"penulis_tahun": "A (2020)"}, [{"PARAMETER": "ALP", "NILAI_SAMPEL": "46,7", "NILAI_PEMBANDING": "59,0", "SATUAN": "%", "MODEL_STUDI": "in vitro",
                     "SAMPEL_N": "sel (30)", "INTERVENSI": "A", "DOSIS_DURASI": "7 hari", "PEMBANDING": "kontrol", "HASIL_DESKRIPTIF": "naik", "LOKASI_SUMBER": "Tabel 2", "STATUS_VERIFIKASI": "verified"}], "uji")
    c = ctx(p)
    assert jalan(c, "table-validate") == 0
    assert any("TABEL_EKSTRAKSI_OTOMATIS" in x for x in c.tampil)


def test_naskah_terbaru_dan_kemiripan(tmp_path):
    p = proyek(tmp_path, [rec("R00000001", "Judul artikel satu")])
    from nrw import docx_ringkas
    kalimat = "Ekstrak gambir menghambat pertumbuhan bakteri secara bermakna dibandingkan dengan kelompok kontrol negatif pada semua konsentrasi yang diuji. "
    lain = " ".join(f"kata{i}" for i in range(80))
    for nama, isi, t in (("NASKAH_VANCOUVER.docx", "lama", 1), ("NASKAH_VANCOUVER_v2.docx", kalimat + lain, 9), ("KERANGKA_NASKAH.docx", "kerangka", 99)):
        f = docx_ringkas._bungkus(p / "09_NASKAH" / nama, docx_ringkas._para_naskah(isi), naskah=True)
        os.utime(f, (t, t))
    teks = p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY"
    teks.mkdir(parents=True)
    for n in ("R00000001.txt", "Santoso 2021 R00000001.txt", "salinan.txt"):
        (teks / n).write_text(kalimat, encoding="utf-8")
    c = ctx(p)
    jalan(c, "similarity")
    t = "\n".join(c.tampil)
    assert "NASKAH_VANCOUVER_v2.docx" in t and "1 sumber (2 salinan ganda dilewati)" in t and "Judul artikel satu" in t and "Kesimpulan:" in t
    d = json.loads((p / "09_SIMILARITY" / "SIMILARITY_REPORT.json").read_text(encoding="utf-8"))
    assert d["warna"] == "merah" and 0.15 < d["total_cover"] < 0.4
    assert [b["tahap"] for b in proses.baca(p)] == ["Cek kemiripan"]


def test_kesimpulan_tiga_warna():
    s = lambda c: {"total_cover": c, "results": [{"phrase_cover": min(c, 0.03)}]}
    assert [similarity.kesimpulan(s(c))[0] for c in (0.01, 0.1, 0.3)] == ["hijau", "kuning", "merah"]


def test_blok_inti_ada_di_semua_query():
    q = keywords.build_queries_all({"Blok_gambir": ["gambir"], "Blok_a": ["antibacterial"], "Blok_b": ["mouth"]})
    assert q and all("gambir" in x for x in q)


def test_panel_memisahkan_pdf_dan_teks(tmp_path):
    p = proyek(tmp_path, [rec("R00000001", "a"), rec("R00000002", "b")], y=["R00000001", "R00000002"])
    (p / "02_LITERATURE_MAP" / "KEYWORDS_AND_QUERY_PLAN.md").write_text("x", encoding="utf-8")
    d = status.data(p)
    assert status.langkah_berikut(d)[0] == "download"
    (p / "03_SOURCES" / "PDF").mkdir(parents=True)
    (p / "03_SOURCES" / "PDF" / "R00000001 A.pdf").write_bytes(b"%PDF")
    d = status.data(p)
    b = {n: k for _, n, _, k in status.baris(d)}
    assert b["Unduh PDF"].startswith("1 dari 2") and b["Baca teks PDF"].startswith("0 dari 1") and status.langkah_berikut(d)[0] == "extract"
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY").mkdir(parents=True)
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "R00000001.txt").write_text("teks", encoding="utf-8")
    assert status.langkah_berikut(status.data(p))[0] == "manual"
    assert status.langkah_berikut({**status.data(p), "buntu": 1})[0] == "extract-data"
