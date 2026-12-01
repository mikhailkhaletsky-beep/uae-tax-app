"""Two editions of one FTA guide: which section of the newer edition answers to which section of the older one.

The FTA renumbers sections between editions, so sections are matched by their titles (with the title of the parent
section for repeated ones such as "General") and, for renamed sections, by the similarity of their texts."""
import difflib
import re

import guideparse as GP

MARKS = re.compile("[%s%s]|⟦[\\d,]+⟧" % (GP.B_ON, GP.B_OFF))


def plain(t):
    return " ".join(MARKS.sub("", (t or "").replace(chr(0x23ce), " ")).split())


def paras(s):
    """The text of a section as (kind, text, level) paragraphs; a table row is one paragraph, drawings are left out."""
    out = []
    for b in s["blocks"]:
        k = b["kind"]
        if k == "p":
            out.append(("p", plain((b.get("marker") or "") + " " + b["text"]), b.get("level", 0)))
        elif k == "defs":
            for r in b["rows"]:
                out.append(("def", plain(f"{r[0]}: {r[1]}"), 0))
                out += [("p", plain((it.get("marker") or "") + " " + it["text"]), it.get("level", 0)) for it in (r[3] if len(r) > 3 else [])]
        elif k == "table":
            out += [("p", " | ".join(plain(c) for c in r if c), 0) for r in b["rows"] if any(r)]
        elif k == "pre":
            out.append(("p", plain(b["text"]), 0))
    return [p for p in out if p[1]]


def words(s):
    return " ".join(p[1] for p in paras(s)).split()


def _norm(t):
    t = plain(t).lower().replace("net interest expenditure", "nie").replace("-", "")
    return " ".join(w for w in re.findall(r"[a-z0-9%]+", t) if w not in ("the", "a", "an"))


def _keys(sections):
    """section id -> (normalised title of the parent, normalised title)."""
    stack, out = [], {}
    for s in sections:
        while stack and stack[-1][0] >= s["lvl"]:
            stack.pop()
        out[s["id"]] = (stack[-1][1] if stack else "", _norm(s["title"]))
        stack.append((s["lvl"], _norm(s["title"])))
    return out


def match(old, new):
    """[(old section, new section)] for the sections that continue from the older edition into the newer one."""
    ko, kn = _keys(old), _keys(new)
    pairs, used_o, used_n = [], set(), set()

    def take(x, y):
        pairs.append((x, y))
        used_o.add(x["id"])
        used_n.add(y["id"])

    for key in (lambda k: k, lambda k: k[1]):               # parent and title, then title alone; only unambiguous ones
        groups = {}
        for side, secs, keys, used in ((0, old, ko, used_o), (1, new, kn, used_n)):
            for s in secs:
                if s["id"] not in used:
                    groups.setdefault(key(keys[s["id"]]), ([], []))[side].append(s)
        for xs, ys in groups.values():
            if len(xs) == 1 and len(ys) == 1:
                take(xs[0], ys[0])
    cand = []                                                # renamed sections: by the similarity of their texts
    rest_n = [(y, words(y)) for y in new if y["id"] not in used_n]
    for x in old:
        if x["id"] in used_o:
            continue
        wx = words(x)
        for y, wy in rest_n:
            if len(wx) < 20 or len(wy) < 20:
                continue
            r = difflib.SequenceMatcher(None, wx, wy, autojunk=False).ratio()
            t = difflib.SequenceMatcher(None, _norm(x["title"]), _norm(y["title"]), autojunk=False).ratio()
            nx = _norm(x["title"])
            longer = len(nx.split()) >= 2 and _norm(y["title"]).startswith(nx + " ")      # "Investor Income" -> "Investor Income from ..."
            if r >= 0.5 or (t >= 0.6 and r >= 0.25) or (longer and r >= 0.15):
                cand.append((r + t / 2, x["id"], y["id"], x, y))
    for _, i, j, x, y in sorted(cand, key=lambda c: c[:3], reverse=True):
        if i not in used_o and j not in used_n:
            take(x, y)
    return pairs


def changed(x, y):
    return _norm(x["title"]) != _norm(y["title"]) or words(x) != words(y)
