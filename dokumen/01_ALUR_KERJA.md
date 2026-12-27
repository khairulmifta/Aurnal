# Alur kerja

Nomor menu di bawah adalah nomor yang tampil di layar. Nomor itu dihitung otomatis dari urutan `GRUP_MENU` di `aurnal.py`, jadi berubah bila menu ditambah atau dipindah. Nama perintah tidak berubah.

| Tahap | Menu | Perintah | Masukan | Keluaran utama |
|---|---|---|---|---|
| Persiapan | 1, 3, 4 | `new-project`, `duplikat-proyek`, `jenis-review` | Judul dan jenis tinjauan | Folder proyek, atau salinannya sebagai versi 2 |
| Alat | 37, 36 | `diagnose`, `pasang` | - | Laporan pustaka yang belum ada |
| Kata kunci | 5 | `keywords` | Judul, konsep wajib | `02_LITERATURE_MAP/KEYWORDS_AND_QUERY_PLAN.md` |
| Pencarian | 7 | `search` | Kata kunci | `02_LITERATURE_MAP/CANDIDATES_MASTER.csv` |
| Screening | 8 | `screen` | Hasil pencarian | `SCREENING_LOG.jsonl` (Y, R, T) |
| Persempit | 9 | `persempit` | Studi Y | Susunan studi baru, bisa dikembalikan |
| PRISMA | 10 | `prisma` | Semua log | `02_LITERATURE_MAP/PRISMA/`, DOCX dan PNG |
| PDF | 11, 12, 13 | `download`, `manual`, `cek-pasangan` | Studi Y | `03_SOURCES/PDF/` |
| Teks dan OCR | 14 | `extract` | PDF | `04_EXTRACTION/TEXT_FOR_SIMILARITY/` |
| Ekstraksi | 15, 17, 18 | `extract-data`, `table-validate`, `table-build` | Teks | `04_EXTRACTION/DATA_EKSTRAKSI/`, satu tabel per desain studi |
| Risiko bias | 19 | `rob` | Teks | `04_EXTRACTION/RISIKO_BIAS/` |
| Sintesis | 20 | `matriks` | Ekstraksi dan risiko bias | `05_OUTLINE/MATRIKS_SINTESIS.docx` |
| Tema dan draf | 23 | `naskah` | Ekstraksi | `09_NASKAH/` |
| Naskah lengkap | 24, 25 | `identitas`, `ekspor-naskah` | Draf dan identitas | `09_NASKAH/NASKAH_VANCOUVER*.docx` |
| Sekaligus | 21, 22 | `otomasi`, `lanjut` | Studi Y | Semua yang belum ada, sampai naskah |
| Pemeriksaan | 26, 27, 28 | `citation-check`, `audit-docx`, `similarity` | Naskah terbaru | `07_AUDIT/` |
| Versi dan arsip | 29, 30 | `banding`, `arsip` | Semua | `12_ARSIP/<waktu>/` |

Arti keputusan screening: **Y** dipakai, **R** menunggu tinjauan, **T** ditolak. Hanya Y yang diproses di tahap 4 dan seterusnya.

Setiap tahap menambah satu baris di `10_QA/LOG_PROSES.csv`: waktu, kegiatan, dan hasilnya.

## Screening (menu 8)

1. **Kriteria.** Istilah dibagi menjadi tiga kelompok: topik utama, intervensi atau konsep, dan konteks atau luaran. Di dalam kelompok cukup salah satu (ATAU). Antarkelompok wajib terpenuhi semua (DAN). Program menampilkan jumlah artikel yang lolos sebelum kriteria disimpan. Di sini juga dipilih bahasa, artikel review, tahun, dan perlakuan untuk artikel tanpa abstrak.
2. **Jalankan.** Aturan otomatis, pencarian abstrak yang kosong lewat DOI, lalu penilaian dengan AI online, AI lokal, atau manual. Selalu melanjutkan yang tersisa.
3. **Tinjau hasil.** Entri ragu, penilai kedua dan kappa, publikasi ganda, mengubah keputusan, PRISMA.
4. **Lanjutan.** Kalibrasi dan uji kecepatan AI lokal, serta perintah yang jarang dipakai.

Kalibrasi hanya diperlukan untuk AI lokal. Bila kriteria diganti, program menawarkan menilai ulang keputusan otomatis yang lama. Keputusan yang Anda ambil sendiri tidak berubah.

## Mempersempit proyek yang sudah selesai

1. **Duplikat proyek** (menu 3). Versi asal tidak berubah.
2. **Persempit studi** (menu 9). Tulis istilah, misalnya `gambir AND (oral OR dental)`, atau pilih desain, tahun, dan jurnal. Daftar yang tetap dan yang keluar ditampilkan dulu. Isi alasannya, karena masuk ke bab Metode.
3. **Lanjutkan otomatis** (menu 22). PDF, ekstraksi, dan risiko bias yang sudah ada dipakai lagi. Hanya yang kurang yang dikerjakan.

Untuk menambah kata kunci, buka menu 5, lalu jalankan Cari literatur. Hanya kueri baru yang dicari.

## PDF (menu 11 sampai 14)

- **Unduh PDF** mengunduh semua studi yang lolos, tanpa batas jumlah. Yang sudah punya PDF dilewati.
- **Unduh manual** membuka browser satu per satu atau sepuluh sekaligus. PDF di folder Unduhan dikenali dari DOI dan judul di halaman pertamanya. Program hanya bertanya bila ragu.
- **Cek folder lagi** memeriksa folder tanpa membuka browser. PDF juga bisa ditaruh di `03_SOURCES/TARUH_PDF_DI_SINI`.
- **Isi alasan** untuk PDF yang tidak bisa didapat: situs mati, berbayar, tidak tersedia. Alasannya masuk kotak "tidak diperoleh" di PRISMA.
- **Periksa pasangan PDF** mencari PDF yang isinya milik artikel lain.

## Risiko bias (menu 19)

Urutannya: pastikan teks ada, tentukan desain semua studi, baru dinilai. Desain yang tidak jelas ditentukan AI online sekaligus dan Anda setujui dalam satu tabel. Studi yang ditunda masuk "Desain belum pasti".

## Otomasi (menu 21 dan 22)

Aman dihentikan kapan saja dan dijalankan ulang, karena yang sudah selesai dilewati. Pertanyaan diajukan di awal: alat risiko bias yang tidak cocok, tema yang sudah ada, dan cara kerja AI (`07_TIGA_CARA_KERJA_AI.md`). Setelah itu program hanya menunggu jawaban AI.

Lewat perintah: `otomasi --tahap rob|ekstraksi|naskah --cara satu|paket|folder`.

## Pilihan A, B, C, D

| Mode | Arti | Catatan |
|---|---|---|
| A | Program lokal | Hanya mencari kutipan berdasarkan kata kunci. Bukan penilaian. |
| B | AI lokal (Ollama) | Otomatis penuh, lambat di CPU |
| **C** | **AI online** | **Bawaan.** Tiga cara kerja, dipilih setelahnya |
| D | Manual | Selalu tersedia |
