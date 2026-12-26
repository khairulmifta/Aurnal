import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import narasi as N  # noqa: E402

DATA = {
    "R1": {"penulis_tahun": "Smith J (2020)", "baris": [{"PARAMETER": "IL-6", "NILAI_SAMPEL": "12", "NILAI_PEMBANDING": "30", "P_VALUE": "p<0,05", "LOKASI_SUMBER": "Tabel 2"}]},
    "R2": {"penulis_tahun": "Dewi A (2022)", "baris": [{"PARAMETER": "TNF-α", "NILAI_SAMPEL": "1,5", "NILAI_PEMBANDING": "3,1", "LOKASI_SUMBER": "Gambar 3"}]},
}
TEMA = {"judul": "Efek anti-inflamasi", "alasan": "sitokin", "studi": ["R1", "R2"]}


def test_parse_tema_tolak_id_asing_dan_terima_yang_valid():
    raw = json.dumps({"tema": [{"judul": "A", "studi": ["R1", "R2", "R9"]}, {"judul": "B", "studi": ["R1"]}]})
    tema, masalah = N.parse_tema(raw, DATA)
    assert [t["judul"] for t in tema] == ["A"] and tema[0]["studi"] == ["R1", "R2"]
    assert any("R9" in m for m in masalah) and any("minimal 2 studi" in m for m in masalah)


def test_parse_draf_tolak_angka_karangan():
    raw = json.dumps({"paragraf": [
        {"teks": "IL-6 turun dari 12 menjadi 30 (R1).", "studi": ["R1"]},
        {"teks": "Kadar 99 pada (R2).", "studi": ["R2"]},
    ]})
    paras, masalah = N.parse_draf(raw, TEMA, DATA)
    assert len(paras) == 1 and paras[0]["studi"] == ["R1"]
    assert any("99" in m for m in masalah)


def test_parse_draf_wajib_sebut_id_dan_studi_dalam_tema():
    raw = json.dumps({"paragraf": [{"teks": "Tanpa rujukan 12.", "studi": ["R1"]}, {"teks": "Ada (R1) 12.", "studi": ["R7"]}]})
    paras, masalah = N.parse_draf(raw, TEMA, DATA)
    assert paras == [] and len(masalah) == 2


def test_simpan_dan_muat_tema_dan_docx_draf():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        N.simpan_tema(p, [TEMA])
        assert N.muat_tema(p)[0]["judul"] == "Efek anti-inflamasi"
        N.simpan_draf(p, {TEMA["judul"]: [{"teks": "IL-6 12 (R1).", "studi": ["R1"]}]})
        hasil = N.buat_docx_draf(p)
        assert hasil["paragraf"] == 1 and hasil["docx"].exists()


def test_prompt_draf_memuat_aturan_gaya():
    pr = N.prompt_draf(TEMA, DATA)
    assert "12 sampai 16 kata" in pr and "Jangan merujuk nomor tabel" in pr and "±" in pr


def test_periksa_gaya_memberi_peringatan_tanpa_menolak():
    panjang = " ".join(["kata"] * 40) + "."
    paras = [
        {"teks": "Pada uji ini IL-6 turun (R1). " + panjang, "studi": ["R1"]},
        {"teks": "Pada uji lain kadar naik (R2). Bukti ini memperkuat klaim (R2).", "studi": ["R2"]},
        {"teks": "Bukti tambahan — arah berbeda (R1).", "studi": ["R1"]},
    ]
    g = N.periksa_gaya(paras)
    assert any("kalimat 40 kata" in x for x in g)
    assert any("memperkuat" in x for x in g)
    assert any("pisah panjang" in x for x in g)


def test_periksa_gaya_tiga_pembuka_berulang():
    paras = [{"teks": f"{k} hasil (R1).", "studi": ["R1"]} for k in ("Pada", "Pada", "Pada")]
    assert any("berturut-turut" in x for x in N.periksa_gaya(paras))


def _satu(teks, ids, data=None):
    return N.parse_draf(json.dumps({"paragraf": [{"teks": teks, "studi": ids}]}), TEMA, data or DATA)


def test_parse_draf_angka_harus_milik_studi_yang_disitasi():
    assert not _satu("Kadar IL-6 turun menjadi 12 (R2).", ["R2"])[0]       # 12 milik R1
    assert _satu("Kadar IL-6 turun menjadi 12 (R1).", ["R1"])[0]           # angka 6 pada nama IL-6 tidak dicek


def test_parse_draf_potongan_desimal_ditolak():
    assert not _satu("Kadar TNF-α mencapai 3 (R2).", ["R2"])[0]            # sumber 3,1


def test_nilai_tidak_terverifikasi_tidak_dikirim_ke_prompt():
    d = {"R1": {"baris": [{"PARAMETER": "ALP", "NILAI_SAMPEL": "77", "P_VALUE": "0,01", "CATATAN_TABEL": "NILAI_SAMPEL='77' tidak ditemukan di teks"}]}}
    assert "77" not in N.teks_data(d) and "0,01" in N.teks_data(d)


def test_pisah_kalimat_singkatan():
    assert len(N.pisah_kalimat("Yang dkk. melaporkan hal itu. D. A. Kudrin et al. setuju.")) == 2


def test_draf_gagal_tidak_menghapus_draf_lama_dan_nomor_berkas_tetap(monkeypatch):
    tag = []
    tema = [{"judul": "A", "alasan": "", "studi": ["R1", "R2"]}, {"judul": "B", "alasan": "", "studi": ["R1", "R2"]}]
    monkeypatch.setattr(N, "muat_data", lambda p: DATA)
    monkeypatch.setattr(N, "_jalankan_batch", lambda s, pr, t, baca, lbl, *a: (tag.append(t), ({}, ["gagal"]))[1])

    class S:
        def cetak(self, *_): pass
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        N.simpan_tema(p, tema)
        N.simpan_draf(p, {"A": [{"teks": "lama (R1)", "studi": ["R1"]}]})
        N.tulis_draf(S(), p, mode=2, jalur="satu")
        assert N.muat_draf(p)["A"][0]["teks"] == "lama (R1)"
    assert tag == ["DRAF_01", "DRAF_02"]


def test_desimal_koma_dan_ribuan_diterima():
    d = {"R1": {"baris": [{"PARAMETER": "viskositas", "NILAI_SAMPEL": "5,782.75"}, {"PARAMETER": "x", "NILAI_SAMPEL": "13.57"}]}, "R2": DATA["R2"]}
    assert _satu("Viskositasnya 5.782,75 dan nilainya 13,57 (R1).", ["R1"], d)[0]
    assert not _satu("Nilainya 13,5 (R1).", ["R1"], d)[0]


def test_gaya_menandai_nr_desimal_titik_dan_kata_inggris():
    g = " | ".join(N.periksa_gaya([{"teks": "Waktunya 2.2 days, jumlah pasien NR (R1)."}]))
    assert "NR" in g and "desimal" in g and "days" in g
    assert not N.periksa_gaya([{"teks": "Waktunya 2,2 hari (R1)."}])


def test_prompt_draf_menandai_review_dan_melarang_pengulangan():
    d = {"R1": {**DATA["R1"], "sekunder": True}, "R2": DATA["R2"]}
    p = N.prompt_draf(TEMA, d, {"Tema lain": [{"teks": "Sudah dibahas (R1)."}], TEMA["judul"]: [{"teks": "Draf lamanya sendiri."}]})
    assert "ARTIKEL REVIEW" in p and "Sudah dibahas (R1)." in p and "Draf lamanya sendiri." not in p
