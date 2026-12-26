# -*- coding: utf-8 -*-
"""Handover dan paket konteks AI. Tidak mengunggah apa pun; pengguna yang membawa paket ke layanan AI."""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Optional

from .common import Ctx, now_iso, read_csv_rows
from . import search as S

# Urutan fase tahap 2-12 (sesuai menu). Fase dianggap selesai bila berkas/folder keluarannya ada dan tidak kosong.
PHASES = [("keywords", "02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md"), ("search", "02_LITERATURE_MAP/CANDIDATES_MASTER.csv"),
          ("sources", "03_SOURCES/OA_DOWNLOAD_LOG.csv"), ("extraction", "04_EXTRACTION/EXTRACTION_REPORT.md"),
          ("rob", "04_EXTRACTION/RISIKO_BIAS"), ("data", "04_EXTRACTION/DATA_EKSTRAKSI"),
          ("tables", "05_OUTLINE/TABEL_EKSTRAKSI_OTOMATIS.csv"), ("sintesis", "05_OUTLINE/MATRIKS_SINTESIS.docx"),
          ("tema", "09_NASKAH/TEMA.json"), ("draft", "09_NASKAH/PEMBAHASAN_DRAFT.json"),
          ("naskah", "09_NASKAH/NASKAH_VANCOUVER.docx"), ("audit", "07_AUDIT"), ("arsip", "12_ARSIP"),
          ("similarity", "09_SIMILARITY")]


def detect_phase(proj: Path) -> dict:
    st = {}
    for k, rel in PHASES:
        p = proj / rel
        st[k] = (p.exists() and (any(p.iterdir()) if p.is_dir() else p.stat().st_size > 0))
    return st


def build(ctx: Ctx, proj: Path, make_zip: bool = False, max_files: int = 60) -> dict:
    proj = Path(proj)
    st = detect_phase(proj)
    master = S.load_master(proj)
    counts = {s: sum(1 for r in master if r["access_status"] == s) for s in S.STATUS_VALUES}
    read = [r for r in master if (r.get("fulltext_read") or "").lower() in ("yes", "ya", "true")]
    unread = [r for r in master if r not in read]
    nxt = next((k for k, _ in PHASES if not st[k]), "review manual")
    files = []
    for rel in ("00_PROJECT_BRIEF.md", "01_SCOPE/F01_SCOPE.md", "01_SCOPE/F01_STYLE_CARD.md", "CHECKPOINT.md", "REGISTER.csv", "MATRIX.csv",
                "02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md", "02_LITERATURE_MAP/SEARCH_RESULTS.md", "04_EXTRACTION/EXTRACTION_REPORT.md",
                "05_OUTLINE/TABLE_VALIDATION_REPORT.md", "07_AUDIT/DOCX_AUDIT.md", "09_SIMILARITY/SIMILARITY_REPORT.md"):
        if (proj / rel).exists():
            files.append(rel)
    L = ["# AI context packet", "", f"Dibuat: {now_iso()} | Proyek: {proj.name}", "",
         "## Aturan kerja untuk AI",
         "- Jangan menebak angka, sampel, atau hasil; gunakan NR bila tidak dilaporkan, dan sebut lokasi sumber (halaman/tabel).",
         "- Hanya sumber berstatus `fulltext_read = yes` yang boleh dipakai untuk klaim rinci; sisanya hanya metadata.",
         "- Format Word mengikuti templates/TEMPLATE_NASKAH.docx di folder Aurnal; tabel mengikuti F26b. Jangan menulis NR/placeholder palsu.",
         "- Jangan memasukkan file asli; bekerja dari paket ini dan tulis hasil ke AI_INBOX untuk ditinjau manusia.",
         "- Jangan membuat klaim kemiripan/bebas plagiarisme.", "",
         "## Status fase"]
    L += [f"- {k}: {'ada' if v else 'belum'}" for k, v in st.items()]
    L += ["", f"Fase berikutnya yang disarankan: **{nxt}**", "", "## Ringkasan kandidat",
          f"Total master: {len(master)} | " + " | ".join(f"{k}: {v}" for k, v in counts.items()),
          f"Sudah dibaca full text (ditandai pengguna): {len(read)}; belum: {len(unread)}", "", "## Sumber SUDAH dibaca (fulltext_read=yes)"]
    L += [f"- `{r['record_id']}` {r['authors']} ({r['year']}) {r['title']} [DOI {r['doi']}]" for r in read[:200]] or ["(belum ada)"]
    L += ["", "## Sumber BELUM dibaca (hanya metadata/PDF belum diverifikasi)"]
    L += [f"- `{r['record_id']}` {r['authors']} ({r['year']}) {r['title']} [{r['access_status']}]" for r in unread[:200]] or ["(tidak ada)"]
    L += ["", "## Berkas konteks yang disertakan"] + [f"- {f}" for f in files]
    packet = "\n".join(L) + "\n"
    ctx.write_text(proj / "AI_OUTBOX" / "AI_CONTEXT_PACKET.md", packet)
    prompt = (f"Anda melanjutkan proyek tinjauan literatur '{proj.name}'. Baca AI_CONTEXT_PACKET.md dan berkas yang dilampirkan. "
              f"Kerjakan HANYA fase: {nxt}. Jangan menebak data; tandai yang tidak jelas sebagai NR dengan lokasi sumber. "
              "Simpan keluaran sebagai berkas terpisah (jangan menimpa naskah), perbarui CHECKPOINT, lalu berhenti dan laporkan batasan.\n")
    ctx.write_text(proj / "AI_OUTBOX" / "PROMPT_NEXT_STEP.txt", prompt)
    manifest = ["# Manifest baca / belum", "", f"Dibuat: {now_iso()}", "", "## Dibaca", *([f"- {r['record_id']} {r['title'][:90]}" for r in read] or ["(kosong)"]),
                "", "## Belum dibaca", *([f"- {r['record_id']} {r['title'][:90]}" for r in unread] or ["(kosong)"])]
    ctx.write_text(proj / "AI_OUTBOX" / "MANIFEST_BACA_BELUM.md", "\n".join(manifest) + "\n")
    ctx.write_text(proj / "08_HANDOVER" / "HANDOVER_AKTIF.md",
                   f"# Handover aktif\n\nDiperbarui: {now_iso()}\n\nFase terdeteksi: {st}\nBerikutnya: {nxt}\n\nLihat AI_OUTBOX/AI_CONTEXT_PACKET.md dan PROMPT_NEXT_STEP.txt.\nProgram tidak mengunggah ke layanan AI mana pun.\n")
    ctx.write_text(proj / "AI_OUTBOX" / "README.md", "# AI_OUTBOX\n\nPaket untuk diunggah SENDIRI oleh pengguna. Periksa isi terlebih dahulu (jangan sertakan data pribadi/kunci).\n")
    zip_path: Optional[Path] = None
    if make_zip and not ctx.dry_run:
        zip_path = proj / "AI_OUTBOX" / f"AI_PACKAGE_{ctx.run_id}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in ["AI_OUTBOX/AI_CONTEXT_PACKET.md", "AI_OUTBOX/PROMPT_NEXT_STEP.txt", "AI_OUTBOX/MANIFEST_BACA_BELUM.md"] + files[:max_files]:
                if (proj / rel).exists():
                    z.write(proj / rel, rel)
    ctx.log("handover", phase_next=nxt, zip=str(zip_path or ""))
    return {"next": nxt, "status": st, "zip": str(zip_path) if zip_path else ""}
