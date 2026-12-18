import argparse
import sys

from docket import env, retirements
from docket.ledger import ID_RE, LedgerError, append_many, project, read


def cmd_resolve(args: argparse.Namespace) -> int:
    if not ID_RE.fullmatch(args.question) or not ID_RE.fullmatch(args.keep):
        print("docket: resolve names a question id and an answer id", file=sys.stderr)
        return 1
    path = env.ledger_path()
    try:
        # Taken before the write: reopened needs the losers still answering.
        before = project(read(path), validated=True)
        lines = append_many(
            path,
            retirements.resolution_lines(
                args.question,
                args.keep,
                None,
                author=env.resolved_author(),
                session=env.session_id(),
                branch=env.branch(env.project_root()),
            ),
        )
        after = project(read(path), validated=True)
    except (LedgerError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    for line in lines:
        print(f"{line['id']}  retires {line['retires']}")
        citers = retirements.owing_review(after, line["retires"])
        questions = retirements.reopened(before, line["retires"])
        if citers:
            print(
                f"records citing {line['retires']} now owe review: {', '.join(citers)}",
                file=sys.stderr,
            )
        if questions:
            print(
                f"questions {line['retires']} alone answered are open again: {', '.join(questions)}",
                file=sys.stderr,
            )
    return 0


def add_resolve_parser(sub) -> None:
    rs = sub.add_parser("resolve", help="settle an answer conflict by keeping one answer")
    rs.add_argument("question", help="the conflicted question")
    rs.add_argument(
        "--keep", required=True, help="the answer that stays; every other current answer is retired"
    )
    rs.set_defaults(func=cmd_resolve)
