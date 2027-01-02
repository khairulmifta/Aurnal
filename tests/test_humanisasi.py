# -*- coding: utf-8 -*-
"""Versi 1.3.0: humanisasi berbasis rumus. Jalankan: python tests/test_humanisasi.py"""
import sys, tempfile, unittest, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from nrw import humanisasi as H, revisi as R
from nrw.common import Ctx, WorkbenchError

def aturan(fitur, arah="tinggi"):
    return dict(fitur=fitur, arah=arah, tingkat="kuat", n=100, pct_kuning_dengan=70, pct_kuning_tanpa=50, selisih_rerata=20,
                naskah_setuju=8, naskah_diuji=8, artikel_terbit="netral", lr=0.8 + len(fitur) / 1000)
DATA = {"ambang": 0.1, "rumus": [aturan("pola:tetapi_namun_tengah"), aturan("pola:sehingga")], "contoh_rendah": {}}
T = "Ekstrak gambir menekan biofilm sebesar 25% pada uji ini, tetapi dosis Streptococcus mutans belum diuji pada manusia (Sari, 2021)."

def docx(p, xml_par):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{xml_par}</w:body></w:document>")
    return p

def run(t, miring=False):
    return f'<w:r>{"<w:rPr><w:i/></w:rPr>" if miring else ""}<w:t xml:space="preserve">{t}</w:t></w:r>'

class Humanisasi(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name)
        self.ctx = Ctx(self.d, print_fn=lambda *a, **k: None)
        a, b = T.split("Streptococcus mutans")
        self.f = docx(self.d / "n.docx", "<w:p>" + run(a) + run("Streptococcus mutans", True) + run(b) + "</w:p>")
    def tearDown(self):
        self.t.cleanup()
    def test_otomatis_berkas_baru_dan_format_tetap(self):
        asli = self.f.read_bytes()
        h = H.otomatis(self.ctx, self.f, DATA)
        self.assertEqual(len(h["diubah"]), 1)
        self.assertEqual(self.f.read_bytes(), asli)
        d = R._docx(h["docx"])
        self.assertIn("ini. Namun, dosis", d["isi"][0])
        self.assertEqual(d["miring"], ["streptococcus", "mutans"])
        self.assertEqual(R.periksa(self.f, h["docx"]), [])
    def test_ubahan_berbahaya_ditolak(self):
        kid = H.nilai(self.f, DATA)[0]["id"]
        for jahat in (T.replace("25%", "52%"), T.replace("belum", "sudah"), T.replace("(Sari, 2021)", ""), T.replace("Streptococcus mutans ", "")):
            h = H.terapkan(self.ctx, self.f, {kid: jahat}, DATA)
            self.assertEqual((h["diubah"], h["docx"]), ([], None), jahat)
    def test_bidang_sitasi_tidak_disentuh(self):
        f = docx(self.d / "b.docx", "<w:p>" + run(T[:40]) + '<w:r><w:fldChar w:fldCharType="begin"/></w:r>' + run(T[40:]) + "</w:p>")
        h = H.otomatis(self.ctx, f, DATA)
        self.assertEqual(h["diubah"], [])
    def test_tautan_di_bagian_lain_tidak_menghalangi(self):
        a, b = T.split("(Sari, 2021)")
        f = docx(self.d / "h.docx", "<w:p>" + run(a) + "<w:hyperlink>" + run("(Sari, 2021)") + "</w:hyperlink>" + run(b) + "</w:p>")
        h = H.otomatis(self.ctx, f, DATA)
        self.assertEqual(len(h["diubah"]), 1)
        with zipfile.ZipFile(h["docx"]) as z:
            self.assertIn("<w:hyperlink><w:r>", z.read("word/document.xml").decode())
        self.assertEqual(R.periksa(f, h["docx"]), [])
    def test_laporan_paket_jawaban(self):
        self.assertTrue(H.laporan(self.ctx, self.f, DATA).is_file())
        p = H.paket(self.ctx, self.f, DATA)
        kid = H.nilai(self.f, DATA)[0]["id"]
        self.assertIn(kid, p.read_text(encoding="utf-8"))
        j = self.d / "j.json"; j.write_text('jawab: {"%s": "x"}' % kid, encoding="utf-8")
        self.assertEqual(H.baca_jawaban(j), {kid: "x"})
    def test_rumus_hilang(self):
        with self.assertRaises(WorkbenchError):
            H.muat(self.d / "tidak-ada.json")

if __name__ == "__main__":
    unittest.main()
