"""Rendering for the feature brief command."""

from __future__ import annotations

import sys

from docket import config, env, feature_project, features


def cmd_feature_brief(args) -> int:
    from docket import feature_brief, ledger

    path = env.features_path()
    root = env.project_root()
    current = feature_project.project(features.read(path))
    if args.name:
        feature = feature_project.resolve(current, args.name)
    else:
        branch = env.branch(root)
        candidates = feature_project.open_candidates(current, branch)
        if not candidates:
            print(
                "docket: no active feature; name one or run 'docket feature start'",
                file=sys.stderr,
            )
            return 1
        feature = candidates[-1]

    entries = ledger.project(ledger.read(env.ledger_path()), validated=True)
    attached = feature_brief.attach_feature(entries, root, feature)
    # Standalone brief takes the whole budget. budget_share is the slice the
    # briefing header gets, where the record selection needs the rest.
    settings, _ = config.load(path.parent)
    feature = dict(feature)
    blockers = feature_brief.blocking(attached)
    if blockers and feature["state"] not in features.TERMINAL_STATES:
        feature["state"] = "blocked"
    print(feature_brief.render(feature, attached, limit_chars=settings["budget"]["target"]))
    return 0


__all__ = ["cmd_feature_brief"]
