# -*- coding: utf-8 -*-
"""Uji tabel risiko bias per instrumen: warna sel, pengelompokan, dan CSV robvis."""
import os
import csv
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import rob, tabel_instrumen as T  # noqa: E402


def _domain(n, nilai):
    return {"domain_no": n, "nama": f"Domain {n}", "pertanyaan": [], "penilaian_domain": nilai}


def _tulis(p, rid, alat, studi, doms, keseluruhan):
    rob.simpan_studi(p, rid, {"record_id": rid, "studi": studi, "alat": alat, "desain": "RCT",
                              "domain": doms, "penilaian_keseluruhan": keseluruhan})


def test_tabel_berwarna_dan_robvis():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        _tulis(p, "R0000001", "RoB 2", "Smith J (2020)",
               [_domain(1, "Low"), _domain(2, "Some concerns"), _domain(3, "High"), _domain(4, "Low"), _domain(5, "Low")], "High")
        _tulis(p, "R0000002", "RoB 2", "Lee K (2021)",
               [_domain(1, "Low"), _domain(2, "Low"), _domain(3, "Low"), _domain(4, "Low"), _domain(5, "Low")], "Low")
        _tulis(p, "R0000003", "AMSTAR 2", "Park S (2022)",
               [_domain(1, "Ya"), _domain(2, "Sebagian ya"), _domain(3, "Tidak")], "Critically low")
        hasil = T.buat(p)
        assert hasil["jumlah_studi"] == 3
        assert hasil["kelompok"] == {"AMSTAR 2": 1, "RoB 2": 2}

        # Sel warna: RoB 2, studi R0000001 (baris 0), D2 = Some concerns (kolom 2) -> kuning
        with zipfile.ZipFile(hasil["docx"]) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        assert all(f'w:fill="{w}"' in xml for w in (T.HIJAU, T.KUNING, T.MERAH))
        assert len(hasil["gambar"]) == 2 and all(f.exists() for f in hasil["gambar"])        # satu gambar per alat, tanpa R
        assert "Penilaian risiko bias: RoB 2" in xml and "Penilaian risiko bias: AMSTAR 2" in xml
        assert "Critically low" in xml  # tampil apa adanya, warna merah

        # CSV robvis: 5 domain, Overall di sebelah kiri Weight
        with hasil["csv"].open(encoding="utf-8") as f:
            baris = list(csv.reader(f))
        assert baris[0] == ["Study", "D1", "D2", "D3", "D4", "D5", "Overall", "Weight"]
        assert baris[1] == ["Smith (2020)", "Low", "Some concerns", "High", "Low", "Low", "High", "1"]
        assert len(baris) == 3


def test_label_studi_pendek_dan_unik():
    studi = [{"record_id": "R1", "studi": "Tiwana G, Cock IE, (2024)"}, {"record_id": "R2", "studi": "Gagan Tiwana, Ian Cock (2024)"}, {"record_id": "R3", "studi": " (2022)", "judul": "Uji aktivitas ekstrak gambir pada tikus"}]
    assert T.label_unik(studi) == {"R1": "Tiwana dkk. (2024a)", "R2": "Tiwana dkk. (2024b)", "R3": "Uji aktivitas ekstrak gambir (2022)"}


def test_tanpa_penilaian_diberi_tahu():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        (p / T.KERJA).mkdir(parents=True)
        try:
            T.buat(p)
        except ValueError as e:
            assert "Belum ada studi" in str(e)
        else:
            raise AssertionError("harus melempar ValueError")


def test_skrip_robvis_berisi_path_dan_grafik():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        (p / T.KERJA).mkdir(parents=True)
        skrip, png = T.tulis_skrip_robvis(p)
        isi = skrip.read_text(encoding="utf-8")
        assert "library(robvis)" in isi and 'tool = "ROB2"' in isi
        assert "RISIKO_BIAS_ROBVIS_ROB2.csv" in isi and "\\\\" not in isi.split("read.csv(")[1].split(",")[0]
        assert len(png) == 2 and all(f.suffix == ".png" for f in png)


def test_robvis_tanpa_r_diberi_tahu(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        _tulis(p, "R0000001", "RoB 2", "Smith J (2020)",
               [_domain(n, "Low") for n in range(1, 6)], "Low")
        monkeypatch.setattr(T, "_cari_rscript", lambda: None)
        try:
            T.buat_grafik_robvis(p)
        except ValueError as e:
            assert "Rscript tidak ditemukan" in str(e)
        else:
            raise AssertionError("harus melempar ValueError")


def test_robvis_tanpa_studi_lima_domain_diberi_tahu():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        _tulis(p, "R0000001", "RoB 2", "Smith J (2020)", [_domain(1, "Low"), _domain(2, "Low")], "Low")
        try:
            T.buat_grafik_robvis(p)
        except ValueError as e:
            assert "lima domain" in str(e)
        else:
            raise AssertionError("harus melempar ValueError")


def test_batch_lama_diarsipkan_bukan_dibaca():
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "AI_OUTBOX"
        out.mkdir()
        (out / "JAWABAN_RISIKO_BATCH_01.txt").write_text("{lama}", encoding="utf-8")
        (out / "PROMPT_RISIKO_BATCH_01.md").write_text("lama", encoding="utf-8")
        arsip = rob.arsipkan_batch_lama(out, "RISIKO_BATCH_01")
        assert arsip is not None and arsip.parent.name == "arsip"
        assert not (out / "JAWABAN_RISIKO_BATCH_01.txt").exists()
        assert (arsip / "JAWABAN_RISIKO_BATCH_01.txt").read_text(encoding="utf-8") == "{lama}"
        assert rob.arsipkan_batch_lama(out, "RISIKO_BATCH_01") is None


def test_docx_terkunci_disimpan_nama_baru(monkeypatch):
    import pathlib
    from nrw import docx_ringkas
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "RISIKO_BIAS_PER_INSTRUMEN.docx"
        out.write_bytes(b"lama")
        asli = pathlib.Path.replace
        def gagal_sekali(self, target):
            if str(target) == str(out):
                raise PermissionError("terkunci")
            return asli(self, target)
        monkeypatch.setattr(pathlib.Path, "replace", gagal_sekali)
        hasil = docx_ringkas.tulis_docx_banyak(out, [{"judul": "x", "headers": ["a"], "rows": [["1"]]}])
        assert hasil != out and hasil.exists() and out.read_bytes() == b"lama"


@pytest.mark.skipif(os.name == "nt", reason="hanya untuk selain Windows")
def test_salin_clipboard_aman_di_luar_windows(tmp_path):
    f = tmp_path / "PROMPT.md"
    f.write_text("halo", encoding="utf-8")
    assert rob.salin_prompt_ke_clipboard(f) is False
