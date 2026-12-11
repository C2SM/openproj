"""What a commit moved, per record, as the pages draw it.

The question is asked of `_row`, the one row the table, the graph and the
timeline are drawn from, because a resize in a task moves its pitch's rollup and
perhaps its dates, and neither is a change to the pitch's file. A copy of the
derivation rules written for this would drift from the ones on screen. The
stored fields are named as well, so a field no row carries (`slide`) is never
a change nobody hears about.
"""

from __future__ import annotations

from ..index import Index
from ..model import Record
from .rows import _row


def news_between(before: Index, after: Index) -> dict:
    """Per record id, the sorted row keys whose values differ, plus `body`,
    `depends_on` and every stored frontmatter field whose value differs.

    `body` is compared on every record, plan or not: an issue or a note has no
    row, so its fields reach its page through `changed` and only its body is
    named here. `depends_on` is named for the same reason from the other side:
    the row has no list of dependencies, only `blocked_by`, a count of the
    unfinished ones, so a dependency on a finished record moved no key at all,
    and with a body edit beside it the record read as news about its body alone.
    The graph draws that edge.

    The stored fields are named as well, because a page draws more of a file than
    the row carries: the deck draws `slide`, which is no column, and a deck asked
    only about row keys was blind to the one edit made in front of it. Named by
    the field's own name, so `status` from the file and `status` from the row are
    one key. A record entering or leaving the plan (a kind switched on or off)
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
        stored = _stored_keys(before.records[record_id], after.records[record_id])
        if stored:
            moved[record_id] = sorted({*moved.get(record_id, []), *stored})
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


def _stored_keys(was: Record, now: Record) -> set[str]:
    """The frontmatter fields whose stored values differ, and `body`.

    `depends_on` is left to the edges (`blocked_by`, above), which ignore the
    order a file lists them in and an edge to a record that does not exist,
    neither of which any page draws.
    """
    then = was.model_dump(exclude={"depends_on"})
    here = now.model_dump(exclude={"depends_on"})
    return {key for key in then.keys() | here.keys() if then.get(key) != here.get(key)}


def changed_between(before: Index, after: Index) -> list[str]:
    """The ids whose files differ, as a frame's `changed` names them: every record
    whose file differs, every record that came or went, and `cycle-N` for every
    cycle whose setup differs.

    What `/api/news` answers a tab that missed frames, so a page judging the
    catch-up reads the same `changed` it would have read off each frame. The
    cycles are here because a cycle's setup is a file a page draws (the cycle
    page's roster, the deck's goal) and no record: without them a cycle saved
    while a tab was away was news to nobody.
    """
    records = {
        one
        for one in before.records.keys() | after.records.keys()
        if before.records.get(one) != after.records.get(one)
    } | (before.plan.keys() ^ after.plan.keys())
    cycles = {
        f"cycle-{number}"
        for number in before.plans.keys() | after.plans.keys()
        if before.plans.get(number) != after.plans.get(number)
    }
    return sorted(records | cycles)
