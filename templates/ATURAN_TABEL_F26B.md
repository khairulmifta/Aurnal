# Aturan tabel standar F26b

## Mengapa F26b berbeda

- halaman A4 portrait;
- tiga tabel memakai tujuh kolom yang sama;
- tabel memuat banyak baris tanpa berpindah ke landscape;
- header langsung menjelaskan variabel: `Sampel (n)`, `Intervensi (dosis, durasi)`, `Parameter uji (satuan)`, dan `Hasil (Sampel vs Pembanding)`;
- satu baris menjaga pasangan sampel, intervensi, pembanding, parameter, dan hasil;
- data numerik diringkas sebagai perbandingan angka, misalnya `46,7 vs 59,0 (p<0,01)`;
- hasil deskriptif hanya dipakai bila luaran memang tidak berupa angka;
- detail penuh disimpan di matriks, sehingga tabel publikasi tetap ramping.

## Header standar

1. `Penulis, tahun`
2. `Model studi`
3. `Sampel (n)`
4. `Intervensi (dosis, durasi)`
5. `Pembanding`
6. `Parameter uji (satuan)`
7. `Hasil (Sampel vs Pembanding)`

## Aturan data

- Satu baris ekstraksi adalah satu pasangan luaran/pembanding.
- Jika satu studi memiliki beberapa parameter, buat beberapa baris.
- Jika ada beberapa intervensi atau pembanding, buat baris terpisah.
- Utamakan angka, satuan, n, dosis, durasi, dan nilai p.
- Jika hasil hanya deskriptif, gunakan `RESULT_TYPE=descriptive`.
- Jika tidak dilaporkan, gunakan `NR`; jangan mengisi dengan dugaan.
- Simpan operator nilai p apa adanya, misalnya `<0,05`, `=0,032`, atau `NA`.
- Jangan menyajikan uji langsung bila sumber hanya membandingkan masing-masing kelompok dengan kontrol.
- Angka yang dibaca dari grafik diberi catatan ketidakpastian pada audit.

## Format hasil otomatis

Numerik: `[nilai sampel] vs [nilai pembanding] (p[operator][nilai])`.

Deskriptif: `[hasil deskriptif]`.

Tanpa pembanding: `[nilai/hasil], pembanding NR`.

## CSV/XLSX ke DOCX

CSV menjadi format kanonik. XLSX boleh digunakan sebagai antarmuka pengisian, tetapi harus dikonversi dan divalidasi menjadi CSV sebelum DOCX dibuat. Program harus membuat DOCX baru berdasarkan salinan template F26b dan tidak menimpa template asli.
