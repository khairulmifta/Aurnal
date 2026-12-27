# -*- coding: utf-8 -*-
"""Folder proyek terpisah, pemasangan, dan ZIP untuk laptop lain."""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

WB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WB))

import aurnal  # noqa: E402
from nrw import editor, lokasi, paket, pasang, project, rob, screen  # noqa: E402
from nrw.common import Ctx, WorkbenchError, list_projects, load_config  # noqa: E402


@pytest.fixture(autouse=True)
def tanpa_env(monkeypatch):
    for n in ("AURNAL_PROYEK", "SEMANTIC_SCHOLAR_API_KEY", "NRW_CONTACT_EMAIL"):
        monkeypatch.delenv(n, raising=False)


@pytest.fixture
def sistem(tmp_path):
    """Salinan sistem seperti di D:\\Bisnis\\Aurnal, dengan isi pribadi di sekitarnya."""
    wb = tmp_path / "Bisnis" / "Aurnal"
    for rel in paket.berkas_sistem(WB):
        (wb / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(WB / rel, wb / rel)
    return wb


def buat_ctx(wb, jawab=(), root=None):
    jawab, tampil = list(jawab), []
    ctx = Ctx(root or lokasi.folder_proyek(wb), input_fn=lambda _: jawab.pop(0) if jawab else "", print_fn=lambda *a: tampil.append(" ".join(map(str, a))))
    ctx.wb_dir, ctx.config = wb.resolve(), load_config(wb)
    ctx.tampil = tampil
    return ctx


# ---------------------------------------------------------------- lokasi
def test_folder_proyek_bawaan_bersebelahan_dengan_sistem(sistem):
    assert lokasi.folder_proyek(sistem) == sistem.parent / "Aurnal Proyek"


def test_proyek_dibuat_di_folder_proyek_bukan_di_sistem(sistem):
    ctx = buat_ctx(sistem)
    assert lokasi.siapkan(ctx) and not lokasi.siapkan(ctx)
    p = project.create_project(ctx, "Uji topik")
    assert p.parent == sistem.parent / "Aurnal Proyek" and list_projects(ctx.root) == [p]
    assert (p / "05_OUTLINE" / "TABLE_EXTRACTION_F26B.csv").read_bytes() == (WB / "templates" / "TEMPLATE_EKSTRAKSI_TABEL_F26B.csv").read_bytes()
    assert "Acuan Format" not in (p / "00_PROJECT_BRIEF.md").read_text(encoding="utf-8")


def test_proyek_terakhir_dipakai_tetap_di_atas_setelah_disalin(tmp_path):
    for i, nama in enumerate(("lama", "baru")):
        log = tmp_path / f"Jurnal Narrative Review - {nama}" / "10_QA" / "workbench_log.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("{}")
        os.utime(log, (1000 + i, 1000 + i))
    os.utime(tmp_path / "Jurnal Narrative Review - lama", (9999, 9999))      # tanggal folder berubah saat disalin
    tua = tmp_path / "Jurnal Narrative Review - tua" / "CHECKPOINT.md"        # proyek tanpa log
    tua.parent.mkdir()
    tua.write_text("x")
    os.utime(tua, (500, 500))
    assert [p.name.split(" - ")[1] for p in list_projects(tmp_path)] == ["baru", "lama", "tua"]


def test_ganti_lokasi_tersimpan_dan_bisa_kembali_ke_bawaan(sistem, tmp_path):
    ctx = buat_ctx(sistem, ["2", f'"{tmp_path / "Lain"}"'])
    lokasi.atur(ctx)
    assert ctx.root == tmp_path / "Lain" and ctx.root.is_dir() and lokasi.folder_proyek(sistem) == tmp_path / "Lain"
    lokasi.pakai(ctx, lokasi.bawaan(sistem))
    assert "folder_proyek" not in json.loads((sistem / "config" / "lokal.json").read_text(encoding="utf-8"))


def test_folder_proyek_tidak_boleh_di_dalam_sistem(sistem):
    ctx = buat_ctx(sistem)
    for f in (sistem, sistem / "proyek"):
        with pytest.raises(WorkbenchError, match="di dalam folder sistem"):
            lokasi.pakai(ctx, f)
    with pytest.raises(WorkbenchError, match="alamat folder lengkap"):
        lokasi.pakai(ctx, Path("proyek"))


def test_pengaturan_komputer_disimpan_di_lokal_bukan_di_bawaan(sistem):
    awal = (sistem / "config" / "aurnal_config.json").read_bytes()
    ctx = buat_ctx(sistem)
    screen._tulis_config(ctx, {"ollama_model": "model-uji"})
    assert (sistem / "config" / "aurnal_config.json").read_bytes() == awal
    assert load_config(sistem)["ollama_model"] == "model-uji" == ctx.config["ollama_model"]


def test_lokal_rusak_tidak_menghentikan_program(sistem):
    (sistem / "config" / "lokal.json").write_text("{rusak", encoding="utf-8")
    assert load_config(sistem)["http_retries"] == 2 and lokasi.folder_proyek(sistem) == lokasi.bawaan(sistem)


def test_cadangan_berkas_sistem_tidak_masuk_proyek(sistem):
    ctx = buat_ctx(sistem)
    ctx.root.mkdir()
    f = sistem / "logs" / "DEPENDENCY_REPORT.md"
    ctx.write_text(f, "lama")
    ctx.write_text(f, "baru")
    assert not list(ctx.root.rglob("*")) and list((sistem / "logs" / "cadangan").rglob("DEPENDENCY_REPORT.md"))


def test_pdf_tetap_ditemukan_setelah_proyek_dipindah(tmp_path):
    p = tmp_path / "proyek"
    (p / "03_SOURCES" / "DOWNLOADED_OA").mkdir(parents=True)
    pdf = p / "03_SOURCES" / "DOWNLOADED_OA" / "Wen_2024_R1.pdf"
    pdf.write_bytes(b"%PDF")
    (p / "03_SOURCES" / "OA_DOWNLOAD_LOG.csv").write_text(
        "record_id,result,path\nR1,downloaded,D:\\Lama\\proyek\\03_SOURCES\\DOWNLOADED_OA\\Wen_2024_R1.pdf\nR2,downloaded,D:\\Lama\\x.pdf\n", encoding="utf-8")
    from nrw import berkas
    assert berkas.indeks_pdf(p) == {"R1": pdf}


# ---------------------------------------------------------------- ZIP
def isi_pribadi(wb):
    for rel in ("logs/workbench_log.jsonl", "config/lokal.json", "config/terjemahan_cache.json", "RILIS/lama.zip", "PRIBADI/naskah.docx",
                "catatan saya.txt", "nrw/__pycache__/x.pyc", "nrw/salinan.py.bak", "dokumen/naskah.docx", "desktop.ini", "Aurnal.lnk"):
        (wb / rel).parent.mkdir(parents=True, exist_ok=True)
        (wb / rel).write_text("{}", encoding="utf-8")


def alat_tiruan(wb):
    for rel in ("tesseract/tesseract.exe", "tesseract/lib.dll", "tesseract/tessdata/eng.traineddata", "tesseract/tessdata/script/Latin.traineddata", "tesseract/lstmtraining.exe",
                "poppler/p-1/Library/bin/pdftotext.exe", "poppler/p-1/Library/include/a.h", "poppler/p-1/share/poppler/COPYING",
                "ghostscript/gs1/bin/gswin64c.exe", "ghostscript/gs1/Resource/Font/a", "ghostscript/gs1/doc/manual.pdf", "ghostscript/gs1/doc/COPYING"):
        (wb / "tools" / rel).parent.mkdir(parents=True, exist_ok=True)
        (wb / "tools" / rel).write_text("x")


def test_zip_ringan_hanya_berisi_berkas_berizin(sistem):
    isi_pribadi(sistem)
    alat_tiruan(sistem)
    r = paket.buat(buat_ctx(sistem), lengkap=False)
    nama = zipfile.ZipFile(r["zip"]).namelist()
    assert r["zip"].name == f"Aurnal-{aurnal.__version__}-ringan.zip" and r["berkas"] == len(nama)
    assert all(n.startswith("Aurnal/") for n in nama) and {"Aurnal/aurnal.py", "Aurnal/PASANG_AURNAL.bat", "Aurnal/README.md"} <= set(nama)
    assert not [n for n in nama if any(k in n for k in ("lokal", "logs", "RILIS", "PRIBADI", "catatan", "pycache", ".bak", "naskah.docx", "tools", "desktop", ".lnk", "cache"))]


def test_zip_lengkap_membawa_alat_yang_dipakai_saja(sistem):
    alat_tiruan(sistem)
    nama = {n[len("Aurnal/tools/"):] for n in zipfile.ZipFile(paket.buat(buat_ctx(sistem), lengkap=True)["zip"]).namelist() if n.startswith("Aurnal/tools/")}
    assert nama == {"tesseract/tesseract.exe", "tesseract/lib.dll", "tesseract/tessdata/eng.traineddata", "poppler/p-1/Library/bin/pdftotext.exe",
                    "poppler/p-1/share/poppler/COPYING", "ghostscript/gs1/bin/gswin64c.exe", "ghostscript/gs1/Resource/Font/a", "ghostscript/gs1/doc/COPYING"}


@pytest.mark.parametrize("isi", ["KUNCI = 'rahasia-abc-123'", "ghp_" + "a1B2" * 10, "C:\\Us" + "ers\\budi\\Documents"])
def test_zip_ditolak_bila_ada_data_pribadi(sistem, monkeypatch, isi):
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "rahasia-abc-123")
    (sistem / "nrw" / "tambahan.py").write_text(f"# {isi}\n", encoding="utf-8")
    with pytest.raises(WorkbenchError, match="tambahan.py") as e:
        paket.buat(buat_ctx(sistem), lengkap=False)
    assert "rahasia-abc" not in str(e.value) and not (sistem / "RILIS").exists()


def test_zip_lengkap_tanpa_folder_tools_memberi_arahan(sistem):
    with pytest.raises(WorkbenchError, match="ZIP ringan"):
        paket.buat(buat_ctx(sistem), lengkap=True)


def test_keduanya_tanpa_tools_tetap_membuat_zip_ringan(sistem):
    r = paket.menu(buat_ctx(sistem), "keduanya")
    assert [x["zip"].name.split("-")[-1] for x in r] == ["ringan.zip"]


def test_menu_zip_dan_hasil_ekstrak_bisa_dijalankan(sistem, tmp_path):
    ctx = buat_ctx(sistem, ["2"])
    r = paket.menu(ctx)
    zipfile.ZipFile(r[0]["zip"]).extractall(tmp_path / "Laptop lain")
    baru = tmp_path / "Laptop lain" / "Aurnal"
    (baru / "config" / "lokal.json").write_text('{"ikon_ditanya": true}', encoding="utf-8")
    h = subprocess.run([sys.executable, str(baru / "aurnal.py")], input="0\n", capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"))
    assert h.returncode == 0, h.stderr
    assert "Proyek baru" in h.stdout and (tmp_path / "Laptop lain" / "Aurnal Proyek").is_dir()


@pytest.mark.skipif(not shutil.which("git"), reason="git tidak ada")
def test_gitignore_sama_dengan_isi_zip(sistem):
    """Yang masuk GitHub harus persis sama dengan isi ZIP ringan."""
    isi_pribadi(sistem)
    alat_tiruan(sistem)
    for f in ("dokumen/naskah.docx", "nrw/salinan.py.bak"):
        (sistem / f).unlink()
    subprocess.run(["git", "init", "-q"], cwd=sistem, check=True)
    h = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-o", "--exclude-standard"], cwd=sistem, capture_output=True, text=True, check=True)
    assert sorted(h.stdout.split("\n")[:-1]) == sorted(paket.berkas_sistem(sistem))


# ---------------------------------------------------------------- pemasangan dan ikon
def test_pasang_tidak_memasang_tanpa_persetujuan(sistem, monkeypatch):
    dipanggil = []
    monkeypatch.setattr(pasang, "py_module_available", lambda n: False)
    monkeypatch.setattr(pasang.subprocess, "run", lambda *a, **k: dipanggil.append(a))
    ctx = buat_ctx(sistem, ["T"])
    assert pasang.pasang_pustaka(ctx) == ["pymupdf", "ocrmypdf", "scikit-learn"] and not dipanggil


def test_pasang_lanjut_walau_satu_pustaka_gagal(sistem, monkeypatch):
    ada = set()

    def run(cmd, **k):
        nama = cmd[-1]
        if nama != "ocrmypdf":
            ada.add({"pymupdf": "fitz", "scikit-learn": "sklearn"}[nama])
        return subprocess.CompletedProcess(cmd, 1 if nama == "ocrmypdf" else 0)
    monkeypatch.setattr(pasang, "py_module_available", lambda n: n in ada)
    monkeypatch.setattr(pasang.subprocess, "run", run)
    ctx = buat_ctx(sistem)
    assert pasang.pasang_pustaka(ctx) == ["ocrmypdf"] and any("ocrmypdf belum terpasang" in x for x in ctx.tampil)


def test_pemasangan_penuh_membuat_folder_proyek(sistem, monkeypatch):
    monkeypatch.setattr(pasang, "py_module_available", lambda n: True)
    ctx = buat_ctx(sistem)
    assert pasang.jalankan(ctx) == 0 and (sistem.parent / "Aurnal Proyek").is_dir()
    teks = "\n".join(ctx.tampil)
    assert all(f"LANGKAH {i} DARI 4" in teks for i in range(1, 5)) and load_config(sistem)["ikon_ditanya"]


def test_ikon_hanya_ditawarkan_sekali(sistem, monkeypatch):
    monkeypatch.setattr(editor, "di_windows", lambda: True)
    dibuat = []
    monkeypatch.setattr(pasang, "buat_ikon", lambda c: dibuat.append(1) or (True, "ok"))
    for _ in range(2):
        pasang.tawarkan_ikon(buat_ctx(sistem))
    assert dibuat == [1]


@pytest.mark.parametrize("ada,kode", [(True, 0), (False, 0), (True, 1)])
def test_ikon_diperiksa_setelah_dibuat(sistem, monkeypatch, ada, kode):
    import base64
    lnk = sistem.parent / "Desktop" / "Aurnal.lnk"
    lnk.parent.mkdir()
    if ada:
        lnk.write_bytes(b"x")
    monkeypatch.setattr(editor, "di_windows", lambda: True)
    monkeypatch.setattr(pasang, "_ikon_folder", lambda wb: None)
    monkeypatch.setattr(pasang.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, kode, base64.b64encode(str(lnk).encode()).decode() + "\n", "ditolak\n"))
    ok, pesan = pasang.buat_ikon(buat_ctx(sistem))
    assert ok is (ada and kode == 0), pesan


def test_menu_utama_memuat_semua_perintah():
    assert set(aurnal.MENU) == set(aurnal.NOMOR_DARI_CMD) and set(aurnal.MENU) - {"ganti-proyek"} <= set(aurnal.COMMANDS)
    analisis = next(c for j, _, c in aurnal.GRUP_MENU if j == "ANALISIS")
    assert analisis[0] == "extract-data" and analisis.index("extract-data") < analisis.index("rob") and analisis[-1] == "lanjut"
