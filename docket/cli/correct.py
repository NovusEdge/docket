import argparse
import sys
from typing import Any

from docket import corrections, env
from docket.ledger import ID_RE, LedgerError, append, parse_evidence
from docket.recording import check_headline, resolve_cost, resolve_scope
from docket.support import REASONS

# Flags that change what a record commits to. Accepted by the parser only so
# the refusal can name supersession instead of argparse's generic error.
FIXED_FLAGS = {
    "choice": "--choice",
    "state": "--state",
    "supports": "--supports",
    "depends_on": "--depends-on",
    "answers": "--answers",
    "supersedes": "--supersedes",
}
CLEARABLE = ("scope", "evidence", "alternatives")
CLEAR_FLAGS = {"scope": "--scope", "evidence": "--evidence", "alternatives": "--alternative"}


def corrections_fields(target_kind: str, values: dict[str, Any]) -> dict[str, Any]:
    """The CLI-side rules for a correction's fields, shared by `docket correct` and batches.

    ``target_kind`` is "" when the target is a batch reference whose kind is
    not known yet; the headline check is skipped then.
    """
    fields = dict(values)
    if isinstance(fields.get("text"), str) and target_kind:
        check_headline(target_kind, fields["text"])
    if fields.get("scope"):
        fields["scope"], _ = resolve_scope(fields["scope"])
    if "cost_if_wrong" in fields:
        fields["cost_if_wrong"], _ = resolve_cost(fields["cost_if_wrong"])
    if isinstance(fields.get("evidence"), list):
        fields["evidence"] = [
            parse_evidence(item) if isinstance(item, str) else item for item in fields["evidence"]
        ]
    return fields


def _fields(args: argparse.Namespace) -> dict:
    fields: dict = {}
    if args.text is not None:
        fields["text"] = args.text
    if args.rationale is not None:
        fields["rationale"] = args.rationale
    if args.scope:
        fields["scope"] = args.scope
    if args.evidence:
        fields["evidence"] = args.evidence
    if args.revisit is not None:
        fields["revisit"] = args.revisit
    if args.cost is not None:
        fields["cost_if_wrong"] = args.cost
    if args.pin:
        fields["pinned"] = True
    if args.unpin:
        fields["pinned"] = False
    if args.alternative:
        fields["alternatives"] = args.alternative
    if args.decided_by is not None:
        fields["decided_by"] = args.decided_by
    if args.supersede_reason is not None:
        fields["supersede_reason"] = args.supersede_reason
    fields = corrections_fields(
        {"c": "claim", "d": "decision", "q": "question"}[args.id[0]], fields
    )
    for name in args.clear:
        if name in fields:
            raise LedgerError(f"docket: --clear {name} and {CLEAR_FLAGS[name]} conflict")
        fields[name] = []
    return fields


def cmd_correct(args: argparse.Namespace) -> int:
    if not ID_RE.fullmatch(args.id):
        print("docket: correct names a claim, decision, or question id", file=sys.stderr)
        return 1
    fixed = [flag for dest, flag in FIXED_FLAGS.items() if getattr(args, dest) is not None]
    if fixed:
        print(
            f"docket: a correction cannot change {', '.join(fixed)}; record a "
            f"restatement with --supersedes {args.id} instead",
            file=sys.stderr,
        )
        return 1
    try:
        fields = _fields(args)
        if not fields:
            raise LedgerError("docket: name at least one field to correct")
        entry = append(
            env.ledger_path(),
            corrections.make(
                args.id,
                fields,
                reason=args.reason,
                author=env.resolved_author(),
                session=env.session_id(),
                branch=env.branch(env.project_root()),
            ),
        )
    except (LedgerError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{entry['id']}  corrects {entry['corrects']}: {', '.join(sorted(fields))}")
    return 0


def add_correct_parser(sub) -> None:
    co = sub.add_parser("correct", help="fix a record's wording or metadata, keeping its id")
    co.add_argument("id", help="the claim, decision, or question to correct")
    co.add_argument("--text", help="replace the headline")
    co.add_argument("--rationale", help="replace the rationale")
    co.add_argument(
        "--scope",
        action="append",
        default=[],
        metavar="PATH",
        help="replace the whole scope list; repeat for more; quote globs",
    )
    co.add_argument(
        "--evidence",
        action="append",
        default=[],
        metavar="REF",
        help="replace the whole evidence list; repeat for more",
    )
    co.add_argument("--revisit", help="replace the revisit condition")
    co.add_argument("--cost", help="replace the cost if wrong")
    pin = co.add_mutually_exclusive_group()
    pin.add_argument("--pin", action="store_true", help="pin it in briefings")
    pin.add_argument("--unpin", action="store_true", help="unpin it")
    co.add_argument(
        "--alternative",
        action="append",
        default=[],
        help="decision only: replace the whole alternatives list; repeat for more",
    )
    co.add_argument("--decided-by", help="decision only: replace who owns the decision")
    co.add_argument(
        "--supersede-reason", choices=REASONS, help="relabel why this record superseded another"
    )
    co.add_argument(
        "--clear", action="append", default=[], choices=CLEARABLE, help="set a list field to empty"
    )
    co.add_argument("--reason", default="", help="why the record was wrong")
    for dest, flag in FIXED_FLAGS.items():
        co.add_argument(flag, dest=dest, help=argparse.SUPPRESS)
    co.set_defaults(func=cmd_correct)
