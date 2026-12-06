#!/bin/sh
# Shared check runner for local git hooks.
# Mirrors the steps in .github/workflows/smoke.yml so a push is not the first
# place where a broken test shows up.
#
# Usage: run-checks.sh fast|full
#   fast - unit tests only (pre-commit)
#   full - compile + dice smoke + unit tests + XP smoke (pre-push)

set -u

MODE=${1:-fast}

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || {
    echo "run-checks: not inside a git repository" >&2
    exit 1
}
cd "$ROOT" || exit 1

PYTHON_ARGS=
if command -v python >/dev/null 2>&1; then
    PYTHON=python
elif command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
elif command -v py >/dev/null 2>&1; then
    # Windows Launcher: works even when the Python folder is missing from PATH.
    PYTHON=py
    PYTHON_ARGS=-3
else
    echo "run-checks: python not found on PATH (tried python, python3, py)" >&2
    exit 1
fi

python_run() {
    "$PYTHON" $PYTHON_ARGS "$@"
}

fail() {
    echo "" >&2
    echo "$1" >&2
    echo "Bypass once with --no-verify if you know what you are doing." >&2
    exit 1
}

run() {
    label=$1
    shift
    if ! output=$("$@" 2>&1); then
        echo "$output" >&2
        fail "$label FAILED."
    fi
    echo "  ok  $label"
}

echo "Local checks ($MODE):"

if [ "$MODE" = "full" ]; then
    run "compile scripts" python_run -m py_compile scripts/*.py systems/dnd5e/*.py
    run "dice smoke" python_run scripts/dice.py d20+5 --silent
fi

run "unit tests" python_run -m unittest discover -s tests

if [ "$MODE" = "full" ]; then
    run "xp smoke" python_run systems/dnd5e/xp.py calc --level 3 --players 2 --monsters "goblin:1/4:3"
fi

echo "All checks passed."
