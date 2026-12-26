# Alur kerja

Nomor menu di bawah adalah nomor yang tampil di layar. Nomor itu dihitung otomatis dari urutan `GRUP_MENU` di `aurnal.py`, jadi berubah bila menu ditambah atau dipindah. Nama perintah tidak berubah.

| Tahap | Menu | Perintah | Masukan | Keluaran utama |
|---|---|---|---|---|
| 0 Persiapan | 1, 2 | `new-project` | Judul dan jenis tinjauan | Folder proyek |
| 1 Alat | 30, 29 | `diagnose`, `pasang` | - | Laporan dependency |
| 2 Query | 3 | `keywords` | Judul, konsep wajib | `02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md` |
| 3a Pencarian | 5 | `search` | Query | `02_LITERATURE_MAP/CANDIDATES_MASTER.csv` |
| 3b Screening | 6 | `screen` | Master | `SCREENING_LOG.jsonl` (Y, R, T), `KESEPAKATAN_PENILAI` |
| 3c PRISMA | 7 | `prisma` | Semua log | `02_LITERATURE_MAP/PRISMA/PRISMA_2020_ID.docx`, `.png`, dan versi `EN` |
| 4 Unduh | 8, 9 | `download`, `manual` | Studi Y | `03_SOURCES/PDF/`, `BELUM_ADA_PDF.csv` |
| 5 Teks/OCR | 10 | `extract` | PDF | `04_EXTRACTION/TEXT_FOR_SIMILARITY/<ID>.txt` |
| 6 Cek manual | - | - | PDF | Dibaca dan dicocokkan sendiri oleh penulis |
| 7a Risiko bias | 11 | `rob` | Teks | `04_EXTRACTION/RISIKO_BIAS/TABEL_RISIKO_BIAS.docx`, `GAMBAR/` |
| 7b Ekstraksi | 12 | `extract-data` | Teks | `04_EXTRACTION/DATA_EKSTRAKSI/` |
| 8 Sintesis | 13 | `matriks` | 7a dan 7b | `05_OUTLINE/MATRIKS_SINTESIS.docx` |
| 8 Tabel F26b | 14, 15, 16 | `table-validate`, `table-build` | Hasil 7b | `09_DOCX/TABEL_F26B.docx` |
| 7 sampai 11 sekaligus | 17 | `otomasi` | Teks | Semua keluaran di atas dan naskah |
| 9 Tema dan draf | 18 | `naskah` | Hasil 7b | `09_NASKAH/TEMA.json`, `PEMBAHASAN_DRAFT.json` |
| 11 Ekspor | 19 | `ekspor-naskah` | Draf | `09_NASKAH/NASKAH_VANCOUVER*.docx` |
| 10 Sitasi | 20 | `citation-check` | Naskah terbaru | `07_AUDIT/SITASI_VANCOUVER_*.md` |
| 12 Arsip | 23 | `arsip` | Semua | `12_ARSIP/<waktu>/` |

Arti keputusan screening: **Y** dipakai, **R** menunggu tinjauan, **T** ditolak. Hanya Y yang diproses di tahap 4 dan seterusnya.

Setiap tahap menambah satu baris di `10_QA/LOG_PROSES.csv`: waktu, kegiatan, dan hasilnya.

## Screening (menu 6)

1. **Kriteria.** Istilah dibagi menjadi tiga kelompok: topik utama, intervensi atau konsep, dan konteks atau luaran. Di dalam kelompok cukup salah satu (ATAU). Antarkelompok wajib terpenuhi semua (DAN). Program menampilkan jumlah artikel yang lolos sebelum kriteria disimpan. Di sini juga dipilih bahasa, artikel review, tahun, dan perlakuan untuk artikel tanpa abstrak.
2. **Jalankan.** Aturan otomatis, pencarian abstrak yang kosong lewat DOI, lalu penilaian dengan AI online, AI lokal, atau manual. Selalu melanjutkan yang tersisa.
3. **Tinjau hasil.** Entri ragu, penilai kedua dan kappa, publikasi ganda, mengubah keputusan, PRISMA.
4. **Lanjutan.** Kalibrasi dan uji kecepatan AI lokal, serta perintah yang jarang dipakai.

Kalibrasi hanya diperlukan untuk AI lokal. Bila kriteria diganti, program menawarkan menilai ulang keputusan otomatis yang lama. Keputusan yang Anda ambil sendiri tidak berubah.

## PDF (menu 8 sampai 10)

- **Unduh PDF** mengunduh semua studi yang lolos, tanpa batas jumlah. Yang sudah punya PDF dilewati.
- **Unduh manual** membuka browser satu per satu atau sepuluh sekaligus. PDF di folder Unduhan dikenali dari DOI dan judul di halaman pertamanya. Program hanya bertanya bila ragu.
- **Cek folder lagi** memeriksa folder tanpa membuka browser. PDF juga bisa ditaruh di `03_SOURCES/TARUH_PDF_DI_SINI`.
- **Isi alasan** untuk PDF yang tidak bisa didapat: situs mati, berbayar, tidak tersedia. Alasannya masuk kotak "tidak diperoleh" di PRISMA.
- **Periksa pasangan PDF** mencari PDF yang isinya milik artikel lain.

## Risiko bias (menu 11)

Urutannya: pastikan teks ada, tentukan desain semua studi, baru dinilai. Desain yang tidak jelas ditentukan AI online sekaligus dan Anda setujui dalam satu tabel. Studi yang ditunda masuk "Desain belum pasti".

## Otomasi (menu 17)

Aman dihentikan kapan saja dan dijalankan ulang, karena yang sudah selesai dilewati. Pertanyaan diajukan di awal: alat risiko bias yang tidak cocok, tema yang sudah ada, dan cara kerja AI (`07_TIGA_CARA_KERJA_AI.md`). Setelah itu program hanya menunggu jawaban AI.

Lewat perintah: `otomasi --tahap rob|ekstraksi|naskah --cara satu|paket|folder`.

## Pilihan A, B, C, D

| Mode | Arti | Catatan |
|---|---|---|
| A | Program lokal | Hanya mencari kutipan berdasarkan kata kunci. Bukan penilaian. |
| B | AI lokal (Ollama) | Otomatis penuh, lambat di CPU |
| **C** | **AI online** | **Bawaan.** Tiga cara kerja, dipilih setelahnya |
| D | Manual | Selalu tersedia |
