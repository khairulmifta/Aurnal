"""Log proses yang mudah dibaca (10_QA/LOG_PROSES.csv) dan pengaturan kecil per proyek (10_QA/PENGATURAN.json).
Setiap tahap menambah satu baris: kapan, tahap apa, apa yang dikerjakan, dan hasilnya. Baris lama tidak pernah diubah."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .common import now_iso

LOG = Path("10_QA") / "LOG_PROSES.csv"
PENGATURAN = Path("10_QA") / "PENGATURAN.json"
KOLOM = ["waktu", "tahap", "kegiatan", "hasil"]


def catat(ctx, p: Path, tahap: str, kegiatan: str, hasil: str = "") -> None:
    if getattr(ctx, "dry_run", False) or not p:
        return
    f = Path(p) / LOG
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        baru = not f.exists()
        with f.open("a", encoding="utf-8-sig" if baru else "utf-8", newline="") as h:
            w = csv.writer(h)
            if baru:
                w.writerow(KOLOM)
            w.writerow([now_iso(), tahap, kegiatan, hasil])
    except OSError:                                       # log terbuka di Excel tidak boleh menghentikan pekerjaan
        pass


def baca(p: Path) -> list[dict]:
    f = Path(p) / LOG
    if not f.exists():
        return []
    with f.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


def ambil(p: Path, kunci: str, bawaan=None):
    try:
        return json.loads((Path(p) / PENGATURAN).read_text(encoding="utf-8")).get(kunci, bawaan)
    except (OSError, ValueError):
        return bawaan


def simpan(p: Path, **nilai) -> None:
    f = Path(p) / PENGATURAN
    try:
        lama = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lama = {}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({**lama, **nilai}, ensure_ascii=False, indent=1), encoding="utf-8")
