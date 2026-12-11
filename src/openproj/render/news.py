"""What a commit moved, per record, as the pages draw it.

The question is asked of `_row`, the one row the table, the graph and the
timeline are drawn from, and not of the stored frontmatter: a tick in a task
changes its pitch's rollup and perhaps its dates, and neither is a change to the
pitch's file. A copy of the derivation rules written for this would drift from
the ones on screen.
"""

from __future__ import annotations

from ..index import Index
from .rows import _row


def news_between(before: Index, after: Index) -> dict:
    """Per record id, the sorted row keys whose values differ, plus `body` and
    `depends_on`.

    `body` is compared on every record, plan or not: an issue or a note has no
    row, so its fields reach its page through `changed` and only its body is
    named here. `depends_on` is named for the same reason from the other side:
    the row has no list of dependencies, only `blocked_by`, a count of the
    unfinished ones, so a dependency on a finished record moved no key at all,
    and with a body edit beside it the record read as news about its body alone.
    The graph draws that edge. A record entering or leaving the plan (a kind switched on or off)
    counts as coming or going, because a page that drew it cannot patch a row it
    never had.
    """
    moved: dict[str, list[str]] = {}
    for record_id in before.plan.keys() & after.plan.keys():
        was, now = _row(before, record_id), _row(after, record_id)
        keys = {k for k in was.keys() | now.keys() if was.get(k) != now.get(k)}
        if keys:
            moved[record_id] = sorted(keys)
    for record_id in before.records.keys() & after.records.keys():
        if before.records[record_id].body != after.records[record_id].body:
            moved[record_id] = sorted({*moved.get(record_id, []), "body"})
        # As a set: an edge is one edge whichever order the file lists it in.
        if set(before.blocked_by.get(record_id, [])) != set(after.blocked_by.get(record_id, [])):
            moved[record_id] = sorted({*moved.get(record_id, []), "depends_on"})
    appeared = (after.records.keys() - before.records.keys()) | (
        after.plan.keys() - before.plan.keys()
    )
    vanished = (before.records.keys() - after.records.keys()) | (
        before.plan.keys() - after.plan.keys()
    )
    return {
        "moved": dict(sorted(moved.items())),
        "came": sorted(appeared),
        "went": sorted(vanished),
    }
