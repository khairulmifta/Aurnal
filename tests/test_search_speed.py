# -*- coding: utf-8 -*-
"""Uji percepatan pencarian: cache, Zenodo nonaktif, Semantic Scholar tanpa mundur, waktu log per permintaan."""
import json, shutil, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from nrw import search as Sx  # noqa: E402
from nrw import project as P  # noqa: E402
from nrw.common import Ctx  # noqa: E402

RES = []
def check(n, ok, d=""):
    RES.append((n, bool(ok))); print(("LULUS " if ok else "GAGAL ") + n + ("" if ok else f" | {d}"))

def main():
    root = Path(tempfile.mkdtemp(prefix="spd_"))
    try:
        c0 = Ctx(root, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None)
        proj = P.create_project(c0, "uji cepat")
        calls = []
        def fake(url, params=None, **kw):
            calls.append(url); time.sleep(0.02)
            return 200, "application/json", json.dumps({"hits": {"hits": []}, "data": []}).encode(), url, ""
        ctx = Ctx(root, project=proj, dry_run=False, input_fn=lambda p: "", print_fn=lambda *a, **k: None, http_get=fake)
        ctx.config.update({"cache_pencarian_hari": 7})
        Sx._gate = lambda src: None
        _real_sleep = time.sleep
        Sx.time.sleep = lambda s: None if s == 0 else _real_sleep(min(s, 0.05))
        # cache: panggilan kedua tidak menyentuh jaringan
        Sx._get(ctx, "https://x.test/a", {"q": "1"})
        Sx._get(ctx, "https://x.test/a", {"q": "1"})
        check("cache: permintaan kedua dari cache", len(calls) == 1, str(len(calls)))
        Sx._get(ctx, "https://x.test/a", {"q": "2"})
        check("cache: parameter beda = permintaan baru", len(calls) == 2)
        cdir = proj / "10_QA" / "cache_pencarian"
        check("cache: file tersimpan", len(list(cdir.glob("*.json"))) == 2)
        # cache mati
        ctx.config["cache_pencarian_hari"] = 0
        Sx._get(ctx, "https://x.test/a", {"q": "1"})
        check("cache mati: selalu ke jaringan", len(calls) == 3)
        ctx.config["cache_pencarian_hari"] = 7
        # respons non-200 tidak di-cache
        def bad(url, params=None, **kw):
            calls.append("bad"); return 429, "", b"", url, "HTTP 429"
        ctx.http_get = bad
        Sx._get(ctx, "https://x.test/b", {"q": "9"}); Sx._get(ctx, "https://x.test/b", {"q": "9"})
        check("429 tidak di-cache", sum(1 for c in calls if c == "bad") == 2)
        # Semantic Scholar tanpa kunci: satu percobaan
        ctx.http_get = lambda url, params=None, **kw: (calls.append("s2") or (429, "", b"", url, "HTTP 429"))
        import os
        os.environ.pop("SEMANTIC_SCHOLAR_API_KEY", None)
        calls.clear(); Sx.search_semanticscholar(ctx, "exosome", 10, None, None, "", "any")
        check("S2 tanpa kunci: satu permintaan saja", calls.count("s2") == 1, str(calls))
        os.environ["SEMANTIC_SCHOLAR_API_KEY"] = "uji"
        calls.clear(); Sx.search_semanticscholar(ctx, "exosome", 10, None, None, "", "any")
        check("S2 dengan kunci: mundur bertahap (4 percobaan)", calls.count("s2") == 4, str(calls))
        os.environ.pop("SEMANTIC_SCHOLAR_API_KEY", None)
        # Zenodo nonaktif: run_search sungguhan, Zenodo tidak boleh muncul di log
        import time as _tm
        def _lambat(url, params=None, **kw):
            _tm.sleep(0.01 + 0.04 * __import__("random").random())  # jeda acak agar stempel waktu berbeda
            return fake(url, params, **kw)
        ctx.http_get = _lambat; calls.clear()
        ctx.config["sumber_nonaktif"] = ["Zenodo"]
        ctx.config["paralel_per_sumber"] = 2
        out = Sx.run_search(ctx, proj, queries=["exosome dental pulp", "exosome periodontal"], sources=["Zenodo", "DOAJ", "Crossref"])
        srcs = {r["source"] for r in out["log"]}
        check("run_search: Zenodo tidak dijalankan", "Zenodo" not in srcs, str(srcs))
        check("run_search: DOAJ dan Crossref jalan", {"DOAJ", "Crossref"} <= srcs, str(srcs))
        waktu = [r["time"] for r in out["log"]]
        check("log: waktu per permintaan berbeda (milidetik)", len(set(waktu)) > 1, str(set(waktu)))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    g = [n for n, ok in RES if not ok]
    print(f"\nRingkasan: LULUS {len(RES)-len(g)} | GAGAL {len(g)}")
    return 0 if not g else 1

if __name__ == "__main__":
    sys.exit(main())
