# Changelog

Version of the Lit Review Explorer framework (scripts, app, agents, skills, MCP bundle), kept in
`VERSION`. Project content (taxonomy, papers, data) has its own versions in the YAML files.
Bump MAJOR when existing projects need manual steps after upgrading (say which), MINOR for new
features, PATCH for fixes. Upgrade another project with `python scripts/new_project.py upgrade <folder>`.

## 1.21.5 (2026-12-18)
- README: the new Matrix screenshot has a new file name, so browsers no longer show the old, cached one.

## 1.21.4 (2026-12-18)
- Matrix: papers that are not labeled yet are left out (they had an empty row), and listed above the table.
- A paper without known authors (not labeled, not looked up in OpenAlex) is named after its file, e.g. "Hussein (2021)"
  instead of a cut-off title.
- README: new Matrix screenshot.

## 1.21.3 (2026-12-18)
- README: the library proxy example now shows the commands for PowerShell, Command Prompt and macOS/Linux, and the
  app is described as served on "your own computer" instead of "this PC".

## 1.21.2 (2026-12-18)
- README: before using the library proxy with `discover.py fetch`, check the library's rules; many licences forbid
  automated downloading through it.
- INSTALL.md and `new_project.py update`: the repository is public now, so a failed download no longer suggests that
  it is private. The fallback is the ZIP from the repository page.
- README: small wording fix in "How to install".

## 1.21.1 (2026-12-18)
- README: three screenshots at the top (Paragraphs tab, PDF reader, Matrix), each with a short caption.
- README: the "Install" section is now called "How to install".

## 1.21.0 (2026-12-17)
- Better paragraphs: footnotes, captions, tables and pseudocode no longer end up inside body text. The extractor first
  decides what every text block on a page is (new `scripts/blocks.py`) and joins only body text. Footnotes, tables and
  algorithms are kept as their own paragraphs (`kind: footnote`, `table`, `algorithm`).
- Pages where the rules had to guess are listed in `data/block_review/`. The agent sorts those blocks before labeling
  (step 2b of `/label-paper`). It only decides what a block is and what it continues; the text always comes from the PDF.
- `extract_paragraphs.py --force` no longer replaces the extraction of a labeled paper when its paragraphs would change
  (`--replace-labeled` does). Existing papers keep their paragraphs and labels; only new papers use the new rules.

## 1.20.0 (2026-12-17)
- Fixed: `embed.py` could freeze a laptop. Texts were batched by eight whatever their length, so one long table took
  more than 20 GB of memory. Batches are now sized by text length, memory is given back after each batch, and texts
  that do not fit in the free memory are left out and reported. Same model, and the same vectors and search results.
- `embed.py` runs at low priority on part of the processor (`--fast` uses more), saves every minute so an interrupted
  run continues, shows progress, and does not start when too little memory is free. `--plan` shows the amount of work,
  the expected time and the free memory first. Noise paragraphs are no longer embedded.
- Semantic search is now optional: the agent explains what it costs and asks first. `semantic_search: yes|no` in
  `project.yaml` stores the choice. Existing projects can add this line; without it the agent asks once.

## 1.19.0 (2026-12-17)
- Advice on which model to use: a mid-range model for labeling and `/ask-all` to save usage, the strongest one for
  designing labels, summaries and `/ask`, with Claude and ChatGPT examples (README, "Which model to use?").
- `/label-paper` and `/setup-review` let the user choose the labeling model before the first papers, and use the same
  model for later papers. Before, labeling silently used the model of the chat.

## 1.18.3 (2026-12-17)
- The app, docs and messages speak of "your AI agent" instead of one product: the tool is meant for any AI coding agent
  that can work with files. It has only been tested with Claude Code so far. MCP server 0.4.2 (wording only).

## 1.18.2 (2026-12-17)
- The tool is now licensed under the GNU AGPL, version 3 (`LICENSE`, and a License section in the README).

## 1.18.1 (2026-12-17)
- `/setup-review` follows the order: explain what the review is about, supply your own labels or have them drafted, add
  the papers, try the labels on two or three of them. Own labels are kept as given; the skill only adds ids,
  categories and descriptions. Papers are no longer needed before the labels.
- The setup no longer asks for a research document. Papers listed as `seeds` are called "known paper" in the app.

## 1.18.0 (2026-12-17)
- Install through an AI agent: new `INSTALL.md` with instructions for the agent, and an Install section at the top of
  the README with a prompt to paste. No Git or GitHub knowledge needed.
- `new_project.py create` also works in a folder that already holds documents (PDFs, notes, an AIP sheet). It
  connects an AIP sheet by itself, and still refuses a folder with other things in it or files it would overwrite.
- New `new_project.py update`: downloads the newest version, shows what changed and upgrades the project.
  `--from <file.zip>` uses a downloaded zip, `--dry-run` only shows the changes.
- A virtual environment in `.venv` is used by `open_app.bat`, the app server and the agents when it is there.
- Fixed: a review name or topic with a colon or quote gave a broken `project.yaml`.

## 1.17.0 (2026-12-17)
- New `AGENTS.md`: lets any AI coding agent follow the same instructions (skills, labeling and summary
  agents), with extra checks on labeling quality. Only tested with Claude Code so far.
- README: section on other coding agents. `mcpb/README.md`: how to connect the MCP server to other apps.

## 1.16.0 (2026-12-17)
- New skill `/setup-review`: sets up a new review together with the user. It interviews them about their research,
  drafts `project_context.md`, the labels, the paper profile and (optionally) the search strategy for approval, and
  tries the labels on two or three papers before the rest is labeled. It continues where an earlier run stopped and
  never replaces files that are already filled in.
- New `scripts/check_setup.py`: checks those files for leftover template text and mistakes, such as duplicate ids,
  missing descriptions and search queries OpenAlex would reject. `--counts` shows how many papers each query matches.

## 1.15.0 (2026-12-17)
- The framework can be shared without any project content. `new_project.py export <folder>` writes the framework files
  alone. `create` now works from such a copy: the levels, functions and section types of a new `taxonomy.yaml` come
  from `templates/taxonomy_base.yaml` instead of this project's taxonomy, and it runs before the packages are installed.
- `new_project.py upgrade` no longer silently overwrites framework files that were edited in the project. It stops and
  lists them; `--overwrite` replaces them after a copy to `framework-backup/`. Projects record the installed files in
  `.framework.json`; for older projects without it, every replaced file is backed up.
- `open_app.command`: the macOS/Linux counterpart of `open_app.bat` (not tested on those systems yet).
- Fixed: the paper-labeler was told to suggest labels that matter for one specific topic, in every project. It now
  uses the project's own topic.
- MCP server 0.4.1: the project folder variable is now `LIT_REVIEW_PROJECT_DIR`, and macOS/Linux use `python3`.
  Installed extensions keep working; rebuild and reinstall the `.mcpb` to update.
- README: getting started for new users.

## 1.14.0 (2026-12-16)
- Question columns: one question answered for every labeled paper, shown as a column in the Papers tab. New skill
  `/ask-all <question>` (and `/ask-all update`), which reads each paper in full, and `scripts/columns.py`, which stores
  and checks the answers in `data/columns/<id>.json`. Every answer has a status (stated, inferred, not reported, not
  applicable); stated and inferred answers need source paragraphs, shown as clickable references. Changing the
  question marks older answers as outdated; papers added later show as "not asked yet". Sortable, in full in the paper
  details, and in the papers CSV (value, status, note, source). `build_db.py` leaves out and reports invalid answers.
- BibTeX and RIS: a **BibTeX** button under every paragraph card and in the paper details shows the reference as plain
  text with a copy button; **Export BibTeX** / **Export RIS** in the Papers tab export the listed papers. The citation
  key is the paper id, so it never changes. New `scripts/bibtex.py` does the same on the command line.
- `enrich_openalex.py` stores volume, issue and pages; `--biblio` adds them to papers looked up earlier without
  changing their citation counts.
- Fixed: long texts in the paper details (Papers tab) did not wrap.
- Upgrading: run `python scripts/enrich_openalex.py --biblio` (mostly from the cache), then `python scripts/build_db.py`.

## 1.13.1 (2026-11-30)
- New-project `search.yaml` template: the harvest type filter now includes `conference-paper`, `book-chapter` and
  `preprint`. OpenAlex no longer files proceedings papers as "article", so the old `[article, review]` filter
  silently dropped conference papers. Existing projects: edit `filters.types` in `search.yaml` and re-run
  `discover.py harvest`.

## 1.13.0 (2026-10-08)
- Citation structure of the collection, in the new `scripts/citations.py` (shared by `build_db.py`, `query.py` and
  `discover.py`; `python scripts/citations.py` prints an overview). Links between collection papers come from the
  OpenAlex reference lists (matched on OpenAlex id, DOI or title, so a preprint and its journal version count as one
  paper) and from the PDF reference lists (`references_raw`), searched for the titles of the other papers. The PDF
  fills in papers OpenAlex has no references for; a link found only there is marked "pdf". `build_db.py` writes the
  links to `data.js` (`citations`, and `refs_src` per paper) and notes papers without an OpenAlex reference list.
- `discover.py citers [--min 2] [--refresh]`: works citing the collection (forward citations) from OpenAlex, keeping
  those that cite at least `--min` of its papers, in `data/candidates/citers.json`.
- `discover.py gaps [--min 2] [--top N] [--dry-run]`: works outside the collection linked to at least `--min` of its
  papers (cited by + citing) that are not screened yet. They are added to the candidate pool and written as screening
  batches, after which the usual screen, `rank`, `fetch` and `ingest` steps apply.
- App, new **Graph** tab (d3 7.8.5 from cdnjs, so it needs internet like the PDF reader): the collection's citation
  network with papers placed by year, arrows from citing to cited paper, colour by any profile field, size by
  citations within the collection or in total, zoom and pan, hover to see a paper's links, click for details. PDF-only
  links are dashed; papers without a known reference list have a hollow ring; "Show top gaps" adds the strongest
  outside works. **Lineage** of one paper (also from the paper details, or double-click a node): what it builds on
  (left) and what builds on it (right), 1-3 steps, optionally with its references and citing works outside the
  collection.
- App: the References tab is now **References & gaps**: works your papers cite and works citing your papers, with
  the screening status from `discover.py` (new / in pool / relevant / screened out / core list), a direction filter,
  "linked to at least N of your papers", sorting by number of links, and a **Gaps only** preset. The CSV export has
  the new columns. Paper details get "Citation graph" and "Lineage" links.
- `query.py lineage <paper_id> [--depth 2]` and `query.py gaps [--min 2] [--all]`. MCP server 0.4.0: `get_lineage` and
  `list_gaps` tools (rebuild and reinstall the `.mcpb`).
- Upgrading: run `python scripts/discover.py citers` (about 60-80 cached OpenAlex requests for ~60 papers), then
  `python scripts/build_db.py`.

## 1.12.0 (2026-10-07)
- Your notes in /ask and topic summaries, only on request: `/ask --with-notes <question>` and
  `/summarize-topic <label> --with-notes` (or saying "use my notes"). The answer or summary stays based on the papers
  and ends with a separate "Your notes" section; notes are never used as evidence for what a paper says. Notes are
  cited as `[note:paper_id:p012]` / `[note:paper_id:paper]`, shown in the note colour in the app (click opens the note
  with its paragraph), and the file gets `"with_notes": true` (badge "uses your notes" in the Ask and Topics tabs).
- `build_db.py` checks note references and warns when a cited note was edited or deleted after the answer or summary
  was written (also shown as a badge); `/summarize-topic stale` treats such summaries as stale.
- `query.py notes`: `--labels`/`--min`/`--mode` filters (notes on paragraphs and findings with those labels, paper
  notes on papers that have them), prints each note as a citable `[note:...]` reference with the start of the
  paragraph or finding it is about.
- Updated: ask and summarize-topic skills, topic-synthesizer agent, CLAUDE.md, README.

## 1.11.0 (2026-10-07)
- App, PDF reader: search in the PDF text from the toolbar (Ctrl+F; Enter / Shift+Enter for next / previous; Esc
  clears). Matching ignores capitals, accents, spaces, punctuation and line-break hyphens; all hits are highlighted
  and the current one stands out, with a "3 / 17" counter. The Contents tab shows the number of hits per section.
  Within a line, highlight edges are estimated from character counts, so they can be a few letters off.

## 1.10.0 (2026-10-07)
- App, PDF reader: a sidebar (☰, remembered) with two tabs.
  - **Contents**: the paper's sections from its outline (number, title, subsections indented); click to jump; the
    section being read is highlighted; badges count your notes and label matches per section. Papers without an
    outline show the PDF's own bookmarks.
  - **Labels**: the label list of the Paragraphs tab for this paper (counts per label, minimum importance, match
    any/all, Ctrl-click for more). Matching paragraphs are shaded on the page (darker = more important), with a list
    and ↑ ↓ to step through them. The selection starts empty each time a PDF opens.
- Hovering a paragraph on the page shows its section, function and labels.

## 1.9.0 (2026-10-07)
- App, PDF reader: write notes in the reader. Hovering a paragraph on the page outlines it (also across two
  columns) with a "+ note" button that opens the note editor in the notes column at that paragraph; it saves to that
  paragraph like the Note buttons in the app. Notes in the column have Edit and Delete, "+ Paper note" at the top
  writes the paper note, and the "Note on…" menu in the toolbar picks any paragraph by page for the few the outline
  cannot find (formulas, odd fonts). Hovering a note, its marker or its paragraph outlines all three. Closing the
  reader with an unsaved note asks first. Paragraph outlines come from matching the extracted text in the PDF.js
  text of each page; no re-extraction needed.
- App: a dialog opened from inside the reader (e.g. a save error) shows on top of it; opening a PDF closes an open
  dialog.

## 1.8.0 (2026-10-07)
- App, PDF reader: the pages of the paper now run under each other in one scrolling view instead of one page at a
  time (pages are drawn as they come near the view; ‹ › and the arrow keys still jump a page, and the counter
  follows the scroll position). Zoom keeps your place.
- App, PDF reader: your notes on the paper are shown in a column to the right of the pages: the paper note at the
  top, each paragraph note at the height of its paragraph (a finding note at its first paragraph), with a marker on
  the page where that paragraph starts. The position is found by matching the paragraph text in the PDF; if it
  cannot be found the note goes to the top of the paragraph's page. "My notes" in the toolbar hides the column,
  and "show" on a note closes the reader and opens that paragraph or finding in the app.

## 1.7.3 (2026-10-06)
- `discover.py status` (also run at the end of `rank` and `ingest`) marks a core-list candidate "in collection" once
  it has a labels file (by id or DOI). Before, the status only changed on a re-rank, so labeled papers kept showing
  "pdf ready" in the Candidates tab. Collection DOIs written as https://doi.org/... URLs now match too.

## 1.7.2 (2026-10-05)
- `extract_paragraphs.py`: only the last "References" heading in a paper starts the reference list. An earlier
  one (typically a "References" column header in a table) no longer cuts off the rest of the paper. Paragraph ids
  of papers without such a table are unchanged; affected papers gain their missing paragraphs at the end.
- `enrich_openalex.py`: the title search strips punctuation that OpenAlex rejects (a title like "A* for ..." gave
  HTTP 400), and a failed request skips that paper instead of stopping the whole run.

## 1.7.1 (2026-10-05)
- Merged back the fixes and features of the 1.0.4, 1.2.0 (library proxy) and 1.2.1 releases of the other line of
  this framework, which 1.3.0-1.7.0 did not include:
  - `serve.py` binds its port exclusively (SO_EXCLUSIVEADDRUSE on Windows), moves to the next free port when it
    is taken, and with `--open` opens the browser on the port it got; `open_app.bat` uses `--open`.
  - `discover.py fetch`: the user's EZproxy-style library proxy as last source (`LIBPROXY_URL`, `LIBPROXY_COOKIE`,
    optional `LIBPROXY_DOMAIN`, `LIBPROXY_DELAY` default 10 s); login pages are reported separately.
  - `extract_paragraphs.py` no longer crashes on a text block without lines (scanned/OCR'd PDFs).

## 1.7.0 (2026-10-03)
- App, Paragraphs tab: the "Paragraph function" filter on the left is replaced by a "Section type" filter
  (abstract, introduction, literature review, method, case, results, discussion, conclusion, appendix, other),
  with counts per type. Clicking the blue section tag on a card shows only that section type. The function tag
  on cards stays but no longer filters; `query.py --function` and the MCP `functions` filter are unchanged.

## 1.6.0 (2026-10-03)
- Section outline per paper: every paragraph now knows the section it sits in, with the full section number
  (`3.2.1`), title and section type (abstract, introduction, literature, method, case, results, discussion,
  conclusion, appendix, other; defined under `section_types` in `taxonomy.yaml`, taxonomy v0.6).
- The paper-labeler writes the outline as `sections` in the labels file (number, title, type, `starts_at`
  paragraph), using the PDF bookmarks, the detected headings and the PDF itself. Partial relabel: `Only: sections`.
- New `scripts/sections.py`: resolves the outline for `build_db.py` and `query.py`, and guesses one from the
  detected headings when a paper has no `sections` yet (headings that match no PDF bookmark, such as bold table
  headers, are dropped; types come from keyword rules). `python scripts/sections.py <id>` prints bookmarks, the
  current outline and a compact paragraph list for the labeler.
- `extract_paragraphs.py` stores the PDF bookmarks; `--bookmarks [ids]` adds them to existing extractions
  without re-splitting, so paragraph ids stay the same.
- App: paragraph cards start with the section number and type in bold blue (e.g. "3.2.1 · Results"; hover for
  the title, and a note when it is still the automatic guess). Finding cards show the section of their first
  supporting paragraph. The section title on cards comes from the outline.
- `build_db.py` validates `sections` and warns when a paper has none. `query.py paragraphs|semantic --section
  results,discussion` filters by section type and prints "§3.2.1 Title [results]". MCP server 0.3.0: the same
  in its output and a `section_types` filter on `search_paragraphs`.
- Upgrading: copy the `section_types` block into `taxonomy.yaml` (defaults are used without it), run
  `python scripts/extract_paragraphs.py --bookmarks`, then relabel papers with `Only: sections` and rebuild.

## 1.5.1 (2026-10-02)
- App: the cites and cites/year on cards are shown in blue instead of grey.

## 1.5.0 (2026-10-02)
- App: paragraph and finding cards show the paper's citations and citations per year ("cites", "cites/year")
  next to the AIP badge in the top right. Cites/year uses the `discover.py` formula: citations divided by years
  since publication (+0.5) at the OpenAlex fetch date, stored as `metrics.cites_per_year` by `build_db.py`.
- Sorting paragraphs "by importance" now breaks ties by AIP, then cites/year, then total cites.
- Papers tab: sortable Cites/year column, also in the papers CSV.

## 1.4.0 (2026-10-02)
- App: paragraphs sorted "by importance" now break ties by journal AIP (highest first, unknown last) before
  paper and document order.

## 1.3.0 (2026-10-02)
- Journal AIP scores: set `aip.file` in `project.yaml` to an AIP xlsx (overview sheet with ISSN, title and an
  AIP column per year). New `scripts/aip.py` reads it with a streaming parser (no extra packages) and caches it
  in `data/aip.json`; each paper gets the AIP of the latest year with a value, matched on ISSN-L, the journal's
  other ISSNs (eISSN via the latest year sheet), then the journal title. `build_db.py` notes papers without a score.
- App: AIP badge in the top right of paragraph and finding cards (green >= `aip.green`, yellow >= `aip.yellow`,
  red below, purple ? if unknown; hover for journal and year), a sortable AIP column in the Papers tab and
  `aip`/`aip_year` in the papers CSV.
- `enrich_openalex.py` also stores each journal's full ISSN list.
- Upgrading: add the `aip:` block to `project.yaml` (see `new_project.py`), then run `python scripts/build_db.py`.

## 1.2.0 (2026-10-02)
- Your own notes on papers, paragraphs and findings, stored in `data/notes/<paper_id>.json` (never touched by
  labeling). Paragraph and finding cards get **Add note** and **Add paper note** buttons, which turn into
  **Note ✓** / **Paper note ✓** once a note exists and open it under the card. **Show my notes** opens all notes
  under the cards (a paper note once per paper). New **Notes** tab with search, paper and label filters, and
  Markdown/CSV export; "only … with a note of mine" filters; search also matches note text. Paper notes can also
  be edited in the Papers tab details.
- `serve.py`: `POST /api/note` saves a note and rewrites `app/notes.js` (no rebuild). `build_db.py` writes
  `app/notes.js` too and warns about notes on paragraphs or findings that no longer exist.
- `query.py notes`, and MCP tool `list_notes` (bundle 0.2.0: rebuild and reinstall the `.mcpb`).
- Upgrading: restart the app server (close the "Lit review server" window, run `open_app.bat` again), then run
  `python scripts/build_db.py` once.

## 1.1.0 (2026-09-30)
- App: new Years tab with a histogram of papers by publication year (labeled vs. not yet labeled),
  following the paper filters and search; clicking a bar opens the Papers tab filtered to that year.

## 1.0.3 (2026-09-30)
- `discover.py ingest`: title matching failed on many PDFs because `difflib` autojunk discarded
  spaces and common letters in the page text; autojunk is now off. DOI matching now strips the
  `https://doi.org/` prefix, so a DOI printed on the first page is recognised.

## 1.0.2 (2026-09-30)
- `discover.py rank`: works that OpenAlex types `conference-paper` (often without a source type) are
  now eligible for the core list, under the same `conference_min_percentile` gate as conference
  articles. Previously they were silently excluded.

## 1.0.1 (2026-09-30)
- `new_project.py create`: the default extension name uses at most the first four words of the topic.

## 1.0.0 (2026-09-30)
- First versioned release: extraction, paragraph labeling with functions, findings and profiles,
  OpenAlex enrichment, local semantic search, topic summaries, /ask, paper discovery, browser app
  and MCP bundle.
- The research topic now lives in `project.yaml` (read by the agents, `embed.py`, the app title and
  `build_mcpb.py`), so the framework files are identical across projects.
- `scripts/new_project.py` creates an empty project or upgrades an existing one.
- The app shows the framework version in the header.
