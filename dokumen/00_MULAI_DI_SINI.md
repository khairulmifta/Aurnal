# Dokumentasi Aurnal

Versi 1.2.0, 27 Desember 2026. Pembaca: siapa pun yang memakai atau melanjutkan sistem ini, manusia maupun AI, tanpa riwayat percakapan sebelumnya.

## Dalam satu paragraf

Aurnal adalah program Python berbasis CMD di Windows yang membantu satu orang mengerjakan tinjauan literatur (sistematis, cakupan, atau naratif), dari kata kunci sampai arsip. Pencarian, unduhan, pencatatan PRISMA, dan pemeriksaan berjalan di komputer sendiri. Screening, penilaian risiko bias, ekstraksi, tema, dan draf bawaannya memakai AI online dengan salah satu dari tiga cara yang dipilih pengguna. Program menyiapkan tugas, membaca jawabannya, memeriksanya, lalu menyimpannya. Program tidak pernah mengunggah apa pun ke layanan AI.

## Urutan baca

| Berkas | Isi | Baca bila |
|---|---|---|
| `01_ALUR_KERJA.md` | Tahap 0 sampai 12, menu, masukan dan keluaran | Ingin memakai program |
| `02_ARSITEKTUR.md` | Peta modul dan mekanisme inti | Ingin mengubah kode |
| `03_FORMAT_DATA.md` | Struktur folder, JSON, dan CSV | Membaca atau memperbaiki data |
| `04_ATURAN_DAN_KEPUTUSAN.md` | Larangan, preferensi, alasan keputusan | **Wajib sebelum mengubah apa pun** |
| `05_RIWAYAT.md` | Apa yang berubah dan mengapa | Heran mengapa sesuatu dibuat begitu |
| `06_MASALAH_DAN_BATASAN.md` | Yang belum beres dan belum diuji | Merencanakan pekerjaan berikutnya |
| `07_TIGA_CARA_KERJA_AI.md` | Satu per satu, paket berkas, akses folder | Memakai atau mengubah bagian AI |
| `08_PENGUJIAN_DAN_PEMELIHARAAN.md` | Cara menguji, mengubah, dan memulihkan | Setelah mengubah kode |
| `09_PASANG_DI_LAPTOP_LAIN.md` | ZIP, pemasangan, memindahkan proyek, memperbarui | Memakai Aurnal di komputer lain |
| `10_PANDUAN_GITHUB.md` | Mengunggah dan memperbarui di GitHub | Ingin membagikan Aurnal |
| `11_SUMBER_DAN_LISENSI.md` | Hak pihak lain yang ikut terbawa | Sebelum repositori dibuat publik |

## Lokasi

| Folder | Isi | Ikut ZIP dan GitHub |
|---|---|---|
| `Aurnal\` | Program | Ya, kecuali yang disebut di bawah |
| `Aurnal\tools\` | Alat PDF dan OCR | Hanya ZIP lengkap |
| `Aurnal\RILIS\` | ZIP yang sudah dibuat | Tidak |
| `Aurnal\logs\`, `Aurnal\config\lokal.json` | Catatan dan pengaturan komputer ini | Tidak |
| `Aurnal Proyek\` | Data penelitian, satu folder per topik | Tidak |

Status sebuah proyek ditulis di folder proyeknya, bagian `08_HANDOVER`, bukan di sini.

## Mulai cepat

1. Klik dua kali ikon Aurnal di Desktop, atau `Aurnal.bat`.
2. Halaman utama menampilkan tahapan proyek dan langkah berikutnya. Tekan Enter untuk menjalankannya, atau pilih nomor menunya.
3. Jawab beberapa pertanyaan di awal, termasuk cara kerja AI. Setelah itu ikuti "Yang Anda lakukan" di layar.
