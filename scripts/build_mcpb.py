"""Package mcpb/ into dist/<mcp_name>.mcpb (a zip archive Claude Desktop can install).

Name, display name and topic come from project.yaml, so each project installs as its own extension.

Usage: python scripts/build_mcpb.py
"""
import json
import sys
import zipfile
from pathlib import Path

from project_config import load_project

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "mcpb"
DIST = ROOT / "dist"
INCLUDE = ["manifest.json", "README.md", "server/main.py"]


def main():
    manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    project = load_project()
    manifest["name"] = project["mcp_name"]
    manifest["display_name"] = project["name"]
    manifest["description"] = manifest["description"].replace("{topic}", project["topic"])
    manifest["keywords"] = [project["topic"] if k == "{topic}" else k for k in manifest["keywords"]]
    out = DIST / f"{manifest['name']}.mcpb"
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for rel in INCLUDE:
            if rel == "manifest.json":
                continue
            path = SRC / rel
            if not path.exists():
                sys.exit(f"missing {path}")
            z.write(path, rel)
    size = out.stat().st_size
    print(f"built {out.relative_to(ROOT)} ({size // 1024} KB) "
          f"- version {manifest['version']}, {len(manifest['tools'])} tools")
    print("Install: Claude Desktop > Settings > Extensions > drag the .mcpb file in, "
          "then set the project folder to " + str(ROOT))


if __name__ == "__main__":
    main()
