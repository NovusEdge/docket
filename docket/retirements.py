"""Retire lines: take a record out of the current view without replacing it.

Retirement is visibility only. The record keeps its recorded state as a
ground; records citing it through supports or depends_on are flagged
`because: retired`. Supersession wins over a retire line in both orders, so
a branch that superseded a record another branch retired still merges.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from docket.ledger_core import RETIREMENT_KIND, RETIREMENT_RE, SCHEMA, Prefix, require_current
from docket.ledger_core import error as _error

KIND = RETIREMENT_KIND
LINE_FIELDS = frozenset(
    {
        "schema",
        "kind",
        "id",
        "retires",
        "reason",
        "question",
        "kept",
        "ts",
        "author",
        "session",
        "branch",
    }
)


def split_id(ident: str) -> tuple[str, int] | None:
    match = RETIREMENT_RE.fullmatch(ident)
    return (match.group(1), int(match.group(2))) if match else None


def parts_of(ident: str) -> tuple[str, int]:
    parts = split_id(ident)
    if parts is None:
        raise ValueError(f"not a retirement id: {ident!r}")
    return parts


def validate(record: dict[str, Any], prefix: Prefix | None) -> dict[str, Any]:
    """Validate a retire line; without a prefix only its own shape is checked."""
    ident = record.get("id")
    if not isinstance(ident, str) or (parts := split_id(ident)) is None:
        raise _error("record", "retirement id must match <record id>.x<n> with n from 1")
    unknown = sorted(set(record) - LINE_FIELDS)
    if unknown:
        raise _error(ident, f"unknown field(s): {', '.join(unknown)}")
    require_current(record)
    for field in ("ts", "author", "session", "branch", "reason"):
        if not isinstance(record.get(field), str):
            raise _error(ident, f"{field} must be a string")
    if not record["reason"].strip():
        raise _error(ident, "a retirement needs a non-empty reason")
    for field in ("question", "kept"):
        if field in record and not isinstance(record[field], str):
            raise _error(ident, f"{field} must be a string")
    target_id, number = parts
    if record.get("retires") != target_id:
        raise _error(ident, "a retirement id must start with the id it retires")
    if prefix is None:
        return copy.deepcopy(record)
    if target_id not in prefix.by_id:
        raise _error(ident, f"retires unknown or later ID {target_id!r}")
    for field in ("question", "kept"):
        ref = record.get(field)
        if ref and ref not in prefix.by_id:
            raise _error(ident, f"{field} refers to unknown or later ID {ref!r}")
    if number <= prefix.retire_counts.get(target_id, 0):
        raise _error(ident, "retirement numbers must increase for each record; gaps are allowed")
    return copy.deepcopy(record)


def effective(
    lines: list[dict[str, Any]], superseded: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    """Each target's first retire line, unless supersession already retired it."""
    result: dict[str, dict[str, Any]] = {}
    for line in lines:
        target = line["retires"]
        if target in superseded or target in result:
            continue
        result[target] = line
    return result


def allocate(entries: list[dict[str, Any]], target: str) -> str:
    highest = 0
    for entry in entries:
        if entry.get("kind") == KIND and entry.get("retires") == target:
            highest = max(highest, parts_of(entry["id"])[1])
    return f"{target}.x{highest + 1}"


def refuse(entries: list[dict[str, Any]], line: dict[str, Any]) -> None:
    """Write-time refusals for a retire line that arrived without an id."""
    from docket.ledger import project

    target = next((e for e in project(entries, validated=True) if e["id"] == line["retires"]), None)
    if target is None:
        raise _error(line["id"], f"no record {line['retires']!r} to retire")
    if target.get("retired_reason"):
        raise _error(line["id"], f"{line['retires']} is already retired by {target['retired_by']}")
    if target.get("retired_by"):
        raise _error(
            line["id"], f"{line['retires']} is already superseded by {target['retired_by']}"
        )


def resolution_lines(
    question: str, kept: str, losers: list[str] | None, **provenance: str
) -> list[dict[str, Any]]:
    """Retire lines that keep ``kept`` as the answer to ``question``.

    With ``losers`` None the result is one marker that append_many expands
    under its lock from the projection, so two concurrent resolves cannot both
    succeed.
    """
    if losers is None:
        return [{**make("", "", question=question, kept=kept, **provenance), "expand": True}]
    return [
        make(
            loser,
            f"conflict on {question} resolved for {kept}",
            question=question,
            kept=kept,
            **provenance,
        )
        for loser in losers
    ]


def expand(entries: list[dict[str, Any]], marker: dict[str, Any]) -> list[dict[str, Any]]:
    from docket.ledger import project

    question, kept = marker["question"], marker["kept"]
    by_id = {e["id"]: e for e in project(entries, validated=True)}
    target = by_id.get(question)
    if target is None or target["kind"] != "question":
        raise _error("resolve", f"no question {question!r}")
    conflict = target.get("conflict")
    if not conflict:
        raise _error("resolve", f"{question} is not conflicted")
    if kept not in conflict or by_id[kept].get("retired_by"):
        hint = ""
        if all(by_id[ident].get("retired_by") for ident in conflict):
            hint = (
                f"; supersede one of {', '.join(conflict)} to revive it,"
                f" and {question} reads resolved once one answer is current"
            )
        raise _error("resolve", f"{kept} does not answer {question}{hint}")
    provenance = {k: marker[k] for k in ("author", "session", "branch")}
    losers = [ident for ident in conflict if ident != kept]
    return resolution_lines(question, kept, losers, **provenance)


def owing_review(after: list[dict[str, Any]], target: str) -> list[str]:
    """Current claims and decisions that owe review because of the retired target.

    Read from a projection taken after the retire line is written, so a record
    the same call retires is already out of the current view.
    """
    return [
        e["id"]
        for e in after
        if e["kind"] in ("claim", "decision")
        and not e.get("retired_by")
        and any(owed["ground"] == target for owed in e.get("review_owed", []))
    ]


def reopened(before: list[dict[str, Any]], target: str) -> list[str]:
    """Questions only the target was answering.

    Needs a projection taken before the retire line is written: once the
    target is retired it no longer appears in any question's resolved_by.
    """
    record = next((e for e in before if e["id"] == target), {})
    return [
        q
        for q in record.get("answers", [])
        if any(e["id"] == q and e.get("resolved_by") == [target] for e in before)
    ]


def make(
    target: str,
    reason: str,
    *,
    question: str = "",
    kept: str = "",
    author: str = "unknown",
    session: str = "",
    branch: str = "",
    ts: str | None = None,
) -> dict[str, Any]:
    """An unnumbered retire line; append allocates the id under its lock."""
    line: dict[str, Any] = {
        "schema": SCHEMA,
        "kind": KIND,
        "id": "",
        "retires": target,
        "reason": reason,
        "ts": ts if ts is not None else datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "author": author,
        "session": session,
        "branch": branch,
    }
    if question:
        line["question"] = question
    if kept:
        line["kept"] = kept
    return line
