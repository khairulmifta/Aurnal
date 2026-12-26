# -*- coding: utf-8 -*-
"""Audit format DOCX (baca-saja). Tidak mengubah berkas sumber.

Memeriksa: ukuran halaman, margin, orientasi; font/ukuran/warna efektif per run (style -> default dokumen -> tema);
bold/italic/underline; spasi paragraf dan jarak baris; hierarki heading; tabel (kolom, lebar, header, merge, border);
caption/legenda; header-footer-nomor halaman; revisi/komentar; placeholder; halaman kosong dan teks keluar tepi
(bila LibreOffice tersedia untuk render). Pembanding bawaan = template 05 (+ 06 dan 09 untuk set font/ukuran).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path
from typing import Optional

from .common import TEMPLATES, Ctx, WorkbenchError, find_exe, md_table, now_iso, py_module_available
from . import tables as T

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def q(t: str) -> str:
    return "{%s}%s" % (W, t)


def _a(el, name, default=None):
    return el.get(q(name), default) if el is not None else default


def _on(el) -> Optional[bool]:
    """Properti toggle (w:b dst): hadir tanpa val = True; val=0/false/off = False; tidak hadir = None."""
    if el is None:
        return None
    v = el.get(q("val"))
    if v is None:
        return True
    return v.lower() not in ("0", "false", "off")


class DocxPackage:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.z = zipfile.ZipFile(self.path)
        self.names = set(self.z.namelist())
        self.doc = ET.fromstring(self.z.read("word/document.xml"))
        self.styles = ET.fromstring(self.z.read("word/styles.xml")) if "word/styles.xml" in self.names else None
        self.theme_fonts = {"major": "", "minor": ""}
        for n in self.names:
            if n.startswith("word/theme/") and n.endswith(".xml"):
                th = ET.fromstring(self.z.read(n))
                mj = th.find(".//{%s}majorFont/{%s}latin" % (A_NS, A_NS))
                mn = th.find(".//{%s}minorFont/{%s}latin" % (A_NS, A_NS))
                self.theme_fonts = {"major": mj.get("typeface") if mj is not None else "", "minor": mn.get("typeface") if mn is not None else ""}
                break
        rels_name = "word/_rels/document.xml.rels"
        self.rels = {}
        if rels_name in self.names:
            for r in ET.fromstring(self.z.read(rels_name)):
                self.rels[r.get("Id")] = r.get("Target")
        self._parse_styles()

    def close(self):
        self.z.close()

    # ---- styles
    def _parse_rpr(self, rpr) -> dict:
        d = {}
        if rpr is None:
            return d
        rf = rpr.find(q("rFonts"))
        if rf is not None:
            font = rf.get(q("ascii")) or rf.get(q("hAnsi"))
            theme = rf.get(q("asciiTheme")) or rf.get(q("hAnsiTheme"))
            if font:
                d["font"] = font
            elif theme:
                d["font"] = self.theme_fonts["major" if theme.startswith("major") else "minor"] or theme
        sz = rpr.find(q("sz"))
        if sz is not None and sz.get(q("val")):
            d["sz"] = int(sz.get(q("val")))
        col = rpr.find(q("color"))
        if col is not None and col.get(q("val")):
            d["color"] = col.get(q("val")).upper()
        for k, tag in (("bold", "b"), ("italic", "i"), ("strike", "strike")):
            v = _on(rpr.find(q(tag)))
            if v is not None:
                d[k] = v
        u = rpr.find(q("u"))
        if u is not None:
            d["underline"] = (u.get(q("val")) or "single") != "none"
        va = rpr.find(q("vertAlign"))
        if va is not None:
            d["vert"] = va.get(q("val"))
        if rpr.find(q("highlight")) is not None:
            d["highlight"] = rpr.find(q("highlight")).get(q("val"))
        return d

    def _parse_ppr(self, ppr) -> dict:
        d = {}
        if ppr is None:
            return d
        sp = ppr.find(q("spacing"))
        if sp is not None:
            for k in ("before", "after", "line"):
                v = sp.get(q(k))
                if v is not None:
                    d[k] = int(v)
            if sp.get(q("lineRule")):
                d["lineRule"] = sp.get(q("lineRule"))
        jc = ppr.find(q("jc"))
        if jc is not None:
            d["jc"] = jc.get(q("val"))
        ind = ppr.find(q("ind"))
        if ind is not None:
            for k in ("firstLine", "left", "hanging", "right"):
                v = ind.get(q(k))
                if v is not None:
                    d["ind_" + k] = int(v)
        return d

    def _parse_styles(self):
        self.style = {}
        self.default_r, self.default_p = {}, {}
        self.default_style_id = None
        if self.styles is None:
            return
        dd = self.styles.find(q("docDefaults"))
        if dd is not None:
            self.default_r = self._parse_rpr(dd.find(f"{q('rPrDefault')}/{q('rPr')}"))
            self.default_p = self._parse_ppr(dd.find(f"{q('pPrDefault')}/{q('pPr')}"))
        for s in self.styles.findall(q("style")):
            sid = s.get(q("styleId"))
            nm = s.find(q("name"))
            bo = s.find(q("basedOn"))
            self.style[sid] = {"id": sid, "type": s.get(q("type")), "name": nm.get(q("val")) if nm is not None else sid,
                               "based": bo.get(q("val")) if bo is not None else None,
                               "r": self._parse_rpr(s.find(q("rPr"))), "p": self._parse_ppr(s.find(q("pPr")))}
            if s.get(q("default")) == "1" and s.get(q("type")) == "paragraph":
                self.default_style_id = sid

    def style_chain(self, sid) -> list:
        chain, seen = [], set()
        while sid and sid in self.style and sid not in seen:
            seen.add(sid)
            chain.append(self.style[sid])
            sid = self.style[sid]["based"]
        return list(reversed(chain))

    def resolve_para_style(self, sid) -> tuple[dict, dict, str]:
        sid = sid or self.default_style_id
        r, p = dict(self.default_r), dict(self.default_p)
        for st in self.style_chain(sid):
            r.update(st["r"])
            p.update(st["p"])
        name = self.style[sid]["name"] if sid in self.style else (sid or "Normal")
        return r, p, name

    def resolve_run(self, rpr, para_r: dict, char_style: Optional[str]) -> dict:
        r = dict(para_r)
        if char_style:
            for st in self.style_chain(char_style):
                r.update(st["r"])
        r.update(self._parse_rpr(rpr))
        return r


def _text_of(el) -> str:
    out = []
    for n in el.iter():
        if n.tag == q("t"):
            out.append(n.text or "")
        elif n.tag == q("tab"):
            out.append("\t")
        elif n.tag in (q("br"), q("cr")):
            out.append("\n")
    return "".join(out)


def _sect_info(sect) -> dict:
    pg = sect.find(q("pgSz")) if sect is not None else None
    mar = sect.find(q("pgMar")) if sect is not None else None
    d = {}
    if pg is not None:
        d["w"], d["h"] = int(pg.get(q("w"), 0)), int(pg.get(q("h"), 0))
        d["orient"] = pg.get(q("orient")) or ("landscape" if d["w"] > d["h"] else "portrait")
    if mar is not None:
        for k in ("top", "right", "bottom", "left", "header", "footer", "gutter"):
            d[k] = int(mar.get(q(k), 0))
    if sect is not None:
        t = sect.find(q("type"))
        d["type"] = t.get(q("val")) if t is not None else "nextPage"
        d["header_refs"] = [(x.get(q("type")), x.get("{%s}id" % R_NS)) for x in sect.findall(q("headerReference"))]
        d["footer_refs"] = [(x.get(q("type")), x.get("{%s}id" % R_NS)) for x in sect.findall(q("footerReference"))]
        d["cols"] = int((sect.find(q("cols")).get(q("num")) or 1)) if sect.find(q("cols")) is not None else 1
    if "w" in d:
        d["text_width"] = d["w"] - d.get("left", 0) - d.get("right", 0) - d.get("gutter", 0)
    return d


CAPTION_RE = re.compile(r"^\s*(Tabel|Table)\s+(\d+)\s*[.:]", re.I)
FIGCAP_RE = re.compile(r"^\s*(Gambar|Figure|Fig\.?)\s*(\d+)\s*[.:]", re.I)
HEADING_NAME_RE = re.compile(r"^(heading\s*(\d)|main heading|sub heading|manuscript title|title)$", re.I)
PLACEHOLDER_RE = re.compile(r"\[(?=[^\]]*[A-Za-z]{3,})[^\]]{3,160}\]")


def heading_level(name: str) -> Optional[int]:
    m = HEADING_NAME_RE.match(name.strip())
    if not m:
        return None
    n = name.lower()
    if m.group(2):
        return int(m.group(2))
    return {"main heading": 1, "sub heading": 2, "manuscript title": 0, "title": 0}[n]


def audit_package(pkg: DocxPackage) -> dict:
    body = pkg.doc.find(q("body"))
    res: dict = {"file": pkg.path.name, "sections": [], "styles": OrderedDict(), "runs": Counter(), "run_examples": {},
                 "tables": [], "headings": [], "captions": [], "paragraphs": 0, "words": 0, "empty_paragraphs_max_run": 0,
                 "placeholders": [], "direct_overrides": Counter(), "flags": Counter(), "mentions": Counter(),
                 "page_break_issues": []}
    sections: list[dict] = []
    cur_sect_idx = 0
    children = list(body)
    # sectPr terakhir
    final_sect = body.find(q("sectPr"))
    order_items = []  # (kind, element, section_idx)
    # pass 1: tentukan indeks seksi per elemen
    sect_idx = 0
    for ch in children:
        if ch.tag == q("p") or ch.tag == q("tbl"):
            order_items.append((ch, sect_idx))
            if ch.tag == q("p"):
                sp = ch.find(f"{q('pPr')}/{q('sectPr')}")
                if sp is not None:
                    sections.append(_sect_info(sp))
                    sect_idx += 1
    sections.append(_sect_info(final_sect))
    res["sections"] = sections
    caption_numbers = []
    blank_run = 0
    last_nonempty_text = ""
    prev_was_pagebreak = False
    para_texts: list[tuple[int, str, str]] = []  # (idx, style, text)
    pidx = 0

    def handle_paragraph(p, in_table: bool, sidx: int):
        nonlocal pidx, blank_run, prev_was_pagebreak
        ppr = p.find(q("pPr"))
        sid = None
        if ppr is not None and ppr.find(q("pStyle")) is not None:
            sid = ppr.find(q("pStyle")).get(q("val"))
        pr, pp, sname = pkg.resolve_para_style(sid)
        direct_p = pkg._parse_ppr(ppr)
        text = _text_of(p)
        st = res["styles"].setdefault(sname, {"n": 0, "table_n": 0, "font": Counter(), "sz": Counter(), "color": Counter(), "p": pp, "r": pr, "overrides": Counter()})
        if in_table:
            st["table_n"] += 1
        else:
            st["n"] += 1
        for k, v in direct_p.items():
            if pp.get(k) != v:
                st["overrides"][k] += 1
        if text.strip():
            res["words"] += len(text.split())
            blank_run = 0
        else:
            blank_run += 1
            res["empty_paragraphs_max_run"] = max(res["empty_paragraphs_max_run"], blank_run)
        has_pb = any(b.get(q("type")) == "page" for b in p.iter(q("br"))) or (ppr is not None and ppr.find(q("pageBreakBefore")) is not None)
        if has_pb and not text.strip():
            if prev_was_pagebreak:
                res["page_break_issues"].append(f"dua pemisah halaman berurutan tanpa isi (paragraf #{pidx})")
            prev_was_pagebreak = True
        elif text.strip():
            prev_was_pagebreak = False
        for r in p.iter(q("r")):
            t = _text_of(r)
            if not t.strip():
                continue
            rpr = r.find(q("rPr"))
            cs = rpr.find(q("rStyle")).get(q("val")) if rpr is not None and rpr.find(q("rStyle")) is not None else None
            eff = pkg.resolve_run(rpr, pr, cs)
            key = (eff.get("font", "?"), round(eff.get("sz", 0) / 2, 1) if eff.get("sz") else None, eff.get("color", "auto"),
                   bool(eff.get("bold")), bool(eff.get("italic")), bool(eff.get("underline")), eff.get("vert") or "")
            res["runs"][("tabel" if in_table else "isi",) + key] += len(t)
            res["run_examples"].setdefault(("tabel" if in_table else "isi",) + key, (pidx, sname, t.strip()[:60]))
            st["font"][eff.get("font", "?")] += len(t)
            st["sz"][eff.get("sz")] += len(t)
            st["color"][eff.get("color", "auto")] += len(t)
            if eff.get("highlight"):
                res["flags"]["highlight"] += 1
            if eff.get("strike"):
                res["flags"]["strike"] += 1
        for tag in ("ins", "del", "moveFrom", "moveTo"):
            res["flags"]["revisi_" + tag] += len(list(p.iter(q(tag))))
        res["flags"]["footnote_ref"] += len(list(p.iter(q("footnoteReference"))))
        for ph in PLACEHOLDER_RE.findall(text):
            if len(res["placeholders"]) < 40:
                res["placeholders"].append(ph[:100])
        lvl = heading_level(sname)
        if lvl is not None and not in_table:
            res["headings"].append({"level": lvl, "style": sname, "text": text.strip()[:120], "idx": pidx})
        para_texts.append((pidx, sname, text))
        pidx += 1
        return text

    n_tables = 0
    last_texts: list[tuple[str, str]] = []
    for el, sidx in order_items:
        if el.tag == q("p"):
            text = handle_paragraph(el, False, sidx)
            if text.strip():
                last_texts.append((text, "p"))
            cm = CAPTION_RE.match(text)
            if cm:
                res["captions"].append({"kind": "tabel", "n": int(cm.group(2)), "text": text.strip()[:140], "idx": pidx - 1})
            fm = FIGCAP_RE.match(text)
            if fm:
                res["captions"].append({"kind": "gambar", "n": int(fm.group(2)), "text": text.strip()[:140], "idx": pidx - 1})
        else:
            n_tables += 1
            tinfo = audit_table(pkg, el, n_tables, sections[min(sidx, len(sections) - 1)], handle_paragraph, sidx)
            prev = next((t for t, k in reversed(last_texts)), "")
            tinfo["caption_before"] = prev.strip()[:140] if CAPTION_RE.match(prev) else ""
            tinfo["_pidx_after"] = pidx
            res["tables"].append(tinfo)
            last_texts.append(("", "tbl"))
    # legenda sesudah tabel: lihat paragraf tepat setelah tabel di urutan dokumen
    flat = [(kind_el.tag, kind_el) for kind_el, _ in order_items]
    ti = 0
    for i, (tag, el) in enumerate(flat):
        if tag == q("tbl"):
            nxt = next((_text_of(e).strip() for t2, e in flat[i + 1:] if t2 == q("p") and _text_of(e).strip()), "")
            res["tables"][ti]["legend_after"] = nxt[:100] if re.match(r"^(Keterangan|Catatan|Note)", nxt, re.I) else ""
            ti += 1
    # sebutan Tabel N di teks (selain caption)
    for idx, sname, text in para_texts:
        if CAPTION_RE.match(text):
            continue
        for mm in re.finditer(r"\bTabel\s+(\d+)\b", text):
            res["mentions"][int(mm.group(1))] += 1
    res["paragraphs"] = pidx
    # header/footer
    res["header_footer"] = []
    for si, s in enumerate(sections):
        for kind, refs in (("header", s.get("header_refs", [])), ("footer", s.get("footer_refs", []))):
            for typ, rid in refs:
                target = pkg.rels.get(rid)
                if not target:
                    continue
                part = "word/" + target.lstrip("/").replace("word/", "")
                if part not in pkg.names:
                    continue
                root = ET.fromstring(pkg.z.read(part))
                xml = pkg.z.read(part).decode("utf-8", "ignore")
                has_page = bool(re.search(r"PAGE\b", xml)) and (("instrText" in xml) or ("fldSimple" in xml))
                res["header_footer"].append({"section": si + 1, "kind": kind, "type": typ, "text": _text_of(root).strip()[:100], "page_field": has_page})
    res["has_comments"] = "word/comments.xml" in pkg.names
    return res


def audit_table(pkg: DocxPackage, tbl, number: int, sect: dict, handle_paragraph, sidx: int) -> dict:
    tp = tbl.find(q("tblPr"))
    tw = tp.find(q("tblW")) if tp is not None else None
    grid = [int(g.get(q("w"), 0)) for g in tbl.findall(f"{q('tblGrid')}/{q('gridCol')}")]
    rows = tbl.findall(q("tr"))
    layout = tp.find(q("tblLayout")).get(q("type")) if tp is not None and tp.find(q("tblLayout")) is not None else "autofit"
    jc = tp.find(q("jc")).get(q("val")) if tp is not None and tp.find(q("jc")) is not None else ""
    bord = tp.find(q("tblBorders")) if tp is not None else None
    borders = {}
    if bord is not None:
        for b in bord:
            borders[b.tag.split("}")[1]] = b.get(q("val"))
    header_row_flag = bool(rows and rows[0].find(f"{q('trPr')}/{q('tblHeader')}") is not None)
    header_texts = []
    if rows:
        for tc in rows[0].findall(q("tc")):
            header_texts.append(_text_of(tc).strip())
    vmerge = sum(1 for tc in tbl.iter(q("tc")) if tc.find(f"{q('tcPr')}/{q('vMerge')}") is not None)
    gridspan = sum(1 for tc in tbl.iter(q("tc")) if tc.find(f"{q('tcPr')}/{q('gridSpan')}") is not None)
    sizes = Counter()
    for ri, tr in enumerate(rows):
        for tc in tr.findall(q("tc")):
            for p in tc.findall(q("p")):
                before = Counter()
                handle_paragraph(p, True, sidx)
    # ukuran font sel dari run efektif: ambil langsung
    for p in tbl.iter(q("p")):
        ppr = p.find(q("pPr"))
        sid = ppr.find(q("pStyle")).get(q("val")) if ppr is not None and ppr.find(q("pStyle")) is not None else None
        pr, _, _ = pkg.resolve_para_style(sid)
        for r in p.iter(q("r")):
            if not _text_of(r).strip():
                continue
            rpr = r.find(q("rPr"))
            eff = pkg.resolve_run(rpr, pr, None)
            sizes[round(eff.get("sz", 0) / 2, 1)] += len(_text_of(r))
    width = int(tw.get(q("w"))) if tw is not None and tw.get(q("w")) else sum(grid)
    return {"n": number, "cols": len(grid), "rows": len(rows), "grid": grid, "width": width, "width_type": tw.get(q("type")) if tw is not None else "",
            "text_width": sect.get("text_width"), "orient": sect.get("orient"), "layout": layout, "jc": jc, "borders": borders,
            "header_flag": header_row_flag, "header_texts": header_texts, "vmerge": vmerge, "gridspan": gridspan, "cell_font_sizes": dict(sizes)}


# ---------------------------------------------------------------- baseline & perbandingan
def build_baseline(paths: list[Path]) -> dict:
    base = {"fonts": set(), "sizes": set(), "colors": set(), "styles": {}, "page": None, "table_grid": None, "sources": []}
    for i, p in enumerate(paths):
        if not Path(p).exists():
            continue
        pkg = DocxPackage(Path(p))
        try:
            a = audit_package(pkg)
        finally:
            pkg.close()
        base["sources"].append(Path(p).name)
        for (ctx_, font, sz, color, b, it, u, vert), n in a["runs"].items():
            base["fonts"].add(font)
            if sz:
                base["sizes"].add(sz)
            base["colors"].add(color)
        if i == 0:
            base["page"] = {k: a["sections"][-1].get(k) for k in ("w", "h", "orient", "top", "right", "bottom", "left")}
            for sname, st in a["styles"].items():
                if st["n"] + st["table_n"] > 0:
                    base["styles"][sname] = {"r": st["r"], "p": st["p"]}
        for t in a["tables"]:
            if t["cols"] == 7 and base["table_grid"] is None:
                base["table_grid"] = t["grid"]
    # tambahkan seluruh style yang didefinisikan pada template utama (walau belum dipakai di isi)
    return base


def patokan_bawaan(wb_dir: Path) -> dict:
    """Patokan format bawaan (templates/PATOKAN_FORMAT.json): ukuran, font, dan gaya, tanpa teks naskah."""
    f = Path(wb_dir) / TEMPLATES / "PATOKAN_FORMAT.json"
    if not f.exists():
        return build_baseline([])
    b = json.loads(f.read_text(encoding="utf-8"))
    return {**b, **{k: set(b[k]) for k in ("fonts", "sizes", "colors")}}


def compare_to_baseline(a: dict, base: dict) -> list[tuple[str, str, str]]:
    """Daftar temuan (level, kode, pesan)."""
    f = []
    if base.get("page") and a["sections"]:
        bp = base["page"]
        for si, s in enumerate(a["sections"], start=1):
            diffs = []
            for k in ("w", "h", "top", "right", "bottom", "left"):
                if s.get(k) is not None and bp.get(k) is not None and abs(s[k] - bp[k]) > 20:
                    diffs.append(f"{k}={s[k]} (acuan {bp[k]})")
            if diffs:
                f.append(("WARN", "HALAMAN_BEDA", f"Seksi {si}: " + ", ".join(diffs) + " [dxa; 1440 dxa = 1 inci]"))
            if s.get("orient") == "landscape":
                f.append(("WARN", "LANDSCAPE", f"Seksi {si} berorientasi landscape; format utama portrait."))
    allowed_f, allowed_s, allowed_c = base["fonts"], base["sizes"], base["colors"] | {"auto", "000000"}
    bad = Counter()
    ex = {}
    for (ctx_, font, sz, color, b, it, u, vert), n in a["runs"].items():
        reasons = []
        if font not in allowed_f:
            reasons.append(f"font {font}")
        if sz and sz not in allowed_s:
            reasons.append(f"ukuran {sz} pt")
        if color not in allowed_c:
            reasons.append(f"warna {color}")
        if reasons:
            k = ", ".join(reasons)
            bad[k] += n
            ex.setdefault(k, a["run_examples"].get((ctx_, font, sz, color, b, it, u, vert)))
    for k, n in bad.most_common(15):
        e = ex.get(k)
        f.append(("WARN", "RUN_DI_LUAR_ACUAN", f"{k}: {n} karakter, tidak ada di dokumen acuan" + (f" (contoh paragraf #{e[0]} gaya '{e[1]}': \"{e[2]}\")" if e else "")))
    for sname, st in a["styles"].items():
        bs = base["styles"].get(sname)
        if not bs or st["n"] + st["table_n"] == 0:
            continue
        for k in ("font", "sz", "color", "bold", "italic"):
            ev, fv = bs["r"].get(k), st["r"].get(k)
            if ev != fv:
                f.append(("WARN", "STYLE_BEDA", f"Gaya '{sname}': {k} = {fv} (acuan {ev})"))
        for k in ("before", "after", "line", "lineRule", "jc", "ind_firstLine"):
            ev, fv = bs["p"].get(k), st["p"].get(k)
            if ev != fv:
                f.append(("WARN", "STYLE_BEDA", f"Gaya '{sname}': {k} = {fv} (acuan {ev})"))
    for sname in a["styles"]:
        if sname not in base["styles"] and a["styles"][sname]["n"] > 0 and sname not in ("Normal",):
            f.append(("INFO", "STYLE_BARU", f"Gaya '{sname}' dipakai ({a['styles'][sname]['n']} paragraf) tetapi tidak ada di dokumen acuan."))
    return f


def structural_findings(a: dict, base: dict) -> list[tuple[str, str, str]]:
    f = []
    # heading
    last = None
    seen_main = False
    for h in a["headings"]:
        if not h["text"]:
            f.append(("WARN", "HEADING_KOSONG", f"Heading kosong (paragraf #{h['idx']})."))
        if h["level"] == 2 and not seen_main:
            f.append(("WARN", "HEADING_URUTAN", f"Sub heading '{h['text'][:40]}' muncul sebelum heading utama."))
        if h["level"] == 1:
            seen_main = True
        if last is not None and h["level"] > last + 1 and h["level"] > 1:
            f.append(("WARN", "HEADING_LONCAT", f"Hierarki heading melompat dari level {last} ke {h['level']} pada '{h['text'][:40]}'."))
        if h["level"] >= 1:
            last = h["level"]
    if not a["headings"]:
        f.append(("INFO", "HEADING_TIDAK_ADA", "Tidak ada paragraf dengan gaya heading yang dikenali (Main Heading/Sub Heading/Heading n)."))
    # tabel
    if not a["tables"] and not a["captions"]:
        pass
    tcaps = [c["n"] for c in a["captions"] if c["kind"] == "tabel"]
    if tcaps and tcaps != list(range(1, len(tcaps) + 1)):
        f.append(("WARN", "NOMOR_TABEL", f"Nomor caption tabel tidak berurutan: {tcaps}"))
    if len(tcaps) != len(a["tables"]):
        f.append(("WARN", "CAPTION_VS_TABEL", f"Jumlah tabel {len(a['tables'])} tidak sama dengan jumlah caption 'Tabel n.' ({len(tcaps)})."))
    grid7 = base.get("table_grid")
    for t in a["tables"]:
        tn = t["n"]
        if not t["caption_before"]:
            f.append(("WARN", "CAPTION_HILANG", f"Tabel {tn}: tidak ada caption 'Tabel n.' tepat di atas tabel (acuan F26b: caption di atas)."))
        if not t["legend_after"]:
            f.append(("INFO", "LEGENDA_HILANG", f"Tabel {tn}: tidak ada paragraf 'Keterangan' tepat setelah tabel."))
        if t["text_width"] and t["width"] > t["text_width"] + 20:
            f.append(("ERROR", "TABEL_MELEBAR", f"Tabel {tn}: lebar {t['width']} dxa melebihi lebar teks {t['text_width']} dxa."))
        if t["grid"] and sum(t["grid"]) > (t["text_width"] or 10**9) + 40:
            f.append(("ERROR", "GRID_MELEBAR", f"Tabel {tn}: jumlah gridCol {sum(t['grid'])} dxa melebihi lebar teks."))
        if t["orient"] == "landscape":
            f.append(("WARN", "TABEL_LANDSCAPE", f"Tabel {tn} berada di seksi landscape (standar F26b portrait)."))
        if not t["header_flag"]:
            f.append(("INFO", "HEADER_TIDAK_BERULANG", f"Tabel {tn}: baris pertama tidak ditandai 'Repeat header rows'."))
        if t["layout"] != "fixed":
            f.append(("INFO", "LAYOUT_AUTOFIT", f"Tabel {tn}: tata letak autofit (acuan: fixed)."))
        if t["cols"] == 7:
            if t["header_texts"] != T.HEADERS_7:
                f.append(("WARN", "HEADER_F26B_BEDA", f"Tabel {tn} (7 kolom): header berbeda dari F26b: {t['header_texts']}"))
            ref = grid7 or T.WIDTHS_7
            if any(abs(x - y) > 15 for x, y in zip(t["grid"], ref)):
                f.append(("WARN", "LEBAR_KOLOM_BEDA", f"Tabel {tn}: lebar kolom {t['grid']} berbeda dari F26b {ref}."))
            odd = {sz: n for sz, n in t["cell_font_sizes"].items() if sz != 7.0}
            if odd:
                f.append(("WARN", "UKURAN_FONT_TABEL", f"Tabel {tn}: ukuran font sel selain 7 pt: {odd} (acuan F26b 7 pt)."))
        else:
            f.append(("INFO", "TABEL_BUKAN_7_KOLOM", f"Tabel {tn} memiliki {t['cols']} kolom (standar tabel penelitian F26b: 7 kolom)."))
        if a["mentions"].get(tn, 0) == 0:
            f.append(("INFO", "TABEL_TAK_DISEBUT", f"Tabel {tn} tidak disebut di teks ('Tabel {tn}')."))
    # revisi/komentar/placeholder
    for k in ("revisi_ins", "revisi_del", "revisi_moveFrom", "revisi_moveTo"):
        if a["flags"].get(k):
            f.append(("WARN", "REVISI_TERSISA", f"Ada {a['flags'][k]} penanda {k.split('_')[1]} (tracked changes) yang belum diselesaikan."))
    if a["has_comments"]:
        f.append(("WARN", "KOMENTAR_ADA", "Dokumen berisi komentar (comments.xml); bersihkan sebelum submit."))
    if a["flags"].get("highlight"):
        f.append(("INFO", "HIGHLIGHT", f"Ada {a['flags']['highlight']} run ber-highlight."))
    if a["placeholders"]:
        f.append(("WARN", "PLACEHOLDER", f"{len(a['placeholders'])}+ teks [dalam kurung siku] tampak seperti placeholder, contoh: {a['placeholders'][:4]}"))
    if a["empty_paragraphs_max_run"] >= 4:
        f.append(("WARN", "PARAGRAF_KOSONG_BERUNTUN", f"Ada {a['empty_paragraphs_max_run']} paragraf kosong berurutan (risiko halaman kosong/spasi manual)."))
    for m in a["page_break_issues"]:
        f.append(("WARN", "HALAMAN_KOSONG_RISIKO", m))
    # nomor halaman
    if a["header_footer"] and not any(x["page_field"] for x in a["header_footer"]):
        f.append(("INFO", "NOMOR_HALAMAN", "Header/footer tidak memiliki field PAGE (nomor halaman). Cocokkan dengan kebijakan template/jurnal."))
    if not a["header_footer"]:
        f.append(("INFO", "NOMOR_HALAMAN", "Tidak ada header/footer."))
    return f


# ---------------------------------------------------------------- render (opsional)
def render_check(ctx: Ctx, path: Path, sections: list[dict], mode: str = "auto") -> dict:
    out = {"status": "dilewati", "pages": None, "empty_pages": [], "overflow": [], "note": ""}
    if mode == "off":
        out["note"] = "render dimatikan (--render off)"
        return out
    soffice = find_exe("soffice", ctx.wb_dir) or find_exe("libreoffice", ctx.wb_dir)
    if not soffice:
        out["note"] = "LibreOffice tidak ditemukan; pemeriksaan halaman kosong/teks terpotong hasil render dilewati (Word tidak dipakai otomatis)."
        return out
    if ctx.dry_run:
        out["note"] = "dry-run: render tidak dijalankan"
        return out
    tmp = Path(tempfile.mkdtemp(prefix="nrw_render_"))
    try:
        src = tmp / "in.docx"
        shutil.copy2(path, src)
        prof = tmp / "profile"
        cmd = [soffice, f"-env:UserInstallation=file:///{prof.as_posix().lstrip('/')}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(src)]
        subprocess.run(cmd, capture_output=True, timeout=180)
        pdf = tmp / "in.pdf"
        if not pdf.exists():
            out["note"] = "konversi PDF gagal"
            return out
        out["status"] = "selesai"
        if py_module_available("fitz") or py_module_available("pymupdf"):
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
            doc = fitz.open(pdf)
            out["pages"] = doc.page_count
            s0 = sections[0] if sections else {}
            for i, page in enumerate(doc, start=1):
                words = page.get_text("words")
                imgs = page.get_images()
                if len("".join(w[4] for w in words)) < 3 and not imgs:
                    out["empty_pages"].append(i)
                rw = page.rect.width
                right_limit = rw - (s0.get("right", 1417) / 20.0) + 8
                left_limit = (s0.get("left", 1417) / 20.0) - 8
                over = [w for w in words if w[2] > right_limit or w[0] < left_limit]
                if over:
                    out["overflow"].append({"page": i, "kata": [w[4] for w in over[:6]], "jumlah": len(over)})
            doc.close()
        else:
            pdftotext = find_exe("pdftotext", ctx.wb_dir)
            if pdftotext:
                txt = subprocess.run([pdftotext, "-layout", str(pdf), "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
                pages = txt.split("\f")
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                out["pages"] = len(pages)
                out["empty_pages"] = [i for i, p in enumerate(pages, start=1) if len(p.strip()) < 3]
                out["note"] = "PyMuPDF tidak ada: deteksi teks keluar tepi dilewati."
    except Exception as e:  # noqa: BLE001
        out["note"] = f"render error: {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


# ---------------------------------------------------------------- orkestrasi + laporan
def audit_file(ctx: Ctx, docx_path: Path, baseline_paths: Optional[list[Path]] = None, render: str = "auto") -> dict:
    docx_path = Path(docx_path)
    if not docx_path.exists():
        raise WorkbenchError(f"DOCX tidak ditemukan: {docx_path}")
    pkg = DocxPackage(docx_path)
    try:
        a = audit_package(pkg)
    finally:
        pkg.close()
    base = build_baseline([p for p in baseline_paths if Path(p).exists()]) if baseline_paths else patokan_bawaan(ctx.wb_dir)
    findings = []
    if not base["sources"]:
        findings.append(("WARN", "BASELINE_TIDAK_ADA", "Dokumen acuan tidak ditemukan; perbandingan format dilewati (hanya pemeriksaan internal)."))
    else:
        findings += compare_to_baseline(a, base)
    findings += structural_findings(a, base)
    a["render"] = render_check(ctx, docx_path, a["sections"], render)
    r = a["render"]
    if r["empty_pages"]:
        findings.append(("WARN", "HALAMAN_KOSONG", f"Halaman kosong pada render: {r['empty_pages']}"))
    for o in r["overflow"]:
        findings.append(("WARN", "TEKS_KELUAR_TEPI", f"Halaman {o['page']}: {o['jumlah']} kata melewati margin, contoh {o['kata']}"))
    a["findings"] = findings
    a["baseline"] = {"sources": base["sources"], "fonts": sorted(base["fonts"]), "sizes": sorted(base["sizes"]), "colors": sorted(base["colors"])}
    return a


def report_md(a: dict, source: Path) -> str:
    L = [f"# Audit format DOCX — {a['file']}", "", f"- Berkas: `{source}`", f"- Dibuat: {now_iso()}",
         f"- Acuan: {', '.join(a['baseline']['sources']) or '-'}",
         "- Mode: baca-saja (berkas sumber tidak diubah). Pemeriksaan mekanis; bukan pengganti tinjauan visual di Word.", ""]
    cnt = Counter(f[0] for f in a["findings"])
    L.append(f"**Ringkasan temuan:** ERROR {cnt.get('ERROR', 0)} | WARN {cnt.get('WARN', 0)} | INFO {cnt.get('INFO', 0)}")
    L += ["", "## Temuan"]
    if not a["findings"]:
        L.append("Tidak ada temuan.")
    for lvl in ("ERROR", "WARN", "INFO"):
        items = [f for f in a["findings"] if f[0] == lvl]
        if items:
            L.append(f"\n### {lvl}")
            for _, code, msg in items:
                L.append(f"- `{code}` {msg}")
    L += ["", "## Halaman dan margin (dxa; 1 cm = 567 dxa)"]
    rows = []
    for i, s in enumerate(a["sections"], start=1):
        rows.append([i, f"{s.get('w')}x{s.get('h')}", s.get("orient"), s.get("top"), s.get("right"), s.get("bottom"), s.get("left"),
                     s.get("type"), s.get("cols")])
    L.append(md_table(["Seksi", "Ukuran", "Orientasi", "Atas", "Kanan", "Bawah", "Kiri", "Jenis", "Kolom"], rows))
    L += ["", "## Font, ukuran, warna efektif (jumlah karakter)"]
    rows = []
    for (ctx_, font, sz, color, b, it, u, vert), n in sorted(a["runs"].items(), key=lambda kv: -kv[1])[:40]:
        rows.append([ctx_, font, sz, color, "B" if b else "", "I" if it else "", "U" if u else "", vert, n])
    L.append(md_table(["Lokasi", "Font", "pt", "Warna", "B", "I", "U", "Vert", "Karakter"], rows))
    L += ["", "## Gaya paragraf yang dipakai"]
    rows = []
    for sname, st in a["styles"].items():
        if st["n"] + st["table_n"] == 0:
            continue
        p, r = st["p"], st["r"]
        rows.append([sname, st["n"], st["table_n"], r.get("font"), (r.get("sz") or 0) / 2 or "", r.get("color", "auto"),
                     p.get("before"), p.get("after"), p.get("line"), p.get("jc"), p.get("ind_firstLine"), dict(st["overrides"]) or ""])
    L.append(md_table(["Gaya", "Par.", "Par. tabel", "Font", "pt", "Warna", "Sblm", "Ssdh", "Baris", "Rata", "Indent 1", "Override langsung"], rows))
    L += ["", "## Struktur heading"]
    if a["headings"]:
        for h in a["headings"]:
            L.append(f"{'  ' * max(0, h['level'] - 1)}- [{h['style']}] {h['text']}")
    else:
        L.append("(tidak ada)")
    L += ["", "## Tabel"]
    rows = []
    for t in a["tables"]:
        rows.append([t["n"], f"{t['rows']}x{t['cols']}", t["width"], t["text_width"], t["orient"], t["layout"], "ya" if t["header_flag"] else "tidak",
                     t["vmerge"], t["caption_before"][:40], "ya" if t["legend_after"] else "tidak", t["cell_font_sizes"]])
    L.append(md_table(["No", "Baris x Kol", "Lebar", "Lebar teks", "Orientasi", "Layout", "Header berulang", "vMerge", "Caption", "Legenda", "Ukuran font sel (pt:karakter)"], rows) if rows else "(tidak ada tabel)")
    L += ["", "## Caption"]
    L += [f"- {c['kind']} {c['n']}: {c['text']}" for c in a["captions"]] or ["(tidak ada)"]
    L += ["", "## Header/footer"]
    L += [f"- seksi {h['section']} {h['kind']} ({h['type']}): teks='{h['text']}' nomor_halaman={h['page_field']}" for h in a["header_footer"]] or ["(tidak ada)"]
    L += ["", "## Render"]
    r = a["render"]
    L.append(f"- status: {r['status']}; halaman: {r['pages']}; halaman kosong: {r['empty_pages'] or '-'}; teks keluar tepi: {len(r['overflow'])} halaman")
    if r["note"]:
        L.append(f"- catatan: {r['note']}")
    L += ["", f"Paragraf: {a['paragraphs']} | Kata: {a['words']}", "",
          "> Batasan: audit ini membaca XML DOCX. Tata letak aktual dapat berbeda antara Word dan LibreOffice; pemeriksaan akhir tetap visual di Word."]
    return "\n".join(L) + "\n"


def to_json(a: dict) -> str:
    def conv(o):
        if isinstance(o, Counter):
            return {str(k): v for k, v in o.items()}
        if isinstance(o, dict):
            return {str(k): conv(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [conv(x) for x in o]
        if isinstance(o, set):
            return sorted(o)
        return o
    return json.dumps(conv({k: v for k, v in a.items() if k not in ("run_examples",)}), ensure_ascii=False, indent=1, default=str)
