"""Commands that print records a person asked for: list, show, where.

docket context assembles a whole briefing under a budget and lives in
docket.cli.context_cmd.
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


def _scalars(value: object) -> list:
    if isinstance(value, list):
        return [leaf for item in value for leaf in _scalars(item)]
    return [value]


def _count_keys(value: object) -> set[str]:
    """The distinct keys one record counts under; a set so a repeated item counts once."""
    keys = set()
    for leaf in _scalars(value):
        if leaf in (None, ""):
            continue
        keys.add(leaf if isinstance(leaf, str) else json.dumps(leaf))
    return keys or {"(none)"}


def _print_counts(entries: list[dict], names: list[str], as_json: bool) -> int:
    if len(names) != 1:
        print(f"docket: --count-by takes one field, got {len(names)}", file=sys.stderr)
        return 2
    counts: dict[str, int] = {}
    for e in entries:
        for key in _count_keys(e.get(names[0])):
            counts[key] = counts.get(key, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    if as_json:
        print(json.dumps(dict(ordered), ensure_ascii=False, indent=2))
    else:
        for key, n in ordered:
            print(f"{key}\t{n}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    if args.fields and not args.json:
        print("docket: --fields needs --json", file=sys.stderr)
        return 2
    query = where.parse(getattr(args, "where", None) or "")
    entries = project(read(env.ledger_path()), validated=True)
    cited = where.cited_ids(entries) if query.needs_links else frozenset()
    if not args.superseded and not query.wants_retired:
        entries = [e for e in entries if not e.get("retired_by")]
    if args.state:
        entries = [e for e in entries if e.get("state") == args.state]
    if getattr(args, "kind", None):
        entries = [e for e in entries if e.get("kind") == args.kind]
    if args.find:
        entries = [e for e in entries if _match(e, args.find)]
    entries = [e for e in entries if query.matches(e, cited)]
    if args.count:
        print(json.dumps({"count": len(entries)}) if args.json else len(entries))
        return 0
    if args.count_by:
        return _print_counts(entries, args.count_by, args.json)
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
    if args.fields and not args.json:
        print("docket: --fields needs --json", file=sys.stderr)
        return 2
    raw = read(env.ledger_path())
    if args.at:
        if not any(item.get("id") == args.at for item in raw):
            print(f"docket: unknown record {args.at}", file=sys.stderr)
            return 1
        at = positions(raw)
        cutoff = at[args.at]
        raw = [item for item in raw if at[item["id"]] <= cutoff]
    # Projected on first use: a command that names only correction ids never needs it.
    projected: list[dict] | None = None
    by_id: dict = {}
    found: list[dict] = []
    missing = False
    for ident in args.ids:
        is_line = bool(corrections.split_id(ident))
        if is_line:
            view = _correction_view(raw, ident)
        else:
            if projected is None:
                projected = project(raw, validated=True)
                by_id = {e.get("id"): e for e in projected}
            view = by_id.get(ident)
            if not view:
                _report_unknown(ident, projected)
        if not view:
            missing = True
            continue
        if args.json:
            if not is_line:
                view = _without_audit(view, getattr(args, "legacy", False))
            if args.fields:
                view = {k: view[k] for k in args.fields if k in view}
            found.append(view)
            continue
        if found:
            print()
        found.append(view)
        if is_line:
            _print_correction(view)
        else:
            _print_entry(view, by_id)
    if args.json and (found or len(args.ids) > 1):
        print(json.dumps(found[0] if len(args.ids) == 1 else found, indent=2))
    return 1 if missing else 0


def _report_unknown(ident: str, entries: list[dict]) -> None:
    print(f"docket: no entry {ident}", file=sys.stderr)
    # A current id never reaches this branch, so an old id that is also a
    # new id resolves above and stays silent.
    if any(ident in where.old_ids(item) for item in entries):
        print(
            f"docket: {ident} was renumbered by a migration; "
            f"find it with: docket list --where was:{ident}",
            file=sys.stderr,
        )


def _print_entry(e: dict, by_id: dict) -> None:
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


def _correction_view(raw: list, ident: str) -> dict | None:
    at = next((index for index, item in enumerate(raw) if item["id"] == ident), None)
    if at is None:
        print(f"docket: no entry {ident}", file=sys.stderr)
        return None
    line = raw[at]
    target = next(i for i in corrections.fold(raw[:at]) if i["id"] == line["corrects"])
    return {**line, "before": {field: target.get(field) for field in line["fields"]}}


def _print_correction(view: dict) -> None:
    print(f"{view['id']}  correction  corrects {view['corrects']}")
    for field, value in view["fields"].items():
        print(f"  {field}: {json.dumps(view['before'][field])} -> {json.dumps(value)}")
    if view["reason"]:
        print(f"  Reason: {view['reason']}")
    print(
        f"  Author: {view['author']}  Session: {view['session']}  Branch: {view['branch']}  "
        f"Ts: {view['ts']}"
    )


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
    entries = project(read(env.ledger_path()), validated=True)
    cited = where.cited_ids(entries) if query.needs_links else frozenset()
    for e in entries:
        if query.matches(e, cited):
            print(e["id"])
    return 0


__all__ = ["cmd_filter_ids", "cmd_list", "cmd_show", "cmd_where"]
