"""Smoke test: create, build, upgrade and export an empty project from this framework copy.

Run from the repository: python -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}


def run(folder, *args, stdin=None, env=None):
    return subprocess.run([sys.executable, *map(str, args)], cwd=folder, env={**ENV, **(env or {})},
                          input=stdin, capture_output=True, text=True, encoding="utf-8")


class NewProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.project = self.tmp / "My review"
        self.ok(run(REPO, "scripts/new_project.py", "create", self.project, "--name", "My review",
                    "--topic", "urban farming"))

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def upgrade(self, *args):
        return run(REPO, "scripts/new_project.py", "upgrade", self.project, *args)

    def test_build(self):
        self.assertIn("0 papers", self.ok(run(self.project, "scripts/build_db.py")))
        self.assertTrue((self.project / "app/data.js").exists())
        self.ok(run(self.project, "scripts/query.py", "labels"))
        taxonomy = (self.project / "taxonomy.yaml").read_text(encoding="utf-8")
        for part in ("levels:", "functions:", "section_types:", "categories: []", "urban farming"):
            self.assertIn(part, taxonomy)

    def test_mcp_server(self):
        self.ok(run(self.project, "scripts/build_db.py"))
        self.ok(run(self.project, "scripts/build_mcpb.py"))
        calls = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                  "params": {"name": "collection_overview", "arguments": {}}}]
        # Run from the repository copy, so the answer can only come from the project named in the variable.
        out = self.ok(run(REPO, "mcpb/server/main.py", stdin="".join(json.dumps(c) + "\n" for c in calls),
                          env={"LIT_REVIEW_PROJECT_DIR": str(self.project)}))
        reply = [json.loads(line) for line in out.splitlines() if line.strip()][-1]
        self.assertEqual(reply["id"], 2)
        self.assertNotIn("error", reply)
        self.assertFalse(reply["result"].get("isError"), reply)

    def test_upgrade_keeps_content_and_updates_untouched_files(self):
        self.assertIn("changed 0 files", self.ok(self.upgrade()))
        # An older framework file that the user never touched: different content, recorded as installed.
        import hashlib
        script = self.project / "scripts/query.py"
        script.write_bytes(b"# older version\n")
        record_path = self.project / ".framework.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["files"]["scripts/query.py"] = hashlib.sha256(b"# older version\n").hexdigest()
        record_path.write_text(json.dumps(record), encoding="utf-8")
        note = self.project / "data/notes/x.json"
        note.write_text("{}", encoding="utf-8")
        before = (self.project / "taxonomy.yaml").read_bytes()
        self.assertIn("changed 1 files", self.ok(self.upgrade()))
        self.assertNotEqual(script.read_bytes(), b"# older version\n")
        self.assertEqual((self.project / "taxonomy.yaml").read_bytes(), before)
        self.assertTrue(note.exists())
        self.assertFalse((self.project / "framework-backup").exists())

    def test_upgrade_stops_at_edited_files(self):
        script = self.project / "scripts/query.py"
        script.write_text(script.read_text(encoding="utf-8") + "# my fix\n", encoding="utf-8")
        result = self.upgrade()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("scripts/query.py", result.stdout)
        self.assertIn("# my fix", script.read_text(encoding="utf-8"))
        self.ok(self.upgrade("--overwrite"))
        self.assertNotIn("# my fix", script.read_text(encoding="utf-8"))
        saved = list((self.project / "framework-backup").rglob("query.py"))
        self.assertEqual(len(saved), 1)
        self.assertIn("# my fix", saved[0].read_text(encoding="utf-8"))

    def test_upgrade_backs_up_when_there_is_no_record(self):
        (self.project / ".framework.json").unlink()
        (self.project / "scripts/query.py").write_text("# old\n", encoding="utf-8")
        self.ok(self.upgrade())
        self.assertEqual(len(list((self.project / "framework-backup").rglob("query.py"))), 1)

    def test_line_endings_are_not_edits(self):
        script = self.project / "scripts/query.py"
        script.write_bytes(script.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertIn("changed 0 files", self.ok(self.upgrade()))

    def check(self):
        return run(self.project, "scripts/check_setup.py")

    def test_check_setup_new_project(self):
        out = self.ok(self.check())  # template text is "to do", not an error
        self.assertIn("[ok   ] project.yaml", out)
        for name in ("project_context.md", "taxonomy.yaml", "search.yaml"):
            self.assertIn(f"[TODO ] {name}", out)
        result = run(REPO, "scripts/check_setup.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("new_project.py create", result.stderr)

    def test_check_setup_finds_mistakes(self):
        taxonomy = self.project / "taxonomy.yaml"
        taxonomy.write_text(taxonomy.read_text(encoding="utf-8").replace("categories: []", """categories:
  - name: Crops
    labels:
      - {id: crop-choice, name: Crop choice, description: Choosing which crops to grow where and why they suit}
      - {id: crop-choice, name: Other, description: A second label that uses the same id by mistake}
      - {id: Bad Id, name: Bad}
"""), encoding="utf-8")
        search = self.project / "search.yaml"
        search.write_text(search.read_text(encoding="utf-8").replace("""'"urban farming"'""",
                          """'"urban farming, rooftop" and (farm*'"""), encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        for message in ("'crop-choice' is used twice", "'Bad Id': use lowercase", "'Bad Id' has no description",
                        "has a comma", "has a wildcard", "unbalanced brackets", "lowercase and/or/not"):
            self.assertIn(message, result.stdout)

    def test_agents_file_lists_every_skill_and_agent(self):
        text = (self.project / "AGENTS.md").read_text(encoding="utf-8")
        for skill in (self.project / ".claude/skills").iterdir():
            self.assertIn(f".claude/skills/{skill.name}/SKILL.md", text)
        for agent in (self.project / ".claude/agents").glob("*.md"):
            self.assertIn(f"`{agent.stem}`", text)

    def create(self, folder, name="My review", topic="urban farming"):
        return run(REPO, "scripts/new_project.py", "create", folder, "--name", name, "--topic", topic)

    def test_create_in_a_folder_with_documents(self):
        folder = self.tmp / "With documents"
        folder.mkdir()
        (folder / "paper.pdf").write_bytes(b"x")
        for name, sheet in (("scores.xlsx", "overview"), ("budget.xlsx", "Sheet1")):
            with zipfile.ZipFile(folder / name, "w") as z:
                z.writestr("xl/workbook.xml", f'<workbook><sheets><sheet name="{sheet}" sheetId="1"/></sheets></workbook>')
        out = self.ok(self.create(folder, name="Robots: a \"review\"", topic="children's robots"))
        self.assertIn("AIP sheet: scores.xlsx", out)
        self.assertIn("paper.pdf", out)
        self.assertTrue((folder / "paper.pdf").exists())
        self.assertIn('file: "scores.xlsx"', (folder / "project.yaml").read_text(encoding="utf-8"))
        self.assertIn("[ok   ] project.yaml: topic: children's robots", self.ok(run(folder, "scripts/check_setup.py")))

    def test_create_refuses_other_folders(self):
        code = self.tmp / "Code"
        (code / "src").mkdir(parents=True)
        (code / "src/main.c").write_text("", encoding="utf-8")
        clash = self.tmp / "Clash"
        clash.mkdir()
        (clash / "README.md").write_text("mine", encoding="utf-8")
        for folder in (code, clash, self.project):
            before = sorted(p.relative_to(folder) for p in folder.rglob("*"))
            self.assertNotEqual(self.create(folder).returncode, 0)
            self.assertEqual(sorted(p.relative_to(folder) for p in folder.rglob("*")), before)
        self.assertEqual((clash / "README.md").read_text(encoding="utf-8"), "mine")

    def framework_zip(self, version):
        """A zip like GitHub's download, with the given version."""
        path = self.tmp / f"framework-{version}.zip"
        with zipfile.ZipFile(path, "w") as z:
            for f in REPO.rglob("*"):
                rel = f.relative_to(REPO)
                if not f.is_file() or {".git", "__pycache__"} & set(rel.parts):
                    continue
                text = f.read_bytes()
                if rel.as_posix() == "VERSION":
                    text = version.encode()
                if rel.as_posix() == "CHANGELOG.md":
                    text = text.replace(b"\r\n", b"\n").replace(b"\n## ", f"\n## {version} (2099-01-01)\n- New thing.\n\n## ".encode(), 1)
                z.writestr(f"lit-review-explorer-main/{rel.as_posix()}", text)
        return path

    def test_update(self):
        current = (REPO / "VERSION").read_text(encoding="utf-8").strip()
        same = run(self.project, "scripts/new_project.py", "update", "--from", self.framework_zip(current))
        self.assertIn("already up to date", self.ok(same))
        newer = self.framework_zip("99.0.0")
        out = self.ok(run(self.project, "scripts/new_project.py", "update", "--from", newer, "--dry-run"))
        self.assertIn("New thing.", out)
        self.assertNotIn(f"## {current}", out)
        self.assertEqual((self.project / "VERSION").read_text(encoding="utf-8").strip(), current)
        self.ok(run(self.project, "scripts/new_project.py", "update", "--from", newer))
        self.assertEqual((self.project / "VERSION").read_text(encoding="utf-8").strip(), "99.0.0")
        self.ok(run(self.project, "scripts/build_db.py"))

    def test_export(self):
        target = self.tmp / "framework"
        (self.project / "papers/secret.pdf").write_bytes(b"x")
        self.ok(run(self.project, "scripts/new_project.py", "export", target))
        names = {p.name for p in target.iterdir()}
        self.assertFalse(names & {"papers", "data", "project.yaml", "taxonomy.yaml", "search.yaml",
                                  "paper_fields.yaml", "project_context.md"}, names)
        self.assertFalse((target / "app/data.js").exists())
        (target / "scripts/dropped.py").write_text("", encoding="utf-8")
        (target / "LICENSE").write_text("", encoding="utf-8")
        self.ok(run(self.project, "scripts/new_project.py", "export", target))
        self.assertFalse((target / "scripts/dropped.py").exists())
        self.assertTrue((target / "LICENSE").exists())
        # Never into a project
        self.assertNotEqual(run(REPO, "scripts/new_project.py", "export", self.project).returncode, 0)


if __name__ == "__main__":
    unittest.main()
