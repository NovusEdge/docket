"""docket context: the briefing a harness injects at session start.

Split from docket.cli.query to keep that file under the 300 line limit. list,
show and where print records a person asked for. This one assembles a whole
briefing under a character budget, and it runs on every session start.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

from docket import ROOT, env, version
from docket.cli.autoscope import auto_scope_files, uncommitted_paths
from docket.context_model import positions
from docket.env import read
from docket.ledger import SCHEMA, LedgerError, SchemaTooOld, project

# Harnesses that want context as their own hook envelope instead of plain
# text, keyed by the --for value. docs/installation.md is the source for
# these shapes; codex is absent because no local hooks.json on this machine
# shows what it expects, and guessing would ship a shape nobody verified.
CONTEXT_ENVELOPES = {
    "gemini": lambda text: {
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text},
    },
    "copilot": lambda text: {"additionalContext": text},
    "cursor": lambda text: {"additional_context": text},
}


def update_line() -> str | None:
    """One notice line, or None. Never performs a network request."""
    from docket.update import disabled, due, notice, read_state, spawn_fetch

    try:
        if disabled():
            return None
        # ROOT, never __file__: this module sits two levels below the checkout,
        # so parent.parent would name docket/ and the refresh would respawn
        # this file instead of the CLI.
        state = read_state()
        if due(state, time.time()):
            spawn_fetch(ROOT / "bin" / "docket")
        return notice(version(), str(state.get("latest", "")), ROOT)
    except Exception:
        return None


def _merge_notice() -> str | None:
    from docket import merge_setup

    try:
        return merge_setup.notice(env.project_root())
    except Exception:
        return None


def _print_context(text: str, args: argparse.Namespace, notice: str | None = None) -> int:
    body = f"{notice}\n{text}" if notice else text
    if not body:
        return 0
    if args.for_harness:
        print(json.dumps(CONTEXT_ENVELOPES[args.for_harness](body)))
    else:
        print(body, end="")
    return 0


_NO_FEATURE_HINT = (
    "# feature: none open, and the working tree has uncommitted changes outside .docket/. "
    "Before editing further, load the docket-feature skill and start a feature for that work, "
    "or commit it if it is finished."
)


def hooks_off() -> bool:
    """DOCKET_HOOKS=off silences the nags; the ledger briefing still prints."""
    return os.environ.get("DOCKET_HOOKS") == "off"


def _no_feature_hint() -> str:
    if hooks_off():
        return ""
    # Uncapped: a capped list could be filled by .docket/ paths and hide a
    # change elsewhere.
    dirty = any(not p.startswith(".docket/") for p in uncommitted_paths())
    return _NO_FEATURE_HINT if dirty else ""


def _feature_block(root, entries=None) -> str:
    """The active feature's brief, or the no-feature hint, or an empty string.

    With no feature store or no open feature, the result is a one-line hint
    when git reports uncommitted changes outside .docket/, and empty
    otherwise. An open feature on any branch suppresses the hint.

    This runs on every session start through the hook. A repository with no
    feature store, no git, or a store that will not read must still get a
    briefing, so every failure here degrades to no header and no hint.

    ``entries`` takes the projected ledger the caller already holds. Reading
    and projecting it again here doubled that work on every session start.
    """
    from docket import config, feature_brief, feature_project, features

    try:
        path = env.features_path()
        if not path.exists():
            return _no_feature_hint()
        current = feature_project.project(features.read(path))
        branch = env.branch(root)
        open_now = [f for f in current if f["state"] not in features.TERMINAL_STATES]
        on_branch = [f for f in open_now if f["branch"] == branch] if branch else []
        candidates = on_branch or open_now
        if not candidates:
            return _no_feature_hint()
        feature = candidates[-1]
        if entries is None:
            entries = project(read(env.ledger_path()), validated=True)
        files = feature_brief.expand(root, feature["paths"])
        attached = feature_brief.attach(
            entries,
            files,
            include=feature["include"],
            exclude=feature["exclude"],
            keys=feature["keys"],
        )
        blockers = feature_brief.blocking(attached)
        if blockers:
            feature = dict(feature, state="blocked")
        # The spec caps the header at the feature plus its three highest-ranked
        # records. The character share alone let a briefing with short records
        # carry a dozen, which is the record selection's job, not the header's.
        settings, _ = config.load(path.parent)
        return feature_brief.render(
            feature,
            attached[:3],
            limit_chars=feature_brief.budget_share(settings),
        )
    # SubprocessError covers TimeoutExpired, which git ls-files raises on a
    # slow or huge tree. It is not an OSError, so it escaped and turned a
    # session start into a traceback.
    except (features.FeatureError, LedgerError, OSError, subprocess.SubprocessError):
        return ""


def migrate_instruction(exc: SchemaTooOld) -> str:
    command = ROOT / "bin" / "docket"
    return (
        f"docket: this project's ledger is schema {exc.version} and this docket reads "
        f"schema {SCHEMA}. Run `{command} migrate` to convert it. If any files cite "
        "ledger ids, add `--rewrite FILE...` to rewrite them in the same run. "
        "Then commit ledger.jsonl and the features files, but not the ledger.jsonl.schema* "
        "backup.\n"
    )


def _unreadable(exc: Exception, args: argparse.Namespace, notice: str | None) -> int:
    # SessionStart treats a nonzero exit as a hook error and drops stdout, so
    # the agent would get neither the briefing nor a reason. Exit 0 instead.
    text = (
        f"docket: the ledger is unreadable ({str(exc).removeprefix('docket: ')}). Run `{ROOT / 'bin' / 'docket'} check` "
        "to find the bad line before relying on or recording to it.\n"
    )
    return _print_context(text, args, notice)


def _hook_payload() -> dict | None:
    """The SessionStart payload, or None when stdin is missing, a terminal, or not a JSON object."""
    stream = sys.stdin
    try:
        if stream is None or stream.isatty():
            return None
        value = json.loads(stream.read() or "null")
    except (ValueError, OSError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _after_briefing(payload: dict) -> None:
    # Runs after the briefing printed, and swallows everything: a nonzero exit
    # would make Claude Code drop the briefing.
    try:
        from docket import hook_state

        if payload.get("source") in ("compact", "clear"):
            key = hook_state.session_key(payload)
            if key:
                hook_state.reset(hook_state.shown_file(key))
        hook_state.sweep()
    except Exception:
        pass


def cmd_context(args: argparse.Namespace) -> int:
    payload = _hook_payload() if getattr(args, "from_hook", False) else None
    task_scoped = bool(args.query or args.file or args.all_records)
    status = _run_context(
        args, read_time=payload is not None and not hooks_off() and not task_scoped
    )
    if payload is not None:
        sys.stdout.flush()
        _after_briefing(payload)
    return status


def _run_context(args: argparse.Namespace, read_time: bool) -> int:
    from docket.config import ConfigError
    from docket.config import load as load_settings
    from docket.context import build_context as render_context

    try:
        settings, settings_id = load_settings(env.ledger_path().parent)
    except ConfigError as exc:
        print(f"docket: {exc}", file=sys.stderr)
        return 1
    notices = () if hooks_off() else (update_line(), _merge_notice())
    line = "\n".join(filter(None, notices)) or None
    # Validate against the loaded minimum, not a literal. A config that raises
    # budget.minimum would otherwise let a too-small value through and surface
    # as an uncaught ValueError from the renderer.
    minimum = settings["budget"]["minimum"]
    if args.max_chars is not None and args.max_chars < minimum:
        print(f"docket: --max-chars must be at least {minimum}", file=sys.stderr)
        return 2
    if args.since:
        from docket.context import build_delta

        try:
            raw = read(env.ledger_path())
        except SchemaTooOld as exc:
            return _print_context(migrate_instruction(exc), args, line)
        except (LedgerError, OSError) as exc:
            return _unreadable(exc, args, line)
        # Project twice. The second projection is the history as it stood at the
        # baseline, and the renderer needs it to tell a new loss from an old one.
        ident = args.since.partition("@")[0]
        at = positions(raw)
        # An unknown baseline yields an empty prefix, and build_delta then
        # returns None on the same id. Do not raise here.
        prefix = raw[: at[ident] + 1] if ident in at else []
        projected = project(raw)
        delta = build_delta(
            projected,
            since=args.since,
            baseline=project(prefix),
            raw=raw,
            max_chars=args.max_chars,
            ledger=str(env.ledger_path()),
            settings=settings,
        )
        if delta is not None:
            # A delta briefing is the resumed-session case the feature store
            # exists for, so it carries the header the full briefing carries.
            block = _feature_block(env.project_root(), projected)
            return _print_context(f"{block}\n\n{delta}" if block else delta, args, line)
        print(
            f"docket: baseline {args.since} is unknown or stale; printing a full briefing",
            file=sys.stderr,
        )

    files = tuple(args.file or ())
    forced = args.auto_scope is True
    default_on = args.auto_scope is None and not args.query and not files and not args.all_records
    if forced or default_on:
        files = tuple(dict.fromkeys(files + auto_scope_files(settings["auto_scope"]["limit"])))
    try:
        raw = read(env.ledger_path())
        entries = project(raw, validated=True)
        text = render_context(
            entries,
            query=args.query or "",
            files=files,
            max_chars=args.max_chars,
            ledger=str(env.ledger_path()),
            all_records=args.all_records,
            settings=settings,
            settings_id=settings_id,
            feature=_feature_block(env.project_root(), entries),
            latest_id=raw[-1]["id"] if raw else "",
            command=str(ROOT / "bin" / "docket"),
            explain=args.explain,
            read_time_root=env.project_root() if read_time else None,
        )
    except SchemaTooOld as exc:
        return _print_context(migrate_instruction(exc), args, line)
    except (LedgerError, OSError) as exc:
        return _unreadable(exc, args, line)
    return _print_context(text, args, line)


__all__ = ["CONTEXT_ENVELOPES", "cmd_context", "migrate_instruction", "update_line"]
