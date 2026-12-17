"""Create an empty literature review project from this framework, or upgrade one to this version.

The framework (scripts, app, agents, skills, MCP bundle, docs) is copied as-is; its version is in
VERSION and its changes in CHANGELOG.md. The project content (project.yaml, taxonomy.yaml,
paper_fields.yaml, search.yaml, project_context.md, papers/, data/) is created from templates on
`create` and never touched by `upgrade`. `export` writes the framework alone, without any project
content, to a folder that can be shared (the git repository).

Each project keeps the hashes of the framework files it got in .framework.json. `upgrade` uses them to
see which files were edited in the project: it stops and lists those, and replaces them only with
--overwrite, after a copy to framework-backup/.

Usage:
  python scripts/new_project.py create <folder> --name "Circular construction lit review" --topic "circular construction"
  python scripts/new_project.py upgrade <folder>            # copy newer framework files into an existing project
  python scripts/new_project.py upgrade <folder> --dry-run  # only list what would change
  python scripts/new_project.py upgrade <folder> --overwrite  # also replace files edited in the project (backed up)
  python scripts/new_project.py export <folder>             # the framework only, to share
  python scripts/new_project.py update                      # in a project: get the newest version and upgrade to it
  python scripts/new_project.py update --from <file.zip>    # the same, from a downloaded zip of the framework

`create` also accepts a folder that already holds some documents (PDFs, notes, an AIP sheet). An AIP sheet
(xlsx with an "overview" sheet) is filled in under aip.file in project.yaml.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from project_config import ROOT, framework_version

# Framework files: identical in every project. Keep project-specific content out of these
# (the topic comes from project.yaml).
FRAMEWORK = [
    "scripts", "templates", "app/index.html", ".claude/agents", ".claude/skills", ".claude/launch.json",
    "mcpb/manifest.json", "mcpb/README.md", "mcpb/server",
    "open_app.bat", "open_app.command", "requirements.txt", "LICENSE", "README.md", "INSTALL.md", "CLAUDE.md", "AGENTS.md", "VERSION", "CHANGELOG.md",
]
SKIP = {"__pycache__"}
RECORD = ".framework.json"
SOURCE = "https://github.com/JeroenLaarman/lit-review-explorer"  # where `update` gets new versions
# What may already be in the folder of a new project
DOCUMENTS = {".pdf", ".xlsx", ".docx", ".doc", ".odt", ".txt", ".md", ".bib", ".ris", ".zip"}
CONTENT = ["project.yaml", "taxonomy.yaml", "paper_fields.yaml", "search.yaml", "project_context.md", "papers", "data"]
DATA_DIRS = ["answers", "candidates/screening", "columns", "embeddings", "extracted", "labels", "notes", "openalex",
             "openalex_cache", "summaries"]


def framework_files():
    for rel in FRAMEWORK:
        path = ROOT / rel
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                if f.is_file() and not SKIP & set(f.relative_to(ROOT).parts):
                    yield f.relative_to(ROOT)
        elif path.is_file():
            yield Path(rel)


def version_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)) or (0,)


def read_version(folder: Path) -> str:
    path = folder / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "none"


def slug(text: str, words: int = 4) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower())[:words])


# ---- templates for the project content -------------------------------------------------------

def quoted(text: str) -> str:
    """As a YAML string, so a colon or quote in a name does no harm (JSON strings are valid YAML)."""
    return json.dumps(text, ensure_ascii=False)


def project_yaml(name: str, topic: str, aip_file: str = "") -> str:
    return f"""# Project settings: the only place the research topic is named in the framework code.
# The labeling and summary agents, the semantic-search query instruction, the app title and the
# MCP bundle all read this file. Created by scripts/new_project.py for new projects.

name: {quoted(name)}
# Completes "a literature review on ..." and "a research question about ...".
topic: {quoted(topic)}
# Name of the Claude Desktop extension (dist/<mcp_name>.mcpb). Unique per project, so several
# projects can be installed side by side.
mcp_name: lit-review-{slug(topic)}
# Journal AIP scores (aggregate impact percentile, 0-100) shown on paragraph and finding cards.
# file: xlsx with an "overview" sheet (ISSN, title, AIP per year); the latest year with a value is used.
# Badge colours: green at or above `green`, yellow at or above `yellow`, red below, purple ? if unknown.
# Leave file empty to hide the badges.
aip:
  file: {quoted(aip_file)}
  green: 75
  yellow: 50
# Searching by meaning and the app's Similar button (scripts/embed.py). Optional: it runs an AI model on this
# computer, which is heavy for a laptop. yes, no, or empty (your agent asks before the first time).
semantic_search:
"""


def taxonomy_yaml(topic: str) -> str:
    """Levels, paragraph functions and section types from the template (they are generic), no labels."""
    generic = (ROOT / "templates" / "taxonomy_base.yaml").read_text(encoding="utf-8")
    return f"""# Label taxonomy for the {topic} literature review.
#
# Edit freely: add/remove/rename labels, sharpen descriptions. The labeling agent reads
# this file every time, so descriptions and notes directly steer its judgement.
# Label ids are kebab-case and must stay stable once papers are labeled with them
# (if you rename an id, relabel or search-replace it in data/labels/*.json).
# Bump `version` when you change something; each labels file records the version it used.

version: "0.1"

{generic.rstrip()}

# Labels, grouped into categories. Aim for roughly 20-60 labels. Example:
#   - name: Planning & coordination
#     labels:
#       - id: example-label
#         name: Example label
#         description: What the label covers, with examples of what counts and what does not.
categories: []
"""


def paper_fields_yaml(topic: str) -> str:
    return f"""# Fields of the structured row the labeling agent fills in for each paper (the "Papers" table).
#
# type: enum -> exactly one of `options`
#       list -> zero or more values; with `options` they must come from it, without they are free text
#       text -> a short free-text answer
# `facet: true` makes the field filterable in the app sidebar (enum and list fields only).
# Changing fields does not require relabeling: run the labeler on a paper with "Only: profile".
# Add fields specific to your topic (setting, stakeholder perspective, technologies, ...).

version: "0.1"

fields:
  - id: relevance
    name: Relevance
    type: enum
    facet: true
    options: [core, related, peripheral]
    description: >
      How central the paper is to a {topic} review. core = {topic} is the main subject;
      related = a clear link to {topic}; peripheral = mainly about something else, with useful parts.

  - id: methods
    name: Methods
    type: list
    facet: true
    options: [case study, optimisation, heuristics, simulation, survey, interviews,
              workshop / focus group, field trial / experiment, system / prototype development,
              statistical analysis, machine learning, literature review, conceptual]
    description: Research methods the paper itself uses (not methods it only cites).

  - id: geography
    name: Country / region
    type: list
    facet: true
    description: Countries or regions of the empirical setting, e.g. ["Germany"]. Empty if none or not stated.

  - id: data
    name: Data
    type: text
    description: The data the paper uses (source, size, period).

  - id: kpis
    name: KPIs / outcome measures
    type: list
    description: What the paper measures or optimises.

  - id: contribution
    name: Main contribution
    type: text
    description: One or two sentences on what the paper adds.

  - id: limitations
    name: Limitations
    type: text
    description: Limitations the authors state or that are evident (single case, simulated data, etc.).
"""


def search_yaml(topic: str) -> str:
    return f"""# Search strategy for finding candidate papers in OpenAlex (used by scripts/discover.py).
# Focus: {topic} (see project_context.md).
#
# Queries are matched in title + abstract: a quoted phrase, or a boolean expression with
# AND / OR / NOT and quoted phrases (no * wildcards, no commas). Per query the most-cited
# `per_query` works are pulled. Seeds are always added, and so are works cited by
# >= `seed_cocitation` seeds. The pool is screened by the AI agent and ranked by influence,
# with a quota per theme.

version: "0.1"
run_date: ""

filters:
  language: en
  # OpenAlex types proceedings papers "conference-paper" (RSS, ICRA, IROS, SoCG ...) and Springer
  # proceedings often "book-chapter"; leaving them out misses much of robotics and geometry.
  # Preprints are harvested and screened, but `rank` keeps them out of the core list.
  types: [article, review, conference-paper, book-chapter, preprint]
  per_query: 120
  seed_cocitation: 2

themes:
  - id: example-theme
    name: Example theme
    queries:
      - '"{topic.replace("'", "''")}"'

# Papers you already know are relevant. By DOI, or by title when there is no DOI.
seeds:
  dois: []
  titles: []

screening:
  # Given to the screening agents together with project_context.md (title + abstract screening).
  include: >
    TODO: what makes a paper useful for this review.
  exclude: >
    TODO: what is out of scope; non-English papers, editorials and errata.
  scale: >
    3 = directly on a core topic of the review; 2 = clearly useful background or adjacent method;
    1 = peripheral; 0 = not relevant.

ranking:
  core_size: 50
  min_relevance: 3
  # Composite influence = weighted percentile ranks within the relevant set:
  weights: {{local_citations: 0.5, citations_per_year: 0.3, fwci: 0.2}}
  seed_bonus: 0.15
  min_per_theme: 4
  max_per_theme: 9
  conference_min_percentile: 0.9
"""


def project_context_md(name: str, topic: str) -> str:
    return f"""# Project context: {name}

Describe the research project this literature review serves: its aim, the research questions or
work packages, and what the review should deliver. The paper screening in `discover.py` and the
/ask and topic summaries use this as background. Topic: {topic}.

## Core idea

## Research questions
"""


# ---- commands --------------------------------------------------------------------------------

def file_hash(path: Path) -> str:
    """Content hash that ignores line endings (git may change them on checkout)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_record(target: Path) -> dict:
    path = target / RECORD
    return json.loads(path.read_text(encoding="utf-8"))["files"] if path.exists() else {}


def write_record(target: Path):
    files = {rel.as_posix(): file_hash(ROOT / rel) for rel in framework_files()}
    record = {"version": framework_version(), "files": files}
    (target / RECORD).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def compare(target: Path) -> list:
    """(status, path) for every framework file that is missing or different in the target. Status: added,
    updated (untouched since it was installed), edited (changed in the project) or unknown (no record)."""
    record, out = read_record(target), []
    for rel in framework_files():
        dst = target / rel
        if not dst.exists():
            out.append(("added", rel))
            continue
        current = file_hash(dst)
        if current != file_hash(ROOT / rel):
            known = record.get(rel.as_posix())
            out.append(("unknown" if known is None else "updated" if known == current else "edited", rel))
    return out


def copy_files(target: Path, rels):
    for rel in rels:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target / rel)
        if os.name == "posix" and rel.suffix == ".command":  # unpacking a zip drops the permission to run it
            (target / rel).chmod(0o755)


def is_aip_sheet(path: Path) -> bool:
    """An xlsx with an "overview" sheet (what scripts/aip.py reads)."""
    try:
        with zipfile.ZipFile(path) as z:
            return bool(re.search(r'<(?:\w+:)?sheet\b[^>]*\bname="overview"', z.read("xl/workbook.xml").decode("utf-8")))
    except (zipfile.BadZipFile, KeyError, OSError, UnicodeDecodeError):
        return False


def check_new_folder(target: Path, content: list):
    """Stop unless the folder is new, empty, or holds only documents that nothing here would overwrite."""
    if not target.exists():
        return
    if (target / "project.yaml").exists():
        sys.exit(f"{target} already has a review project; use `upgrade` (or `update` inside it)")
    clash = [str(rel) for rel in [*framework_files(), *map(Path, content)] if (target / rel).exists()]
    if clash:
        sys.exit(f"{target} already has files this would overwrite: {', '.join(clash[:5])}. Choose another folder.")
    other = [p.name for p in target.iterdir()
             if not p.name.startswith((".", "~$")) and p.name != "desktop.ini"
             and not (p.is_file() and p.suffix.lower() in DOCUMENTS)
             and not (p.is_dir() and (p == ROOT or p in ROOT.parents or not any(p.iterdir())))]
    if other:
        sys.exit(f"{target} has other things in it ({', '.join(sorted(other)[:5])}). Use a new folder, or one with only "
                 "your own documents (PDFs, notes, an AIP sheet).")


def create(target: Path, name: str, topic: str):
    sheets = [p.name for p in sorted(target.glob("*.xlsx")) if not p.name.startswith("~$") and is_aip_sheet(p)]
    files = {
        "project.yaml": project_yaml(name, topic, sheets[0] if len(sheets) == 1 else ""),
        "taxonomy.yaml": taxonomy_yaml(topic),
        "paper_fields.yaml": paper_fields_yaml(topic),
        "search.yaml": search_yaml(topic),
        "project_context.md": project_context_md(name, topic),
    }
    check_new_folder(target, list(files))
    copy_files(target, framework_files())
    write_record(target)
    for rel, text in files.items():
        (target / rel).write_text(text, encoding="utf-8")
    for d in DATA_DIRS:
        (target / "data" / d).mkdir(parents=True, exist_ok=True)
    (target / "papers" / "inbox").mkdir(parents=True, exist_ok=True)
    print(f"created {target} (framework version {framework_version()})")
    if len(sheets) == 1:
        print(f"AIP sheet: {sheets[0]} (set in project.yaml)")
    elif sheets:
        print(f"More than one AIP sheet ({', '.join(sheets)}); set the right one as aip.file in project.yaml")
    loose = [p.name for p in sorted(target.glob("*.pdf"))]
    if loose:
        print(f"PDFs in the project folder: {', '.join(loose)}. Move the ones that are papers to papers/")
    print("Next: open the folder in your AI agent and run /setup-review. You explain your review and")
    print("give your own labels or have them drafted. Put your PDFs in papers/.")


def upgrade(target: Path, dry_run: bool, force: bool, overwrite: bool):
    if not (target / "project.yaml").exists() and not (target / "taxonomy.yaml").exists():
        sys.exit(f"{target} does not look like a literature review project")
    old, new = read_version(target), framework_version()
    if old != "none" and version_tuple(old) > version_tuple(new) and not force:
        sys.exit(f"{target} has framework {old}, newer than this one ({new}); "
                 "upgrade in the other direction, or pass --force")
    changed = compare(target)
    edited = [rel for what, rel in changed if what == "edited"]
    if edited and not overwrite and not dry_run:
        print(f"nothing changed: {len(edited)} framework files were edited in this project:")
        for rel in edited:
            print(f"  {rel.as_posix()}")
        sys.exit("Run again with --overwrite to replace them (your versions are first copied to framework-backup/). "
                 "If an edit is worth keeping, send it to the framework's maintainer so it stays in later versions.")
    backup = target / "framework-backup" / f"{old}-{datetime.now():%Y%m%d-%H%M%S}"
    saved = [rel for what, rel in changed if what in ("edited", "unknown")]
    if not dry_run:
        for rel in saved:
            (backup / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target / rel, backup / rel)
        copy_files(target, [rel for _, rel in changed])
        write_record(target)
    if not (target / "project.yaml").exists():
        print("note: no project.yaml in the target; the scripts fall back to a generic topic. "
              "Copy one from a new project and edit it.")
    verb = "would change" if dry_run else "changed"
    print(f"framework {old} -> {new}: {verb} {len(changed)} files")
    for what, rel in changed:
        print(f"  {what:7} {rel.as_posix()}")
    if edited and dry_run:
        print("edited = changed in this project; a real upgrade stops at these unless you pass --overwrite")
    if saved and not dry_run:
        print(f"The previous versions of {len(saved)} edited or unknown files are in {backup}")
    if changed and not dry_run:
        print("Then run `python scripts/build_db.py` in the project; see CHANGELOG.md for any other steps.")


def export(target: Path):
    """Make target hold exactly this framework. Other files there (.git, LICENSE, tests/ ...) are left alone."""
    content = [c for c in CONTENT if (target / c).exists()]
    if content:
        sys.exit(f"{target} has project content ({', '.join(content)}); export to a framework-only folder")
    if target.exists() and any(target.iterdir()) and not (target / "VERSION").exists():
        sys.exit(f"{target} is not empty and not an earlier export")
    rels = list(framework_files())
    copy_files(target, rels)
    keep = {target / rel for rel in rels}
    for rel in FRAMEWORK:  # files dropped from the framework since the last export
        if (target / rel).is_dir():
            for f in (target / rel).rglob("*"):
                if f.is_file() and f not in keep and not SKIP & set(f.relative_to(target).parts):
                    f.unlink()
                    print(f"  removed {f.relative_to(target).as_posix()}")
    print(f"exported framework {framework_version()} ({len(rels)} files) to {target}")


def changes_since(changelog: str, old: str) -> str:
    """The changelog entries newer than version `old`."""
    parts = re.split(r"(?m)^(?=## \d)", changelog)[1:]
    return "".join(p for p in parts if version_tuple(p.split()[1]) > version_tuple(old)).strip()


def update(zip_path: Path | None, dry_run: bool, overwrite: bool):
    """Upgrade this project to the newest framework: download it to a temporary folder and run its `upgrade`."""
    if not (ROOT / "project.yaml").exists():
        sys.exit("This is the framework itself, not a review project; use git pull here")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if zip_path is None:
            zip_path = tmp / "framework.zip"
            url = f"{SOURCE}/archive/refs/heads/main.zip"
            request = urllib.request.Request(url, headers={"User-Agent": "lit-review-explorer"})
            try:
                with urllib.request.urlopen(request, timeout=120) as r:
                    zip_path.write_bytes(r.read())
            except OSError as e:
                sys.exit(f"could not download {url}: {e}\nIf the repository is private, get a copy of it another way and "
                         "run `update --from <file.zip>`, or `upgrade <this folder>` from that copy.")
        try:
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(tmp / "new")
        except (OSError, zipfile.BadZipFile) as e:
            sys.exit(f"could not open {zip_path}: {e}")
        source = next((p.parent for p in sorted((tmp / "new").rglob("VERSION"), key=lambda p: len(p.parts))
                       if (p.parent / "scripts" / "new_project.py").exists()), None)
        if source is None:
            sys.exit(f"{zip_path} does not contain the framework")
        old, new = framework_version(), read_version(source)
        if version_tuple(new) <= version_tuple(old):
            print(f"already up to date (version {old}; the newest is {new})")
            return
        print(f"What is new since {old}:\n")
        print(changes_since((source / "CHANGELOG.md").read_text(encoding="utf-8"), old) + "\n", flush=True)
        options = ["--dry-run"] * dry_run + ["--overwrite"] * overwrite
        sys.exit(subprocess.run([sys.executable, str(source / "scripts" / "new_project.py"), "upgrade", str(ROOT),
                                 *options]).returncode)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="new empty project")
    c.add_argument("folder", type=Path)
    c.add_argument("--name", required=True, help='e.g. "Circular construction lit review"')
    c.add_argument("--topic", required=True, help='completes "a literature review on ...", e.g. "circular construction"')
    u = sub.add_parser("upgrade", help="copy this framework version into an existing project")
    u.add_argument("folder", type=Path)
    u.add_argument("--dry-run", action="store_true")
    u.add_argument("--force", action="store_true", help="also downgrade")
    u.add_argument("--overwrite", action="store_true", help="replace files edited in the project, after a backup")
    e = sub.add_parser("export", help="write only the framework, without project content, to share it")
    e.add_argument("folder", type=Path)
    n = sub.add_parser("update", help="upgrade this project to the newest version of the framework")
    n.add_argument("--from", dest="zip", type=Path, help="a downloaded zip instead of the online version")
    n.add_argument("--dry-run", action="store_true")
    n.add_argument("--overwrite", action="store_true", help="replace files edited in the project, after a backup")
    args = ap.parse_args()
    if args.cmd == "update":
        return update(args.zip, args.dry_run, args.overwrite)
    target = args.folder.resolve()
    if target == ROOT:
        sys.exit("target is this project itself")
    if args.cmd == "create":
        create(target, args.name, args.topic)
    elif args.cmd == "export":
        export(target)
    else:
        upgrade(target, args.dry_run, args.force, args.overwrite)


if __name__ == "__main__":
    main()
