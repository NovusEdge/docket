import argparse
import json
import re
import sys
from typing import Any

from docket import corrections, env, link_nudge, retirements, reviews
from docket.cli.correct import corrections_fields
from docket.ledger import (
    LedgerError,
    append,
    append_many,
    make_record,
    project,
    read,
    reasoning_hints,
)
from docket.recording import (
    check_headline,
    normalize_batch_line,
    require_stated,
    resolve_cost,
    resolve_scope,
)

# The fields a batch line may set. author, session and branch come from the
# environment, as they do for a single record; id is allocated under the lock.
_BATCH_FIELDS = frozenset(
    {
        "kind",
        "text",
        "state",
        "choice",
        "alternatives",
        "scope",
        "rationale",
        "supports",
        "depends_on",
        "answers",
        "supersedes",
        "supersede_reason",
        "evidence",
        "revisit",
        "cost_if_wrong",
        "pinned",
        "decided_by",
        "built",
    }
)

# Event lines take no id and no transient markers: append_many allocates ids,
# and `expand` is the private marker `docket resolve` uses.
_EVENT_FIELDS = {
    corrections.KIND: frozenset({"kind", "corrects", "fields", "reason"}),
    reviews.KIND: frozenset({"kind", "reviews", "note"}),
    retirements.KIND: frozenset({"kind", "retires", "reason"}),
}


def _ids(values: list[str] | None) -> list[str]:
    """Every ID from a repeatable flag whose values may also be comma lists."""
    return [ref.strip() for value in values or () for ref in value.split(",") if ref.strip()]


def _provenance() -> dict[str, str]:
    return {
        "author": env.resolved_author(),
        "session": env.session_id(),
        "branch": env.branch(env.project_root()),
    }


def _shared_fields(args: argparse.Namespace) -> dict:
    from docket.ledger import parse_evidence

    return {
        "scope": args.scope or [],
        "rationale": args.rationale or "",
        "supports": [
            [ref.strip() for ref in group.split(",") if ref.strip()]
            for group in (args.supports or [])
        ],
        "depends_on": _ids(getattr(args, "depends_on", None)),
        "answers": _ids(getattr(args, "answers", None)),
        "supersedes": _ids(args.supersedes),
        "supersede_reason": args.supersede_reason,
        "evidence": [parse_evidence(item) for item in (args.evidence or [])],
        "revisit": args.revisit or "",
        "cost_if_wrong": args.cost or "",
        "pinned": bool(args.pin),
        **_provenance(),
    }


def _apply_rules(kind: str, text: Any, fields: dict[str, Any]) -> frozenset[str]:
    """Resolve the escapes in place, enforce the rules, and return the stated fields."""
    fields["scope"], scope_stated = resolve_scope(fields.get("scope") or [])
    fields["cost_if_wrong"], cost_stated = resolve_cost(fields.get("cost_if_wrong", ""))
    if isinstance(text, str):
        check_headline(kind, text)
    require_stated(kind, scope_stated=scope_stated, cost_stated=cost_stated)
    return frozenset(name for name, ok in (("scope", scope_stated), ("cost", cost_stated)) if ok)


def _summary(entry: dict[str, Any]) -> str:
    match entry["kind"]:
        case corrections.KIND:
            return f"corrects {entry['corrects']}"
        case reviews.KIND:
            pairs = ", ".join(f"{ground} -> {head}" for ground, head in entry["grounds"].items())
            return f"reviews {entry['reviews']}: {pairs}"
        case retirements.KIND:
            return f"retires {entry['retires']}"
    return f"{entry['state']}  {entry['text']}"


def _reopened(before: list[dict[str, Any]], path: Any, written: list[dict[str, Any]]) -> list[str]:
    """Notes for questions a write left open by superseding their only answer.

    ``before`` is the projection taken ahead of the write; the state after it
    is read back, so a question another record answers in the same write or
    still answers stays quiet.
    """
    after = {e["id"]: e for e in project(read(path), validated=True)}
    by_id = {e["id"]: e for e in before}
    notes: dict[str, str] = {}
    for entry in written:
        for old in entry.get("supersedes") or ():
            for question in by_id.get(old, {}).get("answers", []):
                if (
                    question not in entry.get("answers", [])
                    and by_id[question]["state"] == "resolved"
                    and after[question]["state"] == "open"
                ):
                    notes.setdefault(
                        question,
                        f"docket: {entry['id']}: {question} is open again; it was answered by "
                        f"{old}. Pass --answers {question} to keep it answered.",
                    )
    return list(notes.values())


def _link_notes(path: Any, written: list[dict[str, Any]]) -> list[str]:
    decisions = [entry for entry in written if entry.get("kind") == "decision"]
    unlinked = [entry for entry in decisions if link_nudge.wants_nudge(entry)]
    if not unlinked:
        return []
    # The repository the command runs in, not the ledger's parent: a global ledger lives outside it.
    files = link_nudge.tracked_files(env.project_root())
    if not files:
        return []
    found = link_nudge.suggest_many(decisions, project(read(path), validated=True), files)
    return [
        f"docket: {entry['id']}: no links; decisions with overlapping scope: "
        f"{', '.join(found[entry['id']])}. Link one with --supports or --depends-on if it holds "
        "this one up."
        for entry in unlinked
        if found[entry["id"]]
    ]


def _write_notes(
    before: list[dict[str, Any]], path: Any, written: list[dict[str, Any]]
) -> list[str]:
    # The record is already on disk and printed; a failing advisory must not turn that into exit 1,
    # which would invite a retry that duplicates it.
    notes: list[str] = []
    for source in (
        lambda: _reopened(before, path, written) if before else [],
        lambda: _link_notes(path, written),
    ):
        try:
            notes += source()
        except Exception:
            pass
    return notes


def _report(
    entries: list[dict[str, Any]], stated: list[frozenset[str]], *, as_json: bool, dry_run: bool
) -> None:
    for entry, given in zip(entries, stated, strict=True):
        if as_json or dry_run:
            print(json.dumps(entry, ensure_ascii=False))
        else:
            print(f"{entry['id']}  {_summary(entry)}")
        if entry["kind"] not in ("claim", "decision", "question"):
            continue
        # Hints go to stderr so a caller piping the record line is unaffected.
        for hint in reasoning_hints(entry, given):
            print(f"docket: {entry['id']}: {hint}", file=sys.stderr)
        if entry["supersedes"] and "supersede_reason" not in entry and entry["kind"] != "question":
            print(
                f"docket: {entry['id']}: recorded as revise; records citing "
                f"{', '.join(entry['supersedes'])} will owe review. Pass --supersede-reason "
                "restate if only wording or links changed.",
                file=sys.stderr,
            )
    if dry_run:
        print(
            f"docket: dry run; {len(entries)} record(s) validated, nothing written", file=sys.stderr
        )


def _print_notes(notes: list[str]) -> None:
    for note in notes:
        print(note, file=sys.stderr)


def _append_cli(kind: str, args: argparse.Namespace) -> int:
    try:
        if args.supersede_reason and not args.supersedes:
            raise LedgerError("docket: --supersede-reason needs --supersedes")
        fields = _shared_fields(args)
        if kind == "decision":
            fields.update(
                {
                    "state": args.state,
                    "choice": args.choice,
                    "alternatives": args.alternative or [],
                    "decided_by": args.decided_by,
                    "built": not args.not_built,
                }
            )
        elif kind == "claim":
            fields["state"] = args.state
        stated = _apply_rules(kind, args.text, fields)
        entry = make_record(kind, args.text, **fields)
        entry["id"] = ""
        if kind == "decision" and (args.built or args.not_built):
            entry["built_stated"] = True
        path = env.ledger_path()
        before = project(read(path), validated=True) if entry["supersedes"] else []
        entry = append(path, entry, dry_run=args.dry_run)
    except (LedgerError, OSError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    _report([entry], [stated], as_json=args.json, dry_run=args.dry_run)
    if not args.dry_run:
        _print_notes(_write_notes(before, path, [entry]))
    return 0


def _batch_event(
    where: str, value: dict[str, Any], earlier_kinds: list[str]
) -> tuple[dict[str, Any], frozenset[str]]:
    keys = _EVENT_FIELDS[value["kind"]]
    unknown = sorted(set(value) - keys)
    if unknown:
        raise LedgerError(f"{where}: unknown field(s): {', '.join(unknown)}")
    try:
        match value["kind"]:
            case corrections.KIND:
                fields = value.get("fields")
                if not isinstance(fields, dict) or not fields:
                    raise LedgerError("docket: a correction needs a non-empty fields object")
                target = str(value.get("corrects", ""))
                kind = _target_kind(target, earlier_kinds)
                if kind in _EVENT_FIELDS:
                    raise LedgerError("docket: a correction can only target a record")
                line = corrections.make(
                    target,
                    corrections_fields(kind, fields),
                    reason=value.get("reason", ""),
                    **_provenance(),
                )
            case reviews.KIND:
                line = reviews.make(
                    str(value.get("reviews", "")), note=value.get("note", ""), **_provenance()
                )
            case _:
                line = retirements.make(
                    str(value.get("retires", "")), value.get("reason", ""), **_provenance()
                )
    except LedgerError as exc:
        raise LedgerError(f"{where}: {str(exc).removeprefix('docket: ')}") from exc
    return line, frozenset()


def _target_kind(target: str, earlier_kinds: list[str]) -> str:
    """The record kind a correction's target names; "" when a batch reference is out of range."""
    if match := re.fullmatch(r"@(\d+)", target):
        index = int(match.group(1))
        return earlier_kinds[index - 1] if 0 < index <= len(earlier_kinds) else ""
    return {"c": "claim", "d": "decision", "q": "question"}.get(target[:1], "")


def _batch_record(
    line_number: int, value: Any, earlier_kinds: list[str] | None = None
) -> tuple[dict[str, Any], frozenset[str]]:
    from docket.ledger import parse_evidence

    where = f"docket: line {line_number}"
    if not isinstance(value, dict):
        raise LedgerError(f"{where}: each line must be a JSON object")
    if isinstance(value.get("kind"), str) and value["kind"] in _EVENT_FIELDS:
        return _batch_event(where, value, earlier_kinds or [])
    if "built" in value and not isinstance(value["built"], bool):
        raise LedgerError(f"{where}: built must be true or false")
    try:
        value = normalize_batch_line(value)
    except LedgerError as exc:
        raise LedgerError(f"{where}: {str(exc).removeprefix('docket: ')}") from exc
    unknown = sorted(set(value) - _BATCH_FIELDS)
    if unknown:
        raise LedgerError(f"{where}: unknown field(s): {', '.join(unknown)}")
    fields: dict[str, Any] = {k: v for k, v in value.items() if k not in ("kind", "text")}
    fields["evidence"] = [
        parse_evidence(item) if isinstance(item, str) else item
        for item in fields.get("evidence") or []
    ]
    fields.update(_provenance())
    try:
        stated = _apply_rules(str(value.get("kind", "")), value.get("text", ""), fields)
        # make_record checks shape only; relation targets, @N included, are
        # resolved and checked by append_many against the ledger.
        record = make_record(str(value.get("kind", "")), value.get("text", ""), **fields)
    except (LedgerError, TypeError) as exc:
        raise LedgerError(f"{where}: {str(exc).removeprefix('docket: ')}") from exc
    record["id"] = ""
    if "built" in value:
        record["built_stated"] = True
    return record, stated


def cmd_record(args: argparse.Namespace) -> int:
    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            with open(args.file, encoding="utf-8") as handle:
                text = handle.read()
        records, stated, kinds = [], [], []
        for number, line in enumerate(text.split("\n"), 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise LedgerError(f"docket: line {number}: invalid JSON: {exc.msg}") from exc
            record, given = _batch_record(number, value, kinds)
            records.append(record)
            kinds.append(record["kind"])
            stated.append(given)
        if not records:
            raise LedgerError("docket: record: no records in the input")
        path = env.ledger_path()
        supersedes = any(r.get("supersedes") for r in records)
        before = project(read(path), validated=True) if supersedes else []
        written = append_many(path, records, dry_run=args.dry_run)
    except (LedgerError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    _report(written, stated, as_json=args.json, dry_run=args.dry_run)
    if not args.dry_run:
        _print_notes(_write_notes(before, path, written))
    return 0


def cmd_claim(args: argparse.Namespace) -> int:
    return _append_cli("claim", args)


def cmd_decision(args: argparse.Namespace) -> int:
    return _append_cli("decision", args)


def cmd_question(args: argparse.Namespace) -> int:
    return _append_cli("question", args)
