"""Alat bantu tes: Ctx dengan jawaban yang sudah disiapkan, dan rekaman tiruan."""
from pathlib import Path

from nrw.common import Ctx
from nrw.search import _blank, save_master


def rec(rid, judul, abstrak="", **k):
    r = _blank()
    r.update({"record_id": rid, "title": judul, "abstract": abstrak, "year": "2021", "relevance": "tinggi", "doc_type": "article",
              "access_status": "metadata_only", "sources": "Uji", "queries": "q", **k})
    return r


def ctx(p: Path, jawab=(), bawaan=""):
    """Jawaban dipakai berurutan; setelah habis selalu dijawab `bawaan`. Keluaran ada di ctx.tampil."""
    it, tampil = iter(jawab), []
    c = Ctx(Path(p).parent, project=Path(p), input_fn=lambda q: next(it, bawaan), print_fn=lambda *a, **k: tampil.append(str(a[0]) if a else ""))
    c.tampil = tampil
    c.open_url = lambda u: tampil.append("BUKA " + u)
    return c


def proyek(root: Path, rows=(), y=()):
    from nrw import screen as S
    p = Path(root) / "Jurnal Review - uji"
    (p / "02_LITERATURE_MAP").mkdir(parents=True)
    (p / "01_SCOPE").mkdir()
    c = ctx(p)
    save_master(c, p, list(rows))
    S.catat_banyak(c, p, [S._entri(r, "Y", "manual") for r in y])
    return p


def pdf(f: Path, teks: str) -> Path:
    """PDF satu halaman berisi teks. Memerlukan PyMuPDF."""
    import pytest
    fitz = pytest.importorskip("pymupdf")
    f.parent.mkdir(parents=True, exist_ok=True)
    d = fitz.open()
    d.new_page().insert_textbox((50, 50, 550, 780), teks, fontsize=10)
    d.save(str(f))
    d.close()
    return f
