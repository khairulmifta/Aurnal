# Riwayat

Aurnal sebelumnya bernama Local Narrative Review Workbench v2.

## 18 sampai 19 Desember 2026: awal

- Program pertama berupa skrip PowerShell.
- Versi Python dibuat dengan pencarian, deduplikasi, unduhan yang sah, ekstraksi PDF, dan tabel F26b.

## Sampai 25 Desember: pencarian, screening, unduhan

- Screening memakai aturan, AI lokal, dan kalibrasi. Entri R tidak dibuang permanen.
- Gerbang unduh dibuat agar hanya Y yang diunduh.

## 25 Desember: risiko bias dan ekstraksi

- **Clipboard gagal berulang kali.** Mekanismenya diganti menjadi berkas PROMPT dan JAWABAN di VS Code.
- Ditambahkan: toleransi salah ketik JSON, revisi dengan cadangan, tabel berwarna per alat, grafik robvis lewat R.

## 26 Desember pagi: sintesis sampai arsip

- Matriks sintesis, kerangka, tema, draf, pemeriksa sitasi, ekspor naskah, arsip, dan otomasi.

## 26 Desember siang: audit menyeluruh

Semua modul tahap 7 sampai 12 dibaca ulang dan dijalankan pada **salinan data proyek nyata**, dengan AI tiruan. Tes lama lolos semua, tetapi data nyata menunjukkan masalah berikut. Semuanya sudah diperbaiki dan hampir semuanya diberi tes.

| Masalah | Dampak | Perbaikan |
|---|---|---|
| Kata umum di abstrak membuat artikel dianggap review; hampir semua review masuk AMSTAR 2; studi laboratorium masuk QUADAS-2 | 16 dari 23 studi memakai alat yang salah | Deteksi desain ditulis ulang, ditambah audit alat |
| Tabel ekstraksi memakai kosakata yang tidak dikenal validator | Menu tabel F26b selalu gagal (146 galat pada data uji) | `baku_f26b`, aturan kolom di prompt |
| Warna AMSTAR 2 terbalik | "Rendah" tampil hijau | Peta warna khusus |
| Nomor pertanyaan dari AI berupa angka, di katalog teks | Jawaban final bisa tertimpa hasil program A | `rapikan_studi` |
| Status "selesai" dihitung dari jumlah jawaban, bukan katalog | RoB 2 dengan 16 dari 21 jawaban tampak selesai | Dihitung dari katalog |
| "12" dianggap ada bila teks memuat "12,5" | Angka terpotong lolos pemeriksaan | Batas angka diperketat |
| Angka draf dicocokkan ke semua studi tema, juga nomor gambar | Angka milik studi lain bisa lolos | Hanya studi yang disitasi paragraf itu |
| "et al." diolah sebagai nama penulis | Daftar pustaka salah | Diperbaiki, ditambah metadata Crossref |
| Ekspor menimpa naskah lama | Suntingan penulis bisa hilang | Nama versi baru |
| Naskah melintang dengan margin 1 cm | Tidak sesuai naskah acuan | A4 tegak sesuai acuan |
| Draf gagal menggeser nomor berkas dan menghapus draf tema lain | Draf hilang | Disimpan per tema |
| Prompt terpotong oleh daftar pustaka | Isi artikel tidak terkirim utuh | Daftar pustaka dibuang dari prompt |
| Kutipan berhuruf Sirilik dan kata terpenggal selalu dianggap salah | Verifikasi keliru | Normalisasi teks |
| Grafik robvis memakai CSV lama | Grafik basi | Selalu dibangun ulang |

## 26 Desember: putaran nyata pertama

Otomasi dijalankan dari awal sampai naskah dengan AI online sungguhan pada sembilan studi. Masalah yang muncul:

| Masalah | Penyebab | Perbaikan |
|---|---|---|
| Tab PROMPT di VS Code tidak menutup | Program mencoba menutup PROMPT dulu, padahal yang aktif tab JAWABAN. PROMPT dilewati dan tidak dicoba lagi | `editor.py`; PROMPT tidak dibuka bila sudah tersalin |
| Dua studi SANRA akan dinilai ulang terus | Skor 0 dianggap kosong | Skor disimpan sebagai teks |
| Belasan angka sampel yang benar ditandai "perlu cek" | "(6 per group)" dan "(13,327)" tidak dikenali | Yang dicek angka di dalam kurung |
| Draf memuat "NR", "days", dan desimal titik | Aturan prompt kurang jelas | Prompt draf dan pemeriksa gaya diperbarui |
| Temuan yang sama diulang di beberapa tema | Setiap tema ditulis tanpa tahu isi tema lain | Draf sebelumnya ikut dikirim |
| Hasil artikel review ditulis seperti temuan langsung | Data tidak menandai jenis artikel | Diberi tanda ARTIKEL REVIEW |

## 26 Desember siang: tiga cara kerja AI

- Cara paket berkas dan akses folder dibuat; cara satu per satu dirapikan.
- Halaman utama menampilkan tahapan proyek dan langkah berikutnya.

## 26 Desember siang: menjadi Aurnal 1.0.0

- Nama, ikon, dan tampilan baru.
- Sistem dan proyek dipisah ke dua folder. Lokasi proyek bisa diganti dari menu.
- Pemasang untuk komputer lain, pembuat ZIP sekali klik, dan persiapan GitHub.
- Template Word dibuat ulang tanpa teks naskah. Pemeriksa format memakai berkas patokan, bukan dokumen contoh.
- Pengaturan pribadi dipisah dari pengaturan bawaan.
- PDF hasil unduhan tetap ditemukan setelah folder proyek dipindah.

## 26 Desember malam: Aurnal 1.1.0

Perbaikan setelah versi 1.0.0 dipakai penuh pada satu proyek dengan 14.340 hasil pencarian. Aurnal sekarang untuk review secara umum, bukan hanya narrative review. Versi 1.0.0 disimpan di `ARSIP\1.0.0`.

| Masalah | Perbaikan |
|---|---|
| Istilah antarkelompok digabung ATAU, sehingga artikel di luar topik lolos | Kelompok wajib digabung DAN, dengan pratinjau jumlah sebelum disimpan |
| Keputusan dari kriteria lama tetap dipakai setelah kriteria diganti | Setiap keputusan membawa penanda kriteria; penilaian ulang ditawarkan |
| AI online hanya untuk entri R | AI online bisa menilai semua kandidat |
| Bahasa dipercaya dari metadata | Bahasa dibaca dari judul dan abstrak |
| Tidak ada diagram PRISMA | PRISMA 2020 dibuat otomatis dari log, DOCX dan gambar, dua bahasa |
| Unduhan berhenti di 50, mengulang yang sudah ada, dan menimpa status PDF manual | Tanpa batas, melanjutkan sisanya, status selalu dihitung dari isi folder |
| PDF manual dipasangkan dari nama berkas; tiga PDF masuk ke studi yang salah | Dikenali dari DOI dan judul di halaman pertama; ada pemeriksa pasangan |
| Alamat berkas melebihi 260 karakter dan ditolak Windows | Nama dan folder dipendekkan |
| Docking dinilai dengan PROBAST, uji spektrofotometri dengan QUADAS-2 | Deteksi desain diperluas; alat yang tidak cocok ditawarkan untuk diganti |
| Jawaban risiko bias dan ekstraksi dibuat AI dengan skrip, lalu diterima | Jawaban seragam, kembar, tanpa kutipan, atau yang melewatkan nilai p ditolak |
| Template tabel yang kosong dipakai saat validasi | Tabel kosong dilewati, hasil ekstraksi otomatis dipakai |
| Sumber yang sama dihitung berulang di cek kemiripan | Satu studi satu sumber, jumlah total, dan kesimpulan berwarna |

## 27 Desember 2026: Aurnal 1.2.0

Versi 1.1.0 disimpan di `ARSIP\\1.1.0`.

| Masalah | Perbaikan |
|---|---|
| Naskah hanya berisi pembahasan dan daftar pustaka | `nrw/naskah.py`: sampul sampai lampiran, mengikuti jurnal acuan Skeleton. Tinjauan sistematis ditambah bab Hasil, PRISMA, tabel risiko bias, dan lampiran |
| Studi yang dikeluarkan tetap masuk tabel dan naskah | Semua tahap memakai `keputusan.aktif` |
| Tidak bisa mempersempit atau mencabang proyek | `nrw/versi.py`: duplikat, persempit, susunan studi yang bisa dikembalikan, ubah sebagian kata kunci, dan jenis review |
| PDF yang sudah diunduh tidak dikenali karena terpasang ke studi lain | Pasangan diperiksa dari isi PDF dan diperbaiki; alasan penolakan selalu ditampilkan |
| Antrean unduh manual hanya maju | Bisa kembali, menunda, dan menerima alamat berkas; folder Unduhan dipantau terus |
| Nilai p seperti `6.87 x 10-18` menggagalkan tabel | `tables.rapikan_p`, diperiksa saat jawaban AI masuk; yang bertentangan menjadi NR dan ditandai |
| Suntingan di CSV hilang | Menu Ekstraksi data, Perbaiki isi sel, mengubah data sumbernya |
| Satu tabel untuk semua studi | Satu tabel per desain; tabel naskah per tema, paling banyak 3 baris per studi |
| Kode kelompok dan rumus kimia dianggap singkatan | `nrw/singkatan.py` memilahnya, lalu mencari kepanjangan di PDF |
| Rujukan `[LENGKAPI]` | Metadata digabung dari Crossref, OpenAlex, PubMed, DOAJ, dan halaman jurnal; menu sitasi bisa memperbaiki naskah |
| Cara folder dipecah menjadi banyak putaran | Satu perintah untuk semua tugas, bisa dibagi ke 2 sampai 9 sesi AI |
| AI tidak melihat tabel dan grafik | Cara folder menyertakan gambar halaman yang memuat tabel atau grafik |
| Studi in vitro memakai daftar mutu buatan sendiri | QUIN menjadi bawaan. Penilaian lama tetap ada sampai Anda setuju mengganti |
