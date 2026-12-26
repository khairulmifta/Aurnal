# -*- coding: utf-8 -*-
"""Penilaian risiko bias seluruhnya lewat CMD.

Alur:
  1. Pilih studi (Y dari log screening; atau tambah R/T).
  2. Deteksi desain bertingkat: JUDUL -> ABSTRAK -> TEKS LENGKAP (jika ada).
     Satu kategori: dipakai. Beberapa kategori: Anda pilih. Tidak ada: Anda pilih.
  3. Pilih mode kerja: satu per satu, atau batch (A, A+B, A+C, A+D) untuk semua studi.
  4. Opsi A (program lokal): kutipan dari teks untuk tiap pertanyaan. Tidak memberi penilaian.
     Opsi B (AI lokal, Ollama), C (AI online lewat clipboard), D (manual, bisa ragu-ragu).
  5. Penilaian domain (jika alat punya skala domain) dan keluaran CSV per baris pertanyaan.
Progres tersimpan setelah setiap jawaban. Setiap prompt punya opsi 0 = keluar.
"""
from __future__ import annotations

import csv
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path, PureWindowsPath
from typing import Callable, Optional

from nrw import editor, ui

MASTER = Path("02_LITERATURE_MAP") / "CANDIDATES_MASTER.csv"
LOG = Path("02_LITERATURE_MAP") / "SCREENING_LOG.jsonl"
TEKS_DIR = Path("04_EXTRACTION") / "TEXT_FOR_SIMILARITY"
SUMBER_PDF = Path("03_SOURCES")
KERJA = Path("04_EXTRACTION") / "RISIKO_BIAS"
OUTBOX = Path("AI_OUTBOX")
MAKS_TEKS = 60000
BATAS_BATCH_RISIKO = 120000   # karakter per file prompt batch
PERIODE_CEK_JAWABAN = 1.0    # detik antar pengecekan file jawaban
TENANG_S = 5.0              # detik file jawaban tidak berubah sebelum yang valid disimpan
INSTRUKSI_JSON = ("Bungkus jawaban HANYA dalam satu blok kode ```json ... ```. JSON harus valid: "
                  "kutip ganda di dalam teks ditulis \\\" ; 'pertanyaan' dan 'baris' harus DAFTAR [ ], bukan objek; "
                  "kunci utama = ID studi persis seperti di instruksi. Tanpa komentar di luar blok kode.")
VERSI_RISIKO = "2026-12-26 v12: tiga cara kerja AI online; skor 0 dikenali; tab editor ditutup dengan aman"
OLLAMA = "http://127.0.0.1:11434"
TIMEOUT_OLLAMA = 300
ULANG_OLLAMA = 1

# Kata kunci desain. Judul dulu, lalu abstrak, lalu teks lengkap hanya jika keduanya tidak memutuskan.
DESAIN_KATA = {
    "RCT": [r"randomi[sz]ed,? (?:\w+[- ]){0,3}(?:controlled|clinical)", r"randomi[sz]ed trial", r"\bRCTs?\b"],
    "non-RCT": [r"\bcohort\b", r"case[- ]control", r"cross[- ]sectional", r"retrospective", r"prospective (?:study|cohort)", r"non[- ]?randomi[sz]ed", r"quasi[- ]experimental"],
    "diagnostik": [r"diagnostic accuracy", r"sensitivity and specificity", r"\bAUC\b", r"area under the (?:curve|ROC)", r"diagnostic (?:test|value|performance)"],
    "prediksi": [r"prediction model", r"prognostic (?:model|score)", r"risk prediction", r"nomogram"],
    "hewan": [r"\bin vivo\b", r"\bmice\b", r"\bmouse\b", r"\brats?\b", r"\brabbits?\b", r"animal model", r"\bmurine\b", r"\b(?:mini)?pigs?\b",
              r"\bcats\b", r"\bdogs\b", r"\bsheep\b", r"\bgoats?\b", r"\bbeagles?\b"],
    "in vitro": [r"\bin vitro\b", r"cell culture", r"\bcultured\b", r"\bcell lines?\b", r"\bisolated (?:cells|MSCs|stem cells)\b",
                 r"western blot", r"\bq?(?:RT-)?q?PCR\b", r"cell viability", r"\bMTT\b", r"ultracentrifugation", r"alizarin red"],
    "review": [r"systematic(?:al)? review", r"meta-analys[ie]s", r"scoping review", r"narrative review", r"literature review", r"bibliometric",
               r"review article", r"\breview of\b", r"\b(?:this|the present|our|current) (?:\w+ )?(?:review|overview)\b", r"\bin this (?:\w+ )?(?:review|overview)\b",
               r"\bwe (?:\w+ )?(?:review|summari[sz]e|discuss)\b", r"\b(?:article|paper) (?:reviews|summari[sz]es|discusses|provides a (?:\w+ )?overview)\b",
               r"comprehensive overview", r"systematic analysis of (?:the )?literature", r"\bthe (?:presented |present )?review (?:systemati[sz]es|summari[sz]es|covers|focuses|discusses|can)\b"],
}
# Kata umum yang hanya bermakna "review" bila muncul di JUDUL. Di abstrak kata ini ada di hampir semua artikel.
REVIEW_JUDUL = [r"\badvance(?:s|ment|ments)?\b", r"\bprogress\b", r"\bemerging\b", r"\bperspectives?\b", r"current status", r"\bupdates?\b",
                r"\boverview\b", r"\binsights?\b", r"recent (?:developments|advances|progress)", r"\bprospects?\b", r"future directions?",
                r"state of the art", r"\btrends?\b", r"\boutlook\b", r"\broadmap\b", r"\bchallenges?\b", r"\breview\b"]
# Tujuan uji laboratorium. Hanya dipakai di judul; di abstrak review istilah ini juga sering muncul.
IN_VITRO_JUDUL = [r"(?:odonto|osteo)genic differentiation"]
SISTEMATIK = [r"systematic(?:al)? review", r"meta-analys[ie]s", r"scoping review", r"\bPRISMA\b"]
# Desain -> alat. "review" dipecah lagi (sistematik / naratif) di CMD.
ALAT_DARI_DESAIN = {
    "RCT": "RoB 2", "non-RCT": "ROBINS-I", "diagnostik": "QUADAS-2", "prediksi": "PROBAST",
    "hewan": "SYRCLE RoB", "in vitro": "Daftar mutu kustom", "review sistematik": "AMSTAR 2",
    "review naratif": "SANRA", "lainnya": "Daftar mutu umum",
}
# Skala penilaian domain per alat (kosong = tidak ada penilaian domain, hanya per pertanyaan / per item)
SKALA_DOMAIN = {
    "RoB 2": ["Low", "Some concerns", "High"],
    "ROBINS-I": ["Low", "Moderate", "Serious", "Critical", "No information"],
    "QUADAS-2": ["Low", "High", "Unclear"],
    "PROBAST": ["Low", "High", "Unclear"],
    "SYRCLE RoB": ["Low", "High", "Unclear"],
}
# Skala penilaian keseluruhan. Dikirim ke AI agar jawaban seragam dan bisa diberi warna.
SKALA_KESELURUHAN = {**SKALA_DOMAIN, "AMSTAR 2": ["High", "Moderate", "Low", "Critically low"], "SANRA": ["jumlah skor 0-12, contoh: 9/12"],
                     "Daftar mutu kustom": ["Baik", "Sedang", "Kurang"], "Daftar mutu umum": ["Baik", "Sedang", "Kurang"]}
# Isian yang bukan kutipan: diperlakukan sebagai "tidak ada kutipan", bukan "kutipan salah".
BUKAN_KUTIPAN = re.compile(r"^\W*(?:tidak jelas|tidak ada(?: \w+){0,4}|tidak ditemukan(?: \w+){0,4}|n/?a|n/?i|nr|none|not (?:reported|applicable))\W*$", re.I)
KATA_A_RB2 = {
    "1.1": ["random"], "1.2": ["conceal", "allocation sequence", "sealed"], "1.3": ["baseline", "imbalance"],
    "2.1": ["aware", "blind", "masked"], "2.2": ["aware", "blind", "masked", "carers"],
    "2.3": ["deviation", "co-intervention", "cointervention"], "2.4": ["unbalanced", "imbalance", "deviation"],
    "2.5": ["analysis", "analysed", "analyzed", "per-protocol", "as-treated"], "2.6": ["excluded", "analysed", "analyzed", "randomised group"],
    "3.1": ["available", "missing", "data for"], "3.2": ["missing", "bias"], "3.3": ["depend", "true value"], "3.4": ["likely", "true value"],
    "4.1": ["method", "measure", "instrument"], "4.2": ["ascertain", "differ", "measurement"],
    "4.3": ["assessor", "aware", "blind", "masked"], "4.4": ["influenced", "knowledge"], "4.5": ["likely", "influenced"],
    "5.1": ["pre-specified", "prespecified", "analysis plan", "protocol"], "5.2": ["selected", "outcome measure", "multiple"],
    "5.3": ["selected", "multiple analyses", "analyses"],
}
KOLOM_LONG = ["record_id", "studi", "judul", "desain", "alat", "domain_no", "domain", "pertanyaan_no", "pertanyaan",
              "jawaban", "kutipan", "kutipan_terverifikasi", "sumber_nilai", "catatan"]
SISTEM = ("Anda membantu penilaian risiko bias. Nilai hanya berdasarkan teks yang diberikan. "
          "Setiap jawaban wajib punya kutipan persis dari teks (maks 30 kata), dalam bahasa asli teks dan tanpa diterjemahkan. "
          "Jika tidak ada kalimat yang relevan, kosongkan kutipan dan pilih jawaban yang berarti tidak jelas atau tidak ada informasi. "
          "Jangan mengarang angka, nama, atau p-value. Keluarkan hanya JSON valid.")


class KeluarRob(Exception):
    """Pengguna memilih keluar; progres sudah tersimpan."""


# ------------------------------------------------------------ utilitas tampilan
def wrap(teks: str, indent: str = "    ", lebar: int = 96) -> list[str]:
    return textwrap.wrap(teks or "", width=lebar, initial_indent=indent, subsequent_indent=indent) or [indent]


# ------------------------------------------------------------ utilitas teks
def norm(s: str) -> str:
    """Huruf kecil, hanya huruf dan angka. Huruf non-Latin (Sirilik, Han, Yunani) dipertahankan."""
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\W_]+", " ", s).strip()


def sambung_pemenggalan(teks: str) -> str:
    """Sambung kata yang dipenggal di akhir baris PDF: 'experi-\\nments' -> 'experiments'."""
    return re.sub(r"(?<=[^\W\d_])[-\u00ad\u2010]\s*\n\s*(?=[^\W\d_])", "", teks or "")


def tanpa_pustaka(teks: str) -> str:
    """Buang daftar pustaka di akhir teks agar jatah karakter prompt dipakai untuk isi. Judul terakhir setelah 40% teks yang dipakai."""
    posisi = [m.start() for m in re.finditer(r"(?im)^\s*(?:\d+\.?\s*)?(?:references|bibliography|daftar pustaka|литература)\s*:?\s*$", teks or "")]
    posisi = [x for x in posisi if x >= 0.4 * len(teks)]
    return teks[:posisi[-1]].rstrip() + "\n[DAFTAR PUSTAKA TIDAK DIKIRIM]" if posisi else teks


def kalimat(teks: str) -> list[str]:
    return [k.strip() for k in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", teks or "")) if k.strip()]


def potong_kata(s: str, n: int = 30) -> str:
    w = s.split()
    return " ".join(w[:n]) + (" ..." if len(w) > n else "")


def kutipan_ada(kutipan: str, teks: str) -> bool:
    if not kutipan.strip():
        return False
    n_t, n_k = norm(teks), norm(kutipan)
    if not n_k:
        return False
    if n_k in n_t or n_k in norm(sambung_pemenggalan(teks)):
        return True
    kata_t, kata_k = n_t.split(), n_k.split()
    if len(kata_k) < 6:
        return False
    panjang = len(kata_k)
    for i in range(0, max(1, len(kata_t) - panjang + 1)):
        if difflib.SequenceMatcher(None, kata_t[i:i + panjang], kata_k).ratio() >= 0.9:
            return True
    return False


_ENTITAS_HTML = {"&#x20;": " ", "&nbsp;": " ", "&#160;": " ", "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'"}


def _normalisasi_struktur(obj: dict, info: list) -> None:
    """Terima bentuk yang umum salah: objek tunggal di tempat daftar. Hanya membungkus, tidak mengubah isi."""
    if isinstance(obj.get("domain"), dict):
        obj["domain"] = [obj["domain"]]
        info.append("'domain' yang berupa objek dibungkus menjadi daftar")
    if isinstance(obj.get("domain"), list):
        for dom in obj["domain"]:
            if isinstance(dom, dict) and isinstance(dom.get("pertanyaan"), dict):
                dom["pertanyaan"] = [dom["pertanyaan"]]
                info.append("'pertanyaan' yang berupa objek dibungkus menjadi daftar")
    if isinstance(obj.get("baris"), dict):
        obj["baris"] = [obj["baris"]]
        info.append("'baris' yang berupa objek dibungkus menjadi daftar")


def ekstrak_json_info(teks: str) -> tuple[Optional[dict], list, str]:
    """Ambil objek JSON dari jawaban AI dengan toleransi typo umum.
    Kembalikan (objek atau None, daftar perbaikan otomatis, pesan galat bila gagal)."""
    info: list = []
    raw = (teks or "").replace("\ufeff", "")
    for k, v in _ENTITAS_HTML.items():
        if k in raw:
            raw = raw.replace(k, v)
            info.append(f"entitas HTML {k} diganti")
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None, info, "tidak ditemukan objek JSON (harus diawali { dan diakhiri })"
    inti = raw[a:b + 1]
    perbaikan = re.sub(r"^```.*$", "", inti, flags=re.M)
    perbaikan = re.sub(r"\\[ \t]*$", "", perbaikan, flags=re.M)
    perbaikan = re.sub(r",(\s*[}\]])", r"\1", perbaikan)
    galat = ""
    for nama, kandidat in (("asli", inti), ("perbaikan", perbaikan)):
        if nama == "perbaikan" and perbaikan == inti:
            continue
        try:
            d = json.loads(kandidat, strict=False)
        except json.JSONDecodeError as e:
            line = kandidat.count("\n", 0, e.pos) + 1
            col = e.pos - (kandidat.rfind("\n", 0, e.pos) + 1) + 1
            galat = f"{e.msg} (baris {line}, kolom {col})"
            continue
        if not isinstance(d, dict):
            galat = "isi bukan objek JSON"
            continue
        if nama == "perbaikan":
            info.append("dirapikan otomatis: pagar kode, garis miring di akhir baris, koma berlebih")
        _normalisasi_struktur(d, info)
        for v in d.values():
            if isinstance(v, dict):
                _normalisasi_struktur(v, info)
        return d, list(dict.fromkeys(info)), ""
    return None, list(dict.fromkeys(info)), galat


def ekstrak_json(teks: str) -> Optional[dict]:
    d, _, _ = ekstrak_json_info(teks)
    return d


def cek_struktur_ai(d: dict) -> None:
    """Pastikan bentuk JSON sesuai format: domain = daftar objek, pertanyaan = daftar objek. Lempar ValueError yang jelas bila tidak."""
    if not isinstance(d.get("domain", []), list):
        raise ValueError("'domain' harus berupa daftar.")
    for i, dom in enumerate(d.get("domain", []), 1):
        if not isinstance(dom, dict):
            raise ValueError(f"'domain' urutan ke-{i} bukan objek (berupa teks). Minta AI mengikuti format JSON.")
        if not isinstance(dom.get("pertanyaan", []), list):
            raise ValueError(f"'pertanyaan' pada domain ke-{i} harus berupa daftar.")
        for j, q in enumerate(dom.get("pertanyaan", []), 1):
            if not isinstance(q, dict):
                raise ValueError(f"pertanyaan ke-{j} pada domain ke-{i} bukan objek (berupa teks).")


def pilihan_dari_opsi(opsi: str) -> list[str]:
    """'Y/PY/PN/N/NI (ya, ...)' -> ['Y','PY','PN','N','NI']; '0 (rendah) / 1 / 2 (tinggi)' -> ['0','1','2']."""
    bersih = re.sub(r"\([^)]*\)", "", opsi or "")
    return [x.strip() for x in bersih.split("/") if x.strip()]


# ------------------------------------------------------------ data
def baca_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def tulis_csv(path: Path, kolom: list, rows: list) -> Path:
    """Tulis CSV. Bila berkasnya terkunci (terbuka di Excel), tulis ke <nama>_BARU.csv supaya data tetap tersimpan."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for tujuan in (path, path.with_name(f"{path.stem}_BARU{path.suffix}"), path.with_name(f"{path.stem}_BARU_{time.strftime('%H%M%S')}{path.suffix}")):
        try:
            with tujuan.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=kolom, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            return tujuan
        except PermissionError:
            continue
    return path


_LOG: dict = {}


def muat_log_terbaru(p: Path) -> dict:
    """Keputusan screening terbaru per studi. Disimpan di memori selama berkasnya tidak berubah."""
    f = p / LOG
    kunci = (str(f), f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else None
    if kunci and _LOG.get("kunci") == kunci:
        return dict(_LOG["isi"])
    last: dict = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                last[d["record_id"]] = d
        _LOG.update(kunci=kunci, isi=dict(last))
    return last


_MASTER: dict = {}


def muat_master(p: Path) -> dict:
    """Master kandidat (belasan MB). Disimpan di memori selama berkasnya tidak berubah. Jangan mengubah isinya."""
    f = p / MASTER
    kunci = (str(f), f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else None
    if kunci is None:
        return {}
    if _MASTER.get("kunci") != kunci:
        _MASTER.update(kunci=kunci, isi={r["record_id"]: r for r in baca_csv(f)})
    return _MASTER["isi"]


def muat_katalog(wb_dir: Path) -> dict:
    out: dict = {}
    for r in baca_csv(wb_dir / "config" / "katalog_risiko_bias.csv"):
        a = out.setdefault(r["alat"], {"pertanyaan": [], "domain": {}, "sumber": r.get("sumber", ""), "status": r.get("status_verifikasi", "")})
        a["domain"][int(r["domain_no"] or 0)] = r["domain"]
        if r["pertanyaan_no"] not in ("", "-", "A", "A1", "A2", "A3") and r["pertanyaan"] not in ("", "-"):
            a["pertanyaan"].append({"domain_no": int(r["domain_no"] or 0), "domain": r["domain"], "no": r["pertanyaan_no"],
                                    "teks": r["pertanyaan"], "opsi": r["opsi_jawaban"], "status": r["status_verifikasi"]})
    return out


def cari_teks(p: Path, rid: str) -> tuple[str, str]:
    """Kembalikan (teks, asal). Urutan: TEXT_FOR_SIMILARITY, lalu PDF/TXT di 03_SOURCES (PDF diekstrak dan disimpan)."""
    folder = p / TEKS_DIR
    for f in sorted(folder.glob(f"*_{rid}.txt")) if folder.exists() else []:
        return f.read_text(encoding="utf-8", errors="replace"), str(f.name)
    src = p / SUMBER_PDF
    if not src.exists():
        return "", ""
    for f in sorted(src.rglob(f"*{rid}*.txt")):
        return f.read_text(encoding="utf-8", errors="replace"), str(f.name)
    for f in sorted(src.rglob(f"*{rid}*.pdf")):
        teks = ekstrak_pdf(f)
        if teks:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{f.stem}.txt").write_text(teks, encoding="utf-8")
            return teks, f.name
    return "", ""


def ekstrak_pdf(path: Path) -> str:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return ""
    try:
        with fitz.open(str(path)) as doc:
            return "\n".join(page.get_text("text") for page in doc)
    except Exception:  # noqa: BLE001 - PDF rusak: lanjut sebagai tidak ada teks
        return ""


def lokasi_teks_yang_diharapkan(p: Path, rid: str) -> str:
    return f"{SUMBER_PDF}\\...\\*_{rid}.pdf  atau  {TEKS_DIR}\\*_{rid}.txt"


# ------------------------------------------------------------ desain
def _cocok(kategori: str, bagian: str, judul: bool = False) -> bool:
    pola = DESAIN_KATA[kategori] + ({"review": REVIEW_JUDUL, "in vitro": IN_VITRO_JUDUL}.get(kategori, []) if judul else [])
    return any(re.search(x, bagian, flags=re.I) for x in pola)


def deteksi_desain(judul: str, abstrak: str, teks: str = "", doc_type: str = "") -> tuple[str, list[str], str]:
    """Kembalikan (status, kategori, sumber_keputusan). status: satu | konflik | tidak_ada.
    Beberapa kategori sekaligus diselesaikan dengan aturan tetap sebelum bertanya:
      - jenis dokumen 'review' di metadata mengalahkan yang lain;
      - uji acak pada hewan -> hewan (RoB 2 untuk uji pada manusia; SYRCLE untuk hewan);
      - hewan + in vitro -> hewan (bagian in vivo yang menentukan alat)."""
    if re.search(r"\breview\b", doc_type or "", re.I):
        return "satu", ["review"], "jenis dokumen di metadata"
    tahap = [("judul", judul or ""), ("abstrak", abstrak or "")]
    if teks:
        tahap.append(("teks lengkap", teks[:8000]))
    for nama, bagian in tahap:
        cocok = [k for k in DESAIN_KATA if _cocok(k, bagian, nama == "judul")]
        if "hewan" in cocok and set(cocok) <= {"hewan", "RCT", "in vitro"}:
            cocok = ["hewan"]
        if len(cocok) == 1:
            return "satu", cocok, nama
        if len(cocok) > 1:
            return "konflik", cocok, nama
    return "tidak_ada", [], ""


def jenis_review(judul: str, abstrak: str) -> tuple[str, str]:
    """(desain, alasan). AMSTAR 2 hanya untuk review sistematik. Bibliometrik tidak punya alat khusus di katalog."""
    if re.search(r"bibliometric", judul or "", re.I):
        return "lainnya", "analisis bibliometrik; AMSTAR 2 dan SANRA tidak berlaku"
    if any(re.search(x, f"{judul} {abstrak}", re.I) for x in SISTEMATIK):
        return "review sistematik", "review sistematik"
    return "review naratif", "review tanpa penanda sistematik"


def usul_desain(m: dict, teks: str = "") -> tuple[str, str]:
    """Usulan desain otomatis untuk satu studi: (desain, alasan). Desain kosong = harus dipilih manusia."""
    status, kat, sumber = deteksi_desain(m.get("title", ""), m.get("abstract", ""), teks, m.get("doc_type", ""))
    if status != "satu":
        return "", (f"kata kunci {', '.join(kat)} muncul bersamaan di {sumber}" if kat else "tidak ada kata kunci desain")
    if kat[0] == "review":
        desain, alasan = jenis_review(m.get("title", ""), m.get("abstract", ""))
        return desain, f"{alasan}; terbaca dari {sumber}"
    return kat[0], f"terdeteksi di {sumber}"


def audit_desain(p: Path) -> list[dict]:
    """Studi yang alatnya tersimpan berbeda dari usulan otomatis. Hanya membaca."""
    master, hasil = muat_master(p), []
    for f in sorted((p / KERJA).glob("R*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        rid = f.stem
        if rid not in master or d.get("desain_dikunci"):
            continue
        desain, alasan = usul_desain(master[rid], cari_teks(p, rid)[0])
        baru = ALAT_DARI_DESAIN.get(desain, "")
        if baru and baru != d.get("alat"):
            hasil.append({"rid": rid, "judul": master[rid].get("title", ""), "alat_lama": d.get("alat", ""), "alat_baru": baru,
                          "desain_baru": desain, "alasan": alasan})
    return hasil


def kunci_desain(p: Path, rids: list[str]) -> None:
    """Pengguna memilih mempertahankan alat yang sekarang: jangan ditanyakan lagi."""
    for rid in rids:
        d = muat_studi_json(p, rid)
        if d:
            simpan_studi(p, rid, {**d, "desain_dikunci": True})


def terapkan_desain(p: Path, usulan: list[dict]) -> None:
    """Ganti alat menurut usulan. Penilaian lama dicadangkan, lalu dikosongkan karena pertanyaannya berbeda."""
    for u in usulan:
        _cadangkan(p, u["rid"])
        d = muat_studi_json(p, u["rid"]) or {}
        d.update({"desain": u["desain_baru"], "alat": u["alat_baru"], "desain_keterangan": u["alasan"], "domain": [], "penilaian_keseluruhan": ""})
        simpan_studi(p, u["rid"], d)


# ------------------------------------------------------------ opsi A
def opsi_a(alat: str, katalog: dict, teks: str) -> list[dict]:
    hasil = []
    kal = kalimat(teks)
    for q in katalog.get(alat, {}).get("pertanyaan", []):
        kata = KATA_A_RB2.get(q["no"]) if alat == "RoB 2" else None
        if not teks:
            hasil.append({"no": q["no"], "jawaban": "TEKS BELUM ADA", "kutipan": "", "catatan": "PDF/teks studi belum tersedia"})
            continue
        if not kata:
            hasil.append({"no": q["no"], "jawaban": "BELUM ADA ATURAN", "kutipan": "", "catatan": "program lokal belum punya kata kunci untuk pertanyaan ini"})
            continue
        cocok = [k for k in kal if any(w in k.lower() for w in kata)]
        if not cocok:
            hasil.append({"no": q["no"], "jawaban": "TIDAK DITEMUKAN", "kutipan": "", "catatan": "tidak ada kalimat dengan kata kunci: " + ", ".join(kata)})
        else:
            hasil.append({"no": q["no"], "jawaban": "PERIKSA", "kutipan": " || ".join(potong_kata(k) for k in cocok[:3]),
                          "catatan": f"{len(cocok)} kalimat cocok; keputusan tetap di tangan Anda"})
    return hasil


# ------------------------------------------------------------ opsi B (Ollama)
def daftar_model() -> list[str]:
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=10) as r:
            return [m["name"] for m in json.loads(r.read().decode("utf-8")).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError):
        return []


def panggil_ollama(model: str, prompt: str, sistem: str) -> str:
    body = json.dumps({"model": model, "stream": False, "think": False, "options": {"temperature": 0},
                       "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": prompt}]}).encode("utf-8")
    req = urllib.request.Request(OLLAMA + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    terakhir: Exception | None = None
    for _ in range(ULANG_OLLAMA + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_OLLAMA) as r:
                return json.loads(r.read().decode("utf-8"))["message"]["content"]
        except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
            terakhir = e
            time.sleep(2)
    raise RuntimeError(f"Ollama gagal setelah {ULANG_OLLAMA + 1} percobaan: {terakhir}")


# ------------------------------------------------------------ prompt
def bangun_prompt(studi: str, alat: str, desain: str, katalog: dict, teks: str) -> tuple[str, bool]:
    teks = tanpa_pustaka(teks)
    potong = len(teks) > MAKS_TEKS
    isi = teks[:MAKS_TEKS] + ("\n[TEKS DIPOTONG: bagian akhir tidak dikirim]" if potong else "")
    daftar = "\n".join(f"- {q['no']} ({q['domain']}): {q['teks']} | opsi: {q['opsi']}" for q in katalog.get(alat, {}).get("pertanyaan", []))
    daftar = daftar or "(alat ini tidak punya daftar pertanyaan terstruktur; nilai per item sesuai isi teks)"
    prompt = (f"Studi: {studi}\nAlat: {alat}\nDesain: {desain}\n\nPertanyaan:\n{daftar}\n\n"
              "Format keluaran: JSON dengan kunci studi, alat, desain, domain (daftar: domain_no, nama, "
              "pertanyaan[no, jawaban, kutipan, catatan], penilaian_domain), penilaian_keseluruhan, catatan_umum.\n"
              + (f"penilaian_domain: tulis persis salah satu dari {' / '.join(SKALA_DOMAIN[alat])}.\n" if alat in SKALA_DOMAIN else "")
              + (f"penilaian_keseluruhan: tulis persis salah satu dari {' / '.join(SKALA_KESELURUHAN[alat])}. Penjelasan ditulis di catatan_umum.\n" if alat in SKALA_KESELURUHAN else "") + "\n"
              f"TEKS STUDI:\n{isi}")
    return prompt, potong


# ------------------------------------------------------------ penyimpanan
def muat_studi_json(p: Path, rid: str) -> Optional[dict]:
    f = p / KERJA / f"{rid}.json"
    return rapikan_studi(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else None


_KATALOG_BAWAAN: dict = {}


def katalog_bawaan() -> dict:
    if not _KATALOG_BAWAAN:
        _KATALOG_BAWAAN.update(muat_katalog(Path(__file__).resolve().parent.parent))
    return _KATALOG_BAWAAN


def nilai_baku(nilai, alat: str) -> str:
    """'Low risk' -> 'Low' menurut skala alat. Isian lain dibiarkan apa adanya."""
    teks = str(nilai or "").strip()
    inti = re.sub(r"\s+(?:risk|concern)(?: of bias)?$", "", teks, flags=re.I)
    for skala in SKALA_DOMAIN.get(alat, []):
        if skala.lower() in (teks.lower(), inti.lower()):
            return skala
    return teks


def rapikan_studi(d: dict) -> dict:
    """Seragamkan data tersimpan: nomor pertanyaan = teks, nomor domain = angka, teks pertanyaan diisi dari katalog, skala baku.
    AI kadang menulis nomor sebagai angka (1) dan katalog sebagai teks ('1'); tanpa ini jawaban final tidak dikenali."""
    alat = d.get("alat") or ""
    nama_domain = katalog_bawaan().get(alat, {}).get("domain", {})
    teks_q = {str(q["no"]): q["teks"] for q in katalog_bawaan().get(alat, {}).get("pertanyaan", [])}
    for dom in d.get("domain") or []:
        if str(dom.get("domain_no", "")).strip().isdigit():
            dom["domain_no"] = int(str(dom["domain_no"]).strip())
        dom["nama"] = nama_domain.get(dom.get("domain_no")) or dom.get("nama", "")
        if dom.get("penilaian_domain") is not None:
            dom["penilaian_domain"] = str(dom["penilaian_domain"]).strip()
        if dom.get("penilaian_domain"):
            dom["penilaian_domain"] = nilai_baku(dom["penilaian_domain"], alat)
        for q in dom.get("pertanyaan") or []:
            q["no"] = str(q.get("no", "")).strip()
            q["jawaban"] = "" if q.get("jawaban") is None else str(q["jawaban"]).strip()      # skor 0 (SANRA) adalah jawaban, bukan kosong
            if not q.get("teks"):
                q["teks"] = teks_q.get(q["no"], "")
    if d.get("penilaian_keseluruhan"):
        d["penilaian_keseluruhan"] = nilai_baku(d["penilaian_keseluruhan"], alat)
    return d


def pertanyaan_kurang(d: dict, katalog: Optional[dict] = None) -> list[str]:
    """Nomor pertanyaan wajib yang belum punya jawaban final (B, C, atau D)."""
    kat = katalog or katalog_bawaan()
    final = {str(q.get("no")) for q in d_pertanyaan(d) if _final(q)}
    return [str(q["no"]) for q in kat.get(d.get("alat") or "", {}).get("pertanyaan", []) if str(q["no"]) not in final]


def simpan_studi(p: Path, rid: str, data: dict) -> None:
    folder = p / KERJA
    folder.mkdir(parents=True, exist_ok=True)
    data = rapikan_studi(data)
    (folder / f"{rid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    gabung_long(p)
    gabung_ringkas(p)


def gabung_long(p: Path) -> Path:
    rows = []
    folder = p / KERJA
    folder.mkdir(parents=True, exist_ok=True)
    for f in sorted(folder.glob("R*.json")):
        d = rapikan_studi(json.loads(f.read_text(encoding="utf-8")))
        rid = f.stem
        base = {"record_id": rid, "studi": d.get("studi", ""), "judul": d.get("judul", ""), "desain": d.get("desain", ""), "alat": d.get("alat", "")}
        for dom in d.get("domain", []):
            for q in dom.get("pertanyaan", []):
                rows.append({**base, "domain_no": dom.get("domain_no", ""), "domain": dom.get("nama", ""),
                             "pertanyaan_no": q.get("no", ""), "pertanyaan": q.get("teks", ""), "jawaban": q.get("jawaban", ""),
                             "kutipan": q.get("kutipan", ""), "kutipan_terverifikasi": q.get("kutipan_terverifikasi", ""),
                             "sumber_nilai": q.get("sumber", ""), "catatan": q.get("catatan", "")})
            if dom.get("penilaian_domain"):
                rows.append({**base, "domain_no": dom.get("domain_no", ""), "domain": dom.get("nama", ""), "pertanyaan_no": "PENILAIAN_DOMAIN",
                             "pertanyaan": "", "jawaban": dom.get("penilaian_domain", ""), "kutipan": "", "kutipan_terverifikasi": "",
                             "sumber_nilai": dom.get("sumber", ""), "catatan": dom.get("catatan", "")})
    return tulis_csv(folder / "RISIKO_BIAS_LONG.csv", KOLOM_LONG, rows)


def _final(q: dict) -> bool:
    return bool(q.get("jawaban")) and q.get("sumber") not in ("A_program", None, "")


def gabung_ringkas(p: Path) -> Path:
    """Satu baris per studi: status, jumlah pertanyaan final, dan penilaian tiap domain (kolom dinamis)."""
    folder = p / KERJA
    folder.mkdir(parents=True, exist_ok=True)
    rows, kolom_domain = [], []
    for f in sorted(folder.glob("R*.json")):
        d = rapikan_studi(json.loads(f.read_text(encoding="utf-8")))
        qs = d_pertanyaan(d)
        kurang = pertanyaan_kurang(d)
        total = max(len(qs), len(katalog_bawaan().get(d.get("alat") or "", {}).get("pertanyaan", [])))   # dihitung dari katalog
        final = sum(1 for q in qs if _final(q))
        ragu = sum(1 for q in qs if q.get("jawaban") == "RAGU")
        ya = sum(1 for q in qs if q.get("kutipan_terverifikasi") == "ya")
        tidak = sum(1 for q in qs if q.get("kutipan_terverifikasi") == "tidak")
        if total and final and not kurang:
            status = "selesai"
        elif final:
            status = "sebagian"
        else:
            status = "belum dinilai"
        if d.get("alat") in ("", "tidak ada", None):
            status = "desain belum pasti"
        row = {"record_id": f.stem, "studi": d.get("studi", ""), "judul": d.get("judul", ""), "desain": d.get("desain", ""),
               "alat": d.get("alat", ""), "status": status, "pertanyaan_total": total, "pertanyaan_final": final,
               "ragu_ragu": ragu, "kutipan_terverifikasi_ya": ya, "kutipan_tidak_terverifikasi": tidak,
               "sumber": ",".join(sorted({q.get("sumber", "") for q in qs if q.get("sumber")}))}
        for dom in d.get("domain", []):
            if dom.get("penilaian_domain") is None:
                continue
            nama_kolom = f"Domain {dom.get('domain_no', '')}: {dom.get('nama', '')}"
            if nama_kolom not in kolom_domain:
                kolom_domain.append(nama_kolom)
            row[nama_kolom] = dom.get("penilaian_domain", "")
        rows.append(row)
    tetap = ["record_id", "studi", "judul", "desain", "alat", "status", "pertanyaan_total", "pertanyaan_final",
             "ragu_ragu", "kutipan_terverifikasi_ya", "kutipan_tidak_terverifikasi", "sumber"]
    return tulis_csv(folder / "RISIKO_BIAS_RINGKAS.csv", tetap + kolom_domain, [{k: row.get(k, "") for k in tetap + kolom_domain} for row in rows])


def tampilkan_ringkas(s: "Sesi") -> None:
    """Cetak ringkasan per studi di CMD (warna: hijau selesai, kuning sebagian, merah belum)."""
    path = s.p / KERJA / "RISIKO_BIAS_RINGKAS.csv"
    rows = baca_csv(path)
    if not rows:
        return
    s.cetak("")
    s.cetak(ui.warnai("  RINGKASAN RISIKO BIAS", "bold", "magenta"))
    for r in rows:
        warna = {"selesai": "hijau", "sebagian": "kuning"}.get(r["status"], "merah")
        s.cetak(f"  {ui.warnai(r['record_id'], 'bold')}  {r['alat'] or '-':<18} "
                f"{ui.warnai(r['status'], 'bold', warna)}  {r['pertanyaan_final']}/{r['pertanyaan_total']} pertanyaan  "
                f"ragu:{r['ragu_ragu']}  kutipan ok:{r['kutipan_terverifikasi_ya']}")
    s.cetak(ui.info(f"Tabel lengkap: {path.relative_to(s.p)}"))


def verifikasi_kutipan(d: dict, teks: str) -> dict:
    for dom in d.get("domain", []):
        for q in dom.get("pertanyaan", []):
            kut = str(q.get("kutipan") or "").strip()
            if BUKAN_KUTIPAN.match(kut):
                kut = q["kutipan"] = ""
            if not kut:
                q["kutipan_terverifikasi"] = "-"
                continue
            bagian_k = [b.strip() for b in kut.split("||") if b.strip()]
            q["kutipan_terverifikasi"] = "ya" if teks and bagian_k and all(kutipan_ada(b, teks) for b in bagian_k) else "tidak"
    return d


def dari_json_ai(teks_ai: str, sumber: str, teks: str, meta: dict) -> dict:
    d = ekstrak_json(teks_ai)
    if d is None:
        raise ValueError("Jawaban tidak berisi JSON yang valid (kemungkinan terpotong, atau yang tersalin bukan jawabannya).")
    cek_struktur_ai(d)
    d.update({k: v for k, v in meta.items()})
    for dom in d.get("domain", []):
        dom["sumber"] = sumber
        for q in dom.get("pertanyaan", []):
            q["sumber"] = sumber
    return verifikasi_kutipan(d, teks)


def gabung_jawaban_final(baru: dict, lama: dict) -> dict:
    """Hasil A ulang tidak boleh menimpa jawaban B/C/D yang sudah final."""
    simpan = {(dom.get("domain_no"), q.get("no")): q for dom in lama.get("domain", []) for q in dom.get("pertanyaan", []) if _final(q)}
    if not simpan:
        return baru
    for dom in baru.get("domain", []):
        for i, q in enumerate(dom.get("pertanyaan", [])):
            lama_q = simpan.get((dom.get("domain_no"), q.get("no")))
            if lama_q:
                dom["pertanyaan"][i] = lama_q
    for dom in lama.get("domain", []):
        if dom.get("penilaian_domain"):
            for db in baru.get("domain", []):
                if db.get("domain_no") == dom.get("domain_no") and not db.get("penilaian_domain"):
                    db["penilaian_domain"] = dom["penilaian_domain"]
                    db["sumber"] = dom.get("sumber", db.get("sumber"))
    return baru


def dari_program_a(meta: dict, katalog: dict, hasil_a: list[dict], teks: str) -> dict:
    per = {h["no"]: h for h in hasil_a}
    domains: dict = {}
    for q in katalog.get(meta["alat"], {}).get("pertanyaan", []):
        h = per.get(q["no"], {})
        dom = domains.setdefault(q["domain_no"], {"domain_no": q["domain_no"], "nama": q["domain"], "pertanyaan": [], "penilaian_domain": "", "sumber": "A_program"})
        dom["pertanyaan"].append({"no": q["no"], "teks": q["teks"], "jawaban": h.get("jawaban", ""), "kutipan": h.get("kutipan", ""), "catatan": h.get("catatan", ""), "sumber": "A_program"})
    d = {**meta, "domain": list(domains.values()), "penilaian_keseluruhan": "", "catatan_umum": "Hasil program lokal: kutipan saja, bukan penilaian."}
    return verifikasi_kutipan(d, teks)


# ------------------------------------------------------------ CMD
class Sesi:
    def __init__(self, ctx, p: Path, wb_dir: Path, clip_fn: Optional[Callable[[], str]] = None):
        self.ctx = ctx
        self.p = p
        self.wb = wb_dir
        self.katalog = muat_katalog(wb_dir)
        self.clip_fn = clip_fn or baca_clipboard

    def tanya(self, pesan: str) -> str:
        jawab = self.ctx.ask(ui.warnai(pesan, "bold")).strip()
        if jawab == "0":
            raise KeluarRob()
        return jawab

    def cetak(self, s: str = "") -> None:
        self.ctx.say(s)

    def pilih(self, judul: str, pilihan: list, bawaan: Optional[str] = None) -> int:
        """Tampilkan pilihan bernomor. Pilihan berupa teks atau (nama, deskripsi). Kembalikan indeks 1-based."""
        self.cetak("")
        self.cetak(ui.warnai(judul, "bold", "magenta"))
        for i, t in enumerate(pilihan, 1):
            nama, ket = t if isinstance(t, tuple) else (t, "")
            self.cetak(f"  {ui.warnai(f'[{i}]', 'bold', 'cyan')} {ui.warnai(nama, 'bold') if ket else nama}")
            for b in ui.bungkus(ket, "      ") if ket else []:
                self.cetak(ui.redup(b))
        self.cetak(f"  {ui.warnai('[0]', 'bold', 'cyan')} {ui.redup('Keluar (progres tersimpan)')}")
        while True:
            awal = f" (Enter = {bawaan})" if bawaan else ""
            j = self.tanya(f"Pilih nomor{awal}: ") or (bawaan or "")
            if j.isdigit() and 1 <= int(j) <= len(pilihan):
                return int(j)
            self.cetak(ui.peringatan("Masukkan nomor yang tersedia."))


_UTF8 = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; [Console]::InputEncoding=[System.Text.Encoding]::UTF8; "


def baca_clipboard() -> str:
    """Baca teks dari clipboard Windows sebagai UTF-8. Di sistem lain kembalikan kosong."""
    if sys.platform.startswith("win"):
        out = subprocess.run(["powershell", "-NoProfile", "-Command", _UTF8 + "Get-Clipboard -Raw"],
                             capture_output=True, text=True, encoding="utf-8", timeout=20)
        return out.stdout or ""
    return ""


def salin_clipboard(teks: str) -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", _UTF8 + "$input | Set-Clipboard"],
                       input=teks, text=True, encoding="utf-8", timeout=20)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def jalankan(ctx, p: Path, wb_dir: Path, clip_fn=None) -> None:
    s = Sesi(ctx, p, wb_dir, clip_fn)
    ctx.say(ui.bagian("Menilai risiko bias"))
    ctx.say(ui.redup("  Ketik 0 kapan saja untuk keluar. Progres tersimpan dan bisa dilanjutkan nanti."))
    try:
        studi = pilih_studi(s)
        studi = tanya_revisi(s, studi)
        if not studi:
            s.cetak(ui.peringatan("Tidak ada studi yang dikerjakan."))
            return
        mode = pilih_mode(s)
        selesaikan_desain(s, studi)
        kosong = [rid for rid in studi if not cari_teks(p, rid)[0]]
        if kosong:
            didapat = ambil_teks_otomatis(s, kosong)
            sisa = [rid for rid in kosong if rid not in didapat]
            if sisa:
                s.cetak(ui.peringatan(f"{len(sisa)} studi belum punya teks dan tidak ada PDF open access yang sah: {', '.join(sisa)}"))
                s.cetak("    Untuk studi ini, PDF perlu Anda ambil sendiri (menu Browser manual), lalu taruh di 03_SOURCES\\MANUAL_DOWNLOADS\\.")
        if mode == "ALL":
            jalankan_semua(s, studi)
        else:
            for rid in studi:
                proses_studi(s, rid, mode)
        tampilkan_ringkas(Sesi(ctx, p, wb_dir))
        ctx.say(ui.sukses("Selesai. Tabel: 04_EXTRACTION\\RISIKO_BIAS\\RISIKO_BIAS_RINGKAS.csv"))
    except KeluarRob:
        gabung_long(p)
        ctx.say(ui.info("Keluar. Progres tersimpan di 04_EXTRACTION\\RISIKO_BIAS."))


def _sudah_dinilai(p: Path, rid: str) -> bool:
    """True bila studi sudah punya minimal satu jawaban terisi di KERJA/<rid>.json."""
    def ada(node) -> bool:
        if isinstance(node, dict):
            if str(node.get("jawaban", "")).strip():
                return True
            return any(ada(v) for v in node.values())
        if isinstance(node, list):
            return any(ada(v) for v in node)
        return False
    return ada(muat_studi_json(p, rid) or {})


def _cadangkan(p: Path, rid: str) -> None:
    """Salin jawaban lama ke KERJA/cadangan sebelum dinilai ulang. Jawaban lama tidak pernah hilang diam-diam."""
    src = p / KERJA / f"{rid}.json"
    if src.exists():
        dst = p / KERJA / "cadangan"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst / f"{rid}_{time.strftime('%Y%m%d_%H%M%S')}.json")


def tanya_revisi(s: "Sesi", studi: list[str]) -> list[str]:
    """Jika ada studi yang sudah pernah dinilai, tanyakan: lewati atau revisi (nilai ulang dengan cadangan)."""
    sudah = [rid for rid in studi if _sudah_dinilai(s.p, rid)]
    s.revisi = False
    if not sudah:
        return studi
    s.cetak(ui.info(f"{len(sudah)} studi sudah pernah dinilai: {', '.join(sudah)}"))
    j = s.pilih("Bagaimana dengan studi yang sudah dinilai?", [
        "Lewati yang sudah dinilai, kerjakan sisanya",
        "Revisi: nilai ulang semua yang dipilih (jawaban lama dicadangkan ke KERJA\\cadangan)",
    ], "1")
    if j == 1:
        return [rid for rid in studi if rid not in sudah]
    for rid in sudah:
        _cadangkan(s.p, rid)
    s.revisi = True
    s.cetak(ui.sukses(f"Jawaban lama {len(sudah)} studi dicadangkan. Penilaian akan menggantinya."))
    return studi


def pilih_studi(s: Sesi) -> list[str]:
    log = muat_log_terbaru(s.p)
    master = muat_master(s.p)
    y = sorted(k for k, v in log.items() if v["keputusan"] == "Y")
    lain = sorted(k for k, v in log.items() if v["keputusan"] in ("R", "T"))
    s.cetak(ui.info(f"Studi Y: {len(y)}. Studi R/T lain: {len(lain)}."))
    j = s.pilih("Mulai dengan:", ["Semua studi Y", "Pilih nomor dari daftar Y", "Ikutkan juga studi R dan T"], "1")
    if j == 1:
        return y
    gabungan = y + lain if j == 3 else y
    for i, rid in enumerate(gabungan, 1):
        judul = master.get(rid, {}).get("title", "")
        s.cetak(f"  {i:3}. [{log[rid]['keputusan']}] {rid} {judul[:80]}")
    raw = s.tanya("Masukkan nomor dipisah koma (contoh 1,3,5) atau Enter untuk semua: ")
    if not raw:
        return gabungan if j == 3 else y
    idx = [int(x) for x in re.findall(r"\d+", raw) if 1 <= int(x) <= len(gabungan)]
    return [gabungan[i - 1] for i in idx]


def pilih_mode(s: Sesi) -> str:
    j = s.pilih("Bagaimana studi dikerjakan?", [
        ("Satu per satu", "Pilih penilai untuk setiap studi, atau lewati."),
        ("Cari kutipan saja", "Program menandai kalimat yang relevan tanpa memberi penilaian."),
        ("Sekaligus (bawaan)", "Pilih penilai satu kali untuk semua studi."),
    ], "3")
    return {1: "satu", 2: "A", 3: "ALL"}[j]


def selesaikan_desain(s: Sesi, studi: list[str]) -> None:
    """Deteksi desain semua studi dulu; yang tidak pasti ditanyakan sekali di awal."""
    master = muat_master(s.p)
    for rid in studi:
        simpan = muat_studi_json(s.p, rid) or {}
        if simpan.get("desain") and simpan.get("alat") in s.katalog:
            continue
        m = master.get(rid, {})
        teks, _ = cari_teks(s.p, rid)
        desain, keterangan = usul_desain(m, teks)
        if desain:
            s.cetak(ui.info(f"{rid}: {desain} -> {ALAT_DARI_DESAIN.get(desain, '-')} ({keterangan})"))
        else:
            _, kat, sumber = deteksi_desain(m.get("title", ""), m.get("abstract", ""), teks, m.get("doc_type", ""))
            opsi = (kat or list(DESAIN_KATA)) + ["lainnya", "ragu-ragu"]
            s.cetak(ui.warnai(f"  {m.get('title', '')}", "bold"))
            desain = opsi[s.pilih(f"Desain studi {rid}: {keterangan}. Pilih:", opsi) - 1]
            if desain == "review":
                desain, keterangan = jenis_review(m.get("title", ""), m.get("abstract", ""))
            else:
                keterangan = "dipilih di CMD"
        simpan_studi(s.p, rid, {**simpan, "record_id": rid, "studi": m.get("authors", "")[:40] + f" ({m.get('year', '')})",
                               "judul": m.get("title", ""), "desain": desain, "alat": ALAT_DARI_DESAIN.get(desain, "tidak ada"),
                               "desain_keterangan": keterangan, "domain": simpan.get("domain", [])})


def proses_studi(s: Sesi, rid: str, mode: str) -> None:
    master = muat_master(s.p)
    m = master.get(rid, {})
    judul = m.get("title", "")
    studi = m.get("authors", "")[:40] + f" ({m.get('year', '')})"
    simpan = muat_studi_json(s.p, rid) or {}
    desain = simpan.get("desain", "")
    alat = simpan.get("alat", "")
    teks, asal_teks = cari_teks(s.p, rid)
    s.cetak("")
    s.cetak(ui.warnai(f"{studi}  [{rid}]", "bold", "biru"))
    for b in wrap(judul, indent="  ", lebar=96):
        s.cetak(ui.warnai(b, "bold"))
    s.cetak(f"    Desain: {ui.warnai(desain, 'bold', 'hijau')}  |  Alat: {ui.warnai(alat, 'bold', 'hijau')}")
    if desain == "ragu-ragu" or alat == "tidak ada":
        s.cetak(ui.peringatan("Desain belum pasti. Studi ini ditandai untuk tinjauan manual dan dilewati."))
        return
    if not teks:
        s.cetak(ui.peringatan("Teks PDF studi ini belum ditemukan. Opsi A, B, dan C tidak bisa jalan untuk studi ini."))
        s.cetak(f"    Taruh PDF bernama ...{rid}.pdf di {SUMBER_PDF}\\ (misal MANUAL_DOWNLOADS), lalu jalankan lagi.")
        s.cetak(f"    Alternatif: teks yang sudah Anda buat, simpan sebagai ...{rid}.txt di {TEKS_DIR}\\")
        if mode == "satu":
            j = s.pilih("Lanjutkan dengan:", ["D: manual (tanpa teks, Anda isi dari PDF yang Anda baca)", "Lewati dan lanjut studi berikutnya"], "2")
            if j == 2:
                return
            jalankan_d(s, rid, studi, judul, alat, desain, "")
        elif mode in ("AD",):
            jalankan_d(s, rid, studi, judul, alat, desain, "")
        return
    s.cetak(ui.info(f"Teks dari: {asal_teks}"))
    if alat not in s.katalog:
        s.cetak(ui.peringatan(f"Alat {alat} belum punya pertanyaan di katalog."))
        return
    hasil_a = opsi_a(alat, s.katalog, teks)
    baru = dari_program_a({"record_id": rid, "studi": studi, "judul": judul, "desain": desain, "alat": alat}, s.katalog, hasil_a, teks)
    lama = {} if getattr(s, "revisi", False) else (muat_studi_json(s.p, rid) or {})
    simpan = gabung_jawaban_final(baru, lama)
    simpan_studi(s.p, rid, simpan)
    s.cetak(ui.sukses(f"A (program lokal) selesai: {sum(1 for h in hasil_a if h['kutipan'])} dari {len(hasil_a)} pertanyaan punya kutipan."))
    if mode == "A":
        return
    if mode == "AB":
        jalankan_b(s, rid, studi, judul, alat, desain, teks, otomatis=True)
        return
    if mode == "AC":
        jalankan_c(s, rid, studi, judul, alat, desain, teks)
        return
    if mode == "AD":
        jalankan_d(s, rid, studi, judul, alat, desain, teks)
        return
    while True:
        j = s.pilih("Lanjutkan dengan:", [
            "Pakai hasil A langsung untuk studi ini",
            "B: AI lokal (Ollama) otomatis",
            "C: AI online (prompt otomatis, tempel jawaban lewat clipboard)",
            "D: manual (pertanyaan satu per satu di CMD, bisa ragu-ragu)",
            "Lewati studi ini (lanjut ke studi berikutnya)",
        ], "1")
        if j == 1:
            return
        if j == 2 and jalankan_b(s, rid, studi, judul, alat, desain, teks):
            return
        if j == 3 and jalankan_c(s, rid, studi, judul, alat, desain, teks):
            return
        if j == 4:
            jalankan_d(s, rid, studi, judul, alat, desain, teks)
            return
        if j == 5:
            return


def jalankan_b(s: Sesi, rid: str, studi: str, judul: str, alat: str, desain: str, teks: str, otomatis: bool = False) -> bool:
    if not teks:
        s.cetak(ui.peringatan("Teks tidak tersedia; opsi B tidak bisa jalan."))
        return False
    model = daftar_model()
    if not model:
        s.cetak(ui.galat("Ollama tidak merespons di 127.0.0.1:11434. Jalankan Ollama lalu coba lagi."))
        return False
    if otomatis and not hasattr(s, "model_b"):
        j = s.pilih("Pilih model untuk seluruh batch B:", model)
        s.model_b = model[j - 1]
    nama = s.model_b if otomatis else model[s.pilih("Pilih model:", model) - 1]
    prompt, potong = bangun_prompt(studi, alat, desain, s.katalog, teks)
    if potong:
        s.cetak(ui.peringatan(f"Teks dipotong ke {MAKS_TEKS} karakter."))
    s.cetak(ui.info(f"Menjalankan {nama} untuk {rid} (bisa beberapa menit di CPU)..."))
    try:
        raw = panggil_ollama(nama, prompt, SISTEM)
    except RuntimeError as e:
        s.cetak(ui.galat(str(e)))
        return False
    (s.p / KERJA / "raw").mkdir(parents=True, exist_ok=True)
    (s.p / KERJA / "raw" / f"{rid}_B.txt").write_text(raw, encoding="utf-8")
    try:
        d = dari_json_ai(raw, f"B_ollama:{nama}", teks, {"record_id": rid, "studi": studi, "judul": judul, "desain": desain, "alat": alat})
    except ValueError as e:
        s.cetak(ui.galat(f"Gagal membaca jawaban: {e}. Mentah disimpan di raw/."))
        return False
    simpan_studi(s.p, rid, d)
    n = d_pertanyaan(d)
    s.cetak(ui.sukses(f"B selesai. Kutipan terverifikasi: {sum(1 for x in n if x.get('kutipan_terverifikasi') == 'ya')} dari {len(n)}."))
    return True


def d_pertanyaan(d: dict) -> list[dict]:
    return [q for dom in d.get("domain", []) for q in dom.get("pertanyaan", [])]


def jalankan_c(s: Sesi, rid: str, studi: str, judul: str, alat: str, desain: str, teks: str) -> bool:
    if not teks:
        s.cetak(ui.peringatan("Teks tidak tersedia; opsi C tidak bisa jalan."))
        return False
    prompt, potong = bangun_prompt(studi, alat, desain, s.katalog, teks)
    out = s.p / OUTBOX
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"PROMPT_{rid}_{alat.replace(' ', '_').replace('/', '-')}.md"
    isi = f"{SISTEM}\n\n{prompt}\n"
    f.write_text(isi, encoding="utf-8")
    ok = salin_clipboard(isi)
    s.cetak(ui.sukses(f"Prompt tersimpan: {f.name}") + (ui.sukses(" dan sudah disalin ke clipboard.") if ok else ui.peringatan(" (clipboard tidak otomatis; salin dari file itu).")))
    if potong:
        s.cetak(ui.peringatan(f"Teks dipotong ke {MAKS_TEKS} karakter."))
    s.cetak("    Langkah: 1) tempel di AI online, 2) salin jawaban JSON-nya, 3) kembali ke sini dan pilih 1.")
    raw_dir = s.p / KERJA / "raw"
    file_jawaban = out / f"JAWABAN_{rid}.txt"
    while True:
        j = s.pilih("Jawaban AI:", ["Jawaban sudah di clipboard, simpan sekarang",
                                    f"Clipboard bermasalah: ambil dari file {file_jawaban.name}",
                                    "Belum siap; lewati studi ini untuk sekarang"], "1")
        if j == 3:
            return False
        if j == 2:
            if not file_jawaban.exists():
                s.cetak(ui.peringatan(f"File {file_jawaban.name} belum ada."))
                s.cetak(f"    Buka Notepad, tempel jawaban AI, lalu Simpan sebagai (UTF-8) ke: {out}\\{file_jawaban.name}")
                continue
            raw = file_jawaban.read_text(encoding="utf-8-sig")
        else:
            try:
                raw = s.clip_fn()
            except (OSError, subprocess.SubprocessError) as e:
                s.cetak(ui.galat(f"Clipboard tidak bisa dibaca: {e}"))
                continue
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{rid}_C_terakhir.txt").write_text(raw or "", encoding="utf-8")
        if not (raw or "").strip():
            s.cetak(ui.peringatan("Clipboard kosong. Salin jawaban AI dulu (tombol salin atau blok lalu Ctrl+C), lalu pilih 1."))
            continue
        try:
            d = dari_json_ai(raw, "C_online", teks, {"record_id": rid, "studi": studi, "judul": judul, "desain": desain, "alat": alat})
        except ValueError as e:
            gagal = raw_dir / f"{rid}_C_GAGAL.txt"
            gagal.write_text(raw, encoding="utf-8")
            s.cetak(ui.peringatan(f"Jawaban belum bisa dipakai: {e}"))
            s.cetak(f"    Isi yang terbaca disimpan di {gagal.relative_to(s.p)}. Salin ulang jawaban AI, lalu pilih 1.")
            continue
        simpan_studi(s.p, rid, d)
        n = d_pertanyaan(d)
        s.cetak(ui.sukses(f"C tersimpan. Kutipan terverifikasi: {sum(1 for x in n if x.get('kutipan_terverifikasi') == 'ya')} dari {len(n)}."))
        return True


def jalankan_d(s: Sesi, rid: str, studi: str, judul: str, alat: str, desain: str, teks: str) -> None:
    d = muat_studi_json(s.p, rid) or {}
    meta = {"record_id": rid, "studi": studi, "judul": judul, "desain": desain, "alat": alat}
    daftar = s.katalog.get(alat, {}).get("pertanyaan", [])
    tiap = {(dom.get("domain_no"), q.get("no")): q for dom in d.get("domain", []) for q in dom.get("pertanyaan", [])}
    kandidat = {h["no"]: h for h in opsi_a(alat, s.katalog, teks)} if teks else {}
    for q in daftar:
        final = tiap.get((q["domain_no"], q["no"]))
        if final and final.get("jawaban") and final.get("sumber") not in ("A_program",):
            continue  # sudah dinilai B, C, atau D; hasil A bukan keputusan final
        s.cetak("")
        s.cetak(ui.warnai(f"  {q['no']}  {q['domain']}", "bold", "magenta"))
        for b in wrap(q["teks"], indent="    "):
            s.cetak(ui.warnai(b, "bold"))
        k = kandidat.get(q["no"], {})
        if k.get("kutipan"):
            s.cetak(ui.info("Kandidat dari teks (program lokal):"))
            for b in wrap(k["kutipan"], indent="    "):
                s.cetak(ui.redup(b))
        opsi = pilihan_dari_opsi(q["opsi"]) + ["Ragu-ragu (perlu tinjauan)", "Lewati"]
        j = s.pilih("Jawaban:", opsi)
        pilih = opsi[j - 1]
        if pilih == "Lewati":
            continue
        ragu = pilih.startswith("Ragu")
        jawab = "RAGU" if ragu else pilih
        kut = "" if ragu else s.tanya("Kutipan persis dari teks (Enter jika tidak ada): ")
        catatan = "ragu-ragu; perlu tinjauan" if ragu else ""
        dom = next((x for x in d.setdefault("domain", []) if x.get("domain_no") == q["domain_no"]), None)
        if dom is None:
            dom = {"domain_no": q["domain_no"], "nama": q["domain"], "pertanyaan": [], "penilaian_domain": "", "sumber": "D_manual"}
            d["domain"].append(dom)
        dom["pertanyaan"] = [x for x in dom["pertanyaan"] if x.get("no") != q["no"]]
        dom["pertanyaan"].append({"no": q["no"], "teks": q["teks"], "jawaban": jawab, "kutipan": kut, "catatan": catatan, "sumber": "D_manual"})
        dom["pertanyaan"].sort(key=lambda x: x["no"])
        verifikasi_kutipan(d, teks)
        simpan_studi(s.p, rid, {**d, **meta})
    if alat in SKALA_DOMAIN:
        for dom in d.get("domain", []):
            if dom.get("penilaian_domain"):
                continue
            s.cetak("")
            s.cetak(ui.warnai(f"  Penilaian domain {dom['domain_no']}: {dom['nama']}", "bold", "magenta"))
            skala = SKALA_DOMAIN[alat] + ["Ragu-ragu"]
            j = s.pilih("Penilaian:", skala)
            dom["penilaian_domain"] = skala[j - 1]
            dom["sumber"] = "D_manual"
            simpan_studi(s.p, rid, {**d, **meta})
    s.cetak(ui.sukses(f"D selesai untuk {rid}."))


# ------------------------------------------------------------ tabel & DOCX

# ------------------------------------------------------------ otomatis & batch (v7)
def ambil_teks_otomatis(s: "Sesi", rids: list[str]) -> list[str]:
    """Unduh PDF open access yang sah untuk studi tanpa teks, lalu ubah jadi teks. Kembalikan rid yang kini punya teks."""
    s.cetak(ui.info(f"Mencari PDF open access yang sah untuk {len(rids)} studi tanpa teks (otomatis)..."))
    try:
        from . import access
        access.download_candidates(s.ctx, s.p, limit=len(rids), record_ids=rids, use_unpaywall=True)
    except Exception as e:  # jaringan, kontak email, dll: lanjut tanpa berhenti
        s.cetak(ui.peringatan(f"Unduh otomatis tidak berhasil: {e}"))
        return []
    didapat = []
    for rid, pdf in _pdf_unduhan(s.p, rids):
        teks = ekstrak_pdf(pdf)
        if teks:
            folder = s.p / TEKS_DIR
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{pdf.stem}_{rid}.txt").write_text(teks, encoding="utf-8")
            if rid not in didapat:
                didapat.append(rid)
    s.cetak(ui.info(f"Teks didapat otomatis untuk {len(didapat)} dari {len(rids)} studi."))
    return didapat


def _pdf_unduhan(p: Path, rids: list[str]) -> list[tuple[str, Path]]:
    hasil = []
    for r in baca_csv(p / "03_SOURCES" / "OA_DOWNLOAD_LOG.csv"):
        rid, path = r.get("record_id", ""), r.get("path", "")
        if rid not in rids or r.get("result") != "downloaded" or not path:
            continue
        f = Path(path)
        if not f.exists():                        # proyek pernah dipindah: alamat di log masih yang lama
            f = p / "03_SOURCES" / "DOWNLOADED_OA" / PureWindowsPath(path).name
        if f.exists() and (rid, f) not in hasil:
            hasil.append((rid, f))
    return hasil


def _item_studi(s: "Sesi", rid: str) -> Optional[dict]:
    master = muat_master(s.p)
    m = master.get(rid, {})
    simpan = muat_studi_json(s.p, rid) or {}
    desain, alat = simpan.get("desain", ""), simpan.get("alat", "")
    teks, _ = cari_teks(s.p, rid)
    studi = m.get("authors", "")[:40] + f" ({m.get('year', '')})"
    alasan = ""
    if desain == "ragu-ragu" or alat in ("", "tidak ada"):
        alasan = "desain belum pasti"
    elif not teks:
        alasan = "teks belum ada"
    elif alat not in s.katalog:
        alasan = f"alat {alat} belum punya pertanyaan di katalog"
    if alasan:
        s.cetak(ui.peringatan(f"Dilewati [{rid}]: {alasan}."))
        return None
    return {"rid": rid, "studi": studi, "judul": m.get("title", ""), "desain": desain, "alat": alat, "teks": teks}


def _jalankan_a(s: "Sesi", it: dict) -> None:
    hasil_a = opsi_a(it["alat"], s.katalog, it["teks"])
    baru = dari_program_a({"record_id": it["rid"], "studi": it["studi"], "judul": it["judul"], "desain": it["desain"], "alat": it["alat"]},
                          s.katalog, hasil_a, it["teks"])
    lama = {} if getattr(s, "revisi", False) else (muat_studi_json(s.p, it["rid"]) or {})
    simpan_studi(s.p, it["rid"], gabung_jawaban_final(baru, lama))
    s.cetak(ui.sukses(f"A (program lokal) {it['rid']}: {sum(1 for h in hasil_a if h['kutipan'])} dari {len(hasil_a)} pertanyaan punya kutipan."))


def jalankan_semua(s: "Sesi", studi: list[str]) -> None:
    """Mode batch: A untuk semua, lalu satu pilihan AI untuk semua studi."""
    items = []
    for rid in studi:
        it = _item_studi(s, rid)
        if it:
            _jalankan_a(s, it)
            items.append(it)
    if not items:
        s.cetak(ui.peringatan("Tidak ada studi yang bisa dinilai."))
        return
    ai = s.pilih(f"Siapa yang menilai {len(items)} studi ini?", [
        ("B  AI lokal (Ollama)", "Otomatis penuh di komputer ini. Lambat di CPU."),
        ("C  AI online (bawaan)", "Satu per satu, paket berkas, atau akses folder. Dipilih setelah ini."),
        ("D  Manual", "Pertanyaan satu per satu di sini. Bisa menjawab ragu-ragu."),
    ], "2")
    if ai == 1:
        for it in items:
            jalankan_b(s, it["rid"], it["studi"], it["judul"], it["alat"], it["desain"], it["teks"], otomatis=True)
    elif ai == 2:
        nilai_online(s, items)
    else:
        for it in items:
            jalankan_d(s, it["rid"], it["studi"], it["judul"], it["alat"], it["desain"], it["teks"])


def _bagi_potongan(items: list[dict]) -> list[list[dict]]:
    grup, sisa, ukuran = [], [], 0
    for it in items:
        panjang = min(len(it["teks"]), MAKS_TEKS) + 3000
        if grup and ukuran + panjang > BATAS_BATCH_RISIKO:
            sisa.append(grup)
            grup, ukuran = [], 0
        grup.append(it)
        ukuran += panjang
    if grup:
        sisa.append(grup)
    return sisa


def _prompt_batch(s: "Sesi", bagian: list[dict]) -> str:
    blok = []
    for it in bagian:
        prompt, _ = bangun_prompt(it["studi"], it["alat"], it["desain"], s.katalog, it["teks"])
        blok.append(f"=== STUDI {it['rid']} ===\n{prompt}")
    daftar = ", ".join(it["rid"] for it in bagian)
    pesan = (f"{SISTEM}\n\nAda {len(bagian)} studi: {daftar}. Nilai SEMUA studi di bawah. "
             "Sertakan SEMUA pertanyaan dari setiap studi (yang tidak berlaku tulis NA). Keluarkan SATU objek JSON dengan kunci = ID studi, contoh: "
             '{"<ID studi>": { ...objek sesuai format di instruksi studi itu... }, ...}.\n' + INSTRUKSI_JSON)
    return pesan + "\n\n" + "\n\n".join(blok) + "\n"


def _parse_fn_rob(bagian: list[dict], katalog: Optional[dict] = None, sumber: str = "C_online_batch"):
    """Pembaca jawaban batch RoB: (hasil, masalah, lengkap, info). Melempar ValueError bila JSON belum terbaca."""
    def baca(raw: str):
        d, info, galat = ekstrak_json_info(raw)
        if d is None:
            raise ValueError(f"JSON belum terbaca: {galat}")
        hasil, masalah = {}, []
        for it in bagian:
            rid = it["rid"]
            obj = d.get(rid)
            if not isinstance(obj, dict):
                masalah.append(f"{rid}: belum ada di jawaban (kunci harus ID studi persis, misalnya \"{rid}\")")
                continue
            try:
                hasil[rid] = dari_json_ai(json.dumps(obj, ensure_ascii=False), sumber, it["teks"],
                                          {"record_id": rid, "studi": it["studi"], "judul": it["judul"], "desain": it["desain"], "alat": it["alat"]})
            except ValueError as e:
                masalah.append(f"{rid}: {e}")
        if katalog:
            for it in bagian:
                rid = it["rid"]
                if rid not in hasil:
                    continue
                wajib = [str(q["no"]) for q in katalog.get(it["alat"], {}).get("pertanyaan", [])]
                ada = {str(q.get("no")) for dom in hasil[rid].get("domain", []) for q in dom.get("pertanyaan", [])}
                kurang = [n for n in wajib if n not in ada]
                if kurang:
                    masalah.append(f"{rid}: pertanyaan {', '.join(kurang)} belum ada di jawaban (isi, atau tulis NA)")
        return hasil, masalah, not masalah, info
    return baca


def _ketikan_siap(buf: list) -> Optional[str]:
    """Windows: baca tombol tanpa menunggu. Kembalikan teks sampai Enter, atau None. Di sistem lain selalu None."""
    try:
        import msvcrt
    except ImportError:
        return None
    while msvcrt.kbhit():
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            baris = "".join(buf).strip()
            buf.clear()
            sys.stdout.write("\n")
            return baris
        if ch == "\x08":
            if buf:
                buf.pop()
        else:
            buf.append(ch)
            sys.stdout.write(ch)
            sys.stdout.flush()
    return None


def tunggu_jawaban(s: "Sesi", jawab_f: Path, baca, label: str, jeda: Optional[float] = None, prompt_f: Optional[Path] = None) -> tuple[dict, list]:
    """Pantau file jawaban sampai lengkap. Tidak perlu menekan apa pun setelah Ctrl+S.
    Jika sebagian sudah valid dan file tidak berubah selama TENANG_S detik, yang valid disimpan dan sisanya dilaporkan."""
    jeda = PERIODE_CEK_JAWABAN if jeda is None else jeda
    s.cetak(ui.tombol([("Enter", "cek sekarang"), ("S", "simpan yang sudah benar")]
                      + ([("P", "salin prompt lagi"), ("T", "tampilkan prompt")] if prompt_f else []) + [("0", "berhenti")]))
    s.cetak(ui.redup(f"  Menunggu {jawab_f.name} ..."))
    buf: list = []
    terakhir_kunci, waktu_ubah = None, time.time()
    tampil_terakhir = None
    hasil_terakhir, masalah_terakhir = {}, []
    while True:
        cek = False
        if jawab_f.exists():
            st = jawab_f.stat()
            kunci = (st.st_mtime_ns, st.st_size)
            if kunci != terakhir_kunci:
                terakhir_kunci, waktu_ubah = kunci, time.time()
                cek = True
        ketik = _ketikan_siap(buf)
        if ketik is not None:
            ketik = ketik.lower()
            if ketik == "0":
                raise KeluarRob()
            if ketik == "s":
                return _selesai_sebagian(s, hasil_terakhir, masalah_terakhir)
            if ketik == "p" and prompt_f:
                s.cetak(ui.sukses("Prompt tersalin. Tempel di AI dengan Ctrl+V.") if salin_prompt_ke_clipboard(prompt_f)
                        else ui.peringatan("Belum bisa disalin. Ketik T untuk membukanya di VS Code."))
            elif ketik == "t" and prompt_f:
                s.prompt_dibuka = True                             # tabnya ikut ditutup setelah jawaban terbaca
                buka_berkas_kerja(prompt_f)
            else:
                cek = True
        if cek:
            raw = jawab_f.read_text(encoding="utf-8-sig", errors="replace") if jawab_f.exists() else ""
            if raw.strip():
                try:
                    hasil, masalah, lengkap, info = baca(raw)
                except ValueError as e:
                    hasil, masalah, lengkap, info = {}, [str(e)], False, []
                hasil_terakhir, masalah_terakhir = hasil, masalah
                if info and tampil_terakhir != ("info", tuple(info)):
                    s.cetak(ui.info("  " + "; ".join(info)))
                    tampil_terakhir = ("info", tuple(info))
                if lengkap:
                    s.cetak(ui.sukses(f"Jawaban {label} lengkap dan terbaca."))
                    return hasil, masalah
                if masalah and tampil_terakhir != ("masalah", tuple(masalah)):
                    s.cetak(ui.peringatan(f"Belum lengkap ({len(hasil)} terbaca, {len(masalah)} bermasalah):"))
                    for m in masalah:
                        s.cetak(f"    - {m}")
                    s.cetak(ui.redup(f"    Perbaiki di file JAWABAN lalu Ctrl+S. Tanpa perubahan selama {TENANG_S:.0f} detik, yang sudah benar disimpan otomatis."))
                    tampil_terakhir = ("masalah", tuple(masalah))
            elif ketik is not None:
                s.cetak(ui.redup(f"  {jawab_f.name} masih kosong. Tempel jawaban AI di sana, lalu Ctrl+S."))
        if hasil_terakhir and masalah_terakhir and time.time() - waktu_ubah >= TENANG_S:
            return _selesai_sebagian(s, hasil_terakhir, masalah_terakhir)
        time.sleep(jeda)


def _selesai_sebagian(s: "Sesi", hasil: dict, masalah: list) -> tuple[dict, list]:
    s.cetak(ui.peringatan(f"Disimpan {len(hasil)} studi yang valid. Sisanya belum dinilai (lihat daftar di atas)."))
    return hasil, masalah


def arsipkan_batch_lama(out: Path, nama: str) -> Optional[Path]:
    """Pindahkan PROMPT/JAWABAN batch yang tersisa dari sesi sebelumnya ke AI_OUTBOX/arsip/<waktu>/.
    Berkas dipindah, tidak dihapus, dan tidak dibaca lagi kecuali diminta."""
    lama = [f for f in (out / f"PROMPT_{nama}.md", out / f"JAWABAN_{nama}.txt") if f.exists()]
    if not lama:
        return None
    dst = out / "arsip" / time.strftime("%Y%m%d_%H%M%S")
    dst.mkdir(parents=True, exist_ok=True)
    for f in lama:
        shutil.move(str(f), str(dst / f.name))
    return dst


def salin_prompt_ke_clipboard(berkas: Path) -> bool:
    return editor.salin_isi_berkas(berkas)


def buka_berkas_kerja(*berkas: Path) -> None:
    """Buka berkas sebagai tab di jendela VS Code yang sudah ada. Tes mengganti fungsi ini dengan AI tiruan."""
    editor.buka_tab(*berkas)


def _simpan_ai(s: "Sesi", rid: str, d: dict) -> None:
    if any(_final(q) for q in d_pertanyaan(muat_studi_json(s.p, rid) or {})):
        _cadangkan(s.p, rid)                                      # jawaban lama tidak pernah hilang diam-diam
    simpan_studi(s.p, rid, d)


def jumlah_kiriman(items: list[dict]) -> int:
    return len(_bagi_potongan(items))


def jalankan_c_batch_file(s: "Sesi", items: list[dict], jeda: Optional[float] = None) -> None:
    """Cara 'satu per satu': beberapa studi per prompt, satu tab jawaban per kiriman."""
    from nrw import jalur_ai
    raw_dir = s.p / KERJA / "raw"
    potongan = _bagi_potongan(items)
    try:
        for nomor, bagian in enumerate(potongan, 1):
            nama = f"RISIKO_BATCH_{nomor:02d}"
            isi = f"{len(bagian)} studi: " + "; ".join(f"{it['studi'].split(',')[0]} [{it['rid']}]" for it in bagian)
            hasil, _ = jalur_ai.putaran_satu(s, nama, _prompt_batch(s, bagian), _parse_fn_rob(bagian, s.katalog), "risiko bias", isi, nomor, len(potongan), jeda)
            raw_dir.mkdir(parents=True, exist_ok=True)
            jawab_f = s.p / OUTBOX / f"JAWABAN_{nama}.txt"
            if jawab_f.exists():
                (raw_dir / f"{nama}_terakhir.txt").write_text(jawab_f.read_text(encoding="utf-8-sig", errors="replace"), encoding="utf-8")
            for rid, d in hasil.items():
                _simpan_ai(s, rid, d)
            s.cetak(ui.sukses(f"Tersimpan {len(hasil)} studi."))
    except KeyboardInterrupt:
        raise KeluarRob()


ARAHAN_RISIKO = """## Format jawaban: risiko bias

```json
{"tag": "RISIKO_...", "domain": [{"domain_no": 1, "nama": "...", "pertanyaan": [{"no": "1", "jawaban": "...", "kutipan": "...", "catatan": "..."}], "penilaian_domain": "..."}],
 "penilaian_keseluruhan": "...", "catatan_umum": "..."}
```

- Jawab **semua** pertanyaan dari alat yang tertulis di tabel tugas. Yang tidak berlaku ditulis `NA`. `no` harus sama persis dengan nomor pertanyaannya.
- `jawaban`: salah satu dari opsi pertanyaan itu.
- `kutipan`: kalimat persis dari berkas bahan, paling banyak 30 kata, dalam bahasa aslinya dan tidak diterjemahkan. Bila tidak ada kalimat yang relevan, kosongkan.
- `catatan`: alasan singkat dalam bahasa Indonesia.
- Salin kutipan dan angka persis seperti tertulis, termasuk koma, titik, dan tanda < atau >."""


def _arahan_alat(alat: str, katalog: dict) -> str:
    b = [f"### Pertanyaan {alat}", ""]
    if alat in SKALA_DOMAIN:
        b.append(f"- `penilaian_domain`: tulis persis salah satu dari {' / '.join(SKALA_DOMAIN[alat])}.")
    if alat == "SANRA":
        b.append("- `penilaian_keseluruhan`: jumlah skor keenam item dari 12, contoh `9/12`. `penilaian_domain`: skor item itu (0, 1, atau 2).")
    elif alat in SKALA_KESELURUHAN:
        b.append(f"- `penilaian_keseluruhan`: tulis persis salah satu dari {' / '.join(SKALA_KESELURUHAN[alat])}. Penjelasannya di `catatan_umum`.")
    b += ["", "| domain_no | Domain | no | Pertanyaan | Opsi jawaban |", "|---|---|---|---|---|"]
    b += [f"| {q['domain_no']} | {q['domain']} | {q['no']} | {q['teks']} | {q['opsi']} |" for q in katalog[alat]["pertanyaan"]]
    return "\n".join(b)


def tugas_paket(s: "Sesi", items: list[dict]) -> list:
    """Satu tugas per studi untuk cara 'paket' dan 'folder'. Pemeriksaannya sama dengan cara 'satu per satu'."""
    from nrw import jalur_ai
    hasil = []
    for it in items:
        def baca(obj: dict, it=it):
            d, masalah, _, _ = _parse_fn_rob([it], s.katalog, "C_online_paket")(json.dumps({it["rid"]: obj}, ensure_ascii=False))
            studi = d.get(it["rid"])
            tak_ada = [str(q["no"]) for q in d_pertanyaan(studi or {}) if q.get("kutipan_terverifikasi") == "tidak"]
            catatan = [f"kutipan pertanyaan {', '.join(tak_ada)} tidak ditemukan persis di bahan"] if tak_ada else []
            return studi, [m.replace(f"{it['rid']}: ", "", 1) for m in masalah], catatan

        hasil.append(jalur_ai.Tugas(
            tag=f"RISIKO_{it['rid']}", jenis="Risiko bias", judul=label_studi(it["studi"]), rincian=it["alat"],
            arahan=[("RISIKO", ARAHAN_RISIKO), (f"RISIKO:{it['alat']}", _arahan_alat(it["alat"], s.katalog))],
            bahan=jalur_ai.bahan_studi(it["rid"], label_studi(it["studi"]), it["judul"], it["teks"]),
            baca=baca, simpan=lambda d, rid=it["rid"]: _simpan_ai(s, rid, d)))
    return hasil


def label_studi(studi: str) -> str:
    """'Wen X, Jiang W, Li X et al. (2024)' -> 'Wen X (2024)'."""
    tahun = re.search(r"\(\d{4}\)", studi or "")
    return f"{(studi or '').split(',')[0].split('(')[0].strip()} {tahun.group(0) if tahun else ''}".strip()


def nilai_online(s: "Sesi", items: list[dict]) -> None:
    """Risiko bias dengan AI online, memakai cara yang dipilih pengguna."""
    from nrw import jalur_ai
    tugas = tugas_paket(s, items)
    jalur = jalur_ai.pilih(s, {jalur_ai.SATU: jumlah_kiriman(items), jalur_ai.PAKET: jalur_ai.jumlah_paket(tugas), jalur_ai.FOLDER: 1})
    if jalur == jalur_ai.SATU:
        jalankan_c_batch_file(s, items)
    else:
        jalur_ai.kerjakan(s, tugas, jalur)


def _buka(path: Path) -> bool:
    """Buka file dengan aplikasi default (Excel untuk CSV) di Windows. Di sistem lain tidak dilakukan."""
    if not sys.platform.startswith("win"):
        return False
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    except OSError:
        return False


def tampilkan_tabel(s: "Sesi", path: Path, judul: str, lebar: int = 16) -> None:
    rows = baca_csv(path)
    if not rows:
        s.cetak(ui.peringatan(f"Belum ada data: {path.name}. Jalankan penilaian dulu."))
        return
    kolom = list(rows[0].keys())
    s.cetak("")
    s.cetak(ui.warnai(f"  {judul}  ({len(rows)} baris)", "bold", "magenta"))
    s.cetak("  " + " | ".join(ui.warnai(k[:lebar].ljust(lebar), "bold", "cyan") for k in kolom[:8]))
    for r in rows:
        isi = [str(r.get(k, ""))[:lebar] for k in kolom[:8]]
        s.cetak("  " + " | ".join(x.ljust(lebar) for x in isi))
    s.cetak(ui.info(f"File lengkap: {path}"))


def buat_docx_ringkas(p: Path) -> Path:
    from nrw import docx_ringkas
    rows = baca_csv(p / KERJA / "RISIKO_BIAS_RINGKAS.csv")
    if not rows:
        raise ValueError("RISIKO_BIAS_RINGKAS.csv kosong; jalankan penilaian dulu.")
    tetap = ["record_id", "studi", "desain", "alat", "status", "pertanyaan_final", "pertanyaan_total", "ragu_ragu",
             "kutipan_terverifikasi_ya", "kutipan_tidak_terverifikasi"]
    domain = [k for k in rows[0].keys() if k.startswith("Domain ")]
    headers = tetap + domain
    data = [[r.get(k, "") for k in headers] for r in rows]
    return docx_ringkas.tulis_docx(p / KERJA / "RISIKO_BIAS_RINGKAS.docx", "Tabel ringkas penilaian risiko bias",
                                   headers, data, "Penilaian dari program lokal (A), AI lokal (B), AI online (C), dan manual (D). Kutipan 'ya' = ditemukan persis di teks sumber.")


def buat_docx_detail(p: Path) -> Path:
    from nrw import docx_ringkas
    rows = baca_csv(p / KERJA / "RISIKO_BIAS_LONG.csv")
    if not rows:
        raise ValueError("RISIKO_BIAS_LONG.csv kosong; jalankan penilaian dulu.")
    headers = ["record_id", "alat", "domain_no", "pertanyaan_no", "pertanyaan", "jawaban", "kutipan_terverifikasi", "sumber_nilai", "catatan"]
    data = [[r.get(k, "") for k in headers] for r in rows]
    return docx_ringkas.tulis_docx(p / KERJA / "RISIKO_BIAS_DETAIL.docx", "Tabel detail penilaian risiko bias per pertanyaan",
                                   headers, data)


def menu(ctx, p: Path, wb_dir: Path) -> None:
    """Halaman risiko bias: penilaian, lihat tabel, dan DOCX."""
    s = Sesi(ctx, p, wb_dir)
    try:
        while True:
            rows = baca_csv(p / KERJA / "RISIKO_BIAS_RINGKAS.csv")
            s.cetak(ui.judul("RISIKO BIAS"))
            s.cetak(ui.redup(f"  {sum(1 for r in rows if r['status'] == 'selesai')} studi selesai dinilai, {sum(1 for r in rows if r['status'] == 'sebagian')} belum lengkap."))
            j = s.pilih("Pilih:", [
                ("Nilai studi", "Dengan AI lokal, AI online, atau manual. Alat dipilih otomatis menurut desain studi."),
                ("Lihat tabel ringkas", "Satu baris per studi. Dibuka juga di Excel."),
                ("Lihat tabel detail", "Satu baris per pertanyaan, dengan kutipannya. Dibuka juga di Excel."),
                ("Buat DOCX tabel ringkas", "Ringkasan semua studi dalam satu tabel."),
                ("Buat DOCX tabel detail", "Semua pertanyaan dan jawabannya."),
                ("Buat DOCX per instrumen", "Tabel berwarna, dikelompokkan menurut alat. Bentuk yang lazim di jurnal."),
                ("Buat grafik robvis", "Gambar PNG. Hanya untuk studi RoB 2, dan perlu R."),
            ])
            if j == 1:
                jalankan(ctx, p, wb_dir)
            elif j == 2:
                tampilkan_tabel(s, p / KERJA / "RISIKO_BIAS_RINGKAS.csv", "Tabel ringkas risiko bias")
                _buka(p / KERJA / "RISIKO_BIAS_RINGKAS.csv")
            elif j == 3:
                tampilkan_tabel(s, p / KERJA / "RISIKO_BIAS_LONG.csv", "Tabel detail risiko bias")
                _buka(p / KERJA / "RISIKO_BIAS_LONG.csv")
            elif j == 4:
                try:
                    out = buat_docx_ringkas(p)
                    s.cetak(ui.sukses(f"DOCX dibuat: {out.relative_to(p)}"))
                    _buka(out)
                except ValueError as e:
                    s.cetak(ui.peringatan(str(e)))
            elif j == 5:
                try:
                    out = buat_docx_detail(p)
                    s.cetak(ui.sukses(f"DOCX dibuat: {out.relative_to(p)}"))
                    _buka(out)
                except ValueError as e:
                    s.cetak(ui.peringatan(str(e)))
            elif j == 7:
                try:
                    from nrw import tabel_instrumen
                    hasil = tabel_instrumen.buat_grafik_robvis(p)
                    s.cetak(ui.sukses("Grafik robvis dibuat:"))
                    for f in hasil["png"]:
                        s.cetak(f"    {f.relative_to(p)}")
                        _buka(f)
                except ValueError as e:
                    s.cetak(ui.peringatan(str(e)))
            elif j == 6:
                try:
                    from nrw import tabel_instrumen
                    hasil = tabel_instrumen.buat(p)
                    s.cetak(ui.sukses(f"DOCX dibuat: {hasil['docx'].relative_to(p)} ({hasil['jumlah_studi']} studi)"))
                    for alat, n in sorted(hasil["kelompok"].items()):
                        s.cetak(f"    {alat}: {n} studi")
                    if hasil["csv"]:
                        s.cetak(ui.sukses(f"CSV robvis (RoB 2): {hasil['csv'].relative_to(p)}"))
                    _buka(hasil["docx"])
                except ValueError as e:
                    s.cetak(ui.peringatan(str(e)))
    except KeluarRob:
        return
