# -*- coding: utf-8 -*-
"""Bantu revisi naskah: catatan skor GPTZero per versi, pemeriksa keutuhan, daftar kalimat kuning,
dan draf pernyataan penggunaan AI. Tidak mengubah naskah dan tidak menulis ulang kalimat."""
from __future__ import annotations

import csv
import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path

from .common import WorkbenchError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FOLDER = "catatan_revisi"
KOLOM = ["waktu", "naskah", "sidik_naskah", "laporan", "skor", "label", "model", "cocok_persen", "kalimat_kuning"]
KUNING, HIJAU = (0.96, 0.75, 0.31), (0.31, 0.79, 0.56)
PUSTAKA = re.compile(r"\s*(DAFTAR PUSTAKA|DAFTAR RUJUKAN|REFERENSI|REFERENCES)\W*", re.I)
ARAH = re.compile(r"\b(tidak|bukan|belum|tanpa|meningkat\w*|menurun\w*|menghambat|penurunan|peningkatan|lebih|kurang|"
                  r"signifikan|bermakna|dapat|mungkin|berpotensi|no|not|without|increas\w*|decreas\w*|higher|lower|may|might)\b")


# ---------------------------------------------------------------- DOCX
def _docx(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise WorkbenchError(f"Berkas tidak ditemukan: {path}")
    try:
        with zipfile.ZipFile(path) as z:
            body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise WorkbenchError(f"Bukan DOCX yang bisa dibaca: {path.name}") from e
    par, sel, miring, atas = [], [], [], []

    def teks(p):
        out = []
        for r in p.iter(W + "r"):
            t = "".join((x.text or "") if x.tag == W + "t" else " " for x in r if x.tag in (W + "t", W + "tab", W + "br"))
            rpr = r.find(W + "rPr")
            if rpr is not None and t.strip():
                i = rpr.find(W + "i")
                if i is not None and i.get(W + "val") not in ("0", "false"):
                    miring.extend(w.lower() for w in re.findall(r"[A-Za-z]{3,}", t))
                v = rpr.find(W + "vertAlign")
                if v is not None and v.get(W + "val") == "superscript":
                    atas.append(t.strip())
            out.append(t)
        return "".join(out)

    for el in body:
        if el.tag == W + "p":
            s = teks(el).strip()
            if s:
                par.append(s)
        elif el.tag == W + "tbl":
            sel.extend(" ".join(teks(p) for p in c.iter(W + "p")).strip() for c in el.iter(W + "tc"))
    i = next((i for i, s in enumerate(par) if PUSTAKA.fullmatch(s)), len(par))
    return {"isi": par[:i], "pustaka": par[i:], "sel": sel, "miring": miring, "atas": atas}


def periksa(asli: Path, baru: Path) -> list[str]:
    """Daftar perbedaan yang tidak boleh terjadi pada revisi gaya. Kosong = lolos."""
    def ukur(p):
        d = _docx(p)
        s = "\n".join(d["isi"] + d["pustaka"] + d["sel"])
        return {"angka": Counter(x.strip() for x in re.findall(r"\d+(?:[.,]\d+)*\s*%?", s)),
                "sitasi": Counter(re.findall(r"\[[\d,\s–-]+\]|\([^()]*(?:19|20)\d\d[a-z]?\)", s)) + Counter(d["atas"]),
                "istilah miring": Counter(d["miring"]),
                "kata arah dan negasi": Counter(ARAH.findall(s.lower())),
                "isi tabel": Counter(d["sel"]),
                "daftar pustaka": Counter(d["pustaka"])}
    a, b = ukur(asli), ukur(baru)
    beda = []
    for k in a:
        hilang, tambah = a[k] - b[k], b[k] - a[k]
        if hilang or tambah:
            ringkas = lambda c: ", ".join(f"{x[:60]!r}×{n}" for x, n in list(c.items())[:8]) or "-"
            beda.append(f"{k}: hilang {ringkas(hilang)} | tambah {ringkas(tambah)}")
    return beda


# ---------------------------------------------------------------- laporan GPTZero
def baca_laporan(pdf: Path) -> dict:
    pdf = Path(pdf)
    if not pdf.is_file():
        raise WorkbenchError(f"Laporan tidak ditemukan: {pdf}")
    try:
        import pymupdf
    except ImportError as e:
        raise WorkbenchError("Membaca laporan GPTZero perlu pustaka pymupdf (menu Pasang pelengkap).") from e
    with pymupdf.open(pdf) as d:
        if not d.page_count:
            raise WorkbenchError(f"PDF kosong: {pdf.name}")
        kepala = re.sub(r"\s", "", d[0].get_text())
        model = re.search(r"(\d{4}-\d\d-\d\d-(?:multilingual|base))", kepala)
        prob = re.search(r"(\d+)%", kepala)
        if not (model and prob and "AIProbability" in kepala):
            raise WorkbenchError(f"{pdf.name} tidak dikenali sebagai laporan GPTZero (atau formatnya baru).")
        lab = re.search(r"textis(HumanGenerated|AIGenerated|MixofAIandHuman)", kepala)
        teks, kuning = [], []
        for hal in d:
            teks.append(hal.get_text())
            kotak = []
            for g in hal.get_drawings():
                warna = g.get("fill")
                if warna and tuple(round(x, 2) for x in warna) == KUNING:
                    kotak.append((g["rect"], round(g.get("fill_opacity", 1) or 1, 4)))
            if not kotak:
                continue
            kata = hal.get_text("words")
            akhir = None
            for r, kuat in kotak:
                isi = " ".join(w[4] for w in kata if r.y0 - 1 <= (w[1] + w[3]) / 2 <= r.y1 + 1 and r.x0 - 1 <= (w[0] + w[2]) / 2 <= r.x1 + 1)
                if not isi:
                    continue
                # baris lanjutan satu kalimat: kepekatan sama dan tepat di bawahnya
                if akhir and abs(akhir[1] - kuat) < 1e-6 and r.y0 - akhir[0].y1 < 6:
                    kuning[-1]["teks"] += " " + isi
                else:
                    kuning.append({"hal": hal.number + 1, "kuat": kuat, "teks": isi})
                akhir = (r, kuat)
    kuning = [k for k in kuning if len(k["teks"].split()) >= 6]  # buang judul, nama, dan sel tabel pendek
    return {"skor": int(prob.group(1)), "model": model.group(1), "teks": "\n".join(teks), "kuning": kuning,
            "label": {"HumanGenerated": "Human", "AIGenerated": "AI", "MixofAIandHuman": "Mix"}.get(lab.group(1) if lab else "", "?")}


def kecocokan(naskah: Path, teks_laporan: str) -> int:
    """Persen kalimat naskah (6 kata ke atas) yang muncul utuh di laporan, termasuk tanda bacanya."""
    rata = lambda s: re.sub(r"[^a-z0-9.,;]", "", s.lower())
    T = rata(teks_laporan)
    kal = [rata(s) for p in _docx(naskah)["isi"] for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", p) if len(s.split()) >= 6]
    return round(100 * sum(s in T for s in kal) / len(kal)) if kal else 0


# ---------------------------------------------------------------- catatan skor
def _riwayat_file(naskah: Path) -> Path:
    return Path(naskah).resolve().parent / FOLDER / "riwayat_skor.csv"


def riwayat(naskah: Path) -> list[dict]:
    f = _riwayat_file(naskah)
    if not f.is_file():
        return []
    with open(f, newline="", encoding="utf-8-sig") as h:
        return list(csv.DictReader(h))


def catat(ctx, laporan: Path, naskah: Path, paksa: bool = False) -> dict:
    naskah = Path(naskah)
    r = baca_laporan(laporan)
    cocok = kecocokan(naskah, r["teks"])
    if cocok < 60 and not paksa:
        raise WorkbenchError(f"Isi laporan tidak cocok dengan {naskah.name} (hanya {cocok}% kalimat ditemukan). "
                             "Pilih pasangan yang benar, atau pakai --paksa bila Anda yakin.")
    baris = {"waktu": datetime.now().strftime("%Y-%m-%d %H:%M"), "naskah": naskah.name,
             "sidik_naskah": hashlib.sha256(naskah.read_bytes()).hexdigest()[:12], "laporan": Path(laporan).name,
             "skor": r["skor"], "label": r["label"], "model": r["model"], "cocok_persen": cocok, "kalimat_kuning": len(r["kuning"])}
    if cocok < 90:
        ctx.say(f"Perhatian: hanya {cocok}% kalimat naskah muncul di laporan. Mungkin yang dipindai versi lain.")
    lain = []
    for f in naskah.resolve().parent.glob("*.docx"):
        if f.name != naskah.name and not f.name.startswith("~"):
            try:
                if kecocokan(f, r["teks"]) > cocok:
                    lain.append(f.name)
            except WorkbenchError:
                pass
    if lain:
        ctx.say(f"Perhatian: laporan ini lebih cocok dengan: {', '.join(lain[:3])}. Periksa pasangannya.")
    if not ctx.dry_run:
        f = _riwayat_file(naskah)
        f.parent.mkdir(exist_ok=True)
        baru = not f.is_file()
        with open(f, "a", newline="", encoding="utf-8-sig" if baru else "utf-8") as h:
            w = csv.DictWriter(h, KOLOM)
            if baru:
                w.writeheader()
            w.writerow(baris)
    return baris


def tampil_riwayat(ctx, naskah: Path) -> int:
    baris = riwayat(naskah)
    if not baris:
        ctx.say("Belum ada catatan skor di folder naskah ini.")
        return 0
    for model in dict.fromkeys(b["model"] for b in baris):
        ctx.say(f"\nModel {model} (skor hanya sebanding di dalam model yang sama):")
        for b in (x for x in baris if x["model"] == model):
            ctx.say(f"  {b['waktu']}  {b['skor']:>3}%  {b['label']:<6} kuning {b['kalimat_kuning']:>4}  {b['naskah']}")
    return 0


def daftar_kuning(ctx, laporan: Path, keluar: Path | None = None) -> Path | None:
    from .docx_ringkas import tulis_docx
    r = baca_laporan(laporan)
    if not r["kuning"]:
        ctx.say("Tidak ada kalimat kuning di laporan ini.")
        return None
    urut = sorted(r["kuning"], key=lambda k: -k["kuat"])
    out = Path(keluar) if keluar else Path(laporan).resolve().parent / FOLDER / f"Kalimat kuning - {Path(laporan).stem[:60]}.docx"
    if ctx.dry_run:
        ctx.say(f"[dry-run] {len(urut)} kalimat kuning akan ditulis ke {out}")
        return None
    out.parent.mkdir(exist_ok=True)
    if out.exists():
        out = out.with_name(f"{out.stem} {datetime.now():%H%M%S}.docx")
    tulis_docx(out, "Kalimat yang ditandai kuning", ["No", "Hal. laporan", "Kalimat", "Tulisan ulang Anda"],
               [[str(i), str(k["hal"]), k["teks"], ""] for i, k in enumerate(urut, 1)],
               f"Skor {r['skor']}% ({r['label']}), model {r['model']}. Diurutkan dari warna paling pekat. "
               "Warna menunjukkan pengaruh relatif di satu dokumen, bukan bukti kalimat itu buatan AI. "
               "Sesudah menulis ulang, jalankan pemeriksa keutuhan.")
    ctx.say(f"{len(urut)} kalimat kuning ditulis ke: {out}")
    return out


def pernyataan(ctx, alat: str, untuk: str, keluar: Path) -> Path | None:
    alat, untuk = alat.strip(), untuk.strip()
    if not alat or not untuk:
        raise WorkbenchError("Isi nama alat AI dan dipakai untuk apa.")
    indo = (f"Dalam menyusun naskah ini, penulis menggunakan {alat} untuk {untuk}. Penulis telah memeriksa dan menyunting "
            "seluruh hasilnya serta bertanggung jawab penuh atas isi publikasi.")
    ing = (f"During the preparation of this work the authors used {alat} in order to [PURPOSE IN ENGLISH]. The authors reviewed and "
           "edited the content as needed and take full responsibility for the content of the publication.")
    out = Path(keluar)
    if ctx.dry_run:
        ctx.say(indo)
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out = out.with_name(f"{out.stem} {datetime.now():%H%M%S}{out.suffix}")
    out.write_text("DRAF pernyataan penggunaan AI. Cocokkan dengan pedoman penulis jurnal tujuan (isi, bahasa, dan letaknya).\n\n"
                   f"{indo}\n\n{ing}\n", encoding="utf-8")
    ctx.say(f"Draf disimpan: {out}")
    return out


def menu(ctx) -> None:
    ctx.say("  [1] Catat skor dari laporan GPTZero\n  [2] Riwayat skor\n  [3] Periksa keutuhan (asli vs revisi)\n"
            "  [4] Daftar kalimat kuning\n  [5] Draf pernyataan penggunaan AI\n  [0] Kembali")
    p = ctx.ask("Nomor: ").strip()
    tanya = lambda s: ctx.ask(s).strip().strip('"')
    if p == "1":
        jalankan(ctx, "catat", [tanya("Laporan GPTZero (.pdf): "), tanya("Naskah yang dipindai (.docx): ")])
    elif p == "2":
        jalankan(ctx, "riwayat", [tanya("Salah satu naskah di folder itu (.docx): ")])
    elif p == "3":
        jalankan(ctx, "periksa", [tanya("Naskah asli (.docx): "), tanya("Naskah revisi (.docx): ")])
    elif p == "4":
        jalankan(ctx, "kuning", [tanya("Laporan GPTZero (.pdf): ")])
    elif p == "5":
        pernyataan(ctx, tanya("Nama alat AI (dan versinya): "), tanya("Dipakai untuk apa: "),
                   Path(tanya("Folder simpan: ") or ".") / "Pernyataan penggunaan AI.txt")


def jalankan(ctx, aksi: str, berkas: list[str], paksa: bool = False, alat: str = "", untuk: str = "") -> int:
    perlu = {"catat": 2, "riwayat": 1, "periksa": 2, "kuning": 1, "pernyataan": 0}
    if len([b for b in berkas if b]) < perlu[aksi]:
        raise WorkbenchError(f"Aksi '{aksi}' perlu {perlu[aksi]} berkas.")
    if aksi == "catat":
        b = catat(ctx, Path(berkas[0]), Path(berkas[1]), paksa)
        ctx.say(f"Tercatat: {b['skor']}% {b['label']}, model {b['model']}, cocok {b['cocok_persen']}%.")
    elif aksi == "riwayat":
        return tampil_riwayat(ctx, Path(berkas[0]))
    elif aksi == "periksa":
        beda = periksa(Path(berkas[0]), Path(berkas[1]))
        if beda:
            ctx.say("TIDAK LOLOS. Periksa perbedaan ini:\n  " + "\n  ".join(beda))
            return 1
        ctx.say("LOLOS: angka, sitasi, istilah miring, kata arah dan negasi, tabel, dan daftar pustaka sama.\n"
                "Makna kalimat tidak bisa dinilai program, jadi tetap baca hasil revisinya.")
    elif aksi == "kuning":
        daftar_kuning(ctx, Path(berkas[0]))
    else:
        pernyataan(ctx, alat, untuk, Path(berkas[0] if berkas else ".") / "Pernyataan penggunaan AI.txt")
    return 0
