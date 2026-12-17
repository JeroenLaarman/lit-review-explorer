"""Validate all data and bundle everything into app/data.js for the browser app.

Inputs:  taxonomy.yaml, paper_fields.yaml, data/extracted, data/labels, data/openalex,
         data/candidates (core list, screening, citers.json; citation links and gaps via scripts/citations.py),
         data/summaries (topic summaries), data/answers (saved /ask answers),
         data/columns (questions answered for every paper, scripts/columns.py),
         data/embeddings (optional; gives each paragraph its most similar paragraphs for the "Similar" button),
         data/notes (your own notes; checked and copied to app/notes.js, see scripts/notes.py)

Usage:
  python scripts/build_db.py              # build app/data.js
  python scripts/build_db.py --check ID   # only validate data/labels/ID.json (exit 1 on errors)
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

import notes
import aip
import bibtex
import citations
import columns
import sections
from project_config import framework_version, load_project

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EXTRACTED, LABELS, OPENALEX = DATA / "extracted", DATA / "labels", DATA / "openalex"
SUMMARIES, ANSWERS, EMBEDDINGS = DATA / "summaries", DATA / "answers", DATA / "embeddings"
OUT = ROOT / "app" / "data.js"

FINDING_KINDS = {"result", "claim", "recommendation", "gap"}
EVIDENCE = {"empirical", "simulation", "model", "survey-interview", "literature", "argument"}
REF_RE = re.compile(r"\[([a-z0-9-]+):((?:[pf]\d+)(?:\s*,\s*[pf]\d+)*)\]")
NOTE_RE = re.compile(r"\[note:([a-z0-9-]+):(paper|[pf]\d+)\]")  # the user's own note, cited in --with-notes texts


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def load_config():
    tax = yaml.safe_load((ROOT / "taxonomy.yaml").read_text(encoding="utf-8"))
    fields = yaml.safe_load((ROOT / "paper_fields.yaml").read_text(encoding="utf-8"))
    return tax, fields


def validate(extracted: dict, labels: dict, tax: dict, fields: dict) -> tuple[list, list]:
    """Return (errors, warnings) for one labels file."""
    errors, warnings = [], []
    label_ids = {l["id"] for c in tax["categories"] for l in c["labels"]}
    levels = {int(k) for k in tax["levels"]}
    para_ids = [p["id"] for p in extracted["paragraphs"]]
    assigned = labels.get("paragraphs", {})
    noise = set(labels.get("noise", []))

    unknown_ids = (set(assigned) | noise) - set(para_ids)
    if unknown_ids:
        errors.append(f"unknown paragraph ids: {sorted(unknown_ids)[:10]}")
    missing = [pid for pid in para_ids if pid not in assigned and pid not in noise]
    if missing:
        errors.append(f"{len(missing)} paragraphs not covered (use [] for 'no labels'): {missing[:10]}")

    for pid, entries in assigned.items():
        if not isinstance(entries, list):
            errors.append(f"{pid}: expected a list, got {type(entries).__name__}")
            continue
        seen = set()
        for e in entries:
            lab, lvl = e.get("label"), e.get("level")
            if lab not in label_ids:
                errors.append(f"{pid}: unknown label '{lab}' (add it to taxonomy.yaml or use suggested_labels)")
            if lvl not in levels:
                errors.append(f"{pid}: invalid level {lvl!r} for '{lab}'")
            if lab in seen:
                warnings.append(f"{pid}: label '{lab}' assigned twice")
            seen.add(lab)
        if sum(1 for e in entries if e.get("level") == 3) > 2:
            warnings.append(f"{pid}: more than two level-3 labels; is the paragraph really centred on all of them?")

    not_noise = [pid for pid in labels.get("manual_noise", {}) if pid not in noise]
    if not_noise:
        errors.append(f"manual_noise (deleted in the app) must also be in noise: {not_noise[:10]}")

    functions = labels.get("functions")
    if functions is None:
        warnings.append("no paragraph functions yet (partial relabel with 'Only: functions')")
    else:
        valid_fn = {f["id"] for f in tax.get("functions", [])}
        bad = {k: v for k, v in functions.items() if v not in valid_fn}
        if bad:
            errors.append(f"invalid functions {dict(list(bad.items())[:5])}; allowed: {sorted(valid_fn)}")
        if set(functions) - set(para_ids):
            errors.append(f"functions for unknown paragraphs: {sorted(set(functions) - set(para_ids))[:10]}")
        no_fn = [pid for pid in para_ids if pid not in noise and pid not in functions]
        if no_fn:
            errors.append(f"{len(no_fn)} paragraphs without a function: {no_fn[:10]}")

    fids = set()
    for f in labels.get("findings", []):
        fid = f.get("id", "?")
        if fid in fids:
            errors.append(f"finding {fid}: duplicate id")
        fids.add(fid)
        if not f.get("statement"):
            errors.append(f"finding {fid}: empty statement")
        if f.get("kind") not in FINDING_KINDS:
            errors.append(f"finding {fid}: kind must be one of {sorted(FINDING_KINDS)}")
        if f.get("evidence") not in EVIDENCE:
            errors.append(f"finding {fid}: evidence must be one of {sorted(EVIDENCE)}")
        bad_p = [p for p in f.get("paragraphs", []) if p not in para_ids]
        if bad_p or not f.get("paragraphs"):
            errors.append(f"finding {fid}: needs valid paragraph ids (bad: {bad_p})")
        bad_l = [l for l in f.get("labels", []) if l not in label_ids]
        if bad_l:
            errors.append(f"finding {fid}: unknown labels {bad_l}")

    if "sections" in labels:
        errors += sections.validate(labels["sections"], para_ids, sections.section_types(tax))
    else:
        warnings.append("no section outline yet (partial relabel with 'Only: sections'); using the automatic guess")

    profile = labels.get("profile")
    if profile is not None:
        for fd in fields["fields"]:
            v = profile.get(fd["id"])
            opts = fd.get("options")
            if v is None:
                warnings.append(f"profile: field '{fd['id']}' missing")
            elif fd["type"] == "enum" and v not in (opts or []) and v != "":
                errors.append(f"profile.{fd['id']}: '{v}' not in options {opts}")
            elif fd["type"] == "list":
                if not isinstance(v, list):
                    errors.append(f"profile.{fd['id']}: expected a list")
                elif opts and any(x not in opts for x in v):
                    errors.append(f"profile.{fd['id']}: values {[x for x in v if x not in opts]} not in options")
    return errors, warnings


def check_refs(text: str, where: str, paras: dict, report: list):
    for pid, ids in REF_RE.findall(text or ""):
        for x in re.split(r"\s*,\s*", ids):
            if x not in paras.get(pid, set()):
                report.append(f"warning {where}: reference [{pid}:{x}] does not exist")


def notes_changed(text: str, written: str, my_notes: dict) -> list:
    """The [note:...] references in a summary or answer whose note was edited after `written` or deleted since."""
    def when(s):  # ISO timestamps with different UTC offsets compare as times, not as text
        try:
            d = datetime.fromisoformat((s or "").replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    out, t0 = [], when(written)
    for pid, t in dict.fromkeys(NOTE_RE.findall(text or "")):
        n = my_notes.get(pid, {})
        rec = n.get("paper") if t == "paper" else n.get("paragraphs" if t[0] == "p" else "findings", {}).get(t)
        if not rec:
            out.append({"ref": f"{pid}:{t}", "deleted": True})
        elif t0 and (when(rec.get("updated")) or t0) > t0:
            out.append({"ref": f"{pid}:{t}", "deleted": False})
    return out


SIM_OTHER, SIM_SAME = 25, 10  # neighbours kept per paragraph: from other papers / from the same paper


def add_similar(papers: list, report: list):
    """Store each non-noise paragraph's nearest paragraphs as p["sim"] = [[global index, score], ...].
    The global index is the position in all papers' paragraphs in build order (the app's PARAS array)."""
    if not EMBEDDINGS.exists():
        return
    import numpy as np
    import embed

    wanted = load_project().get("semantic_search") is not False  # "no" in project.yaml: no reminders
    gidx, owner, vecs, g = [], [], [], 0
    for pi, paper in enumerate(papers):
        idx = embed.load_index(paper["id"])
        st = embed.status(paper["id"]) if idx else "missing"
        if st != "ok" and wanted:
            report.append(f"warning {paper['id']}: embeddings {st} (optional); run python scripts/embed.py {paper['id']}")
        pos = {u: k for k, u in enumerate(idx["ids"])} if idx and idx["model"] == embed.MODEL else {}
        for p in paper["paragraphs"]:
            if not p["noise"] and p["id"] in pos:
                gidx.append(g); owner.append(pi); vecs.append(idx["vecs"][pos[p["id"]]])
            g += 1
    if len(vecs) < 2:
        return
    flat = [p for paper in papers for p in paper["paragraphs"]]
    M, owner = np.array(vecs, dtype=np.float32), np.array(owner)
    for start in range(0, len(M), 1000):
        block = M[start:start + 1000] @ M.T
        for r, row in enumerate(block):
            i = start + r
            row[i] = -np.inf
            same = owner == owner[i]
            keep = []
            for mask, k in ((~same, SIM_OTHER), (same, SIM_SAME)):
                cand = np.flatnonzero(mask & np.isfinite(row))
                if len(cand):
                    keep += list(cand[np.argsort(-row[cand])[:k]])
            keep.sort(key=lambda j: -row[j])
            flat[gidx[i]]["sim"] = [[gidx[j], round(float(row[j]), 3)] for j in keep]


def cites_per_year(work: dict, oa: dict) -> float | None:
    """Citations per year since publication as of the OpenAlex fetch (same formula as discover.py)."""
    if work.get("cited_by") is None or not work.get("year"):
        return None
    fetched = int((oa.get("fetched_at") or "")[:4] or datetime.now(timezone.utc).year)
    return round(work["cited_by"] / max(1, fetched - work["year"] + 0.5), 2)


def paper_aip(idx, src: dict, work: dict, meta: dict, pid: str, report: list) -> dict | None:
    """Journal AIP of the paper (scripts/aip.py), or None when unknown."""
    if idx is None:
        return None
    issns = [src.get("issn_l") or ""] + [i for i in src.get("issn", []) if i != src.get("issn_l")]
    hit = aip.lookup(idx, issns, src.get("name") or work.get("venue") or meta.get("venue", ""))
    if not hit:
        venue = work.get("venue") or meta.get("venue")
        report.append(f"note    {pid}: " + (f"journal '{venue}' not in the AIP list" if venue
                                             else "no journal known yet for the AIP score (run enrich_openalex.py)"))
    return hit


def build():
    tax, fields = load_config()
    label_ids = {l["id"] for c in tax["categories"] for l in c["labels"]}
    papers, report, known = [], [], {}
    aip_index = aip.load_index(report)
    for ext_path in sorted(EXTRACTED.glob("*.json")):
        ext = load_json(ext_path)
        pid = ext["paper_id"]
        lab = load_json(LABELS / f"{pid}.json")
        oa = load_json(OPENALEX / f"{pid}.json")
        if lab:
            errors, warnings = validate(ext, lab, tax, fields)
            report += [f"ERROR   {pid}: {m}" for m in errors] + [f"warning {pid}: {m}" for m in warnings]
        lab = lab or {}
        meta = lab.get("metadata", {})
        assigned, noise = lab.get("paragraphs", {}), set(lab.get("noise", []))
        functions = lab.get("functions", {})
        deleted = set(lab.get("manual_noise", {}))
        work = (oa or {}).get("work", {})
        src = (oa or {}).get("sources", {}).get(work.get("source", ""), {})
        outline, outline_src = sections.outline(ext, lab)
        in_section = sections.assign(ext, outline)
        bib = bibtex.record(pid, ext, lab, oa)
        known[pid] = {p["id"] for p in ext["paragraphs"]} | {f.get("id") for f in lab.get("findings", [])}
        papers.append({
            "id": pid,
            "title": meta.get("title") or work.get("title") or ext.get("guessed_title") or pid,
            "authors": meta.get("authors") or work.get("authors", []),
            "year": meta.get("year") or work.get("year"),
            "venue": meta.get("venue") or work.get("venue", ""),
            "journal": work.get("venue") or meta.get("venue", ""),
            "doi": meta.get("doi") or work.get("doi", ""),
            "bibtex": bibtex.to_bibtex(bib), "ris": bibtex.to_ris(bib), "bib_missing": bib["missing"],
            "summary": lab.get("summary", ""),
            "source_pdf": ext.get("source_pdf", ""),
            "labeled": bool(lab),
            "labeled_by": lab.get("labeled_by", ""),
            "taxonomy_version": lab.get("taxonomy_version", ""),
            "suggested_labels": lab.get("suggested_labels", []),
            "outline_src": outline_src,
            "profile": lab.get("profile", {}),
            "findings": [{**f, "labels": [l for l in f.get("labels", []) if l in label_ids]}
                         for f in lab.get("findings", [])],
            "metrics": {
                "cited_by": work.get("cited_by"), "cites_per_year": cites_per_year(work, oa),
                "fwci": work.get("fwci"), "percentile": work.get("percentile"),
                "journal_citedness": src.get("mean_citedness_2yr"), "journal_h": src.get("h_index"),
                "openalex": work.get("openalex", ""), "fetched_at": (oa or {}).get("fetched_at", ""),
            } if oa else None,
            "aip": paper_aip(aip_index, src, work, meta, pid, report),
            "paragraphs": [{
                "id": p["id"], "page": p["page"], "section": sec["title"] if sec else p["section"],
                "sno": sec["number"] if sec else "", "sty": sec["type"] if sec else "", "kind": p["kind"],
                "text": p["text"], "noise": p["id"] in noise, **({"deleted": True} if p["id"] in deleted else {}), "fn": functions.get(p["id"], ""),
                "labels": [{"l": e["label"], "v": e["level"], **({"n": e["note"]} if e.get("note") else {})}
                           for e in assigned.get(p["id"], []) if e.get("label") in label_ids],
            } for p, sec in zip(ext["paragraphs"], in_section)],
        })

    add_similar(papers, report)
    question_columns = columns.for_app(known, report)

    my_notes = notes.load_all()

    def changed_notes(item: dict, text: str, written: str, where: str):
        item["notes_changed"] = notes_changed(text, written, my_notes)
        for c in item["notes_changed"]:
            report.append(f"warning {where}: your note [note:{c['ref']}] was {'deleted' if c['deleted'] else 'edited'} since it was written")

    summaries = []
    for path in sorted(SUMMARIES.glob("*.json")):
        s = load_json(path)
        if s.get("label") not in label_ids:
            report.append(f"warning summary {path.name}: unknown label '{s.get('label')}'")
            continue
        check_refs(s.get("text", ""), f"summary {s['label']}", known, report)
        changed_notes(s, s.get("text", ""), s.get("generated_at", ""), f"summary {s['label']}")
        summaries.append(s)
    answers = []
    for path in sorted(ANSWERS.glob("*.json"), reverse=True):
        a = load_json(path)
        a["id"] = path.stem
        check_refs(a.get("answer", ""), f"answer {path.stem}", known, report)
        changed_notes(a, a.get("answer", ""), a.get("asked_at", ""), f"answer {path.stem}")
        answers.append(a)
    n_notes = 0
    for pid, paper_notes in my_notes.items():
        for target, rec in notes.entries(paper_notes):
            n_notes += 1
            where = f"note {pid}:{target}" if target != "paper" else f"note on paper {pid}"
            if pid not in known:
                report.append(f"warning {where}: paper is not in the collection")
            elif target != "paper" and target not in known[pid]:
                report.append(f"warning {where}: {target} no longer exists; the note is kept in data/notes/{pid}.json")
            check_refs(rec.get("text", ""), where, known, report)
    notes.write_js(my_notes)

    coll, oa_all, raw_refs = citations.load_collection()
    links, refs_src = citations.links(coll, oa_all, raw_refs)
    references, sources = citations.outside_works(coll, oa_all)
    for paper in papers:
        paper["refs_src"] = refs_src.get(paper["id"], "")
        if paper["labeled"] and "openalex" not in paper["refs_src"]:
            report.append(f"note    {paper['id']}: no OpenAlex reference list; "
                          + ("its citation links come from the PDF's reference list only" if paper["refs_src"] else "no citation links known"))
    data = {
        "project": load_project(),
        "version": framework_version(),
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "taxonomy": tax,
        "fields": fields,
        "papers": papers,
        "columns": question_columns,
        "summaries": summaries,
        "answers": answers,
        "candidates": load_json(DATA / "candidates" / "core.json") or {},
        "references": references,
        "citations": links,
        "citers_fetched": (load_json(DATA / "candidates" / "citers.json") or {}).get("fetched_at", ""),
        "sources": sources,
        "report": report,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("window.LIT_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")

    n_lab = sum(p["labeled"] for p in papers)
    n_par = sum(len(p["paragraphs"]) for p in papers)
    n_find = sum(len(p["findings"]) for p in papers)
    print(f"built app/data.js: {len(papers)} papers ({n_lab} labeled), {n_par} paragraphs, {n_find} findings, "
          f"{len(summaries)} topic summaries, {len(answers)} answers, {len(question_columns)} question columns, {n_notes} notes, "
          f"{len(links)} citation links, {len(references)} works around the collection")
    for line in report:
        print("  " + line)


def check(pid: str) -> int:
    tax, fields = load_config()
    ext = load_json(EXTRACTED / f"{pid}.json")
    lab = load_json(LABELS / f"{pid}.json")
    errors, warnings = validate(ext, lab, tax, fields)
    for m in errors:
        print("ERROR  ", m)
    for m in warnings:
        print("warning", m)
    counted = sum(len(v) for v in lab.get("paragraphs", {}).values())
    print(f"{pid}: {len(errors)} errors, {len(warnings)} warnings, {counted} label assignments, "
          f"{len(lab.get('findings', []))} findings, profile {'present' if lab.get('profile') else 'missing'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", metavar="PAPER_ID")
    args = ap.parse_args()
    sys.exit(check(args.check) if args.check else build())
