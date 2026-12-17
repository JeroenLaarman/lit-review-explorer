"""Project settings (project.yaml) and framework version (VERSION), shared by the scripts."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_project() -> dict:
    import yaml  # here, so new_project.py runs before requirements.txt is installed

    path = ROOT / "project.yaml"
    project = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    project.setdefault("name", "Lit Review Explorer")
    project.setdefault("topic", "the research topic")
    project.setdefault("mcp_name", "lit-review-explorer")
    project.setdefault("aip", {})
    return project


def framework_version() -> str:
    path = ROOT / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "unknown"
