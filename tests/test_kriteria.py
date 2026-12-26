"""Kriteria: istilah di dalam kelompok ATAU, antarkelompok DAN; bahasa dan review; keputusan lama dikenali bila kriteria berubah."""
import json

import pytest

from bantu import ctx, proyek, rec
from nrw import bahasa, kriteria as K, screen as S
from nrw.common import WorkbenchError

REK = [rec("RA", "Antibacterial activity of Uncaria gambir", "The extract inhibited Staphylococcus aureus growth."),
       rec("RB", "Tanning leather with Uncaria gambir", "Gambir was used as a vegetable tanning agent for goat leather."),
       rec("RC", "Antibacterial activity of turmeric", "Curcuma longa extract inhibited bacteria."),
       rec("RD", "Uncaria gambir and bacteria: a systematic review", "We reviewed antibacterial studies of gambir."),
       rec("RE", "Aktivitas antibakteri ekstrak gambir terhadap bakteri mulut", "Penelitian ini menguji daya hambat ekstrak daun gambir dan antibacterial terhadap bakteri yang ada di dalam mulut."),
       rec("RF", "Uncaria gambir antibacterial extract")]


def kr(**k):
    def g(*w): return [{"label": x, "pola": K.istilah(x)[1], "jumlah": 1} for x in w]
    return {"sumber": g("gambir"), "konsep": g("antibacterial", "antibakteri"), "konteks": [], "wajib": ["sumber", "konsep"], "review": "latar", "bahasa": ["en", "id"],
            "tanpa_abstrak": "kirim_manual", **k}


def test_antarkelompok_dan_serta_review_dan_tanpa_abstrak(tmp_path):
    c = ctx(tmp_path / "p")
    hasil = {r["record_id"]: S.aturan(c.config, r, kr())[:2] for r in REK}
    assert hasil["RA"] == (None, "")
    assert hasil["RB"] == ("T", "ISTILAH") and hasil["RC"] == ("T", "ISTILAH")       # hanya satu kelompok yang cocok
    assert hasil["RD"] == ("T", "REVIEW") and hasil["RE"] == (None, "")
    assert hasil["RF"] == ("R", "TANPA_ABSTRAK")
    assert S.aturan(c.config, REK[1], kr(wajib=["sumber"]))[0] is None                # pengguna memilih kelompok wajibnya
    assert S.aturan(c.config, REK[3], kr(review="ikut"))[0] is None


def test_bahasa_dibaca_dari_teks():
    assert bahasa.bahasa_artikel({**REK[4], "language": "en"})[0] == "id"            # metadata salah, isi Indonesia
    es = rec("RS", "Actividad antibacteriana del extracto de gambir", "En este estudio se evaluó la actividad de los extractos sobre las bacterias que se encuentran en la boca para el tratamiento.")
    assert S.aturan({}, es, kr())[1] == "BAHASA" or bahasa.bahasa_artikel(es)[1] is False
    assert S.aturan({}, REK[4], kr(bahasa=["en"]))[1] == "BAHASA"


def test_wizard_menyimpan_dan_batal_tidak_menulis(tmp_path):
    p = proyek(tmp_path, REK)
    c = ctx(p, ["gambir", "", "antibacterial", ""])
    r = K.run(c, p)
    simpan = json.loads((p / "01_SCOPE" / K.KRITERIA_JSON).read_text(encoding="utf-8"))
    assert [x["label"] for x in r["sumber"]] == ["gambir"] and simpan["wajib"] == ["sumber", "konsep"] and simpan["review"] == "latar"
    assert "REQUIRED" in (p / "01_SCOPE" / K.KRITERIA_TXT).read_text(encoding="utf-8")
    assert any("Akibatnya pada hasil pencarian" in x for x in c.tampil)
    sebelum = (p / "01_SCOPE" / K.KRITERIA_JSON).read_text(encoding="utf-8")
    c = ctx(p)
    c.ask = lambda q: "n" if "Simpan kriteria" in q else ""
    K.run(c, p)
    assert (p / "01_SCOPE" / K.KRITERIA_JSON).read_text(encoding="utf-8") == sebelum


def test_tanpa_hasil_pencarian_galat_jelas(tmp_path):
    p = proyek(tmp_path)
    with pytest.raises(WorkbenchError, match="Belum ada hasil pencarian"):
        K.run(ctx(p), p)


def test_nomor():
    assert K._nomor_dari("1,3", 5) == [1, 3] and K._nomor_dari("2-4", 5) == [2, 3, 4] and K._nomor_dari("0,9,2", 5) == [2]


def test_kriteria_berubah_membatalkan_keputusan_otomatis_saja(tmp_path):
    from nrw import keputusan
    p = proyek(tmp_path, REK)
    c = ctx(p)
    f = p / "01_SCOPE" / K.KRITERIA_JSON
    f.write_text(json.dumps({"dibuat": "2026-01-01 00:00:00", **kr()}), encoding="utf-8")
    S.jalankan_aturan(c, p)
    S.catat(c, p, S._entri("RA", "Y", "manual"))
    assert not keputusan.basi(p, S._sidik(p), "")
    f.write_text(json.dumps({"dibuat": "2026-02-01 00:00:00", **kr(wajib=["sumber"])}), encoding="utf-8")
    assert set(keputusan.basi(p, S._sidik(p), "2026-02-01 00:00:00")) == {"RB", "RC", "RD", "RF"}
    assert S._tawarkan_nilai_ulang(ctx(p, ["1"]), p)
    assert set(keputusan.terbaru(p)) == {"RA"}                                        # keputusan manual tetap, log tidak dihapus
    assert len(keputusan.baca_log(p)) == 6
