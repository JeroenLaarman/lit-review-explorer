"""extract_paragraphs.py and blocks.py on a small generated PDF: what is joined, the agent's decisions, labeled papers."""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
extractor = importlib.import_module("extract_paragraphs")
blocks = importlib.import_module("blocks")

LINE = "The crew moved the planned materials to the storage area before noon on every day"


def write(page, x, y, lines, size=10, font="helv"):
    for i, line in enumerate(lines):
        page.insert_text((x, y + i * size * 1.2), line, fontsize=size, fontname=font)


def make_pdf(path):
    """Page 1 ends in the middle of a sentence, above a footnote. Page 2 has a table, then the rest of the sentence."""
    doc = pymupdf.open()
    p = doc.new_page()
    write(p, 72, 90, ["1. Introduction"], 12, "hebo")
    write(p, 72, 120, [LINE] * 8 + ["and the whole study ends here."])
    write(p, 72, 260, [LINE] * 8 + ["while the second group of workers"])
    p.draw_line((72, 700), (170, 700))
    p.insert_text((72, 712), "1", fontsize=5)
    p.insert_text((76, 715), "This footnote explains how the crew was selected for the study.", fontsize=8)
    p = doc.new_page()
    write(p, 72, 90, ["Table 1: Deliveries per week and site"])
    for y in (100, 116, 160):
        p.draw_line((72, y), (400, y))
    for i, row in enumerate((("Site", "Trucks", "Share"), ("east", "14.1", "6.04"), ("north", "12.2", "11.48"),
                             ("south", "16.9", "8.73"))):
        for x, cell in zip((76, 200, 320), row):
            p.insert_text((x, 111 + i * 14), cell, fontsize=8)
    write(p, 72, 220, ["waited for the crane and then" + LINE[8:]] + [LINE] * 6 + ["until the end of the week."])
    doc.save(path)


class Extract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.pdf = self.tmp / "paper.pdf"
        make_pdf(self.pdf)

    def items(self, data, kind):
        return [p["text"] for p in data["paragraphs"] if p["kind"] == kind]

    def blocks_of(self):
        doc = pymupdf.open(self.pdf)
        found = extractor.load_blocks(doc, 10)
        doc.close()
        return found

    def test_only_body_text_is_joined(self):
        data, _ = extractor.extract(self.pdf, "paper")
        note, = self.items(data, "footnote")
        self.assertRegex(note, r"^1 ?This footnote explains .* study\.$")
        self.assertEqual(self.items(data, "caption"), ["Table 1: Deliveries per week and site"])
        table, = self.items(data, "table")
        for cell in ("Trucks", "east", "8.73"):
            self.assertIn(cell, table)
        joined, = [t for t in self.items(data, "text") if "second group" in t]
        self.assertIn("second group of workers waited for the crane", joined)

    def test_decisions(self):
        found = self.blocks_of()
        note = next(b["id"] for b in found if "footnote" in b["text"])
        rest = next(b["id"] for b in found if b["text"].startswith("waited"))
        decisions = {"blocks_hash": blocks.blocks_hash(found),
                     "blocks": {note: "skip", rest: {"role": "body", "joins": None}}}
        data, _ = extractor.extract(self.pdf, "paper", decisions)
        self.assertEqual(self.items(data, "footnote"), [])
        self.assertTrue(any(t.startswith("waited") for t in self.items(data, "text")))

    def test_wrong_decisions_are_refused(self):
        good = blocks.blocks_hash(self.blocks_of())
        for decisions in ({"blocks_hash": "old", "blocks": {}},
                          {"blocks_hash": good, "blocks": {"p9b99": "body"}},
                          {"blocks_hash": good, "blocks": {"p1b01": "tabel"}},
                          {"blocks_hash": good, "blocks": {"p1b01": {"role": "body", "joins": "p2b01"}}}):
            with self.assertRaises(ValueError):
                extractor.extract(self.pdf, "paper", decisions)

    def test_labeled_paper_is_kept(self):
        project = self.tmp / "project"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}

        def run(folder, *args):
            r = subprocess.run([sys.executable, *map(str, args)], cwd=folder, env=env, capture_output=True, text=True,
                               encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout
        run(REPO, "scripts/new_project.py", "create", project, "--name", "Test", "--topic", "testing")
        (project / "papers/paper.pdf").write_bytes(self.pdf.read_bytes())
        run(project, "scripts/extract_paragraphs.py", "papers/paper.pdf")
        out = project / "data/extracted/paper.json"
        old = json.loads(out.read_text(encoding="utf-8"))
        old["paragraphs"][0]["text"] = "Text from an older version."
        out.write_text(json.dumps(old), encoding="utf-8")
        (project / "data/labels").mkdir(exist_ok=True)
        (project / "data/labels/paper.json").write_text("{}", encoding="utf-8")
        before = out.read_bytes()
        self.assertIn("already labeled", run(project, "scripts/extract_paragraphs.py", "papers/paper.pdf", "--force"))
        self.assertEqual(out.read_bytes(), before)
        run(project, "scripts/extract_paragraphs.py", "papers/paper.pdf", "--force", "--replace-labeled")
        self.assertNotEqual(out.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
