# -*- coding: utf-8 -*-
"""Uji modul screening (nrw/screen.py) dengan server Ollama PALSU di localhost.
Jalankan: python tests/test_screen.py"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import time
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from nrw import project as P  # noqa: E402
from nrw import screen as S  # noqa: E402
from nrw.common import Ctx, WorkbenchError, read_csv_rows  # noqa: E402
from nrw.search import _blank, load_master, save_master  # noqa: E402

RESULTS = []
CHAT_CALLS = []
MODE = {"bad_json": False, "fail": False, "down": False, "trunc": False}


class _Resp:
    """Pengganti respons urllib tanpa server HTTP (tidak memakai modul http.server)."""
    def __init__(self, obj):
        self._b = json.dumps(obj).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def open(self, req, timeout=None):
        url = req.full_url
        if MODE.get("down"):
            raise urllib.error.URLError("connection refused (uji)")
        if url.endswith("/api/tags"):
            return _Resp({"models": [{"name": "qwen2.5:3b"}]})
        body = json.loads(req.data.decode("utf-8"))
        CHAT_CALLS.append(body)
        if MODE["fail"]:
            raise urllib.error.URLError("down (uji)")
        if MODE["bad_json"]:
            return _Resp({"message": {"content": "bukan json"}, "eval_count": 5, "prompt_eval_count": 100})
        if MODE.get("trunc"):
            return _Resp({"message": {"content": "{\"decision\": \"Y\", \"quote\": \"exosom"}, "done_reason": "length",
                          "eval_count": 48, "prompt_eval_count": 300})
        abstrak = body["messages"][1]["content"].split("Abstract: ", 1)[1].lower()
        if "cancer" in abstrak:
            content = {"decision": "T", "quote": "tumor growth"}
        elif "exosome" in abstrak:
            content = {"decision": "Y", "quote": "exosomes derived from dental pulp stem cells"}
        else:
            content = {"decision": "R", "quote": ""}
        time.sleep(0.02)
        return _Resp({"message": {"content": json.dumps(content)}, "eval_count": 30, "prompt_eval_count": 300})


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("LULUS " if cond else "GAGAL ") + name + (f" | {detail}" if detail and not cond else ""))


def rec(i, title, abstract, year="2020", relevance="tinggi", doc_type="article"):
    r = _blank()
    r.update({"record_id": f"R{i:03d}", "title": title, "abstract": abstract, "year": year, "relevance": relevance,
              "doc_type": doc_type, "access_status": "metadata_only", "sources": "Test", "queries": "q"})
    return r


def base_records():
    return [
        rec(1, "Exosomes from dental pulp stem cells", "Exosomes derived from dental pulp stem cells promote periodontal regeneration.", "2021"),
        rec(2, "Tumor exosomes in cancer", "Exosomes drive tumor growth in cancer models.", "2019"),
        rec(3, "Ocean currents", "Ocean currents and sea level in the Pacific.", "2020", relevance="rendah"),
        rec(4, "Pulp stem cell secretome", "", "2022"),
        rec(5, "Erratum: exosomes in periodontal tissue", "Exosomes periodontal correction notice.", "2020"),
        rec(6, "Old exosome study", "Exosomes from dental pulp stem cells.", "1990"),
        rec(7, "Unknown study", "Some other topic about enamel.", "2020"),
    ]


def main() -> int:
    asli_opener = S._OPENER
    S._OPENER = FakeOpener()
    root = Path(tempfile.mkdtemp(prefix="scr_"))
    try:
        c0 = Ctx(root, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        proj = P.create_project(c0, "uji screening")
        cfg_extra = {"ollama_host": "http://ollama-palsu.local", "ollama_retries": 0, "ollama_paralel": 2, "kalibrasi_n_aturan_t": 1,
                     "kalibrasi_n_ai": 40}

        def ctx_with(answers=None, captured=None, dry=False):
            ans = list(answers or [])
            c = Ctx(root, project=proj, dry_run=dry, input_fn=(lambda p: ans.pop(0) if ans else ""),
                    print_fn=(lambda *a, **k: captured.append(a[0] if a else "")) if captured is not None else (lambda *a, **k: None))
            c.config.update(cfg_extra)
            return c

        save_master(c0, proj, base_records())
        ctx = ctx_with()

        # 1. aturan pasti tanpa kriteria
        S.jalankan(ctx, proj, "aturan")
        keps = S.muat_keputusan(proj)
        check("aturan: rendah dibuang T", keps.get("R003", {}).get("keputusan") == "T")
        check("aturan: tanpa abstrak default ditolak T", keps.get("R004", {}).get("keputusan") == "T")
        d_km, _ = S.aturan_pasti(ctx.config, rec(4, "Pulp stem cell secretome", "", "2022"), None, tanpa_abstrak="kirim_manual")
        check("aturan: pilihan kirim_manual jadi R", d_km == "R")
        check("aturan: pilihan default tanpa abstrak = tolak", S._tanya_tanpa_abstrak(Ctx(root, dry_run=True)) == "tolak_t")
        check("aturan: erratum jadi T", keps.get("R005", {}).get("keputusan") == "T")

        # 2. aturan dengan kriteria wizard: istilah sumber/konsep wajib
        (proj / "01_SCOPE" / "KRITERIA.json").write_text(json.dumps({
            "sumber": [{"label": "DPSC", "pola": r"dental pulp stem|DPSC", "jumlah": 1}],
            "konsep": [{"label": "exosome", "pola": r"exosome", "jumlah": 1}]}), encoding="utf-8")
        save_master(c0, proj, base_records() + [
            rec(8, "Bone marrow MSC secretome", "Secretome from bone marrow MSC for bone healing.", "2021"),
            rec(9, "Exosomes from DPSC", "Exosomes from dental pulp stem cells in vitro.", "2021")])
        sisa = S.jalankan_aturan(ctx, proj, tulis=True)
        check("kriteria: entri tanpa exosome/konsep wajib dibuang", S.muat_keputusan(proj).get("R008", {}).get("keputusan") == "T")
        check("kriteria: entri cocok tetap lanjut", any(r["record_id"] == "R009" for r in sisa))

        # 3. kalibrasi cepat: kolom manual identik dengan AI harus DITOLAK
        def jawab_dari(judul_ke_keputusan, captured):
            def inp(prompt):
                if "Pilih [1/2]" in prompt:
                    return "1"
                if "[y/t/r/q]" not in prompt:
                    return ""
                baris = [x for x in captured if isinstance(x, str) and re.search(r"\[\d+/\d+\] .* \| ", x)]
                judul = baris[-1].split(" | ", 1)[1]
                return judul_ke_keputusan.get(judul, "r")
            return inp
        cap = []
        ctx_c = ctx_with(captured=cap)
        # tambah sampel besar agar syarat >= 20 terpenuhi
        extra = [rec(100 + i, f"Exosomes study {i} dental pulp stem cells", f"Exosomes from dental pulp stem cells group {i}.", "2021") for i in range(25)]
        save_master(c0, proj, load_master(proj) + extra)
        judul_ai = {}
        for r in load_master(proj):
            t = (r.get("title") or "")
            a = (r.get("abstract") or "").lower()
            if "cancer" in a:
                judul_ai[t] = "t"
            elif "exosome" in a:
                judul_ai[t] = "y"
            else:
                judul_ai[t] = "r"
        ctx_c.input_fn = jawab_dari(judul_ai, cap)
        CHAT_CALLS.clear()
        lulus = S.kalibrasi_cepat(ctx_c, proj, n_ai=30, n_aturan=1)
        teks = (proj / "02_LITERATURE_MAP" / S.KALIB_HASIL).read_text(encoding="utf-8")
        check("kalibrasi: AI dipanggil pada sampel", len(CHAT_CALLS) >= 1)
        check("kalibrasi: kolom identik ditolak (TIDAK SAH)", (not lulus) and "TIDAK SAH" in teks, teks[:120])

        # 4. kalibrasi dengan beberapa perbedaan = LULUS
        judul_beda = dict(judul_ai)
        for t in list(judul_ai)[:2]:
            judul_beda[t] = "t" if judul_ai[t] != "t" else "r"
        cap2 = []
        ctx_d = ctx_with(captured=cap2)
        ctx_d.input_fn = jawab_dari(judul_beda, cap2)
        lulus2 = S.kalibrasi_cepat(ctx_d, proj, n_ai=30, n_aturan=1)
        teks2 = (proj / "02_LITERATURE_MAP" / S.KALIB_HASIL).read_text(encoding="utf-8")
        check("kalibrasi: dengan perbedaan kecil = LULUS", lulus2 is True and "STATUS: LULUS" in teks2, teks2[:160])
        cap3 = []
        ctx_q = ctx_with(captured=cap3)
        ctx_q.input_fn = lambda p: "q"
        try:
            S.kalibrasi_cepat(ctx_q, proj, n_ai=5, n_aturan=0)
            check("tombol q membatalkan", False)
        except WorkbenchError as e:
            check("tombol q membatalkan", "dibatalkan" in str(e))

        # 4b. kalibrasi AI-online: program menulis prompt, pengguna menyimpan jawaban di berkas
        cap4 = []
        ctx_o = ctx_with(captured=cap4)
        def inp_online(prompt):
            if "Pilih [1/2]" in prompt:
                return "2"
            if "Sudah diisi" in prompt:
                isi = (proj / "02_LITERATURE_MAP" / S.SAMPEL_AI_NAME).read_text(encoding="utf-8")
                ids = re.findall(r"ID: (\S+)", isi)
                baris_ai = []
                for rid in ids:
                    rr = next(x for x in load_master(proj) if x["record_id"] == rid)
                    a = (rr.get("abstract") or "").lower()
                    k = "t" if "cancer" in a else ("y" if "exosome" in a else "r")
                    baris_ai.append(f"{rid},{k}")
                (proj / "02_LITERATURE_MAP" / S.JAWAB_AI_NAME).write_text("\n".join(baris_ai) + "\n", encoding="utf-8")
                return ""
            return ""
        ctx_o.input_fn = inp_online
        lulus_o = S.kalibrasi_cepat(ctx_o, proj, n_ai=30, n_aturan=1)
        teks_o = (proj / "02_LITERATURE_MAP" / S.KALIB_HASIL).read_text(encoding="utf-8")
        check("AI-online: berkas prompt dan sampel dibuat", (proj / "02_LITERATURE_MAP" / S.PROMPT_AI_NAME).exists() and (proj / "02_LITERATURE_MAP" / S.SAMPEL_AI_NAME).exists())
        check("AI-online: referensi tercatat di hasil", "Referensi pembanding: ai_online" in teks_o, teks_o[:160])
        check("AI-online: jawaban dibaca dan dinilai", "Jumlah dinilai: " in teks_o)
        cap5 = []
        ctx_u = ctx_with(captured=cap5)
        S.uji_kecepatan(ctx_u, proj, n=2)
        teks_u = "\n".join(str(x) for x in cap5)
        check("uji: mencoba 1-4 pekerja", all(f"Pekerja={w}, thread=" in teks_u for w in (1, 2, 3, 4)), teks_u[-300:])
        check("uji: kombinasi tercepat ditampilkan", "Tercepat:" in teks_u)

        MODE["down"] = False
        # 4c. pakai ulang sampel dan label terakhir: penilaian manual tidak diminta lagi
        ditanya = []
        ctx_p = ctx_with()
        def inp_pakai(prompt):
            if "Pakai ulang" in prompt:
                return "y"
            if "[y/t/r/q]" in prompt:
                ditanya.append(prompt)
            return ""
        ctx_p.input_fn = inp_pakai
        S.kalibrasi_cepat(ctx_p, proj, n_ai=30, n_aturan=1)
        check("pakai ulang: penilaian manual tidak diminta lagi", not ditanya, str(len(ditanya)))
        # 4d. jawaban AI yang terpotong diberi alasan jelas
        MODE["trunc"] = True
        hasil_t = S.ai_nilai(ctx_p.config, "kriteria", rec(30, "x", "exosome abstrak", "2020"))
        MODE["trunc"] = False
        check("jawaban terpotong: alasan jelas", "terpotong" in hasil_t["alasan"] and hasil_t["keputusan"] == "R", hasil_t["alasan"])

        # 5. kutipan: pencocokan longgar; T tanpa kutipan cocok jadi R, Y tetap Y dengan catatan
        check("kutipan: persis cocok", S._kutipan_cocok("exosomes derived from dental pulp", "Exosomes derived from dental pulp stem cells promote"))
        check("kutipan: 80% kata cocok", S._kutipan_cocok("exosomes derived from dental pulp", "exosomes were derived from the dental pulp cells"))
        check("kutipan: kata asing ditolak", not S._kutipan_cocok("completely unrelated phrase here", "exosomes from dental pulp"))
        check("kutipan: kosong ditolak", not S._kutipan_cocok("", "abstrak"))

        # 6. AI: jawaban rusak jadi R; sambungan jaringan gagal jadi galat jelas
        ctx2 = ctx_with()
        ctx2.config.update({"screen_abstrak_maks_karakter": 900})
        recs2 = [rec(20, "Exosome test", "exosomes from dental pulp stem cells are here.", "2023")]
        save_master(ctx2, proj, load_master(proj) + recs2)
        MODE["bad_json"] = True
        S.jalankan(ctx2, proj, "ai", paksa=True)
        MODE["bad_json"] = False
        check("format jawaban rusak jadi R", S.muat_keputusan(proj).get("R020", {}).get("keputusan") == "R")

        ctx3 = ctx_with()
        MODE["down"] = True
        ctx3.config["ollama_host"] = "http://ollama-palsu.local"
        try:
            S._ollama_get(ctx3.config, "/api/tags", timeout=2)
            check("Ollama mati: galat", False)
        except WorkbenchError as e:
            check("Ollama mati: galat jelas", "Ollama tidak merespons" in str(e))

        # 7. resume dan dry-run
        CHAT_CALLS.clear()
        S.jalankan(ctx2, proj, "ai", paksa=True)
        check("resume tidak mengulang", len(CHAT_CALLS) == 0, str(len(CHAT_CALLS)))
        dctx = ctx_with(dry=True)
        n_before = len((proj / "02_LITERATURE_MAP" / S.LOG_NAME).read_text(encoding="utf-8").splitlines())
        S.jalankan(dctx, proj, "aturan")
        S.jalankan(dctx, proj, "ai", paksa=True)
        n_after = len((proj / "02_LITERATURE_MAP" / S.LOG_NAME).read_text(encoding="utf-8").splitlines())
        check("dry-run tidak menulis log", n_before == n_after)

        # 8. ekspor
        S.jalankan(ctx2, proj, "ekspor")
        _, hrows = read_csv_rows(proj / "02_LITERATURE_MAP" / S.HASIL_NAME)
        check("ekspor memuat semua entri", len(hrows) == len(load_master(proj)), str(len(hrows)))

        # 9. bar persentase tidak merusak alur
        from nrw.common import progress
        out = []
        pc = Ctx(root, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: out.append(a[0] if a else ""))
        progress(pc, 5, 10, "uji", time.monotonic() - 2)
        check("bar persentase: 50% tercetak", any("50.0%" in x for x in out), str(out))

        # 10. pengaturan kunci: nilai tidak tercetak utuh
        from nrw import keys as K
        tampil = K._maskers("abcdefghijklmnop")
        check("kunci: tampil terpotong", "mnop" in tampil and "abcdef" not in tampil, tampil)
    finally:
        S._OPENER = asli_opener
        shutil.rmtree(root, ignore_errors=True)
    gagal = [n for n, ok in RESULTS if not ok]
    print(f"\nRingkasan: LULUS {len(RESULTS)-len(gagal)} | GAGAL {len(gagal)}")
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
