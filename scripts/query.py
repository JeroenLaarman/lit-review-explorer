"""Search the labeled collection from the command line (used by /ask and topic summaries).

Every hit is printed with a citable reference: [paper_id:p012] for paragraphs, [paper_id:f03] for findings.

Usage:
  python scripts/query.py labels                                   # label usage overview
  python scripts/query.py papers [--where methods=simulation]      # paper profiles (+ citations)
  python scripts/query.py paragraphs --labels truck-routing --min 2 [--function result,discussion] [--section results] [--text "silo"]
  python scripts/query.py findings [--labels logistics-costs] [--kind result] [--text "cost"]
  python scripts/query.py refs [--text "digital twin"] [--limit 30]  # works cited by the collection
  python scripts/query.py semantic "fewer truck trips to site" [--labels ...] [--function result] [--scope findings]
  python scripts/query.py semantic --like paper_id:p012 [--labels ...]   # "more like this"
  python scripts/query.py notes [--papers id1,id2] [--labels a,b --min 2] [--text "words"]  # the user's own notes
  python scripts/query.py lineage <paper_id> [--depth 2]           # what it builds on / what builds on it (collection)
  python scripts/query.py gaps [--min 2] [--all] [--text "words"]  # works tied to the collection but not in it

lineage and gaps use the citation links of scripts/citations.py (OpenAlex reference lists, plus the PDF reference
lists for papers OpenAlex has none for; "(PDF)" marks a link found only there). A citation link says that a paper
cites another, not what it says about it: read the citing paragraphs before writing that one builds on the other.

notes are the user's own reading notes and opinions, not content of the papers. Use them only when the user asks
for that (/ask --with-notes, /summarize-topic --with-notes, or "use my notes"), and then only as the user's view
in a separate "Your notes" section, cited as [note:paper_id:p012] / [note:paper_id:paper]; never as evidence for
what a paper says. --labels keeps notes on paragraphs/findings with those labels (paragraphs at --min or higher)
and paper notes on papers that have such a paragraph.

semantic ranks paragraphs and findings by meaning (embeddings from scripts/embed.py), so it finds wording that
--text misses. It takes the same filters (--labels/--min/--function for paragraphs, --kind for findings;
--function, --min > 1 or --kind limit it to the type they apply to). Scores are cosine similarity; high means
same topic, not same claim.

Paragraph functions (--function, comma-separated): summary, background, definition, literature (others'
work), case, method, result, discussion, limitation, future. This paper's own work = method/result/discussion/limitation.

Section types (--section, comma-separated; where the paragraph sits in the paper, from its outline): abstract,
introduction, literature, method, case, results, discussion, conclusion, appendix, other. Each hit shows
"§3.2.1 Title [results]".

Common options: --labels a,b (with --mode any|all), --min 1..3, --text "words" (all must occur;
use --any-text to match any), --papers id1,id2, --limit N.
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

import citations
import sections

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load():
    tax = yaml.safe_load((ROOT / "taxonomy.yaml").read_text(encoding="utf-8"))
    papers = []
    for ext_path in sorted((DATA / "extracted").glob("*.json")):
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        pid = ext["paper_id"]
        lab_path, oa_path = DATA / "labels" / f"{pid}.json", DATA / "openalex" / f"{pid}.json"
        lab = json.loads(lab_path.read_text(encoding="utf-8")) if lab_path.exists() else {}
        oa = json.loads(oa_path.read_text(encoding="utf-8")) if oa_path.exists() else {}
        meta = lab.get("metadata", {})
        authors = meta.get("authors") or []
        first = authors[0].split(",")[0] if authors else pid
        short = f"{first}{' et al.' if len(authors) > 1 else ''} ({meta.get('year') or '?'})"
        secs = dict(zip((q["id"] for q in ext["paragraphs"]), sections.assign(ext, sections.outline(ext, lab)[0])))
        papers.append({"id": pid, "short": short, "meta": meta, "lab": lab, "ext": ext, "oa": oa, "sec": secs})
    return tax, papers


def text_match(text: str, args) -> bool:
    if not args.text:
        return True
    terms = args.text.lower().split()
    low = text.lower()
    return any(t in low for t in terms) if args.any_text else all(t in low for t in terms)


def sec_label(p, uid: str) -> str:
    s = p["sec"].get(uid)
    return f"§{s['number'] + ' ' if s['number'] else ''}{s['title']} [{s['type']}]" if s else "front matter"


def sec_ok(p, uid: str, args) -> bool:
    return not args.section or (p["sec"].get(uid) or {}).get("type") in args.section.split(",")


def paper_filter(papers, args):
    ids = set(args.papers.split(",")) if args.papers else None
    return [p for p in papers if ids is None or p["id"] in ids]


def cmd_labels(tax, papers, args):
    counts = {}
    for p in papers:
        for entries in p["lab"].get("paragraphs", {}).values():
            for e in entries:
                c = counts.setdefault(e["label"], {1: 0, 2: 0, 3: 0, "papers": set()})
                c[e["level"]] += 1
                c["papers"].add(p["id"])
    print(f"{len(papers)} papers. Per label: paragraphs at level 1/2/3, papers")
    for cat in tax["categories"]:
        print(f"\n## {cat['name']}")
        for l in cat["labels"]:
            c = counts.get(l["id"])
            n = f"{c[1]}/{c[2]}/{c[3]}, {len(c['papers'])} papers" if c else "unused"
            print(f"  {l['id']:34s} {n:24s} {l['description'][:90]}")


def cmd_papers(tax, papers, args):
    where = dict(w.split("=", 1) for w in (args.where or []))
    for p in paper_filter(papers, args):
        prof = p["lab"].get("profile", {})
        if any(v not in (prof.get(k) if isinstance(prof.get(k), list) else [prof.get(k)]) for k, v in where.items()):
            continue
        w = p["oa"].get("work", {})
        src = p["oa"].get("sources", {}).get(w.get("source", ""), {})
        print(f"### {p['id']} | {p['short']} | {p['meta'].get('title', '')}")
        print(f"venue: {p['meta'].get('venue', '')} | cited by {w.get('cited_by', '?')} | FWCI {w.get('fwci', '?')} | "
              f"journal 2yr citedness {src.get('mean_citedness_2yr', '?')}, h {src.get('h_index', '?')}")
        print(f"summary: {p['lab'].get('summary', '(not labeled)')}")
        for k, v in prof.items():
            print(f"  {k}: {', '.join(v) if isinstance(v, list) else v}")
        print()


def cmd_paragraphs(tax, papers, args):
    labels = args.labels.split(",") if args.labels else []
    fns = set(args.function.split(",")) if args.function else None
    hits = []
    for p in paper_filter(papers, args):
        assigned, noise = p["lab"].get("paragraphs", {}), set(p["lab"].get("noise", []))
        functions = p["lab"].get("functions", {})
        for para in p["ext"]["paragraphs"]:
            if para["id"] in noise or not text_match(para["text"], args):
                continue
            fn = functions.get(para["id"], "?")
            if (fns and fn not in fns) or not sec_ok(p, para["id"], args):
                continue
            lv = {e["label"]: e["level"] for e in assigned.get(para["id"], [])}
            ok = [lv.get(l, 0) >= args.min for l in labels]
            if labels and not (all(ok) if args.mode == "all" else any(ok)):
                continue
            score = sum(lv.get(l, 0) for l in labels)
            hits.append((score, p, para, lv, fn))
    if labels:
        hits.sort(key=lambda h: -h[0])
    print(f"{len(hits)} paragraphs" + (f" (showing {args.limit})" if len(hits) > args.limit else ""))
    for _, p, para, lv, fn in hits[:args.limit]:
        tags = ", ".join(f"{k}:{v}" for k, v in sorted(lv.items(), key=lambda x: -x[1]))
        print(f"\n[{p['id']}:{para['id']}] {p['short']} | {sec_label(p, para['id'])} | p.{para['page']} | function: {fn} | {tags}")
        print(para["text"])


def cmd_findings(tax, papers, args):
    labels = set(args.labels.split(",")) if args.labels else set()
    n = 0
    for p in paper_filter(papers, args):
        for f in p["lab"].get("findings", []):
            if labels and not labels & set(f.get("labels", [])):
                continue
            if args.kind and f.get("kind") != args.kind:
                continue
            if not text_match(" ".join([f.get("statement", ""), f.get("context", ""), f.get("value", "")]), args):
                continue
            n += 1
            print(f"[{p['id']}:{f['id']}] {p['short']} | {f.get('kind')}/{f.get('evidence')} | labels: {', '.join(f.get('labels', []))}")
            print(f"  {f['statement']}")
            if f.get("value"):
                print(f"  value: {f['value']}")
            if f.get("context"):
                print(f"  context: {f['context']}")
            print(f"  paragraphs: {', '.join(f.get('paragraphs', []))}")
    print(f"\n{n} findings")


def cmd_refs(tax, papers, args):
    refs = {}
    for p in paper_filter(papers, args):
        for r in p["oa"].get("references", []):
            refs.setdefault(r["openalex"], {**r, "cited_in": []})["cited_in"].append(p["id"])
    rows = [r for r in refs.values() if text_match(r["title"] + " " + (r.get("venue") or ""), args)]
    rows.sort(key=lambda r: (-len(r["cited_in"]), -(r["cited_by"] or 0)))
    print(f"{len(rows)} referenced works")
    for r in rows[:args.limit]:
        print(f"- ({len(r['cited_in'])}x in collection, cited by {r['cited_by']}) {', '.join(r['authors'][:2])} "
              f"{r['year']}: {r['title']} | {r['venue']} | doi {r['doi'] or '-'}")


def cmd_semantic(tax, papers, args):
    import numpy as np
    import embed

    if bool(args.query) == bool(args.like):
        sys.exit('semantic needs a query ("...") or --like paper_id:p012, not both')
    labels = set(args.labels.split(",")) if args.labels else set()
    fns = set(args.function.split(",")) if args.function else None
    want_paras, want_findings = args.scope in ("all", "paragraphs"), args.scope in ("all", "findings")
    if fns or args.min > 1 or args.section:  # these filters only exist for paragraphs
        want_findings = False
    if args.kind:
        want_paras = False

    rows, vecs, stale = [], [], []
    for p in paper_filter(papers, args):
        idx = embed.load_index(p["id"])
        st = embed.status(p["id"])
        if st != "ok":
            stale.append(f"{p['id']} ({st})")
        if idx is None or idx["model"] != embed.MODEL:
            continue
        paras = {q["id"]: q for q in p["ext"]["paragraphs"]}
        findings = {f["id"]: f for f in p["lab"].get("findings", [])}
        assigned, noise = p["lab"].get("paragraphs", {}), set(p["lab"].get("noise", []))
        functions = p["lab"].get("functions", {})
        for uid, v in zip(idx["ids"], idx["vecs"]):
            if uid.startswith("p"):
                para = paras.get(uid)
                if not want_paras or para is None or uid in noise or not text_match(para["text"], args):
                    continue
                fn = functions.get(uid, "?")
                if (fns and fn not in fns) or not sec_ok(p, uid, args):
                    continue
                lv = {e["label"]: e["level"] for e in assigned.get(uid, [])}
                ok = [lv.get(l, 0) >= args.min for l in labels]
                if labels and not (all(ok) if args.mode == "all" else any(ok)):
                    continue
                rows.append((p, uid, para, lv, fn))
            else:
                f = findings.get(uid)
                if not want_findings or f is None or (args.kind and f.get("kind") != args.kind):
                    continue
                if labels and not (labels <= set(f.get("labels", [])) if args.mode == "all"
                                   else labels & set(f.get("labels", []))):
                    continue
                if not text_match(embed.finding_text(f), args):
                    continue
                rows.append((p, uid, f, None, None))
            vecs.append(v)
    if not any(embed.load_index(p["id"]) for p in papers):
        sys.exit("The collection has no embeddings, so semantic search is not available (it is optional, see "
                 "scripts/embed.py). Search with --labels and --text instead.")
    if stale:
        print(f"WARNING: embeddings missing or out of date for {', '.join(stale)}; run python scripts/embed.py\n")

    if args.like:
        pid, uid = args.like.split(":", 1)
        idx = embed.load_index(pid)
        if idx is None or uid not in idx["ids"]:
            sys.exit(f"no embedding for {args.like}")
        qv = idx["vecs"][idx["ids"].index(uid)]
    else:
        qv = embed.embed_query(args.query)
    keep = [i for i, r in enumerate(rows) if not (args.like and f"{r[0]['id']}:{r[1]}" == args.like)]
    if not keep:
        print("0 results")
        return
    scores = np.array(vecs)[keep] @ qv
    order = [keep[i] for i in np.argsort(-scores)]
    limit = args.limit or 20
    print(f"{len(order)} candidates ranked by similarity (showing {min(limit, len(order))}); "
          "similar means same topic, not same claim: read before citing")
    for i in order[:limit]:
        p, uid, item, lv, fn = rows[i]
        score = float(np.dot(vecs[i], qv))
        if uid.startswith("p"):
            tags = ", ".join(f"{k}:{v}" for k, v in sorted(lv.items(), key=lambda x: -x[1])) or "no labels"
            print(f"\n{score:.3f} [{p['id']}:{uid}] {p['short']} | {sec_label(p, uid)} | p.{item['page']} | "
                  f"function: {fn} | {tags}")
            print(item["text"])
        else:
            print(f"\n{score:.3f} [{p['id']}:{uid}] {p['short']} | finding {item.get('kind')}/{item.get('evidence')} | "
                  f"labels: {', '.join(item.get('labels', []))} | paragraphs: {', '.join(item.get('paragraphs', []))}")
            print(embed.finding_text(item))


def cmd_notes(tax, papers, args):
    import notes
    by_id = {p["id"]: p for p in paper_filter(papers, args)}
    labels = args.labels.split(",") if args.labels else []

    def label_ok(levels: dict) -> bool:
        ok = [levels.get(l, 0) >= args.min for l in labels]
        return not labels or (all(ok) if args.mode == "all" else any(ok))

    rows = []
    for pid, paper_notes in notes.load_all().items():
        p = by_id.get(pid)
        if not p:
            continue
        assigned, noise = p["lab"].get("paragraphs", {}), set(p["lab"].get("noise", []))
        para_levels = {x: {e["label"]: e["level"] for e in es} for x, es in assigned.items() if x not in noise}
        findings = {f["id"]: f for f in p["lab"].get("findings", [])}
        paras = {q["id"]: q for q in p["ext"]["paragraphs"]}
        for target, rec in notes.entries(paper_notes):
            if target == "paper":  # about the whole paper: kept when the paper has a paragraph with the labels
                ok, about = not labels or any(label_ok(lv) for lv in para_levels.values()), ""
            elif target[0] == "p":
                ok, about = label_ok(para_levels.get(target, {})), paras.get(target, {}).get("text", "(paragraph no longer exists)")
            else:  # findings carry labels without levels
                f = findings.get(target, {})
                ok, about = label_ok({l: 3 for l in f.get("labels", [])}), f.get("statement", "(finding no longer exists)")
            if ok and text_match(rec["text"], args):
                rows.append((pid, target, rec, about))
    print(f"{len(rows)} notes" + (f" (showing {args.limit})" if len(rows) > args.limit else ""))
    for pid, target, rec, about in rows[:args.limit]:
        what = "the paper" if target == "paper" else ("paragraph " if target[0] == "p" else "finding ") + f"[{pid}:{target}]"
        print(f"\n[note:{pid}:{target}] {by_id[pid]['short']} | my note on {what}, edited {rec['updated'][:10]}")
        if about:
            print(f"  (on: {about[:300]}{'...' if len(about) > 300 else ''})")
        print(rec["text"])


def cmd_lineage(tax, papers, args):
    pid = args.query or ""
    coll, oa_by, raw_by = citations.load_collection()
    if pid not in coll.papers:
        sys.exit(f"unknown paper id '{pid}'")
    edges, refs_src = citations.links(coll, oa_by, raw_by)
    src = {(e["from"], e["to"]): e["src"] for e in edges}
    anc, desc = citations.lineage(edges, pid, args.depth)
    name = {p["id"]: p["short"] for p in papers}
    title = lambda q: f"{name.get(q, q)} [{q}]: {coll.papers[q]['title']}"
    print(title(pid))
    if "openalex" not in refs_src.get(pid, ""):
        print("  note: " + ("no OpenAlex reference list; links from the PDF reference list only" if refs_src.get(pid)
                            else "no reference list known; it may build on more collection papers than listed"))
    for head, gen, direct in (("Builds on (cites)", anc, lambda q: (pid, q)), ("Built on by (cited by)", desc, lambda q: (q, pid))):
        print(f"\n{head}: {len(gen)} papers within {args.depth} steps")
        for q in sorted(gen, key=lambda q: (gen[q], coll.papers[q].get("year") or 0)):
            mark = " (PDF)" if src.get(direct(q)) == "pdf" else ""
            print(f"  {'direct' if gen[q] == 1 else f'{gen[q]} steps'}: {title(q)}{mark}")


def cmd_gaps(tax, papers, args):
    coll, oa_by, _ = citations.load_collection()
    works, _ = citations.outside_works(coll, oa_by)
    rows = [w for w in citations.gaps(works, args.min, include_screened=args.all)
            if text_match((w.get("title") or "") + " " + (w.get("venue") or ""), args)]
    name = {p["id"]: p["short"] for p in papers}
    print(f"{len(rows)} works outside the collection linked to >= {args.min} of its papers"
          + ("" if args.all else " and not screened yet") + "; forward links need discover.py citers")
    for w in rows[:args.limit]:
        print(f"- [{w['openalex']}] {', '.join((w.get('authors') or [])[:2])} {w.get('year')}: {w.get('title')} | "
              f"{w.get('venue') or '-'} | cited by {w.get('cited_by')} | screening: {w['screen'] or 'new'}")
        if w["cited_in"]:
            print(f"    cited by your papers ({len(w['cited_in'])}): {', '.join(name.get(x, x) for x in w['cited_in'])}")
        if w["cites"]:
            print(f"    cites your papers ({len(w['cites'])}): {', '.join(name.get(x, x) for x in w['cites'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["labels", "papers", "paragraphs", "findings", "refs", "semantic", "notes", "lineage", "gaps"])
    ap.add_argument("query", nargs="?", help="semantic: the question or topic in plain words; lineage: the paper id")
    ap.add_argument("--depth", type=int, default=2, help="lineage: steps back and forward (default 2)")
    ap.add_argument("--all", action="store_true", help="gaps: include works already screened")
    ap.add_argument("--like", help="semantic: rank by similarity to this paragraph/finding, e.g. paper_id:p012")
    ap.add_argument("--scope", choices=["all", "paragraphs", "findings"], default="all", help="semantic only")
    ap.add_argument("--labels")
    ap.add_argument("--mode", choices=["any", "all"], default="any")
    ap.add_argument("--min", type=int, default=1)
    ap.add_argument("--text")
    ap.add_argument("--any-text", action="store_true")
    ap.add_argument("--papers")
    ap.add_argument("--function", help="paragraph functions, comma-separated (paragraphs command)")
    ap.add_argument("--section", help="section types, comma-separated (paragraphs and semantic), e.g. results,discussion")
    ap.add_argument("--kind", choices=["result", "claim", "recommendation", "gap"])
    ap.add_argument("--where", action="append", help="profile filter field=value (repeatable)")
    ap.add_argument("--limit", type=int, help="max results (default 60, semantic 20)")
    args = ap.parse_args()
    if args.cmd != "semantic":
        args.limit = args.limit or 60
    tax, papers = load()
    {"labels": cmd_labels, "papers": cmd_papers, "paragraphs": cmd_paragraphs,
     "findings": cmd_findings, "refs": cmd_refs, "semantic": cmd_semantic, "notes": cmd_notes,
     "lineage": cmd_lineage, "gaps": cmd_gaps}[args.cmd](tax, papers, args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
