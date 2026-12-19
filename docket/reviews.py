"""Review lines: a reader's acknowledgment that a flagged record still stands.

A review pins each ground the record itself owes, to the head it resolved to
when reviewed. The flag clears only while that head is still the head, so a
later revision of the same chain raises it again. A flag inherited from a
flagged or blocked ground is never pinned; it clears when that ground does.
"""

from __future__ import annotations

import copy
from typing import Any

from docket.ledger_core import (
    REVIEW_KIND,
    REVIEW_RE,
    SCHEMA,
    Prefix,
    check_line_fields,
    fold_lines,
    line_parts,
    line_stamp,
    split_line_id,
)
from docket.ledger_core import error as _error
from docket.support import INHERITED

KIND = REVIEW_KIND
LINE_FIELDS = frozenset(
    {"schema", "kind", "id", "reviews", "grounds", "note", "ts", "author", "session", "branch"}
)


def split_id(ident: str) -> tuple[str, int] | None:
    return split_line_id(REVIEW_RE, ident)


def parts_of(ident: str) -> tuple[str, int]:
    return line_parts(REVIEW_RE, "review", ident)


def validate(record: dict[str, Any], prefix: Prefix | None) -> dict[str, Any]:
    """Validate a review line; without a prefix only its own shape is checked."""
    ident = record.get("id")
    if not isinstance(ident, str) or (parts := split_id(ident)) is None:
        raise _error("record", "review id must match <record id>.r<n> with n from 1")
    check_line_fields(record, ident, LINE_FIELDS, ("ts", "author", "session", "branch", "note"))
    target_id, number = parts
    if record.get("reviews") != target_id:
        raise _error(ident, "a review id must start with the id it reviews")
    grounds = record.get("grounds")
    if (
        not isinstance(grounds, dict)
        or not grounds
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in grounds.items())
    ):
        raise _error(ident, "grounds must be a non-empty object of ground id to head id")
    if prefix is None:
        return copy.deepcopy(record)
    target = prefix.by_id.get(target_id)
    if target is None or target["kind"] not in ("claim", "decision"):
        raise _error(ident, f"reviews unknown, later, or non-claim/decision ID {target_id!r}")
    for ground, head in grounds.items():
        if ground not in prefix.by_id:
            raise _error(ident, f"grounds refer to unknown or later ID {ground!r}")
        if head not in prefix.by_id and head not in prefix.retirements:
            raise _error(ident, f"grounds refer to unknown or later ID {head!r}")
    if number <= prefix.reviews.get(target_id, 0):
        raise _error(ident, "review numbers must increase for each record; gaps are allowed")
    return copy.deepcopy(record)


def fold(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Records with their review lines attached as ``reviews``, the lines removed."""

    def apply(current: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
        current["reviews"] = [
            *current.get("reviews", []),
            {"id": entry["id"], "grounds": dict(entry["grounds"]), "note": entry["note"]},
        ]
        return current

    return fold_lines(entries, KIND, "reviews", apply)


def allocate(entries: list[dict[str, Any]], target: str) -> str:
    highest = 0
    for entry in entries:
        if entry.get("kind") == KIND and entry.get("reviews") == target:
            highest = max(highest, parts_of(entry["id"])[1])
    return f"{target}.r{highest + 1}"


def make(
    target: str,
    *,
    note: str = "",
    author: str = "unknown",
    session: str = "",
    branch: str = "",
    ts: str | None = None,
) -> dict[str, Any]:
    """An unnumbered review line; append allocates the id and fills grounds under its lock."""
    return {
        "schema": SCHEMA,
        "kind": KIND,
        "id": "",
        "reviews": target,
        "grounds": {},
        "note": note,
        **line_stamp(ts, author, session, branch),
    }


def refuse(entries: list[dict[str, Any]], review: dict[str, Any]) -> None:
    """Fill ``grounds`` with what the record owes now, or refuse a review of nothing."""
    # ledger.project folds review lines, so ledger cannot be imported at module level.
    from docket.ledger import project

    target = next(
        (e for e in project(entries, validated=True) if e["id"] == review["reviews"]), None
    )
    if target is None or target["kind"] not in ("claim", "decision"):
        raise _error(review["id"], f"no claim or decision {review['reviews']!r} to review")
    owed = target.get("review_owed") or []
    if not owed:
        raise _error(review["id"], "nothing to review: the record owes no review")
    own = [item for item in owed if item["because"] not in INHERITED]
    if not own:
        grounds = ", ".join(dict.fromkeys(item["ground"] for item in owed))
        raise _error(
            review["id"],
            f"nothing to review on {review['reviews']}: its flags come from {grounds}; "
            "review or fix those",
        )
    review["grounds"] = {item["ground"]: item["head"] for item in own}
