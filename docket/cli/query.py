"""Commands that print records a person asked for: list, show, where.

docket context assembles a whole briefing under a budget and lives in
docket.cli.context_cmd, which keeps this file under the 300 line limit.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import textwrap

from docket import corrections, env, ledger, support, where
from docket.cli.term import _DIM, _STATE_COLOR, _c, _match, _use_color
from docket.context_model import positions
from docket.env import LEDGER, justification_sets, read
from docket.ledger import project

_LIST_ID_W, _LIST_STATE_W = 5, 9
_LIST_HEAD_W = _LIST_ID_W + 1 + _LIST_STATE_W + 1  # clears the id+state columns


def _state_label(e: dict) -> str:
    state = e.get("state", "")
    return f"{state}, not built" if state == "adopted" and ledger.is_unbuilt(e) else state


def _list_dim_tail(line: str, marker: str, use_color: bool) -> str:
    """Dim a line from `marker` onward, if the line carries it at all.

    Wrapping can split the marker onto a line of its own or leave it whole;
    either way the dim colour must start where the marker starts, not at
    column 0.
    """
    idx = line.find(marker)
    if idx == -1 or not use_color:
        return line
    return line[:idx] + _c(_DIM, line[idx:], use_color)


_DERIVED_FIELDS = frozenset(
    {
        "recorded_state",
        "retired_by",
        "retired_reason",
        "conflict",
        "in_conflict",
        "resolved_by",
        "applicable",
        "blocked_by",
        "support",
        "review_owed",
        "lost_grounds",
        "original",
        "corrections",
        "reviews",
    }
)
JSON_FIELDS = tuple(sorted(ledger.ALLOWED_FIELDS - ledger.AUDIT_FIELDS | _DERIVED_FIELDS))


def _without_audit(entry: dict, keep: bool) -> dict:
    """Migration audit fields (legacy alone is about a tenth of a ledger's JSON) are read by nothing but --legacy."""
    if keep or ledger.AUDIT_FIELDS.isdisjoint(entry):
        return entry
    return {k: v for k, v in entry.items() if k not in ledger.AUDIT_FIELDS}


def fields_arg(value: str) -> list[str]:
    names = [n for n in value.split(",") if n]
    unknown = [n for n in names if n not in JSON_FIELDS]
    if unknown or not names:
        raise argparse.ArgumentTypeError(
            f"unknown field {', '.join(unknown) or value!r}; valid fields: {', '.join(JSON_FIELDS)}"
        )
    return names


def cmd_list(args: argparse.Namespace) -> int:
    if args.fields and not args.json:
        print("docket: --fields needs --json", file=sys.stderr)
        return 2
    query = where.parse(getattr(args, "where", None) or "")
    entries = project(read(env.ledger_path()), validated=True)
    if not args.superseded and not query.wants_retired:
        entries = [e for e in entries if not e.get("retired_by")]
    if args.state:
        entries = [e for e in entries if e.get("state") == args.state]
    if getattr(args, "kind", None):
        entries = [e for e in entries if e.get("kind") == args.kind]
    if args.find:
        entries = [e for e in entries if _match(e, args.find)]
    entries = [e for e in entries if query.matches(e)]
    if not entries:
        if getattr(args, "json", False):
            print("[]")
            return 0
        print("docket: nothing recorded")
        return 0
    if getattr(args, "json", False):
        rows = [_without_audit(e, args.legacy) for e in entries]
        if args.fields:
            rows = [{k: e[k] for k in args.fields if k in e} for e in rows]
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    use_color = False if args.plain else True if args.pretty else _use_color()
    width = shutil.get_terminal_size().columns

    if args.oneline:
        for e in entries:
            id_str = _c(_STATE_COLOR.get(e["state"], _DIM), f"{e['id']:<{_LIST_ID_W}}", use_color)
            # Truncated, never wrapped: one entry stays one line, which is what
            # makes the mode scannable and pipeable into grep.
            room = max(width - _LIST_ID_W - _LIST_STATE_W - 2, 20)
            question = textwrap.shorten(e["text"], width=room, placeholder="...")
            print(f"{id_str} {_state_label(e):<{_LIST_STATE_W}} {question}")
        return 0

    for e in entries:
        sets = justification_sets(e)
        # " | " separates alternatives; each alternative's own ids stay comma-joined.
        dep = f"  <- {' | '.join(','.join(s) for s in sets)}" if sets else ""
        verb = "retired" if e.get("retired_reason") else "superseded"
        gone = f"  ({verb} by {e['retired_by']})" if e.get("retired_by") else ""

        id_str = _c(_STATE_COLOR.get(e["state"], _DIM), f"{e['id']:<{_LIST_ID_W}}", use_color)
        state_str = _c(
            _STATE_COLOR.get(e["state"], _DIM), f"{_state_label(e):<{_LIST_STATE_W}}", use_color
        )

        avail = max(width - _LIST_HEAD_W, 20)
        wrapped = textwrap.wrap(e["text"] + dep + gone, width=avail) or [""]
        print(
            f"{id_str} {state_str} "
            + _list_dim_tail(
                _list_dim_tail(wrapped[0], "<-", use_color), "(superseded by", use_color
            )
        )
        for line in wrapped[1:]:
            line = _list_dim_tail(
                _list_dim_tail(line, "<-", use_color), "(superseded by", use_color
            )
            print(" " * _LIST_HEAD_W + line)

        detail = e.get("choice", e.get("rationale", ""))
        if detail:
            for line in textwrap.wrap(detail, width=max(width - 6, 20)) or [""]:
                print("      " + line)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    raw = read(env.ledger_path())
    if args.at:
        if not any(item.get("id") == args.at for item in raw):
            print(f"docket: unknown record {args.at}", file=sys.stderr)
            return 1
        at = positions(raw)
        cutoff = at[args.at]
        raw = [item for item in raw if at[item["id"]] <= cutoff]
    if corrections.split_id(args.id):
        return _show_correction(raw, args.id, args.json)
    entries = project(raw, validated=True)
    by_id = {e.get("id"): e for e in entries}
    e = by_id.get(args.id)
    if not e:
        print(f"docket: no entry {args.id}", file=sys.stderr)
        # A current id never reaches this branch, so an old id that is also a
        # new id resolves above and stays silent.
        if any(args.id in where.old_ids(item) for item in entries):
            print(
                f"docket: {args.id} was renumbered by a migration; "
                f"find it with: docket list --where was:{args.id}",
                file=sys.stderr,
            )
        return 1

    if args.json:
        print(json.dumps(_without_audit(e, getattr(args, "legacy", False)), indent=2))
        return 0

    def cite(i: str) -> str:
        q = by_id.get(i, {}).get("text")
        return f"{i} ({q})" if q else i

    width = shutil.get_terminal_size().columns

    def field(label: str, value: str) -> None:
        """One labelled field, wrapped under a hanging indent past the label."""
        indent = " " * (len(label) + 4)
        for i, line in enumerate(
            textwrap.wrap(f"  {label}: {value}", width=width, subsequent_indent=indent)
            or [f"  {label}:"]
        ):
            print(line)

    for line in textwrap.wrap(
        f"{e['id']}  {e.get('kind', '')}  {_state_label(e)}  {e.get('text', '')}",
        width=width,
        subsequent_indent=" " * 15,
    ):
        print(line)
    field("Choice", e.get("choice", ""))
    field("Rationale", e.get("rationale", ""))
    sets = justification_sets(e)
    if sets:
        field("Because", " | ".join(", ".join(cite(i) for i in s) for s in sets))
    supersedes = e.get("supersedes") or []
    if supersedes:
        field("Supersedes", ", ".join(cite(i) for i in supersedes))
    if e.get("retired_by"):
        field("Retired by" if e.get("retired_reason") else "Superseded by", cite(e["retired_by"]))
    if e.get("retired_reason"):
        field("Reason", e["retired_reason"])
    if e.get("depends_on"):
        field("Depends on", ", ".join(cite(i) for i in e["depends_on"]))
    if e.get("answers"):
        field("Answers", ", ".join(cite(i) for i in e["answers"]))
    if e.get("resolved_by"):
        field("Resolved by", ", ".join(cite(i) for i in e["resolved_by"]))
    if e.get("conflict"):
        field("Conflict", ", ".join(cite(i) for i in e["conflict"]))
    if e.get("decided_by"):
        field("Decided by", e["decided_by"])
    if e.get("cost_if_wrong"):
        field("Cost if wrong", e["cost_if_wrong"])
    if e.get("corrections"):
        field("Corrections", ", ".join(e["corrections"]))
    if support.surfaced(e, "flagged"):
        field(
            "Review owed",
            ", ".join(f"{o['ground']} -> {o['head']} ({o['because']})" for o in e["review_owed"]),
        )
    if support.surfaced(e, "unsupported"):
        field(
            "Lost grounds", ", ".join(f"{o['ground']} ({o['because']})" for o in e["lost_grounds"])
        )
    field("Recorded state", e.get("recorded_state", e.get("state", "")))
    print(f"  Recorded: {e.get('ts', '')}")
    print(
        f"  Author: {e.get('author', '')}  Session: {e.get('session', '')}  Branch: {e.get('branch', '')}"
    )
    return 0


def _show_correction(raw: list, ident: str, as_json: bool) -> int:
    at = next((index for index, item in enumerate(raw) if item["id"] == ident), None)
    if at is None:
        print(f"docket: no entry {ident}", file=sys.stderr)
        return 1
    line = raw[at]
    target = next(i for i in corrections.fold(raw[:at]) if i["id"] == line["corrects"])
    before = {field: target.get(field) for field in line["fields"]}
    if as_json:
        print(json.dumps({**line, "before": before}, indent=2))
        return 0
    print(f"{ident}  correction  corrects {line['corrects']}")
    for field, value in line["fields"].items():
        print(f"  {field}: {json.dumps(before[field])} -> {json.dumps(value)}")
    if line["reason"]:
        print(f"  Reason: {line['reason']}")
    print(
        f"  Author: {line['author']}  Session: {line['session']}  Branch: {line['branch']}  "
        f"Ts: {line['ts']}"
    )
    return 0


def cmd_where(args: argparse.Namespace) -> int:
    path = env.ledger_path()
    kind = "project" if LEDGER.name in str(path) and ".claude" not in str(path) else "global"
    print(f"{path}  ({kind}, {'exists' if path.exists() else 'not created yet'})")
    return 0


def cmd_filter_ids(args: argparse.Namespace) -> int:
    """Print the id of every record the query matches, retired included.

    The graph viewer runs this for a query with a field term and keeps the
    rows whose ids it prints.
    """
    parts = list(args.query)
    # argparse keeps the "--" separator at the head of a REMAINDER list.
    if parts[:1] == ["--"]:
        parts = parts[1:]
    query = where.parse(" ".join(parts))
    for e in project(read(env.ledger_path()), validated=True):
        if query.matches(e):
            print(e["id"])
    return 0


__all__ = ["cmd_filter_ids", "cmd_list", "cmd_show", "cmd_where"]
