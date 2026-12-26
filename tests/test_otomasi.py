import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import otomasi, rob  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _katalog():
    return rob.muat_katalog(ROOT)


def _rob_json(folder: Path, rid: str, nomor: list[str]) -> None:
    doms = {}
    for n in nomor:
        d = n.split(".")[0]
        doms.setdefault(d, []).append({"no": n, "jawaban": "Y", "sumber": "C_online_batch"})
    data = {"record_id": rid, "alat": "RoB 2", "domain": [{"domain_no": int(k), "pertanyaan": v} for k, v in doms.items()]}
    (folder / f"{rid}.json").write_text(json.dumps(data), encoding="utf-8")


def test_rob_tidak_lengkap_mendeteksi_butir_baru(monkeypatch):
    kat = _katalog()
    semua = [str(q["no"]) for q in kat["RoB 2"]["pertanyaan"]]
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        folder = p / rob.KERJA
        folder.mkdir(parents=True)
        _rob_json(folder, "RLAMA0001", [n for n in semua if n not in ("3.4", "5.3")])   # versi lama
        _rob_json(folder, "RBARU0001", semua)                                           # sudah lengkap
        monkeypatch.setattr(otomasi.ekstraksi, "_studi_y", lambda _p: [(r, {"judul": ""}, "" if r == "RKOSONG01" else "teks") for r in ("RLAMA0001", "RBARU0001", "RKOSONG01")])
        _rob_json(folder, "RKOSONG01", ["1.1"])                                         # tanpa PDF: tidak ikut
        hasil = otomasi.rob_tidak_lengkap(p, kat)
    assert hasil == ["RLAMA0001"]


def test_ekstraksi_tertunda_hanya_studi_tanpa_hasil(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        ada = [("RSATU0001", {"penulis_tahun": "A (2020)"}, "teks"), ("RDUA0002", {"penulis_tahun": "B (2021)"}, "teks")]
        (p / otomasi.ekstraksi.FOLDER).mkdir(parents=True)
        (p / otomasi.ekstraksi.FOLDER / "RSATU0001.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(otomasi.ekstraksi, "_studi_y", lambda _p: ada)
        tertunda = otomasi.ekstraksi_tertunda(p)
    assert [r[0] for r in tertunda] == ["RDUA0002"]


class _CtxUji:
    def __init__(self):
        self.keluaran = []
        self.dry_run = False
        self.wb_dir = ROOT

    def say(self, s=""):
        self.keluaran.append(s)

    def ask(self, s=""):
        return ""


def test_jalankan_tanpa_pekerjaan_tidak_memanggil_ai():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        ctx = _CtxUji()
        ringkas = otomasi.jalankan(ctx, p, ROOT, ("ekstraksi", "rob"))
    assert (ringkas["ekstraksi"], ringkas["rob"], ringkas["jalur"]) == (0, 0, None)      # tidak ada pertanyaan cara AI
