"""Tahap 12: arsip proyek. Menyalin keluaran final ke folder arsip baru, membuat manifest SHA-256,
dan memeriksa salinan. Tidak menghapus, memindahkan, atau menimpa berkas apa pun di proyek.
PDF sumber tidak disalin (terlalu besar); hanya dicatat di manifest dengan SHA-256-nya.
"""
from __future__ import annotations

import csv
import hashlib
import shutil
import time
from pathlib import Path

ARSIP_DIR = Path("12_ARSIP")
# Keluaran yang disalin (relatif ke proyek). Berkas yang tidak ada dilewati dan dicatat.
SALIN = [
    "00_PROJECT_BRIEF.md", "CHECKPOINT.md", "REGISTER.csv", "MATRIX.csv",
    "02_LITERATURE_MAP/CANDIDATES_MASTER.csv", "02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md",
    "02_LITERATURE_MAP/SCREENING_LOG.jsonl", "02_LITERATURE_MAP/PRISMA", "01_SCOPE", "10_QA/LOG_PROSES.csv", "02_LITERATURE_MAP/PRISMA_DRAFT.md", "02_LITERATURE_MAP/PRISMA_TABEL.csv",
    "03_SOURCES/OA_DOWNLOAD_LOG.csv", "03_SOURCES/MANUAL_ACCESS_LOG.csv", "03_SOURCES/STATUS_PDF.jsonl", "03_SOURCES/BELUM_ADA_PDF.csv", "09_DOCX",
    "04_EXTRACTION/DATA_EKSTRAKSI", "04_EXTRACTION/RISIKO_BIAS",
    "05_OUTLINE/MATRIKS_SINTESIS.docx", "05_OUTLINE/TABEL_EKSTRAKSI_OTOMATIS.csv",
    "07_AUDIT", "09_NASKAH",
]
# Berkas sumber yang hanya dicatat hash-nya (tidak disalin).
CATAT_SAJA = ["03_SOURCES"]


def sha256(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for blok in iter(lambda: fh.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def _berkas(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    if root.is_dir():
        return sorted(f for f in root.rglob("*") if f.is_file())
    return []


def bangun(p: Path, dry_run: bool = False) -> dict:
    from nrw import handover
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dst_root = p / ARSIP_DIR / stamp
    if dst_root.exists():                                    # tidak pernah menimpa arsip lama
        dst_root = p / ARSIP_DIR / f"{stamp}_{int(time.time() * 1000) % 1000:03d}"
    baris: list[dict] = []
    dilewati: list[str] = []
    for rel in SALIN:
        sumber = p / rel
        berkas = _berkas(sumber)
        if not berkas:
            dilewati.append(rel)
            continue
        for f in berkas:
            relf = f.relative_to(p)
            tujuan = dst_root / relf
            h_asal = sha256(f)
            if not dry_run:
                tujuan.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, tujuan)
                h_salin = sha256(tujuan)
            else:
                h_salin = "(dry-run)"
            baris.append({"berkas": str(relf).replace("\\", "/"), "jenis": "salin", "ukuran": f.stat().st_size,
                          "sha256_asal": h_asal, "sha256_arsip": h_salin,
                          "cocok": "ya" if h_salin in (h_asal, "(dry-run)") else "TIDAK"})
    for rel in CATAT_SAJA:
        for f in _berkas(p / rel):
            baris.append({"berkas": str(f.relative_to(p)).replace("\\", "/"), "jenis": "catat (tidak disalin)",
                          "ukuran": f.stat().st_size, "sha256_asal": sha256(f), "sha256_arsip": "-", "cocok": "-"})
    rusak = [b for b in baris if b["cocok"] == "TIDAK"]
    if dry_run:
        return {"folder": dst_root, "baris": baris, "dilewati": dilewati, "rusak": rusak, "dry_run": True}

    dst_root.mkdir(parents=True, exist_ok=True)
    with (dst_root / "ARSIP_MANIFEST.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["berkas", "jenis", "ukuran", "sha256_asal", "sha256_arsip", "cocok"])
        w.writeheader()
        w.writerows(baris)
    st = handover.detect_phase(p)
    nama = {"keywords": "Kata kunci", "search": "Pencarian", "sources": "Sumber", "extraction": "Ekstraksi",
            "rob": "Risiko bias", "data": "Data ekstraksi", "tables": "Tabel", "sintesis": "Matriks sintesis", "tema": "Tema", "draft": "Draf",
            "naskah": "Naskah", "audit": "Audit", "arsip": "Arsip", "similarity": "Kemiripan"}
    teks = [f"# Arsip proyek {p.name}", "", f"Dibuat: {stamp}", f"Berkas disalin: {sum(1 for b in baris if b['jenis'] == 'salin')}",
            f"Berkas dicatat saja (PDF sumber): {sum(1 for b in baris if b['jenis'] != 'salin')}",
            f"Salinan tidak cocok: {len(rusak)}", "", "## Status fase (dari deteksi berkas)"]
    teks += [f"- {nama.get(k, k)}: {'ada' if v else 'belum'}" for k, v in st.items()]
    teks += ["", "## Dilewati (belum ada)", *([f"- {d}" for d in dilewati] or ["- (tidak ada)"]),
             "", "Program tidak menghapus berkas asli. Manifest berisi SHA-256 sumber dan salinan."]
    (dst_root / "ARSIP_README.md").write_text("\n".join(teks) + "\n", encoding="utf-8")
    return {"folder": dst_root, "baris": baris, "dilewati": dilewati, "rusak": rusak, "dry_run": False}
