#!/usr/bin/env python3
"""Check that a repository follows the human-AI workflow layout."""
from __future__ import annotations

import re
import sys
from pathlib import Path

REQUIRED = ("AGENTS.md", "docs/STATE.md")
STATE_LIMIT = 20_000
STATUSES = {"planned", "in_progress", "implemented", "tested", "deployed", "verified_runtime"}
MARKER = re.compile(r"<!--\s*work-step\s+id=([a-z0-9-]+)\s+status=([a-z_]+)\s*-->")


def check(root: Path) -> list[str]:
    problems = [f"missing {name}" for name in REQUIRED if not (root / name).is_file()]
    state = root / "docs/STATE.md"
    if state.is_file():
        size = len(state.read_text(encoding="utf-8"))
        if size > STATE_LIMIT:
            problems.append(f"docs/STATE.md has {size} characters (limit {STATE_LIMIT})")
    work = root / "docs/WORK"
    for card in sorted(work.glob("*.md")) if work.is_dir() else []:
        seen: set[str] = set()
        for step, status in MARKER.findall(card.read_text(encoding="utf-8")):
            if status not in STATUSES:
                problems.append(f"{card.name}: step {step} has unknown status {status}")
            if step in seen:
                problems.append(f"{card.name}: duplicate step {step}")
            seen.add(step)
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else ".")
    problems = check(root)
    for problem in problems:
        print(problem)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
