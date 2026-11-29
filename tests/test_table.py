"""The table as a writing surface: the contract, written before it is one.

Phase 1's table could be read, sorted and filtered, and that was all. Every field
that actually changes during a week — a status, an owner, a reviewer, a priority —
had to be changed one record at a time on a detail page, and there was no way to
bring a new record into existence from the UI at all. A plan that costs a page
load per field is a plan that goes stale between meetings, and a plan you cannot
add to from the view you live in is a plan that gets kept somewhere else instead.

Five decisions shape almost every assertion below.

* **Derived columns have no control at all — structurally, not by being
  disabled.** `start`, `end`, `size` and the blocker count are the scheduler's
  output. A disabled input is one attribute away from being editable and the next
  contributor will not know why it was disabled; a control that does not exist
  cannot be wired up by accident. This is the same rule the detail page follows
  (`test_editor.test_no_derived_value_has_an_input_at_all`), and the two surfaces
  agreeing is the point: a person who learns the model from one page must not be
  taught something else by the other.
* **One edit is one PATCH is one commit, carrying only that field.** Field-level
  merge in `store.py` only works if the client sends field-level changes. A cell
  that posts the whole row turns every concurrent edit into a conflict, and a cell
  that posts a body turns a priority change into a rewrite of somebody's shaping
  document.
* **The server mints the id and the path; the client names neither.** An id chosen
  by a browser is a path chosen by a browser the moment it becomes `tasks/<id>.md`,
  and the writable surface stops being a closed set.
* **The client check is a courtesy; the server's answer is the truth.** The create
  form refuses to post a `todo` task with no owner because a four-request
  conversation to create one task teaches people to pick the status with the
  fewest rules. But the rules live in `model.validate_all`, the form's copy is a
  simplification of them, and the two will disagree eventually — so the page must
  render what the server said rather than swallowing it.
* **A save is compared against the commit the page was rendered at.** Re-reading
  HEAD at save time and posting *that* turns a real conflict into a silent
  overwrite of whoever committed in between, which is precisely the thing scoped
  compare-and-swap exists to catch.

What is assertable here is narrower than what a browser would check, and
deliberately so: the rows are drawn by the page's own JavaScript, so the markup
this file sees carries an empty `<tbody>`. Three things are still assertable
server-side, and they happen to be the three that decide whether work gets lost —
the markup the page is delivered as (the create form is all of it), the data the
script is built from, and the API behaviour the script depends on. Where an
assertion stands in for something only a browser can decide, its docstring says so
rather than dressing a string search up as coverage.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pygit2
import pytest
from browser import chrome, measured_in, measured_on_a_phone, pressed_in, screenshot
from fastapi.testclient import TestClient
from pages import elements, tags
from test_store import commit_directly
from test_web import (
    ANN,
    OTHER,
    OTHER_TITLE,
    PATH,
    PITCH,
    PITCH_TITLE,
    PROJECT,
    PROJECT_TITLE,
    SECRET,
    SEED,
    TASK,
    TASK_TITLE,
    commit_at,
    create,
    file_at,
    git_head,
    head,
    index_of,
    save,
)

from openproj.auth import sign_session
from openproj.index import Index, build_index
from openproj.model import (
    KIND_NAMES,
    PARENT_KINDS,
    RUNG,
    Config,
    Pitch,
    Project,
    Task,
    load_repo,
    unread_fields,
)
from openproj.render import (
    _TABLE_COLUMNS,
    EDITABLE,
    HUMAN,
    LABELS,
    PRIORITIES,
    ROUTES,
    STATUS_GLYPH,
    STATUSES,
    _new_row_fields,
    render_static,
    render_table,
)
from openproj.render.env import PHONE
from openproj.render.rows import _row
from openproj.render.tokens import _SIZE_FIELD_NAME, NO_PR_ASKED, NO_PR_NO, NO_PR_YES
from openproj.web import SESSION_COOKIE, create_app

# The columns the table draws that nobody may type into. Kept as an expectation
# rather than computed silently, so that adding a derived column and forgetting to
# make it read-only fails here instead of in the corpus.
# Columns with no written field under them at all: what they show is counted
# from somewhere else and there is nothing to type into.
DERIVED = {"blocked_by", "progress"}
# And the three that show one value and edit the field beneath it — `size`
# writes `person_weeks`, `start` writes `start_date`, `end` writes `end_date`.
# They are not editable under their own names, which is why they still have to be
# named here. `end` joined them when a done record's End cell stopped being a
# forecast and started being the date its own file records.
SHOWS_DERIVED = {"size", "start", "end"}


@pytest.fixture
def repo_path(tmp_path: Path) -> Path:
    """A bare plan repository, seeded the way every other suite seeds one.

    In production this is a different repository from the source tree; the server
    only ever knows a path to it.
    """
    path = tmp_path / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")
    return path


@pytest.fixture
def client(repo_path: Path):
    with TestClient(create_app(repo_path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        yield client


@pytest.fixture
def page(client: TestClient) -> str:
    return client.get("/table").text


@pytest.fixture
def demo_page(demo_root: Path) -> str:
    """The shipped demo, rendered: a whole plan, with more than one name in a list
    on almost every row.

    The corpus above is four records and answers everything about markup, but a
    control that expands a whole column has almost nothing to say on a plan where
    a single cell hides anything — and the height this deliberately costs is a
    fact about a plan of that size. It is also the corpus `MEASURED` was read
    from, so the widths these tests squeeze the header to are the widths the fit
    works with.

    Nothing here assumes what is in it: the counts and the words are read back off
    the cells, and the one test that needs the row count takes `demo_plan_size`
    rather than writing the number down. It said "seventeen" for as long as the
    demo had seventeen rows in it, which was until somebody grew the demo.
    `seed/` is free to be rewritten, unlike the frozen corpus the scheduler's
    goldens are derived from.
    """
    from openproj.render import render_table

    records, config, _ = load_repo(demo_root)
    return render_table(build_index(records, config, date(2026, 8, 17)))


@pytest.fixture
def demo_plan_size(demo_root: Path) -> int:
    """How many rows the demo's table draws — read off the plan, never typed.

    The table body draws one row per record in `index.plan`, which is every rung
    the plan schedules and not `index.records` (issues and notes are off the
    plan and get their own pages).
    """
    records, config, _ = load_repo(demo_root)
    return len(build_index(records, config, date(2026, 8, 17)).plan)


# --------------------------------------------------------------------------- #
# Reading the page
# --------------------------------------------------------------------------- #


def script(html: str) -> str:
    """Every line of JavaScript on the page, with the JSON data blocks left out.

    The separation matters for the greps below: a field name that appears only in
    the payload is data the script may or may not act on, while a field name in
    the script is a decision somebody wrote down.
    """
    return "\n".join(
        block
        for attributes, block in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S)
        if "application/json" not in attributes
    )


def payload(html: str) -> dict:
    return json.loads(re.search(r'<script id="payload"[^>]*>(.*?)</script>', html, re.S).group(1))


def columns(html: str) -> list[str]:
    """The field each column stands for, in order.

    A label is written for a reader — `blockers`, `PRs`, `appetite` — and is not
    the field name. Where the two differ the column says which field it stands
    for, so this doubles as an assertion that every column declares itself.

    A sortable header now holds a `<button>`, and the two columns that are not
    sortable hold bare text, so the label cannot be matched as "everything up to
    the next tag" any more. Tags inside are stripped rather than forbidden: the
    contents of a header are a design decision and what a column *is* is not.

    `\\s` after the name, or `<thead>` is a `<th>` whose attributes are `ead` —
    it matched, swallowed the first real header, and the count came out right
    anyway because stripping the tags out of what it swallowed left that header's
    own label behind.
    """
    found = []
    for tag, inner in re.findall(r"<th(\s[^>]*)?>(.*?)</th>", html, re.S):
        declared = re.search(r'data-(?:col|sort|field)="([^"]+)"', tag or "")
        found.append(declared.group(1) if declared else re.sub(r"<[^>]*>", "", inner).strip())
    return found


def controls(html: str) -> set[str]:
    """Every named form control in this fragment."""
    return set(re.findall(r'<(?:input|textarea|select)[^>]*\bname="([^"]+)"', html))


def control(html: str, name: str) -> str:
    """The one tag that owns a field, so its attributes can be read."""
    match = re.search(rf'<(?:input|textarea|select)[^>]*\bname="{name}"[^>]*>', html)
    assert match, f"no control named {name!r}"
    return match.group(0)


@pytest.fixture
def new_page(client: TestClient) -> str:
    """The create page. It used to be a form at the bottom of the table, which made
    creating a record a different-shaped act from editing one; it is now the same
    layout as a detail page in edit mode."""
    return client.get("/new?kind=pitch").text


def create_form(html: str) -> str:
    match = re.search(r'<form[^>]*id="create".*?</form>', html, re.S)
    assert match, "the table must carry a form for creating a record"
    return match.group(0)


def options(select_html: str) -> set[str]:
    """What a select would actually post, ignoring an empty placeholder."""
    chosen = set()
    for tag, label in re.findall(r"<option([^>]*)>([^<]*)</option>", select_html):
        value = re.search(r'value="([^"]*)"', tag)
        chosen.add((value.group(1) if value else label).strip())
    return chosen - {""}


# --------------------------------------------------------------------------- #
# 1. Which controls exist, and which must not
# --------------------------------------------------------------------------- #


def test_the_table_declares_which_columns_a_person_owns(page: str):
    """The editable set is `render.EDITABLE`, not a second list typed here.

    Two lists of "what a person may change" drift the first time a field is added,
    and the drift is silent in the direction that matters: a field editable on the
    detail page and inert in the table looks like a bug in the browser rather than
    a missing entry in a dictionary.
    """
    declared = payload(page)["editable"]

    assert set(declared) <= set(EDITABLE), "the table cannot invent fields to edit"
    for field in set(EDITABLE) & set(columns(page)):
        assert declared.get(field) == EDITABLE[field], field


def test_no_derived_column_can_be_edited_at_all(page: str):
    """Structurally absent, exactly as on the detail page.

    A blocker count typed by hand is a lie the graph contradicts: it is counted
    from `depends_on` on the records that name this one, so there is no field
    under it to write. That is the whole difference between these two columns and
    the three below, each of which shows one value and edits a real field.
    """
    assert set(columns(page)) - set(EDITABLE) - {"id"} <= DERIVED | SHOWS_DERIVED, (
        "a new column is neither editable nor known-derived"
    )
    declared = payload(page)["editable"]
    for field in DERIVED | SHOWS_DERIVED:
        assert field not in declared, f"{field} is a column name and never a field"
        assert field not in controls(page), field


def test_the_three_columns_that_show_one_thing_and_edit_another_say_which(page: str):
    """jcanton, 2026-08-27: "the appetite is not an editable field in the /table
    (dunno why) make it editable in /table please. start date as well".

    The reason they were not is that no one of them IS its field. `size` shows the
    pitch's appetite, or the task's effort, or what its tasks occupy; `start`
    shows the day the scheduler landed on after the dependencies and the people;
    `end` shows the day it lands on after those, or — on a done record — the day
    the file says the work stopped. A control that wrote back what it was showing
    would let somebody commit an assumption they never made.

    So the cell shows its own reading and the editor opens on the written field —
    `_COLUMN_FIELD` is the whole of the mechanism, and it is shipped to the
    browser rather than spelled twice.
    """
    from openproj.render.table import _COLUMN_FIELD

    body = script(page)
    shipped = json.loads(re.search(r"const COLUMN_FIELD = (\{.*?\});", body).group(1))
    assert (
        shipped
        == _COLUMN_FIELD
        == {
            "size": "person_weeks",
            "start": "start_date",
            "end": "end_date",
        }
    )
    # Asked of the FIELD and not the column, which is what makes a product's size
    # cell refuse without a rule of its own: `unread_fields` already says a rung
    # that is not sized does not read `person_weeks`.
    assert "const field = fieldOf(key);" in body
    assert "reads(row, field)" in body
    assert 'data-field="${esc(field)}"' in body
    # And the sentence that stops the empty box reading as a bug. A date column
    # carries two of them — one for the day its own file states and one for the
    # day the scheduler worked out — because that cell shows either, and a single
    # sentence naming a forecast sat over dates nobody forecast.
    shows = json.loads(re.search(r"const SHOWS = (\{.*?\});", body, re.S).group(1))
    assert set(shows) == set(_COLUMN_FIELD)
    for column, said in shows.items():
        readings = [said] if isinstance(said, str) else [said[k] for k in ("stated", "derived")]
        assert all(sentence.strip() for sentence in readings), column


def test_the_id_is_shown_and_is_never_a_control(page: str):
    """The id is authoritative and the filename's slug drifts around it. Editing it
    would orphan the file from every reference to it in one keystroke — and on a
    table, in one keystroke on the wrong row."""
    assert TASK in page
    assert "id" not in payload(page)["editable"]
    assert "id" not in controls(page)


def test_the_status_control_offers_every_status_and_not_only_the_ones_in_use(new_page: str):
    """The facet dropdown lists the statuses present in the corpus, which is right
    for filtering and wrong for editing: nothing in this corpus is `shelved`, and a
    status control built from the facet could therefore never shelve anything.

    Deletion is `status: shelved` (spec §4.5), so that is not a missing option, it
    is the only way to retire a record.
    """
    assert "shelved" in new_page
    for status in STATUSES:
        assert status in new_page, status


def test_the_page_carries_the_commit_it_was_rendered_at(page: str):
    """Compare-and-swap needs the base the person actually saw. A page that saves
    against whatever HEAD has become resolves every real conflict by discarding
    whoever committed while the tab sat open."""
    assert re.search(r'name="base_commit"[^>]*value="[0-9a-f]{40}"', page), (
        "the table must know which commit it is editing"
    )


def test_the_table_offers_a_way_to_create_a_record(page: str, client: TestClient):
    """Records are overwhelmingly born in the UI, so the UI has to be able to bear
    them. Without this the only supported way to add a task is to write a file by
    hand, which is the workflow this tool exists to replace.

    The way in is the `+` row at the foot of the rows, and since 2026-08-25 it is
    the only one on this page: the button above the table went, because two
    controls for one job — one of them a page away — is what a table grows when a
    feature arrives beside the thing it replaces rather than in it. The row is
    built by the page's own script, so what the markup can be asked for is the
    function that builds it; `test_the_table_ends_in_a_row_that_makes_one` drives
    the row itself.
    """
    assert "function adderHtml" in page, "the table has no row that creates a record"
    assert client.get("/new").status_code == 200


def test_the_create_form_writes_only_fields_a_person_owns(new_page: str):
    """`kind` picks the directory and `body` is the shaping document; everything
    else on this form has to be a field `EDITABLE` names. A create that can set a
    field the detail page refuses to show is a back door into the schema."""
    # `hill-*` is a widget's grouping name and not a field: five radios need one
    # shared `name` to be one radio group to the browser, and none of them carries
    # `data-type`, which is what the form actually collects and sends. That is
    # asserted below rather than assumed, because the guard this test exists to be
    # is "nothing reaches the server that is not a field a person owns".
    named = controls(new_page) - {"base_commit"}
    grouping = {name for name in named if name.startswith("hill-")}
    for name in grouping:
        for tag in re.findall(rf'<input[^>]*\bname="{re.escape(name)}"[^>]*>', new_page):
            assert "data-type" not in tag, f"{name} is collected and sent, and is not a field"
    named -= grouping

    assert named - {"body"} <= set(EDITABLE)
    for field in ("title", "status", "owner", "reviewers", "review_waived", "parent"):
        assert field in named, field
    # Every kind's fields are on the page; which of them apply is `data-kinds`,
    # checked by test_a_field_only_one_kind_has_is_absent_from_the_others.
    for field in ("person_weeks",):
        assert field in named, f"{field} is status-gated at creation and must be fillable"


def test_the_create_form_names_neither_the_id_nor_the_path(new_page: str):
    """The server mints both. An id supplied by a browser becomes a path supplied
    by a browser as soon as it is `tasks/<id>.md`, and the writable surface stops
    being closed by construction — which matters more than usual because branch
    protection means a bad write cannot be force-pushed away afterwards."""
    named = controls(new_page)

    assert "id" not in named
    assert "path" not in named
    for field in DERIVED | {"blocks", "overruns_cycle_weeks", "why"}:
        assert field not in named, f"{field} is derived and must not be typed at creation"


def test_the_create_form_offers_the_three_kinds_and_nothing_else(client: TestClient):
    """`kind` is a closed set of three and it is the only thing that chooses a
    directory. It is now the route rather than a control, which closes the set at
    the door: an unknown kind is refused before a page is built, so `../config`
    never reaches a path."""
    for kind in ("project", "pitch", "task"):
        assert client.get(f"/new?kind={kind}").status_code == 200

    assert client.get("/new?kind=../config").status_code == 422
    assert client.get("/new?kind=milestone").status_code == 422


def test_the_kind_picker_offers_every_rung_and_only_rungs(new_page: str):
    """Derived on both sides: `KINDS` draws the options and the route refuses
    the rest, so a rung added to the ladder is creatable the day it lands
    rather than the day somebody remembers this select."""
    pick = re.search(r'<select id="kind">.*?</select>', new_page, re.S)
    assert pick, "the create page must carry the kind picker"
    assert options(pick.group(0)) == set(KIND_NAMES)


def test_the_create_page_is_the_record_page_in_a_mode(client: TestClient):
    """One template, one script, two verbs. The create form was forked markup
    once (`_NEW`), and a fork is what the issue and note pages proved a fork
    does — the note got the hill and the issue did not, in one commit. Which
    verb runs is data (`CREATING`), never a second page."""
    import openproj.render as render

    new = client.get("/new?kind=task").text
    detail = client.get(f"/detail/{TASK}").text

    assert not hasattr(render, "_NEW"), "the forked template is gone"
    assert not hasattr(render, "render_new"), "and so is its renderer"
    for html in (new, detail):
        assert "if (CREATING) { await createRecord(); return; }" in html
        assert "async function createRecord()" in html
    assert 'const CREATING = "task";' in new
    assert "const CREATING = null;" in detail, "a stored record's page creates nothing"


@pytest.mark.parametrize("kind", KIND_NAMES)
def test_a_record_created_from_the_merged_page_round_trips(client: TestClient, kind: str):
    """The whole create flow per kind, through the page's own base commit: the
    page renders, the POST lands, and the record comes back as a page. The
    read-back is the record's own page, never /api/index.json — that map is
    plan-only by design and cannot answer for an unplanned rung. Parametrized
    over the ladder, so the rungs Task 8 adds walk through this door on the
    day they exist — if their server stamping is missing, this is the test
    that says so."""
    page = client.get(f"/new?kind={kind}")
    assert page.status_code == 200
    base = re.search(r'name="base_commit" value="([0-9a-f]{40})"', page.text).group(1)

    made = client.post(
        "/api/record",
        json={
            "base_commit": base,
            "fields": {"kind": kind, "title": f"Round trip {kind}"},
            "body": "A record made from the merged page.\n",
        },
    )
    assert made.status_code == 201, made.json()
    new_id = made.json()["id"]
    own = client.get(f"/detail/{new_id}")
    assert own.status_code == 200
    assert f"Round trip {kind}" in own.text, (
        "the record's own page is the read-back for every kind — "
        "/api/index.json is plan-only by design and cannot answer for an "
        "unplanned rung"
    )


def test_a_dropdown_on_either_form_offers_words_and_stores_identifiers(
    new_page: str, client: TestClient
):
    """The last of F11. `in_progress` is what git holds and the option's `value`
    keeps it, because that is what gets POSTed and PATCHed; the text beside it is
    what a person reads. The two closed sets on these forms — status and priority
    — were rendering the identifier as the option's words, on both the create form
    and the detail page, which is the one surface where somebody chooses a status
    by name rather than recognising a chip.

    Both forms, because they are one template: `_CONTROL` renders every control on
    each of them, and a fix that reaches only one of two pages built from one
    string is a fix that did not happen.
    """
    detail = client.get(f"/detail/{TASK}").text

    for page in (new_page, detail):
        # Status is not a dropdown any more: it is the hill, and its stops carry
        # the same pairing — `value` is what git holds and the screen-reader text
        # beside it is what a person reads. Asked here rather than dropped,
        # because the pairing is the point of the test and not the `<select>`.
        stops = re.findall(r'<input type="radio"[^>]*value="([^"]+)"[^>]*data-word="([^"]+)"', page)
        assert [value for value, _ in stops] == list(STATUSES), "status"
        for value, word in stops:
            assert word != value, f"status: {value} is offered as its own identifier"

        # Priority is the app's picker (`rung_picker`): a button carrying the
        # identifier as its value, over the shell's one list, whose rows carry the
        # identifier as `data-value` and the word as text, behind the meter.
        found = elements(page)
        # The form's own control, which is a `.field`: the shell's `<template>`
        # holds another copy for the scripts to clone, inert and in no form.
        pickers = [
            one for one in found
            if one.tag == "button" and one.attrs.get("name") == "priority"
            and "field" in one.attrs.get("class", "").split()
        ]
        assert len(pickers) == 1, pickers
        assert pickers[0].attrs["aria-controls"] == "pripop", pickers
        at = {
            one.attrs["data-value"]: n
            for n, one in enumerate(found)
            if one.tag == "li" and one.attrs.get("id", "").startswith("pripop-")
        }
        assert list(at) == list(PRIORITIES), "priority"
        for value, n in at.items():
            word = found[n].text
            # The mark leads and the word follows: the row's meter is the first
            # drawing inside it, and it draws this rung and no other.
            meter = next(one for one in found[n:] if one.tag == "svg")
            assert meter.attrs.get("data-rung") == value, (
                f"priority: {value} is offered with no meter of its own in front of it"
            )
            assert word == LABELS.get(value, HUMAN[value]), ("priority", value)
            assert value not in word, f"{value} is its own identifier, not a word"


def test_the_status_gate_is_written_on_the_controls_themselves(new_page: str):
    """The requiredness rules, carried by the form so it can check before posting.

    Requiredness is status-gated: permissive when an idea is captured, strict once
    work starts. An HTML `required` attribute cannot say that, because what is
    required depends on the status chosen in the same form a moment ago.

    Every status that demands the field, not the first one — the rules are a chain
    of `elif` and not a stack. Read cumulatively, `done` demanded an owner the
    validator forgives it, so the form refused to create exactly the record the
    server would have accepted.

    Putting the gates on each control keeps the second copy honest: it is a
    declaration next to the field it governs rather than a branch buried in a
    script, and it is visible in the delivered page. That the copy is only a copy
    is the point of `test_the_server_refusal_is_shown_and_not_swallowed`.
    """
    for field, gates in (
        ("owner", "ready"),
        ("reviewers", "ready in_progress"),
        # Both rungs, like the reviewer above it: work that is running has to be
        # sized, because with no default appetite an unsized record in flight is
        # scheduled nowhere and charged to nobody.
        ("person_weeks", "ready in_progress"),
        ("start_date", "in_progress"),
        ("prs", "done"),
    ):
        assert f'data-required-at="{gates}"' in control(new_page, field), field

    assert "data-required-at" not in control(new_page, "review_waived"), (
        "review_waived is the escape hatch from a rule, not a rule"
    )


def test_the_gates_are_the_validator_s_own_and_not_a_second_copy(new_page: str):
    """A hand-written map drifts the day somebody edits `_status_problems`, and the
    drift shows up as a form that refuses what the server accepts — or worse,
    accepts what it refuses. These are the validator's gates, run over a blank
    record of each kind at each status.

    The derivation lives in `model` beside the rule it mirrors. `render` used to do
    it here by importing `model._status_problems` across the module boundary at
    import time, which handed the renderer the shape of a problem tuple; it asks
    `model.required_at()` now. A test may still know the private — that is the
    point of a cross-check — but the page may not.
    """
    from openproj.model import Pitch, Task, _status_problems, required_at
    from openproj.render import REQUIRED_AT, STATUSES

    assert REQUIRED_AT == required_at(), "the page prints the model's answer, not its own"

    for model, kind in ((Pitch, "pitch"), (Task, "task")):
        for status in STATUSES:
            blank = model(id=f"{kind}-000000", kind=kind, title="", status=status)
            demanded = {field for _, field, _, _ in _status_problems(blank) if field}
            for field in demanded:
                assert status in REQUIRED_AT[field], (status, field)

    assert "done" not in REQUIRED_AT["owner"], "done forgives the owner ready insists on"
    assert control(new_page, "status"), "and the control that moves the gates is on the page"


def test_a_field_only_one_kind_has_is_absent_from_the_others(client: TestClient):
    """Asking every kind for every field makes the form a schema dump rather than
    a question. `reported_by` is the issue's alone and `written_by` the note's —
    who to ask is a fact about an inbox record, and a task blocked on a missing
    `reported_by` would be nonsense — while a size belongs to a pitch and a task
    alike and a project has none, being a container.

    The page carries every kind and hides what does not apply, so that
    switching kind does not throw away a title somebody just typed. Each row says
    which kinds own it, and the server refuses the rest — the guarantee is on the
    side that writes the file, not in whichever controls a script left visible."""
    page = client.get("/new?kind=pitch").text
    found = re.findall(r'<dd data-kinds="([^"]*)">\s*<[^>]*name="([^"]+)"', page)
    owners = {field: kinds.split() for kinds, field in found}

    assert owners["person_weeks"] == ["pitch", "task"]
    assert owners["reported_by"] == ["issue"]
    assert owners["written_by"] == ["note"]
    # Every kind that reads a status AND is offered one here, in ladder order
    # and off the ladder. The container rung reads no status at all; the two
    # inbox kinds read one and are deliberately NOT offered it on this form —
    # the single status control is the plan ladder, `shaping` on an issue is a
    # word the server refuses, and a fresh inbox record opens at the server's
    # stamp (`web.opens_at`) instead. That absence is pinned from the other side
    # by `test_the_create_form_offers_an_issue_no_plan_status`. Derived rather
    # than listed, or this is one more copy of the ladder that goes stale the
    # day a rung is added — and spelled out once beneath, so the derivation
    # cannot drift along with the code it derives from.
    assert owners["status"] == [
        kind for kind in KIND_NAMES if "status" not in unread_fields(kind) and RUNG[kind].planned
    ]
    assert owners["status"] == ["project", "pitch", "task"]
    # And a field the top rung does not read is not offered on it: a product has
    # no owner and — since jcanton asked, 2026-08-20 — no status and no PRs
    # either, so each of those rows names the other three kinds.
    for field in ("owner", "status", "prs"):
        assert "product" not in owners[field], field


class _NamedControls(HTMLParser):
    """Every named form control, in document order.

    A parser and not a regex, because the claim is about where controls sit in
    the document — a control inside an attribute of a comment, or split across
    a wrapped tag, is exactly what a regex mistakes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.names: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = dict(attrs).get("name")
        if tag in ("input", "select", "textarea") and name:
            self.names.append(name)


def test_the_create_form_and_the_facts_column_agree_on_field_order(client: TestClient):
    """jcanton, 2026-08-24, of the create form: tags had ended up first, above
    status. `_new_rows` built its union of every kind's fields kind by kind, and
    the first rung is `product`, which reads only `tags` — so the create form
    opened with Tags where the record page opened with Status: two orders for
    one form. Both draw `EDITABLE`'s key order now.

    The expectation is derived from `EDITABLE` rather than restated, so
    reordering the fields tomorrow moves both pages together or fails here —
    what this test pins is the agreement, not any particular order. `title` is
    left out because both readers skip it: it is the heading, not a row.
    """
    for path in ("/new?kind=pitch", f"/detail/{TASK}"):
        parser = _NamedControls()
        parser.feed(client.get(path).text)
        seen = [
            name
            for i, name in enumerate(parser.names)
            if name in EDITABLE and name != "title" and name not in parser.names[:i]
        ]
        assert "status" in seen and "tags" in seen, f"{path} lost the fields themselves"
        assert seen == [f for f in EDITABLE if f in seen], path


def test_the_server_refuses_a_field_the_kind_does_not_have(client: TestClient):
    """The page hides them; this is what stops them.

    `patch_text` writes every field into the frontmatter before the model parses
    it, so a `reported_by` on a task would sit in the file unread — present in
    git, invisible to the tool, and wrong the day somebody greps for it.
    """
    response = client.post(
        "/api/record",
        json={"fields": {"kind": "task", "title": "x", "reported_by": "ann"}, "body": ""},
    )

    assert response.status_code == 422
    assert "reported_by" in response.json()["detail"]


def test_the_create_form_has_somewhere_to_put_the_server_refusal(new_page: str):
    """A refusal with nowhere to land is a refusal that gets swallowed, and a
    person who presses Create twice and sees nothing concludes the tool is broken
    rather than that the plan said no."""
    assert re.search(r'id="problems"', new_page)


def test_the_static_export_offers_no_editing_at_all(seed_root: Path, tmp_path: Path):
    """`openproj render` writes files, and a file has no server behind it.

    The detail page already draws this line — it only builds an editor when it is
    handed a base commit — and the table has to draw it in the same place. An
    export that shows a Save button is a page that silently does nothing, which is
    worse than one that never offered.
    """
    records, config, _ = load_repo(seed_root)
    render_static(build_index(records, config, date(2026, 8, 17)), tmp_path)
    exported = (tmp_path / "table.html").read_text(encoding="utf-8")

    assert not controls(exported)
    assert "base_commit" not in exported
    assert "/api/record" not in exported


_READS_ANYWAY = """
const drawn = () => [...tbody.querySelectorAll('tr[data-id]')].map(tr => tr.dataset.id);
const before = drawn();
document.querySelector('th[data-sort="title"]').click();
const sorted = drawn();
// The order the platform's own comparator gives those titles — from the data,
// not from the page's sort, so the two can disagree.
const byTitle = before.slice().sort(
  (a, b) => String(DATA.rows[a].title).localeCompare(String(DATA.rows[b].title)));
const linked =
  [...tbody.querySelectorAll('tr[data-id] td[data-col="title"] a[href]')].length;
const q = document.getElementById('q');
q.value = %s;
q.dispatchEvent(new Event('input', {bubbles: true}));
const filtered = drawn();
return {
  rows: before.length, sorted, byTitle, filtered, linked,
  saidSorted: document.querySelector('th[data-sort="title"]').getAttribute('aria-sort'),
  adder: !!tbody.querySelector('tr.adder'),
  grid: document.getElementById('rows').getAttribute('role'),
};
"""


def test_a_served_table_for_a_reader_offers_no_editor_and_still_reads(
    seed_root: Path, tmp_path: Path
):
    """A signed-out visitor could double-click a cell, type into it, press Enter,
    and collect a 403 from the save — `editable` was "there is a server behind
    this page" standing in for "this person may write", the conflation the New
    record button was already cured of. The rule from PR #19, one door further
    in: do not draw a control whose only answer for this person is a refusal.

    `design/QUEUE.md` predicted the flag would have to split rather than narrow,
    because the reader still sorts, filters and follows links. It narrows: those
    all live outside the editable branch, which is why the second half of this
    test drives the reader's page and watches them work rather than trusting the
    first half's greps.
    """
    records, config, _ = load_repo(seed_root)
    index = build_index(records, config, date(2026, 8, 17))
    page = render_table(index, ROUTES, base_commit="deadbee")
    # Without the shell's sender of edits kept in this browser, which is on every
    # live page and a reader's on purpose: a session that lapsed during a long
    # drop renders this page, and it is where the kept edits ask for a sign-in.
    # It sends what the browser already holds and draws nothing to write with.
    body = script(re.sub(r'<script id="outbox-send">.*?</script>', "", page, flags=re.S))
    assert '<script id="outbox-send">' in page

    # No door in: not the grid claim, not the gate panel, not the combobox, not
    # the commit an editor would save against, not the row that creates one.
    assert 'role="grid"' not in page
    assert 'id="askfor"' not in page
    assert "function attachSuggest" not in page
    assert 'id="base"' not in page and 'name="base_commit"' not in page
    assert "New record" not in page and "double-click a cell" not in page
    assert "function adderHtml" not in body
    assert "/api/record" not in body

    # And still a table: rows, sorting, filtering, links.
    a_record = sorted(index.plan)[0]
    got = measured_in(
        chrome(),
        page,
        tmp_path / "reader.html",
        1400,
        _READS_ANYWAY % json.dumps(a_record),
        height=900,
    )

    assert got["rows"] == len(index.plan)
    assert got["adder"] is False, "the + row is offered to a person it can only refuse"
    assert got["grid"] is None
    assert got["linked"] == got["rows"], "a reader's way into a record is its link"
    assert got["saidSorted"] == "ascending"
    assert got["sorted"] == got["byTitle"], "the title sort did not sort"
    # Searching for an id keeps at least that row and not the whole plan.
    assert a_record in got["filtered"]
    assert len(got["filtered"]) < got["rows"], "the filter filtered nothing"


def test_editing_the_table_pulled_in_no_library(page: str):
    """No npm, no build step, no CDN — asserted on the page that just grew the most
    JavaScript, because that is where the argument for a framework gets made."""
    assert not re.search(r"<script[^>]+src\s*=", page)
    assert "new FormData" not in page, "a serialised form sends fields nobody touched"


# --------------------------------------------------------------------------- #
# 2. What the script is built from
#
# Proxies, every one of them: the rows do not exist until the page's JavaScript
# runs, so what can be checked here is the shape of the code that will build them.
# Each of these stands in for a browser check, and each is here because the
# behaviour it stands in for is one that silently loses work when it is wrong.
# --------------------------------------------------------------------------- #


def test_a_row_says_which_record_it_is_and_a_cell_says_which_field(page: str):
    """A PATCH needs both, and reading them off the DOM is what lets one listener
    serve every cell instead of a closure per cell. Proxy for a browser checking
    that the attributes are actually on the elements."""
    assert re.search(r"<tr[^>]*data-id=", script(page)), "a row must carry its record id"
    assert re.search(r"<td[^>]*data-field=", script(page)), "a cell must carry its field"


def test_one_edit_sends_exactly_one_field(page: str):
    """The payload is a single-key object built from the cell's own field name.

    Sending the row would overwrite whatever somebody else changed while this tab
    was open, and would turn two people editing two different columns of the same
    task into a conflict — which is the case field-level merge exists to make
    invisible. Proxy for a browser watching the request body.
    """
    body = script(page)

    assert re.search(r"\{\s*\[[\w.$]+\]\s*:|\w+\[[\w.$]+\]\s*=[^=]", body), (
        "the field name must come from the cell, so that exactly one field travels"
    )
    assert "PATCH" in body


def test_an_inline_edit_can_never_erase_a_shaping_document(page: str):
    """There is no body editor in a table, so a table save has no body to send.

    Sending an empty string instead of null is the accident that matters: the
    server treats a present body as a replacement, so one priority change would
    silently blank the shaping doc it was attached to, and git would record it as
    that person's deliberate edit.
    """
    assert not re.search(r"body:\s*(''|\"\"|``)", script(page)), (
        "an empty body is a replacement, not an omission"
    )


def test_the_save_uses_the_commit_the_page_was_rendered_at(page: str):
    """Never a freshly-read HEAD. Asking the server what HEAD is and then saving
    against the answer is a rebase onto somebody else's work with no read of what
    they wrote — it cannot conflict, which is exactly the problem."""
    body = script(page)

    assert "base_commit" in body
    assert "/healthz" not in body, "re-reading HEAD before a save discards the collision"


def test_a_committed_save_advances_the_page_base_commit(page: str):
    """Otherwise the second edit of a cell conflicts with the first — from the same
    tab, by the same person.

    `test_a_page_that_never_advances_its_base_collides_with_itself` below shows
    that happening through the API, which is the failure this prevents. Proxy for a
    browser making two edits in a row.
    """
    assert re.search(r"base\w*\b[^=\n;]{0,60}=[^;\n]{0,80}\bcommit\b", script(page), re.I), (
        "the page must adopt the commit its own save produced"
    )


def test_the_create_checks_the_status_gate_before_it_posts(new_page: str):
    """A round trip to be told the owner is missing is a round trip that teaches
    people to pick `shelved`. The check reads the gate off the controls, so the
    rules are declared once in the markup rather than re-typed per field."""
    body = script(new_page)

    assert re.search(r"required-?[Aa]t", body), "the form must consult its own gate"
    assert "review_waived" in body, (
        "a waiver is how work with nothing to review gets created; a reviewers check "
        "that does not honour it makes the honest answer a fake reviewer"
    )


def test_the_server_refusal_is_shown_and_not_swallowed(page: str):
    """The form's copy of the rules is a simplification and will disagree with
    `validate_all` eventually — grandfathering alone means the form cannot know
    whether a rule applies to a record that does not exist yet. When the server
    says no anyway, the page has to say what it said."""
    body = script(page)

    assert "problems" in body
    assert re.search(r"\b422\b|response\.ok|response\.status", body), (
        "a refused create must be distinguished from an accepted one"
    )


def test_a_conflict_is_never_written_into_an_editable_cell(page: str):
    """Text placed into an editing surface is text somebody saves back.

    A conflict report names both values, so pasting it into the cell it came from
    would commit `stored 'bo' · yours 'cy'` as the owner on the next save. It goes
    beside the row instead, and as text: the report quotes record fields, so
    `innerHTML` would render whatever somebody happened to type into a title.

    Proxy for a browser checking which element it lands in; what is assertable here
    is that it never lands in a control's value.
    """
    body = script(page)

    assert not re.search(r"\.value\s*=[^;\n]*conflict", body, re.I)
    # `refusal(answer, 409)` as well as `answer.conflict`: the report is read out
    # of the answer by the shell's one helper now, because three other write
    # paths were reading a `detail` key a 409 does not carry.
    assert re.search(r"(textContent|innerText)\s*=[^;\n]*(conflict|refusal)", body, re.I), (
        "the report must be shown as text, beside the row it belongs to"
    )
    assert re.search(r"[.#]conflict\b", page), (
        "the report needs styling of its own, or it reads as another row of data"
    )


# --------------------------------------------------------------------------- #
# 3. The API the table rests on
#
# End-to-end, against git, because the page is only as correct as what these
# calls do. Asserted from the table's point of view: one cell, one commit.
# --------------------------------------------------------------------------- #


def test_one_cell_edit_is_one_commit_of_one_line(client: TestClient, repo_path: Path):
    """The whole file, line for line, because "edit it in git if you prefer" stops
    being true the first time a table cell reformats somebody's frontmatter — and
    the git history is the audit trail, so an unreadable diff costs twice."""
    base = head(client)
    before = file_at(repo_path, base, PATH)

    commit = save(client, TASK, {"priority": "high"}, base=base).json()["commit"]
    after = file_at(repo_path, commit, PATH)

    assert [
        (was, now)
        for was, now in zip(before.splitlines(), after.splitlines(), strict=True)
        if was != now
    ] == [("priority: medium", "priority: high")]
    assert commit_at(repo_path, commit).author.name == "ann"


def test_editing_another_row_from_the_same_page_is_invisible(client: TestClient):
    """The common case on a table, where every row is edited from one rendered
    page: two people change two records and neither is told anything. If this were
    a conflict, a table would be unusable with more than one person in it."""
    stale = head(client)
    save(client, OTHER, {"priority": "high"})

    response = save(client, TASK, {"priority": "high"}, base=stale)

    assert response.status_code == 200
    assert response.json()["outcome"] == "retried"
    assert response.json()["conflict"] is None
    assert index_of(client)["plan"][OTHER]["priority"] == "high"  # not clobbered


def test_two_tabs_editing_one_cell_is_a_409_that_writes_nothing(
    client: TestClient, repo_path: Path
):
    """The only disagreement a person is allowed to be interrupted by. Nothing is
    committed, HEAD does not move, and the report names both values so the row can
    offer keep-mine or keep-theirs without another round trip."""
    stale = head(client)
    theirs = save(client, TASK, {"owner": "bo"}).json()["commit"]

    response = save(client, TASK, {"owner": "cy"}, base=stale)

    assert response.status_code == 409
    assert response.json()["commit"] is None
    assert "bo" in response.json()["conflict"] and "cy" in response.json()["conflict"]
    assert git_head(repo_path) == theirs
    for marker in ("<<<<<<<", "=======", ">>>>>>>"):
        assert marker not in response.text


def test_a_page_that_never_advances_its_base_collides_with_itself(client: TestClient):
    """Why `test_a_committed_save_advances_the_page_base_commit` exists.

    Two edits to one cell from one tab, both sent against the commit the page was
    rendered at: the second is compared with the first and refused. Nobody else is
    involved, so a person would see a conflict with themselves and reasonably
    conclude the tool cannot be trusted.
    """
    stale = head(client)
    assert save(client, TASK, {"priority": "high"}, base=stale).status_code == 200

    assert save(client, TASK, {"priority": "low"}, base=stale).status_code == 409


# A create that breaks no rule. `developers` is here for the reason `owner` and
# `reviewers` are: a `ready` record is refused without it, and a create fixture
# that trips a gate makes every test using it a test about that gate.
NEW_TASK = {
    "kind": "task",
    "title": "Per-field delta tolerances",
    "parent": PITCH,
    "status": "ready",
    "owner": "ann",
    "developers": ["ann"],
    "reviewers": ["bo"],
    "person_weeks": 1.0,
}


def test_the_new_control_creates_through_the_api_and_the_server_mints_the_id(
    client: TestClient, repo_path: Path
):
    """Minting server-side also means the id is unique without asking first, which
    is what lets the form post once rather than reserve-then-write."""
    response = create(client, NEW_TASK, body="Compare per field, not per file.\n")

    assert response.status_code == 201
    new_id = response.json()["id"]
    assert re.fullmatch(r"task-[0-9a-f]{6}", new_id)

    stored = file_at(repo_path, response.json()["commit"], f"tasks/{new_id}.md")
    assert f"id: {new_id}" in stored
    assert index_of(client)["plan"][new_id]["title"] == NEW_TASK["title"]


def test_an_id_sent_by_the_client_is_ignored_rather_than_honoured(
    client: TestClient, repo_path: Path
):
    """The form has no id control, but the absence of a control is not a guarantee —
    the guarantee is that a supplied id changes nothing about where the file
    lands."""
    response = create(client, {**NEW_TASK, "id": "task-ffffff"})

    assert response.status_code == 201
    assert response.json()["id"] != "task-ffffff"
    tasks = pygit2.Repository(str(repo_path))[response.json()["commit"]].tree["tasks"]
    assert "task-ffffff.md" not in [entry.name for entry in tasks]


def test_a_create_missing_its_gated_fields_comes_back_as_problems(
    client: TestClient, repo_path: Path
):
    """Every blocker at once, in the shape the form renders. One field per refusal
    would make creating a task a four-request conversation, and only blockers
    travel: a warning listed beside the reasons is indistinguishable from one, and
    a person who fixes it and is refused again learns the messages are noise."""
    base = git_head(repo_path)
    response = create(client, {"kind": "task", "title": "A half-formed idea", "status": "ready"})

    assert response.status_code == 422
    assert {p["field"] for p in response.json()["problems"]} >= {
        "owner",
        "reviewers",
        "person_weeks",
    }
    assert {p["severity"] for p in response.json()["problems"]} == {"blocker"}
    assert git_head(repo_path) == base


def test_a_create_that_waives_review_is_accepted(client: TestClient):
    """The form's reviewers check has to agree with this one. Some work has nothing
    to review — reading a paper, a spike — and if the waiver did not pass here the
    honest answer for those would be to name a reviewer who is not one."""
    response = create(
        client,
        {
            "kind": "task",
            "title": "Read the 2014 stable-summation paper",
            "parent": PITCH,
            "status": "ready",
            "owner": "cy",
            "developers": ["cy"],
            "review_waived": True,
            "person_weeks": 0.5,
        },
    )

    assert response.status_code == 201


def test_a_create_racing_another_write_is_still_one_commit(client: TestClient):
    """A create posts the page's base commit like every other write. The new file is
    at a path nobody else can have touched, so a stale base is retried rather than
    refused — but it is still compared, not assumed."""
    stale = head(client)
    save(client, TASK, {"priority": "high"})

    response = create(client, NEW_TASK, base=stale)

    assert response.status_code == 201
    assert response.json()["outcome"] in ("committed", "retried")
    assert index_of(client)["plan"][TASK]["priority"] == "high"  # not rolled back


def test_the_bold_column_is_the_one_being_sorted_by(page: str):
    """Bold used to land on `prs` for the accidental reason that it was the one
    column with no sort key, so it fell through to the browser's default `th`
    weight — the one column you cannot sort by looked like the sorted one."""
    assert "th { color: var(--muted); font-weight: 400;" in page
    assert "th.sorted" in page
    # Inside draw(), not once at load: sorting redraws without reloading, so a
    # marker set from the URL at load stays on whatever the page opened with.
    body = re.search(r"function draw\(\) \{.*?\n\}", page, re.S).group(0)
    assert re.search(r"classList\.toggle\('sorted', th\.dataset\.sort === sort\)", body)


def test_the_search_box_is_not_the_tenth_filter(page: str):
    """One search box beside nine dropdowns reads as the first dropdown.

    It is on a line of its own above them — a line it now shares with whatever the
    view has to say about itself, which is the far end of the same row and not the
    next dropdown along.
    """
    assert re.search(r'<div class="searching">\s*<input id="q"[^>]*>', page)
    # The `<details>` between the two is the fold a phone closes — see `_FACETS`.
    # It changes nothing about the claim here, which is that the box is on a line
    # of its own and the fields are on another; it only means the fields are now
    # inside a box that can be shut.
    assert re.search(
        r'</div>\s*<details class="facetbox" open>\s*<summary>.*?</summary>\s*'
        r'<div class="facets">',
        page,
        re.S,
    )


def test_the_table_sizes_itself_to_its_contents_and_the_window(page: str):
    """Measured on one line, so a column is as wide as its widest value needs.

    The arithmetic that turns those measurements into widths is checked by
    running it, in `test_the_default_fit_never_needs_a_horizontal_scrollbar`
    below. This one pins the things around it: the measuring pass, the identity a
    width is stored against, and that a width somebody dragged is never overruled
    by a fit.
    """
    assert ".measuring th, .measuring td { white-space: nowrap; }" in page
    assert "const keyOf = th => th.dataset.col;" in page, (
        "a width belongs to a column — not to a position in the row, and not to "
        "the word printed above it"
    )
    # After the card list's early return, which stands the fit down and leaves
    # WIDTHS — what was dragged — exactly as it found it.
    assert re.search(
        r"function refit\(\) \{.*?\n    return;\n  \}\n  if \(automatic\) fitWidths\(\);",
        page,
        re.S,
    ), (
        "a width somebody dragged must survive the automatic fit"
    )
    assert re.search(r"remembered\.set\(WIDTH_KEY[^\n]*\n\s*automatic = false;", page), (
        "and letting go of a grip is what ends the automatic one"
    )


def test_the_table_draws_its_rows_in_a_browser_that_refuses_storage(page: str):
    """A browser with storage denied does not answer null — it throws.

    Private windows, blocked cookies, a page inside a third-party frame and a
    handful of enterprise policies all raise on `localStorage` itself, before
    any method is called. The read that remembers dragged column widths was the
    second statement of the script that draws every row, so on those browsers
    the page everybody lives in was a heading and "17 of 17 shown" over an empty
    body — the whole plan invisible, with nothing said about why.

    Run, not grepped, and run twice. "It still drew something" is also what a
    fallback that quietly loses half the columns does, so the rows a denied
    browser draws have to be the same markup as the rows a working one draws,
    and every record has to be in them.
    """
    from test_injection import run_js

    working = run_js(page)
    denied = run_js(page, storage="denied")

    drawn = [written for written in denied["written"] if "tr" in tags(written)]
    assert drawn, f"storage denied and the table drew nothing: {denied['errors']}"
    assert drawn == [written for written in working["written"] if "tr" in tags(written)], (
        "a browser that refuses storage draws different rows from one that allows it"
    )
    for record_id in payload(page)["rows"]:
        assert record_id in drawn[0], f"{record_id} is missing from the denied browser's table"
    # And it got exactly as far: the widths it could not read are simply the
    # ones nobody dragged. Both runs stop at the same place, which is the shim's
    # own gap rather than anything storage did.
    assert denied["errors"] == working["errors"], (
        "the denied browser's script stopped somewhere the allowed one did not"
    )


def test_the_fit_is_measured_again_once_the_real_typeface_has_landed(page: str):
    """A first load and a reload must produce the same columns.

    The face is a `data:` URI with `font-display: swap`, so the layout the widths
    are measured from can still be the fallback's metrics — and then the first
    paint fits to numbers the second one does not reproduce, which is what
    "broken until I reloaded" looked like. `document.fonts.ready` is the moment
    the metrics stop moving.

    A browser is the only thing that can prove the two loads agree; what is
    assertable here is that the second measurement is asked for at all, and that
    it is skipped once the columns stop being the fit's to decide.
    """
    assert "document.fonts.ready.then(refit);" in page
    assert "addEventListener('resize', refit);" in page, (
        "a new window has to get a new fit, whoever decided the columns"
    )


# What each column needs with its widest cell on one line, read out of Chrome by
# `naturalWidths()` itself on the demo corpus. Numbers a browser produced, so
# they are written down rather than derived — but the *columns* are the code's,
# so a column added without a measurement fails here rather than being quietly
# left out of the arithmetic.
#
# Re-read once the clamped columns stopped being able to overflow their badge:
# `developers` and `reviewers` are one login and a `+N` now, not a whole list, and
# `prs` is `#2211` rather than `kilnlab/kiln4py#2211` — three columns that were
# written down here at 198, 161 and 172 and had not needed that much for two
# rounds.
#
# Re-read again when the four clamped headers grew the column's own `+`: the
# control is out of flow and the room for it is `padding-right` on the header, so
# `reviewers` went from 111 to 116 — the first of the four whose header, not its
# widest cell, is what the column needs.
#
# And `developers` re-read alone on 2026-10-12, when it got a floor of its own
# (126) above the 124 written here: that number had gone stale — the demo's
# widest login measures 140 on main and on this branch alike — and a column
# written down under its own floor is one the arithmetic says has nothing to
# give, which is not what the page does.
MEASURED = {
    "id": 110,
    "title": 304,
    "priority": 79,
    "status": 107,
    "owner": 100,
    "developers": 140,
    "reviewers": 116,
    "cycle": 63,
    "size": 81,
    "start": 101,
    "end": 101,
    "blocked_by": 87,
    "progress": 96,
    "prs": 80,
    "tags": 128,
}
# The window the owner reported the sideways scroll from: a 1460px scroll
# container inside it.
WINDOW = 1460


def _arithmetic(page: str, expression: str, args: list) -> object:
    """Run the served page's own fit over one set of measurements.

    Lifted out of the page rather than copied into this file: a second copy of
    the arithmetic is a test that goes on passing after the page stops agreeing
    with it. Everything the functions need is a handful of top-level
    declarations, so the extraction is exact and fails loudly if the shape
    changes.
    """
    node = shutil.which("node")
    if node is None:  # pragma: no cover - depends on the machine, not on the code
        pytest.skip("no node on this machine, so the fit's arithmetic cannot be run here")
    parts = [
        re.search(r"^const SPARE_COLUMN = .*?;$", page, re.M),
        re.search(r"^const SQUEEZABLE = new Set\(\[[^\]]*\]\);$", page, re.M),
        re.search(r"^const LOOKUPS = \[[^\]]*\];$", page, re.M),
        re.search(r"^const FROZEN = \[[^\]]*\];$", page, re.M),
        re.search(r"^const SHED = \[\.\.\.LOOKUPS, 'id'\];$", page, re.M),
        re.search(r"^const FLOOR = \d+;", page, re.M),
        re.search(r"^const TITLE_FLOOR = \d+;$", page, re.M),
        # The title's floor is a share of the room below about 533px of it, so it
        # is a function and comes with the constant it is capped by.
        re.search(r"^const titleFloor = room =>.*?;$", page, re.M),
        re.search(r"^const PROGRESS_FLOOR = \d+;$", page, re.M),
        re.search(r"^const CLAMP_FLOOR = \d+;", page, re.M),
        # And the clamped columns whose label needs more than that.
        re.search(r"^const CLAMP_FLOORS = \{[^}]*\};$", page, re.M),
        re.search(r"^const CLAMPED = new Set\(\[[^\]]*\]\);$", page, re.M),
        # The floors are per column now — a sentence and a login cannot share one
        # — so the lookup that decides which comes with them.
        re.search(r"^const floorFor = \(key, room\) =>.*?Infinity;$", page, re.S | re.M),
        re.search(r"^function minimumWidth\(natural, keys, room\) \{.*?^\}$", page, re.S | re.M),
        re.search(r"^function drawnColumns\(natural, keys, room\) \{.*?^\}$", page, re.S | re.M),
        re.search(r"^function fitted\(natural, keys, room\) \{.*?^\}$", page, re.S | re.M),
    ]
    assert all(parts), "the fit is no longer the declarations this lifts out"
    source = "\n".join(found.group(0) for found in parts)
    source += "\nconst ARGS = JSON.parse(process.argv[1]);"
    source += f"\nconsole.log(JSON.stringify({expression}));"
    done = subprocess.run(
        [node, "-e", source, json.dumps(args)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


def _fit(page: str, natural: list[int], keys: list[str], room: int) -> list[int]:
    return _arithmetic(page, "fitted(ARGS[0], ARGS[1], ARGS[2])", [natural, keys, room])


def _minimum(page: str, keys: list[str], room: int = 10_000) -> int:
    """The narrowest these columns can be drawn, by the page's own reckoning.

    `room` because the title's floor is the smaller of 240 and 45% of it, so "the
    narrowest" is a question about the window as well as about the columns. The
    default is a window wider than any floor is a share of, which is the number
    this used to answer with when there was only one.
    """
    return _arithmetic(
        page,
        "minimumWidth(ARGS[0], ARGS[1], ARGS[2])",
        [[MEASURED[key] for key in keys], keys, room],
    )


def _drawn(page: str, keys: list[str], room: int) -> list[str]:
    """The columns the page would draw in this much room, in order."""
    pairs = _arithmetic(
        page,
        "drawnColumns(ARGS[0], ARGS[1], ARGS[2])",
        [[MEASURED[key] for key in keys], keys, room],
    )
    return [key for key, _ in pairs]


def _floor(page: str, key: str, room: int = 10_000) -> int:
    """The narrowest this column may be drawn, by the page's own reckoning.

    `room` for the same reason `_minimum` takes one: the title's floor is a share
    of it below about 533px, and 240 above.
    """
    return _arithmetic(page, "floorFor(ARGS[0], ARGS[1])", [key, room])


def _lookups(page: str) -> list[str]:
    """What the table gives up while it will not fit, in the order it gives them up.

    This is the loop in `drawnColumns`, and it is not everything that can go: the
    id leaves by a rule of its own about the frozen pair, at a width that has
    nothing to do with whether the table fits. `_shed` below is the whole set.
    """
    return (
        re.search(r"const LOOKUPS = \[([^\]]*)\]", page)
        .group(1)
        .replace("'", "")
        .replace(" ", "")
        .split(",")
    )


def _shed(page: str) -> list[str]:
    """Every column that can be shed, which is what the shed CLASSES are drawn for.

    Read from the page's own `SHED = [...LOOKUPS, 'id']` rather than written out
    here, so a fifth lookup or a second frozen column reaches this file on its
    own. A plain regex over `SHED` would come back with the literal `...LOOKUPS`.
    """
    spread = re.search(r"const SHED = \[\.\.\.LOOKUPS, '(\w+)'\]", page).group(1)
    return [*_lookups(page), spread]


def test_the_default_fit_never_needs_a_horizontal_scrollbar(page: str):
    """The table arrived scrolling sideways: 1792px of columns in a 1460px window
    on a plan of seventeen rows, so the first thing anybody did on the page they
    live in was drag it back into view.

    Most of that was a 10% cushion — `Math.ceil(w * 1.1)` on twelve columns that
    never wrap — which is why the first assertion here is the one that would have
    caught it: given exactly as much room as the columns measured, every column
    gets exactly what it measured and not a pixel more.
    """
    keys = [column for column, _ in _TABLE_COLUMNS]
    assert set(MEASURED) == set(keys), "a column with no measurement is a column not fitted"
    natural = [MEASURED[key] for key in keys]
    squeezable = set(
        re.search(r"const SQUEEZABLE = new Set\(\[([^\]]*)\]\)", page)
        .group(1)
        .replace("'", "")
        .replace(" ", "")
        .split(",")
    )
    clamped = set(
        re.search(r"const CLAMPED = new Set\(\[([^\]]*)\]\)", page)
        .group(1)
        .replace("'", "")
        .replace(" ", "")
        .split(",")
    )

    # No cushion. This is the whole of the reported defect.
    assert _fit(page, natural, keys, sum(natural)) == natural

    # At the reported window the table can no longer hold every column, so the
    # page sheds the first of the lookups and fits what is left — which is the
    # promise itself: no sideways scroll, whichever columns survive the window.
    #
    # Which one goes first is `SHED`'s business and not this test's. It was
    # `progress`, back when that column was a bar AND the count beside it and was
    # the widest thing on the row; the count is on the hover card now and the bar
    # narrows to a floor instead, so the first lookup to go is `reviewers`.
    drawn = _drawn(page, keys, WINDOW)
    assert _lookups(page)[0] not in drawn, "the first lookup in SHED is the first thing to go"
    assert len(drawn) < len(keys), "nothing was shed at a window that cannot hold every column"
    width = dict(
        zip(drawn, _fit(page, [MEASURED[key] for key in drawn], drawn, WINDOW), strict=True)
    )
    assert sum(width.values()) <= WINDOW, width
    assert sum(width.values()) == WINDOW, "and it fills the window rather than stopping short"

    # The shed column has no width to check, and every other one still has to be
    # what it measured or narrower for a stated reason.
    for key in drawn:
        if key in clamped:
            # Clamped: already one item and a `+N`, so a narrower one hides an
            # item behind a badge that is right there and says how many.
            assert width[key] == MEASURED[key] or width[key] >= _floor(page, key, WINDOW), key
        elif key in squeezable:
            # Squeezed, but never past the width at which a column stops being
            # readable — below the floor it scrolls instead, which is honest.
            # Each squeezable column has its own floor: a sentence and a login
            # cannot share one, and the bar is narrower than either.
            assert width[key] == MEASURED[key] or width[key] >= _floor(page, key, WINDOW), key
        else:
            # A date, a count and a cycle number have exactly one right width and
            # no graceful way to be narrower.
            assert width[key] == MEASURED[key], key

    # The groups pay in order, and that order is the whole point of there being
    # two of them. Every list column clamps, so its overflow already has somewhere
    # to go — a badge that says how many — and it gives up width before a sentence
    # does. The other way round, this window put `title` on its 110px floor, the
    # one column on the page anybody reads, while `prs` kept every pixel of a
    # reference the row also links to.
    # The two that are wider than the clamp floor here are the two that pay;
    # `prs` and `reviewers` are already under it and have nothing to give.
    assert width["tags"] < MEASURED["tags"], "a clamped column pays"
    assert width["developers"] < MEASURED["developers"], "and so does a list of logins"
    # The sentence pays only what is left after they are spent — so if `title` gave
    # anything up, every clamped column must already be as narrow as it is allowed
    # to be. On a window this tight it does pay; on a real one it keeps its width.
    if width["title"] < MEASURED["title"]:
        # Only the ones still drawn: a column the fit shed has no width to be on
        # its floor. `reviewers` is the first thing `SHED` gives up now.
        for key in clamped & set(drawn):
            assert width[key] == min(MEASURED[key], _floor(page, key, WINDOW)), key
    assert width["title"] >= _floor(page, "title", WINDOW), (
        "and never past the width at which it stops being readable"
    )

    # Worst-first inside the clamped group: the widest list pays before the
    # narrowest one does, rather than every column losing the same proportion.
    # Asked of two columns that are both still drawn — at this window the fit
    # sheds `reviewers` and `prs`, and a column that is gone has paid everything.
    paying = [key for key in ("developers", "reviewers", "prs", "tags") if key in width]
    assert len(paying) >= 2, f"too few clamped columns left to compare: {paying}"
    widest = max(paying, key=lambda k: MEASURED[k])
    narrowest = min(paying, key=lambda k: MEASURED[k])
    assert (MEASURED[widest] - width[widest]) >= (MEASURED[narrowest] - width[narrowest])


def test_a_window_wider_than_the_plan_gives_the_slack_to_tags(page: str):
    """Tags is the one column that can be handed space, or refused it, without
    changing what any row says: it clamps to one line and hides the rest behind
    the `+N`. Every other column would just be padded."""
    keys = [column for column, _ in _TABLE_COLUMNS]
    natural = [MEASURED[key] for key in keys]
    room = sum(natural) + 300

    width = dict(zip(keys, _fit(page, natural, keys, room), strict=True))

    assert sum(width.values()) == room
    assert width["tags"] == MEASURED["tags"] + 300
    for key in keys:
        if key != "tags":
            assert width[key] == MEASURED[key], key


def test_the_frozen_edge_is_painted_from_the_scroll_position(page: str):
    """Never at `scrollLeft === 0`. Which rules draw it is
    `test_cascade.test_the_frozen_edge_is_drawn_only_while_the_table_is_scrolled`;
    this is the half that decides when the class is on, including on arrival —
    a reload restores `scrollLeft` before any of this runs, so a handler that
    only reacts to the event starts out wrong."""
    assert "scroller.classList.toggle('scrolled', scroller.scrollLeft > 0)" in page
    assert re.search(r"scroller\.addEventListener\('scroll', frozenEdge\);\nfrozenEdge\(\);", page)


# `tests/browser.py` holds these now. They were written here, where the table's
# pixel tests could reach them and the graph's could not — and the graph, the
# timeline and the table now answer one question about geometry the same way.


# What a clamped cell promises, measured in the three states it is kept or broken
# in. `overhang` is how far the badge reaches past its cell's right padding edge,
# so anything above zero is a badge with a piece missing; `cut` counts the values
# that had to give up width, which is what is supposed to happen instead.
#
# The second and third states are put there on purpose. The corpus this page is
# built from has short logins and a wide window, so nothing in it is under
# pressure — and the defect is entirely about what happens when something is. The
# fit's own floor, applied through the page's own `applyWidths`, is the state a
# real plan puts these columns in.
_BADGES = """
const cells = [...document.querySelectorAll('td.clamp')]
  .filter(td => td.offsetParent && td.querySelector('.more'));
const at = () => ({
  overhang: Math.max(-999, ...cells.map(td => {
    const box = td.getBoundingClientRect();
    const badge = td.querySelector('.more').getBoundingClientRect();
    return Math.round(badge.right - (box.right - Number.parseFloat(
      getComputedStyle(td).paddingRight)));
  })),
  cut: cells.filter(td => {
    const first = td.querySelector('.first');
    return first.scrollWidth > first.clientWidth + 1;
  }).length,
  // The other way to lose a badge: not pushed out of the cell but squeezed
  // inside it, until `+12` is drawn in the width of `+1`.
  squashed: cells.filter(td => {
    const badge = td.querySelector('.more');
    return badge.scrollWidth > badge.clientWidth + 1;
  }).length,
});
const asDrawn = at();
for (const key of CLAMPED) WIDTHS[key] = floorFor(key, 10000);
applyWidths();
const onFloor = at();
for (const td of cells) td.querySelector('.first').textContent = 'a'.repeat(60);
return {badges: cells.length, asDrawn, onFloor, long: at()};
"""


def test_the_badge_is_never_the_part_of_a_clamped_cell_that_gets_cut(page: str, tmp_path: Path):
    """`+2` is the whole promise the clamp makes — it says how much of the value
    is hidden, and it is the button that shows it. It was the part being cut: a
    third of it gone wherever a clamped column fell under about 128px, and 368px
    of it outside the cell on a sixty-character login, which reads as the table
    clipping rather than as a column that clamps.

    Geometry from a browser rather than a string search for the rule that is
    meant to produce it: this is a claim about where a box ends up, and a
    stylesheet saying `flex: none` somewhere is not that claim.
    """
    # 1400 and not 1280: at 1280 this corpus sheds every clamped column that has a
    # badge to show (Reviewers, and Tags since the priority and status columns
    # took one width per vocabulary and a reserved chevron, 33px between them),
    # and the claim is about a badge in a cell that is drawn.
    got = measured_in(chrome(), page, tmp_path / "clamped.html", 1400, _BADGES)
    assert got["badges"], "no clamped cell on the page had a badge to check"

    for state, where in (
        ("asDrawn", "as the fit drew it"),
        ("onFloor", "with every clamped column on its floor"),
        ("long", "with a sixty-character value in a column fitted for a short one"),
    ):
        assert got[state]["overhang"] <= 0, (
            f"{where}, a badge reaches {got[state]['overhang']}px past the right edge "
            f"of its own cell"
        )
        assert got[state]["squashed"] == 0, (
            f"{where}, {got[state]['squashed']} badges are drawn narrower than the "
            f"count inside them"
        )
    # And the value is what gave way instead — with an ellipsis, so a cut value
    # says it was cut rather than simply stopping mid-word.
    assert got["long"]["cut"] == got["badges"], (
        "sixty characters fit in a column on its floor, which cannot be true"
    )


# Both controls, driven, in the browser they are drawn in. None of this exists in
# the rendered file: the cells are built by the page's own script and the column
# control is created from `CLAMPED` at load, so a string search can say what the
# code says and nothing about what a click does.
#
# `state()` is deliberately read from the DOM rather than from a variable the
# script keeps, because there is no such variable — one `open` class on the cell
# is the whole state, which is the property being tested.
_TOGGLES = """
const key = 'reviewers';
const th = headers.find(h => keyOf(h) === key);
const control = th.querySelector('.expand');
const cells = () => [...tbody.querySelectorAll(`td[data-col="${key}"]`)]
  .filter(td => td.querySelector('.more'));
const badge = () => cells()[0].querySelector('.more');
const sign = el => getComputedStyle(el, '::before').content.replace(/"/g, '');
const stored = () => {
  // `localStorage` throws on the property itself where it is denied, which would
  // take the whole report with it — and a run that cannot see storage has to say
  // so rather than reporting an empty one.
  try { return JSON.stringify(Object.entries(localStorage).sort()); }
  catch (error) { return 'denied'; }
};
const state = () => ({
  open: cells().filter(td => td.classList.contains('open')).length,
  of: cells().length,
  controlName: control.getAttribute('aria-label'),
  controlSign: sign(control),
  badgeName: badge().getAttribute('aria-label'),
  badgeSign: sign(badge()),
  // The count the badge draws, so the name it carries can be checked against the
  // number it is about rather than against a number this file assumes.
  badgeCount: Number(badge().textContent),
  stored: stored(),
  query: location.search,
  height: Math.round(table.getBoundingClientRect().height),
});
// The naming rule at both counts, asked of the function that writes the badge
// rather than of whichever counts this corpus happens to hold: a plan where
// every list is one name over is a plan that never says "people" out loud.
const naming = [1, 2].map(hidden => {
  const html = clamped(Array.from({length: hidden + 1}, (_, i) => 'name' + i),
                       'person', 'people');
  return [/aria-label="([^"]*)"/.exec(html)[1], /data-collapse="([^"]*)"/.exec(html)[1]];
});
const report = {control: control.outerHTML,
                inSortButton: !!th.querySelector('button:not(.expand) .expand'),
                naming,
                at: [['loaded', state()]]};
const step = (what, act) => { act(); report.at.push([what, state()]); };
step('the badge clicked once', () => badge().click());
step('the badge clicked again', () => badge().click());
step('the column opened', () => control.click());
step('one cell closed by hand', () => badge().click());
step('the column opened again', () => control.click());
step('the column closed', () => control.click());
step('a redraw', () => { control.click(); draw(); });
// The header itself still sorts — otherwise "the control did not sort" is a
// claim about a table that cannot be sorted at all.
step('the header itself clicked', () => th.click());
// And a write this page really does make, through the same storage, so that
// "nothing was written" is an observation and not an unreachable API.
step('a width remembered', () =>
  th.querySelector('.grip').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})));
return report;
"""


def test_a_revealed_cell_can_be_put_back(demo_page: str, tmp_path: Path):
    """`classList.add('open')` was the whole of the reveal and nothing anywhere
    took the class off, so an expanded cell could only be collapsed by reloading
    the page. Nobody reported it because expanding one cell is cheap — and then
    the column control made one click expand seventeen, which turns a nuisance
    into a trap.

    Driven in Chrome rather than read: the badge is written by the page's own
    script and the reveal is a class a click puts on a cell, so what is assertable
    in the rendered file is the code and not the behaviour.
    """
    # 1700 and not 1460: the title column has a floor of its own now — a sentence
    # and a login cannot share one — and at 1460 the fit pays for it by shedding
    # two lookup columns, `reviewers` among them. A test of a control on a column
    # that is not drawn is a test of nothing, and which columns a given window
    # holds is `test_the_default_fit_never_needs_a_horizontal_scrollbar`'s
    # business rather than this one's.
    got = measured_in(chrome(), demo_page, tmp_path / "toggles.html", 1700, _TOGGLES)
    at = dict(got["at"])
    assert at["loaded"]["of"] >= 2, "no cell in this column had anything hidden to reveal"

    assert at["loaded"]["open"] == 0
    assert at["the badge clicked once"]["open"] == 1, "the badge reveals"
    assert at["the badge clicked again"]["open"] == 0, "and puts it back"

    # And it says which of the two it will do next, in its name and in its sign —
    # icon-only, so the name is the whole of what a screen reader is given. The
    # count comes off the badge and the word follows from it, because "+1" is as
    # ordinary as "+4" and the name used to reach a screen reader as "1 more
    # persons".
    hidden = at["loaded"]["badgeCount"]
    people = "person" if hidden == 1 else "people"
    assert at["loaded"]["badgeName"] == f"Show {hidden} more {people}"
    assert at["loaded"]["badgeSign"] == "+"
    assert at["the badge clicked once"]["badgeName"] == f"Show {hidden} fewer {people}"
    assert at["the badge clicked once"]["badgeSign"] == "−"

    # Both counts, from the function that writes the name, because a corpus whose
    # lists are all one name over never exercises the plural at all.
    assert got["naming"] == [
        ["Show 1 more person", "Show 1 fewer person"],
        ["Show 2 more people", "Show 2 fewer people"],
    ]


def test_the_column_control_opens_the_column_and_closes_it(demo_page: str, tmp_path: Path):
    """One click opens every clamped cell in the column, one more puts them all
    back, and what it offers is what the column is not already doing.

    The mis-click it is designed against is the one that sorts the table when
    somebody meant to expand it: the control sits in a 116px header beside a sort
    button and a drag grip. So the click has to stop at the control — asserted
    against a header that demonstrably does sort when it is the thing clicked,
    or the assertion is about a table with no sorting in it.
    """
    # 1700 and not 1460: the title column has a floor of its own now — a sentence
    # and a login cannot share one — and at 1460 the fit pays for it by shedding
    # two lookup columns, `reviewers` among them. A test of a control on a column
    # that is not drawn is a test of nothing, and which columns a given window
    # holds is `test_the_default_fit_never_needs_a_horizontal_scrollbar`'s
    # business rather than this one's.
    got = measured_in(chrome(), demo_page, tmp_path / "toggles.html", 1700, _TOGGLES)
    at = dict(got["at"])
    every = at["loaded"]["of"]
    assert every >= 2, "no cell in this column had anything hidden to reveal"

    assert at["the column opened"]["open"] == every, "one click opens the column"
    assert at["the column opened"]["controlName"] == "Show fewer reviewers"
    assert at["the column opened"]["controlSign"] == "−"
    # It reflects the column rather than firing blindly: close one cell by hand and
    # the column is no longer open, so what it offers is to open that one.
    assert at["one cell closed by hand"]["open"] == every - 1
    assert at["one cell closed by hand"]["controlName"] == "Show all reviewers"
    assert at["one cell closed by hand"]["controlSign"] == "+"
    assert at["the column opened again"]["open"] == every
    # Closing the column closes the cells inside it.
    assert at["the column closed"]["open"] == 0
    # What it costs, and that the cost is entirely refundable: expanding a column
    # is the plan not fitting on one screen any more, and one click has to put the
    # table back exactly as it was rather than nearly.
    assert at["the column opened"]["height"] > at["loaded"]["height"], (
        "opening a column of lists cost no height at all, which cannot be true"
    )
    assert at["the column closed"]["height"] == at["loaded"]["height"], (
        "closing the column did not put the table back where it started"
    )

    # It is in the `<th>` and not in the sort button, and its click stops there.
    assert not got["inSortButton"], "a control inside the sort button sorts on its way"
    assert 'type="button"' in got["control"], "or it submits something"
    for step in ("the column opened", "the column closed"):
        assert at[step]["query"] == at["loaded"]["query"], (
            f"{step} re-sorted the table: the click reached the header"
        )
    assert at["the header itself clicked"]["query"] != at["loaded"]["query"], (
        "the header no longer sorts at all, so nothing above was tested"
    )


def test_an_expanded_column_is_a_way_of_reading_and_not_a_setting(demo_page: str, tmp_path: Path):
    """It costs height — seventeen rows of every list at full length — and that is
    fine because it was asked for and one click puts it back. What would not be
    fine is arriving that way tomorrow.

    So nothing is written down: a redraw replaces every cell and the state goes
    with it, and `localStorage` is untouched by any of it. The remembered width is
    the only thing this table keeps, and it is kept because somebody dragged it.
    """
    # 1700 and not 1460: the title column has a floor of its own now — a sentence
    # and a login cannot share one — and at 1460 the fit pays for it by shedding
    # two lookup columns, `reviewers` among them. A test of a control on a column
    # that is not drawn is a test of nothing, and which columns a given window
    # holds is `test_the_default_fit_never_needs_a_horizontal_scrollbar`'s
    # business rather than this one's.
    got = measured_in(chrome(), demo_page, tmp_path / "toggles.html", 1700, _TOGGLES)
    at = dict(got["at"])

    assert at["a redraw"]["open"] == 0, "a sort or a save reopens nothing"
    assert at["a redraw"]["controlName"] == "Show all reviewers", (
        "and the control says so, rather than offering to close a column that a "
        "redraw already closed"
    )
    assert at["loaded"]["stored"] != "denied", (
        "this run cannot see localStorage at all, so it cannot say nothing was written to it"
    )
    for step, seen in got["at"]:
        if step == "a width remembered":
            continue
        assert seen["stored"] == at["loaded"]["stored"], f"{step} wrote to localStorage"
    # The width is the one thing this table does keep, and it is kept because
    # somebody asked for it by dragging. It is here so that every assertion above
    # is known to be watching a storage that writes.
    assert at["a width remembered"]["stored"] != at["loaded"]["stored"], (
        "a remembered width did not reach localStorage either, so nothing above was observed"
    )


# The header at the two widths it is ever drawn at: what the fit gave it with
# room to spare, and the floor it is squeezed to when there is none. Four
# columns, two shapes — `developers` and `reviewers` sort and hold a button,
# `prs` and `tags` are bare text — and all four carry the control and the grip.
#
# Both widths, because they fail for different reasons. The control is out of
# flow, so at the floor it is the floor that has to be big enough — and at any
# width above it, it is the header's own `padding-right`, which is what puts the
# control into a measurement it is not otherwise part of. On this corpus every
# clamped column is sized by its widest cell rather than by its header, so taking
# the reservation away overlaps nothing here; it is a plan of two-letter logins
# that draws the `+` over REVIEWERS. So the reservation is asserted as what it is
# — room that is at least as wide as the thing standing in it — rather than
# waited for as an overlap this corpus cannot produce.
#
# `labelBox` measures the label whichever shape it is, through a Range for the
# bare text, so a wrap shows up as a box two lines tall.
_HEADROOM = """
function labelBox(th) {
  const button = th.querySelector('button:not(.expand)');
  if (button) return button.getBoundingClientRect();
  const nodes = [...th.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
  const range = document.createRange();
  range.setStart(nodes[0], 0);
  range.setEnd(nodes[nodes.length - 1], nodes[nodes.length - 1].textContent.length);
  return range.getBoundingClientRect();
}
const clamped = headers.filter(th => CLAMPED.has(keyOf(th)));
const measure = () => clamped.map(th => {
  const box = th.getBoundingClientRect();
  const label = labelBox(th);
  const control = th.querySelector('.expand').getBoundingClientRect();
  const grip = th.querySelector('.grip').getBoundingClientRect();
  return {
    column: keyOf(th),
    width: Math.round(box.width),
    height: Math.round(label.height),
    overLabel: Math.round(label.right - control.left),
    overGrip: Math.round(control.right - grip.left),
    // What the header sets aside for the control, against what the control and
    // the gap to the grip actually take up.
    reserved: Math.round(Number.parseFloat(getComputedStyle(th).paddingRight)),
    needs: Math.round(control.width + (box.right - control.right)),
  };
});
// Every clamped column at `width(key)` — its own floor, or that less something.
const at = width => {
  for (const key of CLAMPED) WIDTHS[key] = width(key);
  automatic = false;
  applyWidths();
  return measure();
};
const floor = key => floorFor(key, 10000);
// The fit's own answer first, before anything here has touched a width.
const asFitted = measure();
// Then each header's own one line, where nothing can wrap: a button label and a
// bare text label are different heights, so no one header's line is another's.
const line = Object.fromEntries(at(() => 320).map(column => [column.column, column.height]));
const judged = columns => columns.map(column =>
  ({...column, wrapped: column.height > line[column.column] + 1}));
return {asFitted: judged(asFitted), atFloor: judged(at(floor)),
        below: judged(at(key => floor(key) - 8))};
"""


def test_the_header_fits_at_the_width_the_fit_may_squeeze_it_to(demo_page: str, tmp_path: Path):
    """Measured in Chrome at the two widths these columns are drawn at: the one
    the fit chose with room to spare, and `CLAMP_FLOOR`, the narrowest it is
    allowed to squeeze them to. Every one of the four now holds a label, a sort
    glyph, the column's `+` and a drag grip.

    At 112 — the floor before the control existed — `ASSIGNEES` and `REVIEWERS`
    wrapped over two lines, which is a narrower column and a taller header:
    exactly what the clamp was for, undone. The floor went up to 116 to pay for
    the control rather than the control shrinking to fit under the old one, and
    `developers` has a floor of its own since its label became the longest.

    A header's one line is measured per column, at a width nothing wraps in.
    It was the first clamped header's height as fitted, and the day that header
    was the one wrapping — `DEVELOPERS` at 116 — every header was judged against
    two lines, nothing could count as wrapped, and only the self-check below
    noticed.

    The fitted width is the other half and fails differently. The control is
    positioned, so it is in no measurement of its own accord: what puts it into
    one is the room the header sets aside for it, and a header that sets aside
    none is measured as though the control were not there and then handed exactly
    that many pixels by a fit with 300 to spare. Every clamped column in this
    corpus is sized by its widest cell rather than by its header, so that failure
    draws no overlap here — it needs a plan of two-letter logins. The reservation
    is therefore asserted as what it is: room at least as wide as what stands in
    it.

    The last assertion is this test checking itself. Eight pixels below the floor
    the same measurement must report a failure — if it cannot see a header that
    does not fit, its silence above means nothing.
    """
    got = measured_in(chrome(), demo_page, tmp_path / "headroom.html", 1460, _HEADROOM)

    assert len(got["atFloor"]) == 4, "the four clamped columns are the four with a control"
    for where, columns in (
        ("as the fit drew it", got["asFitted"]),
        ("at each column's floor", got["atFloor"]),
    ):
        for column in columns:
            assert not column["wrapped"], (
                f"{where}, the {column['column']} header wraps over two lines in "
                f"{column['width']}px"
            )
            assert column["overLabel"] <= 0, (
                f"{where}, the {column['column']} label runs {column['overLabel']}px "
                f"under the control in {column['width']}px"
            )
            assert column["overGrip"] <= 0, (
                f"{where}, the {column['column']} control runs {column['overGrip']}px into the grip"
            )
            assert column["reserved"] >= column["needs"], (
                f"{where}, the {column['column']} header sets aside "
                f"{column['reserved']}px for a control that takes {column['needs']}px, "
                f"so the column can be measured and fitted as if it were not there"
            )

    assert any(column["wrapped"] or column["overLabel"] > 0 for column in got["below"]), (
        "eight pixels under every floor fits four headers, a label, a glyph, a control "
        "and a grip — so this measurement cannot tell a header that fits from one that "
        "does not, and the floors above are unproven"
    )


# Seventeen rows with every clamped column open, in a window narrow enough that
# the table really is scrolled both ways — which is the only state in which the
# sticky header and the frozen pair are doing anything at all.
#
# `at()` asks what is painted at a point rather than what a stylesheet resolved
# to. A frozen cell that has lost its layer keeps every value the tests assert
# and is drawn under the rows passing beneath it, which is the whole of the
# defect and is invisible to `getComputedStyle`.
#
# The header measured is `status` and deliberately not `title`: the title header
# is sticky twice over — `[data-col="title"]` freezes it sideways at (0,1,0) and
# outranks `thead th` — so it goes on holding the top of the scroller after
# `thead th { position: sticky }` has been taken away entirely. It is the one
# header that cannot answer this question.
_TALL = """
for (const th of headers) {
  const control = th.querySelector('.expand');
  if (control && th.offsetParent !== null) control.click();
}
const rows = [...tbody.rows];
const height = rows.map(tr => Math.round(tr.getBoundingClientRect().height));
scroller.scrollTop = Math.round(scroller.scrollHeight / 3);
scroller.scrollLeft = 200;
scroller.dispatchEvent(new Event('scroll'));
const box = scroller.getBoundingClientRect();
const head = table.querySelector('thead th[data-col="status"]').getBoundingClientRect();
const id = table.querySelector('tbody td[data-col="id"]').getBoundingClientRect();
const title = table.querySelector('tbody td[data-col="title"]').getBoundingClientRect();
const at = (x, y) => {
  const found = document.elementFromPoint(x, y);
  const cell = found && found.closest ? found.closest('td,th') : null;
  return cell ? `${cell.tagName}:${cell.dataset.col}` : 'nothing';
};
// A header to probe that is not itself frozen and is not hidden behind the pair
// that is: scrolled sideways, the columns to the left of the viewport are under
// the frozen pair, and asking what is painted there answers a question about the
// frozen pair rather than about the header row.
const clear = headers
  .filter(th => th.offsetParent !== null && !['id', 'title'].includes(keyOf(th)))
  .map(th => [keyOf(th), th.getBoundingClientRect()])
  .find(([, seen]) => seen.left > title.right + 8);
return {
  headerProbed: clear[0],
  rows: rows.length,
  open: tbody.querySelectorAll('td.clamp.open').length,
  tallest: Math.max(...height),
  shortest: Math.min(...height),
  scrolls: {down: scroller.scrollHeight > scroller.clientHeight + 1,
            sideways: scroller.scrollWidth > scroller.clientWidth + 1},
  scrolled: scroller.classList.contains('scrolled'),
  headerAtTop: Math.round(head.top - box.top),
  idAtLeft: Math.round(id.left - box.left),
  titleAfterId: Math.round(title.left - id.right),
  painted: {
    header: at(clear[1].left + 4, head.top + 4),
    frozenHeader: at(id.right + 20, head.top + 4),
    idColumn: at(box.left + 4, box.top + box.height / 2),
    titleColumn: at(id.right + 20, box.top + box.height / 2),
    beyond: at(box.right - 20, box.top + box.height / 2),
  },
};
"""


def test_the_header_and_the_frozen_pair_hold_when_the_rows_are_tall(
    demo_page: str, demo_plan_size: int, tmp_path: Path
):
    """What expanding a column deliberately costs: every row of lists at full
    length, and a plan that no longer fits on one screen. That is the whole point
    of it being asked for rather than being the default — but it is also the state
    in which the two things that keep a scrolled table readable have the most work
    to do, and neither was ever seen doing it against a 150px row.

    So the table is scrolled down into the middle of the plan and sideways past
    the frozen pair, and what is *painted* at four points is what is asked. A
    frozen cell that has lost its layer resolves to every value a stylesheet test
    asserts and is drawn under the rows passing beneath it.

    The row count is read off the plan rather than written down. It was `== 17`,
    which was the demo's size on the day it was typed, and growing the demo made
    it wrong — silently, in a test whose subject is scrolling and not counting.
    """
    got = measured_in(chrome(), demo_page, tmp_path / "tall.html", 700, _TALL, height=600)

    assert got["rows"] == demo_plan_size
    assert got["open"], "no column opened, so nothing here is about tall rows"
    assert got["tallest"] > got["shortest"], "the rows did not grow"
    assert got["scrolls"]["down"] and got["scrolls"]["sideways"], (
        "the table fits its window, so neither the sticky header nor the frozen "
        "columns are holding anything back"
    )

    assert got["headerAtTop"] == 0, "the header did not stay at the top of the scroller"
    assert got["idAtLeft"] == 0, "the id column did not stay at the left"
    assert got["titleAfterId"] == 0, "the title column no longer begins where id ends"
    assert got["scrolled"], "the frozen edge is not drawn, with columns passing under it"

    assert got["painted"]["header"] == f"TH:{got['headerProbed']}", (
        "a tall row is painted over the header"
    )
    assert got["painted"]["frozenHeader"] == "TH:title", "and over the frozen header"
    assert got["painted"]["idColumn"] == "TD:id", "a passing cell is painted over the id"
    assert got["painted"]["titleColumn"] == "TD:title", "and over the title"
    assert got["painted"]["beyond"] not in ("TD:id", "TD:title"), (
        "the frozen pair is drawn across the whole table, so nothing is scrolling"
    )


def test_the_frozen_edge_is_a_pixel_a_browser_draws(page: str, tmp_path: Path):
    """The edge shipped dead for two rounds and every test of it passed.

    It was `box-shadow: 1px 0 0 var(--line)` on a `<td>` in a
    `border-collapse: collapse` table, and Chrome paints no *outset* box-shadow
    on a collapsed cell at all. The class was toggled correctly, the stylesheet
    resolved to exactly the value asserted, the cascade engine agreed — and there
    was no pixel in either state, so the frozen pair had no edge when scrolled and
    the `+N` badges beside it looked like a clipping bug.

    What no test of a stylesheet can answer is whether anything was drawn, so this
    one asks the browser and compares what came back. Four screenshots of the same
    page: at rest and scrolled sideways, each with the edge and with the edge
    suppressed by a rule appended after it.

    Byte comparison, deliberately: the question is "did this declaration change
    what is on the screen", and equal PNGs are the answer "no". That the resting
    pair comes back byte-identical from two separate runs of Chrome over two
    different files is what says the comparison means anything at all — if this
    renderer were not reproducible, that assertion is the one that fails first,
    and it fails before any conclusion is drawn from an inequality below.

    The two declarations are suppressed one at a time and never together. Both at
    once passes on either one of them alone: the header would carry the whole
    proof while every row under it drew nothing, which is most of the defect.
    """
    browser = chrome()

    # Sideways, by the page's own scroll handler rather than by adding the class:
    # scrolling is what is supposed to produce the edge, so scrolling is what the
    # test does.
    scroll = "<script>document.querySelector('.table-scroll').scrollLeft = 10000;</script>"
    # The same weight as the rules that draw the edge, appended after them, so
    # each is the last declaration standing for its own cell. The header keeps its
    # bottom rule, which is a different line for a different reason.
    no_rows = '<style>.scrolled td[data-col="title"] { box-shadow: none; }</style>'
    no_header = (
        '<style>.scrolled thead th[data-col="title"] '
        "{ box-shadow: inset 0 -1px 0 var(--line); }</style>"
    )

    def shot(name: str, extra: str) -> bytes:
        html = tmp_path / f"{name}.html"
        html.write_text(page.replace("</body>", extra + "</body>"))
        return screenshot(browser, html, tmp_path / f"{name}.png")

    rest, rest_without = shot("rest", ""), shot("rest_without", no_rows + no_header)
    assert rest == rest_without, (
        "either the edge is painted at scrollLeft 0 — the whole of what the owner "
        "asked to be rid of — or this browser does not render the same page the "
        "same way twice, and nothing below can be concluded"
    )

    scrolled = shot("scrolled", scroll)
    assert scrolled != rest, "the table did not scroll, so there was no edge to draw either way"

    dead = (
        "changes no pixel: the declaration is dead. An outset box-shadow on a cell "
        "in a `border-collapse: collapse` table is not painted by Chrome — on these "
        "cells it has to be `inset`"
    )
    assert scrolled != shot("scrolled_rows", scroll + no_rows), f"the edge down the rows {dead}"
    assert scrolled != shot("scrolled_head", scroll + no_header), f"the edge on the header {dead}"


def test_creating_is_the_detail_page_with_nothing_in_it(new_page: str, client: TestClient):
    """Same markup, same controls, same stylesheet.

    A second, differently-shaped form for creating is what made the tool feel like
    two tools: the facts list here has to be the facts list there, or the layout
    moves under you between reading a record and making one.
    """
    detail = client.get(f"/detail/{TASK}").text

    for shape in (
        '<dl id="facts">',
        'class="field title-field"',
        # The toolbar's row, which both pages draw. Plain `field bodybar` was
        # the create form's template picker until 2026-10-09, when the picker
        # became a button on that row; on the record page it is the seat bar,
        # which the create form has no room for.
        'class="field bodybar markbar"',
        'class="field body-field"',
        'id="preview"',
    ):
        assert shape in new_page, shape
        assert shape in detail, shape
    bare = [one for one in elements(new_page) if one.tag == "label" and not one.attrs]
    assert not bare, "the old flat list of labelled controls is gone"

    # And they agree about where the control that commits the form is — jcanton,
    # 2026-08-20, "consistency!". The two pages had it at opposite ends of the
    # same markup for a day, which is the layout moving under you between reading
    # a record and making one, in the one place it matters most.
    #
    # Ordering here, pixels in `test_the_create_button_is_reachable_from_anywhere_
    # in_the_form`. What this asks is that the two pages put the bar in the SAME
    # place, which is a comparison rather than a coordinate — and a comparison of
    # two markup orders is a thing a string can answer.
    for page, which in ((new_page, "create"), (detail, "detail")):
        assert page.index('id="commitbar"') < page.index('<dl id="facts">'), which
        assert page.index('id="commitbar"') < page.index('class="field body-field"'), which


def test_the_kind_is_a_dropdown_and_switching_keeps_what_was_typed(new_page: str):
    """It was three links, and following one was a fresh page — so a title typed
    before realising it should be a pitch was a title typed twice."""
    assert '<select id="kind">' in new_page
    # The shape of the links this replaced — `<a href="…?kind=x">make a x
    # instead</a>` — and not the bare words "make a", which is what this asked
    # for and which every byte of this page has to avoid, inlined script and its
    # comments included. It cost a real failure: a comment added on 2026-08-26
    # reading "to make a live region speak twice" turned this red, in a file
    # nothing about kinds had been touched in. A page-wide substring search for
    # ordinary English is a tripwire under prose, and the assertion it was
    # standing in for is about markup.
    assert ">make a " not in new_page, "the links this replaced"
    assert re.search(r"KIND\.onchange = \(\) => \{\s*showKind\(\);", new_page)
    assert "location.href" not in re.search(r"function showKind.*?\n\}", new_page, re.S).group(0)


def test_a_new_pitch_starts_from_the_teams_own_shaping_template(new_page: str):
    """The five ingredients plus the progress list, which is the template the team
    already writes pitches against. Its three header lines are covered by fields
    here — appetite and developers directly, shaped-by as what `owner` records —
    and a heading restating a field is the two copies of one fact this tool
    exists to end."""
    from openproj.render import TEMPLATES

    pitch = TEMPLATES["pitch"]
    # The five ingredients and the deferred-scope list. `## Progress` is the one
    # heading of the HackMD original this leaves out: a pitch's progress is its
    # tasks, and `test_the_pitch_template_leaves_progress_to_its_tasks` says so.
    for heading in (
        "## Problem",
        "## Appetite",
        "## Solution",
        "## Rabbit holes",
        "## No-gos",
        "## For later",
    ):
        assert heading in pitch, heading
    assert "Shaped by:" not in pitch and "Developers:" not in pitch
    # The guidance rides in HTML comments, exactly as it does in HackMD, and the
    # renderer drops them rather than printing them at the reader.
    assert "<!--" in pitch

    # The menu that offers it is drawn by script, and is driven in Chrome by
    # `test_a_template_goes_on_the_end_of_a_document_and_over_an_untouched_one`.
    assert "const TEMPLATES = " in new_page
    # Through `|tojson`, so the `<` opening every comment reaches the script block
    # as `\\u003c` rather than as markup the page's own tokeniser can read.
    assert "\\u003c!-- The raw idea" in new_page
    assert "<!-- The raw idea" not in new_page


def test_every_reference_on_the_create_form_is_offered_and_not_remembered(new_page: str):
    """owner, developers, reviewers, parent, cycle and blocked_by all point at
    something that already exists. Typed from memory a login is a typo, an id is a
    dangling reference the validator rejects after the save rather than before it,
    and a cycle number is off by one as often as it is right.

    The detail page has had the combobox since it had a form; the create page —
    the one place where everything is empty and nothing can be copied off the row
    above — was six free-text boxes."""
    for field, source in (
        ("owner", "people"),
        ("developers", "people"),
        ("reviewers", "people"),
        ("parent", "records"),
        ("cycle", "cycles"),
        ("depends_on", "records"),
    ):
        assert f'data-suggest="{source}"' in control(new_page, field), field

    # And the widget that reads them is on the page, wired to every one at once.
    assert "for (const input of document.querySelectorAll('[data-suggest]'))" in new_page
    suggestions = json.loads(
        re.search(r'<script id="suggest"[^>]*>(.*?)</script>', new_page, re.S).group(1)
    )
    assert {"people", "records", "cycles"} <= set(suggestions)
    assert [entry["value"] for entry in suggestions["people"]] == ["ann", "bo", "cy"]


def test_the_form_says_which_fields_the_chosen_status_demands(new_page: str):
    """The gates were a dict in `render.py` and nothing on screen said so: the first
    a person heard of a gate was a refusal after pressing Create.

    Marked on the label and re-marked when the status select moves, because what
    is required changes under you the moment it does."""
    facts = re.search(r'<dl id="facts">(.*?)</dl>', new_page, re.S).group(1)
    # The word is inside a `<label for>` now: a `<dt>`/`<dd>` pair is a caption to
    # a reader and two unrelated blocks of text to everything else, so the name a
    # control answers to is the label element and the mark follows it.
    marked = re.findall(
        r"<dt[^>]*><label for=\"[^\"]+\">([^<]+)</label>\s*"
        r"<span class=\"req\" hidden>required</span>",
        facts,
    )

    assert {"Owner", "Reviewers", "Start date", "PRs"} <= set(m.strip() for m in marked)
    assert "Tags" not in marked, "a field no status demands carries no mark"
    # Only in the form, and only for the status in force: the mark is toggled, and
    # a mark that could not be taken off would be an asterisk beside every field.
    assert "mark.hidden = !demanded" in new_page
    assert "form.addEventListener('change', () => markRequired(form));" in new_page
    assert "article.record:not(.editing) .req { display: none; }" in new_page


# Fill the title, then look at the Create button from three places in the form.
# `top >= 0 && bottom <= innerHeight` is *wholly* on screen, not merely
# intersecting: half a button hanging off an edge is a control somebody scrolls
# to anyway, which is the thing this is about.
_WHERE_CREATE_IS = """
// Out of the session views first, to the create form's surface-off state. A
// session is the ordinary page too since 2026-08-24, so this is belt over
// braces rather than an escape from a full-page surface — kept because the
// claim is about the plainest form there is: several screens tall, and a
// commit bar that stays reachable while you scroll it.
const LIT = ['view-edit', 'view-both', 'preview']
  .map(id => document.getElementById(id))
  .find(seg => seg && seg.getAttribute('aria-pressed') === 'true');
if (LIT) LIT.click();
const SAVE = document.getElementById('save');
const TITLE = document.querySelector('input[name=title]');
TITLE.value = 'A pitch with a shaping document in it';
TITLE.dispatchEvent(new Event('input', {bubbles: true}));
await new Promise(r => setTimeout(r, 200));
// **What scrolls, found rather than named.** It is not the document — the shell
// gives this form the box that keeps the nav and the footer in view — and since
// 2026-09-16 it is not that box either: the record page and the create form fill
// the window, and what moves is the fields column beside the writing, or
// `.panes` around the pair on a narrow one. Two rewrites of this line have named
// the wrong box already, each time reporting `screens: 1.0` about a form that
// runs off three windows — a green-looking number that means the test scrolled
// nothing. So it walks out from the fields until it finds travel.
// The claim is unchanged and so is what it is measured against: where the Save
// lands in the WINDOW, from every part of the form.
const SCROLLER = (() => {
  const start = document.querySelector('.facts') || document.querySelector('[data-fills]');
  for (let box = start; box; box = box.parentElement) {
    const how = getComputedStyle(box).overflowY;
    if ((how === 'auto' || how === 'scroll') && box.scrollHeight > box.clientHeight) return box;
  }
  return document.scrollingElement;
})();
const out = {screens: SCROLLER.scrollHeight / SCROLLER.clientHeight, at: []};
const end = SCROLLER.scrollHeight - SCROLLER.clientHeight;
// A timer and not `requestAnimationFrame`: a headless Chrome under a virtual
// clock manages two frames in three seconds, so a rAF here is a script that
// never resumes and a harness that reports nothing at all.
for (const y of [0, Math.round(end / 2), end]) {
  SCROLLER.scrollTop = y;
  await new Promise(r => setTimeout(r, 80));
  const box = SAVE.getBoundingClientRect();
  out.at.push({y: Math.round(SCROLLER.scrollTop), text: SAVE.textContent.trim(),
               on: box.height > 0 && box.top >= 0 && box.bottom <= innerHeight});
}
return out;
"""


def test_the_create_button_is_reachable_from_anywhere_in_the_form(new_page: str, tmp_path: Path):
    """The control that commits this form is on screen from every part of it — and
    since 2026-08-20 that part of the screen is the top, so that the create page
    and the detail page agree about where a Save lives. jcanton: "move the create
    bar up top too, consistency!"

    The history, because it is what decides how this has to be asked. The bar was
    once STATIC and above the title: the last thing on screen after filling a form
    in was the body box and the action was a scroll back up. The commit that fixed
    that did two things at once — moved the bar to the foot of the form AND made
    it sticky — and only the second delivered the guarantee. A bar that is on
    screen wherever you have scrolled to is as reachable from the head of a form
    as from its foot, so the edge was free and consistency spent it.

    So this asks the guarantee and not the coordinate. It used to assert that the
    bar came after `<dl id="facts">` and after the body field, which is the same
    mistake this test had already corrected once for the class name: markup order
    is how the fix was built, not what it promised.

    And the ordering assertion was actively hiding the defect. `#commitbar { top:
    0; bottom: auto }` was written for the detail page and put in `_DETAIL_STYLE`
    — which this page loads too — so the create bar had already lost `bottom: 0`
    while staying last in the markup, and was stuck to neither edge. Measured in
    Chrome at 1400x900 with the form filled in: 1178px down the page, on screen
    from nowhere near the top of it, under a green suite. Which is why the answer
    now comes from Chrome.
    """
    # Short enough that the form really is several screens: a bar that never
    # leaves a window nothing scrolls in proves nothing at all.
    got = measured_in(
        chrome(),
        new_page,
        tmp_path / "create.html",
        1400,
        _WHERE_CREATE_IS,
        height=600,
        patience=2500,
    )

    assert got["screens"] > 1.5, (
        f"the form fits in {got['screens']:.1f} windows, so there is no scroll to "
        "be caught out by and nothing below is evidence"
    )
    assert len({look["y"] for look in got["at"]}) == 3, "the page did not actually scroll"
    for look, place in zip(got["at"], ("the top", "the middle", "the end"), strict=True):
        assert look["text"] == "Create", look
        assert look["on"], f"Create is off screen from {place} of the form: {look}"

    # `.editbar` is on this page again, and this assertion is re-argued rather
    # than deleted. It used to read `'<p class="editbar">' not in new_page`,
    # which pinned the fix by the name of the bar that carried the bug; the bar
    # now holds the view switcher, which is page chrome and belongs in the same
    # place on this page as on the detail page. The argument was never about a
    # class name — it is that the button which commits this form is its own
    # control and not one of the page's — so that is what is asked.
    editbar = re.search(r'<p class="editbar">.*?</p>', new_page, re.S).group(0)
    assert 'id="save"' not in editbar and "Create" not in editbar, "the bar it replaced"


def test_the_columns_and_the_cells_agree_on_their_order(page: str):
    """They were two hand-maintained lists, index-parallel, with nothing enforcing
    it: edit one and every cell shifts a column left of where its header says it
    is. Both are emitted from one list now, and this is what says so.

    Compared with each other rather than with `_TABLE_COLUMNS`, because one column
    is conditional: `progress` is drawn only for a plan whose bodies keep a
    checklist, and this page's does not. The drift this test exists to catch is
    still caught — the two rendered lists must be identical, and every name in
    them must come from the constant in the constant's own order."""
    from openproj.render import _TABLE_COLUMNS, _TABLE_DERIVED

    headers = columns(page)
    listed = json.loads(re.search(r"const keys = (\[.*?\]);", page, re.S).group(1))
    every = [name for name, _ in _TABLE_COLUMNS]

    assert headers == listed
    assert [name for name in every if name in headers] == headers, "and in that order"
    # And every column the payload withholds an editor for is either drawn or not
    # drawn at all: a derived name that is neither withholds an editor from
    # nothing.
    assert set(_TABLE_DERIVED) - set(listed) <= {"progress"}


def test_a_column_header_is_the_label_map_s_word_for_the_field(page: str):
    """The header words were a literal list beside the central map F11 asked
    everything to go through, so `size` was headed `appetite` in one place and
    `Appetite` in the other — same words, two sources, and only one of them moves
    when the word does. Read off the rendered header rather than off the map, or
    the assertion is the map compared with itself."""
    from openproj.render import _TABLE_COLUMNS

    # Every column the table can draw has a word, including the conditional one
    # this page does not happen to be drawing.
    assert {name for name, _ in _TABLE_COLUMNS} <= set(LABELS)
    for name in columns(page):
        header = re.search(rf'<th data-col="{name}"[^>]*>(.*?)</th>', page, re.S).group(1)
        assert LABELS[name] in re.sub(r"<[^>]*>", "", header), name


def test_developers_is_a_column_and_a_filter_and_a_value(page: str, client: TestClient):
    """Three sites, and missing any one of them fails quietly rather than loudly:
    a column with no payload key renders blank on every row until somebody edits
    it, and a dropdown missing from the client-side filter changes the URL and
    filters nothing."""
    payload_json = json.loads(
        re.search(r'<script id="payload"[^>]*>(.*?)</script>', page, re.S).group(1)
    )
    row = next(iter(payload_json["rows"].values()))
    offered = re.findall(r'<div class="facet" data-field="([^"]+)"', page)
    filtered = re.search(r"const FILTERS = \[(.*?)\];", page, re.S).group(1)

    assert "developers" in columns(page)
    assert "developers" in row
    assert "developers" in offered
    assert set(offered) - {"predicate"} <= set(re.findall(r"'([^']+)'", filtered))


def test_a_status_column_sorts_the_way_work_moves(page: str):
    """Sorted as text, `done` heads the column and `shaping` sits second from
    last — the reverse of the order work moves in, for four of the five."""
    assert re.search(r"const rank = DATA\.choices\[sort\];", page)
    payload_json = json.loads(
        re.search(r'<script id="payload"[^>]*>(.*?)</script>', page, re.S).group(1)
    )

    assert payload_json["choices"]["status"] == list(STATUSES)
    assert payload_json["choices"]["priority"] == list(PRIORITIES)


# --------------------------------------------------------------------------- #
# 4. What the table says about itself
#
# The rows are drawn by the page's own JavaScript, so most of what follows reads
# the delivered stylesheet — which IS the design — or the shape of the code that
# builds a cell. Where an assertion stands in for a browser decision its
# docstring says so; every one of these was also driven in a real browser against
# both the seed corpus and the frozen one before it was written down.
# --------------------------------------------------------------------------- #


def test_a_status_is_a_chip_and_the_id_cell_holds_only_the_id(page: str):
    """The `--st-*` tokens were used by the graph and the timeline only, so the
    one view people live in was the one view with no colour language at all.

    Kind is not a chip in this table. `pitch-0c0001` already says pitch, in a
    prefix the model guarantees agrees with the kind, so the chip in the id cell
    was restating the first word of the cell it sat in — seventeen times, in the
    narrowest column on the row. The id is not boxed in its place either: it is
    monospace, which is already what marks it as a token to be cited, and a
    border round every id is the same noise wearing a different hat.

    Kind stays a facet, which is where "show me only tasks" is actually asked,
    and stays a chip on the pages where there is no id to carry it.

    One thing did join the cell since: the grip a row is dragged by. It is a
    handle and not a label — it says what can be done to the row rather than
    repeating what the row is — and it is drawn only where the row has somewhere
    to go, which is why it is asserted here rather than merely tolerated.
    """
    body = script(page)

    # Through `stClass`, which is `_status_class` in the other language: a class
    # attribute names a rule the stylesheet has, so a status nobody has heard of
    # gets the ready rung rather than putting its own text in the attribute.
    assert re.search(r'class="chip \$\{stClass\(row\.status\)\}"', body), "a status is a chip"
    assert "esc(human(row.status))" in body, "the chip carries the word, not the identifier"
    assert ".chip.st-in_progress" in page

    # The shell's hover card builds one — a card is not a cell, and on the graph
    # and the timeline the kind chip is the only thing saying which kind a node
    # is. So the claim is about the table's own script, which is the thing that
    # draws the cells.
    #
    # Carved out with `index` and not `split`. `str.split` on a separator that is
    # not in the string hands back the whole string, so a marker that is reworded
    # turns the carve into a no-op and this assertion quietly stops being about
    # the table at all; `index` raises there instead.
    #
    # And the needle is `kind-${`, which is how a kind chip is spelled in this
    # language — the shell writes ``chip(`kind-${esc(row.kind)}`)`` and a cell
    # here would write `class="chip kind-${...}"`. It was `chip kind-`, a spelling
    # that appears nowhere on the page, so the assertion could not have failed for
    # any input the page can produce, carve or no carve.
    start = body.index("// --- the hover card")
    end = body.index("function hideCard()", start) + len("function hideCard()")
    card, table_only = body[start:end], body[:start] + body[end:]
    # The sweep swept. Without it the carve is free to cut the wrong range, or the
    # card to stop building a chip, and the line below goes on passing either way.
    assert "kind-${" in card, "the card is still where a kind chip is built"
    assert "kind-${" not in table_only, "no kind chip is built for any cell of this table"
    assert re.search(
        r"""if \(key === 'id'\)\s*\n\s*return \(EDITABLE && movable\(row\) \? GRIP : ''\)"""
        r"""\s*\+ `<span class="eid">\$\{esc\(row\.id\)\}""",
        body,
    ), "and nothing is boxed in its place but the handle it is moved by"
    assert '<span class="facetname">Kind' in page, "and kind is still asked for in the facet bar"


# A pointer arriving over a title cell, and what is on screen 900ms later.
#
# Uncaught errors are collected because the failure this is written for is one,
# and because it is invisible from the outside: a listener that throws is
# reported to the console and `dispatchEvent` returns from it as though nothing
# happened, so the hover looks like it landed. What is left is a card that never
# comes — which is indistinguishable from hover intent still counting.
_HOVERED_ON_AN_EXPORT = """
const threw = [];
addEventListener('error', event => threw.push(String(event.message)));
const cell = document.querySelector('td[data-col="title"]');
const row = cell.closest('tr[data-id]');
const box = cell.getBoundingClientRect();
cell.dispatchEvent(new PointerEvent('pointerover',
  {bubbles: true, clientX: box.left + 5, clientY: box.top + 5}));
// Past `CARD_DELAY`, which is the hover intent the card is queued behind: a card
// that has not appeared 900ms after the pointer arrived is not coming.
await new Promise(done => setTimeout(done, 900));
return {threw, hidden: CARD.hidden,
        drawn: (CARD.querySelector('.card-title') || {}).textContent || '',
        hovered: DATA.rows[row.dataset.id].title};
"""


def test_hovering_a_title_on_a_rendered_file_draws_the_card(demo_page: str, tmp_path: Path):
    """The export's card, asked for the way a reader asks for it: by moving a
    pointer onto a title.

    It had been dead on every rendered table. `let MOVING = null` was declared
    inside the `editable` branch while the `pointerover` listener that reads it
    sits outside, so the export — `render_table(index)`, which is what `export.py`
    writes — threw `ReferenceError: MOVING is not defined` inside the listener on
    every hover and never reached `queueCard`. That is the page with no server to
    ask for a document, which makes the card the only thing on it that says what a
    row is about.

    `tests/test_card.py` has a test of the same page called
    `test_a_rendered_file_draws_a_card_with_no_server_to_ask`, and it passed
    throughout. It calls `showCard(DATA.rows[id], …)` directly in the node shim —
    so it asks what the card DRAWS when it is opened, and nothing in this file or
    that one ever asked what OPENS it. The listener is the only code that reads
    `MOVING`, and no test entered it.

    So the gesture is the test: a real `pointerover` at a real cell's real
    coordinates, in Chrome, with the console read back. A shim has no layout to
    dispatch at and reports nothing a listener throws.
    """
    # This is the export and not the served page, which is the whole subject: a
    # served page declares `MOVING` and has always drawn its card.
    assert "data-body-url" not in demo_page, "this fixture is not the no-server render"

    got = measured_in(
        chrome(),
        demo_page,
        tmp_path / "exportcard.html",
        1200,
        _HOVERED_ON_AN_EXPORT,
        # Over the 900ms the script itself waits. Under it the harness reads the
        # placeholder and the test reports nothing at all, which looks exactly
        # like the card never coming up — the failure it is written for.
        patience=2000,
    )

    assert got["threw"] == [], f"the hover threw: {got['threw']}"
    assert got["hidden"] is False, "no card was drawn by hovering a title on a rendered file"
    assert got["drawn"] == got["hovered"], (
        f"the card is titled {got['drawn']!r} over a row titled {got['hovered']!r}"
    )


def test_no_kind_is_given_a_rule_of_its_own(page: str):
    """One rule per kind and every one of them the same rule, so none can drift.
    What it resolves to on each chip is
    `test_cascade.test_every_kind_chip_is_the_same_shape`.

    It was one selector naming three kinds, which is the same claim while the
    ladder has three rungs and a chip with no border at all the moment it has
    four — `product` arrived as exactly that. The rules are written by a loop
    over the ladder now, so the claim is that they are identical rather than that
    there is one of them.
    """
    from openproj.model import KIND_NAMES

    rules = re.findall(r"\.chip\.kind-(\w+) \{([^}]*)\}", page)
    assert [kind for kind, _ in rules] == list(KIND_NAMES), rules
    assert len({body.strip() for _, body in rules}) == 1, (
        f"the kinds are drawn {len({b.strip() for _, b in rules})} different ways: {rules}"
    )


def test_every_identifier_a_filter_offers_is_shown_as_a_word(page: str):
    """`in_progress` and `missing_required_fields` are storage, not English, and
    the filter holding the second was labelled STATE — a word from nowhere in the
    domain. The option's value stays the identifier because that is what the
    client-side filter compares against; only the text a person reads changes."""
    # The facet's values are checkboxes now, each labelled with the word rather
    # than the identifier — the claim is about `in_progress` never reaching a
    # reader, not about the tag it is drawn in.
    assert '<input type="checkbox" value="in_progress">In progress</label>' in page
    assert '<input type="checkbox" value="missing_required_fields">Has a problem</label>' in page
    assert '<span class="facetname">Flags' in page
    assert '<span class="facetname">state' not in page

    # Including inside the editor a double-click opens, or picking "In progress"
    # from a cell would write the label back into the corpus. Both go through
    # `esc` — the closed set is a closed set today, and a rule with an exception
    # in it is a rule nobody applies to the next line.
    # That editor is the app's picker now, and its rows are the shell's: the
    # identifier is each row's `data-value` and the word is all it says.
    assert "cell.append(rungPicker(field, was, FIELD_LABELS[field] || field, closed));" in (
        script(page)
    )
    rows = {
        one.attrs["data-value"]: one.text
        for one in elements(page)
        if one.tag == "li" and one.attrs.get("role") == "option" and "data-value" in one.attrs
    }
    # A status row is its glyph and its word; a priority row's meter is a drawing.
    assert rows["in_progress"] == STATUS_GLYPH["in_progress"] + "In progress", rows
    assert rows["very_high"] == "Very high", rows


def test_the_blocking_count_is_a_link_that_pluralises_and_mutes_at_zero(page: str):
    """ "1 blocking problems" was not a link, never pluralised, and was drawn in
    the danger colour at zero — a number that cannot be acted on, shouting.

    It links at the predicate that means exactly what it counts, so the rows you
    land on are the rows the number counted.
    """
    assert re.search(r'<a id="blockers"[^>]*href="\?predicate=has_blocker"', page, re.S)
    assert re.search(r'id="blocker-count">\d+<', page), "the count is the element's own text"
    # Muted from the SERVER as well as from the script, since the fragment is
    # shared with two views whose scripts never write this: a page that is right
    # only once its JavaScript has run is a page that is wrong for a moment.
    # This corpus HAS a blocking problem, so the class must be absent here — and
    # present on a plan that has none, which is the half a fixture cannot show.
    assert 'class="none"' not in page.split('id="blockers"')[1][:60], (
        "the link is muted over a plan that has a blocking problem in it"
    )
    from openproj.render.controls import _summary_html

    quiet = str(_summary_html(build_index([], Config(), date(2026, 8, 17)), 0))
    assert '<a id="blockers" class="none"' in quiet, quiet

    body = script(page)
    assert "blocking problem${BLOCKERS === 1 ? '' : 's'}" in body
    assert "classList.toggle('none', BLOCKERS === 0)" in body
    assert "#blockers.none { color: var(--muted); }" in page
    assert "#blockers { color: var(--sev-blocker);" in page


def test_the_blocking_count_names_the_population_its_link_opens():
    """ "5 blocking problems" opening a table of 2 rows is the exact way a count
    stops being trusted, and it is what this said.

    The number counts *problems*; `?predicate=has_blocker` matches *records*, and
    one record can carry three of them. So both numbers are on the label and the
    second one is the promise the link has to keep.
    """
    from openproj.model import Config, Task
    from openproj.render import render_table

    # Two records, five blockers between them: ready needs an owner, a reviewer
    # and an effort, and one of the three is filled in on the second.
    nameless = Task(id="task-000001", kind="task", title="Ready and nameless", status="ready")
    fine = Task(
        id="task-000002",
        kind="task",
        title="Fine",
        status="ready",
        owner="ann",
        reviewers=["bo"],
        person_weeks=1,
    )
    half = Task(id="task-000003", kind="task", title="Half named", status="ready", owner="ann")
    index = build_index([nameless, fine, half], Config(), date(2026, 8, 17))

    problems = [p for p in index.problems if p.severity == "blocker"]
    records = {p.record_id for p in problems}
    assert len(problems) == 5 and len(records) == 2, "the two numbers must differ"

    page = render_table(index)
    payload = json.loads(re.search(r'id="payload"[^>]*>(.*?)</script>', page, re.S).group(1))
    matched = {i for i, row in payload["rows"].items() if "has_blocker" in row["predicates"]}

    assert matched == records, "the filter is the population the label names"
    assert f'id="blocker-count">{len(problems)}<' in page
    assert f">blocking problems on {len(matched)} records</span>" in page

    # And the script rebuilds the same sentence after a save, off the same pass
    # that decides the predicate.
    body = script(page)
    assert (
        "BLOCKED = Object.values(TROUBLE).filter(severity => severity === 'blocker').length;"
        in body
    )
    assert "on ${BLOCKED} ` +" in body


def test_a_title_somebody_typed_never_becomes_markup():
    """`<`, `&` and a quote are ordinary characters in a title, and each of them
    ends something in HTML.

    Every cell is built by string concatenation out of the payload and every field
    went in raw — sitting beside timeline code that escapes exactly the same data,
    which is one plan and two levels of care. Two ways in, so two assertions: the
    block the payload travels in, and the cell the script builds out of it.
    """
    from openproj.model import Config, Task
    from openproj.render import render_table

    hostile = 'Fix <b>&"the" </script><img src=x> seam'
    record = Task(
        id="task-000001",
        kind="task",
        title=hostile,
        owner='a"b',
        person_weeks=1,
        tags=["<i>one", "two&three"],
        prs=["kilnlab/kiln4py#1"],
    )
    index = build_index([record], Config(), date(2026, 8, 17))
    # `may_write`, because the editor is a way in too.
    page = render_table(index, base_commit="0" * 40, may_write=True)

    # The payload. `json.dumps` leaves `<` alone, so `</script>` in a title closed
    # the block it was travelling in and everything after it became live markup.
    raw = re.search(r'<script id="payload"[^>]*>(.*?)</script>', page, re.S).group(1)
    assert json.loads(raw)["rows"]["task-000001"]["title"] == hostile, "and reads back whole"
    assert "<" not in raw and ">" not in raw, "escaped as \\u003c, which is still JSON"

    # The cells. Every interpolation of stored text goes through the one helper,
    # which escapes the same four characters the timeline's does.
    body = script(page)
    assert "const esc = value => String(value ?? '').replace(/[&<>\"]/g," in body
    assert "attr(" not in body, "one helper for cells and attributes, not two standards"
    for interpolation in (
        "${esc(row.title)}",  # the title cell, which is also a link
        "${esc(row.id)}",  # and the href it is a link to
        "return esc(stored(row, key));",  # owner, developers, reviewers, dates
        "${esc(human(row.status))}",  # the kind is no longer drawn in any cell
        "${esc(named || ref)}",  # a PR reference, repo and number both, in the title
        "${esc(text)}",  # and the number, or the reference as written, on the link
        "${esc(was)}",  # and the value the editor opens with
    ):
        assert interpolation in body, interpolation
    assert "clamped((value || []).map(esc), 'tag', 'tags')" in body

    # Nothing typed reaches the page as markup by either route.
    assert "<b>&" not in page and "<i>one" not in page


def test_a_problem_marks_the_row_and_the_cell_that_caused_it(page: str):
    """The reason a row is a problem lived in a native `title` on the `<tr>`, and
    a table is not a thing anybody hovers to find out.

    A field the table really has no column for — `parent`, which the tree draws
    instead of a column — still has to be findable, so its complaint falls to the
    id cell. A glyph on a column nobody can see is a row that says something is
    wrong and will not say what.

    The routing itself is asserted where it happens, by driving the script over a
    corpus that carries the problems:
    `test_a_complaint_about_a_date_lands_on_the_date_cell`. What is checked here
    is that the map is SHIPPED rather than written out in JavaScript — the two
    hand-written halves of one mapping are what left the Start and End columns
    unreachable — and that the fallback under it is still the id cell.
    """
    body = script(page)

    assert "'sev-row-' + SEV_CLASS[worst]" in body, "the row carries its worst severity"
    assert "sev-cell-' + SEV_CLASS[mark.severity]" in body
    glyph = r'class="sev-mark sev-mark-\$\{SEV_CLASS\[mark\.severity\]\}" role="img"'
    assert re.search(glyph, body)
    assert 'aria-label="${esc(note)}"' in body, "the glyph's name is the message"
    assert re.search(r"const MARK_COLUMN = \{\"", body), "the map is data, not a literal"
    assert "keys.includes(problem.field) ? problem.field : 'id'" in body


def test_an_empty_table_says_which_of_the_three_empties_it_is(page: str):
    """Filtered to nothing, an empty plan and a payload that did not survive the
    trip all rendered as a header row over a void, which reads as a broken app
    whichever one it is — and each wants something different done about it.

    The message goes inside the tbody: an empty table with its explanation
    somewhere else is still a header row over a void.
    """
    body = script(page)

    assert "'No record matches these filters.'" in body
    assert "'This plan has no records yet.'" in body
    assert "'The plan could not be loaded.'" in body
    assert re.search(r'<tr class="nothing"><td colspan=', body), "inside the body, not beside it"
    # The load failure is a real state, not a comment: the payload is parsed
    # defensively and the page keeps working with nothing in it.
    assert re.search(r"try \{\s*DATA = JSON\.parse", body)
    assert "const LOADED = DATA !== null;" in body


def test_clearing_the_filters_is_a_button_and_never_a_form_field(page: str):
    """`test_the_static_export_offers_no_editing_at_all` asserts a rendered file
    has no named control at all, so a Clear that posted a `name=` would make the
    export claim to be editable. It is also not a tenth dropdown: it appears only
    where the emptiness it explains is."""
    body = script(page)

    assert 'id="clear-filters"' in body
    bar = re.search(r'<div id="controls">.*?</div>\s*</div>', page, re.S).group(0)
    assert "clear-filters" not in bar
    assert 'name="clear' not in page
    # The sort is not a filter: losing the column you sorted by would be a second
    # surprise on top of the one you were undoing.
    cleared = (
        r"for \(const field of \[\.\.\.FILTERS, \.\.\.onPage, 'predicate', 'q'\]\)"
        r" params\.delete"
    )
    assert re.search(cleared, body)
    # And every control the page draws, not only the record fields: the people
    # page filters by role, which is not a field of a record and was left set.
    assert "document.querySelectorAll('.facet[data-field]')]\n    .map(facet" in body


def test_a_sortable_header_is_a_button_that_says_which_way_it_sorts(page: str):
    """`th` had no role, no `aria-sort` and nothing to tab to, so sorting was
    mouse-only and the direction was invisible — the same column looked identical
    sorted either way.

    The listener stays on the header so a click anywhere in the cell still sorts;
    the button's Enter and Space arrive there by bubbling. Proxy for a browser
    pressing Enter on a focused header.
    """
    headers = re.findall(r"<th(\s[^>]*)?>(.*?)</th>", page, re.S)
    sortable = [(tag, inner) for tag, inner in headers if "data-sort" in (tag or "")]

    # Thirteen: the fixture's pitch has tasks under it, so it has progress to
    # report and the column is drawn. A plan with neither tasks nor a checklist
    # anywhere would have twelve — see `_columns_for`.
    assert len(sortable) == 13, "every column but prs and tags sorts"
    for tag, inner in sortable:
        assert 'aria-sort="none"' in tag, tag
        assert "<button type=" in inner, inner
        assert 'class="dir"' in inner, "somewhere to draw the direction"

    body = script(page)
    announced = "th.setAttribute('aria-sort', here ? (descending ? 'descending' : 'ascending')"
    assert announced in body
    assert re.search(r"\.dir'\)\.textContent = here \? \(descending \? '▾' : '▴'\) : ''", body)


def test_the_header_and_the_two_identity_columns_stay_put(page: str):
    """A ~1670px table scrolled right is fourteen columns of values belonging to
    nobody, and scrolled down it is fourteen columns with no names.

    Both need a ground of their own and a layer above the cells passing under
    them, and the header needs a bounded container to be sticky inside at all —
    a container the height of its own content gives `top: 0` nothing to hold
    against.
    """
    # The container is bounded by the room the window has left, which the shell
    # measures. It used to be `100vh - 15rem`, a hand-count of the stack above the
    # rows written down as a constant — and the count had already been wrong once,
    # when the page gained a heading and the box ran off the bottom of the window.
    # What that bound actually produces is checked in a browser, by
    # `test_render.test_the_box_each_view_fills_stops_where_the_window_does`.
    assert "max-height: var(--room)" in page, "the body scrolls in the container"
    assert '<div class="table-scroll carded" data-fills>' in page, (
        "and the shell is told which box that is"
    )
    assert "thead th {\n  position: sticky; top: 0; z-index: 3; background: var(--surface);" in page
    assert '[data-col="id"] { position: sticky; left: 0; z-index: 1;' in page
    assert '[data-col="title"] { position: sticky; left: var(--sticky-1, 0px); z-index: 1;' in page
    assert 'thead [data-col="id"], thead [data-col="title"] { z-index: 4; }' in page
    # A collapsed border is not painted on a sticky cell; the row scrolls over it.
    assert "box-shadow: inset 0 -1px 0 var(--line);" in page

    body = script(page)
    assert "table.style.setProperty('--sticky-1'" in body, (
        "the second column begins where the first ends, and that width is dragged"
    )


def test_the_narrow_layout_drops_the_columns_that_are_lookups(page: str):
    """Fourteen columns below the width the fit needs means fourteen columns too
    narrow to read; the three that go are reachable on the detail page and still
    filterable above.

    *Which* width that is is not written in the stylesheet any more. It was
    `@media (max-width: 1100px)` while the floors below put the fourteen-column
    minimum at 1354px, so every window from 1101 to 1393 kept all fourteen
    columns and scrolled sideways — 293px of it at the low end. Two numbers that
    have to agree, one in CSS and one in JavaScript. Now the fit measures it.
    """
    # The served stylesheet with its comments taken out — the comments say what
    # the breakpoint was and why it went, and a search that reads them is a search
    # that cannot tell a rule from an explanation of one.
    styles = re.sub(
        r"/\*.*?\*/", "", "".join(re.findall(r"<style>(.*?)</style>", page, re.S)), flags=re.S
    )
    # **Not "no `@media (max-width` anywhere on this page", which is what this
    # asked before.** That was a proxy that happened to hold, and it broke the
    # day a rule about something else needed one: the sheet carrying the suggest
    # list also carries the editor toolbar, and the toolbar has a narrow-window
    # rule for a bar this page never draws. The claim is about the TABLE — that
    # nothing decides its layout from a width written in CSS — so it is asked
    # about the table's own selectors, inside every at-rule on the page.
    # Brace-matched through `cascade._blocks`, because a non-greedy regex for a
    # media block stops at the first rule inside it and would miss the second.
    from cascade import _blocks

    for prelude, body in _blocks(styles):
        # A WIDTH query, which is what this is about. The claim is that nothing
        # decides the table's layout from a width written in CSS — the breakpoint
        # that drifted was `@media (max-width: 1100px)` against floors that put
        # the real minimum at 1354. `@media (hover: hover)` is not that: it asks
        # what kind of pointer the reader has, which is a fact no arithmetic here
        # can measure and no fit can disagree with. The row wash lives in one, on
        # `td`, and refusing it here would be this test enforcing its own name
        # rather than its reason.
        if not prelude.startswith("@media") or "width" not in prelude:
            continue
        # The card list's query, and the one width query that MAY name the
        # table: on a phone the rows are cards and the fit stands down, and it
        # stands down on `CARDS = matchMedia(env.PHONE)` — the same string this
        # block is written under, asserted below. A breakpoint and a fit that read
        # one query cannot drift from each other, which is the whole of what this
        # test exists to prevent.
        if prelude == f"@media {PHONE}":
            continue
        for rule in body.split("}"):
            # `.unfitted` is the one table selector a width query may carry, and
            # it is allowed because of what the class MEANS: these are the four
            # tables with no measured fit — the records list, the roles table and
            # the cycle's two — which on a phone size to their content and scroll
            # rather than wrapping. `#rows` is the fitted one and is excluded by
            # the class, not by this test; the drift this guards against is a
            # typed width deciding what the FIT decides, and a rule that cannot
            # apply to the fitted table cannot drift from it.
            if ".unfitted" in rule:
                continue
            assert not re.search(r"\.shed-|data-col|--sticky|\btable\b|\bt[hd]\b", rule), (
                f"the breakpoint that drifted is back, inside `{prelude}`: {rule.strip()[:160]}"
            )
    rule = re.search(r"\n(\.shed-.*?) \{ display: none; \}", styles, re.S).group(1)
    for column in _shed(page):
        assert f'.shed-{column} [data-col="{column}"]' in rule, column

    body = script(page)
    assert f"const CARDS = matchMedia({json.dumps(PHONE)});" in body, (
        "the fit stands down on the query the card list is written under"
    )
    assert "SHED.forEach(key => table.classList.toggle(shedClass(key), !kept.has(key)));" in body
    assert "const drawn = drawnColumns(natural, keys, room);" in body, (
        "the fit decides it, from the same floors it fits by"
    )
    # Every cell declares its column, or the rule above would have to count them.
    assert 'return `<td data-col="${key}"' in body
    # A dropped column is not part of the table's width, or the table is set
    # wider than the columns it draws.
    assert "if (th.offsetParent === null) { th.style.width = ''; return; }" in body
    # A shed column measures zero, and what it *would* need is how the fit
    # decides whether to draw it again — so it is measured with the classes off.
    assert "table.classList.remove(...SHED.map(shedClass));" in body


# Every window the audit walked, plus the two edges of the drift it found: 1101
# was 293px of sideways scroll and 1393 was one pixel of it.
@pytest.mark.parametrize(
    "room",
    [900, 1050, 1091, 1100, 1101, 1280, 1353, 1354, 1366, 1393, 1440, 1500, 1600, 1920, 2560],
)
def test_no_window_leaves_the_table_scrolling_sideways_by_choice(page: str, room: int):
    """The fit and the shedding are one number now, so this is the check that the
    number is right at every window rather than at the one it was written for.

    Below the minimum of the last layout there is nothing left to shed and the
    table scrolls, which is honest — but it may only scroll by exactly the
    shortfall, never by a column it could have dropped.
    """
    keys = [column for column, _ in _TABLE_COLUMNS]
    # `_lookups` and not `_shed`: the last layout the FIT arrives at is the one
    # with every lookup gone, and the id is still in it. The id leaves on the
    # frozen pair's rule instead, below about 558px of room — under every window
    # this test walks, and a different claim from the one it is making.
    last = [key for key in keys if key not in _lookups(page)]
    minimum, reduced = _minimum(page, keys, room), _minimum(page, last, room)
    assert reduced < minimum, "shedding a column has to buy room"

    drawn = _drawn(page, keys, room)
    total = sum(_fit(page, [MEASURED[key] for key in drawn], drawn, room))

    if room >= reduced:
        assert total <= room, (
            f"{room}px draws {len(drawn)} columns in {total}px: {total - room}px of "
            f"sideways scroll, with a full minimum of {minimum} and a shed-down "
            f"minimum of {reduced}"
        )
    else:
        assert drawn == last, "and everything that can go has gone"
        assert total == reduced, "and at its narrowest it is exactly its own minimum"


def test_a_column_goes_only_when_the_one_before_it_was_not_enough(page: str):
    """The three do not go together. At 1354px the table would give up a fifth of
    what it says to buy 300px it needs 112 of — and every window in that band
    kept all fourteen columns and scrolled before this was measured at all.

    So each of them goes at its own width, in the stated order, and each of those
    widths is the width at which the layout above it stopped fitting.
    """
    keys = [column for column, _ in _TABLE_COLUMNS]

    kept = list(keys)
    for column in _lookups(page):
        # One pixel below what this layout needs is where the next column goes.
        edge = _minimum(page, kept, 10_000)
        assert _drawn(page, keys, edge) == kept, f"{column} goes too early"
        kept = [key for key in kept if key != column]
        assert _drawn(page, keys, edge - 1) == kept, f"{column} goes too late"

    # **The id is not in that walk and must not be**, which is the half of this
    # test that is about the rule rather than the order. It goes when the FROZEN
    # pair would leave under a third of the box to scroll into — a question about
    # the window and not about whether the table fits — so it is still drawn one
    # pixel below the last lookup's edge, where every column that goes by fitting
    # has already gone.
    assert "id" in _drawn(page, keys, _minimum(page, kept, 10_000) - 1), (
        "the id sheds on the fitting rule, so it goes at a width that says nothing "
        "about what the frozen pair leaves"
    )
    # And it does go, on its own rule, at a phone.
    assert _drawn(page, keys, 320) == [key for key in kept if key != "id"]


def test_the_tags_cell_is_one_line_with_the_rest_behind_a_count(page: str):
    """Five tags wrapped to five lines and every row on screen grew to match, so
    the column with the least in it set the height of the table.

    The count is exact rather than "however many did not fit": one tag is shown
    and `+N` is the number you cannot see. No row padding changes anywhere — this
    is about removing height, not adding it.
    """
    assert "td.clamp { white-space: nowrap; overflow: hidden; }" in page
    assert "td.clamp .rest { display: none; }" in page
    assert "td.clamp.open .rest { display: inline; }" in page
    assert "padding: .3rem .5rem" in page, "the row keeps the padding it had"
    # The badge is still there when the cell is open, because it is what closes it
    # again. `td.clamp.open .more { display: none; }` is what made the reveal
    # one-way: there was nothing left to click.
    assert 'td.clamp .more::before { content: "+"; }' in page
    assert 'td.clamp.open .more::before { content: "−"; }' in page
    assert "td.clamp.open .more { display: none; }" not in page

    body = script(page)
    assert "const expand = `Show ${rest.length} more ${word}`;" in body, (
        "the reveal has a name, not only a plus sign"
    )
    assert 'data-collapse="Show ${rest.length} fewer ${word}"' in body, (
        "and the name changes with the state, because a control says what it will do"
    )
    # Both list columns, because fixing tags alone only moved the problem one
    # column left: a task with three merged PRs stood 128px tall beside a 50px row.
    assert "clamped((value || []).map(esc), 'tag', 'tags')" in body
    assert "clamped((value || []).map(prLink), 'pull request', 'pull requests')" in body
    # Every list column, not three of four: developers and reviewers were the last
    # that wrapped, and they were most of the height left in the table.
    assert "clamped((value || []).map(esc), 'person', 'people')" in body
    assert "CLAMPED.has(key) ? 'clamp' : ''" in body
    # `toggle`, not `add`, and one function both controls go through.
    assert "td.classList.toggle('open', open);" in body
    assert "more.closest('td').classList.add('open')" not in body
    # It is a control inside an editable cell, so it must not also open the editor.
    assert "event.target.closest('button.more')) return;" in body


# One cell, drawn by the page's own `cell()` against a row the test hands it, with
# the title attribute read back off the markup it produced.
#
# The tooltip is assembled from three sources — a validation problem, the hidden
# values, the editor's instruction — and only the last of them is a literal
# anywhere in the file. Greping for a string would say nothing about what the
# other two do to it, or about which order they come out in, which is the whole of
# what was asked for.
_TIP = """
(() => {
  const rows = ROWS;
  MARKS = MARKED;
  return rows.map(row => {
    const html = cell(row, KEY);
    const found = /title="([^"]*)"/.exec(html);
    return found ? found[1] : null;
  });
})()
"""


def _tips(page: str, rows: list[dict], key: str, marks: dict | None = None) -> list[str]:
    from test_injection import run_js

    answer = run_js(
        page,
        _TIP.replace("ROWS", json.dumps(rows))
        .replace("MARKED", json.dumps(marks or {}))
        .replace("KEY", json.dumps(key)),
    )
    # The shim is not a browser and some of the page's script does not survive it,
    # so `errors` is never empty and asserting on it would be asserting on the
    # shim. What is checked instead is that `cell()` itself ran to the end for
    # every row: an expression that threw comes back with no value at all, and a
    # test reading tooltips out of `None` is a test that cannot fail.
    assert isinstance(answer["value"], list) and len(answer["value"]) == len(rows), answer
    # The `title` came out of markup, so it is escaped: it is compared here as the
    # browser would read it, which is also the only way `&amp;` in a tag is
    # distinguishable from a tooltip that escaped twice.
    return [None if tip is None else unescape(tip) for tip in answer["value"]]


def test_a_clamped_cell_says_what_it_is_hiding_before_it_says_how_to_edit_it(page: str):
    """Four columns draw one value and a `+N`, and the only way to read the rest
    was to click the badge — while hovering the cell answered a question nobody
    had asked: "Double-click to edit developers".

    So the hidden values go first and the instruction under them, and a cell that
    is hiding nothing gets no extra line at all — every tooltip in the table
    growing a redundant sentence is how a tooltip stops being read.
    """
    one, two, none = _tips(
        page,
        [
            {"id": "task-000001", "developers": ["merganserly", "nightjarelli"]},
            {"id": "task-000002", "developers": ["Oxpeckerly", "nightjarelli", "jackdawrie"]},
            {"id": "task-000003", "developers": ["sanderlingly"]},
        ],
        "developers",
    )
    assert one == "+1 more: nightjarelli\nDouble-click to edit developers"
    assert two == "+2 more: nightjarelli, jackdawrie\nDouble-click to edit developers"
    assert none == "Double-click to edit developers", "nothing is hidden, so nothing is revealed"

    # A `title` takes newlines and this is two lines, not a run-on sentence: the
    # answer and the instruction are different kinds of thing.
    assert one.count("\n") == 1

    # Every clamped column, not the one it was reported on. `prs` reveals the whole
    # reference and not the `#2211` the cell draws — the cell drops the repository
    # because it never varies, and a tooltip has room to say which one it is.
    tags, prs, reviewers = (
        _tips(page, [{"id": "task-000001", "tags": ["ci", "hearth", "port"]}], "tags")[0],
        _tips(
            page, [{"id": "task-000001", "prs": ["kilnlab/kiln4py#1", "kilnlab/kiln4py#2"]}], "prs"
        )[0],
        _tips(page, [{"id": "task-000001", "reviewers": ["a", "b"]}], "reviewers")[0],
    )
    assert tags.startswith("+2 more: hearth, port\n")
    assert prs.startswith("+1 more: kilnlab/kiln4py#2\n")
    assert reviewers.startswith("+1 more: b\n")

    # And a column that clamps nothing is untouched, or the change is not "reveal
    # what is hidden", it is "put a sentence on every cell".
    plain = _tips(page, [{"id": "task-000001", "owner": "jackdawrie"}], "owner")[0]
    assert plain == "Double-click to edit owner"


def test_a_problem_still_comes_first_and_a_long_list_is_capped(page: str):
    """Two things the reveal line must not break.

    A validation problem is the most important thing a cell can say, so it stays
    first — but it no longer *replaces* what is under it, which used to leave a
    cell carrying both a blocker and a `+2` answering neither "who are the other
    two" nor "how do I fix this". The fix for most of these is to edit the cell the
    sentence is sitting on.

    And a native tooltip has no scrollbar. Sixty tags in one is a wall of text with
    the instruction lost at the bottom of it, so the line is capped at what reads
    as a line and says how many it did not print.
    """
    marks = {
        "task-000001": {"developers": {"severity": "blocker", "messages": ["nobody is on this"]}}
    }
    tip = _tips(page, [{"id": "task-000001", "developers": ["a", "b"]}], "developers", marks)[0]
    assert tip == "nobody is on this\n+1 more: b\nDouble-click to edit developers"

    many = [f"tag-{n:02d}" for n in range(60)]
    capped = _tips(page, [{"id": "task-000001", "tags": many}], "tags")[0]
    reveal = capped.split("\n")[0]
    assert reveal.startswith("+59 more: tag-01, tag-02, "), reveal
    assert len(reveal) < 220, f"{len(reveal)} characters is a paragraph, not a line: {reveal}"
    # The count is of everything hidden and the tail is of what would not fit, so
    # the two together account for every value: 59 hidden, 22 printed, 37 not.
    printed = reveal.split(": ", 1)[1].split(" … and ")[0].split(", ")
    assert reveal.endswith(f"… and {59 - len(printed)} not shown"), reveal
    # One value, however long, always prints: a lone sixty-character login coming
    # back as "+1 more: … and 1 not shown" would be a cell hiding its own answer.
    single = _tips(page, [{"id": "task-000001", "tags": ["x", "y" * 400]}], "tags")[0]
    assert single.startswith("+1 more: " + "y" * 400 + "\n")


def test_the_reveal_line_cannot_smuggle_markup_into_the_cell(page: str):
    """The tooltip is a second seam over stored text — a tag, a login and a PR
    reference are all sentences somebody typed — and it is built by string
    concatenation into an attribute. `"` ends the attribute it sits in.
    """
    from test_injection import assert_clean, run_js

    hostile = ["ok", '" onmouseover="alert(1)', "<img src=x onerror=alert(1)>"]
    written = run_js(page, f"cell({{id: 'task-000001', tags: {json.dumps(hostile)}}}, 'tags')")[
        "value"
    ]
    # The raw markup, judged by the same census every other seam on the page gets:
    # what matters is what a browser parses, not what the string looks like here.
    assert_clean(written, f"the clamped cell's tooltip: {written[:200]}")
    # And the values are in there rather than dropped. Escaping that lost them
    # would pass the census above while answering nothing — which is the failure
    # mode a census cannot see.
    assert unescape(re.search(r'title="([^"]*)"', written).group(1)) == (
        '+2 more: " onmouseover="alert(1), <img src=x onerror=alert(1)>\nDouble-click to edit tags'
    )


def test_an_editable_cell_shows_it_and_a_derived_one_says_why_not(page: str):
    """Editable and computed cells were identical, and the only affordance on the
    page was a 12px hint at the top of it. A derived cell that silently swallows a
    double-click is indistinguishable from a cell that is broken."""
    assert "td.edit { cursor: cell; }" in page
    assert "td.edit:hover { background: var(--surface-2);" in page

    body = script(page)
    assert "'Double-click to edit ' + named" in body, "and a description, not only a colour"
    # Shipped from `_TABLE_WHY`, whose keys ARE `_TABLE_DERIVED`. Written out again
    # in the script, a fifth derived column would arrive with no class and refuse
    # with `undefined` — a cell that will not be edited and will not say why.
    from openproj.render import _TABLE_DERIVED

    why = json.loads(re.search(r"const WHY = (\{.*?\});", body, re.S).group(1))
    assert set(why) == set(_TABLE_DERIVED)
    assert all(sentence.strip() for sentence in why.values())
    # Through `whyOf` and not out of `WHY` directly, because one column's answer
    # is a fact about the ROW: a size cell over a record with tasks under it
    # draws what they occupy, and the reason it cannot be edited is the
    # comparison that cell is making. Four things read the answer — is this a
    # control, is it drawn derived, what does a double-click say, does the
    # keyboard stop here — and a fifth answer only some of them knew about is how
    # a cell ends up looking editable and refusing to open.
    assert "function whyOf(row, key) {" in body
    assert "  const rollup = rollupOn(row, key);" in body
    assert "  return rollup ? rollup.why : (WHY[key] || '');" in body
    assert 'data-why="${esc(why)}"' in body
    # Through `announce`, so the refusal reaches somebody who cannot see the bar
    # it is drawn in — and from Enter as well as from a double-click. The
    # sentence is a parameter now, because a row refusing to hold another one is
    # the same event with a sentence that belongs to the pair rather than the
    # cell; a cell asked without one still answers with its own.
    assert "function refuse(cell, why) {\n  announce(why || cell.dataset.why);" in body
    assert "if (computed) refuse(computed);" in body


def test_the_page_never_reports_its_own_write_to_itself(page: str, client: TestClient):
    """`mine` was decided by the record in the URL, which the table has none of,
    so every save from this page came back as "The plan changed" one keystroke
    after making it — and a banner that fires on your own typing is wallpaper.

    The commit is the handshake: the sha the PATCH returned is the sha announced.
    The write is declared *before* it is sent because the server announces to the
    stream before it answers the request, so the news can arrive first.
    """
    body = script(page)

    assert "dispatchEvent(new Event('openproj:writing'));" in body
    assert "dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));" in body
    assert "committed = answer.commit;" in body
    # Announced even when refused, or one 409 holds every later event forever.
    assert re.search(r"\} finally \{.*?openproj:wrote", body, re.S)

    assert "window.SHOWING = Object.keys(DATA.rows);" in body, (
        "the table has no id in its URL, so it says what it is looking at"
    )

    shell = script(client.get(f"/detail/{TASK}").text)
    assert "if (movedOurs.has(commit)) return;" in shell
    assert "if (movedWriting) movedHeld.push(message); else showMoved(message);" in shell
    # The shell's *reader*, which passed while nothing on the detail page ever set
    # it. The writer is asserted where it lives, in test_web.
    assert "const showing = window.SHOWING || (here ? [here] : []);" in shell


def test_a_write_refreshes_the_count_and_the_markers_in_place(page: str):
    """The validator runs on the server, so what a save did to the problems is not
    something the page can work out — it left the count and the row markers stale
    until somebody reloaded, which is exactly when a count stops being read.

    The problems are re-read after every save, and the ROWS only after one that
    moved a field a span is derived from — `DERIVES_DATES`, asked of everything
    being written. Dates are a forecast otherwise, and re-forecasting under
    somebody who is mid-edit is worse than being one reload behind.
    """
    body = script(page)

    assert "await fetch('/api/index.json')" in body
    assert "regroup((await response.json()).problems);" in body
    assert re.search(r"await refreshProblems\(\);\s*\n\s*draw\(\);", body)
    assert "/healthz" not in body, "re-reading HEAD before a save discards the collision"


def test_the_grouping_of_problems_is_written_once(page: str):
    """The payload carries the flat list the validator produced, not a copy
    stapled to every row. Grouped on the server as well, the table would have had
    two aggregations — one rendered into the rows and one rebuilt after each save
    — and only the first would ever have been tested."""
    carried = payload(page)

    assert isinstance(carried["problems"], list)
    # `drawn` beside `message`: one sentence in the two forms its two kinds of
    # reader need — ISO for `/api/index.json` and the terminal, day-first for the
    # cell marks this page hangs on a table whose Start and End columns are drawn
    # that way. The script reads `drawn`, so its absence would be a mark saying
    # `undefined`.
    assert {"severity", "record_id", "field", "message", "drawn"} <= set(carried["problems"][0])
    assert "problems" not in next(iter(carried["rows"].values())), "one list, not one per row"
    # The two predicates that read the problem list are recomputed with it.
    assert "row.predicates.push('missing_required_fields');" in script(page)
    assert "row.predicates.push('has_blocker');" in script(page)


# --------------------------------------------------------------------------- #
# Reaching the grid without a mouse
# --------------------------------------------------------------------------- #


def test_a_cell_can_be_edited_without_a_mouse(page: str):
    """The app's primary editing surface was double-click-only, so half the room
    could not change a single field on it.

    One tab stop for the whole grid and the arrows moving inside it, because
    fourteen columns times forty rows is 560 stops if every cell takes one —
    which is not a keyboard path, it is a maze.
    """
    body = script(page)

    assert '<table id="rows" role="grid">' in page, "the arrows belong to the page in a grid"
    # The id cell joined them, and it is not editable: it is where a move is
    # started without a mouse, and a gesture only a mouse can make is a gesture
    # half the room does not have.
    assert "const reachable = EDITABLE && (editable || !!why || key === 'id');" in body
    assert "${reachable ? ' tabindex=\"-1\"' : ''}" in body
    assert "for (const td of all) td.tabIndex = td === at ? 0 : -1;" in body

    keys = re.search(r"tbody\.addEventListener\('keydown'.*?\n  \}\);", body, re.S).group(0)
    assert "event.key === 'Enter' || event.key === 'F2'" in keys, "both, because both are tried"
    assert "openEditor(cell)" in keys
    assert "ArrowLeft" in keys and "ArrowRight" in keys
    assert "ArrowUp" in keys and "ArrowDown" in keys
    # The mouse path is untouched: it opens the same editor.
    mouse = re.search(r"tbody\.addEventListener\('dblclick'.*?\n  \}\);", body, re.S).group(0)
    assert "event.target.closest('td.edit')" in mouse and "openEditor(cell)" in mouse


def test_the_editor_discards_on_escape_and_commits_on_tab(page: str):
    """Escape is discard and Tab is commit-and-move, the way every grid behaves.

    Both have to survive the redraw a save causes: `saveCell` rebuilds every row,
    so the cell that had focus no longer exists by the time the keyboard needs to
    go back to it.
    """
    body = script(page)
    editor = re.search(r"input\.onkeydown = e => \{.*?\n  \};", body, re.S).group(0)

    # `preventDefault`, or the rest of the press activates whatever the save it
    # runs has just put the focus on — see the trusted-Enter test.
    assert "if (e.key === 'Enter') { e.preventDefault(); RETURN = true; input.blur(); }" in editor
    assert "abandoned = true;" in editor, "Escape discards rather than saving the partial value"
    assert "if (e.key === 'Tab')" in editor and "e.preventDefault();" in editor
    assert "e.shiftKey ? -1 : 1" in editor, "and backwards"
    # The place is a row id and a column, not an element: the element is gone.
    assert re.search(r"AT = \{id: cell\.parentNode\.dataset\.id,\s*\n\s*col:", editor)
    assert "const held = EDITABLE && (RETURN || !!focused);" in body
    assert "if (focused && !RETURN) rove(focused);" in body, "back to where it is, not where it was"
    after = re.search(r"if \(EDITABLE\) \{\n(.*?)\n  \}", body, re.S).group(1)
    for put_back in ("rove(null, held);", "RETURN = false;", "sayDraft();", "markTargets();"):
        assert put_back in after, put_back


_ESCAPE_WITH_A_LIST_OPEN = """
window.__wrote = 0;
window.fetch = () => { window.__wrote++; return new Promise(() => {}); };
const cell = document.querySelector('td.edit[data-field="developers"]');
openEditor(cell);
const box = cell.querySelector('input');
box.value = 'b';
box.dispatchEvent(new Event('input', {bubbles: true}));
const list = document.getElementById(box.getAttribute('aria-controls'));
const wasOpen = !list.hidden;
const key = () => box.dispatchEvent(
  new KeyboardEvent('keydown', {key: 'Escape', bubbles: true, cancelable: true}));
key();
const first = {listShut: list.hidden, stillEditing: !!cell.querySelector('input'),
               kept: cell.querySelector('input') && cell.querySelector('input').value};
key();
return {wasOpen, first, wrote: window.__wrote,
        editorLeft: !!tbody.querySelector('td input, td select')};
"""


def test_escape_over_an_open_list_closes_the_list_and_keeps_the_edit(page: str, tmp_path: Path):
    """Two dismissable things can be up at once — the cell editor, and the
    suggestion list over it — and one Escape shipped as dismissing both: the list
    closed AND the whole cell edit was discarded, typing included.

    The widget now marks the Escape it consumes and the editor honours the mark,
    so the first Escape closes only the list and the second closes only the
    editor — driven with real key events because the collision is between two
    listeners on one trip up, which no grep of either can see.
    """
    got = measured_in(
        chrome(), page, tmp_path / "escape.html", 1400, _ESCAPE_WITH_A_LIST_OPEN, height=900
    )

    assert got["wasOpen"], "the list never opened, so nothing here was asked"
    assert got["first"]["listShut"] is True
    assert got["first"]["stillEditing"] is True, "one Escape discarded the edit with the list"
    assert got["first"]["kept"] == "b", "closing the list took the typing with it"
    assert got["editorLeft"] is False, "the second Escape did not close the editor"
    assert got["wrote"] == 0


def test_the_editor_a_cell_opens_says_what_it_is_editing(page: str):
    """A box conjured inside a cell inherits nothing from the header above it. It
    was an unnamed input on top of the one thing that said which column it was."""
    body = script(page)

    assert "const named = esc(FIELD_LABELS[field] || field);" in body
    # A closed set's editor is the picker, named the same way through its own
    # argument: `rungPicker` sets it as an attribute, so it is not escaped twice.
    assert "rungPicker(field, was, FIELD_LABELS[field] || field, closed)" in body
    assert 'data-type="${esc(EDITABLE[field])}" aria-label="${named}"' in body


def test_the_suggestion_popup_announces_itself(page: str):
    """The keyboard already worked — arrows moved a highlight, Enter picked it —
    and none of it reached a screen reader: a highlight drawn with a class is a
    highlight only a sighted reader can follow, and the popup was a bare `<ul>`
    nobody was told had opened."""
    body = script(page)

    assert "input.setAttribute('role', 'combobox');" in body
    assert "input.setAttribute('aria-autocomplete', 'list');" in body
    assert "input.setAttribute('aria-controls', id);" in body
    assert "list.setAttribute('role', 'listbox');" in body
    assert '<li id="${id}-${i}" role="option"' in body
    # Open and shut, said out loud both ways.
    assert "input.setAttribute('aria-expanded', String(!list.hidden));" in body
    assert "input.setAttribute('aria-expanded', 'false');" in body

    # Which option is current, without moving focus off the box being typed in.
    highlight = re.search(r"function highlight\(\) \{.*?\n  \}", body, re.S).group(0)
    assert "item.setAttribute('aria-selected', String(i === active));" in highlight
    assert "input.setAttribute('aria-activedescendant', items[active].id);" in highlight
    assert "input.removeAttribute('aria-activedescendant');" in highlight
    # The arrows go through it rather than toggling the class themselves, or the
    # announcement and the highlight are two things that can disagree.
    arrows = re.search(
        r"if \(event\.key === 'ArrowDown' \|\| event\.key === 'ArrowUp'\).*?\n"
        r"    \} else",
        body,
        re.S,
    ).group(0)
    assert "highlight();" in arrows and "classList" not in arrows
    # One counter for the page: `aria-controls` is a reference by id, and the
    # detail form carries a dozen of these.
    assert "let SUGGEST_N = 0;" in body and "'suggest-' + (++SUGGEST_N)" in body


def test_the_popup_a_cell_opens_hangs_off_the_body_and_not_off_the_cell(page: str):
    """A popup is cut off by `overflow` on any ancestor, and this table's rows
    scroll inside `.table-scroll`.

    The list used to be the input's own next sibling, so on a low row it was
    clipped against the bottom of the scroll box — and nine of the fourteen
    columns carry a suggestion list, which makes that the normal case rather than
    an edge. In the title column it was worse: a frozen cell is `position: sticky`
    with a z-index, which is a stacking context, so the list was painted under the
    sticky header too. Driven rather than grepped, because both the cell and the
    list exist only after the editor has run.
    """
    from test_injection import run_js

    answer = run_js(
        page,
        "(() => {"
        "  const id = Object.keys(DATA.rows)[0];"
        "  const row = document.createElement('tr'); row.dataset.id = id;"
        "  const cell = document.createElement('td');"
        "  cell.className = 'edit'; cell.dataset.col = 'owner';"
        "  cell.dataset.record = id; cell.dataset.field = 'owner';"
        "  row.append(cell);"
        "  openEditor(cell);"
        "  const parked = document.body.querySelectorAll('ul.suggest');"
        "  return [parked.length, parked.map(one => one.parentNode.tagName)];"
        "})()",
    )
    count, parents = answer["value"]

    assert count == 1, f"the editor opened no suggestion list at all: {answer['errors']}"
    assert parents == ["BODY"], parents


def test_the_editor_opens_on_the_written_value_and_not_the_forecast(page: str):
    """**The safety property the whole column-to-field map exists for.**

    The pitch in this corpus has `person_weeks: 3` and no `start_date`; the
    project has `start_date: 2026-07-01` and no size of its own. So the pitch's
    start cell SHOWS a date the scheduler worked out and the field under it is
    empty — and if the editor opened on what the cell was showing, a
    double-click and an Enter would write the forecast into the file as though
    somebody had chosen it. That is the failure this column was closed to editing
    to avoid, and opening on the stored value is what reopens it safely.

    The size half is asked of a TASK, and the reason is the answer to the same
    question one rung up: the pitch holds two tasks, so its size cell draws what
    they occupy and refuses the editor entirely rather than opening one on a
    number nobody can see (`test_a_rollup_size_cell_refuses_the_editor_...`).
    Where the cell is a control at all, the field under it is what the box holds,
    and `task-c00001` is the corpus record that has one — `person_weeks: 1.5`,
    written with a comment after it in a hand-formatted file.

    Driven in Chrome because the rows are built in the browser: nothing about
    which cell is a control and what its box contains exists in the rendered file.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const byKind = kind => Object.values(DATA.rows).find(r => r.kind === kind).id;"
        "  const cell = (id, col) =>"
        '    tbody.querySelector(`tr[data-id="${id}"] td[data-col="${col}"]`);'
        "  const look = td => ({cls: td.className, field: td.dataset.field || null,"
        "                       text: td.textContent.trim(), tip: td.getAttribute('title')});"
        "  const pitch = byKind('pitch'), project = byKind('project');"
        # By id and not by kind: this corpus holds three tasks and the size half
        # of this test is about the one whose appetite is written down.
        f"  const task = '{TASK}';"
        "  const out = {taskSize: look(cell(task, 'size')),"
        "               pitchStart: look(cell(pitch, 'start')),"
        "               projectSize: look(cell(project, 'size')),"
        "               projectStart: look(cell(project, 'start'))};"
        "  const boxIn = (id, col) => {"
        "    openEditor(cell(id, col));"
        "    const value = cell(id, col).querySelector('input').value;"
        "    draw();"
        "    return value;"
        "  };"
        "  out.pitchStartBox = boxIn(pitch, 'start');"
        "  out.taskSizeBox = boxIn(task, 'size');"
        "  out.projectStartBox = boxIn(project, 'start');"
        "  return out;"
        "})()",
    )
    got = answer["value"]

    # Both columns are controls now, and each says which field it writes.
    assert "edit" in got["taskSize"]["cls"], got["taskSize"]
    assert got["taskSize"]["field"] == "person_weeks"
    assert "edit" in got["pitchStart"]["cls"], got["pitchStart"]
    assert got["pitchStart"]["field"] == "start_date"

    # The cell shows the forecast.
    assert got["pitchStart"]["text"], "the start cell drew nothing at all"
    # The box opens on the field, which is empty: this pitch has no start_date.
    assert got["pitchStartBox"] == "", (
        f"the editor opened on the forecast {got['pitchStartBox']!r}; typing Enter "
        "would have written the scheduler's own guess into the file"
    )
    # And where the field IS written, that is what the box holds.
    assert got["projectStartBox"] == "2026-07-01", got["projectStartBox"]
    assert got["taskSizeBox"] == "1.5", got["taskSizeBox"]

    # A kind that reads neither field is still refused, by the rule that was
    # already there rather than by one written for this.
    assert got["projectSize"]["field"] is None, "a project has no appetite to write"
    assert "edit" not in got["projectSize"]["cls"], got["projectSize"]

    # And the tooltip says what the cell is showing before it says how to change
    # it, so an empty box does not read as a bug.
    assert "Shows the appetite" in got["taskSize"]["tip"], got["taskSize"]["tip"]
    assert "Editing sets start_date" in got["pitchStart"]["tip"], got["pitchStart"]["tip"]


def test_a_date_cell_opens_a_picker_and_every_other_cell_still_opens_a_text_box(page: str):
    """jcanton, 2026-08-28: "in the tables (all where editable) editing dates opens
    a normal text box, it should open a date picker as in the records page".

    The detail form, the status question the table itself asks (`askFor`), and the
    cycle boxes were all `type="date"` already; the cell editor was the one place
    in the app where a date had to be spelled out as ISO from memory, into a box
    that would take `next tuesday` and let the server explain.

    Asked of every editable cell rather than of the two named columns, because the
    rule in `openEditor` is the field's TYPE and this is the assertion that says
    so: a third dated field arrives here on its own, and a column that quietly
    stopped being a picker fails without anybody remembering to add it.

    Driven, because the rows do not exist until the page's script has run — and
    the `type` ATTRIBUTE and not the property: the driver reflects `value`,
    `hidden` and `name` into properties and nothing else, so `box.type` would be
    undefined for a box that is drawn perfectly.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const boxes = [];"
        # Where the cells are, not the cells: `draw()` below replaces every one of
        # them, so a list of elements is a list of detached ones by the second
        # turn — and an editor opened in a cell nothing is holding proves nothing
        # about the table.
        "  const at = [...tbody.querySelectorAll('td.edit[data-record]')]"
        "    .map(td => ({id: td.parentNode.dataset.id, col: td.dataset.col}));"
        "  for (const where of at) {"
        "    const td = tbody.querySelector("
        '      `tr[data-id="${where.id}"] td[data-col="${where.col}"]`);'
        "    openEditor(td);"
        '    const open = td.querySelector("input, select, .rungpick");'
        "    boxes.push({field: td.dataset.field, col: where.col, tag: open.tagName,"
        "                type: open.getAttribute('type'),"
        "                dataType: open.getAttribute('data-type'),"
        "                value: open.value});"
        # And each one is put away before the next is opened: two editors standing
        # at once is a page nothing here is about.
        "    draw();"
        "  }"
        "  const project = Object.values(DATA.rows).find(r => r.kind === 'project');"
        "  return {boxes, editable: EDITABLE, stored: project.start_date};"
        "})()",
    )
    got = answer["value"]
    inputs = [box for box in got["boxes"] if box["tag"] == "INPUT"]

    assert inputs, "no cell opened a typed box at all, so nothing below was asked"
    dated = [box for box in inputs if got["editable"][box["field"]] == "date"]
    assert dated, "this corpus has no editable date cell, so the claim is untested"
    for box in dated:
        assert box["type"] == "date", f"{box['col']} still opens a text box: {box}"
        # `data-type` travels beside it and is not a duplicate of it: the
        # suggestion widget reads `dataset.type` to know a list from a value.
        assert box["dataType"] == "date", box
    for box in inputs:
        if got["editable"][box["field"]] != "date":
            assert box["type"] == "text", f"{box['col']} was made a picker: {box}"

    # And it opens on the field, in the format the control reads and writes back —
    # `stored()` already hands back `YYYY-MM-DD`, so nothing converts on the way
    # in and nothing has to convert on the way out.
    started = [box for box in dated if box["col"] == "start" and box["value"]]
    assert started, "no start cell opened on a written date"
    assert got["stored"] in {box["value"] for box in started}, got["stored"]


def test_a_half_written_date_leaves_the_date_that_is_there_alone(page: str):
    """**The data loss the picker brought with it.**

    `coerce` maps an empty box to `null`, which is right and has to stay right —
    clearing a date from the table is a thing people do. But a native picker
    reports `value === ''` for a date it cannot read as well as for one that is
    not there: type `2026` into the year of an empty day and month, click
    somewhere else, and the box hands back exactly what a deliberately emptied one
    does. A text box could not lose anything this way — it sends the garbage and
    earns a 422 naming the field, which is a refusal somebody can read.

    `validity.badInput` is the browser's own word for that state, and it is the
    only thing that can tell the slip from the intention. All three are driven
    here, against the same cell, one after the other: the fumble writes nothing
    and says so, the same fumble thrown away on Escape writes nothing and says
    NOTHING, and the clear still commits `null`.

    The Escape leg is the guard's other half — `!abandoned` — and without it the
    whole condition could be deleted with the suite still green. Escape is an
    intention rather than a slip and has nothing to report; it reaches the blur
    handler through its own `draw()`, with the half-written date still in the
    box, which is exactly the state the badInput branch is looking for.

    The flag is stood up rather than typed. Chrome sets it from a partial edit
    inside the control's own shadow DOM, which neither this driver nor a script
    in a headless browser can reach — so what is under test is this page's branch
    on the answer, and the answer is the browser's.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  const project = Object.values(DATA.rows).find(r => r.kind === 'project').id;"
        '  const cell = () => tbody.querySelector(`tr[data-id="${project}"] td[data-col="start"]`);'
        "  const out = {};"
        "  openEditor(cell());"
        "  let box = cell().querySelector('input');"
        "  out.opened = box.value;"
        "  box.value = '';"
        "  box.validity = {badInput: true};"
        "  box.dispatchEvent(new Event('blur'));"
        f" {SETTLE}"
        "  out.fumbled = {editing: !!tbody.querySelector('td input'),"
        "                 said: document.getElementById('state').textContent,"
        "                 kept: DATA.rows[project].start_date};"
        # The same fumble, discarded on purpose. The region is emptied first,
        # because the leg above just filled it and an assertion that reads a
        # sentence left over from the previous leg proves nothing about this one.
        "  document.getElementById('state').textContent = '';"
        "  openEditor(cell());"
        "  box = cell().querySelector('input');"
        "  box.value = '';"
        "  box.validity = {badInput: true};"
        "  const key = new Event('keydown');"
        "  key.key = 'Escape';"
        "  box.dispatchEvent(key);"
        # The blur the browser fires when `draw()` takes the focused box out of
        # the document, which is the only way this handler is reached on Escape.
        "  box.dispatchEvent(new Event('blur'));"
        f" {SETTLE}"
        "  out.discarded = {said: document.getElementById('state').textContent,"
        "                   kept: DATA.rows[project].start_date};"
        # The same box, emptied on purpose: nothing about it is malformed, so the
        # field goes. Last, because the re-read this one triggers hands back the
        # scripted rows and there is nothing to open a cell in afterwards.
        "  openEditor(cell());"
        "  box = cell().querySelector('input');"
        "  box.value = '';"
        "  box.validity = {badInput: false};"
        "  box.dispatchEvent(new Event('blur'));"
        f" {SETTLE}"
        "  return out;"
        "})()",
        replies=[
            {"status": 200, "json": {"outcome": "committed", "commit": "c0ffee", "conflict": None}},
            # `start_date` is a field the span is derived from, so the save
            # re-reads the rows before it re-reads the problems.
            {"status": 200, "json": {"rows": {}, "problems": []}},
            {"status": 200, "json": {"problems": []}},
        ],
    )
    got = answer["value"]
    patches = [call for call in answer["calls"] if call["method"] == "PATCH"]

    assert got["opened"], "the editor did not open on the stored date, so nothing was risked"
    # The fumble: no commit, no editor left standing, and the row still holds it.
    assert got["fumbled"]["kept"] == got["opened"], (
        "a half-written date cleared the stored one — the deletion this guard exists to stop"
    )
    assert got["fumbled"]["editing"] is False, (
        "the box is still standing open, so nothing told the reader it was over"
    )
    assert "not changed" in got["fumbled"]["said"], got["fumbled"]["said"]
    assert "Start" in got["fumbled"]["said"], (
        f"the announcement does not say which field it is about: {got['fumbled']['said']!r}"
    )

    # The discard: the same half-written box, thrown away rather than fumbled
    # into. Nothing was decided, so nothing was written — and nothing is said,
    # because a slip is a report and an intention is not.
    assert got["discarded"]["kept"] == got["opened"], (
        "Escape over a half-written date cleared the stored one"
    )
    assert "half-written" not in got["discarded"]["said"], (
        "Escape was reported as a fumble: "
        f"{got['discarded']['said']!r} — the `!abandoned` half of the guard is gone"
    )
    assert got["discarded"]["said"] == "", (
        f"an explicit discard said something out loud: {got['discarded']['said']!r}"
    )

    # The clear: exactly one PATCH, and it is the one that empties the field.
    assert len(patches) == 1, f"{len(patches)} commits for two fumbles and one clear"
    assert json.loads(patches[0]["body"])["fields"] == {"start_date": None}, (
        "clearing a date from the table has to stay possible"
    )


def test_a_date_typed_into_the_start_cell_brings_the_row_back_from_the_server(page: str):
    """**The save that looked like it had not taken.**

    The Start cell shows `row.start` — the scheduler's span — and writes
    `start_date`. A save patches the row in place, so the field it wrote moved and
    the column it is drawn in did not, and the redraw put the OLD forecast back
    into the cell somebody had just typed a date into, still muted and italic. The
    commit had landed; nothing on screen said so.

    `DERIVES_DATES` has held `start_date` all along. The question was asked of the
    status panel's answers alone, which was the same question while the panel was
    the only way a date reached this page — and the two date columns are pickers
    now, which is what made typing one straight into the cell the inviting thing
    to do.

    Two saves, because the gate has to stay a gate: a title is not a field any
    span is derived from and re-reading the whole plan after every cell edit is
    the round trip this condition exists to avoid.
    """
    answer = drive_table(
        page,
        "(async () => {"
        f"  const where = col => tbody.querySelector('tr[data-id=\"{PROJECT}\"] '"
        '    + `td[data-col="${col}"]`);'
        "  await saveCell(where('title'), 'Distributed driver, renamed');"
        f" {SETTLE}"
        "  await saveCell(where('start'), '2026-09-15');"
        f" {SETTLE}"
        "  return null;"
        "})()",
        replies=[
            {"status": 200, "json": {"outcome": "committed", "commit": "c0ffee", "conflict": None}},
            {"status": 200, "json": {"problems": []}},
            {"status": 200, "json": {"outcome": "committed", "commit": "beef", "conflict": None}},
            {"status": 200, "json": {"rows": {}, "problems": []}},
            {"status": 200, "json": {"problems": []}},
        ],
    )

    assert [call["url"] for call in answer["calls"]] == [
        f"/api/record/{PROJECT}",
        "/api/index.json",
        f"/api/record/{PROJECT}",
        "/api/table.json",
        "/api/index.json",
    ], (
        "a date typed into the Start cell has to bring the row back from the "
        "server — the span it draws is the scheduler's and nothing in the browser "
        f"can work it out: {[call['url'] for call in answer['calls']]}"
    )
    patched = [json.loads(call["body"])["fields"] for call in answer["calls"] if call["body"]]
    assert patched == [
        {"title": "Distributed driver, renamed"},
        {"start_date": "2026-09-15"},
    ], patched


# WHERE THE OPEN DATE BOX ENDS UP, which the driver cannot answer:
# `getBoundingClientRect` returns 100 by 100 for every element in `drive.js`, on
# purpose, and there is no painting there at all — so "is the box on top of the
# cell beside it" is a question only a browser has an answer to.
#
# `elementFromPoint` and not a reading of `overflow` and `position`: those two
# resolved perfectly on the frozen column's `box-shadow` for a whole round while
# Chrome painted nothing. What is asked here is what a finger would hit.
_DATE_EDITOR_FIT = """
window.fetch = () => new Promise(() => {});
const round = n => Math.round(n * 100) / 100;
const inner = td => {
  const box = td.getBoundingClientRect();
  const style = getComputedStyle(td);
  return {left: box.left + Number.parseFloat(style.paddingLeft),
          right: box.right - Number.parseFloat(style.paddingRight)};
};
// What is drawn at a point, named the way an assertion can quote it back.
const at = (x, y) => {
  const hit = document.elementFromPoint(x, y);
  if (!hit) return 'nothing';
  const td = hit.closest ? hit.closest('td') : null;
  return hit.nodeName + '/' + ((hit.getAttribute && hit.getAttribute('type')) || '-')
       + '/' + (td ? td.dataset.col : 'no-cell');
};
const look = td => {
  openEditor(td);
  const input = td.querySelector('input');
  const box = input.getBoundingClientRect();
  const room = inner(td);
  const y = (box.top + box.bottom) / 2;
  // The same control with nothing holding it in, measured inside the same cell so
  // that `font: inherit` resolves against the same 13px. The box is supposed to BE
  // this width — that is the rule — so it is both the non-vacuity check and the
  // assertion that nothing shrank the control to fit.
  const free = input.cloneNode(true);
  free.style.position = 'absolute';
  free.style.top = '-9999px';
  free.style.width = 'auto';
  td.append(free);
  const unheld = round(free.getBoundingClientRect().width);
  free.remove();
  // The column the box now runs over: the next one that is actually drawn. A shed
  // column is `display: none` and still in the markup, and answers 0 to every
  // question.
  let next = td.nextElementSibling;
  while (next && !next.getBoundingClientRect().width) next = next.nextElementSibling;
  // Along the whole box, left end to right end. The left end is the value; the
  // right end is the calendar indicator, which is what a clipped box loses first
  // and what a box painted under its neighbour loses altogether.
  const across = [box.left + 2, box.left + box.width * 0.25, box.left + box.width * 0.5,
                  box.left + box.width * 0.75, box.right - 8];
  return {type: input.getAttribute('type'), value: input.value, width: round(box.width),
          unheld, room: round(room.right - room.left),
          // Positive on purpose now: the box is MEANT to end past its cell.
          past: round(box.right - room.right),
          before: round(room.left - box.left),
          indicator: at(box.right - 8, y),
          along: across.map(x => at(x, y)),
          overNeighbour: next ? box.right - next.getBoundingClientRect().left : null,
          neighbour: next ? next.dataset.col : null,
          neighbourInk: next ? next.textContent.trim() : null,
          // Where the indicator sits, in the neighbour's terms: the assertion below
          // is only about painting if the point is inside the next column at all.
          insideNeighbour: next
            ? box.right - 8 > next.getBoundingClientRect().left : null};
};
// A row that really carries a date, and not merely the first editable Start cell:
// the box a dated row opens is the one this is about, and an empty box over an
// empty field says nothing either way.
const dated = [...tbody.querySelectorAll('td.edit[data-col="start"][data-record]')]
  .find(td => (DATA.rows[td.dataset.record] || {}).start_date);
const out = {stored: dated ? look(dated) : null,
             holds: dated ? DATA.rows[dated.dataset.record].start_date : null};
// ONE EDITOR AT A TIME, and each one put away before the next is opened. An open
// editor is blurred by the opening of another, a blur saves or stages, and both
// redraw — so the cell being measured is detached in the middle of measuring it,
// and a detached cell answers 0 by 0 to every question here. That reads as a box
// that fits inside a cell that is not there. `openDraft` leaves one open on the
// title, which is why the draft row needs this as much as the stored row does.
const settle = async () => {
  document.activeElement.blur();
  await new Promise(wake => setTimeout(wake, 50));
};
await settle();
// And what a Start cell computes when nothing is open in it, which is the state
// the rule has to get the box out of.
const closed = tbody.querySelector('td.edit[data-col="start"][data-record]');
out.closed = closed
  ? {overflow: getComputedStyle(closed).overflow, position: getComputedStyle(closed).position}
  : null;
openDraft();
chooseKind('task');
await settle();
const draft = tbody.querySelector('tr.draft td.edit[data-col="start"]');
out.draft = draft && draft.isConnected ? look(draft) : null;
return out;
"""


def test_the_open_date_editor_overflows_its_cell_and_is_drawn_over_the_next(
    page: str, tmp_path: Path
):
    """**The editor does not have to fit the cell. It has to be readable.**

    A native date box wants 126px at this font, and on this page at 1400 the Start
    column is 74px — 58 of content box once the cell's padding is off. Sized to
    the cell there is no good answer: measured at 1px widths in Chrome at 13px
    Inter, a box holding 15.09.2026 reads `15.` at 44px, `15.09` at 58 and the
    whole date only from 100. Chrome keeps the calendar indicator and throws the
    century and the year away, which are the two fields somebody opens this to
    change.

    Widening the COLUMN instead was tried and cost a shed column at laptop widths;
    the fit tests said so. So the box keeps the width it asks for and the cell
    gets out of its way, the way `tr.draft > td` already lets a control paint over
    its neighbour. Measured here: the box runs 60px into the End column beside it,
    over a cell drawing `01.09.26`.

    What that promises, and what is asserted here, is four things: the box is the
    full width the control asks for, it really does end past its cell, every point
    along it — the value at the left end and the indicator at the right — answers
    the box itself under `elementFromPoint`, and it still holds the record's own
    date.

    `elementFromPoint` rather than a reading of `overflow` and `position`, because
    the two ways this fails look identical in the computed style and opposite on
    screen. Measured on this page with each declaration taken out in turn: with
    `overflow: hidden` the right-hand end is clipped at the cell's edge, and with
    `position: static` the whole box paints UNDER the neighbouring cell's own
    text. Both answer the End cell's span at the indicator instead of the box, and
    neither moves a resolved value a test could read.

    Both rows are asked. They used to fail differently — the stored row clipped
    and the draft row spilled — and they are now supposed to do the same thing.
    """
    got = measured_in(chrome(), page, tmp_path / "datefit.html", 1400, _DATE_EDITOR_FIT)

    # The table still clips its cells; the rule is scoped to the one that is open.
    assert got["closed"] == {"overflow": "hidden", "position": "static"}, got["closed"]

    for where, box in (("a stored row", got["stored"]), ("the draft row", got["draft"])):
        assert box, f"{where} has no editable Start cell, so nothing here was asked"
        assert box["type"] == "date", f"{where} did not open a picker: {box}"
        # The width the control asks for, and nothing holding it in.
        assert box["width"] == box["unheld"], (
            f"{where}'s picker is {box['width']}px where the control asks for "
            f"{box['unheld']}px — something is sizing it to the cell again"
        )
        # Not vacuous: it really would not have fitted, so there is something to
        # be over.
        assert box["past"] > 0, (
            f"{where}'s cell already had room for the picker "
            f"({box['unheld']}px in {box['room']}px), so nothing below is a claim"
        )
        assert box["before"] <= 0.5, f"{where}'s picker starts outside its cell: {box}"
        # And every point along it is the box: not clipped at the cell's edge, not
        # painted under the column it runs over.
        assert set(box["along"]) == {"INPUT/date/start"}, (
            f"{where}'s picker is not what is drawn along its own width: "
            f"{box['along']} — an end that answers a TD is an end that is either "
            "clipped away or underneath the cell beside it"
        )
        # The right-hand end really is over the next column, which is the half of
        # the claim `along` cannot make on its own.
        assert box["insideNeighbour"], (
            f"{where}'s indicator is still inside its own cell ({box}), so being "
            "drawn on top of anything was not tested"
        )
        assert box["indicator"] == "INPUT/date/start", (
            f"{where}'s calendar indicator answers {box['indicator']} — it is "
            f"{round(box['overNeighbour'], 1)}px into the {box['neighbour']} column "
            f"and that column won"
        )

    # And the control opened holding the record's own date, in the one format it
    # will keep: anything else and a real picker shows an empty box.
    assert got["holds"], "no stored row carries a start date, so nothing here was asked"
    assert got["stored"]["value"] == got["holds"], (
        f"the picker opened on {got['stored']['value']!r} over a record that holds "
        f"{got['holds']!r} — an empty box on a dated row is a deletion one blur later"
    )


# Every editable column that is not itself frozen, opened one at a time from a
# table scrolled back to the start, and where its box landed.
#
# One editor at a time and each put away before the next, for the reason
# `_DATE_EDITOR_FIT` gives: an open editor is blurred by the opening of another,
# and the blur redraws the row the measurement is being taken from. Nothing here
# types, so most of those blurs take the `input.value === was` branch and write
# nothing; `size` is the exception, because `stored` hands back the number and a
# box reads back a string. That is what `fetch` is stubbed for — the write starts
# and goes nowhere, and no answer below depends on it.
#
# The frozen edge is read INSIDE each turn rather than once at the top: the
# headers' resolved right edge lands on 178.5 at `scrollLeft` 0 and 177 once the
# table is scrolled, and a bound taken in one state and applied in the other is a
# 1.5px lie in whichever direction happens to hurt.
_UNDER_THE_FROZEN_COLUMN = """
window.fetch = () => new Promise(() => {});
const scroller = table.parentElement;
const round = n => Math.round(n * 100) / 100;
const frozen = () => Math.max(...headers
  .filter(th => FROZEN.includes(th.dataset.col))
  .map(th => th.getBoundingClientRect().right));
const look = col => {
  scroller.scrollLeft = 0;
  const cell = tbody.querySelector(`td.edit[data-col="${col}"][data-record]`);
  // A shed column is `display: none` and still in the markup: its cell answers 0
  // to every question, which reads as an editor drawn at the far left of the
  // page rather than as a column that is not on screen at all.
  if (!cell || !cell.getBoundingClientRect().width) return null;
  openEditor(cell);
  const box = cell.querySelector('input, select, .rungpick');
  const seen = {col, edge: round(frozen()), left: round(box.getBoundingClientRect().left),
                scrolled: Math.round(scroller.scrollLeft)};
  box.blur();
  draw();
  return seen;
};
return {scrolls: scroller.scrollWidth > scroller.clientWidth,
        boxes: headers.map(th => th.dataset.col)
          .filter(col => !FROZEN.includes(col))
          .map(look)
          .filter(Boolean)};
"""


def test_an_editor_opens_clear_of_the_frozen_column_on_a_narrow_screen(
    page: str, tmp_path: Path
):
    """**A picker is not a place to park a column over.**

    Focusing a control inside a horizontal scroller makes Chrome scroll it into
    view, and "in view" means inside the scrollport: Chrome knows nothing about
    the columns that are `position: sticky` INSIDE that scrollport, so the cell it
    brings to the left edge is the cell it parks underneath them. Measured on this
    page at 390x844 with the fix taken out: opening a stored row's Start cell put
    `scrollLeft` at 599 and drew the box from x=142.5 with the frozen Title column
    running to x=177 — 34.5px of its left end painted over by a column that is
    opaque by design, and `elementFromPoint` at the box's own left edge answering
    the title's link rather than the box. `owner` went under by 16.5px and
    `developers` by 39.5, so it was never only the one column. With the call back
    in every one of them clears it: the text boxes at x=177.5 and the date box at
    x=185.5, which is the cell's `.5rem` of padding a date control sits inside.

    That was survivable while the cells held text: what was covered was the left
    end of something being read. A date control focuses and selects its first
    segment the moment it opens, so what is under there now is the part being
    typed into — which is what changed this in kind, and why the fix is in
    `openEditor` and covers every editor rather than in anything about dates.

    Still this function's job now that the open date box is deliberately WIDER
    than its cell: what that box overflows is its right edge, and this is about
    its left one. The box is `position: relative` with no `z-index` for the same
    reason — it paints over the column to its right and still passes under the
    frozen pair, which is what leaves anything here to clear.

    Asked at 700px with a touch screen — a tablet held upright — and no longer at
    a phone's 390: since 2026-10-08 a phone draws this table as cards, which have
    no frozen column and do not scroll sideways, so there is nothing there for an
    editor to open under. 700 is where the table is still a table and still
    scrolls. Asked of every editable column and not of the two date ones: the
    frozen pair covers whatever is scrolled under it, and a fix that only cleared
    a picker would leave the same gesture broken one column to the left.
    """
    got = measured_on_a_phone(
        chrome(), {"table": page}, tmp_path / "frozen", _UNDER_THE_FROZEN_COLUMN, width=700
    )
    table = got["table"]

    # Not vacuous: nothing can be scrolled under a frozen column on a table that
    # does not scroll, and at a desktop width this one does not.
    assert table["scrolls"], "the table fits at 700px, so nothing here was asked"
    assert table["boxes"], "no editable column outside the frozen pair, so nothing was opened"
    for box in table["boxes"]:
        assert box["left"] >= box["edge"], (
            f"the {box['col']} editor opened at x={box['left']} with the frozen "
            f"column running to x={box['edge']} — {round(box['edge'] - box['left'], 1)}px "
            "of it is under an opaque column, and on a picker that is the segment "
            "the control has already selected"
        )


@pytest.fixture
def dated_page() -> str:
    """Two tasks under a pitch: one shaping with a date and no size, one ready
    with a size and no date.

    The first is the shape §2 of `design/time-model.md` created — no appetite, so
    no span — carrying the `start_date` §1b makes legitimate on a record nobody
    has bet on yet. The second is what the same column looks like when the answer
    in it really is the scheduler's.
    """
    from openproj.render import render_table

    records = [
        Pitch(
            id=PITCH,
            kind="pitch",
            title="Verify the aroma transport port",
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=3.0,
        ),
        Task(
            id=TASK,
            kind="task",
            title="Shape the seam artefact",
            parent=PITCH,
            status="shaping",
            owner="ann",
            reviewers=["bo"],
            start_date=date(2026, 9, 7),
        ),
        Task(
            id=OTHER,
            kind="task",
            title="Downgrade numpy for global sums",
            parent=PITCH,
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=1.0,
        ),
    ]
    return render_table(
        build_index(records, Config(), date(2026, 8, 17)),
        base_commit="0" * 40,
        may_write=True,
    )


def test_a_start_date_nobody_forecast_is_still_drawn_in_the_column_that_edits_it(
    dated_page: str,
):
    """**A cell that is the editor for a field must show what that field holds.**

    With no default appetite (§2) a `thinking` or `shaping` record gets no span,
    and the Start column read the span alone — so a shaping task carrying
    `start_date: 2026-09-07` drew nothing, while the record page's own Start date
    row printed it. The cell is a control writing `start_date`, so a person could
    type a date into it, watch the PATCH commit, and watch the cell stay empty:
    the one failure mode a derived column is closed to editing to avoid, in the
    column that was opened.

    And the two answers are told apart the way the rest of the app tells a
    computed value from a typed one — `.derived`, muted and italic — because a
    stated date is not a forecast and must not be dressed as one.

    Driven in node, because the rows are built in the browser: which cell carries
    which class and what its title says exists nowhere in the rendered file.
    """
    answer = drive_table(
        dated_page,
        "(() => {"
        "  const cell = id =>"
        '    tbody.querySelector(`tr[data-id="${id}"] td[data-col="start"]`);'
        "  const look = td => ({cls: td.className, field: td.dataset.field || null,"
        "                       text: td.textContent.trim(), tip: td.getAttribute('title')});"
        f"  return {{shaping: look(cell('{TASK}')), ready: look(cell('{OTHER}'))}};"
        "})()",
    )
    stated, forecast = answer["value"]["shaping"], answer["value"]["ready"]

    # Day-first, and the year is a `<span>` the driver reports separately.
    assert stated["text"].startswith("07.09"), stated
    assert "edit" in stated["cls"], stated
    assert stated["field"] == "start_date"
    # Not dressed as a forecast: nobody forecast anything about this record.
    assert "derived" not in stated["cls"], stated
    assert "Shows start_date, which this record states." in stated["tip"], stated["tip"]

    # And where the date really is the scheduler's, the cell says so in both
    # channels — the same sentence it has always carried, and the muted italic
    # every other computed value on this page wears.
    assert forecast["text"], "the ready task was given no start at all"
    assert "derived" in forecast["cls"], forecast
    assert "Shows the scheduled start." in forecast["tip"], forecast["tip"]


def rollup_plan(bet: float | None, kids: tuple[tuple[float | None, str], ...]) -> Index:
    """A pitch and its tasks, all on one person, so the box and the contents are
    both arithmetic a reader of the test can do in their head.

    One name on everything is what makes that true: `_duration_weeks` divides an
    appetite by the availability of the people on it, so a bet of 2.0 with one
    full-time name buys exactly two calendar weeks, and two tasks on that same
    name queue behind each other and occupy the sum of their own. Two names would
    make every number here a division nobody reading the assertion can check.

    Derived from the model rather than described: the sizes go in as
    `person_weeks` and everything else — the spans, the box, the union of the
    days — is what the scheduler makes of them, which is the arithmetic the cell
    is drawing.
    """
    from openproj.model import Config, Pitch, Task

    records: list = [
        Pitch(
            id="pitch-000001",
            kind="pitch",
            title="Q",
            developers=["ann"],
            **({"person_weeks": bet} if bet is not None else {}),
        )
    ]
    for at, (size, status) in enumerate(kids, start=1):
        records.append(
            Task(
                id=f"task-00000{at}",
                kind="task",
                title="T",
                parent="pitch-000001",
                status=status,
                developers=["ann"],
                **({"person_weeks": size} if size is not None else {}),
            )
        )
    return build_index(records, Config(), date(2026, 8, 17))


def test_a_size_cell_over_work_reads_that_work_against_the_box_the_bet_bought():
    """**The five readings the cell can carry, and the sentence for each.**

    A bet is a box and its tasks are what somebody proposes to put in it, so the
    one thing the appetite column has to answer about a pitch is whether that
    still fits. The number is the days its tasks occupy — calendar against
    calendar, because a pitch bet at eight person-weeks with two people on it has
    bought four calendar weeks and that is the box.

    Four of the five are the design's own table. The fourth is the one that is
    easy to leave out and is the reason the other three can be trusted: with no
    default appetite left, a pitch holding one sized task and one nobody has
    estimated occupies only the days of the first, which is under the box — and
    green there would say a bet is known to fit when half of it has never been
    looked at. Good has to mean *known* to be under.

    The fifth is a pitch nobody has bet on yet. It has contents and no box, so it
    reports the contents and offers no verdict: `_rollup_problems` is silent
    about that record, and a page shouting where the validator says nothing
    teaches a reader that one of the two is lying to them.
    """
    from openproj.render.table import _ROLLUP_GLYPH

    cases = {
        "under": (3.0, ((1.0, "ready"),)),
        "level": (2.0, ((2.0, "ready"),)),
        "over": (1.0, ((2.0, "ready"),)),
        # `shaping` and not `ready`, because the size gate reaches `ready`: an
        # unsized task there is a blocker, and this state is about the work that
        # is legitimately unsized and still part of the bet.
        "unsized": (3.0, ((1.0, "ready"), (None, "shaping"))),
        "unbet": (None, ((1.0, "ready"),)),
    }
    read = {}
    for wanted, (bet, kids) in cases.items():
        index = rollup_plan(bet, kids)
        read[wanted] = _row(index, "pitch-000001")["rollup"]
        # Every one of them is a leaf's cell untouched: a task draws its own
        # appetite and nothing else, or the column would be a record agreeing
        # with itself.
        assert _row(index, "task-000001")["rollup"] is None

    # Each case is named after the reading it is built to produce, so the map is
    # its own expectation.
    assert {name: one["state"] for name, one in read.items()} == {name: name for name in cases}, (
        read
    )
    # The number is the days the tasks occupy and not the bet, on every one of
    # them — including `over`, where the two are furthest apart.
    assert [one["text"] for one in read.values()] == [
        "1.0 in tasks",
        "2.0 in tasks",
        "2.0 in tasks",
        "1.0 in tasks",
        "1.0 in tasks",
    ], read

    # Colour is the first channel and a mark is the second, because colour is the
    # one channel a dichromat loses and this cell answers "will this fit".
    assert {name: _ROLLUP_GLYPH[name] for name in read} == {
        "under": "\u25be",
        "level": "=",
        "over": "\u25b4",
        "unsized": "?",
        # No mark, because there is no box to be under, level with or over.
        "unbet": "",
    }

    # And the comparison is in words, so the reading is not colour-only.
    #
    # **The sentence names the bet, the people and what that buys, and it used to
    # name only the last of the three.** `bet 3.0 weeks` was what these rows said
    # on a record whose file says `person_weeks: 3` — the same number here only
    # because one full-time name holds it, and `bet 4.0 weeks` on the corpus pitch
    # whose file says 8. That sends a reader into the file after a figure written
    # nowhere in it. The box is still the only number the verdict is made against,
    # because the appetite is in person-weeks and the days are in calendar ones;
    # what changed is that the conversion is now on the line instead of assumed.
    assert read["over"]["why"] == (
        "Bet 1 over 1 person, which buys 1.0 weeks; its tasks need 2.0 — over the box."
    )
    assert read["under"]["why"] == (
        "Bet 3 over 1 person, which buys 3.0 weeks; its tasks need 1.0 — inside the box."
    )
    assert read["level"]["why"] == (
        "Bet 2 over 1 person, which buys 2.0 weeks; its tasks need 2.0 — exactly the box."
    )
    assert read["unsized"]["why"] == (
        "Bet 3 over 1 person, which buys 3.0 weeks; its tasks need 1.0 — "
        "but 1 of its 2 have no length yet, so that can only grow."
    )
    assert read["unbet"]["why"] == "No bet on this yet. Its tasks need 1.0 weeks."


def test_a_bet_none_of_whose_tasks_is_sized_still_gets_the_reading_that_says_so():
    """**The fourth state reaches the record it was written for, which is the
    worst case and was the one it missed.**

    A pitch holding three sized tasks and four unsized ones got the `?`, because
    the three that were sized gave it a number to hang the reading on. A pitch
    whose tasks are ALL unsized got nothing at all: it is scheduled nowhere, so
    `Span.elapsed_weeks` has nothing to report, `_tasks_add_up_to` answers None,
    and `_rollup` returned None with it — no mark, no muted ground, no sentence,
    and the bet drawn plainly in a cell that offered an editor on it. Strictly
    less is known about that bet than about the one that gets the warning, and
    the table said strictly more about it.

    So the gate is having work underneath rather than having a number for it, and
    the missing number is the reading: `?` over "no length yet", with the bet, the
    people and the fact that nothing has been estimated in the sentence.

    Both plans are asked in one test on purpose. The pair is the whole claim —
    they are the same state, and a fix that gave the second one its own wording
    would have made "nobody has sized this" read as two different things
    depending on how thoroughly nobody had done it.
    """
    from openproj.render.table import _ROLLUP_GLYPH

    nothing = rollup_plan(8.0, ((None, "shaping"), (None, "shaping"), (None, "shaping")))
    some = rollup_plan(8.0, ((1.0, "ready"), (None, "shaping")))

    # The case as it arrives: no span, so no dates and no box either — which is
    # why the sentence below can name the bet and the people and stops there.
    assert nothing.spans.get("pitch-000001") is None
    assert _row(nothing, "pitch-000001")["start"] is None

    read = _row(nothing, "pitch-000001")["rollup"]
    assert read is not None, "the bet with nothing sized under it is the case the state is for"
    assert read["state"] == _row(some, "pitch-000001")["rollup"]["state"] == "unsized"
    assert _ROLLUP_GLYPH[read["state"]] == "?"
    # No number, and none invented: `0.0 in tasks` would be a measurement of
    # nothing drawn as a measurement, and the sort key is None for the same
    # reason — the column puts the row where it puts an unsized leaf rather than
    # where a bet its own cell no longer shows would fall.
    assert read["weeks"] is None
    assert read["text"] == "no length yet"
    assert "8" not in read["text"], read["text"]
    # The row still carries the bet, because the gate that asks for one at
    # `ready` reads this key — it is the cell that stops drawing it.
    assert _row(nothing, "pitch-000001")["size"] == 8.0
    # And the sentence says what is known and what is not: the bet as the file
    # states it, in person-weeks, over the people it is staffed with.
    assert read["why"] == (
        "Bet 8 over 1 person. Nothing under it has a length yet, "
        "so nothing can be said about whether it fits."
    )


def test_a_child_adds_nothing_when_it_has_no_length_and_not_only_when_unsized(tmp_path: Path):
    """The predicate behind the fourth reading is the SPAN, not `person_weeks`.

    They come apart, and this corpus is where: `task-c00003` is done and was
    written before an end date was asked for, so it carries an appetite, it is in
    the progress rollup, and the days it contributes to the union are none. Read
    off the field, the pitch above it counts three tasks of three and paints a
    verdict on a number two of them made. Read off the span — which is where the
    number in the cell came from — it says one of the three adds nothing yet, and
    what is drawn is a floor.

    Asked of the corpus rather than of a plan built for it, because this is a
    case somebody has to think of before they can construct it, and the corpus
    already had it.
    """
    from openproj.model import size_weeks

    root = tmp_path / "plan"
    for name, text in SEED.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    records, config, _ = load_repo(root)
    index = build_index(records, config, date(2026, 8, 17))

    assert all(size_weeks(index.plan[one]) is not None for one in index.children[PITCH]), (
        "every task under this pitch is sized, so a field-based reading would see nothing wrong"
    )
    rollup = _row(index, PITCH)["rollup"]

    assert rollup["state"] == "unsized", rollup
    assert "1 of its 3 have no length yet" in rollup["why"], rollup


def test_a_container_that_holds_no_appetite_is_given_no_reading_of_one():
    """A project has work under it and no bet of its own, and its appetite cell
    stays as empty as it has always been.

    `_rollup_problems` says this in as many words — "a project is not bet, its
    pitches are, and its span is their rollup" — so a number in that column would
    be a box nobody bought, drawn in a column the row's own rule already empties.
    `unread_fields` is that rule and is asked here rather than restated, so a
    seventh rung needs no edit.

    It is also what keeps this cell and the record page saying one thing. The
    record page builds its Appetite row out of the model's fields, and a project
    has no `person_weeks` field to build it from — so a table drawing `17.4 in
    tasks` there would be the only surface in the app that thinks a project has
    an appetite.
    """
    records, config, _ = load_repo(Path(__file__).resolve().parents[1] / "seed")
    index = build_index(records, config, date(2026, 8, 17))
    containers = [
        record_id
        for record_id, record in index.plan.items()
        if _SIZE_FIELD_NAME in unread_fields(record.kind) and index.children.get(record_id)
    ]

    assert containers, "the corpus has no container with work under it, so nothing was asked"
    for record_id in containers:
        assert _row(index, record_id)["rollup"] is None, record_id
    # And the rungs that DO read one still get it, or this would pass by drawing
    # the cell nowhere at all.
    assert any(_row(index, record_id)["rollup"] for record_id in index.plan)


def test_a_rollup_size_cell_refuses_the_editor_it_could_not_honour(page: str):
    """**A cell that shows a derived number and edits a stored one asks a person
    to type at a value they cannot see.**

    That is the rule the two derived-value columns were closed to editing for in
    the first place, and re-opening them was made safe by the editor opening on
    the written field. It cannot be made safe here: the pitch's size cell no
    longer shows the pitch's appetite at all, it shows what its tasks occupy, so
    an editor on `person_weeks` would be a box holding a number that is nowhere
    on the row. The bet is still typed on the record's own page and at the
    betting table, which is where a pitch's tasks are argued about.

    The refusal is the mechanism this page already had rather than a second one:
    the cell carries the reason, a double-click answers with it, and the class
    says the value is derived. A cell that silently ignores a double-click is
    indistinguishable from a cell that is broken.

    Driven in node, because the rows are built in the browser: which cell is a
    control exists in no rendered file.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const at = (id, col) =>"
        '    tbody.querySelector(`tr[data-id="${id}"] td[data-col="${col}"]`);'
        "  const look = td => ({cls: td.className, field: td.dataset.field || null,"
        "                       record: td.dataset.record || null,"
        "                       why: td.dataset.why || null, tab: td.getAttribute('tabindex'),"
        "                       text: td.textContent.trim(),"
        "                       tip: td.getAttribute('title') || ''});"
        f"  const out = {{pitch: look(at('{PITCH}', 'size')), task: look(at('{TASK}', 'size'))}};"
        f"  openEditor(at('{PITCH}', 'size'));"
        f"  out.opened = !!at('{PITCH}', 'size').querySelector('input, select');"
        "  return out;"
        "})()",
    )
    got = answer["value"]

    # Not a control: no field to write, no record to write it to, and the class
    # that says the number came from somewhere else.
    assert got["pitch"]["field"] is None, got["pitch"]
    assert got["pitch"]["record"] is None, got["pitch"]
    assert "edit" not in got["pitch"]["cls"], got["pitch"]["cls"]
    assert "derived" in got["pitch"]["cls"], got["pitch"]["cls"]
    assert not got["opened"], "the editor opened on a value the cell is not showing"
    # And it says why, in the same place every other computed cell does — so the
    # double-click is answered rather than ignored.
    assert "its tasks need " in got["pitch"]["why"], got["pitch"]["why"]
    # Still on the keyboard's path. Read-only is not out of reach: the sentence
    # this cell carries is the one worth arriving at.
    assert got["pitch"]["tab"] == "-1", got["pitch"]

    # One rung down nothing changed. A task draws its own appetite and edits it.
    assert got["task"]["field"] == "person_weeks", got["task"]
    assert "edit" in got["task"]["cls"], got["task"]["cls"]


def test_the_rollup_cell_says_what_it_is_showing_and_how_it_reads(page: str):
    """The cell draws the tasks' number in the record page's own words, the mark
    for how it reads against the box, and the comparison in a sentence.

    The bet is deliberately not printed beside it — jcanton, 2026-08-27: "the
    colour already says whether it is under, level or over, so repeating the bet
    is a number for nothing" — and the records that make up the sum are not named
    either, because they are the rows directly underneath: the table is a tree.

    The corpus's pitch is `unsized`, and by the case worth having: it holds three
    tasks, one of them done before `end_date` existed, so what the other two
    occupy is a floor and the cell says so rather than painting a verdict on it.
    """
    answer = drive_table(
        page,
        "(() => {"
        f'  const td = tbody.querySelector(`tr[data-id="{PITCH}"] td[data-col="size"]`);'
        "  const mark = td.querySelector('.rollmark');"
        "  return {cls: td.className, text: td.textContent.trim(),"
        "          first: td.children.length ? td.children[0].className : null,"
        "          mark: mark ? mark.textContent : null,"
        "          named: mark ? mark.getAttribute('aria-label') : null,"
        "          role: mark ? mark.getAttribute('role') : null,"
        "          tip: td.getAttribute('title') || ''};"
        "})()",
    )
    got = answer["value"]

    # The tasks' number, in the sentence the record page prints under Appetite —
    # taken off the row rather than written down here, because the union of days
    # two `ready` tasks occupy is measured from the day the page was rendered and
    # a number typed into this file would be right until tomorrow. What the
    # arithmetic comes to is pinned against a fixed date above.
    #
    # `in` and not `==`, and that is about the harness rather than about the
    # cell: `drive.js` keeps an element's OWN text in `textContent` and
    # synthesises the leading text node from it, so a cell holding a `<span>` and
    # a text node answers with the text node alone where a browser answers with
    # both. An equality here would pass in node and fail in Chrome, or the other
    # way round, and say nothing about the page either time.
    said = payload(page)["rows"][PITCH]["rollup"]["text"]
    assert said.endswith(" in tasks"), said
    assert said in got["text"], (got["text"], said)
    # And not the bet, which is 3 and is what this cell used to draw.
    assert "3" not in got["text"].replace(said, ""), got["text"]
    # The mark is an element of its own and the first thing in the cell, so a
    # column of these reads as one column of verdicts rather than as numbers with
    # something after them.
    assert got["first"] == "rollmark", got
    # The reading, as a ground and as a mark: two channels, because the fill is
    # the one a reader with colour blindness does not get.
    assert "roll-unsized" in got["cls"], got["cls"]
    assert got["mark"] == "?", got
    # The mark is named rather than hidden. The words beside it are `2.2 in
    # tasks`, which is the half of this cell that does NOT say whether the bet
    # fits, so a reader who cannot see the ground would be given a number and no
    # reading of it.
    assert got["role"] == "img", got
    assert "have no length yet" in (got["named"] or ""), got
    # The comparison in words, on the cell itself. The box is the calendar weeks
    # the bet bought and not the stated appetite — three person-weeks over one
    # name, which is the same number here only because that name is full-time —
    # and the sentence carries the conversion rather than leaving a reader to
    # find a 3.0 the file does not contain.
    assert "Bet 3 over 1 person, which buys 3.0 weeks; its tasks need " in got["tip"], got["tip"]


def test_the_tint_on_a_rollup_cell_and_the_warning_on_it_cannot_disagree(page: str):
    """**One comparison, drawn once.**

    `_rollup_problems` fires on exactly `elapsed_weeks > budget_weeks`,
    `MARK_COLUMN` routes its `person_weeks` field to this column, and the cell is
    grounded in the severity fill because of it. So the `over` state deliberately
    has no ground of its own: a `.roll-over` rule would be a second copy of
    `--sev-warn-soft` written beside a second copy of the comparison that decides
    it, and the only thing two copies of one rule can ever do is disagree — a
    green cell with a warning triangle in it, or a warned cell with nothing to
    act on.

    Both halves are asked. The states are pinned against the validator's own
    output over a corpus holding every reading, and the stylesheet is resolved
    rather than grepped: a rule being in the sheet says nothing about whether it
    wins, which is the only thing a reader sees.
    """
    from cascade import el, sheet_of

    every = (
        (1.0, ((2.0, "ready"),)),
        (3.0, ((1.0, "ready"),)),
        # A bet its tasks fill exactly. Both sides are read in whole working days
        # for this to be reachable at all, and it is the case a `>=` written into
        # either half would paint warn while the other one said nothing.
        (2.0, ((2.0, "ready"),)),
        # Over the box AND holding something nobody has sized, which is the pair
        # that decides the order the states are tried in: the warning fires on
        # this record, so the cell may not report the reading that has no
        # warning behind it.
        (1.0, ((2.0, "ready"), (None, "shaping"))),
        (None, ((1.0, "ready"),)),
    )
    for bet, kids in every:
        index = rollup_plan(bet, kids)
        state = _row(index, "pitch-000001")["rollup"]["state"]
        warned = [
            problem
            for problem in index.problems
            if problem.record_id == "pitch-000001" and "its tasks need" in problem.message
        ]
        assert bool(warned) == (state == "over"), (bet, kids, state, warned)

    sheet = sheet_of(page)
    where = [el("body"), el("main", id="main"), el("div", "table-scroll"), el("table", id="rows")]
    row = where + [el("tbody"), el("tr")]

    # No rule anywhere in the served sheet reaches `over` — the second copy this
    # test is written about would be one, whatever it painted — so the ground the
    # cell is drawn in is the mark's, resolved rather than assumed.
    assert not [one for one in sheet.rules if "roll-over" in one.selector], [
        one.selector for one in sheet.rules if "roll-over" in one.selector
    ]
    over = row + [el("td", "derived roll-over sev-cell-warn", data_col="size")]
    assert sheet.value(over, "background") == "var(--sev-warn-soft)", sheet.winner(
        over, "background"
    )

    # And a blocker on the appetite of a record whose tasks happen to fit beats
    # the green, on weight and not on the order this sheet ends up in: the rollup
    # grounds are one class each, which is the lightest rule that can reach these
    # cells.
    fits = row + [el("td", "derived roll-under sev-cell-blocker", data_col="size")]
    assert sheet.value(fits, "background") == "var(--sev-blocker-soft)", sheet.winner(
        fits, "background"
    )
    # With no problem on it, the reading is what paints.
    under = row + [el("td", "derived roll-under", data_col="size")]
    assert sheet.value(under, "background") == "var(--st-done-soft)", sheet.winner(
        under, "background"
    )
    # `level` is `.inherited`'s own declaration and not a second rule holding the
    # same colour: the class already means "this value came from the work
    # underneath", which is what a bet its tasks fill exactly is.
    level = row + [el("td", "derived roll-level", data_col="size")]
    inherited = row + [el("td", "inherited", data_col="reviewers")]
    assert sheet.value(level, "background") == sheet.value(inherited, "background")
    assert sheet.value(level, "background") == "var(--st-ready-soft)"


def test_the_number_in_the_size_cell_is_the_number_the_record_page_prints():
    """One fact, one implementation, pinned from both ends.

    This repository has been bitten four times by one fact written twice, and the
    fourth was this exact number: the record page read `index.progress[id].total`
    while `check` summed only the sized children, so the page printed a larger
    number than the one the validator was warning about. Both read
    `Span.elapsed_weeks` now, and this cell is the third reader — a table drawing
    `5.6 in tasks` beside a record page saying `5.1` would be the same defect
    wearing a new hat, and nothing else on either page would notice.
    """
    from openproj.render import STATIC, _fact_rows

    records, config, _ = load_repo(Path(__file__).resolve().parents[1] / "seed")
    index = build_index(records, config, date(2026, 8, 17))
    checked = 0
    for record_id, record in index.plan.items():
        rollup = _row(index, record_id)["rollup"]
        appetite = [
            row
            for row in _fact_rows(index, record, STATIC)
            if str(row["label"]).startswith("Appetite")
        ]
        # `weeks is None` is the one reading with no number to pin: nothing under
        # that record has a length, so the cell says "no length yet" and the
        # record page draws the appetite field the way it draws any other field
        # nothing has been computed from. Two different sentences about the same
        # record, and neither is a number, so there is nothing here for them to
        # disagree about.
        if rollup is None or rollup["weeks"] is None or not appetite:
            continue
        assert rollup["text"] in str(appetite[0]["display"]), (record_id, rollup, appetite[0])
        checked += 1
    assert checked, "no record in the corpus draws this cell, so nothing was pinned"


def test_every_control_on_the_create_form_has_a_name(new_page: str):
    """A `<dt>`/`<dd>` pair is a caption to a reader and two unrelated blocks of
    text to everything else, so not one control on this form had a name."""
    facts = re.search(r'<dl id="facts">(.*?)</dl>', new_page, re.S).group(1)
    named = dict(re.findall(r'<label for="([^"]+)">([^<]+)</label>', facts))

    assert named, "the labels are the whole of the fix"
    for control_id, word in named.items():
        # A label points at a control that is on the page, or it is a name the
        # reader is told about and cannot reach.
        assert re.search(
            rf'<(?:input|select|textarea|button)[^>]*\bid="{control_id}"', new_page
        ), word
    for field in ("owner", "developers", "reviewers", "cycle", "priority"):
        assert f"new-{field}" in named, field
        assert named[f"new-{field}"] == LABELS[field]

    # Status has no `<label for>`, and must not: its control is a group of radios
    # and a label names one element. The group names itself. See the same note in
    # `test_every_control_on_the_form_has_a_name`.
    assert "new-status" not in named
    assert 'role="radiogroup" aria-label="Status"' in new_page

    # The two boxes that are not facts: the title is the page's own heading and
    # the body is the document, so neither has a `<dt>` to hang a label on.
    assert re.search(r'<input name="title"[^>]*aria-label="Title"', new_page)
    assert re.search(r'<textarea name="body"[^>]*aria-label="Shaping document"', new_page, re.S)
    # And the page says what it is, which it did not: its `<h1>` was an empty
    # input.
    assert "<h1>New record</h1>" in new_page


# --------------------------------------------------------------------------- #
# 8. A row you type into
#
# Creating a record meant leaving the table for `/new`, which is the right page
# for writing a pitch properly and the wrong one for "and a task for the docs".
# The `+` row is the same act at the scale of a row: pick the kind, fill in the
# columns that kind has, press Create — through the same `POST /api/record`,
# because two ways to create a record is two sets of rules about what a new
# record must carry, and they disagree by Thursday.
#
# The rows are drawn by the page's own script, so most of what is asserted below
# is asserted by running that script against the page's own markup and handing
# `fetch` the answers a server really gives.
# --------------------------------------------------------------------------- #


# Enough turns of the microtask queue for a write path to run to its end. The
# driver queues timers rather than firing them, so nothing here can be waited for
# with a clock — and a `fetch` that resolves immediately still takes one turn per
# `await`, of which a create has half a dozen.
SETTLE = "for (let i = 0; i < 50; i++) await Promise.resolve();"


def drive_table(page: str, expression: str, replies: list[dict] | None = None) -> dict:
    """The table's own script, run against the table's own markup.

    `page=True` because every claim below is about what the script does to the
    page it is on — which row it drew, which one it refused, what it put in the
    live region — and a shim that answers those from a phantom is a shim
    agreeing with itself.
    """
    from test_injection import run_js

    answer = run_js(page, expression, page=True, replies=replies or [])
    assert answer["settled"], (
        "the expression never settled: something in the write path hung, which in "
        "a browser is a row that stays half-created with nothing said"
    )
    assert not [error for error in answer["errors"] if error.startswith("expression:")], answer[
        "errors"
    ]
    return answer


def test_the_table_ends_in_a_row_that_makes_one(page: str):
    """The `+` is the last row of the table and not a button above it.

    Where a plan grows is where a plan ends, and a control that lives outside the
    rows is a control that has to be found. It is drawn after whatever the
    filters left — including after all three empty states, because a plan with
    nothing in it is exactly when the way to put something in it has to be on
    screen — and it is never filtered, because a row that does not exist yet
    cannot match a filter.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const rows = [...tbody.querySelectorAll('tr')];"
        "  const last = rows[rows.length - 1];"
        "  return {adders: tbody.querySelectorAll('tr.adder').length,"
        "          lastIsAdder: last.classList.contains('adder'),"
        "          control: !!last.querySelector('button')};"
        "})()",
    )

    assert answer["value"] == {"adders": 1, "lastIsAdder": True, "control": True}


def test_an_empty_plan_still_offers_the_row_that_would_end_it(client: TestClient):
    """Empty must not look like broken, and an empty table that also has no way to
    add anything looks like a tool that has not finished loading.

    The sentence stays what it was — this plan has no records yet — and the
    control sits directly under it, which is what turns a statement into an
    invitation.
    """
    from openproj.model import Config
    from openproj.render import render_table

    page = render_table(
        build_index([], Config(), date(2026, 8, 17)), base_commit="deadbee", may_write=True
    )
    answer = drive_table(
        page,
        "(() => ({empty: !!tbody.querySelector('tr.nothing'),"
        "         adder: !!tbody.querySelector('tr.adder'),"
        "         order: [...tbody.querySelectorAll('tr')]"
        "           .map(tr => tr.getAttribute('class'))}))()",
    )

    assert answer["value"]["empty"], "the empty sentence is still drawn"
    assert answer["value"]["adder"], "and the way out of it is drawn under it"
    assert answer["value"]["order"] == ["nothing", "adder"]


def test_a_rendered_file_offers_no_row_to_type_into(seed_root: Path, tmp_path: Path):
    """`openproj render` writes files, and a file has no server to create with.

    The whole of the draft lives inside the editable branch, so an export does
    not carry the code at all rather than carrying it and refusing — the same
    line the rest of this page already draws.
    """
    records, config, _ = load_repo(seed_root)
    render_static(build_index(records, config, date(2026, 8, 17)), tmp_path)
    exported = script((tmp_path / "table.html").read_text(encoding="utf-8"))

    assert "function adderHtml" not in exported
    assert "+ New row" not in exported
    assert "/api/record" not in exported


def test_the_new_row_offers_the_fields_that_kind_has_and_no_others():
    """A project has no appetite of its own and a pitch is the kind that is
    shaped, and the row knows that because the models do.

    Derived from `_new_row_fields`, which is derived in turn from `EDITABLE` and
    the models' own fields — so this cannot pass by agreeing with a list somebody
    typed twice. `size` is the one column that is not simply its own field: on a
    stored row it shows an appetite or an assumed default and refuses to be
    typed into, and on a row that does not exist yet there is no assumption
    standing in for a decision.
    """
    fields = _new_row_fields()

    assert fields["pitch"]["size"] == "person_weeks"
    assert fields["task"]["size"] == "person_weeks"
    assert "size" not in fields["project"], "a project has no size of its own"
    # The three columns that show one value and write the one underneath it.
    # `start` joined `size` here on 2026-08-27: it shows the scheduled day and
    # writes `start_date`, the earliest the work may begin, which is a field a
    # person owns on every kind the scheduler dates. `end` joined them when a
    # done record's End cell stopped being a forecast — it writes `end_date`, and
    # a record created straight into `done` is exactly where that is typed.
    assert fields["task"]["start"] == "start_date"
    assert fields["task"]["end"] == "end_date"
    assert "start" not in fields["product"], "a product is never scheduled"
    assert "end" not in fields["product"], "nor does it ever finish"
    for kind, columns in fields.items():
        assert "id" not in columns, f"the server mints the id, not the browser ({kind})"
        for derived in ("blocked_by", "progress"):
            assert derived not in columns, f"{derived} is counted, not typed ({kind})"
        for column, field in columns.items():
            assert field in EDITABLE, f"{column} writes to a field nobody owns"


def test_the_row_says_which_columns_it_cannot_be_typed_into_and_why(page: str):
    """Two different reasons a cell takes nothing, and a blank cell says neither.

    A project has no Appetite; nobody has a Blockers count, because it is counted
    from the records that name this one. Both are drawn as cells that cannot be
    filled in, and each carries the sentence that belongs to it — asked of the
    map rather than listed in the page, so a column that becomes kind-only later
    explains itself without this line changing.

    `blocked_by` and not one of the dates, which is what this asked until the
    dates became controls. `start` stopped being one of these on 2026-08-27, when
    the column began writing `start_date`, and `end` stopped when a done record's
    End cell turned out to be showing the `end_date` its own file records. What
    is left in this half of the test is the column with no field under it at all.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  openDraft(); chooseKind('project');"
        "  const tip = column => {"
        '    const td = tbody.querySelector(`tr.draft td[data-col="${column}"]`);'
        "    return [td.getAttribute('class'), td.getAttribute('title')];"
        "  };"
        "  return {size: tip('size'), blocked: tip('blocked_by'), start: tip('start'),"
        "          end: tip('end'), title: tip('title')};"
        "})()",
    )
    got = answer["value"]

    assert got["size"][0] == "draft-none"
    assert got["size"][1] == "A project has no appetite"
    assert got["blocked"][0] == "draft-none"
    assert "Counted from" in got["blocked"][1], "the page's own sentence, not a new one"
    assert "edit" in got["start"][0], "a project is scheduled, so it has a start to set"
    assert "edit" in got["end"][0], "and an end to record when it finishes"
    assert "edit" in got["title"][0], "and the column it does have is a control"


def test_the_kind_is_chosen_first_and_the_row_follows_from_it(page: str):
    """ "First choose the kind, then set the fields" — because until the kind is
    chosen there is no answer to which fields the row even has.

    Switching it afterwards keeps what has been typed, which is the lesson the
    create form already paid for: a title typed before switching used to be a
    title typed again. What does not survive is a value the new kind has no
    column for — a size typed while the row was a task is not a project's to
    carry, and posting it is a 422 quoting a field that is no longer on screen.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  openDraft();"
        "  const before = !!tbody.querySelector('tr.draft');"
        "  chooseKind('task');"
        "  stage('title', 'A chore nobody pitched');"
        "  stage('person_weeks', '2');"
        "  const asTask = JSON.stringify(DRAFT.fields);"
        "  chooseKind('project');"
        "  return {before, after: !!tbody.querySelector('tr.draft'),"
        "          asTask, asProject: JSON.stringify(DRAFT.fields)};"
        "})()",
    )
    got = answer["value"]

    assert got["before"] is False, "no row before there is a kind to draw it from"
    assert got["after"] is True
    assert json.loads(got["asTask"])["person_weeks"] == 2
    kept = json.loads(got["asProject"])
    assert kept["title"] == "A chore nobody pitched", "the typing survives the switch"
    assert "person_weeks" not in kept, "a project has no appetite to carry"
    # The two a record is created with, shown rather than left blank: a cell that
    # silently becomes `thinking` on save is the row lying about what it will
    # write. Both are read off the model in `table.py`, so this moved on its own
    # when the ladder gained a rung at its foot — which is what the word here is
    # asserting: that the row shows the default rather than a copy of it.
    assert kept["status"] == "thinking" and kept["priority"] == "medium"


def test_a_row_created_inline_goes_through_the_one_create_route(page: str):
    """One POST, to the route the create form uses, carrying no id and no path.

    An id chosen by a browser is a path chosen by a browser the moment it becomes
    `tasks/<id>.md`. The body is the kind's own template — the same map `/new`
    offers — because a pitch made here has to be the same document as a pitch
    made there; a plan where a shaping template depends on which page somebody
    happened to use is a plan with two kinds of pitch in it.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task');"
        "  stage('title', 'Write the migration note');"
        f" await createDraft(); {SETTLE}"
        "  return document.getElementById('state').textContent;"
        "})()",
        replies=[
            {
                "status": 201,
                "json": {"id": "task-a1b2c3", "outcome": "committed", "commit": "c0ffee"},
            },
            {"status": 200, "json": {"rows": {}, "problems": []}},
        ],
    )
    posts = [call for call in answer["calls"] if call["method"] == "POST"]

    assert len(posts) == 1 and posts[0]["url"] == "/api/record"
    sent = json.loads(posts[0]["body"])
    assert sent["fields"]["kind"] == "task"
    assert sent["fields"]["title"] == "Write the migration note"
    assert "id" not in sent["fields"], "the server mints it"
    assert sent["base_commit"], "a create is compared against the commit the page was drawn at"
    assert "## Progress" in sent["body"], "the kind's own template, as `/new` would have given it"
    # Both halves, and the whole sentence. `"task-a1b2c3" in value` was the
    # assertion here, which the id alone satisfies — and this is one of the two
    # announcements on the page that is documented as needing both: the id was
    # minted a moment ago and nobody has seen it before, while the title is the
    # only half the person who just typed it recognises.
    assert answer["value"] == "Created Write the migration note (task-a1b2c3)", answer["value"]


def test_the_created_row_is_re_read_rather_than_invented(page: str):
    """A new row's dates, its size, what it blocks and which project it counts
    against are the server's arithmetic.

    Drawn from what was posted, the row would arrive with every scheduler column
    empty and would fill in on the next reload — which is the same defect as a
    stale table, one row wide. So the page re-reads the payload it was built
    from, and the page moves forward with the repository: the commit the create
    returned becomes the base the next save is compared against.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task'); stage('title', 'A new row');"
        f" await createDraft(); {SETTLE}"
        "  return {base: BASE.value, rows: Object.keys(DATA.rows).length, draft: DRAFT};"
        "})()",
        replies=[
            {
                "status": 201,
                "json": {"id": "task-a1b2c3", "outcome": "committed", "commit": "c0ffee"},
            },
            {
                "status": 200,
                "json": {
                    "rows": {"task-a1b2c3": {"id": "task-a1b2c3", "predicates": []}},
                    "problems": [],
                },
            },
        ],
    )

    assert [call["url"] for call in answer["calls"]] == ["/api/record", "/api/table.json"]
    assert answer["value"]["base"] == "c0ffee"
    assert answer["value"]["rows"] == 1, "the table is the plan as it is now, not as it was"
    assert answer["value"]["draft"] is None, "and the row that was typed is a record now"


def test_a_row_with_no_title_is_never_sent(page: str):
    """A title at minimum, refused here rather than by the server.

    The server refuses a titleless row too — what it would commit does not read
    back as a record — but it refuses it as YAML, and the reason a row needs a title is not
    about YAML: it is that a row with none is a row nobody can find again, in a
    table whose first column is a mint-fresh id nobody has ever seen. Everything
    else a status demands is left to `validate_all`, which is the only thing that
    knows the rules and which of them a record is old enough to be held to.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('pitch');"
        "  stage('owner', 'ann');"
        f" await createDraft(); {SETTLE}"
        "  return {said: [...document.getElementById('draft-problems').children]"
        "            .map(li => li.textContent),"
        "          hidden: document.getElementById('draft-problems').hidden,"
        "          kept: JSON.stringify(DRAFT.fields)};"
        "})()",
    )
    got = answer["value"]

    assert answer["calls"] == [], "nothing was sent"
    assert got["hidden"] is False
    assert got["said"] == ["A row needs a title — it is how anybody finds it again."]
    assert json.loads(got["kept"])["owner"] == "ann", "and nothing typed was thrown away"


def test_what_the_server_refuses_a_row_with_is_shown_beside_it(page: str):
    """The client's check is a courtesy and the server's answer is the truth.

    A create is refused with every blocker at once, and each one is a sentence
    about a field. They land in the bar under the row — a create has no row to
    sit beside, and `#row-conflict` is for a save that collided — as text nodes,
    because a Problem quotes whatever the plan holds.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('pitch'); stage('title', 'A bet'); stage('status', 'ready');"
        f" await createDraft(); {SETTLE}"
        "  return {said: [...document.getElementById('draft-problems').children]"
        "            .map(li => li.textContent),"
        "          draft: !!DRAFT};"
        "})()",
        replies=[
            {
                "status": 422,
                "json": {
                    # `drawn` beside `message`, because a Problem carries both
                    # and a page draws the day-first one: neither of these
                    # sentences names a date, so here they are the same string.
                    "problems": [
                        {
                            "severity": "blocker",
                            "record_id": "pitch-000000",
                            "field": "owner",
                            "message": "a ready record needs an owner",
                            "drawn": "a ready record needs an owner",
                        },
                        {
                            "severity": "blocker",
                            "record_id": "pitch-000000",
                            "field": "developers",
                            "message": "a ready record needs somebody on it",
                            "drawn": "a ready record needs somebody on it",
                        },
                    ]
                },
            }
        ],
    )
    got = answer["value"]

    assert got["said"] == ["a ready record needs an owner", "a ready record needs somebody on it"]
    assert got["draft"] is True, "the row is still there, with everything typed into it"


def test_a_half_filled_row_is_not_remembered_anywhere(page: str):
    """A reload loses it, and that is the decision rather than the oversight.

    A draft kept in `localStorage` is a record of the plan that is not in git,
    that nobody can review and that no base commit covers — the one draft this
    app does keep, on the detail page, has to carry the commit it was drafted
    against precisely so that it can say it has gone stale. That is worth paying
    for a shaping document somebody spent an hour on. It is not worth paying for
    four short fields with Create sitting under them.

    What the draft does survive is a redraw: it lives in one variable and
    `draw()` builds every row from state, so sorting the table with a row half
    typed does not cost the typing.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  openDraft(); chooseKind('task'); stage('title', 'Half a thought');"
        "  draw();"
        "  const cell = tbody.querySelector('tr.draft td[data-field=\"title\"]');"
        "  return cell.textContent;"
        "})()",
    )

    assert answer["value"] == "Half a thought", "a redraw keeps it"
    assert answer["stored"] == {}, "and nothing outlives the page"


def test_a_row_created_inline_lands_as_a_commit_with_the_right_kind_and_author(
    client: TestClient, repo_path: Path
):
    """The end of it, in git: the file, its kind, its directory, and who gets the
    credit.

    The author is the session and only the session — it is the team's only audit
    trail and it is worth exactly what the guarantee that nobody can name
    themselves in a request body is worth. This posts what the row posts: a kind,
    a title, the status and priority the row showed, and the kind's template as
    the body.
    """
    made = create(
        client,
        {
            "kind": "task",
            "title": "Write the migration note",
            "status": "shaping",
            "priority": "medium",
        },
        body="## Problem\n\n## Progress\n\n- [ ]\n",
    )

    assert made.status_code == 201
    new_id = made.json()["id"]
    assert new_id.startswith("task-")
    stored = file_at(repo_path, made.json()["commit"], f"tasks/{new_id}.md")
    assert "kind: task" in stored and "title: Write the migration note" in stored
    assert "## Progress" in stored, "the shaping document is the record"
    commit = commit_at(repo_path, made.json()["commit"])
    assert commit.author.name == ANN.login
    assert new_id in commit.message
    # And it is in the plan the moment it is committed, which is what the row
    # re-reads to draw itself.
    assert new_id in client.get("/api/table.json").json()["rows"]


# --------------------------------------------------------------------------- #
# 9. A row you move
#
# Dropping A on B makes B the parent of A. The rule about which kind may hold
# which is `model.PARENT_KINDS` and is shipped to the page, because a drop that
# would break it has to be refused while the mouse is still down — a rule that
# only answers after the request is a rule somebody meets as a 422.
#
# The two drags on this page do not overlap by construction: a grab in `thead` is
# a column being resized (a `pointerdown` on a `<th>`), a grab in `tbody` is a
# row being moved (a native drag that starts on a handle inside a `<td>`), and no
# element carries both.
# --------------------------------------------------------------------------- #


# Picking a row up by its grip, exactly as a browser does it.
PICK_UP = """
  const grip = tbody.querySelector('tr[data-id="%(id)s"] .rowgrip');
  const start = new Event('dragstart');
  start.target = grip;
  tbody.dispatchEvent(start);
"""

# Dragging over a row, and what it answered. `defaultPrevented` is the answer:
# calling it is the whole of "you may drop here", and a row refuses by not.
OVER = """
  const over = new Event('dragover');
  over.target = tbody.querySelector('%(where)s');
  tbody.dispatchEvent(over);
"""


def test_the_rule_the_page_refuses_with_is_the_model_s(page: str):
    """Not three lines of JavaScript saying the same thing.

    This map was widened yesterday — a task may now hang straight off a project —
    and a page still refusing that would be the tool arguing with its own
    validator, in the one direction where the page wins: the drop never happens,
    so nothing is ever refused loudly enough to notice.
    """
    carried = payload(page)["parent_kinds"]

    assert carried == {kind: list(kinds) for kind, kinds in PARENT_KINDS.items()}
    assert "PARENT_KINDS[child.kind]" in script(page), "and it is what the refusal reads"


def test_a_drop_that_breaks_containment_is_refused_before_it_is_sent(page: str):
    """A task cannot hold a task, and the row that cannot take it says so from the
    moment the other one is picked up — not after a save comes back 422.

    Two channels, because one of them is the browser's: the row is drawn refusing
    it, and `dragover` never calls `preventDefault` on it, which is what makes
    the browser draw its own no-drop cursor and — the part that matters — what
    stops `drop` from firing at all. The refusal is structural rather than a
    check at the other end that somebody has to remember to write.
    """
    answer = drive_table(
        page,
        "(() => {"
        + PICK_UP % {"id": TASK}
        + OVER % {"where": f'tr[data-id="{OTHER}"] td'}
        # The mark this gesture adds, not the whole class list: a row also
        # carries how deep in the tree it is drawn, and reading the attribute
        # made this test fail on a row moving one level in.
        + f"  const target = tbody.querySelector('tr[data-id=\"{OTHER}\"]');"
        + "  const drawn = ['can-hold', 'no-hold']"
        + "    .filter(one => target.classList.contains(one)).join(' ');"
        + "  const drop = new Event('drop');"
        + f"  drop.target = tbody.querySelector('tr[data-id=\"{OTHER}\"] td');"
        + "  tbody.dispatchEvent(drop);"
        "  return {allowed: over.defaultPrevented, drawn, moving: MOVING};"
        "})()",
    )
    got = answer["value"]

    assert got["allowed"] is False, "the drop was never permitted"
    assert got["drawn"] == "no-hold", "and the row it would have landed on shows it"
    assert "table.moving tr.no-hold > td" in page, "which is a rule that paints something"
    # A browser would not have delivered the drop at all, having refused it above.
    # Delivered by hand anyway, nothing is written: a refusal that only holds
    # while the browser is co-operating is not a refusal.
    assert answer["calls"] == [], "and no request was made even so"


def test_a_row_that_may_hold_it_says_so_before_the_mouse_arrives(page: str):
    """The other half of the same claim, and the one that makes it a design rather
    than a refusal: every row is marked the moment a row is picked up, so where a
    move can land is visible without hunting for it.

    On the cells and not on the `<tr>`, because the two frozen columns paint a
    background of their own and a row-level colour is drawn underneath them —
    the id and the title would have been the two cells that did not answer.
    """
    answer = drive_table(
        page,
        "(() => {" + PICK_UP % {"id": TASK} + "  const seen = {};"
        "  for (const tr of tbody.querySelectorAll('tr[data-id]'))"
        # A row may already carry the stripe that says something on it is wrong,
        # so what is read here is the mark this gesture adds, not the class list.
        "    seen[tr.dataset.id] = ['can-hold', 'no-hold']"
        "      .filter(one => tr.classList.contains(one)).join(' ');"
        "  return {seen, table: table.classList.contains('moving')};"
        "})()",
    )
    seen = answer["value"]["seen"]

    assert answer["value"]["table"] is True
    assert seen[PROJECT] == "can-hold", "a task may hang straight off a project"
    assert seen[PITCH] == "no-hold", "and it is already in that one"
    assert seen[OTHER] == "no-hold", "and a task holds nothing"
    assert seen[TASK] == "", "the row in your hand is not a target"
    assert "table.moving tr.can-hold > td" in page


def test_a_row_that_belongs_to_nothing_is_never_offered_a_move(page: str):
    """The top of the ladder has no handle at all.

    A control that is drawn and then refuses is a control that has to be tried;
    the missing grip says the same thing without a sentence — and the cell still
    carries one for the reader who asks, because an absence explains nothing on
    its own.

    Which kinds belong to nothing is asked of the page's own `PARENT_KINDS`
    rather than named here. It was `project` until a `product` was added above
    it, and this test passed for the wrong reason the whole way: a project now
    has somewhere to go, and the row with nowhere to go is a kind this corpus
    does not contain. Since the flip the set holds three — the product because
    it is the top of the tree, the two inbox kinds because an issue belongs to
    nothing (`under=()` on their rungs) — and the page's `movable` must refuse
    all of them, the inbox pair even though, being unplanned, they never have
    a row on this table to grow a grip in the first place: the payload ships
    every kind, and a gesture must refuse even a row that should not exist.
    """
    answer = drive_table(
        page,
        "(() => {"
        '  const grip = id => !!tbody.querySelector(`tr[data-id="${id}"] .rowgrip`);'
        "  const top = Object.keys(PARENT_KINDS)"
        "    .filter(k => !(PARENT_KINDS[k] || []).length);"
        + f"  return {{project: grip('{PROJECT}'), task: grip('{TASK}'),"
        + "           top: top, movable: top.map(k => movable({kind: k})),"
        + "           said: moveTip({kind: top[0]})};"
        + "})()",
    )
    got = answer["value"]

    tops = [kind for kind in KIND_NAMES if not PARENT_KINDS[kind]]
    assert got["top"] == tops, got["top"]
    assert set(tops) == {"product", "issue", "note"}, (
        "spelled out once so the derivation above cannot drift with the code"
    )
    assert got["movable"] == [False] * len(tops)
    assert got["said"] == "A product belongs to nothing, so there is nothing to file it under"
    # And the two kinds this corpus does hold both have somewhere to go now.
    assert got["project"] is True and got["task"] is True


def test_a_drop_is_one_patch_of_one_field_through_the_save_path(page: str):
    """A parent is a field like any other: the same PATCH, the same base commit,
    the same one-key body, the same 409.

    The gesture is new; the save path is not. A drop that posted the row would
    overwrite whatever somebody else changed while this tab was open, and a drop
    that carried a body would rewrite the shaping document it was dragged by.
    """
    answer = drive_table(
        page,
        "(async () => {"
        + PICK_UP % {"id": TASK}
        + OVER % {"where": f'tr[data-id="{PROJECT}"] td'}
        + "  const drop = new Event('drop');"
        "  drop.target = tbody.querySelector('tr[data-id=\"%s\"] td');"
        "  tbody.dispatchEvent(drop);"
        f" {SETTLE}"
        "  return {moving: MOVING, said: document.getElementById('state').textContent};"
        "})()" % PROJECT,
        replies=[
            {"status": 200, "json": {"outcome": "committed", "commit": "c0ffee", "conflict": None}},
            {"status": 200, "json": {"rows": {}, "problems": []}},
        ],
    )
    patches = [call for call in answer["calls"] if call["method"] == "PATCH"]

    assert len(patches) == 1, "one drop, one commit"
    assert patches[0]["url"] == f"/api/record/{TASK}"
    sent = json.loads(patches[0]["body"])
    assert sent["fields"] == {"parent": PROJECT}, "one field travels, and it is the parent"
    assert sent["body"] is None, "an empty body is a replacement, not an omission"
    assert sent["base_commit"], "compared against the commit the page was drawn at"
    assert answer["value"]["moving"] is None, "and the table is not still holding it"
    # The whole sentence, and both rows by the name they are drawn under. This
    # asserted `PROJECT in said`, which a page that announced `task-c00001 is now
    # in proj-a10000` satisfied — the id in a sentence a person reads is the
    # thing this branch went through the app to remove, so the assertion may not
    # be one an id passes.
    assert answer["value"]["said"] == f"{TASK_TITLE} is now in {PROJECT_TITLE}", (
        "the move is announced, and by the two rows' names, not only drawn"
    )


def test_a_row_can_be_taken_out_of_what_holds_it(page: str):
    """Unparenting is a drop like any other, onto the one row that is not a
    record: the `+` row at the bottom.

    It is the same idea said the same way — under everything, outside the tree —
    and it is the only target that is always on screen, because that row is
    sticky against the bottom of the scroll box. It offers itself only while
    something is being moved, and only when there is something to take it out of;
    a row that belongs to nothing is not offered a way to belong to less.

    Out of the pitch is INTO the project the pitch is in — jcanton, 2026-10-12,
    "move-out should always move to the upper parent". It sent `parent: null`,
    which took the task out of the project as well, and the bar said nothing
    about where it would land.
    """
    answer = drive_table(
        page,
        "(async () => {"
        + PICK_UP % {"id": TASK}
        + "  const out = document.getElementById('unparent');"
        "  const offered = {hidden: out.hidden, said: out.textContent};"
        + OVER
        % {"where": "tr.adder"}
        + "  const drop = new Event('drop');"
        "  drop.target = tbody.querySelector('tr.adder td');"
        "  tbody.dispatchEvent(drop);"
        f" {SETTLE}"
        "  return {offered, allowed: over.defaultPrevented,"
        "          said: document.getElementById('state').textContent};"
        "})()",
        replies=[
            {"status": 200, "json": {"outcome": "committed", "commit": "c0ffee"}},
            {"status": 200, "json": {"rows": {}, "problems": []}},
        ],
    )
    got = answer["value"]

    assert got["offered"]["hidden"] is False
    assert got["offered"]["said"] == f"Take {TASK_TITLE} out of {PITCH_TITLE}, into {PROJECT_TITLE}"
    assert got["allowed"] is True
    sent = json.loads(answer["calls"][0]["body"])
    assert sent["fields"] == {"parent": PROJECT}, "out of the pitch and into its project"
    assert got["said"] == f"{TASK_TITLE} is now in {PROJECT_TITLE}"


def test_a_reparent_leaves_no_derived_column_stale(client: TestClient, page: str):
    """A drop changes what the scheduler draws, and on rows nobody dragged.

    Moving a task out of a pitch changes that pitch's start, its progress and the
    project's rollup — three derived columns on two other rows. The rule one
    screen up in the source, that a save re-reads the problems and never the
    forecast, is about not moving dates under somebody who is mid-edit; a drop is
    a gesture that is over, and a table that does not move after one looks like a
    drop that did nothing.

    Both halves are asserted with the server's own answer: what the payload says
    after the write, and what the page draws when it is handed exactly that.
    """
    before = client.get("/api/table.json").json()
    moved = save(client, TASK, {"parent": PROJECT})
    after = client.get("/api/table.json").json()

    assert moved.status_code == 200
    assert before["rows"][TASK]["parent"] == PITCH
    assert after["rows"][TASK]["parent"] == PROJECT
    # The rows that were not touched and moved anyway.
    assert after["rows"][PITCH]["progress_text"] != before["rows"][PITCH]["progress_text"]
    assert after["rows"][PITCH]["start"] != before["rows"][PITCH]["start"]

    answer = drive_table(
        page,
        "(async () => {"
        + PICK_UP % {"id": TASK}
        + OVER % {"where": f'tr[data-id="{PROJECT}"] td'}
        + "  const drop = new Event('drop');"
        "  drop.target = tbody.querySelector('tr[data-id=\"%s\"] td');"
        "  tbody.dispatchEvent(drop);"
        f" {SETTLE}"
        # The progress column is a bar now and carries its count in the bar's own
        # tooltip; the date columns are drawn short. Both are read where they are
        # drawn rather than where they used to be.
        "  const cell = column => tbody.querySelector("
        '    `tr[data-id="%s"] td[data-col="${column}"]`);'
        "  const meter = cell('progress').querySelector('.meter');"
        # `getAttribute` and not `.title`: the driver's DOM reflects attributes,
        # not every property a browser mirrors them onto.
        "  return {progress: meter ? (meter.getAttribute('title') || '') : '',"
        "          start: cell('start').textContent.trim()};"
        "})()" % (PROJECT, PITCH),
        replies=[
            {"status": 200, "json": moved.json()},
            {"status": 200, "json": after},
        ],
    )
    got = answer["value"]

    assert after["rows"][PITCH]["progress_text"] in got["progress"], (
        "the pitch's progress is what the plan says now, not what it said before the drop"
    )
    # `2026-07-14` is drawn `26.07.14`: two date columns of ten characters each
    # were what made every row on a laptop two lines tall. The row still carries
    # the ISO string, which is what the sort reads and what this compares against.
    year, month, day = after["rows"][PITCH]["start"].split("-")
    # Day first — `14.07` — with the two-digit year trailing in its own element,
    # which the column drops when it tightens. `startswith`, because the driver's
    # DOM does not gather a nested span's text into its parent's `textContent`
    # the way a browser does, so the year may or may not be in what comes back.
    assert got["start"].startswith(f"{day}.{month}"), got["start"]
    # Asked of what FOLLOWS the day and month, never of the whole cell: the
    # start here is derived from today, and on the twentieth of any month the
    # day itself is `20` — so `'20' not in '20.10'` failed on 2026-10-20 with
    # nothing drawn wrong. A century, if one were drawn, can only be after it.
    trailing = got["start"][len(f"{day}.{month}") :]
    assert year[:2] not in trailing, "the century is still being drawn"


def test_a_column_is_dragged_in_the_header_and_a_row_in_the_body(page: str):
    """The one invariant that keeps the two gestures apart: a grab that starts in
    `thead` resizes a column and a grab that starts in `tbody` moves a row, and
    neither may fire the other.

    They are different mechanisms as well as different regions — the column grip
    is a `pointerdown` handler on a `<th>`, the row grip is a native drag on a
    handle inside a `<td>` — so there is no element that carries both and no
    ordering between them to get right. The narrower rule, that a row is picked
    up by its grip rather than anywhere in its body, is the same rule said more
    strictly: it is what keeps a cell's text selectable and the editor a cell
    opens usable.
    """
    body = script(page)
    # The header's grip, and everything the header does with a grab.
    column = re.search(r"headers\.forEach\(\(th, i\) => \{\n.*?\n\}\);", body, re.S).group(0)

    assert "grip.onpointerdown = event => {" in column and "th.append(grip);" in column
    # `dragging` is the column resize's own flag and says nothing about a native
    # drag; what would make a header start one is either of these, and neither is
    # anywhere in it.
    assert "draggable" not in column and "dragstart" not in column
    # The body's, and it only starts on the handle.
    for gesture in ("dragstart", "dragover", "drop", "dragend"):
        assert f"tbody.addEventListener('{gesture}'" in body, gesture
    assert "tbody.addEventListener('pointerdown'" not in body, (
        "nothing in the rows listens for the gesture that resizes a column"
    )
    row = re.search(r"tbody\.addEventListener\('dragstart'.*?\n  \}\);", body, re.S).group(0)
    assert "event.target.closest('.rowgrip')" in row, "a row is picked up by its grip"
    assert "event.preventDefault();" in row, "and a selection dragged out of a cell is not a move"
    assert "th" not in re.sub(r"[a-zA-Z]th|th[a-zA-Z]", "", row), "the header is not in reach"
    # And the handle itself is only ever drawn into a cell of the id column.
    assert 'class="rowgrip" draggable="true"' in body
    assert not re.search(r"<th[^>]*draggable", page), "no header is draggable"


def test_a_row_can_be_moved_without_a_mouse(page: str):
    """Dragging is a mouse gesture, and this page has a skip link because somebody
    will arrive without one.

    So the move has a keyboard equal rather than a documented gap, and it is the
    same move: Enter on the id cell — the cell that is the row's own name, and
    where the grip is drawn — picks the row up, the arrows that already walk the
    grid carry it, Enter on a row files it there and Escape leaves it where it
    was. The same rows are lit, the same rows refuse, and the same PATCH is sent.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  const press = (id, column, key) => {"
        "    const event = new Event('keydown');"
        "    event.key = key;"
        "    event.target = tbody.querySelector("
        '      `tr[data-id="${id}"] td[data-col="${column}"]`);'
        "    tbody.dispatchEvent(event);"
        "    return event.defaultPrevented;"
        "  };"
        "  const took = press('%(task)s', 'id', 'Enter');"
        "  const picked = MOVING;"
        "  press('%(other)s', 'title', 'Enter');"
        "  const refused = document.getElementById('state').textContent;"
        "  press('%(project)s', 'title', 'Enter');"
        f" {SETTLE}"
        "  return {took, picked, refused, moving: MOVING};"
        "})()" % {"task": TASK, "other": OTHER, "project": PROJECT},
        replies=[
            {"status": 200, "json": {"outcome": "committed", "commit": "c0ffee"}},
            {"status": 200, "json": {"rows": {}, "problems": []}},
        ],
    )
    got = answer["value"]

    assert got["took"] is True, "Enter on the id cell is the move, not the editor"
    assert got["picked"] == TASK
    assert got["refused"] == "a task belongs to a pitch or a project, not to a task", (
        "a refused target says why, out loud — the drawn refusal is the half a "
        "keyboard reader does not get"
    )
    assert got["moving"] is None
    patches = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert len(patches) == 1, "the illegal one was refused and the legal one was sent"
    assert json.loads(patches[0]["body"])["fields"] == {"parent": PROJECT}


def test_escape_leaves_the_row_where_it_was(page: str):
    """The way out of a move that was started by accident, and it writes nothing.

    A move in the air owns Enter and Escape until it lands, so the cell editor
    cannot open underneath it — and the moment it is cancelled the grid's own
    keys are the grid's again.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const press = (id, column, key) => {"
        "    const event = new Event('keydown');"
        "    event.key = key;"
        "    event.target = tbody.querySelector("
        '      `tr[data-id="${id}"] td[data-col="${column}"]`);'
        "    tbody.dispatchEvent(event);"
        "  };"
        + f"  press('{TASK}', 'id', 'Enter');"
        + f"  press('{TASK}', 'id', 'Escape');"
        + "  return {moving: MOVING, marked: table.classList.contains('moving'),"
        "          said: document.getElementById('state').textContent,"
        "          rows: [...tbody.querySelectorAll('tr.can-hold, tr.no-hold')].length};"
        "})()",
    )
    got = answer["value"]

    assert answer["calls"] == [], "nothing was written"
    assert got["moving"] is None and got["marked"] is False
    assert got["rows"] == 0, "and every row is a row again"
    # By the name on the row that was picked up and put back down, and the whole
    # sentence rather than a substring: `TASK in said` was also true of
    # `task-c00001 was left where it was`, which is the wording this branch
    # replaced everywhere a person reads one.
    assert got["said"] == f"{TASK_TITLE} was left where it was", got["said"]


def test_the_route_the_table_re_reads_is_the_payload_it_was_drawn_from(
    client: TestClient, page: str
):
    """One shape, so a table that has just written something is built exactly like
    a table that has just been opened.

    The alternative was to re-read `/api/index.json`, which answers with the plan
    and spans — and turning those into rows means `_row` written a second time in
    JavaScript: a progress fraction counted out of a body, a blocker count, a
    project walked up the tree. A copy that only runs after a save is a copy
    nobody would ever look at again.

    Three keys ride on the route and not on the page: `landed`, `unpushed` and
    `parked` are facts about the STORE at the moment it is asked — the poll
    fallback the per-row marks clear and escalate by — and a rendered page
    cannot carry a moment. What the page was drawn from stays byte-for-byte
    the route's shape.
    """
    fresh = client.get("/api/table.json")

    assert fresh.status_code == 200
    answered = fresh.json()
    assert answered.pop("landed") is None and answered.pop("unpushed") == 0, (
        "this client has no remote, so nothing is confirmed and nothing is waiting"
    )
    assert answered.pop("parked") == [], (
        "no remote means no pusher, no recovery, and nothing ever parked"
    )
    assert answered == payload(page)


def test_the_count_says_how_many_rows_there_are_to_be_shown_of(page: str, client: TestClient):
    """ "18 of 17 shown", live on the page, the first time a row was created from
    the table.

    The first number was the script's and the second was the template's, which
    was true for as long as the only way to change how many rows the plan has was
    to reload. Both are the script's now, written by the same function, on the
    same pass: a count that contradicts itself inside one sentence is the whole
    of what a count is for.
    """
    assert '<span id="shown" class="num">' in page and 'id="total"' in page
    assert "document.getElementById('total').textContent" in script(page)

    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task'); stage('title', 'One more');"
        f" await createDraft(); {SETTLE}"
        "  return [document.getElementById('shown').textContent,"
        "          document.getElementById('total').textContent];"
        "})()",
        replies=[
            {"status": 201, "json": {"id": "task-a1b2c3", "commit": "c0ffee"}},
            {
                "status": 200,
                "json": {
                    "rows": {
                        "task-a1b2c3": {"id": "task-a1b2c3", "predicates": []},
                        "task-d4e5f6": {"id": "task-d4e5f6", "predicates": []},
                    },
                    "problems": [],
                },
            },
        ],
    )

    # As strings, because a live region holds text and the shim holds what it was
    # handed: what is asserted is the two numbers agreeing, not their type.
    assert [str(one) for one in answer["value"]] == ["2", "2"], "one plan, one number of rows in it"


def test_a_redraw_in_the_middle_of_a_move_leaves_the_last_row_saying_what_it_says(page: str):
    """The sticky bar at the bottom of the plan went blank in the middle of a move.

    `startMoving` set the way-out button's words and its `hidden` on the element,
    and `draw()` rebuilds the whole tbody: `adderHtml` emits the button hidden
    and wordless, `moving` is still on the table so `+ New row` stays hidden, and
    `#unparent:not([hidden])` stops matching the button that was just re-hidden.
    Typing one character into the search box did it, as did any facet and any
    sort — and the keyboard move redraws by design. What was on screen was an
    empty strip, while the live region went on saying "The row at the bottom
    takes it out of pitch-b20000".

    Both states are checked, because the row that has nowhere to go out of is the
    other way to end up with nothing drawn there — and it is the commoner one: a
    row is usually dragged INTO something, which means it was in nothing.
    """
    answer = drive_table(
        page,
        "(() => {"
        "  const bar = () => {"
        "    const out = document.getElementById('unparent');"
        "    const rootless = document.getElementById('rootless');"
        "    return {said: out.hidden ? '' : out.textContent,"
        "            rootless: rootless.hidden ? '' : rootless.textContent};"
        "  };" + PICK_UP % {"id": TASK} + "  const held = bar();"
        "  draw();"
        "  const redrawn = bar();"
        # The other state, on the same row: one nothing holds. There is no such
        # row in this corpus that may also be moved — every task is in the pitch
        # — so it is made by taking this one out, which is what the page itself
        # does the moment an unparent lands.
        f" DATA.rows['{TASK}'].parent = null;"
        + f"  startMoving('{TASK}');"
        + "  const loose = bar();"
        "  draw();"
        "  return {held, redrawn, loose, looseRedrawn: bar()};"
        "})()",
    )
    got = answer["value"]

    assert got["held"]["said"] == f"Take {TASK_TITLE} out of {PITCH_TITLE}, into {PROJECT_TITLE}"
    assert got["redrawn"] == got["held"], "a redraw mid-move does not change what it offers"
    assert got["loose"]["rootless"] == f"{TASK_TITLE} is not inside anything"
    assert got["looseRedrawn"] == got["loose"]
    for state in got.values():
        assert state["said"] or state["rootless"], "and it is never an empty strip"


def test_a_row_is_named_by_its_title_and_falls_back_to_its_id(page: str):
    """The two naming helpers every sentence on this page goes through, driven.

    They had no test of their own while fourteen strings around them said the id
    instead — which is the shape of this whole defect: a helper that is right and
    is not called.

    `titleOf` is the ordinary answer, because every row it names is on the screen
    behind the sentence. `namedOf` is the answer for the two announcements a
    person has to act on somewhere this page cannot take them — a record just
    minted, and a save parked on a branch only git will get anybody out of.

    **The fallback is the half worth driving.** `validate_all` reports a blank
    title rather than refusing it, because a file in git is a fact, so a
    titleless row really does reach this page — and the two helpers have to fall
    back differently: `titleOf` to the id, `namedOf` to the id ALONE and not to
    `task-c00001 (task-c00001)`, which is what `${titleOf(id)} (${id})` would
    have drawn. That is the line this test exists for.
    """
    answer = drive_table(
        page,
        "(() => {"
        f"  const known = {{title: titleOf('{TASK}'), named: namedOf('{TASK}')}};"
        f"  DATA.rows['{TASK}'].title = '';"
        f"  const blank = {{title: titleOf('{TASK}'), named: namedOf('{TASK}')}};"
        "  const absent = {title: titleOf('task-ffffff'), named: namedOf('task-ffffff')};"
        "  return {known, blank, absent};"
        "})()",
    )
    got = answer["value"]

    assert got["known"] == {"title": TASK_TITLE, "named": f"{TASK_TITLE} ({TASK})"}
    assert got["blank"] == {"title": TASK, "named": TASK}
    # A row this page has never heard of — the shape a stale `depends_on` or a
    # hand-written `parent` arrives in. It is the id and nothing built around it.
    assert got["absent"] == {"title": "task-ffffff", "named": "task-ffffff"}


def test_the_row_a_drop_would_land_in_is_named_beside_the_cursor(page: str):
    """A drop names its target rather than asking about it.

    No modal: a dialog on every drag is a toll on a gesture that is already
    deliberate — pick the row up, carry it, let go on the right one — and a
    reparent is one field and one commit that dragging back undoes. So the answer
    is drawn where the hand already is, before the drop rather than after it, and
    it is the row's title, because the ground under the cursor already says which
    row it is.

    A row that cannot hold this one is named nowhere: `dragover` refuses it
    before the label is written, which is the same refusal that stops the drop.
    """
    answer = drive_table(
        page,
        "(() => {"
        + PICK_UP % {"id": TASK}
        # Each drag-over in a block of its own: the snippet names the event, and
        # three of them in one scope is a redeclaration rather than three moves.
        + "{"
        + OVER % {"where": f'tr[data-id="{PROJECT}"] td'}
        + "}"
        # Parked on the body, so that is where it is asked for — the same place
        # the cells' suggestion popups are found, and for the same reason.
        + "  const into = document.body.querySelector('#into');"
        "  const onto = {said: into.textContent, hidden: into.hidden};"
        + "{"
        + OVER % {"where": f'tr[data-id="{OTHER}"] td'}
        + "}"
        + "  const refused = {said: into.textContent, hidden: into.hidden};"
        + "{"
        + OVER % {"where": "tr.adder"}
        + "}"
        + "  const out = {said: into.textContent, hidden: into.hidden};"
        "  stopMoving();"
        "  return {onto, refused, out, after: into.hidden};"
        "})()",
    )
    got = answer["value"]

    assert got["onto"] == {"said": "→ into Distributed driver", "hidden": False}, (
        "the title, which is the answer to 'is that the right row'"
    )
    assert got["refused"] == {"said": "", "hidden": True}, (
        "a task holds nothing, so it is not named as anywhere this could land"
    )
    assert got["out"]["said"] == f"→ out of {PITCH_TITLE}, into {PROJECT_TITLE}", (
        "out of the pitch is into the project the pitch is in, and the label says so"
    )
    assert got["after"] is True, "and the label goes when the move does"
    assert "#into {" in page and "position: fixed" in page
    assert "table.moving tr.over > td {\n  background: var(--drop);" in page, (
        "the would-be parent's row is the green one"
    )


# --------------------------------------------------------------------------- #
# 10. A plan is a tree, and the table draws one
#
# A project holds pitches, a pitch holds tasks, and a task can hang straight off
# a project. The table drew that as a flat list sorted by id — the tree's own
# order with the shape rubbed off it — so the one view that shows every field of
# every record was the one view that did not show how they are arranged.
#
# Three decisions, and each is narrower than it looks:
#
# * **Depth first, and only in the id sort.** A tree ordered by owner is not a
#   tree: the parent is wherever its owner's name falls and its children are
#   three screens away. Every other column sorts flat, and draws no connectors,
#   because there is nothing there for a connector to be true about.
# * **Filtering keeps the whole tree.** A record that would be filtered out but
#   holds something that matched stays, dimmed — a filtered table is still a plan
#   and not a list of orphans — and it must not be counted, because the count is
#   of answers.
# * **The connectors are computed from what is drawn.** A sibling the filter
#   removed would otherwise leave a `└─` lying about which row ends the branch.
# --------------------------------------------------------------------------- #


# Two projects, so that depth-first order and id order are not the same list:
# flat, `pitch-b10000` sorts above every project, and in the tree it is the last
# thing on the table. `task-c90000` hangs straight off its project, which is the
# depth the map allows and the corpus in `test_web` has no example of.
#
# The owners are the filter this corpus exists to be filtered by: under
# `owner=ann` the pitch survives only as context, one project survives only as
# context, one pitch goes entirely, and the last task drawn under the pitch is
# NOT the last one in the plan — which is the only arrangement that can tell a
# connector computed from the rows apart from one computed from the records.
TREE = [
    Project(id="proj-a10000", kind="project", title="Porting the bed", owner="ann"),
    Pitch(
        id="pitch-b90000",
        kind="pitch",
        title="Aroma transport",
        parent="proj-a10000",
        owner="bo",
        person_weeks=3,
    ),
    Task(id="task-c10000", kind="task", title="Blend weights", parent="pitch-b90000", owner="ann"),
    Task(
        id="task-c20000",
        kind="task",
        title="Tap-point reference",
        parent="pitch-b90000",
        owner="ann",
    ),
    Task(id="task-c30000", kind="task", title="Seam artefact", parent="pitch-b90000", owner="bo"),
    Project(id="proj-a90000", kind="project", title="Distributed driver", owner="bo"),
    Pitch(
        id="pitch-b10000",
        kind="pitch",
        title="Halo exchange",
        parent="proj-a90000",
        owner="bo",
        person_weeks=2,
    ),
    Task(id="task-c90000", kind="task", title="One rank", parent="proj-a90000", owner="ann"),
]

# What each row of the table is: its id, how deep it is drawn, whether it is
# there only as context, and the connector it draws at each level. Read off the
# drawn rows and never off the payload, because every claim in this section is
# about the drawing.
DRAWN = """
  const rungs = tr => [...tr.querySelectorAll('.rung')]
    .map(one => one.className.split(' ').filter(w => w !== 'rung').join(''));
  const drawn = () => [...tbody.querySelectorAll('tr[data-id]')].map(tr => ({
    id: tr.dataset.id,
    depth: ['d1', 'd2', 'd3'].findIndex(one => tr.classList.contains(one)) + 1,
    context: tr.classList.contains('context'),
    rungs: rungs(tr),
  }));
"""


@pytest.fixture
def tree_page() -> str:
    """The table over `TREE`, editable, rendered by the real renderer."""
    return render_table(
        build_index(TREE, Config(), date(2026, 8, 17)), base_commit="deadbee", may_write=True
    )


def test_the_id_sort_draws_the_plan_depth_first(tree_page: str):
    """Roots in id order, children in id order under each root.

    Not a second ordering on top of that one: a childless project sits exactly
    where its id puts it, rather than being grouped after the projects that have
    children. One rule, and it is the rule the ids were already sorted by.

    The corpus is arranged so that this cannot pass by accident — flat, the two
    pitches sort above both projects and every task below them, which is not this
    list in any order.
    """
    answer = drive_table(tree_page, "(() => {" + DRAWN + "  return drawn();})()")
    rows = answer["value"]

    assert [one["id"] for one in rows] == [
        "proj-a10000",
        "pitch-b90000",
        "task-c10000",
        "task-c20000",
        "task-c30000",
        "proj-a90000",
        "pitch-b10000",
        "task-c90000",
    ]
    assert [one["depth"] for one in rows] == [0, 1, 2, 2, 2, 0, 1, 1], (
        "a task hanging off a project is one level in, not two"
    )
    assert sorted(one["id"] for one in rows) != [one["id"] for one in rows], (
        "which is not the flat order, or this test proves nothing"
    )


def test_every_other_column_sorts_flat(tree_page: str):
    """A tree ordered by owner is not a tree.

    The parent is wherever its owner's name falls and its children are three
    screens away, so an indent would point at the row above it and mean nothing,
    and a connector between two unrelated rows is a claim about the plan that is
    simply false. Those columns sort the way they always did, and they keep no
    ancestors for a context they cannot provide.
    """
    answer = drive_table(
        tree_page,
        "(() => {" + DRAWN + "  params.set('sort', 'owner'); draw(); return drawn();})()",
    )
    rows = answer["value"]

    assert {one["depth"] for one in rows} == {0}, "nothing is indented"
    assert not any(one["rungs"] for one in rows), "and nothing draws a connector"
    assert len(rows) == len(TREE), "every row is there, in one flat list"


def test_a_filtered_table_keeps_the_tree_and_counts_only_the_answers(tree_page: str):
    """An ancestor of a match stays, dimmed, and is not counted.

    Filtering to `owner=ann` and getting three tasks with no pitch over them is a
    list of tasks, not a plan: the row that says which pitch they are part of is
    the one a person is about to want. It stays a record while it is there — it
    opens, it edits, a drop lands on it — it simply is not an answer to what was
    asked, which is what the dimming says and what the count has to agree with.

    "4 of 8 shown" over six rows, and both numbers are right: the first is how
    many matched, and it is the number the sentence promises.
    """
    answer = drive_table(
        tree_page,
        "(() => {" + DRAWN + "  params.set('owner', 'ann'); draw();"
        "  return {rows: drawn(),"
        "          shown: document.getElementById('shown').textContent,"
        "          total: document.getElementById('total').textContent};})()",
    )
    got = answer["value"]
    rows = got["rows"]

    assert [one["id"] for one in rows] == [
        "proj-a10000",
        "pitch-b90000",
        "task-c10000",
        "task-c20000",
        "proj-a90000",
        "task-c90000",
    ], "the matches, and every ancestor that holds one"
    assert [one["id"] for one in rows if one["context"]] == ["pitch-b90000", "proj-a90000"], (
        "the two that are there for what is under them"
    )
    assert "pitch-b10000" not in [one["id"] for one in rows], (
        "a pitch that neither matched nor holds a match is gone"
    )
    assert [str(got["shown"]), str(got["total"])] == ["4", "8"], (
        "the count is of answers, and a row kept as context is not one"
    )
    assert "tr.context > td { background: var(--surface-2); color: var(--muted); }" in tree_page


def test_the_connector_that_ends_a_branch_is_the_last_row_drawn(tree_page: str):
    """Not the last record, which is a different row the moment anything is filtered.

    In the plan, `task-c30000` is the last task under the pitch. Under
    `owner=ann` it is filtered out, and the row that ends the branch on screen is
    `task-c20000` — so `task-c20000` draws the `└` and `task-c10000` keeps its
    `├`. Computed from the records instead, `task-c20000` would draw a `├`
    promising a sibling under a row that ends the branch, and the drawing would
    be describing a table nobody is looking at.

    The connectors are class names on empty spans and the shapes are borders. Box
    drawing characters line up only in a monospace face — this column is
    proportional — and a screen reader announces "box drawings light up and
    right" before every child's title, which is why the wrapper is `aria-hidden`.
    """
    answer = drive_table(
        tree_page,
        "(() => {" + DRAWN + "  const whole = drawn();"
        "  params.set('owner', 'ann'); draw();"
        "  return {whole, filtered: drawn(),"
        "          hidden: tbody.querySelector('.tree').getAttribute('aria-hidden')};})()",
    )
    got = answer["value"]
    whole = {one["id"]: one["rungs"] for one in got["whole"]}
    filtered = {one["id"]: one["rungs"] for one in got["filtered"]}

    assert whole["proj-a10000"] == [], "a root has no connector to draw"
    assert whole["pitch-b90000"] == ["end"], "the only pitch its project holds"
    assert whole["task-c10000"] == ["blank", "tee"]
    assert whole["task-c30000"] == ["blank", "end"], "the last task, unfiltered"
    assert whole["pitch-b10000"] == ["tee"] and whole["task-c90000"] == ["end"]

    assert filtered["task-c10000"] == ["blank", "tee"], "still a sibling to come"
    assert filtered["task-c20000"] == ["blank", "end"], (
        "and the row that ends the branch on screen is the one that says so"
    )
    assert got["hidden"] == "true", "there is nothing here to read out"
    # The markup the script actually wrote, and not the page: the stylesheet's
    # own comment says which glyphs these rungs stand for, in prose, which is
    # where a box-drawing character is a fine thing to be.
    drawn = "".join(answer["written"])
    assert 'class="rung ' in drawn, "or the next line is asserting about nothing"
    assert not set(drawn) & set("├└│─"), "drawn as borders, never typed"


def test_the_indent_never_takes_the_drop_target_with_it(tree_page: str):
    """Small, capped, and paid for out of the cell's padding.

    `PARENT_KINDS` bounds the real depth at two, so three is a cap on a
    hand-edited file rather than a design for four levels — a row deeper than
    that is drawn at that depth, because the indent is a hint about where a row
    sits and it is not worth the title column's width to be exact about a shape
    the validator is already complaining about.

    The drawing is taken out of flow and the indent is padding on the cell, which
    is what keeps the row's own box the whole width of the table: a drop lands on
    the row, and a target that shrinks as it goes deeper into the tree would make
    the rows that are hardest to reach the hardest to hit.
    """
    assert "const TREE_DEPTH = 3;" in script(tree_page)
    assert 'tr.d3 > td[data-col="title"] { padding-left: calc(.5rem + 42px); }' in tree_page
    assert "tr.d4" not in tree_page, "capped, and the cap is drawn as well as computed"
    assert ".tree { position: absolute;" in tree_page, "so it costs the words nothing"

    answer = drive_table(
        tree_page,
        "(() => {" + DRAWN + "  return {"
        "    cells: [...tbody.querySelectorAll('tr[data-id]')]"
        "      .map(tr => tr.querySelectorAll('td').length),"
        "    tree: [...tbody.querySelectorAll('tr[data-id]')]"
        "      .map(tr => (tr.querySelector('td[data-col=\\'title\\'] .tree') ? 1 : 0)),"
        "  };})()",
    )
    got = answer["value"]

    assert len(set(got["cells"])) == 1, "every row is the same number of cells deep or shallow"
    assert got["tree"] == [0, 1, 1, 1, 1, 0, 1, 1], "and the drawing is in the title column"


def test_a_row_kept_for_context_is_still_a_record(tree_page: str):
    """Dimmed is not disabled.

    It is a row of the plan that is on screen: its title opens it, its cells
    still edit, and a drop still lands on it — which is the whole reason the
    ancestor is worth keeping, since filing something under the pitch you can now
    see is exactly what a person does next.
    """
    answer = drive_table(
        tree_page,
        "(() => {  params.set('owner', 'ann'); draw();"
        "  const pitch = tbody.querySelector('tr[data-id=\"pitch-b90000\"]');"
        "  startMoving('task-c90000');"
        "  return {editable: !!pitch.querySelector('td[data-col=\"status\"].edit'),"
        "          opens: !!pitch.querySelector('td[data-col=\"title\"] a'),"
        "          holds: pitch.classList.contains('can-hold'),"
        "          refused: refuses('task-c90000', 'pitch-b90000')};})()",
    )
    got = answer["value"]

    assert got["editable"] is True and got["opens"] is True
    assert got["refused"] == "" and got["holds"] is True, "and a task may still be filed under it"


@pytest.mark.parametrize("route", ["/", "/graph", "/timeline", "/cycles", "/people", "/new"])
def test_no_template_comment_reaches_the_page(client: TestClient, route: str):
    """A Jinja comment ends at the first `#` `}`, including one inside the prose.

    Found by writing one: a comment explaining why the two delimiters around it
    were the whitespace-preserving spelling quoted the other spelling, ended
    there, and printed the rest of itself into the bar between the blocker count
    and the row count. The comments in this file are long and full of quoted
    source, so this is a mistake that will be made again — and it is invisible in
    a diff and obvious on the page.
    """
    served = client.get(route).text

    assert served.count("{#") == 0, "a comment that reached the page never opened one"
    assert "#}" not in served, f"a template comment leaked into {route}"


# The draft row's controls, in the browser that has to draw them. The row does
# not exist in the rendered file — it is built by the page's own script when the
# kind is chosen — and neither of its two controls contains a character, so the
# only question worth asking about them is how big the drawing inside each one
# came out.
_DRAFT_MARKS = """
document.getElementById('add-row').click();
const picker = document.getElementById('draft-kind');
picker.value = 'project';
picker.dispatchEvent(new Event('change', {bubbles: true}));
const box = node => {
  const r = node.getBoundingClientRect();
  return {w: Math.round(r.width), h: Math.round(r.height),
          top: Math.round(r.top), right: Math.round(r.right)};
};
const cell = tbody.querySelector('tr.draft td.draft-id');
const rows = [...tbody.querySelectorAll('tr:not(.draft):not(.adder)')];
// What the picker would need to draw the kind it is showing, which is not what
// it would need to draw the whole list: a `<select>` is as wide as its widest
// option, and the one that decides that — `choose a kind…` — is only ever read
// in the bar. So the probe holds the chosen option and nothing else.
const picked = cell.querySelector('select');
const probe = picked.cloneNode(false);
probe.removeAttribute('id');
probe.appendChild(picked.selectedOptions[0].cloneNode(true));
probe.style.cssText =
  'position:absolute;visibility:hidden;width:auto;min-width:auto;flex:none';
picked.parentNode.appendChild(probe);
const needed = Math.ceil(probe.getBoundingClientRect().width);
probe.remove();
return {
  cell: box(cell),
  marks: [...cell.querySelectorAll('button.draft-do')].map(button => ({
    id: button.id,
    button: box(button),
    drawing: box(button.querySelector('svg')),
  })),
  picker: box(picked),
  pickerNeeds: needed,
  draftHeight: Math.round(
    tbody.querySelector('tr.draft').getBoundingClientRect().height),
  shortestRow: Math.min(...rows.map(
    row => Math.round(row.getBoundingClientRect().height))),
};
"""


def test_the_draft_rows_marks_are_drawn(demo_root: Path, tmp_path: Path):
    """Both controls on the row nobody has created yet, measured in Chrome.

    They shipped as two empty boxes. `_ICON_SVG` carries a `viewBox` and no
    `width` or `height`, every earlier use of one sat in a box that sized it, and
    an SVG that nothing sizes lays out at 0x0 — so the check and the cross the
    row is created and abandoned with were nothing at all, under a suite that
    was green because it only ever asked whether the markup was emitted.

    A resolved value would not have settled it either way round: there was no
    rule to resolve. The question is how many pixels the drawing came out, and
    this is where that answer lives.
    """
    # The demo corpus and not the four-record one, because the id column is as
    # wide as the fit made it and the fit was measured against this plan: on
    # seventeen rows the column is 121px, which is the width the picker has to
    # say `Project` in.
    records, config, _ = load_repo(demo_root)
    page = render_table(
        build_index(records, config, date(2026, 8, 17)), base_commit="deadbee", may_write=True
    )
    got = measured_in(chrome(), page, tmp_path / "draft.html", 1460, _DRAFT_MARKS)

    assert [mark["id"] for mark in got["marks"]] == ["draft-create", "draft-cancel"]
    for mark in got["marks"]:
        assert mark["drawing"]["w"] >= 8 and mark["drawing"]["h"] >= 8, (
            f"{mark['id']} is drawn {mark['drawing']['w']}x{mark['drawing']['h']}, "
            f"which is a button with nothing in it"
        )
        assert mark["button"]["w"] >= mark["drawing"]["w"], (
            f"{mark['id']}'s drawing is wider than the button around it"
        )

    # One line, and the row the same height as an ordinary one: the marks are
    # marks rather than the words `Create` and `Cancel` precisely so that the
    # three of them and the id column fit each other.
    tops = {mark["button"]["top"] for mark in got["marks"]} | {got["picker"]["top"]}
    assert max(tops) - min(tops) <= 4, (
        f"the draft row's controls stand on more than one line: {sorted(tops)}"
    )
    assert got["draftHeight"] <= got["shortestRow"] + 2, (
        f"the draft row is {got['draftHeight']}px against {got['shortestRow']}px "
        f"for an ordinary row, so it reads as a different kind of thing"
    )
    # And the picker gave way rather than the cell: a flex item's `min-width` is
    # `auto`, which is how the longest thing in the list decided the width of the
    # narrowest column on the table.
    assert got["picker"]["right"] <= got["cell"]["right"], (
        "the kind picker reaches past the right edge of the id cell"
    )
    # Shrinking is not the same as cutting. The cell says what the row is about
    # to be, and a picker squeezed to `Projec` says it slightly wrong.
    assert got["picker"]["w"] + 1 >= got["pickerNeeds"], (
        f"the picker is {got['picker']['w']}px where the kind it is showing "
        f"needs {got['pickerNeeds']}px, so the word is cut"
    )


# --------------------------------------------------------------------------- #
# Reviewers a row did not name itself
# --------------------------------------------------------------------------- #


_INHERITED = """
const rows = [...tbody.querySelectorAll('tr[data-id]')];
const found = rows.map(row => {
  const cell = row.querySelector('td[data-col="reviewers"]');
  return {
    id: row.dataset.id,
    own: (DATA.rows[row.dataset.id].reviewers || []).length,
    from: (DATA.rows[row.dataset.id].reviewers_from || []).length,
    text: cell.textContent.trim(),
    inherited: cell.classList.contains('inherited'),
    ground: getComputedStyle(cell).backgroundColor,
  };
});
return {
  borrowing: found.filter(one => !one.own && one.from),
  owning: found.filter(one => one.own),
};
"""


def test_a_row_that_names_no_reviewer_shows_the_ones_under_it(tmp_path: Path):
    """A pitch whose tasks are reviewed is reviewed — the validator stopped asking
    it for a reviewer of its own, so the column stopped being empty for a reason
    nothing on the page could see.

    The ground says the value came from underneath rather than from this record's
    file, which is the difference between "these are the reviewers" and "these are
    the reviewers, and changing them means changing the tasks".
    """
    # A corpus of three, hand-built: every pitch in `seed/` names its own
    # reviewers, which is what a plan somebody has been keeping looks like — and
    # the whole question here is about one that does not.
    records = [
        Pitch(
            id="pitch-000001",
            kind="pitch",
            title="Held up by its tasks",
            status="ready",
            owner="ann",
            reviewers=[],
            person_weeks=4,
            start_date=date(2026, 8, 10),
        ),
        Task(
            id="task-000001",
            kind="task",
            title="One",
            parent="pitch-000001",
            status="ready",
            owner="ann",
            reviewers=["bo"],
            person_weeks=2,
            start_date=date(2026, 8, 10),
        ),
        Task(
            id="task-000002",
            kind="task",
            title="Two",
            parent="pitch-000001",
            status="ready",
            owner="bo",
            reviewers=["cy"],
            person_weeks=2,
            start_date=date(2026, 8, 10),
        ),
    ]
    page = render_table(build_index(records, Config(), date(2026, 8, 17)))
    got = measured_in(chrome(), page, tmp_path / "inherited.html", 1460, _INHERITED)

    assert got["borrowing"], "no row in this corpus takes its reviewers from below"
    for row in got["borrowing"]:
        assert row["text"], f"{row['id']} shows nothing where it has {row['from']} below it"
        assert row["inherited"], f"{row['id']} does not say the names are not its own"
        assert row["ground"] not in ("rgba(0, 0, 0, 0)", "transparent"), row["id"]

    # And a row with its own reviewers is drawn the way it always was.
    for row in got["owning"]:
        assert not row["inherited"], f"{row['id']} names its own and is drawn as borrowing"


_CONTAINER_PEOPLE = """
const found = {};
for (const key of ['developers', 'reviewers']) {
  const cell = tbody.querySelector(`tr[data-id="PROJECT"] td[data-col="${key}"]`);
  found[key] = {
    text: cell.textContent.trim(),
    inherited: cell.classList.contains('inherited'),
    tip: cell.getAttribute('title') || '',
    // Present only on a cell the page will open — see the `td` template.
    editable: cell.hasAttribute('data-field'),
    own: (DATA.rows['PROJECT'][key] || []).length,
    from: (DATA.rows['PROJECT'][key + '_from'] || []).length,
  };
}
// The pitch between the project and the tasks, which reads BOTH fields itself.
const pitch = tbody.querySelector('tr[data-id="pitch-000001"]');
found.pitchDevelopers = {
  text: pitch.querySelector('td[data-col="developers"]').textContent.trim(),
  from: (DATA.rows['pitch-000001'].developers_from || []).length,
};
found.pitchReviewers = {
  text: pitch.querySelector('td[data-col="reviewers"]').textContent.trim(),
  from: (DATA.rows['pitch-000001'].reviewers_from || []).length,
};
return found;
"""


def test_a_project_shows_the_people_on_the_work_under_it(tmp_path: Path):
    """A project reads neither people field, so both of its columns answer from
    below — and the pitch between it and the tasks is walked THROUGH rather than
    stopped at.

    Two claims a substring could not make and a DOM test could not make either.
    The first is that the cells are not empty: a project's own `developers` is
    nulled by `rows.read`, and until the rollup was gated on `schedules` instead
    of on `unread` the very act of marking the field unread blanked the cell this
    key exists to fill. The second is the tooltip, which is a different sentence
    here than on a pitch: a pitch opens its cell and typing replaces the
    inheritance, a project has no box to open, and telling a reader to
    double-click a cell that will not open is worse than saying nothing.

    Driven in a real browser rather than asserted on `_row`, because every one of
    these cells is built at runtime and appears in no rendered file — and because
    `inherited` is a class whose whole purpose is a ground the reader sees.
    """
    # Hand-built, and three rungs deep on purpose: `seed/`'s projects name their
    # own people (they did, until this change), and the walk that would pass a
    # two-rung corpus is the one that stops at the pitch and reports nobody.
    records = [
        Project(
            id="proj-000001",
            kind="project",
            title="A grouping",
            status="in_progress",
            owner="ann",
            start_date=date(2026, 8, 10),
        ),
        Pitch(
            id="pitch-000001",
            kind="pitch",
            title="The bet",
            parent="proj-000001",
            status="ready",
            owner="ann",
            reviewers=[],
            person_weeks=4,
            start_date=date(2026, 8, 10),
        ),
        Task(
            id="task-000001",
            kind="task",
            title="One",
            parent="pitch-000001",
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=2,
            start_date=date(2026, 8, 10),
        ),
        Task(
            id="task-000002",
            kind="task",
            title="Two",
            parent="pitch-000001",
            status="ready",
            owner="bo",
            developers=["bo"],
            reviewers=["cy"],
            person_weeks=2,
            start_date=date(2026, 8, 10),
        ),
    ]
    page = render_table(
        build_index(records, Config(), date(2026, 8, 17)), base_commit="deadbee", may_write=True
    )
    got = measured_in(
        chrome(),
        page,
        tmp_path / "container-people.html",
        1460,
        _CONTAINER_PEOPLE.replace("PROJECT", "proj-000001"),
    )

    for key in ("developers", "reviewers"):
        cell = got[key]
        assert cell["own"] == 0, f"the project is carrying {key} of its own"
        assert cell["from"], f"nothing reached {key} from the work under the project"
        assert cell["text"], (
            f"the {key} cell is empty on a project with {cell['from']} people below it"
        )
        assert cell["inherited"], f"the {key} cell does not say the names are not its own"
        assert not cell["editable"], (
            f"the {key} cell offers an editor for a field a project does not read"
        )
        assert "Double-click" not in cell["tip"], (
            f"the {key} tooltip tells the reader to open a cell that will not open: "
            f"{cell['tip']!r}"
        )
        assert "Change them on the work itself." in cell["tip"], cell["tip"]

    # The names themselves, and both tasks reached: `ann, bo` and `bo, cy` rather
    # than whichever one the walk happened to stop on. Read off the payload and
    # not the cell, whose text is clamped to the column's width.
    assert got["developers"]["from"] == 2
    assert got["reviewers"]["from"] == 2

    # **And the pitch in between is not drawn the same way, which is the half of
    # this that a screenshot found and no assertion had.** The two rollups answer
    # to different rules. A pitch that names no reviewer and has reviewed tasks
    # under it IS reviewed — `_status_problems` takes `reviewers_under` and stops
    # asking — so its reviewers cell shows them. Nothing says that about
    # developers, and nothing should: the scheduler prices a record by the people
    # on it, so a pitch has to name its own. Drawn on the same terms, this row
    # showed two inherited names in a pale cell beside the warning triangle for
    # "a ready record needs somebody on it" — the page contradicting itself
    # inside one row, which is exactly what a reader cannot act on.
    assert got["pitchReviewers"]["from"] == 2, "the reviewers rule stopped reaching the pitch"
    assert got["pitchReviewers"]["text"]
    assert got["pitchDevelopers"]["from"] == 0, (
        "the pitch is shown developers from its tasks while the gate still demands its own"
    )
    # Asserted on the NAMES and not on an empty cell: what the pitch does draw
    # there is the warning mark for the gate it is failing, which is the whole
    # point — the cell says "nobody is on this", and it would be saying it beside
    # two names if the rollup reached here.
    assert not {"ann", "bo"} & set(got["pitchDevelopers"]["text"].split()), (
        got["pitchDevelopers"]["text"]
    )


_DROP_ON_A_DEAD_CONNECTION = r"""
const loose = [];
addEventListener('unhandledrejection', event => {
  loose.push(String(event.reason));
  event.preventDefault();
});
let paired = 0;
addEventListener('openproj:writing', () => { paired++; });
addEventListener('openproj:wrote', () => { paired--; });
const region = document.getElementById('state');
region.textContent = '';
window.fetch = async () => { throw new TypeError('Failed to fetch'); };
let threw = null;
try { await reparent(CHILD, PARENT); } catch (error) { threw = String(error); }
await new Promise(go => setTimeout(go, 120));
const row = tbody.querySelector(`tr[data-id="${CHILD}"]`);
return {
  loose, threw, paired,
  said: region.textContent,
  // The row stopped waiting, which the `finally` has always done, and it is
  // still drawn where it started, because nothing re-read the plan.
  waiting: WRITING,
  dimmed: row ? row.classList.contains('writing') : null,
  parent: (DATA.rows[CHILD] || {}).parent || null,
};
"""


def test_a_drop_on_a_dead_connection_takes_its_own_sentence_back_down(page: str, tmp_path: Path):
    """`reparent` announces `moving task-3 into project-a…` before the request and
    takes it back only when an answer arrives — and it was `try`/`finally` with no
    `catch`.

    A rejection runs the `finally` and carries on unwinding. So the row undimmed,
    the paired `openproj:wrote` fired, and the live region went on saying the move
    was happening, for ever, over a row still drawn where it started. `e82ce55`
    fixed this exact shape on the editing surface and said in its message that the
    uploader and Save were the only two sites with a sentence left behind them;
    this is a third, on a gesture that is one drag rather than a paste some people
    never make.

    The sentence does not guess. A fetch rejects when the answer is lost as
    readily as when the request never left, so it says what to do — drag it again,
    and the compare-and-swap refuses the second one with the conflict report if
    the first one landed.
    """
    got = measured_in(
        chrome(),
        page,
        tmp_path / "drop-dropped.html",
        1460,
        _DROP_ON_A_DEAD_CONNECTION.replace("CHILD", json.dumps(TASK)).replace(
            "PARENT", json.dumps(PROJECT)
        ),
        patience=4800,
    )

    assert got["loose"] == [], f"the rejection still escapes: {got['loose']}"
    assert got["threw"] is None, f"and it reaches the gesture that called it: {got['threw']}"
    assert got["paired"] == 0, (
        "an `openproj:writing` was left unpaired, which holds every later banner "
        "on this page for ever"
    )
    assert "…" not in got["said"], (
        f"the page is still saying the move is happening: {got['said']!r}"
    )
    # The row named as it is drawn, and the error's own words after the dash.
    # `TASK in said` passed just as well over `task-c00001 was not moved`, which
    # is the sentence this branch stopped writing.
    assert got["said"].startswith(f"{TASK_TITLE} was not moved — "), got["said"]
    assert TASK not in got["said"], (
        f"the row's filename is not what the sentence is about: {got['said']!r}"
    )
    assert "Drag it again" in got["said"], (
        f"and it does not say what to do about it: {got['said']!r}"
    )
    assert got["waiting"] is None and got["dimmed"] is False, (
        "the row is still drawn as though the write were in the air"
    )
    assert got["parent"] == PITCH, f"the row moved on a write that never landed: {got['parent']!r}"


# Drag a column wider, which is what ends the automatic fit, then resize the
# window both ways and see whether the table still fits it. `dispatchEvent` and
# not a real window resize: headless Chrome is one size for the life of the run,
# and what is under test is the handler, not the browser's own reflow.
_REFIT = """
const scroller = document.getElementById('rows').parentElement;
const table = document.getElementById('rows');
const grip = document.querySelector('th .grip') || document.querySelector('th [class*=grip]');
if (!grip) return {error: 'no grip to drag'};

const down = new PointerEvent('pointerdown', {clientX: 400, bubbles: true});
grip.dispatchEvent(down);
dispatchEvent(new PointerEvent('pointermove', {clientX: 700, bubbles: true}));
dispatchEvent(new PointerEvent('pointerup', {clientX: 700, bubbles: true}));

const measure = () => ({
  room: scroller.clientWidth,
  table: Math.round(table.getBoundingClientRect().width),
});
const dragged = measure();

// Narrower, then wider, then back — each time through the handler the window
// resize would call.
scroller.style.width = '700px';
dispatchEvent(new Event('resize'));
const narrow = measure();

scroller.style.width = '1600px';
dispatchEvent(new Event('resize'));
const wide = measure();

return {dragged, narrow, wide, columns: [...table.querySelectorAll('th')].length};
"""


def test_a_dragged_table_still_fits_the_window_it_is_looked_at_in(page: str, tmp_path: Path):
    """Reported by jcanton, 2026-08-20: "the table keeps its width, which means it
    can be smaller than the page when enlarging and (worse) larger than the page
    when reducing the size of the browser".

    Both halves are the same defect. Dragging a column ended the automatic fit for
    good, and every resize after that re-applied the stored pixels — so the table
    stayed the width of whatever window it was dragged in.

    A dragged width is a decision about PROPORTION, not about pixels: it says this
    column deserves twice the room of that one. So it is scaled to the window
    rather than replayed into it, and the columns keep their relative sizes while
    the table keeps fitting the page.
    """
    got = measured_in(chrome(), page, tmp_path / "refit.html", 1460, _REFIT)

    assert not got.get("error"), got
    for name in ("narrow", "wide"):
        room, drawn = got[name]["room"], got[name]["table"]
        # A pixel of slack for the collapsed border the fit measures separately.
        assert drawn <= room + 2, f"{name}: {drawn}px of table hanging out of {room}px"
        assert drawn >= room - 40, f"{name}: {room - drawn}px of empty page beside the table"
    # And nothing was shed to achieve it: a dragged layout keeps its columns.
    assert got["columns"] > 5


def test_a_blocker_that_is_done_is_not_a_blocker(client: TestClient, repo_path: Path):
    """jcanton, 2026-08-20: "make sure the counter gets updated if blocking tasks
    are marked as done".

    The column is headed Blockers and counted every entry in `depends_on`, whether
    or not the thing it named had finished — so a record whose one dependency
    landed last week still read 1, for ever. A count that is wrong in the
    reassuring direction is a count people stop reading.

    `depends_on` itself is untouched. That this waited for that is history worth
    keeping, and it is what the graph draws.
    """
    from test_web import DONE, OTHER, TASK, save

    assert save(client, TASK, {"depends_on": [OTHER, DONE]}).status_code == 200

    def blockers_of(record_id: str) -> int:
        # Off the table's own payload, which is what the column is drawn from —
        # `/api/index.json` is the flat index and answers a different question.
        page = client.get("/table").text
        rows = json.loads(
            re.search(
                r'<script id="payload" type="application/json">(.*?)</script>', page, re.S
            ).group(1)
        )["rows"]
        return rows[record_id]["blocked_by"]

    # `DONE` is already done, so only the open one counts.
    assert blockers_of(TASK) == 1, "a finished dependency is still being counted"

    assert save(client, OTHER, {"status": "done"}).status_code == 200
    assert blockers_of(TASK) == 0, "the count did not move when the blocker finished"

    # And shelved work stops counting too: parked is not something anybody is
    # waiting on either.
    assert save(client, OTHER, {"status": "ready"}).status_code == 200
    assert blockers_of(TASK) == 1
    assert save(client, OTHER, {"status": "shelved"}).status_code == 200
    assert blockers_of(TASK) == 0


def test_a_complaint_about_a_date_lands_on_the_date_cell(client: TestClient, repo_path: Path):
    """**The cell a mark hangs on is the cell the mark tells you to edit.**

    `MARK_COLUMN` routed `person_weeks` and `depends_on` to their columns and
    knew nothing about the two dates, while `_COLUMN_FIELD` — the same mapping,
    written down separately and one direction over — knew `start` was
    `start_date`. So the table drew a Start column and an End column that no
    problem about a start or an end could reach: every one of them fell through
    to `'id'`, under a tooltip whose last line says the fix "is to edit the cell
    the sentence is on".

    Driven rather than grepped, and asserted on the WHOLE set of marked columns
    per row rather than on the presence of one. The rows are built in the
    browser, so which cell carries a glyph exists in no rendered file — and a
    substring of `MARK_COLUMN` cannot tell a route that works from a route that
    is written down and then overridden by the fallback beneath it.

    The two problems are the corpus's own: `DRIFTED` is a ready task whose stated
    start date has gone by, and `DONE` is a done task with no `end_date` (a
    warning rather than a blocker here only because the seed declares
    `schema_version: 2`, which is what grandfathering is for). Both are read off
    the payload rather than typed, so a change to either rule's wording moves
    this test with it instead of past it.
    """
    from test_web import DONE, DRIFTED, DRIFTED_SEED

    commit_directly(repo_path, DRIFTED_SEED, "a task whose date has gone by")
    page = client.get("/table").text
    problems = json.loads(
        re.search(r'<script id="payload" type="application/json">(.*?)</script>', page, re.S).group(
            1
        )
    )["problems"]
    said = {(p["record_id"], p["field"]): p["drawn"] for p in problems}
    assert (DRIFTED, "start_date") in said, said
    assert (DONE, "end_date") in said, said

    answer = drive_table(
        page,
        "(() => {"
        "  const out = {};"
        "  for (const tr of tbody.querySelectorAll('tr[data-id]')) {"
        "    const marks = {};"
        "    for (const td of tr.querySelectorAll('td[data-col]')) {"
        "      const glyph = td.querySelector('.sev-mark');"
        "      if (glyph) marks[td.getAttribute('data-col')] ="
        "        glyph.getAttribute('aria-label');"
        "    }"
        "    out[tr.getAttribute('data-id')] = marks;"
        "  }"
        "  return out;"
        "})()",
    )
    drawn = answer["value"]

    # The whole set, so that a mark left behind on the id cell fails here too.
    assert set(drawn[DRIFTED]) == {"developers", "start"}, drawn[DRIFTED]
    assert set(drawn[DONE]) == {"prs", "end"}, drawn[DONE]
    # And it is the validator's own sentence on the cell, not some other row's.
    assert drawn[DRIFTED]["start"] == said[(DRIFTED, "start_date")]
    assert drawn[DONE]["end"] == said[(DONE, "end_date")]


def test_the_end_cell_edits_the_date_a_done_record_records(client: TestClient):
    """**The cell a mark hangs on has to be the cell that can answer it.**

    Routing the `end_date` problems to the End column put "a done record needs
    the date it ended" on a cell whose tooltip then said "Derived from the start
    and the appetite" and which carried no `data-field` at all — so the mark
    reached the right cell, the cell called the value computed, and the one edit
    that would clear the mark was the one edit that cell refused.

    It has not been a forecast on a done record since §4b of
    `design/time-model.md` gave the done branch a typed `end_date` to end at, and
    the record page has had an editable End date row for it the whole time. This
    is the table agreeing: the column edits `end_date` where a record has one to
    give, and says which of the two dates it is drawing.

    Driven in node, because the rows are built in the browser.
    """
    from test_web import DONE, TASK

    # `DONE` is the corpus's finished task and carries no `end_date` — the row
    # the marked-but-uneditable cell was actually about — and `TASK` is
    # in_progress, whose End really is the scheduler's.
    assert save(client, DONE, {"end_date": "2026-06-30"}).status_code == 200
    page = client.get("/table").text
    answer = drive_table(
        page,
        "(() => {"
        "  const cell = id =>"
        '    tbody.querySelector(`tr[data-id="${id}"] td[data-col="end"]`);'
        "  const look = td => ({cls: td.className, field: td.dataset.field || null,"
        "                       text: td.textContent.trim(), tip: td.getAttribute('title')});"
        f"  return {{done: look(cell('{DONE}')), running: look(cell('{TASK}'))}};"
        "})()",
    )
    ended, forecast = answer["value"]["done"], answer["value"]["running"]

    # The date the file records, drawn as the file's own rather than as a
    # forecast, in a cell that opens on the field it came from.
    assert ended["text"].startswith("30.06"), ended
    assert "edit" in ended["cls"], ended
    assert ended["field"] == "end_date"
    assert "derived" not in ended["cls"], ended
    assert "Shows end_date, the day this record records that it ended." in ended["tip"], ended[
        "tip"
    ]
    # And the sentence that used to be the whole tooltip is kept for the rows it
    # is still true of.
    assert "derived from the start and the appetite" in forecast["tip"], forecast["tip"]
    assert "derived" in forecast["cls"], forecast
    assert forecast["field"] == "end_date", "still the editor, on a row with no date yet"


def test_only_a_cell_with_something_in_the_way_is_tinted(page: str):
    """A column tinted on every row says nothing. The tint is written beside the
    number by the same function, so it cannot outlive the count it is about."""
    assert "key === 'blocked_by' && row.blocked_by > 0 ? 'waiting' : ''" in page
    assert 'td[data-col="blocked_by"].waiting { background: var(--waiting); }' in page
    # Its own colour, and not the one a validation blocker wears. Those are two
    # different facts, and one tint for both teaches a reader that the plan is
    # broken whenever somebody is waiting for a colleague.
    assert "--waiting:" in page
    assert re.search(r"--waiting: (#[0-9a-f]{6})", page).group(1) != re.search(
        r"--sev-blocker-soft: (#[0-9a-f]{6})", page
    ).group(1)


# Drag a column, then squeeze the window hard, which is how jcanton hit this: the
# automatic fit protects these columns, and a dragged layout is scaled to whatever
# window it is looked at in and can go below what a chip needs.
_TIGHT = """
const table = document.getElementById('rows');
const scroller = table.parentElement;
// Before anything is dragged or squeezed: a window with room in it, where both
// columns are meant to read as a mark AND a word.
const untouched = {
  priwords: [...document.querySelectorAll('td[data-col="priority"] .chipword')]
    .filter(one => one.offsetParent !== null).length,
  words: [...document.querySelectorAll('td[data-col="status"] .chipword')]
    .filter(one => one.offsetParent !== null).length,
};
const grip = document.querySelector('th .grip') || document.querySelector('th [class*=grip]');
if (!grip) return {error: 'no grip to drag'};
grip.dispatchEvent(new PointerEvent('pointerdown', {clientX: 400, bubbles: true}));
dispatchEvent(new PointerEvent('pointermove', {clientX: 760, bubbles: true}));
dispatchEvent(new PointerEvent('pointerup', {clientX: 760, bubbles: true}));

const spilling = () => {
  const out = [];
  for (const key of ['status', 'priority'])
    for (const cell of document.querySelectorAll(`td[data-col="${key}"]`)) {
      const box = cell.getBoundingClientRect();
      for (const inner of cell.children) {
        const edge = inner.getBoundingClientRect().right;
        if (edge > box.right + 1) out.push(`${key} ${Math.round(edge - box.right)}px past`);
      }
    }
  return out;
};
const marks = () => [...document.querySelectorAll('td[data-col="status"] .chipmark')]
  .filter(one => one.offsetParent !== null).length;
const words = () => [...document.querySelectorAll('td[data-col="status"] .chipword')]
  .filter(one => one.offsetParent !== null).length;
// A wrapped cell does not spill sideways, it grows downwards — so the shape of
// this defect is a height, not an overhang. Reported as the tallest priority
// cell against the tallest status cell, which is the same chip at the same font
// and is therefore the height one line of chip is.
const stacking = () => {
  // The MARK's own box, not the cell's: a row is as tall as its tallest cell,
  // and on this corpus that is a list of tags several lines high — so asking the
  // cell measured the row and reported the two columns identical however either
  // of them was drawn.
  const tall = key => Math.max(...[...document.querySelectorAll(`td[data-col="${key}"] > span`)]
    .map(one => one.getBoundingClientRect().height), 0);
  return {priority: Math.round(tall('priority')), status: Math.round(tall('status'))};
};
const priwords = () => [...document.querySelectorAll('td[data-col="priority"] .chipword')]
  .filter(one => one.offsetParent !== null).length;
const pribars = () => [...document.querySelectorAll('td[data-col="priority"] .chipmark')]
  .filter(one => one.offsetParent !== null).length;

scroller.style.width = '620px';
dispatchEvent(new Event('resize'));
const tight = {spilling: spilling(), marks: marks(), words: words(),
               stacking: stacking(), priwords: priwords(), pribars: pribars()};

scroller.style.width = '1800px';
dispatchEvent(new Event('resize'));
const roomy = {spilling: spilling(), marks: marks(), priwords: priwords()};

return {untouched, tight, roomy};
"""


def test_a_column_too_narrow_for_its_word_keeps_its_mark(page: str, tmp_path: Path):
    """jcanton, 2026-08-20, with a screenshot of a narrowed window: the status chip
    ran straight through the Owner column — `» IN PROGRESSjcanton`.

    `.chip` is `white-space: nowrap`, which is right: "IN PROGRESS" broken over
    two lines is not a chip. What was missing is anywhere for the overflow to go —
    `status` is in neither `CLAMPED` nor `SQUEEZABLE`, so the fit hands it a width
    and nothing clips what does not fit. Priority was in neither either, and got
    away with it only because plain text wraps, which is the `Medi um` in the same
    screenshot.

    The decision was to drop to the mark rather than clip with an ellipsis:
    `IN PROG…` teaches nothing, while `»` and the five bars are already taught by
    the graph's legend, and the timeline already drops its own glyph below
    `_GLYPH_MIN_PX`. A narrow column falls back to a notation the reader has been
    shown rather than to a word cut in half.
    """
    got = measured_in(chrome(), page, tmp_path / "tight.html", 1900, _TIGHT)

    assert not got.get("error"), got
    assert got["tight"]["spilling"] == [], got["tight"]["spilling"][:4]
    assert got["tight"]["words"] == 0, "the word stayed and is what was spilling"
    assert got["tight"]["marks"] > 0, (
        "the mark went with the word, so a squeezed column now says nothing at all"
    )
    # And the words come back. Otherwise the first narrow window a reader ever
    # opens costs them the words for good.
    assert got["roomy"]["marks"] > 0
    assert got["roomy"]["spilling"] == [], got["roomy"]["spilling"][:4]

    # Priority, which was the same defect wearing the other failure mode: its
    # word wrapped instead of overflowing, so the cell never reported itself over
    # and the column tightened only once "Medium" had become six lines of one
    # letter. jcanton, 2026-08-20, with a screenshot of a `M e d i u m` column
    # beside a status chip that had already dropped to its glyph.
    #
    # Measured as a height and not as an overhang, because a wrapped cell does
    # not hang out of anything. One line of chip is what the status column is at
    # the same width, and the two are the same chip at the same font.
    tall = got["tight"]["stacking"]
    assert tall["priority"] <= tall["status"] + 2, (
        f"the priority column is {tall['priority']}px tall against status at "
        f"{tall['status']}px, so its word is still stacking a letter at a time"
    )
    assert got["tight"]["priwords"] == 0 and got["tight"]["pribars"] > 0, (
        "a narrow priority column should read as its mark alone, the way status "
        f"reads as its glyph alone: {got['tight']}"
    )
    # Both words are there before anything is dragged. Not after: this probe
    # drags 360px into the id column and the fit honours it, so the two columns
    # are legitimately still narrow in a window twice the width — which is the
    # whole point of dropping to the mark rather than clipping.
    assert got["untouched"]["priwords"] > 0 and got["untouched"]["words"] > 0, (
        f"a table with room in it is not showing its words: {got['untouched']}"
    )


# --------------------------------------------------------------------------- #
# The press that creates a row: that it lands, and that it lands once.
# --------------------------------------------------------------------------- #


def test_a_second_press_while_the_create_is_in_flight_makes_no_second_record(page: str):
    """One press, one record, however many times the check is pressed.

    A create is a commit and a push to GitHub, which from Cloud Run is 1.5 to 2
    seconds, and for all of it the row used to sit there looking exactly as it
    had before the press — `openproj:writing` is *counted* by the shell to hold
    its banner back and draws nothing. So somebody pressed again, and the second
    press posted a second record: two 201s 0.9 seconds apart in the deployed
    service's log on 2026-08-24, two rows, one of them deleted by hand a minute
    later.

    Pressed through the delegated listener rather than by calling `createDraft`
    twice, because the guard has to hold for the gesture and not only for the
    function. What this cannot prove is the other half — that the check is drawn
    `disabled` and a mouse therefore cannot reach it at all — because this shim
    has no notion of a disabled control; that half is asked of Chrome below.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task');"
        "  stage('title', 'Pressed twice in a hurry');"
        "  const press = () => {"
        "    const event = new Event('click');"
        "    event.target = tbody.querySelector('#draft-create');"
        "    tbody.dispatchEvent(event);"
        "  };"
        "  press();"
        "  const held = CREATING;"
        "  press();"
        f" {SETTLE}"
        "  return {held, after: CREATING, draft: DRAFT};"
        "})()",
        replies=[
            {
                "status": 201,
                "json": {"id": "task-a1b2c3", "outcome": "committed", "commit": "c0ffee"},
            },
            {"status": 200, "json": {"rows": {}, "problems": []}},
        ],
    )
    posts = [call for call in answer["calls"] if call["method"] == "POST"]

    assert len(posts) == 1, f"the check was pressed twice and posted {len(posts)} records: {posts}"
    assert answer["value"]["held"] is True, "the row does not say it is working"
    assert answer["value"]["after"] is False, "the flag outlived its own request"
    assert answer["value"]["draft"] is None, "the row that was typed is a record now"


def test_a_refused_create_gives_the_check_back(page: str):
    """A guard that never releases is worse than the double press it prevents.

    This is the cycle page's defect through a different door: a 500 there left
    Save disabled for ever, and a row whose check never comes back cannot be
    corrected and retried — the typing is only in the page, so the way out is a
    reload that throws it away. So `createDraft` clears the flag in a `finally`
    and redraws after it, on every way out including the ones that threw.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task'); stage('title', 'Refused once');"
        f" await createDraft(); {SETTLE}"
        "  return {creating: CREATING,"
        "          disabled: tbody.querySelector('#draft-create').hasAttribute('disabled'),"
        "          title: DRAFT && DRAFT.fields.title,"
        "          said: [...document.getElementById('draft-problems').children]"
        "                  .map(item => item.textContent)};"
        "})()",
        replies=[
            {
                "status": 422,
                "json": {
                    "problems": [
                        {
                            "record_id": "task-a1b2c3",
                            "severity": "blocker",
                            "message": "a task needs an owner before it can be ready",
                            "drawn": "a task needs an owner before it can be ready",
                        },
                    ]
                },
            }
        ],
    )

    assert answer["value"]["creating"] is False, "the flag survived a refusal"
    assert answer["value"]["disabled"] is False, "the check never came back"
    assert answer["value"]["title"] == "Refused once", "the typing was thrown away"
    assert answer["value"]["said"] == ["a task needs an owner before it can be ready"], (
        "and the refusal is still on screen after the redraw that gave the check back"
    )


# The page, put where the press has to find it: a draft row with a kind chosen,
# a title half-typed, and the editor for it STILL OPEN — which is the state the
# defect needs and the state a person is actually in when they reach for the
# check. `fetch` is replaced before anything is pressed, so the create answers
# without a server; the recorded calls are the evidence.
_PRESS_SETUP = """
window.__sent = [];
window.fetch = (url, options) => {
  const asked = String(url);
  window.__sent.push({url: asked, method: (options || {}).method || 'GET',
                      body: (options || {}).body || ''});
  const table = asked.endsWith('/api/table.json');
  return Promise.resolve(new Response(
    JSON.stringify(table ? {rows: {}, problems: []}
                         : {id: 'task-a1b2c3', outcome: 'committed', commit: 'c0ffee'}),
    {status: table ? 200 : 201, headers: {'content-type': 'application/json'}}));
};
openDraft();
chooseKind('task');
tbody.querySelector('tr.draft td[data-field="title"] input').value = 'Typed, then pressed';
tbody.querySelector('tr.adder').scrollIntoView({block: 'center'});
'ready'
"""

_PRESS_AT = """
(() => {
  const box = document.getElementById('draft-create').getBoundingClientRect();
  return [box.x + box.width / 2, box.y + box.height / 2];
})()
"""

_PRESS_OUTCOME = """
({
  posts: window.__sent.filter(one => one.method === 'POST').map(one => one.url),
  title: (window.__sent.filter(one => one.method === 'POST')[0] || {}).body || '',
  draft: DRAFT === null,
})
"""


def test_the_check_creates_the_row_on_one_press_with_the_editor_still_open(
    page: str, tmp_path: Path
):
    """**The press that did nothing.** Pressed with the title editor open, the
    check created no row, said nothing, and left the draft exactly as it was.

    The mechanism is not in this page's logic at all, which is why every cheaper
    harness passes with the defect in place. `mousedown` on a button moves the
    focus to it; that blurs the open cell editor; this page's blur handler stages
    the value and redraws, and `draw()` replaces the whole `tbody` through
    `innerHTML`. So the button that took the `mousedown` is detached before the
    `mouseup`, the two land on elements with no common ancestor left in the
    document, and the browser therefore synthesises **no click at all**. The
    delegated listener never runs. Nothing failed, so nothing was reported: from
    the outside the check is simply dead until you press it a second time.

    `drive.js` cannot see this — it has no focus model, no bubbling, and no click
    synthesis, so a press lands there by construction. Neither can a script
    inside the page: `element.click()` and a dispatched `MouseEvent` are
    `isTrusted: false`, run no default action, move no focus, and are dispatched
    rather than synthesised, so they answer a question nobody asked. The only
    harness that can is a real browser sent real input, which is what
    `pressed_in` is.

    The title matters as much as the row: holding the focus is what keeps the
    press, and the check has to take what is in the open box with it, or the fix
    would trade a lost press for a lost field.
    """
    where = tmp_path / "press.html"
    where.write_text(page)
    got, said = pressed_in(
        chrome(),
        where.as_uri(),
        tmp_path / "profile",
        setup=_PRESS_SETUP,
        at=_PRESS_AT,
        then=_PRESS_OUTCOME,
    )

    assert got["posts"] == ["/api/record"], (
        f"one press of the check sent {got['posts']}; the console said {said}"
    )
    assert "Typed, then pressed" in got["title"], (
        "the press landed but left behind what was still in the open editor"
    )
    assert got["draft"], "the row was created and the draft is gone"


# --------------------------------------------------------------------------- #
# 9. A row that has not reached GitHub says so
#
# Every write answers at once now and the push happens behind it
# (design/deferred-push.md, "Saying it on the page"): between the 200 and the
# pusher's landing the commit exists only on the instance, whose filesystem on
# Cloud Run is memory. The row the person is looking at wears a quiet mark for
# that window, and the mark is cleared by NAME — the pusher's landed frame, or
# the poll below — never by waiting to see its own sha on main, because
# recovery re-mints shas and that sha may cease to exist while its content
# lands anyway.
# --------------------------------------------------------------------------- #


def test_a_saved_row_wears_the_mark_until_a_landing_names_its_commit(page: str):
    """The quiet per-row mark: it appears the moment a save answers
    `pushed: false`, and it clears when an `openproj:landed` frame names the
    commit as the tip the pusher confirmed.

    Written failing against a page that said nothing at all between the answer
    and the landing — the whole deferred-push window, which on Cloud Run is the
    window an instance teardown loses the commit in.
    """
    committed = "a" * 40
    frame = {"t": "landed", "landed": committed, "remapped": {}, "parked": []}
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f"  const mark = () => tbody.querySelector('tr[data-id=\"{TASK}\"] .unlanded');"
        "  const worn = mark();"
        "  const marked = !!worn;"
        "  const said = worn ? worn.getAttribute('aria-label') : '';"
        f"  dispatchEvent(new CustomEvent('openproj:landed', {{detail: {json.dumps(frame)}}}));"
        f"  {SETTLE}"
        "  return {marked, said, cleared: !mark()};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
        ],
    )
    got = answer["value"]

    assert got["marked"] is True, "the saved row carries no mark at all"
    assert "not on GitHub" in got["said"], (
        f"the mark says {got['said']!r}, which does not name the state it marks"
    )
    assert got["cleared"] is True, "the landed frame named the commit and the mark stayed"


def test_a_re_minted_commit_clears_its_mark_through_the_old_to_new_map(page: str):
    """Recovery re-mints shas: the commit a save answered with may never reach
    main, while its content lands under a new sha. The frame's `remapped` map
    names the OLD sha — the only one this tab ever saw — and that name is a
    clear like any landing, because the frame only goes out once the push that
    carried the re-mint succeeded.
    """
    committed = "a" * 40
    frame = {"t": "landed", "landed": "f" * 40, "remapped": {committed: "e" * 40}, "parked": []}
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f"  const mark = () => tbody.querySelector('tr[data-id=\"{TASK}\"] .unlanded');"
        "  const marked = !!mark();"
        f"  dispatchEvent(new CustomEvent('openproj:landed', {{detail: {json.dumps(frame)}}}));"
        f"  {SETTLE}"
        "  return {marked, cleared: !mark()};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
        ],
    )

    assert answer["value"]["marked"] is True
    assert answer["value"]["cleared"] is True, (
        "the map named the sha this tab saved and the mark stayed — a tab that "
        "waits to see its own sha on main waits forever after any rejection"
    )


def test_a_parked_commit_turns_its_mark_into_a_problem_naming_the_branch(page: str):
    """Parked is a problem, not a clear: the commit could not replay onto what
    the remote holds, so it went to a branch instead of main, and the person
    who made it was answered 200 long ago. The row is the one place they are
    still looking, so it names the branch — and a later landing must not tidy
    the problem away, because nothing on this page resolves a parked commit.

    The frame below does both at once — parks this tab's FIRST save and lands
    its SECOND — because that is what a recovery pass announces, and the order
    the page handles it in is load-bearing: cleared as "everything up to the
    landed sha" first, the parked sha would be silently swept out as landed.
    """
    committed = "a" * 40
    second = "c" * 40
    branch = f"openproj/stranded-{committed}"
    parked = {"t": "landed", "landed": second, "remapped": {}, "parked": [[committed, branch]]}
    later = {"t": "landed", "landed": "e" * 40, "remapped": {}, "parked": []}
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f'  const other = tbody.querySelector(\'td[data-record="{OTHER}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(other, 'low'); {SETTLE}"
        f"  const row = () => tbody.querySelector('tr[data-id=\"{TASK}\"]');"
        f"  dispatchEvent(new CustomEvent('openproj:landed', {{detail: {json.dumps(parked)}}}));"
        f"  {SETTLE}"
        "  const worn = row().querySelector('.stranded');"
        "  const problem = worn ? worn.getAttribute('aria-label') : '';"
        "  const quiet = !!row().querySelector('.unlanded');"
        f"  const otherQuiet = !!tbody.querySelector('tr[data-id=\"{OTHER}\"] .unlanded');"
        "  const announced = document.getElementById('state').textContent;"
        f"  dispatchEvent(new CustomEvent('openproj:landed', {{detail: {json.dumps(later)}}}));"
        f"  {SETTLE}"
        "  return {problem, quiet, otherQuiet, announced,"
        "          kept: !!row().querySelector('.stranded')};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": second,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
        ],
    )
    got = answer["value"]

    assert branch in got["problem"], (
        f"the row says {got['problem']!r}, which does not name the branch the work went to"
    )
    assert got["quiet"] is False, "the quiet mark must escalate, not stand beside the problem"
    assert got["otherQuiet"] is False, "the second save was named as landed and must clear"
    assert branch in got["announced"], (
        "a parked commit announced only visually has not announced itself"
    )
    # And `namedOf`'s caller, which is the reason that helper says both halves.
    # It is driven in isolation one screen up and was called nowhere any test
    # looked, so this sentence could have gone back to the title alone — or to
    # the bare id — under a green suite. A parked save is the one thing this page
    # says that only somebody with a checkout can act on, and a checkout finds a
    # record by its id; the title is how they know which piece of work it was.
    assert f"{TASK_TITLE} ({TASK})" in got["announced"], (
        f"the one sentence on this page that needs both halves: {got['announced']!r}"
    )
    assert got["kept"] is True, "a later landing tidied away a problem it did not resolve"


def test_a_tab_that_missed_every_frame_still_clears_its_mark_by_polling(page: str):
    """Cloud Run recycles the event stream every 300 seconds and it has NO
    replay, so a mark that only a frame can clear sticks forever on any tab
    that has been open a while — the poll fallback is invariant, not comfort.

    While a mark is waiting the page re-reads `/api/table.json` on a timer.
    The payload carries the confirmed tip and the size of the unpushed pile,
    and a drained pile clears every mark that existed when the poll was asked —
    here the tip is a commit this tab has NEVER heard of, which is exactly the
    reconnect case: somebody else saved after us, the pusher landed everything,
    and the frame that named our sha is gone for good. No frame is delivered
    anywhere in this test.
    """
    committed = "a" * 40
    fresh = {
        "rows": {TASK: {"id": TASK, "predicates": []}},
        "problems": [],
        "landed": "f" * 40,
        "unpushed": 0,
    }
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f"  const mark = () => tbody.querySelector('tr[data-id=\"{TASK}\"] .unlanded');"
        "  const marked = !!mark();"
        "  const pending = __pending();"
        f"  __tick(); {SETTLE}"
        "  return {marked, pending, cleared: !mark(), rearmed: __pending()};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
            {"status": 200, "json": fresh},
        ],
    )
    got = answer["value"]

    assert got["marked"] is True
    assert got["pending"] >= 1, "no poll is armed, so a missed frame is a mark forever"
    assert got["cleared"] is True, (
        "the payload said the pile is drained and the mark stayed — the tab was "
        "waiting for a frame that will never come again"
    )
    assert got["rearmed"] == 0, "nothing is waiting, so nothing should keep polling"


def test_a_poll_whose_fetch_fails_re_arms_and_the_next_one_clears_the_mark(page: str):
    """`armLandingPoll`'s callback nulls the handle first, and `refreshRows`'
    fetch is one laptop sleep, one moment offline or one server restart away
    from rejecting — exactly the conditions a tab that missed its frame is in,
    which is the tab the poll exists for. Unguarded, that rejection threw out
    of the callback, the trailing re-arm never ran, and with the handle already
    null the poll was dead for the life of the page: the design's own guarantee
    against a mark that sticks forever, failing in precisely the conditions it
    was written for.

    A failed poll is a poll to try again, not the end of polling: the timer
    re-arms whatever happened, and the next successful read clears the mark as
    if nothing had gone wrong. The network here goes away for exactly one tick
    — the shim restores the real fetch on its way out, the way a wake or a
    finished redeploy ends.
    """
    committed = "a" * 40
    fresh = {
        "rows": {TASK: {"id": TASK, "predicates": []}},
        "problems": [],
        "landed": "f" * 40,
        "unpushed": 0,
        "parked": [],
    }
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f"  const mark = () => tbody.querySelector('tr[data-id=\"{TASK}\"] .unlanded');"
        "  const marked = !!mark();"
        "  const real = fetch;"
        "  window.fetch = async () => {"
        "    window.fetch = real;"
        "    throw new TypeError('Failed to fetch');"
        "  };"
        f"  __tick(); {SETTLE}"
        "  const rearmed = __pending();"
        f"  __tick(); {SETTLE}"
        "  return {marked, rearmed, cleared: !mark(), quiet: __pending()};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
            {"status": 200, "json": fresh},
        ],
    )
    got = answer["value"]

    assert got["marked"] is True
    assert got["rearmed"] >= 1, (
        "one failed fetch killed the poll for the life of the page — the mark "
        "it was guarding can now never clear"
    )
    assert got["cleared"] is True, (
        "the poll after the failure must clear the mark as if nothing had gone wrong"
    )
    assert got["quiet"] == 0, "nothing is waiting, so nothing should keep polling"


def test_the_poll_waits_rather_than_redrawing_over_an_open_editor(page: str):
    """The poll ends in a redraw, and `draw()` replaces the whole tbody — so a
    poll firing while a cell editor is open would destroy the value being
    typed, which exists nowhere else. It re-arms and waits instead: a mark can
    stand ten seconds longer, a keystroke cannot come back.
    """
    answer = drive_table(
        page,
        "(async () => {"
        f"  markSaved({{commit: '{'b' * 40}', pushed: false}}, '{TASK}');"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="title"]\');'
        "  openEditor(cell);"
        f"  __tick(); {SETTLE}"
        "  return {typing: !!tbody.querySelector('td input'),"
        "          asked: __pending()};"
        "})()",
    )
    got = answer["value"]

    assert answer["calls"] == [], "the poll fetched over somebody's typing"
    assert got["typing"] is True, "the open editor was destroyed by the poll's redraw"
    assert got["asked"] >= 1, "and the poll must re-arm rather than give up"


def test_a_save_answering_while_the_poll_is_in_the_air_keeps_its_mark(page: str):
    """The drained-pile clear covers only the marks that existed when the poll
    was ASKED: a payload built before a save committed says nothing about that
    save, and clearing its mark off such an answer would show a commit as
    landed while it exists only on this instance — the one thing no state on
    this page may ever say.
    """
    fresh = {
        "rows": {TASK: {"id": TASK, "predicates": []}},
        "problems": [],
        "landed": "f" * 40,
        "unpushed": 0,
    }
    answer = drive_table(
        page,
        "(async () => {"
        "  const polling = refreshRows();"
        f"  markSaved({{commit: '{'b' * 40}', pushed: false}}, '{TASK}');"
        f"  await polling; {SETTLE}"
        "  draw();"
        f"  return !!tbody.querySelector('tr[data-id=\"{TASK}\"] .unlanded');"
        "})()",
        replies=[{"status": 200, "json": fresh}],
    )

    assert answer["value"] is True, (
        "a poll that was already in the air cleared a mark it knew nothing about"
    )


def test_a_parked_save_reaches_a_tab_that_missed_the_frame_through_the_poll(page: str):
    """A parked recovery leaves `unpushed: 0` — the sha left main for a branch,
    so the pile is honestly drained — and the landed frame is the only other
    carrier of the parked verdict, on a stream that is recycled every 300s with
    no replay. A poll that trusted the drained pile alone would therefore CLEAR
    the one mark that must become a problem: the page telling somebody their
    work is on GitHub's main when it is parked on a branch waiting for a pull
    request.

    So the payload names the parked shas too, and the poll turns them into the
    branch-naming problem before its clearing arms run. No frame is delivered
    anywhere in this test — the poll is the only messenger.
    """
    committed = "a" * 40
    branch = f"openproj/stranded-{committed}"
    fresh = {
        "rows": {TASK: {"id": TASK, "predicates": []}},
        "problems": [],
        "landed": "f" * 40,
        "unpushed": 0,
        "parked": [[committed, branch]],
    }
    answer = drive_table(
        page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        f"  await saveCell(cell, 'high'); {SETTLE}"
        f"  const row = () => tbody.querySelector('tr[data-id=\"{TASK}\"]');"
        "  const marked = !!row().querySelector('.unlanded');"
        f"  __tick(); {SETTLE}"
        "  const worn = row().querySelector('.stranded');"
        "  return {marked,"
        "          problem: worn ? worn.getAttribute('aria-label') : '',"
        "          quiet: !!row().querySelector('.unlanded'),"
        "          announced: document.getElementById('state').textContent};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": committed,
                    "conflict": None,
                    "pushed": False,
                },
            },
            {"status": 200, "json": {"problems": []}},
            {"status": 200, "json": fresh},
        ],
    )
    got = answer["value"]

    assert got["marked"] is True
    assert branch in got["problem"], (
        f"the row says {got['problem']!r} after the poll — the drained pile "
        "cleared a mark whose commit is parked on a branch, not on main"
    )
    assert got["quiet"] is False, "the quiet mark must escalate, not stand beside the problem"
    assert branch in got["announced"], (
        "a parked commit announced only visually has not announced itself"
    )


def test_the_tables_payload_says_what_the_remote_confirms(tmp_path: Path):
    """`/api/table.json` carries the confirmed tip and the unpushed count, read
    from the same two local refs `/api/health` reads — no network, no lock —
    because this payload is what a reconnecting tab clears its marks from when
    the frame that would have cleared them is gone for good.

    Asked of a real store with a real `file://` remote, because `landed` is the
    tracking ref the background pusher moves: canned replies prove the client
    half, and only this proves the server ever sends the keys at all.
    """
    import time

    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")
    plan = tmp_path / "plan.git"
    clone = pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    clone.remotes.delete("origin")
    with TestClient(
        create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}")
    ) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        committed = save(client, TASK, {"priority": "high"}).json()["commit"]
        # The pusher lands on its own thread; a `file://` push is quick but not
        # instant. Poll the very route under test until it says so.
        deadline = time.time() + 15
        while time.time() < deadline:
            payload = client.get("/api/table.json").json()
            if payload.get("landed") == committed:
                break
            time.sleep(0.05)

    assert payload["landed"] == committed, (
        "the payload never named the landed commit as the confirmed tip"
    )
    assert payload["unpushed"] == 0, "everything has landed, so nothing is at risk"


def test_the_tables_payload_names_the_saves_the_pusher_parked(tmp_path: Path):
    """After a parked recovery the two refs `condition()` reads are honestly
    quiet — `unpushed: 0`, `parked: 0`, because `_settle` deletes the local
    stranded ref once the branch is confirmed on the remote — so nothing in
    them can tell a polling tab that a sha it is holding a mark for went to a
    branch instead of main. The payload must say so by NAME, from the store's
    own memory of what it parked, or the poll reads "everything landed" and
    clears the one mark that had to become a problem.

    A real store, a real `file://` remote and a real rejected replay, for the
    sibling test's reason — and the poll waits until the recovery has fully
    settled (pile drained, tip confirmed), because that is exactly the moment
    the refs stop answering and only the memory can.
    """
    import time

    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")
    plan = tmp_path / "plan.git"
    clone = pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    clone.remotes.delete("origin")
    # The hand-push that wins: it changes the same field the save below will,
    # so the replay conflicts and the save's commit parks.
    outside = commit_directly(
        origin,
        {**SEED, PATH: SEED[PATH].replace("owner: ann", "owner: bo")},
        "task-c00001: owner ann -> bo, by hand",
    )
    # Away BEFORE the app starts, back only after the save has committed: the
    # pusher is poked at birth, and with the remote in reach it would absorb
    # the hand-push and swap local main onto it before the save ran — turning
    # the park this test is about into a plain 409 at write time.
    offline = origin.with_name(origin.name + ".offline")
    origin.rename(offline)
    with TestClient(
        create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}")
    ) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        answered = save(client, TASK, {"owner": "cy"})
        assert answered.status_code == 200, answered.text
        committed = answered.json()["commit"]
        offline.rename(origin)
        deadline = time.time() + 15
        while time.time() < deadline:
            payload = client.get("/api/table.json").json()
            if payload.get("landed") == outside and payload.get("unpushed") == 0:
                break
            time.sleep(0.05)

    assert payload["landed"] == outside and payload["unpushed"] == 0, (
        "the recovery never settled, so the state this test is about never arose"
    )
    assert [committed, f"openproj/stranded-{committed}"] in payload.get("parked", []), (
        f"the payload says parked={payload.get('parked')!r} — a drained pile "
        "with a parked sha unnamed is the page telling somebody their work is "
        "on main when it is waiting on a branch"
    )


# Both states of the landing mark, put on real rows and measured. The quiet ring
# is a drawn box with no character in it — exactly the shape of thing this
# repository has shipped twice at 0x0 under a green suite — so the only question
# worth asking about it is how many pixels it came out, and whether it stayed
# inside the frozen id cell instead of lapping into the title column beside it.
_LANDING_MARKS = """
markSaved({commit: 'a'.repeat(40), pushed: false}, '%(task)s');
STRANDED.set('%(pitch)s', 'openproj/stranded-' + 'b'.repeat(40));
draw();
const box = node => {
  const r = node.getBoundingClientRect();
  return {w: Math.round(r.width), h: Math.round(r.height),
          right: Math.round(r.right)};
};
const quiet = tbody.querySelector('tr[data-id="%(task)s"] .unlanded');
const loud = tbody.querySelector('tr[data-id="%(pitch)s"] .stranded');
const tall = row =>
  Math.round(tbody.querySelector(`tr[data-id="${row}"]`).getBoundingClientRect().height);
return {
  quiet: quiet && box(quiet),
  cell: quiet && box(quiet.closest('td')),
  loud: loud && box(loud),
  markedRow: tall('%(task)s'),
  plainRow: tall('%(project)s'),
};
"""


def test_both_landing_marks_are_pixels_a_browser_draws(page: str, tmp_path: Path):
    """The ring and the parked glyph, measured in Chrome.

    The draft row's check and cross shipped as two empty boxes because nothing
    sized the drawing inside them, and the suite was green because it only ever
    asked whether the markup was emitted. The quiet mark here is the same kind
    of thing — a span with no character in it, sized only by its own rule — so
    the claim that it exists is a claim about pixels and is asked of the pixels.
    """
    got = measured_in(
        chrome(),
        page,
        tmp_path / "landing.html",
        1460,
        _LANDING_MARKS % {"task": TASK, "pitch": PITCH, "project": PROJECT},
    )

    assert got["quiet"], "the saved row draws no mark at all"
    assert got["quiet"]["w"] >= 5 and got["quiet"]["h"] >= 5, (
        f"the quiet mark laid out {got['quiet']['w']}x{got['quiet']['h']}, "
        "which is the 0x0 control this repository has already shipped twice"
    )
    assert got["quiet"]["right"] <= got["cell"]["right"], (
        "the mark overflows the frozen id cell and laps into the title column"
    )
    assert got["loud"] and got["loud"]["w"] >= 5 and got["loud"]["h"] >= 8, (
        "the parked glyph is not painted"
    )
    assert got["markedRow"] <= got["plainRow"] + 2, (
        f"the mark grew its row to {got['markedRow']}px against {got['plainRow']}px, "
        "so a quiet mark reads as a different kind of row"
    )


def test_the_table_teaches_its_gestures_beside_the_search_box(seed_root: Path):
    """jcanton, 2026-08-25: "the new record button on top of the table should be
    removed: we already have the + new row at the bottom; move the description
    ... next to the search box so the page is consistent with the timeline and
    graph pages".

    Two claims, and the second is the one a substring search cannot make. The
    sentence has to be IN the aside — the slot `_facets_html` puts at the far end
    of the search box's line, where the graph's pan/zoom line and the timeline's
    window line already ride — and not merely somewhere on the page with the same
    words in it. Parsed rather than searched for the reason `pages.py` exists:
    the shell's stylesheet is inlined into every page, so any comment naming a
    control puts those exact characters into the served bytes.

    And it stays off the reader's copy, which is where the pair used to be
    together: a rendered file has no server to save to, so a line promising an
    editor is a page that stops being believed the first time somebody
    double-clicks.
    """
    from pages import elements

    records, config, _ = load_repo(seed_root)
    index = build_index(records, config, date(2026, 8, 17))
    page = render_table(index, ROUTES, base_commit="deadbee", may_write=True)

    drawn = elements(page)
    asides = [
        i
        for i, e in enumerate(drawn)
        if e.tag == "div" and "aside" in e.attrs.get("class", "").split()
    ]
    assert len(asides) == 1, f"the table draws {len(asides)} aside slots"
    said = drawn[asides[0] + 1]
    assert (said.tag, said.attrs.get("class")) == ("p", "hint"), (
        f"the aside holds {said} rather than the view's own sentence"
    )
    # Case-folded: the sentence is jcanton's to word, and it has been reworded
    # twice. What this test is for is WHERE it is drawn.
    assert "double-click a cell" in said.text.lower() and "drag a row by the grip" in said.text, (
        f"the sentence beside the search box is not the table's: {said.text!r}"
    )

    # And the control it used to stand beside is off the page, not merely
    # restyled: the `+` row at the foot is the one way in now.
    assert not [
        e
        for e in drawn
        if e.tag == "a"
        and "button" in e.attrs.get("class", "").split()
        and e.text.strip() == "New record"
    ], "the table still draws a second way to create a record above the rows"

    reader = elements(render_table(index, ROUTES, base_commit="deadbee"))
    assert not [
        e for e in reader if e.tag == "div" and "aside" in e.attrs.get("class", "").split()
    ], "the reader's table promises gestures it has no server for"


# Modifier bits as `Input.dispatchMouseEvent` counts them. Named, because `4` and
# `8` in a call to a debugger protocol are two numbers nobody can read back.
_ALT, _CTRL, _META, _SHIFT = 1, 2, 4, 8


def _picking(browser: str, page: str, where: Path, steps: list[tuple[str, int]]) -> dict:
    """Click a sequence of cells with modifiers held, and report the selection.

    **Trusted presses, through DevTools.** A synthetic `MouseEvent` carries
    `isTrusted: false` and — the part that matters here — whatever `metaKey` the
    test chose to put on it, which means a test built from them proves the
    handler reads a property it was handed rather than that the gesture works.
    It also cannot show the thing this gesture had to get right: that holding a
    modifier does not leave half the table highlighted as text behind it.

    Each step is a CSS selector for the cell to press and the modifier bitmask to
    hold. The selection is read back as record ids and the one column they share.
    """
    import json
    import shutil
    import time

    from browser import _devtools, _evaluated

    where.write_text(page)
    profile = where.parent / f"{where.stem}-profile"
    shutil.rmtree(profile, ignore_errors=True)
    with _devtools(browser, where.as_uri(), profile) as (call, _said):
        time.sleep(2.5)
        for selector, modifiers in steps:
            at = _evaluated(
                call,
                f"""(() => {{
              const cell = document.querySelector({json.dumps(selector)});
              if (!cell) return null;
              cell.scrollIntoView({{block: 'center'}});
              const box = cell.getBoundingClientRect();
              return [Math.round(box.left + box.width / 2),
                      Math.round(box.top + box.height / 2)];
            }})()""",
            )
            assert at, f"no cell matched {selector}"
            for kind in ("mousePressed", "mouseReleased"):
                call(
                    "Input.dispatchMouseEvent",
                    {
                        "type": kind,
                        "x": at[0],
                        "y": at[1],
                        "button": "left",
                        "clickCount": 1,
                        "modifiers": modifiers,
                        "buttons": 1 if kind == "mousePressed" else 0,
                    },
                )
                time.sleep(0.08)
            time.sleep(0.35)
        return _evaluated(
            call,
            """(() => {
          const picked = [...document.querySelectorAll('#rows td.picked')];
          return {
            ids: picked.map(c => c.dataset.record),
            fields: [...new Set(picked.map(c => c.dataset.field))],
            // What a modifier-click must NOT have left behind: half the table
            // highlighted as text, which is what shift-click means to a browser
            // everywhere else.
            selectedText: (getSelection().toString() || '').trim().length,
          };
        })()""",
        )


def _priority_cells(page: str) -> list[str]:
    """Selectors for the priority cells, in the order the table draws them."""
    return [f'#rows tr:nth-of-type({n}) td[data-field="priority"]' for n in (1, 2, 3)]


def test_a_modifier_click_picks_a_cell_and_shift_takes_the_range(page: str, tmp_path: Path):
    """jcanton, 2026-08-26: "would it be possible to edit the same cell in
    multiple rows by something like ctrl/shift+click", and then: "with cmd
    instead of ctrl for mac, as usual".

    Both, and the handler asks `metaKey || ctrlKey` rather than the platform —
    that is what every list on either platform means, and sniffing the platform
    is a second thing to get wrong. This asks with cmd, which is the one a Mac
    reader will actually press.

    The range is over the rows the table is DRAWING, not over the plan: this
    table is sorted and filtered in the browser, and a range means what the
    reader can see between the two cells they clicked.
    """
    from browser import chrome

    first, _second, third = _priority_cells(page)
    got = _picking(chrome(), page, tmp_path / "range.html", [(first, _META), (third, _SHIFT)])

    assert len(got["ids"]) == 3, f"cmd then shift picked {got['ids']}"
    assert got["fields"] == ["priority"], got["fields"]
    assert not got["selectedText"], (
        "shift-clicking left text selected behind the range, so the gesture "
        "highlighted the table as well as picking it"
    )


def test_a_selection_is_one_column_and_picking_another_replaces_it(page: str, tmp_path: Path):
    """**The whole safety model, and it is a refusal rather than a warning.**

    A selection that could span columns is a selection that can write a status
    into an appetite, and the gesture that would do it — dragging across a row —
    is the one people make by accident. So picking a cell in a different column
    does not extend the selection, it replaces it: the wrong thing is not
    reachable, rather than reachable and refused later.
    """
    from browser import chrome

    first, second, _third = _priority_cells(page)
    other = '#rows tr:nth-of-type(1) td[data-field="status"]'
    got = _picking(
        chrome(), page, tmp_path / "columns.html", [(first, _META), (second, _META), (other, _META)]
    )

    assert got["fields"] == ["status"], (
        f"a selection spans {got['fields']}, so one edit could write two columns"
    )
    assert len(got["ids"]) == 1, f"the priority cells stayed picked: {got['ids']}"


def test_a_plain_click_puts_the_selection_down(page: str, tmp_path: Path):
    """A selection that survives an ordinary click is a selection somebody has
    forgotten about — and the next cell they open writes six records.

    So any click without a modifier, anywhere in the table body, clears it. The
    cost is that a selection cannot be assembled with pauses that involve
    clicking something else, which is the right way round: this gesture is worth
    exactly as much as it is predictable.
    """
    from browser import chrome

    first, second, _third = _priority_cells(page)
    got = _picking(
        chrome(), page, tmp_path / "clear.html", [(first, _META), (second, _META), (second, 0)]
    )

    assert not got["ids"], f"{got['ids']} survived a plain click"


# --------------------------------------------------------------------------- #
# §4: marking work done asks for the day it ended, once
#
# The gate demands `end_date` at `done`, and that field is empty on every row
# anybody is about to mark done — which is a different shape from every gate
# before it. `owner`, `developers` and `person_weeks` are answered once and then
# stay answered, so a bulk status change met the refusal rarely; this one would
# have met it every single time, about every single row.
# --------------------------------------------------------------------------- #


@pytest.fixture
def finishing_page(demo_root: Path) -> str:
    """A table of two tasks that need exactly one thing to be Done: the date.

    Built rather than committed, because the shared corpus deliberately holds a
    done task with no PRs and two ready tasks with none either — and a row short
    of a PR takes the refusal branch, which is the branch this fixture exists not
    to take. Both tasks here cite a pull request and are otherwise complete, so
    `missingFor(row, 'done')` is `['end_date']` and nothing else.
    """
    from openproj.render import render_table

    common = dict(
        kind="task",
        parent=PITCH,
        status="in_progress",
        owner="ann",
        developers=["ann"],
        reviewers=["bo"],
        person_weeks=1.0,
        start_date=date(2026, 8, 3),
        prs=["kilnlab/kiln4py#1"],
    )
    records = [
        Pitch(
            id=PITCH,
            kind="pitch",
            title="Verify the aroma transport port",
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=3.0,
        ),
        Task(id=TASK, title="Reproduce the seam artefact", **common),
        Task(id=OTHER, title="Downgrade numpy for global sums", **common),
    ]
    # `base_commit` and `may_write`, or the page comes back as the read-only
    # export: everything this fixture is for lives inside the template's
    # `editable` branch, and a signed-out reader's table has no `saveCell` in it
    # at all.
    return render_table(
        build_index(records, Config(), date(2026, 8, 17)),
        base_commit="0" * 40,
        may_write=True,
    )


def today_here() -> str:
    """Today as the page's `today()` answers it.

    Both are the local calendar day: the shell's helper subtracts the timezone
    offset before taking the ISO date, precisely so that a laptop east of
    Greenwich in the evening does not offer tomorrow, and node runs in the same
    zone this process does.
    """
    return date.today().isoformat()


PICK_BOTH = (
    f"  PICKED_FIELD = 'status'; PICKED.add('{TASK}'); PICKED.add('{OTHER}');"
    f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"][data-field="status"]\');'
)


def test_the_bulk_panel_asks_for_the_end_date_once_and_writes_it_to_the_selection(
    finishing_page: str,
):
    """The gesture this whole selection mechanism exists for: select the finished
    tasks, set Done, one commit.

    It used to answer "None of these can be Done yet" — every time, because the
    date is empty on every row by construction — so the refusal would have been
    the only thing anybody ever saw. One panel, one answer, and it travels in the
    same PATCH as the status: a selection that goes `done` and then has a date
    added is two commits, and for the length of the first one the plan holds
    records the validator refuses.
    """
    answer = drive_table(
        finishing_page,
        "(async () => {" + PICK_BOTH + "  await saveCells(cell, 'done');" + f"  {SETTLE}"
        "  const panel = document.getElementById('askfor');"
        "  const box = panel.querySelector('input[data-field=\"end_date\"]');"
        "  const asked = {shown: !panel.hidden, said: panel.querySelector('.asking').textContent,"
        "                 fields: [...panel.querySelectorAll('input')].map(i => i.dataset.field),"
        "                 prefilled: box ? box.value : null};"
        "  box.value = '2026-08-21';"
        "  panel.querySelector('#asked').onclick();"
        f"  {SETTLE}"
        "  return asked;"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": "b" * 40,
                    "conflict": None,
                    "pushed": True,
                },
            },
            {"status": 200, "json": {"rows": {}, "problems": []}},
            {"status": 200, "json": {"problems": []}},
        ],
    )

    asked = answer["value"]
    assert asked["shown"], "the selection was refused instead of being asked"
    assert asked["fields"] == ["end_date"]
    assert asked["prefilled"] == today_here(), "the one answer that is nearly always right"
    assert "all 2 selected records" in asked["said"], asked["said"]

    wrote = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert len(wrote) == 1, "one gesture, one commit"
    sent = json.loads(wrote[0]["body"])
    assert sorted(sent["ids"]) == sorted([TASK, OTHER])
    assert sent["fields"] == {"status": "done", "end_date": "2026-08-21"}


def test_the_bulk_panel_still_refuses_what_it_cannot_ask_for(page: str):
    """One answer for the whole batch is honest about a date — "these all finished
    today" is one fact — and dishonest about everything else.

    An owner, an appetite and a reviewer are one fact PER record, so prefilling
    nine rows with one of them would commit a number nobody meant, in one commit,
    on a protected branch. The refusal names the rows, which is what lets somebody
    fix them and try again; it is the shared corpus here, where nobody is on
    either task, and `in_progress` needs somebody on it.

    It was `done` over two tasks that cite no pull request until a missing PR
    became a question rather than a field (`askNoPr`), and the question is one
    fact about the batch: see the test below this one.
    """
    answer = drive_table(
        page,
        "(async () => {" + PICK_BOTH + "  await saveCells(cell, 'in_progress');" + f"  {SETTLE}"
        "  return {shown: !document.getElementById('askfor').hidden,"
        "          said: document.getElementById('row-conflict').textContent};"
        "})()",
    )

    assert answer["value"]["shown"] is False, "it asked for a field nobody can answer in bulk"
    assert "can be In progress yet" in answer["value"]["said"], answer["value"]["said"]
    assert not [call for call in answer["calls"] if call["method"] == "PATCH"]


# --------------------------------------------------------------------------- #
# The done-without-a-PR question, driven
#
# Shared by every door's tests here and imported by `test_writes` and `test_pop`,
# so the words come from `tokens.py` and the presses are made one way.
# --------------------------------------------------------------------------- #

# `drive.js` has no dialogs, so the shell's `<dialog>` is given the two methods it
# calls — the smallest stub that lets the shipped `askNoPr` run unchanged.
NO_PR_MODAL = (
    "NO_PR_BOX.showModal = function () { this.open = true; this.setAttribute('open', ''); };"
    " NO_PR_BOX.close = function () { this.open = false; this.removeAttribute('open'); };"
)
# The question opens on a timer, after the event that asked has finished, and the
# shim's clock moves only when it is told to.
NO_PR_OPENS = f"{SETTLE} __tick(); {SETTLE}"
# A press the way a pointer makes one: a click with a `detail`. A click a key
# makes (`detail` 0) is refused unless that key went down inside the question,
# which is the defence this suite's trusted-Enter test is about.
NO_PR_PRESS = (
    "(b => b.dispatchEvent(new (window.MouseEvent || Event)"
    "('click', {bubbles: true, cancelable: true, detail: 1})))"
)


def no_pr_answer(yes: bool, face: str = "dialog") -> str:
    """JavaScript pressing one of the question's two buttons: in the shell's
    dialog, or in the right-click box's own confirmation face (`face="pop"`)."""
    button = (
        f"document.getElementById('noprask-{'yes' if yes else 'no'}')"
        if face == "dialog"
        else f"POP.querySelector('[data-kind=\"confirm-nopr-{'yes' if yes else 'no'}\"]')"
    )
    return f"{NO_PR_PRESS}({button});"


NO_PR_STATE = (
    "{open: !!NO_PR_BOX.open, said: document.getElementById('noprask-q').textContent,"
    " buttons: [document.getElementById('noprask-yes').textContent,"
    "           document.getElementById('noprask-no').textContent],"
    " panel: !document.getElementById('askfor').hidden}"
)
LANDS = [
    {"status": 200, "json": {"outcome": "committed", "commit": "b" * 40, "conflict": None,
                             "pushed": True}},
    {"status": 200, "json": {"rows": {}, "problems": []}},
    {"status": 200, "json": {"problems": []}},
]
ON_OTHER = (
    f"  const at = () => tbody.querySelector('td[data-record=\"{OTHER}\"][data-field=\"status\"]');"
    "  const cell = at();"
)


def test_done_on_a_row_with_no_pr_asks_before_it_asks_for_the_date(page: str):
    """The table's status cell, on a ready task that cites nothing.

    The question comes first and alone — the date panel is not up behind it —
    because whether this is done at all with nothing merged is what decides
    whether there is a day it ended. Yes opens the panel on what is left, and
    the one PATCH that panel sends carries the waiver with the status and the
    date, so the plan never holds a done record waiting for its waiver.
    """
    answer = drive_table(
        page,
        "(async () => {" + NO_PR_MODAL + ON_OTHER + "  saveCell(cell, 'done');" + NO_PR_OPENS
        + f"  const asked = {NO_PR_STATE};"
        + no_pr_answer(True) + NO_PR_OPENS
        + "  const panel = document.getElementById('askfor');"
        "  const fields = [...panel.querySelectorAll('input')].map(i => i.dataset.field);"
        "  panel.querySelector('input').value = '2026-08-21';"
        f"  panel.querySelector('#asked').onclick(); {SETTLE}"
        "  return {asked, fields, open: !!NO_PR_BOX.open};"
        "})()",
        replies=LANDS,
    )

    asked = answer["value"]["asked"]
    assert asked["open"], "Done on a row with no PR wrote, or opened the date panel, unasked"
    assert asked["said"] == NO_PR_ASKED
    assert asked["buttons"] == [NO_PR_YES, NO_PR_NO]
    assert asked["panel"] is False, "the date was asked for before the question was answered"
    assert answer["value"]["open"] is False
    assert answer["value"]["fields"] == ["end_date"], "the PR is not a box any more"
    wrote = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert len(wrote) == 1, "one answer, one commit"
    assert json.loads(wrote[0]["body"])["fields"] == {
        "status": "done",
        "end_date": "2026-08-21",
        "prs_waived": True,
    }


def test_cancelling_the_question_puts_the_cell_back_to_what_the_row_holds(page: str):
    """Cancel leaves the status where git has it — and the CELL has to say so.

    The editor that was left still showed the rung that was picked, so after
    Cancel the cell read Done over a row that is Ready, and leaving it again
    asked again. Driven through the cell's own editor rather than by calling the
    save, because a save called from outside never drew Done in the cell to
    begin with, and the test would pass with the defect in place.
    """
    answer = drive_table(
        page,
        "(async () => {" + NO_PR_MODAL + ON_OTHER
        + "  openEditor(cell);"
        "  const picker = at().querySelector('.rungpick');"
        "  picker.value = 'done';"
        "  rungFace(picker);"
        "  const face = picker.querySelector('.chipword').textContent;"
        "  picker.onblur();" + NO_PR_OPENS
        + "  const asked = !!NO_PR_BOX.open;"
        + no_pr_answer(False) + NO_PR_OPENS
        + "  return {face, asked, open: !!NO_PR_BOX.open,"
        "          words: [...at().querySelectorAll('.chipword')].map(one => one.textContent),"
        "          editing: !!at().querySelector('.rungpick'),"
        f"          status: DATA.rows['{OTHER}'].status,"
        "          said: document.getElementById('state').textContent};"
        "})()",
    )

    got = answer["value"]
    assert not [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert got["face"] == HUMAN["done"] and got["asked"], got
    assert got["open"] is False
    assert got["words"] == [HUMAN["ready"]], f"the cell reads {got['words']} over a Ready row"
    assert got["editing"] is False, "the editor that was left is still in the cell"
    assert got["status"] == "ready"
    assert got["said"] == "nothing was changed"


def test_a_row_that_cites_a_pr_is_not_asked(half_linked_page: str):
    """The control: a row with a PR goes straight to the date, as it did before
    there was a question at all."""
    answer = drive_table(
        half_linked_page,
        "(async () => {" + NO_PR_MODAL
        + f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"][data-field="status"]\');'
        "  saveCell(cell, 'done');" + NO_PR_OPENS
        + "  return {open: !!NO_PR_BOX.open, panel: !document.getElementById('askfor').hidden};"
        "})()",
    )

    assert answer["value"] == {"open": False, "panel": True}


def test_a_key_that_went_down_before_the_question_cannot_answer_it(page: str):
    """`askNoPr`'s own defence, asked of the dialog without any door's help: a
    click a key made counts only if that key went down inside the question. The
    trusted-Enter test below is the door's half."""
    answer = drive_table(
        page,
        "(async () => {" + NO_PR_MODAL + ON_OTHER + "  saveCell(cell, 'done');" + NO_PR_OPENS
        + "  document.getElementById('noprask-yes').onclick({detail: 0});"
        + "  const typed = !!NO_PR_BOX.open;"
        + "  NO_PR_BOX.dispatchEvent(new Event('keydown', {key: 'Enter'}));"
        + "  document.getElementById('noprask-yes').onclick({detail: 0});" + NO_PR_OPENS
        + "  return {typed, keyed: !!NO_PR_BOX.open,"
        "          panel: !document.getElementById('askfor').hidden};"
        "})()",
    )

    assert answer["value"] == {"typed": True, "keyed": False, "panel": True}, answer["value"]


def test_enter_that_commits_done_does_not_also_answer_the_question(page: str, tmp_path: Path):
    """**Reproduced in Chrome before it was fixed**: Enter in the status cell runs
    the save inside its own keydown, the save opened the question with the focus
    on its yes button, and Chrome delivered the rest of that press — the keypress
    a button is activated by — to that button. The question was answered yes
    before anybody saw it, and the waiver committed.

    A trusted key through DevTools, because a synthetic `KeyboardEvent` runs no
    default action and so cannot activate anything: the defect is entirely in
    what the browser does with the rest of the press.
    """
    import time

    from browser import _devtools, _evaluated

    where = tmp_path / "enter.html"
    where.write_text(page)
    setup = """(() => {
window.__sent = [];
window.fetch = (url, options) => {
  window.__sent.push({url: String(url), method: (options || {}).method || 'GET'});
  return Promise.resolve(new Response(
    JSON.stringify({outcome: 'committed', commit: 'c0ffee', rows: {}, problems: []}),
    {status: 200, headers: {'content-type': 'application/json'}}));
};
const cell = tbody.querySelector('td[data-record="RECORD"][data-field="status"]');
openEditor(cell);
const picker = cell.querySelector('.rungpick');
picker.value = 'done';
rungFace(picker);
picker.focus();
return document.activeElement === picker;
})()""".replace("RECORD", OTHER)
    with _devtools(chrome(), where.as_uri(), tmp_path / "profile", ("--window-size=1400,900",)) as (
        call,
        said,
    ):
        time.sleep(2)
        assert _evaluated(call, setup) is True, "the picker did not take the keyboard"
        for kind in ("rawKeyDown", "char", "keyUp"):
            call(
                "Input.dispatchKeyEvent",
                {
                    "type": kind,
                    "key": "Enter",
                    "code": "Enter",
                    "text": "\r" if kind == "char" else "",
                    "windowsVirtualKeyCode": 13,
                },
            )
        time.sleep(1.5)
        got = _evaluated(
            call,
            "({open: NO_PR_BOX.open, focused: document.activeElement.id,"
            " panel: !document.getElementById('askfor').hidden,"
            " sent: window.__sent.filter(one => one.method !== 'GET').length})",
        )

    assert got == {"open": True, "focused": "noprask-yes", "panel": False, "sent": 0}, (
        f"the Enter that committed the cell also answered the question: {got}; {said}"
    )


@pytest.fixture
def half_linked_page() -> str:
    """Two in-progress tasks, one citing a pull request and one citing none: the
    selection a bulk Done is asked about, and the one whose waiver must reach
    only the row that needs it."""
    from openproj.render import render_table

    common = dict(
        kind="task",
        parent=PITCH,
        status="in_progress",
        owner="ann",
        developers=["ann"],
        reviewers=["bo"],
        person_weeks=1.0,
        start_date=date(2026, 8, 3),
    )
    records = [
        Pitch(
            id=PITCH,
            kind="pitch",
            title="Verify the aroma transport port",
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=3.0,
        ),
        Task(id=TASK, title="Reproduce the seam artefact", prs=["kilnlab/kiln4py#1"], **common),
        Task(id=OTHER, title="Downgrade numpy for global sums", **common),
    ]
    # `ROUTES`: the question's dialog ships only on a page a server stands
    # behind, which is the only kind of page that can write a status.
    return render_table(
        build_index(records, Config(), date(2026, 8, 17)),
        ROUTES,
        base_commit="0" * 40,
        may_write=True,
    )


def test_one_question_covers_a_selection_and_the_waiver_travels_in_its_one_write(
    half_linked_page: str,
):
    """A bulk Done over rows some of which cite no PR used to be refused outright,
    naming them — a PR is one fact per record and no box can type one for nine.
    Whether they were finished with nothing merged is one decision about the
    batch, though, so it is asked once, before the date panel, and the waiver
    goes in the same field map as the status. Which rows it lands on is the
    server's to decide (`save_many`), because one field map is the whole point
    of that route.
    """
    answer = drive_table(
        half_linked_page,
        "(async () => {" + NO_PR_MODAL + PICK_BOTH + "  saveCells(cell, 'done');" + NO_PR_OPENS
        + f"  const asked = {NO_PR_STATE};"
        "  const refused = document.getElementById('row-conflict').textContent;"
        + no_pr_answer(True) + NO_PR_OPENS
        + "  const panel = document.getElementById('askfor');"
        "  const about = panel.querySelector('.asking').textContent;"
        "  panel.querySelector('input').value = '2026-08-21';"
        f"  panel.querySelector('#asked').onclick(); {SETTLE}"
        "  return {asked, refused, about};"
        "})()",
        replies=LANDS,
    )

    asked = answer["value"]["asked"]
    assert asked["open"] and asked["said"] == NO_PR_ASKED, asked
    assert answer["value"]["refused"] == "", "the selection was refused instead of asked"
    assert "all 2 selected records" in answer["value"]["about"]
    wrote = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert len(wrote) == 1, "one gesture, one commit"
    sent = json.loads(wrote[0]["body"])
    assert sorted(sent["ids"]) == sorted([TASK, OTHER])
    assert sent["fields"] == {"status": "done", "end_date": "2026-08-21", "prs_waived": True}


def test_cancelling_the_batch_question_writes_nothing_and_keeps_the_selection(
    half_linked_page: str,
):
    answer = drive_table(
        half_linked_page,
        "(async () => {" + NO_PR_MODAL + PICK_BOTH + "  saveCells(cell, 'done');" + NO_PR_OPENS
        + no_pr_answer(False) + NO_PR_OPENS
        + "  return {picked: PICKED.size, panel: !document.getElementById('askfor').hidden};"
        "})()",
    )

    assert not [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert answer["value"] == {"picked": 2, "panel": False}


@pytest.fixture
def reviving_page() -> str:
    """Two tasks a bulk `in_progress` reads differently: one has never started,
    and the other started in March and was finished.

    This is the shape the union misses. The panel asks about the UNION of what
    the selected rows are missing, and the finished row is missing nothing that
    `in_progress` demands — so it says nothing about `start_date`, is asked
    nothing, and used to take the answer anyway. Everything else that gate wants
    is present on both rows, so the refusal that names a field nobody can answer
    in bulk is out of the way and the date branch is the only one left.
    """
    from openproj.render import render_table

    common = dict(
        kind="task",
        parent=PITCH,
        owner="ann",
        developers=["ann"],
        reviewers=["bo"],
        person_weeks=1.0,
        prs=["kilnlab/kiln4py#1"],
    )
    records = [
        Pitch(
            id=PITCH,
            kind="pitch",
            title="Verify the aroma transport port",
            status="ready",
            owner="ann",
            developers=["ann"],
            reviewers=["bo"],
            person_weeks=3.0,
        ),
        Task(id=TASK, title="Reproduce the seam artefact", status="ready", **common),
        Task(
            id=OTHER,
            title="Downgrade numpy for global sums",
            status="done",
            start_date=date(2026, 3, 2),
            end_date=date(2026, 4, 13),
            **common,
        ),
    ]
    return render_table(
        build_index(records, Config(), date(2026, 8, 17)),
        base_commit="0" * 40,
        may_write=True,
    )


def test_the_bulk_answer_is_never_written_over_a_row_that_already_holds_one(reviving_page: str):
    """A start date is history, and one box may not correct nine rows' worth of it.

    Reopening finished work is the reachable version: select two tasks and set
    them `in_progress`, one of which never started and one of which started on
    2 March. The panel asked once because SOME row was short of a date, prefilled
    today because that is nearly always the right answer for the row that is
    short — and then wrote today over both, destroying a real start date in one
    commit on a protected branch. `saveCell` could never do it: it asks
    `missingFor` of the one row it is about, so the single path can only write a
    field that row has not got.

    The panel is answered here rather than merely counted, because the question
    is not the defect — what the answer then reaches is — and a test that stopped
    at "it asked" would pass against a panel that overwrites.
    """
    answer = drive_table(
        reviving_page,
        "(async () => {" + PICK_BOTH + "  await saveCells(cell, 'in_progress');" + f"  {SETTLE}"
        "  const panel = document.getElementById('askfor');"
        "  const shown = !panel.hidden;"
        "  if (shown) { panel.querySelector('#asked').onclick();" + f" {SETTLE}" + " }"
        "  return {shown, said: document.getElementById('row-conflict').textContent,"
        # Read defensively: a save that lands re-reads the rows, so this page's
        # copy of them is whatever the server sent back. The PATCH body below is
        # what says what was written; this says what the reader is still shown.
        f"          kept: (DATA.rows['{OTHER}'] || {{}}).start_date}};"
        "})()",
        replies=[
            {
                "status": 200,
                "json": {
                    "outcome": "committed",
                    "commit": "b" * 40,
                    "conflict": None,
                    "pushed": True,
                },
            },
            {"status": 200, "json": {"rows": {}, "problems": []}},
            {"status": 200, "json": {"problems": []}},
        ],
    )

    wrote = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert not wrote, (
        "one answer was written to every selected record, the row that already had "
        f"a date included: {json.loads(wrote[0]['body']) if wrote else None}"
    )
    assert answer["value"]["shown"] is False, (
        "it asked for a date one of the two selected rows already holds, and what "
        "the panel asks for it writes to all of them"
    )
    assert answer["value"]["kept"] == "2026-03-02", "the date the record really started"

    said = answer["value"]["said"]
    # The row to act on, named as the table draws it. The remedy in this sentence
    # is "take that row out of the selection", which is done by finding it on the
    # screen behind the banner — so the name has to be the one on the screen.
    assert said.startswith(f"{OTHER_TITLE} already has a start date"), (
        f"the refusal has to name the row to act on, and the field: {said!r}"
    )
    # Neither row is spelled as a filename. `OTHER not in said` was the previous
    # assertion's negative twin and it passed over a banner made of ids alone;
    # both halves are pinned here so that a page that went back to ids fails on
    # the row it names AND on the row it must not.
    assert TASK_TITLE not in said, f"the row that was missing it is not the problem: {said!r}"
    assert TASK not in said and OTHER not in said, (
        f"a selected row is named, not filed: {said!r}"
    )


def test_the_single_cell_panel_prefills_today_for_the_end_date(finishing_page: str):
    """The prefill is keyed on the TYPE and not on a list of field names, which is
    what it was — naming `start_date` alone, so the field that arrived beside it
    offered an empty box in the one place the answer is nearly always today."""
    answer = drive_table(
        finishing_page,
        "(async () => {"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="status"]\');'
        "  await saveCell(cell, 'done');"
        f"  {SETTLE}"
        "  const panel = document.getElementById('askfor');"
        "  return {shown: !panel.hidden,"
        "          value: panel.querySelector('input[data-field=\"end_date\"]').value};"
        "})()",
    )

    assert answer["value"]["shown"]
    assert answer["value"]["value"] == today_here()
    assert not [call for call in answer["calls"] if call["method"] == "PATCH"], (
        "the question is asked before the write, so the answer travels with it"
    )


def test_the_end_date_is_a_field_the_row_is_re_read_after(page: str):
    """`DERIVES_DATES` decides whether the rows come back from the server after a
    save, and a done record's span ENDS at the date it records — so answering the
    panel changes the End column of the row that was edited, which is not the
    column anybody clicked. Left out, the row goes on showing the start date in
    both date columns, styled `derived` like a real forecast, until a reload.
    """
    answer = drive_table(page, "[...DERIVES_DATES].sort()")

    assert answer["value"] == ["cycle", "end_date", "person_weeks", "start_date"]


# --------------------------------------------------------------------------- #
# The catches nobody drove
#
# Twelve `catch` blocks were added to this page's write paths and three of them
# had a test. A `catch` that is never entered is a `catch` whose sentence is
# whatever it was typed as — which is how the two worst ones here got written:
# one promised a refusal the store does not give, and one told somebody to reload
# the tab holding the only copy of what they had typed.
#
# `{reject: …}` and never a scripted 500. A dropped connection is `fetch`
# REJECTING — a `TypeError`, never a status — so a 500 exercises the
# `!response.ok` arm and says nothing at all about the `catch`.
# --------------------------------------------------------------------------- #


DROPPED = {"reject": "Failed to fetch"}


def test_a_bulk_save_on_a_dead_connection_says_so_and_keeps_the_selection(page: str):
    """The one gesture on this page where "nothing happened" and "fifty records
    changed" look identical on screen.

    With no `catch` the rejection escaped unhandled and the selection sat there
    exactly as it had before the press: every row still picked, every cell still
    showing the old value, nothing said. The repeat is what the selection is for,
    so it stays up — the opposite of the landed path, which drops it.
    """
    answer = drive_table(
        page,
        # Priority and not status: a bulk status change asks for the fields the
        # new status needs before it writes anything, and this test is about the
        # write. Two rows, one field, one PATCH.
        "(async () => {"
        f"  PICKED_FIELD = 'priority'; PICKED.add('{TASK}'); PICKED.add('{OTHER}');"
        f'  const cell = tbody.querySelector(\'td[data-record="{TASK}"]'
        '[data-field="priority"]\');'
        "  await saveCells(cell, 'low');"
        f"  {SETTLE}"
        "  return {said: document.getElementById('state').textContent,"
        "          conflict: document.getElementById('row-conflict').hidden,"
        "          picked: [...PICKED].sort()};"
        "})()",
        replies=[DROPPED],
    )
    got = answer["value"]

    assert got["said"] == (
        "2 cells not saved — Failed to fetch. Press it again: it sends the same "
        "values against the same base, so a write that did land is not repeated."
    ), got["said"]
    assert got["picked"] == sorted([OTHER, TASK]), (
        "the selection is what the repeat needs, so it is left up on this branch"
    )
    # Not into the conflict box: that box means the store refused a swap and
    # names what moved, and a dropped connection knows neither.
    assert got["conflict"] is True
    # And it does not promise what the store does not do. `_merge_frontmatter`
    # skips every key whose stored value already equals the one being sent, so a
    # repeat of the SAME write merges and answers 200 — it is not refused, and a
    # sentence saying it would be is a sentence telling somebody to expect an
    # error that never comes.
    assert "refused" not in got["said"], got["said"]
    assert "nothing was sent" not in got["said"].lower(), got["said"]


def test_a_create_on_a_dead_connection_keeps_the_row_and_does_not_say_reload(page: str):
    """The sentence that destroyed the thing it had just preserved.

    `refused()` puts the typed row back with the reason on it — and this said
    "Reload before pressing Create again", one line under that call. `DRAFT` is a
    plain `let` that deliberately does not survive a reload, so following the
    instruction threw away everything the sentence had kept.

    A second tab is the place that outlives the draft, and looking rather than
    pressing is the advice because this press MINTS a record: two presses that
    both landed are two records, and no compare-and-swap catches that.
    """
    answer = drive_table(
        page,
        "(async () => {"
        "  openDraft(); chooseKind('task');"
        "  stage('title', 'Write the migration note');"
        f" await createDraft(); {SETTLE}"
        "  const row = tbody.querySelector('tr.draft');"
        "  return {said: DRAFT ? DRAFT.said : null,"
        "          typed: DRAFT ? DRAFT.fields.title : null,"
        "          creating: CREATING,"
        "          drawn: !!row};"
        "})()",
        replies=[DROPPED],
    )
    got = answer["value"]

    assert got["typed"] == "Write the migration note", (
        "the draft is gone, so what was typed went with it"
    )
    assert got["drawn"] is True, "and the row is not on the screen to be pressed again"
    assert got["creating"] is False, "a flag that survives its own request is a row nobody can make"
    assert got["said"] == [
        "Not created — Failed to fetch. The row is still here and nothing typed is "
        "lost. Look for it in a second tab before pressing Create again, because a "
        "second press that both landed would make two records — reloading this tab "
        "would take the row with it."
    ], got["said"]
    assert "Reload before" not in "".join(got["said"]), (
        "the instruction that throws away the draft this same call just put back"
    )
