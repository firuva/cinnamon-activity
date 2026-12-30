#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$(readlink -f -- "$0")")"

if ! command -v python3 >/dev/null 2>&1; then
    printf 'Python 3 is required.\n' >&2
    exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv --system-site-packages .venv
fi

if .venv/bin/python -m pip --version >/dev/null 2>&1; then
    .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
    PYTHON=.venv/bin/python
elif .venv/bin/python -c 'import pypresence, gi' >/dev/null 2>&1; then
    PYTHON=.venv/bin/python
else
    PYTHON=python3
    if ! "$PYTHON" -c 'import pypresence, gi' >/dev/null 2>&1; then
        "$PYTHON" -m pip install --disable-pip-version-check -q --user -r requirements.txt
    fi
fi

exec "$PYTHON" -u presence.py
