---
name: setup-review
description: Set up a new literature review project with the user - they explain what the review is about, supply their own labels or have them drafted, and add their papers. Writes project_context.md, the labels in taxonomy.yaml, the paper profile in paper_fields.yaml and optionally the search strategy in search.yaml, and tries the labels on two or three papers. Use when a project has no labels yet, when the user asks to set up or start their review, or asks for help with their labels or search strategy.
---

# Set up a review

Argument (optional): what the review is about, or one part to do: `context`, `labels`, `fields`, `pilot` or `search`.

The user knows their field; you know how this tool works. They may never have used an AI coding agent or a terminal, so explain in plain words and run the commands yourself. The labels decide what they can find later, so they approve every file before it is written. Work through the steps in order and finish one before starting the next.

## 0. Where are we?
Run `python scripts/check_setup.py`. It shows which files are ready, so an interrupted setup continues at the first `TODO`.
- **"No project.yaml"**: this is the framework copy. Ask for a name, a topic (it completes "a literature review on ...") and a folder next to this one. Run `python scripts/new_project.py create "<folder>" --name "..." --topic "..."`, ask the user to open that folder in their AI agent and run `/setup-review` there, and stop.
- **Packages missing**: run `python -m pip install -r requirements.txt` after telling the user what it installs. If `python` is not found on macOS or Linux, follow step 5 of `INSTALL.md`.
- **Papers already labeled, or a file already filled in**: never replace it. Ask what they want to change and edit only that. Label ids that are in use stay the same (see "After taxonomy / field changes" in the label-paper skill).

In a first setup, say in two or three sentences what will happen: they explain what the review is about, they give their own labels or you draft them, they add their papers, and you try the labels on two or three of those. Say also that the text of their papers is sent to the provider of their AI agent when labeling, and that they should check their university's rules on AI tools and library licences first.

## 1. What is the review about?
Ask the user to explain in their own words what the literature review is about. A few sentences in the chat are enough; they don't need a document. (If they point to a file or have already explained it, use that and don't ask again.)

Then ask only what is still unclear and matters for the labels, at most four questions at a time and no more than two rounds. For example:
- What question should the review answer, and what is out of scope?
- What do they want to look up or compare across papers later, such as "which methods were used for X" or "what effects of Y were reported"?

Do not fill gaps with guesses. If they don't know yet, write it down as an open question.

## 2. `project_context.md`
Write at most one page in the user's own terms: aim, research questions, scope (in and out), what the review should deliver, and open questions. Keep it factual, because the screening and the summaries rely on it. Show it, adjust it, then save it. If the topic turned out different, change `topic` in `project.yaml` as well.

## 3. Labels: `taxonomy.yaml`
Ask: **do you have your own labels, or shall I draft them?** A mix is fine too. Papers are not needed for this step.

**Their own labels.** They can type or paste a list, point to a file, or copy `taxonomy.yaml` from another review. Their labels are the starting point:
- Keep their labels and names. Don't add, drop, merge or rename any without asking.
- Add what is missing for the tool: an id, a category, and a description. Write the description from what they told you, and ask when you are not sure what a label covers.
- Point out problems once, such as two labels that overlap or a question of theirs that no label covers, and let them decide. Fewer than 20 labels is fine.

**Drafted by you.** Use what they told you in step 1 and follow the rules below. If there are already PDFs in `papers/`, extract two or three and skim them first, so the labels use the words of the field.

In both cases:
- Change only `categories` (and `version`); levels, functions and section types are shared by all projects.
- Think of what they want to look up or compare: each question should be answerable by filtering on one or two labels.
- When you draft, aim for 20-40 labels in 4-8 categories. More can be added later with a partial relabel, which is cheaper than starting with too many.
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

Show all labels as a table (category, label, what it covers) and name the ones you were unsure about. For labels you drafted, also ask which are missing and which they would never filter on. Save after their approval and run `check_setup.py`.

## 4. Paper profile: `paper_fields.yaml`
Keep the standard fields. Adapt the `relevance` description and the `methods` options to the field, and add two to five fields for what they want to compare in a table with one row per paper. Use `enum` or `list` with `options` for things to filter on, `text` for the rest. Show the changes, save after approval, and run `check_setup.py`.

## 5. Papers
Ask the user to put their PDFs in `papers/`, or to say where they are so you can copy them there. If they have no papers yet, do step 7 first and come back here once there are some.

## 6. Try the labels
Choose two or three papers that differ from each other (for example one method paper, one empirical study, one review).
Tell the user that labeling reads every paragraph and uses part of their AI subscription's allowance, and that this trial shows how much one paper takes. Let them choose the model for labeling here (step 4 of the label-paper skill), because the rest of the review should use the same one. After their OK, follow the label-paper skill for these papers. Then check the result:
- `python scripts/query.py labels`: labels on no paragraph, and labels on a large share of them.
- Labels that often appear together, which may be one label or need a clearer border.
- The labelers' suggested labels and unclear definitions.

Ask the user to open the app (`open_app.bat`, on macOS/Linux `open_app.command`), and give them five to ten paragraphs to judge, as `<paper_id>:<pNNN>` with the labels they got and why you doubt them. Include a few that look right.

If many labels are wrong although the descriptions are clear, label these papers again with a stronger model before changing the labels, and use that one from then on. Otherwise change the descriptions or labels where they disagree, and bump `version`. Update these papers with a partial relabel (`Only: labels=<ids>`). One or two rounds are enough. A label that is unused in three papers can still be useful, so let the user decide.

## 7. Search strategy (optional): `search.yaml`
Do this when the user wants to find papers; otherwise skip it and say it can be done later with `/setup-review search`.
- 4-8 themes, each with one to three queries, following the parts of the research question. Queries search title and abstract: quoted phrases with AND / OR / NOT, no wildcards and no commas. Include the synonyms different fields use.
- Known papers go under `seeds` by DOI, or by exact title. Never make up a DOI; use only those the user gave or that are in the papers.
- Write `include` and `exclude` as rules someone else could apply to a title and abstract.
- `python scripts/check_setup.py --counts` shows how many papers each query matches. `per_query` (default 120) takes only the most-cited ones, so narrow a query with many thousands of matches and widen one with only a handful. Show the counts to the user.
- Check that the quotas under `ranking` fit the number of themes (`check_setup.py` warns).

After approval, offer to run `python scripts/discover.py harvest`. The steps after it are in `README.md` under "Finding papers".

## 8. Finish
Run `python scripts/check_setup.py` and `python scripts/build_db.py`, then tell the user:
- what was set up, and the open questions that are left
- what to do next: label the other papers with `/label-paper all`, in batches of about five so they can watch their usage, or continue with finding papers
- that they can ask questions with `/ask` once papers are labeled, and change labels at any time
