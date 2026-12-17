"""Paper outline: the numbered section each paragraph sits in, and the type of that section.

An outline is a list of sections, each starting at a paragraph:
  {"number": "3.2.1", "title": "Material flows", "type": "results", "starts_at": "p041"}
A paragraph belongs to the last section that starts at or before it; paragraphs before the first section
(title, authors) have none. Several sections may start at the same paragraph (a heading directly followed by
a subheading); the last one listed is the most specific. Types are the `section_types` ids in taxonomy.yaml.

Sources, best first:
  1. `sections` in data/labels/<id>.json, written by the paper-labeler (checked numbers, titles and types)
  2. an automatic outline from the headings the extractor detected, filtered by the PDF's bookmarks
     (`bookmarks` in data/extracted/<id>.json) when there are any, and typed by keyword rules

Usage:
  python scripts/sections.py <paper_id>   # compact view for the labeler: PDF bookmarks, the automatic outline,
                                          # and every paragraph with its detected heading and first words
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Used when a project's taxonomy.yaml has no section_types block yet.
DEFAULT_TYPES = ["abstract", "introduction", "literature", "method", "case", "results", "discussion",
                 "conclusion", "appendix", "other"]

NUMBER = re.compile(r"^\s*(?:(\d{1,2}(?:\.\d{1,2})*)\.?|([IVX]{1,5})\.|([A-Z](?:\.\d{1,2})+)\.?)\s+(?=\S)")
APPENDIX = re.compile(r"^\s*appendix\s+([A-Z0-9]{1,2})\b[.:\s–—-]*", re.I)
# First match wins, so "Conclusions and future work" is a conclusion and "Results and discussion" results.
TYPE_RULES = [
    ("abstract", r"^(abstract|highlights|keywords)\b"),
    ("appendix", r"^(appendix|appendices|supplementary)"),
    ("conclusion", r"conclu|closing remarks"),
    ("introduction", r"introduction"),
    ("literature", r"literature|related (work|research|stud)|previous (work|research|stud)|prior (work|research)"
                   r"|state of the art|state-of-the-art|background|theoretical (background|foundation|framework)|review of"),
    ("case", r"case (study|description|project|company)|description of the (case|company|project)"),
    ("method", r"method|research design|approach|framework|modell?ing|formulation|problem (definition|description|"
               r"statement)|data collection|algorithm|proposed|notation|model\b"),
    ("results", r"result|finding|analys|experiment|numerical|computational|evaluation|validation|application"
                r"|example|performance|comparison"),
    ("discussion", r"discussion|implication|limitation|future (research|work|direction)|outlook"),
]


def section_types(tax: dict) -> list[str]:
    return [t["id"] for t in tax.get("section_types", [])] or DEFAULT_TYPES


def split_heading(text: str) -> tuple[str, str]:
    """'4.3.2. BIM-enabled logistic planning' -> ('4.3.2', 'BIM-enabled logistic planning')."""
    text = re.sub(r"\s+", " ", text).strip()
    m = APPENDIX.match(text)
    if m:
        return m.group(1).upper(), text[m.end():].strip(" :.") or "Appendix " + m.group(1).upper()
    m = NUMBER.match(text)
    if m:
        return next(g for g in m.groups() if g), text[m.end():].strip().rstrip(":").strip()
    return "", text.rstrip(":").strip()


def guess_type(title: str) -> str:
    low = title.lower()
    return next((t for t, rx in TYPE_RULES if re.search(rx, low)), "")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def _looks_like_heading(title: str) -> bool:
    letters = len(re.findall(r"[A-Za-z]", title))
    return (title[:1].isupper() and letters >= 4 and letters / max(1, len(title.replace(" ", ""))) > 0.7
            and len(title.split()) <= 15)


def auto_outline(ext: dict) -> list[dict]:
    """Outline from the extractor's detected headings. With PDF bookmarks, only headings that match a bookmark
    count (this drops bold table headers taken for headings); without, the heading must look like one."""
    levels = [lvl for lvl, _, _ in ext.get("bookmarks") or []]
    bookmarks = [split_heading(t) for _, t, _ in ext.get("bookmarks") or []]
    use_bm = len(bookmarks) >= 3  # a lone title bookmark says nothing about the sections
    bm_norm = [_norm(t) for _, t in bookmarks]
    bm_titles = {n: t for n, t in bookmarks if n}

    def bm_match(title):
        key = _norm(title)
        if len(key) < 3:
            return None
        for k, b in enumerate(bm_norm):
            if key == b or (len(key) >= 12 and len(b) >= 12 and (key.startswith(b) or b.startswith(key))):
                return k
        return None

    sections, last_raw = [], None
    for p in ext["paragraphs"]:
        raw = p["section"]
        if raw == last_raw:
            continue
        last_raw = raw
        if raw == "Front matter":
            continue
        if raw == "Abstract":
            sections.append({"number": "", "title": "Abstract", "type": "abstract", "starts_at": p["id"]})
            continue
        number, title = split_heading(raw)
        parent_title = ""
        if use_bm:
            k = bm_match(title)
            if k is None:
                continue
            number = number or bookmarks[k][0]
            # The enclosing bookmark ("Literature review" above "BIM functionalities for ..."), not the paper title.
            parent = next((j for j in range(k - 1, -1, -1) if levels[j] < levels[k]), None)
            if parent is not None and levels[parent] > min(levels):
                parent_title = bookmarks[parent][1]
        elif not _looks_like_heading(title):
            continue
        if sections and (sections[-1]["number"], sections[-1]["title"]) == (number, title):
            continue
        top = re.split(r"\.", number)[0] if number else ""
        same_top = next((s for s in reversed(sections) if s["type"] and top and "." in number
                         and s["number"].split(".")[0] == top), None)
        typ = ((same_top["type"] if same_top else "") or guess_type(parent_title)
               or (guess_type(bm_titles[top]) if "." in number and top in bm_titles else "") or guess_type(title))
        if not typ and not number and sections:
            typ = sections[-1]["type"]  # unnumbered subheading ("Crossover") under the previous section
        sections.append({"number": number, "title": title, "type": typ or "other", "starts_at": p["id"]})
    return sections


def outline(ext: dict, lab: dict | None) -> tuple[list[dict], str]:
    """The paper's outline and where it came from ('labels' or 'auto')."""
    if lab and lab.get("sections"):
        return lab["sections"], "labels"
    return auto_outline(ext), "auto"


def assign(ext: dict, sections: list[dict]) -> list[dict | None]:
    """For each extracted paragraph (in order), the section it belongs to, or None before the first one."""
    pos = {p["id"]: i for i, p in enumerate(ext["paragraphs"])}
    starts = sorted((pos[s["starts_at"]], k, s) for k, s in enumerate(sections) if s.get("starts_at") in pos)
    out, j, cur = [], 0, None
    for i in range(len(ext["paragraphs"])):
        while j < len(starts) and starts[j][0] <= i:
            cur = starts[j][2]
            j += 1
        out.append(cur)
    return out


def validate(sections, para_ids: list[str], types: list[str]) -> list[str]:
    """Errors in a labels file's `sections`."""
    if not isinstance(sections, list):
        return ["sections: expected a list"]
    errors, pos, last = [], {pid: i for i, pid in enumerate(para_ids)}, -1
    for k, s in enumerate(sections):
        where = f"sections[{k}] ({s.get('number', '')} {s.get('title', '')})".strip() if isinstance(s, dict) else f"sections[{k}]"
        if not isinstance(s, dict):
            errors.append(f"{where}: expected an object")
            continue
        if not isinstance(s.get("number", ""), str) or not isinstance(s.get("title"), str) or not s.get("title"):
            errors.append(f"{where}: needs a string 'number' (may be empty) and a non-empty 'title'")
        if s.get("type") not in types:
            errors.append(f"{where}: type '{s.get('type')}' not in section_types {types}")
        if s.get("starts_at") not in pos:
            errors.append(f"{where}: starts_at '{s.get('starts_at')}' is not a paragraph id")
        elif pos[s["starts_at"]] < last:
            errors.append(f"{where}: starts_at {s['starts_at']} comes before the previous section's start")
        else:
            last = pos[s["starts_at"]]
    return errors


def show(pid: str):
    ext = json.loads((DATA / "extracted" / f"{pid}.json").read_text(encoding="utf-8"))
    lab_path = DATA / "labels" / f"{pid}.json"
    lab = json.loads(lab_path.read_text(encoding="utf-8")) if lab_path.exists() else None
    bm = ext.get("bookmarks")
    print(f"# {pid}")
    if bm is None:
        print("PDF bookmarks: not read yet (python scripts/extract_paragraphs.py --bookmarks)")
    else:
        print(f"PDF bookmarks ({len(bm)}):" if bm else "PDF bookmarks: none")
        for lvl, title, page in bm:
            print(f"  {'  ' * (lvl - 1)}{title}  (p.{page})")
    secs, src = outline(ext, lab)
    print(f"\nCurrent outline ({'from the labels file' if src == 'labels' else 'automatic guess'}):")
    for s in secs:
        print(f"  {s['starts_at']}  {s['number'] or '-':8s} {s['type']:12s} {s['title']}")
    noise = set((lab or {}).get("noise", []))
    print("\nParagraphs (== heading the extractor detected ==; * = noise):")
    last = None
    for p in ext["paragraphs"]:
        if p["section"] != last:
            print(f"== {p['section']} ==")
            last = p["section"]
        words = " ".join(p["text"].split()[:12])
        kind = f" [{p['kind']}]" if p["kind"] != "text" else ""
        print(f"  {p['id']}{'*' if p['id'] in noise else ' '} p.{p['page']}{kind} {words}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    show(sys.argv[1])
