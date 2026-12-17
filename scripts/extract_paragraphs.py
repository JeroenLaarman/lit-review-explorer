"""Split a PDF into numbered paragraphs.

Writes two files per paper:
  data/extracted/<paper_id>.json  -- machine-readable, used by build_db.py
  data/extracted/<paper_id>.txt   -- compact view the labeling agent reads

Usage:
  python scripts/extract_paragraphs.py papers/some_paper.pdf [--id custom-id] [--force]
  python scripts/extract_paragraphs.py --all            # every PDF in papers/ not yet extracted
  python scripts/extract_paragraphs.py --bookmarks [ids] # only (re)read the PDF bookmarks into existing
                                                         # extractions; paragraphs are left untouched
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

ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = ROOT / "papers"
OUT_DIR = ROOT / "data" / "extracted"

REFERENCES_HEADING = re.compile(
    r"^\s*(\d+\.?\s*)?(references|bibliography|literature cited|reference list|works cited)\s*$", re.I)
SKIP_HEADING = re.compile(
    r"^\s*(\d+\.?\s*)?(acknowledge?ments?|funding|declaration of competing interest|"
    r"conflicts? of interest|credit author(ship)? (contribution )?statement|author contributions|"
    r"data availability( statement)?|declaration of generative ai.*)\s*$", re.I)
ABSTRACT_START = re.compile(r"^\s*(a\s?b\s?s\s?t\s?r\s?a\s?c\s?t)\b[\s.:—-]*", re.I)
KEYWORDS_START = re.compile(r"^\s*(k\s?e\s?y\s?w\s?o\s?r\s?d\s?s|index terms)\b", re.I)
# "Figure 5 – The…", "Fig. 2. Integrated…", "Table 1 Business…" but not body text like "Figure 5) is sent"
# or "Table 2 also displays".
CAPTION_START = re.compile(r"^\s*(?i:fig\.?|figure|table|tab\.)\s*[A-Z]?\d+(\s*[.:–—-]|\s+[A-Z]|\s*$)")
BOILERPLATE = re.compile(r"all rights reserved|journal home ?page|www\.\S+/locate/|contents lists available at|"
                         r"^(available online|received|accepted|article history)\b", re.I)
SUBSECTION_HEADING = re.compile(r"^\s*\d+(\.\d+)+\.?\s+[A-Z]")
NUMBERED_HEADING = re.compile(r"^\s*(\d+(\.\d+)*\.?|[IVX]+\.|[A-Z]\.)\s+\S")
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


def read_blocks(doc):
    """Yield text blocks (split into indented paragraphs) with font statistics, in content-stream order."""
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES & ~pymupdf.TEXT_PRESERVE_IMAGES
    for pno, page in enumerate(doc, start=1):
        height = page.rect.height
        for b in page.get_text("dict", flags=flags)["blocks"]:
            if b.get("type") != 0:
                continue
            for chunk in (c for part in split_headings(visual_rows(b)) for c in split_indented(part)):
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
                yield {
                    "page": pno,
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


def extract(pdf_path: Path, paper_id: str) -> dict:
    doc = pymupdf.open(pdf_path)
    blocks = []
    for b in read_blocks(doc):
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
            blocks[-1] = b
        else:
            blocks.append(b)

    all_sizes = Counter(s for b in blocks for s in b["sizes"])
    body_size = all_sizes.most_common(1)[0][0] if all_sizes else 10

    # Running headers/footers: short blocks near page edges whose text (digits ignored) repeats.
    def norm(t):
        return re.sub(r"\d+", "#", t.lower())[:80]
    edge = [b for b in blocks if (b["y1"] < 0.09 or b["y0"] > 0.91) and len(b["text"].split()) < 30]
    repeated = {k for k, c in Counter(norm(b["text"]) for b in edge).items() if c >= 3}

    title_size = max((b["size"] for b in blocks if b["page"] == 1), default=0)
    guessed_title = next((b["text"] for b in blocks
                          if b["page"] == 1 and b["size"] == title_size and len(b["text"].split()) > 2), "")

    # Raw page-1 text before the abstract, so the labeler can read title/authors/venue.
    front_matter = clean(" ".join(b["text"] for b in blocks if b["page"] == 1)[:1500])
    # The paper's own DOI is normally printed on page 1; later pages mostly hold reference DOIs.
    doi_re = r"10\.\d{4,9}/[^\s\"<>,;]+"
    dois = re.findall(doi_re, doc[0].get_text()) or re.findall(doi_re, " ".join(pg.get_text() for pg in doc))
    doi = Counter(d.rstrip(".)") for d in dois).most_common(1)[0][0] if dois else ""

    items = []  # dicts: page, section, kind, text
    references = []  # raw text blocks of the reference list (fallback when OpenAlex lacks the paper)
    section = "Front matter"
    skipping = in_refs = False
    # Only the last "References" heading starts the reference list: an earlier one is usually a table column header.
    refs_at = max((i for i, b in enumerate(blocks) if is_heading(b, body_size) and not CAPTION_START.match(b["text"])
                   and REFERENCES_HEADING.match(b["text"])), default=-1)
    for i, b in enumerate(blocks):
        text = b["text"]
        if in_refs:
            if is_heading(b, body_size) and re.match(r"\s*appendix", text, re.I):
                in_refs, section = False, text
            elif not (re.fullmatch(r"[\d\s\-–/|]+", text) or len(text.split()) < 3):
                references.append(text)
            continue
        edge_block = (b["y1"] < 0.09 or b["y0"] > 0.91) and len(text.split()) < 30
        if re.fullmatch(r"[\d\s\-–/|]+", text) or (edge_block and norm(text) in repeated):
            continue

        if BOILERPLATE.search(text) and len(text.split()) < 25:
            continue
        if items and items[-1]["kind"] == "keywords" and b["page"] == 1 and len(text.split()) <= 5 \
                and not ABSTRACT_START.match(text):
            items[-1]["text"] += " " + text
            continue

        if is_heading(b, body_size) and not CAPTION_START.match(text):
            if REFERENCES_HEADING.match(text):
                in_refs = i == refs_at
                continue
            if ABSTRACT_START.fullmatch(text):
                section = "Abstract"
                continue
            if re.fullmatch(r"a\s?r\s?t\s?i\s?c\s?l\s?e\s+i\s?n\s?f\s?o", text, re.I):
                continue  # Elsevier "article info" box stays in front matter
            skipping = bool(SKIP_HEADING.match(text))
            if not (b["page"] == 1 and (b["size"] == title_size or section == "Front matter")):
                section = text  # page-1 bold lines (title, authors) stay in front matter
            continue
        if skipping:
            continue

        kind = "text"
        m = ABSTRACT_START.match(text)
        if m and b["page"] <= 2:
            section = "Abstract"
            text = text[m.end():].strip()
            if len(text.split()) < 5:
                continue
        elif KEYWORDS_START.match(text) and b["page"] <= 2:
            kind = "keywords"
        elif CAPTION_START.match(text) and (b["size"] < body_size - 0.4 or len(text.split()) <= 30):
            kind = "caption"  # body text may also start with "Table 1 summarizes..."

        # A caption that wraps onto a second block ("…delivering materials to the" / "construction project.").
        if kind == "text" and items and items[-1]["kind"] == "caption" and text[:1].islower() \
                and not items[-1]["text"].endswith(TERMINAL):
            items[-1]["text"] += " " + text
            continue

        # Merge paragraphs split over a column or page break (captions may sit in between).
        if kind == "text" and b["size"] >= body_size - 1.2:
            prev = next((it for it in reversed(items) if it["kind"] != "caption"), None)
            unfinished = prev and (not prev["text"].endswith(TERMINAL) or ABBREV_END.search(prev["text"]))
            continues = (text[:1].islower() or text[:1] in "([" or prev and prev["text"].endswith("-")
                         # a capital after an unfinished sentence (e.g. "(Dubois and" / "Gadde, 2002)"),
                         # unless prev is short, which suggests an undetected subheading
                         or (prev and len(prev["text"].split()) >= 10 and not prev["text"].endswith(":")))
            if prev and prev["kind"] == "text" and prev["section"] == section and unfinished and continues:
                sep = "" if prev["text"].endswith("-") and text[:1].islower() else " "
                prev["text"] = (prev["text"][:-1] if not sep else prev["text"]) + sep + text
                continue

        n_words = len(text.split())
        small = b["size"] < body_size - 1.2
        if kind == "text" and (n_words < 6 or (small and n_words < 30)):
            continue  # figure/table fragments, affiliations, footnotes

        items.append({"page": b["page"], "section": section, "kind": kind, "text": text})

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
        "paragraphs": paragraphs,
        "references_raw": split_references(" ".join(references)),
    }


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
        if out.exists() and not args.force:
            print(f"skip   {pid} (already extracted; use --force to redo)")
            continue
        data = extract(pdf, pid)
        write_outputs(data)
        kinds = Counter(p["kind"] for p in data["paragraphs"])
        sections = list(dict.fromkeys(p["section"] for p in data["paragraphs"]))
        print(f"ok     {pid}: {len(data['paragraphs'])} paragraphs {dict(kinds)} from {data['num_pages']} pages")
        print(f"       sections: {sections}")
        print(f"       review:   data/extracted/{pid}.txt")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
