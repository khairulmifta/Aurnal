"""Gerbang sebelum unduh: hanya Y yang lolos, entri ragu tidak pernah dibuang diam-diam."""
from bantu import ctx, proyek, rec
from nrw import gerbang as G, screen as S


def siapkan(root):
    p = proyek(root, [rec(r, f"Judul {r}", f"Abstrak {r}") for r in ("RY1", "RY2", "RT1", "RR1", "RR2", "RB1")])
    S.catat_banyak(ctx(p), p, [S._entri(r, d, "ai_online") for r, d in (("RY1", "Y"), ("RY2", "Y"), ("RT1", "T"), ("RR1", "R"), ("RR2", "R"))])
    return p


def status(p):
    return {k: e["keputusan"] for k, e in S.muat_keputusan(p).items()}


def test_pilihan_gerbang(tmp_path):
    p = siapkan(tmp_path)
    assert G.gerbang_unduh(ctx(p, ["1"]), p) == ["RY1", "RY2"]
    assert sorted(G.gerbang_unduh(ctx(p, ["2"]), p)) == ["RR1", "RR2", "RY1", "RY2"]
    assert G.gerbang_unduh(ctx(p, ["0"]), p) == []
    assert status(p)["RR1"] == "R"


def test_baca_ragu_dulu(tmp_path):
    p = siapkan(tmp_path)
    assert sorted(G.gerbang_unduh(ctx(p, ["3", "y", "t", "1"]), p)) == ["RR1", "RY1", "RY2"]
    assert status(p)["RR2"] == "T" and S.muat_keputusan(p)["RR2"]["tahap"] == "gerbang_manual_r"


def test_tanpa_keputusan(tmp_path):
    p = proyek(tmp_path, [rec("RX", "x")])
    assert G.gerbang_unduh(ctx(p), p) == []
