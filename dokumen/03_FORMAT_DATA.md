# Format data

## Folder proyek

| Folder | Isi |
|---|---|
| `01_SCOPE` | Cakupan dan kriteria inklusi |
| `02_LITERATURE_MAP` | Query, master kandidat, log screening, PRISMA |
| `03_SOURCES` | PDF asli (`DOWNLOADED_OA`, `MANUAL_DOWNLOADS`) dan log unduhan |
| `04_EXTRACTION` | Teks, `RISIKO_BIAS`, `DATA_EKSTRAKSI` |
| `05_OUTLINE` | Tabel ekstraksi, laporan validasi, matriks sintesis |
| `07_AUDIT` | Laporan sitasi dan audit DOCX |
| `09_NASKAH` | Tema, draf, metadata rujukan, naskah |
| `09_DOCX` | Tabel F26b |
| `10_QA` | Log program, cache pencarian, `PENGATURAN.json` (cara AI terakhir) |
| `12_ARSIP` | Arsip akhir |
| `AI_OUTBOX` | Prompt dan jawaban cara satu per satu, `arsip/` untuk sesi lama |
| `AI_KERJA` | Tugas, bahan, dan jawaban cara paket dan folder |
| `ARCHIVE` | Cadangan otomatis |

## ID studi

`R` diikuti 8 digit heksadesimal, contoh `R0BD55D2B`. ID ini kunci di semua berkas dan ada di nama PDF: `Andre_2023_R0BD55D2B.pdf`. Jangan diubah.

## `RISIKO_BIAS/<ID>.json`

```json
{"record_id": "R0BD55D2B", "studi": "...", "desain": "review sistematik", "alat": "AMSTAR 2",
 "desain_keterangan": "alasan pemilihan", "desain_dikunci": false,
 "domain": [{"domain_no": 1, "nama": "...", "penilaian_domain": "Ya",
             "pertanyaan": [{"no": "1", "teks": "...", "jawaban": "Ya", "kutipan": "...",
                             "kutipan_terverifikasi": "ya", "sumber": "C_online_batch"}]}],
 "penilaian_keseluruhan": "Low"}
```

- `sumber`: `A_program` bukan jawaban final. `B_...`, `C_...`, dan `D_manual` final.
- `kutipan_terverifikasi`: `ya`, `tidak`, atau `-` (tidak ada kutipan).
- `rapikan_studi` menyeragamkan data setiap kali dibaca dan disimpan: `no` menjadi teks, `domain_no` menjadi angka, `Low risk` menjadi `Low`.
- `RISIKO_BIAS_RINGKAS.csv` dan `RISIKO_BIAS_LONG.csv` dibuat ulang dari JSON. Jangan disunting langsung. Bila CSV sedang terbuka di Excel, program menulis ke `..._BARU.csv`.

- Skor `0` (SANRA) adalah jawaban yang sah, bukan kosong.

## `DATA_EKSTRAKSI/<ID>.json`

Daftar `baris`, satu baris per hasil. Kolomnya sama dengan F26b: MODEL_STUDI, SAMPEL_N, INTERVENSI, DOSIS_DURASI, PEMBANDING, PARAMETER, SATUAN, NILAI_SAMPEL, NILAI_PEMBANDING, P_VALUE, SIGNIFIKANSI, RESULT_TYPE, HASIL_DESKRIPTIF, LOKASI_SUMBER, STATUS_VERIFIKASI, CATATAN_TABEL.

- Status resmi: `verified` atau `needs_check`. Data lama berisi `terverifikasi` dan `perlu cek`; keduanya diterjemahkan otomatis.
- Saat tabel CSV dibuat, `baku_f26b` menyesuaikan isian dengan validator. Kolom wajib yang kosong ditulis `NR`, dan barisnya menjadi `needs_check` karena kosong belum tentu berarti tidak dilaporkan. JSON asal tidak diubah.

## Naskah

- `TEMA.json`: `{"tema": [{"judul", "alasan", "studi": [ID, ...]}]}`
- `PEMBAHASAN_DRAFT.json`: `{"judul tema": [{"teks": "... (R0BD55D2B).", "studi": [ID]}]}`. ID di teks diganti nomor sitasi saat ekspor.
- `METADATA_RUJUKAN.json`: hasil Crossref/OpenAlex. Hapus satu entri bila ingin memintanya ulang.

## Warna

Hijau `C6EFCE` baik, kuning `FFEB9C` sedang, merah `FFC7CE` buruk, abu `D9D9D9` tidak ada informasi. **AMSTAR 2 keseluruhan menilai kepercayaan**, sehingga "High" hijau dan "Low" merah, kebalikan dari alat lain.
