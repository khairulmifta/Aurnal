# Arsitektur

Python 3.9 atau lebih baru. Inti hanya memakai pustaka standar; DOCX dan XLSX ditulis sebagai zip XML langsung. Pustaka tambahan ada di `requirements.txt`.

`Aurnal.bat` mencari Python lalu memanggil `aurnal.py`, yang memuat menu dan perintah. Setiap perintah `cmd_*` mengimpor modul di `nrw/` saat dibutuhkan.

## Modul

| Kelompok | Modul | Tugas |
|---|---|---|
| Dasar | `common.py` | `Ctx`: log, dry-run, cadangan, jaringan dengan timeout dan retry, perlindungan folder acuan |
| | `ui.py`, `project.py`, `diagnose.py`, `keys.py` | Tampilan, proyek, cek alat, kunci sebagai variabel lingkungan |
| Pencarian | `keywords.py`, `translate.py`, `search.py` | Query, terjemahan istilah, pencarian dan deduplikasi |
| Screening | `kriteria.py`, `screen.py`, `benchmark.py`, `gerbang.py` | Wizard kriteria, aturan dan AI lokal, uji model, hanya Y yang boleh diunduh |
| PDF | `access.py`, `pdfextract.py` | Unduh sah, antrean manual, tiga jalur ekstraksi |
| Risiko bias | `rob.py` | Deteksi desain, prompt, pembacaan jawaban, penyimpanan |
| | `tabel_instrumen.py` | Tabel berwarna per alat, CSV dan grafik robvis |
| Data | `ekstraksi.py`, `tables.py`, `xlsxmini.py`, `docx_f26b.py` | Ekstraksi, validasi, tabel F26b |
| Naskah | `sintesis.py`, `kerangka.py`, `narasi.py` | Matriks, kerangka, tema dan draf |
| | `metadata.py`, `ekspor.py`, `vancouver.py` | Metadata rujukan, naskah DOCX, pemeriksa sitasi |
| Akhir | `arsip.py`, `handover.py`, `similarity.py`, `docx_audit.py` | Arsip, paket AI per proyek, kemiripan lokal, audit format |
| AI online | `jalur_ai.py` | Tiga cara kerja: menyiapkan tugas, memantau, memeriksa, umpan balik |
| | `editor.py` | Tab VS Code dan clipboard Windows |
| Pengatur | `otomasi.py` | Merangkai tahap 7 sampai 11 |
| | `status.py` | Tahapan proyek dan langkah berikutnya di halaman utama |
| Sistem | `lokasi.py` | Folder proyek dan pengaturan komputer ini (`config/lokal.json`) |
| | `paket.py` | ZIP untuk laptop lain, daftar izin, pemeriksaan data pribadi |
| | `pasang.py` | Pemasangan pertama dan ikon |
| DOCX | `docx_ringkas.py` | Penulis DOCX sederhana untuk tabel dan naskah |

`config/katalog_risiko_bias.csv` memuat semua pertanyaan alat risiko bias. Menambah alat cukup lewat berkas ini, ditambah pemetaan `ALAT_DARI_DESAIN` di `rob.py`.

## Sistem dan proyek dipisah

`lokasi.folder_proyek` menentukan tempat proyek dengan urutan: variabel `AURNAL_PROYEK`, pilihan di `config/lokal.json`, lalu folder `Aurnal Proyek` di sebelah folder sistem. `Ctx.root` adalah folder proyek, `Ctx.wb_dir` folder sistem. Kode tidak boleh menulis data proyek ke `wb_dir`, atau sebaliknya.

Pengaturan dibaca berlapis: bawaan di `common.DEFAULT_CONFIG`, lalu `config/aurnal_config.json` (ikut dibagikan), lalu `config/lokal.json` (tidak dibagikan). Pilihan pengguna hanya ditulis ke lapisan terakhir.

`templates/` memuat acuan format: template Word kosong, patokan ukuran dan font, serta aturan tabel. Isinya tidak memuat teks naskah siapa pun.

`paket.py` dan `.gitignore` memakai daftar izin yang sama. Tes `test_gitignore_sama_dengan_isi_zip` menjaga keduanya tetap sama.

## AI online

Semua tahap memakai mesin yang sama di `jalur_ai.py`, sehingga pemeriksaannya tidak bergantung pada cara yang dipilih.

- **Cara satu per satu**: `putaran_satu` menulis prompt, menyalinnya, membuka satu tab jawaban, lalu `rob.tunggu_jawaban` mengecek berkas itu setiap detik.
- **Cara paket dan folder**: setiap tahap menghasilkan daftar `Tugas` lewat `tugas_paket`, `tugas_tema`, `tugas_draf`, atau `tugas_naskah`. Satu `Tugas` berisi kode, arahan, bahan, fungsi `baca` (memeriksa), dan `simpan`. `kerjakan` menulis paketnya dan `Pemantau` membaca jawabannya.

`rob.ekstrak_json_info` memaafkan salah ketik umum: pagar kode, koma berlebih, entitas HTML. `jalur_ai.cocokkan` mengenali jawaban dari kunci `tag`, dari gabungan beberapa kode, dari ID studi, atau dari nama berkas.

### Menutup tab VS Code (`editor.py`)

VS Code hanya memperlihatkan tab **aktif** di judul jendelanya. Karena itu setiap berkas ditampilkan dulu dengan `code -r`, ditunggu sampai menjadi aktif, baru ditutup. Tombol hanya dikirim bila jendela terdepan benar-benar editor dengan berkas itu; bila tidak, tidak ada tombol yang ditekan, supaya tab browser tidak ikut tertutup. Tab yang belum disimpan tidak ditutup.

## Pemeriksaan yang menjaga mutu

| Pemeriksaan | Lokasi | Akibat bila gagal |
|---|---|---|
| Angka hasil ekstraksi ada di teks PDF | `ekstraksi.verifikasi` | Status `needs_check`; nilai itu tidak dikirim ke prompt draf |
| Kutipan risiko bias ada di teks | `rob.kutipan_ada` | `kutipan_terverifikasi = tidak` |
| Semua pertanyaan katalog terjawab | `rob.pertanyaan_kurang` | Status `sebagian`, dikerjakan lagi oleh otomasi |
| Angka draf ada di data studi yang disitasi paragraf itu | `narasi.parse_draf` | Paragraf ditolak |
| Studi yang disitasi termasuk tema | `narasi.parse_draf` | Paragraf ditolak |
| Judul dari Crossref sama dengan judul di master | `metadata.judul_cocok` | Metadata tidak dipakai |
| Gaya bahasa | `narasi.periksa_gaya` | Hanya peringatan |

## Cara program memilih alat risiko bias

`rob.usul_desain` membaca jenis dokumen, lalu judul, abstrak, dan 8.000 karakter pertama teks.

| Desain | Alat |
|---|---|
| Uji acak pada manusia | RoB 2 |
| Non-acak | ROBINS-I |
| Hewan, termasuk uji acak pada hewan | SYRCLE RoB |
| In vitro | Daftar mutu kustom |
| Review sistematik | AMSTAR 2 |
| Review naratif | SANRA |
| Akurasi diagnostik / model prediksi | QUADAS-2 / PROBAST |
| Bibliometrik dan lainnya | Daftar mutu umum |

Kata umum seperti "progress" atau "advances" hanya dihitung bila muncul di judul. Di abstrak kata itu ada di hampir semua artikel.
