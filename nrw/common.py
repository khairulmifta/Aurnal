# -*- coding: utf-8 -*-
"""Utilitas bersama: konteks eksekusi, log, dry-run, backup, jaringan aman, pencarian executable."""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import threading
import urllib.request
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import NAMA, __version__

_LOG_LOCK = threading.Lock()

PROJECT_PREFIX = "Jurnal Review - "
PREFIX_LAMA = ("Jurnal Narrative Review - ",)                            # proyek dari versi 1.0 tetap dikenali
JENIS = {"sistematis": ("tinjauan sistematis", "systematic review"), "cakupan": ("tinjauan cakupan (scoping review)", "scoping review"),
         "naratif": ("tinjauan naratif", "narrative review")}
PROTECTED_DIR_NAMES = {"Acuan Format", "Guideline Narrative Review"}   # folder acuan milik pengguna, bila ada di folder proyek
TEMPLATES = "templates"                                                 # acuan bawaan di folder sistem
KONFIG = Path("config") / "aurnal_config.json"                          # bawaan, ikut dibagikan
LOKAL = Path("config") / "lokal.json"                                   # milik komputer ini, tidak dibagikan


class WorkbenchError(Exception):
    """Kesalahan yang aman ditampilkan kepada pengguna tanpa traceback."""


def now_iso() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def stamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def slugify(text: str, maxlen: int = 60, default: str = "topik-baru") -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > maxlen:
        s = s[:maxlen].strip("-")
    return s or default


def safe_filename(text: str, maxlen: int = 80) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._-")
    return (s[:maxlen] or "file")


def sha256_file(path: Path, limit: Optional[int] = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        remaining = limit
        while True:
            chunk = f.read(1 << 20 if remaining is None else min(1 << 20, remaining))
            if not chunk:
                break
            h.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
                if remaining <= 0:
                    break
    return h.hexdigest()


def read_text_any(path: Path) -> str:
    """Baca teks dengan deteksi encoding sederhana (UTF-8 dengan/ tanpa BOM, lalu cp1252)."""
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            if enc == "utf-16" and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1252", errors="replace")


class Ctx:
    """Konteks eksekusi: dry-run, log, I/O interaktif yang dapat disuntik (untuk pengujian)."""

    def __init__(
        self,
        root: Path,
        project: Optional[Path] = None,
        dry_run: bool = False,
        input_fn: Callable[[str], str] = input,
        print_fn: Callable[..., None] = print,
        open_url_fn: Optional[Callable[[str], bool]] = None,
        http_get: Optional[Callable[..., tuple]] = None,
        quiet: bool = False,
    ):
        self.root = Path(root).resolve()
        self.project = Path(project).resolve() if project else None
        self.dry_run = dry_run
        self.input_fn = input_fn
        self.print_fn = print_fn
        self.open_url_fn = open_url_fn
        self._http_get = http_get
        self.quiet = quiet
        self.run_id = stamp()
        self.wb_dir = Path(__file__).resolve().parent.parent
        self.written: list[Path] = []
        self.config = load_config(self.wb_dir)
        self._robots_cache: dict[str, object] = {}

    # ---- keluaran konsol ----
    def say(self, msg: str = "") -> None:
        if not self.quiet:
            self.print_fn(msg)

    def ask(self, prompt: str) -> str:
        return self.input_fn(prompt)

    # ---- log ----
    @property
    def log_dir(self) -> Path:
        if self.project:
            return self.project / "10_QA"
        return self.wb_dir / "logs"

    def log(self, event: str, **kw) -> None:
        with _LOG_LOCK:
            self._log_impl(event, **kw)

    def _log_impl(self, event: str, **kw) -> None:
        rec = {"time": now_iso(), "run": self.run_id, "event": event, "dry_run": self.dry_run, **kw}
        if self.dry_run:
            self.say(f"[DRY-RUN][log] {event} {json.dumps(kw, ensure_ascii=False)[:300]}")
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with open(self.log_dir / "workbench_log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # ---- proteksi & penulisan aman ----
    def is_protected(self, path: Path) -> bool:
        p = Path(path).resolve()
        for d in [self.root / name for name in PROTECTED_DIR_NAMES] + [self.wb_dir / TEMPLATES]:
            d = d.resolve()
            try:
                p.relative_to(d)
                return True
            except ValueError:
                pass
        return False

    def _check_writable(self, path: Path) -> None:
        if self.is_protected(path):
            raise WorkbenchError(f"Menulis ke folder acuan dilarang: {path}")

    def archive_dir(self, path: Optional[Path] = None) -> Path:
        """Cadangan berkas sistem disimpan di folder sistem, cadangan berkas proyek di proyeknya."""
        if path is not None and self.wb_dir in Path(path).resolve().parents:
            return self.wb_dir / "logs" / "cadangan" / self.run_id
        base = self.project if self.project else self.root
        return base / "ARCHIVE" / "backup_otomatis" / self.run_id

    def backup_existing(self, path: Path) -> Optional[Path]:
        path = Path(path)
        if not path.exists():
            return None
        dest = self.archive_dir(path) / path.name
        if self.dry_run:
            self.say(f"[DRY-RUN] backup {path} -> {dest}")
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        self.log("backup", src=str(path), dest=str(dest))
        return dest

    def archive_move(self, path: Path, label: str = "riwayat") -> Optional[Path]:
        """Pindahkan berkas lama ke ARCHIVE/<label>_<run_id>/ (tidak dihapus). Dipakai sebelum berkas yang dibuat ulang ditulis."""
        path = Path(path)
        if not path.exists():
            return None
        base = self.project if self.project else self.root
        dest = base / "ARCHIVE" / f"{label}_{self.run_id}" / path.name
        if self.dry_run:
            self.say(f"[DRY-RUN] arsipkan {path} -> {dest}")
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest = self.unique_path(dest)
        shutil.move(str(path), str(dest))
        self.log("arsip", src=str(path), dest=str(dest))
        self.say(f"Versi lama diarsipkan: {dest}")
        return dest

    def write_text(self, path: Path, content: str, encoding: str = "utf-8", backup: bool = True) -> Optional[Path]:
        """Tulis teks. Bila file sudah ada, file lama dicadangkan ke ARCHIVE dahulu."""
        path = Path(path)
        self._check_writable(path)
        if self.dry_run:
            self.say(f"[DRY-RUN] akan menulis {path} ({len(content)} karakter)")
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        if backup and path.exists():
            self.backup_existing(path)
        with open(path, "w", encoding=encoding, newline="") as f:
            f.write(content)
        self.written.append(path)
        self.log("write", path=str(path), chars=len(content))
        return path

    def write_bytes(self, path: Path, data: bytes, backup: bool = True) -> Optional[Path]:
        path = Path(path)
        self._check_writable(path)
        if self.dry_run:
            self.say(f"[DRY-RUN] akan menulis {path} ({len(data)} byte)")
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        if backup and path.exists():
            self.backup_existing(path)
        path.write_bytes(data)
        self.written.append(path)
        self.log("write", path=str(path), bytes=len(data))
        return path

    def write_csv(self, path: Path, header: list[str], rows: Iterable[dict], bom: bool = True) -> Optional[Path]:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=header, extrasaction="ignore", lineterminator="\r\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in header})
        return self.write_text(path, buf.getvalue(), encoding="utf-8-sig" if bom else "utf-8")

    def unique_path(self, path: Path) -> Path:
        """Jalur baru yang tidak menimpa apa pun (untuk DOCX/PDF)."""
        path = Path(path)
        if not path.exists():
            return path
        i = 2
        while True:
            cand = path.with_name(f"{path.stem}_v{i}{path.suffix}")
            if not cand.exists():
                return cand
            i += 1

    def mkdir(self, path: Path) -> None:
        self._check_writable(Path(path))
        if self.dry_run:
            self.say(f"[DRY-RUN] akan membuat folder {path}")
            return
        Path(path).mkdir(parents=True, exist_ok=True)

    def copy_file(self, src: Path, dst: Path) -> Optional[Path]:
        self._check_writable(Path(dst))
        if self.dry_run:
            self.say(f"[DRY-RUN] akan menyalin {src} -> {dst}")
            return None
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        if Path(dst).exists():
            dst = self.unique_path(Path(dst))
        shutil.copy2(src, dst)
        self.written.append(Path(dst))
        self.log("copy", src=str(src), dst=str(dst))
        return Path(dst)

    # ---- jaringan ----
    def user_agent(self) -> str:
        mail = os.environ.get("NRW_CONTACT_EMAIL") or self.config.get("contact_email") or ""
        base = f"{NAMA}/{__version__} (local research tool"
        return base + (f"; mailto:{mail})" if mail else ")")

    def contact_email(self) -> str:
        return os.environ.get("NRW_CONTACT_EMAIL") or self.config.get("contact_email") or ""

    def http_get(self, url: str, params: Optional[dict] = None, timeout: Optional[int] = None,
                 retries: Optional[int] = None, accept: str = "application/json", max_bytes: int = 120 * 1024 * 1024,
                 headers: Optional[dict] = None) -> tuple:
        """Kembalikan (status, content_type, body_bytes, final_url, error). Timeout dan retry terbatas."""
        if self._http_get:
            return self._http_get(url, params)
        timeout = timeout or int(self.config.get("http_timeout_s", 30))
        retries = self.config.get("http_retries", 2) if retries is None else retries
        full = url + (("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True) if params else "")
        last_err = ""
        for attempt in range(retries + 1):
            req = urllib.request.Request(full, headers={"User-Agent": self.user_agent(), "Accept": accept, **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read(max_bytes + 1)
                    if len(body) > max_bytes:
                        return (resp.status, resp.headers.get("Content-Type", ""), b"", resp.geturl(), "terlalu besar")
                    return (resp.status, resp.headers.get("Content-Type", ""), body, resp.geturl(), "")
            except urllib.error.HTTPError as e:
                status = e.code
                try:
                    body = e.read(200000)
                except Exception:
                    body = b""
                if status in (429, 503) and attempt < retries:
                    wait = min(int(e.headers.get("Retry-After", "5") or 5), 20) if e.headers else 5
                    time.sleep(wait)
                    last_err = f"HTTP {status}"
                    continue
                return (status, e.headers.get("Content-Type", "") if e.headers else "", body, full, f"HTTP {status}")
            except Exception as e:  # noqa: BLE001 - jaringan: semua error dicatat
                last_err = f"{type(e).__name__}: {e}"
                if attempt < retries:
                    time.sleep(1.5 * (attempt + 1))
        return (0, "", b"", full, last_err)

    def open_url(self, url: str) -> bool:
        if self.dry_run:
            self.say(f"[DRY-RUN] akan membuka browser default: {url}")
            return False
        if self.open_url_fn:
            return bool(self.open_url_fn(url))
        try:
            if os.name == "nt":
                os.startfile(url)  # type: ignore[attr-defined]  # setara Start-Process: browser default
                return True
            import webbrowser
            return webbrowser.open(url)
        except Exception as e:  # noqa: BLE001
            self.say(f"Tidak dapat membuka browser otomatis ({e}). Salin URL ini secara manual: {url}")
            return False


# ---------------------------------------------------------------- konfigurasi
DEFAULT_CONFIG = {
    "contact_email": "",
    "http_timeout_s": 30,
    "http_retries": 2,
    "max_download_mb": 80,
    "respect_robots_txt": True,
    "rows_per_query": 100,
    "paralel_per_sumber": 3,
    "similarity_phrase_words": 10,
    "similarity_ngram": 4,
    "extract_ocr_min_chars_per_page": 60,
    "decimal_comma": True,
}


def baca_lokal(wb_dir: Path) -> dict:
    """Pengaturan komputer ini (config/lokal.json). Kosong bila belum ada atau rusak."""
    try:
        data = json.loads(read_text_any(Path(wb_dir) / LOKAL))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def load_config(wb_dir: Path) -> dict:
    """Bawaan program, lalu config/aurnal_config.json, lalu config/lokal.json."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        cfg.update(json.loads(read_text_any(Path(wb_dir) / KONFIG)))
    except (ValueError, OSError):
        pass
    cfg.update(baca_lokal(wb_dir))
    return cfg


# ---------------------------------------------------------------- executable finder
_EXTRA_WIN_DIRS = [
    r"C:\Program Files\poppler\Library\bin", r"C:\Program Files\poppler\bin", r"C:\poppler\Library\bin",
    r"C:\poppler\bin", r"C:\Program Files\Tesseract-OCR", r"C:\Program Files (x86)\Tesseract-OCR",
    r"C:\Program Files\LibreOffice\program", r"C:\Program Files (x86)\LibreOffice\program",
]


def find_exe(name: str, wb_dir: Optional[Path] = None) -> Optional[str]:
    """Cari executable di PATH, folder tools di folder sistem, dan lokasi instalasi Windows umum."""
    p = shutil.which(name)
    if p:
        return p
    cands = []
    if wb_dir:
        t = Path(wb_dir) / "tools"
        if t.exists():
            for sub in [t] + [d for d in t.glob("**/bin") if d.is_dir()] + [d for d in t.iterdir() if d.is_dir()]:
                cands.append(str(sub))
    if os.name == "nt":
        cands += _EXTRA_WIN_DIRS
        for pat in (r"C:\Program Files\gs", r"C:\Program Files (x86)\gs"):
            g = Path(pat)
            if g.exists():
                cands += [str(d / "bin") for d in sorted(g.glob("gs*"), reverse=True)]
        for pat in (r"C:\Program Files\poppler*", r"C:\Program Files\Poppler*"):
            for d in Path("C:/Program Files").glob(pat.split("\\")[-1]):
                cands += [str(d / "Library" / "bin"), str(d / "bin")]
    for d in cands:
        for ext in ("", ".exe", ".cmd", ".bat"):
            fp = Path(d) / (name + ext)
            if fp.exists() and fp.is_file():
                return str(fp)
    return None


def modul_pdf():
    """PyMuPDF, atau None bila belum terpasang. Nama modul lamanya (fitz) dipakai hanya sebagai cadangan."""
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz  # type: ignore
            return fitz
        except ImportError:
            return None


def py_module_available(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


# ---------------------------------------------------------------- proyek
def _terakhir_dipakai(d: Path) -> float:
    """Waktu catatan terakhir di log, atau berkas terbaru di proyek. Tanggal folder tidak dipakai karena berubah saat proyek disalin."""
    log = d / "10_QA" / "workbench_log.jsonl"
    if log.is_file():
        return log.stat().st_mtime
    return max((f.stat().st_mtime for f in d.iterdir() if f.is_file()), default=d.stat().st_mtime)


def nama_pendek(p: Path) -> str:
    """Nama proyek tanpa awalan folder."""
    return next((p.name[len(a):] for a in (PROJECT_PREFIX, *PREFIX_LAMA) if p.name.startswith(a)), p.name)


def jenis_review(p: Path) -> str:
    """'sistematis', 'cakupan', atau 'naratif'. Proyek lama tanpa keterangan dianggap sistematis."""
    try:
        j = json.loads(read_text_any(Path(p) / "PROJECT_MANIFEST.json")).get("jenis_review", "")
    except (OSError, ValueError, AttributeError):
        j = ""
    return j if j in JENIS else "sistematis"


def list_projects(root: Path) -> list[Path]:
    root = Path(root)
    if not root.is_dir():
        return []
    items = [d for d in root.iterdir() if d.is_dir() and d.name.startswith((PROJECT_PREFIX.strip(), *(x.strip() for x in PREFIX_LAMA)))]
    return sorted(items, key=_terakhir_dipakai, reverse=True)


def read_csv_rows(path: Path) -> tuple[list[str], list[dict]]:
    text = read_text_any(path)
    first = text.splitlines()[0] if text.strip() else ""
    delim = max([",", ";", "\t"], key=lambda d: first.count(d))
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    rows = [dict(r) for r in reader]
    return [h for h in (reader.fieldnames or [])], rows


def md_escape_cell(s: object) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def md_table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(md_escape_cell(c) for c in r) + " |")
    return "\n".join(out)


def _fmt_durasi(detik: float) -> str:
    detik = max(0, int(detik))
    if detik < 60:
        return f"{detik} dtk"
    if detik < 3600:
        return f"{detik // 60} m {detik % 60:02d} dtk"
    return f"{detik // 3600} j {(detik % 3600) // 60:02d} m"


def progress(ctx, done: int, total: int, label: str = "", start: float = None) -> None:
    """Bar persentase satu baris (diperbarui di tempat). Diam bila mode senyap atau total 0."""
    if ctx.quiet or total <= 0:
        return
    frac = min(1.0, done / total)
    lebar = 30
    isi = int(frac * lebar)
    el = (time.monotonic() - start) if start else 0.0
    sisa = (el / done * (total - done)) if (start and done) else 0.0
    from .ui import warnai
    bar = warnai("#" * isi, "hijau") + "-" * (lebar - isi)
    ctx.print_fn(f"\r[{bar}] {frac * 100:5.1f}%  {done}/{total}  {label}  sisa ~{_fmt_durasi(sisa)}   ",
                 end="", flush=True)
    if done >= total:
        ctx.print_fn("", flush=True)

