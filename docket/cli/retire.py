import argparse
import sys

from docket import env, retirements
from docket.ledger import ID_RE, LedgerError, append, project, read


def cmd_retire(args: argparse.Namespace) -> int:
    if not ID_RE.fullmatch(args.id):
        print("docket: retire names a claim, decision or question id", file=sys.stderr)
        return 1
    path = env.ledger_path()
    try:
        questions = retirements.reopened(project(read(path), validated=True), args.id)
        line = append(
            path,
            retirements.make(
                args.id,
                args.reason,
                author=env.resolved_author(),
                session=env.session_id(),
                branch=env.branch(env.project_root()),
            ),
        )
        citers = retirements.owing_review(project(read(path), validated=True), args.id)
    except (LedgerError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{line['id']}  retires {line['retires']}")
    if citers:
        print(f"records citing {args.id} now owe review: {', '.join(citers)}", file=sys.stderr)
    if questions:
        print(
            f"questions {args.id} alone answered are open again: {', '.join(questions)}",
            file=sys.stderr,
        )
    return 0


def add_retire_parser(sub) -> None:
    rt = sub.add_parser("retire", help="take a record out of the current view without replacing it")
    rt.add_argument("id", help="the record to retire")
    rt.add_argument("--reason", required=True, help="why it no longer belongs in the current view")
    rt.set_defaults(func=cmd_retire)
