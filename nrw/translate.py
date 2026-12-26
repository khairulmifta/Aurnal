"""Terjemahan istilah Indonesia -> Inggris untuk generator keyword.

- Sumber: MyMemory Translation API (gratis, tanpa API key untuk pemakaian kecil).
- Hasil disimpan di config/terjemahan_cache.json agar tidak diambil ulang.
- Ini terjemahan MESIN: setiap istilah harus diperiksa manusia sebelum dipakai untuk pencarian.
- Dry-run: hanya memakai cache, tidak ada koneksi jaringan.
- Jika gagal: istilah dicatat sebagai 'belum ada padanan' dan tidak dipaksakan.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

from .common import Ctx, now_iso, read_text_any

API = "https://api.mymemory.translated.net/get"
CACHE_NAME = "terjemahan_cache.json"
_BAD = re.compile(r"[^A-Za-z0-9\- ]")


def _cache_path(ctx: Ctx) -> Path:
    return Path(ctx.wb_dir) / "config" / CACHE_NAME


def load_cache(ctx: Ctx) -> dict:
    p = _cache_path(ctx)
    if not p.exists():
        return {}
    try:
        return json.loads(read_text_any(p))
    except Exception:
        return {}


def save_cache(ctx: Ctx, cache: dict) -> None:
    ctx.write_text(_cache_path(ctx), json.dumps(cache, ensure_ascii=False, indent=1), backup=False)


def _parse(body: bytes, term: str) -> list[str]:
    data = json.loads(body.decode("utf-8", "replace"))
    out = (data.get("responseData") or {}).get("translatedText") or ""
    out = out.strip().lower()
    if not out or out == term.lower() or _BAD.search(out) or len(out) > 60:
        return []
    return [out]


def lookup(ctx: Ctx, terms: Iterable[str]) -> dict:
    """Kembalikan {istilah: [padanan Inggris]} (kosong jika tidak ada). Istilah dalam huruf kecil."""
    cache = load_cache(ctx)
    result: dict[str, list[str]] = {}
    online = bool(ctx.config.get("terjemahan_online", True)) and not ctx.dry_run
    changed = False
    for raw in dict.fromkeys(t.lower() for t in terms):
        if raw in cache:
            if cache[raw].get("en"):
                result[raw] = cache[raw]["en"]
            continue
        if not online:
            continue
        params = {"q": raw, "langpair": "id|en"}
        if ctx.config.get("contact_email"):
            params["de"] = ctx.config["contact_email"]
        status, _ct, body, _u, err = ctx.http_get(API, params, timeout=10, retries=1, accept="application/json")
        en: list[str] = []
        note = ""
        if err or status != 200:
            note = f"gagal: {err or status}"
        else:
            try:
                en = _parse(body, raw)
            except Exception as e:  # respons tidak terduga
                note = f"respons tidak dikenali: {e}"
        if en:  # hanya hasil berhasil yang disimpan; kegagalan dicoba lagi pada run berikutnya
            cache[raw] = {"en": en, "sumber": "MyMemory (terjemahan mesin)", "waktu": now_iso(), "catatan": ""}
            changed = True
            result[raw] = en
        ctx.log("translate", term=raw, ok=bool(en), note=note)
    if changed:
        save_cache(ctx, cache)
    return result
