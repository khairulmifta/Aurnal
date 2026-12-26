<img src="ikon/aurnal.png" width="96" alt="Ikon Aurnal">

# Aurnal

Program Windows untuk menulis narrative review, dari pencarian literatur sampai naskah bersitasi Vancouver. Semua data tersimpan di komputer Anda.

Versi 1.0.0. Bahasa program dan dokumentasi: Indonesia.

## Yang dikerjakan Aurnal

1. **Mencari** di delapan basis data sekaligus dan menggabungkan duplikat.
2. **Menyaring** judul dan abstrak dengan aturan, AI lokal, atau manual.
3. **Mengunduh** PDF open access yang sah, lalu mengubahnya menjadi teks.
4. **Menilai** risiko bias dengan alat yang sesuai desain studi, misalnya RoB 2, SYRCLE, AMSTAR 2, atau SANRA.
5. **Mengekstrak** hasil penelitian ke tabel. Setiap angka dicek ke teks PDF.
6. **Menyusun** tema, draf pembahasan, dan naskah DOCX dengan daftar pustaka.

Langkah 4 sampai 6 bisa dikerjakan dengan AI online, AI lokal (Ollama), atau manual. Untuk AI online ada tiga cara: menempel satu per satu, mengirim paket berkas, atau memberi AI akses ke satu folder kerja.

## Memasang

1. Unduh ZIP Aurnal, klik kanan, lalu pilih **Extract All**.
2. Buka folder `Aurnal`, lalu klik dua kali **`PASANG_AURNAL.bat`**.
3. Ikuti empat langkah di layar. Tidak ada yang dipasang tanpa persetujuan Anda.

Bila Python belum ada, pemasang menawarkan untuk memasangnya. Panduan rinci ada di [`dokumen/09_PASANG_DI_LAPTOP_LAIN.md`](dokumen/09_PASANG_DI_LAPTOP_LAIN.md).

## Memakai

Klik dua kali ikon **Aurnal** di Desktop, atau `Aurnal.bat`. Halaman utama menampilkan tahapan proyek dan langkah berikutnya. Tekan Enter untuk menjalankannya.

Program dan data dipisah:

| Folder | Isi |
|---|---|
| `Aurnal` | Program ini |
| `Aurnal Proyek` | Data penelitian Anda, satu folder untuk setiap topik |

Lokasi folder proyek bisa diganti lewat menu 25 (Lokasi proyek).

## Menu

**Persiapan**

| Menu | Nama | Kegunaan |
|---|---|---|
| 1 | Proyek baru | Buat folder untuk satu topik review. |
| 2 | Ganti proyek | Pilih proyek yang dikerjakan di sesi ini. |
| 3 | Kata kunci | Susun kata kunci dan kombinasi query dari judul. |

**Pencarian dan screening**

| Menu | Nama | Kegunaan |
|---|---|---|
| 4 | Kunci dan email | Kunci Semantic Scholar dan email kontak. Boleh dilewati. |
| 5 | Cari literatur | Delapan basis data sekaligus, duplikat digabung otomatis. |
| 6 | Screening | Saring judul dan abstrak menjadi Y (dipakai), R (ditinjau), atau T (ditolak). |

**PDF sumber**

| Menu | Nama | Kegunaan |
|---|---|---|
| 7 | Unduh PDF | PDF open access yang sah untuk studi Y. |
| 8 | Browser manual | Untuk PDF yang butuh login atau CAPTCHA. Anda yang mengunduh, program yang merapikan. |
| 9 | Baca teks PDF | Ubah PDF menjadi teks, termasuk hasil pindai (OCR). |

**Analisis**

| Menu | Nama | Kegunaan |
|---|---|---|
| 10 | Otomasi | Kerjakan semua yang tersisa, dari risiko bias sampai naskah. Disarankan. |
| 11 | Risiko bias | Nilai mutu studi, lihat tabelnya, buat DOCX dan grafik. |
| 12 | Ekstraksi data | Salin hasil penelitian ke tabel F26b. Angka dicek ke PDF. |
| 13 | Matriks sintesis | Satu DOCX berisi semua hasil dan risiko bias. |
| 14 | Template tabel | Tabel F26b kosong untuk diisi sendiri di Excel. |
| 15 | Validasi tabel | Periksa kelengkapan dan format tabel F26b. |
| 16 | Bangun tabel DOCX | Tabel F26b siap publikasi. |

**Naskah**

| Menu | Nama | Kegunaan |
|---|---|---|
| 17 | Tema dan draf | Kerangka, tema, dan draf pembahasan, berurutan. |
| 18 | Ekspor naskah | Naskah DOCX dengan sitasi Vancouver dan daftar pustaka. |
| 19 | Cek sitasi | Periksa nomor, urutan, dan format sitasi naskah Anda. |
| 20 | Audit format | Periksa font, margin, tabel, dan heading naskah. |
| 21 | Cek kemiripan | Bandingkan dengan PDF dan naskah lama. Bukan pengganti Turnitin. |
| 22 | Arsip | Salin semua hasil akhir ke folder arsip. Tidak menghapus apa pun. |

**Bantuan AI**

| Menu | Nama | Kegunaan |
|---|---|---|
| 23 | Cara kerja AI | Pilih satu per satu, paket berkas, atau akses folder. Ada uji tab VS Code. |
| 24 | Paket konteks AI | Ringkasan proyek untuk dilanjutkan di percakapan AI lain. |

**Sistem Aurnal**

| Menu | Nama | Kegunaan |
|---|---|---|
| 25 | Lokasi proyek | Lihat atau ganti folder tempat semua proyek disimpan. |
| 26 | Buat ZIP | Salinan Aurnal untuk laptop lain atau GitHub. Proyek Anda tidak ikut. |
| 27 | Ikon Desktop | Buat atau perbaiki ikon Aurnal di Desktop. |
| 28 | Pasang pelengkap | Pasang pustaka yang belum ada. Selalu bertanya dulu. |
| 29 | Cek alat | Lihat fitur mana yang aktif di komputer ini. |
| 30 | Uji mandiri | Jalankan tes bawaan program. |

## Yang perlu diketahui

- Aurnal **tidak mengunggah apa pun ke layanan AI**. Bila memakai AI online, Anda sendiri yang mengirim bahannya. Yang dihubungi langsung oleh program adalah basis data literatur, situs PDF open access, dan layanan terjemahan istilah.
- CAPTCHA, login, dan paywall tidak dilewati.
- "Terverifikasi" berarti angkanya ada di teks PDF. Pasangan angka dan parameternya tetap harus Anda baca.
- Draf dari AI adalah bahan, bukan naskah jadi. Cek setiap klaim ke sumbernya dan ikuti aturan jurnal tentang pemakaian AI.
- Cek kemiripan hanya membandingkan dengan berkas di komputer Anda. Hasilnya tidak setara Turnitin.

Batasan lengkap: [`dokumen/06_MASALAH_DAN_BATASAN.md`](dokumen/06_MASALAH_DAN_BATASAN.md).

## Dokumentasi

Mulai dari [`dokumen/00_MULAI_DI_SINI.md`](dokumen/00_MULAI_DI_SINI.md). Lisensi pihak lain yang perlu diperhatikan ada di [`dokumen/11_SUMBER_DAN_LISENSI.md`](dokumen/11_SUMBER_DAN_LISENSI.md).
