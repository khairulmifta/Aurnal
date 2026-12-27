# Aurnal 1.2.0

Versi ini membuat Aurnal bisa menghasilkan naskah lengkap dari sampul sampai lampiran, dan memungkinkan proyek yang sudah berjalan diubah tanpa mengulang dari awal. Hasil versi sebelumnya tidak dihapus.

## Yang baru

### Naskah
- Ekspor naskah menghasilkan semua bagian: sampul, halaman judul, abstrak dua bahasa, pendahuluan, metode, hasil, pembahasan, kesimpulan, daftar pustaka, dan lampiran.
- Format mengikuti jurnal acuan Skeleton: A4, margin, Times New Roman 12, spasi 1,5, sitasi superskrip, dan nomor halaman tanpa tampil di sampul.
- Tinjauan sistematis mendapat bab Hasil, diagram PRISMA 2020, tabel risiko bias berwarna, dan lampiran 1 sampai 5.
- Formulir identitas (judul, penulis, NIM, pembimbing, lembaga, registrasi, penilai) dan logo sampul.
- Abstrak, pendahuluan, dan kesimpulan ditulis paling akhir, lalu dicek ulang bila data berubah.
- Pilihan jenis review: sistematis, scoping, atau naratif. Program memberi saran sesuai isi proyek. Label sampul mengikuti pilihan ini.

### Mengubah proyek yang sudah jalan
- **Duplikat proyek**: menyalin proyek menjadi versi 2. Proyek asal tidak berubah.
- **Persempit studi**: menyaring studi yang sudah lolos berdasarkan topik wajib, desain, tahun, bahasa, jurnal, atau data hasil. Jumlah ditampilkan sebelum disimpan. Studi yang keluar bisa dikembalikan.
- **Ubah kata kunci tanpa mulai ulang**: kata kunci bisa ditambah atau diubah sebagian. Hanya kueri baru yang dicari.
- **Lanjutkan otomatis**: setelah studi berubah, hanya tahap yang terdampak yang dikerjakan ulang, sampai naskah DOCX.
- **Banding versi**: membandingkan studi yang masuk dan keluar antara dua versi.

### PDF dan unduhan
- PDF yang tertukar dicocokkan dengan isinya. Pemeriksaan ini dijalankan sebelum teks dibaca, sebelum ekstraksi, dan sebelum ekspor.
- Menu **Cek PDF tertukar** memperbaiki pasangan yang salah. Berkas lama dipindah ke arsip, tidak dihapus.
- Unduh manual bisa kembali, menunda, atau menerima berkas yang diseret ke jendela.
- Alasan setiap PDF yang ditolak selalu ditampilkan.

### Tabel dan data
- Ekstraksi memakai tabel terpisah per desain studi, dengan kategori desain yang dibakukan.
- Nilai p yang berupa notasi ilmiah atau nilai dalam kurung dikenali dan diperiksa saat jawaban AI masuk.
- Sel tabel bisa diperbaiki lewat menu, dan suntingannya tidak hilang saat CSV dibuat ulang.
- Studi tanpa data ditampilkan sebagai "tanpa data" beserta alasannya.

### Risiko bias
- Studi in vitro memakai QUIN sebagai bawaan. Daftar mutu lama tetap tersedia.
- Tabel risiko bias berwarna dibuat otomatis.

### Singkatan dan rujukan
- Singkatan dipilah dulu: singkatan asli dicari di PDF studinya, kode kelompok dijelaskan, rumus kimia dan merek dilewati.
- Kamus singkatan diperluas sekitar 100 entri.
- Rujukan yang belum lengkap (`[LENGKAPI]`) dicoba dilengkapi otomatis dari Crossref, OpenAlex, PubMed, DOAJ, dan halaman jurnal.
- **Cek dan perbaiki sitasi** membuat berkas baru yang sudah diperbaiki, tanpa menimpa naskah lama.

### Kerja AI
- Satu perintah untuk semua tugas, bisa dibagi ke 2 sampai 9 sesi AI secara otomatis.
- Gambar tabel dan grafik penting ikut dikirim ke AI.

### Sistem
- Menu dan perintah baru: `duplikat-proyek`, `persempit`, `jenis-review`, `identitas`, `banding`, `cek-pasangan`, `lanjut`.
- Menu dikelompokkan lebih jelas.
- Kebijakan `.gitignore` diperbarui: `identitas.json` dan `logo_sampul.*` tidak ikut diunggah.

## Perubahan yang bisa mengubah hasil lama

- Tahap risiko bias, ekstraksi, tabel, dan naskah hanya membaca studi yang masih aktif. Studi yang dikeluarkan tidak lagi masuk tabel atau naskah.
- Nomor menu berubah. Nama perintah tidak berubah.
- Naskah lama tidak ditimpa. Hasil baru dibuat sebagai berkas baru.

## Diketahui belum lengkap

- Belum diuji di Python Windows: pemantauan folder Unduhan dan pembagian ke beberapa sesi AI.
- Belum diuji lewat internet: pelengkapan rujukan otomatis.
- Pertanyaan QUIN adalah parafrase. Cocokkan dengan artikel aslinya (Sheth dkk., J Prosthet Dent 2024;131(6):1038-1042) sebelum publikasi.
- Isian kuning di naskah (identitas, penilai, nomor registrasi, nama AI) harus diisi penulis.

## Pengujian

| Uji | Hasil |
|---|---|
| `pytest tests` | 184 lulus |
| `run_tests.py` | 23 lulus |
| Salinan proyek nyata (119 studi lolos) | 3 pasangan PDF salah diperbaiki; persempit menghasilkan 32 studi; naskah jadi tanpa galat sitasi |

## Cara upgrade

1. Tutup Aurnal.
2. Ganti isi folder program dengan versi 1.2.0. Jangan timpa `config\lokal.json`, `config\terjemahan_cache.json`, `config\identitas.json`, dan `config\logo_sampul.*`.
3. Folder proyek tidak perlu dipindah.
