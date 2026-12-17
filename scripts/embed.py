"""Embed paragraphs and findings for semantic search (a side index next to the labels, not a replacement).

One vector per extracted paragraph (except noise) and one per finding, stored in
data/embeddings/<paper_id>.npz. Only new or changed texts are embedded again, so it is cheap to re-run after
labeling, relabeling or re-extraction. Changing MODEL re-embeds everything.

Usage:
  python scripts/embed.py            # all extracted papers
  python scripts/embed.py <id> ...   # only these papers
  python scripts/embed.py --plan     # only show how much there is to do, roughly how long it takes and the free memory
  python scripts/embed.py --fast     # use more of the processor: quicker, but the computer is less usable meanwhile
  python scripts/embed.py --force    # re-embed everything

The model (~1.1 GB) is downloaded once into ~/.cache/fastembed and runs locally and offline after that.

It is heavy work for a laptop, so it runs at low priority on part of the processor, saves every minute (stop it at any
time; the next run continues), and sizes its batches by text length: memory grows with the square of the longest text
in a batch, so one long table batched with other texts could take more than 20 GB. Texts are never shortened. A text
that does not fit in the free memory is left out and reported; run again with fewer programs open to add it.
"""
import argparse
import hashlib
import json
import os
import sys
import time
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

# Memory, measured with this model: about 1.8 GB for the model itself, plus per batch
# 0.25 MB per token and 105 bytes per (texts x longest text in tokens squared).
MODEL_GB, SPARE_GB = 1.8, 0.7
MAX_BATCH, MAX_BATCH_GB = 8, 0.6
SAVE_EVERY = 60  # seconds
TOKENS_PER_SECOND = (60, 200)  # range on laptop processors, for the estimate in --plan

_model = None
_threads = max(2, (os.cpu_count() or 4) // 4)


def model():
    global _model
    if _model is None:
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from fastembed import TextEmbedding
        # Without the arena, memory is given back after each batch instead of kept.
        options = {"cache_dir": str(CACHE), "threads": _threads, "enable_cpu_mem_arena": False}
        try:  # use the cached copy without contacting Hugging Face
            _model = TextEmbedding(MODEL, local_files_only=True, **options)
        except Exception:
            _model = TextEmbedding(MODEL, **options)
    return _model


def batch_gb(n_texts: int, longest: int) -> float:
    """Extra memory for a batch, in GB."""
    return (0.25e6 * n_texts * longest + 105 * n_texts * longest ** 2) / 1e9


def make_batches(lengths: list[int]) -> list[list[int]]:
    """Indices grouped shortest first, so that each batch stays within MAX_BATCH_GB (a longer text goes alone)."""
    batches, current = [], []
    for i in sorted(range(len(lengths)), key=lambda i: lengths[i]):
        if current and (len(current) == MAX_BATCH or batch_gb(len(current) + 1, lengths[i]) > MAX_BATCH_GB):
            batches.append(current)
            current = []
        current.append(i)
    return batches + [current] if current else batches


def available_gb() -> float | None:
    """Memory that programs can still use, or None when unknown (macOS)."""
    if sys.platform == "win32":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "available", "total_page", "available_page",
                                                  "total_virtual", "available_virtual", "extended")]
        s = Status(length=ctypes.sizeof(Status))
        return s.available / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024 / 1e9
    except OSError:
        pass
    return None


def lower_priority():
    """Let other programs go first."""
    try:
        if sys.platform == "win32":
            import ctypes
            kernel = ctypes.windll.kernel32
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x4000)  # below normal
        else:
            os.nice(10)
    except (OSError, AttributeError):
        pass


def embed_batches(texts: list[str]):
    """Yield (indices, normalized vectors) per batch, or (indices, None) when there is too little free memory for it."""
    m = model()
    lengths = [m.token_count(t) for t in texts]
    for batch in make_batches(lengths):
        free, need = available_gb(), batch_gb(len(batch), lengths[batch[-1]])
        if need > MAX_BATCH_GB and free is not None and free < need + SPARE_GB:
            yield batch, None
        else:
            yield batch, np.array(list(m.embed([texts[i] for i in batch], batch_size=len(batch))), dtype=np.float32)


def embed_query(text: str) -> np.ndarray:
    return np.array(list(model().embed([f"Instruct: {QUERY_INSTRUCT}\nQuery:{text}"]))[0], dtype=np.float32)


def finding_text(f: dict) -> str:
    parts = [f.get("statement", "")]
    if f.get("value"):
        parts.append(f"Value: {f['value']}.")
    if f.get("context"):
        parts.append(f"Context: {f['context']}.")
    return " ".join(parts)


def units(paper_id: str) -> dict[str, str]:
    """{unit id: text} for one paper: paragraphs pNNN (without noise) and findings fNN."""
    ext = json.loads((DATA / "extracted" / f"{paper_id}.json").read_text(encoding="utf-8"))
    out = {p["id"]: p["text"] for p in ext["paragraphs"]}
    lab_path = DATA / "labels" / f"{paper_id}.json"
    if lab_path.exists():
        lab = json.loads(lab_path.read_text(encoding="utf-8"))
        for pid in lab.get("noise", []):
            out.pop(pid, None)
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
    have = dict(zip(idx["ids"], idx["hashes"]))  # may hold more: paragraphs that became noise later
    if idx["model"] != MODEL or any(have.get(k) != h for k, h in current.items()):
        return "stale"
    return "ok"


def pending(paper_id: str, force: bool = False) -> tuple[dict, dict, dict]:
    """(texts still to embed, hashes of all texts, vectors to reuse), each by unit id."""
    texts = units(paper_id)
    hashes = {i: text_hash(t) for i, t in texts.items()}
    old = None if force else load_index(paper_id)
    reuse = {}
    if old and old["model"] == MODEL:
        reuse = {i: v for i, h, v in zip(old["ids"], old["hashes"], old["vecs"]) if hashes.get(i) == h}
    return {i: t for i, t in texts.items() if i not in reuse}, hashes, reuse


def save(paper_id: str, hashes: dict, vecs: dict):
    ids = [i for i in hashes if i in vecs]
    if not ids:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / f"{paper_id}.tmp"
    with open(tmp, "wb") as f:  # via a temporary file, so stopping halfway never leaves a broken index
        np.savez(f, model=np.array(MODEL), ids=np.array(ids), hashes=np.array([hashes[i] for i in ids]),
                 vecs=np.array([vecs[i] for i in ids]).astype(np.float16))
    os.replace(tmp, OUT / f"{paper_id}.npz")


def embed_paper(paper_id: str, force: bool = False) -> tuple[int, int, int]:
    """Returns (units embedded now, units reused, units left out for lack of memory)."""
    todo, hashes, vecs = pending(paper_id, force)
    n_old, left_out = len(vecs), 0
    if not todo:
        return 0, n_old, 0
    ids, texts = list(todo), list(todo.values())
    size, done = sum(map(len, texts)), 0
    start = saved = time.time()
    for batch, new in embed_batches(texts):
        done += sum(len(texts[k]) for k in batch)
        if new is None:
            left_out += len(batch)
            continue
        vecs.update({ids[k]: v for k, v in zip(batch, new)})
        if done < size and time.time() - saved > SAVE_EVERY:
            save(paper_id, hashes, vecs)
            saved = time.time()
            left = (saved - start) * (size - done) / done
            print(f"  {paper_id}: {100 * done // size}%, about {max(1, round(left / 60))} min left", flush=True)
    save(paper_id, hashes, vecs)
    return len(todo) - left_out, n_old, left_out


def plan(ids: list[str], force: bool) -> int:
    """Print what there is to do; returns the number of texts."""
    texts = [t for pid in ids for t in pending(pid, force)[0].values()]
    tokens = sum(len(t) for t in texts) / 4
    slow, fast = (max(1, round(tokens / speed / 60)) for speed in TOKENS_PER_SECOND)
    print(f"{len(texts)} passages to embed in {len(ids)} papers: roughly {fast}-{slow} minutes" if texts
          else "nothing to embed, everything is up to date")
    free = available_gb()
    if texts:
        print(f"needs about {MODEL_GB + MAX_BATCH_GB:.1f} GB of free memory, more for very long passages; "
              + (f"{free:.1f} GB is free now" if free is not None else "free memory unknown"))
    return len(texts)


def main():
    global _threads
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--plan", action="store_true", help="only show the amount of work, time and free memory")
    ap.add_argument("--fast", action="store_true", help="use more of the processor")
    ap.add_argument("--force", action="store_true", help="re-embed everything")
    ap.add_argument("--ignore-memory", action="store_true", help="start even when there is too little free memory")
    args = ap.parse_args()
    extracted = sorted(p.stem for p in (DATA / "extracted").glob("*.json"))
    ids = args.ids or extracted
    for pid in ids:
        if pid not in extracted:
            sys.exit(f"ERROR: no data/extracted/{pid}.json")
    n = plan(ids, args.force)
    if args.plan:
        return
    if n:
        free, need = available_gb(), MODEL_GB + MAX_BATCH_GB + SPARE_GB
        if free is not None and free < need and not args.ignore_memory:
            sys.exit(f"Not started: {free:.1f} GB of memory is free and about {need:.1f} GB is needed, so the computer could "
                     "freeze. Close some programs (browser tabs often help) and run this again. The labels, findings and "
                     "app work without it; only semantic search and the Similar button need it.")
        lower_priority()
        if args.fast:
            _threads = max(2, (os.cpu_count() or 4) // 2)
    left_out = 0
    for pid in ids:
        n_new, n_old, n_left = embed_paper(pid, args.force)
        left_out += n_left
        print(f"{pid}: {n_new} embedded, {n_old} unchanged" + (f", {n_left} left out" if n_left else ""), flush=True)
    if left_out:
        print(f"{left_out} very long passages (usually tables) did not fit in the free memory. Run this again with fewer "
              "programs open to add them; everything else is done.")
    if not args.ids:
        for path in OUT.glob("*.npz"):
            if path.stem not in extracted:
                path.unlink()
                print(f"removed orphan {path.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
