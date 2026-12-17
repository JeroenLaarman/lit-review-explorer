# Lit Review Explorer (MCP bundle)

Lets your AI app query your labeled literature collection in any conversation, not just in the project folder.

## Install
1. Build the bundle: `python scripts/build_mcpb.py` → `dist/lit-review-explorer.mcpb`
2. In Claude Desktop: Settings → Extensions → drag the `.mcpb` file in → Install.
3. Set **Project folder** to the Lit Review Explorer project (the folder containing `app/data.js`).

**Other apps that support MCP:** skip the bundle and add a stdio server with command `python` (macOS/Linux: `python3`), argument `<project folder>/mcpb/server/main.py` and environment variable `LIT_REVIEW_PROJECT_DIR` set to the project folder. Use full paths. Where to enter this differs per app.

Requires Python 3.9+ on your PATH. The server itself uses only the Python standard library.

## Tools
| Tool | What it does |
|---|---|
| `collection_overview` | papers with ids, citation counts and relevance, label usage, statistics |
| `get_taxonomy` | definitions of labels, importance levels and paragraph functions |
| `search_paragraphs` | search by label, minimum level, paragraph function and free text |
| `list_findings` | extracted findings: results, claims, recommendations, gaps |
| `list_papers` | paper profiles (methods, setting, country, KPIs) with citation metrics |
| `get_paragraph` | one paragraph or finding, with its neighbours |
| `get_topic_summary` | the written state-of-knowledge summary for a label |
| `list_references` | cited works, including ones missing from the collection |
| `list_notes` | your own notes on papers, paragraphs and findings (written in the app) |

Every answer carries references like `[greif-2020-digital-twins:p058]` that you can look up with `get_paragraph`.

## Notes
- The server reads `app/data.js`, so it always reflects the last `python scripts/build_db.py`, and `app/notes.js`, which the app rewrites on every note you save. It reloads by itself when these files change; no restart needed.
- It only reads. Labeling, searching for new papers and rebuilding are done by your AI agent in the project folder.
- Bump `version` in `mcpb/manifest.json` when you change the server, then rebuild and reinstall.
