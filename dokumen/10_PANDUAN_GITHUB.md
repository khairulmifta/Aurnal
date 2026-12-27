# Mengunggah Aurnal ke GitHub

Panduan ini memakai **GitHub Desktop**, jadi tidak perlu mengetik perintah. GitHub menyimpan kode beserta riwayat perubahannya. Orang lain bisa mengunduhnya, dan Anda bisa kembali ke versi lama.

## Yang terunggah dan yang tidak

Berkas `.gitignore` sudah disiapkan sebagai daftar izin. Hanya program, template, tes, dokumen, dan ikon yang ikut.

| Tidak ikut | Alasan |
|---|---|
| `Aurnal Proyek` | Berada di folder lain dan berisi data penelitian |
| `config\lokal.json`, `logs` | Pengaturan dan catatan komputer Anda |
| `tools` | Terlalu besar, dan milik pihak lain |
| `RILIS` | ZIP diunggah lewat Releases, lihat bagian 4 |

## 1. Siapkan (sekali saja)

1. Buat akun di https://github.com bila belum punya.
2. Unduh GitHub Desktop dari https://desktop.github.com, pasang, lalu masuk dengan akun itu.

## 2. Unggah pertama kali

1. Di GitHub Desktop, buka **File**, lalu **Add local repository**.
2. Klik **Choose...**, pilih folder `Aurnal` (folder sistem, bukan folder proyek).
3. Muncul pesan bahwa folder itu belum menjadi repositori Git. Klik tautan **create a repository** di pesan itu.
4. Isi formulirnya seperti ini:

   | Kolom | Isi |
   |---|---|
   | Name | `Aurnal` |
   | Description | Boleh dikosongkan |
   | Local path | Folder yang memuat `Aurnal`, misalnya `D:\Bisnis` |
   | Initialize this repository with a README | **Jangan dicentang.** README yang sudah ada bisa tertimpa |
   | Git ignore | **None.** Berkasnya sudah ada |
   | License | **None** untuk sekarang, lihat bagian 5 |

5. Klik **Create repository**. Semua berkas yang diizinkan langsung dicatat sebagai "Initial commit".
6. **Periksa sebelum mengunggah.** Buka tab **History**, klik "Initial commit", lalu lihat daftar berkasnya. Seharusnya tidak ada PDF, naskah, `lokal.json`, atau folder `logs`, `tools`, dan `RILIS`.
7. Klik **Publish repository**. Biarkan **Keep this code private** tercentang, lalu klik **Publish repository**.

Selesai. Repositorinya bisa dibuka lewat menu **Repository**, lalu **View on GitHub**.

## 3. Mengunggah perubahan

1. Buka GitHub Desktop. Tab **Changes** menampilkan berkas yang berubah.
2. Tulis ringkasan singkat di kolom **Summary**, misalnya "Perbaiki tabel ekstraksi".
3. Klik **Commit to main**, lalu **Push origin**.

## 4. Menyediakan ZIP untuk diunduh (Releases)

1. Buat ZIP dengan `BUAT_ZIP.bat`.
2. Di halaman repositori, klik **Releases** di sebelah kanan, lalu **Draft a new release**.
3. Di **Choose a tag**, ketik `v1.2.0`, lalu klik **Create new tag**.
4. Isi judul, misalnya "Aurnal 1.2.0".
5. Seret `Aurnal-1.2.0-ringan.zip` ke kotak lampiran, lalu klik **Publish release**.

**Supaya versi lama tetap terlihat:** ulangi langkah 2 sampai 5 untuk tag `v1.0.0` dan `v1.1.0`, masing-masing dengan ZIP ringan versinya. Halaman utama repositori selalu menampilkan versi terbaru; versi lama ada di Releases dan Tags.

Pakai ZIP **ringan** untuk Releases. ZIP lengkap memuat Ghostscript dan Poppler yang punya syarat lisensi sendiri bila dibagikan ke umum. Lihat `11_SUMBER_DAN_LISENSI.md`.

## 5. Privat atau publik?

**Mulai dari privat.** Hanya Anda dan orang yang Anda undang yang bisa melihatnya. Mengundang orang: **Settings**, lalu **Collaborators**.

Sebelum mengubahnya menjadi publik:

1. Baca `11_SUMBER_DAN_LISENSI.md`. Teks pertanyaan RoB 2 dan alat lain adalah milik pembuatnya.
2. Putuskan lisensi untuk kode Anda. Tanpa lisensi, orang lain boleh melihat tetapi tidak boleh memakai ulang kodenya. Perbandingan pilihan: https://choosealicense.com
3. Ingat bahwa riwayat ikut terlihat. Berkas yang pernah terunggah lalu dihapus tetap bisa dibaca di riwayat.

Mengubahnya: **Settings**, bagian **Danger Zone**, lalu **Change visibility**.

## Bila ada masalah

| Gejala | Tindakan |
|---|---|
| Berkas pribadi terlihat di **Changes** | Jangan commit. Hapus centangnya, lalu tambahkan berkas itu ke `.gitignore` |
| Kunci API terlanjur terunggah | Cabut dan ganti kuncinya di situs penyedia. Menghapus berkasnya saja tidak cukup |
| "File is too large" | GitHub menolak berkas di atas 100 MB. Pastikan `tools` dan `RILIS` tidak ikut |

Sumber: GitHub Docs, bagian GitHub Desktop, About large files, Managing releases, dan Setting repository visibility. Dibaca Desember 2026; nama tombol bisa berubah.
