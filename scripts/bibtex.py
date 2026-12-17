"""BibTeX and RIS references for the papers in the collection.

The citation key is the paper id (e.g. greif-2020-digital-twins): it is unique, never changes and is the same id the
app uses in [paper_id:p012] references. Title, authors and year come from the labels file (checked against the PDF by
the labeler), the journal, volume, issue and pages from OpenAlex (`enrich_openalex.py`, `--biblio` for papers looked up
before these fields were stored). build_db.py puts both formats in app/data.js for the app's BibTeX buttons.

Usage:
  python scripts/bibtex.py                     # BibTeX of every paper
  python scripts/bibtex.py greif-2020-...      # specific papers
  python scripts/bibtex.py --ris               # RIS (Zotero, EndNote, Mendeley)
  python scripts/bibtex.py --out refs.bib      # write to a file
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LATEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
         "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex(s) -> str:
    return "".join(LATEX.get(c, c) for c in str(s))


def tex_title(title: str) -> str:
    """Escape a title and put braces around words with inner capitals or digits (BIM, CO2, UGV-UAV), which BibTeX
    styles would otherwise change to lower case."""
    return " ".join("{" + tex(w) + "}" if re.search(r"\w[A-Z]|[A-Z]\d", w) else tex(w) for w in title.split())


def last_first(name: str) -> str:
    """'Toni Greif' -> 'Greif, Toni'; names that already have a comma stay as they are."""
    parts = name.split()
    return name if "," in name or len(parts) < 2 else f"{parts[-1]}, {' '.join(parts[:-1])}"


def record(pid: str, ext: dict, lab: dict | None, oa: dict | None) -> dict:
    """Bibliographic data of one paper, in one neutral form for both formats."""
    meta, work = (lab or {}).get("metadata", {}), (oa or {}).get("work", {})
    src = (oa or {}).get("sources", {}).get(work.get("source", ""), {})
    wtype, stype = work.get("type", ""), src.get("type", "")
    venue = work.get("venue") or meta.get("venue", "")
    if wtype == "book-chapter":
        kind = "chapter"
    elif wtype == "conference-paper" or stype == "conference":
        kind = "conference"
    elif venue and stype != "repository":
        kind = "journal"
    else:
        kind = "misc"
    bib = work.get("biblio") or {}
    authors = meta.get("authors") or work.get("authors") or []
    rec = {
        "key": pid, "kind": kind, "title": meta.get("title") or work.get("title") or ext.get("guessed_title") or "",
        "authors": [last_first(a) for a in authors],
        # OpenAlex data keeps the first six authors only; say so when the labels file has no list of its own
        "more_authors": not meta.get("authors") and (work.get("n_authors") or 0) > len(authors),
        "year": meta.get("year") or work.get("year"), "venue": venue,
        "volume": bib.get("volume") or "", "issue": bib.get("issue") or "",
        "first": bib.get("first_page") or "", "last": bib.get("last_page") or "",
        "doi": re.sub(r"^https?://(dx\.)?doi\.org/", "", meta.get("doi") or work.get("doi") or ext.get("doi") or ""),
    }
    rec["missing"] = [n for n, v in (("authors", rec["authors"]), ("year", rec["year"]), ("journal", venue)) if not v]
    return rec


def to_bibtex(r: dict) -> str:
    kind, where = {"journal": ("article", "journal"), "conference": ("inproceedings", "booktitle"),
                   "chapter": ("incollection", "booktitle"), "misc": ("misc", "howpublished")}[r["kind"]]
    pages = f"{r['first']}--{r['last']}" if r["last"] and r["last"] != r["first"] else r["first"]
    fields = [("title", tex_title(r["title"])),
              ("author", " and ".join([tex(a) for a in r["authors"]] + (["others"] if r["more_authors"] else []))),
              (where, tex(r["venue"])), ("year", r["year"]), ("volume", tex(r["volume"])), ("number", tex(r["issue"])),
              ("pages", tex(pages)), ("doi", r["doi"])]
    body = ",\n".join(f"  {k:<9} = {{{v}}}" for k, v in fields if v)
    return f"@{kind}{{{r['key']},\n{body}\n}}"


def to_ris(r: dict) -> str:
    kind = {"journal": "JOUR", "conference": "CONF", "chapter": "CHAP", "misc": "GEN"}[r["kind"]]
    tags = [("TY", kind), ("ID", r["key"]), ("TI", r["title"]), *(("AU", a) for a in r["authors"]),
            ("T2", r["venue"]), ("PY", r["year"]), ("VL", r["volume"]), ("IS", r["issue"]),
            ("SP", r["first"]), ("EP", r["last"]), ("DO", r["doi"])]
    return "\n".join([f"{k}  - {v}" for k, v in tags if v] + ["ER  - "])


def load(pid: str) -> dict:
    def get(folder):
        path = DATA / folder / f"{pid}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    ext = get("extracted")
    if ext is None:
        sys.exit(f"unknown paper id: {pid}")
    return record(pid, ext, get("labels"), get("openalex"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("papers", nargs="*", help="paper ids (default: all)")
    ap.add_argument("--ris", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    recs = [load(p) for p in args.papers or sorted(p.stem for p in (DATA / "extracted").glob("*.json"))]
    text = "\n\n".join((to_ris if args.ris else to_bibtex)(r) for r in recs) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {len(recs)} references to {args.out}")
    else:
        print(text)
    for r in recs:
        if r["missing"]:
            print(f"note: {r['key']} has no {', '.join(r['missing'])} yet", file=sys.stderr)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
