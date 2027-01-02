# -*- coding: utf-8 -*-
"""Versi 1.3.0: bantu revisi. Jalankan: python tests/test_revisi.py"""
import sys, tempfile, unittest, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE))
from nrw import revisi as R
from nrw.common import Ctx, WorkbenchError

def docx(p, *par):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    isi = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in par)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{isi}</w:body></w:document>")
    return p

ASLI = "Ekstrak gambir menghambat bakteri mulut sebesar 25% pada uji ini (Sari, 2021)."

def laporan(p, skor, teks, model="2026-11-04-base"):
    import pymupdf
    d = pymupdf.open(); h = d.new_page(width=900)
    h.insert_text((40, 40), "We are moderately confident this text is AI Generated")
    h.insert_text((40, 60), f"AI Probability  {skor}%   Version {model}")
    h.draw_rect(pymupdf.Rect(38, 88, 800, 104), fill=R.KUNING, color=None, fill_opacity=0.5)
    h.insert_text((40, 100), teks)
    d.save(p); d.close(); return p

class Revisi(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name)
        self.ctx = Ctx(self.d, print_fn=lambda *a, **k: None, input_fn=lambda p: "0")
        self.a = docx(self.d / "a.docx", ASLI)
    def tearDown(self):
        self.t.cleanup()
    def test_periksa(self):
        self.assertEqual(R.periksa(self.a, docx(self.d / "b.docx", ASLI.replace(" pada uji", "; pada uji"))), [])
        beda = " ".join(R.periksa(self.a, docx(self.d / "c.docx", ASLI.replace("25%", "52%").replace("menghambat", "tidak menghambat"))))
        self.assertIn("angka", beda); self.assertIn("negasi", beda)
    def test_catat_riwayat_kuning(self):
        pdf = laporan(self.d / "l.pdf", 66, ASLI)
        b = R.catat(self.ctx, pdf, self.a)
        self.assertEqual((b["skor"], b["label"], b["model"], b["cocok_persen"], b["kalimat_kuning"]), (66, "AI", "2026-11-04-base", 100, 1))
        self.assertEqual(len(R.riwayat(self.a)), 1)
        self.assertTrue(R.daftar_kuning(self.ctx, pdf).is_file())
    def test_pasangan_salah_ditolak(self):
        pdf = laporan(self.d / "l.pdf", 10, "Teks lain yang sama sekali berbeda dari naskah yang dipilih.")
        with self.assertRaises(WorkbenchError):
            R.catat(self.ctx, pdf, self.a)
        self.assertEqual(R.riwayat(self.a), [])
    def test_bukan_laporan(self):
        with self.assertRaises(WorkbenchError):
            R.baca_laporan(self.a.with_name("tidak-ada.pdf"))
    def test_pernyataan(self):
        f = R.pernyataan(self.ctx, "Claude", "menyunting bahasa", self.d / "p.txt")
        self.assertIn("Claude", f.read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
