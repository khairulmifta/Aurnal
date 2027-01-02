# -*- coding: utf-8 -*-
"""Ciri kalimat yang dipakai rumus humanisasi. Dipakai sama persis saat analisis dan saat memeriksa naskah."""
from __future__ import annotations

import re
import statistics as st

PENGHUBUNG = ["selain itu", "namun", "oleh karena itu", "dengan demikian", "sementara itu", "di sisi lain", "lebih lanjut",
              "berdasarkan", "hal ini", "meskipun", "selanjutnya", "sebaliknya", "secara", "pada", "dalam", "untuk",
              "temuan", "hasil", "penelitian", "studi", "kedua", "namun demikian", "akan tetapi", "sebagai"]
POLA = {
    "tidak_hanya_tetapi": r"\btidak (hanya|saja)\b.*\b(tetapi|melainkan)\b",
    "hal_ini": r"\bhal (ini|tersebut)\b",
    "menunjukkan_bahwa": r"\b(menunjukkan|melaporkan|menyatakan|mengindikasikan) bahwa\b",
    "berpotensi_sebagai": r"\b(berpotensi|potensial|potensi)\b",
    "dapat_verba": r"\bdapat (me|di|ber)\w+",
    "sehingga": r"\bsehingga\b",
    "sedangkan_sementara": r"\b(sedangkan|sementara)\b",
    "tetapi_namun_tengah": r", (tetapi|namun)\b",
    "yaitu_yakni": r"\b(yaitu|yakni)\b",
    "melalui": r"\bmelalui\b",
    "serta": r"\bserta\b",
    "deret_tiga": r"[^,]+, [^,]+,? (dan|serta|atau) \w+",
    "titik_dua": r":\s",
    "titik_koma": r";",
    "kurung": r"\([^)]*\)",
    "sitasi": r"\([^()]*(19|20)\d\d[a-z]?\)|\[\d[\d,–-]*\]|[a-z]\.\d{1,2}(,\d{1,2})*(\s|$)",
    "angka": r"\d",
    "persen_atau_satuan": r"\d\s*(%|mm|µg|mg|ml|µm|µl|jam|hari)",
    "pasif_di": r"\bdi(?!ri\b|na\b|dalam\b)[a-z]{4,}",
    "kata_kita_penulis": r"\b(kami|kita|penulis|peneliti)\b",
    "klaim_peran": r"\b(peran penting|berperan penting|memainkan peran|menjadi salah satu|merupakan salah satu)\b",
    "nama_peneliti": r"\b[A-Z][a-z]+ (dkk\.|et al\.)|\bPenelitian [A-Z][a-z]+\b",
}


def rata(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def pecah(par: str) -> list[str]:
    # batas kalimat: titik, boleh diikuti nomor sitasi superskrip (".6,7 Studi"), lalu huruf besar
    bagi = re.split(r"((?<=[^\d\s][.!?])(?:\d{1,3}(?:[,–-]\d{1,3})*)?)\s+(?=[A-Z\[(])", par.strip())
    return [s for s in (a + b for a, b in zip(bagi[::2], bagi[1::2] + [""])) if s]


def cv(kal: list[str]) -> float:
    n = [len(s.split()) for s in kal]
    return st.pstdev(n) / st.mean(n) if len(n) > 1 else -1.0


def bagian(judul: str) -> str:
    j = judul.lower()
    for nama, rx in (("abstrak", r"abstra|latar belakang:|tujuan:"), ("pendahuluan", r"pendahuluan|introduction|latar"),
                     ("metode", r"metod|bahan"), ("hasil", r"^(\d[.\d]*\s*)?hasil|result"), ("pembahasan", r"pembahasan|diskusi|discussion"),
                     ("kesimpulan", r"kesimpulan|simpulan|conclusion|penutup|saran")):
        if re.search(rx, j):
            return nama
    return "lain"


def judul_bagian(s: str) -> bool:
    return len(s.split()) <= 14 and not re.search(r"[.!?:;,]$", s)


def kalimat_docx(paragraf: list[str]) -> list[dict]:
    """Kalimat isi naskah berikut konteksnya. par = nomor urut di daftar paragraf."""
    out, bg = [], "lain"
    for no, p in enumerate(paragraf):
        if judul_bagian(p):
            b = bagian(p)
            bg = b if b != "lain" else bg
            continue
        kal = pecah(p)
        for i, s in enumerate(kal):
            if len(s.split()) >= 5:
                out.append({"teks": s, "bagian": bg, "idx": i, "n": len(kal), "prev": kal[i - 1] if i else "", "par_cv": cv(kal), "par": no})
    return out


def fitur(s: dict) -> set[str]:
    t, low = s["teks"], s["teks"].lower()
    n = len(t.split())
    f = {"bagian:" + s["bagian"]}
    f.add("panjang:" + ("1-12" if n <= 12 else "13-18" if n <= 18 else "19-25" if n <= 25 else "26-35" if n <= 35 else "36+"))
    for k, rx in POLA.items():
        if re.search(rx, t if k == "nama_peneliti" else low):
            f.add("pola:" + k)
    for k in PENGHUBUNG:
        if re.match(rf"{k}\b", low):
            f.add("awal:" + k)
    koma = t.count(",")
    f.add("koma:" + ("0" if not koma else "1" if koma == 1 else "2-3" if koma <= 3 else "4+"))
    f.add("posisi:" + ("tunggal" if s["n"] == 1 else "pembuka" if s["idx"] == 0 else "penutup" if s["idx"] == s["n"] - 1 else "tengah"))
    f.add("paragraf:" + ("1-2 kalimat" if s["n"] <= 2 else "3-5 kalimat" if s["n"] <= 5 else "6+ kalimat"))
    if s["par_cv"] >= 0 and s["n"] >= 3:
        f.add("ritme_paragraf:" + ("seragam" if s["par_cv"] < 0.25 else "bervariasi" if s["par_cv"] > 0.45 else "sedang"))
    prev = s["prev"]
    if prev:
        if abs(len(prev.split()) - n) <= 3:
            f.add("antarkalimat:panjang_mirip_sebelumnya")
        if abs(len(prev.split()) - n) >= 10:
            f.add("antarkalimat:panjang_beda_jauh")
        if prev.split()[0].lower() == t.split()[0].lower():
            f.add("antarkalimat:kata_awal_sama")
        ulang = set(re.findall(r"[a-z]{6,}", prev.lower())) & set(re.findall(r"[a-z]{6,}", low))
        f.add("antarkalimat:" + ("mengulang_3_istilah" if len(ulang) >= 3 else "tanpa_istilah_bersama" if not ulang else "1-2_istilah_bersama"))
    return f
