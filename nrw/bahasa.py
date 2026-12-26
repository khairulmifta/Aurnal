"""Deteksi bahasa artikel dari judul dan abstrak. Metadata saja tidak cukup: banyak jurnal Indonesia tercatat 'en'."""
from __future__ import annotations

import re

NAMA = {"en": "Inggris", "id": "Indonesia", "es": "Spanyol", "pt": "Portugis", "fr": "Prancis", "de": "Jerman", "ru": "Rusia",
        "zh": "Mandarin", "ja": "Jepang", "ko": "Korea", "ar": "Arab", "tr": "Turki", "it": "Italia", "fa": "Persia"}
_ISO3 = {"eng": "en", "ind": "id", "spa": "es", "por": "pt", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "rus": "ru", "chi": "zh",
         "zho": "zh", "jpn": "ja", "kor": "ko", "ara": "ar", "tur": "tr", "ita": "it", "per": "fa", "fas": "fa", "msa": "id", "may": "id", "ms": "id"}
_KATA = {
    "en": "the of and in for with from on by to an is are was were this that study effect effects using against between among activity as at its their",
    "id": "dan yang di dari pada dengan untuk terhadap dalam oleh sebagai adalah ini itu tidak antara pengaruh uji aktivitas ekstrak daun efek hubungan "
          "gambaran perbedaan efektivitas formulasi penelitian terhadap serta secara kepada melalui studi kasus analisis pasien gigi potensi tinjauan "
          "sediaan kadar tikus luka penyembuhan pertumbuhan bakteri evaluasi",
    "es": "de la el los las y en del para con por una un sobre entre efecto estudio como frente al su evaluacion evaluación actividad",
    "pt": "de da do dos das e em para com por uma um sobre entre efeito estudo como na no os as avaliação atividade",
    "fr": "de la le les et des du dans pour avec sur une un entre effet étude par au aux en est",
    "de": "der die das und von mit für auf im den eine ein zur bei des dem durch über",
    "it": "di la il e del della per con una un nel tra studio effetto dei delle in sul",
    "tr": "ve bir ile için bu üzerine etkisi olarak arasında",
}
_KATA = {k: set(v.split()) for k, v in _KATA.items()}
_AKSARA = [("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("ru", r"[\u0400-\u04ff]"), ("ar", r"[\u0600-\u06ff]")]


def kode(nilai: str) -> str:
    n = (nilai or "").strip().lower()
    return _ISO3.get(n[:3], _ISO3.get(n[:2], n[:2])) if n else ""


def deteksi(teks: str) -> tuple[str, float]:
    """(kode bahasa, keyakinan 0 sampai 1). Kode kosong bila teks terlalu pendek atau meragukan."""
    huruf = re.findall(r"[^\W\d_]", teks or "")
    if len(huruf) < 8:
        return "", 0.0
    for k, pola in _AKSARA:
        if len(re.findall(pola, teks)) > 0.3 * len(huruf):
            return k, 1.0
    kata = re.findall(r"[^\W\d_]+", teks.lower())
    skor = sorted(((sum(1 for w in kata if w in daftar), k) for k, daftar in _KATA.items()), reverse=True)
    (a, ka), (b, _) = skor[0], skor[1]
    if a < 2 or a == b:
        return "", 0.0
    return ka, min(1.0, (a - b) / a * min(1.0, a / 4) + 0.25)


def bahasa_artikel(r: dict) -> tuple[str, bool]:
    """(kode, yakin). Judul paling menentukan, karena artikel berbahasa Indonesia sering punya abstrak Inggris.
    Judul Inggris dengan metadata bahasa lain dianggap belum pasti: naskah lengkapnya mungkin bukan bahasa Inggris."""
    judul, y1 = deteksi(r.get("title", ""))
    abstrak, y2 = deteksi(r.get("abstract", "") or "")
    meta = kode(r.get("language", ""))
    if judul and y1 >= 0.4 and judul != "en":
        return judul, True
    if judul == "en" or (not judul and abstrak == "en"):
        return ("en", True) if meta in ("", "en") else (meta, False)
    if judul:
        return judul, judul in (abstrak, meta)
    if abstrak:
        return abstrak, y2 >= 0.4
    return meta, False
