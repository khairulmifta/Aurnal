# Aturan dan keputusan

## Larangan dari pemilik

1. Folder milik pengguna di luar folder sistem dan folder proyek tidak dibaca atau diubah tanpa persetujuannya.
2. Data penelitian, kunci, email, dan naskah orang lain tidak boleh masuk ZIP atau GitHub.
3. Tidak ada cara melewati CAPTCHA, login, atau paywall. Google Scholar tidak di-scrape.
4. PDF asli tidak dihapus. PDF, DOCX, dan template asli tidak diubah. Naskah lama tidak ditimpa.
5. Tidak ada unggahan otomatis ke layanan AI. Pengguna yang menempel prompt dan jawaban.
6. Kunci API tidak ditulis di kode atau konfigurasi, hanya variabel lingkungan.
7. Fungsi jaringan wajib punya timeout, retry terbatas, log, dan dry-run.
8. Kemiripan lokal tidak boleh disebut setara Turnitin.
9. Dependency tidak dipasang diam-diam.
10. Angka tidak dikarang dan NR tidak ditebak.
11. Entri R tidak dibuang permanen.

## Preferensi pengguna

- Bahasa Indonesia. Setiap laporan ditutup blok "Tahapan (kita di mana)" berisi tahap 0 sampai 12.
- **Otomatis dulu, AI online sebagai bawaan.** Pilihan manual tetap ada, tetapi bukan saran utama.
- **Pengguna memilih cara kerja AI**: satu per satu, paket berkas, atau akses folder. Ketiganya harus selalu tersedia.
- Satu pertanyaan untuk semua studi lebih baik daripada satu pertanyaan per studi. Pertanyaan diajukan di awal.
- Tampilan berurutan menurut tahap, rapi, dan selalu disertai penjelasan serta arahan.
- Prompt dan jawaban lewat berkas di VS Code, bukan hanya clipboard, karena clipboard pernah gagal berulang kali.
- Buka tab di jendela yang sama, jangan jendela baru. Tab ditutup otomatis setelah terbaca, termasuk tab PROMPT.
- ChatGPT tidak dibuka otomatis; opsi itu ditolak pengguna.
- Nomor menu berurutan sesuai fungsi. Risiko bias sebelum ekstraksi, Otomasi paling akhir di bagian analisis.
- Setiap daftar panjang diberi nomor dan garis pemisah. Akibat pilihan dijelaskan sebelum dipilih.
- Setiap pekerjaan per studi menawarkan "lanjutkan sisanya" dan "ulang".
- Versi lama program dan hasil lama diarsipkan, tidak dihapus.
- Salah ketik kecil di jawaban AI tidak boleh menggagalkan seluruh batch.
- CSV: satu variabel per sel. Tampilan CMD berwarna.
- Hasil sesi lama diarsipkan dan tidak dibaca lagi kecuali diminta.

## Keputusan dan alasannya

| Keputusan | Alasan |
|---|---|
| Sitasi Vancouver bernomor `[n]` | Naskah acuan memakai Vancouver |
| Format naskah A4 tegak, Times New Roman 12, margin sama dengan naskah acuan | Dibaca dari DOCX acuan jurnal |
| Naskah berikutnya bernama `_v2`, `_v3` | Naskah lama tidak boleh ditimpa |
| RoB 2 memakai 21 pertanyaan, efek penetapan | Mengikuti struktur panduan 2019 |
| Penilaian domain RoB 2 tidak dihitung otomatis | Algoritma resminya belum bisa diverifikasi dari sumber asli |
| Uji acak pada hewan memakai SYRCLE | RoB 2 dirancang untuk uji pada manusia |
| Review naratif memakai SANRA | AMSTAR 2 hanya untuk review sistematik |
| Daftar pustaka PDF tidak dikirim ke AI | Memakan jatah karakter sehingga isi artikel terpotong |
| Tab PROMPT tidak dibuka bila prompt berhasil disalin | Tidak ada tab yang bisa tertinggal |
| Akses folder hanya untuk `AI_KERJA`, bukan seluruh proyek | AI tidak bisa mengubah data atau naskah |
| Unduhan yang dibaca hanya berkas baru bernama "jawaban" | Berkas pribadi di folder Unduhan tidak disentuh |
| Sistem dan proyek di folder terpisah | Program bisa diperbarui dan dibagikan tanpa menyentuh data |
| ZIP dan GitHub memakai daftar izin, bukan daftar larangan | Berkas baru yang lupa didaftarkan tidak ikut, bukan malah bocor |
| ZIP lengkap hanya membawa OCR Inggris dan Indonesia | Hanya itu yang dipakai program; ukurannya jauh lebih kecil |
| Bawaan proyek baru adalah tinjauan sistematis | Paling ketat; jenis lain bisa dipilih saat proyek dibuat |
| Istilah antarkelompok digabung dengan DAN | Dengan ATAU, artikel di luar topik lolos |
| Artikel tanpa abstrak menjadi R, bukan T | Studi relevan tidak boleh hilang hanya karena metadatanya kurang |
| Tidak ada batas jumlah tersembunyi | Unduhan pernah berhenti di 50 tanpa memberi tahu |
| PDF dikenali dari isi, bukan nama berkas | Tiga PDF pernah masuk ke studi yang salah karena namanya mirip |
| Alasan T dipilih dari daftar kode | PRISMA memerlukan alasan yang bisa dihitung |
| Kalibrasi hanya untuk AI lokal | Jawaban AI online sudah diperiksa kutipannya, dan ada penilai kedua |
| Hanya DOI yang dikirim ke Crossref/OpenAlex | Cukup untuk metadata, tanpa membuka isi proyek |

## Gaya bahasa

Aturan di `narasi.GAYA_ATURAN` bertujuan **memperbaiki tata bahasa**, bukan mengelabui detektor AI. Skor detektor tidak dipakai sebagai target, dan data tidak ditambah (misalnya ± SD yang tidak dilaporkan sumber) agar teks tampak lebih alami.
