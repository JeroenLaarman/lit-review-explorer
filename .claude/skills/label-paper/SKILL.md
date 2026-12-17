---
name: label-paper
description: Run the full pipeline for one or more papers - extract paragraphs from the PDF, label them (plus findings and profile) with the paper-labeler agent, look them up in OpenAlex, and rebuild the browser app. Use when the user supplies a paper/PDF to label, says "label papers/x.pdf", or asks to process all new papers. Also for partial relabeling after the taxonomy or paper fields change.
---

# Label paper(s)

Argument: a PDF path, several paths, or `all` (every PDF in `papers/` without a labels file).

## Steps

1. **Locate the PDF(s).** If a PDF is outside `papers/`, copy it into `papers/`. Publisher file names (e.g. `1-s2.0-S0166...-main.pdf`) make unreadable ids. Rename such files to `<firstauthor>-<year>-<two-or-three-title-words>.pdf` (check page 1 for these) before extracting. The paper id is the slugified file name.

2. **Extract**:
   `python scripts/extract_paragraphs.py papers/<file>.pdf` (or `--all`). Add `--force` to redo an extraction. It refuses to change the paragraphs of a paper that is already labeled; use `--replace-labeled` only when the user wants that paper labeled again from scratch.

2b. **Sort the blocks in doubt.** The script decides for every text block on a page what it is (body text, caption, footnote, table, algorithm...) and joins only body text into paragraphs. When it prints "in doubt", it had to guess on some pages. Do this before labeling, because it changes the paragraph ids. For each paper:
   - Read `data/block_review/<id>.txt`. It shows the blocks of those pages with the role the rules gave them. `?` marks a guess; `+ p2b10` means the block continues the paragraph that holds block p2b10.
   - Write `data/block_review/<id>.json` with **only the blocks that are wrong or marked `?`**, in the format explained at the top of `scripts/blocks.py`: copy the `blocks_hash`, then give a role per block or range (`"p6b02-p6b81": "figure"`), with `joins` where a block continues an earlier one or must start a new paragraph. Axis labels, legends and damaged symbols are `figure`; page headers and affiliations are `skip`. Both are left out, so never use them for real sentences.
   - Look at the page in the PDF when the text alone does not settle it.
   - You only sort blocks. Never retype, correct or add text: it always comes from the PDF.
   - Run the extraction again with `--force`. It stops with a message when a decision is impossible. Pages may stay in doubt when you agree with the rules there; one round is normally enough.

3. **Sanity-check the extraction** before labeling, because labeling bad paragraphs wastes effort. Look at the printed section list and skim `data/extracted/<id>.txt`:
   - Are the sections detected, and does the reference list come after the last section?
   - Are footnotes, captions and tables separate from the body text (shown as `| footnote`, `| caption`, `| table`)?
   - Are the paragraphs roughly real paragraphs? Look for fragments that start lowercase or drop their first word, and for huge blocks of 300+ words that merge several paragraphs.
   - Is the reading order right in two-column layouts?
   If the extraction is clearly broken, fix `scripts/blocks.py` (what a block is) or `scripts/extract_paragraphs.py` (how blocks are joined) in a general way (not specific to one paper) before labeling. Then check that already-extracted papers still extract identically; paragraph ids must stay stable for papers that are already labeled. Small imperfections are fine; the labeler can mark junk as `noise`.

4. **Choose the model**, once per review. Labeling reads every paragraph, so the model decides most of the cost.
   - Other papers already labeled: use the same model, shown as `labeled_by` in `data/labels/*.json`, so the labels stay comparable. If that is not possible, or the user wants another one, say that the labels will be less comparable and let them decide.
   - First papers: unless the user already chose, ask. Recommend a mid-range model of their provider (for example Claude Sonnet, or ChatGPT Sol or Terra) over the strongest one (Claude Opus, ChatGPT Astra) to save usage, and say that the quality has to be checked on the first papers. Advise against the smallest models (Claude Haiku, ChatGPT Luna).
   - Start the labeling agents with that model if your tool allows it. If not, ask the user to switch the model of the chat for the labeling, and tell them when they can switch back.

   **Label.** Spawn the `paper-labeler` agent once per paper with the prompt `Label paper_id: <id>`. For several papers, spawn them in parallel (at most about 5 at a time).

5. **OpenAlex**: `python scripts/enrich_openalex.py <id> ...`. This adds citation counts, journal indicators and the reference list. If a paper is not found, check its DOI/title in the labels metadata.

5b. **Embeddings (optional)**: for semantic search and the app's Similar button. This runs on the user's own computer and is heavy for a laptop, so never start it unannounced.
   - `semantic_search: no` in `project.yaml`: skip this step.
   - Run `python scripts/embed.py --plan <id> ...` and tell the user in plain words what it says: how long it takes, how much free memory it needs, and that the computer can be slower meanwhile. The first time it also downloads a model of about 1.1 GB.
   - Not decided yet (`semantic_search` empty or absent): let them choose **now**, **later** (for example tonight, for all papers at once) or **no**, and say what they miss without it: searching by meaning and the Similar button. Labels, findings, summaries, `/ask` and the rest of the app work without it. Write `yes` or `no` in `project.yaml`; leave it empty for "later".
   - To run it: `python scripts/embed.py <id> ...`, in the background if your tool can. It runs at low priority, saves every minute and continues where it stopped, so it can be interrupted. `--fast` uses more of the processor, for when the computer is not needed. Run only one at a time.
   - If it does not start for lack of memory, ask the user to close programs or do it later. Don't use `--ignore-memory` without their OK. Go on with step 6 either way; run step 6 again after the embeddings are done.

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
- After any relabel that rewrote findings, or after re-extraction, run `python scripts/embed.py <ids>` if the project uses semantic search (step 5b); it only re-embeds changed texts.
- Removed or renamed labels need no agent. Edit the ids in `data/labels/*.json` directly: drop removed labels, rename ids, and for merged labels keep the highest level.
