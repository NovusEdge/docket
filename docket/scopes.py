"""Splitting comma-joined scope entries.

Agents wrote `--scope a,b` expecting two entries, and ledgers hold such
strings. A comma inside a bracket class such as `[a,b]` belongs to the pattern.
"""

from __future__ import annotations

import re

_COMMA_OUTSIDE_BRACKETS = re.compile(r",(?![^\[]*\])")


def split_scope(entries: list[str]) -> list[str]:
    return [
        part.strip()
        for entry in entries
        for part in _COMMA_OUTSIDE_BRACKETS.split(entry)
        if part.strip()
    ]
