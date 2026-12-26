"""Kanvas kecil untuk diagram: satu gambar ditulis ke SVG (pustaka standar) dan ke PNG (lewat PyMuPDF bila ada). Tidak memerlukan R."""
from __future__ import annotations

import os
from pathlib import Path
from xml.sax.saxutils import escape

# Lebar huruf Helvetica per 1000 satuan; cukup untuk membungkus teks tanpa pustaka tambahan.
_SEMPIT, _LEBAR = set("iljtfrI.,:;!'|()[] /"), set("mwMW@%")
_FONT_WINDOWS = (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf")


def lebar_teks(teks: str, ukuran: float, tebal: bool = False) -> float:
    n = sum(0.29 if c in _SEMPIT else 0.86 if c in _LEBAR else 0.68 if c.isupper() else 0.55 for c in teks)
    return n * ukuran * (1.06 if tebal else 1.0)


def bungkus(teks: str, lebar: float, ukuran: float, tebal: bool = False) -> list[str]:
    baris = []
    for bagian in str(teks).split("\n"):
        depan = "   " if bagian.startswith("   ") else ""
        kini = ""
        for kata in bagian.strip().split(" "):
            calon = f"{kini} {kata}" if kini else depan + kata
            if kini and lebar_teks(calon, ukuran, tebal) > lebar:
                baris.append(kini)
                kini = depan * 2 + kata
            else:
                kini = calon
        baris.append(kini)
    return baris


class Kanvas:
    def __init__(self, lebar: float, tinggi: float):
        self.w, self.h, self.isi = lebar, tinggi, []

    def kotak(self, x, y, w, h, isi="#FFFFFF", garis="#333333", tebal=1.0, sudut=0.0):
        self.isi.append(("kotak", x, y, w, h, isi, garis, tebal, sudut))

    def bulat(self, x, y, r, isi, garis="#FFFFFF"):
        self.isi.append(("bulat", x, y, r, isi, garis))

    def garis(self, x1, y1, x2, y2, warna="#333333", tebal=1.2):
        self.isi.append(("garis", x1, y1, x2, y2, warna, tebal))

    def segitiga(self, titik, warna="#333333"):
        self.isi.append(("segitiga", titik, warna))

    def panah(self, x1, y1, x2, y2, warna="#333333", tebal=1.2, kepala=7.0):
        """Panah lurus mendatar atau tegak."""
        if abs(y1 - y2) < 0.01:
            a = 1 if x2 > x1 else -1
            self.garis(x1, y1, x2 - a * kepala, y2, warna, tebal)
            self.segitiga([(x2, y2), (x2 - a * kepala, y2 - kepala / 2), (x2 - a * kepala, y2 + kepala / 2)], warna)
        else:
            a = 1 if y2 > y1 else -1
            self.garis(x1, y1, x2, y2 - a * kepala, warna, tebal)
            self.segitiga([(x2, y2), (x2 - kepala / 2, y2 - a * kepala), (x2 + kepala / 2, y2 - a * kepala)], warna)

    def teks(self, x, y, s, ukuran=10.0, tebal=False, warna="#111111", rata="kiri", putar=False):
        """y = garis dasar huruf. rata: kiri, tengah, kanan. putar = dibaca dari bawah ke atas."""
        self.isi.append(("teks", x, y, str(s), ukuran, tebal, warna, rata, putar))

    def paragraf(self, x, y, baris, ukuran=10.0, jarak=1.32, **k):
        for i, b in enumerate(baris):
            self.teks(x, y + ukuran * (0.8 + i * jarak), b.replace("   ", "\u00a0\u00a0\u00a0"), ukuran, **k)

    # -------------------------------------------------------- keluaran
    def svg(self) -> str:
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w:.0f}" height="{self.h:.0f}" viewBox="0 0 {self.w:.0f} {self.h:.0f}" '
             'font-family="Arial, Helvetica, sans-serif">', '<rect width="100%" height="100%" fill="#FFFFFF"/>']
        for b in self.isi:
            if b[0] == "kotak":
                _, x, y, w, h, isi, garis, t, r = b
                o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{isi}" stroke="{garis}" stroke-width="{t}"/>')
            elif b[0] == "bulat":
                o.append(f'<circle cx="{b[1]:.1f}" cy="{b[2]:.1f}" r="{b[3]}" fill="{b[4]}" stroke="{b[5]}"/>')
            elif b[0] == "garis":
                o.append(f'<line x1="{b[1]:.1f}" y1="{b[2]:.1f}" x2="{b[3]:.1f}" y2="{b[4]:.1f}" stroke="{b[5]}" stroke-width="{b[6]}"/>')
            elif b[0] == "segitiga":
                o.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in b[1])}" fill="{b[2]}"/>')
            else:
                _, x, y, s, u, tebal, warna, rata, putar = b
                a = {"kiri": "start", "tengah": "middle", "kanan": "end"}[rata]
                o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{u}" fill="{warna}" text-anchor="{a}"{" font-weight=" + chr(34) + "bold" + chr(34) if tebal else ""}'
                         f'{f" transform={chr(34)}rotate(-90 {x:.1f} {y:.1f}){chr(34)}" if putar else ""}>{escape(s)}</text>')
        return "\n".join(o + ["</svg>"]) + "\n"

    def png(self, out: Path, dpi: int = 300) -> bool:
        """Tulis PNG 300 dpi. False bila PyMuPDF tidak ada; SVG-nya tetap bisa dipakai di Word."""
        from .common import modul_pdf
        fitz = modul_pdf()
        if fitz is None:
            return False

        def w(hex_):
            return tuple(int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
        d = fitz.open()
        h = d.new_page(width=self.w, height=self.h)
        fonts = {}
        for tebal in (False, True):
            f = _FONT_WINDOWS[tebal]
            fonts[tebal] = fitz.Font(fontfile=f) if os.path.exists(f) else fitz.Font("hebo" if tebal else "helv")
        for b in self.isi:
            if b[0] == "teks":
                _, x, y, s, u, tebal, warna, rata, putar = b
                lebar = fonts[tebal].text_length(s, u)
                geser = {"kiri": 0, "tengah": lebar / 2, "kanan": lebar}[rata]
                tw = fitz.TextWriter(h.rect, color=w(warna))
                titik = fitz.Point(x, y)
                tw.append(fitz.Point(x - geser, y), s, font=fonts[tebal], fontsize=u)
                tw.write_text(h, morph=(titik, fitz.Matrix(90)) if putar else None)
                continue
            sh = h.new_shape()
            if b[0] == "kotak":
                _, x, y, lw, t, isi, garis, tb, r = b
                sh.draw_rect(fitz.Rect(x, y, x + lw, y + t), radius=min(0.5, r / min(lw, t)) if r else None)
                sh.finish(fill=w(isi), color=w(garis), width=tb)
            elif b[0] == "bulat":
                sh.draw_circle(fitz.Point(b[1], b[2]), b[3])
                sh.finish(fill=w(b[4]), color=w(b[5]), width=0.8)
            elif b[0] == "garis":
                sh.draw_line(fitz.Point(b[1], b[2]), fitz.Point(b[3], b[4]))
                sh.finish(color=w(b[5]), width=b[6])
            else:
                sh.draw_polyline([fitz.Point(*t) for t in b[1]])
                sh.finish(fill=w(b[2]), color=w(b[2]), width=0.5, closePath=True)
            sh.commit()
        h.get_pixmap(dpi=dpi, alpha=False).save(str(out))
        return True

    def simpan(self, dasar: Path, dpi: int = 300) -> list[Path]:
        """Tulis <dasar>.svg dan, bila bisa, <dasar>.png. PNG lebih dulu di daftar."""
        dasar = Path(dasar)
        dasar.parent.mkdir(parents=True, exist_ok=True)
        hasil = []
        svg, png = dasar.with_name(dasar.name + ".svg"), dasar.with_name(dasar.name + ".png")
        svg.write_text(self.svg(), encoding="utf-8")
        try:
            if self.png(png, dpi):
                hasil.append(png)
        except (OSError, RuntimeError, ValueError):
            pass
        return hasil + [svg]
