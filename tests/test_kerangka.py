import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import ekstraksi as E, kerangka  # noqa: E402


def test_kerangka_urutan_dan_tabel():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        (p / E.FOLDER).mkdir(parents=True)
        (p / E.FOLDER / "R1.json").write_text(json.dumps({
            "record_id": "R1", "penulis_tahun": "Smith J (2020)", "baris": [
                {"PARAMETER": "Kadar IL-6", "SATUAN": "pg/mL", "SAMPEL_N": "10", "NILAI_SAMPEL": "12", "NILAI_PEMBANDING": "30", "P_VALUE": "p<0,05"}]}), encoding="utf-8")
        hasil = kerangka.buat(p)
        assert hasil["studi"] == 1 and hasil["baris"] == 1
        with zipfile.ZipFile(hasil["docx"]) as z:
            isi = z.read("word/document.xml").decode("utf-8")
        i = [isi.find(x) for x in ["PENDAHULUAN", "METODE", "PEMBAHASAN", "KESIMPULAN", "DAFTAR PUSTAKA"]]
        assert all(v >= 0 for v in i) and i == sorted(i)
        assert "12 vs 30 (p&lt;0,05)" in isi and "Kadar IL-6 pg/mL" in isi
        assert "[BELUM DITULIS]" in isi
