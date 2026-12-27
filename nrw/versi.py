"""Mengubah proyek yang sudah jalan tanpa mengulang dari awal: duplikat proyek, persempit studi, set studi, kata kunci, dan jenis review.

Yang dijaga: tidak ada data yang dihapus. Studi yang dikeluarkan hanya tidak dipakai; PDF, teks, penilaian, dan ekstraksinya tetap tersimpan,
sehingga langsung terpakai lagi bila studinya dimasukkan kembali."""
from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path

from . import berkas, ekstraksi, keputusan, proses, rob, ui
from .common import JENIS, PROJECT_PREFIX, Ctx, WorkbenchError, jenis_review, list_projects, nama_pendek, now_iso, slugify
from .search import load_master

SET_F = Path("02_LITERATURE_MAP") / "SET_STUDI.json"
TAK_DISALIN = {"12_ARSIP", "ARCHIVE", "AI_KERJA", "cache_pencarian", "cadangan", "images", "arsip", "raw"}
MAKS_NAMA = 40


# ------------------------------------------------------------ duplikat
def nama_duplikat(p: Path, versi: str) -> str:
    """Nama tidak lebih panjang dari aslinya, supaya alamat berkas di dalamnya tetap di bawah batas Windows."""
    dasar, v = re.sub(r"-v\d+[a-z0-9-]*$", "", nama_pendek(p)), slugify(versi, 20, "v2")
    return f"{PROJECT_PREFIX}{dasar[:max(12, MAKS_NAMA - len(v) - 1)].strip('-')}-{v}"


def versi_berikut(p: Path) -> str:
    n = 2
    while (Path(p).parent / nama_duplikat(p, f"v{n}")).exists():
        n += 1
    return f"v{n}"


def duplikat(ctx: Ctx, p: Path, versi: str = "") -> Path:
    """Salin proyek menjadi versi baru. Proyek asal hanya dibaca. DOCX hasil lama tidak ikut karena dibuat ulang di versi baru."""
    p = Path(p)
    versi = slugify(versi or versi_berikut(p), 20, "v2")
    tujuan = p.parent / nama_duplikat(p, versi)
    if tujuan.exists():
        raise WorkbenchError(f"{tujuan.name} sudah ada. Pakai nama versi lain.")
    daftar = []
    for akar, folder, isi in os.walk(p):
        folder[:] = [d for d in folder if d not in TAK_DISALIN]
        daftar += [Path(akar) / f for f in isi if not f.startswith("~$") and not (Path(akar).name in ("09_NASKAH", "09_DOCX") and f.lower().endswith(".docx"))]
    if ctx.dry_run:
        ctx.say(f"[DRY-RUN] akan menyalin {len(daftar)} berkas ke {tujuan}")
        return tujuan
    sementara = p.parent / f"_menyalin_{tujuan.name}"             # belum bernama proyek sampai selesai, jadi salinan setengah jadi tidak terpakai
    shutil.rmtree(sementara, ignore_errors=True) if sementara.exists() else None
    ctx.say(ui.info(f"Menyalin {len(daftar)} berkas. Proyek asal tidak diubah."))
    for i, f in enumerate(daftar, 1):
        d = sementara / f.relative_to(p)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d)
        if i % 500 == 0:
            ctx.say("  " + ui.kemajuan(i, len(daftar)))
    mf = sementara / "PROJECT_MANIFEST.json"
    try:
        m = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    m.update(name=tujuan.name, versi=versi, asal=p.name, disalin=now_iso(), jenis_review=jenis_review(p))
    mf.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    sementara.rename(tujuan)
    proses.catat(ctx, tujuan, "Proyek", "Duplikat proyek", f"dari {p.name}")
    ctx.project = tujuan.resolve()
    ctx.log("duplikat", asal=p.name, tujuan=tujuan.name, berkas=len(daftar))
    return tujuan


def asal(p: Path) -> Path | None:
    try:
        n = json.loads((Path(p) / "PROJECT_MANIFEST.json").read_text(encoding="utf-8")).get("asal", "")
    except (OSError, ValueError):
        return None
    return Path(p).parent / n if n and (Path(p).parent / n).is_dir() else None


def banding(ctx: Ctx, p: Path, lain: Path | None = None) -> str:
    """Studi yang masuk dan keluar dibandingkan proyek asalnya. Disimpan di 08_HANDOVER."""
    lain = lain or asal(p)
    if not lain:
        raise WorkbenchError("Proyek ini bukan hasil duplikat, atau proyek asalnya sudah dipindah.")
    a, b, m = keputusan.aktif(lain) or set(), keputusan.aktif(p) or set(), {**rob.muat_master(lain), **rob.muat_master(p)}
    t = keputusan.terbaru(p)

    def baris(ids, alasan=False):
        return [f"- {rid}: {m.get(rid, {}).get('title', '')}" + (f" ({t.get(rid, {}).get('alasan', '')})" if alasan else "") for rid in sorted(ids)] or ["- tidak ada"]
    isi = "\n".join([f"# Perbandingan versi\n\n- Asal: {lain.name} ({len(a)} studi)\n- Sekarang: {p.name} ({len(b)} studi)\n- Tetap: {len(a & b)}\n",
                     f"## Keluar ({len(a - b)})\n", *baris(a - b, True), f"\n## Masuk ({len(b - a)})\n", *baris(b - a), ""])
    f = Path(p) / "08_HANDOVER" / "PERBANDINGAN_VERSI.md"
    ctx.write_text(f, isi)
    ctx.say(ui.info(f"{lain.name}: {len(a)} studi. Versi ini: {len(b)} studi. Tetap {len(a & b)}, keluar {len(a - b)}, masuk {len(b - a)}."))
    ctx.say(ui.redup(f"  Daftarnya: {f.relative_to(p)}"))
    return isi


# ------------------------------------------------------------ persempit
def _kelompok(teks: str) -> list[list[str]]:
    """'gambir, uncaria; gigi, mulut' -> [[gambir, uncaria], [gigi, mulut]]. Antarkelompok wajib semua, di dalam kelompok cukup salah satu."""
    return [g for g in ([k.strip().lower() for k in b.split(",") if k.strip()] for b in (teks or "").split(";")) if g]


def _ada(kata: str, teks: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(kata), teks, re.I))


def _desain(p: Path, rid: str, m: dict) -> str:
    d = (rob.muat_studi_json(p, rid) or {}).get("desain") or rob.usul_desain(m, "")[0]
    return ekstraksi._KE_KELAS.get(d, d if d in ekstraksi.KELAS else "lainnya")


def saring(p: Path, syarat: dict) -> dict:
    """{"tetap": [rid], "keluar": {rid: (kode, alasan)}} untuk studi aktif. Tidak menulis apa pun.
    syarat: topik, tanpa, desain[], tahun (awal, akhir), jurnal, bahasa, data (bool), lepas[]."""
    m, tetap, keluar = rob.muat_master(p), [], {}
    for rid in sorted(keputusan.aktif(p) or set()):
        r = m.get(rid, {})
        teks = f"{r.get('title', '')} {r.get('abstract', '')}"
        sebab = None
        for g in _kelompok(syarat.get("topik", "")):
            if not any(_ada(k, teks) for k in g):
                sebab = ("TOPIK", f"tidak menyebut {' / '.join(g[:4])}")
                break
        if not sebab and (k := next((k for g in _kelompok(syarat.get("tanpa", "")) for k in g if _ada(k, teks)), "")):
            sebab = ("TOPIK", f"menyebut {k}")
        if not sebab and syarat.get("desain") and (d := _desain(p, rid, r)) not in syarat["desain"]:
            sebab = ("REVIEW" if d == "review" else "DESAIN", f"desain {d}")
        a, z = syarat.get("tahun") or (None, None)
        th = int(r["year"]) if str(r.get("year", "")).isdigit() else None
        if not sebab and th and ((a and th < a) or (z and th > z)):
            sebab = ("TAHUN", f"tahun {th}")
        if not sebab and syarat.get("jurnal") and not any(_ada(k, r.get("journal", "")) for g in _kelompok(syarat["jurnal"]) for k in g):
            sebab = ("LAIN", f"jurnal {r.get('journal') or 'tidak diketahui'}")
        if not sebab and syarat.get("bahasa") and r.get("language") and r["language"].lower()[:2] not in syarat["bahasa"]:
            sebab = ("BAHASA", f"bahasa {r['language']}")
        if not sebab and syarat.get("data"):
            f = Path(p) / ekstraksi.FOLDER / f"{rid}.json"
            if f.exists() and not json.loads(f.read_text(encoding="utf-8")).get("baris"):
                sebab = ("DATA", "tidak ada data hasil yang bisa diekstrak")
        if not sebab and rid in (syarat.get("lepas") or []):
            sebab = ("LAIN", syarat.get("alasan") or "dilepas manual")
        if sebab:
            keluar[rid] = sebab
        else:
            tetap.append(rid)
    return {"tetap": tetap, "keluar": keluar}


def baca_set(p: Path) -> list[dict]:
    try:
        return json.loads((Path(p) / SET_F).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _tulis_set(p: Path, daftar: list[dict]) -> None:
    f = Path(p) / SET_F
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(daftar, ensure_ascii=False, indent=1), encoding="utf-8")


def terapkan(ctx: Ctx, p: Path, hasil: dict, syarat: dict, nama: str, alasan: str) -> None:
    """Catat pengeluaran di log screening (untuk PRISMA) dan simpan setnya. Keadaan sebelumnya disimpan sebagai set yang bisa dikembalikan."""
    from . import prisma, screen as S
    semua = baca_set(p)
    if not semua:
        semua.append({"nama": "Awal", "waktu": now_iso(), "alasan": "sebelum dipersempit", "syarat": {}, "studi": sorted(keputusan.aktif(p) or [])})
    entri = []
    for rid, (kode, sebab) in hasil["keluar"].items():
        penuh = bool(berkas.cari_teks_file(p, rid))
        entri.append(S._entri(rid, "T", "persempit_penuh" if penuh else "persempit", f"{sebab}; {alasan}", kode=kode, kriteria=nama))
    S.catat_banyak(ctx, p, entri)
    semua.append({"nama": nama, "waktu": now_iso(), "alasan": alasan, "syarat": syarat, "studi": hasil["tetap"]})
    _tulis_set(p, semua)
    proses.catat(ctx, p, "Screening", f"Persempit studi: {nama}", f"{len(hasil['tetap'])} tetap, {len(entri)} keluar. Alasan: {alasan}")
    ekstraksi.bangun_tabel(p)
    prisma.perbarui(ctx, p)


def pakai_set(ctx: Ctx, p: Path, s: dict) -> tuple[int, int]:
    """Kembalikan susunan studi persis seperti set itu. (masuk, keluar)"""
    from . import prisma, screen as S
    kini, mau = keputusan.aktif(p) or set(), set(s["studi"])
    S.catat_banyak(ctx, p, [S._entri(r, "Y", "set", f"set '{s['nama']}'") for r in sorted(mau - kini)]
                   + [S._entri(r, "T", "persempit_penuh" if berkas.cari_teks_file(p, r) else "persempit", f"tidak ada di set '{s['nama']}'", kode="LAIN") for r in sorted(kini - mau)])
    proses.catat(ctx, p, "Screening", f"Set studi dipakai: {s['nama']}", f"{len(mau)} studi")
    ekstraksi.bangun_tabel(p)
    prisma.perbarui(ctx, p)
    return len(mau - kini), len(kini - mau)


def _ringkas(p: Path) -> str:
    m, ids = rob.muat_master(p), keputusan.aktif(p) or set()
    d = Counter(_desain(p, r, m.get(r, {})) for r in ids)
    return f"{len(ids)} studi aktif: " + ", ".join(f"{k} {n}" for k, n in d.most_common())


def menu_persempit(ctx: Ctx, p: Path) -> bool:
    """Susun syarat sambil melihat jumlahnya. True bila daftar studi berubah."""
    from .screen import _pilih
    if not keputusan.aktif(p):
        raise WorkbenchError("Belum ada studi yang lolos screening.")
    m, syarat = rob.muat_master(p), {}
    while True:
        h = saring(p, syarat)
        ctx.say(ui.judul("Persempit studi"))
        ctx.say("  " + _ringkas(p))
        if syarat:
            ctx.say(ui.info(f"Dengan syarat sekarang: {len(h['tetap'])} tetap, {len(h['keluar'])} keluar. " + "; ".join(f"{k}: {v}" for k, v in syarat.items())))
        j = _pilih(ctx, "Tambah syarat", [
            ("Topik wajib", "Contoh: gambir, uncaria; gigi, mulut, oral, dental. Tanda ; berarti DAN, koma berarti ATAU."),
            ("Topik yang dibuang", "Studi yang menyebut kata ini dikeluarkan."),
            ("Desain studi", "Manusia, hewan, in vitro, in silico, analisis bahan, review."),
            ("Tahun", "Contoh: 2021-2026."), ("Nama jurnal", "Hanya jurnal yang memuat kata ini."),
            ("Hanya yang punya data hasil", "Studi yang ekstraksinya kosong dikeluarkan."),
            ("Lepas satu per satu", "Pilih sendiri dari daftar."),
            ("Lihat yang akan keluar", "Judul dan alasannya."),
            ("SIMPAN dan pakai", "Studi yang keluar tetap tersimpan dan bisa dikembalikan."),
            ("Kembalikan susunan sebelumnya", f"{len(baca_set(p))} susunan tersimpan.")], "9" if syarat else "1")
        if j == "0":
            return False
        if j in ("1", "2", "5"):
            t = ctx.ask("Kata-katanya (kosong = hapus syarat ini): ").strip()
            syarat[{"1": "topik", "2": "tanpa", "5": "jurnal"}[j]] = t
        elif j == "3":
            nama = list(ekstraksi.KELAS)
            ctx.say("\n".join(f"  [{i}] {n}" for i, n in enumerate(nama, 1)))
            syarat["desain"] = [nama[int(x) - 1] for x in re.findall(r"\d+", ctx.ask("Nomor yang dipertahankan, pisahkan dengan koma: ")) if 1 <= int(x) <= len(nama)]
        elif j == "4":
            t = re.findall(r"\d{4}", ctx.ask("Tahun awal-akhir: "))
            syarat["tahun"] = [int(t[0]), int(t[1]) if len(t) > 1 else None] if t else None
        elif j == "6":
            syarat["data"] = not syarat.get("data")
        elif j == "7":
            for i, r in enumerate(h["tetap"], 1):
                ctx.say(f"  [{i:>3}] {m.get(r, {}).get('year', '')} {m.get(r, {}).get('title', '')[:ui.lebar() - 14]}")
            syarat["lepas"] = sorted({*syarat.get("lepas", []), *(h["tetap"][int(x) - 1] for x in re.findall(r"\d+", ctx.ask("Nomor yang dilepas: ")) if 1 <= int(x) <= len(h["tetap"]))})
        elif j == "8":
            for r, (_, s) in h["keluar"].items():
                ctx.say(f"  - {m.get(r, {}).get('title', '')[:ui.lebar() - 6]}\n{ui.redup('      ' + s)}")
        elif j == "9":
            if not h["keluar"]:
                ctx.say(ui.info("Tidak ada studi yang keluar dengan syarat ini."))
                continue
            if not h["tetap"]:
                ctx.say(ui.peringatan("Semua studi akan keluar. Longgarkan syaratnya."))
                continue
            ctx.say(ui.redup("  Alasan masuk ke Metode dan PRISMA. Pakai alasan topik atau desain, bukan karena hasil studinya."))
            alasan = ctx.ask("Alasan mempersempit: ").strip()
            if not alasan:
                ctx.say(ui.peringatan("Alasannya wajib diisi."))
                continue
            nama = ctx.ask(f"Nama susunan ini (Enter = Set {len(baca_set(p)) or 1}): ").strip() or f"Set {len(baca_set(p)) or 1}"
            terapkan(ctx, p, h, {k: v for k, v in syarat.items() if v}, nama, alasan)
            ctx.say(ui.sukses(f"{len(h['tetap'])} studi dipakai, {len(h['keluar'])} dikeluarkan. Tabel dan PRISMA sudah diperbarui."))
            return True
        elif j == "10" and baca_set(p):
            s = baca_set(p)
            k = _pilih(ctx, "Susunan yang dipakai", [(x["nama"], f"{len(x['studi'])} studi, {x['waktu']}. {x['alasan']}") for x in s])
            if k != "0":
                a, b = pakai_set(ctx, p, s[int(k) - 1])
                ctx.say(ui.sukses(f"Susunan dikembalikan: {a} studi masuk lagi, {b} keluar."))
                return True
        syarat = {k: v for k, v in syarat.items() if v}


# ------------------------------------------------------------ kata kunci
def sunting_kata(ctx: Ctx, p: Path) -> list[str]:
    """Tambah atau hapus istilah satu per satu. Mengembalikan query yang belum pernah dijalankan."""
    from . import keywords as W
    from .common import read_csv_rows
    from .screen import _pilih
    lit = Path(p) / "02_LITERATURE_MAP"
    f = lit / "KEYWORD_BLOCKS.json"
    if not f.exists():
        raise WorkbenchError("Kata kunci belum disusun.")
    d = json.loads(f.read_text(encoding="utf-8"))
    blok, mati = d["blocks"], d.setdefault("mati", {})
    while True:
        for i, (n, t) in enumerate(blok.items(), 1):
            ctx.say(f"  [{i}] {ui.warnai(n.removeprefix('Blok_'), 'bold')}: {'; '.join(t)}" + (ui.redup(f"  (dimatikan: {'; '.join(mati[n])})") if mati.get(n) else ""))
        j = _pilih(ctx, "Ubah kata kunci", [("Tambah istilah", ""), ("Matikan atau hidupkan istilah", "Istilahnya tetap tersimpan."), ("Tambah kelompok baru", "Kelompok baru digabung DAN dengan kelompok inti."), ("Selesai dan simpan", "")], "4")
        if j == "0":
            return []
        if j == "4":
            break
        if j == "3":
            n, t = ctx.ask("Nama kelompok: ").strip(), [x.strip() for x in ctx.ask("Istilahnya, pisahkan dengan koma: ").split(",") if x.strip()]
            if n and t:
                blok["Blok_" + n] = t
            continue
        k = ctx.ask("Nomor kelompok: ").strip()
        if not k.isdigit() or not 1 <= int(k) <= len(blok):
            continue
        n = list(blok)[int(k) - 1]
        for x in [x.strip() for x in ctx.ask("Istilahnya, pisahkan dengan koma: ").split(",") if x.strip()]:
            if j == "1" and x not in blok[n]:
                blok[n].append(x)
            elif j == "2" and x in blok[n] and len(blok[n]) > 1:
                blok[n].remove(x)
                mati.setdefault(n, []).append(x)
            elif j == "2" and x in mati.get(n, []):
                mati[n].remove(x)
                blok[n].append(x)
    ctx.archive_move(f, "riwayat_keywords")
    ctx.write_text(f, json.dumps(d, ensure_ascii=False, indent=1), backup=False)
    q = W.build_queries_all(blok)[:80]
    qf = lit / "SEARCH_QUERIES.txt"
    lama = set(l.strip() for l in qf.read_text(encoding="utf-8").splitlines()) if qf.exists() else set()
    ctx.archive_move(qf, "riwayat_keywords")
    ctx.write_text(qf, "# Satu query per baris. Baris berawalan # diabaikan.\n" + "\n".join(q) + "\n", backup=False)
    log = lit / "SEARCH_RUN_LOG.csv"
    pernah = {r.get("query", "") for r in read_csv_rows(log)[1]} if log.exists() else set()
    proses.catat(ctx, p, "Query", "Kata kunci diubah", f"{len(q)} query, {len([x for x in q if x not in lama])} baru")
    return [x for x in q if x not in pernah]


def menu_kata(ctx: Ctx, p: Path) -> None:
    from . import search
    from .screen import _pilih
    baru = sunting_kata(ctx, p)
    if not baru:
        ctx.say(ui.info("Tidak ada query baru untuk dicari. Untuk mengurangi studi yang sudah masuk, pakai menu Persempit studi."))
        return
    if _pilih(ctx, f"Cari {len(baru)} query baru sekarang?", [("Ya, hanya query baru", "Artikel yang sudah ada tidak diproses lagi. Keputusan screening lama tetap berlaku."), ("Nanti", "")]) != "1":
        return
    lama = {r["record_id"] for r in load_master(p)}
    search.run_search(ctx, p, queries=baru)
    n = len({r["record_id"] for r in load_master(p)} - lama)
    ctx.say(ui.sukses(f"{n} artikel baru. Lanjutkan di menu Screening: hanya artikel baru yang dinilai."))


# ------------------------------------------------------------ jenis review
PILIHAN_JENIS = [
    ("sistematis", "Tinjauan sistematis", "Pertanyaan sempit dan kriteria tetap sejak awal. Butuh dua penilai, risiko bias, PRISMA 2020, dan lampiran."),
    ("cakupan", "Tinjauan cakupan (scoping)", "Memetakan bukti yang beragam. Tetap memakai PRISMA (versi ScR). Risiko bias boleh dilewati. Cocok bila desain studinya campuran."),
    ("naratif", "Tinjauan naratif", "Pembahasan bebas per tema, seperti jurnal Skeleton. Tanpa PRISMA dan lampiran."),
]


def saran_jenis(p: Path) -> str:
    """Petunjuk dari isi proyek. Keputusan akhirnya milik penulis."""
    m, ids = rob.muat_master(p), keputusan.aktif(p) or set()
    if not ids:
        return ""
    d = Counter(_desain(p, r, m.get(r, {})) for r in ids)
    atas, n = d.most_common(1)[0]
    if len(ids) > 60 or len([k for k, v in d.items() if v >= 3]) >= 4:
        return f"{len(ids)} studi dengan {len(d)} macam desain. Lebih cocok untuk tinjauan cakupan, atau persempit dulu bila ingin tetap sistematis."
    return f"{len(ids)} studi, terbanyak {atas} ({n}). Cukup terarah untuk tinjauan sistematis bila ada dua penilai dan kriterianya tertulis."


def menu_jenis(ctx: Ctx, p: Path, jenis: str = "") -> str:
    from .screen import _pilih
    kini = jenis_review(p)
    if not jenis:
        ctx.say(ui.info(f"Sekarang: {JENIS[kini][0]}. {saran_jenis(p)}"))
        j = _pilih(ctx, "Jenis review", [(n, k) for _, n, k in PILIHAN_JENIS], str([k for k, _, _ in PILIHAN_JENIS].index(kini) + 1))
        if j == "0":
            return kini
        jenis = PILIHAN_JENIS[int(j) - 1][0]
    f = Path(p) / "PROJECT_MANIFEST.json"
    m = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"name": Path(p).name}
    m["jenis_review"] = jenis
    ctx.write_text(f, json.dumps(m, ensure_ascii=False, indent=1))
    proses.catat(ctx, p, "Proyek", "Jenis review", f"{JENIS[kini][0]} menjadi {JENIS[jenis][0]}")
    ctx.say(ui.sukses(f"Jenis review: {JENIS[jenis][0]}. Susunan naskah mengikuti jenis ini saat diekspor."))
    return jenis
