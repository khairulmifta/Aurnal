"""Screening: AI lokal (server Ollama tiruan), AI online untuk semua kandidat, dua penilai, dan PRISMA."""
import json
import urllib.error

import pytest

from bantu import ctx, proyek, rec
from nrw import prisma, saring_online as O, screen as S
from nrw.common import WorkbenchError, read_csv_rows


class _Resp:
    def __init__(self, obj):
        self.b = json.dumps(obj).encode()

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Ollama:
    mode, panggilan = "", 0

    def open(self, req, timeout=None):
        if self.mode == "mati":
            raise urllib.error.URLError("ditolak")
        if req.full_url.endswith("/api/tags"):
            return _Resp({"models": [{"name": "qwen2.5:3b"}]})
        self.panggilan += 1
        teks = json.loads(req.data)["messages"][1]["content"].split("Abstract: ", 1)[1].lower()
        isi = {"decision": "T", "quote": "tumor growth"} if "cancer" in teks else {"decision": "Y", "quote": "exosomes promote"} if "exosome" in teks else {"decision": "R", "quote": ""}
        if self.mode == "potong":
            return _Resp({"message": {"content": '{"decision": "Y", "quo'}, "done_reason": "length", "eval_count": 48, "prompt_eval_count": 9})
        return _Resp({"message": {"content": "bukan json" if self.mode == "rusak" else json.dumps(isi)}, "eval_count": 5, "prompt_eval_count": 9})


@pytest.fixture
def ollama(monkeypatch):
    o = Ollama()
    monkeypatch.setattr(S, "_OPENER", o)
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    return o


def data(n=30):
    return [rec(f"R{i:08X}", f"Exosome study {i}" if i % 3 else f"Cancer exosome {i}", "Exosomes promote healing." if i % 3 else "Exosomes drive tumor growth in cancer.") for i in range(1, n + 1)]


def kalibrasi(p, ubah=0, simpan=None):
    """Label pengguna sama dengan AI, kecuali `ubah` entri pertama."""
    n = [0]
    c = ctx(p)

    def ask(q):
        if "Pilih [1/2]" in q:
            return "1"
        blok = next((t for t in reversed(c.tampil) if "xosome" in t), "")
        if "y" in q and "t" in q and "[" in q and "Enter" not in q.split("[")[0]:
            n[0] += 1
            d = "t" if "ancer" in blok else "y"
            return {"y": "t", "t": "y"}[d] if n[0] <= ubah else d
        return ""
    c.input_fn = ask
    return c


def test_ai_lokal_resume_dan_jawaban_rusak(tmp_path, ollama):
    p = proyek(tmp_path, data(6))
    c = ctx(p)
    with pytest.raises(WorkbenchError, match="kalibrasi"):
        S.jalankan(c, p, "ai")
    S.jalankan(c, p, "ai", paksa=True)
    assert {e["keputusan"] for e in S.muat_keputusan(p).values()} == {"Y", "T"}
    n = ollama.panggilan
    S.jalankan(c, p, "ai", paksa=True)
    assert ollama.panggilan == n                                                       # yang sudah dinilai tidak diulang
    ollama.mode = "potong"
    r = S.ai_nilai(c.config, "k", data(1)[0])
    assert r["keputusan"] == "R" and "terpotong" in r["alasan"]
    ollama.mode = "rusak"
    assert S.ai_nilai(c.config, "k", data(1)[0])["keputusan"] == "R"
    ollama.mode = "mati"
    with pytest.raises(WorkbenchError, match="tidak merespons"):
        S._ollama_get(c.config, "/api/tags")


def test_dry_run_tidak_menulis(tmp_path):
    p = proyek(tmp_path, data(3))
    c = ctx(p)
    c.dry_run = True
    S.jalankan(c, p, "aturan")
    S.jalankan(c, p, "ai", paksa=True)
    assert not (p / S.K.LOG).exists()


def test_kutipan():
    assert S._kutipan_cocok("exosomes derived from dental pulp", "exosomes were derived from the dental pulp cells")
    assert not S._kutipan_cocok("completely unrelated phrase here", "exosomes from dental pulp") and not S._kutipan_cocok("", "abstrak")


# ------------------------------------------------------------ AI online
def test_periksa_jawaban_online():
    rows = data(3)
    ok = {"keputusan": [{"id": rows[0]["record_id"], "d": "Y", "kutipan": "Exosomes promote healing"}, {"id": rows[1]["record_id"], "d": "Y", "kutipan": "kalimat karangan AI"},
                        {"id": rows[2]["record_id"], "d": "T", "kode": ""}]}
    hasil, masalah, _ = O.periksa(ok, rows)
    assert list(hasil) == [rows[0]["record_id"]] and len(masalah) == 2                # kutipan palsu dan T tanpa kode ditolak
    hasil, masalah, _ = O.periksa({"keputusan": ok["keputusan"][:1]}, rows)
    assert "2 entri belum dinilai" in masalah[-1]
    assert O.baca_baris(f"{rows[0]['record_id']},y\n{rows[1]['record_id']}, t TOPIK\nkalimat lain", rows) == {
        rows[0]["record_id"]: {"d": "Y", "kode": "", "kutipan": ""}, rows[1]["record_id"]: {"d": "T", "kode": "TOPIK", "kutipan": ""}}


def test_online_menilai_semua_kandidat_bertahap(tmp_path, monkeypatch):
    p, rows = proyek(tmp_path, data(95)), data(95)
    from nrw import jalur_ai
    lihat = []

    def kirim(s, tugas, label, baca_teks=None):
        for t in tugas[:2]:                                                             # berhenti sebelum kiriman terakhir
            g = [r for r in rows if r["record_id"] in next(iter(t.bahan.values()))]
            lihat.append(len(g))
            hasil, masalah, _ = t.baca({"keputusan": [{"id": r["record_id"], "d": "Y", "kutipan": r["title"]} for r in g]})
            assert not masalah
            t.simpan(hasil)
    monkeypatch.setattr(jalur_ai, "kirim", kirim)
    S.nilai_ai_online(ctx(p), p, S.kandidat(ctx(p), p))
    assert lihat == [40, 40] and S.hitung(p)["Y"] == 80 and S.hitung(p)["belum"] == 15    # tersimpan per kiriman
    assert len(S.kandidat(ctx(p), p)) == 15                                             # sisanya bisa dilanjutkan


# ------------------------------------------------------------ dua penilai, ganda, PRISMA
def test_dua_penilai_perbedaan_jadi_ragu(tmp_path, monkeypatch):
    rows = data(4)
    p = proyek(tmp_path, rows)
    c = ctx(p)
    S.catat_banyak(c, p, [S._entri(r["record_id"], "Y", "ai_online") for r in rows])

    def nilai(ctx_, p_, rows_, krit, simpan, label=""):
        simpan({r["record_id"]: {"d": "T" if i == 0 else "Y", "kode": "TOPIK" if i == 0 else "", "kutipan": ""} for i, r in enumerate(rows_)})
    monkeypatch.setattr(O, "nilai", nilai)
    S.penilai_kedua(ctx(p, ["1"]), p)
    assert S.hitung(p)["R"] == 1 and "kappa" in (p / "02_LITERATURE_MAP" / S.SEPAKAT_NAME).read_text(encoding="utf-8")
    assert S.kappa([("Y", "Y"), ("T", "T")]) == 1.0 and S.kappa([("Y", "T"), ("T", "Y")]) < 0


def test_publikasi_ganda_dan_prisma(tmp_path):
    judul = "Antibacterial activity of Uncaria gambir extract against oral bacteria"
    rows = [rec("R00000001", judul, "a", doc_type="preprint"), rec("R00000002", judul + ".", "a"), rec("R00000003", "Lain sama sekali", "a"), rec("R00000004", "Keempat", "a")]
    p = proyek(tmp_path, rows, y=[r["record_id"] for r in rows])
    S.tinjau_ganda(ctx(p, ["2"]), p)
    assert S.muat_keputusan(p)["R00000001"]["kode"] == "DUPLIKAT"
    S.catat(ctx(p), p, S._entri("R00000003", "T", "teks_lengkap", "", kode="DATA"))
    (p / "02_LITERATURE_MAP" / "SEARCH_RUN_LOG.csv").write_text("source,query,results\nCrossref,a,3\nPubMed,a,2\n", encoding="utf-8")
    d = prisma.data(p)
    assert (d["teridentifikasi"], d["unik"]) == (5, 4) and d["disaring"] == 3 and d["dicari"] == 3 and d["tidak_diperoleh"] == 2 and d["diikutkan"] == 0, d
    r = prisma.buat(p)
    assert len(r["docx"]) == 2 and all(f.exists() for f in [*r["docx"], *r["gambar"], r["csv"]])


def test_ekspor_memuat_semua(tmp_path):
    p = proyek(tmp_path, data(5), y=["R00000001"])
    S.jalankan(ctx(p), p, "ekspor")
    rows = read_csv_rows(p / "02_LITERATURE_MAP" / S.HASIL_NAME)[1]
    assert len(rows) == 5 and sum(r["keputusan"] == "belum" for r in rows) == 4


def test_kiriman_lewat_berkas_dari_awal_sampai_tersimpan(tmp_path, monkeypatch):
    """Cara satu per satu: prompt ditulis, jawaban di berkas dibaca, jawaban salah diminta lagi, hasil masuk log."""
    import re
    from nrw import rob
    rows = [rec(f"R{i:08X}", f"Judul studi {i}", f"Abstrak nomor {i} tentang gambir.") for i in range(1, 6)]
    p = proyek(tmp_path, rows)
    buka = []

    def isi(*berkas):
        for f in berkas:
            if f.name.startswith("JAWABAN_"):
                buka.append(f.name)
                tag = re.search(r"JAWABAN_(.+)\.txt", f.name).group(1)
                f.write_text(json.dumps({"tag": tag, "keputusan": [{"id": r["record_id"], "d": "Y" if i else "T", "kode": "" if i else "TOPIK", "kutipan": r["title"]} for i, r in enumerate(rows)]}), encoding="utf-8")
    monkeypatch.setattr(rob, "buka_berkas_kerja", isi)
    S.nilai_ai_online(ctx(p, ["1"]), p, S.kandidat(ctx(p), p))
    assert buka and S.hitung(p) == {"Y": 4, "R": 0, "T": 1, "belum": 0}
    e = S.muat_keputusan(p)["R00000001"]
    assert e["kode"] == "TOPIK" and prisma.kode_alasan(e) == "TOPIK"
