# Installing Lit Review Explorer (instructions for AI coding agents)

**People:** see "How to install" in [README.md](README.md). You only need to paste one sentence into your AI agent.

**Agents:** the user asked you to install this tool. Follow the steps in order. The user may have no experience with Git, Python or a terminal: run the commands yourself, explain in plain words what you do, and don't ask them to type commands unless you cannot run them.

Ask before you install Python or any other program. Never overwrite, move or delete the user's own files without asking. Don't change system settings, and stop and explain when a step fails in a way this file doesn't cover.

## 1. Check the folder
Install in the folder the user has open ("the project folder"), unless they name another.
- It has a `project.yaml`: the tool is already installed. Offer to update it (see "Updating" below) and stop here.
- It is empty, or has only documents such as PDFs or an Excel sheet with journal scores: continue.
- It has other things in it (a code project, the Desktop, Downloads): suggest a new, empty folder, and create it if they agree.

## 2. Check Python
Python 3.10 or newer is needed. Try `python --version`, then `python3 --version` (on Windows also `py --version`). If it is missing or too old, offer to install it and wait for a yes:
- Windows: `winget install Python.Python.3.12`, or the installer from python.org with "Add python.exe to PATH" ticked.
- macOS: the installer from python.org, or `brew install python` if Homebrew is there.
- Linux: the package manager.

A new Python is often only found in a new terminal session.

## 3. Download the framework to a temporary folder
Git is not needed. Use a new temporary folder **outside** the project folder, called `<tmp>` here:
```
curl -L --fail -o "<tmp>/framework.zip" https://github.com/JeroenLaarman/lit-review-explorer/archive/refs/heads/main.zip
```
Unpack it with Python, which works the same everywhere: `python -m zipfile -e "<tmp>/framework.zip" "<tmp>"`. The result is `<tmp>/lit-review-explorer-main`.

If the download fails (no internet, a blocked network, or no `curl`): with Git installed, `git clone --depth 1 https://github.com/JeroenLaarman/lit-review-explorer.git "<tmp>/lit-review-explorer-main"` works too. Otherwise ask the user to download the ZIP from the repository page (green **Code** button → Download ZIP) and unpack that. The repository is public, so never ask for passwords or tokens.

## 4. Create the project
Ask the user two things:
1. A name for the review, for example "Urban farming literature review".
2. The topic in a few words. It completes the sentence "a literature review on ...".

Then run, with the Python command from step 2:
```
python "<tmp>/lit-review-explorer-main/scripts/new_project.py" create "<project folder>" --name "<name>" --topic "<topic>"
```
This adds the tool to the folder and leaves the user's documents where they are. If it stops, it says why; don't work around it by deleting files.

The output tells you two more things:
- **AIP sheet:** an Excel sheet with journal scores (AIP, aggregate impact percentile) is recognised and connected by itself. It is optional. Without one, the app just shows no journal scores; don't search for one online, because these sheets contain licensed data. The user can ask their university library and add it later: put the file in the project folder and its name under `aip: file:` in `project.yaml`.
- **PDFs** next to the tool: ask which ones are papers for the review, and move those to `papers/`. Leave other documents where they are.

## 5. Install the Python packages
In the project folder:
- **Windows:** `python -m pip install -r requirements.txt`
- **macOS and Linux**, or when pip refuses with "externally managed environment":
  ```
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
  ```
  From then on, use `.venv/bin/python` wherever the instructions say `python` (on Windows `.venv\Scripts\python`).

## 6. Check that it works
```
python scripts/check_setup.py
python scripts/build_db.py
```
`check_setup.py` should show `[ok   ] project.yaml` and `TODO` for the parts that are not filled in yet. `build_db.py` should report 0 papers without errors. If an AIP sheet was connected, also run `python scripts/aip.py`; the first time takes a little longer. If it cannot read the sheet, tell the user and leave `aip: file:` empty.

Then delete the temporary folder you made in step 3.

## 7. Tell the user and start the setup
Tell them briefly:
- The tool is installed. `open_app.bat` (macOS/Linux: `open_app.command`) opens the app, which is empty until papers are labeled.
- The text of their papers will be sent to the AI provider they use when papers are labeled. They should check their university's rules on AI tools and its library licences first.
- The project folder will contain the full text of papers, so it should not be shared publicly.
- They can say "update the tool" at any time. Searching by meaning is optional: it downloads a model of about 1.1 GB and is heavy for a laptop, so you will ask before starting it.

Then offer to set up the review now: they explain what it is about, give their own labels or let you draft them, and add their papers. Use what they already told you. If they agree, read `CLAUDE.md` and `AGENTS.md`, then read `.claude/skills/setup-review/SKILL.md` and follow it. Commands such as `/setup-review` may only appear after the folder is closed and opened again, so don't wait for them.

## Updating
When the user asks to update the tool, run this in the project folder:
1. `python scripts/new_project.py update --dry-run` shows what is new and which files would change. Nothing is changed yet.
2. Summarise what is new in plain words, and run `python scripts/new_project.py update` if they want it. Papers, labels, notes and settings are never touched.
3. If it stops because framework files were edited in this project, tell the user which ones and what the edits do. Use `--overwrite` only after they agree; their versions are first copied to `framework-backup/`.
4. Do the steps that the entries under "What is new" name under "Upgrading", then run `python scripts/build_db.py`. Refresh the app in the browser, and restart it if it was open.

If the download fails (for example no internet access), get the ZIP as in step 3 and use `update --from "<file.zip>"`.
