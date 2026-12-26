# -*- coding: utf-8 -*-
"""Uji alur penilaian risiko bias lewat CMD (input disimulasikan)."""
import csv, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nrw import rob

WB = Path(__file__).resolve().parent.parent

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
    rows = [
        {"record_id": "R0000001", "title": "A randomized controlled trial of exosomes", "abstract": "Participants were randomly assigned to two groups.", "authors": "Smith J", "year": "2020", "doi": ""},
        {"record_id": "R0000002", "title": "Mice and in vitro cultured cells study", "abstract": "We used mice and cell culture.", "authors": "Lee K", "year": "2021", "doi": ""},
        {"record_id": "R0000003", "title": "Review of pulp stem cells", "abstract": "A systematic review of studies.", "authors": "Park S", "year": "2022", "doi": ""},
    ]
    with (p / "02_LITERATURE_MAP" / "CANDIDATES_MASTER.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    log = [{"record_id": r["record_id"], "keputusan": "Y", "tahap": "uji", "alasan": "", "kutipan": "", "model": "", "prompt_hash": "", "waktu": "2026-12-25 00:00:00"} for r in rows]
    (p / "02_LITERATURE_MAP" / "SCREENING_LOG.jsonl").write_text("\n".join(json.dumps(x) for x in log) + "\n", encoding="utf-8")
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Smith_2020_R0000001.txt").write_text(
        "Methods. We recruited adults. Participants were randomly assigned to two groups by computer generation. "
        "Allocation sequence was concealed using sealed envelopes. Outcome assessors were blinded to group.", encoding="utf-8")
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Lee_2021_R0000002.txt").write_text("Mice were treated. Cells were cultured.", encoding="utf-8")
    (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Park_2022_R0000003.txt").write_text("Review text only.", encoding="utf-8")
    # R2 dan R3 sudah punya desain (dipilih sebelumnya), agar test tidak bergantung pada urutan prompt desain
    (p / rob.KERJA).mkdir(parents=True)
    (p / rob.KERJA / "R0000002.json").write_text(json.dumps({"record_id": "R0000002", "desain": "hewan", "alat": "SYRCLE RoB", "domain": []}), encoding="utf-8")
    (p / rob.KERJA / "R0000003.json").write_text(json.dumps({"record_id": "R0000003", "desain": "review sistematik", "alat": "AMSTAR 2", "domain": []}), encoding="utf-8")
    return p

def baca_json(p, rid):
    return json.loads((p / rob.KERJA / f"{rid}.json").read_text(encoding="utf-8"))

def d_per(d):
    return [q for dom in d["domain"] for q in dom["pertanyaan"]]

def test_alur_a_batch_dan_keluar():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        # studi: semua Y (1); mode: satu per satu (1); lanjutan R1: A (1); R2: A (1); R3: A (1)
        ctx = CtxUji(["1", "1", "1", "1", "1", "0"])
        rob.jalankan(ctx, p, WB)
        d1 = baca_json(p, "R0000001")
        assert d1["desain"] == "RCT" and d1["alat"] == "RoB 2", d1
        q = {x["no"]: x for x in d_per(d1)}
        assert q["1.1"]["jawaban"] == "PERIKSA" and q["1.1"]["kutipan"]
        assert q["1.1"]["kutipan_terverifikasi"] == "ya"
        assert baca_json(p, "R0000002")["alat"] == "SYRCLE RoB"
        long = (p / rob.KERJA / "RISIKO_BIAS_LONG.csv").read_text(encoding="utf-8-sig")
        assert "pertanyaan_no" in long and "PERIKSA" in long and "judul" in long.split("\n")[0]

def test_batch_a_saja_tanpa_pertanyaan_lanjutan():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        ctx = CtxUji(["1", "2"])   # semua Y; mode batch A
        rob.jalankan(ctx, p, WB)
        assert baca_json(p, "R0000001")["domain"][0]["pertanyaan"][0]["sumber"] == "A_program"

def test_manual_d_ragu_dan_resume():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        jawab = ["1", "1", "4"]                       # semua Y, satu per satu, R1 -> D
        for _ in range(21):
            jawab += ["1", "Dengan kutipan"]          # 21 pertanyaan RoB 2 (5 domain): Y + kutipan palsu
        jawab += ["2"] * 5                             # penilaian lima domain: Some concerns
        jawab += ["0"]                                 # keluar sebelum R2
        ctx = CtxUji(jawab)
        rob.jalankan(ctx, p, WB)
        d = baca_json(p, "R0000001")
        assert len(d_per(d)) == 21
        assert all(x["kutipan_terverifikasi"] == "tidak" for x in d_per(d))
        ringkas = (p / rob.KERJA / "RISIKO_BIAS_RINGKAS.csv").read_text(encoding="utf-8-sig")
        baris = {x["record_id"]: x for x in csv.DictReader(ringkas.splitlines())}
        assert baris["R0000001"]["status"] == "selesai", baris["R0000001"]
        assert baris["R0000001"]["pertanyaan_final"] == "21" and baris["R0000001"]["pertanyaan_total"] == "21"
        assert baris["R0000002"]["status"] in ("belum dinilai", "desain belum pasti", "sebagian")
        # ulang: R1 sudah lengkap, tidak ditanya lagi
        ctx2 = CtxUji(["1", "1", "0"])
        rob.jalankan(ctx2, p, WB)
        assert not any("1.1  Proses" in x or "Jawaban:" in x for x in ctx2.keluaran[:6])

def test_ragu_tersimpan():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        # pertanyaan 1.1 pada RoB 2: pilihan 1-5 = Y/PY/PN/N/NI, 6 = Ragu-ragu, 7 = Lewati
        jawab = ["1", "1", "4", "6", "", "1", "x"]
        for _ in range(8):
            jawab += ["1", "x"]
        jawab += ["2", "2", "0"]
        ctx = CtxUji(jawab)
        rob.jalankan(ctx, p, WB)
        d = baca_json(p, "R0000001")
        assert d["domain"][0]["pertanyaan"][0]["jawaban"] == "RAGU", d["domain"][0]["pertanyaan"][0]

def test_c_dengan_clipboard_palsu():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        jawaban_ai = json.dumps({"domain": [{"domain_no": 1, "nama": "Randomisasi", "pertanyaan": [
            {"no": "1.1", "jawaban": "Y", "kutipan": "Participants were randomly assigned to two groups by computer generation.", "catatan": ""},
            {"no": "1.2", "jawaban": "Y", "kutipan": "kalimat yang tidak ada di teks sama sekali sama sekali", "catatan": ""}],
            "penilaian_domain": "Low"}]}, ensure_ascii=False)
        ctx = CtxUji(["1", "1", "3", "1", "5", "5"])   # semua Y; mode satu; R1 -> C, simpan clipboard; R2 & R3 lewati
        rob.jalankan(ctx, p, WB, clip_fn=lambda: jawaban_ai)
        d = baca_json(p, "R0000001")
        q = {x["no"]: x for x in d_per(d)}
        assert q["1.1"]["kutipan_terverifikasi"] == "ya" and q["1.2"]["kutipan_terverifikasi"] == "tidak"
        assert any((p / "AI_OUTBOX").glob("PROMPT_R0000001_*"))

def test_b_dengan_ollama_palsu():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        balasan = json.dumps({"domain": [{"domain_no": 1, "nama": "Randomisasi", "pertanyaan": [
            {"no": "1.1", "jawaban": "Y", "kutipan": "Participants were randomly assigned to two groups.", "catatan": ""}],
            "penilaian_domain": "Low"}]}, ensure_ascii=False)
        rob.daftar_model = lambda: ["qwen2.5:3b"]
        rob.panggil_ollama = lambda m, pr, sy: balasan
        ctx = CtxUji(["1", "1", "2", "1", "1", "1", "0"])  # semua Y; satu per satu; R1 -> B (model 1); R2,R3 A
        rob.jalankan(ctx, p, WB)
        d = baca_json(p, "R0000001")
        assert d["domain"][0]["pertanyaan"][0]["sumber"] == "B_ollama:qwen2.5:3b"
        assert d["domain"][0]["pertanyaan"][0]["kutipan_terverifikasi"] == "ya"

def test_keluar_kapan_saja():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        ctx = CtxUji(["0"])
        rob.jalankan(ctx, p, WB)
        assert any("Keluar" in x for x in ctx.keluaran)

def test_ringkas_ada_setelah_batch_a():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        rob.jalankan(CtxUji(["1", "2"]), p, WB)
        f = p / rob.KERJA / "RISIKO_BIAS_RINGKAS.csv"
        assert f.exists()
        baris = {x["record_id"]: x for x in csv.DictReader(f.read_text(encoding="utf-8-sig").splitlines())}
        assert baris["R0000001"]["status"] == "belum dinilai" and baris["R0000001"]["pertanyaan_final"] == "0", baris["R0000001"]

def test_a_ulang_tidak_menimpa_jawaban_final():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        # R1 sudah dinilai manual (D) sebelumnya
        rob.simpan_studi(p, "R0000001", {"record_id": "R0000001", "desain": "RCT", "alat": "RoB 2", "domain": [
            {"domain_no": 1, "nama": "Randomisasi", "pertanyaan": [{"no": "1.1", "teks": "x", "jawaban": "PN", "kutipan": "", "sumber": "D_manual"}], "penilaian_domain": "High", "sumber": "D_manual"}]})
        rob.jalankan(CtxUji(["1", "2"]), p, WB)        # semua Y; belum lengkap, jadi tidak dianggap selesai; batch A
        d = baca_json(p, "R0000001")
        q = {x["no"]: x for x in d_per(d)}
        assert q["1.1"]["jawaban"] == "PN" and q["1.1"]["sumber"] == "D_manual", q["1.1"]
        assert d["domain"][0]["penilaian_domain"] == "High"

def _penuh(alat, jawaban="PN"):
    dom = {}
    for q in rob.muat_katalog(WB)[alat]["pertanyaan"]:
        d = dom.setdefault(q["domain_no"], {"domain_no": int(q["domain_no"]), "nama": q["domain"], "pertanyaan": [], "penilaian_domain": "High"})
        d["pertanyaan"].append({"no": q["no"], "teks": "x", "jawaban": jawaban, "kutipan": "", "catatan": f"alasan {q['no']}", "sumber": "D_manual"})
    return list(dom.values())


def test_lanjutkan_sisa_atau_nilai_ulang():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        rob.simpan_studi(p, "R0000001", {"record_id": "R0000001", "desain": "RCT", "alat": "RoB 2", "domain": _penuh("RoB 2")})
        assert rob._sudah_dinilai(p, "R0000001") and not rob._sudah_dinilai(p, "R0000002")
        rob.jalankan(CtxUji(["1", "1", "2"]), p, WB)   # semua Y; lanjutkan yang tersisa; batch A
        assert all(q["sumber"] == "D_manual" for q in d_per(baca_json(p, "R0000001"))) and not (p / rob.KERJA / "cadangan").exists()
        rob.jalankan(CtxUji(["1", "2", "2"]), p, WB)   # semua Y; nilai ulang semuanya; batch A
        cad = list((p / rob.KERJA / "cadangan").glob("R0000001_*.json"))
        assert len(cad) == 1 and "PN" in cad[0].read_text(encoding="utf-8")
        assert not any(q["sumber"] == "D_manual" for q in d_per(baca_json(p, "R0000001")))


def test_menu_tabel_gambar_dan_lampiran():
    from nrw import docx_ringkas
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        rob.simpan_studi(p, "R0000001", {"record_id": "R0000001", "studi": "Smith J (2020)", "desain": "RCT", "alat": "RoB 2", "domain": _penuh("RoB 2"), "penilaian_keseluruhan": "High"})
        ctx = CtxUji(["3", "4", "5", "0"])                    # lihat hasil, tabel dan gambar, lampiran, keluar
        rob.menu(ctx, p, WB)
        for f in ("TABEL_RISIKO_BIAS.docx", "LAMPIRAN_RISIKO_BIAS.docx"):
            assert docx_ringkas.periksa(p / rob.KERJA / f) == []
        assert (p / rob.KERJA / "GAMBAR" / "RISIKO_BIAS_ROB_2.png").exists()
        assert any("RINGKASAN RISIKO BIAS" in x for x in ctx.keluaran)


def test_jawaban_seragam_dan_kembar_ditolak():
    kat = rob.muat_katalog(WB)
    item = lambda rid: {"rid": rid, "studi": rid, "judul": "x", "desain": "RCT", "alat": "RoB 2", "teks": "teks"}
    def jwb(catatan): return {"domain": [{**d, "pertanyaan": [{**q, "jawaban": "NI", "catatan": catatan(q["no"])} for q in d["pertanyaan"]]} for d in _penuh("RoB 2")], "penilaian_keseluruhan": "High"}
    raw = json.dumps({"R0000001": jwb(lambda n: "tidak ada informasi"), "R0000002": jwb(lambda n: "tidak ada informasi")})
    hasil, masalah, lengkap, _ = rob._parse_fn_rob([item("R0000001"), item("R0000002")], kat)(raw)
    assert not lengkap and not hasil and len(masalah) >= 2, masalah


def test_desain_diputuskan_sekaligus(monkeypatch):
    from nrw import jalur_ai
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        bahan = {"R0000001": "Participants were randomly assigned"}
        ok, masalah, _ = rob.periksa_desain({"desain": [{"id": "R0000001", "desain": "RCT", "kutipan": "were randomly assigned", "layak": "ya"}]}, bahan)
        assert ok["R0000001"]["desain"] == "RCT" and not masalah
        ok, masalah, _ = rob.periksa_desain({"desain": [{"id": "R0000001", "desain": "RCT", "kutipan": "kalimat karangan"}]}, bahan)
        assert not ok and "kutipan" in masalah[0]
        monkeypatch.setattr(jalur_ai, "kirim", lambda s, tugas, label: [x.simpan({"R0000001": {"desain": "RCT", "alasan": "acak", "kutipan": "", "layak": "tidak", "alasan_layak": "bukan topik"}}) for x in tugas])
        s = rob.Sesi(CtxUji(["", "1"]), p, WB)                 # setujui semua, lalu keluarkan nomor 1
        s.ctx.dry_run = False
        s.ctx.log = lambda *a, **k: None
        rob.desain_online(s, ["R0000001"])
        assert baca_json(p, "R0000001")["alat"] == "RoB 2"
        assert rob.muat_log_terbaru(p)["R0000001"]["keputusan"] == "T"


def test_judul_tidak_terpotong():
    lines = rob.wrap("A very long title " * 12, indent="  ")
    assert "".join(l.strip() for l in lines).replace(" ", "").count("A") == 12

if __name__ == "__main__":
    for nama, f in list(globals().items()):
        if nama.startswith("test_"):
            f(); print("LULUS", nama)


def test_c_clipboard_struktur_salah_tidak_crash():
    """Jawaban AI dengan 'domain' berupa teks (bukan objek) harus ditolak dengan pesan, tidak TypeError."""
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        rusak = json.dumps({"domain": ["Randomisasi", "Pengaburan"]}, ensure_ascii=False)
        baik = json.dumps({"domain": [{"domain_no": 1, "nama": "Randomisasi", "pertanyaan": [
            {"no": "1.1", "jawaban": "Y", "kutipan": "Participants were randomly assigned to two groups by computer generation.", "catatan": ""}],
            "penilaian_domain": "Low"}]}, ensure_ascii=False)
        urutan = iter([rusak, baik])
        ctx = CtxUji(["1", "1", "3", "1", "1", "5", "5"])
        rob.jalankan(ctx, p, WB, clip_fn=lambda: next(urutan))
        assert not any("TypeError" in x for x in ctx.keluaran)
        assert any("bukan objek" in x for x in ctx.keluaran)
        assert (p / rob.KERJA / "raw" / "R0000001_C_GAGAL.txt").exists()
        d = baca_json(p, "R0000001")
        assert d["domain"][0]["pertanyaan"][0]["kutipan_terverifikasi"] == "ya"


def test_ekstrak_json_toleran_pagar_dan_koma():
    teks = "Berikut hasilnya:\n```json\n{\"domain\": [{\"domain_no\": 1, \"pertanyaan\": [{\"no\": \"1.1\", \"kutipan\": \"baris\npecah\",},],},]}\n```"
    d = rob.ekstrak_json(teks)
    assert d is not None and d["domain"][0]["pertanyaan"][0]["no"] == "1.1"


def _jawaban_satu(rid_meta_teks=None):
    return json.dumps({"domain": [{"domain_no": 1, "nama": "Randomisasi", "pertanyaan": [
        {"no": "1.1", "jawaban": "Y", "kutipan": "Participants were randomly assigned to two groups by computer generation.", "catatan": ""}],
        "penilaian_domain": "Low"}]}, ensure_ascii=False)


def _isi_saat_dibuka(teks):
    """Pengganti buka_berkas_kerja untuk uji: menulis jawaban seperti yang dilakukan pengguna di tab JAWABAN."""
    def f(*berkas):
        for b in berkas:
            if b.name.startswith("JAWABAN_"):
                b.write_text(teks, encoding="utf-8")
    return f


def test_all_c_file_batch_otomatis_terdeteksi():
    """Mode batch: A untuk semua, lalu AI C lewat file batch. Jawaban di file langsung terbaca tanpa menekan apa pun."""
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        (p / rob.OUTBOX).mkdir(parents=True, exist_ok=True)
        # JSON berisi R1 saja (diberi kunci ID studi); R2 dan R3 harus dilaporkan hilang
        teks = '```json\n{"R0000001": ' + _jawaban_satu() + '}\n```'
        asli = rob.buka_berkas_kerja
        rob.buka_berkas_kerja = _isi_saat_dibuka(teks)   # pengguna menempel jawaban setelah tab dibuka
        ctx = CtxUji(["1", "3", "2", "1"])   # semua Y; mode A + pilih AI sekali; C; satu per satu
        try:
            rob.jalankan(ctx, p, WB)
        finally:
            rob.buka_berkas_kerja = asli
        assert (p / rob.OUTBOX / "PROMPT_RISIKO_BATCH_01.md").exists()
        d = baca_json(p, "R0000001")
        assert d["domain"][0]["pertanyaan"][0]["sumber"] == "C_online_batch"
        assert any("R0000002" in x for x in ctx.keluaran) and any("R0000003" in x for x in ctx.keluaran)


def test_c_ambil_dari_file_jika_clipboard_bermasalah():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        (p / rob.OUTBOX).mkdir(parents=True, exist_ok=True)
        (p / rob.OUTBOX / "JAWABAN_R0000001.txt").write_text(_jawaban_satu(), encoding="utf-8")
        ctx = CtxUji(["1", "1", "3", "2", "5", "5"])   # satu per satu; R1 -> C; pilih file; R2 & R3 lewati
        rob.jalankan(ctx, p, WB, clip_fn=lambda: "")
        d = baca_json(p, "R0000001")
        assert d["domain"][0]["pertanyaan"][0]["kutipan_terverifikasi"] == "ya"


def test_c_clipboard_kosong_diberi_tahu():
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        ctx = CtxUji(["1", "1", "3", "1", "3", "5", "5", "5"])   # R1 C: clipboard kosong -> lewati jawaban -> lewati studi; R2, R3 lewati
        rob.jalankan(ctx, p, WB, clip_fn=lambda: "")
        assert any("Clipboard kosong" in x for x in ctx.keluaran)


def test_ambil_teks_otomatis_gagal_tidak_berhenti():
    """Bila unduh otomatis gagal (mis. belum ada kontak email), program lanjut dan melaporkan."""
    with tempfile.TemporaryDirectory() as t:
        p = siapkan(Path(t))
        (p / "04_EXTRACTION" / "TEXT_FOR_SIMILARITY" / "Lee_2021_R0000002.txt").unlink()
        ctx = CtxUji(["1", "2", "2"])   # semua Y; cari PDF dulu; mode A
        rob.jalankan(ctx, p, WB)
        assert baca_json(p, "R0000001")["domain"]
        assert any("Unduh otomatis tidak berhasil" in x or "tidak ada PDF open access" in x for x in ctx.keluaran)


def test_batch_wajib_semua_pertanyaan_katalog():
    """Jawaban batch RoB 2 yang hanya memuat sebagian pertanyaan harus dilaporkan kurang, bukan diterima diam-diam."""
    katalog = rob.muat_katalog(WB)
    item = {"rid": "R0000001", "studi": "Smith J (2020)", "judul": "x", "desain": "RCT", "alat": "RoB 2",
            "teks": "Allocation sequence was random."}
    raw = ('```json\n{"R0000001": {"domain": [{"domain_no": 1, "nama": "Proses randomisasi", "pertanyaan": ['
           '{"no": "1.1", "teks": "x", "jawaban": "Y", "kutipan": "", "catatan": ""}], "penilaian_domain": "Some concerns"}], '
           '"penilaian_keseluruhan": "Some concerns"}}\n```')
    hasil, masalah, lengkap, _ = rob._parse_fn_rob([item], katalog)(raw)
    assert not lengkap
    assert any("1.2" in m and "3.1" in m and "5.2" in m for m in masalah), masalah


# ---- v11: temuan audit data nyata
def test_desain_kata_umum_di_abstrak_bukan_review():
    from nrw import rob as RB
    m = {"title": "Exosomes enhance the viability of odontoblasts", "abstract": "Recent progress and advancement in the field. Western blot confirmed markers.", "doc_type": "article"}
    assert RB.usul_desain(m)[0] == "in vitro"


def test_desain_review_sistematik_naratif_dan_hewan():
    from nrw import rob as RB
    assert RB.usul_desain({"title": "Exosomes in dentistry", "doc_type": "Journal Article, Review"})[0] == "review naratif"
    assert RB.usul_desain({"title": "Exosomes: a systematic review", "doc_type": "review"})[0] == "review sistematik"
    assert RB.usul_desain({"title": "Exosomes for wound healing in cats", "abstract": "A randomized controlled trial."})[0] == "hewan"


def test_nomor_angka_dari_ai_dikenali_sebagai_jawaban_final():
    from nrw import rob as RB
    ai = {"alat": "AMSTAR 2", "domain": [{"domain_no": "1", "nama": "x", "penilaian_domain": "Ya",
          "pertanyaan": [{"no": 1, "jawaban": "Ya", "sumber": "C_online_batch"}]}]}
    lama = RB.rapikan_studi(ai)
    baru = {"domain": [{"domain_no": 1, "pertanyaan": [{"no": "1", "jawaban": "PERIKSA", "sumber": "A_program"}]}]}
    assert RB.gabung_jawaban_final(baru, lama)["domain"][0]["pertanyaan"][0]["jawaban"] == "Ya"
    assert lama["domain"][0]["pertanyaan"][0]["teks"]              # teks pertanyaan diisi dari katalog
    assert "2" in RB.pertanyaan_kurang(lama) and "1" not in RB.pertanyaan_kurang(lama)


def test_kutipan_pemenggalan_non_latin_dan_bukan_kutipan():
    from nrw import rob as RB
    assert RB.kutipan_ada("All experiments were approved by the committee", "x. All experi-\nments were approved by the committee.")
    assert RB.kutipan_ada("Применение стволовых клеток", "... Применение стволовых клеток в остеопластике")
    assert not RB.kutipan_ada("совсем другой текст", "Применение стволовых клеток")
    d = RB.verifikasi_kutipan({"domain": [{"pertanyaan": [{"no": "1", "kutipan": "Tidak ada kutipan yang relevan."}]}]}, "teks")
    assert d["domain"][0]["pertanyaan"][0]["kutipan_terverifikasi"] == "-"


def test_skala_baku_dan_warna_amstar():
    from nrw import rob as RB, tabel_instrumen as TI
    assert RB.nilai_baku("Low risk", "RoB 2") == "Low" and RB.nilai_baku("Some concerns", "RoB 2") == "Some concerns"
    assert TI.warna_untuk("Low", "RoB 2", True) == TI.HIJAU
    assert TI.warna_untuk("Low", "AMSTAR 2", True) == TI.MERAH and TI.warna_untuk("Rendah", "AMSTAR 2", True) == TI.MERAH
