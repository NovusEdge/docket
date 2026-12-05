"""Agent-surface measurements over Claude Code transcripts.

Usage: python3 experiments/agent-surface/measure.py [PROJECTS_DIR]
PROJECTS_DIR defaults to ~/.claude/projects. Prints one line per measure.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

CALL = re.compile(r"(?:^|[\s;&|(/])docket\s+([a-z][\w-]*)")
SHOW = re.compile(r"docket show ([cdq]\d+)")
INJECTED = re.compile(r"^([cdq]\d+) (?:claim|decision|question) ", re.M)
MARK = "Recorded decisions govern"
WINDOW = 10


def tool_events(path: Path):
    """(kind, tool_use_id, payload) per Bash use and tool result, in transcript order."""
    for line in path.read_text(errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        # Hook output is stored as a top-level attachment with no message. The
        # same text also appears as hook_success stdout and inside request
        # blobs; only this one entry is a single firing.
        attachment = entry.get("attachment")
        if isinstance(attachment, dict) and attachment.get("type") == "hook_additional_context":
            text = "\n".join(str(part) for part in attachment.get("content") or [])
            if MARK in text:
                yield "inject", None, text
            continue
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                yield "use", block.get("id"), str((block.get("input") or {}).get("command", ""))
            elif block.get("type") == "tool_result":
                body = block.get("content")
                text = body if isinstance(body, str) else json.dumps(body)
                yield "result", block.get("tool_use_id"), text


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".claude" / "projects"
    calls: Counter[str] = Counter()
    helps = field_failures = batches = 0
    decisions = Counter()
    refusals = Counter()
    injections = followed = 0
    for path in root.rglob("*.jsonl"):
        pending: list[list] = []
        docket_calls: set[str] = set()
        for kind, use_id, text in tool_events(path):
            if kind == "inject":
                block = text[text.find(MARK) :]
                ids = set(INJECTED.findall(block))
                if ids:
                    injections += 1
                    pending.append([ids, WINDOW])
                continue
            if kind == "result":
                # Only the output of a Bash call that ran docket counts; a grep,
                # test run or file read that prints the same message is not an
                # agent's failure.
                if use_id in docket_calls:
                    field_failures += "unknown field(s)" in text
                    refusals["scope"] += "--scope . when it governs" in text
                    refusals["cost"] += "--cost none when reversing" in text
                    refusals["headline"] += "needs at least 4 words" in text
                continue
            subs = CALL.findall(text)
            if subs and "grep" not in text and "unittest" not in text:
                docket_calls.add(use_id)
            calls.update(subs)
            helps += text.count("--help") if subs else 0
            batches += "record" in subs
            if "decision" in subs:
                cost = re.search(r"--cost[ =](\"[^\"]*\"|'[^']*'|\S+)", text)
                value = cost.group(1).strip("'\"").casefold() if cost else ""
                decisions["none" if value == "none" else "stated" if value else "missing"] += 1
            shown = set(SHOW.findall(text))
            for item in pending:
                if item[1] > 0 and item[0] & shown:
                    followed += 1
                    item[1] = 0
                item[1] -= 1
    total = sum(calls.values())
    print(f"docket invocations: {total}; --help: {helps}")
    print(f"record batches: {batches}; field-name failures: {field_failures}")
    print(f"decision commands: {dict(decisions)}")
    share = decisions["none"] / max(1, decisions["none"] + decisions["stated"])
    print(f"--cost none share of stated costs: {share:.0%}")
    print(f"new refusals: {dict(refusals)}")
    print(
        f"read-hook injections: {injections}; followed by docket show within {WINDOW}: {followed}"
    )


if __name__ == "__main__":
    main()
