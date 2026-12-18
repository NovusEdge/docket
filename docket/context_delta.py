"""What changed since a baseline record.

A delta answers a resumed session, so it has no budget tiers and no selection:
every changed record appears, in full text or as one index line.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from docket import support
from docket.config import DEFAULTS as _SETTINGS_DEFAULTS
from docket.context_model import _clip_metadata, _id, _revision, positions
from docket.context_render import _index_line, _render_record
from docket.context_select import _available


def build_delta(
    entries: Iterable[Mapping[str, Any]],
    *,
    since: str,
    baseline: Iterable[Mapping[str, Any]],
    raw: Iterable[Mapping[str, Any]] | None = None,
    max_chars: int | None = None,
    ledger: str = "",
    settings: Mapping[str, Any] | None = None,
) -> str | None:
    """What changed after a baseline record, or None when it is unknown.

    A record ID fixes a point in history because the ledger is append-only, so
    the record's position in the file is its position in time. The revision
    digest cannot serve here: it hashes the whole history, so recovery of a
    baseline would mean a hash of every prefix of the file until one matched.

    ``baseline`` is the projection as it stood at ``since``. Availability now is
    not enough to report a change: a claim recorded as disputed long before the
    baseline is unavailable and always was.
    """

    history = list(entries)
    baseline = list(baseline)
    by_id = {_id(item): item for item in history}
    lines = list(raw) if raw is not None else history
    at = positions(lines)
    since, _, expected = since.partition("@")
    if since not in at:
        return None
    cutoff = at[since]
    # The token was minted when since was the last line, so the baseline, the
    # projection of lines up to since, is exactly the history it hashed.
    if expected and _revision(baseline) != expected:
        # A rebase renumbers the tail, so this ID now covers different history.
        return None
    was_available = {
        _id(item)
        for item in baseline
        if _available(item) and not support.surfaced(item, "unsupported")
    }
    cfg = settings if settings is not None else _SETTINGS_DEFAULTS
    limit = max_chars if max_chars is not None else cfg["budget"]["target"]
    corrected_ids = {
        str(line["corrects"])
        for line in lines
        if line.get("kind") == "correction"
        and at[_id(line)] > cutoff
        and at.get(str(line["corrects"]), cutoff + 1) <= cutoff
    }
    added = [item for item in history if at[_id(item)] > cutoff]
    corrected = [item for item in history if _id(item) in corrected_ids]
    changed = [
        item
        for item in history
        if at[_id(item)] <= cutoff
        and _id(item) in was_available
        and (not _available(item) or support.surfaced(item, "unsupported"))
        and _id(item) not in corrected_ids
    ]
    changed_ids = {_id(item) for item in changed}
    was_flagged = {_id(item) for item in baseline if support.surfaced(item, "flagged")}
    newly_flagged = [
        item
        for item in history
        if at[_id(item)] <= cutoff
        and support.surfaced(item, "flagged")
        and _id(item) not in was_flagged
        and _id(item) not in corrected_ids
        and _id(item) not in changed_ids
    ]
    was_conflicted = {_id(item) for item in baseline if item.get("conflict")}
    was_open = {_id(item) for item in baseline if item.get("state") == "open"}
    reported = changed_ids | {_id(item) for item in newly_flagged} | corrected_ids
    newly_conflicted = [
        item
        for item in history
        if at[_id(item)] <= cutoff
        and item.get("conflict")
        and _id(item) not in was_conflicted
        and _id(item) not in reported
    ]
    retired_open = [
        item
        for item in history
        if at[_id(item)] <= cutoff
        and item.get("kind") == "question"
        and item.get("retired_by")
        and item.get("retired_reason")
        and _id(item) in was_open
        and _id(item) not in reported
    ]
    latest = _id(lines[-1]) if lines else ""
    revision = _revision(history)
    head = (
        "\n".join(
            [
                f"# docket: {_clip_metadata(ledger or 'ledger', 180)} | revision: {revision}"
                f" | latest: {latest}@{revision} | since: {since}",
                f"# changed: {len(added)} added, {len(corrected)} corrected, "
                f"{len(changed)} no longer available, {len(newly_flagged)} newly owe review, "
                f"{len(newly_conflicted)} newly conflicted, {len(retired_open)} retired.",
            ]
        )
        + "\n\n"
    )
    blocks: list[str] = []
    for item in added + corrected + changed + newly_flagged + newly_conflicted + retired_open:
        block = _render_record(item, "changed", "", by_id)
        if len(head) + len("\n\n".join(blocks + [block])) > limit:
            block = _index_line(item, cfg["index"]["detail_min"])
        blocks.append(block)
    return head + "\n\n".join(blocks) + "\n"


__all__ = ["build_delta"]
