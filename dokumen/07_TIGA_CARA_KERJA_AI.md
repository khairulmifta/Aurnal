# Tiga cara kerja AI online

Hasil, pemeriksaan, dan penyimpanannya sama. Yang berbeda hanya cara mengirim tugas dan menerima jawaban. Pilihan terakhir diingat per proyek dan bisa diganti setiap kali.

| | Satu per satu | Paket berkas | Akses folder |
|---|---|---|---|
| Yang Anda lakukan | Tempel prompt, salin jawaban, simpan, ulangi | Lampirkan berkas, kirim, unduh jawaban | Beri akses folder, tempel satu perintah |
| Kiriman untuk 9 studi | Sekitar 10 | 2 | 1 |
| Perbaikan jawaban salah | Anda | Anda menempel permintaan perbaikan | AI membaca umpan balik sendiri |
| Cocok untuk | AI apa pun | ChatGPT, Claude, Gemini di browser | Claude desktop, Claude Code, Codex, Cursor |

Ketiga cara dipakai di screening, penentuan desain, risiko bias, ekstraksi, tema, dan draf. AI diminta membaca setiap entri, bukan membuat skrip yang mengisi jawabannya; jawaban yang seragam ditolak.

## Satu per satu

1. Prompt sudah disalin. Tempel ke AI, lalu kirim.
2. Salin jawabannya, tempel di tab `JAWABAN_...txt` di VS Code, lalu Ctrl+S.
3. Program membaca, memeriksa, menyimpan, menutup tab, dan menyiapkan kiriman berikutnya.

## Paket berkas

1. Buka percakapan baru, lalu tekan Ctrl+V di kolom chat. Berkas `TUGAS.md` dan bahan studi terlampir. Bila tidak, ketik B dan seret berkasnya dari folder.
2. Ketik P untuk menyalin perintah, tempel, lalu kirim.
3. Unduh berkas jawabannya, satu per satu atau sebagai ZIP. Program membaca folder Unduhan sendiri.
4. Bila ada yang salah, ketik P untuk menyalin permintaan perbaikan, lalu kirim di percakapan yang sama.

Satu paket berisi paling banyak 10 berkas (1 tugas dan 9 studi). Studi yang lebih banyak dibagi menjadi beberapa paket. AI yang tidak bisa membuat berkas tetap bisa dipakai: ketik J, lalu tempel seluruh jawabannya.

## Akses folder

1. Di aplikasi AI, beri akses ke folder `AI_KERJA` di dalam proyek. Folder lain tidak diperlukan.
2. Tempel perintah yang sudah disalin, lalu kirim.
3. Biarkan jendela program terbuka. AI menulis jawaban, program memeriksanya dan menulis `UMPAN_BALIK.md`, AI memperbaiki yang salah.
4. Setelah risiko bias dan ekstraksi selesai, program menulis tugas putaran kedua (tema dan draf). AI yang bisa menunggu akan melanjutkan sendiri. Bila berhenti, ketik P dan kirim lagi.

## Tombol

| Tombol | Arti | Cara |
|---|---|---|
| Enter | Cek atau lihat status sekarang | semua |
| S | Lanjut dengan yang sudah benar | semua |
| P | Salin prompt, perintah, atau permintaan perbaikan | semua |
| T | Buka prompt di VS Code | satu per satu |
| B | Buka folder kerja | paket, folder |
| L | Salin lampiran lagi | paket |
| J | Tempel jawaban sebagai teks | paket |
| 0 | Berhenti; progres tersimpan | semua |

Setiap huruf diikuti Enter.

## Isi folder `AI_KERJA`

| Berkas | Dibuat oleh | Isi |
|---|---|---|
| `TUGAS.md` | Program | Daftar tugas, aturan, format jawaban, daftar periksa |
| `BAHAN/` atau `LAMPIRAN/` | Program | Teks studi atau data ekstraksi |
| `JAWABAN/` | AI | `JAWABAN_<kode>.json` |
| `UMPAN_BALIK.md` | Program | Yang diterima, yang salah dan alasannya, yang belum ada |
| `SESI.json` | Program | Catatan untuk melanjutkan sesi |
| `arsip/` | Program | Sesi sebelumnya. Tidak dibaca lagi dan tidak dihapus |

## Bila sesi terputus

Jalankan tahap yang sama lagi. Bila paketnya masih sama, program menawarkan "Lanjutkan paket itu". Jawaban yang ditulis AI selama program tertutup langsung dibaca.
