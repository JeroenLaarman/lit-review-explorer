"""Look up papers and their references in OpenAlex (free, open scholarly database).

For each paper this stores data/openalex/<paper_id>.json with:
  - the paper itself: OpenAlex id, citation count, FWCI, citation percentile, journal
  - every referenced work: title, year, authors, DOI, venue, citation count
  - journal indicators per venue: 2-year mean citedness (an impact-factor-like measure), h-index

Usage:
  python scripts/enrich_openalex.py                  # all papers without OpenAlex data yet
  python scripts/enrich_openalex.py greif-2020-...   # specific papers
  python scripts/enrich_openalex.py --refresh        # re-fetch everything (citation counts change)
  python scripts/enrich_openalex.py --biblio         # only add volume, issue and pages to papers looked up before 1.14.0
"""
import argparse
import json
import re
import sys
import time
import urllib.error
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from openalex_client import BudgetExhausted, get as oa_get

ROOT = Path(__file__).resolve().parent.parent
EXTRACTED = ROOT / "data" / "extracted"
LABELS = ROOT / "data" / "labels"
OUT = ROOT / "data" / "openalex"
WORK_FIELDS = "id,doi,title,publication_year,authorships,cited_by_count,fwci,citation_normalized_percentile,primary_location,type"


REFRESH = False  # set by --refresh: bypass the response cache (citation counts change over time)


def get(path: str, **params) -> dict:
    return oa_get(path, refresh=REFRESH, **params)


def short_id(url: str) -> str:
    return url.rsplit("/", 1)[-1] if url else ""


def slim_work(w: dict) -> dict:
    src = ((w.get("primary_location") or {}).get("source") or {})
    pct = w.get("citation_normalized_percentile") or {}
    return {
        "openalex": short_id(w.get("id", "")),
        "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
        "title": w.get("title") or "",
        "year": w.get("publication_year"),
        "authors": [a["author"]["display_name"] for a in (w.get("authorships") or [])[:6] if a.get("author")],
        "n_authors": len(w.get("authorships") or []),
        "cited_by": w.get("cited_by_count"),
        "fwci": w.get("fwci"),
        "percentile": pct.get("value"),
        "venue": src.get("display_name", ""),
        "source": short_id(src.get("id", "")),
        "type": w.get("type", ""),
    }


def biblio(w: dict) -> dict:
    """Volume, issue and pages, for the BibTeX/RIS export (scripts/bibtex.py)."""
    b = w.get("biblio") or {}
    return {k: b.get(k) or "" for k in ("volume", "issue", "first_page", "last_page")}


def add_biblio(ids: list[str]):
    """Add `biblio` to existing files without touching their citation counts or fetch date."""
    for pid in ids:
        out = OUT / f"{pid}.json"
        data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        if not data or "biblio" in data["work"]:
            continue
        w = find_paper(pid)
        if short_id(w.get("id", "")) != data["work"]["openalex"]:
            print(f"  {pid}: OpenAlex now gives another work; skipped (use --refresh)")
            continue
        data["work"]["biblio"] = biblio(w)
        out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"ok     {pid}: {data['work']['biblio']}")


def find_paper(pid: str) -> dict:
    """Find the paper in OpenAlex by DOI, falling back to a title search."""
    ext = json.loads((EXTRACTED / f"{pid}.json").read_text(encoding="utf-8"))
    lab_path = LABELS / f"{pid}.json"
    meta = json.loads(lab_path.read_text(encoding="utf-8")).get("metadata", {}) if lab_path.exists() else {}
    doi = meta.get("doi") or ext.get("doi")
    if doi:
        w = get(f"works/doi:{doi}")
        if w:
            return w
    title = meta.get("title") or ext.get("guessed_title")
    if title:
        query = re.sub(r"[^\w\s-]", " ", title)  # OpenAlex search rejects some punctuation (e.g. "A*")
        res = get("works", search=query, per_page=5).get("results", [])
        for w in res:
            if SequenceMatcher(None, (w.get("title") or "").lower(), title.lower()).ratio() > 0.9:
                return w
    return {}


def fetch_batch(kind: str, ids: list[str], select: str) -> list[dict]:
    out = []
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        res = get(kind, filter="openalex:" + "|".join(chunk), per_page=50, select=select)
        out.extend(res.get("results", []))
        time.sleep(0.15)
    return out


def enrich(pid: str) -> dict | None:
    w = find_paper(pid)
    if not w:
        print(f"  {pid}: not found in OpenAlex (check the DOI/title in data/labels/{pid}.json)")
        return None
    work = {**slim_work(w), "biblio": biblio(w)}
    ref_ids = [short_id(r) for r in w.get("referenced_works", [])]
    refs = [slim_work(r) for r in fetch_batch("works", ref_ids, WORK_FIELDS)]

    source_ids = sorted({x["source"] for x in [work, *refs] if x["source"]})
    sources = {}
    for s in fetch_batch("sources", source_ids, "id,display_name,summary_stats,type,host_organization_name,issn_l,issn"):
        stats = s.get("summary_stats") or {}
        sources[short_id(s["id"])] = {
            "name": s.get("display_name", ""),
            "type": s.get("type", ""),
            "publisher": s.get("host_organization_name") or "",
            "issn_l": s.get("issn_l") or "",
            "issn": s.get("issn") or [],
            "mean_citedness_2yr": round(stats.get("2yr_mean_citedness") or 0, 2),
            "h_index": stats.get("h_index"),
        }
    return {
        "paper_id": pid,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "work": work,
        "references": refs,
        "references_listed": len(ref_ids),
        "sources": sources,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("papers", nargs="*", help="paper ids (default: all extracted papers)")
    ap.add_argument("--refresh", action="store_true", help="re-fetch papers that already have data")
    ap.add_argument("--biblio", action="store_true", help="only add volume, issue and pages to existing data")
    args = ap.parse_args()
    global REFRESH
    REFRESH = args.refresh

    OUT.mkdir(parents=True, exist_ok=True)
    ids = args.papers or sorted(p.stem for p in EXTRACTED.glob("*.json"))
    if args.biblio:
        add_biblio(ids)
        return
    for pid in ids:
        out = OUT / f"{pid}.json"
        if out.exists() and not args.refresh and not args.papers:
            continue
        try:
            data = enrich(pid)
        except urllib.error.HTTPError as e:
            print(f"  {pid}: OpenAlex request failed ({e}); skipped")
            continue
        if data:
            out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            w = data["work"]
            print(f"ok     {pid}: cited by {w['cited_by']}, FWCI {w['fwci']}, "
                  f"{len(data['references'])}/{data['references_listed']} references resolved, {w['venue']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except BudgetExhausted as e:
        sys.exit(f"stopped: {e}")
