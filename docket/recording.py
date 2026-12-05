"""Write-time rules for the recording commands: claim, decision, question, record, correct.

They live here, not in make_record, because construct accept, migrate and
rebase build records too, and a document or an old ledger line that names no
cost has none to give.
"""

from __future__ import annotations

from typing import Any

from docket.ledger import LedgerError
from docket.scopes import split_scope

NO_COST = "none"
WHOLE_REPO = "."
MIN_WORDS = 4
EXAMPLE = "The project is named Atelier."

# Batch lines are written by agents that learned the flags first: 29 of 219
# batches in the transcripts failed on exactly these names.
ALIASES = {"cost": "cost_if_wrong", "alternative": "alternatives", "pin": "pinned"}


def _id_list(value: Any) -> Any:
    if isinstance(value, str):
        return [ref.strip() for ref in value.split(",") if ref.strip()]
    return value


def normalize_batch_line(value: dict[str, Any]) -> dict[str, Any]:
    """Map flag spellings and plain strings to the stored batch fields.

    Shapes this does not recognise pass through for validation to refuse.
    """
    line = dict(value)
    for alias, stored in ALIASES.items():
        if alias in line:
            if stored in line:
                raise LedgerError(f"docket: give {alias} or {stored}, not both")
            line[stored] = line.pop(alias)
    if isinstance(line.get("alternatives"), str):
        line["alternatives"] = [line["alternatives"]]
    for field in ("answers", "supersedes", "depends_on"):
        if field in line:
            line[field] = _id_list(line[field])
    supports = line.get("supports")
    if isinstance(supports, str):
        line["supports"] = [_id_list(supports)]
    elif isinstance(supports, list) and supports and all(isinstance(s, str) for s in supports):
        line["supports"] = [[ref for item in supports for ref in _id_list(item)]]
    if isinstance(line.get("scope"), str):
        line["scope"] = [line["scope"]]
    if isinstance(line.get("evidence"), (str, dict)):
        line["evidence"] = [line["evidence"]]
    return line


def resolve_scope(values: Any) -> tuple[Any, bool]:
    """The scope to store and whether the recorder stated one.

    `.` alone states the whole repository and stores an empty list.
    """
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        return values, True
    entries = split_scope(values)
    if WHOLE_REPO in entries:
        if len(entries) > 1:
            raise LedgerError(
                "docket: scope . means the whole repository and cannot sit beside other paths"
            )
        return [], True
    return entries, bool(entries)


def resolve_cost(value: Any) -> tuple[Any, bool]:
    """The cost to store and whether the recorder stated one; `none` stores empty."""
    if not isinstance(value, str):
        return value, True
    if value.strip().casefold() == NO_COST:
        return "", True
    return (value, True) if value.strip() else ("", False)


def check_headline(kind: str, text: str) -> None:
    if kind != "question" and len(text.split()) < MIN_WORDS:
        raise LedgerError(
            f"docket: a {kind}'s text needs at least {MIN_WORDS} words, a sentence such as "
            f'"{EXAMPLE}"'
        )


def require_stated(kind: str, *, scope_stated: bool, cost_stated: bool) -> None:
    missing = []
    if kind in ("claim", "decision") and not scope_stated:
        missing.append(
            '--scope PATH (JSON "scope"), or --scope . when it governs the whole repository'
        )
    if kind == "decision" and not cost_stated:
        missing.append(
            '--cost TEXT (JSON "cost"), or --cost none when reversing it costs nothing '
            "beyond the edit"
        )
    if missing:
        raise LedgerError(f"docket: a {kind} needs " + " and ".join(missing))
