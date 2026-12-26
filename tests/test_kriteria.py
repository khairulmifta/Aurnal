# -*- coding: utf-8 -*-
"""Uji wizard kriteria: pilihan dihitung dari hasil, jawaban diterapkan, file tertulis."""
import shutil, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from nrw import project as P, kriteria as K, screen as S  # noqa: E402
from nrw.common import Ctx  # noqa: E402
from nrw.search import _blank, save_master  # noqa: E402

RES = []
def check(n, ok, d=""):
    RES.append((n, bool(ok))); print(("LULUS " if ok else "GAGAL ") + n + ("" if ok else f" | {d}"))

def rec(i, t, a, y="2021"):
    r = _blank(); r.update({"record_id": f"K{i}", "title": t, "abstract": a, "year": y, "relevance": "tinggi"}); return r

def main():
    root = Path(tempfile.mkdtemp(prefix="krt_"))
    try:
        c0 = Ctx(root, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        proj = P.create_project(c0, "uji wizard")
        recs = [rec(1, "Exosomes from dental pulp stem cells", "Exosomes from DPSCs promote periodontal regeneration in rats."),
                rec(2, "Secretome of SHED", "SHED secretome in vitro, periodontal tissue."),
                rec(3, "Tumor exosomes", "Exosomes drive cancer growth in mice."),
                rec(4, "Dental pulp stem cells", "Dental pulp stem cells osteogenic differentiation in vitro.")]
        save_master(c0, proj, recs)
        # jawaban berurutan: wizard memakai ctx.ask. Urutan pertanyaan mengikuti KELOMPOK yang punya istilah cocok.
        ans = []
        ctx = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: ans.pop(0), print_fn=lambda *a, **k: None)
        ans[:] = ["1", "1", "1", "1,2", "", "", "y"]  # sumber, konsep, konteks, studi, eksklusi, tambahan(kosong), tahun(kosong x2) -> disesuaikan di bawah
        # Hitung urutan nyata: jawab sesuai isi yang ada agar tidak tergantung urutan
        ans[:] = []
        def pengisi(prompt):
            return ans.pop(0) if ans else ""
        ctx.input_fn = pengisi
        # kelompok pertama: sumber. Pilih semua yang ada: "1-9" (akan dibatasi jumlah opsi)
        ans[:] = ["1-9", "1-9", "1-9", "1-9", "1-9", "", "", "", "y"]  # 5 kelompok, tambahan, tahun awal, tahun akhir, simpan
        pil = K.run(ctx, proj)
        check("wizard menghitung jumlah istilah", pil["sumber"] and all(x["jumlah"] > 0 for x in pil["sumber"]))
        labels = [x["label"] for x in pil["sumber"]]
        check("sumber: DPSC terdeteksi", any("DPSC" in l for l in labels), str(labels))
        check("eksklusi: kanker terdeteksi", any(x["label"].startswith("kanker") for x in pil["eksklusi"]), str(pil["eksklusi"]))
        txt = (proj / "01_SCOPE" / K.KRITERIA_TXT).read_text(encoding="utf-8")
        check("file KRITERIA_INKLUSI.txt ditulis", "Cell source / population" in txt)
        check("file KRITERIA.json ditulis", (proj / "01_SCOPE" / K.KRITERIA_JSON).exists())
        check("kriteria dipakai AI (prompt hash berubah)", S.prompt_hash(txt) != S.prompt_hash(S.DEFAULT_KRITERIA))
        # batal: tidak menulis
        before = txt
        ans[:] = ["", "", "", "", "", "", "", "", "n"]
        K.run(ctx, proj)
        check("pilih n: file tidak berubah", (proj / "01_SCOPE" / K.KRITERIA_TXT).read_text(encoding="utf-8") == before)
        # tanpa hasil: pesan jelas
        empty = Ctx(root, project=P.create_project(c0, "kosong"), dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        try:
            K.run(empty, empty.project); check("tanpa hasil: galat jelas", False)
        except Exception as e:
            check("tanpa hasil: galat jelas", "Belum ada hasil pencarian" in str(e))
        # parser nomor
        check("parser: 1,3 dan 2-4", K._nomor_dari("1,3", 5) == [1, 3] and K._nomor_dari("2-4", 5) == [2, 3, 4])
        check("parser: di luar batas diabaikan", K._nomor_dari("0,9,2", 5) == [2])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    g = [n for n, ok in RES if not ok]
    print(f"\nRingkasan: LULUS {len(RES)-len(g)} | GAGAL {len(g)}")
    return 0 if not g else 1

if __name__ == "__main__":
    sys.exit(main())
