#!/usr/bin/env python3
"""Route a direct write to a ledger through the human.

A ledger is append-only and validated on every read, so a record written
around the CLI can break it in ways no command reports until the next
session start. This asks before any tool edits a ledger file, and says
which command does the job properly.

Reads the PreToolUse payload on stdin and prints an "ask" decision when the
call targets a ledger. For a Read or an edit of any other file it adds context
naming the recorded decisions whose scope covers that file, each record once
per session (once per subagent inside one), and on the session's third
distinct edited file with no feature open it says to start one. Every other
call exits silently.

This catches routine edits, not a determined one. Eval, a script that writes
the ledger, a variable holding the path or other indirection can still write
it; the hook prevents accidents and does not enforce append-only.

DOCKET_HOOKS=off is the human's opt-out: the hook exits silently for every
call, ledger writes included.

A hook that fails open costs a session nothing and a hook that fails closed
costs it everything.
"""

from __future__ import annotations

import contextlib
import fnmatch
import io
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from docket import (
    hook_state,  # noqa: E402  (stdlib-only module; the ledger code loads later, if at all)
)

# migrate keeps the original at ledger.jsonl.schemaN, N the starting version,
# so a fixed suffix list goes stale with every schema bump.
LEDGER_NAME = re.compile(r"\.(?:jsonl(?:\.schema[0-9]+)?|json)$")
GLOB_SAMPLES = ("ledger.jsonl", "ledger.jsonl.schema1", "features.jsonl", "migration-v0.8-map.json")

# Allowlist, because a command string cannot be read for intent. Anything that
# names a ledger and is not on this list gets the prompt, including every
# inline interpreter and heredoc. Those are the constructs an edit hides in.
READERS = re.compile(
    r"^(?:cd|cat|head|tail|less|more|wc|grep|egrep|fgrep|rg|jq|cut|sort|uniq|nl|"
    r"md5sum|sha256sum|stat|file|ls|find|diff|cmp|git|python3?\s+-m\s+json\.tool)$"
)

# Four of the readers write when asked to. `git restore` and `git checkout --`
# rewrite a tracked ledger from history, `find -delete` removes it, `sort -o`
# and `uniq in out` write over it. The name alone settles nothing for these, so
# their arguments decide.
# add, stage and commit copy the file into the index and object store and leave
# the working copy alone; committing the ledger with its work is the documented
# workflow, so asking there trains people to approve the prompt blind.
GIT_LEAVES_FILE = frozenset(
    {
        "add",
        "blame",
        "cat-file",
        "commit",
        "diff",
        "grep",
        "log",
        "ls-files",
        "ls-tree",
        "rev-list",
        "rev-parse",
        "show",
        "shortlog",
        "stage",
        "status",
    }
)

FIND_WRITE_ACTIONS = frozenset(
    {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf"}
)


# Global options that take a separate value. Without these, the value of `git
# -C path log` reads as the subcommand.
GIT_VALUE_OPTIONS = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
)


def _git_writes(args: list[str]) -> bool:
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in GIT_VALUE_OPTIONS:
            skip = True
            continue
        if arg.startswith("-"):
            continue
        return arg not in GIT_LEAVES_FILE
    return False


def _sort_writes(args: list[str]) -> bool:
    # -o bundles, so `sort -uo FILE` writes FILE. Any short cluster ending in o
    # counts, which also catches `-ko` at the cost of a prompt nobody minds.
    return any(re.fullmatch(r"-[A-Za-z]*o", arg) or arg.startswith("--output") for arg in args)


def _uniq_writes(args: list[str]) -> bool:
    # uniq INPUT OUTPUT writes the second operand.
    return sum(1 for arg in args if not arg.startswith("-")) > 1


WRITE_MODES = {
    "git": _git_writes,
    "find": lambda args: any(arg in FIND_WRITE_ACTIONS for arg in args),
    "sort": _sort_writes,
    "uniq": _uniq_writes,
}

# The sanctioned path. `docket` alone is the installed name; bin/docket is the
# checkout. Both validate every record before they append it.
DOCKET_CLI = re.compile(r"^(?:[^\s;&|]*/)?docket(?:\.py)?$")

# A shell construct whose effect the hook cannot read at all.
OPAQUE = re.compile(
    r"(^|[\s;&|(])(?:python3?|perl|ruby|node|deno|bun|php|osascript|bash|sh|zsh)"
    r"\s+-\w*[ce]\b"
    r"|<<-?\s*['\"]?\w+"  # heredoc
    r"|\$\(|`"  # command substitution
    r"|\beval\b|\bexec\b"
    r"|base64\s+(?:-d|--decode)"
)

# A quoted delimiter makes the body literal: the shell expands nothing in it.
# Commit tooling passes messages this way, through `-F -` or `-m "$(cat <<'EOF'
# ...)"`, and a message about ledger work names the ledger and quotes backticks.
# The body ends at the first line holding only the tag; matching trailing blanks
# can only end it earlier than the shell does, which leaves more text to check.
_QUOTED_HEREDOC = (
    r"<<-?[ \t]*(?P<q>['\"])(?P<tag>\w+)(?P=q)(?P<rest>[^\n]*)\n"
    r"(?:.*?\n)??[ \t]*(?P=tag)[ \t]*(?=\n|$)"
)
CAT_MESSAGE = re.compile(r"\$\(\s*cat\s+" + _QUOTED_HEREDOC + r"\s*\)", re.S)
HEREDOC_MESSAGE = re.compile(_QUOTED_HEREDOC, re.S)

# Writes nothing: discarding to /dev/null, or duplicating one descriptor onto another.
HARMLESS_REDIRECT = re.compile(r"(?:&|\d*)>>?\s*/dev/null\b|\d*>&(?:\d+|-)")

SEGMENT_SPLIT = re.compile(r"\|\||&&|[;|&\n]")


def global_root() -> Path:
    if env := os.environ.get("DOCKET_HOME"):
        return Path(env).expanduser()
    if env := os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(env).expanduser() / "docket"
    return Path.home() / ".claude" / "docket"


def is_ledger(path: str, cwd: str) -> bool:
    if not path:
        return False
    try:
        resolved = Path(path)
        if not resolved.is_absolute():
            resolved = Path(cwd or ".") / resolved
        resolved = Path(os.path.normpath(str(resolved)))
    except (OSError, ValueError):
        return False
    name = resolved.name
    # A glob under .docket may expand to the ledger: `>> .docket/l*`.
    if ".docket" in resolved.parts and any(c in name for c in "*?["):
        return any(fnmatch.fnmatchcase(n, name) for n in GLOB_SAMPLES)
    # The directory counts as a target. A command can name the ledger by a
    # pattern it never spells out, as `find .docket -name 'ledger.jsonl'` does.
    if name == ".docket":
        return True
    if not LEDGER_NAME.search(name):
        return False
    if ".docket" in resolved.parts:
        return True
    try:
        return global_root() in resolved.parents
    except (OSError, ValueError):
        return False


def _names_ledger(word: str, cwd: str) -> bool:
    """Whether a shell word names a ledger, plain or as --flag=path."""
    if is_ledger(word, cwd):
        return True
    _, sep, value = word.partition("=")
    return bool(sep and value) and is_ledger(value, cwd)


def bash_targets_ledger(command: str, cwd: str) -> bool:
    """Whether a shell command naming a ledger needs the human.

    A command string does not say what it will do, so the answer is yes unless
    every segment that names a ledger is the docket CLI or a plain reader. An
    inline interpreter, a heredoc, a command substitution or an eval says
    nothing about its effect, so it always asks.
    """

    segments = _segments_with_cwd(command, cwd)
    if not any(_names_ledger(word, seg_cwd) for seg, seg_cwd in segments for word in _words(seg)):
        if not any(_names_ledger(word, cwd) for word in _words(command)):
            return False
    command = _drop_git_messages(command)
    if OPAQUE.search(command):
        return True
    if ">" in HARMLESS_REDIRECT.sub("", command):
        return True
    for segment, cwd in _segments_with_cwd(command, cwd):
        head = _command_words(segment)
        if not head:
            continue
        name = head[0]
        writes = WRITE_MODES.get(Path(name).name)
        if writes and writes(head[1:]):
            return True
        if DOCKET_CLI.match(name) or READERS.match(name):
            continue
        if any(_names_ledger(word, cwd) for word in head):
            return True
    return False


def _words(text: str) -> list[str]:
    return re.findall(r"[^\s'\"<>|;&()]+", text)


def _segments_with_cwd(command: str, cwd: str) -> list[tuple[str, str]]:
    """Split a command into segments, each with the directory it runs in.

    Only a plain `cd DIR` segment moves the directory; `cd` with no argument, `-`
    or `~` leaves it, which can only miss a ledger, never invent one.
    """
    out = []
    for segment in SEGMENT_SPLIT.split(command):
        out.append((segment, cwd))
        head = _command_words(segment)
        if len(head) == 2 and head[0] == "cd":
            target = head[1].strip("'\"")
            if target and not target.startswith(("-", "~", "$")):
                cwd = os.path.normpath(os.path.join(cwd or ".", target))
    return out


def _command_words(segment: str) -> list[str]:
    words = segment.strip().split()
    while words and ("=" in words[0] and not words[0].startswith("-")):
        words = words[1:]  # env assignments before the command
    return words


def _drop_git_messages(command: str) -> str:
    """Remove quoted-heredoc commit messages that feed a git command."""

    def feeds_git(match: re.Match[str]) -> bool:
        words = _command_words(SEGMENT_SPLIT.split(match.string[: match.start()])[-1])
        return bool(words) and Path(words[0]).name == "git"

    command = CAT_MESSAGE.sub(lambda m: "MESSAGE" if feeds_git(m) else m.group(0), command)
    return HEREDOC_MESSAGE.sub(lambda m: m.group("rest") if feeds_git(m) else m.group(0), command)


def targeted_path(payload: dict) -> str:
    tool = payload.get("tool_name", "")
    args = payload.get("tool_input") or {}
    cwd = payload.get("cwd", "")
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        for key in ("file_path", "notebook_path", "path"):
            value = args.get(key)
            if isinstance(value, str) and is_ledger(value, cwd):
                return value
    elif tool == "Bash":
        command = args.get("command")
        if isinstance(command, str) and bash_targets_ledger(command, cwd):
            return "the ledger named in this command"
    return ""


FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
READ_TOOL = "Read"
SHOWN = 5
HEADLINE = 90
CHOICE = 200


def _project_root(start: Path) -> Path:
    for directory in (start, *start.parents):
        if (directory / ".git").exists():
            return directory
    return start


def _ledger_file(cwd: Path) -> Path:
    # Mirrors docket.env.ledger_path, which cannot be imported without loading
    # the ledger module. It resolves symlinks before finding the root, and the
    # global ledger's slug depends on that root.
    cwd = cwd.resolve()
    root = _project_root(cwd)
    for directory in (cwd, *cwd.parents):
        candidate = directory / ".docket" / "ledger.jsonl"
        if candidate.exists():
            return candidate
        if directory == root:
            break
    slug = str(root).replace("/", "-").replace("\\", "-").strip("-") or "root"
    return global_root() / slug / "ledger.jsonl"


def _ancestors(rel: str) -> list[str]:
    parts = rel.split("/")
    return ["/".join(parts[:n]) for n in range(2, len(parts))]


def _clip(text: str, limit: int = HEADLINE) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _edit_target(payload: dict) -> tuple[str, Path, Path, str] | None:
    """The edited path as given, the cwd, the project root, and the casefolded relative path."""
    args = payload.get("tool_input") or {}
    value = next((args[k] for k in ("file_path", "notebook_path", "path") if args.get(k)), "")
    if not isinstance(value, str):
        return None
    cwd = Path(os.path.normpath(payload.get("cwd") or "."))
    root = _project_root(cwd)
    target = Path(os.path.normpath(cwd / value))
    try:
        rel = target.relative_to(root).as_posix().casefold()
    except ValueError:
        return None
    return value, cwd, root, rel


def _exact(entry: dict, rel: str) -> bool:
    return any(hook_state.normal(s).casefold() == rel for s in entry.get("scope") or [])


def governing_context(payload: dict) -> str:
    target = _edit_target(payload)
    if not target:
        return ""
    value, cwd, root, rel = target
    ledger = _ledger_file(cwd)
    try:
        stamp = hook_state.ledger_stamp(ledger)
    except OSError:
        return ""
    key = hook_state.session_key(payload)
    state = hook_state.shown_file(key) if key else None
    shown, finished = hook_state.read_state(state) if state else (set(), {})
    # A repeat Read of a file whose records were all shown, with the ledger
    # unchanged since, stops here and never reads or imports anything.
    if finished.get(rel) == stamp:
        return ""
    try:
        text = ledger.read_text(encoding="utf-8").casefold()
    except OSError:
        return ""
    # A record can only cover this file if the ledger names the file or one of
    # its directories somewhere, and a correction that changes a scope names it
    # too. Most calls stop here and never pay for the docket import.
    if not any(needle in text for needle in (rel, *_ancestors(rel))):
        if state:
            try:
                hook_state.mark_file_done(state, rel, stamp)
            except (OSError, ValueError):
                pass
        return ""

    from docket import ledger as store

    with contextlib.redirect_stderr(io.StringIO()):
        entries = store.project(store.read(ledger, lock=False), validated=True)
    hits = [
        e
        for e in reversed(entries)
        if not e.get("retired_by") and any(hook_state.covers(s, rel) for s in e.get("scope") or [])
    ]
    # Stable sort: newest first within each group, exact-file scopes first.
    fresh = [e for e in sorted(hits, key=lambda e: not _exact(e, rel)) if e["id"] not in shown]
    printed = fresh[:SHOWN]
    if state:
        # An unwritable state directory costs the dedupe, never the records.
        try:
            created = not state.exists()
            if printed:
                hook_state.mark_shown(state, [e["id"] for e in printed], rel)
            if len(fresh) <= SHOWN:
                hook_state.mark_file_done(state, rel, stamp)
            if created:
                hook_state.sweep()
        except (OSError, ValueError):
            pass
    if not printed:
        return ""
    lines = [f"Recorded decisions govern {value}; read one with `docket show ID`:"]
    for e in printed:
        lines.append(f"{e['id']} {e['kind']} {e.get('state', '')}: {_clip(e.get('text', ''))}")
        if e["kind"] == "decision" and e.get("choice"):
            lines.append(f"  choice: {_clip(e['choice'], CHOICE)}")
    if len(fresh) > SHOWN:
        lines.append(f"+{len(fresh) - SHOWN} more: docket context --file {value}")
    return "\n".join(lines)


NUDGE_AT = 3
NUDGED = ":nudged"


def _open_feature(store: Path) -> bool:
    if not store.exists():
        return False
    from docket import feature_project, features

    current = feature_project.project(features.read(store, lock=False))
    return any(f["state"] not in features.TERMINAL_STATES for f in current)


def _append_line(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", errors="replace") as handle:
        handle.write(text + "\n")


def feature_nudge(payload: dict) -> str:
    """The start-a-feature prompt, on the session's third distinct edited file.

    The session-start hint sees only a tree that is already dirty, and fresh
    sessions and worktree agents start clean, so this is the prompt that
    reaches work as it becomes multi-file. Without a session id there is
    nothing to count against, so it stays quiet.
    """
    session = hook_state.session_key(payload)
    edit = _edit_target(payload)
    if not session or not edit:
        return ""
    _, cwd, root, rel = edit
    if rel.startswith(".docket/"):
        return ""
    edits = hook_state.edits_file(session)
    try:
        files = edits.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        files = []
    if NUDGED in files or rel in files:
        return ""
    files.append(rel)
    _append_line(edits, rel)
    if len(files) < NUDGE_AT:
        return ""
    # Marked before the store is read, so the docket import runs at most once
    # per session, whatever the store says.
    _append_line(edits, NUDGED)
    ledger = _ledger_file(cwd)
    if not ledger.exists() or _open_feature(ledger.parent / "features.jsonl"):
        return ""
    command = Path(__file__).resolve().parent.parent / "bin" / "docket"
    return (
        f"This session has edited {len(files)} files ({', '.join(files)}) and no docket "
        "feature is open. Start one before the next edit, so the change set is declared "
        f'and `done` can check it: `{command} feature start SLUG --text "what this work '
        "changes\" --path 'DIR/**'`. Load the docket-feature skill for path rules and "
        "closing with done."
    )


LEDGER_GUIDANCE = (
    "Do not edit the ledger file. Record a new claim, decision or question with "
    "`docket record` (or `docket claim`, `docket decision`, `docket question`); "
    "fix a recorded field with `docket correct`; replace a record by recording its "
    "successor with `--supersedes ID`; repair with `docket check` and `docket "
    "rebase`; convert an old ledger with `docket migrate`."
)


def main() -> int:
    if os.environ.get("DOCKET_HOOKS") == "off":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0

    try:
        target = targeted_path(payload)
    except Exception:
        return 0
    if target:
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                f"This writes {target} directly. A ledger is append-only and is "
                "validated on every read, so an edit made around the CLI can "
                "break it. Record with `docket claim`, `docket decision` or "
                "`docket question`; fix a recorded field with `docket correct`; "
                "repair with `docket check` and `docket "
                "rebase`; convert an old ledger with `docket migrate`. Approve "
                "only if you mean to edit the file itself."
            ),
            "additionalContext": LEDGER_GUIDANCE,
        }
    elif payload.get("tool_name") in (*FILE_TOOLS, READ_TOOL):
        # Fails open: a docket error must never cost an edit or a read. A Read
        # never counts toward the feature nudge's edited files.
        builders = (
            (governing_context,)
            if payload["tool_name"] == READ_TOOL
            else (governing_context, feature_nudge)
        )
        parts = []
        for build in builders:
            try:
                parts.append(build(payload))
            except Exception:
                pass
        context = "\n\n".join(filter(None, parts))
        if not context:
            return 0
        output = {"hookEventName": "PreToolUse", "additionalContext": context}
    else:
        return 0

    json.dump({"hookSpecificOutput": output}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
