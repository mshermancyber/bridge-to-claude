#!/usr/bin/env bash
# Bridge to Claude — launcher (foreground; this is a long-running server).
# Creates the venv on first run, then execs uvicorn.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$DIR/.venv"

if [[ ! -x "$VENV/bin/python" ]]; then
    echo "[bridge] First run — creating virtual environment at $VENV" >&2
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install --upgrade pip >/dev/null
    "$VENV/bin/pip" install -r "$DIR/requirements.txt"
    echo "[bridge] venv ready." >&2
fi

exec "$VENV/bin/python" "$DIR/bridge.py" "$@"
