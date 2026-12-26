"""Otomasi tahap 7 sampai 11: risiko bias, ekstraksi, tema, draf, dan ekspor naskah.

Semua pertanyaan diajukan di awal. Setelah itu program berjalan sendiri dan hanya menunggu jawaban AI.
Bisa dihentikan dan dilanjutkan kapan saja, karena yang sudah selesai dilewati.
Cara kerja AI dipilih pengguna (nrw/jalur_ai.py): satu per satu, paket berkas, atau akses folder.
Pada dua cara terakhir, risiko bias dan ekstraksi dikirim bersama, begitu juga tema dan draf, sehingga cukup dua putaran.
"""
from __future__ import annotations

from pathlib import Path

from nrw import ekspor, ekstraksi, jalur_ai, narasi, rob, sintesis, tabel_instrumen, ui

MODE_C = 2                                        # AI online
URUTAN = ("rob", "ekstraksi", "naskah")           # sama dengan urutan menu utama


def ekstraksi_tertunda(p: Path) -> list:
    """Studi Y yang punya teks tetapi belum punya hasil ekstraksi."""
    return [(rid, meta, teks) for rid, meta, teks in ekstraksi._studi_y(p)
            if teks and not (p / ekstraksi.FOLDER / f"{rid}.json").exists()]


def tanpa_teks(p: Path) -> list[tuple[str, str]]:
    """Studi Y yang belum punya PDF atau teks: (rid, judul)."""
    return [(rid, meta["judul"]) for rid, meta, teks in ekstraksi._studi_y(p) if not teks]


def rob_tidak_lengkap(p: Path, katalog: dict) -> list[str]:
    """Studi Y dengan alat yang dikenal dan punya teks, tetapi belum semua pertanyaannya punya jawaban final."""
    hasil = []
    for rid, _, teks in ekstraksi._studi_y(p):
        d = rob.muat_studi_json(p, rid)
        if teks and d and d.get("alat") in katalog and rob.pertanyaan_kurang(d, katalog):
            hasil.append(rid)
    return hasil


def rencana(p: Path, katalog: dict) -> dict:
    """Apa yang akan dikerjakan. Hanya membaca."""
    tema = narasi.muat_tema(p)
    draf = narasi.muat_draf(p)
    ada_desain = {f.stem for f in (p / rob.KERJA).glob("R*.json")}
    return {"tanpa_teks": tanpa_teks(p), "desain": [u for u in rob.audit_desain(p) if rob.cari_teks(p, u["rid"])[0]],
            "rob": rob_tidak_lengkap(p, katalog),
            "rob_baru": [rid for rid, _, teks in ekstraksi._studi_y(p) if teks and rid not in ada_desain],
            "ekstraksi": [x[0] for x in ekstraksi_tertunda(p)],
            "tema": len(tema), "draf_kosong": [t["judul"] for t in tema if not draf.get(t["judul"])]}


# ------------------------------------------------------------ tampilan
def _tampilkan(s: "rob.Sesi", r: dict, tahap: tuple) -> None:
    s.cetak(ui.judul("OTOMASI: DARI PDF SAMPAI NASKAH"))
    for b in ui.bungkus("Program menyiapkan tugas untuk AI, memeriksa setiap jawaban, lalu menyusun tabel dan naskahnya. "
                        "Yang sudah selesai dilewati, jadi aman dihentikan dan dilanjutkan kapan saja.", "  "):
        s.cetak(ui.redup(b))
    n_rob = len({*r["rob"], *r["rob_baru"], *(u["rid"] for u in r["desain"])})
    butir = [("rob", "Risiko bias", f"{n_rob} studi perlu dinilai" if n_rob else "lengkap", n_rob),
             ("ekstraksi", "Ekstraksi data", f"{len(r['ekstraksi'])} studi belum diekstrak" if r["ekstraksi"] else "lengkap", len(r["ekstraksi"])),
             ("naskah", "Tema dan draf", f"{r['tema']} tema, {len(r['draf_kosong'])} belum punya draf" if r["tema"] else "belum ada", not r["tema"] or len(r["draf_kosong"])),
             ("naskah", "Naskah bersitasi", "dibuat di akhir", 1)]
    s.cetak(ui.bagian("Yang akan dikerjakan"))
    for kunci, nama, ket, sisa in butir:
        if kunci in tahap:
            s.cetak(f"  {ui.titik('berjalan' if sisa else 'selesai')} {nama:<20}{ui.redup(ket)}")
    if r["tanpa_teks"]:
        s.cetak("")
        s.cetak(ui.peringatan(f"{len(r['tanpa_teks'])} studi yang lolos screening belum punya PDF, jadi tidak ikut:"))
        for rid, judul in r["tanpa_teks"]:
            s.cetak(ui.redup(f"       {rid}  {judul[:78]}"))
        s.cetak(ui.redup("       Ambil lewat menu Unduh PDF atau Browser manual, lalu jalankan otomasi lagi."))


def _coba(s: "rob.Sesi", p: Path, nama: str, buat) -> Path | None:
    """Buat satu keluaran. Kegagalan satu tabel tidak menghentikan yang lain."""
    try:
        f = buat()
    except (ValueError, OSError) as e:
        s.cetak(ui.redup(f"  {nama} belum dibuat: {e}"))
        return None
    s.cetak(ui.sukses(f"{nama}: {f.relative_to(p)}"))
    return f


# ------------------------------------------------------------ pertanyaan di awal
def _tanya_desain(s: "rob.Sesi", p: Path, r: dict) -> None:
    if r["desain"]:
        s.cetak(ui.bagian("Alat risiko bias"))
        s.cetak(f"  {len(r['desain'])} studi memakai alat yang tidak cocok dengan desainnya:")
        for u in r["desain"]:
            s.cetak(f"   {u['rid']}  {u['alat_lama'] or '-'} diganti {ui.warnai(u['alat_baru'], 'bold')}")
            s.cetak(ui.redup(f"             {u['judul'][:80]}"))
            s.cetak(ui.redup(f"             Alasan: {u['alasan']}"))
        if s.pilih("Perbaiki alat untuk semua studi di atas?", [
                ("Ya, ganti alat lalu nilai ulang (bawaan)", "Penilaian lama dicadangkan."),
                ("Tidak, pertahankan alat sekarang", "Tidak akan ditanyakan lagi.")], "1") == 1:
            rob.terapkan_desain(p, r["desain"])
        else:
            rob.kunci_desain(p, [u["rid"] for u in r["desain"]])
    if r["rob_baru"]:
        rob.selesaikan_desain(s, r["rob_baru"])


def _tanya_tema(s: "rob.Sesi", p: Path, ada_data_baru: bool) -> bool:
    """True bila tema yang ada tetap dipakai."""
    if not narasi.muat_tema(p):
        return False
    bawaan = "2" if ada_data_baru else "1"
    return s.pilih("Tema sudah ada. Apa yang dilakukan?", [
        ("Pakai tema itu", "Hanya draf yang belum ada yang ditulis."),
        ("Tentukan tema baru", "Disarankan bila ada studi yang baru diekstrak. Tema dan draf lama dicadangkan.")], bawaan) == 1


def _kali(items: list, ada: list, naskah: bool, lanjut: bool, r: dict, tugas: list) -> dict:
    """Perkiraan jumlah kiriman tiap cara."""
    n_draf = len(r["draf_kosong"]) if lanjut else 4                   # tema baru: 1 kiriman tema + sekitar 3 draf
    satu = (rob.jumlah_kiriman(items) if items else 0) + (len(ekstraksi.bagi_batch(ada)) if ada else 0) + (n_draf if naskah else 0)
    paket = (jalur_ai.jumlah_paket(tugas) if tugas else 0) + (1 if naskah and n_draf else 0)
    return {jalur_ai.SATU: satu, jalur_ai.PAKET: paket, jalur_ai.FOLDER: 1 if satu else 0}


# ------------------------------------------------------------ pelaksanaan
def _susun_tabel(s: "rob.Sesi", p: Path) -> None:
    n = ekstraksi.verifikasi_ulang(p)
    if n:
        s.cetak(ui.info(f"{n} baris data lama dicek ulang dengan aturan terbaru; statusnya diperbarui."))
    _coba(s, p, "Tabel risiko bias", lambda: tabel_instrumen.buat(p)["docx"])
    _coba(s, p, "Tabel ekstraksi", lambda: ekstraksi.bangun_tabel(p)["tabel"])
    _coba(s, p, "Matriks sintesis", lambda: sintesis.buat(p)["docx"])


def _ekspor(s: "rob.Sesi", ctx, p: Path) -> str:
    draf, tema = narasi.muat_draf(p), narasi.muat_tema(p)
    if not any(draf.get(t["judul"]) for t in tema):
        s.cetak(ui.peringatan("Naskah belum diekspor karena belum ada draf yang lolos pemeriksaan."))
        return ""
    s.cetak(ui.redup("  Mengambil metadata rujukan dari Crossref (hanya DOI yang dikirim)..."))
    r = ekspor.bangun(p, ctx)
    s.cetak(ui.sukses(f"Naskah: {r['docx'].relative_to(p)}"))
    s.cetak(f"       {r['referensi']} rujukan, {r['sitasi_galat']} galat sitasi.")
    for rid, kurang in r["kurang"].items():
        s.cetak(ui.redup(f"       {rid}: lengkapi {', '.join(kurang)} dari PDF"))
    return str(r["docx"])


def jalankan(ctx, p: Path, wb_dir: Path, tahap: tuple[str, ...] = URUTAN, jalur: str | None = None, unduhan: Path | None = None) -> dict:
    s = rob.Sesi(ctx, p, wb_dir)
    r = rencana(p, s.katalog)
    _tampilkan(s, r, tahap)
    if ctx.dry_run:
        s.cetak("")
        s.cetak(ui.info("Dry-run: hanya menampilkan rencana. Tidak ada yang ditulis."))
        return {"rencana": r}
    ringkas: dict = {}
    try:
        # 1. semua pertanyaan
        if "rob" in tahap:
            _tanya_desain(s, p, r)
        items = [it for it in (rob._item_studi(s, rid) for rid in rob_tidak_lengkap(p, s.katalog)) if it] if "rob" in tahap else []
        ada = ekstraksi_tertunda(p) if "ekstraksi" in tahap else []
        naskah = "naskah" in tahap
        lanjut = _tanya_tema(s, p, bool(ada)) if naskah else False
        tugas = rob.tugas_paket(s, items) + ekstraksi.tugas_paket(p, ada)
        kali = _kali(items, ada, naskah, lanjut, r, tugas)
        if any(kali.values()):
            jalur = jalur or jalur_ai.pilih(s, kali)
        ringkas.update(jalur=jalur, rob=len(items), ekstraksi=len(ada))
        satu = jalur == jalur_ai.SATU
        langkah = ([("Risiko bias", "AI menilai mutu tiap studi. Kutipannya dicek ke teks PDF.")] if satu and items else []) \
            + ([("Ekstraksi data", "AI menyalin hasil penelitian ke tabel. Angkanya dicek ke teks PDF.")] if satu and ada else []) \
            + ([("Risiko bias dan ekstraksi data", "AI menilai mutu dan menyalin hasil tiap studi. Kutipan dan angkanya dicek ke teks PDF.")] if not satu and tugas else []) \
            + ([("Tabel", "Program menyusun tabel risiko bias, tabel ekstraksi, dan matriks sintesis.")] if {"rob", "ekstraksi"} & set(tahap) else []) \
            + ([("Tema dan draf pembahasan", "AI mengelompokkan hasil lalu menulis draf. Angka yang tidak ada di data ditolak.")] if naskah else []) \
            + ([("Naskah bersitasi", "Program memberi nomor sitasi, menyusun daftar pustaka, dan memeriksanya.")] if naskah else [])
        ke = iter(enumerate(langkah, 1))

        def kepala() -> None:
            n, (nama, ket) = next(ke)
            s.cetak(ui.langkah(n, len(langkah), nama, ket))

        # 2. risiko bias dan ekstraksi
        if satu and items:
            kepala()
            rob.jalankan_c_batch_file(s, items)
        if satu and ada:
            kepala()
            ekstraksi._jalankan_c(s, p, ada, ctx)
        if not satu and tugas:
            kepala()
            jalur_ai.kerjakan(s, tugas, jalur, 1, not naskah, unduhan)
        if {"rob", "ekstraksi"} & set(tahap):
            kepala()
            _susun_tabel(s, p)
        # 3. naskah
        if naskah:
            kepala()
            data = narasi.muat_data(p)
            if not data:
                s.cetak(ui.peringatan("Belum ada data ekstraksi, jadi tema dan draf belum bisa dibuat."))
            elif lanjut and not r["draf_kosong"]:
                s.cetak(ui.sukses("Semua tema sudah punya draf. Dilewati."))
            elif satu or jalur is None:
                if lanjut or narasi.tentukan_tema(s, p, MODE_C, jalur_ai.SATU):
                    narasi.tulis_draf(s, p, MODE_C, lanjut, jalur_ai.SATU)
            else:
                t2 = narasi.tugas_draf(p, narasi.muat_tema(p), data, True) if lanjut else narasi.tugas_naskah(p, data)
                if t2:
                    jalur_ai.kerjakan(s, t2, jalur, 2 if tugas else 1, True, unduhan)
            kepala()
            ringkas["naskah"] = _ekspor(s, ctx, p)
    except (rob.KeluarRob, KeyboardInterrupt):
        s.cetak("")
        s.cetak(ui.peringatan("Dihentikan. Yang sudah tersimpan tetap ada. Jalankan otomasi lagi untuk melanjutkan."))
        ringkas["dihentikan"] = True
        return ringkas
    _penutup(s, p, ringkas)
    return ringkas


def _penutup(s: "rob.Sesi", p: Path, ringkas: dict) -> None:
    r = rencana(p, s.katalog)
    s.cetak(ui.judul("SELESAI"))
    sisa = [f"{len(r['rob'])} studi belum lengkap dinilai"] * bool(r["rob"]) + [f"{len(r['ekstraksi'])} studi belum diekstrak"] * bool(r["ekstraksi"]) \
        + [f"{len(r['draf_kosong'])} tema belum punya draf"] * bool(r["draf_kosong"])
    if sisa:
        s.cetak(ui.peringatan("Masih ada sisa: " + ", ".join(sisa) + ". Jalankan otomasi lagi untuk melanjutkan."))
    if ringkas.get("naskah"):
        s.cetak(ui.arahan("Langkah Anda berikutnya", [
            "Baca naskahnya, cek setiap klaim ke PDF, lalu tulis ulang dengan kata Anda sendiri.",
            "Lengkapi bagian yang bertanda [LENGKAPI ...].",
            "Tulis Pendahuluan, Metode, dan Kesimpulan. Bagian itu tidak dibuat program.",
            "Jalankan menu Cek sitasi pada naskah yang sudah Anda sunting."]))
