# Instructions for AI coding agents

Any coding agent that can read and write files and run commands in this folder can do this work. The instructions are plain text in `CLAUDE.md` and `.claude/`; those names are only a convention, and the files are meant for every agent. (Claude Code loads them by itself and can skip this file.)

**First read `CLAUDE.md` completely.** It describes the pipeline, the files and the rules, and all of it applies to you. This file only explains how to use the commands and agents when your tool does not load them by itself.

## Commands
When the user types one of these, or asks for it in their own words, read the file and follow it step by step. Text after the command is its argument. For "update the tool", see "Updating" in `INSTALL.md`. If your tool does not accept a leading slash, the user can write "setup-review" or "label-paper all".

| Command | Instructions |
|---|---|
| `/setup-review [topic or part]` | `.claude/skills/setup-review/SKILL.md` |
| `/label-paper <pdf or all>` | `.claude/skills/label-paper/SKILL.md` |
| `/summarize-topic <label, stale or all>` | `.claude/skills/summarize-topic/SKILL.md` |
| `/ask <question>` | `.claude/skills/ask/SKILL.md` |
| `/ask-all <question or update>` | `.claude/skills/ask-all/SKILL.md` |

## Agents
Some instructions say to spawn the `paper-labeler` or `topic-synthesizer` agent. Their instructions are in `.claude/agents/<name>.md`; ignore the block between the `---` lines at the top.
- If you can start subagents, give each one that file as its instructions, plus the prompt named in the skill (for example `Label paper_id: <id>`). One paper or label per subagent.
- If not, do the work yourself, one paper or label at a time, and save each before you start the next. Read the agent file again for every paper, so the rules don't fade in a long conversation. After about three papers, suggest that the user starts a new conversation; `/label-paper all` continues with the papers that have no labels file yet.

## Labeling carefully
- Read the whole extracted text of a paper and judge every paragraph yourself. Never label with a script, keyword matching or a guess from the section title.
- Let the user choose the model for labeling before the first paper (step 4 of the label-paper skill). A mid-range model saves a lot of usage.
- Put the exact name of the model that did the labeling in `labeled_by`. If papers in `data/labels/` were labeled by another model, tell the user before you label more: models judge importance differently, so one model per review is best.
- Run `python scripts/build_db.py --check <paper_id>` after each paper and fix every error. The check finds wrong ids and missing paragraphs, not wrong judgement, so also re-read about five of your labeled paragraphs against `taxonomy.yaml`.
- For the first paper in a project, ask the user to look at the result in the app before you continue.
