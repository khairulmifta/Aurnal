"""Keputusan screening. Satu-satunya tempat yang membaca SCREENING_LOG.jsonl.

Log hanya ditambah, tidak pernah diubah. Baris terakhir untuk satu rekaman yang berlaku.
Baris {"peristiwa": "nilai_ulang"} membatalkan keputusan otomatis (aturan dan AI) sebelumnya, misalnya karena kriteria diganti.
Keputusan yang Anda ambil sendiri tetap berlaku."""
from __future__ import annotations

import json
from pathlib import Path

LOG = Path("02_LITERATURE_MAP") / "SCREENING_LOG.jsonl"
TAHAP_MANUAL = {"manual", "gerbang_manual_r", "konflik_selesai", "teks_lengkap", "duplikat", "persempit", "persempit_penuh", "set"}
TAHAP_PENUH = {"teks_lengkap", "persempit_penuh"}                            # dikeluarkan setelah teks lengkap dibaca
_ISI: dict = {}


def baca_log(p: Path) -> list[dict]:
    f = Path(p) / LOG
    if not f.exists():
        return []
    st = f.stat()
    kunci = (str(f), st.st_mtime_ns, st.st_size)
    if _ISI.get("kunci") != kunci:
        baris = []
        for teks in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                baris.append(json.loads(teks)) if teks.strip() else None
            except ValueError:
                continue
        _ISI.update(kunci=kunci, isi=baris)
    return _ISI["isi"]


def terbaru(p: Path) -> dict:
    """record_id -> keputusan yang berlaku."""
    out: dict = {}
    for e in baca_log(p):
        if e.get("peristiwa") == "nilai_ulang":
            out = {k: v for k, v in out.items() if v.get("tahap") in TAHAP_MANUAL}
        elif e.get("record_id"):
            out[e["record_id"]] = e
    return out


def basi(p: Path, sidik: str, dibuat: str) -> list[str]:
    """Rekaman yang diputuskan otomatis dengan kriteria lain dari yang tersimpan sekarang."""
    hasil = []
    for rid, e in terbaru(p).items():
        if e.get("tahap") in TAHAP_MANUAL:
            continue
        if (e["kriteria"] != sidik) if e.get("kriteria") else (bool(dibuat) and str(e.get("waktu", "")) < dibuat):
            hasil.append(rid)
    return hasil


def aktif(p: Path) -> set | None:
    """ID studi yang sekarang ikut tinjauan. None = proyek belum punya keputusan screening, jadi semuanya dipakai."""
    t = terbaru(p)
    return {k for k, e in t.items() if e.get("keputusan") == "Y"} if t else None


def berkas_aktif(p: Path, folder: Path) -> list[Path]:
    """Berkas R<ID>.json milik studi aktif saja. Data studi yang dikeluarkan tetap tersimpan, hanya tidak dipakai."""
    ikut = aktif(p)
    return [f for f in sorted((Path(p) / folder).glob("R*.json")) if ikut is None or f.stem in ikut]
