# Aurnal 1.1.0

Versi ini dibuat setelah 1.0.0 dipakai penuh pada satu proyek dengan 14.340 hasil pencarian. Aurnal tidak lagi terbatas pada narrative review. Sekarang mendukung tinjauan sistematis, dengan PRISMA 2020 dan screening AI online.

## Yang baru

- **Jenis tinjauan:** sistematis dan naratif. Label sampul dan alur mengikuti jenis yang dipilih.
- **Kriteria inklusi:** istilah dikelompokkan. Di dalam kelompok cukup satu istilah (ATAU), antarkelompok wajib terpenuhi semua (DAN). Jumlah artikel yang lolos ditampilkan sebelum kriteria disimpan.
- **Penanda kriteria:** setiap keputusan screening membawa penanda kriteria yang dipakai. Bila kriteria diganti, program menawarkan penilaian ulang.
- **AI online untuk screening:** semua kandidat bisa dinilai sekaligus, tidak hanya entri R.
- **Diagram PRISMA 2020:** dibuat otomatis dari log, dalam DOCX dan gambar, dengan bahasa Indonesia dan Inggris.
- **Bahasa:** dibaca dari judul dan abstrak, bukan dari metadata.
- **Pemeriksa pasangan PDF:** memeriksa apakah PDF sesuai dengan studinya.

## Perbaikan

- Istilah antarkelompok yang digabung ATAU membuat artikel di luar topik ikut lolos.
- Keputusan dari kriteria lama tetap dipakai setelah kriteria diganti.
- Unduhan berhenti di 50 studi, mengulang yang sudah ada, dan menimpa status PDF manual. Sekarang tanpa batas, melanjutkan sisanya, dan status dihitung dari isi folder.
- PDF manual dipasangkan dari nama berkas, sehingga tiga PDF masuk ke studi yang salah. Sekarang dikenali dari DOI dan judul di halaman pertama.
- Alamat berkas lebih dari 260 karakter ditolak Windows. Nama dan folder sekarang dipendekkan.
- Docking dinilai dengan PROBAST, dan uji spektrofotometri dengan QUADAS-2. Deteksi desain diperluas, dan alat yang tidak cocok ditawarkan untuk diganti.
- Jawaban risiko bias dan ekstraksi yang seragam, kembar, tanpa kutipan, atau melewatkan nilai p sekarang ditolak.
- Template tabel kosong tidak lagi dipakai saat validasi.
- Sumber yang sama tidak dihitung berulang di cek kemiripan. Setiap studi dihitung satu kali.

## Diketahui

- Naskah belum mencakup bagian Metode, Hasil, dan lampiran. Ini ditambahkan di versi 1.2.0.
- Tiap studi masih perlu diperiksa manual sebelum naskah dikirim.

## Cara upgrade

1. Tutup Aurnal.
2. Ganti isi folder program dengan versi 1.1.0. Jangan timpa `config\lokal.json` dan `config\terjemahan_cache.json`.
3. Folder proyek tidak perlu dipindah. Proyek yang dibuat dengan 1.0.0 bisa dibuka langsung.
