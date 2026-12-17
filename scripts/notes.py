"""Your own notes on papers, paragraphs and findings (the Note buttons in the app).

Stored per paper in data/notes/<paper_id>.json:
  {"paper": {"text": "...", "updated": "2026-10-02T10:15:00+00:00"},
   "paragraphs": {"p012": {"text": "...", "updated": "..."}},
   "findings": {"f03": {"text": "...", "updated": "..."}}}
Only the app writes them (through scripts/serve.py); labeling and rebuilding never change them.
app/notes.js (window.LIT_NOTES) is the copy the app loads. It is rewritten on every save and by
build_db.py, so a saved note survives a refresh without a full rebuild.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
NOTES = DATA / "notes"
OUT = ROOT / "app" / "notes.js"
SECTIONS = {"p": "paragraphs", "f": "findings"}
MAX_LEN = 50_000


def load_all() -> dict:
    """{paper_id: notes} for every paper with notes."""
    if not NOTES.exists():
        return {}
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(NOTES.glob("*.json"))}


def entries(paper_notes: dict):
    """Yield (target, note) with target "paper", "pNNN" or "fNN", in that order."""
    if paper_notes.get("paper"):
        yield "paper", paper_notes["paper"]
    for sec in SECTIONS.values():
        yield from paper_notes.get(sec, {}).items()


def _write(path: Path, text: str):
    """Write via a temp file so a crash never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_js(all_notes: dict | None = None):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    _write(OUT, "window.LIT_NOTES = " + json.dumps(load_all() if all_notes is None else all_notes,
                                                    ensure_ascii=False) + ";\n")


def save(paper: str, target: str, text: str) -> dict | None:
    """Set the note on a paper ("paper"), paragraph ("p012") or finding ("f03"); empty text deletes it.
    Returns the saved note, or None when it was deleted."""
    if not re.fullmatch(r"[a-z0-9-]+", paper or "") or not re.fullmatch(r"paper|[pf]\d+", target or ""):
        raise ValueError("bad paper id or note target")
    if not isinstance(text, str) or len(text) > MAX_LEN:
        raise ValueError(f"the note must be text of at most {MAX_LEN} characters")
    ext_path = DATA / "extracted" / f"{paper}.json"
    if not ext_path.exists():
        raise ValueError(f"unknown paper {paper}")
    if target[0] == "p" and target != "paper":
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        if target not in {p["id"] for p in ext["paragraphs"]}:
            raise ValueError(f"{paper} has no paragraph {target}")
    elif target[0] == "f":
        lab_path = DATA / "labels" / f"{paper}.json"
        lab = json.loads(lab_path.read_text(encoding="utf-8")) if lab_path.exists() else {}
        if target not in {f.get("id") for f in lab.get("findings", [])}:
            raise ValueError(f"{paper} has no finding {target}")

    path = NOTES / f"{paper}.json"
    notes = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    text = text.strip()
    rec = {"text": text, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")} if text else None
    if target == "paper":
        notes["paper"] = rec
    else:
        sec = notes.setdefault(SECTIONS[target[0]], {})
        sec[target] = rec
        notes[SECTIONS[target[0]]] = {k: v for k, v in sorted(sec.items(), key=lambda kv: int(kv[0][1:])) if v}
    notes = {k: notes[k] for k in ("paper", *SECTIONS.values()) if notes.get(k)}
    if notes:
        NOTES.mkdir(parents=True, exist_ok=True)
        _write(path, json.dumps(notes, indent=1, ensure_ascii=False))
    else:
        path.unlink(missing_ok=True)
    write_js()
    return rec
