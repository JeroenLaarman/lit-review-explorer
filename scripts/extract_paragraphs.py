"""Split a PDF into numbered paragraphs.

Writes two files per paper:
  data/extracted/<paper_id>.json  -- machine-readable, used by build_db.py
  data/extracted/<paper_id>.txt   -- compact view the labeling agent reads

Usage:
  python scripts/extract_paragraphs.py papers/some_paper.pdf [--id custom-id] [--force]
  python scripts/extract_paragraphs.py --all            # every PDF in papers/ not yet extracted
  python scripts/extract_paragraphs.py papers/x.pdf --force   # again, e.g. with the agent's decisions (below)
  python scripts/extract_paragraphs.py --bookmarks [ids] # only (re)read the PDF bookmarks into existing
                                                         # extractions; paragraphs are left untouched

scripts/blocks.py first decides for every text block whether it is body text, a caption, a footnote, a table, and so on;
only body text is joined into paragraphs. Pages where its rules had to guess go to data/block_review/<paper_id>.txt. The
agent sorts those blocks in data/block_review/<paper_id>.json, which is used at the next extraction.
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

import blocks as sorting
from blocks import ALGORITHM_START, CAPTION_START, FOOTNOTE_MARK

ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = ROOT / "papers"
OUT_DIR = ROOT / "data" / "extracted"
REVIEW_DIR = ROOT / "data" / "block_review"
LABELS_DIR = ROOT / "data" / "labels"

REFERENCES_HEADING = re.compile(
    r"^\s*(\d+\.?\s*)?(references|bibliography|literature cited|reference list|works cited)\s*$", re.I)
SKIP_HEADING = re.compile(
    r"^\s*(\d+\.?\s*)?(acknowledge?ments?|funding|declaration of competing interest|"
    r"conflicts? of interest|credit author(ship)? (contribution )?statement|author contributions|"
    r"data availability( statement)?|declaration of generative ai.*)\s*$", re.I)
ABSTRACT_START = re.compile(r"^\s*(a\s?b\s?s\s?t\s?r\s?a\s?c\s?t)\b[\s.:—-]*", re.I)
KEYWORDS_START = re.compile(r"^\s*(k\s?e\s?y\s?w\s?o\s?r\s?d\s?s|index terms)\b", re.I)
BOILERPLATE = re.compile(r"all rights reserved|journal home ?page|www\.\S+/locate/|contents lists available at|"
                         r"^(available online|received|accepted|article history)\b", re.I)
SUBSECTION_HEADING = re.compile(r"^\s*\d+(\.\d+)+\.?\s+[A-Z]")
NUMBERED_HEADING = re.compile(r"^\s*(\d+(\.\d+)*\.?|[IVX]+\.|[A-Z]\.)\s+\S")
AUTHOR_NOTE = re.compile(r"corresponding author|e-?mail|submitted to|@", re.I)
TERMINAL = tuple('.!?:;"”')  # not ")" (breaks after "(1-M-1)") and not "’" (apostrophe in "stakeholders’")
ABBREV_END = re.compile(r"\b(i\.e|e\.g|et al|cf|vs|etc|fig|figs|eq|no|pp|p)\.$", re.I)  # period that doesn't end a sentence


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:60] or "paper"


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "")  # soft hyphens
    return re.sub(r"\s+", " ", text).strip()


def join_lines(lines: list[str]) -> str:
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out.endswith("-") and line[:1].islower():
            out = out[:-1] + line  # de-hyphenate
        elif out:
            out += " " + line
        else:
            out = line
    return clean(out)


def visual_rows(block):
    """Group a block's PDF lines into visual rows (some PDFs store every word as its own line)."""
    rows = []
    for ln in block["lines"]:
        base = ln["bbox"][3]
        if rows and abs(rows[-1]["base"] - base) < 1.5:
            row = rows[-1]
        else:
            row = {"base": base, "top": ln["bbox"][1], "bottom": base, "x0": ln["bbox"][0], "lines": []}
            rows.append(row)
        row["lines"].append(ln)
        row["x0"] = min(row["x0"], ln["bbox"][0])
        row["top"] = min(row["top"], ln["bbox"][1])
        row["bottom"] = max(row["bottom"], base)
    return rows


def split_indented(rows):
    """Split rows into paragraphs at first-line indents. Journals that mark paragraphs only by
    indentation deliver a whole column as one block. The margin is the most common row start,
    so hanging-indent bullets are not split."""
    if len(rows) < 3:
        return [rows]
    # A block can continue into the next column, so find a left margin per column: frequent row starts
    # that are not themselves an indent of a more frequent margin.
    margins = []
    for x, n in Counter(round(r["x0"]) for r in rows).most_common():
        if (n >= 3 or not margins) and not any(4 <= x - m <= 25 for m in margins):
            margins.append(x)

    def margin_of(x0):
        return max((m for m in margins if m <= x0 + 1), default=min(margins))

    chunks = [[rows[0]]]
    for r in rows[1:]:
        if 4 <= r["x0"] - margin_of(r["x0"]) <= 25:
            chunks.append([r])
        else:
            chunks[-1].append(r)
    return chunks


def split_headings(rows):
    """Split rows around fully bold, numbered short rows. Some layouts put a subheading
    ("4.3.2 Sensing technologies") in the same block as the paragraph before or after it."""
    def bold_row(r):
        spans = [s for ln in r["lines"] for s in ln["spans"] if s["text"].strip()]
        text = " ".join(s["text"].strip() for s in spans)
        return (bool(re.match(r"\d+(\.\d+)*\.?\s+[A-Z]", text)) and len(text.split()) <= 12
                and all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans))
    if not rows:  # a text block without lines (seen in some scanned/OCR'd PDFs)
        return []
    chunks = [[rows[0]]]
    for prev, r in zip(rows, rows[1:]):
        if bold_row(r) != bold_row(prev):
            chunks.append([r])
        else:
            chunks[-1].append(r)
    return chunks


def split_mixed(rows, body_size):
    """Split rows where a caption starts inside a block, and small print where the next footnote starts."""
    def starts_new(r):
        text = " ".join("".join(s["text"] for s in ln["spans"]) for ln in r["lines"])
        if re.match(r"\s*(?i:fig\.?|figure|table|tab\.)\s*[A-Z]?\d+\s*[.:]\s+[A-Z]", text):
            return True
        spans = [s for ln in r["lines"] for s in ln["spans"] if s["text"].strip()]
        return (len(spans) > 1 and spans[0]["size"] < spans[1]["size"] - 1 and bool(FOOTNOTE_MARK.match(text))
                and spans[1]["size"] <= body_size - sorting.SMALLER)
    chunks = [[]]
    for r in rows:
        if chunks[-1] and starts_new(r):
            chunks.append([])
        chunks[-1].append(r)
    return chunks


def font_sizes(doc) -> Counter:
    return Counter(round(s["size"] * 2) / 2 for page in doc for b in page.get_text("dict")["blocks"] if b["type"] == 0
                   for ln in b["lines"] for s in ln["spans"] for _ in s["text"].strip())


def read_blocks(doc, body_size):
    """Yield text blocks (split into indented paragraphs) with font statistics, in content-stream order."""
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES & ~pymupdf.TEXT_PRESERVE_IMAGES
    for pno, page in enumerate(doc, start=1):
        width, height = page.rect.width, page.rect.height
        for b in page.get_text("dict", flags=flags)["blocks"]:
            if b.get("type") != 0:
                continue
            for chunk in (c for part in split_headings(visual_rows(b)) for mixed in split_mixed(part, body_size)
                          for c in split_indented(mixed) if c):
                lines, sizes, bold_chars, chars = [], [], 0, 0
                for row in chunk:
                    lines.append(" ".join("".join(s["text"] for s in ln["spans"]) for ln in row["lines"]))
                    for ln in row["lines"]:
                        for s in ln["spans"]:
                            n = len(s["text"].strip())
                            if not n:
                                continue
                            sizes.extend([round(s["size"] * 2) / 2] * n)
                            chars += n
                            if s["flags"] & 16 or "bold" in s["font"].lower():
                                bold_chars += n
                text = join_lines(lines)
                if not text:
                    continue
                tops, bottoms = [r["top"] for r in chunk], [r["bottom"] for r in chunk]
                spans = [(min(ln["bbox"][0] for ln in r["lines"]), max(ln["bbox"][2] for ln in r["lines"])) for r in chunk]
                cell_rows = 0
                for r in chunk:
                    parts = sorted((ln["bbox"][0], ln["bbox"][2]) for ln in r["lines"])
                    cell_rows += any(b0 - a1 > 12 for (_, a1), (b0, _) in zip(parts, parts[1:]))
                first = [s for ln in chunk[0]["lines"] for s in ln["spans"] if s["text"].strip()]
                raised = bool(len(first) > 1 and first[0]["size"] < first[1]["size"] - 0.8 and FOOTNOTE_MARK.match(text)
                              or re.match(r"\s*[*∗†‡§¶]", text))
                yield {
                    "page": pno, "raised_mark": raised, "rotated": abs(chunk[0]["lines"][0]["dir"][0]) < 0.5, "cell_rows": cell_rows / len(chunk),
                    "x0": min(x for x, _ in spans), "x1": max(x for _, x in spans),
                    "top": min(tops), "bottom": max(bottoms), "page_width": width,
                    "row_widths": [x1 - x0 for x0, x1 in spans],
                    "main_size": Counter(sizes).most_common(1)[0][0] if sizes else 0,
                    "text": text,
                    "size": sum(sizes) / len(sizes) if sizes else 0,
                    "sizes": sizes,
                    "bold": chars > 0 and bold_chars / chars > 0.8,
                    "y0": chunk[0]["top"] / height,
                    "y1": chunk[-1]["bottom"] / height,
                    "n_lines": len(chunk),
                }


def is_heading(b, body_size) -> bool:
    words = b["text"].split()
    if len(words) > 15 or len(b["text"]) > 140 or b["n_lines"] > 3:
        return False
    if b["text"].endswith((".", ",", ";")) and not NUMBERED_HEADING.match(b["text"]):
        return False
    if REFERENCES_HEADING.match(b["text"]) or SKIP_HEADING.match(b["text"]):
        return True
    bigger = b["size"] >= body_size + 0.8
    numbered = bool(NUMBERED_HEADING.match(b["text"])) and len(words) <= 12 and words[-1][-1:] != "."
    subsection = bool(SUBSECTION_HEADING.match(b["text"])) and len(words) <= 10 and b["n_lines"] == 1
    # Unbolded top-level headings ("1. Introduction", "2. Background research"): short, one line, capitalised.
    top_level = (bool(re.match(r"^\s*\d{1,2}\.\s+[A-Z]", b["text"])) and len(words) <= 12 and b["n_lines"] <= 2
                 and not b["text"].endswith(("-", ",")))
    return bigger or (b["bold"] and len(words) <= 12) or (numbered and b["bold"]) or subsection or top_level


def split_references(text: str) -> list[str]:
    """Best-effort split of a reference list into entries: numbered ([12] / 12.) or author-year
    ("Surname, A.B., ... 2019."). Only a fallback; OpenAlex supplies structured references."""
    text = clean(text)
    if re.match(r"\[\d+\]", text):
        parts = re.split(r"\s(?=\[\d+\]\s)", text)
    else:
        parts = re.split(r"(?<=[.\d)])\s+(?=(?:[A-Z][a-zA-Z'’\-]+\s)?[A-Z][\w'’\-]+, (?:[A-Z]\.\s?-?)+[,.]?\s)", text)
    return [x.strip() for x in parts if len(x.split()) >= 4]


def load_blocks(doc, body_size) -> list[dict]:
    """All text blocks with an id (p3b12 = 12th block of page 3), drop caps and split first words put back."""
    blocks = []
    for b in read_blocks(doc, body_size):
        prev = blocks[-1] if blocks else None
        if prev and re.fullmatch(r"[A-Z]", prev["text"]) and prev["size"] > b["size"]:
            # Drop cap: a large first letter ("T" + "he construction industry...") set as its own block.
            b["text"] = prev["text"] + b["text"]
            blocks[-1] = b
            continue
        if (prev and prev["page"] == b["page"] and abs(prev["y0"] - b["y0"]) < 0.004
                and len(prev["text"].split()) <= 3 and prev["n_lines"] == 1):
            b["text"] = prev["text"] + " " + b["text"]
            b["sizes"] = prev["sizes"] + b["sizes"]
            b["x0"], b["x1"] = min(b["x0"], prev["x0"]), max(b["x1"], prev["x1"])
            b["main_size"] = Counter(b["sizes"]).most_common(1)[0][0] if b["sizes"] else 0
            blocks[-1] = b
        else:
            blocks.append(b)
    seen = Counter()
    for b in blocks:
        seen[b["page"]] += 1
        b["id"] = f"p{b['page']}b{seen[b['page']]:02d}"
    return blocks


def append_text(item, b):
    """Continue an item with the text of block b, mending a word split at the break."""
    sep = "" if item["text"].endswith("-") and b["text"][:1].islower() else " "
    item["text"] = (item["text"][:-1] if not sep else item["text"]) + sep + b["text"]
    b["joined"] = item["blocks"][-1]
    item["blocks"].append(b["id"])


def build_items(blocks, body_size):
    """Join the sorted blocks into paragraphs, captions, footnotes, tables and algorithms.
    Returns (items, reference blocks). Blocks that are left out get `lost`."""
    title_size = max((b["size"] for b in blocks if b["page"] == 1 and b["role"] != "skip"), default=0)
    items, references = [], []
    section = "Front matter"
    skipping = in_refs = False
    last = {}  # last item per kind

    def new(b, kind, text=None):
        item = {"page": b["page"], "section": section, "kind": kind, "text": text or b["text"], "blocks": [b["id"]]}
        items.append(item)
        last[kind] = item
        return item

    # Only the last "References" heading starts the reference list: an earlier one is usually a table column header.
    refs_at = max((i for i, b in enumerate(blocks) if b["role"] == "heading" and REFERENCES_HEADING.match(b["text"])),
                  default=-1)
    by_id = {b["id"]: b for b in blocks}
    sorting.keep_small_text(blocks, body_size)
    for i, b in enumerate(blocks):
        text, role = b["text"], b["role"]
        b.pop("joined", None)
        b.pop("lost", None)
        if in_refs:
            b["refs"] = True
            if role == "heading" and re.match(r"\s*appendix", text, re.I):
                in_refs, section = False, text
            elif not (re.fullmatch(r"[\d\s\-–/|]+", text) or len(text.split()) < 3 or role == "skip"):
                references.append(text)
            continue
        if role in sorting.DROPPED:
            continue
        if not b.get("decided") and BOILERPLATE.search(text) and len(text.split()) < 25:
            continue
        if items and items[-1]["kind"] == "keywords" and b["page"] == 1 and len(text.split()) <= 5 \
                and not ABSTRACT_START.match(text) and not NUMBERED_HEADING.match(text):
            items[-1]["text"] += " " + text
            continue

        if role == "heading":
            if REFERENCES_HEADING.match(text):
                in_refs = i == refs_at
                continue
            if ABSTRACT_START.fullmatch(text):
                section = "Abstract"
                continue
            if re.fullmatch(r"a\s?r\s?t\s?i\s?c\s?l\s?e\s+i\s?n\s?f\s?o", text, re.I):
                continue  # Elsevier "article info" box stays in front matter
            skipping = bool(SKIP_HEADING.match(text))
            # page-1 bold lines (title, authors) stay in front matter
            if b.get("decided") or not (b["page"] == 1 and (b["size"] == title_size or section == "Front matter"
                                                            and not NUMBERED_HEADING.match(text))):
                section = text
            continue
        if skipping:
            continue

        if b.get("joins"):  # decided by the agent
            target = next((it for it in reversed(items) if b["joins"] in it["blocks"]), None)
            if target and target["kind"] == ("text" if role == "body" else role):
                append_text(target, b)
                continue
        free = "joins" not in b  # the agent did not say how this block joins, so the rules decide
        prev_block = by_id[items[-1]["blocks"][-1]] if items else None
        touching = (prev_block and prev_block["page"] == b["page"] and sorting.overlap(prev_block, b) > 0.5
                    and -9 < b["top"] - prev_block["bottom"] < 10)

        if role in ("table", "algorithm"):
            if free and items and items[-1]["kind"] == role and items[-1]["page"] == b["page"] \
                    and not ALGORITHM_START.match(text):
                append_text(items[-1], b)
            else:
                new(b, role)
            continue
        if role == "footnote":
            prev = last.get("footnote")
            if free and prev and prev["page"] == b["page"] and not b["raised_mark"] and touching:
                append_text(prev, b)
            elif len(text.split()) < 5 and "http" not in text or b["page"] == 1 and AUTHOR_NOTE.search(text):
                b["lost"] = True
            else:
                new(b, "footnote")
            continue
        if role == "caption":
            if free and touching and items[-1]["kind"] == "caption" and not CAPTION_START.match(text) \
                    and not sorting.SUBCAPTION.match(text):
                append_text(items[-1], b)
            elif sorting.SUBCAPTION.match(text) and len(text.split()) < 6 and not b.get("decided"):
                b["lost"] = True
            else:
                new(b, "caption")
            continue

        m = ABSTRACT_START.match(text)
        if m and b["page"] <= 2:
            section = "Abstract"
            text = text[m.end():].strip()
            if len(text.split()) >= 5:
                new(b, "text", text)
            continue
        if KEYWORDS_START.match(text) and b["page"] <= 2:
            new(b, "keywords")
            continue

        # A caption that wraps onto a second block ("…delivering materials to the" / "construction project.").
        if free and touching and items[-1]["kind"] == "caption" and text[:1].islower() \
                and abs(prev_block["main_size"] - b["main_size"]) < 0.3 and not items[-1]["text"].endswith(TERMINAL):
            b["role"] = "caption"
            append_text(items[-1], b)
            continue

        # Join paragraphs split over a column or page break (captions, tables and footnotes may sit in between).
        if free and b.get("keep") and touching and items[-1]["kind"] == "text" and prev_block.get("keep"):
            append_text(items[-1], b)
            continue
        label = sorting.number_share(text) > 0.6 and not touching  # numbers along an axis, not a sentence
        if free and not label and b["main_size"] > body_size - sorting.SMALLER:
            prev = next((it for it in reversed(items) if it["kind"] in ("text", "keywords")), None)
            equation = prev and text[:1].isupper() and re.search(r"\(\d+[a-z]?\)$", prev["text"])  # "... = 0 (12)"
            unfinished = prev and not equation and (not prev["text"].endswith(TERMINAL) or ABBREV_END.search(prev["text"]))
            continues = (text[:1].islower() or text[:1] in "([" or prev and prev["text"].endswith("-")
                         # a capital after an unfinished sentence (e.g. "(Dubois and" / "Gadde, 2002)"),
                         # unless prev is short, which suggests an undetected subheading
                         or (prev and len(prev["text"].split()) >= 10 and not prev["text"].endswith(":")))
            if prev and prev["kind"] == "text" and prev["section"] == section and unfinished and continues:
                append_text(prev, b)
                continue

        n_words = len(text.split())
        small = b["main_size"] <= body_size - sorting.SMALLER
        if not b.get("decided") and not b.get("keep") and (n_words < 6 or (small and n_words < 30)):
            b["lost"] = True  # figure/table fragments, affiliations
            continue
        new(b, "text")
    return items, references


def extract(pdf_path: Path, paper_id: str, decisions: dict | None = None) -> tuple[dict, str]:
    """(extraction, review sheet for the agent or "" when the rules had no doubts)."""
    with pymupdf.open(pdf_path) as doc:
        return extract_document(doc, pdf_path, paper_id, decisions)


def extract_document(doc, pdf_path: Path, paper_id: str, decisions: dict | None) -> tuple[dict, str]:
    all_sizes = font_sizes(doc)
    body_size = all_sizes.most_common(1)[0][0] if all_sizes else 10
    blocks = load_blocks(doc, body_size)

    # Running headers/footers: short blocks near page edges whose text (digits ignored) repeats.
    def norm(t):
        return re.sub(r"\d+", "#", t.lower())[:80]

    def at_edge(b):
        return (b["y1"] < 0.09 or b["y0"] > 0.91) and len(b["text"].split()) < 30
    repeated = {k for k, c in Counter(norm(b["text"]) for b in blocks if at_edge(b)).items() if c >= 3}
    sorting.classify(blocks, {n: sorting.ruled_lines(page) for n, page in enumerate(doc, start=1)}, body_size,
                     lambda b: is_heading(b, body_size), lambda b: at_edge(b) and norm(b["text"]) in repeated)

    front = [b for b in blocks if b["page"] == 1 and not sorting.STAMP.match(b["text"])]
    title_size = max((b["size"] for b in front), default=0)
    guessed_title = next((b["text"] for b in front if b["size"] == title_size and len(b["text"].split()) > 2), "")

    # Raw page-1 text before the abstract, so the labeler can read title/authors/venue.
    front_matter = clean(" ".join(b["text"] for b in blocks if b["page"] == 1)[:1500])
    # The paper's own DOI is normally printed on page 1; later pages mostly hold reference DOIs.
    doi_re = r"10\.\d{4,9}/[^\s\"<>,;]+"
    dois = re.findall(doi_re, doc[0].get_text()) or re.findall(doi_re, " ".join(pg.get_text() for pg in doc))
    doi = Counter(d.rstrip(".)") for d in dois).most_common(1)[0][0] if dois else ""

    if decisions:
        sorting.apply_decisions(blocks, decisions)
    items, references = build_items(blocks, body_size)
    doubt = sorting.pages_in_doubt([b for b in blocks if not b.get("refs")], TERMINAL)

    paragraphs = [{"id": f"p{i:03d}", **it} for i, it in enumerate(items, start=1)]
    meta = doc.metadata or {}
    return {
        "paper_id": paper_id,
        "source_pdf": str(pdf_path.relative_to(ROOT)) if pdf_path.is_relative_to(ROOT) else str(pdf_path),
        "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "num_pages": doc.page_count,
        "pdf_metadata": {"title": meta.get("title", ""), "author": meta.get("author", "")},
        "guessed_title": guessed_title,
        "doi": doi,
        "front_matter": front_matter,
        "body_font_size": body_size,
        "bookmarks": read_bookmarks(doc),
        "pages_in_doubt": {str(p): r for p, r in sorted(doubt.items())},
        "blocks_sorted_by_agent": sum(bool(b.get("decided")) for b in blocks),
        "paragraphs": paragraphs,
        "references_raw": split_references(" ".join(references)),
    }, sorting.review_sheet(paper_id, blocks, doubt) if doubt else ""


def read_bookmarks(doc) -> list:
    """The PDF's outline as [level, title, page]; scripts/sections.py uses it to tell real headings from bold
    table text."""
    return [[lvl, clean(title), page] for lvl, title, page, *_ in doc.get_toc() if clean(title)]


def update_bookmarks(ids: list[str]):
    """Add the bookmarks to existing extractions without re-splitting, so paragraph ids cannot change."""
    paths = [OUT_DIR / f"{i}.json" for i in ids] if ids else sorted(OUT_DIR.glob("*.json"))
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        pdf = ROOT / data["source_pdf"] if not Path(data["source_pdf"]).is_absolute() else Path(data["source_pdf"])
        if not pdf.exists():
            print(f"skip   {data['paper_id']}: {pdf} not found")
            continue
        data["bookmarks"] = read_bookmarks(pymupdf.open(pdf))
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"ok     {data['paper_id']}: {len(data['bookmarks'])} bookmarks")


def write_outputs(data: dict):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pid = data["paper_id"]
    (OUT_DIR / f"{pid}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# {pid}", f"# source: {data['source_pdf']}",
             f"# guessed title: {data['guessed_title']}", f"# doi (from pdf): {data['doi']}",
             f"# page-1 front matter (raw, for metadata only): {data['front_matter']}",
             f"# paragraphs: {len(data['paragraphs'])} (reference list: {len(data['references_raw'])} raw blocks, not shown)", ""]
    for p in data["paragraphs"]:
        tag = f" | {p['kind']}" if p["kind"] != "text" else ""
        lines.append(f"[{p['id']} | p.{p['page']} | {p['section']}{tag}]")
        lines.append(p["text"])
        lines.append("")
    (OUT_DIR / f"{pid}.txt").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="*", help="path to a PDF (with --bookmarks: paper ids)")
    ap.add_argument("--id", help="paper id (default: slug of the file name)")
    ap.add_argument("--all", action="store_true", help="extract every PDF in papers/ that has no extraction yet")
    ap.add_argument("--force", action="store_true", help="overwrite an existing extraction")
    ap.add_argument("--replace-labeled", action="store_true",
                    help="with --force: also when this changes paragraphs that are already labeled")
    ap.add_argument("--bookmarks", action="store_true", help="only add the PDF bookmarks to existing extractions")
    args = ap.parse_args()

    if args.bookmarks:
        update_bookmarks(args.pdf)
        return
    if len(args.pdf) > 1:
        ap.error("give one PDF path (or --all)")

    if args.all:
        targets = [(p, slugify(p.stem)) for p in sorted(PAPERS_DIR.glob("*.pdf"))]
    elif args.pdf:
        p = Path(args.pdf[0]).resolve()
        targets = [(p, args.id or slugify(p.stem))]
    else:
        ap.error("give a PDF path or --all")

    for pdf, pid in targets:
        out = OUT_DIR / f"{pid}.json"
        sheet_path, decisions_path = REVIEW_DIR / f"{pid}.txt", REVIEW_DIR / f"{pid}.json"
        if out.exists() and not args.force:
            print(f"skip   {pid} (already extracted; use --force to redo)")
            continue
        try:
            data, sheet = extract(pdf, pid, sorting.load_decisions(decisions_path))
        except ValueError as e:
            sys.exit(f"error  {pid}: {decisions_path.relative_to(ROOT)}: {e}")
        if (LABELS_DIR / f"{pid}.json").exists() and out.exists() and not args.replace_labeled:
            old = json.loads(out.read_text(encoding="utf-8"))["paragraphs"]
            if [(p["id"], p["text"]) for p in old] != [(p["id"], p["text"]) for p in data["paragraphs"]]:
                print(f"keep   {pid}: already labeled, and a new extraction would change its paragraphs, so labels, "
                      "findings and notes would point to the wrong text. Use --replace-labeled only to label it again.")
                continue
        write_outputs(data)
        if sheet:
            REVIEW_DIR.mkdir(parents=True, exist_ok=True)
            sheet_path.write_text(sheet, encoding="utf-8")
        elif sheet_path.exists():
            sheet_path.unlink()
        kinds = Counter(p["kind"] for p in data["paragraphs"])
        sections = list(dict.fromkeys(p["section"] for p in data["paragraphs"]))
        print(f"ok     {pid}: {len(data['paragraphs'])} paragraphs {dict(kinds)} from {data['num_pages']} pages")
        print(f"       sections: {sections}")
        print(f"       review:   data/extracted/{pid}.txt")
        if sheet:
            print(f"       in doubt: {len(data['pages_in_doubt'])} pages, sort their blocks: data/block_review/{pid}.txt")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
