"""Typed, append-only JSONL ledger primitives.

The module deliberately has no dependency on the command line interface.  It
is also the single validation boundary for records read from disk and records
about to be appended, so callers cannot accidentally treat a damaged ledger
as a partially valid one.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
from collections.abc import Collection
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from docket import conflicts, corrections, retirements, reviews, support
from docket.ledger_core import (
    KIND_LETTER,
    SCHEMA,
    LedgerError,
    Prefix,
    SchemaTooOld,
    reject_empty_reasoning,
    reject_question_text,
    require_current,
)
from docket.ledger_core import error as _error
from docket.scopes import split_scope

KINDS = ("claim", "decision", "question")
STATES = {
    "claim": ("unassessed", "accepted", "disputed", "rejected"),
    "decision": ("adopted", "revoked"),
    "question": ("open", "resolved", "conflicted"),
}
ID_RE = re.compile(r"([cdq])(0|[1-9][0-9]*)$")
ID_TOKEN = re.compile(r"\b([cdq])(0|[1-9][0-9]*)\b")
COMMON_DEFAULTS: dict[str, Any] = {
    "scope": [],
    "rationale": "",
    "supports": [],
    "depends_on": [],
    "answers": [],
    "supersedes": [],
    "evidence": [],
    "revisit": "",
    "cost_if_wrong": "",
    "pinned": False,
}
COMMON_FIELDS = frozenset(
    {"schema", "kind", "id", "text", "state", "ts", "author", "session", "branch", *COMMON_DEFAULTS}
)
DECISION_FIELDS = frozenset({"choice", "alternatives", "decided_by", "built"})
AUDIT_FIELDS = frozenset({"legacy", "migrated_from"})
ALLOWED_FIELDS = COMMON_FIELDS | DECISION_FIELDS | AUDIT_FIELDS | {"supersede_reason"}
_LINE_FIELDS = {
    **dict.fromkeys(KINDS, ALLOWED_FIELDS),
    corrections.KIND: corrections.LINE_FIELDS,
    reviews.KIND: reviews.LINE_FIELDS,
    retirements.KIND: retirements.LINE_FIELDS,
}


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def reasoning_hints(record: dict[str, Any], stated: frozenset[str] = frozenset()) -> list[str]:
    """Fields left empty that usually carry something, worst first.

    These are hints, never refusals. Each field is legitimately empty for some
    records, so a reader of the hint decides. Scope leads: a record with no
    scope competes for room in every briefing, which is how twenty installer
    decisions came to brief a session editing documentation. `stated` names the
    fields the recorder gave explicitly, so `--cost none` and `--scope .` do not
    draw the hint for the field they emptied.
    """
    hints = []
    if not record.get("scope") and "scope" not in stated:
        hints.append("no --scope: this record competes for room in every briefing")
    if record.get("kind") == "decision" and not record.get("alternatives"):
        hints.append("no --alternative: name what the choice beat, if anything did")
    if not record.get("rationale"):
        hints.append("no --rationale: say why, when the text does not")
    if not record.get("cost_if_wrong") and "cost" not in stated:
        hints.append("no --cost: say what breaks if this turns out wrong")
    return hints


def make_record(
    kind: str,
    text: str,
    *,
    state: str | None = None,
    choice: str | None = None,
    alternatives: list[str] | None = None,
    scope: list[str] | None = None,
    rationale: str = "",
    supports: list[list[str]] | None = None,
    depends_on: list[str] | None = None,
    answers: list[str] | None = None,
    supersedes: list[str] | None = None,
    supersede_reason: str | None = None,
    evidence: list[dict[str, str]] | None = None,
    revisit: str = "",
    cost_if_wrong: str = "",
    pinned: bool = False,
    author: str = "unknown",
    session: str = "",
    branch: str = "",
    decided_by: str | None = None,
    built: bool = True,
    ts: str | None = None,
    record_id: str | None = None,
) -> dict[str, Any]:
    """Build an unnumbered or explicitly numbered record at the current schema."""
    if kind not in KINDS:
        raise _error("record", f"unknown kind {kind!r}; expected claim, decision, or question")
    if not isinstance(text, str) or not text.strip():
        raise _error("record", "text must be a non-empty string")
    if state is None:
        state = {"claim": "unassessed", "decision": "adopted", "question": "open"}[kind]
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "kind": kind,
        "id": record_id if record_id is not None else "",
        "text": text,
        "state": state,
        "ts": ts if ts is not None else datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "author": author,
        "session": session,
        "branch": branch,
        "scope": scope if scope is not None else [],
        "rationale": rationale,
        "supports": supports if supports is not None else [],
        "depends_on": depends_on if depends_on is not None else [],
        "answers": answers if answers is not None else [],
        "supersedes": supersedes if supersedes is not None else [],
        "evidence": evidence if evidence is not None else [],
        "revisit": revisit,
        "cost_if_wrong": cost_if_wrong,
        "pinned": pinned,
    }
    if supersede_reason is not None:
        record["supersede_reason"] = supersede_reason
    reject_question_text(record)
    if kind == "decision":
        if alternatives is not None and not isinstance(alternatives, list):
            raise _error("record", "alternatives must be a list")
        if choice is not None and not isinstance(choice, str):
            raise _error("record", "choice must be a string")
        record["choice"] = choice if choice is not None else ""
        record["alternatives"] = alternatives.copy() if alternatives is not None else []
        record["decided_by"] = decided_by if decided_by is not None else ""
        if not built:
            record["built"] = False
        reject_empty_reasoning(record)
    elif choice is not None or alternatives is not None or decided_by is not None or not built:
        raise _error(
            "record", "choice, alternatives, decided_by and built are decision-only fields"
        )
    # Validate the complete shape before append allocates the global ID.  The
    # temporary ID is never serialized and is replaced while holding the lock.
    if not record["id"]:
        record["id"] = KIND_LETTER[kind] + "1"
        validate_record(record)
        record["id"] = ""
    else:
        validate_record(record)
    return record


def _resolve_prefix(
    where: str, previous: list[dict[str, Any]] | None, prefix: Prefix | None
) -> Prefix | None:
    if prefix is not None and previous is not None:
        raise _error(where, "pass previous or prefix, not both")
    return Prefix(previous) if previous is not None else prefix


def validate_record(
    record: Any,
    *,
    previous: list[dict[str, Any]] | None = None,
    prefix: Prefix | None = None,
    copy_result: bool = True,
) -> dict[str, Any]:
    """Validate and return a record without mutating the caller's object.

    ``previous`` enables the ordering and cross-record relation checks used by
    both reads and appends. ``prefix`` supplies the same information already
    indexed, for a caller that validates many records in sequence.
    ``copy_result=False`` returns the object itself, for read(), whose input
    json.loads just built and nobody else holds; the copy was half its cost.
    """
    if not isinstance(record, dict):
        raise _error("record", "each JSONL line must be an object")
    if any(not isinstance(key, str) for key in record):
        raise _error("record", "field names must be strings")
    require_current(record)
    if record.get("kind") == corrections.KIND:
        return corrections.validate(record, _resolve_prefix("record", previous, prefix))
    if record.get("kind") == reviews.KIND:
        return reviews.validate(record, _resolve_prefix("record", previous, prefix))
    if record.get("kind") == retirements.KIND:
        return retirements.validate(record, _resolve_prefix("record", previous, prefix))
    unknown_fields = sorted(set(record) - ALLOWED_FIELDS)
    if unknown_fields:
        raise _error("record", f"unknown field(s): {', '.join(unknown_fields)}")
    kind = record.get("kind")
    if kind not in KINDS:
        raise _error("record", f"kind must be one of {', '.join(KINDS)}")
    record_id = record.get("id")
    if not isinstance(record_id, str) or not ID_RE.fullmatch(record_id):
        raise _error("record", "id must match cN, dN, or qN with a positive sequence number")
    id_prefix, number = record_id[0], int(record_id[1:])
    if id_prefix != KIND_LETTER[kind] or number < 1:
        raise _error("record", f"{kind} id {record_id!r} has the wrong prefix or sequence")
    if not isinstance(record.get("text"), str) or not record["text"].strip():
        raise _error(record_id, "text must be a non-empty string")
    state = record.get("state")
    if state not in STATES[kind]:
        raise _error(record_id, f"invalid {kind} state {state!r}")
    for field in ("ts", "author", "session", "branch", "rationale", "revisit", "cost_if_wrong"):
        if not isinstance(record.get(field), str):
            raise _error(record_id, f"{field} must be a string")
    if not isinstance(record.get("pinned"), bool):
        raise _error(record_id, "pinned must be boolean")
    if not _is_string_list(record.get("scope")):
        raise _error(record_id, "scope must be a list of non-empty strings")
    for field in ("depends_on", "answers", "supersedes"):
        if not _is_string_list(record.get(field)):
            raise _error(record_id, f"{field} must be a list of non-empty ID strings")
    supports = record.get("supports")
    if not isinstance(supports, list) or any(
        not _is_string_list(group) or not group for group in supports
    ):
        raise _error(record_id, "supports must be a list of conjunctive ID lists")
    evidence = record.get("evidence")
    if not isinstance(evidence, list):
        raise _error(record_id, "evidence must be a list of objects")
    for item in evidence:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("ref"), str)
            or not item["ref"].strip()
        ):
            raise _error(record_id, "each evidence object needs a non-empty ref")
        for field in ("checked_at", "commit"):
            if field in item and not isinstance(item[field], str):
                raise _error(record_id, f"evidence {field} must be a string")
        if any(key not in {"ref", "checked_at", "commit"} for key in item):
            raise _error(record_id, "evidence only permits ref, checked_at, and commit")
    if kind == "decision":
        if not isinstance(record.get("choice"), str) or not record["choice"].strip():
            raise _error(record_id, "decision choice must be a non-empty string")
        if not _is_string_list(record.get("alternatives")):
            raise _error(record_id, "decision alternatives must be a list of non-empty strings")
        if not isinstance(record.get("decided_by", ""), str):
            raise _error(record_id, "decision decided_by must be a string")
        if "built" in record and record["built"] is not False:
            raise _error(record_id, "built must be false when present")
    elif "choice" in record or "alternatives" in record:
        raise _error(record_id, "choice and alternatives are decision-only fields")
    elif "decided_by" in record:
        raise _error(record_id, "decided_by is a decision-only field")
    elif "built" in record:
        raise _error(record_id, "built is a decision-only field")
    # legacy is the schema 1 migration's audit trail. Nothing reads it, so its
    # shape is checked once, by the migration that writes it, and a rebase
    # carries it through untouched: its mapped_* lists keep the ids the
    # migration assigned.
    if "legacy" in record and not isinstance(record["legacy"], dict):
        raise _error(record_id, "legacy must be an object")
    if "migrated_from" in record:
        origin = record["migrated_from"]
        if not isinstance(origin, str) or not ID_RE.fullmatch(origin):
            raise _error(record_id, "migrated_from must be a record id such as 'd12'")
    if kind == "question" and state != "open":
        raise _error(
            record_id, "questions have recorded state open; resolution is derived from answers"
        )
    if kind == "question" and record["answers"]:
        raise _error(record_id, "questions cannot answer other questions")
    if kind != "decision" and record["depends_on"]:
        raise _error(record_id, "only decisions may have depends_on")
    if "supersede_reason" in record:
        if record["supersede_reason"] not in support.REASONS:
            raise _error(record_id, f"supersede_reason must be one of {', '.join(support.REASONS)}")
        if not record["supersedes"]:
            raise _error(record_id, "supersede_reason needs supersedes")

    prefix = _resolve_prefix(record_id, previous, prefix)
    if prefix is not None:
        known = prefix.by_id
        if record_id in known:
            raise _error(record_id, "duplicate ID")
        if number <= prefix.max_number.get(id_prefix, 0):
            raise _error(record_id, "per-kind sequence must increase; gaps are allowed")
        for field in ("supports", "depends_on", "answers", "supersedes"):
            ids = (
                [ref for group in supports for ref in group]
                if field == "supports"
                else record[field]
            )
            for ref in ids:
                if ref == record_id:
                    raise _error(record_id, f"{field} cannot refer to itself")
                target = known.get(ref)
                if target is None:
                    raise _error(record_id, f"{field} refers to unknown or later ID {ref!r}")
                if field == "supports" and target["kind"] not in ("claim", "decision"):
                    raise _error(record_id, f"supports target {ref!r} is not a claim or decision")
                if field == "depends_on" and target["kind"] not in ("claim", "decision"):
                    raise _error(record_id, f"depends_on target {ref!r} is not a claim or decision")
                if field == "answers" and target["kind"] != "question":
                    raise _error(record_id, f"answers target {ref!r} is not a question")
                if field == "supersedes" and target["kind"] != kind:
                    raise _error(record_id, f"supersedes target {ref!r} is a different kind")
                if field == "supersedes" and ref in prefix.retired:
                    raise _error(record_id, f"supersedes target {ref!r} is already retired")
    return copy.deepcopy(record) if copy_result else record


def validate_entries(entries: Any) -> list[dict[str, Any]]:
    if not isinstance(entries, list):
        raise _error("ledger", "entries must be a list")
    validated: list[dict[str, Any]] = []
    prefix = Prefix([])
    for index, entry in enumerate(entries, 1):
        try:
            record = validate_record(entry, prefix=prefix)
        except SchemaTooOld:
            raise
        except LedgerError as exc:
            raise _error(f"line {index}", str(exc).removeprefix("docket: ")) from exc
        validated.append(record)
        prefix.add(record)
    return validated


def _torn_tail(text: str) -> int | None:
    """Where an interrupted append's partial last line starts, or None.

    Every append ends its line with a newline, so an unparseable last line
    without one is a write that died midway. A bad line followed by a newline
    is corruption from somewhere else and stays an error.
    """
    if not text or text.endswith("\n"):
        return None
    start = text.rfind("\n") + 1
    try:
        json.loads(text[start:])
    except json.JSONDecodeError:
        return start
    return None


def _newer_than_us(value: Any) -> tuple[str, frozenset[str]] | None:
    """What a newer docket added to this line: its unknown kind or fields.

    Returns None for a line this version fully understands, or one too broken
    to tell, which validation then reports.
    """
    if not isinstance(value, dict):
        return None
    schema = value.get("schema")
    if type(schema) is not int or schema < SCHEMA:
        return None
    kind = value.get("kind")
    if not isinstance(kind, str):
        return None
    allowed = _LINE_FIELDS.get(kind)
    if allowed is None:
        return f"unknown kind {kind!r}", frozenset()
    extra = frozenset(k for k in value if isinstance(k, str)) - allowed
    if extra:
        return f"unknown field(s): {', '.join(sorted(extra))}", extra
    # No kind can correct these, so a newer docket made them correctable. A field
    # correctable for some kind but not this target's is a real error, left to validate.
    if kind == corrections.KIND and isinstance(value.get("fields"), dict):
        unknown = frozenset(value["fields"]) - corrections.correctable("decision")
        if unknown:
            return f"uncorrectable field(s): {', '.join(sorted(unknown))}", unknown
    return None


def read(path: Path | str, lock: bool = True, strict: bool = False) -> list[dict[str, Any]]:
    """Read and validate a ledger, raising on corruption.

    ``lock`` takes a shared lock for the duration of the file read, so a reader
    never sees a partially written line. Callers already holding the exclusive
    lock pass False.

    A line from a newer docket, with a kind or field this version does not
    know, is skipped or stripped with a warning so an older client can still
    brief and list. ``strict`` refuses it instead: every caller that writes
    records derived from this read passes it, because writing back a stripped
    copy would destroy what the newer version recorded.
    """
    path = Path(path)
    if not path.exists():
        return []
    try:
        if lock:
            with _ledger_lock(path, exclusive=False):
                text = path.read_text(encoding="utf-8")
        else:
            text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise _error("read", f"cannot read {path}: {exc}") from exc
    torn = _torn_tail(text)
    if torn is not None:
        print(
            f"docket: {path}: skipped a torn final line; the next append removes it",
            file=sys.stderr,
        )
        text = text[:torn]
    # Not splitlines(): ensure_ascii=False writes U+2028, U+2029 and U+0085 raw,
    # and splitlines() cuts a record at each. Text mode already folded CRLF.
    lines = text.split("\n")
    entries: list[dict[str, Any]] = []
    prefix = Prefix([])
    newer = 0
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise _error(f"line {line_number}", f"invalid JSON: {exc.msg}") from exc
        unknown = _newer_than_us(value)
        if unknown is not None:
            reason, extra = unknown
            if strict:
                raise _error(
                    f"line {line_number}",
                    f"{reason}; a newer docket wrote this line, so run 'docket update' "
                    "before writing to this ledger",
                )
            newer += 1
            if not extra:
                continue
            if reason.startswith("uncorrectable"):
                fields = {k: v for k, v in value["fields"].items() if k not in extra}
                if not fields:
                    continue
                value = {**value, "fields": fields}
            else:
                value = {k: v for k, v in value.items() if k not in extra}
        try:
            record = validate_record(value, prefix=prefix, copy_result=False)
        except SchemaTooOld:
            raise
        except LedgerError as exc:
            raise _error(f"line {line_number}", str(exc).removeprefix("docket: ")) from exc
        entries.append(record)
        prefix.add(record)
    if newer:
        print(
            f"docket: {path}: {newer} line(s) come from a newer docket and were read "
            "partially; run 'docket update' before writing",
            file=sys.stderr,
        )
    return entries


def next_id(entries: list[dict[str, Any]], kind: str) -> str:
    """The next number for ``kind``; each kind counts on its own from 1."""
    letter = KIND_LETTER[kind]
    numbers = []
    for entry in entries:
        match = ID_RE.fullmatch(str(entry.get("id", "")))
        if match and match.group(1) == letter:
            numbers.append(int(match.group(2)))
    return str(max(numbers, default=0) + 1)


def is_unbuilt(entry: dict[str, Any]) -> bool:
    return entry.get("kind") == "decision" and entry.get("built") is False


def allocate_id(entries: list[dict[str, Any]], kind: str) -> str:
    if kind not in KINDS:
        raise _error("record", f"unknown kind {kind!r}")
    return KIND_LETTER[kind] + next_id(entries, kind)


def retired_by(entries: list[dict[str, Any]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for entry in entries:
        for target in entry["supersedes"]:
            result[target] = entry["id"]
    return result


def resolved_by(
    entries: list[dict[str, Any]], line_retired: Collection[str] = frozenset()
) -> dict[str, list[str]]:
    active = {entry["id"]: entry for entry in entries}
    retired = retired_by(entries)
    applicability, _ = _decision_applicability(entries, retired)
    result: dict[str, list[str]] = {entry["id"]: [] for entry in entries}
    for entry in entries:
        if entry["kind"] not in ("claim", "decision"):
            continue
        if retired.get(entry["id"]) or entry["id"] in line_retired:
            continue
        acceptable = (entry["kind"] == "claim" and entry["state"] == "accepted") or (
            entry["kind"] == "decision"
            and entry["state"] == "adopted"
            and applicability.get(entry["id"], False)
        )
        if not acceptable:
            continue
        for question_id in entry["answers"]:
            if question_id in active:
                result[question_id].append(entry["id"])
    return result


def _decision_applicability(
    entries: list[dict[str, Any]],
    retired: dict[str, str] | None = None,
) -> tuple[dict[str, bool], dict[str, list[str]]]:
    """Evaluate decision prerequisites without changing recorded state."""
    retired = retired if retired is not None else retired_by(entries)
    by_id = {entry["id"]: entry for entry in entries}
    applicable: dict[str, bool] = {}
    blocked: dict[str, list[str]] = {}
    reason_of = {
        entry["id"]: entry.get("supersede_reason", support.DEFAULT_REASON) for entry in entries
    }

    # Validation refuses a reference to a later id, so a validated ledger is
    # acyclic. project(validated=True) skips that check, and a cycle there would
    # otherwise recurse until the stack ends. One shared set costs nothing.
    visiting: set[str] = set()
    hops = 0

    class _ForwardCycle(Exception):
        pass

    def check(entry_id: str) -> tuple[bool, list[str]]:
        if entry_id in visiting:
            # A cycle in the recorded depends_on graph is a corrupt ledger. One
            # that closes only through a supersession hop is valid, because every
            # record cites earlier ids; there the prerequisite rests on itself and
            # holds nothing, so the decision is blocked (least fixed point). A
            # `supports` cycle is flagged circular instead.
            if hops:
                raise _ForwardCycle
            raise _error(entry_id, "depends_on forms a cycle")
        visiting.add(entry_id)
        try:
            return _check(entry_id)
        finally:
            visiting.discard(entry_id)

    def _check(entry_id: str) -> tuple[bool, list[str]]:
        if entry_id in applicable:
            return applicable[entry_id], blocked[entry_id]
        entry = by_id[entry_id]
        if entry["kind"] == "claim":
            ok = entry["state"] == "accepted" and entry_id not in retired
            return ok, [] if ok else [entry_id]
        if entry["kind"] != "decision":
            return False, [entry_id]
        if entry["state"] != "adopted" or entry_id in retired:
            applicable[entry_id] = False
            blocked[entry_id] = [entry_id]
            return False, [entry_id]
        blockers: list[str] = []
        seen: set[str] = set()
        for dependency in entry["depends_on"]:
            head, crossed = support.head_of(dependency, retired, reason_of)
            if "reverse" in crossed:
                ok, reasons = False, [head]
            elif head == dependency:
                ok, reasons = check(head)
            else:
                nonlocal hops
                hops += 1
                try:
                    ok, reasons = check(head)
                except _ForwardCycle:
                    ok, reasons = False, [head]
                finally:
                    hops -= 1
            if not ok:
                for reason in [dependency, *reasons]:
                    if reason not in seen:
                        seen.add(reason)
                        blockers.append(reason)
        applicable[entry_id] = not blockers
        blocked[entry_id] = blockers
        return not blockers, blockers

    for entry in entries:
        if entry["kind"] == "decision":
            check(entry["id"])
    return applicable, blocked


def project(entries: list[dict[str, Any]], *, validated: bool = False) -> list[dict[str, Any]]:
    """Add derived retirement/resolution fields while preserving history.

    Pass ``validated`` for a list that came straight from ``read``, which has
    already crossed the validation boundary. Re-validating it doubled the cost
    of every CLI command.
    """
    if not validated:
        entries = validate_entries(entries)
    # corrections.fold and reviews.fold index every other line as a record.
    lines = [e for e in entries if e.get("kind") == retirements.KIND]
    entries = [e for e in entries if e.get("kind") != retirements.KIND]
    entries = corrections.fold(entries)
    entries = reviews.fold(entries)
    retired = retired_by(entries)
    line_retired = retirements.effective(lines, retired)
    answers = resolved_by(entries, line_retired)
    conflicted = conflicts.derive(entries, answers, lines, line_retired, retired)
    # Applicability keeps the supersession-only map: a line-retired prerequisite still holds.
    applicability, blocked = _decision_applicability(entries, retired)
    statuses = support.evaluate(
        entries, retired, applicability, {t: line["id"] for t, line in line_retired.items()}
    )
    result = []
    for entry in entries:
        # Shallow by design. Only top-level keys are added below, and the two
        # list fields are rebuilt with list(). On the validated=True path the
        # nested values stay shared with the caller's records, so a caller that
        # mutates them after projecting sees the change in both.
        projected = dict(entry)
        # A new list: projection is shallow, and context --since and migrate
        # still hold the raw records.
        if any("," in item for item in entry["scope"]):
            projected["scope"] = split_scope(entry["scope"])
        projected["recorded_state"] = entry["state"]
        if entry["kind"] == "question" and answers[entry["id"]]:
            projected["state"] = "resolved"
        if entry["id"] in conflicted:
            projected["state"] = "conflicted"
            projected["conflict"] = list(conflicted[entry["id"]])
        in_conflict = [q for q, ids in conflicted.items() if entry["id"] in ids]
        if in_conflict:
            projected["in_conflict"] = in_conflict
        line = line_retired.get(entry["id"])
        projected["retired_by"] = line["id"] if line else retired.get(entry["id"], "")
        if line:
            projected["retired_reason"] = line["reason"]
        projected["resolved_by"] = list(answers[entry["id"]])
        if entry["kind"] == "decision":
            projected["applicable"] = applicability.get(entry["id"], False)
            projected["blocked_by"] = list(blocked.get(entry["id"], []))
        if entry["id"] in statuses:
            projected.update(statuses[entry["id"]])
        result.append(projected)
    return result


def record_key(entry: dict[str, Any]) -> str:
    """A record's identity that survives renumbering.

    A merge or rebase gives the other branch's records fresh ids, so an id
    cited outside the ledger can come to name a different record. Text is the
    as-written text, from ``original`` once a correction has rewritten it in
    the projection; ts alone collides whenever two branches record within one
    second, which every scripted run does. An id token in the headline is
    masked: the per-kind renumber rewrites it, and a key that followed the
    rewrite would orphan every event stored before it. A headline with no
    token hashes exactly as it did before.
    """
    text = (entry.get("original") or {}).get("text", entry.get("text", ""))
    text = ID_TOKEN.sub("#", str(text or ""))
    fields = (entry.get("kind"), entry.get("ts"), entry.get("author"), entry.get("session"), text)
    raw = "\0".join(str(value or "") for value in fields)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def rebind(ids: list[str], keys: dict[str, str], entries: list[dict[str, Any]]) -> list[str]:
    """``ids`` with each one whose key now belongs to another record repointed.

    An id with no stored key, or whose record still carries the key, stays.
    So does one whose key matches no record or more than one: two records
    written in the same second by one session share a key, and guessing
    between them would be worse than reporting the id as it was written.
    """
    if not keys:
        return list(ids)
    by_id = {str(entry.get("id")): entry for entry in entries}
    holders: dict[str, list[str]] = {}
    for entry in entries:
        holders.setdefault(record_key(entry), []).append(str(entry.get("id")))
    out = []
    for ident in ids:
        key = keys.get(ident)
        current = by_id.get(ident)
        if key is None or (current is not None and record_key(current) == key):
            out.append(ident)
            continue
        found = holders.get(key, [])
        out.append(found[0] if len(found) == 1 else ident)
    return out


def stale_keys(ids: list[str], keys: dict[str, str], entries: list[dict[str, Any]]) -> list[str]:
    """Ids whose stored key fits neither their own record nor any other.

    ``rebind`` leaves such an id as written, so a caller that wants to report
    it needs this. An id with no record is not listed: that is a dangling
    reference, reported separately.
    """
    by_id = {str(entry.get("id")): entry for entry in entries}
    held = {record_key(entry) for entry in entries}
    return [
        ident
        for ident in ids
        if ident in keys
        and ident in by_id
        and record_key(by_id[ident]) != keys[ident]
        and keys[ident] not in held
    ]


def graph_payload(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the graph viewer's version 2 wire representation."""
    # CLI filters may pass a projected subset whose relation targets are not
    # present in that subset.  It has already crossed the validation boundary.
    projected = (
        copy.deepcopy(entries)
        if all(
            isinstance(entry, dict) and "recorded_state" in entry and "retired_by" in entry
            for entry in entries
        )
        else project(entries)
    )
    result = []
    for entry in projected:
        sets = copy.deepcopy(entry["supports"])
        union: list[str] = []
        for group in sets:
            for ref in group:
                if ref not in union:
                    union.append(ref)
        node = copy.deepcopy(entry)
        node.update(
            {
                "question": entry["text"],
                "answer": entry.get("choice", entry.get("rationale", "")),
                "cost": entry["cost_if_wrong"],
                "sets": sets,
                "supports": union,
            }
        )
        result.append(node)
    return {"version": 2, "entries": result}


@contextmanager
def _ledger_lock(path: Path, exclusive: bool = True) -> Iterator[None]:
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock:
        if os.name == "nt":
            # msvcrt has no shared mode, so a reader takes the exclusive lock.
            # LK_LOCK retries ten times over one second and then raises, so a
            # Windows reader that races a long append fails where a POSIX one
            # waits. The alternative is a torn read.
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


# The migration replaces the whole file and needs the lock an append takes.
ledger_lock = _ledger_lock


def append(path: Path | str, record: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
    """Validate and append one record under a process lock.

    The caller may supply an empty id; the record id, or a correction's
    `<target>.<n>`, is then allocated while holding the lock, preventing
    duplicate IDs between writers. A correction's write-time refusals, and its
    no-op field drop, run on the projection read under the same lock, but only
    for a correction that arrived with no id: that is the CLI path. A
    pre-numbered correction, arriving through rebase, skips them, the same way
    a pre-numbered record does.
    """
    return append_many(path, [record], dry_run=dry_run)[0]


_BATCH_REF = re.compile(r"@([1-9][0-9]*)$")


def _batch_refs(record: dict[str, Any], written: list[dict[str, Any]]) -> dict[str, Any]:
    """``record`` with each ``@N`` reference replaced by the id batch record N took."""

    def get(value: str) -> str:
        match = _BATCH_REF.fullmatch(value)
        if not match:
            return value
        index = int(match.group(1))
        if index > len(written):
            raise _error("batch", f"{value} names a record that is not earlier in this batch")
        return str(written[index - 1]["id"])

    for field in ("depends_on", "answers", "supersedes"):
        if isinstance(record.get(field), list):
            record[field] = [get(v) if isinstance(v, str) else v for v in record[field]]
    if isinstance(record.get("supports"), list):
        record["supports"] = [
            [get(v) if isinstance(v, str) else v for v in group]
            if isinstance(group, list)
            else group
            for group in record["supports"]
        ]
    for field in ("corrects", "reviews", "retires"):
        if isinstance(record.get(field), str):
            record[field] = get(record[field])
    return record


def _validated_batch_line(
    entries: list[dict[str, Any]], written: list[dict[str, Any]], record: dict[str, Any]
) -> dict[str, Any]:
    """``record`` numbered and checked against ``entries``, ready to append."""
    candidate = _batch_refs(copy.deepcopy(record), written)
    # Transient CLI marker: never a ledger field, so it goes before any validation.
    stated = candidate.pop("built_stated", False)
    if candidate.get("kind") == corrections.KIND:
        from_cli = not candidate.get("id")
        if from_cli:
            candidate["id"] = corrections.allocate(entries, str(candidate.get("corrects", "")))
        validate_record(candidate, previous=entries)
        if from_cli:
            corrections.refuse(entries, candidate)
    elif candidate.get("kind") == reviews.KIND:
        if not candidate.get("id"):
            candidate["id"] = reviews.allocate(entries, str(candidate.get("reviews", "")))
            # Grounds are what the record owes under this lock, not what
            # the caller saw before it.
            reviews.refuse(entries, candidate)
        validate_record(candidate, previous=entries)
    elif candidate.get("kind") == retirements.KIND:
        if not candidate.get("id"):
            candidate["id"] = retirements.allocate(entries, str(candidate.get("retires", "")))
            retirements.refuse(entries, candidate)
        validate_record(candidate, previous=entries)
    else:
        if not candidate.get("id"):
            # Superseding a line-retired record stays allowed: it is the undo path.
            line_retired = {e["retires"] for e in entries if e.get("kind") == retirements.KIND} - {
                t for e in entries for t in e.get("supersedes", [])
            }
            cited = {r for g in candidate.get("supports", []) for r in g}
            cited |= set(candidate.get("depends_on", [])) | set(candidate.get("answers", []))
            if retired_refs := sorted(cited & line_retired):
                raise _error(
                    "record", f"{retired_refs[0]} is retired; cite its successor or nothing"
                )
            if candidate.get("kind") == "decision" and not stated:
                superseded = [e for e in entries if e.get("id") in candidate["supersedes"]]
                if any(is_unbuilt(e) for e in superseded):
                    raise _error(
                        "record", "it supersedes an unbuilt decision; pass --built or --not-built"
                    )
            kind = candidate.get("kind") or ""
            candidate["id"] = allocate_id(entries, kind)
        validate_record(candidate, previous=entries)
    return candidate


def append_many(
    path: Path | str, records: list[dict[str, Any]], *, dry_run: bool = False
) -> list[dict[str, Any]]:
    """Validate every record, then append them all, under one lock.

    Nothing is written unless every record validates, so a batch is all or
    nothing. A reference written ``@N`` names the Nth record of the batch,
    counted from 1, which lets a batch cite a record it is creating.
    ``dry_run`` returns the numbered records and writes nothing.
    """
    path = Path(path)
    # The lock file and its directory are created on demand, which a dry run
    # must not do. Without the lock it can at worst see a torn tail, which read skips.
    with nullcontext() if dry_run else _ledger_lock(path):
        # flock is per file description, not per thread, so a locking read here
        # would block against the lock this call already holds.
        entries = read(path, lock=False, strict=True)
        written: list[dict[str, Any]] = []
        expanded: list[dict[str, Any]] = []
        for record in records:
            if record.get("kind") == retirements.KIND and record.get("expand"):
                expanded.extend(retirements.expand(entries, record))
            else:
                expanded.append(record)
        for number, record in enumerate(expanded, 1):
            try:
                candidate = _validated_batch_line(entries, written, record)
            except LedgerError as exc:
                if len(records) == 1:
                    raise
                raise LedgerError(
                    f"docket: line {number}: {str(exc).removeprefix('docket: ')}"
                ) from exc
            entries.append(candidate)
            written.append(candidate)
        if dry_run:
            return written
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.exists():
                with path.open("rb+") as raw:
                    data = raw.read()
                    torn = _torn_tail(data.decode("utf-8", errors="replace"))
                    if torn is not None:
                        raw.truncate(data.rfind(b"\n") + 1)
            with path.open("a+", encoding="utf-8") as stream:
                if stream.tell() > 0:
                    stream.seek(0, os.SEEK_END)
                    stream.seek(stream.tell() - 1)
                    if stream.read(1) != "\n":
                        stream.seek(0, os.SEEK_END)
                        stream.write("\n")
                    else:
                        stream.seek(0, os.SEEK_END)
                stream.write(
                    "".join(
                        json.dumps(c, ensure_ascii=False, separators=(",", ":")) + "\n"
                        for c in written
                    )
                )
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            raise _error("append", f"cannot write {path}: {exc}") from exc
    return written


def parse_evidence(value: str) -> dict[str, str]:
    """Parse a plain reference or a strict JSON evidence object."""
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return {"ref": value}
    if not isinstance(decoded, dict):
        return {"ref": value}
    return decoded
