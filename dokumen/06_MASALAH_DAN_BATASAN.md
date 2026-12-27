# Masalah dan batasan

## Belum diuji di Windows sungguhan

- **Penutupan tab VS Code.** Logikanya diuji dengan tiruan VS Code. Uji nyatanya ada di menu Cara kerja AI, sekitar 10 detik.
- **Ikon di Desktop dan pemasangan Python lewat winget.** Alur berkas `.bat` sudah dijalankan dengan Python Windows di atas Wine, tetapi PowerShell dan winget tidak tersedia di sana.
- **Menempel lampiran dengan Ctrl+V** pada cara paket. Bergantung pada browser dan situs AI-nya. Cadangannya: tombol B, lalu seret berkasnya.
- **Screening dan penentuan desain dengan AI online sungguhan.** Keduanya diuji dengan jawaban tiruan pada salinan data proyek.

## Batasan yang disadari

- **Deteksi desain memakai kata kunci**, bukan pemahaman. Dicoba pada 119 studi nyata: 103 mendapat usulan, 16 ditanyakan. Tetap baca daftar perubahannya sebelum menyetujui.
- **"Verified" berarti angkanya ada di teks PDF dan di kalimat yang dikutip**. Program tidak memahami arti kalimatnya, jadi tetap baca hasil utamanya.
- **Pengenalan PDF memerlukan lapisan teks.** Dicoba pada 85 PDF nyata: 79 dikenali tanpa bertanya, 2 ditanyakan, dan 3 pasangan yang salah ditemukan. PDF hasil pindai dikenali dari nama berkasnya atau ditanyakan.
- **Jumlah rekaman per basis data di PRISMA** dihitung dari log pencarian. Bila query yang sama dijalankan ulang, jumlah terbesarnya yang dipakai.
- Penilai kedua yang memakai AI yang sama dengan penilai pertama bukan penilai yang terpisah. Pakai AI lain atau orang.
- **Kutipan terjemahan tidak bisa diverifikasi.** Prompt meminta kutipan dalam bahasa asli artikel, tetapi AI kadang tetap menerjemahkannya.
- **Metadata Crossref kadang salah atau kurang.** Volume atau rentang halaman bisa tidak ada. Cocokkan dengan PDF.
- Cadangan OpenAlex untuk metadata hanya diuji dengan respons tiruan.
- Nama jurnal ditulis lengkap, bukan singkatan NLM.
- Nama yang di master tertulis terbalik (contoh `CHEN Xiaotao`) bisa salah bila Crossref tidak punya datanya.
- Singkatan yang tidak ditemukan di kamus maupun PDF dicatat di `05_OUTLINE/SINGKATAN.csv` untuk diisi.
- Pemeriksa gaya hanya memberi peringatan dan tidak meminta ulang draf.
- Pada cara folder, agen AI yang tidak bisa menunggu akan berhenti di antara putaran. Pengguna cukup menempel perintah "Lanjut" (tombol P).
- **Isian kuning di naskah** (identitas, penilai, registrasi, nama AI) tidak bisa ditebak program dan harus diisi penulis.
- **Pertanyaan QUIN adalah parafrase.** Cocokkan dengan Sheth dkk., J Prosthet Dent 2024 sebelum publikasi.
- Pemantauan folder Unduhan dan pembagian ke beberapa sesi AI belum diuji di Windows sungguhan.
- **Teks 21 pertanyaan RoB 2 belum dicocokkan dengan dokumen resmi.** Cocokkan sebelum memakainya untuk publikasi.
- SYRCLE disusun untuk hewan laboratorium. Untuk uji acak pada hewan peliharaan, tanyakan pilihan alatnya kepada pembimbing.
- Nama jurnal, istilah kata kunci, dan singkatan bawaan berpusat pada kedokteran gigi dan sel punca. Untuk bidang lain, tambahkan ke `config/synonyms.json` dan `config/abbreviations.json`.
- Alamat folder yang sangat panjang masih bisa bermasalah di Windows bila folder proyeknya sendiri sudah dalam. Letakkan folder proyek dekat dengan huruf drive-nya.

## Usulan berikutnya, berurutan

1. Coba screening dan penentuan desain dengan AI online sungguhan, lalu perbaiki yang muncul.
2. Draf Metode dan Hasil seleksi yang diisi dari `LOG_PROSES.csv` dan PRISMA, karena datanya sudah ada.
3. Formulir penilaian kepastian bukti (GRADE) untuk tinjauan sistematis.
