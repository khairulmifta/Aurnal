# -*- coding: utf-8 -*-
"""Tampilan konsol: warna, kotak judul, menu berkelompok. Aman untuk CMD Windows dan keluaran tanpa terminal.

Warna hanya dipakai bila keluaran adalah terminal (TTY) dan NO_COLOR tidak diset.
Garis dan balok memakai karakter yang ada di font konsol Windows; bila konsol tidak mendukung UTF-8, dipakai ASCII."""
from __future__ import annotations

import os
import shutil
import sys
import textwrap

_AKTIF = None  # None = belum diperiksa


def init_konsol() -> None:
    """Aktifkan warna ANSI dan kode halaman UTF-8 di Windows 10+. Aman dipanggil berulang."""
    global _AKTIF
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            handle = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint()
            if k32.GetConsoleMode(handle, ctypes.byref(mode)):
                k32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
            k32.SetConsoleOutputCP(65001)
        except Exception:  # noqa: BLE001 - konsol lama: lanjut tanpa warna
            pass
    _AKTIF = None


def warna_aktif() -> bool:
    global _AKTIF
    if _AKTIF is None:
        _AKTIF = bool(sys.stdout.isatty()) and not os.environ.get("NO_COLOR")
    return _AKTIF


_KODE = {"reset": "0", "bold": "1", "dim": "2", "merah": "31", "hijau": "32", "kuning": "33",
         "biru": "94", "magenta": "35", "cyan": "36", "abu": "90", "balik": "7"}


def warnai(teks: str, *gaya: str) -> str:
    if not warna_aktif() or not gaya:
        return teks
    kode = ";".join(_KODE[g] for g in gaya if g in _KODE)
    return f"\x1b[{kode}m{teks}\x1b[0m" if kode else teks


def lebar() -> int:
    return max(60, min(shutil.get_terminal_size((80, 24)).columns, 100))


def _utf8() -> bool:
    return (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "") in ("utf8", "utf8sig")


def _g(bagus: str, ascii_: str) -> str:
    return bagus if _utf8() else ascii_


def judul(teks: str) -> str:
    garis = _g("\u2550", "=") * lebar()
    return "\n".join(["", warnai(garis, "cyan"), warnai(f"  {teks}", "bold"), warnai(garis, "cyan")])


def logo() -> str:
    """Nama program dalam huruf balok dua baris. Tanpa UTF-8: tulisan biasa."""
    if not _utf8():
        return "\n  A U R N A L"
    atas = "\u2584\u2580\u2588 \u2588 \u2588 \u2588\u2580\u2588 \u2588\u2584 \u2588 \u2584\u2580\u2588 \u2588"
    bawah = "\u2588\u2580\u2588 \u2588\u2584\u2588 \u2588\u2580\u2584 \u2588 \u2580\u2588 \u2588\u2580\u2588 \u2588\u2584\u2584"
    return "\n" + "\n".join("  " + warnai(b, "bold", "cyan") for b in (atas, bawah))


def bagian(teks: str) -> str:
    g = _g("\u2500", "-")
    return "\n" + warnai(f"{g * 2} {teks} " + g * max(0, lebar() - len(teks) - 4), "bold", "biru")


def langkah(nomor: int, total: int, teks: str, deskripsi: str = "") -> str:
    """Kepala satu langkah: 'LANGKAH 2 DARI 4 | Ekstraksi data' dan satu kalimat penjelasan."""
    kepala = warnai(f" LANGKAH {nomor} DARI {total} ", "bold", "balik") + warnai(f"  {teks}", "bold")
    garis = warnai(_g("\u2500", "-") * lebar(), "biru")
    return "\n".join(["", garis, kepala] + ([redup(b) for b in bungkus(deskripsi, " ")] if deskripsi else []) + [garis])


def bungkus(teks: str, depan: str = "    ", lanjut: str | None = None) -> list:
    return textwrap.wrap(teks, width=lebar() - 2, initial_indent=depan, subsequent_indent=depan if lanjut is None else lanjut) or [""]


def arahan(judul_: str, butir: list) -> str:
    """Daftar langkah bernomor untuk pengguna."""
    baris = ["", warnai(f"  {judul_}", "bold", "magenta")]
    for i, b in enumerate(butir, 1):
        baris += bungkus(b, f"   {i}. ", "      ")
    return "\n".join(baris)


def tombol(daftar: list) -> str:
    """Baris tombol: [('Enter', 'cek ulang'), ('S', 'simpan')]."""
    isi, baris = [], []
    panjang = 0
    for k, arti in daftar:
        n = len(k) + len(arti) + 5
        if isi and panjang + n > lebar() - 12:
            baris.append("   ".join(isi))
            isi, panjang = [], 0
        isi.append(f"{warnai(f'[{k}]', 'bold', 'cyan')} {redup(arti)}")
        panjang += n
    baris.append("   ".join(isi))
    return "\n".join([""] + [("  Tombol  " if i == 0 else "          ") + b for i, b in enumerate(baris)])


def kemajuan(selesai: int, total: int, panjang: int = 20) -> str:
    isi = round(panjang * selesai / total) if total else 0
    return warnai(_g("\u2588", "#") * isi, "hijau") + redup(_g("\u2591", "-") * (panjang - isi)) + f" {selesai}/{total}"


def titik(keadaan: str) -> str:
    """Penanda status. Artinya selalu ditulis juga dengan kata, supaya jelas tanpa warna."""
    return warnai(_g("\u25cf", "*") if keadaan != "belum" else _g("\u25cb", "o"), {"selesai": "hijau", "berjalan": "kuning"}.get(keadaan, "abu"))


def kartu(nomor: str, nama: str, kanan: str, baris: list, terpilih: bool = False) -> str:
    """Satu pilihan dengan keterangan: nama tebal, info singkat di kanan, lalu penjelasan."""
    tanda = warnai("  (terakhir dipakai)", "hijau") if terpilih else ""
    atas = f"  {warnai(f'[{nomor}]', 'bold', 'cyan')} {warnai(nama, 'bold')}{tanda}"
    polos = len(f"  [{nomor}] {nama}") + (len("  (terakhir dipakai)") if terpilih else 0)
    if kanan:
        atas += " " * max(2, lebar() - polos - len(kanan) - 2) + warnai(kanan, "cyan")
    return "\n".join(["", atas] + [redup(x) if i else x for i, b in enumerate(baris) for x in bungkus(b, "      ")])


def sukses(teks: str) -> str:
    return warnai("[OK] ", "hijau", "bold") + teks


def peringatan(teks: str) -> str:
    return warnai("[!]  ", "kuning", "bold") + teks


def galat(teks: str) -> str:
    return warnai("[X]  ", "merah", "bold") + teks


def info(teks: str) -> str:
    return warnai("[i]  ", "cyan") + teks


def redup(teks: str) -> str:
    return warnai(teks, "abu")


def menu(baris: list, nomor_lebar: int = 2) -> list:
    """baris: ('#', judul kelompok) atau (kunci, nama) atau (kunci, nama, deskripsi). Mengembalikan daftar string siap cetak."""
    keluar = []
    kolom = max([len(b[1]) for b in baris if len(b) > 2 and b[0] != "#"] or [0]) + 2
    for b in baris:
        kunci, teks, ket = b[0], b[1], (b[2] if len(b) > 2 else "")
        if kunci == "#":
            keluar.append("\n" + warnai(f"  {teks}", "bold", "magenta") + (f"  {redup(ket)}" if ket else ""))
            continue
        if not kunci and not teks:
            keluar.append("")
            continue
        nomor = warnai(f"[{kunci:>{nomor_lebar}}]", "bold", "cyan") if kunci else " " * (nomor_lebar + 2)
        if ket:
            depan = nomor_lebar + 6 + kolom
            isi = textwrap.wrap(ket, width=max(20, lebar() - depan - 1)) or [""]
            keluar.append(f"  {nomor}  {warnai(teks.ljust(kolom), 'bold')}{redup(isi[0])}")
            keluar += [" " * depan + redup(x) for x in isi[1:]]
        else:
            keluar.append(f"  {nomor}  {teks}")
    return keluar


def tabel(header: list, baris: list) -> list:
    """Tabel teks rata kiri dengan garis pemisah. Mengembalikan daftar string."""
    kolom = len(header)
    lebar_kol = [len(str(h)) for h in header]
    for b in baris:
        for i in range(kolom):
            lebar_kol[i] = max(lebar_kol[i], len(str(b[i])))
    def satu(sel):
        return "  " + "  ".join(str(sel[i]).ljust(lebar_kol[i]) for i in range(kolom)).rstrip()
    garis = "  " + "  ".join("-" * lebar_kol[i] for i in range(kolom))
    return [warnai(satu(header), "bold"), garis] + [satu(b) for b in baris]


def entri(ke: int, total: int, judul_: str, info_: str = "", isi: str = "", maks: int = 0) -> str:
    """Satu studi dengan pembatas jelas: nomor urut, judul tebal, keterangan, lalu abstrak yang dibungkus rapi."""
    kepala = f" {ke} dari {total} "
    baris = ["", warnai(_g("\u2501", "=") * 3 + kepala + _g("\u2501", "=") * max(0, lebar() - len(kepala) - 3), "cyan")]
    baris += [warnai(b, "bold") for b in bungkus(judul_ or "(tanpa judul)", "  ")]
    if info_:
        baris += [redup(b) for b in bungkus(info_, "  ")]
    if isi:
        potong = isi if not maks or len(isi) <= maks else isi[:maks].rsplit(" ", 1)[0] + " ..."
        baris += [""] + bungkus(potong, "  ")
    return "\n".join(baris + [warnai(_g("\u2500", "-") * lebar(), "abu")])
