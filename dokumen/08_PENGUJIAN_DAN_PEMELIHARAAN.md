# Pengujian dan pemeliharaan

## Menjalankan tes

```
py -m pytest -q tests          (perlu paket pytest)
py tests\run_tests.py
```

`run_tests.py` juga tersedia di menu Uji mandiri dan tidak memerlukan pytest. Jalankan dari dalam folder sistem.

### Hasil terakhir: Aurnal 1.1.0, 26 Desember 2026

| Uji | Lingkungan | Hasil |
|---|---|---|
| `pytest tests` | Shell Linux di PC pengguna, Python 3.10 dengan PyMuPDF | 162 lulus |
| `run_tests.py` | Sama | 23 lulus |
| Menu utama, screening, unduh manual, risiko bias, tabel, kemiripan, PRISMA | Salinan proyek nyata (14.340 hasil, 119 studi lolos) | Berjalan tanpa galat |
| Pengenalan PDF dari isi | 85 PDF nyata, hanya dibaca | 79 dikenali, 2 ditanyakan, 3 pasangan salah ditemukan |

Versi 1.1.0 belum dijalankan dengan Python Windows. Berkas `.bat` tidak berubah sejak 1.0.0.

## Pelajaran terpenting

**Tes yang lolos tidak cukup.** Sebelum audit, 58 tes lolos sementara menu tabel F26b selalu gagal dan 16 studi memakai alat yang salah, karena tes hanya memakai data buatan yang rapi. Setelah mengubah tahap 7 sampai 12, jalankan juga pada **salinan** folder proyek nyata:

1. Salin folder proyek ke tempat lain. Awalan namanya harus tetap `Jurnal Review - ` (atau `Jurnal Narrative Review - ` untuk proyek versi 1.0).
2. Jalankan `Aurnal.bat --folder-proyek <folder salinan> --dry-run otomasi`.
3. Untuk uji penuh tanpa AI, ganti satu fungsi dengan AI tiruan: `rob.buka_berkas_kerja` (satu per satu), `editor.salin_berkas` (paket), atau `editor.salin_teks` (folder). Contohnya di `tests/test_jalur_ai.py`.

## Aturan saat mengubah kode

- Baca `04_ATURAN_DAN_KEPUTUSAN.md` lebih dulu.
- Data hasil kerja pengguna selalu dicadangkan sebelum ditulis ulang.
- Dokumen yang mungkin disunting penulis memakai `docx_ringkas.versi_baru`.
- Data risiko bias dibaca lewat `rob.muat_studi_json` atau `rob.rapikan_studi`, jangan `json.loads` langsung.
- Tahap AI baru cukup membuat daftar `Tugas`; ketiga cara langsung tersedia.
- Perintah baru didaftarkan di empat tempat pada `aurnal.py`: `build_parser`, `COMMANDS`, `MENU`, dan `GRUP_MENU`.
- Jangan menulis nomor menu di pesan program. Sebut namanya, karena nomornya bisa bergeser.
- Berkas baru yang harus dibagikan didaftarkan di `paket.py` dan `.gitignore`.
- Naikkan `__version__` di `nrw/__init__.py` sebelum membuat ZIP untuk orang lain.
- Bila keluaran satu modul dibaca modul lain, tulis tes yang melewati keduanya.

## Bila ada masalah

| Gejala | Tindakan |
|---|---|
| Jawaban AI tidak terbaca | Pesan menyebut baris dan kolom. Perbaiki di berkas JAWABAN, lalu Ctrl+S |
| Tab VS Code tidak menutup | Menu Cara kerja AI, lalu uji tab. Alasannya ditampilkan dan dicatat di log sebagai `tutup_tab` |
| AI folder berhenti sebelum selesai | Ketik P, tempel lagi di percakapan yang sama |
| Program ditutup saat AI masih bekerja | Jalankan lagi dan pilih "Lanjutkan paket itu"; jawaban yang sudah ada dibaca |
| Program menunggu terus | Pastikan berkas JAWABAN sudah disimpan. Tekan Enter untuk cek ulang |
| Penilaian risiko bias hilang | `04_EXTRACTION/RISIKO_BIAS/cadangan/` |
| Ekstraksi hilang | `04_EXTRACTION/DATA_EKSTRAKSI/cadangan/` |
| Tema atau draf hilang | `09_NASKAH/cadangan/` |
| Jawaban AI mentah | `AI_OUTBOX/arsip/` dan folder `raw/` |
| Alat risiko bias salah | Jalankan Otomasi dan setujui perbaikan. Bila sudah dikunci, hapus `"desain_dikunci": true` di JSON studi |
| Proyek tidak muncul | Menu Lokasi proyek. Nama folder proyek harus berawalan `Jurnal Review - ` atau `Jurnal Narrative Review - ` |
| Hasil screening tampak memakai kriteria lama | Menu Screening, Jalankan, lalu pilih Nilai ulang |
| PDF masuk ke studi yang salah | Menu Unduh manual, Periksa pasangan PDF. Berkas lama pindah ke `03_SOURCES/PDF_ARSIP` |
| PDF sudah diunduh tetapi tidak terbaca | Menu Unduh manual, Cek folder lagi; pastikan folder unduhannya benar |
| Ikon tidak muncul | Menu Ikon Desktop. Aurnal tetap bisa dibuka lewat `Aurnal.bat` |
| ZIP ditolak karena data pribadi | Pesan menyebut berkasnya. Hapus kunci, email, atau alamat pribadi dari berkas itu |
| Galat tak terduga | `10_QA/workbench_log.jsonl` di proyek atau `logs/` di folder sistem |
| Kembali ke versi sebelumnya | Salin dari `ARSIP`, atau ekstrak ZIP versi lama dari `RILIS` |
