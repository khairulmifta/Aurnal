# -*- coding: utf-8 -*-
"""Tahap 9: tema dan draf pembahasan, dengan pilihan B (AI lokal), C (AI online, lewat file batch), atau D (manual).

Aturan yang dijaga kode:
- AI hanya boleh memakai studi dan angka yang ada di data ekstraksi. Angka di draf yang tidak ada di data membuat paragraf ditolak.
- Setiap paragraf wajib menyebut ID studi, dan ID itu harus termasuk studi pada tema tersebut.
- Tidak ada unggahan otomatis. Mode C hanya membuka file dan menyalin prompt ke clipboard; Anda yang menempel ke layanan AI.
- Hasil draf selalu ditandai sebagai draf AI yang harus diverifikasi dan diedit penulis.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from nrw import docx_ringkas, ekstraksi, keputusan, rob, ui

FOLDER = Path("09_NASKAH")
TEMA_F = FOLDER / "TEMA.json"
DRAF_F = FOLDER / "PEMBAHASAN_DRAFT.json"
KELUARAN = FOLDER / "PEMBAHASAN_DRAFT.docx"
TAG = "TEMA"
TAG_DRAF = "DRAF"

SISTEM = ("Anda membantu penulis tinjauan literatur (review). Jawab HANYA dengan JSON valid dalam satu blok ```json. "
          "Gunakan hanya studi dan angka yang tertulis di data. Jangan mengarang studi, angka, atau kutipan.")


def muat_data(p: Path) -> dict[str, dict]:
    """ID studi -> {penulis_tahun, baris}. Hanya studi yang sudah punya baris ekstraksi."""
    hasil = {}
    for f in keputusan.berkas_aktif(p, ekstraksi.FOLDER):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if d.get("baris"):
            rid = str(d.get("record_id") or f.stem)
            desain = (rob.muat_studi_json(p, rid) or {}).get("desain", "")
            hasil[rid] = {**d, "sekunder": desain.startswith("review") or bool(re.search(r"\breview\b", rob.muat_master(p).get(rid, {}).get("doc_type", ""), re.I))}
    return hasil


def _ringkas_baris(b: dict, lokasi: bool = True) -> str:
    kolom = [("PARAMETER", "parameter"), ("SAMPEL_N", "n"), ("NILAI_SAMPEL", "nilai"), ("NILAI_PEMBANDING", "pembanding"),
             ("P_VALUE", "p"), ("HASIL_DESKRIPTIF", "hasil"), ("LOKASI_SUMBER", "lokasi")]
    ragu = str(b.get("CATATAN_TABEL", ""))                          # nilai yang tidak ditemukan di teks sumber tidak dikirim ke draf
    return "; ".join(f"{lbl}={str(b.get(k, '')).strip()}" for k, lbl in kolom
                     if str(b.get(k, "")).strip() and f"{k}='" not in ragu and (lokasi or k != "LOKASI_SUMBER"))


def teks_data(data: dict[str, dict], ids: list[str] | None = None, lokasi: bool = True) -> str:
    """Data ekstraksi dalam bentuk teks untuk prompt. Hanya studi dalam ids bila diberikan."""
    baris = []
    for rid in (ids or sorted(data)):
        d = data.get(rid)
        if not d:
            continue
        baris.append(f"[{rid}] {d.get('penulis_tahun', '')}" + (" | ARTIKEL REVIEW: hasil di bawah ini berasal dari studi lain yang ditinjaunya" if d.get("sekunder") else ""))
        for b in d.get("baris", []):
            baris.append("  - " + _ringkas_baris(b, lokasi))
    return "\n".join(baris)


# ------------------------------------------------------------ tema
def prompt_tema(data: dict[str, dict]) -> str:
    return (
        "Dari data ekstraksi di bawah, kelompokkan hasil menjadi 2 sampai 5 tema untuk bagian Pembahasan tinjauan literatur.\n"
        "Aturan: setiap tema harus didukung minimal 2 studi. Setiap studi boleh masuk lebih dari satu tema.\n"
        "Gunakan hanya ID studi yang tertulis di data.\n"
        "Format jawaban (JSON):\n"
        '{"tema": [{"judul": "...", "alasan": "...", "studi": ["R...", "R..."]}]}\n\n'
        "DATA:\n" + teks_data(data)
    )


def parse_tema(raw: str, data: dict[str, dict]) -> tuple[list[dict], list[str]]:
    obj, _, galat = rob.ekstrak_json_info(raw)
    if obj is None:
        return [], [galat or "JSON tidak terbaca"]
    daftar = obj.get("tema") if isinstance(obj, dict) else None
    if not isinstance(daftar, list) or not daftar:
        return [], ['JSON harus berisi daftar "tema" yang tidak kosong']
    masalah, hasil = [], []
    for i, t in enumerate(daftar, 1):
        if not isinstance(t, dict) or not str(t.get("judul", "")).strip():
            masalah.append(f"tema {i}: judul kosong")
            continue
        ids = [str(x).strip() for x in t.get("studi", []) if str(x).strip()]
        asing = [x for x in ids if x not in data]
        if asing:
            masalah.append(f"tema '{t['judul']}': ID tidak ada di data: {', '.join(asing)}")
        ids = [x for x in ids if x in data]
        if len(ids) < 2:
            masalah.append(f"tema '{t['judul']}': minimal 2 studi")
            continue
        hasil.append({"judul": str(t["judul"]).strip(), "alasan": str(t.get("alasan", "")).strip(), "studi": sorted(set(ids))})
    return hasil, masalah


def _cadangkan(f: Path) -> None:
    """Salin versi lama ke 09_NASKAH/cadangan sebelum ditulis ulang."""
    if f.exists():
        dst = f.parent / "cadangan"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst / f"{f.stem}_{time.strftime('%Y%m%d_%H%M%S')}{f.suffix}")


def sidik_dasar(p: Path) -> str:
    """Penanda isi data ekstraksi yang aktif. Berubah bila studi masuk, keluar, atau datanya diperbaiki."""
    import hashlib
    return hashlib.sha256("".join(f.stem + json.dumps(json.loads(f.read_text(encoding="utf-8")).get("baris"), sort_keys=True, ensure_ascii=False) for f in keputusan.berkas_aktif(p, ekstraksi.FOLDER)).encode("utf-8")).hexdigest()[:12]


def tema_basi(p: Path) -> list[str]:
    """Kenapa tema atau draf yang tersimpan perlu diperbarui. Kosong = masih sesuai."""
    f = p / TEMA_F
    if not f.exists():
        return []
    d, ada = json.loads(f.read_text(encoding="utf-8")), set(muat_data(p))
    hilang = {r for paras in muat_draf(p).values() for x in paras for r in ID_STUDI.findall(x["teks"]) if r not in ada}
    s = [f"draf menyebut {len(hilang)} studi yang sudah tidak ikut"] if hilang else []
    return s + (["data ekstraksi berubah setelah tema dibuat"] if not s and d.get("dasar") and d["dasar"] != sidik_dasar(p) else [])


def simpan_tema(p: Path, tema: list[dict]) -> Path:
    (p / FOLDER).mkdir(parents=True, exist_ok=True)
    _cadangkan(p / TEMA_F)
    (p / TEMA_F).write_text(json.dumps({"tema": tema, "dasar": sidik_dasar(p)}, ensure_ascii=False, indent=1), encoding="utf-8")
    return p / TEMA_F


def muat_tema(p: Path) -> list[dict]:
    f = p / TEMA_F
    if not f.exists():
        return []
    return json.loads(f.read_text(encoding="utf-8")).get("tema", [])


# ------------------------------------------------------------ draf pembahasan
ID_STUDI = re.compile(r"\bR[0-9A-F]{8}\b")
# Angka di dalam nama (IL-10, TNF-2, miR-21) bukan nilai hasil dan tidak dicek.
ANGKA = re.compile(r"(?<![\w.,])(?<![^\W\d_][-\u2010\u2011])\d+(?:[.,]\d+)*(?:\s*%)?(?![\w])")


def _angka_ada(angka: str, sumber: str) -> bool:
    """Angka utuh (bukan bagian angka lain) harus muncul di data, dengan koma atau titik sebagai desimal."""
    n = angka.replace(" ", "")
    varian = {n, n.replace(",", "."), n.replace(".", ","), n.translate(str.maketrans(".,", ",."))}      # '5.782,75' = '5,782.75'
    return any(re.search(r"(?<![\d.,])" + re.escape(v) + r"(?!\d|[.,]\d)", sumber) for v in varian)


# Aturan gaya dari PANDUAN_GAYA_BAHASA.md (bagian 2-7) dan dari kekurangan yang terlihat pada draf nyata pertama.
GAYA_ATURAN = (
    "Gaya: kalimat rata-rata 12 sampai 16 kata, maksimal dua klausa. "
    "Paragraf sekitar 90 sampai 140 kata, seperti jurnal acuan; satu kalimat data diikuti satu kalimat tafsir yang menyebut batasnya. "
    "Jangan membuka paragraf berulang dengan 'Pada' atau 'Bukti'; mulai dari gagasan. "
    "Jangan merujuk nomor tabel atau gambar; tabel dirujuk penulis saat menyunting. "
    "Jangan memakai tanda pisah panjang, tanda panah, atau kata 'memperkuat'/'mendukung' untuk bukti terbatas; "
    "pakai 'memberi petunjuk' atau 'sejalan dengan'. "
    "Jangan menambah nilai ± SD atau p yang tidak ada di data."
)

ARAHAN_PARAGRAF = f"""- Tulis dalam bahasa Indonesia baku. Satuan dan kata umum ikut diterjemahkan (days menjadi hari, mice menjadi mencit); nama gen, protein, dan metode tetap.
- Tandai istilah asing, nama latin, dan nama mikroba dengan satu bintang supaya dimiringkan: *in vitro*, *Streptococcus mutans*, *scaffold*. Jangan memakai bintang untuk hal lain.
- Tulis kepanjangan singkatan saat pertama muncul di tiap tema: konsentrasi hambat minimum (KHM).
- Paragraf pertama setiap tema dibuka dengan definisi singkat atau gambaran umum, lalu data penting beserta argumennya.
- Setiap paragraf wajib menyebut kode studi dalam tanda kurung di akhir klausa, misalnya (R0BD55D2B), dan kode itu juga dicantumkan di `studi`.
- Setiap angka harus ada di data studi yang disitasi paragraf itu, dan nilainya tidak boleh berubah. Desimal ditulis dengan koma: 13.57 menjadi 13,57. Pangkat ditulis sebagai pangkat: 1.1 × 109 yang berarti sepuluh pangkat sembilan ditulis 1,1 × 10⁹.
- Bila suatu data tidak ada, jangan dibahas. Jangan menulis "NR" di dalam kalimat.
- Hasil dari artikel yang bertanda ARTIKEL REVIEW adalah hasil sekunder. Tulis sebagai "tinjauan ... merangkum bahwa", bukan sebagai temuan penelitian itu sendiri.
- Bandingkan temuan antar-studi, bukan meringkas satu per satu. Satu temuan dibahas satu kali saja, di tema yang paling sesuai.
- {GAYA_ATURAN}"""


def prompt_draf(tema: dict, data: dict[str, dict], sebelumnya: dict[str, list[dict]] | None = None) -> str:
    """sebelumnya = draf tema lain yang sudah ada, supaya temuan yang sama tidak diulang."""
    ids = tema["studi"]
    lain = "\n".join(f"[{judul}]\n" + "\n".join(p["teks"] for p in paras) for judul, paras in (sebelumnya or {}).items() if judul != tema["judul"])
    return (
        f"Tulis draf bagian Pembahasan tinjauan literatur untuk tema: {tema['judul']}.\n"
        f"Dasar tema: {tema.get('alasan', '')}\n"
        f"Hanya gunakan studi berikut: {', '.join(ids)}. Tulis 2 sampai 5 paragraf.\n\n"
        f"Aturan:\n{ARAHAN_PARAGRAF}\n\n"
        "Format jawaban (JSON):\n"
        '{"paragraf": [{"teks": "...", "studi": ["R..."]}]}\n\n'
        + (f"SUDAH DIBAHAS DI TEMA LAIN (jangan diulang):\n{lain}\n\n" if lain else "")
        + "DATA:\n" + teks_data(data, ids)
    )


def parse_draf(raw: str, tema: dict, data: dict[str, dict]) -> tuple[list[dict], list[str]]:
    obj, _, galat = rob.ekstrak_json_info(raw)
    if obj is None:
        return [], [galat or "JSON tidak terbaca"]
    daftar = obj.get("paragraf") if isinstance(obj, dict) else None
    if not isinstance(daftar, list) or not daftar:
        return [], ['JSON harus berisi daftar "paragraf" yang tidak kosong']
    ids_tema = set(tema["studi"])
    masalah, hasil = [], []
    for i, para in enumerate(daftar, 1):
        if not isinstance(para, dict) or not str(para.get("teks", "")).strip():
            masalah.append(f"paragraf {i}: teks kosong")
            continue
        teks = str(para["teks"]).strip()
        ids = [str(x).strip() for x in para.get("studi", []) if str(x).strip()]
        ids += [x for x in dict.fromkeys(ID_STUDI.findall(teks)) if x not in ids]      # ID di teks yang tidak didaftarkan AI
        if not ids:
            masalah.append(f"paragraf {i}: tidak menyebut studi")
            continue
        asing = [x for x in ids if x not in ids_tema]
        if asing:
            masalah.append(f"paragraf {i}: studi di luar tema: {', '.join(asing)}")
            continue
        tidak_disebut = [x for x in ids if x not in teks]
        if tidak_disebut:
            masalah.append(f"paragraf {i}: ID studi harus tertulis di teks: {', '.join(tidak_disebut)}")
            continue
        sumber = " ".join(teks_data(data, ids, lokasi=False).split())  # tanpa nomor gambar/halaman; hanya studi yang disitasi paragraf ini
        tak_ada = [m for m in ANGKA.findall(teks) if not _angka_ada(m, sumber)]
        if tak_ada:
            masalah.append(f"paragraf {i}: angka tidak ada di data studi yang disitasi: {', '.join(sorted(set(tak_ada)))}")
            continue
        hasil.append({"teks": teks, "studi": ids})
    return hasil, masalah


# Titik pada singkatan dan inisial bukan akhir kalimat.
_SINGKATAN = re.compile(r"\b(dkk|et al|vs|dll|dsb|dst|spp|sp|mis|misal|hlm|ca|Fig|No|[A-Z])\.(?=\s)")


def pisah_kalimat(teks: str) -> list[str]:
    aman = _SINGKATAN.sub(lambda m: m.group(1) + "\u0001", teks.strip())
    return [k.replace("\u0001", ".") for k in re.split(r"(?<=[.!?])\s+", aman) if k]


def periksa_gaya(paragraf: list[dict]) -> list[str]:
    """Pemeriksaan gaya ringan. Hanya peringatan; tidak menolak draf."""
    out = []
    buka = []
    for i, para in enumerate(paragraf, 1):
        teks = str(para.get("teks", ""))
        for k in pisah_kalimat(teks):
            n = len(k.split())
            if n > 30:
                out.append(f"paragraf {i}: kalimat {n} kata (sebaiknya 12 sampai 16, maksimal dua klausa)")
        jumlah = len(teks.split())
        if jumlah > 180:
            out.append(f"paragraf {i}: {jumlah} kata (sebaiknya 90 sampai 140)")
        if re.search(r"[—–]|->|→", teks):
            out.append(f"paragraf {i}: ada tanda pisah panjang atau panah")
        if re.search(r"\bNR\b", teks):
            out.append(f"paragraf {i}: ada 'NR' di dalam kalimat; hapus atau jelaskan dengan kata")
        if re.search(r"(?<![\w.,])\d+\.\d{1,2}(?![\d.,])", teks):
            out.append(f"paragraf {i}: desimal memakai titik; bahasa Indonesia memakai koma")
        asing = sorted(set(re.findall(r"\b(?:days?|weeks?|hours?|minutes?|mice|rats?|group|cells|particles)\b", teks)))
        if asing:
            out.append(f"paragraf {i}: kata Inggris belum diterjemahkan: {', '.join(asing)}")
        if re.search(r"\b(memperkuat|mendukung)\b", teks, re.I):
            out.append(f"paragraf {i}: kata 'memperkuat' atau 'mendukung'; pastikan bukti memang kuat")
        buka.append(teks.split()[0].strip(",.;:") if teks.split() else "")
    for i in range(2, len(buka)):
        if buka[i] in ("Pada", "Bukti") and buka[i - 1] == buka[i] and buka[i - 2] == buka[i]:
            out.append(f"paragraf {i - 1} sampai {i + 1}: tiga pembuka '{buka[i]}' berturut-turut")
    return out


def muat_draf(p: Path) -> dict[str, list[dict]]:
    f = p / DRAF_F
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def simpan_draf(p: Path, draf: dict[str, list[dict]]) -> Path:
    (p / FOLDER).mkdir(parents=True, exist_ok=True)
    _cadangkan(p / DRAF_F)
    (p / DRAF_F).write_text(json.dumps(draf, ensure_ascii=False, indent=1), encoding="utf-8")
    return p / DRAF_F


def buat_docx_draf(p: Path) -> dict:
    tema = muat_tema(p)
    f = p / DRAF_F
    draf = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if not draf:
        raise ValueError("Belum ada draf pembahasan. Jalankan 'Tulis draf pembahasan' dulu.")
    bagian = [{"judul": "Catatan: draf ini dibuat dengan bantuan AI dan belum diverifikasi penulis. "
                        "Setiap paragraf wajib dibaca, dicek ke sumber, dan ditulis ulang dengan kata penulis sendiri.",
               "headers": ["Tema", "Paragraf"], "rows": [], "catatan": ""}]
    for t in tema:
        paras = draf.get(t["judul"], [])
        rows = [[t["judul"], para["teks"] + f"  [studi: {', '.join(para['studi'])}]"] for para in paras]
        bagian.append({"judul": f"PEMBAHASAN: {t['judul']}", "headers": ["Tema", "Paragraf"],
                       "rows": rows or [[t["judul"], "[BELUM ADA DRAF]"]], "catatan": ""})
    out = docx_ringkas.tulis_docx_banyak(docx_ringkas.versi_baru(p / KELUARAN), bagian)
    return {"docx": out, "tema": len(tema), "paragraf": sum(len(v) for v in draf.values())}


# ------------------------------------------------------------ pemanggilan AI / manual
def _jalankan_batch(s: "rob.Sesi", prompt: str, tag: str, baca, label: str, nomor: int = 1, total: int = 1) -> tuple[dict, list]:
    from nrw import jalur_ai
    return jalur_ai.putaran_satu(s, tag, f"{SISTEM}\n\n{prompt}\n\n{rob.INSTRUKSI_JSON}\n", baca, label, "", nomor, total)


# ------------------------------------------------------------ tugas untuk cara 'paket' dan 'folder'
ARAHAN_TEMA = """## Format jawaban: tema

```json
{"tag": "TEMA", "tema": [{"judul": "...", "alasan": "...", "studi": ["R0BD55D2B", "R546DCB9D"]}]}
```

- Kelompokkan hasil menjadi 2 sampai 5 tema untuk bagian Pembahasan. Judul tema pendek, paling banyak 6 kata, tanpa titik dua. Setiap tema didukung minimal 2 studi; satu studi boleh masuk beberapa tema.
- Pakai hanya kode studi yang ada di bahan."""

ARAHAN_DRAF = f"""## Format jawaban: draf pembahasan

```json
{{"tag": "DRAF_01", "paragraf": [{{"teks": "...", "studi": ["R0BD55D2B"]}}]}}
```

{ARAHAN_PARAGRAF}"""

ARAHAN_NASKAH = f"""## Format jawaban: tema dan draf pembahasan sekaligus

```json
{{"tag": "NASKAH", "tema": [{{"judul": "...", "alasan": "...", "studi": ["R0BD55D2B", "R546DCB9D"], "paragraf": [{{"teks": "...", "studi": ["R0BD55D2B"]}}]}}]}}
```

- Kelompokkan hasil menjadi 2 sampai 5 tema. Judul tema pendek, paling banyak 6 kata, tanpa titik dua. Setiap tema didukung minimal 2 studi; satu studi boleh masuk beberapa tema. Urutkan dari yang paling mendasar.
- Untuk setiap tema, tulis 2 sampai 5 paragraf pembahasan.
{ARAHAN_PARAGRAF}"""


def _bahan_data(data: dict, ids: list[str] | None = None) -> dict:
    return {"DATA_EKSTRAKSI.md": "# Data ekstraksi\n\nSatu baris untuk setiap hasil. Kode dalam kurung siku adalah kode studi.\n\n" + teks_data(data, ids) + "\n"}


def tugas_tema(p: Path, data: dict) -> list:
    from nrw import jalur_ai

    def baca(obj):
        tema, masalah = parse_tema(json.dumps(obj, ensure_ascii=False), data)
        return tema, masalah, []
    return [jalur_ai.Tugas("TEMA", "Tema", "semua studi", [("TEMA", ARAHAN_TEMA)], _bahan_data(data), baca, lambda t: simpan_tema(p, t))]


def tugas_draf(p: Path, tema: list[dict], data: dict, hanya_kosong: bool = False) -> list:
    from nrw import jalur_ai
    ada, hasil = muat_draf(p), []
    if hanya_kosong:
        ada = {k: v for k, v in ada.items() if not any(r not in data for x in v for r in ID_STUDI.findall(x["teks"]))}
    tema = [{**t, "studi": [r for r in t["studi"] if r in data]} for t in tema]
    for i, t in enumerate(tema, 1):
        if hanya_kosong and ada.get(t["judul"]):
            continue

        def baca(obj, t=t):
            paras, masalah = parse_draf(json.dumps(obj, ensure_ascii=False), t, data)
            return paras, masalah, periksa_gaya(paras)

        def simpan(paras, t=t):
            judul = {x["judul"] for x in tema}
            simpan_draf(p, {**{k: v for k, v in muat_draf(p).items() if k in judul}, t["judul"]: paras})
        isi = {"TEMA.md": "# Tema\n\n" + "\n".join(f"- `DRAF_{n:02d}`: **{x['judul']}**. Studi: {', '.join(x['studi'])}. Dasar: {x.get('alasan', '')}" for n, x in enumerate(tema, 1)) + "\n"}
        hasil.append(jalur_ai.Tugas(f"DRAF_{i:02d}", "Draf", t["judul"], [("DRAF", ARAHAN_DRAF)], {**isi, **_bahan_data(data)}, baca, simpan))
    return hasil


def tugas_naskah(p: Path, data: dict) -> list:
    """Tema dan draf dalam satu jawaban, supaya cukup satu putaran."""
    from nrw import jalur_ai

    def baca(obj):
        tema, masalah = parse_tema(json.dumps(obj, ensure_ascii=False), data)
        asal = {str(t.get("judul", "")).strip(): t for t in obj.get("tema", []) if isinstance(t, dict)}
        draf, catatan = {}, []
        for t in tema:
            paras, m = parse_draf(json.dumps({"paragraf": asal[t["judul"]].get("paragraf")}, ensure_ascii=False), t, data)
            masalah += [f"tema '{t['judul']}': {x}" for x in m]
            catatan += [f"tema '{t['judul']}': {x}" for x in periksa_gaya(paras)]
            if paras:
                draf[t["judul"]] = paras
        return ((tema, draf) if tema else None), masalah, catatan

    def simpan(hasil):
        simpan_tema(p, hasil[0])
        simpan_draf(p, hasil[1])
    return [jalur_ai.Tugas("NASKAH", "Tema dan draf", "semua studi", [("NASKAH", ARAHAN_NASKAH)], _bahan_data(data), baca, simpan)]


def _panggil_b(s: "rob.Sesi", prompt: str) -> str | None:
    model = rob.daftar_model()
    if not model:
        s.cetak(ui.galat("Ollama tidak merespons di 127.0.0.1:11434. Jalankan Ollama lalu coba lagi."))
        return None
    nama = model[s.pilih("Pilih model:", model) - 1]
    s.cetak(ui.info(f"Menjalankan {nama} (bisa beberapa menit di CPU)..."))
    try:
        return rob.panggil_ollama(nama, prompt, SISTEM)
    except RuntimeError as e:
        s.cetak(ui.galat(str(e)))
        return None


def tentukan_tema(s: "rob.Sesi", p: Path, mode: int | None = None, jalur: str | None = None) -> list[dict] | None:
    data = muat_data(p)
    if not data:
        s.cetak(ui.peringatan("Belum ada data ekstraksi. Jalankan ekstraksi dulu."))
        return None
    j = mode or s.pilih("Siapa yang menentukan tema?", [
        ("B  AI lokal (Ollama)", "Otomatis penuh di komputer ini."),
        ("C  AI online (bawaan)", "Satu per satu, paket berkas, atau akses folder. Dipilih setelah ini."),
        ("D  Manual", "Ketik judul tema dan kode studinya sendiri.")], "2")
    if j == 1:
        raw = _panggil_b(s, prompt_tema(data))
        if raw is None:
            return None
        tema, masalah = parse_tema(raw, data)
    elif j == 2 and (jalur := jalur or _pilih_jalur(s, 1)) != "satu":
        from nrw import jalur_ai
        tugas = tugas_tema(p, data)
        jalur_ai.kerjakan(s, tugas, jalur)
        return muat_tema(p) if tugas[0].selesai else None
    elif j == 2:
        def baca(raw):
            tema, masalah = parse_tema(raw, data)
            return {t["judul"]: t for t in tema}, masalah, not masalah and bool(tema), []
        hasil, masalah = _jalankan_batch(s, prompt_tema(data), TAG, baca, "tema")
        tema = list(hasil.values())
    else:
        tema, masalah = _input_manual_tema(s, data)
    if masalah:
        s.cetak(ui.peringatan("Ada yang perlu diperbaiki:"))
        for m in masalah:
            s.cetak(f"    - {m}")
    if not tema:
        return None
    f = simpan_tema(p, tema)
    s.cetak(ui.sukses(f"{len(tema)} tema disimpan di {f.relative_to(p)}."))
    for t in tema:
        s.cetak(f"    - {t['judul']} ({len(t['studi'])} studi: {', '.join(t['studi'])})")
    return tema


def _input_manual_tema(s: "rob.Sesi", data: dict[str, dict]) -> tuple[list[dict], list[str]]:
    s.cetak(ui.info("Ketik judul tema, lalu ID studi dipisah koma. Kosongkan judul untuk selesai."))
    s.cetak("    ID studi: " + ", ".join(sorted(data)))
    tema = []
    while True:
        judul = s.tanya("Judul tema (kosong = selesai): ").strip()
        if not judul:
            break
        ids = [x.strip() for x in s.tanya("ID studi (pisah koma): ").split(",") if x.strip()]
        tema.append({"judul": judul, "alasan": "ditentukan penulis", "studi": ids})
    return parse_tema(json.dumps({"tema": tema}), data)


def tulis_draf(s: "rob.Sesi", p: Path, mode: int | None = None, hanya_kosong: bool = False, jalur: str | None = None) -> dict | None:
    """Draf tersimpan setelah setiap tema. Tema yang gagal tidak menghapus draf lamanya.
    hanya_kosong=True: tema yang sudah punya draf dilewati (melanjutkan sesi yang terhenti)."""
    data = muat_data(p)
    tema = muat_tema(p)
    if not tema:
        s.cetak(ui.peringatan("Belum ada tema. Tentukan tema dulu."))
        return None
    j = mode or s.pilih("Siapa yang menulis draf?", [
        ("B  AI lokal (Ollama)", "Otomatis penuh di komputer ini."),
        ("C  AI online (bawaan)", "Satu per satu, paket berkas, atau akses folder. Dipilih setelah ini."),
        ("D  Manual", "Tulis sendiri di berkas yang dibuka program.")], "2")
    if j == 2 and (jalur := jalur or _pilih_jalur(s, len(tema))) != "satu":
        from nrw import jalur_ai
        tugas = tugas_draf(p, tema, data, hanya_kosong)
        if tugas:
            jalur_ai.kerjakan(s, tugas, jalur)
        return muat_draf(p) or None
    lama = muat_draf(p)
    draf = {t["judul"]: lama[t["judul"]] for t in tema if lama.get(t["judul"])}
    baru = 0
    for nomor, t in enumerate(tema, 1):
        if hanya_kosong and t["judul"] in draf:
            s.cetak(ui.info(f"Tema '{t['judul']}' sudah punya draf, dilewati."))
            continue
        if j != 2:                                                    # cara 2 (AI online) sudah menampilkan judulnya sendiri
            s.cetak(ui.warnai(f"Tema {nomor}/{len(tema)}: {t['judul']}", "bold", "biru"))
        if j == 1:
            raw = _panggil_b(s, prompt_draf(t, data))
            if raw is None:
                continue
            paras, masalah = parse_draf(raw, t, data)
        elif j == 2:
            def baca(raw, t=t):
                paras, masalah = parse_draf(raw, t, data)
                return {"paragraf": paras}, masalah, not masalah and bool(paras), []
            hasil, masalah = _jalankan_batch(s, prompt_draf(t, data, draf), f"{TAG_DRAF}_{nomor:02d}", baca, f"draf {t['judul']}", nomor, len(tema))
            paras = hasil.get("paragraf", [])
        else:
            s.cetak(ui.info("Tulis paragraf di tab JAWABAN dengan format JSON seperti di bawah, lalu Ctrl+S."))
            s.cetak('    {"paragraf": [{"teks": "...", "studi": ["R..."]}]}')
            paras, masalah = _tunggu_manual(s, p, t, data)
        if masalah:
            s.cetak(ui.peringatan(f"Draf '{t['judul']}' belum lolos pemeriksaan:"))
            for m in masalah:
                s.cetak(f"    - {m}")
        if paras:
            for g in periksa_gaya(paras):
                s.cetak(ui.info(f"Gaya ({t['judul']}): {g}"))
            draf[t["judul"]] = paras
            baru += 1
            f = simpan_draf(p, draf)
            s.cetak(ui.sukses(f"Draf tema {nomor} dari {len(tema)} disimpan di {f.relative_to(p)}."))
    if not baru and not hanya_kosong:
        s.cetak(ui.peringatan("Tidak ada draf baru yang lolos pemeriksaan. Draf lama tidak diubah."))
    return draf or None


def _pilih_jalur(s: "rob.Sesi", kali: int) -> str:
    from nrw import jalur_ai
    return jalur_ai.pilih(s, {jalur_ai.SATU: kali, jalur_ai.PAKET: 1, jalur_ai.FOLDER: 1})


def menu(ctx, p: Path, wb_dir: Path) -> None:
    """Halaman penulisan naskah (tahap 9), berurutan dari kerangka sampai DOCX draf."""
    from nrw import editor, kerangka
    s = rob.Sesi(ctx, p, wb_dir)
    try:
        while True:
            tema, draf = muat_tema(p), muat_draf(p)
            ctx.say(ui.judul("PENULISAN NASKAH"))
            ctx.say(ui.redup(f"  {len(muat_data(p))} studi punya data, {len(tema)} tema, {sum(1 for t in tema if draf.get(t['judul']))} tema sudah punya draf."))
            j = s.pilih("Kerjakan berurutan:", [
                ("Buat kerangka naskah", "Susunan bagian menurut jenis tinjauan. Tinjauan sistematis memakai susunan PRISMA 2020. Boleh dilewati."),
                ("Tentukan tema pembahasan", "Mengelompokkan hasil ekstraksi menjadi 2 sampai 5 tema."),
                ("Tulis draf per tema", "Paragraf pembahasan. Setiap angka dicek ke data ekstraksi."),
                ("Buat DOCX draf untuk dibaca", "Ditandai sebagai draf AI. Naskah bersitasi dibuat di menu Ekspor naskah."),
            ])
            try:
                if j == 1:
                    h = kerangka.buat(p)
                    ctx.say(ui.sukses(f"Kerangka: {h['docx'].relative_to(p)} ({h['studi']} studi, {h['baris']} baris tabel)"))
                    editor.buka(h["docx"])
                elif j == 2:
                    tentukan_tema(s, p)
                elif j == 3:
                    tulis_draf(s, p)
                else:
                    h = buat_docx_draf(p)
                    ctx.say(ui.sukses(f"DOCX draf: {h['docx'].relative_to(p)} ({h['tema']} tema, {h['paragraf']} paragraf)"))
                    editor.buka(h["docx"])
            except ValueError as e:
                ctx.say(ui.peringatan(str(e)))
    except rob.KeluarRob:
        return


def _tunggu_manual(s: "rob.Sesi", p: Path, t: dict, data: dict) -> tuple[list[dict], list[str]]:
    out = p / rob.OUTBOX
    out.mkdir(parents=True, exist_ok=True)
    jawab_f = out / f"JAWABAN_{TAG_DRAF}_MANUAL.txt"
    jawab_f.write_text('{"paragraf": []}', encoding="utf-8")
    rob.buka_berkas_kerja(jawab_f)
    hasil, masalah = rob.tunggu_jawaban(s, jawab_f, lambda raw: _baca_manual(raw, t, data), f"draf {t['judul']}")
    from nrw import jalur_ai
    jalur_ai.tutup(s, [jawab_f])
    return hasil.get("paragraf", []), masalah


def _baca_manual(raw: str, t: dict, data: dict):
    paras, masalah = parse_draf(raw, t, data)
    return {"paragraf": paras}, masalah, not masalah and bool(paras), []
