# -*- coding: utf-8 -*-
"""Uji benchmark model (nrw/benchmark.py) dengan Ollama PALSU. Jalankan: python tests/test_benchmark.py"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from nrw import benchmark as B  # noqa: E402
from nrw import project as P  # noqa: E402
from nrw import screen as S  # noqa: E402
from nrw.common import Ctx, WorkbenchError, read_csv_rows  # noqa: E402
from nrw.search import _blank, load_master, save_master  # noqa: E402

RESULTS, CHAT = [], []
MODE = {"invalid_for": None, "error_for": None, "tersedia": ["gemma3:1b", "qwen3:0.6b"]}


class _Resp:
    def __init__(self, obj):
        self._b = json.dumps(obj).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self):
        self.first_load = set()

    def open(self, req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _Resp({"models": [{"name": m} for m in MODE["tersedia"]]})
        body = json.loads(req.data.decode("utf-8"))
        CHAT.append(body)
        user = body["messages"][1]["content"]
        rid_title = user.split("Title: ", 1)[1].split("\n", 1)[0]
        abstrak = user.split("Abstract: ", 1)[1].lower()
        if MODE["error_for"] and MODE["error_for"] in rid_title:
            raise urllib.error.URLError("jaringan palsu")
        if MODE["invalid_for"] and MODE["invalid_for"] in rid_title:
            isi = "bukan json"
        elif "cancer" in abstrak:
            isi = json.dumps({"decision": "T", "quote": "tumor growth"})
        elif "exosome" in abstrak:
            isi = json.dumps({"decision": "Y", "quote": "exosomes"})
        else:
            isi = json.dumps({"decision": "R", "quote": ""})
        load = 1_000_000_000 if body["model"] not in self.first_load else 0
        self.first_load.add(body["model"])
        return _Resp({"message": {"content": isi}, "done_reason": "stop", "total_duration": 2_000_000_000 + load,
                      "load_duration": load, "eval_duration": 1_500_000_000, "prompt_eval_count": 300, "eval_count": 20})


def check(nama, cond, detail=""):
    RESULTS.append((nama, bool(cond)))
    print(("LULUS " if cond else "GAGAL ") + nama + ("" if cond or not detail else f" | {detail}"))


def rec(i, title, abstract, year="2021"):
    r = _blank()
    r.update({"record_id": f"R{i:03d}", "title": title, "abstract": abstract, "year": year, "relevance": "tinggi",
              "doc_type": "article", "access_status": "metadata_only", "sources": "Test", "queries": "q"})
    return r


def main() -> int:
    asli = S._OPENER
    S._OPENER = FakeOpener()
    root = Path(tempfile.mkdtemp(prefix="bm_"))
    try:
        c0 = Ctx(root, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        proj = P.create_project(c0, "uji benchmark")
        c0.config["ollama_timeout_s"] = 5
        c0.config["ollama_retries"] = 0
        recs = []
        for i in range(22):
            if i % 3 == 0:
                recs.append(rec(i, f"Study {i} exosome", f"Exosomes from dental pulp stem cells {i}."))
            elif i % 3 == 1:
                recs.append(rec(i, f"Study {i} cancer", f"Tumor growth in cancer model {i}."))
            else:
                recs.append(rec(i, f"Study {i} enamel", f"Enamel structure {i}."))
        save_master(c0, proj, recs)
        ctx = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        # 1. minimal sampel: diuji dulu, sebelum sampel 22 entri ditulis
        lbl0 = S._lit(proj)
        lbl0.mkdir(parents=True, exist_ok=True)
        ctx.write_csv(lbl0 / S.SAMPEL_NAME, S.SAMPEL_HEADER, [{"asal": "ai_pool", "record_id": "R001", "title": "x", "year": "2021",
                      "abstract": "x", "ai_keputusan": "", "ai_kutipan": "", "manual_keputusan": "Y"}])
        try:
            B.buat_run(ctx, proj, ["gemma3:1b"], 1)
            check("sampel kurang dari 20 ditolak", False)
        except WorkbenchError:
            check("sampel kurang dari 20 ditolak", True)
        ctx.config.update({"ollama_host": "http://ollama-palsu.local", "ollama_retries": 0, "ollama_timeout_s": 5,
                           "ollama_num_ctx": 2048, "ollama_num_thread": 6, "ollama_keep_alive": "30m",
                           "benchmark_num_predict": 512})
        (proj / "01_SCOPE" / "KRITERIA.json").unlink(missing_ok=True)
        # sampel berlabel manual: sedikit sengaja dibuat beda dari aturan agar metrik tidak trivial
        lbl = S._lit(proj)
        lbl.mkdir(parents=True, exist_ok=True)
        baris = []
        for r in recs:
            a = r["abstract"].lower()
            man = "T" if "cancer" in a else ("Y" if "exosome" in a else "R")
            baris.append({"asal": "ai_pool", "record_id": r["record_id"], "title": r["title"], "year": r["year"],
                          "abstract": r["abstract"], "ai_keputusan": "", "ai_kutipan": "", "manual_keputusan": man})
        ctx.write_csv(lbl / S.SAMPEL_NAME, S.SAMPEL_HEADER, baris)
        (lbl / S.REFERENSI_NAME).write_text("manual\n", encoding="utf-8")

        ctx2 = ctx
        # 2. buat run dengan 22 sampel
        d = B.buat_run(ctx2, proj, ["gemma3:1b", "qwen3:0.6b", "deepseek-r1:1.5b"], 1)
        check("run dibuat dengan sampel dan snapshot", (d / "sampel.csv").exists() and (d / "config_snapshot.json").exists())
        snap = json.loads((d / "config_snapshot.json").read_text(encoding="utf-8"))
        check("snapshot mencatat versi prompt dan abstrak penuh", snap["versi_prompt"] == B.prompt_hash() and "tanpa pemotongan" in snap["abstrak"])
        from nrw.common import read_csv_rows
        _, rows = read_csv_rows(d / "sampel.csv")
        check("abstrak di sampel tidak dipotong", all(len(r["abstract"]) > 5 for r in rows))
        # 3. jalankan: deepseek tidak terpasang -> dilewati, tidak diganti
        CHAT.clear()
        B.jalankan(ctx2, proj, d, ["gemma3:1b", "qwen3:0.6b", "deepseek-r1:1.5b"], 1)
        models_dipanggil = {c["model"] for c in CHAT}
        check("model tak terpasang dilewati, tidak diganti", "deepseek-r1:1.5b" not in models_dipanggil and models_dipanggil == {"gemma3:1b", "qwen3:0.6b"}, str(models_dipanggil))
        raw = (d / "raw" / "gemma3_1b__r1.jsonl").read_text(encoding="utf-8").splitlines()
        check("setiap entri raw tercatat (22 baris)", len(raw) == 22, str(len(raw)))
        e0 = json.loads(raw[0])
        check("waktu muat dan inferensi tercatat terpisah", "load_ms" in e0 and "total_ms" in e0 and e0["total_ms"] >= e0["load_ms"])
        # 4. think=false hanya untuk qwen3
        check("qwen3: think=false", all(c.get("think") is False for c in CHAT if c["model"].startswith("qwen3")))
        check("model lain: tanpa think", all("think" not in c for c in CHAT if not c["model"].startswith("qwen3")))
        check("opsi identik: num_predict 512 untuk semua", all(c["options"]["num_predict"] == 512 for c in CHAT))
        # 5. pelanjutan: tidak mengulang entri yang sudah ada
        CHAT.clear()
        B.jalankan(ctx2, proj, d, ["gemma3:1b", "qwen3:0.6b"], 1)
        check("lanjutan tidak mengulang entri selesai", len(CHAT) == 0, str(len(CHAT)))
        # 6. jawaban tidak valid dan gagal dicatat, bukan dibuang
        MODE["invalid_for"] = "Study 4 "
        MODE["error_for"] = "Study 7 "
        d2 = B.buat_run(ctx2, proj, ["gemma3:1b"], 1)
        B.jalankan(ctx2, proj, d2, ["gemma3:1b"], 1)
        MODE["invalid_for"] = None
        MODE["error_for"] = None
        hasil = B.hitung(d2)
        h = hasil["gemma3:1b"]
        check("jawaban tidak valid tercatat sebagai format error", h["format_error"] >= 1, str(h["format_error"]))
        check("kegagalan jaringan tercatat sebagai error", h["error"] >= 1, str(h["error"]))
        check("tidak valid dihitung R, bukan T (terbuang = 0 untuk Y yang rusak)", h["y_terbuang"] == 0, str(h["y_terbuang"]))
        # 7. metrik dan laporan
        hasil = B.hitung(d)
        g = hasil["gemma3:1b"]
        check("metrik: akurasi, retensi, F1 terisi", all(g[k] is not None for k in ("akurasi", "retensi_YR", "f1_Y", "kappa_manual")))
        check("metrik: kappa dalam rentang -1..1", -1 <= g["kappa_manual"] <= 1)
        check("konsistensi kosong bila 1 ulangan", g["konsistensi"] is None)
        check("deepseek tidak ada di hasil", "deepseek-r1:1.5b" not in hasil)
        teks = B.laporan(ctx2, d, tampilkan=False)
        check("laporan memuat empat tabel", all(f"Tabel {i}" in teks for i in range(1, 5)))
        check("rekap CSV dan laporan tersimpan", (d / "REKAP_MODEL.csv").exists() and (d / "LAPORAN_BENCHMARK.txt").exists())
        urut = B._urut(hasil)
        check("peringatan: urutan peringkat berisi semua model yang punya hasil", set(urut) == set(hasil))
        # 8. pembanding GPT-6: berkas siap dan jawaban dibaca
        def jawab_gpt(prompt):
            if "Sudah diisi" in prompt:
                isi = (d / B.PEMBANDING / "SAMPEL.txt").read_text(encoding="utf-8")
                import re as _re
                ids = _re.findall(r"ID: (\S+)", isi)
                out = []
                for rid in ids:
                    rr = next(x for x in recs if x["record_id"] == rid)
                    a = rr["abstract"].lower()
                    out.append(f"{rid},{'t' if 'cancer' in a else ('y' if 'exosome' in a else 'r')}")
                (d / B.PEMBANDING / "JAWABAN.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
            return ""
        ctx3 = Ctx(root, project=proj, dry_run=False, input_fn=jawab_gpt, print_fn=lambda *a, **k: None)
        ctx3.config.update(ctx2.config)
        B.siapkan_pembanding(ctx3, proj, d)
        check("pembanding: PROMPT dan SAMPEL dibuat", (d / B.PEMBANDING / "PROMPT.txt").exists() and (d / B.PEMBANDING / "SAMPEL.txt").exists())
        hasil = B.hitung(d)
        check("pembanding: kesepakatan GPT-6 dihitung", hasil["gemma3:1b"].get("sepakat_gpt6") is not None)
        # 9. dry-run tidak menjalankan apa pun
        dctx = Ctx(root, project=proj, dry_run=True, input_fn=lambda p: "1", print_fn=lambda *a, **k: None)
        jumlah = len(B._daftar_run(proj))
        B.run_menu(dctx, proj)
        check("dry-run tidak membuat run", len(B._daftar_run(proj)) == jumlah)
        # 11. setelah aksi, submenu benchmark muncul lagi (tidak kembali ke menu utama)
        jawaban = iter(["3", "", "", "0"])
        keluaran = []
        mctx = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(jawaban), print_fn=lambda *a, **k: keluaran.append(" ".join(str(x) for x in a)))
        mctx.config.update(ctx2.config)
        B.run_menu(mctx, proj)
        gabung = "\n".join(keluaran)
        check("submenu benchmark tampil dua kali (kembali ke halaman sebelumnya)", gabung.count("Buat run baru") == 2, str(gabung.count("Buat run baru")))
        check("semua masukan dikonsumsi dan keluar saat 0", next(jawaban, "habis") == "habis")
        # 12. pool GPT-6: siapkan, baca jawaban, ambil acak berproporsi, dan peringkat
        pctx = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        pctx.config.update(ctx2.config)
        folder, jml_batch = B.siapkan_pool(pctx, proj, 22, 5)
        check("pool: batch dan POOL_INFO dibuat", jml_batch == 1 and (folder / "BATCH_01.txt").exists() and (folder / "POOL_INFO.json").exists())
        ids_pool = [r["record_id"] for r in recs]
        lbl_gpt = {}
        for r in recs:
            a = r["abstract"].lower()
            lbl_gpt[r["record_id"]] = "t" if "cancer" in a else ("y" if "exosome" in a else "r")
        (folder / "JAWABAN_01.txt").write_text("\n".join(f"{i},{lbl_gpt[i]}" for i in ids_pool) + "\n", encoding="utf-8")
        jml, belum = B.baca_pool(pctx, proj)
        check("pool: label GPT-6 terbaca semua", belum == [] and jml == {"Y": 8, "T": 7, "R": 7}, str(jml) + str(belum))
        label = B.label_pool(proj)
        pilih1, t1, k1 = B.ambil_acak(label, 20, (30, 35, 35), 3)
        pilih2, _, _ = B.ambil_acak(label, 20, (30, 35, 35), 3)
        check("acak: target sesuai proporsi", t1 == {"Y": 6, "T": 7, "R": 7} and k1 == {}, str(t1) + str(k1))
        check("acak: seed sama menghasilkan sampel sama", pilih1 == pilih2)
        pilih3, _, kur = B.ambil_acak(label, 20, (50, 30, 20), 1)
        check("acak: kekurangan kelas dilaporkan", kur == {"Y": 2} and len(pilih3) == 18, str(kur) + str(len(pilih3)))
        d_gpt = B.buat_run(pctx, proj, ["gemma3:1b"], 1, sumber="gpt6", n=20, prop=(30, 35, 35), seed=3)
        _, rows_gpt = read_csv_rows(d_gpt / "sampel.csv")
        cnt = {k: sum(1 for r in rows_gpt if r["referensi_manual"] == k) for k in "YTR"}
        check("run gpt6: sampel.csv berisi proporsi yang diminta", cnt == {"Y": 6, "T": 7, "R": 7}, str(cnt))
        ref_gpt = B._sumber_ref(d_gpt)
        check("run gpt6: sumber referensi menyebut GPT-6 dan seed", "GPT-6" in ref_gpt and "seed=3" in ref_gpt, ref_gpt)
        try:
            B.buat_run(pctx, proj, ["gemma3:1b"], 1, sumber="gpt6", n=10, prop=(30, 35, 35), seed=3)
            check("run gpt6: sampel di bawah minimum ditolak", False)
        except WorkbenchError:
            check("run gpt6: sampel di bawah minimum ditolak", True)
        fake = {"A": {"retensi_YR": None, "y_terbuang": 0, "f1_Y": None, "median_ms": 2.0, "konsistensi": None},
                "B": {"retensi_YR": 0.5, "y_terbuang": 3, "f1_Y": 0.4, "median_ms": 9.0, "konsistensi": None}}
        check("peringkat: model tanpa retensi terukur di bawah", B._urut(fake) == ["B", "A"], str(B._urut(fake)))
        # 13. sampel dengan Y < 10: peringkat ditunda dan ringkasan sampel tampil
        txt13 = B.laporan(ctx2, d, tampilkan=False)
        check("laporan: sampel Y di bawah minimum menunda peringkat", "Peringkat DITUNDA" in txt13 and "Sampel: " in txt13)
        check("ringkasan sampel menghitung Y, T, R", B.ringkasan_sampel(d)["Y"] + B.ringkasan_sampel(d)["T"] + B.ringkasan_sampel(d)["R"] == 22)
        # 14. pool lama tidak boleh ditimpa
        try:
            B.siapkan_pool(pctx, proj, 22, 9)
            check("pool lama tidak ditimpa", False)
        except WorkbenchError:
            check("pool lama tidak ditimpa", True)
        # 15. pemilihan model: semua model terpasang muncul, tidak dibatasi pada 8 rekomendasi
        from nrw import screen as SC
        MODE["tersedia"] = ["gemma3:1b", "qwen3:0.6b", "mistral:7b"]
        check("daftar model: semua yang terpasang terbaca", SC.daftar_model_terpasang(ctx2.config) == ["gemma3:1b", "mistral:7b", "qwen3:0.6b"])
        jw = iter(["semua"])
        mctx2 = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(jw), print_fn=lambda *a, **k: None)
        mctx2.config.update(ctx2.config)
        check("benchmark: 'semua' memilih model non-rekomendasi juga", "mistral:7b" in B._pilih_model(mctx2))
        jr = iter([""])
        mctx3 = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(jr), print_fn=lambda *a, **k: None)
        mctx3.config.update(ctx2.config)
        check("benchmark: Enter memilih rekomendasi terpasang saja", B._pilih_model(mctx3) == ["gemma3:1b", "qwen3:0.6b"])
        jm = iter(["2"])
        mctx4 = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(jm), print_fn=lambda *a, **k: None)
        mctx4.config.update(ctx2.config)
        check("kalibrasi/AI: pilih nomor model", SC.pilih_model_lokal(mctx4, "qwen2.5:3b") == "mistral:7b")
        je = iter([""])
        mctx5 = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: next(je), print_fn=lambda *a, **k: None)
        mctx5.config.update(ctx2.config)
        check("kalibrasi/AI: Enter memakai model bawaan", SC.pilih_model_lokal(mctx5, "qwen3:0.6b") == "qwen3:0.6b")
        MODE["tersedia"] = ["gemma3:1b", "qwen3:0.6b"]
        # 10. menu screening memuat benchmark sebagai aksi ke-9
        check("menu screening memuat aksi benchmark", S.AKSI[-1][0] == "benchmark")
    finally:
        S._OPENER = asli
        shutil.rmtree(root, ignore_errors=True)
    gagal = [n for n, ok in RESULTS if not ok]
    print(f"\nRingkasan: LULUS {len(RESULTS)-len(gagal)} | GAGAL {len(gagal)}")
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
