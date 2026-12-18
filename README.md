# Lit Review Explorer

Label every paragraph of each paper with topics and importance levels, extract findings and a structured profile per paper, pull citation data from OpenAlex, and browse all of it in one app, together with your own notes.

![Paragraphs tab](https://github.com/JeroenLaarman/lit-review-explorer/raw/main/docs/screenshots/paragraphs.png)
**Find what papers say about a topic.** Pick one or more labels, a minimum importance and the part of the paper (here: discussion sections). Every paragraph shows its section, labels, citation counts and journal score, with a link to the page in the PDF.

![PDF reader](https://github.com/JeroenLaarman/lit-review-explorer/raw/main/docs/screenshots/pdf-reader.png)
**Read the paper with your labels on the page.** The PDF reader shades the paragraphs that match the selected labels (darker = more important) and lets you step through them or jump to a section.

![Matrix tab](https://github.com/JeroenLaarman/lit-review-explorer/raw/main/docs/screenshots/matrix-2.png)
**See which papers cover which topics.** The matrix counts the labeled paragraphs per paper and label; click a cell to read them.

<sub>Screenshots from an example review. Paragraph text shown is from open-access papers under CC BY: Deng et al. (2021) and Madubuike et al. (2022), ITcon; Sacks et al. (2020), Data-Centric Engineering.</sub>

## How to install
**The easiest way is to let your AI coding agent install it.** The agent downloads the tool, sets it up and helps you start your review.

You can use any AI coding agent that can work with files on your computer, such as Claude Code, Codex, Gemini CLI, OpenCode or Cursor. So far it has only been [tested with Claude Code](#which-ai-agents-work). A chat website cannot install or run it.

1. Make a new, empty folder for your review.
2. Optional: put documents in the folder that help.
   - The Excel sheet with journal scores (AIP) from your university library. The app then shows a score for each paper's journal.
   - PDFs of a few papers you want to review. You can always add more later.
3. Open that folder in your AI agent (such as Claude Code or Codex) and paste this:

   > Install this literature review tool in this folder: https://github.com/JeroenLaarman/lit-review-explorer
   > Read INSTALL.md in that repository and follow it.

The agent asks for a name and topic for your review, and asks permission before it installs anything. Then you set up your review together:
1. You explain what your literature review is about. A few sentences are enough.
2. You give your own labels (the topics you want to find in the papers), or let the agent draft them for you to approve.
3. You add your papers. The agent tries the labels on two or three of them first, so you can adjust the labels before it does the rest.

You can say more in the first message, for example:

> Install this literature review tool in this folder: https://github.com/JeroenLaarman/lit-review-explorer
> Read INSTALL.md in that repository and follow it. My review is about heat stress in cities and what cities do against it. Draft the labels for me so I can confirm or change them afterwards. My papers and the AIP sheet from my library are in this folder. Start the setup when the installation is done.

**Updating:** open the folder in your agent and say "update the tool". Your papers, labels and notes stay as they are.

**Papers, privacy and cost.** The text of your papers is sent to the provider of your AI agent (for example Anthropic or OpenAI) when they are labeled. Check that your university's rules on AI tools and its library licences allow this. Labeling many papers uses a lot of your AI subscription's allowance, so start with a few and consider a [cheaper model for the labeling](#which-model-to-use). The project folder contains the full text of your papers (`papers/`, `data/`, `app/data.js`), so don't put it in a public repository.

### Installing by hand
You need [Python](https://www.python.org/downloads/) 3.10 or newer. Download this repository (green **Code** button → Download ZIP, or `git clone`), and keep it apart from your reviews.
```
python scripts/new_project.py create "../My review" --name "My lit review" --topic "your topic"
cd "../My review"
python -m pip install -r requirements.txt
```
On macOS and Linux, use `python3` and a virtual environment in the project folder: `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r requirements.txt`. The app and the agents use `.venv` when it is there.

Then open the project folder in your AI agent and run `/setup-review`. You can stop at any time; running it again continues where you were. To do it without the agent, fill in `project_context.md`, `taxonomy.yaml` (roughly 20-60 labels), `paper_fields.yaml` and `search.yaml` yourself, and check them with `python scripts/check_setup.py`. Put your PDFs in `papers/` and run `/label-paper all`. Semantic search is optional and heavy for a laptop, see [Semantic search](#semantic-search-optional).

## Commands (in your AI agent)
| Command | What it does |
|---|---|
| `/setup-review` (or one part: `context`, `labels`, `fields`, `search`, `pilot`) | set up a new review: what it is about, your own or drafted labels, papers, trial on 2-3 papers; optionally a search strategy |
| `/label-paper papers/x.pdf` (or `all`) | extract → label paragraphs + findings + profile → OpenAlex lookup → rebuild app |
| `/summarize-topic <label>` / `stale` / `all` | write or refresh cited topic summaries (Topics tab); add `--with-notes` to include your notes |
| `/ask <question>` | answer a question from the collection with references; saved in the Ask tab; `/ask --with-notes <question>` (or "use my notes") adds your notes |
| `/ask-all <question>` / `update` | answer one question for every paper, with sources; shown as a column in the Papers tab. `update` fills in papers added later |

## Which AI agents work?
Any AI coding agent that can read files and run commands on your computer should work, because the instructions are plain text files that every agent can follow. **So far the tool has only been tested with Claude Code.** If you use another agent:
- Most read [AGENTS.md](AGENTS.md) by themselves. If yours does not, start with: "Read AGENTS.md and follow it."
- Use the same commands. If your agent rejects the slash, leave it out: "label-paper papers/x.pdf".
- Label one paper first and check it in the app. The scripts catch missing paragraphs and unknown labels, not poor judgement.
- Label all papers in a review with the same model (see [Which model to use?](#which-model-to-use)). `labeled_by` in `data/labels/<id>.json` shows which one made the labels.

The app, the citation data, the semantic search and the paper search and download are ordinary scripts and need no AI agent.

## Which model to use?
Labeling uses the most of your allowance by far, because the model reads every paragraph of every paper. It is also the most repetitive step, with clear instructions. So you can save a lot by labeling with a mid-range model and keeping the strongest one for the steps where judgement matters more.

| Step | Kind of model | Claude | ChatGPT (Codex) |
|---|---|---|---|
| Designing the labels, topic summaries, `/ask` | the strongest you have | Opus | Astra |
| Labeling papers, `/ask-all` | mid-range | Sonnet | Sol or Terra |
| Not recommended for labeling without checking carefully | the smallest | Haiku | Luna |

Model names change often; for other providers, pick the same kind of model. This is advice, not a test result: we have not yet compared how well different models label. So check it yourself when you try your labels on the first two or three papers, and use a stronger model if too many labels are wrong.

- **How:** tell your agent, for example "label the papers with Sonnet". Agents that can start helper agents with another model do that; otherwise switch the model of the chat before you start labeling, and back afterwards. If you don't choose, labeling uses the same model as your chat.
- **Use one model for all labels in a review**, because models judge importance differently. Choose it during the trial, not halfway.

## Semantic search (optional)
**This step is heavy for a laptop.** It runs an AI model on your own computer. Expect roughly one to five minutes per paper, and have at least 3 GB of memory free. Your agent tells you beforehand how long it takes and asks whether to do it now, later or not at all. It runs at low priority so you can keep working, and you can stop it at any time: the next run continues. Without it, everything works except searching by meaning and the **Similar** button. To change your choice, set `semantic_search: yes` or `no` in `project.yaml`.
- `python scripts/embed.py --plan` shows how much there is to do and the free memory, without starting.
- If your laptop gets slow: close other programs, or let it run when you don't need the computer. `--fast` uses more of the processor.
- It does not start when too little memory is free, and leaves out very long passages (usually tables) that don't fit; it says so.

`python scripts/embed.py` embeds every paragraph (except noise) and finding with a local model (Qwen3-Embedding-0.6B, int8, ~1.1 GB, downloaded once into `~/.cache/fastembed`, offline after that). Then `python scripts/query.py semantic "your question"` ranks passages by meaning, with the usual `--labels`/`--function`/`--papers` filters, and `--like paper_id:p012` finds similar passages. It sits beside the labels and does not replace them. /ask and the topic summaries use it automatically. In the app, the **Similar** button under each paragraph lists the most similar paragraphs (up to 25 from other papers and 10 from the same paper, precomputed by `build_db.py`).

## Finding papers (core list)
`search.yaml` defines the OpenAlex queries (grouped into themes), the screening criteria and the ranking. The steps:
```
python scripts/discover.py harvest                 # pull candidates from OpenAlex
python scripts/discover.py screen-export --per-theme 40   # batches for your AI agent to screen (title + abstract)
python scripts/discover.py rank                    # core list: relevant, influential, balanced per theme
python scripts/discover.py fetch --top 10          # download open-access PDFs (+ library proxy, see below)
python scripts/discover.py ingest                  # after you saved PDFs into papers/inbox/
python scripts/discover.py citers                  # works citing your papers (forward citations, for the gap finder)
python scripts/discover.py gaps --min 2            # unscreened works linked to >= 2 of your papers -> screening batches
```
**Gap finder.** Once you have papers, the works around them show what is missing: works cited by several of your papers (backward) and works citing several of them (forward, fetched by `citers`). `gaps` takes those that are not screened yet, adds them to the pool and writes screening batches; screen them like the others, then `rank`, `fetch` and `ingest`. The **References & gaps** tab shows the same list with its screening status (**Gaps only** button), and `python scripts/query.py gaps` prints it.

**Library proxy.** If your university gives access through an EZproxy-style proxy, `fetch` can use it for papers that are not open access. **Check your library's rules first.** Many library licences forbid automated or bulk downloading through the proxy, even when it is slow, and a publisher can block the whole university when it detects it. If yours does, leave the proxy out: `fetch` then puts those papers on the manual-download list. Log in to the proxy in your browser, open the browser dev tools, copy the proxy's session cookie (Application/Storage → Cookies, usually named `ezproxy`), and set two environment variables in the terminal where you run `fetch`:
```
# Windows (PowerShell)
$env:LIBPROXY_URL = "https://login.ezproxy.youruni.edu/login?url="
$env:LIBPROXY_COOKIE = "ezproxy=AbC123..."

# Windows (Command Prompt)
set LIBPROXY_URL=https://login.ezproxy.youruni.edu/login?url=
set LIBPROXY_COOKIE=ezproxy=AbC123...

# macOS and Linux
export LIBPROXY_URL="https://login.ezproxy.youruni.edu/login?url="
export LIBPROXY_COOKIE="ezproxy=AbC123..."
```
`LIBPROXY_URL` is the proxy's login prefix (the DOI link is appended), or a template containing `{doi}` or `{url}`. The cookie is only sent to hosts under the proxy's domain (override with `LIBPROXY_DOMAIN`). Requests through the proxy are spaced 10 seconds apart (`LIBPROXY_DELAY`), because publishers can block a whole university's access when they detect bulk downloading, so fetch in modest batches. When the session expires, `fetch` says so and skips the proxy for the rest of the run. Log in again, update the cookie, and run it again.
The **Candidates** tab shows the ranked list with each paper's status. For papers marked *manual download*, open the DOI link (university access), save the PDF into `papers/inbox/` under any name, and run `ingest`. Then run `/label-paper all`.

## Browsing
Double-click **`open_app.bat`** (macOS/Linux: `open_app.command`), and refresh after new data. It serves the app on your own computer only (127.0.0.1), which lets "Open PDF" show the page inside the app. `app/index.html` also works directly, but then PDF links are left to the browser. The tabs are:
- **Paragraphs**: filter by labels and minimum importance, by **section type** (where in the paper the paragraph sits: abstract, introduction, literature review, method, case, results, discussion, conclusion, …), text, paper, and paper details (year, journal, citations, method, country…). Example: *digital twin + Results* lists what papers report about digital twins in their results sections. The first thing on each paragraph card, in bold blue, is the section it comes from: its full number and section type (e.g. **3.2.1 · Results**, hover for the title, click to filter on that type); finding cards show the section of their first supporting paragraph. The paragraph function (definition, literature, method, result, …) is still shown as a tag on each card, and `query.py --function` still filters on it. Under each paragraph: **Similar** (most similar paragraphs) and **Delete** for nonsense paragraphs (asks for confirmation, marks it as noise in the labels file and rebuilds; tick "show noise paragraphs" and click **Restore** to undo). Deleting needs the server from `open_app.bat`.
- **My notes**: under every paragraph and finding, **Add note** writes a note on that paragraph or finding and **Add paper note** one on the whole paper. Once a note exists the button says **Note ✓** / **Paper note ✓** and opens it under the card. **Show my notes** (above the list) opens all notes under the cards; a paper note shows once, at the top when you read one paper, otherwise under that paper's first card. Notes take light Markdown and references like `[paper_id:p012]`, are saved in `data/notes/` (labeling never touches them) and need the server from `open_app.bat` to edit. Search also matches note text, and "only … with a note of mine" filters to annotated items.
- **PDF reader** (every "Open PDF" / "PDF" link, with the server from `open_app.bat`): all pages in one scrolling view; ‹ › and the arrow keys jump a page. **Search** in the toolbar (Ctrl+F; Enter / Shift+Enter for the next / previous hit) ignores capitals, accents and line-break hyphens. The **sidebar** (☰) has two tabs. **Contents** lists the paper's sections (click to jump; the current one is highlighted; badges count your notes, label matches and search hits per section). **Labels** works like the Paragraphs tab: select labels (Ctrl-click for more) and minimum importance, and the matching paragraphs are shaded on the page (darker = more important), with a list and ↑ ↓ to step through them. Hover a paragraph for its section, function and labels. On the right, **your notes** sit next to their paragraphs; hover a paragraph and click **+ note** to write one, or use **Note on…** in the toolbar. Paragraph positions are found by matching the extracted text in the PDF, which works for almost all paragraphs.
- **Findings**: an evidence table of results, claims, recommendations and gaps, with values and context. Export to CSV.
- **Papers**: one structured row per paper (profile + citation metrics), sortable. Click a row for details. Export to CSV, BibTeX or RIS (the papers listed at that moment). Your `/ask-all` questions are the columns on the right, with a blue heading (hover for the question): each answer has its source paragraphs, and is marked when it is inferred or when the question changed since.
- **BibTeX**: the button under each paragraph and in the paper details shows the paper's reference as plain text. The citation key is the paper id. `python scripts/bibtex.py --out refs.bib` writes all of them.
- **Topics**: per-label summaries of the state of knowledge. Click a reference to see the paragraph.
- **References & gaps**: works your papers cite and works citing your papers, with citation counts, journal indicators and where each stands in `discover.py` screening. **Gaps only** lists the works linked to at least 2 of your papers that are not in the collection and not screened yet.
- **Graph**: the citation network of your collection (who cites whom, papers placed by year, coloured by a profile field such as relevance or metric). Hover a paper to see its links, click for details, scroll to zoom. "Show top gaps" adds the strongest works outside the collection. **Lineage** (choose a paper under Show, double-click a node, or use the link in the paper details) lays out what one paper builds on and what builds on it, up to 3 steps. Links come from the OpenAlex reference lists and, for papers OpenAlex has no references for, from the PDF reference list (dashed). `python scripts/query.py lineage <paper_id>` prints the same.
- **Ask**: saved answers from `/ask`. Answers written with `--with-notes` carry a "uses your notes" badge and end with a separate **Your notes** section; your notes are never used as evidence for what a paper says. Note references (✎, in the note colour) open the note.
- **Notes**: all your notes grouped by paper, with the paragraph or finding they belong to. Filter by text, paper or label; export to Markdown or CSV. `python scripts/query.py notes` lists them on the command line.
- **Matrix**: papers × labels heatmap. **Taxonomy**: the label and field definitions, plus labels the agent suggested.

## Using the collection outside this folder (MCP bundle)
`python scripts/build_mcpb.py` builds `dist/<mcp_name>.mcpb` (name from `project.yaml`). In Claude Desktop, install it under Settings → Extensions (drag it in) and point it at this project folder. Other apps that support MCP can use the same server without the bundle. Your AI can then search the paragraphs, findings, paper profiles, topic summaries and references from any conversation. Details in [mcpb/README.md](mcpb/README.md).

## Journal quality
From OpenAlex (free): **2-yr mean citedness** (comparable to an impact factor) and the journal **h-index**. For each paper: citation count, **FWCI** (field-weighted citation impact; 1.0 = world average) and its citation percentile. Citation counts change over time; refresh with `python scripts/enrich_openalex.py --refresh`.

**Journal AIP** (aggregate impact percentile, 0-100, from a JCR-based xlsx such as the one many universities use to rank journals): set `aip.file` in `project.yaml`. `build_db.py` gives each paper the AIP of the latest year that has a value (matched on ISSN, then journal title; `python scripts/aip.py` lists the matches). The xlsx is read once and cached in `data/aip.json`. Paragraph and finding cards show a badge in the top right: green at or above `aip.green` (default 75), yellow at or above `aip.yellow` (50), red below, purple **?** when the journal is not in the list. The Papers tab has a sortable AIP column, also in the CSV export.

## Version and new projects
The framework version is in `VERSION` (shown in the app header); changes are listed in `CHANGELOG.md`. The research topic is set in `project.yaml`; everything else in `scripts/`, `app/`, `.claude/` and `mcpb/` is shared between projects.
```
python scripts/new_project.py create "C:/path/New review" --name "New lit review" --topic "your topic"
python scripts/new_project.py upgrade "C:/path/New review"     # later: bring it up to this version
python scripts/new_project.py export "C:/path/framework"       # only the framework, to share it
```
`create` copies the framework and makes empty `taxonomy.yaml` (levels and paragraph functions kept, no labels), `paper_fields.yaml`, `search.yaml`, `project_context.md`, `papers/` and `data/`. `upgrade` copies only framework files and never touches the project's taxonomy, papers or data. If you edited framework files in the project, it stops and lists them; `--overwrite` replaces them after copying yours to `framework-backup/`. `--dry-run` shows what would change.

To get a new version, run `python scripts/new_project.py update` in your project (or tell your agent "update the tool"). It downloads the newest version, shows what changed and runs `upgrade`. `update --from <file.zip>` does the same from a zip you were sent.

## Fine-tuning
- Labels: edit `taxonomy.yaml` and bump `version`. For new labels, ask your agent for a partial relabel (`Only: labels=<id>`); there's no need to redo papers.
- Profile fields: edit `paper_fields.yaml`, then do a partial relabel with `Only: profile`.
- A single wrong label: use "Copy ref" in the app and tell your agent, e.g. `greif-2020-digital-twins:p012 should be delivery-scheduling 3, not 2`.
- Bad paragraph splitting: look at `data/extracted/<id>.txt` and ask your agent to sort the blocks of the bad pages (step 2b of `/label-paper`), or to tune the rules in `scripts/blocks.py`. Do this before labeling: it changes the paragraph numbers.

## License
Copyright (C) 2026 Jeroen Laarman. The tool is free software under the [GNU Affero General Public License, version 3](LICENSE) (AGPL-3.0-only): you may use, change and share it. If you share a changed version, or let others use one over a network, you must make its source code available under the same license. It comes without any warranty.

The license covers the tool, not your own work: your papers, labels, notes, summaries and answers are not affected by it.
