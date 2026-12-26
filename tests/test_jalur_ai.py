"""Tiga cara kerja AI: isi paket, pembacaan jawaban dalam berbagai bentuk, umpan balik, dan melanjutkan sesi."""
import json
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import editor, jalur_ai as J, rob  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class Ctx:
    def __init__(self, jawab=()):
        self.keluaran, self.jawab, self.dry_run = [], list(jawab), False

    def say(self, m=""): self.keluaran.append(m)
    def ask(self, m=""): return self.jawab.pop(0) if self.jawab else ""


def _sesi(p, jawab=()):
    return rob.Sesi(Ctx(jawab), p, ROOT)


def _tugas(simpan, n=2, jenis=("RISIKO", "EKSTRAKSI")):
    def baca(obj):
        return (obj, [], []) if obj.get("baris") else (None, ["baris kosong"], [])
    return [J.Tugas(f"{j}_R000000{i}", j.title(), f"Studi {i}", [(j, f"## Format {j}")], {f"STUDI_R000000{i}.md": f"isi {i}"}, baca,
                    lambda o, k=f"{j}_R000000{i}": simpan.__setitem__(k, o)) for i in range(1, n + 1) for j in jenis]


ISI = {"baris": [{"PARAMETER": "x"}]}


def test_isi_tugas_lengkap_dan_arahan_tidak_berulang():
    t = J.isi_tugas(_tugas({}), J.FOLDER)
    assert t.count("## Format RISIKO") == 1 and t.count("`JAWABAN_RISIKO_R0000002.json`") == 1
    assert "UMPAN_BALIK.md" in t and "UMPAN_BALIK.md" not in J.isi_tugas(_tugas({}), J.PAKET)


def test_paket_dibagi_menurut_batas_lampiran_dan_tugas_satu_studi_tidak_terpisah():
    grup = J._bagi(_tugas({}, 20), J.MAKS_LAMPIRAN - 1)
    assert [len(J._bahan(g)) for g in grup] == [9, 9, 2] and all(len(g) == 2 * len(J._bahan(g)) for g in grup)


@pytest.mark.parametrize("nama,obj,harap", [
    ("JAWABAN_RISIKO_R0000001.json", ISI, {"RISIKO_R0000001"}),
    ("JAWABAN_RISIKO_R0000001 (1).json", ISI, {"RISIKO_R0000001"}),
    ("hasil.json", {"tag": "EKSTRAKSI_R0000002", **ISI}, {"EKSTRAKSI_R0000002"}),
    ("semua.txt", {"RISIKO_R0000001": ISI, "JAWABAN_EKSTRAKSI_R0000001.json": ISI}, {"RISIKO_R0000001", "EKSTRAKSI_R0000001"}),
    ("semua.txt", {"R0000001": ISI, "R0000002": {"domain": []}}, {"EKSTRAKSI_R0000001", "RISIKO_R0000002"}),
    ("lain.json", ISI, set()),
])
def test_cocokkan_berbagai_bentuk(nama, obj, harap):
    assert set(J.cocokkan(obj, nama, _tugas({}))) == harap


def test_objek_json_beberapa_blok_terpisah():
    raw = 'Studi satu:\n```json\n{"tag": "A", "x": 1}\n```\nStudi dua:\n```json\n{"tag": "B", "x": {"y": "}"}}\n```'
    assert [o["tag"] for o in J.objek_json(raw)[0]] == ["A", "B"]


def test_paket_membaca_zip_dari_unduhan_dan_mengabaikan_berkas_lama(tmp_path, monkeypatch):
    p, unduhan, simpan = tmp_path / "p", tmp_path / "Unduhan", {}
    unduhan.mkdir(); p.mkdir()
    (unduhan / "JAWABAN_RISIKO_R0000001.json").write_text(json.dumps({"baris": ["LAMA"]}), encoding="utf-8")      # dari sesi lama
    (unduhan / "faktur.json").write_text(json.dumps({"tag": "RISIKO_R0000001", "baris": ["bukan"]}), encoding="utf-8")

    def ai(kirim):
        assert [f.name for f in kirim] == ["TUGAS.md", "STUDI_R0000001.md", "STUDI_R0000002.md"] and all(f.exists() for f in kirim)
        with zipfile.ZipFile(unduhan / "JAWABAN.zip", "w") as z:
            for t in _tugas({}):
                z.writestr(f"keluaran/{t.berkas}", json.dumps({"tag": t.tag, **ISI}))
        return True
    monkeypatch.setattr(editor, "salin_berkas", ai)
    r = J.kerjakan(_sesi(p), _tugas(simpan), J.PAKET, unduhan=unduhan, jeda=0.01, batas_s=5)
    assert len(r["selesai"]) == 4 and not r["sisa"] and simpan["RISIKO_R0000001"]["baris"] == [{"PARAMETER": "x"}]


def test_folder_agen_memperbaiki_lewat_umpan_balik(tmp_path, monkeypatch):
    simpan, jejak = {}, []
    akar = tmp_path / J.KERJA

    def agen(perintah):
        assert str(akar) in perintah

        def kerja():
            tugas = _tugas({}, 1)
            (akar / "JAWABAN" / tugas[0].berkas).write_text('{"tag": "RISIKO_R0000001", "baris": []}', encoding="utf-8")         # salah
            (akar / "JAWABAN" / tugas[1].berkas).write_text(json.dumps({"tag": tugas[1].tag, **ISI}), encoding="utf-8")
            for _ in range(300):
                ub = (akar / "UMPAN_BALIK.md").read_text(encoding="utf-8")
                if "Perlu diperbaiki" in ub:
                    jejak.append(ub)
                    break
                time.sleep(0.01)
            (akar / "JAWABAN" / tugas[0].berkas).write_text(json.dumps({"tag": tugas[0].tag, **ISI}), encoding="utf-8")
        threading.Thread(target=kerja, daemon=True).start()
        return True
    monkeypatch.setattr(editor, "salin_teks", agen)
    r = J.kerjakan(_sesi(tmp_path), _tugas(simpan, 1), J.FOLDER, jeda=0.02, batas_s=8)
    assert not r["sisa"] and "baris kosong" in jejak[0] and "SEMUA SELESAI" in (akar / "UMPAN_BALIK.md").read_text(encoding="utf-8")


def test_sesi_terhenti_bisa_dilanjutkan_atau_diarsipkan(tmp_path, monkeypatch):
    monkeypatch.setattr(editor, "salin_teks", lambda t: True)
    J.kerjakan(_sesi(tmp_path), _tugas({}, 1), J.FOLDER, jeda=0.01, batas_s=0.05)            # AI belum menjawab, program ditutup
    for t in _tugas({}, 1):
        (tmp_path / J.KERJA / "JAWABAN" / t.berkas).write_text(json.dumps({"tag": t.tag, **ISI}), encoding="utf-8")   # AI selesai belakangan
    simpan = {}
    r = J.kerjakan(_sesi(tmp_path, ["1"]), _tugas(simpan, 1), J.FOLDER, jeda=0.01, batas_s=5)
    assert not r["sisa"] and len(simpan) == 2
    J.kerjakan(_sesi(tmp_path), _tugas({}, 1), J.FOLDER, jeda=0.01, batas_s=0.05)            # sesi selesai: mulai baru tanpa bertanya
    assert len(list((tmp_path / J.KERJA / "arsip").rglob("JAWABAN_*.json"))) == 2 and not list((tmp_path / J.KERJA / "JAWABAN").iterdir())


def test_pilihan_terakhir_diingat(tmp_path):
    assert J.pilih(_sesi(tmp_path, ["9", "3"])) == J.FOLDER
    assert J.pilih(_sesi(tmp_path, [""])) == J.FOLDER


def test_satu_per_satu_tidak_membuka_prompt_bila_sudah_tersalin(tmp_path, monkeypatch):
    dibuka = []

    def buka(*b):
        dibuka.extend(x.name for x in b)
        b[-1].write_text('{"a": 1}', encoding="utf-8")
    monkeypatch.setattr(rob, "buka_berkas_kerja", buka)
    for tersalin, harap in ((True, ["JAWABAN_TEMA.txt"]), (False, ["PROMPT_TEMA.md", "JAWABAN_TEMA.txt"])):
        dibuka.clear()
        monkeypatch.setattr(rob, "salin_prompt_ke_clipboard", lambda f, t=tersalin: t)
        J.putaran_satu(_sesi(tmp_path), "TEMA", "isi", lambda raw: ({"a": 1}, [], True, []), "tema", jeda=0.01)
        assert dibuka == harap


def test_skor_nol_adalah_jawaban():
    d = {"alat": "SANRA", "domain": [{"domain_no": 3, "penilaian_domain": 0, "pertanyaan": [{"no": 3, "jawaban": 0, "sumber": "C_online_batch"}]}]}
    assert "3" not in rob.pertanyaan_kurang(rob.rapikan_studi(d))


def test_sampel_dalam_kurung_dan_daftar_angka():
    from nrw import ekstraksi as E
    teks = "Mice were divided (n = 6 per group). The corpus had N = 13,327 records. Isolates 3924 and 8604 differed."
    assert E.nilai_ada("SAMPEL_N", "mice with periodontitis (6 per group)", teks) and E.nilai_ada("SAMPEL_N", "publikasi (13,327)", teks)
    assert not E.nilai_ada("SAMPEL_N", "mice (8 per group)", teks)
    assert E.nilai_ada("NILAI_SAMPEL", "dpsc-3924, dpsc-8604", teks) and not E.nilai_ada("NILAI_SAMPEL", "dpsc-3924, dpsc-9999", teks)
    assert E.baku_f26b({"NILAI_SAMPEL": "dpsc-3924"})["RESULT_TYPE"] == "descriptive" and E.baku_f26b({"NILAI_SAMPEL": "<0,5"})["RESULT_TYPE"] == "numeric"


def test_csv_terkunci_excel_ditulis_dengan_nama_lain(tmp_path, monkeypatch):
    asli = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError()) if self.name == "x.csv" else asli(self, *a, **k))
    assert rob.tulis_csv(tmp_path / "x.csv", ["a"], [{"a": 1}]).name == "x_BARU.csv"
