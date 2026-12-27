# -*- coding: utf-8 -*-
"""Matriks ekstraksi F26b: CSV kanonik, input XLSX, validasi, ringkasan, dan penyusunan 7 kolom tabel publikasi."""
from __future__ import annotations

import csv
import io
import json
import re
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .common import Ctx, WorkbenchError, md_table, read_text_any, now_iso
from . import xlsxmini

SCHEMA = ["TABLE_ID", "ROW_ID", "STUDY_ID", "PENULIS_TAHUN", "MODEL_STUDI", "SAMPEL_N", "INTERVENSI", "DOSIS_DURASI",
          "PEMBANDING", "PARAMETER", "SATUAN", "NILAI_SAMPEL", "NILAI_PEMBANDING", "P_VALUE", "SIGNIFIKANSI",
          "RESULT_TYPE", "HASIL_DESKRIPTIF", "LOKASI_SUMBER", "STATUS_VERIFIKASI", "CATATAN_TABEL"]
EXTRA_OPTIONAL = ["NOMOR_REFERENSI"]
REQUIRED_ALWAYS = ["TABLE_ID", "ROW_ID", "STUDY_ID", "PENULIS_TAHUN", "MODEL_STUDI", "SAMPEL_N", "INTERVENSI",
                   "PEMBANDING", "PARAMETER", "RESULT_TYPE", "LOKASI_SUMBER"]
HEADERS_7 = ["Penulis, tahun", "Model studi", "Sampel (n)", "Intervensi (dosis, durasi)", "Pembanding",
             "Parameter uji (satuan)", "Hasil (Sampel vs Pembanding)"]
WIDTHS_7 = [862, 841, 1151, 1499, 1100, 1247, 1941]  # jumlah 8641 dxa, dari jurnal acuan Skeleton
META_HEADER = ["TABLE_ID", "JUDUL", "SINGKATAN", "CATATAN"]

NR_TOKENS = {"nr", "n/r", "not reported", "tidak dilaporkan"}
NA_TOKENS = {"na", "n/a", "not applicable"}
RESULT_TYPE_MAP = {"numeric": "numeric", "numerik": "numeric", "angka": "numeric", "num": "numeric",
                   "descriptive": "descriptive", "deskriptif": "descriptive", "desk": "descriptive", "desc": "descriptive"}
STATUS_MAP = {
    "verified": "verified", "terverifikasi": "verified", "verified_text": "verified", "verified_table": "verified",
    "verified_figure": "verified", "ok": "verified", "sudah diverifikasi": "verified",
    "unverified": "unverified", "belum diverifikasi": "unverified", "belum": "unverified", "draft": "unverified",
    "needs_check": "needs_check", "perlu cek": "needs_check", "perlu_cek": "needs_check", "cek": "needs_check",
    "perlu dicek": "needs_check",
    "graph_estimate": "graph_estimate", "graph": "graph_estimate", "dari grafik": "graph_estimate",
    "estimasi grafik": "graph_estimate", "dibaca dari grafik": "graph_estimate",
}
SIG_MAP = {"signifikan": "signifikan", "sig": "signifikan", "s": "signifikan", "ya": "signifikan", "yes": "signifikan", "*": "signifikan",
           "tidak signifikan": "tidak signifikan", "ns": "tidak signifikan", "tidak": "tidak signifikan", "no": "tidak signifikan",
           "t": "tidak signifikan", "n.s.": "tidak signifikan",
           "na": "NA", "nr": "NR"}
LATIN_ITALIC = re.compile(r"\b(in vitro|in vivo|ex vivo|in silico|in situ)\b", re.I)


@dataclass
class Issue:
    level: str  # ERROR | WARN | INFO
    code: str
    message: str
    table_id: str = ""
    row_id: str = ""
    field: str = ""

    def fmt(self) -> str:
        loc = "/".join(x for x in (self.table_id, self.row_id, self.field) if x)
        return f"[{self.level}] {self.code}{' @ ' + loc if loc else ''}: {self.message}"


@dataclass
class Matrix:
    rows: list[dict]
    meta: dict
    issues: list[Issue] = field(default_factory=list)
    extra_columns: list[str] = field(default_factory=list)
    source: str = ""

    @property
    def errors(self):
        return [i for i in self.issues if i.level == "ERROR"]

    @property
    def warnings(self):
        return [i for i in self.issues if i.level == "WARN"]


# ------------------------------------------------------------------ pembacaan
def norm_header(h: str) -> str:
    return re.sub(r"[\s]+", "_", (h or "").strip().upper())


def _rows_from_grid(grid: list[list[str]], issues: list[Issue], where: str) -> tuple[list[str], list[dict]]:
    grid = [r for r in grid if any(str(c).strip() for c in r)]
    if not grid:
        raise WorkbenchError(f"{where}: tidak ada data (berkas kosong).")
    header = [norm_header(h) for h in grid[0]]
    out = []
    for r in grid[1:]:
        d = {}
        for i, h in enumerate(header):
            if not h:
                continue
            v = r[i] if i < len(r) else ""
            d[h] = v
        out.append(d)
    return header, out


def read_meta_csv(path: Path) -> dict:
    text = read_text_any(path)
    first = text.splitlines()[0] if text.strip() else ""
    delim = max([",", ";", "\t"], key=lambda d: first.count(d))
    meta = {}
    for r in csv.DictReader(io.StringIO(text), delimiter=delim):
        r = {norm_header(k): (v or "").strip() for k, v in r.items() if k}
        if r.get("TABLE_ID"):
            meta[r["TABLE_ID"]] = {"judul": r.get("JUDUL", ""), "singkatan": r.get("SINGKATAN", ""), "catatan": r.get("CATATAN", "")}
    return meta


def load_matrix(path: Path, meta_path: Optional[Path] = None, sheet: Optional[str] = None, decimal_comma: bool = True) -> Matrix:
    path = Path(path)
    if not path.exists():
        raise WorkbenchError(f"Berkas tidak ditemukan: {path}")
    issues: list[Issue] = []
    meta: dict = {}
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        sheets = xlsxmini.list_sheets(path)
        main = sheet or next((s for s in sheets if s.upper().startswith("EKSTRAKSI")), sheets[0])
        _, grid = xlsxmini.read_xlsx(path, main, decimal_comma=decimal_comma)
        header, rows = _rows_from_grid(grid, issues, f"{path.name}[{main}]")
        metas = next((s for s in sheets if s.upper().startswith("META")), None)
        if metas:
            _, mg = xlsxmini.read_xlsx(path, metas, decimal_comma=False)
            mh, mr = _rows_from_grid(mg, issues, f"{path.name}[{metas}]")
            for r in mr:
                if r.get("TABLE_ID", "").strip():
                    meta[r["TABLE_ID"].strip()] = {"judul": r.get("JUDUL", "").strip(), "singkatan": r.get("SINGKATAN", "").strip(), "catatan": r.get("CATATAN", "").strip()}
        issues.append(Issue("INFO", "XLSX_SUMBER", f"Input XLSX lembar '{main}'; nilai sel numerik dikonversi ke teks. Format sel nilai sebaiknya Teks agar angka seperti 59,0 tidak berubah."))
    elif suffix in (".csv", ".txt", ".tsv"):
        text = read_text_any(path)
        first = text.splitlines()[0] if text.strip() else ""
        delim = max([",", ";", "\t"], key=lambda d: first.count(d))
        if delim != ",":
            issues.append(Issue("INFO", "DELIMITER", f"Pemisah kolom terdeteksi '{'TAB' if delim == chr(9) else delim}' (umum pada Excel regional Indonesia); CSV bersih akan memakai koma."))
        grid = list(csv.reader(io.StringIO(text), delimiter=delim))
        header, rows = _rows_from_grid(grid, issues, path.name)
        mp = meta_path or path.with_name(path.stem + "_META_TABEL.csv")
        if Path(mp).exists():
            meta = read_meta_csv(Path(mp))
    else:
        raise WorkbenchError(f"Format tidak didukung: {suffix} (gunakan .csv atau .xlsx)")
    if meta_path and suffix in (".xlsx", ".xlsm") and Path(meta_path).exists():
        meta.update(read_meta_csv(Path(meta_path)))
    missing = [c for c in SCHEMA if c not in header]
    if missing:
        raise WorkbenchError("Kolom skema F26b tidak lengkap. Hilang: " + ", ".join(missing) +
                             ". Gunakan template dari menu (table-template) atau templates/TEMPLATE_EKSTRAKSI_TABEL_F26B.csv.")
    extras = [h for h in header if h and h not in SCHEMA]
    cleaned = []
    for i, r in enumerate(rows, start=2):
        tid = (r.get("TABLE_ID") or "").strip()
        if tid.startswith("#"):
            continue
        for k, v in list(r.items()):
            v = "" if v is None else str(v)
            if re.search(r"[\r\n]", v):
                issues.append(Issue("WARN", "BARIS_BARU", "Sel berisi pemisah baris; diganti spasi.", tid, r.get("ROW_ID", ""), k))
                v = re.sub(r"\s*[\r\n]+\s*", " ", v)
            r[k] = re.sub(r"[ \t\u00a0]+", " ", v).strip()
        r["_line"] = i
        cleaned.append(r)
    if not cleaned:
        raise WorkbenchError("Matriks tidak berisi baris data.")
    return Matrix(rows=cleaned, meta=meta, issues=issues, extra_columns=extras, source=str(path))


# ------------------------------------------------------------------ pembantu nilai
def is_nr(v: str) -> bool:
    return (v or "").strip().lower() in NR_TOKENS


def is_na(v: str) -> bool:
    return (v or "").strip().lower() in NA_TOKENS


_PANGKAT = str.maketrans("0123456789-", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b")
_BALIK = {v: k for k, v in ((chr(k), chr(v)) for k, v in _PANGKAT.items())}
_ILMIAH = re.compile(r"(\d+(?:[.,]\d+)?)\s*[x\u00d7*\u00b7]\s*10\s*\^?\s*[-\u2212\u2013\u2010]\s*(\d{1,3})", re.I)
_ILMIAH_E = re.compile(r"(\d+(?:[.,]\d+)?)e[-\u2212](\d{1,3})", re.I)


def rapikan_p(raw: str) -> str:
    """Bentuk baku nilai p dari berbagai penulisan artikel. Nilainya tidak diubah; yang bertentangan dikembalikan apa adanya.
    'Sig. 0.671 (p>0.05)' -> '=0.671'; '6.87 x 10-18' -> '=6.87\u00d710\u207b\u00b9\u2078'; '0.000' -> '<0.001'."""
    s = re.sub(r"\s+", " ", (raw or "").strip())
    s = "".join(_BALIK.get(c, c) for c in s)
    m = _ILMIAH.search(s) or _ILMIAH_E.search(s)
    if m:
        op = re.search(r"[<>=\u2264\u2265]", s[:m.start()])
        return f"{op.group(0) if op else '='}{m.group(1)}\u00d710{('-' + m.group(2)).translate(_PANGKAT)}"
    t = re.sub(r"(?i)\b(?:p|sig(?:nifikansi|nificance)?|nilai|values?|asymp|exact|2-tailed)\b\.?|-(?=\s*value)", " ", s)
    m = re.fullmatch(r"\s*([<>=\u2264\u2265]?)\s*(\d*[.,]\d+)\s*(?:\(\s*([<>\u2264\u2265])\s*(0?[.,]\d+)\s*\))?\s*[*.]*\s*", re.sub(r"\(\s+", "(", t))
    if not m:
        return s
    op, num, op2, batas = m.groups()
    v = float("0" + num.replace(",", ".") if num[0] in ".," else num.replace(",", "."))
    if op2:
        b = float("0" + batas.replace(",", ".") if batas[0] in ".," else batas.replace(",", "."))
        if (op2 in "<\u2264" and v > b) or (op2 in ">\u2265" and v < b):
            return s                                              # '0.000 (P>0.05)': bertentangan, harus dilihat orang
    if v == 0 and op in ("", "=", "<", "\u2264"):
        return "<0." + "0" * (len(num) - num.replace(",", ".").index(".") - 2) + "1"      # jumlah desimal mengikuti artikelnya
    if m := re.fullmatch(r"0?[.,]0{5,}([1-9])(\d*)", num):          # 0.00000000687: ditulis sebagai pangkat supaya terbaca
        n = len(num) - num.replace(",", ".").index(".") - 1 - len(m.group(2))
        return f"{op or '='}{m.group(1)}{',' + m.group(2) if m.group(2) else ''}\u00d710{('-' + str(n)).translate(_PANGKAT)}"
    return f"{op or '='}{num}"


def parse_p(raw: str):
    """Kembalikan (kategori, op, angka_str_dengan_koma, nilai_float). kategori: value|NA|NR|blank|invalid.
    Operator dikembalikan apa adanya (<, >, =, ≤, ≥); angka tanpa operator dianggap '='."""
    s = rapikan_p(raw)
    if not s:
        return ("blank", "", "", None)
    low = s.lower().replace(" ", "")
    if low in NA_TOKENS:
        return ("NA", "", "", None)
    if low in NR_TOKENS:
        return ("NR", "", "", None)
    m = re.fullmatch(r"([<>=≤≥]?)(\d+(?:[.,]\d+)?)\u00d710([\u2070\u00b9\u00b2\u00b3\u2074-\u2079\u207b]+)", low)
    if m:
        return ("value", m.group(1) or "=", f"{m.group(2).replace('.', ',')}\u00d710{m.group(3)}", float(m.group(2).replace(",", ".")) * 10.0 ** int("".join(_BALIK[c] for c in m.group(3))))
    low = re.sub(r"^p(?=[<>=≤≥])", "", low)
    low = low.replace("<=", "≤").replace(">=", "≥")
    m = re.fullmatch(r"(≤|≥|<|>|=)?(\d*[.,]?\d+)", low)
    if not m:
        return ("invalid", "", s, None)
    op = m.group(1) or "="
    num = m.group(2).replace(".", ",")
    try:
        val = float(m.group(2).replace(",", "."))
    except ValueError:
        return ("invalid", "", s, None)
    return ("value", op, num, val)


def p_display(raw: str) -> str:
    cat, op, num, _ = parse_p(raw)
    if cat == "value":
        return f"p{op}{num}"
    if cat in ("NA", "NR"):
        return f"p {cat}"
    return ""


def sig_from_p(raw: str) -> Optional[str]:
    """Kesimpulan mekanis ambang 0,05 dari nilai p yang tertulis; None bila tak dapat disimpulkan."""
    cat, op, _, val = parse_p(raw)
    if cat != "value":
        return None
    if op in ("<", "≤"):
        return "signifikan" if val <= 0.05 else None
    if op == "=":
        return "signifikan" if val < 0.05 else ("tidak signifikan" if val > 0.05 else None)
    if op in (">", "≥"):
        return "tidak signifikan" if val >= 0.05 else None
    return None


# ------------------------------------------------------------------ validasi
def validate(m: Matrix, only_verified: bool = False) -> Matrix:
    """Validasi deterministik. Mengisi m.issues dan menormalkan nilai pada m.rows (tanpa mengarang data)."""
    iss = m.issues
    seen_rowid: dict[tuple, int] = {}
    seen_key: dict[tuple, str] = {}
    study_author: dict[str, set] = defaultdict(set)
    study_units: dict[tuple, set] = defaultdict(set)
    for r in m.rows:
        tid, rid = r.get("TABLE_ID", ""), r.get("ROW_ID", "")

        def add(level, code, msg, field=""):
            iss.append(Issue(level, code, msg, tid, rid, field))

        for c in REQUIRED_ALWAYS:
            if not r.get(c, "").strip():
                add("ERROR", "WAJIB_KOSONG", f"Kolom {c} wajib diisi (gunakan NR bila tidak dilaporkan).", c)
        key = (tid, rid)
        if rid:
            if key in seen_rowid:
                add("ERROR", "ROW_ID_GANDA", f"ROW_ID '{rid}' dipakai ganda pada tabel {tid} (baris {seen_rowid[key]} dan {r['_line']}).", "ROW_ID")
            seen_rowid[key] = r["_line"]
        # RESULT_TYPE
        rt_raw = r.get("RESULT_TYPE", "").strip().lower()
        rt = RESULT_TYPE_MAP.get(rt_raw)
        if rt_raw and not rt:
            add("ERROR", "RESULT_TYPE_TIDAK_VALID", f"RESULT_TYPE '{r.get('RESULT_TYPE')}' tidak dikenal (numeric/descriptive).", "RESULT_TYPE")
        r["RESULT_TYPE"] = rt or r.get("RESULT_TYPE", "")
        # STATUS_VERIFIKASI
        st_raw = r.get("STATUS_VERIFIKASI", "").strip().lower()
        if not st_raw:
            add("WARN", "STATUS_KOSONG", "STATUS_VERIFIKASI kosong; diperlakukan sebagai 'unverified' (tidak dianggap terverifikasi).", "STATUS_VERIFIKASI")
            r["STATUS_VERIFIKASI"] = "unverified"
        else:
            st = STATUS_MAP.get(st_raw)
            if not st:
                add("WARN", "STATUS_TIDAK_DIKENAL", f"STATUS_VERIFIKASI '{r['STATUS_VERIFIKASI']}' tidak dikenal; diperlakukan 'needs_check'.", "STATUS_VERIFIKASI")
                st = "needs_check"
            r["STATUS_VERIFIKASI"] = st
        if r["STATUS_VERIFIKASI"] == "graph_estimate" and not r.get("CATATAN_TABEL", "").strip():
            add("WARN", "GRAFIK_TANPA_CATATAN", "Angka dibaca dari grafik wajib diberi catatan ketidakpastian di CATATAN_TABEL.", "CATATAN_TABEL")
        # P_VALUE
        cat, op, num, val = parse_p(r.get("P_VALUE", ""))
        if rt == "numeric":
            if cat == "blank":
                add("ERROR", "P_KOSONG", "P_VALUE kosong pada hasil numerik; isi NR atau NA bila tidak ada.", "P_VALUE")
            elif cat == "invalid":
                add("ERROR", "P_FORMAT", f"P_VALUE '{r.get('P_VALUE')}' tidak dapat dibaca (contoh valid: <0,05; =0,032; NA; NR).", "P_VALUE")
            elif val is not None and val > 1:
                add("ERROR", "P_DI_ATAS_1", "Nilai p lebih dari 1.", "P_VALUE")
        if cat == "value":
            r["P_VALUE"] = f"{op}{num}"  # operator apa adanya; desimal dinormalkan ke koma
        elif cat in ("NA", "NR"):
            r["P_VALUE"] = cat
        # SIGNIFIKANSI
        sg_raw = r.get("SIGNIFIKANSI", "").strip().lower()
        if sg_raw:
            sg = SIG_MAP.get(sg_raw)
            if sg is None:
                add("WARN", "SIGNIFIKANSI_TIDAK_DIKENAL", f"SIGNIFIKANSI '{r['SIGNIFIKANSI']}' tidak dikenal (signifikan/tidak signifikan/NA/NR).", "SIGNIFIKANSI")
            else:
                r["SIGNIFIKANSI"] = sg
                implied = sig_from_p(r.get("P_VALUE", ""))
                if implied and sg in ("signifikan", "tidak signifikan") and implied != sg:
                    add("WARN", "SIGNIFIKANSI_TIDAK_KONSISTEN", f"SIGNIFIKANSI='{sg}' tetapi P_VALUE='{r.get('P_VALUE')}' menyiratkan '{implied}'.", "SIGNIFIKANSI")
        # hasil numerik / deskriptif
        ns, nc = r.get("NILAI_SAMPEL", ""), r.get("NILAI_PEMBANDING", "")
        if rt == "numeric":
            if not ns:
                add("ERROR", "NILAI_SAMPEL_KOSONG", "RESULT_TYPE numeric tetapi NILAI_SAMPEL kosong. Isi angka, NR, atau ubah ke descriptive.", "NILAI_SAMPEL")
            elif not is_nr(ns) and not is_na(ns) and not re.search(r"\d", ns):
                add("ERROR", "NILAI_SAMPEL_BUKAN_ANGKA", f"NILAI_SAMPEL '{ns}' tidak berisi angka; ubah RESULT_TYPE menjadi descriptive bila luaran memang non-numerik.", "NILAI_SAMPEL")
            elif is_nr(ns):
                add("WARN", "NILAI_SAMPEL_NR", "NILAI_SAMPEL NR pada hasil numerik; baris tidak informatif.", "NILAI_SAMPEL")
            if not nc:
                add("WARN", "NILAI_PEMBANDING_KOSONG", "NILAI_PEMBANDING kosong; ditampilkan sebagai 'pembanding NR' (isi NR secara eksplisit).", "NILAI_PEMBANDING")
            elif not is_nr(nc) and not is_na(nc) and not re.search(r"\d", nc):
                add("WARN", "NILAI_PEMBANDING_BUKAN_ANGKA", f"NILAI_PEMBANDING '{nc}' tidak berisi angka.", "NILAI_PEMBANDING")
            if not r.get("SATUAN", "").strip():
                add("WARN", "SATUAN_KOSONG", "SATUAN kosong pada hasil numerik; isi satuan atau '-' bila tanpa satuan.", "SATUAN")
            for fld in ("NILAI_SAMPEL", "NILAI_PEMBANDING"):
                v = r.get(fld, "")
                if re.fullmatch(r"-?\d+\.\d+", v):
                    add("WARN", "TITIK_DESIMAL", f"{fld} '{v}' memakai titik desimal; dokumen F26b memakai koma (mis. 46,7). Nilai tidak diubah otomatis karena '1.400' dapat berarti ribuan.", fld)
        elif rt == "descriptive":
            if not r.get("HASIL_DESKRIPTIF", "").strip():
                add("ERROR", "DESKRIPTIF_KOSONG", "RESULT_TYPE descriptive tetapi HASIL_DESKRIPTIF kosong.", "HASIL_DESKRIPTIF")
            if ns and re.search(r"\d", ns) and not is_nr(ns):
                add("INFO", "DESKRIPTIF_ADA_ANGKA", "Baris descriptive masih memiliki NILAI_SAMPEL berangka; hasil numerik diprioritaskan (file 14). Pastikan tipe benar.", "RESULT_TYPE")
        # n sampel
        sn = r.get("SAMPEL_N", "")
        if sn and not re.search(r"\(([^()]*(\d|NR)[^()]*)\)\s*$", sn, re.I):
            add("WARN", "N_TIDAK_DITEMUKAN", "SAMPEL_N sebaiknya berformat 'deskripsi sampel (n)', contoh 'Sel RAW 264.7 (3)' atau '(NR)'.", "SAMPEL_N")
        if not r.get("DOSIS_DURASI", "").strip() and r.get("INTERVENSI", "").strip():
            add("WARN", "DOSIS_DURASI_KOSONG", "DOSIS_DURASI kosong; isi 'NR' bila tidak dilaporkan agar tidak tampak dihilangkan.", "DOSIS_DURASI")
        # konsistensi studi
        sid = r.get("STUDY_ID", "")
        if sid:
            study_author[sid].add(r.get("PENULIS_TAHUN", "").strip())
            study_units[(sid, r.get("PARAMETER", "").strip().lower())].add(r.get("SATUAN", "").strip().lower())
        dup = (sid, r.get("INTERVENSI", "").lower(), r.get("DOSIS_DURASI", "").lower(), r.get("PEMBANDING", "").lower(),
               r.get("PARAMETER", "").lower(), r.get("SATUAN", "").lower(), r.get("MODEL_STUDI", "").lower(), r.get("SAMPEL_N", "").lower())
        if sid and dup in seen_key:
            add("WARN", "BARIS_DUPLIKAT", f"Kombinasi studi/intervensi/pembanding/parameter sama dengan baris {seen_key[dup]}.", "PARAMETER")
        seen_key[dup] = rid
        if only_verified and r["STATUS_VERIFIKASI"] != "verified":
            pass
    for sid, authors in study_author.items():
        authors = {a for a in authors if a}
        if len(authors) > 1:
            iss.append(Issue("ERROR", "STUDI_PENULIS_BERBEDA", f"STUDY_ID {sid} memiliki lebih dari satu PENULIS_TAHUN {sorted(authors)}: kemungkinan pasangan data bergeser.", "", "", "PENULIS_TAHUN"))
    for (sid, par), units in study_units.items():
        units = {u for u in units if u}
        if len(units) > 1:
            iss.append(Issue("WARN", "SATUAN_BERBEDA", f"Parameter '{par}' pada {sid} memakai lebih dari satu satuan {sorted(units)}.", "", "", "SATUAN"))
    return m


# ------------------------------------------------------------------ penyusunan 7 kolom
def _clean_ref(r: dict) -> str:
    base = r.get("PENULIS_TAHUN", "")
    ref = r.get("NOMOR_REFERENSI", "").strip()
    if ref and "^" not in base:
        base = f"{base}^{ref}"
    return base


def render_hasil(r: dict) -> str:
    rt = r.get("RESULT_TYPE")
    if rt == "descriptive":
        return r.get("HASIL_DESKRIPTIF", "").strip()
    ns, nc = r.get("NILAI_SAMPEL", "").strip(), r.get("NILAI_PEMBANDING", "").strip()
    pd = p_display(r.get("P_VALUE", ""))
    if not nc or is_nr(nc):
        out = f"{ns}, pembanding NR"
        if pd and pd not in ("p NR", "p NA"):
            out += f" ({pd})"
        return out
    out = f"{ns} vs {nc}"
    if pd:
        out += f" ({pd})"
    return out


def render_row(r: dict) -> list[str]:
    inter = r.get("INTERVENSI", "").strip()
    dd = r.get("DOSIS_DURASI", "").strip()
    c3 = f"{inter} ({dd})" if dd and not (dd.startswith("(") and dd.endswith(")")) else (f"{inter} {dd}" if dd else inter)
    par = r.get("PARAMETER", "").strip()
    unit = r.get("SATUAN", "").strip()
    c5 = f"{par} ({unit})" if unit and unit not in ("-", "–") and not is_na(unit) else par
    return [_clean_ref(r), r.get("MODEL_STUDI", "").strip(), r.get("SAMPEL_N", "").strip(), c3, r.get("PEMBANDING", "").strip(), c5, render_hasil(r)]


_TOKEN = re.compile(r"[A-Za-zαβγμ][A-Za-z0-9αβγμ]*(?:[-–/][A-Za-z0-9αβγμ]+)*")


def load_glossary(wb_dir: Path) -> dict:
    p = Path(wb_dir) / "config" / "abbreviations.json"
    return json.loads(read_text_any(p)) if p.exists() else {"entries": {}, "tail": {}}


def parse_meta_abbr(s: str) -> dict:
    out = {}
    for part in re.split(r"\s*;\s*", s or ""):
        if "=" in part:
            k, v = part.split("=", 1)
            k, v = k.strip(), v.strip()
            if k and v:
                italic = True
                if v.startswith("!"):
                    italic, v = False, v[1:].strip()
                out[k] = {"expansion": v, "italic": italic}
    return out


def build_legend(rows_rendered: list[list[str]], glossary: dict, meta_abbr: dict, extra_note: str = "",
                 placeholder_unknown: bool = True):
    """Kembalikan (daftar entri [(singkatan, ekspansi, italic)], tail [..], tak_dikenal [..])."""
    entries = {**glossary.get("entries", {}), **meta_abbr}
    tail = glossary.get("tail", {})
    found: set[str] = set()
    unknown: set[str] = set()
    tails: set[str] = set()
    for row in rows_rendered:
        for ci, cell in enumerate(row):
            if ci == 0 or (ci == 6 and re.search(r"\bvs\b", cell)):
                # kolom hasil numerik: lewati angka, tetap cek 'NR'/'ns'
                pass
            plain = re.sub(r"\^[0-9,\-–]+$", "", cell) if ci == 0 else cell
            for tok in _TOKEN.findall(plain):
                if tok in entries:
                    found.add(tok)
                    continue
                if tok in tail:
                    tails.add(tok)
                    continue
                m = re.match(r"^([A-Za-z]+)[-]?\d+[A-Za-z]*[+\-]*$", tok)
                fam = m.group(1) if m else ""
                if fam and fam in entries and fam.isupper() and len(fam) >= 2:
                    found.add(fam)
                    continue
                if re.fullmatch(r"[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9\-–/αβγ]*", tok) and len(tok) >= 2 and not re.fullmatch(r"[A-Z][a-z]+", tok):
                    if ci in (3, 4, 5):  # intervensi, pembanding, parameter; nama lini sel di kolom sampel tidak ditandai
                        unknown.add(tok)
    ordered = [(k, entries[k]["expansion"], entries[k].get("italic", True)) for k in sorted(found, key=lambda x: x.lower())]
    tail_list = [(k, tail[k]["expansion"], tail[k].get("italic", True)) for k in ("NA", "NR", "ns") if k in tails]
    unknown = sorted(unknown - set(entries) - set(tail), key=str.lower)
    if placeholder_unknown:
        ordered += [(u, "[LENGKAPI: kepanjangan belum ada di glosarium]", False) for u in unknown]
        ordered.sort(key=lambda t: t[0].lower())
    return ordered, tail_list, unknown


# ------------------------------------------------------------------ ringkasan
def table_number(tid: str, seq: int) -> int:
    m = re.fullmatch(r"\D*(\d+)", tid or "")
    return int(m.group(1)) if m else seq


def group_by_table(rows: list[dict]) -> "OrderedDict[str, list[dict]]":
    g: "OrderedDict[str, list[dict]]" = OrderedDict()
    for r in rows:
        g.setdefault(r.get("TABLE_ID", ""), []).append(r)
    return OrderedDict(sorted(g.items(), key=lambda kv: (table_number(kv[0], 10**6), kv[0])))


def summarize(m: Matrix) -> dict:
    rows = m.rows
    by_table = group_by_table(rows)
    s = {"baris": len(rows), "tabel": len(by_table), "studi": len({r.get("STUDY_ID") for r in rows}),
         "numeric": sum(r.get("RESULT_TYPE") == "numeric" for r in rows),
         "descriptive": sum(r.get("RESULT_TYPE") == "descriptive" for r in rows),
         "status": {}, "model": {}, "p_signifikan": 0, "p_tidak_signifikan": 0, "p_NA_NR": 0, "nilai_NR": 0,
         "per_tabel": {}}
    for r in rows:
        s["status"][r.get("STATUS_VERIFIKASI", "")] = s["status"].get(r.get("STATUS_VERIFIKASI", ""), 0) + 1
        mk = r.get("MODEL_STUDI", "").lower()
        s["model"][mk] = s["model"].get(mk, 0) + 1
        imp = sig_from_p(r.get("P_VALUE", ""))
        if imp == "signifikan":
            s["p_signifikan"] += 1
        elif imp == "tidak signifikan":
            s["p_tidak_signifikan"] += 1
        else:
            s["p_NA_NR"] += 1
        if is_nr(r.get("NILAI_SAMPEL", "")) or is_nr(r.get("NILAI_PEMBANDING", "")):
            s["nilai_NR"] += 1
    for tid, rs in by_table.items():
        s["per_tabel"][tid] = {"baris": len(rs), "studi": len({r.get("STUDY_ID") for r in rs}),
                               "numeric": sum(r.get("RESULT_TYPE") == "numeric" for r in rs)}
    return s


def validation_report_md(m: Matrix, summary: dict, glossary_unknown: dict) -> str:
    L = [f"# Laporan validasi matriks F26b", "", f"- Sumber: `{m.source}`", f"- Dibuat: {now_iso()}",
         f"- Baris: {summary['baris']} | Tabel: {summary['tabel']} | Studi: {summary['studi']}",
         f"- Numerik: {summary['numeric']} | Deskriptif: {summary['descriptive']}",
         f"- ERROR: {len(m.errors)} | WARN: {len(m.warnings)}", ""]
    L.append("## Status verifikasi")
    for k, v in sorted(summary["status"].items()):
        L.append(f"- {k}: {v}")
    L += ["", "## Per tabel"]
    L.append(md_table(["TABLE_ID", "Baris", "Studi", "Numerik"], [[t, d["baris"], d["studi"], d["numeric"]] for t, d in summary["per_tabel"].items()]))
    L += ["", "## Ringkasan inferensi (dihitung dari P_VALUE, bukan interpretasi)",
          f"- p mengindikasikan signifikan (≤0,05): {summary['p_signifikan']}",
          f"- p mengindikasikan tidak signifikan: {summary['p_tidak_signifikan']}",
          f"- p NA/NR/tak dapat disimpulkan: {summary['p_NA_NR']}",
          f"- baris dengan nilai NR: {summary['nilai_NR']}", ""]
    if m.extra_columns:
        L.append(f"Kolom tambahan (dipertahankan di CSV bersih): {', '.join(m.extra_columns)}\n")
    L.append("## Temuan")
    if not m.issues:
        L.append("Tidak ada temuan.")
    for level in ("ERROR", "WARN", "INFO"):
        items = [i for i in m.issues if i.level == level]
        if items:
            L.append(f"\n### {level} ({len(items)})")
            for i in items[:300]:
                L.append(f"- {i.fmt()}")
            if len(items) > 300:
                L.append(f"- ... {len(items)-300} temuan lain dipotong")
    for tid, unk in glossary_unknown.items():
        if unk:
            L.append(f"\n### Singkatan belum dikenal pada tabel {tid}\n" + ", ".join(unk) + "\nTambahkan di lembar META_TABEL (kolom SINGKATAN, format `ABBR=expansion; ...`) atau config/abbreviations.json. Program tidak mengarang kepanjangan.")
    L.append("\n> Validasi ini mekanis. Program tidak memeriksa kebenaran angka terhadap PDF; status `verified` hanya mencerminkan isian pengguna.")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ tulis keluaran
def write_template_files(ctx: Ctx, out_dir: Path) -> list[Path]:
    """Template CSV (BOM, siap Excel) dan XLSX dengan validasi daftar + lembar META_TABEL + contoh."""
    out_dir = Path(out_dir)
    paths = []
    example = {"TABLE_ID": "T1", "ROW_ID": "T1-001", "STUDY_ID": "S001", "PENULIS_TAHUN": "Contoh dkk., 2099^1",
               "MODEL_STUDI": "In vitro", "SAMPEL_N": "Sel contoh (3)", "INTERVENSI": "Perlakuan A", "DOSIS_DURASI": "10 μg/mL, 24 jam",
               "PEMBANDING": "Kontrol", "PARAMETER": "Parameter X", "SATUAN": "%", "NILAI_SAMPEL": "46,7", "NILAI_PEMBANDING": "59,0",
               "P_VALUE": "<0,01", "SIGNIFIKANSI": "signifikan", "RESULT_TYPE": "numeric", "HASIL_DESKRIPTIF": "",
               "LOKASI_SUMBER": "hal. 5, Gambar 2B", "STATUS_VERIFIKASI": "unverified", "CATATAN_TABEL": "CONTOH - hapus baris ini"}
    csv_buf = io.StringIO()
    w = csv.DictWriter(csv_buf, fieldnames=SCHEMA, lineterminator="\r\n")
    w.writeheader()
    p1 = ctx.write_text(out_dir / "TEMPLATE_EKSTRAKSI_F26B.csv", csv_buf.getvalue(), encoding="utf-8-sig")
    ex_buf = io.StringIO()
    w = csv.DictWriter(ex_buf, fieldnames=SCHEMA, lineterminator="\r\n")
    w.writeheader()
    w.writerow(example)
    p2 = ctx.write_text(out_dir / "CONTOH_EKSTRAKSI_F26B_1_BARIS.csv", ex_buf.getvalue(), encoding="utf-8-sig")
    meta_buf = io.StringIO()
    w = csv.writer(meta_buf, lineterminator="\r\n")
    w.writerow(META_HEADER)
    w.writerow(["T1", "Pengaruh [intervensi] terhadap [luaran] pada [model]", "", ""])
    p3 = ctx.write_text(out_dir / "TEMPLATE_META_TABEL.csv", meta_buf.getvalue(), encoding="utf-8-sig")
    paths += [p1, p2, p3]
    if not ctx.dry_run:
        xp = ctx.unique_path(out_dir / "TEMPLATE_EKSTRAKSI_F26B.xlsx")
        xlsxmini.write_xlsx(xp, [
            {"name": "EKSTRAKSI", "header": SCHEMA, "rows": [[example[c] for c in SCHEMA]],
             "widths": [8, 9, 9, 20, 14, 22, 24, 18, 18, 26, 9, 12, 12, 10, 14, 12, 28, 18, 14, 28],
             "validations": {SCHEMA.index("RESULT_TYPE"): ["numeric", "descriptive"],
                             SCHEMA.index("STATUS_VERIFIKASI"): ["unverified", "verified", "needs_check", "graph_estimate"],
                             SCHEMA.index("SIGNIFIKANSI"): ["signifikan", "tidak signifikan", "NA", "NR"]}},
            {"name": "META_TABEL", "header": META_HEADER, "rows": [["T1", "Pengaruh [intervensi] terhadap [luaran] pada [model]", "", ""]], "widths": [10, 60, 50, 40]},
            {"name": "PETUNJUK", "header": ["Petunjuk"], "widths": [120], "rows": [
                ["Satu baris = satu pasangan luaran/pembanding. Metadata studi boleh diulang."],
                ["Isi NR bila tidak dilaporkan; jangan mengisi dugaan. NA bila tidak berlaku."],
                ["Kolom nilai berformat Teks agar '59,0' tidak berubah menjadi '59'. Tulis p apa adanya: <0,05 / =0,032 / NA / NR."],
                ["Nomor referensi superskrip: tambahkan ^nomor di akhir PENULIS_TAHUN (mis. Qiao dkk., 2023^11) atau isi kolom tambahan NOMOR_REFERENSI."],
                ["Teks miring: bungkus dengan *...*. 'in vitro' dan 'in vivo' otomatis miring pada kolom Model studi."],
                ["META_TABEL: JUDUL = judul tabel; SINGKATAN = ABBR=kepanjangan; ABBR2=kepanjangan2 (awali kepanjangan dengan ! bila tidak dimiringkan)."],
                ["Hapus baris contoh sebelum membangun DOCX."]]},
        ])
        paths.append(xp)
        ctx.log("write", path=str(xp), kind="xlsx_template")
    else:
        ctx.say(f"[DRY-RUN] akan menulis {out_dir / 'TEMPLATE_EKSTRAKSI_F26B.xlsx'}")
    return [p for p in paths if p]


def write_clean_csv(ctx: Ctx, m: Matrix, out_path: Path) -> Optional[Path]:
    header = SCHEMA + [c for c in m.extra_columns if c not in SCHEMA]
    return ctx.write_csv(out_path, header, m.rows, bom=True)


def write_rendered_csv(ctx: Ctx, m: Matrix, out_path: Path) -> Optional[Path]:
    rows = []
    for r in m.rows:
        c = render_row(r)
        rows.append({"TABLE_ID": r["TABLE_ID"], "ROW_ID": r["ROW_ID"], **dict(zip(HEADERS_7, c)), "STATUS_VERIFIKASI": r["STATUS_VERIFIKASI"]})
    return ctx.write_csv(out_path, ["TABLE_ID", "ROW_ID"] + HEADERS_7 + ["STATUS_VERIFIKASI"], rows, bom=True)
