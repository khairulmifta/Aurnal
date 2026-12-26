# -*- coding: utf-8 -*-
"""Uji gerbang sebelum unduh (nrw/gerbang.py). Jalankan: python tests/test_gerbang.py"""
from __future__ import annotations

import itertools
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from nrw import gerbang as G  # noqa: E402
from nrw import project as P  # noqa: E402
from nrw import screen as S  # noqa: E402
from nrw.common import Ctx  # noqa: E402
from nrw.search import _blank, save_master  # noqa: E402

RESULTS = []


def check(nama, cond, detail=""):
    RESULTS.append((nama, bool(cond)))
    print(("LULUS " if cond else "GAGAL ") + nama + ("" if cond or not detail else f" | {detail}"))


def rec(rid, title):
    r = _blank()
    r.update({"record_id": rid, "title": title, "abstract": f"Abstrak {rid}", "year": "2021", "relevance": "tinggi",
              "doc_type": "article", "access_status": "oa_pdf_candidate", "sources": "Test", "queries": "q"})
    return r


_nomor = itertools.count(1)


def siapkan(root):
    c0 = Ctx(root, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
    proj = P.create_project(c0, f"uji gerbang {next(_nomor)}")
    recs = [rec("Y1", "a"), rec("Y2", "b"), rec("T1", "c"), rec("R1", "d"), rec("R2", "e"), rec("B1", "f")]
    save_master(c0, proj, recs)
    # Y1, Y2 = Y ; T1 = T ; R1, R2 = R ; B1 belum di-screening
    for rid, d in [("Y1", "Y"), ("Y2", "Y"), ("T1", "T"), ("R1", "R"), ("R2", "R")]:
        S.catat(c0, proj, S._entri(rid, d, "ai_qwen", "uji"))
    return proj


def ctx_dengan(root, proj, jawaban, print_fn=None):
    it = iter(jawaban)
    return Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(it, "0"), print_fn=print_fn or (lambda *a, **k: None))


def keputusan_terakhir(proj):
    return {rid: e["keputusan"] for rid, e in S.muat_keputusan(proj).items()}


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="gb_"))
    try:
        # 1. pilihan 1: unduh Y saja; R TIDAK dibuang (tetap R di catatan)
        proj = siapkan(root)
        boleh = G.gerbang_unduh(ctx_dengan(root, proj, ["1"]), proj)
        check("pilihan 1: hanya entri Y yang lolos", sorted(boleh) == ["Y1", "Y2"], str(boleh))
        k = keputusan_terakhir(proj)
        check("pilihan 1: R tidak dibuang permanen (tetap R, tidak jadi T)", k["R1"] == "R" and k["R2"] == "R", str(k))
        check("entri belum di-screening tidak lolos", "B1" not in boleh)

        # 2. pilihan 2: unduh Y dan R; status R tetap R
        proj = siapkan(root)
        boleh = G.gerbang_unduh(ctx_dengan(root, proj, ["2"]), proj)
        k = keputusan_terakhir(proj)
        check("pilihan 2: Y dan R lolos, status R tetap R", sorted(boleh) == ["R1", "R2", "Y1", "Y2"] and k["R1"] == "R", str(boleh))

        # 2b. batal (0): tidak ada yang diunduh, tidak ada perubahan
        proj = siapkan(root)
        boleh = G.gerbang_unduh(ctx_dengan(root, proj, ["0"]), proj)
        k = keputusan_terakhir(proj)
        check("batal: tidak ada unduhan, R tetap R", boleh == [] and k["R1"] == "R")

        # 3. pilihan 2: cek manual (R1 -> y, R2 -> t dengan alasan)
        proj = siapkan(root)
        c = ctx_dengan(root, proj, ["3", "y", "t", "alasan uji"])
        boleh = G.gerbang_unduh(c, proj)
        k = keputusan_terakhir(proj)
        check("cek manual: keputusan R1 dan R2 tersimpan", k["R1"] == "Y" and k["R2"] == "T", str(k))
        check("cek manual: R1 ikut diunduh", sorted(boleh) == ["R1", "Y1", "Y2"], str(boleh))
        ltr = [e for e in S.muat_keputusan(proj).values() if e["record_id"] == "R2"]
        check("cek manual: alasan tercatat dan tahap manual", ltr and ltr[0]["tahap"] == "gerbang_manual_r" and ltr[0]["alasan"] == "alasan uji")

        # 4. pilihan 3: AI online, jawaban ditempel di berkas (disimpulkan saat prompt 'Sudah diisi')
        proj = siapkan(root)
        jawab_p = S._lit(proj) / G.NAMA_AI_R[2]

        def input_ai(prompt):
            if prompt.startswith("Pilih >"):
                return "4"
            if "Sudah diisi" in prompt:
                jawab_p.write_text("R1,y\nR2,t\n", encoding="utf-8")
                return ""
            return "0"
        c = Ctx(root, project=proj, dry_run=False, input_fn=input_ai, print_fn=lambda *a, **k: None)
        boleh = G.gerbang_unduh(c, proj)
        k = keputusan_terakhir(proj)
        check("AI online: jawaban dibaca dan dicatat", k["R1"] == "Y" and k["R2"] == "T", str(k))
        check("AI online: berkas memakai nama GERBANG_R_ (tidak menimpa kalibrasi)", (S._lit(proj) / G.NAMA_AI_R[0]).exists() and not (S._lit(proj) / S.JAWAB_AI_NAME).exists())
        check("AI online: R1 (menjadi Y) ikut diunduh, R2 (menjadi T) tidak", sorted(boleh) == ["R1", "Y1", "Y2"], str(boleh))

        # 5. tanpa Y dan R
        proj2 = P.create_project(Ctx(root, input_fn=lambda p: "", print_fn=lambda *a, **k: None), "kosong")
        save_master(Ctx(root, input_fn=lambda p: "", print_fn=lambda *a, **k: None), proj2, [rec("X1", "x")])
        boleh = G.gerbang_unduh(ctx_dengan(root, proj2, []), proj2)
        check("tanpa keputusan Y/R: tidak ada yang lolos", boleh == [])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    gagal = [n for n, ok in RESULTS if not ok]
    print(f"\nRingkasan: LULUS {len(RESULTS)-len(gagal)} | GAGAL {len(gagal)}")
    return 0 if not gagal else 1


def test_studi_y_tanpa_pdf_masuk_antrean_browser(tmp_path):
    import json
    from nrw import access
    (tmp_path / "02_LITERATURE_MAP").mkdir()
    (tmp_path / "02_LITERATURE_MAP" / "SCREENING_LOG.jsonl").write_text("\n".join(json.dumps({"record_id": r, "keputusan": k}) for r, k in (("R1", "Y"), ("R2", "Y"), ("R3", "T"))), encoding="utf-8")
    master = [{"record_id": "R3", "access_status": "metadata_only"}, {"record_id": "R4", "access_status": "manual_access_required"},
              {"record_id": "R1", "access_status": "metadata_only"}, {"record_id": "R2", "access_status": "downloaded"}]
    assert [r["record_id"] for r in access.perlu_manual(master, tmp_path)] == ["R1", "R4"]


if __name__ == "__main__":
    sys.exit(main())
