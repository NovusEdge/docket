"""State the PreToolUse hook and `docket context --from-hook` share.

Standard library only: the hook imports this on every Read and edit, before
its prefilter decides whether loading the ledger code is worth it.

One file per session under $XDG_STATE_HOME/docket/hook-shown, and one per
subagent (`<session>.<agent_id>`), because hook payloads carry agent_id only
inside a subagent and a subagent must not use up its parent's showings. Lines
are `ID<TAB>path` for each record shown and `@<TAB>path<TAB>SIZE:MTIME_NS`
once every record covering path has been shown at that ledger state.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Mapping
from pathlib import Path

SESSION_VARS = ("CLAUDE_SESSION_ID", "CLAUDE_CODE_BRIDGE_SESSION_ID", "SESSION_ID")
TTL = 7 * 24 * 3600
WILDCARDS = "*?[]"
FILE_DONE = "@"


def _safe(value: str) -> str:
    return re.sub(r"[^\w.-]", "_", value)


def session_key(payload: dict, environ: Mapping[str, str] = os.environ) -> str:
    """The state file's name, or "" when no session id is known."""
    candidates = (payload.get("session_id"), *(environ.get(var) for var in SESSION_VARS))
    session = next((v for v in candidates if isinstance(v, str) and v), "")
    if not session:
        return ""
    agent = payload.get("agent_id")
    if isinstance(agent, str) and agent:
        return f"{_safe(session)}.{_safe(agent)}"
    return _safe(session)


def _state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "docket" / "hook-shown"


def shown_file(key: str) -> Path:
    return _state_dir() / key


def edits_file(key: str) -> Path:
    return _state_dir() / f"{key}.edits"


def read_state(path: Path) -> tuple[set[str], dict[str, str]]:
    """The ids already shown, and each finished file's ledger stamp."""
    ids: set[str] = set()
    files: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return ids, files
    for line in lines:
        parts = line.split("\t")
        if parts[0] == FILE_DONE and len(parts) == 3:
            files[parts[1]] = parts[2]
        elif len(parts) == 2:
            ids.add(parts[0])
    return ids, files


def _append(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", errors="replace") as handle:
        handle.write("".join(line + "\n" for line in lines))


def mark_shown(path: Path, ids: list[str], rel: str) -> None:
    _append(path, [f"{ident}\t{rel}" for ident in ids])


def mark_file_done(path: Path, rel: str, stamp: str) -> None:
    _append(path, [f"{FILE_DONE}\t{rel}\t{stamp}"])


def ledger_stamp(ledger: Path) -> str:
    stat = ledger.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}"


def reset(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def sweep(now: float | None = None) -> None:
    """Delete state older than a week, here and in the hook-seen/ older dockets wrote."""
    cutoff = (time.time() if now is None else now) - TTL
    for directory in (_state_dir(), _state_dir().parent / "hook-seen"):
        try:
            children = list(directory.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if child.stat().st_mtime < cutoff:
                    child.unlink()
            except OSError:
                pass


def normal(scope: str) -> str:
    scope = scope.strip().replace("\\", "/")
    while scope.startswith("./"):
        scope = scope[2:]
    return scope


def _deep_directory(scope: str) -> str | None:
    """The base of a directory scope at least two levels deep.

    `docs/**` or `hooks/` governs a whole top-level tree, so it would attach to
    nearly every file there and drown the records that name the file.
    """
    if scope.endswith("/**"):
        base = scope[:-3]
    elif scope.endswith("/"):
        base = scope.rstrip("/")
    else:
        return None
    if "/" not in base or any(mark in base for mark in WILDCARDS):
        return None
    return base


def covers(scope: str, rel: str) -> bool:
    """Whether a scope entry governs `rel`, a casefolded path relative to the root."""
    scope = normal(scope).casefold()
    if scope == rel:
        return True
    base = _deep_directory(scope)
    return base is not None and rel.startswith(base + "/")


def deliverable(scope: str, root: Path) -> bool:
    """Whether a Read of some file under root can deliver a record with this scope entry.

    The tree decides: a topic word or a moved file looks like a file scope and
    matches no Read.
    """
    scope = normal(scope)
    base = _deep_directory(scope)
    if base is not None:
        return (root / base).is_dir()
    return bool(scope) and not any(mark in scope for mark in WILDCARDS) and (root / scope).is_file()
