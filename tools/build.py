#!/usr/bin/env python3
"""Static site generator for the UAE CT Database.

Usage:  python3 tools/build.py          -> writes ./public
"""
import difflib
import html
import json
import os
import re
import shutil
import sys
from collections import defaultdict, Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acts_data as A  # noqa: E402
import model as M  # noqa: E402
import guidecmp as G

ROOT = M.ROOT
OUT = os.path.join(ROOT, "public")
SITE_NAME = "UAE CT Database"
SITE_URL = "https://corp.uaetax.app"
SITEMAP = []
UPDATED = "26 October 2026"
HOME_ACT = "L-01"

esc = html.escape


def fmt_date(iso):
    if iso and re.match(r"^\d{4}-\d{2}$", iso):                 # month only
        import datetime
        return datetime.date.fromisoformat(iso + "-01").strftime("%B %Y")
    if not iso or not re.match(r"^\d{4}-\d{2}-\d{2}$", iso):
        return iso or ""
    import datetime
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


# --------------------------------------------------------------------------- model
ACTS, DOCS = M.build_all()
ORDER = [a["id"] for a in A.ACTS]
URLS = json.load(open(os.path.join(ROOT, "sources", "urls.json")))


def current_ed(a):
    return a["current_ed"]


def ed_by_id(a, eid):
    return next(e for e in a["editions"] if e["id"] == eid)


def act_url(aid, ed=None, tab=None):
    a = ACTS[aid]
    base = "/acts/" + a["slug"] + "/"
    cur = current_ed(a)
    is_cur = ed is None or cur is None or ed == cur["id"]
    if not is_cur:
        base += f"v/{ed}/"
    if tab:
        base += tab + "/"
    if aid == HOME_ACT and is_cur and tab is None:
        return "/"
    return base


def compare_url(aid, e1, e2):
    return f"/acts/{ACTS[aid]['slug']}/compare/{e1}/{e2}/"


def sorted_editions(a):
    return sorted(a["editions"], key=lambda e: e["date"])


# --------------------------------------------------------------------------- reference linking
ACT_REF_RE = re.compile(
    r"\b(?P<kind>Federal Decree-Law|Federal Decree Law|Cabinet Decision|Ministerial Decision|Federal Tax Authority Decision|FTA Decision|Decision of the Federal Tax Authority)\s+No\s*\.?\s*\(?(?P<no>\d+)\)?\s*(?:of|for)\s*(?:the\s+year\s+)?(?P<yr>\d{4})"
)
KIND_NORM = {"Federal Decree Law": "Federal Decree-Law", "Federal Tax Authority Decision": "FTA Decision",
             "Decision of the Federal Tax Authority": "FTA Decision"}


def ref_key(m):
    k = m.group("kind")
    return (KIND_NORM.get(k, k), int(m.group("no")), int(m.group("yr")))


BYREF = {}
for _a in A.ACTS:
    m = re.match(r"^(Federal Decree-Law|Cabinet Decision|Ministerial Decision|FTA Decision) No\. (\d+) of (\d{4})", _a["short"])
    if m:
        BYREF[(m.group(1), int(m.group(2)), int(m.group(3)))] = _a["id"]
# guides and Public Clarifications are cited by their codes (CTGSBR1, CTP012 ...)
BYCODE = {_a["code"]: _a["id"] for _a in A.ACTS if _a.get("code")}
CODE_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(c) for c in BYCODE), key=len, reverse=True)) + r")\b") if BYCODE else None

ART_RE = re.compile(r"\b(?P<w>Articles?)\s*\(?(?P<num>\d+(?:\.\d+)*)\)?(?P<bis>\s*\(?bis\)?)?(?P<more>(?:\s*(?:,|and|or)\s*\(\d+\)|\s*(?:,|and|or)\s*\d+(?![\d.]))*)")
TAIL_RE = re.compile(
    r"^(?:\s*\(\s*[0-9A-Za-z]{1,4}\s*\))*(?:\s*,?\s*(?:(?:and|or)\s+)?(?:Clauses?|Paragraphs?|Sub-?clauses?|Items?|Subparagraphs?)\s*\(?[0-9A-Za-z]+\)?(?:\s*\(\s*[0-9A-Za-z]+\s*\))*)*"
    r"(?:\s*(?:of|in|under)\s+|\s+(?=(?:Federal Decree-Law|Cabinet Decision|Ministerial Decision|FTA Decision)\s+No))(?:the\s+)?(?:aforementioned\s+)?(?P<this>this\s+)?"
    r"(?P<who>(?:Federal Decree-Law|Federal Decree Law|Cabinet Decision|Ministerial Decision|Federal Tax Authority Decision|FTA Decision)\s+No\s*\.?\s*\(?\d+\)?\s*(?:of|for)\s*\d{4}|Federal Decree-Law|Decree-Law|Executive Regulation|Decision|Regulation|Corporate Tax Law|Tax Procedures Law|Tax Law|Law)"
)
SEC_RE = re.compile(r"\b(?P<w>Sections?|sections?|Chapters?|chapters?)\s+(?P<num>\d+(?:\.\d+)*)\.?(?=(?:\s*(?:,|and|or|to)\s*\d)|[\s,;:)]|$)")

_NEXT_ART = re.compile(r"^(?:\s*\(\s*[0-9A-Za-z]{1,4}\s*\))*\s*(?:,|;|and|or)\s*(?:and\s+|or\s+)?(?=Articles?\b)")


def cascade_tail(text, pos):
    """An article without its own "of <act>" followed by further articles ("Article 18(1)(d) and Article 34 of the Corporate Tax Law"):
    the first act named after the list applies to every article of the list."""
    for _ in range(15):
        mn = _NEXT_ART.match(text[pos: pos + 60])
        if not mn:
            return None
        ma = ART_RE.match(text, pos + mn.end())
        if not ma:
            return None
        pos = ma.end()
        mt = TAIL_RE.match(text[pos: pos + 150])
        if mt:
            return mt
    return None


ARTS = {}  # act id -> {normalized num: (id, title)}
for (aid, eid), d in DOCS.items():
    if current_ed(ACTS[aid])["id"] == eid:
        ARTS[aid] = {}
        for s in d["sections"]:
            if s["type"] == "article":
                ARTS[aid].setdefault(s["num"].lower(), (s["id"], s["title"]))


def build_aliases(aid):
    """term -> act id from the definitions of the act, plus defaults."""
    al = {"Corporate Tax Law": "L-01", "Tax Procedures Law": "R-02"}
    a = ACTS[aid]
    if aid == "L-01":
        al["Decree-Law"] = "L-01"
    d = DOCS.get((aid, current_ed(a)["id"])) if current_ed(a) else None
    if d:
        for s in d["sections"]:
            if s["type"] != "article":
                continue
            for b in s["blocks"]:
                if b["kind"] != "defs":
                    continue
                for row in b["rows"]:
                    term, text = row[0], row[1]
                    mm = ACT_REF_RE.search(text)
                    if mm:
                        key = ref_key(mm)
                        if key in BYREF and len(text) < 220:
                            al[term] = BYREF[key]
    return al


ALIASES = {aid: build_aliases(aid) for aid in ORDER}
BACK = defaultdict(lambda: defaultdict(list))   # target act -> target art id -> [(src act, src art id, src label)]
CITES = defaultdict(set)                        # src act -> {target acts}
CITED_BY = defaultdict(set)
ACTREF_USE = defaultdict(set)                   # acts mentioned by name


def kind_of(a):
    return "Federal Decree-Law" if a["short"].startswith("Federal Decree-Law") else "Cabinet Decision"


B_ON, B_OFF = "", ""


_ALIAS_TAIL = {}
TAIL_PRE = (r"^(?:\s*\(\s*[0-9A-Za-z]{1,4}\s*\))*(?:\s*,?\s*(?:(?:and|or)\s+)?(?:Clauses?|Paragraphs?|Sub-?clauses?|Items?|Subparagraphs?)"
            r"\s*\(?[0-9A-Za-z]+\)?(?:\s*\(\s*[0-9A-Za-z]+\s*\))*)*\s*(?:of|in|under)\s+(?:the\s+)?")


def alias_tail_re(aid):
    """Tail matcher for terms the act itself defines for another act (for example "QDMTT Legislation")."""
    if aid not in _ALIAS_TAIL:
        terms = [t for t in ALIASES.get(aid, {}) if t not in ("Corporate Tax Law", "Tax Procedures Law", "Decree-Law")]
        _ALIAS_TAIL[aid] = (re.compile(TAIL_PRE + "(?P<term>" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + ")")
                            if terms else None)
    return _ALIAS_TAIL[aid]


def split_marks(text):
    """Bold marks of parsed guides -> (plain text, [(position, mark)])."""
    if B_ON not in text and B_OFF not in text:
        return text, []
    plain, marks, n = [], [], 0
    for part in re.split("([])", text):
        if part in (B_ON, B_OFF):
            marks.append((n, part))
        else:
            plain.append(part)
            n += len(part)
    return "".join(plain), marks


def link_text(text, aid, ctx_art=None, collect=False, page_ed=None):
    """Escape `text` and add links for article references and act mentions."""
    a = ACTS[aid]
    text, marks = split_marks(text)
    spans = []
    # article references
    for m in ART_RE.finditer(text):
        num = m.group("num") + (" bis" if m.group("bis") else "")
        num = num.lower()
        tail = text[m.end(): m.end() + 150]
        mt = TAIL_RE.match(tail)
        if not mt:                                         # "Article 18(1)(d) and Article 34 of the Corporate Tax Law": one source for the list
            mt = cascade_tail(text, m.end())
        target = None
        if not mt and alias_tail_re(aid):
            ma = alias_tail_re(aid).match(tail)
            if ma:
                target = ALIASES[aid].get(ma.group("term"))
                mt = ma
        if mt and target:
            pass
        elif mt:
            if mt.group("this"):
                target = a.get("this_target", aid)      # amending acts quote text in which "this Decree-Law" is the amended law
            else:
                who = mt.group("who")
                mr = ACT_REF_RE.match(who)
                if mr:
                    target = BYREF.get(ref_key(mr))
                elif who in ("Decree-Law", "Federal Decree-Law", "Law"):
                    target = ALIASES[aid].get("Decree-Law") or (aid if a["group"] == "law" else None)
                    if target is None and (aid.startswith("CD") or a["group"] == "fta"):
                        target = "L-01"
                elif who in ("Decision", "Regulation", "Executive Regulation"):
                    target = aid if not a.get("guide") else None
                else:
                    target = ALIASES[aid].get(who)
        else:
            target = aid if not a.get("guide") else None
        if not target or target not in ARTS:
            continue
        # the first number plus any further numbers of a list such as "Articles (45) and (46)" or "Articles 3 and 4"
        refs = [(num, m.start(), m.end() - len(m.group("more")))]
        for mm in re.finditer(r"\(?(\d+)\)?", m.group("more")):
            refs.append((mm.group(1), m.start("more") + mm.start(), m.start("more") + mm.end()))
        for num, rs, re_ in refs:
            while num not in ARTS[target] and "." in num:       # "Article 1.2.2" -> clause 2 of Article 1.2
                num = num.rsplit(".", 1)[0]
            if num not in ARTS[target]:
                continue
            art_id, art_title = ARTS[target][num]
            if target == aid:
                href = "#" + art_id
            else:
                href = act_url(target) + "#" + art_id
            tip = f"{ACTS[target]['short']}, Article {num}" + (f" - {art_title}" if art_title else "")
            label = text[rs:re_]
            spans.append((rs, re_, f'<a class="xref" href="{href}" title="{esc(tip)}">{esc(label)}</a>'))
            if collect and target != aid and ctx_art and not (a.get("nav") is False and target in a.get("amends", [])):
                BACK[target][art_id].append((aid, ctx_art[0], ctx_art[1]))
                CITES[aid].add(target)
                CITED_BY[target].add(aid)
    # references to sections of the same guide ("see Section 3.1")
    if a.get("guide"):
        for m in SEC_RE.finditer(text):
            if re.match(r"\s*(?:of|in)\s+(?:the\s+)?(?!this\b)[A-Z]", text[m.end(): m.end() + 30]):
                continue
            num = m.group("num")
            hit = ARTS.get(aid, {}).get(num)
            if hit and not any(s <= m.start() < e for s, e, _ in spans):
                spans.append((m.start(), m.end(), f'<a class="xref" href="#{hit[0]}" title="{esc(hit[1])}">{esc(m.group(0))}</a>'))
    # act mentions
    for m in ACT_REF_RE.finditer(text):
        tgt = BYREF.get(ref_key(m))
        if not tgt or tgt == aid:
            continue
        if any(s <= m.start() < e or s < m.end() <= e for s, e, _ in spans):
            continue
        spans.append((m.start(), m.end(), f'<a class="actref" href="{act_url(tgt)}">{esc(m.group(0))}</a>'))
        if collect:
            ACTREF_USE[aid].add(tgt)
    if CODE_RE:
        for m in CODE_RE.finditer(text):
            tgt = BYCODE[m.group(1)]
            if tgt == aid or any(s <= m.start() < e or s < m.end() <= e for s, e, _ in spans):
                continue
            spans.append((m.start(), m.end(), f'<a class="actref" href="{act_url(tgt)}" title="{esc(ACTS[tgt]["name"])}">{esc(m.group(0))}</a>'))
            if collect:
                ACTREF_USE[aid].add(tgt)
    spans.sort()
    kept, pos = [], 0
    for s, e, h in spans:
        if s < pos:
            continue
        kept.append((s, e, h))
        pos = e
    mk = defaultdict(list)
    for p, ch in marks:                                  # a bold run never starts or ends inside a link
        for s, e, _ in kept:
            if s < p < e:
                p = s if ch == B_ON else e
                break
        mk[p].append(ch)
    starts = {s: (e, h) for s, e, h in kept}
    out, cur, depth = [], 0, 0
    for p in sorted(set(list(mk) + list(starts) + [len(text)])):
        if p < cur:
            continue
        if p > cur:
            out.append(esc(text[cur:p]))
            cur = p
        for ch in mk.get(p, []):
            if ch == B_ON:
                out.append("<strong>")
                depth += 1
            elif depth:
                out.append("</strong>")
                depth -= 1
        if p in starts:
            e, h = starts[p]
            out.append(h)
            cur = e
    out.append("</strong>" * depth)
    return "".join(out)


# --------------------------------------------------------------------------- rendering of blocks
FN_SEEN = set()


def fn_mark(n):
    if not n:
        return ""
    parts = []
    for x in str(n).split(","):
        idattr = ""
        if x not in FN_SEEN:                       # a note quoted again keeps the id of its first mark
            FN_SEEN.add(x)
            idattr = f' id="fnref-{x}"'
        parts.append(f'<a{idattr} href="#fn-{x}">{x}</a>')
    return f'<sup class="fn">{",".join(parts)}</sup>'


def back_link(n):
    """The return arrow of a note, only when the text really points to it (some notes are never referenced in the source)."""
    if n not in FN_SEEN:
        return ""
    return f' <a class="back" href="#fnref-{n}" aria-label="Back to text">&#8617;</a>'


def render_block(b, aid, ctx_art, collect, page_ed):
    k = b["kind"]
    L = lambda t: link_text(t, aid, ctx_art, collect, page_ed)
    if k == "p":
        lvl = min(b.get("level", 0), 4)
        mk = f'<span class="mk">{esc(b["marker"])}</span>' if b.get("marker") else ""
        cls = f"cl l{lvl}" + (" strong" if b.get("strong") else "") + (" has-mk" if b.get("marker") else "") + (" cont" if b.get("cont") else "")
        return f'<p class="{cls}">{mk}{L(b["text"])}{fn_mark(b.get("note"))}</p>'
    if k == "defs":
        rows = []
        for r in b["rows"]:
            term, text, note = (r + ("",))[:3] if len(r) == 2 else r
            tid = "def-" + M.slug(term)
            rows.append(f'<div class="def" id="{tid}"><dt>{esc(term)}{fn_mark(note)}</dt><dd>{L(text)}</dd></div>')
        return '<dl class="defs">' + "".join(rows) + "</dl>"
    if k == "table":
        rows = b["rows"]
        nh = b.get("hdr", 1)
        def cell(tag, c):
            c = re.sub("\u27e6([\\d,]+)\u27e7", lambda m: "\ue0f0" + m.group(1) + "\ue0f1", c or "")      # footnote marks inside a cell
            h = re.sub("\ue0f0([\\d,]+)\ue0f1", lambda m: fn_mark(m.group(1)), L(c).replace(chr(0x23ce), "<br>"))
            return f"<{tag}>{h}</{tag}>"
        head = "".join("<tr>" + "".join(cell("th", c) for c in r) + "</tr>" for r in rows[:nh])
        body = "".join("<tr>" + "".join(cell("td", c) for c in r) + "</tr>" for r in rows[nh:])
        return (f'<div class="scroll"><table class="grid gtab">' + (f"<thead>{head}</thead>" if head else "") +
                f"<tbody>{body}</tbody></table></div>")
    if k == "fig":
        tv = ""
        if b.get("text"):                       # the drawing as text: for screen readers, search and copying
            items, depth = "", 0
            for lvl, t in b["text"]:
                while depth < lvl:
                    items += "<ul>"
                    depth += 1
                while depth > lvl:
                    items += "</ul>"
                    depth -= 1
                items += f"<li>{L(t)}</li>"
            items += "</ul>" * depth
            tv = f'<details class="figtext"><summary>Text version of the figure</summary><ul>{items}</ul></details>'
        return (f'<figure class="gfig"><img src="/assets/img/{esc(b["src"])}" alt="{esc(b.get("alt", ""))}" loading="lazy" width="{b.get("w", 0) or ""}" height="{b.get("h", 0) or ""}">'
                + (f'<figcaption>{L(b["caption"])}</figcaption>' if b.get("caption") else "") + "</figure>" + tv)
    if k == "pre":
        return f'<div class="scroll"><pre class="layout">{esc(b["text"])}</pre></div>'
    if k == "etable":
        trs = []
        for no, name, to, frm, fn in b["rows"]:
            to_h = "" if to in ("–", "-") else esc(to)
            trs.append(f'<tr><td class="n">{esc(no)}</td><td>{esc(name)}{fn_mark("") if not fn else ""}'
                       f'{"<sup class=fn>" + esc(fn) + "</sup>" if fn else ""}</td><td>{esc(frm)}</td><td>{to_h or "&ndash;"}</td></tr>')
        notes = ""
        if b.get("notes"):
            notes = '<ol class="tnotes">' + "".join(f'<li value="{esc(n)}">{esc(t)}</li>' for n, t in b["notes"].items()) + "</ol>"
        return (f'<div class="scroll"><table class="etable"><caption>{esc(b["title"])} <span class="cnt">({len(b["rows"])})</span></caption>'
                f'<thead><tr><th>No.</th><th>Entity</th><th>Effective from</th><th>Effective to</th></tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div>{notes}')
    return ""


def render_blocks(blocks, aid, ctx, collect, page_ed):
    """Blocks of a section; consecutive paragraphs of one shaded box of a guide are wrapped in a box."""
    out, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        if b.get("box"):
            j = i
            while j < len(blocks) and blocks[j].get("box") == b["box"] and blocks[j]["kind"] in ("p", "table", "fig"):
                j += 1
            inner = "".join(render_block(x, aid, ctx, collect, page_ed) for x in blocks[i:j])
            out.append(f'<div class="gbox">{inner}</div>')
            i = j
            continue
        out.append(render_block(b, aid, ctx, collect, page_ed))
        i += 1
    return "".join(out)


def render_guide(doc, aid, ed, collect=False):
    """Guides and Public Clarifications: numbered headings of several levels, tables, footnotes."""
    a = ACTS[aid]
    page_ed = ed["id"]
    is_cur = current_ed(a)["id"] == page_ed
    collect = collect and is_cur
    FN_SEEN.clear()
    parts, toc = [], []
    if doc["pre"]:
        parts.append('<section class="gpre">' + render_blocks(doc["pre"], aid, None, collect, page_ed) + "</section>")
    for s in doc["sections"]:
        lvl = min(s["lvl"], 5)
        label = s["label"]
        shown = label if label else ""
        ctx = (s["id"], (f"{label} – " if label else "") + s["title"])
        body = render_blocks(s["blocks"], aid, ctx, collect, page_ed)
        if s.get("notes"):                       # private clarifications: the legal references of this topic
            body += ('<div class="secnotes"><h4>Legal references</h4><ol>' + "".join(
                f'<li id="fn-{n}" value="{n}">{link_text(t, aid, ctx, collect, page_ed)}{back_link(n)}</li>'
                for n, t in sorted(s["notes"].items(), key=lambda kv: int(kv[0]))) + "</ol></div>")
        tag = f"h{min(lvl + 1, 6)}"
        if lvl <= 3:
            toc.append(("chapter" if lvl == 1 else ("subchapter" if lvl == 2 else "gl3"), s["id"], (f"{label} " if label else "") + s["title"]))
        back = f"<!--BACK:{aid}:{s['id']}-->" if is_cur else ""
        num = f'<span class="art-n">{esc(shown)}</span> ' if shown else ""
        other = GLINKS.get((aid, page_ed), {}).get(s["id"])
        other = f' <span class="prevlink gprev">({other})</span>' if other else ""
        parts.append(
            f'<section class="art gsec g{lvl}" id="{s["id"]}"><{tag} class="art-h"><a class="anchor" href="#{s["id"]}" aria-label="Link to {esc(ctx[1])}">#</a>'
            f'{num}<span class="art-t">{esc(s["title"])}</span>{other}</{tag}>{back}{body}</section>')
    notes = ""
    allnotes = dict(doc["notes"])
    allnotes.update(doc["leftover"])
    if allnotes:
        items = "".join(
            f'<li id="fn-{n}" value="{n}">{link_text(t, aid, None, collect, page_ed)}{back_link(n)}</li>'
            for n, t in sorted(allnotes.items(), key=lambda kv: int(kv[0])))
        notes = f'<section class="notes"><h2>Notes</h2><ol>{items}</ol></section>'
        toc.append(("chapter", "notes-end", "Notes"))
        notes = notes.replace('<section class="notes">', '<section class="notes" id="notes-end">', 1)
    return "\n".join(parts) + notes, toc


def render_doc(doc, aid, ed, collect=False):
    if ACTS[aid].get("guide"):
        return render_guide(doc, aid, ed, collect)
    a = ACTS[aid]
    page_ed = ed["id"]
    is_cur = current_ed(a)["id"] == page_ed
    collect = collect and is_cur
    FN_SEEN.clear()
    parts, toc = [], []
    has_titles = any(s["type"] == "chapter" and s["label"].startswith(("Title", "Part", "Book")) for s in doc["sections"])
    if doc["pre"]:
        pre = "".join(render_block(b, aid, None, False, page_ed) for b in doc["pre"])
        parts.append(f'<section class="preamble" id="preamble"><details><summary>Preamble and recitals</summary>{pre}</details></section>')
    for s in doc["sections"]:
        if s["type"] == "chapter":
            sub = has_titles and s["label"].startswith("Chapter")
            toc.append(("subchapter" if sub else "chapter", s["id"], f'{s["label"]} – {s["title"]}'))
            extra = "".join(render_block(b, aid, None, False, page_ed) for b in s.get("blocks", []))
            parts.append(f'<h2 class="chap" id="{s["id"]}"><span class="chap-l">{esc(s["label"])}</span> {esc(s["title"])}{fn_mark(s.get("note"))}</h2>{extra}')
            continue
        label = s.get("label") or f'Article {s["num"]}'
        ctx = (s["id"], f'{label}' + (f' – {s["title"]}' if s["title"] else ""))
        body = "".join(render_block(b, aid, ctx, collect, page_ed) for b in s["blocks"])
        amend = ""
        if s.get("note") and s["note"] in doc["notes"]:
            amend = f'<p class="amend">{link_text(doc["notes"][s["note"]], aid, None, collect, page_ed)}</p>'
        toc.append(("article", s["id"], label + (f' – {s["title"]}' if s["title"] else "")))
        back = f"<!--BACK:{aid}:{s['id']}-->" if is_cur else ""
        title = f'<span class="art-t">{esc(s["title"])}</span>' if s["title"] else ""
        parts.append(
            f'<section class="art" id="{s["id"]}"><h3 class="art-h"><a class="anchor" href="#{s["id"]}" aria-label="Link to {esc(label)}">#</a>'
            f'<span class="art-n">{esc(label)}</span> {title}{fn_mark(s.get("note"))}{prev_link_html(aid, page_ed, s["id"], label)}</h3>{amend}{back}{body}</section>'
        )
    notes = ""
    if doc["notes"] or doc["leftover"]:
        allnotes = dict(doc["notes"])
        allnotes.update(doc["leftover"])
        items = "".join(
            f'<li id="fn-{n}" value="{n}">{link_text(t, aid, None, collect, page_ed)}{back_link(n)}</li>'
            for n, t in sorted(allnotes.items(), key=lambda kv: int(kv[0]))
        )
        notes = f'<section class="notes"><h2>Notes</h2><ol>{items}</ol></section>'
    return "\n".join(parts) + notes, toc


def law_label(lid):
    """"Federal Decree-Law No. 60/2023" from the registry's short name."""
    return re.sub(r"No\. (\d+) of (\d{4})", r"No. \1/\2", ACTS[lid]["short"])


def ddmmyyyy(iso):
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


# Previous-edition links. For every article of an edition we look for the nearest older edition in which the article
# reads differently ("prev") or does not exist yet ("added"). Only acts whose editions are successive amendment levels
# of one text (they carry `derive`) get these links; editions published by different bodies are not comparable.
PREV = {}


def build_prev():
    for aid in ORDER:
        a = ACTS[aid]
        if not any(e.get("derive") for e in a["editions"]):
            continue
        eds = sorted(a["editions"], key=lambda e: e["date"], reverse=True)       # newest first
        sigs = {e["id"]: {x["id"]: (x["title"], x["text"]) for x in DOCS[(aid, e["id"])]["arts"]} for e in eds}
        for i, e in enumerate(eds):
            m = {}
            for art_id, sg in sigs[e["id"]].items():
                for k in range(i + 1, len(eds)):
                    older = sigs[eds[k]["id"]]
                    if art_id not in older:
                        m[art_id] = ("added", eds[k - 1].get("law"))          # the amending law that introduced it
                        break
                    if older[art_id] != sg:
                        m[art_id] = ("prev", eds[k]["id"])
                        break
            PREV[(aid, e["id"])] = m


build_prev()


# Guides with several editions. Every section of an older edition and of the current one is linked to the section that
# answers to it in the other (matched by title, see guidecmp.py: the FTA renumbers sections), and to the comparison.
GLINKS = {}      # (act id, edition id) -> {section id: html shown after the heading}


def sec_name(x):
    return f"Section {x['label']}" if x["label"] else f"“{x['title']}”"


def build_guide_links():
    for aid in ORDER:
        a = ACTS[aid]
        if not a.get("guide") or len(a["editions"]) < 2:
            continue
        eds = sorted_editions(a)
        cur = current_ed(a)
        for old in eds:
            if old["id"] == cur["id"]:
                continue
            so, sn = DOCS[(aid, old["id"])]["sections"], DOCS[(aid, cur["id"])]["sections"]
            pairs = G.match(so, sn)
            cmp = compare_url(aid, old["id"], cur["id"])
            back, fwd = {}, {}
            for x, y in pairs:
                diff = f'<a href="{cmp}#{y["id"]}">see changes</a>' if G.changed(x, y) else "text unchanged"
                fwd[y["id"]] = f'<a href="{act_url(aid, old["id"])}#{x["id"]}">{esc(old["short"])}: {esc(sec_name(x))}</a> · {diff}'
                back[x["id"]] = f'<a href="{act_url(aid)}#{y["id"]}">{esc(cur["short"])}: {esc(sec_name(y))}</a> · {diff}'
            for y in sn:
                fwd.setdefault(y["id"], f'<a href="{cmp}#{y["id"]}">no section with this title in {esc(old["short"])}</a>')
            near = None                       # for a section without a counterpart: the nearest one above it that has one
            matched = {x["id"]: y for x, y in pairs}
            stack = []
            for x in so:
                while stack and stack[-1][0] >= x["lvl"]:
                    stack.pop()
                if x["id"] not in back:
                    near = next((matched[i] for _, i in reversed(stack) if i in matched), None)
                    see = f' · see <a href="{act_url(aid)}#{near["id"]}">{esc(sec_name(near))}</a>' if near else ""
                    back[x["id"]] = f'<a href="{cmp}#old-{x["id"]}">no section with this title in {esc(cur["short"])}</a>{see}'
                stack.append((x["lvl"], x["id"]))
            GLINKS[(aid, old["id"])] = back
            if old is eds[-2]:                # the current page points to the edition just before it
                GLINKS[(aid, cur["id"])] = fwd


build_guide_links()


def prev_link_html(aid, ed_id, art_id, label):
    m = PREV.get((aid, ed_id), {}).get(art_id)
    if not m:
        return ""
    kind, ref = m
    if kind == "prev":
        e = ed_by_id(ACTS[aid], ref)
        return (f' <a class="prevlink" href="{act_url(aid, ref)}#{art_id}" '
                f'title="{esc(label)} as it read in: {esc(e["short"])}">(see previous edition)</a>')
    if ref:
        return f' <span class="prevlink">(added by <a href="{act_url(ref)}">{esc(law_label(ref))}</a>)</span>'
    return ""


# first pass: render all current editions (collect backlinks / citations)
RENDER = {}
for aid in ORDER:
    a = ACTS[aid]
    for ed in a["editions"]:
        d = DOCS[(aid, ed["id"])]
        h, toc = render_doc(d, aid, ed, collect=True)
        RENDER[(aid, ed["id"])] = (h, toc)


# Law articles that a bulletin is linked from even when its text does not cite them (law_links of the act), once per article
for _aid in ORDER:
    for _num, _label in ACTS[_aid].get("law_links", {}).items():
        _art = ARTS.get("L-01", {}).get(_num)
        if _art and not any(x[0] == _aid for x in BACK["L-01"][_art[0]]):
            BACK["L-01"][_art[0]].append((_aid, "", _label))


def num_label(a):
    """Short act number for the sidebar: "FDL 47/2022", "CD 116/2022", "MD 134/2023" ..."""
    if a.get("numlabel"):
        return a["numlabel"]
    t = a["short"]
    for long, short in (("Federal Decree-Law No.", "FDL"), ("Cabinet Decision No.", "CD"), ("Ministerial Decision No.", "MD"),
                        ("FTA Decision No.", "FTA Decision")):
        if t.startswith(long):
            return re.sub(r" of (\d{4})", r"/\1", short + t[len(long):])
    return t


def entry_href(a):
    return "/acts/" + a["slug"] + "/" if a.get("pending") else act_url(a["id"])


# "Related acts" widget under the title of an article: acts that cite the article, grouped like the sidebar.
REL_ORDER = [("cabinet", "Cabinet Decisions"), ("ministerial", "Ministerial Decisions"), ("fta", "FTA acts"), ("other", "Other acts")]


def backrefs_html(aid, art_id):
    items = BACK.get(aid, {}).get(art_id)
    if not items:
        return ""
    seen, by = set(), defaultdict(list)
    for src, sid, label in items:
        if (src, sid) in seen:
            continue
        seen.add((src, sid))
        s = ACTS[src]
        g = s["group"] if s["group"] in ("cabinet", "ministerial", "fta") else "other"
        by[(g, s.get("sub") if g == "fta" else None)].append((src, sid, label))

    def lis(rows):
        """One entry per citing act, with its provisions listed below it."""
        per = defaultdict(list)
        for src, sid, label in rows:
            per[src].append((sid, label))
        out = []
        for src in sorted(per, key=lambda x: (ACTS[x]["status"] == "repealed", ORDER.index(x))):
            s = ACTS[src]
            rep = ' <span class="tag tag-rep">repealed</span>' if s["status"] == "repealed" else ""
            rows_p = per[src]
            if s.get("sub") == "private" and ACTS[aid]["group"] == "law":
                # under an article of the Law a compilation of Private Clarifications gets one link: the first topic that concerns the article
                rows_p = sorted(rows_p, key=lambda r: int(re.sub(r"\D", "", r[0]) or 0))[:1]
            prov = "".join(f'<li><a href="{act_url(src)}#{sid}">{esc(label)}</a></li>' for sid, label in rows_p)
            if s.get("sub") == "private":     # a compilation of Private Clarifications: only its topics are linked, never its first page
                out.append(f'<li><span class="ra-act ra-plain"><span class="ra-n">{esc(s["name"])}</span>{rep} <span class="ra-no">{esc(num_label(s))}</span></span>'
                           f'<ul class="ra-p">{prov}</ul></li>')
                continue
            out.append(f'<li><a class="ra-act" href="{act_url(src)}"><span class="ra-n">{esc(s["name"])}</span>{rep} <span class="ra-no">{esc(num_label(s))}</span></a>'
                       f'<ul class="ra-p">{prov}</ul></li>')
        return "<ul>" + "".join(out) + "</ul>"

    def folder(title, inner, n, cls="ra-g"):
        return f'<details class="{cls}"><summary>{esc(title)} <span class="n">{n}</span></summary>{inner}</details>'

    groups = []
    for g, gname in REL_ORDER:
        if g == "fta":
            subs = []
            for sub, sname in A.FTA_SUBS:
                rows = by.get(("fta", sub))
                if rows:
                    subs.append(folder(sname, lis(rows), len({r[0] for r in rows}), "ra-g ra-g2"))
            if subs:
                n = len({r[0] for (gg, _), rows in by.items() if gg == "fta" for r in rows})
                groups.append(folder(gname, "".join(subs), n))
        else:
            rows = by.get((g, None))
            if rows:
                groups.append(folder(gname, lis(rows), len({r[0] for r in rows})))
    nacts = len({s for s, _, _ in items})
    return (f'<details class="relacts"><summary>Related acts <span class="n">{nacts}</span></summary>'
            f'<div class="ra-body">{"".join(groups)}</div></details>')


def fill_backrefs(h):
    return re.sub(r"<!--BACK:([^:]+):([^>]+)-->", lambda m: backrefs_html(m.group(1), m.group(2)), h)


# --------------------------------------------------------------------------- page shell
def _li(aid, active, new_style=True):
    a = ACTS[aid]
    cls = []
    if a["status"] == "repealed":
        cls.append("repealed")
    if a.get("pending"):
        cls.append("pending")
    if aid == active:
        cls.append("active")
    tag = ""
    if a["status"] == "repealed":
        tag = ' <span class="tag tag-rep">repealed</span>'
    elif a.get("pending"):
        tag = ' <span class="tag tag-pend">text pending</span>'
    if new_style:
        inner = f'<span class="nm">{esc(a["name"])}{tag}</span><span class="no">{esc(num_label(a))}</span>'
    else:                                         # "Related: Tax Procedures" keeps the original two-line entry
        inner = f'<span class="s1">{esc(num_label(a))}{tag}</span><span class="s2">{esc(a["subject"])}</span>'
    return f'<li class="{" ".join(cls)}"><a href="{entry_href(a)}">{inner}</a></li>'


def sidebar_html(active=None):
    if active and ACTS[active].get("nav") is False:           # an amending law: highlight the law it amends
        active = ACTS[active]["amends"][0]
    out = ['<nav class="side" aria-label="Acts">']
    out.append('<div class="side-top"><a class="side-link" href="/search/">Search and filter all acts</a></div>')
    for gid, gname in A.GROUPS:
        items = [aid for aid in ORDER if ACTS[aid]["group"] == gid and ACTS[aid].get("nav", True)]
        items.sort(key=lambda x: ACTS[x]["status"] == "repealed")          # repealed acts close their section (the sort is stable)
        if not items:
            continue
        if gid in ("law", "related"):                          # plain sections: always visible
            style = gid == "law"
            out.append(f'<section class="sec sec-{gid}"><h4>{esc(gname)}</h4><ul>{"".join(_li(x, active, style) for x in items)}</ul></section>')
            continue
        has_active = active in items
        if gid == "fta":
            subs = []
            for sub, sname in A.FTA_SUBS:
                si = [x for x in items if ACTS[x].get("sub") == sub]
                if not si:
                    continue
                op = " open" if active in si else ""
                subs.append(f'<details class="sub" data-sec="fta-{sub}"{op}><summary><span class="t">{esc(sname)}</span><span class="n">{len(si)}</span></summary>'
                            f'<ul>{"".join(_li(x, active) for x in si)}</ul></details>')
            body = "".join(subs)
        else:
            body = f'<ul>{"".join(_li(x, active) for x in items)}</ul>'
        op = " open" if has_active else ""
        out.append(f'<details class="sec sec-{gid}" data-sec="{gid}"{op}><summary><span class="t">{esc(gname)}</span><span class="n">{len(items)}</span></summary>{body}</details>')
    out.append('<div class="side-bot"><a href="/pending/">Texts not yet loaded</a><a href="/about/">About this database</a></div></nav>')
    return "".join(out)


SIDEBAR_CACHE = {}


def page(title, body, active=None, desc="", extra_head="", body_class="", toc=None, canonical=None):
    sid = SIDEBAR_CACHE.get(active)
    if sid is None:
        sid = SIDEBAR_CACHE[active] = sidebar_html(active)
    toc_html = ""
    if toc:
        items = []
        for kind, i, label in toc:
            items.append(f'<li class="{kind}"><a href="#{i}">{esc(label)}</a></li>')
        toc_html = f'<aside class="toc"><details open><summary>On this page</summary><ul>{"".join(items)}</ul></details></aside>'
    can = f'<link rel="canonical" href="{canonical}">' if canonical else "<!--CANON-->"
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} – {SITE_NAME}</title>
<meta name="description" content="{esc(desc or 'Full texts of UAE corporate tax legislation: Federal Decree-Law No. 47 of 2022 and Cabinet Decisions, with editions, search and cross-references.')}">
{can}
<link rel="stylesheet" href="/assets/style.css"><link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
{extra_head}
</head><body class="{body_class}">
<header class="top">
  <button class="menu" aria-label="Menu" aria-expanded="false">&#9776;</button>
  <a class="brand" href="/"><span class="logo">&sect;</span> {SITE_NAME}</a>
  <form class="sform" action="/search/" method="get" role="search"><input type="search" name="q" placeholder="Search all texts" aria-label="Search all texts" autocomplete="off"></form>
</header>
<div class="shell">
{sid}
<main class="main" id="main">
{body}
<footer class="foot"><p>Unofficial database. English texts are unofficial translations published by the UAE Ministry of Finance, the Federal Tax Authority and the UAE Legislation portal, or machine translations where marked; the Arabic text prevails. This site is not legal advice. Last updated {UPDATED}.</p></footer>
</main>
{toc_html}
</div>
<script src="/assets/app.js" defer></script>
</body></html>"""


def write(path, content):
    if path.lstrip("/") == "404.html":
        content = content.replace("<!--CANON-->", "")
    if "<!--CANON-->" in content:
        d = os.path.dirname(path.lstrip("/"))
        url = SITE_URL + "/" + (d + "/" if d else "")
        content = content.replace("<!--CANON-->", f'<link rel="canonical" href="{url}">')
        SITEMAP.append(url)
    full = os.path.join(OUT, path.lstrip("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


# --------------------------------------------------------------------------- act pages
def status_chip(a):
    cls = "ok" if a["status"] == "in_force" else "bad"
    return f'<span class="chip {cls}">{esc(a["status_label"])}</span>'


def tabs(aid, ed_id, active):
    a = ACTS[aid]
    cur = current_ed(a)
    ed = ed_id or (cur["id"] if cur else None)
    items = []
    if cur:
        items.append(("text", "Text", act_url(aid, ed)))
        if not a.get("en_only"):
            items.append(("arabic", "Arabic original", act_url(aid, ed, "arabic")))
    items.append(("versions", "Versions", act_url(aid, None, "versions")))
    items.append(("related", "Related acts", act_url(aid, None, "related")))
    lis = "".join(f'<li class="{"on" if k == active else ""}"><a href="{u}">{t}</a></li>' for k, t, u in items)
    return f'<ul class="tabs">{lis}</ul>'


def meta_block(a, ed=None):
    issued = (ed or {}).get("issued") or a["issued"]          # editions of a guide have their own dates of issue
    rows = [("Type", A.type_label(a)), ("Issued", fmt_date(issued)), ("In effect", fmt_date(a["effective"]))]
    rows.append(("Topics", ", ".join(a["topics"])))
    cells = "".join(f'<div><dt>{k}</dt><dd>{esc(v)}</dd></div>' for k, v in rows if v)
    return f'<dl class="meta">{cells}</dl>'


def act_header(aid, ed_id, active_tab):
    a = ACTS[aid]
    cur = current_ed(a)
    banners = []
    if a["status"] == "repealed":
        note = esc(a.get("status_note", ""))
        link = f' See <a href="{act_url(a["repealed_by"])}">{esc(ACTS[a["repealed_by"]]["short"])}</a>.' if a.get("repealed_by") else ""
        banners.append(f'<div class="banner bad"><b>Repealed.</b> {note}{link}</div>')
    if cur and ed_id and ed_id != cur["id"]:
        ed = ed_by_id(a, ed_id)
        banners.append(
            f'<div class="banner warn"><b>Archived edition.</b> You are reading “{esc(ed["label"])}”. '
            f'<a href="{act_url(aid)}">Go to the current edition</a> · <a href="{compare_url(aid, ed_id, cur["id"])}">Compare with the current edition</a> · '
            f'<a href="{act_url(aid, None, "versions")}">Version log</a></div>')
    if cur and cur.get("machine"):
        banners.append('<div class="banner warn"><b>Machine translation.</b> No official English text was found for this act. The English below is an unofficial machine translation of the Arabic original, which prevails. Check it against the Arabic original tab.</div>')
    switch = ""
    if cur and len(a["editions"]) > 1:
        opts = "".join(
            f'<option value="{act_url(aid, e["id"], "arabic" if active_tab == "arabic" else None)}"{" selected" if e["id"] == (ed_id or cur["id"]) else ""}>{esc(e["short"])}{" (current)" if e.get("current") else ""}</option>'
            for e in reversed(sorted_editions(a)))
        switch = f'<label class="edsw">Edition <select data-edswitch>{opts}</select></label>'
    ed_line = ""
    if cur:
        ed = ed_by_id(a, ed_id or cur["id"])
        ed_line = f'<p class="edline">{esc(ed["label"])}</p>'
        if a.get("guide") and len(a["editions"]) > 1 and ed["id"] == cur["id"]:
            prev = sorted_editions(a)[-2]
            ed_line += (f'<p class="edline">Previous edition: <a href="{act_url(aid, prev["id"])}">{esc(prev["short"])}</a> · '
                        f'<a href="{compare_url(aid, prev["id"], cur["id"])}">What changed</a></p>')
    chip = status_chip(a)
    if a.get("guide") and cur and ed_id and ed_id != cur["id"]:      # "Current" belongs to the newer edition of the guide
        chip = '<span class="chip arch">Archived</span>'
    return (f'<div class="act-head"><p class="crumb"><a href="/search/">All acts</a> / {esc(A.type_label(a))}</p>'
            f'<h1>{esc(a["short"])}</h1><p class="sub">{esc(a["title"])}</p>'
            f'<div class="chips">{chip}{switch}</div>{ed_line}{"".join(banners)}{meta_block(a, ed_by_id(a, ed_id or cur["id"]) if cur else None)}{tabs(aid, ed_id, active_tab)}</div>')


def edition_box(a, ed):
    """Header of an edition of a law: which amending laws it reflects and from when it applies."""
    if "applies" not in ed:
        return ""
    if ed.get("amended_by"):
        lis = "".join(f'<li><a href="{act_url(x)}">{esc(law_label(x))}</a> dated {ddmmyyyy(ACTS[x]["issued"])}</li>' for x in ed["amended_by"])
        head = f'<p class="edbox-h">As Amended by:</p><ul class="edbox-l">{lis}</ul>'
    else:
        head = '<p class="edbox-h">Original text, as issued (before any amendment)</p>'
    rows = f'<p class="edbox-r"><b>Applies from:</b> {esc(ed["applies"])}</p>'
    if ed.get("until"):
        rows += f'<p class="edbox-r"><b>Superseded:</b> {esc(ed["until"])}</p>'
    elif ed.get("current"):
        rows += '<p class="edbox-r"><b>Status:</b> current edition</p>'
    if a.get("normalize"):
        rows += ('<p class="edbox-r small"><b>Editorial note:</b> terminology is unified across the text of every edition '
                 '(for example “Top-up Tax” throughout, “decision” for “resolution”, defined terms capitalised). '
                 '<a href="/about/#terminology">What was changed</a>.</p>')
    return f'<div class="edbox">{head}{rows}</div>'


def derive_note(a, ed):
    """Plain-language list of what was undone to reconstruct an earlier edition."""
    base = ed_by_id(a, ed["derive"]["base"])
    law = ACTS[base["law"]]
    parts = []
    for op in ed["derive"]["ops"]:
        k, num = op[0], op[1]
        if k == "replace":
            parts.append(f"Article {num} restored to its wording before the amendment")
        elif k == "remove":
            parts.append(f"Article {num} removed (it did not exist yet)")
        elif k == "defs_remove":
            parts.append(f"Article {num}: the definitions of " + " and ".join(op[2]) + " removed (not yet added)")
        elif k == "clause_remove":
            parts.append(f"Article {num}: clause {op[2].rstrip('.')} removed (not yet added)")
    url = URLS.get(a["sources"][0]["src"], "")
    link = f' (<a href="{esc(url)}" rel="noopener">Ministry of Finance, 2022</a>)' if url else ""
    return (f'<p class="ednote"><b>Reconstructed edition.</b> This text was rebuilt for this database from the next later edition by undoing '
            f'{esc(law_label(base["law"]))}: ' + "; ".join(esc(x) for x in parts) +
            f'. Replaced articles are taken from the original English text published by the Ministry of Finance in 2022{link}, '
            f'so their wording can differ slightly from the surrounding articles. The Arabic text prevails.</p>')


def render_text_page(aid, ed):
    a = ACTS[aid]
    cur = current_ed(a)
    h, toc = RENDER[(aid, ed["id"])]
    h = fill_backrefs(h) if ed["id"] == cur["id"] else h
    head = act_header(aid, ed["id"] if ed["id"] != cur["id"] else None, "text")
    intro = ""
    if aid == HOME_ACT and ed["id"] == cur["id"]:
        intro = ('<div class="hero"><p>Full texts of UAE corporate tax legislation with search, editions and cross-references. '
                 'The page below is the current consolidated text of the Corporate Tax Law. Use the contents list to jump to an article; '
                 'the “Related acts” button under an article opens the acts that refer to it.</p></div>')
    src_url = URLS.get(ed["src"]) if not ed.get("manual") and not ed.get("derive") else None
    src = ""
    if ed.get("derive"):
        src = ""
    elif ed.get("source_url"):
        src = (f'<p class="provenance">Source: {esc(ed.get("source_name") or ed["publisher"])}, consolidated text copied on 25 October 2026. '
               f'<a href="{esc(ed["source_url"])}" rel="noopener">Original page</a>.</p>')
    elif src_url:
        src = f'<p class="provenance">Source: {esc(ed["publisher"])} publication, ed. “{esc(ed["short"])}”. <a href="{esc(src_url)}" rel="noopener">Original file</a>.</p>'
    elif ed.get("manual"):
        src = '<p class="provenance">Source: machine translation prepared for this database from the Arabic original.</p>'
    ed_note = f'<p class="ednote">{esc(ed["note"])}</p>' if ed.get("note") else ""
    ed_note = edition_box(a, ed) + (derive_note(a, ed) if ed.get("derive") else "") + ed_note
    if ed.get("machine"):
        disc = ""
    elif a.get("sub") == "private":
        disc = ('<p class="disc">English text as published by the Federal Tax Authority. The FTA answers questions from individual taxpayers (private clarifications) '
                'and publishes them in summaries. A private clarification is guidance on the facts of one case: it is not legally binding and does not change the law. '
                'Where the guidance and the law differ, the law prevails.</p>')
    elif a.get("guide"):
        disc = ('<p class="disc">English text as published by the Federal Tax Authority. This is guidance, not legislation: it is not legally binding '
                'and does not change the law. Where the guidance and the law differ, the law prevails.</p>')
    elif a.get("en_only"):
        disc = ('<p class="disc">English text as published by the ' + esc(ed["publisher"]) + ' (an unofficial translation). The Arabic text prevails.</p>')
    else:
        disc = '<p class="disc">Unofficial English translation. The Arabic text prevails.</p>'
    body = f'{intro}<article class="doc">{head}{ed_note}{disc}<div class="text">{h}</div>{src}</article>'
    return page(a["short"], body, active=aid, toc=toc, desc=a["title"],
                canonical=None)


def render_pending_page(aid):
    a = ACTS[aid]
    head = act_header_pending(aid)
    body = f'<article class="doc">{head}<div class="banner warn"><b>Text not yet loaded.</b> {esc(a["pending"])}</div></article>'
    return page(a["short"], body, active=aid)


def act_header_pending(aid):
    a = ACTS[aid]
    return (f'<div class="act-head"><p class="crumb"><a href="/search/">All acts</a> / {esc(A.type_label(a))}</p>'
            f'<h1>{esc(a["short"])}</h1><p class="sub">{esc(a["title"])}</p><div class="chips">{status_chip(a)}</div>{meta_block(a)}'
            f'<ul class="tabs"><li class="on"><a href="/acts/{a["slug"]}/">Status</a></li></ul></div>')


def render_arabic_page(aid, ed):
    a = ACTS[aid]
    cur = current_ed(a)
    head = act_header(aid, ed["id"] if ed["id"] != cur["id"] else None, "arabic")
    key = ed.get("ar")
    if not key and ed.get("derive"):
        lis = "".join(f'<li><a href="{act_url(x, None, "arabic")}"><b>{esc(law_label(x))}</b></a> – Arabic original of the amending law</li>' for x in (ed.get("amended_by") or current_ed(a).get("amended_by", [])))
        lis += f'<li><a href="{act_url(aid, None, "arabic")}"><b>Current consolidated text</b></a> – Arabic, Ministry of Finance (13 January 2026)</li>'
        body = (f'<article class="doc">{head}<div class="banner warn"><b>No separate Arabic text for this archived edition.</b> '
                f'The edition is reconstructed from the English text, so there is no Arabic file of exactly this wording. '
                f'The Arabic originals of the amending laws and the current Arabic consolidated text are available here:</div><ul class="rel">{lis}</ul></article>')
        return page(a["short"] + " (Arabic original)", body, active=aid)
    if not key:
        body = f'<article class="doc">{head}<div class="banner warn"><b>Arabic original not yet loaded for this edition.</b> The Arabic text prevails over the English. It will be added when the file is located.</div></article>'
        return page(a["short"] + " (Arabic)", body, active=aid)
    fname = f"{a['slug']}-{ed['id']}-ar.pdf"
    src_url = URLS.get(key, "")
    body = (f'<article class="doc">{head}<p class="disc">The Arabic original is the authoritative text. It is {esc(ed.get("ar_phrase") or "shown below as published by the " + (ed.get("ar_publisher") or ("Federal Tax Authority" if "FTA" in key else "Ministry of Finance")))}.</p>'
            f'<div class="pdfwrap"><object data="/ar/{fname}#view=FitH" type="application/pdf" aria-label="Arabic original"><p>Your browser cannot display the PDF inline. '
            f'<a href="/ar/{fname}">Open the Arabic original</a>.</p></object></div>'
            f'<p class="provenance"><a href="/ar/{fname}" target="_blank" rel="noopener">Open the Arabic original in a new tab</a>' + (f' · <a href="{esc(src_url)}" rel="noopener">Publisher file</a>' if src_url else "") + '</p></article>')
    return page(a["short"] + " (Arabic original)", body, active=aid)


def render_versions_page(aid):
    a = ACTS[aid]
    cur = current_ed(a)
    head = act_header(aid, None, "versions") if cur else act_header_pending(aid)
    eds = sorted_editions(a)
    law_log = any(e.get("amended_by") is not None for e in eds)        # editions that are successive amendment levels of one law
    rows = []
    for e in reversed(eds):
        st = '<span class="chip ok">Current</span>' if e.get("current") else '<span class="chip arch">Archived</span>'
        view = f'<a href="{act_url(aid, e["id"])}">Read</a>'
        ar = f' · <a href="{act_url(aid, e["id"], "arabic")}">Arabic</a>' if (e.get("ar") or e.get("derive")) else ""
        if law_log:
            if e.get("amended_by"):
                amb = "As amended by " + ", ".join(f'<a href="{act_url(x)}">{esc(law_label(x))}</a>' for x in e["amended_by"])
            else:
                amb = "Original text, as issued"
            recon = "<br><small>Reconstructed for this database from the next later edition.</small>" if e.get("derive") else ""
            sup = f'<br><small>Superseded: {esc(e["until"])}</small>' if e.get("until") else ""
            rows.append(f'<tr><td>{esc(e["applies"])}</td><td><b>{amb}</b>{recon}{sup}</td><td>{st}</td><td>{view}{ar}</td></tr>')
        else:
            rows.append(f'<tr><td>{fmt_date(e.get("issued") or e["date"])}</td><td>{esc(e["label"])}{"<br><small>" + esc(e.get("note", "")) + "</small>" if e.get("note") else ""}</td><td>{st}</td><td>{view}{ar}</td></tr>')
    cmp = ""
    if len(eds) > 1:
        links = []
        for i in range(len(eds)):
            for j in range(i + 1, len(eds)):
                links.append(f'<li><a href="{compare_url(aid, eds[i]["id"], eds[j]["id"])}">{esc(eds[i]["short"])} &rarr; {esc(eds[j]["short"])}</a></li>')
        cmp = f'<h2>Compare editions</h2><p>Legal redline: deleted words are struck through, added words are underlined.</p><ul class="cmp">{"".join(links)}</ul>'
    amend = ""
    amenders = [x["id"] for x in A.ACTS if aid in x.get("amends", []) and x.get("nav") is False]
    if amenders:
        lis = "".join(
            f'<li><a href="{act_url(x)}"><b>{esc(ACTS[x]["short"])}</b></a> – issued {fmt_date(ACTS[x]["issued"])}, in force {fmt_date(ACTS[x]["effective"])}. '
            f'{esc(ACTS[x]["subject"].replace("Amending FDL 47/2022", "Amends the Law"))}'
            f' <a href="{act_url(x)}">Text</a> · <a href="{act_url(x, None, "arabic")}">Arabic</a></li>' for x in sorted(amenders, key=lambda x: ACTS[x]["issued"]))
        amend = f'<h2>Amending laws</h2><p>These laws changed the text. Each page holds the full text of the amending law, with the Arabic original.</p><ul class="rel">{lis}</ul>'
    hist = ""
    if a.get("history") or a.get("amends") or a.get("repeals") or a.get("repealed_by"):
        ev = []
        ev.append((a["issued"], f'Issued ({esc(a["short"])})', None))
        for h in a.get("history", []):
            ev.append((h["date"], esc(h["text"]), h.get("ref")))
        if a.get("repealed_by"):
            r = ACTS[a["repealed_by"]]
            ev.append((r["issued"], f'Repealed by {esc(r["short"])}', a["repealed_by"]))
        for rid in a.get("repeals", []):
            ev.append((a["issued"], f'Repeals {esc(ACTS[rid]["short"])}', rid))
        for rid in a.get("amends", []):
            ev.append((a["issued"], f'Amends {esc(ACTS[rid]["short"])}', rid))
        ev.sort(key=lambda x: x[0] or "")
        lis = []
        for d, t, ref in ev:
            link = f' &rarr; <a href="{act_url(ref) if not ACTS[ref].get("pending") else "/acts/" + ACTS[ref]["slug"] + "/"}">{esc(ACTS[ref]["short"])}</a>' if ref else ""
            lis.append(f'<li><time>{fmt_date(d)}</time> {t}{link}</li>')
        hist = f'<h2>History</h2><ul class="hist">{"".join(lis)}</ul>'
    tbl = ""
    if rows:
        first = "Applies from" if law_log else "Date"
        tbl = (f'<h2>Version log</h2><div class="scroll"><table class="grid"><thead><tr><th>{first}</th><th>Edition</th><th>Status</th><th></th></tr></thead>'
               f'<tbody>{"".join(rows)}</tbody></table></div>')
    else:
        tbl = '<p>No edition of the text is held yet.</p>'
    body = f'<article class="doc">{head}{tbl}{amend}{cmp}{hist}</article>'
    return page(a["short"] + " – versions", body, active=aid)


def render_related_page(aid):
    a = ACTS[aid]
    head = act_header(aid, None, "related") if current_ed(a) else act_header_pending(aid)

    def li(rid, note=""):
        r = ACTS[rid]
        return f'<li><a href="{act_url(rid) if not r.get("pending") else "/acts/" + r["slug"] + "/"}"><b>{esc(r["short"])}</b></a> – {esc(r["subject"])}{note}</li>'

    sections = []
    if a.get("repealed_by"):
        sections.append(("Repealed by", [li(a["repealed_by"])]))
    if a.get("repeals"):
        sections.append(("Repeals", [li(x) for x in a["repeals"]]))
    if a.get("amends"):
        sections.append(("Amends", [li(x) for x in a["amends"]]))
    amended_by = [x["id"] for x in A.ACTS if aid in x.get("amends", []) and x.get("nav", True)]
    if amended_by:
        sections.append(("Amended by", [li(x) for x in amended_by]))
    if any(x.get("nav") is False and aid in x.get("amends", []) for x in A.ACTS):
        sections.append(("Amended by", [f'<li>The amending laws are listed in the <a href="{act_url(aid, None, "versions")}">version log</a>.</li>']))
    if CITES.get(aid):
        sections.append(("Provisions of other acts cited in this act", [li(x) for x in sorted(CITES[aid])]))
    cb = sorted(x for x in CITED_BY.get(aid, set()) if not (ACTS[x].get("nav") is False and aid in ACTS[x].get("amends", [])))
    if cb:
        sections.append(("Acts that refer to provisions of this act", [li(x) for x in cb]))
    mentions = sorted(x for x in ACTREF_USE.get(aid, set()) if x not in CITES.get(aid, set()))
    if mentions:
        sections.append(("Other acts mentioned in the text", [li(x) for x in mentions]))
    if not sections:
        sections = [("Related acts", ["<li>No links found yet.</li>"])]
    body = "".join(f"<h2>{esc(t)}</h2><ul class='rel'>{''.join(items)}</ul>" for t, items in sections)
    return page(a["short"] + " – related acts", f'<article class="doc">{head}{body}</article>', active=aid)


# --------------------------------------------------------------------------- comparison (legal redline)
def tok(s):
    return re.findall(r"\s+|[^\s]+", s)


def word_diff(a, b):
    ta, tb = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append(esc(" ".join(ta[i1:i2])))
        else:
            if i2 > i1:
                out.append(f'<del>{esc(" ".join(ta[i1:i2]))}</del>')
            if j2 > j1:
                out.append(f'<ins>{esc(" ".join(tb[j1:j2]))}</ins>')
    return " ".join(x for x in out if x)


def sect_paras(s):
    """List of (kind, text) paragraphs for diffing."""
    out = []
    for b in s["blocks"]:
        k = b["kind"]
        if k == "p":
            out.append(("p", ((b.get("marker") or "") + " " + b["text"]).strip(), b.get("level", 0)))
        elif k == "defs":
            for r in b["rows"]:
                out.append(("def", f"{r[0]}: {r[1]}", 0))
        elif k == "etable":
            out.append(("etable", b, 0))
        elif k == "pre":
            out.append(("pre", b["text"], 0))
    return out


def para_html(kind, text, lvl, cls=""):
    if kind == "def":
        return f'<p class="cl l0 {cls}">{text}</p>'
    return f'<p class="cl l{min(lvl, 4)} {cls}">{text}</p>'


def diff_paragraphs(pa, pb):
    """Paragraph-aligned redline. pa/pb: lists of (kind, text, lvl). Returns (html, n_changed)."""
    ta = [p[1] if p[0] != "etable" else "TABLE:" + p[1]["title"] for p in pa]
    tb = [p[1] if p[0] != "etable" else "TABLE:" + p[1]["title"] for p in pb]
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    out, changed = [], 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for p in pb[j1:j2]:
                if p[0] == "etable":
                    continue
                out.append(para_html(p[0], esc(p[1]), p[2]))
            continue
        changed += 1
        A_, B_ = pa[i1:i2], pb[j1:j2]
        if tag == "replace" and len(A_) == len(B_):
            for x, y in zip(A_, B_):
                if x[0] == "etable" or y[0] == "etable":
                    continue
                out.append(para_html(y[0], word_diff(x[1], y[1]), y[2], "chg"))
        else:
            # try fuzzy pairing inside the replaced range
            used = set()
            for y in B_:
                if y[0] == "etable":
                    continue
                best, bi = 0.0, None
                for ii, x in enumerate(A_):
                    if ii in used or x[0] == "etable":
                        continue
                    r = difflib.SequenceMatcher(None, x[1].split(), y[1].split(), autojunk=False).ratio()
                    if r > best:
                        best, bi = r, ii
                if bi is not None and best >= 0.5:
                    used.add(bi)
                    out.append(para_html(y[0], word_diff(A_[bi][1], y[1]), y[2], "chg"))
                else:
                    out.append(para_html(y[0], f"<ins>{esc(y[1])}</ins>", y[2], "chg"))
            for ii, x in enumerate(A_):
                if ii not in used and x[0] != "etable":
                    out.append(para_html(x[0], f"<del>{esc(x[1])}</del>", x[2], "chg"))
    # entity tables
    ta_tabs = {p[1]["title"]: p[1] for p in pa if p[0] == "etable"}
    tb_tabs = {p[1]["title"]: p[1] for p in pb if p[0] == "etable"}
    for title in list(tb_tabs) + [t for t in ta_tabs if t not in tb_tabs]:
        h, n = diff_entity_table(title, ta_tabs.get(title), tb_tabs.get(title))
        if h:
            out.append(h)
            changed += n
    return "".join(out), changed


def norm_name(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def diff_entity_table(title, ta, tb):
    ra = {norm_name(r[1]): r for r in (ta["rows"] if ta else [])}
    rb = {norm_name(r[1]): r for r in (tb["rows"] if tb else [])}
    added = [r for k, r in rb.items() if k not in ra]
    removed = [r for k, r in ra.items() if k not in rb]
    changed = [(ra[k], rb[k]) for k in rb if k in ra and (ra[k][2], ra[k][3]) != (rb[k][2], rb[k][3])]
    if not (added or removed or changed):
        return "", 0
    trs = []
    for r in removed:
        trs.append(f'<tr class="rm"><td><del>{esc(r[1])}</del></td><td>removed</td><td><del>{esc(r[3])}</del></td><td><del>{esc(r[2])}</del></td></tr>')
    for r in added:
        trs.append(f'<tr class="ad"><td><ins>{esc(r[1])}</ins></td><td>added</td><td><ins>{esc(r[3])}</ins></td><td><ins>{esc(r[2])}</ins></td></tr>')
    for x, y in changed:
        trs.append(f'<tr class="ch"><td>{esc(y[1])}</td><td>dates changed</td><td>{word_diff(x[3], y[3])}</td><td>{word_diff(x[2], y[2])}</td></tr>')
    n = len(added) + len(removed) + len(changed)
    return (f'<div class="scroll"><table class="grid cmp-t"><caption>{esc(title)}: {len(added)} added, {len(removed)} removed, {len(changed)} with changed dates</caption>'
            f'<thead><tr><th>Entity</th><th>Change</th><th>Effective from</th><th>Effective to</th></tr></thead><tbody>{"".join(trs)}</tbody></table></div>'), n


def collect_tables(doc):
    return [b for s in doc["sections"] if s["type"] == "article" for b in s["blocks"] if b["kind"] == "etable"]


def render_compare_tables(aid, e1, e2):
    a = ACTS[aid]
    d1, d2 = DOCS[(aid, e1["id"])], DOCS[(aid, e2["id"])]
    ta = {t["title"]: t for t in collect_tables(d1)}
    tb = {t["title"]: t for t in collect_tables(d2)}
    parts, n = [], 0
    for title in list(tb) + [t for t in ta if t not in tb]:
        h, k = diff_entity_table(title, ta.get(title), tb.get(title))
        if h:
            parts.append(h)
            n += k
    head = (f'<div class="act-head"><p class="crumb"><a href="{act_url(aid, None, "versions")}">&larr; Versions of {esc(a["short"])}</a></p>'
            f'<h1>Compare editions</h1><p class="sub">{esc(a["short"])}</p>'
            f'<p class="edline"><b>From:</b> {esc(e1["label"])}<br><b>To:</b> {esc(e2["label"])}</p></div>')
    note = ('<p class="banner warn">Only the lists of entities are compared. The article text of the older edition is not reproduced '
            '(see its page for the reason).</p>')
    legend = '<p class="legend"><del>removed or old value</del> &nbsp; <ins>added or new value</ins></p>'
    body = (f'<article class="doc">{head}<p class="cmp-sum"><b>{n}</b> differences in the lists of entities.</p>{note}{legend}'
            f'{"".join(parts) or "<p>No differences found.</p>"}</article>')
    return page(f"Compare editions – {a['short']}", body, active=aid)


def render_compare_guide(aid, e1, e2):
    """Redline of two editions of a guide: sections are matched by title, tables are compared row by row."""
    a = ACTS[aid]
    so, sn = DOCS[(aid, e1["id"])]["sections"], DOCS[(aid, e2["id"])]["sections"]
    was = {y["id"]: x for x, y in G.match(so, sn)}
    matched = {x["id"] for x in was.values()}

    def head_of(s, title, chip, kind, links):
        num = f'<span class="art-n">{esc(s["label"])}</span> ' if s["label"] else ""
        return (f'<h3 class="art-h">{num}<span class="art-t">{title}</span> <span class="chip {kind}">{chip}</span>'
                f' <span class="prevlink gprev">({links})</span></h3>')

    def link(ed, s):
        return f'<a href="{act_url(aid, ed["id"])}#{s["id"]}">{esc(ed["short"])}: {esc(sec_name(s))}</a>'

    def whole(s, tag):
        return "".join(para_html(k, f"<{tag}>{esc(t)}</{tag}>", lvl) for k, t, lvl in G.paras(s))

    pieces, toc, unchanged = [], [], []
    n_add = n_chg = 0
    for y in sn:
        x = was.get(y["id"])
        name = (y["label"] + " " if y["label"] else "") + y["title"]
        if x is None:
            n_add += 1
            toc.append(("article", y["id"], name + " (new)"))
            pieces.append(f'<section class="art" id="{y["id"]}">{head_of(y, "<ins>" + esc(y["title"]) + "</ins>", "new", "ok", link(e2, y))}{whole(y, "ins")}</section>')
        elif G.changed(x, y):
            n_chg += 1
            toc.append(("article", y["id"], name))
            title = word_diff(x["title"], y["title"]) if x["title"] != y["title"] else esc(y["title"])
            body = diff_paragraphs(G.paras(x), G.paras(y))[0]
            pieces.append(f'<section class="art" id="{y["id"]}">{head_of(y, title, "changed", "warn", link(e1, x) + " · " + link(e2, y))}{body}</section>')
        else:
            unchanged.append((x, y))
    gone = [x for x in so if x["id"] not in matched]
    if gone:
        pieces.append(f'<h2>Sections of the {esc(e1["short"])} edition with no section of the same title in {esc(e2["short"])}</h2>'
                      '<p>Their subject may be covered elsewhere in the newer edition under another heading.</p>')
        for x in gone:
            toc.append(("article", "old-" + x["id"], (x["label"] + " " if x["label"] else "") + x["title"] + f' ({e1["short"]} only)'))
            pieces.append(f'<section class="art" id="old-{x["id"]}">{head_of(x, "<del>" + esc(x["title"]) + "</del>", "old only", "bad", link(e1, x))}{whole(x, "del")}</section>')
    unch = ""
    if unchanged:
        lis = "".join(f'<li id="{y["id"]}">{link(e2, y)} (in {link(e1, x)}) – {esc(y["title"])}</li>' for x, y in unchanged)
        unch = f'<details class="unch"><summary>Sections with unchanged text ({len(unchanged)})</summary><ul>{lis}</ul></details>'
    summary = (f'<p class="cmp-sum"><b>{n_chg}</b> sections changed, <b>{n_add}</b> new, <b>{len(gone)}</b> only in {esc(e1["short"])}; '
               f'<b>{len(unchanged)}</b> with unchanged text.</p>')
    note = ('<p class="banner warn">The FTA renumbered sections, so they are matched by their titles. Text and tables are compared; '
            'footnotes and diagrams are not. The FTA lists the main amendments in the “Updates and Amendments” section of the newer edition.</p>')
    legend = '<p class="legend"><del>deleted text</del> &nbsp; <ins>added text</ins></p>'
    head = (f'<div class="act-head"><p class="crumb"><a href="{act_url(aid, None, "versions")}">&larr; Versions of {esc(a["short"])}</a></p>'
            f'<h1>Compare editions</h1><p class="sub">{esc(a["short"])}</p>'
            f'<p class="edline"><b>From:</b> <a href="{act_url(aid, e1["id"])}">{esc(e1["label"])}</a><br>'
            f'<b>To:</b> <a href="{act_url(aid, e2["id"])}">{esc(e2["label"])}</a></p></div>')
    body = f'<article class="doc">{head}{summary}{note}{legend}{unch}<div class="text">{"".join(pieces)}</div></article>'
    return page(f"Compare editions – {a['short']}", body, active=aid, toc=toc)


def render_compare(aid, e1, e2):
    if ACTS[aid].get("guide"):
        return render_compare_guide(aid, e1, e2)
    if e1.get("tables_only") or e2.get("tables_only"):
        return render_compare_tables(aid, e1, e2)
    a = ACTS[aid]
    d1, d2 = DOCS[(aid, e1["id"])], DOCS[(aid, e2["id"])]
    s1 = {s["id"]: s for s in d1["sections"] if s["type"] == "article"}
    s2 = {s["id"]: s for s in d2["sections"] if s["type"] == "article"}
    order = []
    for s in d2["sections"]:
        if s["type"] == "article":
            order.append(s["id"])
    for i in s1:
        if i not in s2:
            order.append(i)
    pieces, changed_list, unchanged = [], [], []
    n_add = n_rem = n_chg = 0
    for i in order:
        x, y = s1.get(i), s2.get(i)
        if x and y:
            pa, pb = sect_paras(x), sect_paras(y)
            h, ch = diff_paragraphs(pa, pb)
            tchg = x["title"] != y["title"]
            if ch == 0 and not tchg:
                unchanged.append(y)
                continue
            n_chg += 1
            label = f"Article {y['num']}"
            title = word_diff(x["title"], y["title"]) if tchg else esc(y["title"])
            changed_list.append((i, f"{label} – {y['title']}"))
            pieces.append(f'<section class="art" id="{i}"><h3 class="art-h"><span class="art-n">{esc(label)}</span> <span class="art-t">{title}</span> <span class="chip warn">changed</span></h3>{h}</section>')
        elif y:
            n_add += 1
            changed_list.append((i, f"Article {y['num']} – {y['title']} (new)"))
            body = "".join(para_html(p[0], f"<ins>{esc(p[1])}</ins>", p[2]) for p in sect_paras(y) if p[0] != "etable")
            pieces.append(f'<section class="art" id="{i}"><h3 class="art-h"><span class="art-n">Article {esc(y["num"])}</span> <span class="art-t"><ins>{esc(y["title"])}</ins></span> <span class="chip ok">added</span></h3>{body}</section>')
        else:
            n_rem += 1
            changed_list.append((i, f"Article {x['num']} – {x['title']} (removed)"))
            body = "".join(para_html(p[0], f"<del>{esc(p[1])}</del>", p[2]) for p in sect_paras(x) if p[0] != "etable")
            pieces.append(f'<section class="art" id="{i}"><h3 class="art-h"><span class="art-n">Article {esc(x["num"])}</span> <span class="art-t"><del>{esc(x["title"])}</del></span> <span class="chip bad">removed</span></h3>{body}</section>')
    # preamble changes
    pre_h = ""
    pa = [("p", " ".join(((b.get("marker") or "") + " " + b["text"]).strip() for b in d1["pre"] if b["kind"] == "p"), 0)]
    pb = [("p", " ".join(((b.get("marker") or "") + " " + b["text"]).strip() for b in d2["pre"] if b["kind"] == "p"), 0)]
    h, ch = diff_paragraphs(pa, pb)
    if ch:
        pre_h = f'<section class="art" id="preamble"><h3 class="art-h"><span class="art-n">Preamble</span> <span class="chip warn">changed</span></h3>{h}</section>'
        changed_list.insert(0, ("preamble", "Preamble"))
    summary = (f'<p class="cmp-sum"><b>{n_chg}</b> article{"s" if n_chg != 1 else ""} changed, <b>{n_add}</b> added, <b>{n_rem}</b> removed; '
               f'<b>{len(unchanged)}</b> unchanged.</p>')
    note = ""
    if e1["publisher"] != e2["publisher"] and not (e1.get("machine") or e2.get("machine")):
        note = (f'<p class="banner warn">These two editions were published by different bodies ({esc(e1["publisher"])} and {esc(e2["publisher"])}). '
                'Some differences may be wording or layout choices in the English translation rather than changes in the law; check the Arabic original.</p>')
    legend = '<p class="legend"><del>deleted text</del> &nbsp; <ins>added text</ins></p>'
    nav = "".join(f'<li><a href="#{i}">{esc(l)}</a></li>' for i, l in changed_list)
    unch = ""
    if unchanged:
        unch = ('<details class="unch"><summary>Unchanged articles (' + str(len(unchanged)) + ")</summary><p>"
                + ", ".join(f'<a href="{act_url(aid, e2["id"])}#{s["id"]}">{esc("Article " + s["num"])}</a>' for s in unchanged) + "</p></details>")
    head = (f'<div class="act-head"><p class="crumb"><a href="{act_url(aid, None, "versions")}">&larr; Versions of {esc(a["short"])}</a></p>'
            f'<h1>Compare editions</h1><p class="sub">{esc(a["short"])}</p>'
            f'<p class="edline"><b>From:</b> {esc(e1["label"])}<br><b>To:</b> {esc(e2["label"])}</p></div>')
    body = f'<article class="doc">{head}{summary}{note}{legend}<div class="text">{pre_h}{"".join(pieces) or "<p>No differences found.</p>"}</div>{unch}</article>'
    toc = [("article", i, l) for i, l in changed_list]
    return page(f"Compare editions – {a['short']}", body, active=aid, toc=toc)


# --------------------------------------------------------------------------- search index
STOP = ["the", "of", "and", "to", "in", "a", "an", "or", "for", "by", "on", "as", "is", "be", "it", "at", "that", "this",
        "with", "from", "shall", "any", "which", "such", "are", "was", "has", "have", "been", "not", "its", "than", "may"]
STOPSET = set(STOP)


def stem(w):
    """Light stemmer. MUST stay identical to stem() in site/app.js."""
    w = w.lower()
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("sses"):
        w = w[:-2]
    elif w.endswith("ing") and len(w) - 3 >= 3:
        w = w[:-3]
    elif w.endswith("ed") and len(w) - 2 >= 3:
        w = w[:-2]
    elif w.endswith(("xes", "ches", "shes", "zes")):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


def tokens(s):
    return [t for t in (stem(x) for x in re.findall(r"[a-z0-9]+", s.lower())) if t not in STOPSET]


def build_search():
    acts_meta, docs, postings = [], [], defaultdict(dict)
    aidx = {}
    for aid in ORDER:
        a = ACTS[aid]
        aidx[aid] = len(acts_meta)
        acts_meta.append(dict(id=aid, slug=a["slug"], short=a["short"], subject=a["subject"], group=A.type_of(a),
                              status=a["status"], topics=[A.TOPICS.index(t) for t in a["topics"]], title=a["title"]))
    for aid in ORDER:
        a = ACTS[aid]
        cur = current_ed(a)
        # act-level doc
        d_i = len(docs)
        docs.append(dict(a=aidx[aid], e=cur["id"] if cur else "", i="", n="", h=a["title"], x=a["subject"] + ". " + ("; ".join(a["topics"])), c=1, u=act_url(aid) if cur else f"/acts/{a['slug']}/"))
        for t, c in Counter(tokens(a["title"] + " " + a["subject"] + " " + " ".join(a["topics"]))).items():
            postings[t][d_i] = c * 2
        for ed in a["editions"]:
            doc = DOCS[(aid, ed["id"])]
            is_cur = 1 if ed["id"] == cur["id"] else 0
            pieces = []
            if doc["pre_text"].strip():
                pieces.append(("preamble", "Preamble", "", doc["pre_text"]))
            for s in doc["sections"]:
                if s["type"] == "article":
                    label = s["label"] if s.get("lvl") else (s.get("label") or f'Article {s["num"]}')
                    txt = "\n".join(M.block_plain(b) for b in s["blocks"])
                    pieces.append((s["id"], label, s["title"], txt))
            for i, label, title, txt in pieces:
                if not txt.strip() and not title:
                    continue
                d_i = len(docs)
                u = (act_url(aid, ed["id"]) + ("#" + i if i else ""))
                docs.append(dict(a=aidx[aid], e=ed["id"], i=i, n=label, h=title, x=re.sub(r"\s+", " ", txt), c=is_cur, u=u))
                cnt = Counter(tokens(txt))
                for t, c in Counter(tokens(title + " " + label)).items():
                    cnt[t] += c * 3
                for t, c in cnt.items():
                    postings[t][d_i] = c
    terms = {t: [x for k, v in sorted(p.items()) for x in (k, v)] for t, p in postings.items()}
    eds = {aid: {e["id"]: e["short"] for e in ACTS[aid]["editions"]} for aid in ORDER if len(ACTS[aid]["editions"]) > 1}
    return dict(acts=acts_meta, docs=docs, terms=terms, topics=A.TOPICS, groups=A.TYPES, stop=STOP, eds=eds)


def render_search_page():
    topics = "".join(f'<label><input type="checkbox" name="tp" value="{i}"> {esc(t)}</label>' for i, t in enumerate(A.TOPICS))
    groups = "".join(f'<label><input type="checkbox" name="gr" value="{g}"> {esc(n)}</label>' for g, n in A.TYPES)
    body = f"""<article class="doc searchpage">
<h1>Search and filter</h1>
<form id="sf" class="sfilters" onsubmit="return false">
  <div class="qrow"><input id="q" type="search" placeholder="Search the full texts, e.g. “qualifying free zone person” or “top-up tax”" autocomplete="off" autofocus><button type="submit">Search</button></div>
  <div class="fgrid">
    <fieldset><legend>Type</legend>{groups}</fieldset>
    <fieldset><legend>Status</legend><label><input type="checkbox" name="st" value="in_force"> In force</label><label><input type="checkbox" name="st" value="repealed"> Repealed</label></fieldset>
    <fieldset class="wide"><legend>Topic</legend>{topics}</fieldset>
    <fieldset><legend>Editions</legend><label><input type="checkbox" id="arch"> Include archived editions</label></fieldset>
  </div>
  <p class="hint">Leave the search box empty to list acts that match the filters. Put several words to find texts that contain all of them; use quotation marks for an exact phrase.</p>
</form>
<div id="status" class="small" role="status"></div>
<ol id="results" class="results"></ol>
<noscript><p>Search needs JavaScript.</p></noscript>
</article>"""
    return page("Search", body, desc="Search the full texts of UAE corporate tax legislation.")


def render_pending_list():
    rows = []
    for aid in ORDER:
        a = ACTS[aid]
        if a.get("pending"):
            rows.append(f'<li><b>{esc(a["short"])}</b> – {esc(a["pending"])}</li>')
        if current_ed(a) and not current_ed(a).get("ar") and not a.get("pending") and not a.get("en_only"):
            rows.append(f'<li><b>{esc(a["short"])}</b> – Arabic original not yet loaded.</li>')
        if current_ed(a) and current_ed(a).get("machine"):
            rows.append(f'<li><b>{esc(a["short"])}</b> – only a machine translation of the Arabic is available in English.</li>')
    watch = "".join(f'<li><b>{esc(w["short"])}</b> – {esc(w["note"])}</li>' for w in A.WATCH)
    body = (f'<article class="doc"><h1>Texts not yet loaded</h1><p>Gaps in the collection, with the reason.</p><ul class="rel">{"".join(rows)}</ul>'
            f'<h2>Possible gaps among FTA publications</h2>'
            f'<p>The FTA website lists its decisions, guides and Public Clarifications on several pages. The first page of each list could be read; later pages of some lists could not be opened automatically, '
            f'so an older FTA publication that is shown only there may be missing. If you know of one, send its address and it will be added. The weekly check looks at the first pages of the official lists.</p>'
            f'<h2>Watch list</h2><p>Acts that are tracked in the weekly check but not loaded.</p><ul class="rel">{watch}</ul></article>')
    return page("Texts not yet loaded", body)


def render_about():
    body = f"""<article class="doc"><h1>About this database</h1>
<p>{SITE_NAME} is a working title for a personal, non-commercial reference database of UAE corporate tax legislation. It holds the full texts of acts, not links to other websites.</p>
<h2>What is in the database</h2>
<ul class="rel"><li><b>Federal Decree-Law No. 47 of 2022</b> on the Taxation of Corporations and Businesses (consolidated text, with its earlier editions) and the amending Decree-Laws.</li>
<li><b>Cabinet Decisions</b> made under the Law.</li>
<li><b>Ministerial Decisions</b> of the Ministry of Finance made under the Law.</li>
<li><b>Federal Tax Authority (FTA) acts</b>: FTA Decisions, the Corporate Tax Guides and Top-up Tax Guides, the Public Clarifications and the compilations of Private Clarifications.</li>
<li><b>Tax procedures</b>: the Tax Procedures Law and its Executive Regulation.</li></ul>
<p>Ministerial Decisions and FTA acts are added in English only, as published by the Ministry of Finance (mof.gov.ae) and the Federal Tax Authority (tax.gov.ae); each act page links to the publisher's original file, and the Arabic version, where it exists, is on the publisher's website. FTA Guides, Public Clarifications and Private Clarifications are guidance: they explain how the FTA applies the law, they are not legally binding and they do not change the law. A Public Clarification is addressed to all taxpayers; a Private Clarification is the FTA's answer to a question of one taxpayer, published in anonymised form in a compilation (“Summary of FTA Private Clarifications”), and is not binding on anyone else. Each compilation is a separate act; the topics of a compilation are listed under the articles of the Law that they cite (Related acts). The date shown for a guide or a clarification is its publication date (often only the month is known).</p>
<p>The FTA lists some documents on pages that could be read only in part, so the collection of FTA acts may not be complete. Gaps that are known are listed under <a href="/pending/">Texts not yet loaded</a>.</p>
<h2>How the texts were prepared</h2>
<ul class="rel"><li>English texts are taken from the publications of the Ministry of Finance (mof.gov.ae) and the Federal Tax Authority (tax.gov.ae). They are unofficial translations; the Arabic text prevails. For the Law, the amending Decree-Laws and the Cabinet Decisions the Arabic original is available on its own tab; Ministerial Decisions and FTA acts are loaded in English only.</li>
<li>Where no official English text exists, a machine translation is shown and labelled as such.</li>
<li>Issue and effective dates are taken from the text of each act, not from the dates shown in the portals' lists, which are often different.</li>
<li>Editions: the current consolidated text opens by default. Earlier editions of the Corporate Tax Law are listed in its version log, where they can be read and compared (legal redline). Next to each article that was amended, a faded link leads to the wording it had before.</li>
<li>The current consolidated text of the Corporate Tax Law is copied from the UAE Legislation portal (uaelegislation.gov.ae). Earlier editions are reconstructed from it by undoing the amending laws; the replaced articles come from the original English text published by the Ministry of Finance in 2022, so their wording can differ slightly from the rest of the text.</li>
<li id="terminology">Terminology of the Corporate Tax Law is unified in every edition: the three variants “Supplementary Tax”, “Top-Up Tax” and “top-up tax” became “Top-up Tax”; “Decree by Law” became “Decree-Law”; “resolution” became “decision” (as in “decision issued by the Cabinet”); the term “Administrative Penalties” of the 2022 text became “Administrative Fines”; and wherever the text uses a term defined in Article 1 (Corporate Tax, Withholding Tax, Withholding Tax Credit, Foreign Tax Credit, Resident Person, Non-Resident Person, Permanent Establishment, Qualifying Mutual Fund, Multinational Enterprise, Administrative Fines) it is capitalised as in the definition. Nothing else in the wording was changed. The amending laws are shown as published.</li>
<li>Links between acts (for example from a Cabinet Decision to the article of the Law it implements) are generated automatically from the references in the text and should be checked.</li></ul>
<h2>Limits</h2>
<p>This site is not legal advice and is not affiliated with any authority. Always check the official publication before relying on a text. Tables and figures in guides are shown in simplified form: check the PDF of the FTA for the exact layout.</p>
<p class="small">Last updated {UPDATED}.</p></article>"""
    return page("About", body)


# --------------------------------------------------------------------------- main
def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    # assets
    shutil.copytree(os.path.join(ROOT, "site"), os.path.join(OUT, "assets"))
    # Arabic PDFs
    for aid in ORDER:
        a = ACTS[aid]
        for ed in a["editions"]:
            if ed.get("ar"):
                src = os.path.join(M.PDF_DIR, ed["ar"] + ".pdf")
                if os.path.exists(src):
                    os.makedirs(os.path.join(OUT, "ar"), exist_ok=True)
                    shutil.copy(src, os.path.join(OUT, "ar", f"{a['slug']}-{ed['id']}-ar.pdf"))
                else:
                    ed["ar"] = None
    # pages
    for aid in ORDER:
        a = ACTS[aid]
        cur = current_ed(a)
        if not cur:
            write(f"/acts/{a['slug']}/index.html", render_pending_page(aid))
            write(f"/acts/{a['slug']}/versions/index.html", render_versions_page(aid))
            write(f"/acts/{a['slug']}/related/index.html", render_related_page(aid))
            continue
        for ed in a["editions"]:
            is_cur = ed["id"] == cur["id"]
            base = f"/acts/{a['slug']}/" + ("" if is_cur else f"v/{ed['id']}/")
            html_ = render_text_page(aid, ed)
            if aid == HOME_ACT and is_cur:
                write("/index.html", html_)
                write(f"/acts/{a['slug']}/index.html",
                      '<!doctype html><meta charset="utf-8"><title>Redirect</title><link rel="canonical" href="https://corp.uaetax.app/"><meta http-equiv="refresh" content="0; url=/"><a href="/">Federal Decree-Law No. 47 of 2022</a>')
            else:
                write(base + "index.html", html_)
            if not a.get("en_only"):
                write(base + "arabic/index.html", render_arabic_page(aid, ed))
        write(f"/acts/{a['slug']}/versions/index.html", render_versions_page(aid))
        write(f"/acts/{a['slug']}/related/index.html", render_related_page(aid))
        eds = sorted_editions(a)
        for i in range(len(eds)):
            for j in range(i + 1, len(eds)):
                write(f"/acts/{a['slug']}/compare/{eds[i]['id']}/{eds[j]['id']}/index.html", render_compare(aid, eds[i], eds[j]))
    write("/search/index.html", render_search_page())
    write("/pending/index.html", render_pending_list())
    write("/about/index.html", render_about())
    write("/404.html", page("Page not found", '<article class="doc"><h1>Page not found</h1><p>The page does not exist. <a href="/">Go to the Corporate Tax Law</a> or <a href="/search/">search the database</a>.</p></article>'))
    idx = build_search()
    with open(os.path.join(OUT, "assets", "search-index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "robots.txt"), "w") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
    with open(os.path.join(OUT, "sitemap.xml"), "w") as f:
        urls = sorted(set(SITEMAP))
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    with open(os.path.join(OUT, "_headers"), "w") as f:      # Cloudflare Pages response headers
        f.write("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
                "/assets/*\n  Cache-Control: public, max-age=3600\n/ar/*\n  Cache-Control: public, max-age=86400\n")
    n = sum(len(fs) for _, _, fs in os.walk(OUT))
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(OUT) for f in fs)
    print(f"built {n} files, {size / 1e6:.1f} MB; index {os.path.getsize(os.path.join(OUT, 'assets', 'search-index.json')) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
