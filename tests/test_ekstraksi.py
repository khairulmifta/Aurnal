# -*- coding: utf-8 -*-
"""Uji ekstraksi F26b: angka, mode B/C (1 per 1 & batch)/D, deteksi prompt di clipboard, tabel, DOCX."""
import csv, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nrw import ekstraksi as E, rob, docx_ringkas

WB = Path(__file__).resolve().parent.parent
TEKS1 = ("Results. Group A showed 46,7 % improvement versus 59,0 % in controls (p <0,01), Table 2. Sample size was 30 cells.")
TEKS2 = ("Results. Treated cells reached 88,8 % viability at day 7, Figure 3.")

KUT1 = "Group A showed 46,7 % improvement versus 59,0 % in controls (p <0,01)"
KUT2 = "Treated cells reached 88,8 % viability at day 7"

LENGKAP = {"MODEL_STUDI": "in vitro", "SAMPEL_N": "sel (30)", "INTERVENSI": "A", "DOSIS_DURASI": "7 hari", "PEMBANDING": "kontrol", "HASIL_DESKRIPTIF": "naik"}

class CtxUji:
    def __init__(self, jawab):
        self.jawab = list(jawab); self.keluaran = []
    def ask(self, pesan):
        self.keluaran.append("? " + pesan)
        if not self.jawab:
            raise AssertionError("input habis: " + pesan)
        return self.jawab.pop(0)
    def say(self, m=""):
        self.keluaran.append(m)

def siapkan(p: Path):
    (p / "02_LITERATURE_MAP").mkdir(parents=True)
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY").mkdir(parents=True)
    (p / "05_OUTLINE").mkdir(parents=True)
    rows = [{"record_id": "R0000001", "title": "Exosome effect on pulp cells", "abstract": "", "authors": "Smith J", "year": "2020", "doi": ""},
            {"record_id": "R0000002", "title": "Viability of treated cells", "abstract": "", "authors": "Lee K", "year": "2021", "doi": ""}]
    with (p / "02_LITERATURE_MAP" / "CANDIDATES_MASTER.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    log = [{"record_id": r["record_id"], "keputusan": "Y", "tahap": "uji", "alasan": "", "kutipan": "", "model": "", "prompt_hash": "", "waktu": "2026-12-25 00:00:00"} for r in rows]
    (p / "02_LITERATURE_MAP" / "SCREENING_LOG.jsonl").write_text("\n".join(json.dumps(x) for x in log) + "\n", encoding="utf-8")
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Smith_2020_R0000001.txt").write_text(TEKS1, encoding="utf-8")
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Lee_2021_R0000002.txt").write_text(TEKS2, encoding="utf-8")
    return p

def baca_tabel(p):
    with (p / E.TABEL).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        rows = list(r)
        return rows, r.fieldnames

def test_cek_angka_dan_status_kanonik():
    assert E.ada_di_teks("46,7", TEKS1) and E.ada_di_teks("46.7", TEKS1)
    assert not E.ada_di_teks("99,9", TEKS1)
    status, catatan = E.verifikasi({"NILAI_SAMPEL": "99,9", "LOKASI_SUMBER": "hal. 2"}, TEKS1)
    assert status == E.ST_CEK and "99,9" in catatan
    status, _ = E.verifikasi({"NILAI_SAMPEL": "46,7", "NILAI_PEMBANDING": "59,0", "LOKASI_SUMBER": "Table 2", "KUTIPAN": KUT1}, TEKS1)
    assert status == "verified"
    status, catatan = E.verifikasi({"NILAI_SAMPEL": "46,7", "LOKASI_SUMBER": "Table 2", "KUTIPAN": "Sample size was 30 cells"}, TEKS1)
    assert status == E.ST_CEK and "tidak ada di kutipannya" in catatan      # angka benar, tetapi dipasangkan dengan kalimat lain

def test_b_ollama_dan_header_tabel():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        balasan = json.dumps({"baris": [
            {**LENGKAP, "PARAMETER": "Peningkatan", "SATUAN": "%", "NILAI_SAMPEL": "46,7", "NILAI_PEMBANDING": "59,0", "P_VALUE": "<0,01", "LOKASI_SUMBER": "Results, Table 2", "KUTIPAN": KUT1},
            {"PARAMETER": "Karakteristik", "NILAI_SAMPEL": "77,7", "LOKASI_SUMBER": "Results"}]})
        E.rob.daftar_model = lambda: ["qwen2.5:3b"]
        E.rob.panggil_ollama = lambda m, pr, sy: balasan
        E.jalankan(CtxUji(["1", "1"]), p, WB)   # mode B, model 1
        rows, header = baca_tabel(p)
        assert header == E.KOLOM, header
        assert rows[0]["STATUS_VERIFIKASI"] == "verified" and rows[0]["STUDY_ID"] == "S001"
        assert rows[1]["STATUS_VERIFIKASI"] == E.ST_CEK and "77,7" in rows[1]["CATATAN_TABEL"]
        assert rows[0]["PENULIS_TAHUN"] == "Smith J (2020)"

def _isi_saat_dibuka(teks):
    def f(*berkas):
        for b in berkas:
            if b.name.startswith("JAWABAN_"):
                b.write_text(teks, encoding="utf-8")
    return f


def test_c_batch_file_tanpa_clipboard():
    """Mode C = file batch seperti RoB: prompt dan jawaban di AI_OUTBOX, program membaca file jawaban sendiri."""
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        out = p / "AI_OUTBOX"
        out.mkdir(parents=True, exist_ok=True)
        jawaban = json.dumps({
            "R0000001": {"baris": [{**LENGKAP, "PARAMETER": "Peningkatan", "NILAI_SAMPEL": "46,7", "P_VALUE": "<0,01", "LOKASI_SUMBER": "Table 2", "KUTIPAN": KUT1}]},
            "R0000002": {"baris": [{**LENGKAP, "SAMPEL_N": "sel (NR)", "PARAMETER": "Viabilitas", "NILAI_SAMPEL": "88,8", "LOKASI_SUMBER": "Figure 3", "KUTIPAN": KUT2}]}}, ensure_ascii=False)
        asli = rob.buka_berkas_kerja
        rob.buka_berkas_kerja = _isi_saat_dibuka("```json\n" + jawaban + "\n```")
        try:
            E.jalankan(CtxUji(["2", "1"]), p, WB, clip_fn=lambda: (_ for _ in ()).throw(AssertionError("clipboard tidak boleh dibaca")))
        finally:
            rob.buka_berkas_kerja = asli
        rows, _ = baca_tabel(p)
        assert len(rows) == 2 and all(r["STATUS_VERIFIKASI"] == "verified" for r in rows)
        assert {r["STUDY_ID"] for r in rows} == {"S001", "S002"}
        assert (out / "PROMPT_EKSTRAKSI_BATCH_01.md").exists()
        assert "```json" in (out / "PROMPT_EKSTRAKSI_BATCH_01.md").read_text(encoding="utf-8")

def test_jawaban_hasil_skrip_dan_nilai_p_terlewat_ditolak():
    baris = {**LENGKAP, "PARAMETER": "x", "NILAI_SAMPEL": "46,7", "KUTIPAN": KUT1}
    masalah = E.periksa_isi([baris], TEKS1, {"judul": "Exosome effect"})
    assert any("Nilai p" in m for m in masalah)
    assert not E.periksa_isi([{**baris, "P_VALUE": "<0,01"}], TEKS1, {"judul": "Exosome effect"})
    assert not E.periksa_isi([baris], TEKS1, {"judul": "Exosome effect"}, dilewati=[{"kode": "P1", "alasan": "uji lain"}])
    malas = [{**baris, "P_VALUE": "<0,01", "INTERVENSI": "Exosome effect on pulp cells"}] * 3
    assert any("judul artikel" in m for m in E.periksa_isi(malas, TEKS1, {"judul": "Exosome effect on pulp cells"}))
    assert E.periksa_isi([], "x" * 5000, {}) and not E.periksa_isi([], "x" * 5000, {}, kosong="artikel review")


def test_batch_kurang_satu_studi_dilaporkan():
    bagian = [("R0000001", {"penulis_tahun": "A", "judul": ""}, TEKS1), ("R0000002", {"penulis_tahun": "B", "judul": ""}, TEKS2)]
    hasil, hilang = E.parse_batch(json.dumps({"R0000001": {"baris": []}}), bagian)
    assert "R0000001" in hasil and hilang == ["R0000002"]

def test_bagi_batch_memecah_saat_melebihi_batas():
    panjang = "x" * 70000
    item = [("R1", {}, panjang), ("R2", {}, panjang), ("R3", {}, "pendek")]
    bagian = E.bagi_batch(item)
    assert len(bagian) >= 2 and sum(len(b) for b in bagian) == 3

def test_d_manual_angka_tidak_ada():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        # R1: satu hasil (PARAMETER, SATUAN, NILAI_SAMPEL=77,7 tidak ada di teks, ...), selesai; R2: lewati satu
        jawab = ["3", "", "", "", "", "", "Peningkatan", "%", "77,7", "", "", "", "", "", "Table 2", "2",
                 "", "", "", "", "", "", "", "", "", "", "", "", "", "", "2"]
        E.jalankan(CtxUji(jawab), p, WB)
        rows, _ = baca_tabel(p)
        assert len(rows) == 1 and rows[0]["STATUS_VERIFIKASI"] == E.ST_CEK and "77,7" in rows[0]["CATATAN_TABEL"]

def test_docx_ringkas_valid():
    with tempfile.TemporaryDirectory() as t:
        out = docx_ringkas.tulis_docx(Path(t) / "uji.docx", "Judul", ["a", "b"], [["1", "<&>"], ["2", "3"]], "catatan")
        assert out.exists() and docx_ringkas.periksa(out) == []

def test_tabel_otomatis_lolos_validator_dan_kosong_ditandai():
    from nrw import tables
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        E.simpan(p, "R0000001", {"penulis_tahun": "A (2020)"}, [
            {"PARAMETER": "Stres", "P_VALUE": "p< 0.01", "SIGNIFIKANSI": "Yes", "RESULT_TYPE": "Biomechanical", "LOKASI_SUMBER": "Tabel 2", "STATUS_VERIFIKASI": "verified"},
            {**LENGKAP, "PARAMETER": "ALP", "NILAI_SAMPEL": "46,7", "NILAI_PEMBANDING": "59,0", "SATUAN": "%", "LOKASI_SUMBER": "Tabel 2", "STATUS_VERIFIKASI": "verified"}], "uji")
        E.bangun_tabel(p)
        rows, _ = baca_tabel(p)
        m = tables.load_matrix(p / E.TABEL)
        tables.validate(m)
    assert m.errors == []
    assert rows[0]["RESULT_TYPE"] == "descriptive" and rows[0]["SIGNIFIKANSI"] == "signifikan" and rows[0]["P_VALUE"] == "<0.01"
    assert rows[0]["PEMBANDING"] == "NR" and rows[0]["STATUS_VERIFIKASI"] == E.ST_CEK and "NR otomatis" in rows[0]["CATATAN_TABEL"]
    assert rows[1]["RESULT_TYPE"] == "numeric" and rows[1]["STATUS_VERIFIKASI"] == "verified"


def test_angka_potongan_dan_beda_spasi():
    assert not E.ada_di_teks("12", "kadar 12,5 ng dan 120 ng")
    assert E.ada_di_teks("p<0,05", "berbeda nyata (P < 0.05)")
    assert not E.ada_di_teks("p<0,05", "berbeda nyata (P < 0.051)")


def test_status_lama_dibakukan_di_tabel():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        E.simpan(p, "R0000001", {"penulis_tahun": "A (2020)"}, [{**LENGKAP, "PARAMETER": "x", "STATUS_VERIFIKASI": "terverifikasi"}, {**LENGKAP, "PARAMETER": "y", "STATUS_VERIFIKASI": "perlu cek"}], "uji")
        r = E.bangun_tabel(p)
        E.simpan(p, "R0000001", {"penulis_tahun": "A (2020)"}, [], "uji")
        assert len(list((p / E.FOLDER / "cadangan").glob("*.json"))) == 1
    assert (r["verified"], r["needs_check"]) == (1, 1)


if __name__ == "__main__":
    for nama, f in list(globals().items()):
        if nama.startswith("test_"):
            f(); print("LULUS", nama)
