"""Menutup tab editor. VS Code ditiru: hanya tab AKTIF yang terlihat di judul jendela, dan tombol selalu diterima jendela terdepan."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nrw import editor  # noqa: E402


class Layar:
    """h=1 VS Code dengan daftar tab (terakhir = aktif), h=2 browser, h=3 konsol."""

    def __init__(self, tab, depan=1, bisa_ke_depan=True):
        self.tab, self._depan, self.bisa = list(tab), depan, bisa_ke_depan
        self.tab_browser = ["ChatGPT"]

    def semua(self): return [1, 2, 3]
    def judul(self, h): return {1: f"{self.tab[-1]} - proyek - Visual Studio Code" if self.tab else "Visual Studio Code",
                                2: self.tab_browser[-1] if self.tab_browser else "", 3: "CMD"}[h]
    def proses(self, h): return {1: "code.exe", 2: "chrome.exe", 3: "cmd.exe"}[h]
    def depan(self): return self._depan
    def konsol(self): return 3

    def ke_depan(self, h):
        if self.bisa or h != 1:
            self._depan = h

    def tekan_ctrl(self, vk):
        if self._depan == 1 and self.tab:
            self.tab.pop()
        elif self._depan == 2:
            self.tab_browser.pop()

    def tampilkan(self, f):
        if f.name in self.tab:
            self.tab.remove(f.name)
        self.tab.append(f.name)
        return True


def _berkas(t, *nama):
    hasil = []
    for n in nama:
        (t / n).write_text("x", encoding="utf-8")
        hasil.append(t / n)
    return hasil


def test_prompt_di_belakang_jawaban_ikut_tertutup(tmp_path):
    """Kejadian nyata: JAWABAN aktif, PROMPT di belakangnya. Dulu PROMPT dicoba lebih dulu, gagal, lalu tertinggal."""
    l = Layar(["catatan.py", "PROMPT_RISIKO_BATCH_01.md", "JAWABAN_RISIKO_BATCH_01.txt"])
    r = editor.tutup_tab(_berkas(tmp_path, "PROMPT_RISIKO_BATCH_01.md", "JAWABAN_RISIKO_BATCH_01.txt"), l, l.tampilkan, 0)
    assert l.tab == ["catatan.py"] and not r["gagal"]


def test_sisa_tab_sesi_lama_dirapikan_tetapi_berkas_pengguna_tidak(tmp_path):
    l = Layar(["PROMPT_saya_sendiri.md", "naskah.docx.md", "PROMPT_RISIKO_BATCH_02.md", "PROMPT_EKSTRAKSI_BATCH_01.md", "JAWABAN_TEMA.txt"])
    editor.tutup_tab(_berkas(tmp_path, "JAWABAN_TEMA.txt"), l, l.tampilkan, 0)
    assert l.tab == ["PROMPT_saya_sendiri.md", "naskah.docx.md"]


def test_browser_di_depan_tidak_ikut_tertutup(tmp_path):
    l = Layar(["JAWABAN_TEMA.txt"], depan=2)
    editor.tutup_tab(_berkas(tmp_path, "JAWABAN_TEMA.txt"), l, l.tampilkan, 0)
    assert l.tab == [] and l.tab_browser == ["ChatGPT"] and l.depan() == 2      # fokus kembali ke browser


def test_bila_editor_tidak_bisa_ke_depan_tidak_ada_tombol_ditekan(tmp_path, monkeypatch):
    monkeypatch.setattr(editor.time, "sleep", lambda *_: None)
    l = Layar(["JAWABAN_TEMA.txt"], depan=2, bisa_ke_depan=False)
    r = editor.tutup_tab(_berkas(tmp_path, "JAWABAN_TEMA.txt"), l, l.tampilkan, 0)
    assert l.tab_browser == ["ChatGPT"] and l.tab == ["JAWABAN_TEMA.txt"] and "ke depan" in r["gagal"]["JAWABAN_TEMA.txt"]


def test_tab_belum_disimpan_tidak_ditutup(tmp_path):
    l = Layar(["JAWABAN_TEMA.txt"])
    l.judul = lambda h: "\u25cf JAWABAN_TEMA.txt - Visual Studio Code" if h == 1 else ""
    r = editor.tutup_tab(_berkas(tmp_path, "JAWABAN_TEMA.txt"), l, l.tampilkan, 0)
    assert l.tab == ["JAWABAN_TEMA.txt"] and r["gagal"]["JAWABAN_TEMA.txt"] == "belum disimpan"


def test_di_luar_windows_tidak_berbuat_apa_apa(tmp_path):
    assert editor.tutup_tab(_berkas(tmp_path, "JAWABAN_TEMA.txt")) == {"tutup": [], "gagal": {}}
