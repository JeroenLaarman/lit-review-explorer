"""Check the project content files (project.yaml, project_context.md, taxonomy.yaml, paper_fields.yaml, search.yaml).

Prints per file whether it is ready, still to do (template text left) or has errors. Used by /setup-review to see
where to continue, and useful after editing the files by hand. Exit code 1 when there are errors.

Usage:
  python scripts/check_setup.py
  python scripts/check_setup.py --counts   # also ask OpenAlex how many papers each search query matches
"""
import argparse
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("The Python packages are not installed yet: python -m pip install -r requirements.txt")

ROOT = Path(__file__).resolve().parent.parent
ID_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
FIELD_ID_RE = re.compile(r"[a-z0-9]+([-_][a-z0-9]+)*")


class Report:
    """Messages for one file."""

    def __init__(self, name: str):
        self.name, self.todo, self.errors, self.warnings, self.info = name, [], [], [], []

    def show(self):
        state = "ERROR" if self.errors else "TODO" if self.todo else "ok"
        print(f"[{state:5}] {self.name}" + (f": {'; '.join(self.info)}" if self.info else ""))
        for kind, messages in (("error", self.errors), ("todo", self.todo), ("warning", self.warnings)):
            for m in messages:
                print(f"    {kind}: {m}")


def load(report: Report) -> dict | None:
    path = ROOT / report.name
    if not path.exists():
        report.errors.append("file is missing")
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        report.errors.append("not valid YAML: " + " ".join(str(e).split()))
        return None
    if not isinstance(data, dict):
        report.errors.append("is empty or not a set of keys")
        return None
    return data


def check_ids(report: Report, items: list, what: str, pattern=ID_RE):
    seen = set()
    for item in items:
        i = str(item.get("id") or "")
        if not pattern.fullmatch(i):
            report.errors.append(f"{what} id {i!r}: use lowercase letters, digits and hyphens")
        if i in seen:
            report.errors.append(f"{what} id {i!r} is used twice")
        seen.add(i)
        if not item.get("name"):
            report.errors.append(f"{what} {i!r} has no name")


def check_version(report: Report, data: dict):
    if not isinstance(data.get("version"), str):
        report.errors.append('version must be quoted text, e.g. version: "0.1"')


def check_project() -> Report:
    r = Report("project.yaml")
    data = load(r)
    if data is not None:
        for key in ("name", "topic", "mcp_name"):
            if not data.get(key):
                r.todo.append(f"fill in {key}")
        if str(data.get("topic", "")).strip().lower() == "your topic":
            r.todo.append("topic is still the example text")
        r.info.append(f"topic: {data.get('topic')}")
    return r


def check_context() -> Report:
    r = Report("project_context.md")
    path = ROOT / r.name
    if not path.exists():
        r.errors.append("file is missing")
        return r
    text = path.read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    words = len(body.split())
    if "Describe the research project this literature review serves" in text:
        r.todo.append("still has the template text")
    elif words < 20:
        r.todo.append(f"only {words} words; explain in a few sentences what the review is about")
    r.info.append(f"{words} words")
    return r


def check_taxonomy() -> Report:
    r = Report("taxonomy.yaml")
    data = load(r)
    if data is None:
        return r
    check_version(r, data)
    for key in ("levels", "functions", "section_types"):
        if not data.get(key):
            r.errors.append(f"{key} is missing (copy it from templates/taxonomy_base.yaml)")
    categories = data.get("categories") or []
    labels = [lab for c in categories for lab in c.get("labels") or []]
    r.info.append(f"{len(labels)} labels in {len(categories)} categories")
    if not labels:
        r.todo.append("no labels yet")
        return r
    for c in categories:
        if not c.get("name"):
            r.errors.append("a category has no name")
        if not c.get("labels"):
            r.warnings.append(f"category {c.get('name')!r} has no labels")
    check_ids(r, labels, "label")
    names = {}
    for lab in labels:
        description = str(lab.get("description") or "")
        if not description:
            r.errors.append(f"label {lab.get('id')!r} has no description")
        elif len(description.split()) < 6:
            r.warnings.append(f"label {lab.get('id')!r}: very short description; say what counts and what does not")
        names.setdefault(str(lab.get("name")).lower(), []).append(str(lab.get("id")))
    for name, ids in names.items():
        if len(ids) > 1:
            r.warnings.append(f"labels {', '.join(ids)} have the same name")
    if not 20 <= len(labels) <= 60:
        r.warnings.append(f"{len(labels)} labels; roughly 20-60 usually works best")
    return r


def check_fields() -> Report:
    r = Report("paper_fields.yaml")
    data = load(r)
    if data is None:
        return r
    check_version(r, data)
    fields = data.get("fields") or []
    r.info.append(f"{len(fields)} fields")
    if not fields:
        r.errors.append("no fields")
    check_ids(r, fields, "field", FIELD_ID_RE)
    for f in fields:
        i, kind = f.get("id"), f.get("type")
        if kind not in ("enum", "list", "text"):
            r.errors.append(f"field {i!r}: type must be enum, list or text, not {kind!r}")
        if kind == "enum" and not f.get("options"):
            r.errors.append(f"field {i!r}: an enum needs options")
        if kind == "text" and f.get("facet"):
            r.errors.append(f"field {i!r}: text fields cannot be a facet")
        bad = [o for o in f.get("options") or [] if not isinstance(o, str)]
        if bad:
            r.errors.append(f"field {i!r}: put quotes around the options {bad} (YAML reads them as {type(bad[0]).__name__})")
        if not f.get("description"):
            r.errors.append(f"field {i!r} has no description")
    return r


def query_problems(q: str) -> list:
    """Why OpenAlex would reject or misread a query."""
    problems = []
    if "," in q:
        problems.append("has a comma (OpenAlex reads it as a new filter)")
    if "*" in q or "?" in q:
        problems.append("has a wildcard (* or ?), which is not supported")
    if re.search("[“”„]", q):
        problems.append("has curly quotes; use straight ones")
    if q.count('"') % 2:
        problems.append("has an unclosed quote")
    depth = 0
    for ch in re.sub(r'"[^"]*"', "", q):
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            break
    if depth:
        problems.append("has unbalanced brackets")
    if re.search(r"\b(and|or|not)\b", re.sub(r'"[^"]*"', "", q)):
        problems.append("has a lowercase and/or/not; write AND, OR, NOT")
    return problems


def check_search(counts: bool) -> Report:
    r = Report("search.yaml")
    data = load(r)
    if data is None:
        return r
    check_version(r, data)
    themes = data.get("themes") or []
    queries = [(t.get("id"), q) for t in themes for q in t.get("queries") or []]
    seeds = data.get("seeds") or {}
    n_seeds = len(seeds.get("dois") or []) + len(seeds.get("titles") or [])
    r.info.append(f"{len(themes)} themes, {len(queries)} queries, {n_seeds} known papers")
    if any(t.get("id") == "example-theme" for t in themes) or not themes:
        r.todo.append("no themes yet (only needed for finding papers)")
    screening = data.get("screening") or {}
    for key in ("include", "exclude"):
        if not screening.get(key) or "TODO" in str(screening[key]):
            r.todo.append(f"fill in screening: {key}")
    check_ids(r, themes, "theme")
    for t in themes:
        if not t.get("queries"):
            r.errors.append(f"theme {t.get('id')!r} has no queries")
    bad = set()
    for theme, q in queries:
        for problem in query_problems(str(q)):
            bad.add(q)
            r.errors.append(f"[{theme}] query {q} {problem}")
    rank = data.get("ranking") or {}
    if themes and not r.todo and all(k in rank for k in ("core_size", "min_per_theme", "max_per_theme")):
        if rank["min_per_theme"] * len(themes) > rank["core_size"]:
            r.errors.append(f"ranking: min_per_theme x {len(themes)} themes is more than core_size")
        if rank["max_per_theme"] * len(themes) < rank["core_size"]:
            r.warnings.append(f"ranking: max_per_theme x {len(themes)} themes is less than core_size, "
                              "so the core list cannot fill up")
    if counts:
        add_counts(r, data.get("filters") or {}, [x for x in queries if x[1] not in bad])
    return r


def add_counts(r: Report, filters: dict, queries: list):
    from openalex_client import get
    print("Papers per query in OpenAlex (title and abstract):")
    for theme, q in queries:
        flt = f"title_and_abstract.search:{q},language:{filters['language']},type:{'|'.join(filters['types'])}"
        try:
            n = get("works", filter=flt, per_page=1, select="id")["meta"]["count"]
        except Exception as e:  # report it and go on with the other queries
            r.errors.append(f"[{theme}] query {q} failed: {e}")
            continue
        print(f"  {n:>8}  [{theme}] {q}")
        if n == 0:
            r.warnings.append(f"[{theme}] query {q} matches nothing")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--counts", action="store_true", help="number of OpenAlex matches per search query")
    args = ap.parse_args()
    if not (ROOT / "project.yaml").exists():
        sys.exit("No project.yaml: this is the framework itself, not a review project. Create one with "
                 'python scripts/new_project.py create <folder> --name "..." --topic "..."')
    reports = [check_project(), check_context(), check_taxonomy(), check_fields(), check_search(args.counts)]
    for r in reports:
        r.show()
    pdfs, labeled = len(list((ROOT / "papers").glob("*.pdf"))), len(list((ROOT / "data" / "labels").glob("*.json")))
    print(f"papers: {pdfs} PDFs, {labeled} labeled")
    sys.exit(1 if any(r.errors for r in reports) else 0)


if __name__ == "__main__":
    main()
