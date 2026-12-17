"""embed.py without the real model: batching, memory limits, saving and resuming."""
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
embed = importlib.import_module("embed")


class FakeModel:
    """One word is one token. Stops with an error after `stop` texts, like a user who interrupts the run."""

    def __init__(self, stop=10**9):
        self.stop, self.seen = stop, []

    def token_count(self, text):
        return len(text.split())

    def embed(self, texts, batch_size):
        assert batch_size == len(texts)
        for t in texts:
            if len(self.seen) >= self.stop:
                raise KeyboardInterrupt
            self.seen.append(t)
            yield np.array([1.0, len(t)], dtype=np.float32) / np.hypot(1.0, len(t))


class Embed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        for d in ("extracted", "labels"):
            (data / d).mkdir()
        self.labels = data / "labels/a.json"
        texts = {"p001": "one two", "p002": "junk header", "p003": "three four five", "p004": "word " * 4000}
        (data / "extracted/a.json").write_text(json.dumps(
            {"paragraphs": [{"id": i, "text": t} for i, t in texts.items()]}), encoding="utf-8")
        self.write_labels(["p002"])
        self.replace(DATA=data, OUT=data / "embeddings", _model=FakeModel(), available_gb=lambda: 16.0)

    def replace(self, **values):
        for name, value in values.items():
            self.addCleanup(setattr, embed, name, getattr(embed, name))
            setattr(embed, name, value)

    def write_labels(self, noise):
        self.labels.write_text(json.dumps({"noise": noise, "findings": [{"id": "f01", "statement": "It works"}]}),
                               encoding="utf-8")

    def test_batches(self):
        lengths = [100] * 20 + [300] * 9 + [900, 3926, 3329]
        batches = embed.make_batches(lengths)
        self.assertEqual(sorted(i for b in batches for i in b), list(range(len(lengths))))
        for b in batches:
            longest = max(lengths[i] for i in b)
            self.assertTrue(len(b) == 1 or embed.batch_gb(len(b), longest) <= embed.MAX_BATCH_GB)
            self.assertLessEqual(len(b), embed.MAX_BATCH)
        self.assertEqual(embed.make_batches([]), [])

    def test_noise_and_unchanged_texts(self):
        self.assertEqual(embed.status("a"), "missing")
        self.assertEqual(embed.embed_paper("a"), (4, 0, 0))
        self.assertEqual(embed.load_index("a")["ids"], ["p001", "p003", "p004", "f01"])
        self.assertEqual(embed.status("a"), "ok")
        self.assertEqual(embed.embed_paper("a"), (0, 4, 0))
        self.write_labels(["p002", "p003"])  # a paragraph deleted in the app
        self.assertEqual(embed.status("a"), "ok")
        self.write_labels([])  # and one restored
        self.assertEqual(embed.status("a"), "stale")
        self.assertEqual(embed.embed_paper("a"), (1, 4, 0))

    def test_too_little_memory_leaves_out_long_texts(self):
        embed.available_gb = lambda: 1.0
        self.assertEqual(embed.embed_paper("a"), (3, 0, 1))
        self.assertEqual(embed.status("a"), "stale")
        embed.available_gb = lambda: 16.0
        self.assertEqual(embed.embed_paper("a"), (1, 3, 0))
        self.assertEqual(embed.status("a"), "ok")

    def test_interrupted_run_continues(self):
        self.replace(SAVE_EVERY=-1)
        embed._model = FakeModel(stop=3)
        with self.assertRaises(KeyboardInterrupt):
            embed.embed_paper("a")
        self.assertEqual(embed.status("a"), "stale")
        embed._model = FakeModel()
        self.assertEqual(embed.embed_paper("a"), (1, 3, 0))
        self.assertEqual(embed.status("a"), "ok")

    def test_free_memory_is_known_or_none(self):
        importlib.reload(embed)
        free = embed.available_gb()
        self.assertTrue(free is None or 0 < free < 10000)


if __name__ == "__main__":
    unittest.main()
