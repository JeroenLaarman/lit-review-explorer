---
name: setup-review
description: Set up a new literature review project with the user - interview them about their research, then write project_context.md, the labels in taxonomy.yaml, the paper profile in paper_fields.yaml and optionally the search strategy in search.yaml, and try the labels on two or three papers. Use when a project has no labels yet, when the user asks to set up or start their review, or asks for help designing their labels or search strategy.
---

# Set up a review

Argument (optional): a file describing the research (proposal, research plan, draft chapter), or one part to do: `context`, `labels`, `fields`, `pilot` or `search`.

The user knows their field; you know how this tool works. They may never have used Claude Code or a terminal, so explain in plain words and run the commands yourself. The labels decide what they can find later, so they approve every file before it is written. Work through the steps in order and finish one before starting the next.

## 0. Where are we?
Run `python scripts/check_setup.py`. It shows which files are ready, so an interrupted setup continues at the first `TODO`.
- **"No project.yaml"**: this is the framework copy. Ask for a name, a topic (it completes "a literature review on ...") and a folder next to this one. Run `python scripts/new_project.py create "<folder>" --name "..." --topic "..."`, ask the user to open that folder in Claude Code and run `/setup-review` there, and stop.
- **Packages missing**: run `python -m pip install -r requirements.txt` after telling the user what it installs. If `python` is not found on macOS or Linux, follow "Getting started" in `README.md`.
- **Papers already labeled, or a file already filled in**: never replace it. Ask what they want to change and edit only that. Label ids that are in use stay the same (see "After taxonomy / field changes" in the label-paper skill).

In a first setup, say in two or three sentences what will happen: a short interview, a draft of the labels, a trial on two or three papers, and optionally a search for more papers. Say also that the text of their papers is sent to Claude when labeling, and that they should check their university's rules on AI tools and library licences first.

## 1. Interview
First ask whether they have something written: a proposal, research plan or draft. Read it, and ask only what it does not answer. Ask at most four questions at a time, and no more than two rounds:
1. What is the review for (thesis chapter, systematic review, related-work section), and what question should it answer?
2. What is in scope, and what nearby work is out?
3. What do they want to look up or compare across papers later? For example "which methods were used for X" or "what effects of Y were reported". These questions matter most for the labels.
4. Which papers do they consider essential, and do they already have PDFs?

Do not fill gaps with guesses. If they don't know yet, write it down as an open question.

## 2. `project_context.md`
Write one page in the user's own terms: aim, research questions, scope (in and out), what the review should deliver, and open questions. Keep it factual, because the screening and the summaries rely on it. Show it, adjust it, then save it. If the topic turned out different, change `topic` in `project.yaml` as well.

## 3. Pilot papers
Ask for two or three PDFs in `papers/` that differ from each other (for example one method paper, one empirical study, one review). Run step 1-3 of the label-paper skill on them (rename, extract, check the extraction). Read the extracted texts before drafting labels, so the labels fit how the field writes.
Without PDFs, draft the labels from the interview, say that they are untested, and do step 6 first.

## 4. Labels: `taxonomy.yaml`
Change only `categories` (and `version`); levels, functions and section types are shared by all projects.
- Start from the questions of interview item 3: each one should be answerable by filtering on one or two labels.
- Aim for 20-40 labels in 4-8 categories. More can be added later with a partial relabel, which is cheaper than starting with too many.
- A label is a **topic** a paragraph can be about. Leave out what is recorded elsewhere: the kind of content (results, definitions, limitations: paragraph functions), the place in the paper (section types), and facts about the whole paper (method used, country, data: `paper_fields.yaml`). A method is a label only if the user wants to find paragraphs *about* that method.
- Leave out a label that would fit nearly every paragraph, such as the review topic itself, and one that would fit almost none.
- The description decides how well the labeling works. Say what counts, with the terms authors use, and for neighbouring labels what belongs to the other one ("... Forecasting demand itself is `demand-forecasting`").
- Ids are short kebab-case (`demand-forecasting`) and stay the same once used.

```yaml
categories:
  - name: Demand
    labels:
      - id: demand-forecasting
        name: Demand forecasting
        description: Predicting future demand, such as time-series models, machine learning forecasts and forecast accuracy. Using a given forecast in a planning model is `inventory-planning`.
```

Show the draft as a table (category, label, what it covers). Name the pairs you were unsure about and ask the user about those: which labels are missing, which would they never filter on, which should be split or merged? Save after their approval and run `check_setup.py`.

## 5. Paper profile: `paper_fields.yaml`
Keep the standard fields. Adapt the `relevance` description and the `methods` options to the field, and add two to five fields for what they want to compare in a table with one row per paper. Use `enum` or `list` with `options` for things to filter on, `text` for the rest. Show the changes, save after approval, and run `check_setup.py`.

## 6. Search strategy (optional): `search.yaml`
Do this when the user wants to find papers; otherwise skip it and say it can be done later with `/setup-review search`.
- 4-8 themes, each with one to three queries, following the parts of the research question. Queries search title and abstract: quoted phrases with AND / OR / NOT, no wildcards and no commas. Include the synonyms different fields use.
- Known papers go under `seeds` by DOI, or by exact title. Never make up a DOI; use only those the user gave or that are in the papers.
- Write `include` and `exclude` as rules someone else could apply to a title and abstract.
- `python scripts/check_setup.py --counts` shows how many papers each query matches. `per_query` (default 120) takes only the most-cited ones, so narrow a query with many thousands of matches and widen one with only a handful. Show the counts to the user.
- Check that the quotas under `ranking` fit the number of themes (`check_setup.py` warns).

After approval, offer to run `python scripts/discover.py harvest`. The steps after it are in `README.md` under "Finding papers".

## 7. Try the labels
Tell the user that labeling reads every paragraph and uses part of their Claude allowance, and that this trial shows how much one paper takes. After their OK, follow the label-paper skill for the pilot papers. Then check the result:
- `python scripts/query.py labels`: labels on no paragraph, and labels on a large share of them.
- Labels that often appear together, which may be one label or need a clearer border.
- The labelers' suggested labels and unclear definitions.

Ask the user to open the app (`open_app.bat`, on macOS/Linux `open_app.command`), and give them five to ten paragraphs to judge, as `<paper_id>:<pNNN>` with the labels they got and why you doubt them. Include a few that look right.

Change the descriptions or labels where they disagree, and bump `version`. Update the pilot papers with a partial relabel (`Only: labels=<ids>`). One or two rounds are enough. A label that is unused in three papers can still be useful, so let the user decide.

## 8. Finish
Run `python scripts/check_setup.py` and `python scripts/build_db.py`, then tell the user:
- what was set up, and the open questions that are left
- what to do next: put the other PDFs in `papers/` and run `/label-paper all`, in batches of about five so they can watch their usage, or continue with finding papers
- that they can ask questions with `/ask` once papers are labeled, and change labels at any time
