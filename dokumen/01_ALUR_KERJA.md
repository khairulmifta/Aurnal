# Alur kerja

Nomor menu di bawah adalah nomor yang tampil di layar. Nomor itu dihitung otomatis dari urutan `GRUP_MENU` di `aurnal.py`, jadi berubah bila menu ditambah atau dipindah. Nama perintah tidak berubah.

| Tahap | Menu | Perintah | Masukan | Keluaran utama |
|---|---|---|---|---|
| 0 Persiapan | 1, 2 | `new-project` | Judul | Folder proyek |
| 1 Alat | 29, 28 | `diagnose`, `pasang` | - | Laporan dependency |
| 2 Query | 3 | `keywords` | Judul | `02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md` |
| 3a Pencarian | 5 | `search` | Query | `02_LITERATURE_MAP/CANDIDATES_MASTER.csv` |
| 3b Screening | 6 | `screen` | Master | `SCREENING_LOG.jsonl` (Y, R, T), draf PRISMA |
| 4 Unduh | 7, 8 | `download`, `manual` | Studi Y | `03_SOURCES/` |
| 5 Teks/OCR | 9 | `extract` | PDF | `04_EXTRACTION/TEXT_FOR_SIMILARITY/*.txt` |
| 6 Cek manual | - | - | PDF | Dibaca dan dicocokkan sendiri oleh penulis |
| 7a Risiko bias | 11 atau 10 | `rob`, `otomasi` | Teks | `04_EXTRACTION/RISIKO_BIAS/` |
| 7b Ekstraksi | 12 atau 10 | `extract-data`, `otomasi` | Teks | `04_EXTRACTION/DATA_EKSTRAKSI/` |
| 8 Sintesis | 13 atau 10 | `matriks` | 7a dan 7b | `05_OUTLINE/MATRIKS_SINTESIS.docx` |
| 8 Tabel F26b | 14, 15, 16 | `table-validate`, `table-build` | Hasil 7b | `09_DOCX/TABEL_F26B.docx` |
| 9 Tema dan draf | 17 atau 10 | `naskah` | Hasil 7b | `09_NASKAH/TEMA.json`, `PEMBAHASAN_DRAFT.json` |
| 10 Sitasi | 19 | `citation-check` | DOCX | `07_AUDIT/SITASI_VANCOUVER_*.md` |
| 11 Ekspor | 18 atau 10 | `ekspor-naskah` | Draf | `09_NASKAH/NASKAH_VANCOUVER*.docx` |
| 12 Arsip | 22 | `arsip` | Semua | `12_ARSIP/<waktu>/` |

Arti keputusan screening: **Y** dipakai, **R** menunggu tinjauan, **T** ditolak. Hanya Y yang diproses di tahap 4 dan seterusnya.

## Otomasi (menu 10)

Aman dihentikan kapan saja dan dijalankan ulang, karena yang sudah selesai dilewati. Semua pertanyaan diajukan di awal; setelah itu program hanya menunggu jawaban AI.

**Pertanyaan di awal** (hanya bila perlu):
1. Alat risiko bias yang tidak cocok dengan desain studi: ganti atau pertahankan.
2. Tema yang sudah ada: pakai atau tentukan yang baru.
3. Cara kerja AI: satu per satu, paket berkas, atau akses folder. Lihat `07_TIGA_CARA_KERJA_AI.md`.

**Langkah berikutnya:** risiko bias dan ekstraksi, tabel, tema dan draf, lalu naskah bersitasi. Pada cara paket dan folder, risiko bias dan ekstraksi dikirim bersama, begitu juga tema dan draf.

Lewat perintah: `otomasi --tahap rob|ekstraksi|naskah --cara satu|paket|folder`.

## Pilihan A, B, C, D

| Mode | Arti | Catatan |
|---|---|---|
| A | Program lokal | Hanya mencari kutipan berdasarkan kata kunci. Bukan penilaian. |
| B | AI lokal (Ollama) | Otomatis penuh, lambat di CPU |
| **C** | **AI online** | **Bawaan.** Tiga cara kerja, dipilih setelahnya |
| D | Manual | Selalu tersedia |
