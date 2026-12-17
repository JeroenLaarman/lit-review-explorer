"""Citation structure of the collection: links between its papers, and the works around it (gap finder).

Shared by build_db.py (Graph tab, References & gaps tab), query.py (lineage, gaps) and discover.py (gaps).

Links between collection papers come from two sources:
- openalex: the paper's OpenAlex reference list (data/openalex/<id>.json), matched to the collection on OpenAlex
  id, DOI or title (so a preprint and its journal version count as the same paper);
- pdf: the raw reference list extracted from the PDF (references_raw in data/extracted/<id>.json), searched for the
  titles of the other papers. This fills in papers whose OpenAlex reference list is empty or incomplete, and can
  occasionally be wrong (a short title that is also the start of another title).

Works outside the collection: cited by collection papers (OpenAlex reference lists, "backward") and citing them
(data/candidates/citers.json from `discover.py citers`, "forward"), with their screening status in discover.py.

  python scripts/citations.py            # overview: links per source, papers without references, top gaps
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CAND = DATA / "candidates"
MIN_TITLE_WORDS = 4  # shorter titles (or title parts) are not searched for in raw reference lists


def load_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def norm_doi(d: str) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (d or "").strip().lower())


def words(text: str) -> str:
    """Lower-case ASCII words separated by single spaces; joins words split by a line-break hyphen."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\w)- +(\w)", r"\1\2", t)
    return " ".join(re.findall(r"[a-z0-9]+", t))


def title_keys(title: str) -> list[str]:
    """Normalised forms of a title to look for in a reference list: the whole title, and the part before a colon."""
    keys = [words(title)]
    if ":" in title:
        keys.append(words(title.split(":")[0]))
    return [k for k in dict.fromkeys(keys) if len(k.split()) >= MIN_TITLE_WORDS]


class Collection:
    """The papers in the collection, matchable on OpenAlex id, DOI or normalised title."""

    def __init__(self, papers: list[dict]):
        self.papers = {p["id"]: p for p in papers}
        self.by_oa = {p["openalex"]: p["id"] for p in papers if p.get("openalex")}
        self.by_doi = {norm_doi(p["doi"]): p["id"] for p in papers if p.get("doi")}
        self.by_title = {words(p["title"]): p["id"] for p in papers if len(words(p["title"]).split()) >= MIN_TITLE_WORDS}

    def match(self, openalex: str = "", doi: str = "", title: str = "") -> str:
        return (self.by_oa.get(openalex or "") or self.by_doi.get(norm_doi(doi)) or self.by_title.get(words(title)) or "")


def load_collection() -> tuple[Collection, dict, dict]:
    """(collection, OpenAlex record per paper, raw PDF reference list per paper) from the data folders."""
    papers, oa_by, raw_by = [], {}, {}
    for ext_path in sorted((DATA / "extracted").glob("*.json")):
        ext = load_json(ext_path)
        pid = ext["paper_id"]
        meta = (load_json(DATA / "labels" / f"{pid}.json", {}) or {}).get("metadata", {})
        oa = load_json(DATA / "openalex" / f"{pid}.json")
        work = (oa or {}).get("work", {})
        if oa:
            oa_by[pid] = oa
        raw_by[pid] = ext.get("references_raw") or []
        papers.append({"id": pid, "title": meta.get("title") or work.get("title") or ext.get("guessed_title") or pid,
                       "year": meta.get("year") or work.get("year"), "doi": meta.get("doi") or work.get("doi", ""),
                       "openalex": work.get("openalex", "")})
    return Collection(papers), oa_by, raw_by


def links(coll: Collection, oa_by: dict, raw_by: dict) -> tuple[list, dict]:
    """Citation links between collection papers: ([{"from": citing, "to": cited, "src": "openalex"|"pdf"|"both"}],
    {paper: where its references come from: "openalex", "pdf", "openalex+pdf" or ""})."""
    found = {}
    for pid, oa in oa_by.items():
        for r in oa.get("references", []):
            q = coll.match(r.get("openalex"), r.get("doi"), r.get("title"))
            if q and q != pid:
                found[(pid, q)] = {"openalex"}
    keys = {q: title_keys(p["title"]) for q, p in coll.papers.items()}
    for pid, raw in raw_by.items():
        if not raw:
            continue
        text = " " + words(" ".join(raw)) + " "
        year = coll.papers[pid].get("year") or 9999
        for q, ks in keys.items():
            qy = coll.papers[q].get("year") or 0
            if q != pid and qy <= year + 1 and any(f" {k} " in text for k in ks):
                found.setdefault((pid, q), set()).add("pdf")
    edges = [{"from": a, "to": b, "src": "both" if len(s) == 2 else next(iter(s))} for (a, b), s in sorted(found.items())]
    refs_src = {}
    for pid in coll.papers:
        srcs = [s for s, ok in (("openalex", bool((oa_by.get(pid) or {}).get("references"))), ("pdf", bool(raw_by.get(pid)))) if ok]
        refs_src[pid] = "+".join(srcs)
    return edges, refs_src


def screening_status() -> dict:
    """Where each OpenAlex work stands in discover.py: {id: {"status": ..., "score": 0-3 or None}}.
    status: "core" (in the core list), "relevant" (screened, score >= min_relevance), "rejected" (screened, lower),
    "pool" (harvested, not screened yet)."""
    pool = (load_json(CAND / "pool.json", {}) or {}).get("works", {})
    out = {k: {"status": "pool", "score": None} for k in pool}
    try:
        import yaml
        min_rel = yaml.safe_load((ROOT / "search.yaml").read_text(encoding="utf-8"))["ranking"]["min_relevance"]
    except Exception:
        min_rel = 2
    for p in sorted((CAND / "screening").glob("*.json")):
        for k, v in (load_json(p, {}) or {}).items():
            out[k] = {"status": "relevant" if v.get("score", 0) >= min_rel else "rejected", "score": v.get("score")}
    for c in (load_json(CAND / "core.json", {}) or {}).get("papers", []):
        out[c["openalex"]] = {**out.get(c["openalex"], {"score": c.get("relevance")}), "status": "core"}
    return out


def outside_works(coll: Collection, oa_by: dict) -> tuple[list, dict]:
    """Works outside the collection that collection papers cite (cited_in) or that cite collection papers (cites,
    from citers.json), with screening status. Returns (works sorted by gap score, OpenAlex sources)."""
    works, sources = {}, {}
    for pid, oa in sorted(oa_by.items()):
        sources.update(oa.get("sources", {}))
        for r in oa.get("references", []):
            w = works.setdefault(r["openalex"], {**r, "cited_in": [], "cites": []})
            w["cited_in"].append(pid)
    citers = load_json(CAND / "citers.json", {}) or {}
    for k, c in citers.get("works", {}).items():
        w = works.setdefault(k, {f: c.get(f) for f in ("openalex", "doi", "title", "year", "authors", "venue", "cited_by", "fwci")}
                             | {"n_authors": len(c.get("authors") or []), "source": "", "cited_in": [], "cites": []})
        w["cites"] = sorted(set(c.get("cites", [])))
    status = screening_status()
    for k, w in works.items():
        w["in_collection"] = coll.match(k, w.get("doi"), w.get("title"))
        st = status.get(k, {})
        w["screen"], w["screen_score"] = st.get("status", ""), st.get("score")
        w["gap"] = gap_score(w)
    return sorted(works.values(), key=lambda w: (-w["gap"], -len(w["cited_in"]), -(w.get("cited_by") or 0))), sources


def gap_score(w: dict) -> float:
    """How strongly a work is tied to the collection: one point per collection paper it is cited by or cites."""
    return float(len(set(w["cited_in"])) + len(set(w["cites"])))


def gaps(works: list, min_links: int = 2, include_screened: bool = False) -> list:
    """Outside works with at least min_links links to the collection, not in it and (by default) not screened yet."""
    out = []
    for w in works:
        if w["in_collection"] or w["gap"] < min_links:
            continue
        if not include_screened and w["screen"] in ("core", "relevant", "rejected"):
            continue
        out.append(w)
    return out


def lineage(edges: list, pid: str, depth: int = 2) -> tuple[dict, dict]:
    """Ancestors (what pid builds on) and descendants (what builds on pid) up to `depth` steps:
    ({paper: generation}, {paper: generation}), generation 1 = direct."""
    refs, citedby = {}, {}
    for e in edges:
        refs.setdefault(e["from"], []).append(e["to"])
        citedby.setdefault(e["to"], []).append(e["from"])

    def walk(nbrs):
        gen, frontier = {}, [pid]
        for d in range(1, depth + 1):
            nxt = []
            for x in frontier:
                for y in nbrs.get(x, []):
                    if y != pid and y not in gen:
                        gen[y] = d
                        nxt.append(y)
            frontier = nxt
        return gen

    return walk(refs), walk(citedby)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    coll, oa_by, raw_by = load_collection()
    edges, refs_src = links(coll, oa_by, raw_by)
    by_src = {}
    for e in edges:
        by_src[e["src"]] = by_src.get(e["src"], 0) + 1
    print(f"{len(coll.papers)} papers, {len(edges)} citation links: " + ", ".join(f"{v} {k}" for k, v in sorted(by_src.items())))
    for e in edges:
        if e["src"] == "pdf":
            print(f"  pdf only: {e['from']} -> {e['to']}")
    print("no OpenAlex references:", ", ".join(p for p, s in refs_src.items() if "openalex" not in s) or "none")
    works, _ = outside_works(coll, oa_by)
    print("top gaps (not in collection, not screened):")
    for w in gaps(works)[:15]:
        print(f"  {w['gap']:.0f}  cited by {len(w['cited_in'])}, cites {len(w['cites'])}  {w['openalex']}  {w['title'][:70]} ({w.get('year')})")
