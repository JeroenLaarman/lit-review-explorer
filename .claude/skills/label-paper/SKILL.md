---
name: label-paper
description: Run the full pipeline for one or more papers - extract paragraphs from the PDF, label them (plus findings and profile) with the paper-labeler agent, look them up in OpenAlex, and rebuild the browser app. Use when the user supplies a paper/PDF to label, says "label papers/x.pdf", or asks to process all new papers. Also for partial relabeling after the taxonomy or paper fields change.
---

# Label paper(s)

Argument: a PDF path, several paths, or `all` (every PDF in `papers/` without a labels file).

## Steps

1. **Locate the PDF(s).** If a PDF is outside `papers/`, copy it into `papers/`. Publisher file names (e.g. `1-s2.0-S0166...-main.pdf`) make unreadable ids. Rename such files to `<firstauthor>-<year>-<two-or-three-title-words>.pdf` (check page 1 for these) before extracting. The paper id is the slugified file name.

2. **Extract**:
   `python scripts/extract_paragraphs.py papers/<file>.pdf` (or `--all`). Add `--force` to redo an extraction.

3. **Sanity-check the extraction** before labeling, because labeling bad paragraphs wastes effort. Look at the printed section list and skim `data/extracted/<id>.txt`:
   - Are the sections detected, and does the reference list come after the last section?
   - Are the paragraphs roughly real paragraphs? Look for fragments that start lowercase or drop their first word, and for huge blocks of 300+ words that merge several paragraphs.
   - Is the reading order right in two-column layouts?
   If the extraction is clearly broken, fix `scripts/extract_paragraphs.py` in a general way (not specific to one paper) before labeling. Then check that already-extracted papers still extract identically; paragraph ids must stay stable for papers that are already labeled. Small imperfections are fine; the labeler can mark junk as `noise`.

4. **Choose the model**, once per review. Labeling reads every paragraph, so the model decides most of the cost.
   - Other papers already labeled: use the same model, shown as `labeled_by` in `data/labels/*.json`, so the labels stay comparable. If that is not possible, or the user wants another one, say that the labels will be less comparable and let them decide.
   - First papers: unless the user already chose, ask. Recommend a mid-range model of their provider (for example Claude Sonnet, or ChatGPT Sol or Terra) over the strongest one (Claude Opus, ChatGPT Astra) to save usage, and say that the quality has to be checked on the first papers. Advise against the smallest models (Claude Haiku, ChatGPT Luna).
   - Start the labeling agents with that model if your tool allows it. If not, ask the user to switch the model of the chat for the labeling, and tell them when they can switch back.

   **Label.** Spawn the `paper-labeler` agent once per paper with the prompt `Label paper_id: <id>`. For several papers, spawn them in parallel (at most about 5 at a time).

5. **OpenAlex**: `python scripts/enrich_openalex.py <id> ...`. This adds citation counts, journal indicators and the reference list. If a paper is not found, check its DOI/title in the labels metadata.

5b. **Embeddings**: `python scripts/embed.py <id> ...` (about 2 minutes per paper; run it in the background if it slows you down). It re-embeds only new or changed paragraphs and findings.

6. **Build the app**: `python scripts/build_db.py`. Report any ERROR lines. Warnings are informational.

7. **Report to the user** in a few lines per paper:
   - title, year, and paragraph count
   - the number of findings, the most prominent labels, and the citation count
   - suggested new labels and ambiguous definitions (from the agent's report)
   - which topic summaries are now stale (labels this paper has at level ≥ 2 that already have a summary), and an offer to refresh them with `/summarize-topic stale`

   If several papers suggest the same new label, recommend adding it to `taxonomy.yaml`, and say which already-labeled papers would need relabeling to pick it up.

## After taxonomy / field changes (partial relabel)
Do not redo papers from scratch. Spawn `paper-labeler` with an `Only:` line:
- New labels: `Label paper_id: <id>` + `Only: labels=<new-id-1>,<new-id-2>`
- Changed `paper_fields.yaml`: `Only: profile`
- Changed `functions` in taxonomy.yaml: `Only: functions`
- Changed `section_types` in taxonomy.yaml, or papers labeled before section outlines existed: `Only: sections` (first run `python scripts/extract_paragraphs.py --bookmarks` so older extractions have the PDF bookmarks)
- After any relabel that rewrote findings, or after re-extraction, run `python scripts/embed.py <ids>`; it only re-embeds changed texts.
- Removed or renamed labels need no agent. Edit the ids in `data/labels/*.json` directly: drop removed labels, rename ids, and for merged labels keep the highest level.
