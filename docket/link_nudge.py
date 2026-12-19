"""Suggest links for a decision recorded with none.

Overlap is decided on tracked files with the briefing's own matcher, so a
suggested record is one the briefing would already show beside the new one.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterable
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


def _governed(entry: dict[str, Any], files: Iterable[str]) -> set[str]:
    weights = DEFAULTS["weights"]
    return {path for path in files if scope_strength(entry, (path,), weights)}


# ledger_core.split_line_id needs a per-kind pattern; here only the number matters.
def _number(ident: str) -> int:
    digits = "".join(ch for ch in ident if ch.isdigit())
    return int(digits) if digits else 0


def suggest_many(
    records: list[dict[str, Any]], current: list[dict[str, Any]], files: list[str], limit: int = 3
) -> dict[str, list[str]]:
    """Suggestions per record id, resolving each decision's governed files once.

    ``records`` is an ordered batch: a record counts as current for the ones
    after it, never for the ones before it.
    """
    candidates = {other["id"]: other for other in current if other.get("kind") == "decision"}
    for record in records:
        candidates.setdefault(record["id"], record)
    mine_by_id = {record["id"]: _governed(record, files) for record in records}
    # A candidate only matters where a new record governs too, so it is tested
    # against that union, not every tracked file.
    union = set().union(*mine_by_id.values())
    governed: dict[str, set[str]] = {}

    def files_of(entry: dict[str, Any]) -> set[str]:
        if entry["id"] not in governed:
            governed[entry["id"]] = _governed(entry, union)
        return governed[entry["id"]]

    later = {record["id"] for record in records}
    found: dict[str, list[str]] = {}
    for record in records:
        later.discard(record["id"])
        mine = mine_by_id[record["id"]]
        scored = []
        for ident, other in candidates.items():
            if not mine:
                break
            if ident == record["id"] or ident in later or other.get("retired_by"):
                continue
            if other.get("state") == "revoked":
                continue
            shared = len(mine & files_of(other))
            if shared:
                scored.append((shared, _number(ident), ident))
        scored.sort(reverse=True)
        found[record["id"]] = [ident for _, _, ident in scored[:limit]]
    return found


def suggest(
    record: dict[str, Any], current: list[dict[str, Any]], files: list[str], limit: int = 3
) -> list[str]:
    return suggest_many([record], current, files, limit)[record["id"]]
