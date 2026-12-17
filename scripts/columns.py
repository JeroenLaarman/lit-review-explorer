"""Question columns: one question answered for every labeled paper, shown as a column in the app's Papers tab.

Each question is one file, data/columns/<id>.json:
  {"id", "name", "question", "rule", "type": text|number|yesno|options, "options": [...], "created",
   "answers": {paper_id: {"status", "value", "note", "paragraphs", "asked", "answered_at"}}}
status: stated (the paper says it), inferred (follows from the cited paragraphs), not_reported (looked for, not there),
not_applicable (the question does not fit the paper). Stated and inferred answers need a value and source paragraphs.
`asked` is a fingerprint of the question, rule, type and options: after a change to any of them the older answers show
as outdated. Papers without an answer show as "not asked yet".

Usage (the /ask-all skill runs these):
  python scripts/columns.py list
  python scripts/columns.py new <id> --name "Solver" --question "..." --rule "..." [--type options --options "a|b|c"]
  python scripts/columns.py edit <id> [--name ...] [--question ...] [--rule ...] [--type ...] [--options ...]
  python scripts/columns.py todo <id>                      # papers without an up-to-date answer
  python scripts/columns.py save <id> <paper_id> [file]    # one answer as JSON, from a file or stdin
  python scripts/columns.py show <id>
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
COLUMNS = DATA / "columns"
TYPES = ["text", "number", "yesno", "options"]
STATUSES = ["stated", "inferred", "not_reported", "not_applicable"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fingerprint(col: dict) -> str:
    key = [col.get("question", "").strip(), col.get("rule", "").strip(), col.get("type"), col.get("options") or []]
    return hashlib.sha1(json.dumps(key, ensure_ascii=False).encode("utf-8")).hexdigest()[:10]


def check_column(col: dict) -> list:
    errors = [f"{k} is empty" for k in ("id", "name", "question") if not col.get(k)]
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", col.get("id") or ""):
        errors.append("id must be lower-case words joined by hyphens")
    if col.get("type") not in TYPES:
        errors.append(f"type must be one of {TYPES}")
    if col.get("type") == "options" and len(col.get("options") or []) < 2:
        errors.append("type options needs at least two options")
    return errors


def check_answer(col: dict, ans: dict, para_ids: set) -> list:
    """Problems with one answer; para_ids = the paper's paragraph ids."""
    if not isinstance(ans, dict):
        return ["the answer must be a JSON object"]
    errors, status, value = [], ans.get("status"), ans.get("value")
    paras = ans.get("paragraphs") or []
    if status not in STATUSES:
        errors.append(f"status must be one of {STATUSES}")
    if not isinstance(paras, list) or any(p not in para_ids for p in paras):
        errors.append(f"unknown paragraph ids in {paras}")
    if not isinstance(ans.get("note") or "", str):
        errors.append("note must be text")
    if status in ("stated", "inferred"):
        if value in (None, ""):
            errors.append(f"a {status} answer needs a value")
        elif col["type"] == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
            errors.append("value must be a number")
        elif col["type"] == "yesno" and value not in ("yes", "no"):
            errors.append('value must be "yes" or "no"')
        elif col["type"] == "options" and value not in col["options"]:
            errors.append(f"value must be one of {col['options']}")
        elif col["type"] == "text" and not isinstance(value, str):
            errors.append("value must be text")
        if not paras:
            errors.append(f"a {status} answer needs source paragraphs")
    elif value not in (None, ""):
        errors.append(f"a {status} answer has no value; explain in the note")
    return errors


def path_of(cid: str) -> Path:
    return COLUMNS / f"{cid}.json"


def load(cid: str) -> dict:
    if not path_of(cid).exists():
        sys.exit(f"no column '{cid}'; existing: {', '.join(c['id'] for c in load_all()) or 'none'}")
    return json.loads(path_of(cid).read_text(encoding="utf-8"))


def load_all() -> list:
    """All columns, oldest first."""
    cols = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(COLUMNS.glob("*.json"))]
    return sorted(cols, key=lambda c: (c.get("created", ""), c["id"]))


def write(col: dict):
    COLUMNS.mkdir(parents=True, exist_ok=True)
    col["answers"] = dict(sorted(col["answers"].items()))
    tmp = path_of(col["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(col, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path_of(col["id"]))


def labeled_papers() -> list:
    return sorted(p.stem for p in (DATA / "labels").glob("*.json"))


def paragraph_ids(pid: str) -> set:
    path = DATA / "extracted" / f"{pid}.json"
    if not path.exists():
        sys.exit(f"unknown paper id: {pid}")
    return {p["id"] for p in json.loads(path.read_text(encoding="utf-8"))["paragraphs"]}


def todo(col: dict) -> list:
    """(paper id, why) for every labeled paper without an up-to-date answer."""
    fp, ans = fingerprint(col), col["answers"]
    return [(p, "new" if p not in ans else "outdated") for p in labeled_papers()
            if p not in ans or ans[p].get("asked") != fp]


def for_app(known: dict, report: list) -> list:
    """Columns for app/data.js, checked. known = {paper_id: its paragraph and finding ids}. Invalid answers are
    reported and left out, so a wrong reference never shows as a sourced answer."""
    out = []
    for col in load_all():
        errors = check_column(col)
        if errors:
            report.append(f"ERROR   column {col.get('id')}: {'; '.join(errors)}")
            continue
        fp, answers = fingerprint(col), {}
        for pid, a in col["answers"].items():
            if pid not in known:
                report.append(f"warning column {col['id']}: paper {pid} is not in the collection")
                continue
            errors = check_answer(col, a, known[pid])
            if errors:
                report.append(f"ERROR   column {col['id']}, {pid}: {'; '.join(errors)}")
                continue
            answers[pid] = {"status": a["status"], "value": a.get("value"), "note": a.get("note") or "",
                            "paragraphs": a.get("paragraphs") or [], "outdated": a.get("asked") != fp}
        left = todo(col)
        if left:
            report.append(f"note    column {col['id']}: {len(left)} papers without an up-to-date answer (/ask-all update {col['id']})")
        out.append({**{k: col.get(k) for k in ("id", "name", "question", "rule", "type", "options")}, "answers": answers})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for cmd in ("new", "edit"):
        p = sub.add_parser(cmd)
        p.add_argument("id")
        for f in ("name", "question", "rule"):
            p.add_argument("--" + f, required=cmd == "new" and f != "rule")
        p.add_argument("--type", choices=TYPES)
        p.add_argument("--options", help="separated by |")
    for cmd in ("todo", "show"):
        sub.add_parser(cmd).add_argument("id")
    p = sub.add_parser("save")
    p.add_argument("id")
    p.add_argument("paper")
    p.add_argument("file", nargs="?", type=Path)
    args = ap.parse_args()

    if args.cmd == "list":
        for c in load_all():
            print(f"{c['id']}: {c['name']} ({c['type']}), {len(c['answers'])} answers, {len(todo(c))} to do\n  {c['question']}")
        return
    if args.cmd in ("new", "edit"):
        if args.cmd == "new":
            if path_of(args.id).exists():
                sys.exit(f"column '{args.id}' already exists; use edit")
            col = {"id": args.id, "name": "", "question": "", "rule": "", "type": "text", "options": [], "created": now(), "answers": {}}
        else:
            col = load(args.id)
        before = fingerprint(col)
        for f in ("name", "question", "rule", "type"):
            if getattr(args, f) is not None:
                col[f] = getattr(args, f)
        if args.options is not None:
            col["options"] = [o.strip() for o in args.options.split("|") if o.strip()]
        errors = check_column(col)
        if errors:
            sys.exit("ERROR " + "; ".join(errors))
        write(col)
        print(f"saved data/columns/{col['id']}.json")
        if col["answers"] and fingerprint(col) != before:
            print(f"the question changed: {len(col['answers'])} answers are now outdated")
        return
    col = load(args.id)
    if args.cmd == "todo":
        for pid, why in todo(col):
            print(f"{pid}\t{why}")
    elif args.cmd == "show":
        print(f"{col['name']}: {col['question']}\nRule: {col['rule']}")
        fp = fingerprint(col)
        for pid, a in col["answers"].items():
            refs = f" [{pid}:{','.join(a['paragraphs'])}]" if a.get("paragraphs") else ""
            print(f"- {pid} ({a['status']}{', outdated' if a.get('asked') != fp else ''}): "
                  f"{a.get('value') if a.get('value') is not None else ''} {a.get('note') or ''}{refs}")
    else:
        if args.paper not in labeled_papers():
            sys.exit(f"{args.paper} is not a labeled paper")
        raw = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
        try:
            ans = json.loads(raw)
        except json.JSONDecodeError as e:
            sys.exit(f"ERROR not valid JSON: {e}")
        errors = check_answer(col, ans, paragraph_ids(args.paper))
        if errors:
            sys.exit(f"ERROR {args.paper}: " + "; ".join(errors))
        col["answers"][args.paper] = {"status": ans["status"], "value": ans.get("value"), "note": ans.get("note") or "",
                                      "paragraphs": ans.get("paragraphs") or [], "asked": fingerprint(col), "answered_at": now()}
        write(col)
        print(f"saved {args.paper}; {len(todo(col))} papers to do")


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    main()
