"""Enable the repository's versioned git hooks.

Run once after cloning:

    python scripts/install_hooks.py
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = ROOT / ".githooks"
HOOKS = ("pre-commit", "pre-push")


def main() -> int:
    if not (ROOT / ".git").exists():
        print("error: not a git checkout", file=sys.stderr)
        return 1

    subprocess.run(
        ["git", "-C", str(ROOT), "config", "core.hooksPath", ".githooks"],
        check=True,
    )

    for name in HOOKS:
        path = HOOKS_DIR / name
        if not path.exists():
            print(f"error: missing hook {path}", file=sys.stderr)
            return 1
        if os.name != "nt":
            path.chmod(0o755)

    print("Git hooks enabled: pre-commit (tests), pre-push (full smoke).")
    print("Bypass with --no-verify when needed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
