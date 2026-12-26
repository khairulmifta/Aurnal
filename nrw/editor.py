"""Buka dan tutup berkas kerja di VS Code (atau Notepad), dan urusan clipboard. Khusus Windows; di sistem lain tidak berbuat apa-apa.

Cara menutup tab dengan aman:
  1. Berkasnya dibuka lagi lewat `code -r`, sehingga tab itu pasti menjadi tab aktif.
  2. Program menunggu sampai judul jendela editor memuat nama berkas itu.
  3. Tombol tutup hanya dikirim bila jendela TERDEPAN benar-benar editor dengan judul itu. Bila tidak, program tidak menekan apa pun,
     supaya tab browser atau aplikasi lain tidak ikut tertutup.
  4. Tab yang belum disimpan (bertanda titik di judul) tidak pernah ditutup.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

EDITOR = {"code.exe", "code - insiders.exe", "cursor.exe", "vscodium.exe", "windsurf.exe"}
NOTEPAD = {"notepad.exe"}
# Berkas buatan program. Hanya tab dengan nama seperti ini yang boleh dirapikan otomatis.
BERKAS_PROGRAM = re.compile(r"(?:PROMPT|JAWABAN)_(?:RISIKO|EKSTRAKSI|TEMA|DRAF|NASKAH|GABUNGAN|UJI|SARING|DESAIN)[\w-]*\.(?:md|txt|json)")
TANDA_BELUM_SIMPAN = ("\u25cf", "*")
TUNGGU_AKTIF_S = 6.0
TUNGGU_TUTUP_S = 2.0
JEDA_S = 0.15


def di_windows() -> bool:
    return sys.platform.startswith("win")


# ------------------------------------------------------------ jendela Windows (ctypes, tanpa paket tambahan)
class JendelaWindows:
    """Lapisan tipis ke user32/kernel32. Dipisah supaya logikanya bisa diuji tanpa Windows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c, self.w = ctypes, wintypes
        u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsIconic.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.GetConsoleWindow.restype = wintypes.HWND
        self.u, self.k = u, k
        self._tipe_enum = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = [self._tipe_enum, wintypes.LPARAM]

    def judul(self, h) -> str:
        n = self.u.GetWindowTextLengthW(h)
        buf = self.c.create_unicode_buffer(n + 2)
        self.u.GetWindowTextW(h, buf, n + 2)
        return buf.value

    def proses(self, h) -> str:
        pid = self.w.DWORD()
        self.u.GetWindowThreadProcessId(h, self.c.byref(pid))
        ph = self.k.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not ph:
            return ""
        try:
            n = self.w.DWORD(1024)
            buf = self.c.create_unicode_buffer(1024)
            ok = self.k.QueryFullProcessImageNameW(ph, 0, buf, self.c.byref(n))
            return buf.value.rsplit("\\", 1)[-1].lower() if ok else ""
        finally:
            self.k.CloseHandle(ph)

    def semua(self) -> list:
        hasil = []

        def tampung(h, _):
            if self.u.IsWindowVisible(h):
                hasil.append(h)
            return True
        self.u.EnumWindows(self._tipe_enum(tampung), 0)
        return hasil

    def depan(self):
        return self.u.GetForegroundWindow()

    def ke_depan(self, h) -> None:
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 9)                                 # SW_RESTORE
        if not self.u.SetForegroundWindow(h) or self.depan() != h:
            self.u.keybd_event(0x12, 0, 0, 0)                       # Alt sesaat: Windows lalu mengizinkan pindah fokus
            self.u.SetForegroundWindow(h)
            self.u.keybd_event(0x12, 0, 2, 0)

    def tekan_ctrl(self, vk: int) -> None:
        self.u.keybd_event(0x11, 0, 0, 0)
        self.u.keybd_event(vk, 0, 0, 0)
        self.u.keybd_event(vk, 0, 2, 0)
        self.u.keybd_event(0x11, 0, 2, 0)

    def konsol(self):
        return self.k.GetConsoleWindow()


def _jendela() -> Optional[JendelaWindows]:
    if not di_windows():
        return None
    try:
        return JendelaWindows()
    except (OSError, AttributeError):
        return None


def _perintah_code() -> Optional[str]:
    return shutil.which("code") if di_windows() else None


def _tampilkan(berkas: Path) -> bool:
    """Jadikan berkas sebagai tab aktif di jendela VS Code yang sudah ada. False bila VS Code tidak ada."""
    kode = _perintah_code()
    if not kode:
        return False
    try:
        subprocess.Popen([kode, "-r", str(berkas)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def _cari(j, nama: str):
    """Jendela editor yang tab aktifnya bernama `nama`."""
    for h in j.semua():
        if nama in j.judul(h) and j.proses(h) in EDITOR | NOTEPAD:
            return h
    return None


def _tunggu(syarat, batas: float, jeda: float):
    akhir = time.time() + batas
    while True:
        hasil = syarat()
        if hasil or time.time() >= akhir:
            return hasil
        time.sleep(jeda)


def _belum_simpan(judul: str) -> bool:
    return judul.lstrip().startswith(TANDA_BELUM_SIMPAN)


def _tutup_aktif(j, h, nama: str, jeda: float) -> str:
    """Tutup tab aktif `nama` di jendela h. Kembalikan '' bila berhasil, atau alasan bila tidak."""
    if _belum_simpan(j.judul(h)):
        return "belum disimpan"
    for vk in ((0x73, 0x57) if j.proses(h) in EDITOR else (0x57,)):   # Ctrl+F4, lalu Ctrl+W; Notepad: Ctrl+W
        if j.depan() != h:
            j.ke_depan(h)
            _tunggu(lambda: j.depan() == h, 1.0, jeda)
        if j.depan() != h:
            return "jendela editor tidak bisa dibawa ke depan"
        if nama not in j.judul(h):
            return ""
        j.tekan_ctrl(vk)
        if _tunggu(lambda: nama not in j.judul(h), TUNGGU_TUTUP_S, jeda):
            return ""
    return "editor tidak menanggapi perintah tutup"


def tutup_tab(berkas: list, j=None, tampilkan=None, jeda: float = JEDA_S, rapikan: bool = True) -> dict:
    """Tutup tab berkas satu per satu, lalu rapikan tab PROMPT/JAWABAN lama yang ikut muncul.
    Kembalikan {"tutup": [nama], "gagal": {nama: alasan}}. Tidak pernah melempar galat."""
    hasil: dict = {"tutup": [], "gagal": {}}
    j = j or _jendela()
    if j is None:
        return hasil
    tampilkan = tampilkan or _tampilkan
    asal = j.depan()
    asal_editor = bool(asal) and j.proses(asal) in EDITOR | NOTEPAD
    h = None
    try:
        for b in (Path(x) for x in berkas):
            if not _cari(j, b.name):
                if not b.exists() or not tampilkan(b):
                    continue
            h = _tunggu(lambda: _cari(j, b.name), TUNGGU_AKTIF_S, jeda)
            if not h:
                hasil["gagal"][b.name] = "tab tidak ditemukan"
                continue
            alasan = _tutup_aktif(j, h, b.name, jeda)
            if alasan:
                hasil["gagal"][b.name] = alasan
            else:
                hasil["tutup"].append(b.name)
        for _ in range(40 if rapikan and h else 0):                 # sisa tab dari sesi sebelumnya
            m = BERKAS_PROGRAM.search(j.judul(h))
            if not m or _belum_simpan(j.judul(h)) or _tutup_aktif(j, h, m.group(0), jeda):
                break
            hasil["tutup"].append(m.group(0))
        tujuan = j.konsol() if asal_editor else asal                # kembali ke tempat pengguna bekerja
        if tujuan and j.depan() != tujuan:
            j.ke_depan(tujuan)
    except Exception as e:  # noqa: BLE001 - urusan tampilan tidak boleh menghentikan penyimpanan data
        hasil["gagal"]["(sistem)"] = f"{type(e).__name__}: {e}"
    return hasil


# ------------------------------------------------------------ buka berkas dan folder
def buka(path: Path) -> bool:
    """Buka dengan aplikasi bawaan Windows (Excel, Word, Explorer)."""
    if not di_windows():
        return False
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    except OSError:
        return False


def buka_tab(*berkas: Path) -> None:
    """Buka berkas sebagai tab di jendela VS Code yang sudah ada. Tanpa VS Code: aplikasi bawaan."""
    for b in berkas:
        if _tampilkan(b):
            time.sleep(0.5)
        else:
            buka(b)


# ------------------------------------------------------------ clipboard
def _powershell(perintah: str, **env) -> bool:
    if not di_windows():
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", perintah], timeout=30, capture_output=True, env=dict(os.environ, **env))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def salin_isi_berkas(berkas: Path) -> bool:
    """Salin isi berkas teks (UTF-8) ke clipboard. Tidak ada yang dikirim ke internet."""
    return _powershell("$ErrorActionPreference='Stop'; Get-Content -LiteralPath $env:NRW_BERKAS -Raw -Encoding UTF8 | Set-Clipboard", NRW_BERKAS=str(berkas))


def salin_teks(teks: str) -> bool:
    """Teks panjang dititipkan di berkas sementara, karena variabel lingkungan Windows dibatasi sekitar 32 ribu huruf."""
    if not di_windows():
        return False
    if len(teks) < 8000:
        return _powershell("$ErrorActionPreference='Stop'; Set-Clipboard -Value $env:NRW_TEKS", NRW_TEKS=teks)
    import tempfile
    f = Path(tempfile.gettempdir()) / "aurnal_clipboard.txt"
    f.write_text(teks, encoding="utf-8")
    return salin_isi_berkas(f)


def salin_berkas(berkas: list) -> bool:
    """Salin BERKASNYA (bukan isinya) ke clipboard, sehingga bisa ditempel sebagai lampiran dengan Ctrl+V."""
    return _powershell("$ErrorActionPreference='Stop'; Set-Clipboard -LiteralPath ($env:NRW_DAFTAR -split '\\|')", NRW_DAFTAR="|".join(str(b) for b in berkas))


def uji(folder: Path) -> tuple[bool, str]:
    """Buka lalu tutup satu berkas uji. Kembalikan (berhasil, penjelasan)."""
    if not di_windows():
        return False, "Uji ini hanya berjalan di Windows."
    if not _perintah_code():
        return False, "Perintah 'code' tidak ditemukan. Di VS Code tekan Ctrl+Shift+P, lalu pilih 'Shell Command: Install code command in PATH', atau pasang ulang dengan opsi 'Add to PATH'."
    f = folder / "JAWABAN_UJI_TAB.txt"
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text("Berkas uji. Tab ini akan tertutup sendiri.\n", encoding="utf-8")
    buka_tab(f)
    time.sleep(1.5)
    r = tutup_tab([f])
    if f.name in r["tutup"]:
        lain = len(r["tutup"]) - 1
        return True, "Tab uji terbuka dan tertutup sendiri." + (f" {lain} tab PROMPT/JAWABAN lama ikut dirapikan." if lain else "")
    return False, "Tab uji tidak tertutup: " + ("; ".join(r["gagal"].values()) or "alasan tidak diketahui") + "."
