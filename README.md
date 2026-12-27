<div align="center">

<img src="ikon/aurnal.png" width="120" alt="Ikon Aurnal">

# Aurnal

**Dari pencarian literatur sampai naskah review bersitasi Vancouver: tinjauan sistematis, cakupan (scoping), atau naratif.**

![Versi](https://img.shields.io/badge/versi-1.2.0-0f766e)
![Platform](https://img.shields.io/badge/platform-Windows-0f766e)
![Bahasa](https://img.shields.io/badge/bahasa-Indonesia-0f766e)
![Data](https://img.shields.io/badge/data-tersimpan%20di%20komputer%20Anda-0f766e)

[Memasang](#memasang) · [Alur kerja](#alur-kerja) · [Menu](#menu) · [Yang perlu diketahui](#yang-perlu-diketahui) · [Dokumentasi](#dokumentasi)

</div>

---

Aurnal membantu Anda mengerjakan tinjauan literatur dari awal sampai naskah siap diajukan. Semua data disimpan di komputer Anda. Program tidak mengunggah apa pun ke layanan AI.

## Alur kerja

```mermaid
flowchart LR
    A[Cari literatur<br/>8 basis data] --> B[Screening<br/>Y / R / T]
    B --> P[Diagram<br/>PRISMA 2020]
    B --> C[Unduh PDF<br/>open access]
    C --> D[Teks dan OCR]
    D --> E[Ekstraksi<br/>tabel per desain studi]
    E --> F[Risiko bias<br/>RoB 2, SYRCLE, QUIN, AMSTAR 2, SANRA]
    F --> G[Tema dan draf]
    G --> H[Naskah DOCX<br/>Vancouver]
```

- **Mencari** di delapan basis data sekaligus, lalu menggabungkan duplikat.
- **Menyaring** judul dan abstrak dengan aturan, AI online untuk semua artikel sekaligus, AI lokal (Ollama), atau manual. Penilai kedua dan Cohen's kappa tersedia untuk tinjauan sistematis.
- **Mencatat** setiap tahap, lalu membuat diagram PRISMA 2020 (DOCX, PNG, SVG) dari catatan itu.
- **Mengunduh** PDF open access yang sah. PDF yang Anda ambil sendiri dikenali dari isinya, bukan dari nama berkasnya.
- **Menilai** risiko bias dengan alat yang sesuai desain studi, lengkap dengan tabel dan gambar lampu lalu lintas.
- **Mengekstrak** hasil penelitian ke tabel. Setiap angka dicek ke teks PDF.
- **Menyusun** naskah DOCX lengkap: sampul, abstrak dua bahasa, pendahuluan, metode, hasil, pembahasan, kesimpulan, daftar pustaka, dan lampiran.
- **Mengubah** proyek yang sudah selesai: duplikat ke versi 2, persempit studi, atau ganti sebagian kata kunci, lalu lanjutkan otomatis.

Screening, analisis, dan naskah bisa dikerjakan dengan **AI online**, **AI lokal (Ollama)**, atau **manual**. Untuk AI online ada tiga cara: tempel satu per satu, kirim paket berkas, atau beri AI akses ke satu folder kerja.

## Memasang

1. Unduh ZIP Aurnal, klik kanan, lalu pilih **Extract All**.
2. Buka folder `Aurnal`, lalu klik dua kali **`PASANG_AURNAL.bat`**.
3. Ikuti empat langkah di layar. Tidak ada yang dipasang tanpa persetujuan Anda.

Bila Python belum ada, pemasang menawarkan untuk memasangnya. Panduan rinci: [`dokumen/09_PASANG_DI_LAPTOP_LAIN.md`](dokumen/09_PASANG_DI_LAPTOP_LAIN.md).

> **Windows menampilkan "Windows protected your PC"?** Klik **More info**, lalu **Run anyway**. Ini muncul karena file belum berpenanda digital, bukan karena ada yang berbahaya.

## Memakai

Klik dua kali ikon **Aurnal** di Desktop, atau `Aurnal.bat`. Halaman utama menampilkan tahapan proyek dan langkah berikutnya. Tekan Enter untuk menjalankannya.

Program dan data dipisah:

| Folder | Isi |
|---|---|
| `Aurnal` | Program ini |
| `Aurnal Proyek` | Data penelitian Anda, satu folder untuk setiap topik |

Lokasi folder proyek bisa diganti lewat menu 33.

## Menu

<details>
<summary><b>Persiapan, pencarian, dan PDF</b></summary>

| Menu | Nama | Kegunaan |
|---|---|---|
| 1 | Proyek baru | Buat folder untuk satu topik review: sistematis, cakupan, atau naratif. |
| 2 | Ganti proyek | Pilih proyek yang dikerjakan di sesi ini. |
| 3 | Duplikat proyek | Salin menjadi versi 2, lalu ubah kata kunci atau studinya. Versi asal tidak berubah. |
| 4 | Jenis review | Sistematis, cakupan, atau naratif. Ada saran sesuai isi proyek. |
| 5 | Kata kunci | Susun dari judul, atau ubah sebagian istilah tanpa mengulang pencarian lama. |
| 6 | Kunci dan email | Kunci Semantic Scholar dan email kontak. Boleh dilewati. |
| 7 | Cari literatur | Delapan basis data sekaligus, duplikat digabung otomatis. |
| 8 | Screening | Saring judul dan abstrak: lolos, ragu, atau ditolak. AI online bisa menilai semuanya sekaligus. |
| 9 | Persempit studi | Ambil sebagian studi yang sudah lolos: topik, desain, tahun, atau jurnal. Bisa dikembalikan. |
| 10 | Diagram PRISMA | PRISMA 2020 dalam DOCX dan PNG, dihitung otomatis dari log. Bahasa Indonesia dan Inggris. |
| 11 | Unduh PDF | PDF open access untuk semua studi yang lolos. Bisa dilanjutkan kapan saja. |
| 12 | Unduh manual | Untuk PDF yang harus dibuka di browser. Anda yang mengunduh, program mengenali isinya. Ada daftar yang belum ada. |
| 13 | Cek PDF tertukar | Cocokkan setiap PDF dengan judul studinya, lalu perbaiki yang tertukar. |
| 14 | Baca teks PDF | Ubah PDF menjadi teks, termasuk hasil pindai (OCR). Yang sudah dibaca dilewati. |

</details>

<details>
<summary><b>Analisis, naskah, dan bantuan AI</b></summary>

| Menu | Nama | Kegunaan |
|---|---|---|
| 15 | Ekstraksi data | Salin hasil penelitian ke tabel F26b. Angka dicek ke PDF. |
| 16 | Template tabel | Tabel F26b kosong untuk diisi sendiri di Excel. |
| 17 | Validasi tabel | Periksa kelengkapan dan format tabel F26b. |
| 18 | Bangun tabel DOCX | Tabel F26b siap publikasi. |
| 19 | Risiko bias | Nilai mutu studi. Tabel lampu lalu lintas dan gambarnya langsung jadi. |
| 20 | Matriks sintesis | Satu DOCX berisi semua hasil dan risiko bias. |
| 21 | Otomasi | Kerjakan semua yang tersisa sekaligus, dari risiko bias sampai naskah. |
| 22 | Lanjutkan otomatis | Setelah studi berubah: kerjakan yang kurang saja, dari PDF sampai naskah DOCX. |
| 23 | Tema dan draf | Kerangka, tema, dan draf pembahasan, berurutan. |
| 24 | Identitas sampul | Judul, penulis, NIM, pembimbing, lembaga, registrasi, dan penilai. |
| 25 | Ekspor naskah | Naskah lengkap dari sampul sampai lampiran, mengikuti jurnal acuan. |
| 26 | Cek dan perbaiki sitasi | Periksa nomor dan daftar pustaka, lalu lengkapi otomatis ke berkas baru. |
| 27 | Audit format | Periksa kelengkapan bagian, font, margin, tabel, dan heading naskah. |
| 28 | Cek kemiripan | Bandingkan dengan PDF dan naskah lama. Bukan pengganti Turnitin. |
| 29 | Bandingkan versi | Studi yang masuk dan keluar dibandingkan proyek asalnya. |
| 30 | Arsip | Salin semua hasil akhir ke folder arsip. Tidak menghapus apa pun. |
| 31 | Cara kerja AI | Pilih satu per satu, paket berkas, atau akses folder. Ada uji tab VS Code. |
| 32 | Paket konteks AI | Ringkasan proyek untuk dilanjutkan di percakapan AI lain. |

</details>

<details>
<summary><b>Sistem Aurnal</b></summary>

| Menu | Nama | Kegunaan |
|---|---|---|
| 33 | Lokasi proyek | Lihat atau ganti folder tempat semua proyek disimpan. |
| 34 | Buat ZIP | Salinan Aurnal untuk laptop lain atau GitHub. Proyek Anda tidak ikut. |
| 35 | Ikon Desktop | Buat atau perbaiki ikon Aurnal di Desktop. |
| 36 | Pasang pelengkap | Pasang pustaka yang belum ada. Selalu bertanya dulu. |
| 37 | Cek alat | Lihat fitur mana yang aktif di komputer ini. |
| 38 | Uji mandiri | Jalankan tes bawaan program. |

</details>

## Yang perlu diketahui

- Aurnal **tidak mengunggah apa pun ke layanan AI**. Bila memakai AI online, Anda sendiri yang mengirim bahannya. Program hanya menghubungi basis data literatur, situs PDF open access, dan layanan terjemahan istilah.
- CAPTCHA, login, dan paywall **tidak dilewati**.
- "Terverifikasi" berarti angkanya ada di teks PDF dan di kalimat yang dikutip untuk hasil itu. Artinya tetap harus Anda baca.
- Keputusan screening dari AI adalah usulan. Untuk tinjauan sistematis, pakai dua penilai dan putuskan sendiri perbedaannya.
- Draf dari AI adalah bahan, bukan naskah jadi. Cek setiap klaim ke sumbernya dan ikuti aturan jurnal tentang pemakaian AI.
- Cek kemiripan hanya membandingkan dengan berkas di komputer Anda. Hasilnya **tidak setara Turnitin**.

Batasan lengkap: [`dokumen/06_MASALAH_DAN_BATASAN.md`](dokumen/06_MASALAH_DAN_BATASAN.md).

## Dokumentasi

Mulai dari [`dokumen/00_MULAI_DI_SINI.md`](dokumen/00_MULAI_DI_SINI.md).

Lisensi pihak lain yang perlu diperhatikan ada di [`dokumen/11_SUMBER_DAN_LISENSI.md`](dokumen/11_SUMBER_DAN_LISENSI.md).
