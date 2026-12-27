"""Versi 1.2.0: studi aktif, duplikat proyek, persempit, pasangan PDF, nilai p, naskah lengkap, singkatan, perbaikan sitasi, dan kerja AI paralel."""
import json
import re
import zipfile

import pytest

from bantu import ctx, pdf, proyek, rec
from nrw import access as A, berkas, ekstraksi, jalur_ai, keputusan, metadata, narasi, naskah, rob, singkatan, tables, vancouver, versi

ID = ["R0000000A", "R0000000B", "R0000000C"]
JUDUL = ["Antibacterial activity of purified gambier against oral Streptococcus mutans", "Catechin of gambir leaves improves rumen fermentation of sheep", "Gambir toothpaste reduces dental plaque in a randomized clinical trial"]


@pytest.fixture
def p(tmp_path):
    q = proyek(tmp_path, [rec(i, j, "gambir " + j, authors="Budi Santoso, Siti Aminah", journal="J Uji", doi=f"10.1000/{i.lower()}") for i, j in zip(ID, JUDUL)], y=ID)
    for i, (des, v) in zip(ID, (("in vitro", "12,5"), ("hewan", "30,1"), ("RCT", "0,67"))):
        (q / rob.KERJA).mkdir(parents=True, exist_ok=True)
        (q / rob.KERJA / f"{i}.json").write_text(json.dumps({"record_id": i, "studi": "Budi Santoso, Siti (2021)", "desain": des, "alat": rob.ALAT_DARI_DESAIN[des], "domain": []}), encoding="utf-8")
        ekstraksi.simpan(q, i, {"penulis_tahun": "Budi (2021)"}, [{"MODEL_STUDI": "x", "SAMPEL_N": "isolat (3)", "INTERVENSI": "gambir", "DOSIS_DURASI": "5%", "PEMBANDING": "kontrol", "PARAMETER": "zona MIC", "SATUAN": "mm", "NILAI_SAMPEL": v, "NILAI_PEMBANDING": "1",
                                                                          "P_VALUE": "0.671 (p>0.05)", "HASIL_DESKRIPTIF": "a", "LOKASI_SUMBER": "h1", "STATUS_VERIFIKASI": "verified"}], "uji")
    narasi.simpan_tema(q, [{"judul": "Antibakteri", "alasan": "", "studi": ID[:2]}, {"judul": "Kesehatan mulut", "alasan": "", "studi": [ID[0], ID[2]]}])
    narasi.simpan_draf(q, {"Antibakteri": [{"teks": f"Zona 12,5 mm ({ID[0]}). Rumen 30,1 ({ID[1]}).", "studi": ID[:2]}], "Kesehatan mulut": [{"teks": f"Plak 0,67 ({ID[2]}, {ID[0]}).", "studi": [ID[2], ID[0]]}]})
    return q


@pytest.mark.parametrize("asal,baku,jenis", [("6.87 x 10-18", "=6.87×10⁻¹⁸", "value"), ("0.671 (p>0.05)", "=0.671", "value"), ("Sig. 0.000 (p<0.05)", "<0.001", "value"), ("0.00 (p<0.05)", "<0.01", "value"),
                                             ("p value> 0.05", ">0.05", "value"), ("0.000 (P> 0.05)", "0.000 (P> 0.05)", "invalid"), ("NR", "NR", "NR"), ("0.00000000687", "=6,87×10⁻⁹", "value"), ("with mean 30.9% at 5 ppm", "with mean 30.9% at 5 ppm", "invalid")])
def test_nilai_p(asal, baku, jenis):
    assert tables.rapikan_p(asal) == baku and tables.parse_p(asal)[0] == jenis
    if jenis == "value":
        op, n = tables.parse_p(asal)[1:3]
        assert tables.parse_p(op + n)[0] == "value"                     # hasil validasi bisa dibaca lagi


def test_studi_keluar_tidak_masuk_naskah_dan_bisa_kembali(p):
    c = ctx(p)
    h = versi.saring(p, {"topik": "gambir, gambier; oral, dental"})
    assert h["tetap"] == [ID[0], ID[2]] and list(h["keluar"]) == [ID[1]]
    versi.terapkan(c, p, h, {"topik": "x"}, "Mulut", "fokus kesehatan mulut")
    assert set(narasi.muat_data(p)) == {ID[0], ID[2]} and ekstraksi.bangun_tabel(p)["studi"] == 2 and narasi.tema_basi(p)
    assert (p / ekstraksi.FOLDER / f"{ID[1]}.json").exists()                      # datanya tidak dihapus
    r = naskah.bangun(p)
    assert r["referensi"] == 2 and len(r["dilewati"]) == 1 and "fokus kesehatan mulut" in "".join(t for _, b in naskah.teks_metode(p, naskah.baca_identitas(p)) for t in b)
    assert versi.pakai_set(c, p, versi.baca_set(p)[0]) == (1, 0) and keputusan.aktif(p) == set(ID) and not narasi.tema_basi(p)


def test_duplikat_tidak_mengubah_asal(p):
    (p / "12_ARSIP").mkdir()
    (p / "12_ARSIP" / "x.txt").write_text("x")
    c, sebelum = ctx(p), {f: f.read_bytes() for f in p.rglob("*") if f.is_file()}
    q = versi.duplikat(c, p, "v2")
    assert q.name.endswith("-v2") and len(q.name) <= len("Jurnal Review - ") + versi.MAKS_NAMA and not (q / "12_ARSIP").exists()
    versi.terapkan(c, q, versi.saring(q, {"desain": ["in vitro"]}), {}, "a", "b")
    assert {f: f.read_bytes() for f in p.rglob("*") if f.is_file()} == sebelum and len(keputusan.aktif(p)) == 3 and len(keputusan.aktif(q)) == 1
    assert "Keluar (2)" in versi.banding(c, q)
    with pytest.raises(Exception):
        versi.duplikat(c, p, "v2")


@pytest.mark.parametrize("jenis,ada", [("sistematis", True), ("cakupan", True), ("naratif", False)])
def test_naskah_lengkap(p, jenis, ada):
    versi.menu_jenis(ctx(p), p, jenis)
    (p / naskah.BAGIAN_F).write_text(json.dumps({"pendahuluan": [{"teks": f"Gambir ({ID[0]})."}], "kesimpulan": "Selesai.", "abstrak": {"tujuan": "a"}, "abstract": {"objective": "b"}}), encoding="utf-8")
    r = naskah.bangun(p)
    x = zipfile.ZipFile(r["docx"]).read("word/document.xml").decode("utf-8")
    import xml.dom.minidom
    xml.dom.minidom.parseString(x.encode("utf-8"))
    judul = re.findall(r'<w:pStyle w:val="MainHeading"/>.*?<w:t[^>]*>([^<]+)', x)
    assert judul[:4] == ["ABSTRACT", "ABSTRAK", "PENDAHULUAN", "METODE"] and ("HASIL" in judul) == ada and ("LAMPIRAN" in judul) == ada
    assert naskah.LABEL[jenis] in x and "<w:titlePg/>" in x and 'w:val="superscript"' in x and "R0000000" not in x
    assert r["sitasi_galat"] == 0 and r["tabel"] >= 2
    assert not [k for k in naskah.periksa_lengkap(r["docx"], jenis) if "tidak ada" in k]
    assert naskah.bangun(p)["docx"] != r["docx"]                              # versi baru, tidak menimpa


def test_tabel_dipisah_per_desain(p):
    ekstraksi.bangun_tabel(p)
    b = rob.baca_csv(p / ekstraksi.TABEL)
    assert [(r["TABLE_ID"], r["MODEL_STUDI"]) for r in b] == [("T1", "Klinis"), ("T2", "In vivo"), ("T3", "In vitro")]
    assert not tables.validate(tables.load_matrix(p / ekstraksi.TABEL)).errors


def test_pdf_salah_pasang_diperbaiki_saat_diunduh_lagi(tmp_path):
    q = proyek(tmp_path, [rec(i, j) for i, j in zip(ID, JUDUL)], y=ID)
    isi = f"Jurnal Uji\n{JUDUL[0]}\nBudi Santoso\n" + "Zona hambat diukur pada tiga ulangan. " * 20
    salah = pdf(q / berkas.PDF_DIR / f"{ID[1]} Salah.pdf", isi)
    dl = tmp_path / "dl"
    dl.mkdir()
    (dl / "58316 (1).pdf").write_bytes(salah.read_bytes())
    (dl / "sedang.pdf").write_bytes(b"")
    c = ctx(q)
    h = A.periksa_folder(c, q, [dl], A.belum_punya(q))
    assert h["masuk"] == [(ID[0], "58316 (1).pdf")] and set(berkas.indeks_pdf(q)) == {ID[0]} and not json.loads((q / "10_QA" / "PENGATURAN.json").read_text())["pdf_bukan"]


def test_pdf_tertukar_dua_arah(tmp_path):
    q = proyek(tmp_path, [rec(i, j) for i, j in zip(ID, JUDUL)], y=ID[:2])
    for i, j in ((ID[0], JUDUL[1]), (ID[1], JUDUL[0])):
        pdf(q / berkas.PDF_DIR / f"{i} a.pdf", f"{j}\nBudi\n" + "Kalimat isi artikel yang panjang. " * 20)
    assert A.periksa_pasangan(ctx(q), q) == 2 and not A.pasangan_salah(q) and len(berkas.indeks_pdf(q)) == 2


def test_antrean_mundur_tunda_dan_alamat(tmp_path, monkeypatch):
    q = proyek(tmp_path, [rec(i, j, doi=f"10.1/{i}") for i, j in zip(ID, JUDUL)], y=ID)
    f = pdf(tmp_path / "lain" / "x.pdf", f"{JUDUL[0]}\nBudi\n" + "Isi artikel. " * 40)
    monkeypatch.setattr(A, "folder_pantau", lambda a, b: [b])
    c = ctx(q, ["t", "k", f'"{f}"', "s", "s", "n"], "q")                  # tunda A, mundur ke A, beri alamat, lewati sisanya
    A.run_manual_queue(c, q, mode="1")
    assert ID[0] in berkas.indeks_pdf(q) and A.baca_status(q)[ID[0]]["kode"] == "NANTI"


def test_singkatan():
    assert [singkatan.jenis(x) for x in ("MIC", "A1", "F0", "NaOH", "CuSO4", "III", "ATCC", "AgNPs-TEA2", "COX-2", "IC50")] == ["singkatan", "kode", "kode", "rumus", "rumus", "lewati", "lewati", "kode", "singkatan", "singkatan"]
    t = "The minimum inhibitory concentration (MIC) was. Diukur namely by measuring total polyphenols and (NAP) lalu hardness test value (HTV)."
    assert singkatan.dari_teks("MIC", t) == "minimum inhibitory concentration" and singkatan.dari_teks("NAP", t) == "" and singkatan.dari_teks("HTV", t) == "hardness test value"


def test_sitasi_diperbaiki_dan_diurutkan(p, monkeypatch):
    f = p / "09_NASKAH" / "N.docx"
    b = "".join(naskah.par(t) for t in ("Klaim satu.^{2} Klaim dua.^{1}", "DAFTAR PUSTAKA", "1. Aminah S. Judul pertama yang cukup panjang. J Uji. 2020;1(2):3-4. doi:10.1000/a", "2. Budi S. Judul kedua yang cukup panjang sekali. J Uji. 2021;[LENGKAPI volume(nomor):halaman]. doi:10.1000/b", "LAMPIRAN 1", "1. bukan rujukan"))
    naskah._paket(naskah.Path(naskah.__file__).resolve().parent.parent, f, b, None)
    monkeypatch.setattr(metadata, "ambil_satu", lambda c, doi, judul, alamat="": {"penulis": ["Budi S"], "judul": judul, "jurnal": "J Uji", "tahun": "2021", "volume": "9", "nomor": "1", "halaman": "5-6"} if doi == "10.1000/b" else None)
    r = vancouver.perbaiki(ctx(p), f)
    ps = [vancouver.bersihkan(x) for x in vancouver.baca_paragraf(r["docx"])]
    assert r["diperbaiki"] == [2] and r["diurutkan"] and "satu.1 Klaim dua.2" in ps[0] and ps[2].startswith("1. Budi S.") and "2021;9(1):5-6" in ps[2] and ps[3].startswith("2. Aminah") and ps[5] == "1. bukan rujukan"
    assert vancouver.periksa_file(r["docx"])["jumlah"]["ERROR"] == 0


def test_quin_dan_warna():
    from nrw.tabel_instrumen import HIJAU, warna_untuk
    q = [{"domain_no": i, "pertanyaan": [{"no": str(i), "sumber": "x", "jawaban": "2" if i <= 9 else "NA" if i == 10 else "0"}]} for i in range(1, 13)]
    assert rob.keseluruhan({"alat": "QUIN", "domain": q}) == "Rendah" and warna_untuk("Memadai") == HIJAU


def test_perintah_dibagi_ke_beberapa_sesi(tmp_path):
    t = [jalur_ai.Tugas(f"E_{i}", "E", str(i), [], {f"b{i}.md": ""}, None, None) for i in range(35)]
    d = jalur_ai.perintah_bagi(tmp_path, t, 3)
    assert len(d) == 3 and "bagian 1, 4;" in d[0] and "bagian 2;" in d[1] and "BAGIAN 4" in jalur_ai.isi_tugas(t, jalur_ai.FOLDER)
