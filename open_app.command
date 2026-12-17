#!/bin/sh
# macOS / Linux counterpart of open_app.bat: opens the Lit Review Explorer via a small local web server
# (only reachable from this computer). Keep the terminal window open while you use the app.
# Uses the project's virtual environment (.venv) when there is one.
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
exec "$PY" scripts/serve.py 8765 --open
