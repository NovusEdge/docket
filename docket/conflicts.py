"""Answer conflicts: a question with more than one current answer.

Derived on every read, never stored, so two subagents in one tree and two
branches meeting in the merge driver produce the same result. `docket resolve`
retires the losing answers; a conflict is not a review flag and `docket review`
cannot clear it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def derive(
    entries: list[dict[str, Any]],
    resolved: Mapping[str, list[str]],
    lines: list[dict[str, Any]],
    line_retired: Mapping[str, dict[str, Any]],
    superseded: Mapping[str, str],
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for entry in entries:
        ident = entry["id"]
        if entry["kind"] != "question" or ident in line_retired or ident in superseded:
            continue
        if len(resolved.get(ident, [])) > 1:
            result[ident] = list(resolved[ident])
    # Two branches that resolved one conflict differently each retired the
    # other's keeper. Both lines are valid after the merge; the question would
    # otherwise read open with every answer retired.
    kept_retired: dict[str, list[str]] = {}
    for line in lines:
        question, kept = line.get("question"), line.get("kept")
        if not question or line_retired.get(line["retires"]) is not line:
            continue
        keeper = line_retired.get(kept) if kept else None
        if (
            kept
            and keeper is not None
            and keeper.get("question") == question
            and keeper.get("kept") == line["retires"]
        ):
            kept_retired.setdefault(question, [])
            for ident in (line["retires"], kept):
                if ident not in kept_retired[question]:
                    kept_retired[question].append(ident)
    for question, ids in kept_retired.items():
        if question not in line_retired and question not in superseded:
            result[question] = sorted(set(result.get(question, [])) | set(ids))
    return result
