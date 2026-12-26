import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import vancouver as V  # noqa: E402


def _docx(path: Path, paragraf_xml: list[str]) -> Path:
    body = "".join(f"<w:p>{p}</w:p>" for p in paragraf_xml)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           f"{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


def r(t, sup=False):
    rpr = '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if sup else ""
    return f"<w:r>{rpr}<w:t xml:space=\"preserve\">{t}</w:t></w:r>"


BAIK = ("Ponov A, Wijaya B. Exosome from dental pulp stem cells reduce inflammation. Biomed Res. 2023;12(3):45-52. doi:10.1000/abc123.")


def test_sitasi_kurung_dan_superskrip_dikenali():
    with tempfile.TemporaryDirectory() as t:
        f = _docx(Path(t) / "n.docx", [
            r("Exosome menurunkan sitokin [1,3]. Efeknya juga dilaporkan") + r("2", sup=True) + r(" dan ") + r("4–5", sup=True) + r("."),
            r("Daftar Pustaka"),
            r("1. " + BAIK),
            r("2. Lee C, Kim D. Dental pulp review. J Dent Res. 2022;101(2):1-9. doi:10.1000/x2"),
            r("3. Park E, Choi F, Han G, Yoo H, Jin I, Kim J, Lim K. Many authors study. Cell. 2021;5(1):10-20. doi:10.1000/x3"),
            r("4. Nama X. Judul. Jurnal. 2020;1(1):1-2."),
            r("5. Nama Y. Judul lain. Jurnal. 2021;2(2):3-4."),
        ])
        h = V.periksa_file(f)
    assert h["referensi"] == 5
    assert h["urutan"] == [1, 3, 2, 4, 5]
    kode = {k for _, k, _ in h["temuan"]}
    assert "URUTAN_SITASI" in kode            # 3 muncul sebelum 2
    assert "PENULIS_LEBIH_6" in kode           # entri 3 punya 7 penulis
    assert "DAFTAR_TIDAK_DISITASI" not in kode


def test_gaya_harvard_ditolak():
    with tempfile.TemporaryDirectory() as t:
        f = _docx(Path(t) / "h.docx", [
            r("Menurut Qiao dkk., 2023 hasil ini kuat."),
            r("Daftar Pustaka"),
            r("1. Qiao L, Wu M. Judul. Jurnal. (2023). 2023;5(1):1-9."),
        ])
        h = V.periksa_file(f)
    kode = {k for _, k, _ in h["temuan"]}
    assert "SITASI_HARVARD" in kode
    assert "GAYA_HARVARD" in kode
    assert h["jumlah"]["ERROR"] >= 2


def test_sitasi_tanpa_daftar_dan_daftar_tak_disitasi():
    with tempfile.TemporaryDirectory() as t:
        f = _docx(Path(t) / "k.docx", [
            r("Teks dengan sitasi [1] dan [7]."),
            r("Daftar Pustaka"),
            r("1. " + BAIK),
            r("2. Lain B. Judul. Jurnal. 2019;1(1):1-2. doi:10.1000/y"),
        ])
        h = V.periksa_file(f)
    kode = {k for _, k, _ in h["temuan"]}
    assert "SITASI_TANPA_DAFTAR" in kode     # [7] tidak ada
    assert "DAFTAR_TIDAK_DISITASI" in kode   # 2 tidak pernah disitasi


def test_entri_terbelah_dan_duplikat_dan_teks_biasa():
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "n.txt"
        f.write_text("Pendahuluan [1-2].\n\nDaftar Pustaka\n1. Ponov A, Wijaya B. Exosome from dental pulp stem cells\nreduce inflammation. Biomed Res. 2023;12(3):45-52. doi:10.1000/abc123.\n"
                     "2. Ponov A, Wijaya B. Exosome from dental pulp stem cells reduce inflammation. Biomed Res. 2023;12(3):45-52. doi:10.1000/abc123.\n",
                     encoding="utf-8")
        h = V.periksa_file(f)
    assert h["referensi"] == 2
    kode = {k for _, k, _ in h["temuan"]}
    assert "DUPLIKAT" in kode
    assert "DOI_TIDAK_ADA" not in kode


def test_laporan_dan_csv_ditulis():
    with tempfile.TemporaryDirectory() as t:
        f = _docx(Path(t) / "l.docx", [r("Teks [1]."), r("Daftar Pustaka"), r("1. " + BAIK)])
        h = V.periksa_file(f)
        md = V.tulis_laporan_md(h)
        csvp = V.tulis_csv(h, Path(t) / "out" / "x.csv")
        ada = csvp.exists()
        kepala = csvp.read_text(encoding="utf-8-sig").splitlines()[0] if ada else ""
    assert "Pemeriksaan sitasi Vancouver" in md
    assert ada and "nomor" in kepala


def test_tanpa_daftar_pustaka_dilaporkan():
    with tempfile.TemporaryDirectory() as t:
        f = _docx(Path(t) / "t.docx", [r("Hanya teks [1].")])
        h = V.periksa_file(f)
    assert any(k == "DAFTAR_TIDAK_ADA" for _, k, _ in h["temuan"])
