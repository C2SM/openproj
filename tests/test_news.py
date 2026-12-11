"""What a commit moved, per record, as the pages draw it (`render/news.py`)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openproj.index import Index, build_index
from openproj.model import load_repo
from openproj.render import news_between

LEAF = "task-0f1002"
PARENT = "pitch-0f0001"
ISSUE = "issue-778899"


def _seed():
    records, config, _ = load_repo(Path("seed"))
    return records, config


def _index(records, config) -> Index:
    return build_index(records, config, date(2026, 8, 17))


def _edited(records, record_id: str, **update):
    return [r.model_copy(update=update) if r.id == record_id else r for r in records]


def test_an_edit_to_one_record_moves_nothing_on_an_unrelated_one():
    # An unrelated pitch's task: a priority change on a sibling of LEAF would
    # reorder the scheduler's queue and move the siblings' dates, correctly.
    task = "task-0e1002"
    records, config = _seed()
    old = next(r for r in records if r.id == task)
    other = "low" if old.priority != "low" else "high"
    news = news_between(
        _index(records, config), _index(_edited(records, task, priority=other), config)
    )
    assert news["moved"] == {task: ["priority"]}
    assert news["came"] == news["went"] == []


def test_a_ticked_box_moves_the_body_here_and_not_the_parent():
    records, config = _seed()
    old = next(r for r in records if r.id == LEAF)
    assert "- [ ] the delta report" in old.body
    body = old.body.replace("- [ ] the delta report", "- [x] the delta report", 1)
    news = news_between(_index(records, config), _index(_edited(records, LEAF, body=body), config))
    assert news["moved"] == {LEAF: ["body", "progress", "progress_text"]}


def test_a_new_size_moves_the_rollup_above_and_names_no_body_there():
    records, config = _seed()
    old = next(r for r in records if r.id == LEAF)
    news = news_between(
        _index(records, config),
        _index(_edited(records, LEAF, person_weeks=old.person_weeks + 1), config),
    )
    assert "rollup" in news["moved"][PARENT]
    assert "body" not in news["moved"][PARENT]


def test_a_new_record_came_and_a_deleted_one_went():
    records, config = _seed()
    fewer = [r for r in records if r.id != ISSUE]
    more = [
        *records,
        next(r for r in records if r.id == ISSUE).model_copy(update={"id": "issue-zzzzzz"}),
    ]
    base = _index(records, config)
    assert news_between(base, _index(fewer, config))["went"] == [ISSUE]
    assert news_between(base, _index(more, config))["came"] == ["issue-zzzzzz"]
    assert news_between(_index(fewer, config), base)["came"] == [ISSUE]


def test_an_issue_body_is_named_although_it_has_no_row():
    records, config = _seed()
    news = news_between(
        _index(records, config),
        _index(_edited(records, ISSUE, body="Something else entirely.\n"), config),
    )
    assert news["moved"] == {ISSUE: ["body"]}


def test_the_same_index_twice_is_no_news():
    records, config = _seed()
    i = _index(records, config)
    assert news_between(i, i) == {"moved": {}, "came": [], "went": []}


def test_a_dependency_on_a_finished_record_moves_depends_on():
    """`blocked_by` on a row counts unfinished blockers, so a dependency on a done
    record moves no row key at all, and a body edit in the same commit made the
    record look like news about its body alone. The graph draws the edge."""
    records, config = _seed()
    before = _index(records, config)
    done = next(r.id for r in records if r.id in before.plan and r.status == "done")
    old = next(r for r in records if r.id == LEAF)
    after = _index(
        _edited(records, LEAF, depends_on=[*old.depends_on, done], body=old.body + "\nMore.\n"),
        config,
    )
    assert news_between(before, after)["moved"] == {LEAF: ["body", "depends_on"]}


def test_the_same_dependencies_in_another_order_are_no_news():
    records, config = _seed()
    before = _index(records, config)
    others = [r.id for r in records if r.id in before.plan and r.id != LEAF][:2]
    first = _index(_edited(records, LEAF, depends_on=others), config)
    second = _index(_edited(records, LEAF, depends_on=others[::-1]), config)
    assert news_between(first, second)["moved"] == {}


def test_a_slide_edit_is_named_although_no_row_draws_it():
    """The deck draws `slide`, and the row has no such key: a deck asked about
    row keys alone heard a slide edit as nothing, while it was being presented."""
    from openproj.model import Slide

    records, config = _seed()
    news = news_between(
        _index(records, config),
        _index(_edited(records, LEAF, slide=Slide(body="What we showed.\n")), config),
    )
    assert news["moved"] == {LEAF: ["slide"]}


def test_a_cycle_saved_is_in_what_changed():
    """A tab that missed the frame for `PUT /api/cycle` is told through `/api/news`,
    and the cycle and the deck pages go by `cycle-N` in `changed`."""
    from openproj.render import changed_between

    records, config = _seed()
    number = sorted(config.plans)[0]
    goal = config.plans[number].model_copy(update={"goal": "Something else entirely."})
    other = config.model_copy(update={"plans": {**config.plans, number: goal}})
    assert changed_between(_index(records, config), _index(records, other)) == [
        f"cycle-{number}"
    ]
    assert changed_between(_index(records, config), _index(records, config)) == []
