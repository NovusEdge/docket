"""Suggest links for a decision recorded with none.

Overlap is decided on tracked files with the briefing's own matcher, so a
suggested record is one the briefing would already show beside the new one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from docket.config import DEFAULTS
from docket.context import scope_strength

_LINKS = ("supports", "depends_on", "supersedes", "answers")


def wants_nudge(record: dict[str, Any]) -> bool:
    return (
        record.get("kind") == "decision"
        and bool(record.get("scope"))
        and not any(record.get(field) for field in _LINKS)
    )


def tracked_files(root: Path) -> list[str] | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "ls-files"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.splitlines() if done.returncode == 0 else None


def _governed(entry: dict[str, Any], files: list[str]) -> set[str]:
    weights = DEFAULTS["weights"]
    return {path for path in files if scope_strength(entry, (path,), weights)}


# ledger_core.split_line_id needs a per-kind pattern; here only the number matters.
def _number(ident: str) -> int:
    digits = "".join(ch for ch in ident if ch.isdigit())
    return int(digits) if digits else 0


def suggest(
    record: dict[str, Any], current: list[dict[str, Any]], files: list[str], limit: int = 3
) -> list[str]:
    mine = _governed(record, files)
    if not mine:
        return []
    scored = []
    for other in current:
        if other.get("kind") != "decision" or other.get("id") == record.get("id"):
            continue
        if other.get("retired_by"):
            continue
        shared = len(mine & _governed(other, files))
        if shared:
            scored.append((shared, _number(other["id"]), other["id"]))
    scored.sort(reverse=True)
    return [ident for _, _, ident in scored[:limit]]
