---
name: summarize-topic
description: Generate or refresh the cited "state of knowledge" summaries per taxonomy label (shown in the app's Topics tab). Use when the user asks for topic summaries, a synthesis of a label, or to refresh stale summaries.
---

# Topic summaries

Argument: one or more label ids, `stale` (labels whose summary is missing or outdated), or `all`; optionally `--with-notes`.

**Your notes (opt-in).** Pass `Notes: yes` to the agents only when the argument has `--with-notes` or the user asks for it
in words ("use my notes"). The summary then ends with a separate "Your notes" section; the user's notes are never
used as evidence in the rest of it. When refreshing a summary that has `"with_notes": true`, keep using notes unless
the user says otherwise.

1. **Choose the labels.**
   - For `stale`/`all`, run `python scripts/query.py labels`. Only summarise labels used in at least 3 paragraphs at level ≥ 2; skip the rest and say so.
   - A summary is stale when `data/summaries/<label>.json` is missing, or when its `papers` list lacks a labeled paper that has this label at level ≥ 2.
     A `"with_notes": true` summary is also stale when `python scripts/build_db.py` warns that one of the notes it cites
     was edited or deleted since, or when `python scripts/query.py notes --labels <label>` shows a note edited after its `generated_at`.
2. **Spawn one `topic-synthesizer` agent per label** with the prompt `Label: <label id>` (plus a line `Notes: yes` when notes are used), running them in parallel, about 5 at a time.
3. Run `python scripts/build_db.py` and report which summaries were written. Mention any label where the evidence was thin (1-2 papers).
