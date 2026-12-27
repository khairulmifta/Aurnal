"""Tahap 11: ekspor naskah DOCX berbentuk prosa dengan sitasi Vancouver.

- ID studi dalam draf (mis. (R0BD55D2B)) diganti nomor [n] menurut kemunculan pertama.
- Daftar pustaka dibuat dari metadata master pencarian, dilengkapi Crossref/OpenAlex berdasarkan DOI (nrw/metadata.py).
  Bagian yang tetap tidak ada ditulis sebagai [LENGKAPI ...], bukan ditebak.
- Naskah lama tidak ditimpa: keluaran berikutnya bernama NASKAH_VANCOUVER_v2.docx, _v3, dan seterusnya.
- Setelah ditulis, naskah langsung diperiksa dengan pemeriksa sitasi (tahap 10).
Naskah ini draf. Penulis wajib membaca, memeriksa sumber, dan menulis ulang sendiri.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from nrw import docx_ringkas, metadata, narasi, vancouver

KELUARAN = Path("09_NASKAH") / "NASKAH_VANCOUVER.docx"
LAPORAN = Path("07_AUDIT")
ID_DALAM_KURUNG = re.compile(r"\((\s*R[0-9A-F]{8}(?:\s*[,;]\s*R[0-9A-F]{8})*\s*)\)")
ID_TUNGGAL = re.compile(r"\bR[0-9A-F]{8}\b")


PRACETAK = {"10.20944/": "Preprints.org", "10.21203/": "Research Square", "10.1101/": "bioRxiv", "10.5281/": "Zenodo"}
ET_AL = re.compile(r",?\s*\bet al\b\.?\s*$", re.I)


def nama_vancouver(teks: str) -> str:
    """'Andre Yanuar, Wen X' -> 'Yanuar A, Wen X'. Maksimal enam penulis, lalu 'et al'."""
    ada_et_al = bool(ET_AL.search(teks or ""))
    teks = ET_AL.sub("", teks or "")
    bagian = [b.strip() for b in (teks.split(";") if ";" in teks else teks.split(",")) if b.strip()]
    hasil = []
    for b in bagian:
        if re.fullmatch(r"[^\W\d_][\w'’\-\u2010 ]* [A-Z]{1,4}", b):        # sudah format Vancouver
            hasil.append(b)
            continue
        kata = b.split()
        if len(kata) < 2:
            hasil.append(b)
            continue
        hasil.append(f"{kata[-1]} {metadata.inisial(' '.join(kata[:-1]))}")
    if len(hasil) > 6 or ada_et_al:
        hasil = hasil[:6] + ["et al"]
    return ", ".join(hasil)


def entri_vancouver(rid: str, m: dict | None, meta: dict | None = None) -> tuple[str, list[str]]:
    """Kembalikan (teks entri, daftar kekurangan). meta = hasil Crossref/OpenAlex; bagian yang kosong ditandai [LENGKAPI ...]."""
    if not m and not meta:
        return f"[LENGKAPI metadata studi {rid}]", ["metadata tidak ada di master"]
    m, meta = m or {}, meta or {}
    kurang: list[str] = []

    def isi(nilai: str, nama: str) -> str:
        if nilai:
            return nilai
        kurang.append(nama)
        return f"[LENGKAPI {nama}]"

    if meta.get("penulis"):
        penulis = ", ".join(meta["penulis"][:6] + (["et al"] if len(meta["penulis"]) > 6 else []))
    else:
        asal = m.get("authors", "")
        penulis = nama_vancouver(asal)
        jumlah = len([x for x in ET_AL.sub("", asal).split(",") if x.strip()])
        if ET_AL.search(asal) and jumlah < 6:                       # master hanya menyimpan tiga penulis pertama
            penulis = penulis.replace(", et al", f", [LENGKAPI penulis {jumlah + 1} sampai 6], et al")
            kurang.append(f"penulis {jumlah + 1} sampai 6")
    judul = re.sub(r"<[^>]+>|&lt;/?\w+&gt;", "", (m.get("title") or meta.get("judul") or "")).strip().rstrip(".")
    if judul.isupper():                                            # judul berhuruf besar semua ditulis seperti kalimat
        judul = judul.capitalize()
    jurnal = (meta.get("jurnal") or m.get("journal") or "").strip()
    tahun = (meta.get("tahun") or m.get("year") or "").strip()
    doi = (m.get("doi") or meta.get("doi") or "").strip()
    pracetak = next((n for a, n in PRACETAK.items() if doi.lower().startswith(a)), "")
    if pracetak:
        return f"{isi(penulis, 'penulis')}. {isi(judul, 'judul')}. {pracetak} [Pracetak]. {isi(tahun, 'tahun')}. doi:{doi}", kurang
    vol, no, hal = (str(meta.get(k) or "").strip() for k in ("volume", "nomor", "halaman"))
    depan = f"{isi(penulis, 'penulis')}. {isi(judul, 'judul')}. {isi(jurnal, 'jurnal')}. {isi(tahun, 'tahun')};"
    no = re.sub(r"^\d+\s+(?=No)", "", no)
    if not (vol or no or hal) and doi:                              # terbit daring lebih dulu, belum punya volume
        return f"{depan[:-1]}. doi:{doi}", kurang
    if not (vol or no or hal):
        kurang.append("volume(nomor):halaman")
        lokasi = "[LENGKAPI volume(nomor):halaman]"
    else:
        lokasi = isi(vol, "volume") + (f"({no})" if no else "") + ":" + isi(hal, "halaman")
    return f"{depan}{lokasi}." + (f" doi:{doi}" if doi else ""), kurang


def bangun(p: Path, ctx=None) -> dict:
    """ctx diperlukan untuk mengambil metadata rujukan dari internet; tanpa ctx hanya memakai data lokal."""
    from nrw import search
    tema = narasi.muat_tema(p)
    draf_f = p / narasi.DRAF_F
    draf = json.loads(draf_f.read_text(encoding="utf-8")) if draf_f.exists() else {}
    if not draf:
        raise ValueError("Belum ada draf pembahasan. Jalankan 'Tulis draf pembahasan' dulu.")
    master = {r["record_id"]: r for r in search.load_master(p)}

    urut: list[str] = []                                              # ID studi menurut kemunculan pertama
    def nomor(rid: str) -> int:
        if rid not in urut:
            urut.append(rid)
        return urut.index(rid) + 1

    def ganti(teks: str) -> str:
        def kurung(m):
            ids = re.findall(r"R[0-9A-F]{8}", m.group(1))
            return "[" + ",".join(str(n) for n in sorted({nomor(i) for i in ids})) + "]"
        teks = ID_DALAM_KURUNG.sub(kurung, teks)
        return ID_TUNGGAL.sub(lambda m: f"[{nomor(m.group(0))}]", teks)

    bagian_isi: list[str] = []
    urutan_tema = [t["judul"] for t in tema] or list(draf.keys())
    for judul in urutan_tema:
        paras = draf.get(judul, [])
        bagian_isi.append(docx_ringkas._para_naskah(judul, bold=True))
        for para in paras:
            bagian_isi.append(docx_ringkas._para_naskah(ganti(para["teks"])))
        if not paras:
            bagian_isi.append(docx_ringkas._para_naskah("[BELUM ADA DRAF UNTUK TEMA INI]"))

    rujukan = metadata.ambil(ctx, p, urut, master)
    kurang_semua: dict[str, list[str]] = {}
    entri_teks: list[str] = []
    for i, rid in enumerate(urut, 1):
        teks, kurang = entri_vancouver(rid, master.get(rid), rujukan.get(rid))
        if rid not in master or kurang:
            kurang_semua[rid] = kurang
        entri_teks.append(f"{i}. {teks}")
    bagian_pustaka = [docx_ringkas._para_naskah("Daftar Pustaka", bold=True)] + [docx_ringkas._para_naskah(e, gantung=True) for e in entri_teks]

    awal = [docx_ringkas._para("CATATAN: Naskah ini draf yang dibuat dengan bantuan AI. Setiap paragraf wajib dibaca, dicek ke sumber, dan ditulis ulang dengan kata penulis sendiri. Bagian [LENGKAPI ...] harus diisi dari PDF sumber. Metadata rujukan dari Crossref/OpenAlex tetap harus dicocokkan dengan PDF.", sz=18, bold=True)]
    out = docx_ringkas._bungkus(docx_ringkas.versi_baru(p / KELUARAN), "".join(awal + bagian_isi + bagian_pustaka), naskah=True)

    cek = vancouver.periksa_file(out)
    lap = p / LAPORAN / f"SITASI_VANCOUVER_{out.stem}.md"
    lap.parent.mkdir(parents=True, exist_ok=True)
    lap.write_text(vancouver.tulis_laporan_md(cek), encoding="utf-8")
    return {"docx": out, "referensi": len(urut), "tanpa_metadata": [r for r in urut if r not in master],
            "kurang": kurang_semua, "sitasi_galat": cek["jumlah"]["ERROR"], "laporan": lap}
