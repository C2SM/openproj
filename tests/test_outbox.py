"""Edits kept in this browser while the network is away (design/offline.md).

A save that gets no answer at all is kept in `localStorage` with the commit it
was made against, and the shell sends it again when the network is back. The
claims are about a page's own scripts meeting a rejected fetch and then a
server, so they are asked of the page itself in `tests/js/drive.js`: what was
stored, what was sent, and what the corner says.
"""

from __future__ import annotations

import json
from pathlib import Path

import pygit2
import pytest
from fastapi.testclient import TestClient
from test_injection import run_js
from test_store import commit_directly
from test_web import ANN, PATH, PROJECT, SECRET, SEED, TASK

from openproj.auth import sign_session
from openproj.store import clashes
from openproj.web import SESSION_COOKIE, create_app

KEY = "openproj:outbox"
DROPPED = {"reject": "Failed to fetch"}
LANDED = {"json": {"outcome": "committed", "commit": "c0ffee", "pushed": False}}
CLASH = {
    "status": 409,
    "json": {"outcome": "conflict", "commit": None, "conflict": "title moved", "head": "0" * 40},
}


@pytest.fixture(scope="module")
def pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    repo: Path = tmp_path_factory.mktemp("outbox") / "plan.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, SEED, "seed the corpus")
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        routes = {
            "records": "/",
            "table": "/table",
            # The plain textarea, because the shim is a DOM and not a browser.
            "detail": f"/detail/{TASK}?editor=plain",
        }
        return {name: client.get(route).text for name, route in routes.items()}


def kept(**entries: dict) -> dict[str, str]:
    """A `localStorage` holding these entries, as a page left them."""
    held = {
        record: {
            "base": "b" * 40,
            "fields": {"title": "kept"},
            "body": None,
            "since": 1,
            "turn": 1,
            "name": record,
            "state": "waiting",
            **entry,
        }
        for record, entry in entries.items()
    }
    return {KEY: json.dumps(held)}


def drive(html: str, expression: str, **options) -> dict:
    answer = run_js(html, expression, page=True, **options)
    assert answer["settled"], "the page never settled"
    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    return answer


# The words in an element and everything under it. The shim keeps an element's
# own text in `textContent` and does not gather its children's, which a browser
# does, so the list under the pill is read the long way round.
WORDS = """
const words = node => [node.textContent || '', ...[...(node.children || [])].map(words)]
  .join(' ');
"""

# Waits for the send the shell starts at load, then says what the corner shows.
AFTER_THE_SEND = (
    """
(async () => {"""
    + WORDS
    + """
  await (outboxSending || Promise.resolve());
  const pill = document.getElementById('outbox');
  return {hidden: pill.hidden, said: document.getElementById('outboxgo').textContent,
          state: pill.dataset.state || '',
          list: words(document.getElementById('outboxlist'))};
})()
"""
)


def patches(answer: dict) -> list[dict]:
    return [call for call in answer["calls"] if call["method"] == "PATCH"]


def test_an_edit_kept_in_this_browser_is_sent_once_the_page_can_reach_the_server(pages):
    """The whole point: the next page load that reaches the server sends what was
    kept, as the same PATCH a save makes, against the base it was kept with."""
    answer = drive(
        pages["records"],
        AFTER_THE_SEND,
        storage=kept(**{TASK: {"fields": {"title": "renamed in a tunnel"}}}),
        replies=[LANDED],
    )

    sent = patches(answer)
    assert [call["url"] for call in sent] == [f"/api/record/{TASK}"]
    assert json.loads(sent[0]["body"]) == {
        "base_commit": "b" * 40,
        "fields": {"title": "renamed in a tunnel"},
        "body": None,
    }
    assert KEY not in answer["stored"], "a sent edit is still kept, so it will be sent again"
    assert answer["value"]["hidden"] is True, "the corner still says something is waiting"


def test_a_lapsed_session_keeps_the_edits_and_asks_for_a_sign_in(pages):
    """A 401 on the resend is the session, not the edit. Emptying the queue there
    would lose the work of everybody whose cookie expired during a long drop."""
    answer = drive(
        pages["records"],
        AFTER_THE_SEND,
        storage=kept(**{TASK: {}, PROJECT: {}}),
        replies=[{"status": 401, "json": {"detail": "sign in to make changes"}}],
    )

    assert len(patches(answer)) == 1, "the second edit was sent into the same refusal"
    held = json.loads(answer["stored"][KEY])
    assert sorted(held) == sorted([TASK, PROJECT])
    assert {entry["state"] for entry in held.values()} == {"waiting"}
    assert answer["value"]["said"] == "Signed out — sign in to send 2 kept edits"
    assert "Sign in" in answer["value"]["list"]


def test_a_clash_is_kept_for_a_person_and_not_sent_again(pages):
    """The same edit against the same base gets the same 409, so it waits in the
    list under the pill, which sends the reader to the record to settle it, and
    the timer leaves it."""
    answer = drive(
        pages["records"],
        """
(async () => {"""
        + WORDS
        + """
  await (outboxSending || Promise.resolve());
  const first = document.getElementById('outboxgo').textContent;
  __interval();
  await (outboxSending || Promise.resolve());
  return {first, list: words(document.getElementById('outboxlist')),
          state: document.getElementById('outbox').dataset.state};
})()
""",
        storage=kept(**{TASK: {}}),
        replies=[CLASH, LANDED],
    )

    assert len(patches(answer)) == 1, "a clashed edit was sent again by the timer"
    held = json.loads(answer["stored"][KEY])
    assert held[TASK]["state"] == "clashed"
    assert held[TASK]["reason"] == "title moved"
    assert answer["value"]["first"] == "1 of 1 kept edit not sent"
    assert answer["value"]["state"] == "stuck"
    assert "Open the record to choose a side for each" in answer["value"]["list"]


def test_a_server_fault_leaves_the_edit_waiting_for_the_next_try(pages):
    """A 503 is the plan's pushes being stuck, not the edit being wrong: it stays
    waiting, and the next tick of the timer sends it."""
    answer = drive(
        pages["records"],
        """
(async () => {
  await (outboxSending || Promise.resolve());
  const between = localStorage.getItem('openproj:outbox');
  __interval();
  await (outboxSending || Promise.resolve());
  return {between: JSON.parse(between)};
})()
""",
        storage=kept(**{TASK: {}}),
        replies=[{"status": 503, "json": {"detail": "the pushes are stuck"}}, LANDED],
    )

    assert len(patches(answer)) == 2
    assert answer["value"]["between"][TASK]["state"] == "waiting"
    assert KEY not in answer["stored"], "the second try landed and the edit is still kept"


def test_an_edit_kept_while_its_send_was_in_the_air_is_not_lost(pages):
    """The send read the entry, and before its answer came back a page kept a
    newer edit to the same record. The answer removes what it sent and only
    that: `turn` is what tells the two apart."""
    answer = drive(
        pages["records"],
        f"""
(async () => {{
  OUTBOX.keep({TASK!r}, 'x', 'c'.repeat(40), {{priority: 'high'}}, null);
  await (outboxSending || Promise.resolve());
  return null;
}})()
""",
        storage=kept(**{TASK: {}}),
        replies=[LANDED],
    )

    held = json.loads(answer["stored"][KEY])
    assert held[TASK]["fields"] == {"title": "kept", "priority": "high"}
    assert held[TASK]["turn"] == 2
    assert held[TASK]["state"] == "waiting"


def test_edits_to_one_record_are_kept_as_one_with_the_oldest_base(pages):
    """Newest value per field, and the base the first edit was kept against: a
    newer base than the page ever showed would let the merge take this browser's
    value over a change nobody here has seen."""
    answer = drive(
        pages["records"],
        f"""
(() => {{
  OUTBOX.keep({TASK!r}, 'x', 'one'.padEnd(40, '1'), {{title: 'a'}}, null);
  OUTBOX.keep({TASK!r}, 'x', 'two'.padEnd(40, '2'), {{title: 'b', priority: 'low'}}, 'text');
  OUTBOX.keep({TASK!r}, 'x', 'two'.padEnd(40, '2'), {{priority: 'high'}}, null);
  return OUTBOX.all();
}})()
""",
    )

    entry = answer["value"][TASK]
    assert entry["base"] == "one".ljust(40, "1")
    assert entry["fields"] == {"title": "b", "priority": "high"}
    assert entry["body"] == "text", "a later keep without a body erased the kept one"
    assert entry["turn"] == 3


def test_an_edit_made_past_a_clash_replaces_it(pages):
    """A page that has moved past a clash shows what is stored, so an edit made
    there is a decision against that, and it replaces the clashed edit rather
    than joining it on a base that would clash for ever."""
    answer = drive(
        pages["records"],
        f"""
(() => {{
  OUTBOX.keep({TASK!r}, 'x', 'new'.padEnd(40, '0'), {{priority: 'low'}}, null);
  return OUTBOX.all();
}})()
""",
        storage=kept(**{TASK: {"state": "clashed", "reason": "title moved"}}),
    )

    entry = answer["value"][TASK]
    assert entry["base"] == "new".ljust(40, "0")
    assert entry["fields"] == {"priority": "low"}
    assert entry["state"] == "waiting"


def test_a_record_page_save_with_no_network_is_kept_and_settles_when_sent(pages):
    """The record page's Save, end to end: a rejected PATCH keeps the edit, and
    the send that lands later moves the page forward exactly as an answered save
    would, so the save after it does not collide with it."""
    answer = drive(
        pages["detail"],
        """
(async () => {
  const title = FORM.querySelector('[name=title]');
  title.value = 'renamed in a tunnel';
  title.dispatchEvent(new Event('input', {bubbles: true}));
  await save();
  const said = document.getElementById('state').textContent;
  const unsavedThen = window.unsaved();
  await sendKept();
  return {said, unsavedThen, unsavedNow: window.unsaved(), base: BASE.value};
})()
""",
        replies=[DROPPED, LANDED],
    )
    got = answer["value"]

    sent = patches(answer)
    assert len(sent) == 2
    assert sent[0]["body"] == sent[1]["body"], "the kept edit is not the edit that was saved"
    assert got["said"] == "not saved yet — kept in this browser, and sent when the network is back."
    assert got["unsavedThen"] is True, "a kept edit is not in the plan yet"
    assert got["unsavedNow"] is False, "the page did not take the sent edit as saved"
    assert got["base"] == "c0ffee"
    assert KEY not in answer["stored"]


def test_a_table_cell_kept_offline_loses_its_mark_once_sent(pages):
    """The row keeps the typed value with a mark while it waits, and the mark goes
    when the send lands."""
    answer = drive(
        pages["table"],
        """
(async () => {
  const cell = document.querySelector('#rows tbody td.edit');
  await saveCell(cell, 'renamed in a tunnel');
  const waiting = document.querySelectorAll('#rows .kept').length;
  await sendKept();
  return {waiting, after: document.querySelectorAll('#rows .kept').length,
          said: document.getElementById('state').textContent};
})()
""",
        replies=[DROPPED, LANDED],
    )
    got = answer["value"]

    assert got["waiting"] == 1
    assert got["after"] == 0, "the row still says its value is only in this browser"
    assert KEY not in answer["stored"]
    assert got["said"] == "1 kept edit sent", got["said"]


def test_a_kept_cycle_write_goes_out_to_the_cycle_route(pages):
    """A cycle's setup and a deck's order are kept under `cycle:<n>`, and what is
    sent for them is the `PUT` the cycle page makes, not a PATCH of a record."""
    answer = drive(
        pages["records"],
        AFTER_THE_SEND,
        storage=kept(**{"cycle:41": {"fields": {"deck_order": [TASK]}}}),
        replies=[LANDED],
    )

    sent = [call for call in answer["calls"] if call["method"] == "PUT"]
    assert [call["url"] for call in sent] == ["/api/cycle/41"]
    assert json.loads(sent[0]["body"])["fields"] == {"deck_order": [TASK]}
    assert not patches(answer)
    assert KEY not in answer["stored"]


def test_a_create_in_a_browser_that_is_offline_sends_nothing_and_says_so(pages):
    """A create cannot be kept: replayed after a lost answer it makes a second
    record. So it is not sent at all while the browser says it is offline, which
    is the one moment "nothing was sent" is true, and the typed row stays."""
    answer = drive(
        pages["table"],
        """
(async () => {
  navigator.onLine = false;
  openDraft(); chooseKind('task');
  stage('title', 'Written in a tunnel');
  await createDraft();
  return {said: DRAFT ? DRAFT.said : null, typed: DRAFT ? DRAFT.fields.title : null};
})()
""",
    )
    got = answer["value"]

    assert not [call for call in answer["calls"] if call["method"] == "POST"], answer["calls"]
    assert got["typed"] == "Written in a tunnel"
    assert got["said"] == [
        "Creating a record needs the network, and this browser is offline. Nothing "
        "was sent; do it again once the network is back."
    ], got["said"]

# --------------------------------------------------------------------------- #
# Settling a kept edit that clashed
# --------------------------------------------------------------------------- #


def record(front: str, body: str) -> str:
    return f"---\n{front}---\n{body}"


def test_the_clashes_are_the_ones_the_save_was_refused_for():
    """`clashes` reads the same merge a save makes, so a field both sides moved
    is a clash, a field only one side moved is not, and the body's colliding
    stretch is reported with what each side made of it."""
    base = record("title: A\nstatus: ready\n", "one\ntwo\nthree\n")
    mine = record("title: Mine\nstatus: ready\n", "one\nMINE\nthree\nmine tail\n")
    theirs = record("title: Theirs\nstatus: done\n", "one\nTHEIRS\nthree\n")

    found = clashes(base, mine, theirs)

    assert [(c.key, c.was, c.stored, c.yours) for c in found.fields] == [
        ("title", "A", "Theirs", "Mine")
    ]
    assert [(c.where, c.was, c.stored, c.yours) for c in found.lines] == [
        ("lines 2-2", "two\n", "THEIRS\n", "MINE\n")
    ]
    assert found.body is None, "a body was assembled before every clash had a side"


def test_a_side_for_each_clash_keeps_everything_else_both_sides_did():
    """Choosing only decides which of two colliding edits the merge is handed;
    every edit that collides with nothing goes in from both sides."""
    base = record("title: x\n", "one\ntwo\nthree\nfour\n")
    mine = record("title: x\n", "one\nMINE\nthree\nfour\nmine tail\n")
    theirs = record("title: x\n", "their head\none\nTHEIRS\nthree\nfour\n")

    assert clashes(base, mine, theirs, {0: "yours"}).body == (
        "their head\none\nMINE\nthree\nfour\nmine tail\n"
    )
    assert clashes(base, mine, theirs, {0: "stored"}).body == (
        "their head\none\nTHEIRS\nthree\nfour\nmine tail\n"
    )


def test_one_edit_against_two_of_theirs_is_one_choice():
    """One of mine replacing lines 2-4, theirs replacing 2 and 4 separately: two
    colliding pairs and one stretch. Offered per pair, "stored" for one and
    "yours" for the other dropped mine and one of theirs, and kept neither side."""
    base = record("title: x\n", "1\n2\n3\n4\n5\n")
    mine = record("title: x\n", "1\nM\n5\n")
    theirs = record("title: x\n", "1\nT2\n3\nT4\n5\n")

    found = clashes(base, mine, theirs)
    assert len(found.lines) == 1
    assert found.lines[0].stored == "T2\n3\nT4\n"
    assert found.lines[0].yours == "M\n"
    assert clashes(base, mine, theirs, {0: "stored"}).body == "1\nT2\n3\nT4\n5\n"
    assert clashes(base, mine, theirs, {0: "yours"}).body == "1\nM\n5\n"


def test_the_route_answers_what_clashes_and_the_body_a_choice_comes_to(tmp_path: Path):
    """End to end against the real server: a kept edit refused for a clash, the
    clashes read back, a side chosen, and the resolution saved against `head`."""
    repo = tmp_path / "plan.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, SEED, "seed the corpus")
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        base = client.get("/healthz").json()["head"]
        body = SEED[PATH].split("\n---\n", 1)[1]
        # Both add a line at the end: the same place, two different lines.
        theirs = body.rstrip("\n") + "\nA line of theirs.\n"
        mine = body.rstrip("\n") + "\nA line of mine.\n"
        assert client.patch(
            f"/api/record/{TASK}",
            json={"base_commit": base, "fields": {"title": "Theirs"}, "body": theirs},
        ).status_code == 200
        kept = {"base_commit": base, "fields": {"title": "Mine"}, "body": mine}
        assert client.patch(f"/api/record/{TASK}", json=kept).status_code == 409

        found = client.post(f"/api/clashes/{TASK}", json=kept).json()
        assert [c["key"] for c in found["fields"]] == ["title"]
        assert len(found["lines"]) == 1 and found["body"] is None

        chosen = client.post(f"/api/clashes/{TASK}", json={**kept, "keep": {"0": "yours"}}).json()
        assert "A line of mine." in chosen["body"] and "A line of theirs." not in chosen["body"]
        settled = client.patch(
            f"/api/record/{TASK}",
            json={"base_commit": chosen["head"], "fields": {"title": "Mine"},
                  "body": chosen["body"]},
        )
        assert settled.status_code == 200, settled.text
        assert client.post(
            f"/api/clashes/{TASK}", json={**kept, "keep": {"0": "sideways"}}
        ).status_code == 422


CLASHED = {
    "head": "h" * 40,
    "gone": False,
    "fields": [{"key": "title", "was": "A", "stored": "Theirs", "yours": "Mine"}],
    "lines": [{"where": "lines 2-2", "was": "two\n", "stored": "THEIRS\n", "yours": "MINE\n"}],
    "body": None,
}


def test_the_record_page_settles_a_clashed_edit_with_the_sides_chosen(pages):
    """The panel draws one choice per clash, asks the server for the body the
    choices come to, and saves against the `head` it was drawn at: the fields
    kept as "stored" are left out, so the save leaves them as they are."""
    answer = drive(
        pages["detail"],
        """
(async () => {
  const panel = document.getElementById('resolve');
  for (let i = 0; i < 500 && !panel.querySelector('form'); i++) await Promise.resolve();
  const radios = [...panel.querySelectorAll('input[type=radio]')];
  const shown = {hidden: panel.hidden, choices: radios.length};
  for (const radio of radios) {
    if (radio.name === 'resolve-f0' && radio.value === 'stored') radio.checked = true;
    if (radio.name === 'resolve-b0' && radio.value === 'yours') radio.checked = true;
  }
  await panel.querySelector('form').onsubmit({preventDefault() {}});
  return {...shown, reloads: __reloads()};
})()
""",
        storage=kept(
            **{TASK: {"state": "clashed", "fields": {"title": "Mine", "priority": "low"},
                      "body": "one\nMINE\n"}}
        ),
        replies=[
            {"json": CLASHED},
            {"json": {**CLASHED, "body": "one\nMINE\nthree\n"}},
            LANDED,
        ],
    )
    got = answer["value"]

    assert got["hidden"] is False and got["choices"] == 4
    asked = [c for c in answer["calls"] if "/api/clashes/" in c["url"]]
    assert json.loads(asked[1]["body"])["keep"] == {"0": "yours"}
    saved = patches(answer)
    assert len(saved) == 1
    assert json.loads(saved[0]["body"]) == {
        "base_commit": "h" * 40,
        "fields": {"priority": "low"},
        "body": "one\nMINE\nthree\n",
    }
    assert KEY not in answer["stored"], "the settled edit is still kept"
    assert got["reloads"] == 1


def test_the_record_page_settles_a_commit_a_laptop_parked(pages):
    """On a laptop's server the same panel settles a commit the pusher parked on a
    stranded branch: "yours" is what the server read out of it, the save goes
    against the tip, and the parked commit is then marked settled so its branch
    goes from the remote."""
    sha = "a" * 40
    parked = {"json": [{"sha": sha, "branch": f"openproj/stranded-{sha}", "records": [TASK]}]}
    found = {
        "head": "h" * 40,
        "gone": False,
        "fields": [{"key": "owner", "was": "ann", "stored": "bo", "yours": "cy"}],
        "lines": [],
        "body": None,
        "yours_fields": {"owner": "cy", "priority": "low"},
        "yours_body": None,
    }
    answer = drive(
        pages["detail"],
        """
(async () => {
  const panel = document.getElementById('resolve');
  for (let i = 0; i < 2000 && !panel.querySelector('form'); i++) await Promise.resolve();
  const heading = panel.querySelector('h2').textContent;
  for (const radio of panel.querySelectorAll('input[type=radio]')) {
    if (radio.value === 'yours') radio.checked = true;
  }
  await panel.querySelector('form').onsubmit({preventDefault() {}});
  return {heading, reloads: __reloads()};
})()
""",
        me={"auth": "local", "login": "ann", "member": True, "hosted": "", "team_version": None},
        parked=parked["json"],
        replies=[{"json": found}, LANDED, {"json": {"settled": sha}}],
    )
    got = answer["value"]

    assert got["heading"] == f"A change made on this laptop was parked on openproj/stranded-{sha}"
    asked = [c for c in answer["calls"] if "/api/clashes/" in c["url"]]
    assert json.loads(asked[0]["body"]) == {"parked": sha, "keep": {}}
    saved = patches(answer)
    assert json.loads(saved[0]["body"]) == {
        "base_commit": "h" * 40,
        "fields": {"owner": "cy", "priority": "low"},
        "body": None,
    }
    settled = [c for c in answer["calls"] if c["url"].endswith("/settled")]
    assert [c["url"] for c in settled] == [f"/api/parked/{sha}/settled"]
    assert got["reloads"] == 1


def test_the_record_page_settles_a_drawing_a_laptop_parked(pages):
    """A parked redraw is listed under the record that draws it. Its two sides are
    shown as pictures, and "yours" is put back through the drawing's own save,
    naming the stored blob, before the parked commit is settled."""
    sha = "d" * 40
    parked = [
        {
            "sha": sha,
            "branch": f"openproj/stranded-{sha}",
            "records": [TASK],
            "drawings": [{"id": "draw-a1b2c3", "stored": "e" * 40}],
        }
    ]
    answer = drive(
        pages["detail"],
        """
(async () => {
  const panel = document.getElementById('resolve');
  for (let i = 0; i < 2000 && !panel.querySelector('form'); i++) await Promise.resolve();
  const heading = panel.querySelector('h2').textContent;
  const pictures = [...panel.querySelectorAll('img')].map(img => img.getAttribute('src'));
  for (const radio of panel.querySelectorAll('input[type=radio]')) {
    if (radio.value === 'yours') radio.checked = true;
  }
  await panel.querySelector('form').onsubmit({preventDefault() {}});
  return {heading, pictures, reloads: __reloads()};
})()
""",
        me={"auth": "local", "login": "ann", "member": True, "hosted": "", "team_version": None},
        parked=parked,
        replies=[{"text": "PNG-MINE"}, LANDED, {"json": {"settled": sha}}],
    )
    got = answer["value"]

    branch = f"openproj/stranded-{sha}"
    assert got["heading"] == f"A drawing changed on this laptop was parked on {branch}"
    mine = f"/api/parked/{sha}/drawings/draw-a1b2c3.png"
    assert got["pictures"] == ["/drawings/draw-a1b2c3.png", mine]
    assert not [c for c in answer["calls"] if "/api/clashes/" in c["url"]], "a PNG has no clashes"
    put = [c for c in answer["calls"] if c["method"] == "PUT"]
    assert [(c["url"], c["body"]) for c in put] == [("/api/drawing/draw-a1b2c3", "PNG-MINE")]
    settled = [c["url"] for c in answer["calls"] if c["url"].endswith("/settled")]
    assert settled == [f"/api/parked/{sha}/settled"]
    assert got["reloads"] == 1


def test_keeping_the_stored_drawing_only_settles_the_parked_commit(pages):
    sha = "d" * 40
    parked = [
        {
            "sha": sha,
            "branch": f"openproj/stranded-{sha}",
            "records": [TASK],
            "drawings": [{"id": "draw-a1b2c3", "stored": "e" * 40}],
        }
    ]
    answer = drive(
        pages["detail"],
        """
(async () => {
  const panel = document.getElementById('resolve');
  for (let i = 0; i < 2000 && !panel.querySelector('form'); i++) await Promise.resolve();
  for (const radio of panel.querySelectorAll('input[type=radio]')) {
    if (radio.value === 'stored') radio.checked = true;
  }
  await panel.querySelector('form').onsubmit({preventDefault() {}});
  return __reloads();
})()
""",
        me={"auth": "local", "login": "ann", "member": True, "hosted": "", "team_version": None},
        parked=parked,
        replies=[{"json": {"settled": sha}}],
    )

    writes = [(c["method"], c["url"]) for c in answer["calls"] if c["method"] != "GET"]
    assert writes == [("POST", f"/api/parked/{sha}/settled")]
    assert answer["value"] == 1
