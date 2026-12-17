---
name: ask-all
description: Ask one question of every labeled paper and show the answers as a column in the app's Papers tab, each with a status and source paragraphs. Use for questions with one answer per paper ("/ask-all which solver does each paper use?", "add a column for sample size"), to answer them for new papers ("/ask-all update"), or to change such a question. For one synthesised answer across papers, use /ask instead.
---

# Ask every paper

Argument: a question, or `update [column id]` to answer existing questions for papers that miss an up-to-date answer.
Columns are stored in `data/columns/<id>.json` and written only through `scripts/columns.py`. Never put them in the labels files.

## New question
1. **Check for overlap**: `python scripts/columns.py list` and the fields in `paper_fields.yaml`. If one already answers the question, say so first.
2. **Define the column** and show it to the user before answering, unless they already approved it:
   - a short name (1-3 words) and an id
   - the type: `text`, `number`, `yesno` or `options` (a fixed list; include "other" when needed). Prefer `options` when the user wants to compare or sort, `text` when the answers are open.
   - a one- or two-line rule: what counts, what does not (the paper's own work or also cited work?), and how to write the value
   `python scripts/columns.py new <id> --name "..." --question "..." --rule "..." [--type options --options "a|b|c"]`
3. **Trial first.** Answer about three to six papers of different kinds, build, and show the user. If the rule turns out unclear, change it with `columns.py edit` (older answers then count as outdated) and redo the trial.
4. **The rest**: say how many papers are left and go on once the user agrees. `python scripts/columns.py todo <id>` lists them. Answers are saved one by one, so an interrupted run continues where it stopped. Work through the papers in this session; use parallel agents only if the user asks for them.

Several new questions can be answered in the same pass over a paper, which costs hardly more than one.

## Answering for one paper
Read the whole `data/extracted/<paper_id>.txt`. Do not answer from search hits, the abstract, the labels or the profile alone: a missed paragraph becomes a false "not reported". Then save:
```
python scripts/columns.py save <id> <paper_id> <<'JSON'
{"status": "stated", "value": "Genetic algorithm; MATLAB", "note": "One line of explanation.", "paragraphs": ["p031", "p044"]}
JSON
```
- `stated`: the paper says it. `inferred`: it is not said in so many words but follows from the cited paragraphs; the note says how.
- `not_reported`: the question fits the paper, but after reading all of it the answer is not there. `not_applicable`: the question does not fit (e.g. a solver in a paper without a model). Both have `"value": null` and a note saying why.
- `paragraphs`: the one to four paragraphs that show the answer best. Open each one again before saving and check that it supports every part of the value. The script checks that they exist, not that they support the answer.
- Never fill a gap from general knowledge of the paper or the method. If one part of the answer is missing (e.g. the solver), give the part that is there and say in the note what is not reported.
- What a paper cites from others is not its own work, unless the rule says otherwise.

## Finish
`python scripts/build_db.py`, fix any `ERROR column` lines, and tell the user: the column name, how many papers got each status, what stands out, and how many papers are still to do. The column is in the Papers tab (click a row to see the full answers) and in its CSV export.

## Update
`python scripts/columns.py list`, then answer the papers in `todo` for the named column, or for all columns in one pass per paper.
