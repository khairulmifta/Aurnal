import hashlib
import json
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import arsip, ekspor, narasi, search  # noqa: E402


def _teks_docx(path: Path) -> str:
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
    return " ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))


def _proyek(t: Path, master_rows: list[dict]) -> Path:
    p = t / "proyek"
    (p / "09_NASKAH").mkdir(parents=True)
    (p / "09_NASKAH" / "TEMA.json").write_text(json.dumps({"tema": [
        {"judul": "Sitokin", "studi": ["R0BD55D2B", "R546DCB9D"]}]}), encoding="utf-8")
    (p / "09_NASKAH" / "PEMBAHASAN_DRAFT.json").write_text(json.dumps({"Sitokin": [
        {"teks": "Kadar IL-6 turun pada kelompok perlakuan (R546DCB9D).", "studi": ["R546DCB9D"]},
        {"teks": "Hasil serupa dilaporkan (R0BD55D2B, R546DCB9D).", "studi": ["R0BD55D2B", "R546DCB9D"]},
    ]}), encoding="utf-8")
    return p


MASTER = [
    {"record_id": "R546DCB9D", "authors": "Andre Yanuar, Wen X", "title": "Peran exosome.", "journal": "J Dent", "year": "2024", "doi": "10.1000/wen"},
    {"record_id": "R0BD55D2B", "authors": "Andre Yanuar, Wen X, Lee C", "title": "Studi kedua", "journal": "Biomed", "year": "2023", "doi": ""},
]


def test_nama_vancouver():
    assert ekspor.nama_vancouver("Andre Yanuar") == "Yanuar A"
    assert ekspor.nama_vancouver("Wen X") == "Wen X"
    assert ekspor.nama_vancouver("Ann Bee, Carl Dee") == "Bee A, Dee C"


def test_ekspor_nomor_urut_kemunculan_dan_daftar(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        p = _proyek(Path(t), MASTER)
        monkeypatch.setattr(search, "load_master", lambda _p: MASTER)
        r = ekspor.bangun(p)
        teks = _teks_docx(r["docx"])
        ada_laporan = r["laporan"].exists()
    # R546DCB9D muncul pertama -> [1]; R0BD55D2B -> [2]
    assert "turun pada kelompok perlakuan [1]" in teks
    assert "dilaporkan [1,2]" in teks                      # nomor dalam satu kurung urut naik
    assert "1. Wen X" in teks or "1. Yanuar A" in teks
    assert "[LENGKAPI volume(nomor):halaman]" in teks
    assert "doi:10.1000/wen" in teks
    assert r["referensi"] == 2
    assert ada_laporan


def test_studi_tanpa_metadata_ditandai(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        p = _proyek(Path(t), MASTER)
        monkeypatch.setattr(search, "load_master", lambda _p: [MASTER[0]])
        r = ekspor.bangun(p)
        teks = _teks_docx(r["docx"])
    assert "[LENGKAPI metadata studi R0BD55D2B]" in teks
    assert r["tanpa_metadata"] == ["R0BD55D2B"]


def test_arsip_salin_cocok_dan_tidak_menghapus():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "proyek"
        (p / "03_SOURCES").mkdir(parents=True)
        (p / "09_NASKAH").mkdir(parents=True)
        pdf = p / "03_SOURCES" / "sumber.pdf"
        pdf.write_bytes(b"%PDF-1.4 uji")
        (p / "09_NASKAH" / "NASKAH_VANCOUVER.docx").write_bytes(b"docx uji")
        r1 = arsip.bangun(p)
        assert pdf.exists() and pdf.read_bytes() == b"%PDF-1.4 uji"      # sumber tidak dihapus
        assert not r1["rusak"]
        manifest = (r1["folder"] / "ARSIP_MANIFEST.csv").read_text(encoding="utf-8-sig")
        assert "09_NASKAH/NASKAH_VANCOUVER.docx" in manifest
        assert "catat (tidak disalin)" in manifest
        salinan = r1["folder"] / "09_NASKAH" / "NASKAH_VANCOUVER.docx"
        assert hashlib.sha256(salinan.read_bytes()).hexdigest() == hashlib.sha256(b"docx uji").hexdigest()
        assert not (r1["folder"] / "03_SOURCES").exists()                  # PDF tidak disalin
        time.sleep(1.1)
        r2 = arsip.bangun(p)
        assert r2["folder"] != r1["folder"] and r1["folder"].exists()     # arsip lama tidak ditimpa


def test_nama_vancouver_et_al_dan_nama_khusus():
    assert ekspor.nama_vancouver("Andre Yanuar, Nicolaas Cyrillus Budhiparama et al.") == "Yanuar A, Budhiparama NC, et al"
    assert ekspor.nama_vancouver("D. A. Kudrin, M. M. Magomedaliev") == "Kudrin DA, Magomedaliev MM"


CROSSREF = {"message": {"title": ["Peran exosome"], "volume": "12", "issue": "3", "page": "683-90", "container-title": ["J Dent"],
                        "published": {"date-parts": [[2024, 3]]}, "author": [{"family": f"P{i}", "given": "Ana Budi"} for i in range(8)]}}


def _ctx(jawab):
    from nrw.common import Ctx
    c = Ctx(Path(tempfile.gettempdir()), quiet=True, http_get=jawab)
    c._log_impl = lambda *a, **k: None
    return c


def test_metadata_crossref_mengisi_volume_dan_penulis(monkeypatch):
    diminta = []

    def jawab(url, params=None):
        diminta.append(url)
        return (200, "application/json", json.dumps(CROSSREF).encode(), url, "")

    with tempfile.TemporaryDirectory() as t:
        p = _proyek(Path(t), MASTER)
        monkeypatch.setattr(search, "load_master", lambda _p: MASTER)
        r = ekspor.bangun(p, _ctx(jawab))
        teks = _teks_docx(r["docx"])
        r2 = ekspor.bangun(p, _ctx(jawab))
    assert "P0 AB, P1 AB, P2 AB, P3 AB, P4 AB, P5 AB, et al. Peran exosome. J Dent. 2024;12(3):683-90. doi:10.1000/wen" in teks
    assert sum("10.1000/wen" in u for u in diminta) == 1                                     # tersimpan; studi tanpa DOI tidak diminta
    assert "R546DCB9D" not in r["kurang"] and "R0BD55D2B" in r["kurang"]
    assert r2["docx"].name == "NASKAH_VANCOUVER_v2.docx"         # naskah lama tidak ditimpa


def test_metadata_judul_lain_ditolak_dan_fallback_openalex():
    from nrw import metadata
    oa = {"title": "Peran exosome", "publication_year": 2024, "biblio": {"volume": "9", "issue": None, "first_page": "1", "last_page": "8"},
          "authorships": [{"author": {"display_name": "Andre Yanuar"}}], "primary_location": {"source": {"display_name": "J Dent"}}}
    lain = {"message": {"title": ["Sebuah artikel tentang gempa bumi di laut dalam"]}}
    c = _ctx(lambda url, params=None: (200, "", json.dumps(lain if "crossref" in url else oa).encode(), url, ""))
    m = metadata.ambil_satu(c, "10.1000/wen", "Peran exosome.")
    assert m["sumber"] == "OpenAlex" and m["halaman"] == "1-8" and m["penulis"] == ["Yanuar A"]
    mati = _ctx(lambda url, params=None: (0, "", b"", url, "timeout"))
    assert metadata.ambil_satu(mati, "10.1000/wen", "x") is None
