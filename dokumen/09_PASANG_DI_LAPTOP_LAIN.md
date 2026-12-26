# Memakai Aurnal di laptop lain

## 1. Buat ZIP di komputer ini

Klik dua kali **`BUAT_ZIP.bat`** di folder Aurnal, atau pilih menu 26 (Buat ZIP). Hasilnya ada di folder `RILIS`.

| ZIP | Untuk | Isi |
|---|---|---|
| `Aurnal-1.0.0-lengkap.zip` | Laptop lain | Program, alat baca PDF, dan OCR Inggris dan Indonesia |
| `Aurnal-1.0.0-ringan.zip` | GitHub, atau dikirim lewat chat | Program saja |

Proyek, PDF, naskah, kunci API, email, dan log tidak pernah ikut. Bila program menemukan data pribadi di berkas sistem, ZIP tidak dibuat dan nama berkasnya disebutkan.

## 2. Pasang di laptop lain

1. Salin ZIP lengkap, misalnya dengan flashdisk.
2. Klik kanan ZIP, pilih **Extract All**, lalu pilih tujuan, misalnya `D:\`.
3. Buka folder `Aurnal`, lalu klik dua kali **`PASANG_AURNAL.bat`**.
4. Ikuti empat langkah: pustaka Python, folder proyek, ikon, pemeriksaan akhir.

Bila Python belum ada, pemasang menawarkan `winget`. Tanpa winget, layar menampilkan cara memasangnya dari python.org.

**Bila Windows menampilkan "Windows protected your PC":** klik **More info**, lalu **Run anyway**. Peringatan ini muncul karena berkas `.bat` berasal dari internet dan tidak ditandatangani. Lanjutkan hanya bila ZIP-nya Anda terima langsung dari orang yang Anda percaya.

## 3. Bawa sebuah proyek (bila perlu)

Tutup Aurnal di kedua laptop, lalu salin foldernya, misalnya `Jurnal Narrative Review - topik`, dari `Aurnal Proyek` di laptop lama ke `Aurnal Proyek` di laptop baru. Proyek itu langsung muncul di daftar.

Jangan mengerjakan proyek yang sama di dua laptop bersamaan. Tidak ada penggabungan otomatis.

## 4. Kunci dan email

Kunci Semantic Scholar dan email kontak tersimpan di Windows masing-masing laptop. Isi lagi lewat menu 4 (Kunci dan email) bila diperlukan.

## 5. Memperbarui Aurnal

1. Tutup Aurnal.
2. Ekstrak ZIP versi baru ke tempat yang sama, lalu pilih **Replace the files**.

Pengaturan di `config\lokal.json` dan semua proyek tidak tersentuh.
