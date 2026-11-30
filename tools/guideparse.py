"""Parse FTA guides and Public Clarifications (PDF) into the block model used by model.py / build.py.

pdfplumber supplies geometry and fonts. The result is a list of blocks:
    {"kind": "heading", "lvl": 1..4, "num": "2.1.1", "title": "..."}
    {"kind": "p", "text": "...", "level": 0, "marker": "", "note": "25,26", "box": 0, "strong": bool}
    {"kind": "defs", "rows": [(term, text, note), ...]}
    {"kind": "table", "rows": [[cell, ...], ...], "hdr": 1, "note": ""}
and a dict of footnotes {"25": "text"}.

Inline emphasis inside "text" uses the private-use marks B_ON / B_OFF (bold) that build.py turns into <strong>.
Text is never dropped: whatever the parser cannot classify becomes a plain paragraph.
"""
import collections
import re
import unicodedata

import pdfplumber

B_ON, B_OFF = "", ""
ARABIC = re.compile(r"[֐-ࣿיִ-﷿ﹰ-﻿‏‎‪-‮⁦-⁩]")
MARK = re.compile(r"⟦(\d{1,3}(?:[,–-]\d{1,3})*)⟧")           # footnote marker placeholder, ⟦25⟧, ⟦2,3⟧ or ⟦4–6⟧


MARK1 = re.compile(r"⟦(\d{1,3})⟧")        # a single marker: the start of a footnote text


def note_ids(s):
    """"2,3" -> ["2","3"]; "4–6" -> ["4","5","6"]."""
    out = []
    for part in s.split(","):
        m = re.fullmatch(r"(\d{1,3})[–-](\d{1,3})", part)
        if m and 0 < int(m.group(2)) - int(m.group(1)) < 30:
            out += [str(i) for i in range(int(m.group(1)), int(m.group(2)) + 1)]
        else:
            out.append(part)
    return out
DOTS = re.compile(r"\.{5,}\s*\d{1,3}\s*$|(?:\. ){5,}\d{1,3}\s*$")
BULLETS = {"●", "•", "o", "-", "–", "—", "■", "▪", "◦", "➢", "", "", "", "", "", "", "·", "✓", "➔", "➤", "●"}
RE_NUMMARK = re.compile(r"^(?:\(?\d{1,2}[.)]|\(?[a-z][.)]|\(?(?:ix|iv|v?i{1,3}|x{1,2})[.)]|\([ivx]+\)|\(\d{1,2}\))$")
RE_LITNUM = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?$")


# Public Clarifications are bilingual (English left, Arabic right); the English half only, unnumbered headings
BULLETIN_CFG = dict(style="bulletin", marker_max=8.6)
CLAR_CFG = dict(xmax=0.505, skipfont=("Arial", "Arabic"), style="clar", ftr=30)


CLAR_TOP = {"issue", "summary", "detailed analysis", "detailed analysis and application", "legislative references", "legislative reference",
            "background", "conclusion", "introduction", "scope", "effective date", "purpose", "analysis"}


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", "", t.lower())


def load_outline(path):
    """PDF bookmarks (a few guides carry them) as [(level, number, normalised title)]; [] when there are none."""
    try:
        import pypdf
        r = pypdf.PdfReader(path)
        out = []

        def walk(items, lvl):
            for x in items:
                if isinstance(x, list):
                    walk(x, lvl + 1)
                else:
                    t = re.sub(r"\s+", " ", str(x.title)).strip()
                    m = re.match(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$", t)
                    try:
                        pg = r.get_destination_page_number(x) + 1
                    except Exception:
                        pg = 0
                    out.append((lvl, m.group(1) if m else "", norm_title(m.group(2) if m else t), m.group(2) if m else t, pg))
        walk(r.outline, 1)
        return out
    except Exception:
        return []


def is_bold(fn):
    f = fn.lower()
    return "bold" in f or "black" in f or f.endswith(",b") or "-bd" in f


def is_ital(fn):
    f = fn.lower()
    return "italic" in f or "oblique" in f


class Line:
    __slots__ = ("page", "words", "x0", "x1", "top", "bottom", "size", "bold", "text", "color", "boxed", "kind",
                 "ital", "mk_first", "rich")

    def __init__(self, page, words):
        self.page = page
        self.words = words
        self.x0 = min(w["x0"] for w in words)
        self.x1 = max(w["x1"] for w in words)
        self.top = min(w["top"] for w in words)
        self.bottom = max(w["bottom"] for w in words)
        main = [w for w in words if not w.get("marker")]
        ref = main or words
        self.size = round(max(w["size"] for w in ref), 1)
        self.bold = all(w["bold"] for w in ref)
        self.ital = all(w["ital"] for w in ref)
        self.color = tuple(round(c, 1) for c in (ref[0].get("color") or ()))
        self.boxed = 0
        self.kind = None
        self.text = self.make_text(words, inline=False)
        self.rich = self.make_text(words, inline=True)

    @staticmethod
    def make_text(words, inline=True):
        """Join the words of a line; markers stick to the word before them; bold runs get B_ON / B_OFF."""
        out, bold = "", False
        for w in words:
            t = w["text"]
            if w.get("marker"):
                out += "\u27e6" + t + "\u27e7"
                continue
            sep = " " if out and not out.endswith("\u27e7") else ""
            if out.endswith("\u27e7"):
                sep = " "
            if inline:
                if w["bold"] and not bold:
                    out += sep + B_ON + t
                    bold = True
                    continue
                if not w["bold"] and bold:
                    out += B_OFF
                    bold = False
            out += sep + t
        if inline and bold:
            out += B_OFF
        return out


def clean(s):
    s = unicodedata.normalize("NFC", s.replace(" ", " ").replace("​", "").replace("", "•").replace("", "▪"))
    return re.sub(r"[ \t]+", " ", s).strip()


_HY_END = re.compile(r"[A-Za-z][-\u2010][\ue000-\ue00f]*$")
_HY_NEXT = re.compile(r"[\ue000-\ue00f]*(?!(?:and|or)\b)[A-Za-z0-9]", re.I)


def glue(a, b):
    """Joins two lines of one text with a space, but not after a hyphen that ends a line: that is the hyphen of the word (Non-/Resident)."""
    if not a:
        return b
    if not b:
        return a
    return a + b if _HY_END.search(a) and _HY_NEXT.match(b) else a + " " + b


def cell_lines(c):
    """The lines of a table cell as one text (see glue)."""
    return glue_all((c or "").split("\n"))


def glue_all(parts):
    out = ""
    for p in parts:
        out = glue(out, p)
    return out


def page_words(page, cfg):
    W = page.width
    ws = page.extract_words(extra_attrs=["fontname", "size", "non_stroking_color"], x_tolerance=1.5, y_tolerance=2,
                            keep_blank_chars=False, use_text_flow=False)
    out = []
    xmax = cfg.get("xmax")
    for w in ws:
        if xmax and w["x0"] > W * xmax:
            continue
        if ARABIC.search(w["text"]):
            continue
        if cfg.get("skipfont") and any(f in w["fontname"] for f in cfg["skipfont"]):
            continue
        w["bold"] = is_bold(w["fontname"])
        w["ital"] = is_ital(w["fontname"])
        w["color"] = w.get("non_stroking_color")
        out.append(w)
    return out


def cluster_lines(words, body, marker_max=None):
    """Group words by baseline; raised small numbers become footnote markers of the line they sit on."""
    marker_max = marker_max or body * 0.8
    main = [w for w in words if not (re.fullmatch(r"\d{1,3}(?:[,–-]\d{1,3})*", w["text"]) and w["size"] <= marker_max)]
    small = [w for w in words if w not in main]
    rows = []
    for w in sorted(main, key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(rows[-1][0] - w["bottom"]) <= 2.2:
            rows[-1][1].append(w)
        else:
            rows.append([w["bottom"], [w]])
    lines = []
    for _, ws in rows:
        ws.sort(key=lambda w: w["x0"])
        lines.append(ws)
    orphan = []
    for s in small:
        host = None
        for ws in lines:
            top = min(w["top"] for w in ws)
            bot = max(w["bottom"] for w in ws)
            sz = max(w["size"] for w in ws)
            if top - 4 <= s["top"] and s["bottom"] <= bot + 3 and sz >= s["size"] * 1.2 and \
                    (s["x0"] >= min(w["x0"] for w in ws) - 22) and s["x0"] <= max(w["x1"] for w in ws) + 12:
                host = ws
                break
        if host is None:
            orphan.append(s)
            continue
        s = dict(s, marker=True)
        host.append(s)
        host.sort(key=lambda w: w["x0"])
    for s in orphan:                       # small numbers that sit on no line: ordinary words (table cells, axis labels ...)
        lines.append([s])
    lines.sort(key=lambda ws: (min(w["top"] for w in ws)))
    return lines


class Doc:
    def __init__(self, path, cfg=None):
        self.path = path
        self.cfg = cfg or {}
        self.pages = []                 # per page: dict(lines=[Line], H=, W=, tables=[], boxes=[])
        self.body = 12.0
        self.margin = 72.0
        self.pitch = 14.0
        self.right = 540.0
        self.loose = False

    # ------------------------------------------------------------------ pass 1
    def load(self):
        pdf = pdfplumber.open(self.path)
        raw = []
        sizes = collections.Counter()
        for pi, page in enumerate(pdf.pages):
            ws = page_words(page, self.cfg)
            for w in ws:
                sizes[round(w["size"])] += len(w["text"])
            raw.append((page, ws))
        tot = sum(sizes.values()) or 1
        big = [sz for sz, n in sizes.items() if n / tot >= 0.25]
        self.body = float(max(big)) if big else (float(sizes.most_common(1)[0][0]) if sizes else 12.0)
        for pi, (page, ws) in enumerate(raw):
            boxes = self.find_boxes(page)
            if self.cfg.get("qbox"):
                qbox_numbers(ws, boxes)
            lines = [Line(pi + 1, wl) for wl in cluster_lines(ws, self.body, self.cfg.get("marker_max"))]
            info = dict(lines=lines, H=page.height, W=page.width, tables=[], boxes=[])
            info["boxes"] = boxes
            info["tables"] = self.find_tables(page, info["boxes"])
            if self.cfg.get("boxtables"):
                info["tables"] += self.find_box_tables(page, info["boxes"])
            if pi + 1 in self.cfg.get("ruled", ()):    # a table with many blank cells, read from its border lines (the whole page as a "box")
                info["tables"] += self.find_box_tables(page, [(60, 60, page.width - 60, page.height - 57)])
            info["figs"] = [f for f in self.cfg.get("figs", []) if f["page"] == pi + 1]
            for f in info["figs"]:                      # a drawing that is shown as a picture: the text lines inside it are dropped
                x0, t0, x1, b0 = f["bbox"]
                info["lines"] = [l for l in info["lines"] if not (t0 - 1 <= (l.top + l.bottom) / 2 <= b0 + 1 and x0 - 3 <= (l.x0 + l.x1) / 2 <= x1 + 3)]
            self.pages.append(info)
        pdf.close()
        xs = collections.Counter(round(l.x0) for p in self.pages for l in p["lines"] if abs(l.size - self.body) < 0.6 and len(l.text) > 40)
        self.margin = float(xs.most_common(1)[0][0]) if xs else 72.0
        dys = collections.Counter()
        rights = []
        for p in self.pages:
            L = [l for l in p["lines"] if abs(l.size - self.body) < 0.6]
            for a, b in zip(L, L[1:]):
                if 0 < b.top - a.top < 40:
                    dys[round(b.top - a.top)] += 1
            rights += [l.x1 for l in L if len(l.text) > 50]
        self.pitch = float(dys.most_common(1)[0][0]) if dys else 14.0
        rights.sort()
        self.right = rights[int(len(rights) * 0.9)] if rights else 540.0
        self.loose = self.pitch > 1.5 * self.body

    def find_boxes(self, page):
        out = []
        W = page.width
        for r in page.rects:
            col = r.get("non_stroking_color")
            if not r.get("fill") or col is None:
                continue
            if not isinstance(col, (int, float)) and not all(isinstance(x, (int, float)) for x in col):
                continue                    # pattern / named colours
            c = col if isinstance(col, (int, float)) else (col[0] if len(col) == 1 else None)
            if len(col) == 3 if hasattr(col, "__len__") else False:
                if max(col) - min(col) < 0.03:
                    c = col[0]
            if c is None or not (0.75 <= c <= 0.93):
                continue
            w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
            if w >= W * 0.55 and h >= 28 and h < page.height * 0.95:
                out.append((r["x0"], r["top"], r["x1"], r["bottom"]))
        # keep outermost only
        out = [b for b in out if not any(o is not b and o[0] <= b[0] + 1 and o[1] <= b[1] + 1 and o[2] >= b[2] - 1 and o[3] >= b[3] - 1 and o != b for o in out)]
        return sorted(set(out), key=lambda b: b[1])

    def find_box_tables(self, page, boxes):
        """Tables drawn inside a shaded box (Example boxes of the guides): the cell borders are thin black rectangles, the cells are grey
        like the box, so the usual table finder sees one big table. The borders are grouped into tables and read with explicit lines."""
        def dark(col):
            if col is None:
                return False
            if isinstance(col, (int, float)):
                return col < 0.2
            return all(isinstance(x, (int, float)) and x < 0.2 for x in col)
        hs, vs = [], []
        for r in page.rects:
            if not r.get("fill") or not dark(r.get("non_stroking_color")):
                continue
            w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
            if h <= 2.5 and w >= 12:
                hs.append(r)
            elif w <= 2.5 and h >= 6:
                vs.append(r)
        res = []
        for b in boxes:
            def frame_v(r):                                  # the black frame of the box itself
                xc = (r["x0"] + r["x1"]) / 2
                return abs(xc - b[0]) <= 2.5 or abs(xc - b[2]) <= 2.5
            bv = sorted([r for r in vs if r["x0"] >= b[0] - 1 and r["x1"] <= b[2] + 1 and r["top"] >= b[1] - 1 and r["bottom"] <= b[3] + 1
                         and not frame_v(r)], key=lambda r: r["top"])
            groups = []
            for r in bv:
                if groups and r["top"] <= groups[-1][1] + 5:
                    groups[-1][1] = max(groups[-1][1], r["bottom"])
                    groups[-1][2].append(r)
                else:
                    groups.append([r["top"], r["bottom"], [r]])
            for top, bot, members in groups:
                xs = sorted(set(round((r["x0"] + r["x1"]) / 2, 1) for r in members))
                cx = []
                for x in xs:
                    if not cx or x - cx[-1] > 2.5:
                        cx.append(x)
                if len(cx) < 3:
                    continue
                x0, x1 = cx[0], cx[-1]
                hh = [r for r in hs if top - 5 <= r["top"] <= bot + 5 and r["x0"] >= x0 - 3 and r["x1"] <= x1 + 3
                      and not (r["x0"] <= b[0] + 1.5 and r["x1"] >= b[2] - 1.5)]
                cy = []                                          # a row border is drawn cell by cell: the pieces on one level must cover most of the width
                for y in sorted(set(round((r["top"] + r["bottom"]) / 2, 1) for r in hh)):
                    if not cy or y - cy[-1][0] > 2.5:
                        cy.append([y, 0.0])
                    cy[-1][1] += sum(r["x1"] - r["x0"] for r in hh if abs((r["top"] + r["bottom"]) / 2 - y) < 0.05)
                cy = [y for y, cov in cy if cov >= 0.7 * (x1 - x0)]
                if len(cy) < 2 or len(cx) < 3:
                    continue
                try:
                    tb = page.crop((max(0, x0 - 2), max(0, cy[0] - 2), min(page.width, x1 + 2), min(page.height, cy[-1] + 2)))
                    # raised small numbers are footnote markers: they are taken out of the cell text and put back as ⟦n⟧ after it
                    sizes = sorted(c["size"] for c in tb.chars if not c["text"].isspace())
                    lim = 0.8 * sizes[len(sizes) // 2] if sizes else 0
                    mk = [c for c in tb.chars if c["size"] <= lim and c["text"] in "0123456789,"]
                    keep = set(id(c) for c in mk)
                    tb = tb.filter(lambda o: o.get("object_type") != "char" or id(o) not in keep)
                    rows = tb.extract_table(dict(vertical_strategy="explicit", explicit_vertical_lines=cx, horizontal_strategy="explicit",
                                                 explicit_horizontal_lines=cy, text_x_tolerance=1.5, text_y_tolerance=2))
                except Exception:
                    rows, mk = None, []
                if not rows:
                    continue
                grp = []
                for c in sorted(mk, key=lambda c: (round(c["top"]), c["x0"])):
                    if grp and abs(grp[-1][-1]["top"] - c["top"]) < 1.5 and -1.5 <= c["x0"] - grp[-1][-1]["x1"] < 2.5:
                        grp[-1].append(c)
                    else:
                        grp.append([c])
                for g in grp:
                    n = "".join(c["text"] for c in g).strip(",")
                    xm, ym = (g[0]["x0"] + g[-1]["x1"]) / 2, (g[0]["top"] + g[0]["bottom"]) / 2
                    ci = [j for j in range(len(cx) - 1) if cx[j] <= xm < cx[j + 1]]
                    ri = [i for i in range(len(cy) - 1) if cy[i] <= ym < cy[i + 1]]
                    if re.fullmatch(r"\d{1,3}(?:,\d{1,3})*", n) and ci and ri and ri[0] < len(rows) and ci[0] < len(rows[ri[0]]):
                        rows[ri[0]][ci[0]] = (rows[ri[0]][ci[0]] or "") + "\u27e6" + n + "\u27e7"
                res.append(dict(bbox=(x0, cy[0], x1, cy[-1]), rows=rows, keepnl=True))
        return res

    def find_tables(self, page, boxes):
        res = []
        try:
            tabs = page.find_tables()
        except Exception:
            return res
        for t in tabs:
            x0, top, x1, bot = t.bbox
            if any(abs(x0 - b[0]) < 8 and abs(top - b[1]) < 8 and abs(x1 - b[2]) < 8 and abs(bot - b[3]) < 8 for b in boxes):
                continue
            rows = t.extract()
            nrows, ncols = len(rows), max((len(r) for r in rows), default=0)
            filled = sum(1 for r in rows for c in r if c and c.strip())
            if nrows < 2 or ncols < 2 or filled < 0.45 * nrows * ncols:
                continue
            if (x1 - x0) < 120 or (bot - top) < 30:
                continue
            res.append(dict(bbox=(x0, top, x1, bot), rows=rows))
        return res


def render_figs(pdf_path, cfg, out_dir):
    """Pictures of the drawings listed in cfg["figs"] (page, bbox in points, src = file name): the region of the PDF page as a small PNG.
    "white": the grey of a shaded box behind the drawing becomes white."""
    import os
    import subprocess
    import tempfile
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    dpi = 200
    k = dpi / 72.0
    for f in cfg.get("figs", []):
        x0, t0, x1, b0 = f["bbox"]
        with tempfile.TemporaryDirectory() as td:
            base = os.path.join(td, "f")
            subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(f["page"]), "-l", str(f["page"]), "-x", str(int(x0 * k)), "-y", str(int(t0 * k)),
                            "-W", str(int((x1 - x0) * k)), "-H", str(int((b0 - t0) * k)), "-png", "-singlefile", pdf_path, base], check=True)
            im = Image.open(base + ".png").convert("RGB")
        if f.get("white"):
            px = im.load()
            for y in range(im.height):
                for x in range(im.width):
                    r, g, b = px[x, y]
                    if abs(r - 217) <= 3 and abs(g - 217) <= 3 and abs(b - 217) <= 3:
                        px[x, y] = (255, 255, 255)
        im = im.quantize(colors=48, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        im.save(os.path.join(out_dir, f["src"]), optimize=True)
        f["w"], f["h"] = im.size


# ---------------------------------------------------------------------------------------------- pass 2
def norm_rep(t):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", t.strip().lower()))


def qbox_numbers(words, boxes):
    """Tax Return guide: every question sits in a grey box with its number in a left cell, centred between the lines.
    The number is moved onto the first line of the question so that the box reads "5.4.1 Did the Taxable Person ...?"."""
    for b in boxes:
        band = [w for w in words if b[1] - 2 <= (w["top"] + w["bottom"]) / 2 <= b[3] + 2]
        nums = [w for w in band if re.match(r"^\d{1,2}(?:\.\d{1,2})+\.?$", w["text"]) and w["x1"] <= b[0] + 0.2 * (b[2] - b[0])]
        rest = [w for w in band if w not in nums and w["x0"] >= b[0] - 3]
        if not nums or not rest:
            continue
        first = min(rest, key=lambda w: w["top"])
        for n in nums:
            n["top"], n["bottom"] = first["top"], first["bottom"]


def in_box(l, boxes, left=3):
    cy = (l.top + l.bottom) / 2
    for i, b in enumerate(boxes):
        if b[1] - 2 <= cy <= b[3] + 2 and l.x0 >= b[0] - left and l.x1 <= b[2] + 6:
            return i + 1
    return 0


def in_table(l, tables):
    cy = (l.top + l.bottom) / 2
    x = (l.x0 + l.x1) / 2
    for i, t in enumerate(tables):
        b = t["bbox"]
        if b[1] - 1 <= cy <= b[3] + 1 and b[0] - 3 <= x <= b[2] + 3:
            return i + 1
    return 0


class Builder:
    def __init__(self, doc):
        self.d = doc
        self.cfg = doc.cfg
        self.notes = {}
        self.page_notes = {}
        self.uid = {}
        self.blocks = []
        self.cover = []
        self.toc_pages = set()
        self.endnotes = {}
        self.auto2 = True
        self.outline = load_outline(doc.path) if doc.cfg.get("style") != "clar" else []
        self.optr = 0

    # -- classification helpers
    def strip_noise(self):
        d = self.d
        npages = len(d.pages)
        rep = collections.Counter()
        for p in d.pages:
            seen = set()
            for l in p["lines"]:
                if l.top > p["H"] * 0.85 or l.top < p["H"] * 0.12:
                    seen.add(norm_rep(l.text))
            rep.update(seen)
        repeated = {k for k, c in rep.items() if c >= max(3, 0.3 * npages) and k}
        for pi, p in enumerate(d.pages):
            keep = []
            for l in p["lines"]:
                if l.top < self.cfg.get("hdr", 62) or l.top > p["H"] - self.cfg.get("ftr", 72):
                    continue
                if norm_rep(l.text) in repeated and (l.top > p["H"] * 0.85 or l.top < p["H"] * 0.12):
                    continue
                keep.append(l)
            p["lines"] = keep

    def find_toc(self):
        d = self.d
        if self.cfg.get("style") == "clar":
            first = d.pages[0]["lines"]
            k = next((i for i, l in enumerate(first) if l.bold and l.text.strip().lower() in ("issue", "summary", "background")), 0)
            self.cover = first[:k]
            d.pages[0]["lines"] = first[k:]
            self.first = 0
            return
        for pi, p in enumerate(d.pages):
            n = sum(1 for l in p["lines"] if DOTS.search(l.text))
            if n >= 3:
                self.toc_pages.add(pi)
        first_after = (max(self.toc_pages) + 1) if self.toc_pages else 0
        if not self.toc_pages and self.cfg.get("cover", True) and len(d.pages) > 3 and self.cfg.get("has_cover", False):
            first_after = 1
        self.first = first_after
        # cover = everything before the first TOC page
        lo = min(self.toc_pages) if self.toc_pages else 0
        for pi in range(lo):
            self.cover += d.pages[pi]["lines"]

    def split_footnotes(self, p):
        """Remove the footnote zone from the page's lines and record the notes."""
        lines = p["lines"]
        body = self.d.body
        zone = []
        i = len(lines)
        while i > 0:
            l = lines[i - 1]
            if l.size <= body - 1.4 and l.top > p["H"] * 0.5 and not l.boxed and not l.kind == "table":
                zone.insert(0, l)
                i -= 1
            else:
                break
        if not zone:
            return
        start = next((k for k, l in enumerate(zone) if MARK1.match(l.text)), None)
        if start is None:
            return
        zone = zone[start:]
        cut = len(lines) - len(zone)
        p["lines"] = lines[:cut]
        cur = None
        pn = self.page_notes.setdefault(zone[0].page, {})
        for l in zone:
            m = MARK1.match(l.text)
            if m:
                cur = m.group(1)
                pn[cur] = clean(l.text[m.end():])
            elif cur:
                pn[cur] += " " + clean(l.text)

    def collect_endnotes(self):
        """Public Clarifications keep their footnotes after the "Legislative References" list, numbered through the document."""
        self.endnotes = {}
        if self.cfg.get("style") != "clar":
            return
        state, cur = 0, None
        for p in self.d.pages:
            keep = []
            for l in p["lines"]:
                if state == 0:
                    if l.bold and l.text.strip().lower().startswith("legislative"):
                        state = 1
                    keep.append(l)
                    continue
                m = MARK1.match(l.text)
                if not m:                       # a bare number starts a note only if it is a new one (a wrapped line may begin with "4 of ...")
                    m = re.match(r"^(\d{1,2})\s+(?=\S)", l.text)
                    if m and m.group(1) in self.endnotes:
                        m = None
                if self.cfg.get("endnum"):         # the note number is typed as "1." in the text size
                    m = m or re.match(r"^(1)\.(?:\s+|$)", l.text)
                    if m and state == 1 and m.group(1) == "1":
                        state = 2
                if m and (state == 2 or (l.size < self.d.body and int(m.group(1)) == 1)):
                    cur = m.group(1)
                    self.endnotes[cur] = clean(l.text[m.end():]).strip()
                    state = 2
                    continue
                if state == 2 and cur:
                    self.endnotes[cur] += " " + clean(l.text)
                    continue
                keep.append(l)
            p["lines"] = keep

    def sync_outline(self, title):
        """A heading found by its number moves the bookmark pointer past the matching entry."""
        t = norm_title(title)
        for k in range(self.optr, min(self.optr + 4, len(self.outline))):
            if self.outline[k][2] == t:
                self.optr = k + 1
                return

    def heading_info(self, l):
        """(level, literal-number-or-None, title-start-x) when the line is a heading, else None."""
        d = self.d
        txt = re.sub(r"⟦\d+⟧", "", l.text).strip()
        if self.cfg.get("style") == "clar":
            # Public Clarifications: unnumbered headings, bold = level 1, bold italic or italic = level 2
            if l.boxed or not txt or len(txt) > 150:
                return None
            if l.bold:
                if l.size < d.body - 0.6 and not txt.startswith("Legislative"):
                    return None
                top = txt.rstrip(":").strip().lower() in CLAR_TOP
                return (1 if (top and not l.ital) else 2, None, l.x0)
            if l.ital and l.size >= d.body - 0.6 and not txt.endswith((".", ";", ":", ",")) and abs(l.x0 - d.margin) < 4:
                return (2, None, l.x0)
            return None
        if not l.bold or l.boxed:
            return None
        if not txt or len(txt) > 230:
            return None
        if self.outline:
            lt = norm_title(txt)
            for k in range(self.optr, min(self.optr + 4, len(self.outline))):
                lvl, num, nt, otitle, opg = self.outline[k]
                if lt and len(lt) >= 4 and (nt == lt or (nt.startswith(lt) and len(lt) >= 12)) and l.x0 - d.margin < 90 \
                        and (not opg or abs(l.page - opg) <= 1):
                    ws = [w for w in l.words if not w.get("marker")]
                    if not RE_LITNUM.match(ws[0]["text"]) or len(ws) < 2:
                        self.optr = k + 1
                        return (lvl, None, l.x0, num, otitle, max(0, len(nt) - len(lt)))
                    break
        ws = [w for w in l.words if not w.get("marker")]
        first = ws[0]["text"]
        lit = None
        mm = RE_LITNUM.match(first)
        if mm and len(ws) > 1 and "." in first.rstrip(".") + "." and l.size >= d.body - 0.6:
            lit = mm.group(1)
        # a real heading is one run of text; a gap inside means table-like cells
        gaps = [ws[i + 1]["x0"] - ws[i]["x1"] for i in range(len(ws) - 1)]
        gaps_main = gaps[1:] if lit else gaps
        if gaps_main and max(gaps_main) > 2.2 * l.size:
            return None
        indent = l.x0 - d.margin
        if l.size >= d.body + 3:
            return (1, lit, ws[1]["x0"] if lit else l.x0)
        if lit:
            return (len(lit.split(".")), lit, ws[1]["x0"])
        if self.auto2 and indent >= 25 and l.size >= d.body - 0.6 and not txt.endswith(":") and indent < 60:
            return (2, None, l.x0)
        return None

    def build_pc(self):
        """Summary of FTA Private Clarifications: topic headings, then Q / A paragraphs with page footnotes numbered through the document."""
        d = self.d
        blocks, notes = [], {}
        cur = None
        counter = 0
        started = False

        def flush():
            nonlocal cur
            if not cur:
                return
            text = glue_all(cur["parts"])
            ids = []
            for m in MARK.finditer(text):
                ids += note_ids(m.group(1))
            text = MARK.sub("", text)
            text = re.sub(r"\s+([,.;:)?!])", r"\1", text)
            text = re.sub(r"\bI n\b", "In", text)             # kerning gap in the source text layer
            text = clean(text)
            if text.replace(B_ON, "").replace(B_OFF, "").strip():
                b = dict(kind="p", text=text, level=cur.get("level", 0), marker=cur["marker"], page=cur["page"])
                if cur["marker"] == "Q":
                    b["strong"] = True
                if cur["marker"] is None and blocks and blocks[-1]["kind"] == "p":
                    b["cont"] = True                       # a further paragraph of the same question or answer
                if ids:
                    b["note"] = ",".join(dict.fromkeys(ids))
                blocks.append(b)
            cur = None

        for p in d.pages:
            lines = list(p["lines"])
            if not lines:
                continue
            # page number at the foot
            if lines[-1].text.strip().isdigit() and lines[-1].top > p["H"] - 70:
                lines.pop()
            # footnote zone: from the first small line that starts with a marker in the lower part of the page
            zone = next((k for k, l in enumerate(lines) if l.top > p["H"] * 0.4 and MARK1.match(l.text)), None)
            if zone is not None:
                curn = None
                for l in lines[zone:]:
                    m = MARK1.match(l.text)
                    if m:
                        curn = m.group(1)
                        notes[curn] = clean(l.text[m.end():])
                    elif curn:
                        if re.match(r"Article\s", l.text) and re.search(r"\b(?:19|20)\d\d$", notes[curn]) and str(int(curn) + 1) not in notes:
                            curn = str(int(curn) + 1)        # a note whose number is missing in the source
                            notes[curn] = clean(l.text)
                        else:
                            notes[curn] += " " + clean(l.text)
                lines = lines[:zone]
            prev = None
            for l in lines:
                txt = re.sub(r"⟦[\d,–-]+⟧", "", l.text).strip()
                if not txt:
                    continue
                if l.bold and 12.4 <= l.size <= 14.5:                  # topic heading
                    started = True
                    if prev is not None and prev[0] == "h" and prev[1].page == l.page and l.top - prev[1].bottom < 6:
                        blocks[-1]["title"] += " " + clean(txt)
                    else:
                        flush()
                        counter += 1
                        blocks.append(dict(kind="heading", lvl=1, num=str(counter), title=clean(txt), page=l.page, literal=False, nonum=True))
                    prev = ("h", l)
                    continue
                if not started:
                    continue
                first = l.words[0]
                gap_before = cur is not None and (cur["last"].page != l.page or l.top - cur["last"].top > 1.3 * d.pitch)
                is_qa = first["text"] in ("Q", "A") and not first.get("marker") and len(l.words) > 1 and (
                    (first["bold"] and (not l.words[1]["bold"] or l.words[1]["text"] == "I"))
                    or (first["text"] == "A" and cur is not None and cur["marker"] == "Q" and gap_before))     # an "A" that lost its bold in the source
                if is_qa:
                    flush()
                    ws = l.words[1:]
                    rich = Line.make_text(ws, inline=True) if ws else ""
                    cur = dict(parts=[rich], marker=first["text"], page=l.page, last=l)
                    prev = ("p", l)
                    continue
                mk = self.marker_of(l)
                if mk:                                               # list item inside an answer
                    flush()
                    ws = [w for w in l.words if not w.get("marker")][1:]
                    rest = [w for w in l.words if w.get("marker") or w in ws]
                    cur = dict(parts=[Line.make_text(rest, inline=True)], marker=mk, level=1, page=l.page, last=l)
                    prev = ("p", l)
                    continue
                if cur is None:
                    cur = dict(parts=[], marker=None, page=l.page, last=l)
                    cur["parts"].append(l.rich)
                    prev = ("p", l)
                    continue
                pl = cur["last"]
                if pl.page == l.page:
                    newpar = l.top - pl.top > 1.3 * d.pitch
                else:       # across a page break: continue only when the paragraph looks unfinished
                    newpar = bool(re.search(r"[.?!:”\")]\s*(?:⟦[\d,–-]+⟧)*$", pl.text)) and l.text[:1].isupper()
                if newpar:
                    flush()
                    cur = dict(parts=[l.rich], marker=None, page=l.page, last=l)
                else:
                    cur["parts"].append(l.rich)
                cur["last"] = l
                prev = ("p", l)
        flush()
        fixed = {}
        for n, t in notes.items():                   # a number glued to the end of the line above starts the next note
            parts = re.split(r"⟦(\d{1,3})⟧", t)
            fixed[n] = clean(parts[0])
            for k in range(1, len(parts), 2):
                fixed[parts[k]] = clean(parts[k + 1])
        self.notes = dict(sorted(fixed.items(), key=lambda kv: int(kv[0])))
        while blocks and blocks[-1]["kind"] == "p" and re.fullmatch(r"Thank you!?", blocks[-1]["text"], re.I):
            blocks.pop()
        self.blocks = blocks
        return blocks

    def build_bulletin(self):
        """Basic Tax Information Bulletin: a cover page, then numbered questions (large bold headings) with short answers, tables
        and footnotes that sit at the foot of the page (number in a larger font than the text)."""
        d = self.d
        blocks, notes = [], {}
        cur = None
        counter = 0
        uid = {}

        def flush():
            nonlocal cur
            if not cur:
                return
            text = clean(glue_all(cur["parts"]))
            ids = []
            for m in MARK.finditer(text):
                for n in note_ids(m.group(1)):
                    if (cur["page"], n) in uid:
                        ids.append(uid[(cur["page"], n)])
            text = clean(re.sub(r"\s+([,.;:)?!])", r"\1", MARK.sub("", text)))
            if text.replace(B_ON, "").replace(B_OFF, "").strip():
                b = dict(kind="p", text=text, level=cur["level"], marker=cur["marker"], page=cur["page"])
                if ids:
                    b["note"] = ",".join(dict.fromkeys(ids))
                blocks.append(b)
            cur = None

        pdf = pdfplumber.open(d.path)
        tb = None                       # a table without ruling lines (header "No. / Applicable condition / Explanation"): collected word by word
        HEAD = {"Applicable", "condition", "to", "the", "Taxable", "Person", "No.", "Explanation"}

        def close_table():
            nonlocal tb
            if not tb:
                return
            nums = sorted((w["top"], w["text"]) for w in tb["words"] if w["col"] == 0 and w["text"].isdigit())
            rows = {n: ["", "", ""] for _, n in nums}
            order = []
            for w in sorted(tb["words"], key=lambda w: (w["page"], w["top"], w["x0"])):
                if w["head"]:
                    continue
                if w["col"] == 0 and w["text"].isdigit():
                    rows[w["text"]][0] = w["text"]
                    order.append(w["text"])
                    continue
                own = [n for t, n in nums if t <= w["top"] + 12] if w["page"] == nums[0][0] or True else []
                if own:
                    cell = rows[own[-1]]
                    cell[w["col"]] = (cell[w["col"]] + " " + w["text"]).strip()
            flush()
            blocks.append(dict(kind="table", rows=[["No.", "Applicable condition to the Taxable Person", "Explanation"]] + [rows[n] for n in order],
                               hdr=1, page=tb["page"]))
            tb = None

        for pi, p in enumerate(d.pages):
            if pi == 0:
                continue                                              # cover page
            H = p["H"]
            lines = [l for l in p["lines"] if not in_table(l, p["tables"])]
            # footnotes: text smaller than the body in the lower part of the page; each starts with its number (a larger digit at the left)
            zone = [l for l in lines if l.top > H * self.cfg.get("ftop", 0.8) and any(
                w["size"] <= d.body - 1.5 and w["size"] >= 8.5 for w in l.words if not w.get("marker"))]
            if zone:
                allw = [w for l in zone for w in l.words]
                txtsz = collections.Counter(round(w["size"]) for w in allw if not w.get("marker") and not w["text"].isdigit()).most_common(1)
                txtsz = txtsz[0][0] if txtsz else 9

                def is_num(w):
                    return w["text"].isdigit() and w["x0"] < 70 and (w.get("marker") or abs(w["size"] - txtsz) > self.cfg.get("numdiff", 1.5))
                zw = sorted(allw, key=lambda w: (w["top"], w["x0"]))
                starts = sorted((w["top"], w["text"]) for w in zw if is_num(w))
                parts = {n: [] for _, n in starts}
                for w in zw:
                    if is_num(w):
                        continue
                    own = [n for t, n in starts if t <= w["top"] + 2]
                    if own:
                        parts[own[-1]].append(w["text"])
                for n, ws in parts.items():
                    uid[(pi + 1, n)] = str(len(notes) + 1)
                    notes[uid[(pi + 1, n)]] = clean(glue_all(ws))
                zs = {id(l) for l in zone}
                lines = [l for l in lines if id(l) not in zs]
            items = [(l.top, "line", l) for l in lines] + [(t["bbox"][1], "table", t) for t in p["tables"]]
            items.sort(key=lambda it: it[0])
            prev_head = None
            tabs = pdf.pages[pi].find_tables() if p["tables"] else []
            for top, kind, obj in items:
                if kind == "table":
                    flush()
                    rows = obj["rows"]
                    for t in tabs:                                       # read again with a tolerance that keeps the spaces between words
                        if all(abs(x - y) < 1 for x, y in zip(t.bbox, obj["bbox"])):
                            rows = t.extract(x_tolerance=1.5)
                    rows = [[clean(cell_lines(c)) for c in r] for r in rows]
                    if blocks and blocks[-1]["kind"] == "table" and blocks[-1]["page"] == pi and len(blocks[-1]["rows"][0]) == len(rows[0]) \
                            and top < 150:
                        if rows and blocks[-1]["rows"][0] == rows[0]:
                            rows = rows[1:]
                        blocks[-1]["rows"] += rows
                        blocks[-1]["page"] = pi + 1
                    else:
                        blocks.append(dict(kind="table", rows=rows, hdr=1, page=pi + 1))
                    prev_head = None
                    continue
                l = obj
                lw = [w for w in l.words if not w.get("marker")]
                if tb is None and any(w["text"] == "Explanation" for w in lw):
                    flush()
                    tb = dict(words=[], page=l.page, headdone=False)
                if tb is not None:
                    if l.x0 < 50 and not lw[0]["text"].isdigit():              # text below the table
                        tb["page_end"] = l.page
                        close_table()
                    else:
                        allhead = all(w["text"] in HEAD for w in lw)
                        if not allhead:
                            tb["headdone"] = True
                        head = allhead and (not tb["headdone"] or l.top < 125)
                        for w in lw:
                            col = 0 if w["x0"] < 100 else (1 if w["x0"] < 270 else 2)
                            tb["words"].append(dict(page=l.page, top=w["top"] + (l.page - tb["page"]) * 1000, x0=w["x0"], text=w["text"], col=col, head=head))
                        continue
                if len(lw) == 1 and lw[0]["text"].isdigit() and lw[0]["size"] <= max(self.cfg.get("marker_max", 8.6), 0.66 * d.body) and cur is not None:
                    cur["parts"].append("\u27e6" + lw[0]["text"] + "\u27e7")      # a footnote mark that sits between two lines
                    continue
                big = [w for w in l.words if not w.get("marker") and w["size"] >= d.body + 3 and w["bold"]]
                if big:
                    title = clean(" ".join(w["text"] for w in big if not (w["text"].isdigit() and w["x0"] < 60)))
                    if not title:
                        continue                                       # the question number standing alone
                    if prev_head is not None and prev_head.page == l.page and l.top - prev_head.bottom < 30:
                        blocks[-1]["title"] += " " + title
                    else:
                        flush()
                        counter += 1
                        blocks.append(dict(kind="heading", lvl=1, num=str(counter), title=title, page=l.page, literal=True))
                    prev_head = l
                    continue
                prev_head = None
                words = [w for w in l.words if not w.get("marker")]
                if not words:
                    continue
                w0 = words[0]["text"]
                if w0 in ("•", "-", "–") and len(words) > 1:
                    flush()
                    rest = [w for w in l.words if w.get("marker") or w is not words[0]]
                    cur = dict(parts=[Line.make_text(rest, inline=True)], marker="•", level=0, page=l.page, last=l)
                    continue
                if cur is None:
                    cur = dict(parts=[l.rich], marker="", level=0, page=l.page, last=l)
                    continue
                pl = cur["last"]
                if pl.page == l.page:
                    newpar = l.top - pl.top > 1.3 * d.pitch
                else:
                    newpar = bool(re.search(r"[.?!:”\")]\s*(?:⟦[\d,–-]+⟧)*$", pl.text)) and l.text[:1].isupper()
                if newpar:
                    flush()
                    cur = dict(parts=[l.rich], marker="", level=0, page=l.page, last=l)
                else:
                    cur["parts"].append(l.rich)
                    cur["last"] = l
        close_table()
        flush()
        pdf.close()
        self.notes = notes
        self.blocks = blocks
        return blocks

    def build(self):
        if self.cfg.get("style") == "pc":
            return self.build_pc()
        if self.cfg.get("style") == "bulletin":
            return self.build_bulletin()
        d = self.d
        self.strip_noise()
        self.find_toc()
        self.collect_endnotes()
        lit2 = sum(1 for p in d.pages for l in p["lines"]
                   if l.bold and re.match(r"^\d{1,2}\.\d{1,2}\.?\s+\S", l.text) and l.size >= d.body - 0.6)
        self.auto2 = lit2 < 3                 # unnumbered second-level headings are guessed only when the guide numbers few of them
        items = []              # (page, kind, obj)
        for pi, p in enumerate(d.pages):
            if pi in self.toc_pages or pi < self.first:
                continue
            for l in p["lines"]:
                l.boxed = in_box(l, p["boxes"], 50 if self.cfg.get("qbox") else 3)
                if in_table(l, p["tables"]):
                    l.kind = "table"
            self.split_footnotes(p)
            for l in p["lines"]:
                if l.kind == "table":
                    continue
                items.append((pi, l.top, "line", l))
            for t in p["tables"]:
                items.append((pi, t["bbox"][1], "table", t))
            for f in p.get("figs", []):
                items.append((pi, f["bbox"][1], "fig", f))
        items.sort(key=lambda it: (it[0], it[1]))
        self.assemble(items)
        self.apply_fixes()
        for n, t in self.endnotes.items():           # notes the text never points to are kept too
            self.notes.setdefault(n, t)
        return self.blocks

    def apply_fixes(self):
        """cfg "fixes": [(old text, new text)] for the few places where the PDF layout cannot be read (a formula written as a fraction).
        "\n\n" in the new text starts further paragraphs, which continue the paragraph they follow."""
        for old, new in self.cfg.get("fixes", []):
            out = []
            for b in self.blocks:
                if b["kind"] == "p" and old in b["text"]:
                    parts = b["text"].replace(old, new).split("\n\n")
                    first = dict(b, text=parts[0].strip())
                    out.append(first)
                    for t in parts[1:]:
                        out.append(dict(b, text=t.strip(), marker="", level=0, cont=bool(b.get("marker") or b.get("cont")), note="") if t.strip() else None)
                    out = [x for x in out if x]
                else:
                    out.append(b)
            self.blocks[:] = out
            for b in self.blocks:                                  # the same words inside table cells (a word broken by a narrow cell)
                if b["kind"] == "table":
                    b["rows"] = [[c.replace(old, new) if c else c for c in r] for r in b["rows"]]
        for tf in self.cfg.get("tablefixes", []):
            # a header written over two rows with a heading spanning columns: the first row is replaced by the given one
            for b in self.blocks:
                if b["kind"] == "table" and any(tf["find"] in (c or "") for r in b["rows"] for c in r):
                    b["rows"][0] = list(tf["header"])

    def cell_notes(self, text, page):
        """Footnote markers ⟦n⟧ of a table cell (numbers as printed on the page) become the document-wide unique ones, like in mm()."""
        pn = self.page_notes.get(page, {})

        def rep(m):
            out = []
            for n in note_ids(m.group(1)):
                if n not in pn:
                    continue
                key = (page, n)
                if key not in self.uid:
                    self.uid[key] = len(self.uid) + 1
                    self.notes[str(self.uid[key])] = pn[n]
                out.append(str(self.uid[key]))
            return "\u27e6" + ",".join(out) + "\u27e7" if out else ""
        return MARK.sub(rep, text)

    def mm(self, l):
        """Line text with its footnote markers renumbered to document-wide unique numbers."""
        pn = self.page_notes.get(l.page, {})
        if self.endnotes:
            def rep_en(m):
                out = [n for n in note_ids(m.group(1)) if n in self.endnotes]
                for n in out:
                    self.notes[n] = self.endnotes[n]
                return "\u27e6" + ",".join(out) + "\u27e7" if out else ""
            return MARK.sub(rep_en, l.rich)

        def rep(m):
            out = []
            for n in note_ids(m.group(1)):
                if n not in pn:
                    continue
                key = (l.page, n)
                if key not in self.uid:
                    self.uid[key] = len(self.uid) + 1
                    self.notes[str(self.uid[key])] = pn[n]
                out.append(str(self.uid[key]))
            return "\u27e6" + ",".join(out) + "\u27e7" if out else ""
        return MARK.sub(rep, l.rich)

    # -- paragraph assembly
    def marker_of(self, l):
        ws = [w for w in l.words if not w.get("marker")]
        if len(ws) < 2:
            return None
        w0 = ws[0]["text"]
        if w0 in BULLETS or (RE_NUMMARK.match(w0) and not re.match(r"^\d{4}\.?$", w0)):
            if w0 in ("o", "a") and len(w0) == 1 and w0 != "o":
                return None
            return w0
        return None

    def assemble(self, items):
        d = self.d
        cur = None                 # current paragraph state
        heading_state = None
        counters = [0, 0, 0, 0, 0]
        box_id = 0
        last_box_page = None
        prev_line = None
        out = self.blocks

        def flush():
            nonlocal cur
            if not cur:
                return
            text = clean(glue_all(cur["parts"]))
            text = re.sub(r"(\S)- (?=[a-z])", r"\1-", text) if False else text
            notes = []
            for m in MARK.finditer(text):
                notes += note_ids(m.group(1))
            text = MARK.sub("", text)
            text = re.sub(r"\s+([,.;:)])", r"\1", text) if False else text
            text = clean(text)
            if text.replace(B_ON, "").replace(B_OFF, "").strip():
                b = dict(kind="p", text=text, level=cur["level"], marker=cur["marker"])
                if notes:
                    b["note"] = ",".join(dict.fromkeys(notes))
                if cur["box"]:
                    b["box"] = cur["box"]
                if cur["strong"]:
                    b["strong"] = True
                b["page"] = cur["page"]
                out.append(b)
            cur = None

        def new_par(l, marker=None, level=0):
            nonlocal cur
            flush()
            cur = dict(parts=[], marker=marker or "", level=level, box=box_id if l.boxed else 0,
                       strong=l.bold and len(l.text) < 160, page=l.page, x0=l.x0, tx=None, last=l, size=l.size)

        def marker_level(x0):
            r = x0 - d.margin
            return 0 if r < 36 else (1 if r < 64 else 2)

        keep_box = False                  # a table / figure of the current shaded box was just emitted: the box goes on

        def box_of(pi):
            """Shaded box a table or figure on page pi belongs to: the box of the block before it (same or previous page), else a new one."""
            nonlocal box_id
            last = out[-1] if out else None
            if last and last.get("box") and (last.get("bp") or last["page"]) in (pi, pi + 1):
                return last["box"]
            box_id += 1
            return box_id

        for pi, top, kind, obj in items:
            if kind == "fig":
                flush()
                prev_line = None
                heading_state = None
                fb = box_of(pi) if obj.get("inbox", True) and obj.get("box", True) else 0
                out.append(dict(kind="fig", src=obj["src"], alt=obj.get("alt", ""), text=obj.get("text", []), w=obj.get("w", 0), h=obj.get("h", 0),
                                box=fb, bp=pi + 1, page=pi))
                keep_box = bool(fb)
                continue
            if kind == "table":
                flush()
                prev_line = None
                if obj.get("keepnl"):
                    rows = [[clean(cell_lines(re.sub(r"\n(?=•)", "\u23ce", c or ""))) for c in r] for r in obj["rows"]]
                    rows = [[self.cell_notes(c, pi + 1) for c in r] for r in rows]
                    tb_box = box_of(pi)
                    if out and out[-1]["kind"] == "table" and out[-1]["page"] == pi - 1 and len(out[-1]["rows"][0]) == len(rows[0]) and top < 150:
                        if rows and out[-1]["rows"][0] == rows[0]:
                            rows = rows[1:]
                        if rows and rows[0][0] and not any(rows[0][1:]) and re.match(r"[\[\u2022a-z]", rows[0][0]) and len(out[-1]["rows"]) > 1:
                            prev = out[-1]["rows"][-1]                 # the last row of the page before goes on: its first cell continues
                            prev[0] = prev[0] + ("\u23ce" if rows[0][0].startswith("\u2022") else " ") + rows[0][0]
                            rows = rows[1:]
                        elif rows and len(out[-1]["rows"]) > 1 and not rows[0][0] and sum(1 for c in rows[0] if c) == 1:
                            k = [i for i, c in enumerate(rows[0]) if c][0]       # a narrow cell goes on with a word or two in the next page
                            if not re.search(r"\d", rows[0][k]):
                                prev = out[-1]["rows"][-1]
                                prev[k] = prev[k] + ("\u23ce" if rows[0][k].startswith("\u2022") else " ") + rows[0][k]
                                rows = rows[1:]
                        out[-1]["rows"] += rows
                        out[-1]["page"] = pi
                        out[-1]["bp"] = pi + 1
                    else:
                        out.append(dict(kind="table", rows=rows, hdr=1, page=pi, box=tb_box, bp=pi + 1))
                    keep_box = True
                    continue
                rows = [[clean(cell_lines(c)) for c in r] for r in obj["rows"]]
                if out and out[-1]["kind"] == "table" and out[-1]["page"] == pi and False:
                    pass
                if out and out[-1]["kind"] == "table" and out[-1]["page"] == pi - 1 and len(out[-1]["rows"][0]) == len(rows[0]) \
                        and top < 150:
                    if rows and out[-1]["rows"][0] == rows[0]:
                        rows = rows[1:]
                    out[-1]["rows"] += rows
                    out[-1]["page"] = pi
                else:
                    out.append(dict(kind="table", rows=rows, hdr=1, page=pi))
                continue
            l = obj
            # box bookkeeping: a new group starts when the box changes or an "Example N" title opens one
            if l.boxed:
                if keep_box:
                    pass
                elif (last_box_page is None) or (l.page - last_box_page > 1) or (not cur and not (out and out[-1].get("box") and out[-1].get("page") == l.page - 1)):
                    if not (out and out[-1].get("box") and out[-1].get("page") == l.page - 1 and l.page != last_box_page):
                        box_id += 1
                if re.match(r"^(Example|Case study|Illustration|Scenario)\b", l.text, re.I) and l.bold:
                    box_id += 1
                last_box_page = l.page
            keep_box = False
            if heading_state and heading_state.get("rem", 0) > 0 and l.bold and not l.boxed:
                heading_state["rem"] -= len(norm_title(re.sub(r"⟦\d+⟧", "", l.text)))
                heading_state["last"] = l
                continue
            hi = self.heading_info(l)
            if hi and len(hi) == 3 and hi[1] is None and l.size < d.body + 3 and cur is not None and cur["last"].page == l.page \
                    and cur["last"].bold and l.bold and 0 <= l.top - cur["last"].bottom < 0.9 * l.size and self.cfg.get("style") != "clar":
                hi = None
            if hi and not l.boxed:
                lvl, lit, tx = hi[:3]
                forced = hi[3] if len(hi) > 3 else None
                otitle = hi[4] if len(hi) > 4 else None
                # continuation of the previous heading line
                if heading_state and heading_state["page"] == l.page and l.top - heading_state["last"].bottom < 0.9 * l.size \
                        and (l.bold or l.ital) and l.size == heading_state["last"].size and not lit \
                        and l.x0 >= (d.margin if forced is None else min(heading_state["tx"], d.margin + 12)) - 4 \
                        and (heading_state["hl"] == lvl or forced is None):
                    heading_state["title"] = glue(heading_state["title"], clean(re.sub(r"⟦\d+⟧", "", l.text)))
                    heading_state["last"] = l
                    out[heading_state["idx"]]["title"] = heading_state["title"]
                    continue
                flush()
                prev_line = None
                title = clean(re.sub(r"⟦\d+⟧", "", l.text))
                if otitle:
                    title = clean(otitle)
                if self.cfg.get("style") == "clar":
                    title = title.rstrip(":").strip()
                if forced is not None and forced:
                    comps = [int(x) for x in forced.split(".")]
                    lvl = len(comps)
                    for i, v in enumerate(comps):
                        counters[i] = v
                    for i in range(len(comps), 5):
                        counters[i] = 0
                elif lit:
                    title = clean(title[len(l.words[0]["text"]):])
                    comps = [int(x) for x in lit.split(".")]
                    lvl = len(comps)
                    for i, v in enumerate(comps):
                        counters[i] = v
                    for i in range(len(comps), 5):
                        counters[i] = 0
                else:
                    if lvl == 1 and re.match(r"^Appendix\s+\d+\b", title) and counters[0] > 0:
                        lvl = 2
                    counters[lvl - 1] += 1
                    for i in range(lvl, 5):
                        counters[i] = 0
                    for i in range(lvl - 1):
                        if counters[i] == 0:
                            counters[i] = 1
                num = ".".join(str(c) for c in counters[:lvl])
                out.append(dict(kind="heading", lvl=lvl, num=num, title=title, page=l.page, literal=bool(lit)))
                if self.cfg.get("style") == "clar":
                    out[-1]["nonum"] = True
                heading_state = dict(page=l.page, last=l, tx=tx, title=title, idx=len(out) - 1, hl=lvl,
                                     rem=(hi[5] if len(hi) > 5 else 0))
                if lit and not forced:
                    self.sync_outline(title)
                continue
            if heading_state and not hi and not l.boxed and self.cfg.get("style") != "clar" and heading_state["page"] == l.page \
                    and l.bold and l.size == heading_state["last"].size and 0 <= l.top - heading_state["last"].bottom < 0.9 * l.size \
                    and l.x0 >= d.margin - 4 and not heading_state["title"].rstrip().endswith((".", ":", "?")):
                # a heading wrapped onto bold lines the bookmark title (or the number scan) did not cover
                heading_state["title"] = glue(heading_state["title"], clean(re.sub(r"⟦\d+⟧", "", l.text)))
                heading_state["last"] = l
                out[heading_state["idx"]]["title"] = heading_state["title"]
                continue
            heading_state = None
            mk = self.marker_of(l)
            # start of a new paragraph?
            brk = False
            if cur is None:
                brk = True
            else:
                pl = cur["last"]
                dy = l.top - pl.top if l.page == pl.page else None
                if mk:
                    brk = True
                elif bool(l.boxed) != bool(cur["box"]) or (l.boxed and cur["box"] != box_id):
                    brk = True
                elif dy is not None and not d.loose and dy > max(1.5 * max(l.size, pl.size), 1.3 * d.pitch):
                    brk = True
                elif dy is not None and d.loose and (dy > 1.3 * d.pitch or (
                        pl.x1 < d.right - 16 and re.search(r"[.:;?!”\")]\s*(?:\u27e6[\d,]+\u27e7)*$", pl.text))):
                    brk = True
                elif dy is not None and cur["marker"] and l.x0 < cur["x0"] - 2 and l.x0 <= d.margin + 2:
                    brk = True
                elif dy is not None and l.bold != pl.bold and l.bold and len(l.text) < 90 and not cur["strong"] and l.boxed:
                    brk = True
                elif dy is None:
                    # across a page break: continue only when the paragraph looks unfinished
                    prev = cur["parts"][-1] if cur["parts"] else ""
                    unfinished = not re.search(r"[.:;?!”\")]\s*(?:⟦\d+⟧)*$", prev.replace(B_OFF, "").replace(B_ON, ""))
                    if not unfinished or l.x0 > d.margin + 3 and not (cur["marker"] and l.x0 >= cur["x0"]) and not (self.cfg.get("boxjoin") and l.boxed) \
                            or bool(l.boxed) != bool(cur["box"]):
                        brk = True
            if brk:
                if mk:
                    new_par(l, marker=mk, level=marker_level(l.x0))
                    ws = [w for w in l.words if not w.get("marker")]
                    rich = self.mm(l)
                    cut = rich.find(ws[0]["text"]) + len(ws[0]["text"])
                    cur["parts"].append(rich[cut:].strip())
                else:
                    new_par(l)
                    cur["parts"].append(self.mm(l))
            else:
                cur["parts"].append(self.mm(l))
            cur["last"] = l
        flush()
