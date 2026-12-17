"""Decide what each text block of a PDF page is, before extract_paragraphs.py joins blocks into paragraphs.

A block gets one role:
  body, heading, caption, footnote, table, algorithm -- end up in the extraction
  figure (axis labels, legends), skip (page headers, stamps, affiliations) -- are left out

`classify` does this with rules (position, font size, ruled lines, share of numbers). Pages where the rules are
unsure are written to a review sheet, data/block_review/<paper_id>.txt. The AI agent reads the sheet and writes its
decisions to data/block_review/<paper_id>.json:

  {"blocks_hash": "<from the sheet>",
   "blocks": {"p3b12": "table",                                 # the role
              "p6b02-p6b81": "figure",                         # a range on one page; single blocks go first
              "p3b30": {"role": "body", "joins": "p2b33"},      # continues the paragraph that holds p2b33
              "p4b02": {"role": "body", "joins": null},         # starts a new paragraph
              "p4b05-p4b09": {"role": "caption", "joins": "previous"}}}   # each continues the block before it

Decisions only sort and join blocks: the text itself always comes from the PDF.
"""
import hashlib
import json
import re
from collections import Counter
from statistics import median

ROLES = ("body", "heading", "caption", "footnote", "table", "algorithm", "figure", "skip")
DROPPED = ("figure", "skip")
SMALLER = 0.7  # points below the body size that make a block "small" (footnotes, table text, axis labels)

# "Figure 5 – The…", "Fig. 2. Integrated…", "Table 1 Business…" but not body text like "Figure 5) is sent"
# or "Table 2 also displays".
CAPTION_START = re.compile(r"^\s*(?i:fig\.?|figure|table|tab\.)\s*[A-Z]?\d+(\s*[.:–—-]|\s+[A-Z]|\s*$|\s*\(cont)")
CAPTION_SURE = re.compile(r"^\s*(?i:fig\.?|figure|table|tab\.)\s*[A-Z]?\d+\s*([.:]\s*[A-Z(a]|\(cont)")
TABLE_CAPTION = re.compile(r"^\s*tab(le|\.)", re.I)
ALGORITHM_START = re.compile(r"^\s*(?i:(algorithm|procedure|pseudo-?code)\s+[A-Z]?\d+\b(?!\s+(is|was|shows?|has|can|in|and)\b)"
                             r"|algorithm\s+\w+\s*\([^)]*\)\s*:)")
PSEUDOCODE = re.compile(r"(^\s*\d+:\s)|^\s*(require|ensure|input|output|procedure|initiali[sz]e)\b.*|"
                        r"^\s*\d+\s+(repeat|while|for|if|else|then|end|until|return)\b|"
                        r"\b(then|do|else|repeat|end (if|for|while))\s*$|^\s*(for (all|each|every)|while|if|else|return)\b|←", re.I)
FOOTNOTE_MARK = re.compile(r"^\s*(\d{1,2}|[*∗†‡§¶])\s?(?=[^\s\d.,)%])")
SUBCAPTION = re.compile(r"^\s*\(?[a-h]\)\s+\S")
STAMP = re.compile(r"^\s*arXiv:\d", re.I)
BULLET = re.compile(r"^\s*([•▪◦‣–-]|\(?[ivx\d]{1,3}[.)])\s+\S")
NUMBER = re.compile(r"[<>≤≥~±+−–-]?[\d.,/]*\d[\d.,/]*%?")


def number_share(text: str) -> float:
    words = text.split()
    return sum(bool(NUMBER.fullmatch(w)) for w in words) / len(words) if words else 0


def word_share(text: str) -> float:
    words = text.split()
    return sum(bool(re.search(r"[^\W\d_]{2,}", w)) for w in words) / len(words) if words else 0


def overlap(a, b) -> float:
    """Horizontal overlap as a share of the narrower of the two."""
    width = min(a["x1"] - a["x0"], b["x1"] - b["x0"])
    return (min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])) / width if width > 0 else 0


def ruled_lines(page) -> list[dict]:
    """Horizontal lines on the page (table rules, the line above footnotes), top to bottom."""
    out = []
    for d in page.get_drawings():
        r = d["rect"]
        if r.width > 30 and r.height < 2 and not any(abs(o["y"] - r.y0) < 1.5 and abs(o["x0"] - r.x0) < 3 for o in out):
            out.append({"x0": r.x0, "x1": r.x1, "y": r.y0})
    return sorted(out, key=lambda r: r["y"])


class Page:
    """The blocks of one page, with the measures the rules need."""

    def __init__(self, blocks, rules, body_size, is_heading):
        self.blocks, self.rules, self.body_size, self.is_heading = blocks, rules, body_size, is_heading
        wide = [b["x1"] - b["x0"] for b in blocks if b["n_lines"] >= 4 and word_share(b["text"]) > 0.6
                and not self.small(b)]
        self.column = median(wide) if wide else max((b["x1"] - b["x0"] for b in blocks), default=1)
        self.leading = median([(b["bottom"] - b["top"]) / b["n_lines"] for b in blocks if b["n_lines"] >= 3] or [12])

    def small(self, b) -> bool:
        return b["main_size"] <= self.body_size - SMALLER

    def prose(self, b, width=0) -> bool:
        """Running text, as opposed to table cells, axis labels, formulas or pseudocode."""
        text, words = b["text"], len(b["text"].split())
        if number_share(text) > 0.3 or word_share(text) < 0.5 or words < 5:
            return False
        if b["cell_rows"] > 0.5:  # most rows consist of pieces set far apart
            return False
        rows = b["row_widths"][:-1] or b["row_widths"]
        fills = sum(w >= 0.8 * (width or self.column) for w in rows) / len(rows)
        if self.small(b):
            return b["n_lines"] >= 3 and fills >= 0.6 and words >= 25
        if b["n_lines"] >= 2 and fills >= 0.6:
            return True
        if words >= 15 and not b["cell_rows"] and max(b["row_widths"]) >= 0.9 * (width or self.column) \
                and word_share(text) > 0.75:
            return True
        if words >= 8 and fills == 1 and word_share(text) > 0.7:  # PDFs that store every line as its own block
            return True
        return bool(BULLET.match(text)) or text.endswith((".", ":", ";", "?", ")"))

    def stops(self, b, width=0) -> bool:
        """A block that ends a table, figure or algorithm."""
        if self.subcaption(b):
            return False
        return b["role"] not in ("body", "figure") or self.prose(b, width)

    def subcaption(self, b) -> bool:
        return self.small(b) and bool(SUBCAPTION.match(b["text"]))

    def boxes(self) -> list[dict]:
        """Areas between ruled lines of the same width with no running text in between: tables and algorithms."""
        out, used = [], set()
        for i, r in enumerate(self.rules):
            if i in used:
                continue
            box = {"x0": r["x0"], "x1": r["x1"], "top": r["y"], "bottom": r["y"], "blocks": []}
            for j in range(i + 1, len(self.rules)):
                s = self.rules[j]
                if abs(s["x0"] - r["x0"]) > 3 or abs(s["x1"] - r["x1"]) > 3:
                    continue
                between = [b for b in self.blocks if b["top"] >= box["bottom"] - 4 and b["bottom"] <= s["y"] + 5
                           and overlap(b, r) > 0.5]
                pseudo = any(ALGORITHM_START.match(b["text"]) for b in box["blocks"] + between)
                # Small running text inside a ruled box is a table with sentences in its cells.
                if any(b["role"] == "caption" or not pseudo and not (b["role"] == "body" and self.small(b))
                       and self.stops(b, r["x1"] - r["x0"]) for b in between):
                    break
                box["bottom"] = s["y"]
                box["blocks"] += between
                used.add(j)
            if box["blocks"]:
                box["blocks"] = [b for b in self.blocks if overlap(b, r) > 0.5  # also those across a line
                                 and box["top"] - 4 <= (b["top"] + b["bottom"]) / 2 <= box["bottom"] + 4]
                out.append(box)
        return out

    def walk(self, start, direction, max_gap, small_ok=False) -> list[dict]:
        """Blocks directly above (-1) or below (+1) a caption, up to the first running text. small_ok: sentences in
        small print belong to it too (table cells)."""
        line = next((r for r in self.rules if direction > 0 and -4 < r["y"] - start["bottom"] < 25
                     and overlap(r, start) > 0.5), None)
        if line:  # the line above a table is as wide as the table, its caption often is not
            start = {**start, "x0": min(start["x0"], line["x0"]), "x1": max(start["x1"], line["x1"])}
        near = [b for b in self.blocks if b is not start and overlap(b, start) > 0.3]
        if direction > 0:
            near = sorted((b for b in near if b["top"] >= start["bottom"] - 4), key=lambda b: b["top"])
        else:
            near = sorted((b for b in near if b["bottom"] <= start["top"] + 4), key=lambda b: -b["bottom"])
        found, edge = [], start["bottom"] if direction > 0 else start["top"]
        for b in near:
            gap = b["top"] - edge if direction > 0 else edge - b["bottom"]
            cell = small_ok and b["role"] == "body" and self.small(b)
            if not cell and self.stops(b) or gap > max_gap:
                break
            found.append(b)
            edge = max(edge, b["bottom"]) if direction > 0 else min(edge, b["top"])
        return found


def mark(blocks, role, why):
    for b in blocks:
        if b["role"] == "body" and not b.get("sub") or (role == "algorithm" and b["role"] == "heading"):
            b["role"], b["why"] = role, why


def classify(blocks, rules_by_page, body_size, is_heading, repeated):
    """Set `role` (and `why`, when a rule had to guess) on every block. `repeated` tells running headers/footers."""
    for b in blocks:
        b["role"], b["why"] = "body", ""
        if CAPTION_START.match(b["text"]) and (CAPTION_SURE.match(b["text"]) or b["main_size"] < body_size - 0.4
                                               or len(b["text"].split()) <= 30):
            b["role"] = "caption"
        elif STAMP.match(b["text"]) or repeated(b) or re.fullmatch(r"[\d\s\-–/|]+", b["text"]) and (
                b["y1"] < 0.09 or b["y0"] > 0.86):
            b["role"] = "skip"
        elif is_heading(b) and not ALGORITHM_START.match(b["text"]):
            b["role"] = "heading"

    for pno in sorted({b["page"] for b in blocks}):
        page = Page([b for b in blocks if b["page"] == pno], rules_by_page.get(pno, []), body_size, is_heading)
        captions = [b for b in page.blocks if b["role"] == "caption"]
        for b in page.blocks:
            b["sub"] = page.subcaption(b)
        for b in page.blocks:  # a bold table header looks like a heading, but is set smaller than the body text
            if b["role"] == "heading" and page.small(b):
                b["role"] = "body"

        rotated = [b for b in page.blocks if b["rotated"] and b["role"] in ("body", "heading")]
        if rotated:  # a table printed sideways, or the labels along a vertical axis
            mark([b for b in rotated if b["role"] == "body"],
                 "table" if any(c["rotated"] and TABLE_CAPTION.match(c["text"]) for c in captions) else "figure", "")
        boxed = {id(c) for c in captions if c["rotated"]}
        for box in page.boxes():
            title = next((b for b in box["blocks"] if ALGORITHM_START.match(b["text"])), None)
            if title:
                mark(box["blocks"], "algorithm", "")
                continue
            near = [(min(abs(c["bottom"] - box["top"]), abs(c["top"] - box["bottom"])), id(c), c) for c in captions
                    if overlap(c, box) > 0.3]
            gap, _, cap = min(near, default=(999, 0, None))
            if gap > 45:
                continue
            boxed.add(id(cap))
            if TABLE_CAPTION.match(cap["text"]):
                mark(box["blocks"], "table", "")
                notes = page.walk({**box}, 1, 1.5 * page.leading)
                mark([b for b in notes if page.small(b)], "table", "")
            else:
                mark(box["blocks"], "figure", "")

        find_footnotes(page)
        for b in page.blocks:
            if b["role"] == "body" and ALGORITHM_START.match(b["text"]):
                follow_pseudocode(page, b)
        for cap in sorted(captions, key=lambda c: not TABLE_CAPTION.match(c["text"])):
            if not TABLE_CAPTION.match(cap["text"]):
                mark(page.walk(cap, -1, 80), "figure", "")
            elif id(cap) not in boxed:
                cells = page.walk(cap, 1, 3 * page.leading, True) or page.walk(cap, -1, 3 * page.leading, True)
                mark(cells, "table", "table without ruled lines")
                if not cells:
                    cap["why"] = "no table found for this caption"

        for b in page.blocks:
            if b["role"] != "body":
                continue
            if page.small(b) and SUBCAPTION.match(b["text"]):
                b["role"], b["why"] = "caption", "looks like a subfigure caption"
            elif number_share(b["text"]) > 0.3 and len(b["text"].split()) >= 8 and not re.search(r"[∈→=∀∑]", b["text"]):
                b["role"], b["why"] = "table", "mostly numbers"
            elif page.small(b) and len(b["text"].split()) >= 6:
                b["why"] = "small text"


def find_footnotes(page):
    """Small text at the foot of a column, starting at a raised footnote mark or under a short line. (A table row
    that starts with a number has no raised mark.)"""
    foot = {}
    for b in page.blocks:
        if b["role"] in ("body", "heading") and page.small(b) and b["y0"] > 0.4 and number_share(b["text"]) < 0.3:
            lower = [o for o in page.blocks if o is not b and o["top"] > b["top"] and overlap(o, b) > 0.3
                     and o["role"] != "skip"]
            if all(page.small(o) and o["role"] != "caption" for o in lower):
                foot[id(b)] = b
    tail = sorted(foot.values(), key=lambda b: b["top"])
    for b in tail:
        ruled = any(0 <= b["top"] - r["y"] + 4 < 20 and r["x1"] - r["x0"] < 0.5 * page.column
                    and overlap(b, r) > 0.5 for r in page.rules)
        above = [o for o in tail if o["role"] == "footnote" and o["top"] < b["top"] and overlap(o, b) > 0.3]
        if b["raised_mark"] and word_share(b["text"]) > 0.3 or ruled or above:
            b["role"] = "footnote"


def follow_pseudocode(page, title):
    """An algorithm without a ruled box: its title and the lines below it that read like pseudocode."""
    title["role"], title["why"] = "algorithm", "algorithm without ruled lines"
    edge = title["bottom"]
    for b in sorted((b for b in page.blocks if b["top"] >= title["top"] and b is not title and overlap(b, title) > 0.3),
                    key=lambda b: b["top"]):
        if b["role"] != "body" or b["top"] - edge > 2.5 * page.leading or not PSEUDOCODE.search(b["text"]) and page.prose(b):
            return
        b["role"], b["why"] = "algorithm", title["why"]
        edge = b["bottom"]


# ---------------------------------------------------------------- the agent's decisions

def blocks_hash(blocks) -> str:
    return hashlib.sha1("\n".join(b["id"] + b["text"] for b in blocks).encode()).hexdigest()[:12]


def apply_decisions(blocks, decisions: dict):
    """Overwrite roles with the agent's decisions. Raises ValueError with every problem found."""
    known = {b["id"]: b for b in blocks}
    if decisions.get("blocks_hash") != blocks_hash(blocks):
        raise ValueError("the decisions were made for another version of the blocks: make a new review sheet "
                         "(--review) and decide again")
    problems, order = [], {b["id"]: i for i, b in enumerate(blocks)}
    parsed = {}
    given = {}
    for key, d in decisions.get("blocks", {}).items():
        first, dash, last = key.partition("-")
        if not dash:
            given[key] = d
        elif first in known and last in known and order[first] <= order[last] and known[first]["page"] == known[last]["page"]:
            for b in blocks[order[first]:order[last] + 1]:
                if b["id"] not in decisions["blocks"]:
                    given[b["id"]] = d
        else:
            problems.append(f"{key}: not a range of blocks on one page")
    for bid, d in given.items():
        d = {"role": d} if isinstance(d, str) else dict(d)
        if d.get("joins") == "previous" and order.get(bid):
            d["joins"] = blocks[order[bid] - 1]["id"]
        if bid not in known:
            problems.append(f"{bid}: no such block")
        elif d.get("role") not in ROLES:
            problems.append(f"{bid}: role must be one of {', '.join(ROLES)}, not {d.get('role')!r}")
        else:
            parsed[bid] = d
    role = {b["id"]: parsed.get(b["id"], b)["role"] for b in blocks}
    for bid, d in parsed.items():
        target = d.get("joins")
        if target is None:
            continue
        if target not in known or order[target] >= order[bid]:
            problems.append(f"{bid}: joins {target}, which is not an earlier block")
        elif role[target] != d["role"] or d["role"] in DROPPED + ("heading",):
            problems.append(f"{bid} ({d['role']}) cannot join {target} ({role[target]})")
    if problems:
        raise ValueError("\n  ".join(["wrong decisions:", *problems]))
    for bid, d in parsed.items():
        known[bid].update(role=d["role"], why="", decided=True)
        if "joins" in d:
            known[bid]["joins"] = d["joins"]


def review_sheet(paper_id, blocks, pages: dict[int, list[str]]) -> str:
    """The blocks of the pages in doubt, in reading order, with what the rules made of them."""
    lines = [f"# {paper_id}: blocks to sort", f"# blocks_hash: {blocks_hash(blocks)}",
             f"# roles: {', '.join(ROLES)}",
             "# [block | role by the rules | place on the page in % (left-right, top-bottom) | font size | rows]",
             "# '+ pXbY' = the rules let this block continue the paragraph that holds block pXbY",
             "# page headers and left-out pieces of one or two words are not shown", ""]
    for pno, reasons in sorted(pages.items()):
        lines += [f"=== page {pno}: {'; '.join(reasons)}", ""]
        for b in (b for b in blocks if b["page"] == pno):
            t = b["text"]
            if b["role"] == "skip" or len(t.split()) < 3 and (b["role"] == "figure" or b.get("lost")):
                continue
            t = t if len(t) <= 320 else f"{t[:200]} [...] {t[-100:]}"
            joined = f" + {b['joined']}" if b.get("joined") else ""
            doubt = f" | ? {b['why']}" if b["why"] else ""
            lines.append(f"[{b['id']} | {b['role']}{joined} | {b['x0'] / b['page_width']:.0%}-{b['x1'] / b['page_width']:.0%}, "
                         f"{b['y0']:.0%}-{b['y1']:.0%} | {b['main_size']:g} | {b['n_lines']}{doubt}]")
            lines += [t, ""]
    return "\n".join(lines)


def pages_in_doubt(blocks, terminal) -> dict[int, list[str]]:
    """{page: reasons} for pages where the rules had to guess. Run after joining (uses `joined`)."""
    out: dict[int, Counter] = {}

    def add(b, reason):
        out.setdefault(b["page"], Counter())[reason] += 1

    top = 0  # number of the last top-level heading
    for b in blocks:
        m = re.match(r"(\d{1,2})\.?\s+[A-Z]", b["text"]) if b["role"] == "heading" else None
        if m and not b.get("decided"):
            if int(m[1]) not in (top, top + 1):
                add(b, "heading number out of order")
                continue
            top = int(m[1])
        if b["role"] == "body" and not b.get("decided") and (
                re.match(r"(Require|Ensure):", b["text"]) or re.search(r"\b(then|do|else)$", b["text"])):
            add(b, "reads like pseudocode")

    by_id = {b["id"]: b for b in blocks}
    followed = {b["joined"] for b in blocks if b.get("joined")}
    body = [b for b in blocks if b["role"] == "body" and not b.get("lost")]
    for b in blocks:
        if b.get("decided"):
            continue
        words = len(b["text"].split())
        if b["why"]:
            add(b, b["why"])
        if b.get("lost") and words >= 12 and word_share(b["text"]) > 0.6 or b["role"] == "figure" and words >= 8 \
                and word_share(b["text"]) > 0.5:
            add(b, "text left out")
        if b.get("lost") and len(re.findall(r"\d+[.,]\d+", b["text"])) >= 1 and words >= 3:
            add(b, "possible table rows left out")
        if b["role"] == "caption" and words > 80:
            add(b, "very long caption")
        prev = by_id.get(b.get("joined"))
        if prev and b["role"] == "body" and not page_break(prev, b) and re.match(r"[A-Z]", b["text"]) \
                and b["top"] - prev["bottom"] > 6:
            add(b, "joined to an unfinished sentence across a gap")
    for b, following in zip(body, body[1:]):
        if len(b["text"].split()) >= 10 and not b["text"].endswith(terminal + (")",)) and b["id"] not in followed \
                and not (b.get("decided") or following.get("decided")):
            add(b, "paragraph stops in the middle of a sentence")
    return {p: [r if n == 1 else f"{r} ({n}x)" for r, n in c.items()] for p, c in out.items()}


def page_break(a, b) -> bool:
    """Is b on another page or in another column than a?"""
    return a["page"] != b["page"] or overlap(a, b) < 0.5 or b["top"] < a["top"]


def keep_small_text(blocks, body_size):
    """Set `keep` on small running text that is stored in pieces of a few lines (an abstract in small print): alone
    each piece looks like a stray label."""
    run = []

    def close():
        text = " ".join(b["text"] for b in run)
        if len(run) > 1 and len(text.split()) >= 30 and word_share(text) > 0.65:
            for b in run:
                b["keep"] = True
    for b in blocks:
        if run and b["role"] == "body" and b["main_size"] == run[-1]["main_size"] and b["page"] == run[-1]["page"] \
                and overlap(b, run[-1]) > 0.9 and -9 < b["top"] - run[-1]["bottom"] < 8 \
                and max(run[-1]["row_widths"]) > 0.8 * max(max(r["row_widths"]) for r in [*run, b]):
            run.append(b)
            continue
        close()
        run = [b] if b["role"] == "body" and b["main_size"] <= body_size - SMALLER else []
    close()


def load_decisions(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
