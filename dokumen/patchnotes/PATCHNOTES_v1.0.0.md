# Aurnal 1.0.0

Rilis pertama dengan nama Aurnal. Sebelumnya program ini bernama Local Narrative Review Workbench v2. Versi ini sudah mencakup seluruh alur dari pencarian literatur sampai naskah DOCX, dengan tampilan, ikon, dan struktur folder yang baru.

## Fitur utama

### Alur kerja
- Pencarian literatur dari beberapa basis data, dengan deduplikasi otomatis.
- Screening judul dan abstrak berdasarkan kriteria, dengan keputusan Y, R, dan T.
- Unduhan PDF open access, serta unduh manual untuk situs yang harus dibuka di browser.
- Ekstraksi teks PDF, termasuk PDF hasil pindai melalui OCR.
- Penilaian risiko bias, ekstraksi data ke tabel F26b, matriks sintesis, dan tabel DOCX.
- Penulisan tema dan draf pembahasan, ekspor naskah, pemeriksaan sitasi, dan arsip.
- Otomasi yang mengerjakan seluruh tahap sekaligus dan bisa dilanjutkan bila dihentikan.

### Kerja dengan AI
- Tiga cara kerja: paket berkas, akses folder, dan satu per satu.
- Jawaban AI disalin melalui berkas PROMPT dan JAWABAN di VS Code, bukan lewat clipboard.
- Jawaban yang tidak lengkap atau tidak sesuai format ditolak dan diminta ulang.

### Sistem
- Sistem dan proyek dipisah ke dua folder. Lokasi proyek bisa diganti dari menu.
- Pemasang untuk komputer lain, pembuat ZIP sekali klik, dan persiapan untuk GitHub.
- Template Word dibuat ulang tanpa teks naskah. Pemeriksa format memakai berkas patokan.
- Pengaturan pribadi dipisah dari pengaturan bawaan, sehingga tidak tertimpa saat pembaruan.
- PDF hasil unduhan tetap ditemukan setelah folder proyek dipindah.

## Perbaikan selama pengujian

- Penilaian AMSTAR 2 dan QUADAS-2 sering dipakai untuk studi yang salah. Deteksi desain studi diperbaiki.
- Tabel ekstraksi memakai kosakata yang tidak dikenal validator, sehingga menu tabel F26b gagal.
- Warna AMSTAR 2 terbalik.
- Status selesai pada RoB 2 dihitung dari jumlah jawaban, bukan dari daftar pertanyaan.
- Draf naskah menimpa berkas lama, dan draf satu tema bisa hilang saat tema lain ditulis.
- Ekspor naskah menimpa versi sebelumnya. Sekarang setiap ekspor membuat berkas baru.
- Margin naskah dan orientasi halaman tidak sesuai naskah acuan.
- "et al." diperlakukan sebagai nama penulis dalam daftar pustaka.

## Diketahui

- Tabel F26b dan naskah belum mengikuti format jurnal acuan sepenuhnya. Ini diperbaiki di versi 1.1.0 dan 1.2.0.
- Tinjauan ditandai sebagai narrative review, belum bisa memilih jenis lain.

## Cara upgrade

Tidak ada upgrade dari versi sebelum 1.0.0. Pengguna lama bisa memindahkan proyeknya ke folder baru.
