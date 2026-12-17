---
name: ask
description: Answer a research question from the labeled paper collection, with paragraph-level citations, and save the answer so it appears in the app's Ask tab. Use when the user asks a question about what the papers/literature/collection say (e.g. "/ask which papers quantify emission reductions?").
---

# Ask the collection

Argument: the question, optionally with `--with-notes`.

**Your notes (opt-in).** Use the user's own notes (`data/notes/`, written in the app) only when the argument has
`--with-notes` or the user asks for it in words ("use my notes", "with my notes", "what did I note about..."). Otherwise
do not read or use them. Notes are the user's opinions and reading notes, never evidence for what a paper says: they
go only in the separate "Your notes" section (step 3), never in the answer above it.

## Steps
1. **Plan the search.** Map the question to taxonomy labels (`python scripts/query.py labels` shows ids and descriptions), profile fields (`paper_fields.yaml`), and search terms. Most questions need 2-4 queries.
2. **Search** with `scripts/query.py`:
   - `findings --labels ... [--kind result|gap|...] [--text ...]` for results, numbers and gaps
   - `paragraphs --labels ... --min 2 [--text ...]` for arguments, definitions and context
   - `papers [--where field=value]` for "which papers..." questions about methods, settings, countries and citation counts
   - `refs --text ...` for questions about the literature the collection cites
   - `lineage <paper_id> [--depth 2]` for "what builds on / what does X build on" questions (citation links within the collection; read the citing paragraphs before saying how one paper uses the other), and `gaps [--min 2]` for "what is missing from the collection"
   - `semantic "<the question in plain words>" [--labels ...] [--function ...]` to catch paragraphs and findings that use different wording from your `--text` terms or that the labels missed. Run it at least once per question, unless it says that the collection has no embeddings; then use more `--text` terms instead (synonyms, other spellings). Scores show topical similarity, not agreement, so read each hit before using it. `semantic --like <paper_id>:<pNNN>` finds passages similar to a good hit.

   Search with `--text` as well as labels, because the labels can miss things. Read the hits. Do not assume from the labels alone.

   Use `--function` to target the kind of content the question needs, instead of reading everything:
   - "what did studies find / show" → `--function result,discussion` (the papers' own work)
   - "how is X defined / conceptualised" → `--function definition`
   - "how do studies approach / model X" → `--function method`
   - "what is known from prior work / how is X positioned" → `--function literature,background`
   - "limitations, open questions, research gaps" → `--function limitation,future` (plus `findings --kind gap`)
   A claim that comes from a `literature` paragraph is what the paper *cites*, not what it found. Attribute it that way ("X, citing earlier work, notes…").

   **With notes only:** also run `notes` with the labels, papers and words of the question (`notes --labels ... --min 1`,
   `notes --papers <ids of the papers you cite>`, `notes --text ...`); with only a few notes in total, `notes` alone.
   Each hit shows the paragraph or finding it is about.
3. **Answer** in markdown:
   - Start with the direct answer in 1-3 sentences, then the supporting detail.
   - Every factual claim gets a reference in the form `[paper_id:p012]` or `[paper_id:f03]` (commas for several from one paper: `[paper_id:p012,p014]`). Use only ids returned by the queries.
   - Say how strong the evidence is (number of papers, method, context), and what the collection does **not** cover. Name the gap rather than filling it from general knowledge. If you add general knowledge, mark it clearly as not from the collection.
   - **With notes only:** end with a `## Your notes` section: how the user's relevant notes relate to the answer (where
     they agree or disagree with the literature, open questions they raised, connections they made between papers).
     Cite each note as `[note:paper_id:p012]`, `[note:paper_id:f03]` or `[note:paper_id:paper]` (exactly as `query.py
     notes` prints it). Present them as the user's view ("you noted that..."), never as findings. If no note is
     relevant, say so in one line. The rest of the answer stays exactly as without notes: paper references only.
4. **Save** `data/answers/<YYYY-MM-DD>-<short-slug>.json`:
   ```json
   {"question": "...", "asked_at": "<ISO timestamp>", "answer": "<the markdown answer>",
    "queries": ["the query.py commands you ran"]}
   ```
   With notes, add `"with_notes": true` (the app then shows "uses your notes" on the answer).
   Then run `python scripts/build_db.py` and fix any reference warnings it reports for this answer.
5. **Reply** to the user with the answer in chat as well, and mention that it is saved in the app's Ask tab.
