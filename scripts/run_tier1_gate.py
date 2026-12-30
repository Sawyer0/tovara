"""Run the Tier-1 quality gate checks from the repository root."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_GATE_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("uv", "run", "ruff", "check", "."),
    ("uv", "run", "ruff", "format", "--check", "."),
    ("uv", "run", "pyright"),
    ("uv", "run", "pytest", "-n", "auto"),
)


def main() -> int:
    failed_commands: list[str] = []
    for command in _GATE_COMMANDS:
        printable = " ".join(command)
        print(f"$ {printable}", flush=True)
        completed = subprocess.run(list(command), cwd=REPO_ROOT, check=False)
        if completed.returncode != 0:
            failed_commands.append(f"{printable} (exit {completed.returncode})")
    if failed_commands:
        print("Tier-1 gate failed:", file=sys.stderr)
        for failed_item in failed_commands:
            print(f"  - {failed_item}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
