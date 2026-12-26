import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import ekstraksi as E, sintesis as S  # noqa: E402


def test_matriks_sintesis_berisi_dua_bagian():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        (p / E.FOLDER).mkdir(parents=True)
        (p / E.FOLDER / "R0000001.json").write_text(json.dumps({
            "record_id": "R0000001", "penulis_tahun": "Smith J (2020)", "sumber": "C_online_batch",
            "baris": [{"PARAMETER": "Peningkatan", "NILAI_SAMPEL": "46,7", "LOKASI_SUMBER": "Table 2",
                       "STATUS_VERIFIKASI": "verified"}]}), encoding="utf-8")
        hasil = S.buat(p)
        assert hasil["ekstraksi"] == 1 and hasil["risiko_bias"] == 0
        with zipfile.ZipFile(hasil["docx"]) as z:
            isi = z.read("word/document.xml").decode("utf-8")
        assert "Matriks ekstraksi data" in isi and "Peningkatan" in isi and "C6EFCE" in isi
        assert "Satuan" not in isi  # kolom kosong disembunyikan


def test_status_indonesia_diberi_warna():
    from nrw import sintesis as S2
    assert S2._warna_status("terverifikasi") == S2.HIJAU
    assert S2._warna_status("perlu cek") == S2.KUNING
    assert S2._warna_status("") is None


def test_matriks_tanpa_data_diberi_tahu():
    with tempfile.TemporaryDirectory() as t:
        try:
            S.buat(Path(t))
        except ValueError as e:
            assert "tahap 7" in str(e)
        else:
            raise AssertionError("harus ValueError")
