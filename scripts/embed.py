"""Embed paragraphs and findings for semantic search (a side index next to the labels, not a replacement).

One vector per extracted paragraph (noise included; query.py filters it out) and one per finding, stored in
data/embeddings/<paper_id>.npz. Only new or changed texts are embedded again, so it is cheap to re-run after
labeling, relabeling or re-extraction. Changing MODEL re-embeds everything.

Usage:
  python scripts/embed.py            # all extracted papers
  python scripts/embed.py <id> ...   # only these papers
  python scripts/embed.py --force    # re-embed everything

The model (~1.1 GB) is downloaded once into ~/.cache/fastembed and runs locally and offline after that.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

from project_config import load_project

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "embeddings"
CACHE = Path.home() / ".cache" / "fastembed"

MODEL = "Qwen/Qwen3-Embedding-0.6B-Q"
# Qwen3-Embedding wants a task instruction on queries and nothing on documents.
QUERY_INSTRUCT = f"Given a research question about {load_project()['topic']}, retrieve paper paragraphs and findings that answer it"

_model = None


def model():
    global _model
    if _model is None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from fastembed import TextEmbedding
        try:  # use the cached copy without contacting Hugging Face
            _model = TextEmbedding(MODEL, cache_dir=str(CACHE), local_files_only=True)
        except Exception:
            _model = TextEmbedding(MODEL, cache_dir=str(CACHE))
    return _model


def embed_texts(texts: list[str], batch_size: int = 8) -> np.ndarray:
    """Normalized vectors, embedded shortest-first so batches need little padding."""
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    done = list(model().embed([texts[i] for i in order], batch_size=batch_size))
    vecs = np.empty((len(texts), len(done[0])), dtype=np.float32)
    for i, v in zip(order, done):
        vecs[i] = v
    return vecs


def embed_query(text: str) -> np.ndarray:
    return embed_texts([f"Instruct: {QUERY_INSTRUCT}\nQuery:{text}"])[0]


def finding_text(f: dict) -> str:
    parts = [f.get("statement", "")]
    if f.get("value"):
        parts.append(f"Value: {f['value']}.")
    if f.get("context"):
        parts.append(f"Context: {f['context']}.")
    return " ".join(parts)


def units(paper_id: str) -> dict[str, str]:
    """{unit id: text} for one paper: paragraphs pNNN and findings fNN."""
    ext = json.loads((DATA / "extracted" / f"{paper_id}.json").read_text(encoding="utf-8"))
    out = {p["id"]: p["text"] for p in ext["paragraphs"]}
    lab_path = DATA / "labels" / f"{paper_id}.json"
    if lab_path.exists():
        lab = json.loads(lab_path.read_text(encoding="utf-8"))
        out.update({f["id"]: finding_text(f) for f in lab.get("findings", [])})
    return out


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def load_index(paper_id: str) -> dict | None:
    path = OUT / f"{paper_id}.npz"
    if not path.exists():
        return None
    z = np.load(path)
    return {"model": str(z["model"]), "ids": list(z["ids"]), "hashes": list(z["hashes"]),
            "vecs": z["vecs"].astype(np.float32)}


def status(paper_id: str) -> str:
    """'ok', 'missing' or 'stale' (texts changed or other model) for query.py warnings."""
    idx = load_index(paper_id)
    if idx is None:
        return "missing"
    current = {k: text_hash(t) for k, t in units(paper_id).items()}
    if idx["model"] != MODEL or dict(zip(idx["ids"], idx["hashes"])) != current:
        return "stale"
    return "ok"


def embed_paper(paper_id: str, force: bool = False) -> tuple[int, int]:
    """Returns (units embedded now, units reused)."""
    texts = units(paper_id)
    ids = list(texts)
    hashes = [text_hash(texts[i]) for i in ids]
    old = None if force else load_index(paper_id)
    reuse = {}
    if old and old["model"] == MODEL:
        reuse = {(i, h): v for i, h, v in zip(old["ids"], old["hashes"], old["vecs"])}
    todo = [k for k, (i, h) in enumerate(zip(ids, hashes)) if (i, h) not in reuse]
    if old and not todo and old["ids"] == ids:
        return 0, len(ids)
    new = embed_texts([texts[ids[k]] for k in todo]) if todo else None
    dim = new.shape[1] if new is not None else len(next(iter(reuse.values())))
    vecs = np.empty((len(ids), dim), dtype=np.float32)
    for k, (i, h) in enumerate(zip(ids, hashes)):
        if (i, h) in reuse:
            vecs[k] = reuse[(i, h)]
    if todo:
        vecs[todo] = new
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / f"{paper_id}.npz", model=np.array(MODEL), ids=np.array(ids), hashes=np.array(hashes),
             vecs=vecs.astype(np.float16))
    return len(todo), len(ids) - len(todo)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    extracted = sorted(p.stem for p in (DATA / "extracted").glob("*.json"))
    ids = args.ids or extracted
    for pid in ids:
        if pid not in extracted:
            sys.exit(f"ERROR: no data/extracted/{pid}.json")
    for pid in ids:
        n_new, n_old = embed_paper(pid, args.force)
        print(f"{pid}: {n_new} embedded, {n_old} unchanged")
    if not args.ids:
        for path in OUT.glob("*.npz"):
            if path.stem not in extracted:
                path.unlink()
                print(f"removed orphan {path.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
