# Masalah dan batasan

## Belum diuji di Windows sungguhan

- **Penutupan tab VS Code.** Logikanya diuji dengan tiruan VS Code. Uji nyatanya ada di menu 23 (Cara kerja AI), sekitar 10 detik.
- **Ikon di Desktop dan pemasangan Python lewat winget.** Alur berkas `.bat` sudah dijalankan dengan Python Windows di atas Wine, tetapi PowerShell dan winget tidak tersedia di sana.
- **Menempel lampiran dengan Ctrl+V** pada cara paket. Bergantung pada browser dan situs AI-nya. Cadangannya: tombol B, lalu seret berkasnya.
- **Cara paket dan folder dengan AI sungguhan.** Keduanya diuji penuh dengan AI tiruan pada salinan data proyek.

## Batasan yang disadari

- **Deteksi desain memakai kata kunci**, bukan pemahaman. Dicoba pada 23 studi nyata: 22 mendapat usulan yang masuk akal menurut judul dan abstrak, 1 ditanyakan. Tetap baca daftar perubahannya sebelum menyetujui.
- **"Verified" berarti angkanya ada di teks PDF**, bukan berarti dipasangkan dengan parameter yang benar.
- **Kutipan terjemahan tidak bisa diverifikasi.** Prompt meminta kutipan dalam bahasa asli artikel, tetapi AI kadang tetap menerjemahkannya.
- **Metadata Crossref kadang salah atau kurang.** Volume atau rentang halaman bisa tidak ada. Cocokkan dengan PDF.
- Cadangan OpenAlex untuk metadata hanya diuji dengan respons tiruan.
- Nama jurnal ditulis lengkap, bukan singkatan NLM.
- Nama yang di master tertulis terbalik (contoh `CHEN Xiaotao`) bisa salah bila Crossref tidak punya datanya.
- Singkatan yang belum ada di `config/abbreviations.json` (ACL, BDNF, GFAP, dan lainnya) masih tampil sebagai `[LENGKAPI ...]` di legenda tabel F26b.
- Pemeriksa gaya hanya memberi peringatan dan tidak meminta ulang draf.
- Pada cara folder, agen AI yang tidak bisa menunggu akan berhenti di antara putaran. Pengguna cukup menempel perintah "Lanjut" (tombol P).
- Ekspor hanya berisi Pembahasan dan Daftar Pustaka. Pendahuluan, Metode, dan Kesimpulan ditulis penulis.
- Rincian PRISMA per basis data dan gambar PRISMA belum dibuat.
- **Teks 21 pertanyaan RoB 2 belum dicocokkan dengan dokumen resmi.** Cocokkan sebelum memakainya untuk publikasi.
- SYRCLE disusun untuk hewan laboratorium. Untuk uji acak pada hewan peliharaan, tanyakan pilihan alatnya kepada pembimbing.
- Nama jurnal, istilah kata kunci, dan singkatan bawaan berpusat pada kedokteran gigi dan sel punca. Untuk bidang lain, tambahkan ke `config/synonyms.json` dan `config/abbreviations.json`.
- Alamat folder yang sangat panjang (lebih dari 260 karakter) bisa bermasalah di Windows. Letakkan folder proyek tidak terlalu dalam.

## Usulan berikutnya, berurutan

1. Coba cara folder dan paket dengan AI sungguhan, lalu perbaiki yang muncul.
2. Tinjauan entri R dengan mesin `jalur_ai.py` yang sama.
3. Draf Metode yang diisi dari log pencarian dan screening, karena datanya sudah ada.
4. Gambar PRISMA.
