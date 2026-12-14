"""The server's contract, written before the server exists.

Phase 1 shipped four pages that could only be read. This is what changes when a
browser can write, and almost every assertion below is about one of five
decisions:

* **Reads are public, writes are not.** The content is public by decision, so
  every GET answers an anonymous browser. The gate lives on the two write
  endpoints and is checked *per request* from the signed session, never at login
  alone: a server that only asks about membership at `/auth/callback` and then
  issues a cookie to whoever authenticated has handed write access to every
  GitHub user on earth. `test_a_signed_in_non_member_is_refused_at_the_write`
  is the one that would catch that, and it is why the non-member in these tests
  holds a *valid* session.
* **The author is the session, and only the session.** The author/committer split
  in `store.py` is the team's only audit trail, and it is worth precisely as much
  as the guarantee that the author string was not client-supplied. Hence a header
  and a query parameter that both try to be somebody else.
* **The writable surface is a closed set by construction.** The path is derived
  from an id that has to match the one KINDS-derived pattern first, and the
  kind comes from the id prefix — not from the body, and never from string
  concatenation. Branch protection (spec §13) means a bad write cannot be
  force-pushed away, so the bound has to be at the door.
* **A save preserves the file.** `PATCH` sends only the touched fields, and what
  lands in git differs from what was there by exactly the lines that changed —
  comments, key order, list style and body intact. "Edit it in git if you prefer"
  stops being true the first time a save reformats somebody's file, and nobody
  comes back after that.
* **A refusal writes nothing.** A 409 leaves HEAD where it was and carries a
  rendered conflict with no `<<<<<<<` in it, because a conflict marker that
  reaches the client reaches a textarea.

Everything git-shaped is asserted against the repository with pygit2 rather than
against the API's own answer, since the API reporting success is exactly the
thing under test. The bare repo is seeded with `test_store`'s `commit_directly`
so that both suites agree on what a plan repository looks like.
"""

from __future__ import annotations

import base64
import contextlib
import json
import queue
import re
import threading
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
import pygit2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from pages import elements, render_source, tags

# `test_remote` owns the vocabulary for a plan with a remote on the other end of
# it — what a fork looks like, how to take the remote away without a socket, and
# what a person with a terminal does. Imported rather than copied, so section 13
# below cannot drift into building a fork this project would not recognise.
from test_remote import contains, pushed_from_a_terminal, tree_now, unplugged
from test_store import commit_directly

from openproj.auth import User, sign_session
from openproj.model import KIND_NAMES, OPTIONAL_KINDS, VIEW_NEEDS, VIEWS, _an
from openproj.web import STATE_LOOKUPS, STATE_RESERVE, create_app

ORG = "kilnlab"
SECRET = "a-real-signing-secret-for-tests"
CLIENT_ID = "Iv1.0123456789abcdef"
CLIENT_SECRET = "s3cr3t-client-secret"

# Named exactly, because the `__Host-` prefix is load-bearing: it makes cookie
# fixation from a sibling subdomain structurally impossible and forces the
# browser to enforce Secure, Path=/ and no Domain on our behalf.
#
# Enforce is the operative word, and it is why there are two names. The browser
# does not accept the prefix over plain HTTP at all, so a local run — where the
# whole team will meet this tool first — uses the bare one. Spelled out here
# rather than imported for the same reason as always: a test that imports the
# name it is checking agrees with the code by construction.
SESSION_COOKIE = "__Host-openproj_session"
SESSION_COOKIE_INSECURE = "openproj_session"
STATE_COOKIE = "op_state"
NEXT_COOKIE = "op_next"
RENEWING_COOKIE = "op_renewing"

ANN = User(login="ann", member=True)
MALLORY = User(login="mallory", member=False)

TASK = "task-c00001"
OTHER = "task-c00002"
DONE = "task-c00003"
PITCH = "pitch-b20000"
PROJECT = "proj-a10000"

PATH = f"tasks/{TASK}.md"

# What those five records are CALLED. Every refusal and every announcement a
# person reads names a record by its title, so a test that reads one needs the
# title beside the id. Written out here rather than read off `SEED` below, for
# the reason the session cookie above is written out: a test that derives the
# string it is checking from the thing it is checking agrees with it by
# construction and would go on passing if both moved together.
TASK_TITLE = "Reproduce the 2-GPU seam artefact"
OTHER_TITLE = "Downgrade numpy for global sums"
DONE_TITLE = "Read the 2014 stable-summation paper"
PITCH_TITLE = "Verify the aroma transport port"
PROJECT_TITLE = "Distributed driver"


# --------------------------------------------------------------------------- #
# The corpus
#
# Small, valid but for one deliberate blocker, and one file hand-formatted the
# way a person writes one — a leading comment, a blank line inside the
# frontmatter, key order that is nobody's business but theirs, an inline comment
# and two flow-style lists. That file is the round-trip promise made concrete.
# --------------------------------------------------------------------------- #

HAND_FORMATTED = """---
# Two GPUs, and only at the seam. The note at the bottom belongs with the file.
title: Reproduce the 2-GPU seam artefact
kind: task
status: in_progress
person_weeks: 1.5          # measured on firebrick, not guessed

id: task-c00001
parent: pitch-b20000
owner: ann                 # ann has the upstream contacts
reviewers: [bo, cy]
start_date: 2026-07-06
priority: medium
tags: [gpu, verification]
prs: []
---

The artefact shows up at the drum seam only, and only with two ranks.
It is not visible in the tapdeck reference data.
"""

SEED = {
    "config/defaults.yaml": "schema_version: 2\nnominal_availability: 1.0\n",
    # Present so that a server which fails to read it is caught. It was not, and
    # the roster check was off in the browser for as long as this file was absent.
    "config/people.yaml": "known_people: [ann, bo, cy]\n",
    f"projects/{PROJECT}.md": (
        "---\n"
        "id: proj-a10000\n"
        "kind: project\n"
        "title: Distributed driver\n"
        "status: in_progress\n"
        "owner: ann\n"
        "reviewers: [bo]\n"
        "start_date: 2026-07-01\n"
        "priority: high\n"
        "---\n"
        "\nThe standalone driver, on more than one rank.\n"
    ),
    f"pitches/{PITCH}.md": (
        "---\n"
        "id: pitch-b20000\n"
        "kind: pitch\n"
        "title: Verify the aroma transport port\n"
        "parent: proj-a10000\n"
        "status: ready\n"
        "owner: ann\n"
        "reviewers: [bo]\n"
        "person_weeks: 3\n"
        "priority: high\n"
        "---\n"
        "\nPort the blend-weight coefficients and check them against tapdeck.\n"
    ),
    PATH: HAND_FORMATTED,
    f"tasks/{OTHER}.md": (
        "---\n"
        "id: task-c00002\n"
        "kind: task\n"
        "title: Downgrade numpy for global sums\n"
        "parent: pitch-b20000\n"
        "status: ready\n"
        "owner: bo\n"
        "reviewers: [ann]\n"
        "person_weeks: 0.5\n"
        "priority: low\n"
        "---\n"
        "\nGlobal sums stopped being reproducible at numpy 2.1.\n"
    ),
    # The one deliberate blocker in the corpus: done, with nothing to show for it.
    f"tasks/{DONE}.md": (
        "---\n"
        "id: task-c00003\n"
        "kind: task\n"
        "title: Read the 2014 stable-summation paper\n"
        "parent: pitch-b20000\n"
        "status: done\n"
        "owner: cy\n"
        "review_waived: true\n"
        "person_weeks: 0.5\n"
        "---\n"
        "\nA 2014 paper on halo exchange.\n"
    ),
}

# A task whose stated start date has gone by with nobody having touched it: the
# date was typed while it was still next month, and the calendar moved. This is
# drift — `validate_all` says so as a warning — and it is the state that must not
# read as somebody typing a date into the past, because a record in it is
# otherwise fully editable.
#
# Deliberately NOT in `SEED`, which every test in this file and in `test_coedit`
# is written around: a record with a standing warning on it would change what
# half the assertions about problems and counts in both files are counting.
# Committed by the tests that want it, over the seeded tree, the way a person
# with a terminal would.
DRIFTED = "task-c00004"
DRIFTED_RECORD = (
    "---\n"
    "id: task-c00004\n"
    "kind: task\n"
    "title: Chase the halo-exchange regression\n"
    "parent: pitch-b20000\n"
    "status: ready\n"
    "owner: cy\n"
    "reviewers: [ann]\n"
    "person_weeks: 1.0\n"
    "start_date: 2026-07-02\n"
    "priority: medium\n"
    "---\n"
    "\nTyped when it was still next month.\n"
)
DRIFTED_SEED = {**SEED, f"tasks/{DRIFTED}.md": DRIFTED_RECORD}


@pytest.fixture
def repo_path(tmp_path: Path) -> Path:
    """A bare repository, seeded the way `test_store` seeds one.

    In production the data repository is a different repository from this one, so
    the server is only ever pointed at a path — never at its own checkout.
    """
    path = tmp_path / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")
    return path


@pytest.fixture
def client(repo_path: Path):
    """A signed-in member, in the mode the team runs locally.

    The session cookie is set even in `auth="dev"` because the author of a commit
    comes from the session in both modes; dev decides who may write, never who
    gets the credit.
    """
    with TestClient(create_app(repo_path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        yield client


@pytest.fixture
def secure_client(repo_path: Path):
    """The production configuration, with nobody signed in."""
    app = create_app(
        repo_path,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app) as client:
        yield client


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


# `TestClient` is an `httpx.Client`, so the helpers below work unchanged against
# the live server the events test needs.


def head(client: httpx.Client) -> str:
    return client.get("/healthz").json()["head"]


def git_head(repo_path: Path) -> str:
    return str(pygit2.Repository(str(repo_path)).references["refs/heads/main"].target)


def file_at(repo_path: Path, commit: str, path: str) -> str:
    return pygit2.Repository(str(repo_path))[commit].tree[path].data.decode("utf-8")


def commit_at(repo_path: Path, commit: str) -> pygit2.Commit:
    return pygit2.Repository(str(repo_path))[commit]


def save(client: httpx.Client, record_id: str, fields: dict, *, base=None, body=None):
    """One Save is one PATCH is one commit. Only the touched fields travel."""
    return client.patch(
        f"/api/record/{record_id}",
        json={"base_commit": base or head(client), "fields": fields, "body": body},
    )


def save_many(client: httpx.Client, ids: list[str], fields: dict, *, base=None):
    """One gesture is one PATCH is one commit, however many records it names."""
    return client.patch(
        "/api/records",
        json={"base_commit": base or head(client), "ids": ids, "fields": fields},
    )


def rekind(
    client: httpx.Client,
    record_id: str,
    kind: str,
    *,
    base=None,
    drops=None,
    confirming=False,
    **parent,
):
    """Change a record's kind, which makes a new record and retires the old one.

    `parent=` refiles it in the same commit, and is sent only when given: the
    route reads "absent" as "where it is" and `""` as "nowhere".

    `confirming` walks the route's own two-step: ask, and if the answer is "this
    drops these fields", send that list back. It is what the page does, and a
    caller that wants the write rather than the question should not have to know
    which fields a rung happens not to read — a note carries a default priority
    and an issue does not read one, which is not a fact any caller of this helper
    is about.
    """
    base = base or head(client)
    body = {"base_commit": base, "id": record_id, "kind": kind, **parent}
    if drops is not None:
        body["drops"] = drops
    answer = client.post("/api/rekind", json=body)
    if confirming and answer.status_code == 409 and "drops" in answer.json():
        return client.post("/api/rekind", json={**body, "drops": answer.json()["drops"]})
    return answer


def a_lone_project(client: httpx.Client) -> str:
    """A project with no parent and nothing filed under it.

    The corpus's own project has a pitch under it, and nothing may be filed under
    a product — so it is the case the route refuses, not the case that shows what
    a rung stops reading. This one is a codebase somebody wrote down as a project
    and then decided was a container.
    """
    made = create(
        client,
        {
            "kind": "project",
            "title": "Spare codebase",
            "status": "shaping",
            "owner": "ann",
            "priority": "high",
        },
    )
    assert made.status_code == 201, made.text
    return made.json()["id"]


def a_leaf_pitch(client: httpx.Client) -> str:
    """A pitch under the project with nothing filed under it.

    The corpus's own pitch has three tasks under it, and nothing may be filed
    under a task — so it is the case the route refuses, not the case it exists
    for. This is jcanton's example: a pitch that turns out to be one task.
    """
    made = create(
        client,
        {
            "kind": "pitch",
            "title": "Chaff optics",
            "parent": PROJECT,
            # `shaping` and not `ready`: a ready record needs somebody on it, and
            # what is under test is the kind and not the status gate.
            "status": "shaping",
            "owner": "ann",
            "person_weeks": 2,
        },
    )
    assert made.status_code == 201, made.text
    return made.json()["id"]


def remove(client: httpx.Client, record_id: str, *, base=None, also=None):
    """A DELETE carries a body, which is unusual and deliberate.

    Two things are in it. The base commit, because that is what makes every other
    write here a compare-and-swap, and a delete without one would be the single
    write in this app that cannot say what it thought it was removing. And
    `also` — the ids the confirmation panel showed — so the server can refuse a
    cascade whose reach has changed since somebody read it.
    """
    payload: dict = {"base_commit": base or head(client)}
    if also is not None:
        payload["also"] = also
    return client.request("DELETE", f"/api/record/{record_id}", json=payload)


def create(client: httpx.Client, fields: dict, *, base=None, body=None):
    return client.post(
        "/api/record",
        json={"base_commit": base or head(client), "fields": fields, "body": body},
    )


def index_of(client: httpx.Client) -> dict:
    return client.get("/api/index.json").json()


def bet_rows(page: str) -> list[tuple[str, str, str]]:
    """(id, kind, status) per BET on the betting table.

    Read off the markup each column actually draws, and the two are no longer the
    same shape: kind is still a chip, and status is the app's own picker, a button
    whose face is the `chip st-…` it was. Both carry the rung in a class, which is the point
    — a picker that dropped the ladder's colour would have taken the one column a
    room reads DOWN and made it ink.

    Matched on markup and not on cell text, which is the older lesson here: the
    regex that read `<td>ready</td>` did not fail when the cell grew a chip, it
    matched nothing and left three assertions passing over an empty list.

    **The bets, and not every row.** A pitch's tasks are drawn under it now, so
    that their appetites can be typed where the bet is argued about, and they are
    rows of this table like any other — but they carry no tick, they take their
    cycle from the pitch above them, and they are `shaping` and `thinking` as
    readily as `ready`, because an unsized task is exactly what the room is there
    to size. Every caller of this asks a question about the things a cycle can
    be stamped onto, and `data-rung` is exactly what says which rows those are:
    empty on a bet, a connector on a task. Read as "every row", the order test
    below would have been asking whether a plan's tasks are sorted by status,
    which is not a claim anybody made.
    """
    return [
        (record_id, kind, status)
        for record_id, rung, kind, status in re.findall(
            r'<tr data-id="([^"]+)" data-rung="([^"]*)"[^>]*>.*?<span class="chip kind-(\w+)">'
            r'.*?<button[^>]*class="rungpick pick" data-vocab="status" name="status"'
            r' value="(\w+)"',
            page,
            re.S,
        )
        if not rung
    ]


# --------------------------------------------------------------------------- #
# 1. Reads, which need no login and are the same pages Phase 1 shipped
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "route", ["/", "/table", f"/detail/{TASK}", "/detail", "/graph", "/timeline"]
)
def test_every_view_is_served_as_a_page(client: TestClient, route: str):
    response = client.get(route)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text.lstrip().startswith("<!doctype html>")


def test_the_table_renders_the_repository_as_it_is_right_now(client: TestClient):
    """Served from the live index, not from a `derived/` directory checked in
    yesterday: the one blocker in the corpus has to be counted here."""
    body = client.get("/table").text

    assert "Reproduce the 2-GPU seam artefact" in body
    assert "Downgrade numpy for global sums" in body
    assert '<table id="rows"' in body
    assert 'id="blocker-count">1<' in body  # task-c00003 is done with no PRs


def test_a_served_page_navigates_by_route_and_not_by_filename(client: TestClient):
    """The static build links `graph.html`; a served page must link `/graph`.

    Left alone this is the failure where every link in the header 404s, which is
    both the first thing anybody clicks and the kind of bug that survives a demo
    because the author always lands on the page they were working on. The `.html`
    check covers the links the page's JavaScript builds as well, which is where
    the detail links live.
    """
    for route in ("/", "/detail", "/graph", "/timeline"):
        body = client.get(route).text
        assert not re.search(r'href="[^"]*\.html', body), route
        assert 'href="/graph"' in body, route


def test_every_route_says_which_nav_item_it_is(client: TestClient):
    """Every route that serves a page, asked of the server and not of `_page`.

    Two of them are why this is a test about routes rather than about a template.
    `/cycle/37` and `/detail/task-c00001` are pages a reader reaches from the nav,
    and neither is the href of the link that got them there — an implementation
    that lit the item whose `href` matched the current URL would leave both of
    them dark, which is the state every page on this app was in before this round.

    `/new` marks nothing, on purpose: it is not one of them, and pressing Table
    from it abandons the form rather than staying put. `render_detail`'s creating
    branch is where that is argued; this is where it is held.
    """
    from pages import lit

    for route, item in (
        ("/", "Records"),
        ("/table", "Table"),
        ("/graph", "Graph"),
        ("/timeline", "Timeline"),
        ("/cycles", "Cycles"),
        ("/cycle/37", "Cycles"),
        # A deck is one cycle's handout and deliberately not a seventh tab, so it
        # lights the item that got you there — the same argument `/cycle/37` makes.
        ("/deck/37", "Cycles"),
        ("/people", "People"),
    ):
        assert lit(client.get(route).text) == [item], route

    # Off the nav and still served. `/detail` was the table with none of its
    # controls, so the tab went and the page stayed — every title links to it,
    # and in the export `detail.html` is the whole corpus in one file. A page
    # that lights nothing is a state the nav must draw, not a page that forgot
    # to say where it is. `/new` has always been in that position. `/help` is in it
    # since Help moved to the footer, where its own link carries the mark instead —
    # `test_help_is_in_the_footer_of_every_page_and_marks_itself_there` holds that half.
    for route in ("/detail", f"/detail/{TASK}", "/new?kind=task", "/help"):
        assert lit(client.get(route).text) == [], route


def test_a_detail_route_serves_one_record_and_not_the_whole_corpus(client: TestClient):
    """A shareable per-record URL is the point of the route existing at all; a
    page that ships every record and hides all but one with JavaScript is the
    static build, and it is what this route replaces."""
    body = client.get(f"/detail/{TASK}").text

    assert "Reproduce the 2-GPU seam artefact" in body
    assert "the tapdeck reference data" in body  # the shaping doc, rendered
    # Scoped to the article: other records legitimately appear elsewhere on the
    # page now, in the autocomplete list for parent and depends_on. What must not
    # happen is a second record being *served*.
    article = body.split("<article", 1)[1].split("</article>")[0]
    assert "Downgrade numpy for global sums" not in article
    assert len([one for one in elements(body) if one.tag == "article"]) == 1


def test_a_record_that_does_not_exist_is_a_404_and_not_an_empty_page(client: TestClient):
    assert client.get("/detail/task-ffffff").status_code == 404


@pytest.mark.parametrize(
    ("address", "says"),
    [
        ("/detail/task-ffffff", "No record 'task-ffffff'."),
        ("/cycle/99999", "A cycle is numbered 0 to 9999."),
        ("/records", "There is no page at /records."),
    ],
)
def test_an_address_with_nothing_at_it_answers_a_page(
    client: TestClient, address: str, says: str
):
    """A browser asking for a page that is not there gets a page, and a 404.

    It got FastAPI's default — `{"detail": "no record 'task-ffffff'"}` as the
    whole document, with no viewport tag, so a stale link opened on a phone was a
    980px line of JSON in tiny type and no way back into the plan but Back.

    Asked of the parsed document: the shell's viewport tag, the nav, a heading,
    the route's own reason as a sentence, and the way out. A program asking the
    same address for JSON still gets JSON, and an `/api/` address gets JSON
    whatever it asks for — the handler is about addresses a person types.
    """
    answer = client.get(address, headers={"Accept": "text/html,*/*;q=0.8"})
    assert answer.status_code == 404
    assert answer.headers["content-type"].startswith("text/html")
    found = elements(answer.text)
    assert any(
        one.tag == "meta" and one.attrs.get("name") == "viewport" for one in found
    ), "the not-found page has no viewport tag, so a phone lays it out at 980px"
    assert any(one.tag == "nav" for one in found), "the not-found page has no nav"
    assert any(one.tag == "h1" and one.text == "Not in this plan" for one in found)
    assert any(one.tag == "p" and one.text == says for one in found), (
        f"the page does not say {says!r}: {[one.text for one in found if one.tag == 'p']}"
    )
    assert any(one.tag == "a" and one.text == "Go to Records" for one in found)

    program = client.get(address, headers={"Accept": "application/json"})
    assert program.status_code == 404
    assert program.headers["content-type"] == "application/json"


def test_an_api_address_with_nothing_at_it_stays_json_for_a_browser(client: TestClient):
    answer = client.get("/api/body/task-ffffff", headers={"Accept": "text/html"})
    assert answer.status_code == 404
    assert answer.json() == {"detail": "no such record"}


@pytest.mark.parametrize(
    "route",
    [
        "/",
        f"/detail/{TASK}",
        # The slide editor, which is its own renderer on the record's address and
        # inlines three blocks written for other pages — the combobox, the Ace
        # surface and the whole of `controls.py`'s editor toolkit. Three imported
        # scripts and one of its own is exactly the shape this test is about.
        f"/detail/{TASK}?view=slide",
        "/detail",
        "/graph",
        "/timeline",
        "/people",
        "/cycles",
        "/deck/37",
        "/new?kind=task",
    ],
)
def test_no_page_declares_one_name_twice(client: TestClient, route: str):
    """Several `<script>` blocks, one global scope between them.

    The graph called the node you picked first `source` and the shell calls the
    event stream `source`; a second top-level declaration of a name is a
    SyntaxError that throws away the *whole* later script, so the plan-changed
    banner was dead on that one page and nowhere else. Nothing in the page says
    so — it fails silently, in the console, on one route.
    """
    # Only the scripts this app writes. The vendored bundles declare their own
    # names at column 0 inside their own module wrappers — cytoscape-elk has two
    # `defaults` in two webpack modules — and they are not ours to police.
    # Matched by content rather than by size: the smallest of them is 11 KB.
    #
    # Read out of the directory rather than listed here. This test named three
    # files, ELK replaced two of them, and every route failed on a missing path —
    # which is at least loud. The quiet version is a library added and not listed,
    # whose globals then count as ours and are reported as our collisions.
    from openproj.render import _static_dir, _yjs

    vendored = {path.read_text() for path in _static_dir().iterdir() if path.suffix == ".js"}
    # Yjs too, and by the text the page actually carries rather than by the file:
    # it is the one vendored library that cannot be inlined verbatim, so its
    # block is upstream's bytes with two lines rewritten. Compared against
    # `_yjs()` and not against `yjs.bundle.mjs`, or the transformed copy reads as
    # ours and this test starts policing lib0's minifier.
    vendored.add(str(_yjs()))
    ours = "\n".join(
        block
        for block in re.findall(r"<script[^>]*>(.*?)</script>", client.get(route).text, re.S)
        if block not in vendored
    )
    names = re.findall(r"^(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)", ours, re.M)
    twice = sorted({name for name in names if names.count(name) > 1})

    assert not twice, f"{route} declares {twice} more than once"


@pytest.mark.parametrize(
    # The write-making pages. Not the landing: it offers no writes at all, and
    # `assert fetches` below exists precisely to keep a page with nothing to
    # announce from satisfying the count vacuously.
    "route",
    [
        "/table",
        f"/detail/{TASK}",
        # The slide editor. It was NOT in this list, and that is the whole of
        # jcanton's 2026-09-21 report from the deployed service: its Save
        # announced neither end of the write, so the server's own news of the
        # commit came back down the stream as "This was just changed by somebody
        # else" over the slide he had just saved. Every other write path on this
        # page — the asset upload, the drawing save — already had its pair, which
        # is what a census is for.
        f"/detail/{TASK}?view=slide",
        "/graph",
        "/cycles",
        "/cycle/1",
        "/new?kind=task",
    ],
)
def test_every_write_a_page_makes_is_announced_before_and_after_it(client: TestClient, route: str):
    """Otherwise the server's own news comes back as somebody else's.

    Every commit is broadcast to every tab including the one that made it, and the
    shell can only suppress its own by being told a write is in the air *before*
    it starts — the server announces to the stream before it answers the request.
    Two of five write paths did this; the other three, and the asset upload, did
    not, so pasting an image popped "The plan changed." over your own paste and
    nothing ever hid it again.

    Counted rather than spot-checked: the defect was a path nobody had thought
    about, so the assertion is about all of them at once.
    """
    body = client.get(route).text
    scripts = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", body, re.S))

    # A write is a POST, PATCH or PUT. `/api/preview` renders markdown and commits
    # nothing, and `/api/index.json` is a GET.
    fetches = [
        url
        for url, _ in re.findall(
            r"fetch\(\s*(`[^`]*`|'[^']*')[^)]*?method: '(POST|PATCH|PUT)'", scripts, re.S
        )
        # `/api/preview` renders markdown and `/api/slide/preview` renders a
        # slide; both answer with html and commit nothing. Two spellings because
        # they are two routes, and the substring that covers the first does not
        # cover the second — which would have counted the slide editor's preview
        # as a write and demanded a pair of announcements for a GET in a POST's
        # clothing.
        if "/api/preview" not in url and "/api/slide/preview" not in url
        # Chooses who a shared tailnet device writes as: a cookie, no commit,
        # and so no news of its own to tell apart from anybody else's.
        and url != "'/api/as'"
        # Reads what a kept edit clashes with, and the body a choice comes to: a
        # POST only because a kept body can be a whole document. It commits
        # nothing, so there is no news of it on the stream to tell apart.
        and "/api/clashes/" not in url
        # Turns a selection into an anchor for a review comment: a POST because
        # it carries the selected text, and it commits nothing.
        and not url.endswith("/anchor`")
    ]
    # The one path here where "how many fetch call sites does the source hold"
    # and "how many writes can happen per press" genuinely differ: `openDrawing`
    # chooses `PUT /api/drawing/<id>` or `POST /api/drawing` with a ternary at
    # Save time, never both, and wraps whichever fires in exactly one
    # `openproj:writing`/`openproj:wrote` pair. Every other write path here is
    # one call site because it is one write; this is two call sites for the one
    # save button, so the pair is collapsed into the single write it is before
    # asking whether the count below balances.
    if "'/api/drawing'" in fetches and "`/api/drawing/${entry.id}`" in fetches:
        both = ("'/api/drawing'", "`/api/drawing/${entry.id}`")
        fetches = [url for url in fetches if url not in both]
        fetches.append("'/api/drawing' or `/api/drawing/${entry.id}`, never both")
    assert fetches, route
    # And a write that is not a fetch at all. The detail page's Save goes over
    # the co-editing socket when a room is live, and the room commits on its own
    # after twenty seconds of quiet — which is the write that needs this rule
    # most, because nobody pressed anything and the news is otherwise
    # indistinguishable from a stranger moving the plan.
    over_socket = re.findall(r"send\(\{t: 'save'", scripts)
    writes = len(fetches) + len(over_socket)

    assert scripts.count("dispatchEvent(new Event('openproj:writing'));") == writes, (
        f"{route}: {fetches}"
    )
    assert scripts.count("dispatchEvent(new CustomEvent('openproj:wrote'") == writes, (
        f"{route}: {fetches}"
    )
    # In a `finally`, or one refusal holds every later event back forever and the
    # banner never appears again. A socket write has no request to end, so what
    # closes the pair there is `onclose` settling whatever was in the air —
    # however the socket goes, and Cloud Run takes every one of them at five
    # minutes.
    assert scripts.count("} finally {") >= len(fetches), route
    if over_socket:
        assert "socket.onclose" in scripts and "settle(null)" in scripts, route


def test_the_detail_page_says_which_record_it_is_looking_at(client: TestClient):
    """The shell falls back to the last segment of the URL. That is the id on
    /detail/<id> and the word "detail" on the index view and on the static export,
    which holds every record in one file — so a write to any of them read as a
    write to nothing and the banner said "The plan changed" about the very page
    in front of you."""
    one = client.get(f"/detail/{TASK}").text
    assert f'const RECORDS_HERE = ["{TASK}"];' in one
    assert "live({ids: recordsShown, judge: recordNews, refresh: recordRefresh});" in one

    every = client.get("/detail").text
    showing = json.loads(re.search(r"const RECORDS_HERE = (\[.*?\]);", every).group(1))
    assert set(showing) == {PROJECT, PITCH, TASK, OTHER, DONE}


def test_the_graph_still_carries_its_libraries_inline(client: TestClient):
    """Serving the pages must not turn them back into pages that fetch from a CDN.

    The libraries are vendored under `static/` precisely so the tool works on a
    train and cannot be broken by somebody else's outage; a `<script src=...>`
    reintroduced here would be invisible until the day it mattered.
    """
    body = client.get("/graph").text

    assert "cytoscape" in body
    assert not re.search(r"<script[^>]+src\s*=", body)


def test_healthz_reports_the_commit_being_served(client: TestClient, repo_path: Path):
    """`head` is what a deploy check and a stale-tab check both read. It has to be
    the commit on disk, not a value the process cached at startup — somebody will
    push to this repository from a terminal in week one."""
    from openproj import __version__

    response = client.get("/healthz")

    assert response.status_code == 200
    # Whole-dict equality, deliberately: it is what caught `version` being added
    # without this test being told, and a field appearing in a payload a deploy
    # check parses is exactly the change somebody should have to notice.
    assert response.json() == {
        "ok": True,
        "head": git_head(repo_path),
        "version": __version__,
        # Zero because there is no remote here at all, which is the honest answer
        # rather than a special case: nothing is waiting to be pushed. `detail` is
        # present and null rather than absent — a key that appears only when
        # something is wrong is a key a script's JSON path breaks on. The same
        # argument seats `oldest_unpushed_age` and `parked` here: they are the
        # pile in numbers, the shell's banner reads them every minute, and on
        # the quiet day they are null and zero rather than missing.
        "unpushed": 0,
        "oldest_unpushed_age": None,
        "parked": 0,
        "detail": None,
    }

    save(client, TASK, {"priority": "high"})
    assert head(client) == git_head(repo_path)


def test_the_health_check_is_reachable_at_a_path_that_is_ours(client: TestClient):
    """`/healthz` is not ours on Cloud Run. Google's frontend answers it with its
    own 404 page and the request never reaches the container — observed on the
    deployed service, where `/healthz` returned Google-branded HTML with no
    access-log line while an unrouted path on the same host returned this app's
    JSON 404. The one URL meant to prove the service is alive was the one that
    could not reach it.

    So the deployment checks `/api/health`, in a namespace this app owns and
    nothing in front of it claims. `/healthz` stays for a run behind anything
    else, and both must keep answering the same thing.
    """
    ours = client.get("/api/health")

    assert ours.status_code == 200
    assert ours.json() == client.get("/healthz").json()


# --------------------------------------------------------------------------- #
# Health, and the one condition it could not report
#
# `ok` was the literal `True` and could not be false. On a plan this container's
# clone had forked from, the concurrency audit measured 26 of 26 write requests
# refused across all seven routes — including a PATCH to a file neither side of
# the fork had touched, and a POST creating a record nobody could have edited —
# for the life of the container, while `GET /` answered 200 five times out of
# five and `/api/health` said `ok` six times out of six. The RUNBOOK's verify
# step and any uptime check went straight through a service that could not write
# a single character.
#
# A fork needs a real remote to exist at all, so these carry one: `file://` a
# second bare repository, which is a real git transport, for the same reason
# `tests/test_remote.py` uses one. A suite that needs a network is a suite that
# does not run.
# --------------------------------------------------------------------------- #


@pytest.fixture
def with_a_remote(tmp_path: Path):
    """(client, origin, plan) — a server whose plan has a durable copy elsewhere,
    and which is *healthy* when it is handed over.

    The `forked` fixture in section 13 hands over a plan that has already forked,
    which is what the write routes need. These need the flag to be watched as it
    moves: false when it should be false, and true again afterwards without a
    restart. A fixture that starts wedged cannot show either.

    Cloned rather than seeded twice, because two repositories that merely hold the
    same files have unrelated histories and every push between them is already a
    divergence. The clone's own `origin` is deleted for `test_remote`'s reason —
    the Store is TOLD where the remote is, and one quietly working off
    `.git/config` would pass while ignoring the argument it was given. It also
    leaves the store with no `refs/remotes/origin/main` until something pushes,
    which is the floor `unpushed` counts from when there is nothing else.

    `raise_server_exceptions=False` because what a *write* answers on a forked
    plan is section 13's subject — these must neither fail nor pass on it.
    """
    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")
    plan = tmp_path / "plan.git"
    clone = pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    clone.remotes.delete("origin")
    app = create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}")
    with TestClient(app, raise_server_exceptions=False) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        yield client, origin, plan


def eventually(check, seconds: float = 15.0, message: str = "the condition never held"):
    """Poll until `check` answers true, or fail saying what never happened.

    The pusher is a real thread under the app now, so "the backlog lands" and
    "the fork is discovered" are events with no request to wait on. Polled
    rather than hooked, because the tests must see them the way an operator
    does — through the routes — and a hook into the pusher would only prove
    the hook."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError(message)


def pushed_out(client: TestClient, seconds: float = 15.0) -> None:
    """Wait for the pusher to land the backlog, watched through health alone."""
    eventually(
        lambda: client.get("/api/health").json()["unpushed"] == 0,
        seconds,
        "the pusher never landed the backlog",
    )


def force_fork(client: TestClient, origin: Path, plan: Path) -> tuple[str, str]:
    """Rewrite the remote's history past a commit this server confirmed it held.

    Both-sides-moved stopped being a wedge when the pusher learned to replay
    through it, so the condition that stops everything is the force-push guard's:
    the remote no longer contains `refs/openproj/pushed`. Built the way it
    happens — a landed save, a hard reset plus force-push at the terminal — and
    discovered the way it can only be discovered: by the pusher's next try,
    poked here with a save, because nothing polls and the health route does not
    fetch. Returns (confirmed, rewritten).
    """
    saved = save(client, TASK, {"priority": "low"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["pushed"] is False
    pushed_out(client)  # the pusher confirmed the remote holds it
    confirmed = git_head(plan)
    remote = pygit2.Repository(str(origin))
    assert str(remote.references["refs/heads/main"].target) == confirmed
    rewritten = commit_directly(
        origin,
        {**SEED, "notes.md": "history rewritten\n"},
        "history rewritten",
        parents=[str(remote[confirmed].parents[0].id)],
        ref=None,
    )
    remote.references["refs/heads/main"].set_target(rewritten)
    # The write path is no longer the discoverer — this answers 200 and merely
    # pokes the pusher, whose rejected push then fetches and meets the guard.
    poked = save(client, TASK, {"priority": "high"})
    assert poked.status_code == 200, poked.text
    eventually(
        lambda: client.get("/api/health").status_code == 503,
        message="the pusher never discovered the fork",
    )
    return confirmed, rewritten


def test_health_says_no_when_this_disk_and_the_plan_have_forked(with_a_remote):
    """The defect in one assertion: `ok` was a literal and could not be false.

    503 rather than a 200 carrying a false flag, because a flag only a
    JSON-parsing reader can see is the second key nobody reads.
    `gcloud_deploy.sh` verifies a deploy with `curl -fsS "$URL/api/health"`,
    which exits 0 on any 200 whatever the body says, and an uptime check is a
    status code unless somebody configures it not to be.

    What counts as a fork moved with the deferred push: both-sides-moved is the
    pusher's ordinary recovery now, and the condition worth a red check is the
    force-push guard's — the remote no longer contains a commit this process
    positively confirmed it held.
    """
    client, origin, plan = with_a_remote

    assert client.get("/api/health").json()["ok"] is True

    confirmed, rewritten = force_fork(client, origin, plan)

    answer = client.get("/api/health")

    assert answer.status_code == 503, "a check that reads status codes still passed"
    assert answer.json()["ok"] is False
    # Both doors say the same thing, including the code. `oldest_unpushed_age`
    # is a clock read per request, so two asks a moment apart differ in its
    # decimals — same field, same meaning, a different instant — and it is
    # compared as the clock it is rather than byte for byte.
    assert client.get("/healthz").status_code == 503
    ours, theirs = client.get("/healthz").json(), answer.json()
    assert ours.pop("oldest_unpushed_age") == pytest.approx(
        theirs.pop("oldest_unpushed_age"), abs=2.0
    )
    assert ours == theirs

    # And it is the force-push guard's own sentence, carrying both shas: the
    # operator reading a monitor is told which commit the remote lost and where
    # the remote stands, and a runbook can be written from that alone.
    detail = answer.json()["detail"]
    assert "no longer contains" in detail
    assert confirmed[:7] in detail and rewritten[:7] in detail
    assert "restart" in detail, "the first instinct is the wrong one and goes unwarned"

    # Nothing else says no, which is the whole reason this had to. Every page is
    # drawn from the local ref and answers perfectly while nothing can land.
    for route in ("/", "/table", f"/detail/{TASK}", "/api/index.json"):
        assert client.get(route).status_code == 200


def test_health_counts_the_commits_that_are_only_on_this_disk(with_a_remote):
    """`pushed: false` tells one caller about one write. This is the same fact for
    the whole store, and it is the number that says what a replaced container
    costs: Cloud Run's filesystem is in memory and `--min-instances 0` tears the
    instance down after a few quiet minutes.

    Counted against the last commit the remote is known to hold —
    `refs/remotes/origin/main`, which libgit2 moves on a successful push as well
    as on a fetch — so it is a depth against what actually landed rather than a
    tally this process keeps of its own attempts.
    """
    client, origin, plan = with_a_remote

    assert client.get("/api/health").json()["unpushed"] == 0
    assert save(client, TASK, {"priority": "high"}).json()["pushed"] is False
    pushed_out(client)  # the pusher lands it; only then is it off the count

    with unplugged(origin):
        # Counted while the commits can still be lost, which means counted while
        # the remote is away — with it back, the pusher lands them in seconds,
        # and a test that read the count afterwards would race the healing it
        # is trying to observe.
        assert save(client, TASK, {"priority": "low"}).json()["pushed"] is False
        assert client.get("/api/health").json()["unpushed"] == 1
        assert save(client, TASK, {"priority": "medium"}).json()["pushed"] is False
        assert client.get("/api/health").json()["unpushed"] == 2

        # Still `ok`, and that is the decision rather than an oversight. Every
        # save is briefly unpushed now, and an unpushed pile is usually GitHub
        # having been away for a moment. A flag that goes red for a condition
        # that heals itself is a flag people learn to ignore, which is how the
        # one that does not heal gets missed.
        assert client.get("/api/health").json()["ok"] is True

    # And it heals with nobody doing anything at all — no save required, which
    # is more than the old design could say: the pusher retries on its own
    # clock, and the count is zero again once the remote holds the pile.
    pushed_out(client)
    assert client.get("/api/health").json()["ok"] is True


def test_health_clears_itself_when_the_fork_does_and_needs_no_restart(with_a_remote):
    """What was decided about clearing, from both sides.

    A flag set at the raise and cleared at "a successful write" is a memory of
    events, and it has to decide what counts as one — `PUT /api/icon` answers 200
    for an icon that is already set, without ever reaching the store. A flag
    never cleared is worse: the way people clear it is by restarting the
    container, and on an in-memory filesystem a restart clears this by discarding
    the very commits `unpushed` is counting.

    So `ok` is neither set nor cleared. It is a reading of two local refs taken
    per request — the same two the pusher's force-push guard reads. It
    therefore stays red for exactly as long as the fork is there, and goes
    green on its own the moment the pusher's next try learns the fork is gone.
    """
    client, origin, plan = with_a_remote
    confirmed, rewritten = force_fork(client, origin, plan)
    assert client.get("/api/health").json()["ok"] is False

    # Not cleared by a save — refused now, since the gate reads the same two
    # refs the guard does — by reading every page, or by asking again. The
    # refusal still pokes the pusher, whose re-check meets the same rewritten
    # remote; parked it stays.
    assert save(client, TASK, {"priority": "low"}).status_code == 503
    client.get("/")
    client.get("/table")
    assert client.get("/api/health").json()["ok"] is False
    assert client.get("/api/health").status_code == 503

    # Somebody with a terminal puts the plan repository back onto the history
    # it rewrote away — restoring the commit the guard is missing. Nothing on
    # this side is reset, restarted or re-cloned.
    remote = pygit2.Repository(str(origin))
    remote.references["refs/heads/main"].set_target(confirmed)
    assert client.get("/api/health").json()["ok"] is False, (
        "a tracking ref moves when something fetches, and this route does not"
    )

    # The next poke is the discovery, and a REFUSED save delivers it — the
    # gate answers off the stale tracking ref, but its poke sends the pusher
    # to fetch, which finds the remote whole and lands the stranded backlog.
    # Without that poke a refusal would outlive the fork it reports.
    assert save(client, TASK, {"priority": "high"}).status_code == 503
    eventually(
        lambda: client.get("/api/health").status_code == 200,
        message="health never cleared after the fork did",
    )

    # And the gate opened with it: the same save goes through, no restart.
    landed = save(client, TASK, {"priority": "high"})
    assert landed.status_code == 200 and landed.json()["pushed"] is False
    pushed_out(client)
    answer = client.get("/api/health")
    assert answer.json()["ok"] is True
    assert answer.json()["detail"] is None
    assert answer.json()["unpushed"] == 0


def test_the_health_route_never_reaches_the_network(with_a_remote, monkeypatch):
    """The audit was explicit, and the reason is good: report the local condition,
    not a network probe.

    A health route that fetches is slow, fails when GitHub is slow rather than
    when this service is wedged, and answers a different question every time it
    is asked. Asserted by making a fetch impossible rather than by timing one — a
    threshold measured against a `file://` remote says nothing about GitHub.
    """
    from openproj.store import Store

    client, origin, plan = with_a_remote

    def never(*_args, **_kwargs):
        raise AssertionError("the health route fetched")

    monkeypatch.setattr(Store, "fetch", never)
    assert client.get("/api/health").status_code == 200
    monkeypatch.undo()

    force_fork(client, origin, plan)

    # And on the branch where the temptation is greatest: the answer is already
    # on disk, because the pusher's rejected pass had just fetched. The pusher
    # itself is quiet here — it fetches on a poke and nothing below writes —
    # so the patch can only be tripped by the route under test.
    monkeypatch.setattr(Store, "fetch", never)
    for path in ("/api/health", "/healthz"):
        answer = client.get(path)
        assert answer.status_code == 503
        assert answer.json()["ok"] is False


def test_the_cascade_route_says_what_a_delete_would_take_with_it(client: TestClient):
    """The panel that authorises a delete is drawn from this, and it is the only
    place the two halves of that question are answered together.

    **Not computed in the browser, and the reason is a population difference.**
    `cascade_of` walks `index.records`; a page has `DATA.rows`, which is
    `index.plan`. So a browser-side cascade misses anything unplanned that
    depends on the doomed record — and the DELETE route compare-and-swaps the
    list it is sent against the one it derives itself, so every such delete would
    answer 409 on a panel that looked complete.

    `also` is that list, and it is what DELETE checks. `said` carries the titles
    inside the sentences, so a title with a comma in it cannot read as two
    records.
    """
    answer = client.get(f"/api/cascade/{PITCH}")
    assert answer.status_code == 200, answer.text
    facts = answer.json()

    assert facts["id"] == PITCH
    assert facts["title"]
    # The pitch holds the three tasks, so all three go with it and `also` is what
    # the delete will be compared against.
    assert set(facts["deletes"]) == {TASK, OTHER, DONE}
    assert set(facts["also"]) == set(facts["deletes"]) | set(facts["frees"])
    assert facts["said"], "a cascade with records in it said nothing about them"
    drawn = " ".join(part["lead"] + " " + " ".join(part["names"]) for part in facts["said"])
    assert "deletes" in {part["kind"] for part in facts["said"]}
    assert all(name in drawn for name in facts["said"][0]["names"])


def test_the_cascade_route_answers_for_a_record_that_takes_nothing_with_it(client: TestClient):
    """A leaf still gets an answer, and it is an empty one rather than a 404.

    The panel asks before it can offer the destructive control at all, so "this
    record takes nothing with it" has to be something the route can say."""
    facts = client.get(f"/api/cascade/{DONE}").json()

    assert facts["deletes"] == [] and facts["also"] == []
    assert facts["said"] == []


def test_the_cascade_route_refuses_an_id_it_has_no_record_for(client: TestClient):
    """404 and not an empty cascade: an empty answer for a record that does not
    exist is a panel offering to delete nothing, which reads as a panel that has
    finished asking."""
    answer = client.get("/api/cascade/task-ffffff")

    assert answer.status_code == 404, answer.text


def test_a_reader_may_ask_what_a_delete_would_take_but_not_make_one(
    secure_client: TestClient,
):
    """The route is a READ and is gated like one — which is to say not at all,
    because every other read here is public and this one reveals strictly less
    than `/api/index.json` already does.

    The pairing is the point: the same signed-out client that may ask is refused
    the delete itself. A gate on the question rather than on the act would be
    security by keeping a consequence secret.
    """
    asked = secure_client.get(f"/api/cascade/{PITCH}")
    assert asked.status_code == 200, asked.text

    refused = secure_client.request(
        "DELETE", f"/api/record/{PITCH}", json={"base_commit": "deadbee", "also": []}
    )
    assert refused.status_code == 401, refused.text


def test_the_index_json_carries_the_plan_the_spans_and_the_problems(client: TestClient):
    """The whole snapshot, so a client can render a view without a second request.

    Spans and problems are both derived and neither is stored, so this is also the
    assertion that the server is running the scheduler and the validator rather
    than echoing the files back.
    """
    payload = index_of(client)

    assert set(payload["plan"]) == {PROJECT, PITCH, TASK, OTHER, DONE}
    assert payload["plan"][TASK]["title"] == "Reproduce the 2-GPU seam artefact"
    assert payload["plan"][TASK]["status"] == "in_progress"

    span = payload["spans"][TASK]
    assert span["start"] <= span["end"]

    problems = payload["problems"]
    assert {"severity": "blocker", "record_id": DONE, "field": "prs"} in [
        {k: p[k] for k in ("severity", "record_id", "field")} for p in problems
    ]


def test_the_index_json_keeps_the_fields_only_a_pitch_or_a_task_has(client: TestClient):
    """A size that is `null` on every row is the whole timeline, silently gone.

    `Index.plan` is annotated `dict[str, Record]`, and pydantic serialises by
    the declared type, so a plain `model_dump` drops `person_weeks` and
    `person_weeks` — it warns rather than raises, which is the worst of both. The
    payload has to carry the subclasses as they actually are.
    """
    plan = index_of(client)["plan"]

    assert plan[TASK]["person_weeks"] == 1.5
    assert plan[PITCH]["person_weeks"] == 3


def test_a_rule_newer_than_the_record_reaches_the_client_as_a_warning(client: TestClient):
    """Grandfathering has to survive the trip through JSON, or the web view
    re-invents the rule that made adding a required field invalidate the whole
    repository at once. The pitch predates the somebody-assigned rule, so it
    warns."""
    problems = index_of(client)["problems"]
    assigned = [p for p in problems if p["record_id"] == PITCH and p["field"] == "developers"]

    assert [p["severity"] for p in assigned] == ["warning"]


# --------------------------------------------------------------------------- #
# 2. The write path
# --------------------------------------------------------------------------- #


def test_a_warmed_server_builds_one_index_for_the_first_burst_not_one_each(
    repo_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """`index_now` takes no lock, deliberately — the comment above it argues that
    a single atomic read has no window to be preempted in, and that is right. What
    it does not give is single-flight: N readers arriving on a COLD key each miss
    the memo and each build their own index.

    Measured on a fresh server against a 561-record plan: twenty first requests
    all completed within 5 ms of each other at 10.35 SECONDS — twenty parses
    serialised by the GIL. The affected minute delivered 355 pages against 431
    warm, so 16% of a minute's throughput went on the first ten seconds. On Cloud
    Run `--min-instances 0` re-arms it after every idle period, so it is what the
    first person back from lunch gets, not a first-boot curiosity.

    Warming before uvicorn binds means the herd never forms. Asked by counting
    builds rather than by timing, so it cannot go flaky on a busy machine.
    """
    import openproj.web as web

    builds = []
    real = web.build_index
    monkeypatch.setattr(web, "build_index", lambda *a, **k: builds.append(1) or real(*a, **k))

    app = web.create_app(repo_path, auth="dev", secret=SECRET)
    app.state.warm_index()
    assert len(builds) == 1, "warming did not build the index"

    with TestClient(app) as client:
        for _ in range(5):
            assert client.get("/").status_code == 200

    assert len(builds) == 1, (
        f"the first requests rebuilt the index {len(builds) - 1} more times; "
        "warming is not reaching the memo `index_now` reads"
    )


def test_the_server_warms_the_index_before_it_binds():
    """The test above proves the hook works and would pass with nothing calling
    it, which is the failure this repository has been bitten by before: a
    mechanism that works and is not wired up.

    Read out of the source rather than by starting a server, because the claim is
    about ORDER — before uvicorn binds, so it can never ride a request — and the
    only way to observe that from outside is to race it.
    """
    source = (Path(__file__).resolve().parents[1] / "src" / "openproj" / "cli.py").read_text(
        encoding="utf-8"
    )

    assert source.count("warm_index()") == 2, (
        "both entry points warm the index: `serve`, and `demo`, which is the one "
        "everybody tries first"
    )
    # Before the server is constructed, not after it is running.
    assert source.index("warm_index()") < source.index("_exit_aware_server")


def test_a_reader_is_offered_no_door_they_cannot_walk_through(repo_path: Path):
    """jcanton, 2026-08-24: signed out, the Create button was still on the page,
    and pressing it "opens a crippled editor page" — every control on the create
    form is behind `may_write`, so the door led to a heading, a kind picker and
    nothing to type into.

    This is the same defect the socket had and was fixed for (#19): a reader was
    offered a `wss://` connection the server then correctly refused, five times
    per page load. The rule that came out of it is the one applied here — do not
    draw a control whose only answer for this person is a refusal.

    Asked of the SERVED page rather than of the renderer, because the bug was in
    which question the route asked: `editable` means "there is a server behind
    this page" and was standing in for "this person may write". The static export
    needs the first and has no use for the second, which is why both names stay.
    """
    from openproj.web import create_app

    signed_out = TestClient(
        create_app(
            repo_path,
            auth="github",
            org=ORG,
            secret=SECRET,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
        )
    )
    for route in ("/", "/issues", "/notes", "/table"):
        page = signed_out.get(route)
        assert page.status_code == 200, f"{route} is a public read"
        assert not re.search(r'<a class="button[^"]*" href="[^"]*new[^"]*"', page.text), (
            f"{route} offers a signed-out reader a create button"
        )
    # The table's door has not been a button since 2026-08-25 — it is the `+`
    # row at the foot, built by the page's own script — so the loop above is
    # true of it for the wrong reason and this is the assertion that means
    # something there. Its twin is in `test_a_writer_is_offered_the_door`.
    assert "function adderHtml" not in signed_out.get("/table").text, (
        "/table offers a signed-out reader the row that creates a record"
    )

    # And the form itself refuses, so a typed URL or an old bookmark does not
    # reach the hollow page either.
    refused = signed_out.get("/new?kind=task")
    assert refused.status_code == 403
    assert "sign in" in refused.text.lower()


def test_a_writer_is_offered_the_door(client: TestClient):
    """The other half, so the gate cannot be satisfied by drawing nothing.

    Four routes and two doors. The three list pages link to `/new`; the table's
    is the `+` row at the foot of the rows, which is built by `adderHtml` in its
    own script and is why the button that used to sit above the table went —
    jcanton, 2026-08-25: "we already have the + new row at the bottom".
    """
    for route in ("/", "/issues", "/notes"):
        page = client.get(route)
        assert re.search(r'<a class="button[^"]*" href="[^"]*new[^"]*"', page.text), (
            f"{route} does not offer a writer a create button"
        )
    assert "function adderHtml" in client.get("/table").text, (
        "/table does not offer a writer the row that creates a record"
    )
    assert client.get("/new?kind=task").status_code == 200


def test_health_answers_on_a_plan_that_has_no_commits_yet(tmp_path: Path):
    """`pygit2.init_repository` leaves `refs/heads/main` absent until the first
    commit, so `references[_BRANCH]` raises `KeyError` on a brand-new plan — and
    `condition()` reads it on every `/api/health`.

    That is the plan a first-time reader points the tool at: `openproj serve`
    against a repository they just made. The health route answered **500** on it,
    which is the one route that must never be the thing that is broken.

    Healthy and honest is the answer: nothing is committed, so nothing is
    unpushed and nothing can have diverged. `head` is empty rather than invented.

    The sibling of this was fixed in `Store.__init__` when `_opened_at` hit the
    same ref; `condition` has its own lookup and was missed, which is what a
    second reader of the same line is for.
    """
    import pygit2

    from openproj.web import create_app

    repo = tmp_path / "brand-new.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")

    with TestClient(create_app(repo, auth="dev")) as client:
        answer = client.get("/api/health")

    assert answer.status_code == 200, answer.text
    assert answer.json()["ok"] is True
    assert answer.json()["head"] == ""
    assert answer.json()["unpushed"] == 0


def test_every_write_answer_says_whether_the_commit_reached_the_remote(
    client: TestClient, repo_path: Path
):
    """`WriteResult.pushed` was set honestly and read by one caller in the whole
    application — the co-editing socket's `saved` frame. Every HTTP write route
    dropped it, so a save was answered `200` with a commit sha and no way to say
    the sha exists only here.

    That matters because Cloud Run's filesystem is in memory and
    `--min-instances 0` tears the instance down after a few quiet minutes. The
    concurrency audit made the remote unwritable for eight seconds and got ten
    saves answered `200` with a commit sha, all ten on the instance and on no
    origin — the commits somebody finds missing on Monday, having watched the
    page say "saved" ten times.

    This does not stop the loss; it gives the API a field to describe it in. With
    no remote configured there is nothing to push to and `pushed` is False, which
    is the honest answer rather than a special case.
    """
    base = head(client)
    response = save(client, TASK, {"priority": "high"}, base=base)

    assert response.status_code == 200
    assert "pushed" in response.json(), (
        "a write answer that cannot say whether the commit left the instance"
    )
    assert response.json()["pushed"] is False  # no remote here, so nothing was pushed

    # And on the answer that writes nothing, so a caller reading one shape gets
    # one shape — the key exists whether or not it succeeded. A genuine
    # collision, not a bad base: an unknown base is refused before the write
    # path and answers a `detail`, which is a different shape on purpose.
    settled = head(client)
    save(client, TASK, {"priority": "low"}, base=settled)
    refused = save(client, TASK, {"priority": "very_high"}, base=settled)

    assert refused.status_code == 409
    assert refused.json()["outcome"] == "conflict"
    assert "pushed" in refused.json()


def test_a_save_against_the_current_head_is_committed(client: TestClient, repo_path: Path):
    base = head(client)
    response = save(client, TASK, {"priority": "high"}, base=base)

    assert response.status_code == 200
    assert response.json()["outcome"] == "committed"
    assert response.json()["conflict"] is None

    commit = response.json()["commit"]
    assert git_head(repo_path) == commit
    assert str(commit_at(repo_path, commit).parents[0].id) == base
    assert index_of(client)["plan"][TASK]["priority"] == "high"


def test_the_commit_author_is_the_signed_in_user(client: TestClient, repo_path: Path):
    """`git log --format='%an'` is the audit trail, and the author/committer split
    is what keeps a future push credential a bot no human's departure invalidates.
    The message names the record so the log reads as a plan, not as a diff."""
    commit = save(client, TASK, {"priority": "high"}).json()["commit"]

    written = commit_at(repo_path, commit)
    assert written.author.name == "ann"
    assert written.committer.name == "openproj-bot"
    assert written.message.startswith(f"{TASK}: ")


FORGED = "notes\n\nCo-authored-by: Mallory <mallory@users.noreply.github.com>"


def trailers_of(repo_path: Path, commit: str) -> dict[str, str]:
    """The trailers git reads out of this commit's message.

    libgit2's own parser, asked rather than imitated. A regex written here would
    only prove this file agrees with itself about what a trailer is, and the
    whole finding is that git, `git shortlog --group=trailer:co-authored-by` and
    GitHub all read one where nothing in this repository intended to write one.
    """
    return dict(commit_at(repo_path, commit).message_trailers)


def test_a_field_name_cannot_write_its_own_commit_trailer(client: TestClient, repo_path: Path):
    """Every write path built its message as `', '.join(fields)`.

    Those are keys off the wire, verbatim, and a field named with two newlines
    and a `Co-authored-by:` line therefore committed exactly that trailer — which
    is not decoration: `git shortlog --group=trailer:co-authored-by` counts the
    name, and GitHub puts their avatar on the commit. Measured on this route and
    on the cycle route beside it, both of which shipped it; the issue and note
    routes happened to be closed already, by gates that refused a field name no
    model declares. The issue and note routes went through this same gate when
    they were folded into /api/record.

    That matters more here than it would anywhere else, because live co-editing
    is what makes `Co-authored-by:` the record of who wrote a shaping document. A
    forgeable trail is worse than none — nobody audits a trail they know is
    forgeable, and everybody trusts one they think is not.

    All four write paths, because the expression was the same expression in all
    four and a fix in one is a fix that drifts.

    **Both doors answer 422 now, where they used to answer 200 with the field
    dropped from the message.** The record PATCH and the cycle PUT are the two
    routes `_named` measured as open, and they are open no longer: an undeclared
    key is refused before anything is patched, so this name never reaches a
    commit message because it never reaches a commit. The counting inside
    `_named` is asserted below rather than through a route, because there is no
    longer a route that can reach it — and it is kept for the reason the second
    half of this test says.
    """
    before = git_head(repo_path)
    record = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": before, "fields": {FORGED: "hi"}, "body": None},
    )
    assert record.status_code == 422, record.text

    cycle = client.put(
        "/api/cycle/41",
        json={
            "base_commit": before,
            "fields": {FORGED: "hi", "starts_on": "2026-09-01", "reviews_on": "2026-10-01"},
        },
    )
    assert cycle.status_code == 422, cycle.text
    assert git_head(repo_path) == before, "a refusal writes nothing"


def test_a_commit_message_still_names_the_fields_a_save_moved(client: TestClient, repo_path: Path):
    """The allowlist has to leave the log readable, or it has bought safety with
    the thing the log is for. A name the schema declares is said; anything else
    is counted, because a save that wrote something this cannot name is still a
    save that wrote something.

    The counting half is asked of `_named` directly, and that is not the test
    reaching under the route for convenience: the door in front of it refuses an
    undeclared key outright, so there is no request that can put one here any
    more. It is the inner of two guards on one invariant — this function signs a
    line in a commit, the door is a different function, and a route added later
    that forgets the door must still not be able to quote a key off the wire.
    """
    from openproj.web import RECORD_FIELDS, _named

    moved = save(client, TASK, {"priority": "high", "owner": "bo"}).json()["commit"]
    assert commit_at(repo_path, moved).message == f"{TASK}: owner, priority"

    assert _named({"status": "in_progress", FORGED: "x"}, RECORD_FIELDS) == "status, 1 more"
    assert _named({FORGED: "x"}, RECORD_FIELDS) == "1 unnamed field"


def test_the_author_can_never_be_supplied_by_the_client(client: TestClient, repo_path: Path):
    """The audit trail is worth exactly as much as this. A header, a query
    parameter or a body field claiming to be somebody else has to change nothing
    at all — the session is the only source of the name."""
    response = client.patch(
        f"/api/record/{TASK}?author=mallory",
        json={"base_commit": head(client), "fields": {"priority": "high"}, "body": None},
        headers={"X-Author": "mallory"},
    )

    assert response.status_code == 200
    assert commit_at(repo_path, response.json()["commit"]).author.name == "ann"


def test_a_saved_body_replaces_the_body_and_nothing_else(client: TestClient, repo_path: Path):
    response = save(client, TASK, {}, body="Reproduced on firebrick with two ranks.\n")

    assert response.json()["outcome"] == "committed"
    stored = file_at(repo_path, response.json()["commit"], PATH)
    assert stored.endswith("Reproduced on firebrick with two ranks.\n")
    assert "priority: medium" in stored  # the frontmatter is untouched by a body edit


def test_a_stale_base_whose_file_nobody_touched_is_retried_silently(
    client: TestClient, repo_path: Path
):
    """Two people editing two different records is ~95% of collisions, and it is
    the case that has to be invisible. A person who held a tab open while somebody
    else saved a different task must not be shown anything at all."""
    stale = head(client)
    theirs = save(client, OTHER, {"priority": "high"}).json()["commit"]

    response = save(client, TASK, {"priority": "high"}, base=stale)

    assert response.status_code == 200
    assert response.json()["outcome"] == "retried"
    assert response.json()["conflict"] is None
    assert str(commit_at(repo_path, response.json()["commit"]).parents[0].id) == theirs
    assert index_of(client)["plan"][OTHER]["priority"] == "high"  # not clobbered
    assert index_of(client)["plan"][TASK]["priority"] == "high"


@pytest.mark.parametrize("base", ["0" * 40, "not-a-sha", ""])
def test_a_base_this_repository_never_had_is_refused_rather_than_raised(
    client: TestClient, repo_path: Path, base: str
):
    """Every read here is at an explicit commit, and each one assumed it exists.

    A sha the repository has never seen reached `_tree` as `None.tree` and a
    string that is not hex reached it as a ValueError — a 500, in `text/plain`,
    which is the one answer the page cannot even read back to say what happened.

    It stopped being hypothetical when a restored draft started carrying the
    commit it was drafted against: that base is older than HEAD on purpose, so a
    draft left in a browser across a re-clone of the plan arrives here naming a
    commit nothing has. The draft is still in the browser, and the refusal says
    what to do with it.
    """
    was = git_head(repo_path)

    response = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base, "fields": {"priority": "high"}, "body": None},
    )

    assert response.status_code == 422, response.text
    assert "copy anything unsaved" in response.json()["detail"]
    assert git_head(repo_path) == was


def test_two_people_changing_different_fields_of_one_record_are_merged(client: TestClient):
    """Field-level, not file-level: they set the status while I set the priority is
    not a disagreement, and refusing it teaches people to keep their editors shut."""
    stale = head(client)
    save(client, TASK, {"owner": "bo"})

    response = save(client, TASK, {"priority": "high"}, base=stale)

    assert response.status_code == 200
    assert response.json()["outcome"] == "merged"
    record = index_of(client)["plan"][TASK]
    assert (record["owner"], record["priority"]) == ("bo", "high")


def test_a_genuine_collision_is_a_409_that_writes_nothing(client: TestClient, repo_path: Path):
    """The real disagreement, and the only one the person is allowed to be
    interrupted by. Nothing is committed, HEAD does not move, and the refusal
    carries a rendered conflict naming both values so the client can offer keep
    mine / keep theirs without going back to the server to find out what theirs is.

    The 409 body is still a WriteResult. A client that has to parse one shape on
    success and another on refusal grows a branch, and the branch is where the
    conflict gets dropped on the floor.
    """
    stale = head(client)
    theirs = save(client, TASK, {"owner": "bo"}).json()["commit"]

    response = save(client, TASK, {"owner": "cy"}, base=stale)

    assert response.status_code == 409
    assert response.json()["outcome"] == "conflict"
    assert response.json()["commit"] is None

    conflict = response.json()["conflict"]
    assert "bo" in conflict and "cy" in conflict
    assert git_head(repo_path) == theirs
    assert index_of(client)["plan"][TASK]["owner"] == "bo"


def test_no_conflict_marker_ever_reaches_the_browser(client: TestClient):
    """A `<<<<<<<` in the response is a `<<<<<<<` in a textarea, and then somebody
    presses Save and the markers are in the corpus for good."""
    stale = head(client)
    save(client, TASK, {"owner": "bo"}, body="Their line.\n")

    response = save(client, TASK, {"owner": "cy"}, base=stale, body="My line.\n")

    assert response.status_code == 409
    assert not [m for m in ("<<<<<<<", "=======", ">>>>>>>") if m in response.text]


@pytest.mark.parametrize("field, value", [("parent", PROJECT), ("owner", "bo")])
def test_a_save_onto_a_record_deleted_in_git_never_writes_it_back(
    client: TestClient, repo_path: Path, field: str, value: str
):
    """A deletion is not an empty file, and the merge could not tell them apart.

    `store.write` hands `_merge` whatever is stored `or ""`, so a record somebody
    removed in git arrives as a frontmatter with no keys and a body with no
    lines. Every key the save did not touch then reads as "only they moved it"
    and is dropped; the one key it did touch reads as "only we moved it" and is
    kept. What got committed was a *resurrection* of the record holding nothing
    but the field being edited — `---\\nparent: proj-a10000\\n---\\n` over a task
    with a title, an owner, an appetite and a body — answered 200, and announced
    the move.

    Two fields, because this is the write path's and not the drag's: `parent` is
    simply the field that made it routine, since a row somebody drags is exactly
    a row that is not inside anything yet, and the value has to be absent before
    the edit for the merge to keep it. `owner` on an unowned task is the same
    file, one field along.

    Parsing the result would not have caught either. Every field is optional at
    the type level on purpose, so that file loads perfectly well: it is a record
    with no title and no kind, which the validator reports beside the row it
    ruined, one commit too late.
    """
    # A person with a terminal, taking the task out of the pitch and leaving it
    # unowned — the state a row is in when somebody reaches for its grip.
    loose = HAND_FORMATTED.replace("parent: pitch-b20000\n", "").replace(
        "owner: ann                 # ann has the upstream contacts\n", ""
    )
    commit_directly(repo_path, {**SEED, PATH: loose}, "take the task out of the pitch")
    base = head(client)
    # And the same person deleting it while the page is still open.
    commit_directly(repo_path, {k: v for k, v in SEED.items() if k != PATH}, "drop the task")
    deleted = git_head(repo_path)

    response = save(client, TASK, {field: value}, base=base)

    assert response.status_code == 409, response.text
    assert response.json()["commit"] is None
    assert "deleted" in response.json()["conflict"] and PATH in response.json()["conflict"]
    assert git_head(repo_path) == deleted, "nothing was committed"
    assert PATH not in pygit2.Repository(str(repo_path))[deleted].tree, (
        "and the record somebody deleted is still deleted"
    )


def test_saving_a_record_that_does_not_exist_is_a_404(client: TestClient, repo_path: Path):
    """A well-formed id for a file that is not there. `PATCH` edits; it does not
    quietly create, or a typo in a URL becomes a record nobody meant to make."""
    base = git_head(repo_path)
    response = save(client, "task-ffffff", {"priority": "high"}, base=base)

    assert response.status_code == 404
    assert git_head(repo_path) == base


# --------------------------------------------------------------------------- #
# 3. The round trip
# --------------------------------------------------------------------------- #


def test_a_partial_save_changes_only_the_lines_it_was_asked_to(client: TestClient, repo_path: Path):
    """The round-trip promise, asserted line by line against what git stores.

    A save that reorders keys, drops a comment, restyles a list or reflows the
    body makes "edit it in git if you prefer" a lie after the first web edit, and
    it also makes every subsequent diff unreadable — which is the same failure
    twice, because the git history *is* the audit trail.

    Comparing the whole file line-for-line rather than spot-checking is deliberate:
    it pins the leading comment, the blank line inside the frontmatter, the
    hand-chosen key order, the inline comment, both flow-style lists and the body
    in one assertion, and it fails loudly rather than partially.
    """
    base = head(client)
    before = file_at(repo_path, base, PATH)
    assert before == HAND_FORMATTED  # the seed is what a person wrote

    commit = save(client, TASK, {"priority": "high"}, base=base).json()["commit"]
    after = file_at(repo_path, commit, PATH)

    assert len(after.splitlines()) == len(before.splitlines())
    assert [
        (was, now)
        for was, now in zip(before.splitlines(), after.splitlines(), strict=True)
        if was != now
    ] == [("priority: medium", "priority: high")]


def test_a_field_the_client_did_not_send_is_not_rewritten(client: TestClient, repo_path: Path):
    """Only the touched fields travel, which is what makes field-level merge
    possible at all. A client that round-trips the whole record turns every save
    into a whole-file compare-and-swap and every concurrent edit into a conflict."""
    done = save(client, TASK, {"status": "done", "prs": ["kilnlab/kiln4py#2412"]})
    commit = done.json()["commit"]
    stored = file_at(repo_path, commit, PATH)

    assert "person_weeks: 1.5          # measured on firebrick, not guessed" in stored
    assert "owner: ann                 # ann has the upstream contacts" in stored
    assert "reviewers: [bo, cy]" in stored  # still one line, still flow style
    assert "developers" not in stored  # an untouched default is not materialised


def test_done_without_a_pr_is_one_write_that_reads_back(client: TestClient, repo_path: Path):
    """What every status door sends once somebody has said "Mark done without a
    PR": the status and the waiver together, in one commit, so the plan never
    holds a done record the validator refuses.

    Asserted against the hand-formatted file, because a key the file did not have
    is the case `patch_text` has to add rather than rewrite: one new line, the
    status line changed, and every comment, blank line and list style the person
    wrote left exactly where it was.
    """
    base = head(client)
    before = file_at(repo_path, base, PATH)
    saved = save(client, TASK, {"status": "done", "prs_waived": True}, base=base)

    assert saved.status_code == 200, saved.text
    after = file_at(repo_path, saved.json()["commit"], PATH).splitlines()
    assert after.count("prs_waived: true") == 1, after
    assert [line for line in after if line != "prs_waived: true"] == [
        "status: done" if line == "status: in_progress" else line for line in before.splitlines()
    ]
    problems = [p for p in index_of(client)["problems"] if p["record_id"] == TASK]
    assert not [p for p in problems if p["field"] == "prs"], problems


def test_a_bulk_waiver_lands_only_on_the_records_with_no_pr(
    client: TestClient, repo_path: Path
):
    """One question covers a selection, so one field map carries the waiver to
    every id in it — and a row that cites a PR was never short of one. Written
    there, the waiver would be a line in its file claiming it was closed with
    nothing merged. The route drops it per record, in the same single commit.
    """
    linked = save(client, TASK, {"prs": ["kilnlab/kiln4py#7"]}).json()["commit"]
    written = save_many(client, [TASK, OTHER], {"status": "done", "prs_waived": True}, base=linked)

    assert written.status_code == 200, written.text
    commit = written.json()["commit"]
    assert str(commit_at(repo_path, commit).parents[0].id) == linked, "one commit"
    cited = file_at(repo_path, commit, PATH)
    bare = file_at(repo_path, commit, f"tasks/{OTHER}.md")
    assert "status: done" in cited and "prs_waived" not in cited, cited
    assert "status: done" in bare and "prs_waived: true" in bare, bare


def test_a_waiver_that_is_not_true_or_false_is_refused(client: TestClient, repo_path: Path):
    """The same door `review_waived` has: `prs_waived: "yes"` is valid YAML that
    the model would read as a string, and a string is not a switch."""
    before = git_head(repo_path)
    refused = save(client, DONE, {"prs_waived": "yes"}, base=before)

    assert refused.status_code == 422
    assert "prs_waived must be true or false" in refused.text
    assert git_head(repo_path) == before, "a refusal writes nothing"


# --------------------------------------------------------------------------- #
# 4. Creation, where the required fields actually bite
#
# Roughly every record is born here, so this is the enforcement point that
# decides whether the corpus is worth reading. CI and the index gate catch what
# gets past it; nothing catches what this lets through.
# --------------------------------------------------------------------------- #


# A create that breaks no rule. `developers` is here for the reason `owner` and
# `reviewers` are: a `ready` record is refused without it, and a create fixture
# that trips a gate makes every test using it a test about that gate.
VALID_TASK = {
    "kind": "task",
    "title": "Per-field delta tolerances",
    "parent": PITCH,
    "status": "ready",
    "owner": "ann",
    "developers": ["ann"],
    "reviewers": ["bo"],
    "person_weeks": 1.0,
}


def test_a_create_mints_the_id_and_files_it_by_kind(client: TestClient, repo_path: Path):
    """The client never chooses the path, and never chooses the id.

    An id supplied by the browser is a path supplied by the browser once it has
    been turned into `tasks/<id>.md`, and the writable surface of the repository
    stops being a closed set. Minting it server-side also means the id is unique
    without a round trip to ask.
    """
    response = create(client, VALID_TASK, body="Compare per field, not per file.\n")

    assert response.status_code == 201
    assert response.json()["outcome"] == "committed"

    new_id = response.json()["id"]
    assert re.fullmatch(r"task-[0-9a-f]{6}", new_id)

    stored = file_at(repo_path, response.json()["commit"], f"tasks/{new_id}.md")
    assert f"id: {new_id}" in stored
    assert stored.endswith("Compare per field, not per file.\n")
    assert index_of(client)["plan"][new_id]["title"] == "Per-field delta tolerances"


def test_a_creations_answer_says_the_commit_has_not_reached_the_remote(client: TestClient):
    """A PATCH has answered `pushed` since the store existed, and the two 201s
    carried no key at all — so the create and promote paths had nothing to hang
    a "saved here, not on GitHub yet" mark on, for the one row the person is
    certainly looking at (design/deferred-push.md, "Saying it on the page")."""
    made = create(client, {"kind": "note", "title": "An idea worth keeping"})
    assert made.status_code == 201, made.text
    assert made.json()["pushed"] is False

    promoted = client.post(
        "/api/promote",
        json={"source": made.json()["id"], "kind": "pitch", "base_commit": head(client)},
    )
    assert promoted.status_code == 201, promoted.text
    assert promoted.json()["pushed"] is False


def test_a_create_missing_its_status_gated_fields_is_refused(client: TestClient, repo_path: Path):
    """Every blocker for the status being asked for, in one answer.

    Refusing on the first missing field would make creating one task a
    four-request conversation, which is how a form teaches people to pick the
    status with the fewest rules. 422 rather than 400: the request was understood
    perfectly, and it is the plan that says no.

    Only blockers travel in a refusal. This create also earns the unparented-task
    warning, and a warning listed beside the reasons is indistinguishable from one
    — the person fixes it, resubmits, and learns the messages are noise.
    """
    base = head(client)
    response = create(client, {"kind": "task", "title": "A half-formed idea", "status": "ready"})

    assert response.status_code == 422
    assert {p["field"] for p in response.json()["problems"]} >= {
        "owner",
        "reviewers",
        "person_weeks",
    }
    assert {p["severity"] for p in response.json()["problems"]} == {"blocker"}
    assert git_head(repo_path) == base  # nothing was written


def test_a_create_is_not_refused_over_a_warning(client: TestClient):
    """An unparented task is a warning, not a blocker: the first real chore we
    tried to record belonged to no pitch, and inventing a parent to satisfy the
    validator is falsifying the plan to please the tool."""
    response = create(client, {**VALID_TASK, "parent": None})

    assert response.status_code == 201
    new_id = response.json()["id"]
    warnings = [p for p in index_of(client)["problems"] if p["record_id"] == new_id]
    assert [(p["severity"], p["field"]) for p in warnings] == [("warning", "parent")]


def test_a_new_record_is_held_to_the_current_rules(client: TestClient, repo_path: Path):
    """Grandfathering protects the corpus that already exists, not the record being
    created right now. The seeded pitch only warns about having nobody on it; a
    pitch created today is created at the repository's `schema_version` and is
    blocked without developers. This is the mechanism working end to end rather
    than in a unit test, and it is the reason a required field can ever be added
    at all — the version 2 rule refuses this create while it breaks no file
    already in the corpus."""
    base = head(client)
    response = create(
        client,
        {
            "kind": "pitch",
            "title": "Throughflow on one node",
            "status": "ready",
            "owner": "ann",
            "reviewers": ["bo"],
            "person_weeks": 6,
        },
    )

    assert response.status_code == 422
    assert [p["field"] for p in response.json()["problems"]] == ["developers"]
    assert git_head(repo_path) == base


def test_a_status_nobody_defined_is_refused_at_both_doors(client: TestClient, repo_path: Path):
    """POST refused it sideways, as a `problems` list out of `validate_all`;
    PATCH did not refuse it at all. `parse_text` deliberately takes any word so
    that a file which arrived in git with one still loads, and the PATCH route
    never asked the vocabulary — so `status: banana` committed, and the plan
    woke up with a blocker about it on a branch where the commit cannot be
    force-pushed away. One gate now, read off the rung, on every door, and its
    answer is one sentence naming the field.
    """
    base = git_head(repo_path)

    made = create(client, {**VALID_TASK, "status": "banana"})
    assert made.status_code == 422
    assert "status" in made.json()["detail"]
    assert "'banana'" in made.json()["detail"]
    assert "expected one of" in made.json()["detail"]

    saved = save(client, TASK, {"status": "banana"})
    assert saved.status_code == 422
    assert "status" in saved.json()["detail"]
    assert "'banana'" in saved.json()["detail"]

    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_a_start_date_typed_into_the_past_is_refused_before_work_has_begun(
    client: TestClient, repo_path: Path
):
    """Under the name `assigned_on` a date that had gone by was tolerable; under
    "Start date" it is a lie. The scheduler discards it — the start is
    `max(floor, start_date, blocker_ready)` — so you type last Monday on a ready
    pitch, the Start column answers today, and the file and the page disagree
    with a 200 in between.

    Two of the three doors here, because a closed writable surface is only closed
    if every way in is. The create form types the same date into the same field,
    and the third way in is the co-editing room — the record page hands its form
    to `COEDIT.save(fields)` whenever the socket is up, so the Save people
    actually press does not come through this route at all. Naming only these two
    is how the room came to be the one surface with no rule for a while;
    `test_a_room_refuses_a_start_date_typed_into_the_past_and_keeps_the_prose`
    (`tests/test_coedit.py`) is the third, asked over a real socket because that
    is the medium the answer lives in.
    """
    base = git_head(repo_path)

    saved = save(client, PITCH, {"start_date": "2026-07-01"})
    assert saved.status_code == 422, saved.text
    assert "start_date" in saved.json()["detail"]
    assert "2026-07-01" in saved.json()["detail"]
    # The remedy is named, and it is the one that is usually right: the date is
    # not wrong so much as the status is behind it.
    assert "in_progress" in saved.json()["detail"]

    made = create(client, {**VALID_TASK, "start_date": "2026-07-01"})
    assert made.status_code == 422, made.text

    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_a_start_date_in_the_past_is_what_a_record_of_work_in_progress_is_for(
    client: TestClient,
):
    """The rule is scoped to status and it has to be, or a legitimate edit becomes
    impossible. "I started this on Monday and it is now Wednesday" is the ordinary
    case, and the `in_progress` gate already demands the field — so an unscoped
    refusal would force somebody to change the status first and backfill the date
    second, which is the wrong order and the one everybody would get wrong.
    """
    saved = save(client, TASK, {"start_date": "2026-06-01"})

    assert saved.status_code == 200, saved.text


def test_the_past_date_refusal_reads_the_record_and_not_only_the_payload(
    client: TestClient, repo_path: Path
):
    """The one case a check written against `fields` cannot see.

    A PATCH carries only what moved. Sending this record back to `ready` names no
    date at all — and the date it has held since it was seeded, 2026-07-06, has
    gone by. Read off the payload the refusal never fires and the plan acquires
    exactly the state the rule exists to prevent; read off the parsed candidate,
    which is the only place the new status and the old date are true at the same
    time, it does.
    """
    base = git_head(repo_path)

    refused = save(client, TASK, {"status": "ready"})

    assert refused.status_code == 422, refused.text
    assert "2026-07-06" in refused.json()["detail"]
    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_the_past_date_refusal_names_the_remedies_that_fit_the_write(client: TestClient):
    """An error says how to fix it, and one sentence cannot fix two writes.

    Moving a record back from `in_progress` to `ready` — the hill ball dragged
    down a rung, an ordinary correction — was answered with "Pick a date from
    2026-08-28 on, or set the status to in_progress if it started then", on all
    four doors. The second remedy is the state the person is deliberately
    leaving, so the refusal reads as the tool not having understood the gesture,
    and the remedy that actually fixes it — clear the date, the work has not
    begun after all — was not named at all.

    The other write is the commoner one and keeps the sentence it had: somebody
    typing last Monday into a record whose status they are not touching is
    usually behind on the status rather than wrong about the date.
    """
    moved = save(client, TASK, {"status": "ready"})
    assert moved.status_code == 422, moved.text
    said = moved.json()["detail"]
    assert "Clear the start date" in said
    assert "2026-07-06" in said, "and the date that is standing in the way"
    assert "in_progress" not in said, "which is the rung this write is leaving"

    typed = save(client, PITCH, {"start_date": "2026-07-01"})
    assert typed.status_code == 422, typed.text
    assert "in_progress" in typed.json()["detail"]
    assert "Clear the start date" not in typed.json()["detail"]


def test_a_date_and_the_status_that_makes_it_legal_travel_in_one_payload(client: TestClient):
    """The interaction that decides which record the rule is asked about.

    "I started this on Monday" is one gesture on the page — the date and the
    status move together — and it arrives as one PATCH. Judged against the
    record's CURRENT status this pitch is `ready` and the date is refused, so the
    only way through would be two saves in the right order, which is the order
    everybody gets wrong. Judged against the candidate's resulting status it is
    `in_progress`, which is what the field is for.
    """
    saved = save(client, PITCH, {"start_date": "2026-07-01", "status": "in_progress"})

    assert saved.status_code == 200, saved.text
    stored = index_of(client)["plan"][PITCH]
    assert (stored["status"], stored["start_date"]) == ("in_progress", "2026-07-01")


def test_an_edit_that_touches_neither_the_date_nor_the_status_is_not_this_refusal(
    client: TestClient, repo_path: Path
):
    """Drift is a warning, and a record carrying one is otherwise fully editable.

    The rule was asked of the whole parsed candidate, which reads as "this record
    is illegal" rather than "this write made it illegal" — and a date that has
    drifted by makes the candidate illegal whatever the payload says. So renaming
    this task answered 422 naming `start_date`, a field the payload does not
    carry, and retagging it, reparenting it by drag and drawing a dependency edge
    from it were refused the same way. Nobody typed anything; the calendar moved.
    """
    commit_directly(repo_path, DRIFTED_SEED, "a task whose date has gone by")

    renamed = save(client, DRIFTED, {"title": "Renamed"})

    assert renamed.status_code == 200, renamed.text
    assert index_of(client)["plan"][DRIFTED]["title"] == "Renamed"
    # And the plan still says so, in the register that is meant to: a warning
    # beside the record, which is what nobody having touched it earns.
    problems = client.get("/api/index.json").json()["problems"]
    assert [
        one
        for one in problems
        if one["record_id"] == DRIFTED
        and one["field"] == "start_date"
        and one["severity"] == "warning"
    ]


def test_a_problem_travels_with_its_dates_in_both_the_forms_its_readers_need(
    client: TestClient, repo_path: Path
):
    """One wording, and each reader takes the format it draws dates in.

    This payload is two things at once. It is `/api/index.json`, read by scripts
    beside spans whose every date is ISO and printed by `openproj check` on a
    terminal; and it is what the table's cell marks, the record page's problem
    list and every refusal banner are drawn from, on pages where every other date
    is day-first. A Problem was a finished string formatted ISO, so the record
    page said "the start date 2026-07-02 has passed" a few rows above the
    scheduler's own "the 02.07.2026 you set has passed" — one day, said two ways,
    in one column. See `Sentence` (`model.py`).
    """
    commit_directly(repo_path, DRIFTED_SEED, "a task whose date has gone by")

    problems = client.get("/api/index.json").json()["problems"]
    drifted = [
        one for one in problems if one["record_id"] == DRIFTED and one["field"] == "start_date"
    ]

    assert len(drifted) == 1, drifted
    assert drifted[0]["message"].startswith("the start date 2026-07-02 has passed")
    assert drifted[0]["drawn"].startswith("the start date 02.07.2026 has passed")


def test_one_drifted_row_does_not_refuse_the_whole_bulk_selection(
    client: TestClient, repo_path: Path
):
    """A bulk edit is one commit, so a refusal about any row refuses every row.

    That is the right shape for a payload nobody can apply — and exactly the
    wrong one for a date that went by on its own in a record somebody happened to
    have selected. Setting the priority on two tasks answered 422 about a third
    field in one of them, and the remedy the sentence names is not one anybody
    could act on from a table with a selection in it.
    """
    commit_directly(repo_path, DRIFTED_SEED, "a task whose date has gone by")

    bulk = save_many(client, [OTHER, DRIFTED], {"priority": "high"})

    assert bulk.status_code == 200, bulk.text
    plan = index_of(client)["plan"]
    assert [plan[OTHER]["priority"], plan[DRIFTED]["priority"]] == ["high", "high"]


def test_a_field_no_record_declares_is_refused_at_every_write_door(
    client: TestClient, repo_path: Path
):
    """`fields` was kept whole but for `id`, and `patch_text` writes what it is
    handed. So an undeclared key committed with a 200, landed in `record._unread`,
    was re-emitted verbatim by `serialise` for ever and was read by nothing.

    `assigned_on` is the name that makes it urgent rather than untidy: a tab left
    open across the deploy that retired it PATCHes `assigned_on`, is told it
    saved, and commits a dead key holding the one date the whole schedule is
    derived from — on a protected branch, where the commit cannot be taken back
    out.

    Three doors and one helper. The bulk write is the worst of them, because one
    unnamed key there is a dead line in every file in the selection in a single
    commit; the cycle PUT writes the file every date on every page is derived
    from.
    """
    base = git_head(repo_path)

    saved = save(client, TASK, {"assigned_on": "2026-07-06"})
    assert saved.status_code == 422, saved.text
    assert "assigned_on" in saved.json()["detail"]
    # And it says what a record does hold, so the answer is one somebody can act
    # on rather than one they have to go and look up.
    assert "start_date" in saved.json()["detail"]

    bulk = save_many(client, [TASK, OTHER], {"assigned_on": "2026-07-06"})
    assert bulk.status_code == 422, bulk.text

    cycle = client.put(
        "/api/cycle/41",
        json={
            "base_commit": base,
            "fields": {"starts_on": "2026-09-01", "reviews_on": "2026-10-01", "notes": "hi"},
        },
    )
    assert cycle.status_code == 422, cycle.text
    assert "notes" in cycle.json()["detail"]

    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_a_create_records_its_author_like_any_other_write(client: TestClient, repo_path: Path):
    response = create(client, VALID_TASK)

    assert commit_at(repo_path, response.json()["commit"]).author.name == "ann"


# --------------------------------------------------------------------------- #
# 5. Writes are gated, reads are not
#
# The two checks are different checks and both are required: the one at
# /auth/callback decides what to put in the cookie, the one here decides whether
# to act on it. A server holding only the first is open to every GitHub user
# alive, and it looks completely correct while it is.
# --------------------------------------------------------------------------- #


def test_the_content_stays_public_when_nobody_is_signed_in(secure_client: TestClient):
    """Reads need no login, by decision. Putting the plan behind the org would
    make it unlinkable from an issue, which is where most people meet it."""
    # `/api/table.json` is the table page re-reading itself, so it is as public
    # as the page: a route that answered 401 would leave a signed-out reader with
    # a table that draws once and then never moves.
    for route in (
        "/",
        "/detail",
        "/graph",
        "/timeline",
        "/api/index.json",
        "/api/table.json",
        "/api/graph.json",
        "/healthz",
    ):
        assert secure_client.get(route).status_code == 200, route


def test_an_anonymous_visitor_cannot_write(secure_client: TestClient, repo_path: Path):
    base = git_head(repo_path)

    assert save(secure_client, TASK, {"priority": "high"}).status_code == 401
    assert create(secure_client, VALID_TASK).status_code == 401
    assert git_head(repo_path) == base


def test_a_signed_in_non_member_is_refused_at_the_write(secure_client: TestClient, repo_path: Path):
    """The one that matters. Mallory authenticated with GitHub perfectly well and
    holds a cookie this server signed itself — the only thing standing between her
    and the corpus is that the write endpoint asks about membership again, from
    the session, on every request.

    401 and 403 are kept apart on purpose: the first means "sign in", the second
    means "signing in again will not help", and a client that shows a login button
    to somebody who is not in the org sends them round a loop forever.
    """
    secure_client.cookies.set(SESSION_COOKIE, sign_session(MALLORY, SECRET))
    base = git_head(repo_path)

    assert save(secure_client, TASK, {"priority": "high"}).status_code == 403
    assert create(secure_client, VALID_TASK).status_code == 403
    assert git_head(repo_path) == base
    assert secure_client.get("/").status_code == 200  # still a reader


def test_a_member_writes_as_themselves(secure_client: TestClient, repo_path: Path):
    """The gate has to open, too — a check nobody can pass is indistinguishable
    from a check that is broken, and this is what tells the two apart."""
    secure_client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

    response = save(secure_client, TASK, {"priority": "high"})

    assert response.status_code == 200
    assert commit_at(repo_path, response.json()["commit"]).author.name == "ann"


def test_a_stranger_is_told_so_without_an_error(secure_client: TestClient):
    """`/api/me` is asked on every page load, and every page here is readable
    signed out — so the signed-out answer is the ordinary one. A 401 would put a
    red line in the console of a page working exactly as designed, which is how a
    real error comes to be ignored.

    The org travels with it because "not a member" is only useful said of what.
    """
    answer = secure_client.get("/api/me")

    assert answer.status_code == 200
    assert answer.json() == {"org": ORG}


def test_the_corner_knows_a_member_from_somebody_who_only_signed_in(
    secure_client: TestClient,
):
    """The nav draws these two differently, and the difference is the whole point:
    Mallory has a valid session and cannot write. Saying so in the corner beats
    finding out at the moment of saving, which reads like the tool is broken."""
    secure_client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
    assert secure_client.get("/api/me").json() == {"login": "ann", "member": True, "org": ORG}

    secure_client.cookies.set(SESSION_COOKIE, sign_session(MALLORY, SECRET))
    answer = secure_client.get("/api/me").json()
    assert answer == {"login": "mallory", "member": False, "org": ORG}


def test_who_you_are_does_not_carry_a_token(secure_client: TestClient):
    """The session holds a login and a membership and nothing else, by design.
    This is the one place that hands the session back to a page, so it is the
    place where a credential added to `User` later would first get out."""
    secure_client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

    body = secure_client.get("/api/me").text

    assert "token" not in body and "secret" not in body


def test_a_forged_cookie_is_a_stranger_in_the_corner(secure_client: TestClient):
    """The corner reads the same session the write gate does. If a forged cookie
    drew a name here it would say somebody is signed in who cannot write, and the
    tool would look broken rather than the cookie."""
    secure_client.cookies.set(
        SESSION_COOKIE, sign_session(User(login="mallory", member=True), "some-other-secret")
    )

    assert secure_client.get("/api/me").json() == {"org": ORG}


def test_a_cookie_this_server_did_not_sign_is_nobody(secure_client: TestClient):
    """Anyone can put anything in a cookie jar. A forged or stale session is a
    clean logged-out state — a 401, never a 500, and never a member."""
    forged = sign_session(User(login="mallory", member=True), "some-other-secret")
    secure_client.cookies.set(SESSION_COOKIE, forged)

    assert save(secure_client, TASK, {"priority": "high"}).status_code == 401
    assert secure_client.get("/").status_code == 200


def test_logging_out_ends_the_ability_to_write(secure_client: TestClient):
    """Two properties, asserted separately, because the client's cookie jar cannot
    model the third.

    `httpx` keeps a cookie injected with `cookies.set` in a different slot from one
    delivered by `Set-Cookie`, so a correct domain-scoped deletion leaves the
    injected copy behind — an artefact of the jar, not of the server. What the
    server owes is that logout *instructs* the browser to clear the session, and
    that a request arriving without one cannot write. Both are checked here; a real
    browser joins them up.
    """
    secure_client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
    assert save(secure_client, TASK, {"priority": "high"}).status_code == 200

    response = secure_client.post("/logout", follow_redirects=False)
    assert response.status_code in (200, 204, 303)
    cleared = response.headers["set-cookie"]
    # The name that can be stored on this connection, which over plain HTTP is
    # the bare one. A deletion aimed at the other name clears nothing.
    assert cleared.startswith(f'{SESSION_COOKIE_INSECURE}=""')
    assert "Max-Age=0" in cleared
    assert "Path=/" in cleared

    secure_client.cookies.clear()
    assert save(secure_client, TASK, {"priority": "high"}).status_code == 401


def test_a_session_cookie_is_one_a_browser_will_actually_store(secure_client: TestClient):
    """The bug this pair exists over: `__Host-` is a rule, not a hint.

    A `Set-Cookie` carrying that prefix without `Secure` is dropped by the browser
    with no warning and no error, and the response looks like it worked — so every
    local sign-in ended signed out. Over plain HTTP `Secure` cannot be sent, so
    the prefixed name cannot be used, and this asserts the two never come apart.
    """
    for header in (
        secure_client.get("/login", follow_redirects=False).headers.get("set-cookie", ""),
        secure_client.post("/logout", follow_redirects=False).headers.get("set-cookie", ""),
    ):
        assert "__Host-" not in header or "Secure" in header, header


def test_the_deployment_keeps_the_prefix_and_its_guarantee(repo_path: Path):
    """Over TLS the prefixed name comes back, with `Secure` and `Path=/` — which
    is what makes it a cookie no sibling host and no downgraded connection can
    have set. Losing that quietly is the other way this fix could go wrong."""
    app = create_app(
        repo_path,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app, base_url="https://openproj.example") as client:
        cleared = client.post("/logout", follow_redirects=False).headers["set-cookie"]

    assert cleared.startswith(f'{SESSION_COOKIE}=""')
    assert "Secure" in cleared and "Path=/" in cleared


def test_a_session_set_before_tls_is_still_a_session(repo_path: Path):
    """Both names are read. A server that used to be plain HTTP and is now behind
    TLS otherwise signs everybody out on the day it moves, for no reason a reader
    could work out from the page."""
    app = create_app(
        repo_path,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app, base_url="https://openproj.example") as client:
        client.cookies.set(SESSION_COOKIE_INSECURE, sign_session(ANN, SECRET))
        assert client.get("/api/me").json()["login"] == "ann"


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({}, id="the-default-signing-secret"),
        pytest.param({"secret": SECRET, "client_secret": ""}, id="no-client-secret"),
        pytest.param({"secret": SECRET, "client_id": ""}, id="no-client-id"),
    ],
)
def test_github_mode_refuses_to_start_on_a_development_default(repo_path: Path, settings: dict):
    """The defaults in `create_app` exist so tests can call it with one argument,
    and that is exactly the kind of thing that reaches production quietly. A
    server signing sessions with `dev-secret` is a server anybody can mint a
    member cookie for, so it has to die at startup rather than at the first write.
    """
    with pytest.raises(ValueError):
        create_app(
            repo_path,
            auth="github",
            org=ORG,
            **{"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, **settings},
        )


# --------------------------------------------------------------------------- #
# 6. The login handshake
#
# The token exchange itself is `openproj.auth`'s contract and is tested there.
# What only the server can own is the state: generating one, binding it to this
# browser, and refusing a callback that does not carry it back.
# --------------------------------------------------------------------------- #


def test_login_binds_a_fresh_state_to_the_browser(secure_client: TestClient):
    """State in the URL alone is not CSRF protection — it has to be in a cookie
    too, or there is nothing to compare the echo against. SameSite=Lax rather than
    Strict because the callback is a top-level cross-site GET: Strict drops the
    cookie and every single login fails.
    """
    response = secure_client.get("/login", follow_redirects=False)

    assert response.status_code in (302, 303, 307)
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert response.headers["location"].startswith("https://github.com/login/oauth/authorize")
    assert query["scope"] == ["read:org"]  # never `repo`, not even once
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"][0].endswith("/auth/callback")
    assert query["state"][0]

    # Lower-cased because cookie attribute values are case-insensitive and
    # Starlette writes `SameSite=lax`; asserting the spelling would fail a
    # correct implementation for no reason.
    cookie = response.headers["set-cookie"].lower()
    assert STATE_COOKIE.lower() in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie

    second = secure_client.get("/login", follow_redirects=False)
    other = parse_qs(urlparse(second.headers["location"]).query)["state"][0]
    assert other != query["state"][0]  # a reused state is not a nonce


def test_a_callback_whose_state_does_not_match_is_abandoned(secure_client: TestClient):
    """GitHub's own words: if the states do not match, a third party created the
    request and the process should be aborted. Aborted means before the exchange —
    the code is never sent anywhere, so this test needs no network to prove it."""
    secure_client.get("/login", follow_redirects=False)

    response = secure_client.get(
        "/auth/callback?code=e72e16c7e42f292c6912&state=not-the-one-we-issued",
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert SESSION_COOKIE not in response.headers.get("set-cookie", "")
    assert save(secure_client, TASK, {"priority": "high"}).status_code == 401


def test_a_sign_in_somebody_cancelled_says_so(secure_client: TestClient):
    """Clicking Cancel on GitHub's authorize page sends the browser back here with
    an error and no code. Falling through to the exchange made that a bare
    "Internal Server Error", which cannot be told apart from a broken tool by the
    one person in a position to say which it was."""
    login = secure_client.get("/login", follow_redirects=False)
    state = login.headers["set-cookie"].split("op_state=")[1].split(";")[0]

    response = secure_client.get(
        f"/auth/callback?error=access_denied&error_description=The+user+has+denied&state={state}",
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert "access_denied" in response.json()["detail"]
    assert SESSION_COOKIE not in response.headers.get("set-cookie", "")


# What a browser sends when somebody opens a page, as against a script fetching
# one. The renewal answers only the first: a fetch cannot follow GitHub's sign-in.
OPENING_A_PAGE = {"Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"}


def _signed_hours_ago(monkeypatch: pytest.MonkeyPatch, hours: float) -> str:
    """A session as the callback would have signed it `hours` ago. The clock is
    moved rather than the test slept, as `test_auth.py` does: `time.time()` is
    what a timestamped signer stamps."""
    now = time.time()
    with monkeypatch.context() as clock:
        clock.setattr(time, "time", lambda: now - hours * 3600)
        return sign_session(ANN, SECRET)


@pytest.fixture
def served(repo_path: Path):
    """The deployment's shape — GitHub sign-in, over TLS — with nobody signed in."""
    app = create_app(
        repo_path,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app, base_url="https://openproj.example") as client:
        yield client


@pytest.mark.parametrize("hours", [13, 25, 24 * 29])
def test_opening_a_page_on_an_old_session_goes_round_github_and_back(
    served: TestClient, monkeypatch: pytest.MonkeyPatch, hours: int
):
    """The sign-outs jcanton reported as random, 2026-10-12. The Cloud Run log
    had the pattern: a session lasted exactly 24 hours from sign-in, the browser
    dropped the cookie at the same moment, and the next page drew signed out at
    whatever time of day the last sign-in had been. Four of those were found by a
    save refused with a 401.

    So a page opened on a session past half its day is sent through the sign-in,
    which GitHub completes without showing anything to somebody who has
    authorised the app before. The 25-hour case is the one that used to be lost
    outright, and the 29-day one is the far edge of the cookie the browser now
    keeps: no session (writes are still refused), still renewable.
    """
    served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, hours))

    response = served.get(
        f"/detail/{TASK}?view=slide", headers=OPENING_A_PAGE, follow_redirects=False
    )

    assert response.status_code == 307
    location = urlparse(response.headers["location"])
    assert location.path == "/login"
    assert parse_qs(location.query)["next"] == [f"/detail/{TASK}?view=slide"]
    assert RENEWING_COOKIE in response.headers["set-cookie"]

    # And `/login` keeps the destination for the callback.
    onward = served.get(response.headers["location"], follow_redirects=False)
    assert onward.headers["location"].startswith("https://github.com/login/oauth/authorize")
    # Quoted in the jar: `/`, `?` and `=` are not cookie-safe, and Starlette unquotes.
    assert served.cookies.get(NEXT_COOKIE, "").strip('"') == f"/detail/{TASK}?view=slide"


@pytest.mark.parametrize(
    "case",
    ["fresh", "not-a-page", "nobody-signed-in", "not-our-signature", "just-renewed"],
)
def test_nothing_else_is_sent_round_github(
    served: TestClient, monkeypatch: pytest.MonkeyPatch, case: str
):
    """Each of these answered with the page it asked for, untouched.

    A session under half a day has nothing to renew. A `fetch` — a save, the
    card's body, `/api/me` — cannot follow a redirect to GitHub, and a save
    turned into one would be a save that quietly did not happen. A reader who
    never signed in has nothing to renew, and a cookie this server did not sign
    is a reader who never signed in. And a browser sent round in the last ten
    minutes is not sent again: a jar that will not take the new cookie would
    otherwise go round until the browser says "too many redirects".
    """
    headers = dict(OPENING_A_PAGE)
    if case == "fresh":
        served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, 11))
    elif case == "not-a-page":
        served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, 25))
        headers = {"Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors"}
    elif case == "not-our-signature":
        served.cookies.set(SESSION_COOKIE, sign_session(ANN, "somebody-elses-secret"))
    elif case == "just-renewed":
        served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, 25))
        served.cookies.set(RENEWING_COOKIE, "1")

    response = served.get("/", headers=headers, follow_redirects=False)

    assert response.status_code == 200, response.headers.get("location")


def test_an_expired_session_still_cannot_write(
    served: TestClient, repo_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The browser keeps the cookie for a month now, so it can be recognised and
    renewed. That must not stretch what it grants: the signature's day is still
    how long somebody who left the org keeps write access."""
    served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, 25))

    assert "login" not in served.get("/api/me").json()
    assert save(served, TASK, {"priority": "high"}).status_code == 401


def test_a_sign_in_comes_back_to_the_page_it_started_on(
    served: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Both sign-ins in the log on 2026-10-12 landed on `/`, and both readers then
    clicked their way back to the pitch they had been reading. And the cookie it
    sets is the month-long one, or the renewal has nothing to recognise tomorrow."""

    async def exchanged(*_):
        return "a-token"

    async def identified(*_):
        return ANN

    monkeypatch.setattr("openproj.web.exchange_code", exchanged)
    monkeypatch.setattr("openproj.web.identify", identified)

    login = served.get(f"/login?next=/detail/{TASK}", follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = served.get(f"/auth/callback?code=c0de&state={state}", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"/detail/{TASK}"
    session = next(
        line for line in response.headers.get_list("set-cookie") if SESSION_COOKIE in line
    )
    assert f"Max-Age={30 * 86400}" in session, session


@pytest.mark.parametrize(
    "elsewhere",
    ["//evil.example/", "https://evil.example/", "/\\evil.example", "javascript:alert(1)"],
)
def test_a_sign_in_never_comes_back_to_somewhere_else(
    served: TestClient, monkeypatch: pytest.MonkeyPatch, elsewhere: str
):
    """`next` is an allowlist of this server's own paths. A sign-in link that
    could name any destination is the redirect a phishing page borrows to look
    like it came from here, and GitHub's own sign-in in the middle of it would
    lend it the rest of the credibility it needed."""

    async def exchanged(*_):
        return "a-token"

    async def identified(*_):
        return ANN

    monkeypatch.setattr("openproj.web.exchange_code", exchanged)
    monkeypatch.setattr("openproj.web.identify", identified)

    login = served.get("/login", params={"next": elsewhere}, follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = served.get(f"/auth/callback?code=c0de&state={state}", follow_redirects=False)

    assert response.headers["location"] == "/"


def test_turning_a_renewal_down_signs_the_browser_out(
    served: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Cancel on GitHub's page means no. The old cookie is what sends a page round
    GitHub, so leaving it in place would ask the same question again ten minutes
    later, every ten minutes, of somebody who has already answered it."""
    served.cookies.set(SESSION_COOKIE, _signed_hours_ago(monkeypatch, 25))
    login = served.get("/login", follow_redirects=False)
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

    response = served.get(
        f"/auth/callback?error=access_denied&state={state}", follow_redirects=False
    )

    assert response.status_code == 400
    assert response.headers["set-cookie"].startswith(f'{SESSION_COOKIE}=""')


# --------------------------------------------------------------------------- #
# 7. The writable surface is a closed set
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "record_id",
    [
        "../config/defaults",
        "..%2F..%2Fconfig%2Fdefaults",
        "task-c00001%2F..%2F..%2Fconfig%2Fdefaults",
        "tasks%2Ftask-c00001",
        "task-zzzzzz",
        "task-c0001",
        "not-an-id",
        "",
    ],
)
def test_an_id_that_is_not_an_id_never_becomes_a_path(
    client: TestClient, repo_path: Path, record_id: str
):
    """The id is admitted against `^(proj|pitch|task)-[0-9a-f]{6}$` before anything
    is concatenated, and the kind comes from its prefix rather than from the body.
    That makes `projects|pitches|tasks/<id>.md` the entire writable surface of the
    repository by construction rather than by libgit2's good manners — which
    matters here more than usual, because branch protection means a bad write
    cannot be force-pushed away afterwards.
    """
    base = git_head(repo_path)
    before = file_at(repo_path, base, "config/defaults.yaml")

    response = client.request(
        "PATCH",
        f"/api/record/{record_id}",
        json={"base_commit": base, "fields": {"owner": "mallory"}, "body": "pwned\n"},
    )

    assert response.status_code in (400, 404, 405)
    assert git_head(repo_path) == base
    assert file_at(repo_path, base, "config/defaults.yaml") == before


def test_a_create_cannot_choose_its_own_kind_of_directory(client: TestClient, repo_path: Path):
    """`kind` is a closed set read off the ladder, and it is the only thing that
    picks the directory. Anything else is a 422 before a path is built."""
    base = git_head(repo_path)
    response = create(client, {**VALID_TASK, "kind": "../config"})

    assert response.status_code == 422
    assert git_head(repo_path) == base


def test_an_oversized_body_is_refused_at_the_door(client: TestClient, repo_path: Path):
    """Starlette does not bound a request body and Cloud Run will carry 32 MB of
    it. A blob committed to git is permanent, and branch protection blocks the
    force-push that would be needed to take it back out, so the only place this
    can be stopped is before the commit."""
    base = git_head(repo_path)
    response = save(client, TASK, {}, base=base, body="x" * 2_000_000)

    assert response.status_code == 413
    assert git_head(repo_path) == base


# --------------------------------------------------------------------------- #
# 8. Events
#
# Server-Sent Events, not WebSockets: the traffic is one-way, it survives a
# proxy, and it reconnects by itself. This is cache invalidation for other
# people's tabs, which is the whole reason a shared plan can be trusted after
# somebody else edits it.
# --------------------------------------------------------------------------- #


@contextlib.contextmanager
def serving(app):
    """A real uvicorn on a real socket, for the tests that read an event stream.

    Starlette's `TestClient` runs the application to completion and buffers the
    whole body before it hands back a response, so `client.stream()` over an
    endless event stream never returns — the test would hang rather than fail.
    Reading the stream over a socket is also the honest test: chunked transfer
    and the absence of buffering are properties of the server, not of the
    generator, and they are exactly what breaks SSE in practice.
    """
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn never came up"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def live_server(repo_path: Path):
    """`serving`, over the seeded corpus and no remote.

    The lock in `store.py` is per-repository, so this owns the whole repository
    for the duration and no other client fixture may be used beside it.
    """
    with serving(create_app(repo_path, auth="dev", secret=SECRET)) as url:
        yield url


def test_a_tab_can_open_more_pages_than_one_host_gets_sockets(live_server: str, tmp_path: Path):
    """Nine pages in one tab, on one HTTP/1.1 server, each of them answered.

    Every served page opens an `EventSource`, and Chrome keeps a page it has
    navigated away from alive in its back/forward cache — stream and all. Six
    open streams is Chrome's whole allowance of connections to one HTTP/1.1 host,
    so the seventh page asked for a socket that was never coming and the tab sat
    blank for as long as anybody waited. Found driving the demo at a phone's
    width on 2026-10-08 (it was never about phones: it hangs at any width), and
    proved by `--disable-features=BackForwardCache` making it go away.

    It needs a real server and a real browser and nothing less: the limit is the
    browser's, the cache is the browser's, and HTTP/1.1 is uvicorn's — Cloud Run
    speaks HTTP/2 to the browser and multiplexes, which is why the deployed
    service never showed it and why a test against the deployment would pass.

    Distinct addresses, because a page is cached per entry: walking one URL over
    and over keeps replacing the same entry and never fills anything. And a
    second on each, because a reader stays that long and a walk that does not is
    not this defect: measured, the same nine pages left the instant each one
    finished loading never hang, and left 0.8s later hang at the ninth.
    """
    from browser import _devtools, _evaluated, chrome

    walk = ["/", "/issues", "/notes", "/table", "/graph", "/timeline", "/cycles", "/help"]
    walk.append("/people")
    with _devtools(chrome(), live_server + "/help?start", tmp_path / "profile") as (call, _):
        call("Page.enable")
        for step, path in enumerate(walk, 1):
            try:
                call("Page.navigate", {"url": live_server + path})
            except TimeoutError:
                pytest.fail(
                    f"page {step} of the walk, {path}, never answered: the tab ran out of "
                    f"connections to the server before it got there"
                )
            deadline = time.monotonic() + 10
            arrived = None
            while time.monotonic() < deadline and not arrived:
                arrived = _evaluated(
                    call,
                    f"document.readyState === 'complete' && location.pathname === {path!r}",
                    patient=True,
                )
                time.sleep(0.1)
            assert arrived, f"page {step} of the walk, {path}, did not finish loading in 10s"
            # A mark in this page's own heap, which survives only if Back brings
            # back this very page rather than loading it again.
            _evaluated(call, f"window.walked = {step}")
            time.sleep(1)

        # And Back brings a page out of the cache with its stream open again —
        # closing it on the way in is only half of the fix. The mark is how this
        # knows it was the cache that answered: a page loaded afresh opens a new
        # stream anyway, and would pass for the wrong reason.
        history = call("Page.getNavigationHistory")["result"]
        previous = history["entries"][history["currentIndex"] - 1]
        call("Page.navigateToHistoryEntry", {"entryId": previous["id"]})
        deadline = time.monotonic() + 10
        back = None
        while time.monotonic() < deadline and not back:
            back = _evaluated(
                call,
                f"window.walked === {len(walk) - 1} && ({{state: source && source.readyState}})",
                patient=True,
            )
            time.sleep(0.1)
        assert back, "Back loaded the page again instead of bringing it out of the cache"
        assert back["state"] in (0, 1), (
            f"the page Back brought out of the cache has no live stream (readyState "
            f"{back['state']}), so nothing that changes the plan reaches it"
        )


def test_a_record_page_goes_back_to_the_view_a_real_browser_came_from(
    live_server: str,
    tmp_path: Path,
):
    """Two real page loads, which is the one thing a shim structurally cannot do.

    Everything in `test_render` about this drives one page at a time and hands
    the stamp between them by hand — the test writing down what it already
    believes. The claim is about a store that survives a navigation, so it is
    asked of a browser walking the reader's own path: open the table, click a
    title, read the link at the top of the record.

    A real server rather than the static export, and the difference is the
    origin. A `file://` document gets one at the browser's discretion — Chrome
    151 on macOS says `file://` and lets a page store; the Linux headless build
    this suite runs on says `null` and refuses — so the export is best-effort and
    a test of it would pass on one machine and fail on another. Served, there is
    an origin, and this is the mode the link was reported broken in.
    """
    from browser import chrome, in_a_live_page

    journey = """
    (() => {
      // Nothing at all until the document has finished parsing, and BOTH pages
      // need that for different reasons.
      //
      // On the table, the rows are drawn by script and become clickable during
      // the parse, while the shell's inline script — the thing that stamps the
      // store this whole feature reads — has not run yet. A click in that window
      // navigates away from a page that never recorded where you were standing,
      // so the record page is right to say `← all records` and the walk was
      // wrong to have asked.
      //
      // On the record page, the script that rewrites the link is the shell's, it
      // is inline, and it sits BELOW the link — so `a.origin` exists carrying
      // the address it was rendered with before the rewrite happens. That answer
      // is truthy, so the walk ends on the default.
      //
      // Observed rather than reasoned about, sampling each page in Chrome as
      // fast as it could be asked:
      //     table   loading | NO STAMP | link clickable  ->  complete | stamped
      //     record  loading | / ← all records            ->  complete | /table ← Table
      // Two branches whose diffs could not have touched this failed on it, and
      // a walk polling hard enough to land in the window reproduces the exact
      // failure three times out of three.
      if (document.readyState === 'loading') return null;
      if (location.pathname === '/table') {
        // The rows are drawn by script, so a title link is not there at load.
        // Null rather than a complaint: the driver asks again until something
        // truthy comes back, and a complaint would end the walk on its first
        // step every time.
        const title = document.querySelector('td[data-col="title"] a');
        if (title) title.click();
        return null;
      }
      const back = document.querySelector('a.origin');
      return back ? back.getAttribute('href') + ' | ' + back.textContent : null;
    })()
    """
    answer, said = in_a_live_page(
        chrome(),
        f"{live_server}/table",
        journey,
        tmp_path / "profile",
        seconds=40,
    )
    assert answer == "/table | ← Table", (answer, said)


def test_the_betting_table_search_survives_a_trip_to_a_record_and_back(
    live_server: str,
    tmp_path: Path,
):
    """Search the betting table, open a row, take the record page's `←` back: the
    box holds what was typed and the rows are the ones it found.

    It came back as `cycle:N` — the prefill — every time, because the box wrote
    nothing into the address and the back link could only name the address. And
    the table had half of the same defect: the stamp the back link reads was
    taken at load, so a filter typed afterwards was not in it either. Both are
    claims about an address that moves after load and a store that survives a
    navigation, so the walk is a real browser's, over a real server, through the
    page's own link.

    The term is a row's own id, read off the page as it opened, so it is a search
    that is not the prefill and that finds something on any corpus.
    """
    from browser import chrome, in_a_live_page

    journey = """
    (() => {
      if (document.readyState === 'loading') return null;
      const walk = sessionStorage;
      if (location.pathname === '/cycle/37' && !walk.getItem('test:typed')) {
        // Hidden or not: nothing in this corpus is in cycle 37, so the prefill
        // hides every row, and typing the row's id is what brings it back.
        const row = betRows().find(tr => tr.querySelector('.betname a'));
        if (!row) return 'the betting table has no row with a title link to open';
        BETFIND.value = row.dataset.id;
        BETFIND.dispatchEvent(new Event('input', {bubbles: true}));
        walk.setItem('test:typed', JSON.stringify({
          term: row.dataset.id, address: location.pathname + location.search}));
        row.querySelector('.betname a').click();
        return null;
      }
      if (location.pathname.startsWith('/detail/')) {
        const back = document.querySelector('a.origin');
        if (!back || walk.getItem('test:back')) return null;
        walk.setItem('test:back', back.getAttribute('href') + ' | ' + back.textContent);
        back.click();
        return null;
      }
      if (location.pathname === '/cycle/37' && walk.getItem('test:back')) {
        return {typed: JSON.parse(walk.getItem('test:typed')), back: walk.getItem('test:back'),
                box: BETFIND.value, address: location.pathname + location.search,
                shown: betRows().filter(tr => !tr.hidden).map(tr => tr.dataset.id)};
      }
      return null;
    })()
    """
    answer, said = in_a_live_page(
        chrome(), f"{live_server}/cycle/37", journey, tmp_path / "profile", seconds=40
    )
    assert isinstance(answer, dict), (answer, said)
    term, address = answer["typed"]["term"], answer["typed"]["address"]
    assert address == f"/cycle/37?q={term}", (
        f"typing {term!r} left the address at {address}, so nothing can come back to it"
    )
    assert answer["back"] == f"{address} | ← Cycles", (
        f"the record page sends you back to {answer['back']!r} and not to the search "
        f"you left at {address}"
    )
    assert answer["address"] == address, answer
    assert answer["box"] == term, f"back on the cycle page, the box says {answer['box']!r}"
    assert term in answer["shown"], answer


def test_a_write_is_broadcast_to_everybody_watching(live_server: str):
    """The stream is opened before the write, because an event emitted into a
    stream nobody is holding yet is precisely the bug this is here to catch.

    The event names the commit and what changed, so a listener can refresh one
    row rather than reloading the page and throwing away the filter the person
    had set — which is the difference between live data and an interruption.
    """
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    seen: queue.Queue[str] = queue.Queue()

    with (
        httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as watcher,
        httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as writer,
    ):

        def listen() -> None:
            with watcher.stream("GET", "/api/events") as response:
                seen.put(response.headers["content-type"])
                for line in response.iter_lines():
                    if line.startswith("data:"):
                        seen.put(line)
                        return

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        assert seen.get(timeout=15).startswith("text/event-stream")

        commit = save(writer, TASK, {"priority": "high"}).json()["commit"]

        event = json.loads(seen.get(timeout=15).partition(":")[2])
        listener.join(timeout=15)

    assert event["commit"] == commit
    assert event["changed"] == [TASK]


def _frames(base_url: str, cookies: dict, count: int, act) -> list[dict]:
    """Open the stream, run `act` with a writer once it is open, and return the
    first `count` plan-changed frames."""
    seen: queue.Queue = queue.Queue()
    with (
        httpx.Client(base_url=base_url, cookies=cookies, timeout=15) as watcher,
        httpx.Client(base_url=base_url, cookies=cookies, timeout=15) as writer,
    ):

        def listen() -> None:
            with watcher.stream("GET", "/api/events") as response:
                seen.put(response.headers["content-type"])
                got = 0
                for line in response.iter_lines():
                    if line.startswith("data:"):
                        seen.put(json.loads(line.partition(":")[2]))
                        got += 1
                        if got == count:
                            return

        thread = threading.Thread(target=listen, daemon=True)
        thread.start()
        assert seen.get(timeout=15).startswith("text/event-stream")
        act(writer)
        frames = [seen.get(timeout=15) for _ in range(count)]
        thread.join(timeout=15)
    return frames


def test_a_frame_names_what_the_save_moved(live_server: str):
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    [frame] = _frames(
        live_server, cookies, 1, lambda writer: save(writer, TASK, {"priority": "high"})
    )
    assert frame["changed"] == [TASK]
    assert frame["moved"] == {TASK: ["priority"]}
    assert frame["came"] == [] and frame["went"] == []


def test_a_frame_names_the_commit_it_was_made_on(live_server: str):
    """A tab compares `parent` with the last head it heard, and a mismatch is
    commits it was never told about, which `moved` does not cover."""
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    with httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as reader:
        before = head(reader)
    [frame] = _frames(
        live_server, cookies, 1, lambda writer: save(writer, TASK, {"priority": "high"})
    )
    assert frame["parent"] == before


def test_a_comments_frame_names_the_commit_it_was_made_on(live_server: str):
    """A comment-only commit has no untyped frame, so the next save's frame is
    made on a commit the tab heard only as a comment; its parent is how the tab
    knows that is not a gap."""
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    with httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as reader:
        before = head(reader)
    [frame] = _frames(
        live_server,
        cookies,
        1,
        lambda writer: writer.post(
            f"/api/comments/{TASK}", json={"base_commit": before, "body": "Looks right."}
        ),
    )
    assert frame["t"] == "comments"
    assert frame["parent"] == before


def test_an_accepted_suggestion_carries_its_parent_only_in_its_untyped_frame(
    live_server: str, repo_path: Path
):
    """An accept writes a thread and a record in one commit. Its comments frame
    goes out first; given a parent, a tab that then lost the untyped frame took
    the commit as one that held nothing, and the record change was never heard."""
    from test_comments import COMMENTS_OF_TASK, review_of_task

    commit_directly(repo_path, {**SEED, COMMENTS_OF_TASK: review_of_task()}, "a review")
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    with httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as reader:
        before = head(reader)
    frames = _frames(
        live_server,
        cookies,
        2,
        lambda writer: writer.post(
            f"/api/comments/{TASK}/t0000003/accept", json={"base_commit": before}
        ),
    )
    [comments] = [one for one in frames if one.get("t") == "comments"]
    [untyped] = [one for one in frames if "t" not in one]
    assert "parent" not in comments, comments
    assert untyped["parent"] == before
    assert untyped["commit"] == comments["commit"]


def test_a_commit_the_news_cannot_read_is_still_announced_and_the_next_one_too(
    live_server: str, monkeypatch: pytest.MonkeyPatch
):
    """One worker announces every commit, so an exception out of one turn of it was
    every later save announced to a queue nobody read: `store.parent` sat outside the
    guard. The first frame says the commit happened and nothing about what moved,
    which a tab reads as everything; the second is whole."""
    from openproj.store import Store

    real, failed = Store.parent, []

    def once(self, commit):
        if not failed:
            failed.append(commit)
            raise RuntimeError("a commit this store cannot read")
        return real(self, commit)

    monkeypatch.setattr(Store, "parent", once)
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}

    def act(writer: httpx.Client) -> None:
        save(writer, TASK, {"priority": "high"})
        save(writer, TASK, {"priority": "low"})

    first, second = _frames(live_server, cookies, 2, act)
    assert failed, "the store was never asked, so nothing failed"
    assert "moved" not in first and "parent" not in first
    assert second["moved"] == {TASK: ["priority"]}


def test_two_quick_saves_are_announced_in_the_order_they_landed(live_server: str):
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    landed: list[str] = []

    def act(writer: httpx.Client) -> None:
        landed.append(save(writer, TASK, {"priority": "high"}).json()["commit"])
        landed.append(save(writer, TASK, {"priority": "low"}).json()["commit"])

    frames = _frames(live_server, cookies, 2, act)
    assert [one["commit"] for one in frames] == landed
    assert [one["moved"] for one in frames] == [{TASK: ["priority"]}] * 2


def test_the_news_since_a_commit_is_what_moved_after_it(client: httpx.Client):
    before = head(client)
    commit = save(client, TASK, {"priority": "high"}).json()["commit"]
    answer = client.get("/api/news", params={"since": before}).json()
    assert answer["commit"] == commit
    assert answer["moved"] == {TASK: ["priority"]}
    assert answer["changed"] == [TASK]
    assert client.get("/api/news", params={"since": commit}).json()["moved"] == {}


def test_the_news_since_a_commit_names_the_drawings_and_icons_it_saved(client: TestClient):
    """A drawing and an icon are news a frame says in `about`, and a tab that was away
    heard no frame: the catch-up said nothing of either, so the drawing was never
    re-stamped and the avatar never redrawn, with no banner either."""
    before = head(client)
    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"}).json()
    assert client.put("/api/icon", json={"icon": "fox"}).status_code == 200
    answer = client.get("/api/news", params={"since": before}).json()
    assert answer["drawings"] == [made["id"]]
    assert answer["icons"] == [ANN.login]
    after = client.get("/api/news", params={"since": head(client)}).json()
    assert after["drawings"] == after["icons"] == []


def test_news_since_a_commit_nobody_has_is_unknown(client: httpx.Client):
    for since in ("0" * 40, "x", ""):
        assert client.get("/api/news", params={"since": since}).json() == {"unknown": True}


def test_an_upload_says_what_it_was(live_server: str):
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    [frame] = _frames(
        live_server,
        cookies,
        1,
        lambda writer: writer.post(
            "/api/asset", content=PNG, headers={"content-type": "image/png"}
        ),
    )
    assert frame["about"] == "asset"
    assert frame["changed"] == []


def test_a_quiet_days_landing_is_announced_in_its_own_kind_of_frame(tmp_path: Path):
    """The pusher's confirmation is a second KIND of frame, not a second plan
    change: it carries the discriminator the plan-changed frame deliberately
    lacks, plus the tip, the re-minted shas and the parked ones — everything a
    per-row "saved here, not on GitHub yet" mark clears by, since a mark cannot
    wait to see its own sha on main when recovery re-mints shas
    (design/deferred-push.md, "Confirmation cannot be 'my sha is on main'").

    Announced on the quiet day too, which is the defect this test was written
    failing against: the frame went out only when a recovery had re-minted or
    parked something, so the ordinary save — the case that is every save —
    confirmed nothing and its mark could never clear.
    """
    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")
    plan = tmp_path / "plan.git"
    clone = pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    clone.remotes.delete("origin")

    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    seen: queue.Queue[dict] = queue.Queue()

    with (
        serving(create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}")) as base,
        httpx.Client(base_url=base, cookies=cookies, timeout=15) as watcher,
        httpx.Client(base_url=base, cookies=cookies, timeout=15) as writer,
    ):

        def listen() -> None:
            with watcher.stream("GET", "/api/events") as response:
                seen.put({"content-type": response.headers["content-type"]})
                kinds: set[bool] = set()
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    frame = json.loads(line.partition(":")[2])
                    seen.put(frame)
                    kinds.add("t" in frame)
                    if kinds == {True, False}:
                        return

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        assert seen.get(timeout=15)["content-type"].startswith("text/event-stream")

        commit = save(writer, TASK, {"priority": "high"}).json()["commit"]

        # Two frames, in no guaranteed order: the route announces the change on
        # its own coroutine while the pusher's thread hops onto the loop with
        # the landing, and a `file://` push is fast enough to win that race.
        frames = [seen.get(timeout=15)]
        try:
            frames.append(seen.get(timeout=15))
        except queue.Empty:
            pytest.fail(
                "the quiet day's landing was never announced; only the plan-changed frame arrived"
            )
        listener.join(timeout=15)

    by_kind = {("t" in frame): frame for frame in frames}
    # The plan-changed frame keeps `commit` and `changed` and has no
    # discriminator, so nothing already listening to it moves; the news keys ride
    # beside them.
    assert {k: by_kind[False][k] for k in ("commit", "changed")} == {
        "commit": commit,
        "changed": [TASK],
    }
    assert "t" not in by_kind[False]
    # The landed frame, whole. The quiet day sends the empty map and list
    # rather than omitting them, because the shape is the protocol.
    assert by_kind[True] == {"t": "landed", "landed": commit, "remapped": {}, "parked": []}


def test_the_banner_ignores_the_landed_frame_and_hands_it_to_the_page(client: TestClient):
    """`showMoved` assumed every frame on the stream was a plan change, so a
    typed frame would have popped "The plan changed." over pages the pusher had
    just confirmed rather than moved. The shell recognises the one frame that
    is its own — the bare `{commit, changed}` — and rebroadcasts the landed
    frame as an `openproj:landed` DOM event, because the table's marks and the
    editor's save state live in other scripts and this page has one EventSource.
    """
    from test_injection import run_js

    landed = {"t": "landed", "landed": "a" * 40, "remapped": {}, "parked": []}
    answer = run_js(
        client.get("/timeline").text,
        "(() => {"
        "  let heard = null;"
        "  addEventListener('openproj:landed', event => { heard = event.detail; });"
        f" source.onmessage({{data: JSON.stringify({json.dumps(landed)})}});"
        "  const quiet = moved.hidden;"
        "  source.onmessage({data: JSON.stringify({commit: 'b'.repeat(40), changed: []})});"
        "  return {quiet, afterAChange: moved.hidden, heard};"
        "})()",
        page=True,
    )

    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    assert answer["value"]["quiet"] is True, "the landed frame popped the banner"
    # The timeline, whose answer to any change is loud: the table redraws quietly now and
    # would not show the banner, which is the table's test to make and not this one's.
    assert answer["value"]["afterAChange"] is False, "a real change must still pop it"
    assert answer["value"]["heard"] == landed


def test_a_record_whose_filename_carries_a_slug_is_still_found(client: TestClient, repo_path: Path):
    """Filenames are `<id>--<slug>.md` and the slug drifts as titles are edited, so
    the path has to be looked up rather than reconstructed. Guessing `<id>.md`
    passes against a corpus nobody has ever renamed and fails against every real
    one — which is exactly how this shipped and then broke on first contact.
    """
    slugged = "tasks/task-d40000--a-title-someone-wrote.md"
    commit_directly(
        repo_path,
        {**SEED, slugged: SEED[PATH].replace(TASK, "task-d40000")},
        "add a record filed under its slug",
    )

    response = save(client, "task-d40000", {"priority": "high"})

    assert response.status_code == 200
    assert response.json()["outcome"] == "committed"
    assert "priority: high" in file_at(repo_path, response.json()["commit"], slugged)


def test_the_app_exposes_the_flag_that_ends_its_event_streams(repo_path: Path):
    """The runner sets this from uvicorn's own exit hook.

    uvicorn waits for in-flight requests and only then runs lifespan shutdown, so
    an event stream — a request that never ends by design — held Ctrl-C until the
    graceful timeout expired and the process died to a forced cancel. A signal
    handler installed by the app does not help either: uvicorn installs its own
    afterwards and replaces it. This flag is the seam, and a rename here without a
    matching one in `cli._serve` would quietly bring the hang back.
    """
    app = create_app(repo_path, auth="dev", secret=SECRET)

    assert hasattr(app.state, "closing")
    assert not app.state.closing.is_set()


def test_the_runner_sets_that_flag_when_it_is_told_to_exit(repo_path: Path):
    from openproj import cli

    app = create_app(repo_path, auth="dev", secret=SECRET)
    server = cli._exit_aware_server(app, host="127.0.0.1", port=0)
    server.handle_exit(15, None)

    assert app.state.closing.is_set()


# --- the timeline window is a URL -------------------------------------------


def test_a_timeline_view_is_a_link(client: TestClient):
    """Window and zoom live in the query string, so a view can be sent to somebody."""
    page = client.get("/timeline?from=2026-09-01&to=2026-09-30&zoom=14").text

    assert 'value="2026-09-01"' in page
    assert 'value="2026-09-30"' in page
    assert '<option value="14" selected>' in page


def test_a_nonsense_window_falls_back_instead_of_failing(client: TestClient):
    """These are typed as easily as picked, and a bookmark that 422s is a bug
    report about a URL somebody edited by hand."""
    for query in ("from=yesterday", "to=2026-13-01", "zoom=lots", "zoom=0", "from=x&to=y&zoom=z"):
        response = client.get(f"/timeline?{query}")
        assert response.status_code == 200, query
        assert "svg" in tags(response.text), query


def test_a_backwards_window_does_not_invert_the_drawing(client: TestClient):
    response = client.get("/timeline?from=2026-10-01&to=2026-01-01")

    assert response.status_code == 200
    assert 'width="-' not in response.text


def test_the_server_reads_the_same_config_the_cli_does(repo_path: Path):
    """The list was hardcoded here and had drifted: `people.yaml` was missing, so
    `known_people` was empty under `serve` and the roster check that rejects an
    unknown login was silently off in the browser while on in CI. Both now read
    `model.CONFIG_FILES`, so a fifth file cannot reach one and not the other."""
    from openproj import model
    from openproj.store import Store
    from openproj.web import _config_at

    store = Store(repo_path)
    served, unreadable = _config_at(store, store.head())

    assert set(model.CONFIG_FILES) == {
        "defaults.yaml",
        "cycles.yaml",
        "holidays.yaml",
        "people.yaml",
    }
    assert served.known_people == ["ann", "bo", "cy"]
    assert unreadable == []


# --- cycle records ----------------------------------------------------------


def test_a_cycle_is_created_and_then_updated_in_place(client: TestClient, repo_path: Path):
    """PUT, not PATCH: a roster is written in one sitting, and a name that is
    missing means somebody was taken off rather than left alone.

    `cooldown_weeks` went out of this payload and the three like it below. It is
    a `Config` field and never a cycle's, left over from when a cycle stored
    lengths rather than two dates; no page has sent it since, and the door now
    refuses a key no model declares — which is the whole point of the door, met
    by a test that was quietly writing a dead number into git.
    """
    base = git_head(repo_path)
    made = client.put(
        "/api/cycle/37",
        json={
            "base_commit": base,
            "fields": {
                "starts_on": "2026-08-17",
                "build_weeks": 4,
                "availability": {"ann": 0.5, "bo": 1.0},
            },
            "body": "## Goal\n\nShip it.\n",
        },
    )
    assert made.status_code == 200

    stored = file_at(repo_path, made.json()["commit"], "cycles/0037.md")
    assert "cycle: 37" in stored
    assert "ann: 0.5" in stored
    assert "Ship it." in stored

    smaller = client.put(
        "/api/cycle/37",
        json={
            "base_commit": made.json()["commit"],
            "fields": {"availability": {"ann": 0.5}},
            "body": None,
        },
    )
    assert smaller.status_code == 200
    assert "bo" not in file_at(repo_path, smaller.json()["commit"], "cycles/0037.md")


def test_a_cycle_the_server_could_not_read_back_is_never_committed(
    client: TestClient, repo_path: Path
):
    """Parsed before writing. A roster that fails to load would take every date on
    every page with it, and the file would already be in git."""
    before = git_head(repo_path)
    refused = client.put(
        "/api/cycle/37",
        json={
            "base_commit": before,
            "fields": {"starts_on": "2026-08-17", "availability": {"ann": "half"}},
            "body": None,
        },
    )

    assert refused.status_code == 422
    assert "availability of ann" in refused.json()["detail"]
    assert git_head(repo_path) == before


# Every one of these is one gesture away in the browser: clear the date box, or
# type a word into build weeks — `Number('six')` is NaN and `JSON.stringify`
# sends NaN as null. All three reached `parse_cycle_text` and raised an
# unhandled ValidationError, which is a 500 whose body is not even JSON: the
# page could not report it, and its Save never came back.
@pytest.mark.parametrize(
    "fields, says",
    [
        ({"starts_on": "", "reviews_on": "2026-09-14"}, "starts_on"),
        ({"starts_on": "17/08/2026"}, "starts_on"),
        ({"starts_on": None}, "starts_on"),
        ({"starts_on": "2026-08-17", "reviews_on": None}, "reviews_on"),
        ({"starts_on": "2026-08-17", "reviews_on": ""}, "reviews_on"),
        # As the boxes send them: what was typed, so the refusal can quote it.
        ({"starts_on": "2026-08-17", "reviews_on": "the 4th"}, "'the 4th'"),
        # A review meeting before its own betting table is a cycle with no build
        # in it: every bet in it overruns by definition and its capacity is zero.
        ({"starts_on": "2026-08-17", "reviews_on": "2026-08-10"}, "not after"),
        ({"starts_on": "2026-08-17", "availability": {"ann": "nan"}}, "'nan'"),
        # Nothing names the missing field, so the catch-all around the parse is
        # what has to answer: a new cycle written with a roster and no date.
        ({"availability": {"ann": 0.5}}, "starts_on"),
    ],
)
def test_a_cycle_field_the_record_cannot_hold_is_refused_not_raised(
    client: TestClient, repo_path: Path, fields: dict, says: str
):
    before = git_head(repo_path)
    refused = client.put(
        "/api/cycle/62", json={"base_commit": before, "fields": fields, "body": None}
    )

    assert refused.status_code == 422, refused.text
    detail = refused.json()["detail"]
    assert says in detail, detail
    # A refusal writes nothing, and a refusal a person can act on says which box.
    assert git_head(repo_path) == before
    assert "\n" not in detail and "pydantic" not in detail, "a sentence, not a stack trace"


# The same eleven a member can send to the endpoint beside the cycle one, which
# had no parse-before-write at all. `_reject_bad_types` names numbers, lists and
# one bool; none of these is any of those, so every one returned 200 and
# committed — after which `/`, `/detail/<id>` and `/api/index.json` all answered
# 500, for everybody, permanently. It is a commit on a protected main, so it
# cannot be force-pushed away, and the only repair is a second crafted PATCH
# against the poisoning commit's sha, which the 500ing pages will not give you.
# Not reachable through the shipped UI, which is not a mitigation: it needs one
# deliberate request from any signed-in member.
@pytest.mark.parametrize(
    "field, value",
    [
        ("owner", {"a": 1}),
        ("owner", ["a", "b"]),
        ("title", {"a": 1}),
        ("title", 5),
        ("start_date", ""),
        ("start_date", "six"),
        ("start_date", 7),
        ("tags", [None]),
        ("tags", [{"a": 1}]),
        ("parent", 3),
        ("created_schema_version", "x"),
    ],
)
def test_a_record_the_server_could_not_read_back_is_never_committed(
    client: TestClient, repo_path: Path, field: str, value: object
):
    """Parsed before writing, like the cycle beside it, and the pages prove it.

    A fresh repository per case — the fixture gives one — because the whole
    failure is that the bad value is *in git* afterwards, and a case that ran
    second in a poisoned repository could not tell a refusal from a repository
    that was already down.
    """
    before = git_head(repo_path)
    refused = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": before, "fields": {field: value}, "body": None},
    )

    assert refused.status_code == 422, refused.text
    detail = refused.json()["detail"]
    # Which field, in the words on the screen: `str(ValidationError)` is four
    # lines and a documentation URL, and a person cannot act on that.
    assert field.split(".")[0] in detail, detail
    assert "\n" not in detail and "pydantic" not in detail, "a sentence, not a stack trace"

    assert git_head(repo_path) == before, "the refusal committed anyway"
    for route in ("/", f"/detail/{TASK}", "/api/index.json", "/graph", "/timeline"):
        assert client.get(route).status_code == 200, route


def test_a_field_the_record_can_hold_is_still_written(client: TestClient, repo_path: Path):
    """The other half: the check must refuse what cannot be read back and nothing
    else. A date, a list of tags and a title all still save."""
    saved = save(client, TASK, {"title": "A title", "start_date": "2026-09-01", "tags": ["gpu"]})

    assert saved.status_code == 200, saved.text
    assert index_of(client)["plan"][TASK]["start_date"] == "2026-09-01"


def test_a_date_the_record_can_hold_is_written_in_the_spelling_the_corpus_uses(
    client: TestClient, repo_path: Path
):
    """The other half of the same check: what passes is normalised, so a date
    that arrives in the compact ISO spelling is not stored in a second one.
    Quoted, because ruamel quotes what would otherwise load as a date — which is
    how every cycle this API has ever written is stored."""
    made = client.put(
        "/api/cycle/63",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "20260817", "build_weeks": 4},
            "body": None,
        },
    )

    assert made.status_code == 200, made.text
    assert "starts_on: '2026-08-17'" in file_at(repo_path, made.json()["commit"], "cycles/0063.md")


def test_a_cycle_record_reaches_the_pages_it_is_for(client: TestClient, repo_path: Path):
    """The server loads `cycles/*.md` the same way the CLI does, so a record
    written through the API changes the dates the very next request."""
    base = git_head(repo_path)
    client.put(
        "/api/cycle/41",
        json={
            "base_commit": base,
            "fields": {"starts_on": "2026-11-02", "build_weeks": 4},
            "body": None,
        },
    )

    # Asked through the running server rather than by opening a second Store:
    # single-writer is enforced by a lock, so a second handle in the same process
    # is exactly the thing the lock exists to refuse.
    timeline = client.get("/timeline").text

    assert "cycle 41" in timeline


def test_the_cycle_page_shows_load_against_capacity(client: TestClient, repo_path: Path):
    """The number the team's own sheet does not have. Their HackMD records
    availability and staffing and never adds them up."""
    save(client, TASK, {"cycle": 37, "developers": ["ann"], "person_weeks": 3.0})
    client.put(
        "/api/cycle/37",
        json={
            "base_commit": git_head(repo_path),
            "fields": {
                "starts_on": "2026-08-17",
                "build_weeks": 4,
                "availability": {"ann": 0.25},
            },
            "body": None,
        },
    )
    page = client.get("/cycle/37").text

    assert "Cycle 37" in page
    assert "builds until" in page
    assert re.search(r'data-login="ann"', page)
    assert "Over capacity" in page, "ann holds more than a quarter of four weeks"


def test_a_carried_item_cannot_be_re_stamped_from_the_cycle_page(
    client: TestClient, repo_path: Path
):
    """D-C1: `cycle` says where a thing was BET. Re-stamping an in-progress item
    into the current cycle moves the deadline its overrun is measured against and
    silently forgives the slip — at exactly the moment the slip is happening."""
    # On the pitch, because that is where a bet is made: the task under it is
    # part of that bet and takes the cycle from it.
    save(client, PITCH, {"cycle": 36, "status": "in_progress", "start_date": "2026-07-01"})
    save(client, TASK, {"status": "in_progress", "start_date": "2026-07-01"})
    client.put(
        "/api/cycle/40",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2026-10-19", "build_weeks": 4},
            "body": None,
        },
    )
    page = client.get("/cycle/40").text
    # `[^>]*` between the id and the class, because the row carries the tree's
    # `data-rung` between them now — a task's connector, and empty on a bet. A
    # regex naming every attribute in the order they happen to be written stops
    # matching when one is added, and this one did it silently: it matched
    # nothing and the assertion below is the only reason anybody found out.
    rows = re.findall(
        r'<tr data-id="([^"]+)"[^>]*class="([^"]*)">.*?<input type="checkbox"'
        r' class="bet"([^>]*)>',
        page,
        re.S,
    )
    carried = [(i, attrs) for i, cls, attrs in rows if "carried" in cls]

    assert carried, "the fixture has in-progress work from an earlier cycle"
    for record_id, attrs in carried:
        assert "disabled" in attrs, record_id


def test_the_bet_table_wears_no_class_the_page_cannot_draw(client: TestClient):
    """It carried `class="table-scroll"` against a stylesheet that has never held
    the rule — a class doing nothing, which reads to the next person as a layout
    they must not disturb.

    Wiring it would have been worse than leaving it inert: every appetite,
    developers and reviewers box in this table opens a suggestion popup that
    `attachSuggest` inserts as the input's own next sibling, so an `overflow` on
    an ancestor cuts the list off against the bottom of the table on the last
    rows. A page that scrolls sideways is a nuisance; an autocomplete cut in half
    looks broken.
    """
    page = client.get("/cycle/37").text

    assert 'class="table-scroll"' not in page
    # The class still exists, on the one table with a sticky header to hold up.
    assert 'class="table-scroll carded"' in client.get("/table").text
    assert re.search(r'<input class="live wide" data-field="developers"[^>]*data-suggest', page), (
        "and this is the reason: the popups live inside the cells"
    )


def test_the_cycle_page_puts_the_forecast_next_to_the_capacity(client: TestClient):
    """A green bar beside a timeline running a month past the cycle is the failure
    that stops a room trusting the tool, and the two come from different
    subsystems. On one row they cannot quietly disagree."""
    page = client.get("/cycle/37").text

    assert "scheduled until" in page
    assert "<th>capacity</th>" in page


def test_only_the_named_are_in_a_cycle(client: TestClient, repo_path: Path):
    """Being on the roster is what being in the cycle means, so a name is added
    deliberately rather than appearing because somebody was assigned something —
    which would make the roster a report instead of a decision."""
    save(client, PITCH, {"cycle": 44})
    save(client, TASK, {"owner": "cy", "developers": ["cy"], "person_weeks": 1.0})
    client.put(
        "/api/cycle/44",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2026-12-14", "build_weeks": 4, "availability": {"ann": 1.0}},
            "body": None,
        },
    )
    page = client.get("/cycle/44").text
    roster = re.findall(r'<tr data-login="([^"]+)"', page)

    assert roster == ["ann"], "cy holds work here but was never named"
    strangers = re.search(r'id="strangers">(.*?)</p>', page, re.S).group(1)
    assert "cy" in strangers, "work counted here by somebody the cycle does not name"


def test_the_bet_lists_what_to_pick_up_before_what_is_running(client: TestClient, repo_path: Path):
    """Ready first, in progress after, by id inside each. What is already running
    is context at a betting table; what is ready is the question."""
    client.put(
        "/api/cycle/45",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-01-11", "build_weeks": 4},
            "body": None,
        },
    )
    page = client.get("/cycle/45").text
    rows = bet_rows(page)
    statuses = [status for _, _, status in rows]

    assert statuses, "the fixture has work to bet"
    assert set(statuses) <= {"ready", "in_progress"}
    assert statuses == sorted(statuses, key=["ready", "in_progress"].index)
    for status in ("ready", "in_progress"):
        ids = [i for i, _, s in rows if s == status]
        assert ids == sorted(ids)


def test_the_bet_table_names_a_status_in_the_colour_every_other_page_uses(
    client: TestClient, repo_path: Path
):
    """One ladder everywhere a status is named. The betting table said
    `in_progress` in the same ink as the title beside it, so the one column a
    room reads down was the one column with nothing to read down.

    It is a `<select>` here now rather than a `<span class="chip">`, because a
    betting table is filled in and a status is a closed set — and the rung's
    colour came with it. The shell generates `select.pick.st-X` from the same
    loop over `STATUSES` that generates `.chip.st-X`, so a rung added to the
    ladder cannot get a colour in one place and not the other."""
    client.put(
        "/api/cycle/46",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-02-08", "build_weeks": 4},
            "body": None,
        },
    )
    page = client.get("/cycle/46").text
    rows = bet_rows(page)

    assert rows
    for record_id, kind, status in rows:
        assert f'<span class="chip st-{status}">' in page, record_id
        assert f'<span class="chip kind-{kind}">' in page, record_id
        # The colour is generated, not written out here: the rule has to exist
        # for this rung or the class on the chip names nothing.
        assert f".chip.st-{status} {{" in page, f"{record_id}: no rule for st-{status}"
    assert "In progress" in page or "in_progress" not in [s for _, _, s in rows]
    assert ">in_progress<" not in page, "the identifier is the class, never the word"


def test_a_task_bet_on_its_own_leaves_its_pitch_for_the_project_and_is_a_bet(
    client: TestClient, repo_path: Path
):
    """jcanton, 2026-10-12: betting `task-46ea60` into cycle 39 out of
    `pitch-370004`, which was bet in an earlier one.

    The button stages two fields and Save sends them as one PATCH, so this is
    that PATCH, sent with what the button carries: where the markup says the
    task goes is read off the page and not written down here, and it has to be
    the pitch's project — out of the pitch, not out of the plan. Then the task
    is a bet of its own on the next page, ticked into this cycle, and the commit
    names both fields."""
    client.put(
        "/api/cycle/48",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-04-05", "build_weeks": 4},
            "body": None,
        },
    )
    page = client.get("/cycle/48").text
    button = re.search(
        rf'<tr data-id="{TASK}"[^>]*>.*?<button type="button" class="ownbet" '
        r'data-out="([^"]*)"\s+data-holder="([^"]*)"',
        page,
        re.S,
    )
    assert button, f"{TASK} sits under {PITCH} and has no Bet on its own"
    assert (button.group(1), button.group(2)) == (PROJECT, PITCH_TITLE)
    assert TASK not in [record_id for record_id, _, _ in bet_rows(page)]

    answer = save(client, TASK, {"parent": button.group(1), "cycle": 48})
    assert answer.status_code == 200, answer.text
    assert commit_at(repo_path, answer.json()["commit"]).message == f"{TASK}: parent, cycle"
    written = file_at(repo_path, answer.json()["commit"], PATH)
    assert "parent: proj-a10000" in written and "pitch-b20000" not in written

    page = client.get("/cycle/48").text
    assert TASK in [record_id for record_id, _, _ in bet_rows(page)], "it is not a bet of its own"
    tick = re.search(
        rf'<tr data-id="{TASK}"[^>]*>\s*<td><input type="checkbox" class="bet"[^>]*>', page
    )
    assert tick and "checked" in tick.group(0), "it is a bet, and not in this cycle"
    assert f'<tr data-id="{TASK}" data-rung=""' in page


def test_every_cycle_the_plan_names_is_on_the_index(client: TestClient, repo_path: Path):
    """F25. The index listed the cycles with a record, which are the ones somebody
    has already thought about. A cycle holding work and holding no record is the
    one worth finding, and it was the one the page left out."""
    client.put(
        "/api/cycle/47",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-03-08", "build_weeks": 4, "availability": {"ann": 1.0}},
            "body": None,
        },
    )
    save(client, PITCH, {"cycle": 48})
    save(client, TASK, {"owner": "bo", "developers": ["bo"], "person_weeks": 2.0})
    page = client.get("/cycles").text
    cards = re.findall(r'<h2><a href="/cycle/(\d+)">Cycle \d+</a></h2>', page)

    assert cards == ["48", "47"], "newest first, record or not"
    # 2.0: bo's two weeks. The half-week sibling task under the same pitch has an
    # owner and nobody assigned, so it charges nobody (2026-09-23). A cycle with
    # no record still says what it is holding, which is the whole reason it is on
    # this list.
    assert re.search(r">2\.0</b> weeks bet against\s+no roster", page), "48 holds work"


def test_a_cycle_card_says_the_bet_against_the_capacity(client: TestClient, repo_path: Path):
    """F25. `9.2 of 19.8 weeks bet` is the sentence the method turns on, and it
    was a fragment at the end of a bullet. The weeks counted are every week
    charged to the cycle, including work belonging to somebody the roster does
    not name — a cycle must never look emptier than it is."""
    client.put(
        "/api/cycle/49",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-04-05", "build_weeks": 4, "availability": {"ann": 0.5}},
            "body": None,
        },
    )
    save(client, PITCH, {"cycle": 49})
    save(client, TASK, {"owner": "cy", "developers": ["cy"], "person_weeks": 3.0})
    card = re.search(
        r'<li class="card([^"]*)">\s*<h2><a href="/cycle/49".*?</li>',
        client.get("/cycles").text,
        re.S,
    ).group(0)

    # cy's three weeks, although cy is not on the roster: betting the pitch bets
    # everything under it, which is what "the pitch is the unit of the bet" means
    # for a capacity sum. The half-week sibling is bo's to answer for and nobody's
    # to do — owner, no developers — so it charges nobody (2026-09-23).
    assert '<b class="num">3.0</b> of' in card, "cy is not on the roster and still counts"
    assert '<b class="num">2.0</b> weeks bet' in card, "ann at half of four weeks"
    assert re.search(r'<span class="bar"><span style="width: 100%">', card)
    assert card.startswith('<li class="card over">'), "3.0 bet against 2.0 of capacity"


def test_the_create_form_is_not_another_cycle_in_the_list(client: TestClient):
    """F26. Four inputs and a button that writes a file sat at the same level as
    the list above them, with nothing between the two saying which was which."""
    page = client.get("/cycles").text

    assert '<section id="create">' in page
    assert "<h2>Start a cycle</h2>" in page
    assert "#create { border-top: 1px solid var(--line);" in page
    assert page.index('id="start"') > page.index('id="reviews"'), (
        "F15: the button follows the fields it commits"
    )


def test_the_proposal_ignores_a_cycle_that_only_a_record_mentions(
    client: TestClient, repo_path: Path
):
    """A cycle number on a record is not a decision about when the next cycle
    starts, and the listing above this form actively invites betting into one that
    has no record.

    Unioning `record.cycle` into the proposal made one such bet push the number
    past the last real cycle — and the number it landed on has no dates behind it,
    so the last cycle's end date was thrown away and the form offered "starts
    today". The listing still shows the bet cycle; only the proposal ignores it.
    """
    client.put(
        "/api/cycle/12",
        json={
            "base_commit": git_head(repo_path),
            "fields": {
                "starts_on": "2027-01-04",
                "build_weeks": 4,
                "availability": {"ann": 1.0},
            },
            "body": None,
        },
    )
    save(client, TASK, {"cycle": 40})  # bet into a cycle nobody has written down
    page = client.get("/cycles").text

    assert '<input id="number" class="field" type="number" value="13"' in page, (
        "after the last real one"
    )
    # 2027-01-04 plus four build weeks and two of cool-down ends 2027-02-14.
    assert '<input id="starts" class="field" type="date" value="2027-02-15"' in page, (
        "the day the last recorded cycle ends, not today"
    )

    assert '<a href="/cycle/40">Cycle 40</a>' in page, "the listing still names it"


def test_starting_a_cycle_asks_before_it_writes(client: TestClient):
    """F26. Starting a cycle writes a file and moves every date on every page
    that reads it, off one click beside four inputs somebody was just typing in."""
    page = client.get("/cycles").text
    reveal = re.search(r"START\.onclick = \(\) => \{.*?\n\};", page, re.S).group(0)
    commit = re.search(
        r"document\.getElementById\('yes'\)\.onclick = async \(\) => \{"
        r".*?\n\};",
        page,
        re.S,
    ).group(0)

    assert "fetch(" not in reveal, "the first click asks, it does not write"
    assert "CONFIRM.hidden = false;" in reveal
    assert "confirm-name" in reveal, "the question names the cycle being started"
    assert "fetch(`/api/cycle/${number}`" in commit
    assert "document.getElementById('no').onclick" in page, "and a way to say no"


def test_the_glyph_that_takes_somebody_out_of_a_cycle_says_so_and_asks(
    client: TestClient, repo_path: Path
):
    """F26. An unlabelled bin next to the availability field, one click from
    removing a person and their capacity with them."""
    client.put(
        "/api/cycle/51",
        json={
            "base_commit": git_head(repo_path),
            "fields": {
                "starts_on": "2027-07-05",
                "build_weeks": 4,
                "availability": {"ann": 1.0, "bo": 0.5},
            },
            "body": None,
        },
    )
    page = client.get("/cycle/51").text
    rows = re.findall(r'<tr data-login="([^"]+)"', page)

    assert rows == ["ann", "bo"]
    for login in rows:
        assert f'aria-label="Take {login} out of this cycle"' in page
        assert f'aria-label="{login} availability"' in page
    dropcell = re.search(r'<td class="dropcell">.*?</td>', page, re.S).group(0)
    assert 'class="confirm" hidden>' in dropcell
    assert 'class="yes">yes</button>' in dropcell and 'class="no">no</button>' in dropcell
    # The row the add box builds is a second copy of the same cell, and a copy
    # that drifts is a row whose only destructive control loses its name.
    minted = re.search(r"function dropCell\(login\) \{.*?\n\}", page, re.S).group(0)
    # `${who}` and not `${login}`: the name is escaped once at the top of the
    # function, because a login is typed and this cell is markup.
    assert "const who = esc(login);" in minted
    assert 'aria-label="Take ${who} out of this cycle"' in minted
    assert 'class="confirm" hidden>' in minted


def test_the_save_button_is_in_reach_of_the_whole_betting_table(client: TestClient):
    """One Save for this page, at the top of it, where the detail page and the
    create form keep theirs — jcanton, 2026-08-20, "consistency!".

    F15's argument was that every commit action here sat ABOVE the form it
    commits, a screen away from the row being argued about, and it moved this one
    to the foot. What that bought was reach, and the sticky it shipped in the same
    commit is what delivers reach: this page is one record and one Save, and a bar
    that never leaves the window is a screen away from nothing.

    It had stopped being either. `#commitbar { top: 0; bottom: auto }` was written
    for the detail page and put in `_DETAIL_STYLE`, which this page loads, so the
    bar lost `bottom: 0` while staying last in the markup — measured in Chrome at
    1400x900, 1113px down a 1206px page, on screen from nowhere at the top of it,
    with this test green because it only ever asked about markup order.

    So the coordinate is gone and what it stood for is asked instead: the bar is
    sticky, and it is ahead of the three things a person edits here rather than
    behind all of them.

    The pixels are asked once, on the create page, in
    `test_the_create_button_is_reachable_from_anywhere_in_the_form`. All four bars
    resolve to the same declaration in the same shell rule now — which
    `tests/test_cascade.py::test_every_commit_bar_sticks_to_the_same_edge_and_one_
    rule_decides_it` establishes by name, per page — so a second Chrome run here
    would be measuring the same declaration through a different page. What is
    left over that a browser would have caught, and that this asks instead, is
    where the markup puts the bar.
    """
    page = client.get("/cycle/37").text

    assert page.index('id="commitbar"') < page.index('<form id="setup"')
    assert page.index('id="commitbar"') < page.index('<table id="bets"')
    assert page.index('id="commitbar"') < page.index('id="notes"')
    assert "position: sticky; top: 0; bottom: auto;" in page, "and stays in reach"


def test_the_cycle_page_says_what_is_unsaved_and_that_a_save_landed(client: TestClient):
    """F5. One save model for the page, said out loud: the bar names what is
    unsaved, and the receipt survives the reload that proves it landed."""
    page = client.get("/cycle/37").text
    mark = re.search(r"function mark\(\) \{.*?\n\}", page, re.S).group(0)
    click = re.search(r"SAVE\.onclick = async \(\) => \{.*?\n\};", page, re.S).group(0)

    assert '<span id="unsaved">Nothing to save</span>' in page
    assert 'id="state" role="status"' in page, "a receipt nobody is told about"
    assert "UNSAVED.textContent" in mark and "BAR.classList.toggle('dirty'" in mark
    # Through the shell's one door onto a browser store, not the property: the
    # guard for a store that throws is written there and nowhere else now.
    assert "forThisTab.set(RECEIPT" in click
    assert "forThisTab.get(RECEIPT)" in page
    assert re.search(r"receipt = `\$\{quiet \? 'Autosaved' : 'Saved'\}", page), (
        "the two-minute autosave confirms in the same place as the button"
    )


def test_the_unsaved_count_and_the_receipt_count_the_same_thing(client: TestClient):
    """ "2 unsaved changes" and then "Saved 1 change" about the same two edits.

    `mark()` counted fields and `flush()` counted commits, and two fields on one
    row is one commit. F5 is about a save you can believe, and that number is the
    whole of the claim: a receipt you have to reconcile against the counter that
    preceded it is a receipt nobody reads twice.
    """
    page = client.get("/cycle/37").text
    mark = re.search(r"function mark\(\) \{.*?\n\}", page, re.S).group(0)
    flush = re.search(r"async function flush\(quiet\) \{.*?\n\}", page, re.S).group(0)

    # Both sides count one edit per field, the roster as one, and the notes as one.
    # The setup PUT carries the roster and the notes together, so a save that
    # changed both is two edits before it and two after it.
    assert "for (const fields of PENDING.values()) edits += Object.keys(fields).length;" in mark
    assert "saved += Object.keys(fields).length;" in flush
    # Three flags now: the goal became a field of its own, above the betting
    # table, and an unsaved goal has to be counted like an unsaved roster or the
    # bar says "nothing to save" over an edit.
    assert (
        "let edits = (ROSTER_DIRTY ? 1 : 0) + (NOTES_DIRTY ? 1 : 0) + (GOAL_DIRTY ? 1 : 0);" in mark
    )
    assert (
        "const edits = (ROSTER_DIRTY ? 1 : 0) + (NOTES_DIRTY ? 1 : 0) + (GOAL_DIRTY ? 1 : 0);"
        in flush
    )
    assert "saved += edits;" in flush
    # The one thing that must never come back: a per-commit tally in the receipt.
    assert "saved += 1;" not in flush, "one write can still be two edits"

    # And the two sentences are built from the same unit either side of the save.
    assert re.search(r"\$\{edits\} unsaved change\$\{edits === 1 \? '' : 's'\}", mark)
    assert re.search(r"\$\{saved\} change\$\{saved === 1 \? '' : 's'\}", flush)


def test_a_cycle_with_no_record_is_a_form_and_says_so(client: TestClient):
    """F25 links here for every cycle the plan names, so a cycle nobody has
    written down yet has to be worth arriving at: the team list seeds the roster,
    because an empty table beside an add box is a form nobody can tell is
    working."""
    page = client.get("/cycle/37").text
    roster = re.findall(r'<tr data-login="([^"]+)"', page)

    assert "No record yet" in page
    assert "the record Save would write" in page
    assert roster == ["ann", "bo", "cy"], "config/people.yaml, sorted"


# --- images -----------------------------------------------------------------

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mNk+M+AFzCOKhhVMKoA"
    "AI5CA/8Ehl9pAAAAAElFTkSuQmCC"
)


def upload(client: TestClient, data: bytes, kind: str = "image/png"):
    return client.post("/api/asset", content=data, headers={"content-type": kind})


def test_an_uploaded_image_is_named_by_its_contents(client: TestClient, repo_path: Path):
    """Content-addressed, so the same file twice is the same path and the second
    upload writes nothing. It is also why an asset needs none of the write path's
    machinery: it is never edited, so no conflict can exist."""
    first = upload(client, PNG)
    before = git_head(repo_path)
    second = upload(client, PNG)

    assert first.status_code == 200
    assert first.json()["fresh"] is True
    assert re.fullmatch(r"assets/[0-9a-f]{16}\.png", first.json()["path"])
    assert second.json()["path"] == first.json()["path"]
    assert second.json()["fresh"] is False
    assert git_head(repo_path) == before, "an identical upload writes nothing"

    # The sha comes back to the uploader as well as going out to the stream. The
    # shell's banner suppresses news of a commit this tab made, and it can only do
    # that if the request that made it says which commit that was — an upload that
    # only announced popped "The plan changed." over the paste that caused it.
    assert first.json()["commit"] == git_head(repo_path)


def test_an_uploaded_image_comes_back_byte_for_byte(client: TestClient):
    path = upload(client, PNG).json()["path"]
    served = client.get(f"/{path}")

    assert served.status_code == 200
    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert "immutable" in served.headers["cache-control"], "the name is the hash"


def test_the_upload_route_takes_images_and_nothing_else(client: TestClient):
    """No SVG in particular: it is a document that can carry script, and these are
    served from the same origin as the editor."""
    assert upload(client, PNG, "image/svg+xml").status_code == 415
    assert upload(client, b"#!/bin/sh\n", "text/x-shellscript").status_code == 415
    assert upload(client, b"", "image/png").status_code == 422
    assert upload(client, b"\x89PNG" + b"x" * (3 * 1024 * 1024)).status_code == 413


def test_an_asset_name_that_is_not_a_hash_never_becomes_a_path(client: TestClient):
    for name in ("../config/defaults.yaml", "..%2Fconfig", "nope.png", "abc.exe"):
        assert client.get(f"/assets/{name}").status_code == 404, name


def test_the_static_route_serves_only_the_allowlisted_name(client: TestClient):
    """`GET /static/{name}` did not exist before the Excalidraw bundle needed
    something to answer `fetch('/static/excalidraw.js')`. The route is an
    allowlist rather than a directory listing, so this checks both directions:
    the one name on it is served, correctly, and a file that is genuinely
    sitting in `static/` — `ace.js`, vendored and checksummed the same as
    `excalidraw.js` — is still refused for not being the one name that is."""
    from openproj.render import _static_dir

    response = client.get("/static/excalidraw.js")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/javascript"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.content == (_static_dir() / "excalidraw.js").read_bytes()

    for name in ("ace.js", "VENDOR.md", "SHA256SUMS", "nope.js"):
        assert client.get(f"/static/{name}").status_code == 404, name


def test_a_static_name_that_is_not_the_allowlisted_one_never_becomes_a_path(
    client: TestClient,
):
    """The same shape as the asset route's own test, for the same reason: the
    writable surface is closed by construction and the readable one this route
    adds has to be too. None of these ever reach `vendor._static_dir()` — they
    fail the dict lookup before any path is built at all."""
    # A bare ".." is not in this list: httpx's own URL normalization resolves
    # `/static/..` down to `/` before the request leaves the client, the same
    # dot-segment removal any browser does, so it never reaches this route at
    # all. `%2e%2e` is the same two characters, percent-encoded, which survives
    # that normalization and lets the *server's* own handling of a literal
    # ".." be the thing under test rather than an artifact of the client.
    for name in ("../config/defaults.yaml", "..%2Fconfig", "%2e%2e", "sub/excalidraw.js"):
        assert client.get(f"/static/{name}").status_code == 404, name


def test_a_stored_image_is_drawn_and_a_remote_one_is_not(client: TestClient):
    """A remote image would make the page fetch from the network, which is what
    inlining every library was for. One in the repository travels with the clone
    and is served from this origin."""
    path = upload(client, PNG).json()["path"]
    save(client, TASK, {}, body=f"![a]({path})\n\n![b](https://example.com/b.png)\n")
    page = client.get(f"/detail/{TASK}").text

    assert f'<img src="/{path}"' in page
    assert "https://example.com/b.png" in page
    assert '<img src="https://example.com' not in page


def test_the_preview_shows_what_the_page_will_show(client: TestClient):
    """One transform, used by both. Written twice, the preview drew an uploaded
    image against the current URL — so a figure that renders on `/detail/task-x`
    was a broken image in the preview of that same document, which is the one
    place somebody checks it before saving. PR references were missing there too.
    """
    path = upload(client, PNG).json()["path"]
    body = f"![a]({path})\n\n![b](https://example.com/b.png)\n\nSee kilnlab/kiln4py#2318.\n"

    save(client, TASK, {}, body=body)
    previewed = client.post("/api/preview", json={"body": body}).json()["html"]
    stored = client.get(f"/detail/{TASK}").text

    assert f'<img src="/{path}"' in previewed
    assert f'<img src="/{path}"' in stored
    assert '<a href="https://example.com/b.png">b (external image)</a>' in previewed
    assert "https://github.com/kilnlab/kiln4py/pull/2318" in previewed


# --- drawings -----------------------------------------------------------------


def test_a_drawing_is_served_with_an_etag_and_not_as_immutable(client: TestClient):
    """The asset route's `immutable` is justified by the name being the hash of
    the contents, which is exactly what stops being true for a drawing."""
    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"})
    assert made.status_code == 200
    path = made.json()["path"]

    got = client.get("/" + path)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("image/png")
    assert "immutable" not in got.headers["cache-control"]
    assert got.headers["cache-control"] == "no-cache"
    assert got.headers["etag"] == f'"{made.json()["etag"]}"'

    again = client.get("/" + path, headers={"if-none-match": got.headers["etag"]})
    assert again.status_code == 304


def test_a_drawing_id_that_is_not_one_is_not_served(client: TestClient):
    for name in (
        "notadrawing.png",
        "draw-a1b2c3.svg",
        "draw-a1b2c.png",
        "../assets/0123456789abcdef.png",
    ):
        assert client.get(f"/drawings/{name}").status_code == 404, name


def test_the_drawing_door_takes_png_and_nothing_else(client: TestClient):
    """`IMAGE_TYPES` is untouched, so `web.py`'s deliberate SVG refusal is
    neither reversed nor widened — this door is narrower, not wider."""
    for kind in ("image/jpeg", "image/svg+xml", "text/plain"):
        sent = client.post("/api/drawing", content=PNG, headers={"content-type": kind})
        assert sent.status_code == 415, kind


def test_a_drawing_that_is_not_a_png_is_refused_whatever_the_header_says(client: TestClient):
    sent = client.post("/api/drawing", content=b"GIF89a", headers={"content-type": "image/png"})
    assert sent.status_code == 422


def test_a_drawing_over_the_ceiling_is_refused(client: TestClient):
    from openproj.web import MAX_ASSET_BYTES

    fat = b"\x89PNG\r\n\x1a\n" + b"x" * MAX_ASSET_BYTES
    sent = client.post("/api/drawing", content=fat, headers={"content-type": "image/png"})
    assert sent.status_code == 413


def test_saving_a_drawing_against_a_stale_etag_is_refused(client: TestClient):
    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"}).json()
    client.put(
        f"/api/drawing/{made['id']}",
        content=PNG + b"theirs",
        headers={"content-type": "image/png", "if-match": f'"{made["etag"]}"'},
    )

    mine = client.put(
        f"/api/drawing/{made['id']}",
        content=PNG + b"mine",
        headers={"content-type": "image/png", "if-match": f'"{made["etag"]}"'},
    )
    assert mine.status_code == 409
    assert "somebody changed this drawing while you had it open" in mine.text


def test_a_drawing_save_without_if_match_is_refused(client: TestClient):
    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"}).json()
    sent = client.put(
        f"/api/drawing/{made['id']}",
        content=PNG + b"x",
        headers={"content-type": "image/png"},
    )
    assert sent.status_code == 428


def test_a_drawing_save_lands_and_serves_the_new_bytes(client: TestClient, repo_path: Path):
    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"}).json()
    before = git_head(repo_path)

    edited = PNG + b"more strokes"
    saved = client.put(
        f"/api/drawing/{made['id']}",
        content=edited,
        headers={"content-type": "image/png", "if-match": f'"{made["etag"]}"'},
    )
    assert saved.status_code == 200
    assert saved.json()["etag"] != made["etag"]
    assert git_head(repo_path) != before

    served = client.get("/" + made["path"])
    assert served.content == edited
    assert served.headers["etag"] == f'"{saved.json()["etag"]}"'


@pytest.mark.parametrize("again", [False, True], ids=["drawn", "redrawn"])
def test_a_drawing_names_the_commit_it_made_and_not_the_head_after_it(
    client: TestClient, repo_path: Path, monkeypatch: pytest.MonkeyPatch, again: bool
):
    """The routes read `store.head()` after the write, so a save landing in between
    gave the drawing's news the other save's sha: a tab read that frame as a gap,
    and the catch-up it asked for carried no drawing to re-stamp."""
    from openproj.store import Store

    made = client.post("/api/drawing", content=PNG, headers={"content-type": "image/png"}).json()
    real = Store.put_drawing

    def raced(self, *args, **kwargs):
        written = real(self, *args, **kwargs)
        commit_directly(repo_path, SEED, "somebody else's save, a moment later")
        return written

    monkeypatch.setattr(Store, "put_drawing", raced)
    if again:
        answer = client.put(
            f"/api/drawing/{made['id']}",
            content=PNG + b"more strokes",
            headers={"content-type": "image/png", "if-match": f'"{made["etag"]}"'},
        ).json()
    else:
        answer = client.post(
            "/api/drawing", content=PNG, headers={"content-type": "image/png"}
        ).json()

    assert answer["commit"] != git_head(repo_path), "the drawing was named by the head after it"
    drawn = [one.name for one in commit_at(repo_path, answer["commit"]).tree["drawings"]]
    assert f"{answer['id']}.png" in drawn, "the commit named is not the one holding the drawing"


def test_an_upload_names_the_commit_it_made_and_not_the_head_after_it(
    client: TestClient, repo_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The drawing routes' defect, left behind in the image route: a save landing
    between the upload and its news gave the news the other save's sha, so the
    uploading tab took that save for its own and stayed behind it."""
    from openproj.store import Store

    real = Store.put_asset

    def raced(self, *args, **kwargs):
        stored = real(self, *args, **kwargs)
        commit_directly(repo_path, SEED, "somebody else's save, a moment later")
        return stored

    monkeypatch.setattr(Store, "put_asset", raced)
    answer = upload(client, PNG).json()

    assert answer["fresh"]
    assert answer["commit"] != git_head(repo_path), "the upload was named by the head after it"
    stored = [one.name for one in commit_at(repo_path, answer["commit"]).tree["assets"]]
    assert answer["path"].removeprefix("assets/") in stored, "the commit named is not the upload"


# A reference in prose, the same reference already inside a link, and one inside
# a code span. The middle one is the defect: the substitution ran over
# markdown-it's finished HTML with no idea what it was inside, so the reference
# in the `href` was linked again — an anchor nested in an attribute, which a
# tokeniser turns into one anchor wearing junk valueless attributes. The third is
# the same blindness the other way: backticks mean "do not interpret this".
PR_CONTEXTS = (
    "Bare: kilnlab/kiln4py#2318.\n\n"
    "[a pr link](https://github.com/org/repo#12)\n\n"
    "In code: `org/repo#9`.\n"
)


def test_a_pr_reference_is_linked_in_prose_and_left_alone_everywhere_else(client: TestClient):
    """Broken markup on the detail page, the static export and the preview alike,
    and it broke the benign page as much as the hostile one — which is why a
    hostile-versus-benign census could not see it."""
    save(client, TASK, {}, body=PR_CONTEXTS)
    previewed = client.post("/api/preview", json={"body": PR_CONTEXTS}).json()["html"]
    stored = client.get(f"/detail/{TASK}").text

    for where, html in (("preview", previewed), ("detail", stored)):
        assert (
            '<a href="https://github.com/kilnlab/kiln4py/pull/2318">'
            "kilnlab/kiln4py#2318</a>" in html
        )
        # Byte for byte: this anchor exists in one piece only if nothing linked
        # the reference sitting inside its own href.
        assert '<a href="https://github.com/org/repo#12">a pr link</a>' in html, where
        assert "<code>org/repo#9</code>" in html, where
    # The whole preview is one body, so its anchors can be counted: two links
    # written by the document, and nothing else.
    assert previewed.count("<a ") == 2, previewed


def test_the_preview_renders_with_the_page_s_own_markdown(client: TestClient):
    """It built a second MarkdownIt, and the second one disagreed with `_MD` about
    tables: they were not enabled, so a table previewed as a wall of pipes and
    rendered as a table once saved. Preview is the one place somebody
    checks a document before committing it; a preview that is wrong about the page
    is worse than no preview.
    """
    body = "# Bubble\n\n| field | weeks |\n|---|---|\n| appetite | 6 |\n"

    previewed = client.post("/api/preview", json={"body": body, "title": "Bubble"}).json()["html"]

    tables = [e for e in elements(previewed) if e.tag == "table"]
    assert tables, "the same tables the saved page renders"
    # The page keeps a heading that repeats the title, and so does the preview
    assert "Bubble" in [e.text for e in elements(previewed) if e.tag == "h1"]


def test_both_editors_ask_for_the_preview_in_one_place(client: TestClient):
    """It used to be two copies of one line, one per page, which is why this test
    loops. It is one now — the live preview is a single block both pages emit —
    so the loop asks that both still carry it and that neither has grown a second
    copy to disagree with the first."""
    for page in (client.get(f"/detail/{TASK}").text, client.get("/new?kind=pitch").text):
        asked = "JSON.stringify({body: SURFACE.text(), record})"
        assert page.count(asked) == 1
        # And the same string is what goes on the wire, rather than being rebuilt
        # from the two fields a second time: it is the request body and the "has
        # anything changed since the pane was drawn" comparison at once.
        assert "body: want, signal: previewFlight.signal," in page


def test_the_preview_still_refuses_html(client: TestClient):
    """The rewrite runs after markdown, on markdown's own output — it must not
    become a way to get a tag past the renderer."""
    smuggled = client.post(
        "/api/preview",
        json={"body": '<script>alert(1)</script>\n\n<img src="assets/deadbeefdeadbeef.png">\n'},
    ).json()["html"]

    assert "script" not in tags(smuggled)
    assert "img" not in tags(smuggled)


def test_every_control_on_the_cycle_page_has_a_name(client: TestClient):
    """The three boxes that decide when a cycle runs sat under `<dt>`s, and the
    betting table is four hundred boxes named by a column header a reader who
    lands on one of them never passed through.

    A row's controls are named after the row, not the column: "appetite" without
    "for what" is not a name.
    """
    page = client.get("/cycle/37").text
    setup = re.search(r'<form id="setup".*?</form>', page, re.S).group(0)

    for field, word in (("starts_on", "Starts on"), ("reviews_on", "Review meeting")):
        assert f'<label for="{field}">{word}</label>' in setup, field
        assert re.search(rf'<input[^>]*\bid="{field}"', setup), field
    # And the two dates below them are worked out rather than typed, so they have
    # no control to name — a `<label for>` pointing at nothing is a name a reader
    # is promised and cannot reach.
    for derived in ("Builds until", "Cool-down ends"):
        assert f'<dt class="derived">{derived}</dt>' in setup, derived
    assert "label" not in tags(setup.split("Builds until")[1])
    assert '<label for="joining"' in page and 'id="joining"' in page

    # This table's rows and no other's. The page draws three tables and two of
    # them carry `<tr data-id=`; the delivered block's rows have a title and none
    # of the controls named below, so a regex over the whole page was asking the
    # wrong table for a name it never promised.
    bets = re.search(r'<table id="bets".*?<tbody>(.*?)</tbody>', page, re.S).group(1)
    rows = re.findall(r'<tr data-id="[^"]+".*?</tr>', bets, re.S)
    assert rows, "the corpus offers nothing to bet"
    for row in rows:
        title = re.search(r'<a href="[^"]*">([^<]+)</a>', row).group(1)
        # Only where there is a tick to name. A task is drawn under the bet it is
        # part of and has none — the cycle is stamped on the bet — so demanding
        # this label of every row would be demanding a name for a control that is
        # deliberately not there.
        if '<input type="checkbox"' in row:
            assert f'aria-label="Bet {title} into cycle 37"' in row, title
        assert f'aria-label="{title} appetite in weeks"' in row, title
        assert f'aria-label="{title} developers"' in row, title
        assert f'aria-label="{title} reviewers"' in row, title

    # Every control on the page is named one way or the other. A checkbox with no
    # label and no aria-label is a checkbox announced as "checkbox". The style and
    # script blocks come out first: both of them talk *about* `<input type=date>`.
    markup = re.sub(r"<(style|script)\b.*?</\1>", "", page, flags=re.S)
    for tag in re.findall(r"<(?:input|select|textarea)[^>]*>", markup):
        if 'type="hidden"' in tag:
            continue
        named = "aria-label=" in tag or re.search(r'\bid="([^"]+)"', tag)
        assert named, tag
        if "aria-label=" not in tag:
            control_id = re.search(r'\bid="([^"]+)"', tag).group(1)
            assert f'<label for="{control_id}"' in page, tag


def test_a_receipt_the_cycle_page_draws_is_a_receipt_it_announces(client: TestClient):
    """The bar said "Saved 3 changes" and nothing said it out loud. `say` goes
    through the shell's region, which puts it in `#state` as well — so the
    sentence is drawn in the same place and announced for the first time."""
    page = client.get("/cycle/37").text

    assert "function say(message) { announce(message); }" in page
    assert "STATE.textContent" not in page, "the direct write this replaced"
    assert 'id="state" role="status"' in page


def test_a_committed_parent_that_names_nothing_leaves_every_page_readable(
    client: TestClient, repo_path: Path
):
    """`parent` is a `str`, so a well-formed id nobody wrote a file for parses.

    Which is the whole point: the write path's parse-before-write refusal asks
    whether the *record* reads back, and this record does. What did not read back
    was the *plan* — `build_index` walked the parent chain and indexed a link
    that is not there — so a PATCH any signed-in member can send returned 200,
    committed, and then answered 500 on `/`, `/detail/<id>`, `/graph`,
    `/timeline`, `/people` and `/api/index.json` for everybody, on every read.
    Branch protection means that commit cannot be force-pushed away, and the
    500ing pages will not hand you the sha to craft the repair against.

    A dangling parent is deliberately not a validation problem (see the `task()`
    helper in `test_validate`), so the requirement is not that the write is
    refused — it is that the plan still renders afterwards.
    """
    head = client.get("/healthz").json()["head"]

    saved = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": head, "fields": {"parent": "proj-ffffff"}},
    )
    assert saved.status_code == 200, saved.text

    # In git, not in the answer: the point is that the value really did land.
    written = (
        pygit2.Repository(str(repo_path))
        .revparse_single(f"{saved.json()['commit']}:{PATH}")
        .data.decode()
    )
    assert "parent: proj-ffffff" in written

    for route in ("/", f"/detail/{TASK}", "/api/index.json", "/graph", "/timeline", "/people"):
        assert client.get(route).status_code == 200, route


def test_a_committed_size_larger_than_the_calendar_leaves_every_page_readable(client: TestClient):
    """The same shape, through the scheduler instead of the index.

    `person_weeks: 1000000` parses, commits, and then `working_days_after` walked
    a day at a time until `timedelta` went past year 9999 and raised. Same blast
    radius as the dangling parent, same permanence, and no rule refuses the value.
    """
    head = client.get("/healthz").json()["head"]

    saved = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": head, "fields": {"person_weeks": 1_000_000.0}},
    )
    assert saved.status_code == 200, saved.text

    for route in ("/", f"/detail/{TASK}", "/api/index.json", "/graph", "/timeline", "/people"):
        assert client.get(route).status_code == 200, route


def test_a_cycle_longer_than_the_calendar_is_refused_and_writes_nothing(
    client: TestClient, repo_path: Path
):
    """`build_weeks: 500000` — three keystrokes into the Cycles form's own box,
    which had no bound at all — committed, and then `Cycle.ends_on` raised
    OverflowError while the config was still being assembled. That is before any
    rule has looked at the record, so nine routes answered 500 and `/healthz`
    alone survived, permanently, on a branch whose protection means the commit
    cannot be force-pushed away.

    The length is a pair of dates now and the same hazard arrives through them, so
    the bound moved with them. Refused where the route already refuses a word for
    a number, and the refusal quotes the value: a 422 that will not say what was
    wrong is a form nobody can correct.
    """
    base = head(client)

    refused = client.put(
        "/api/cycle/38",
        json={
            "base_commit": base,
            "fields": {"starts_on": "2026-09-01", "reviews_on": "9999-12-31"},
        },
    )

    assert refused.status_code == 422
    assert "not a cycle" in refused.json()["detail"]
    assert "520" in refused.json()["detail"], "and says what it will hold"
    assert head(client) == base, "a refused write leaves HEAD where it was"
    # In git, not in the answer: a 422 that still wrote the file is the failure.
    tree = pygit2.Repository(str(repo_path)).revparse_single("HEAD^{tree}")
    assert "cycles" not in [entry.name for entry in tree]


def test_a_cycle_record_longer_than_the_calendar_leaves_every_page_readable(
    client: TestClient, repo_path: Path
):
    """The file somebody wrote in git, which never passed the route.

    "Edit it in git if you prefer" is the promise, so the door check cannot be
    the only guard: a hand-written record still has to cost that cycle's dates
    rather than every page.
    """
    record = "---\ncycle: 38\nstarts_on: 2026-09-01\nbuild_weeks: 500000\n---\n"
    commit_directly(repo_path, SEED | {"cycles/0038.md": record}, "a cycle nobody could mean")

    for route in ("/", "/detail", "/api/index.json", "/graph", "/timeline", "/people", "/cycles"):
        assert client.get(route).status_code == 200, route


def test_a_done_date_at_the_end_of_the_calendar_leaves_a_timeline_you_can_open(client: TestClient):
    """`31/12/9999` into the detail page's "Start date": committed, and
    `/timeline` answered 500 for good.

    Worse than the cycle above in one way — `openproj check` reported "0
    blockers, 0 warnings" and `openproj render` wrote no files at all, so both
    of the tools you would reach for to diagnose it were silent or dead.

    A 200 is not the whole claim: left to itself the plot draws every day
    between here and the year 9999 and comes out fourteen megabytes wide, which
    is a hung tab rather than a page. So the timeline is measured, not just
    fetched.
    """
    base = head(client)

    saved = client.patch(
        f"/api/record/{DONE}", json={"base_commit": base, "fields": {"start_date": "9999-12-31"}}
    )
    assert saved.status_code == 200, saved.text

    for route in ("/", f"/detail/{DONE}", "/api/index.json", "/graph", "/timeline", "/people"):
        assert client.get(route).status_code == 200, route
    timeline = client.get("/timeline").text
    assert len(timeline) < 1_000_000, f"{len(timeline)} bytes is not a page"
    assert len(re.findall(r'<text class="month-label"', timeline)) < 600


@pytest.mark.parametrize("size", [float("inf"), float("nan")])
def test_a_size_that_is_not_a_number_is_refused_at_both_doors(client: TestClient, size: float):
    """`Infinity` and `NaN` are valid JSON to Python's parser, so they arrive as
    ordinary floats and passed every type check on the way in. `person_weeks:
    Infinity` committed, and then `math.ceil` raised inside the scheduler's own
    end-of-calendar guard — the guard was the thing that fell over.

    Both doors, because `create` had no type check at all: a closed writable
    surface is only closed if both ways in are.
    """
    base = head(client)
    # `content`, not `json`: the standard encoder refuses these two, and the
    # point is that Python's *decoder* accepts them, so this is what a client
    # that is not this test suite can actually put on the wire.
    literal = "Infinity" if size == size else "NaN"
    headers = {"content-type": "application/json"}

    saved = client.patch(
        f"/api/record/{TASK}",
        content=f'{{"base_commit": "{base}", "fields": {{"person_weeks": {literal}}}}}',
        headers=headers,
    )
    created = client.post(
        "/api/record",
        content=(
            '{"fields": {"kind": "task", "title": "Big", "owner": "ann", '
            f'"reviewers": ["bo"], "status": "ready", "person_weeks": {literal}}}}}'
        ),
        headers=headers,
    )

    assert saved.status_code == 422, saved.text
    assert "person_weeks" in saved.json()["detail"]
    assert created.status_code == 422, created.text
    assert head(client) == base, "a refused write leaves HEAD where it was"


# --------------------------------------------------------------------------- #
# 12. The envelope
#
# Every check above is about a *value* inside the request. The request itself —
# a JSON object with a `base_commit`, a `fields` map and a `body` string — was
# assumed by all four write routes and checked by none of them, so the first
# unguarded line in each handler turned a malformed body into an AttributeError
# under the router. That is a 500 in `text/plain`, which is the one answer these
# pages cannot read back to say what happened; it is the whole reason the value
# checks exist, and the envelope those checks live inside had none.
#
# Reachable without a browser, which is the point: `/api/preview` answers an
# anonymous visitor, and the other three answer any member with curl. Nothing
# here can corrupt the plan — every fault was before the commit — so what is at
# stake is whether a person is told what was wrong.
# --------------------------------------------------------------------------- #

JSON_HEADERS = {"content-type": "application/json"}
WRITE_ROUTES = (
    ("PATCH", f"/api/record/{TASK}"),
    ("PUT", "/api/cycle/3"),
    ("POST", "/api/record"),
    ("POST", "/api/preview"),
    ("PUT", "/api/icon"),
)


@pytest.mark.parametrize("method,route", WRITE_ROUTES)
def test_a_request_body_that_is_not_json_is_refused_rather_than_raised(
    client: TestClient, repo_path: Path, method: str, route: str
):
    """A truncated POST is the ordinary way this happens, and it happens to the
    person on the worst connection in the room."""
    was = git_head(repo_path)

    response = client.request(method, route, content=b"{not json", headers=JSON_HEADERS)

    assert response.status_code == 400, response.text
    assert "not JSON" in response.json()["detail"]
    assert git_head(repo_path) == was


@pytest.mark.parametrize("method,route", WRITE_ROUTES)
@pytest.mark.parametrize("payload", ("[]", '"a string"', "5", "null"))
def test_a_request_that_is_not_an_object_is_refused_rather_than_raised(
    client: TestClient, repo_path: Path, method: str, route: str, payload: str
):
    """All four routes read keys off whatever came back. `JSON.stringify` over
    the wrong variable sends a list, and a list has no `.get`."""
    was = git_head(repo_path)

    response = client.request(method, route, content=payload, headers=JSON_HEADERS)

    assert response.status_code == 422, response.text
    assert git_head(repo_path) == was


@pytest.mark.parametrize(
    "method,route", (("PATCH", f"/api/record/{TASK}"), ("PUT", "/api/cycle/3"))
)
@pytest.mark.parametrize(
    "base", ("__MISSING__", "null", '""', "7", '"' + "z" * 40 + '"', '"' + "0" * 40 + '"')
)
def test_a_save_without_a_real_base_commit_is_refused_at_both_doors(
    client: TestClient, repo_path: Path, method: str, route: str, base: str
):
    """The record save learned this from a restored draft carrying a commit that
    a re-clone of the plan had taken away. The cycle save beside it had the same
    four ways to fault — absent, null, not a string, and a sha nothing has — and
    none of the guard, so the same stale tab was a 500 there.

    Parametrised over both routes rather than written twice, because "the guard
    is on one of the two identical routes" is exactly the shape of the defect.
    """
    was = git_head(repo_path)
    carried = "" if base == "__MISSING__" else f'"base_commit": {base}, '

    response = client.request(
        method, route, content=f'{{{carried}"fields": {{}}}}', headers=JSON_HEADERS
    )

    assert response.status_code == 422, response.text
    assert "copy anything unsaved" in response.json()["detail"]
    assert git_head(repo_path) == was


@pytest.mark.parametrize(
    "method,route",
    (("PATCH", f"/api/record/{TASK}"), ("PUT", "/api/cycle/3"), ("POST", "/api/record")),
)
def test_fields_that_are_not_a_map_are_refused_rather_than_raised(
    client: TestClient, repo_path: Path, method: str, route: str
):
    was = git_head(repo_path)

    response = client.request(
        method,
        route,
        content=json.dumps({"base_commit": was, "fields": ["priority", "high"]}),
        headers=JSON_HEADERS,
    )

    assert response.status_code == 422, response.text
    assert git_head(repo_path) == was


@pytest.mark.parametrize(
    "method,route",
    (("PATCH", f"/api/record/{TASK}"), ("PUT", "/api/cycle/3"), ("POST", "/api/record")),
)
def test_a_body_that_is_not_text_is_refused_rather_than_raised(
    client: TestClient, repo_path: Path, method: str, route: str
):
    """`len(body.encode(...))` is the size check, and it was also where a body
    that is not text stopped being a save and became an AttributeError."""
    was = git_head(repo_path)

    response = client.request(
        method,
        route,
        content=json.dumps({"base_commit": was, "fields": {}, "body": 5}),
        headers=JSON_HEADERS,
    )

    assert response.status_code == 422, response.text
    assert "a body is text" in response.json()["detail"]
    assert git_head(repo_path) == was


def test_a_preview_of_something_that_is_not_text_still_answers(client: TestClient):
    """This one renders and does not write, so it shows what was typed rather
    than refusing it. It is also the only write-adjacent route an anonymous
    visitor can reach, and the markdown parser took a number as a TypeError."""
    response = client.post("/api/preview", json={"body": 5, "title": 7})

    assert response.status_code == 200, response.text
    assert "5" in response.json()["html"]


@pytest.mark.parametrize(
    "fields,expected",
    (
        ({"title": 12345}, "title"),
        ({"title": ["a", "b"]}, "title"),
        ({"start_date": "not-a-date"}, "start_date"),
        ({"reviewers": [1, 2]}, "reviewers"),
        ({"tags": [None]}, "tags"),
        ({"created_schema_version": "two"}, "created_schema_version"),
    ),
)
def test_a_create_the_server_could_not_read_back_says_which_field(
    client: TestClient, repo_path: Path, fields: dict, expected: str
):
    """The save route has parsed before writing since the round that found it.
    The create route beside it called the same `parse_text` with no guard at all,
    so every value `_reject_bad_types` does not name — a title that is a number,
    a date that is a word, a reviewer that is an integer — came out as a bare
    ValidationError, which is a 500 in `text/plain` on a form that has to be able
    to say which box was wrong. Nothing was committed either way; what changes is
    whether the person is told.
    """
    was = git_head(repo_path)

    response = create(client, {**VALID_TASK, **fields})

    assert response.status_code == 422, response.text
    assert "would not read back" in response.json()["detail"]
    assert expected in response.json()["detail"]
    assert git_head(repo_path) == was


@pytest.mark.parametrize("number", (-1, 10000, 99999))
def test_a_cycle_number_no_save_would_accept_is_not_a_page(client: TestClient, number: int):
    """`int` in the path admits every integer; `CYCLE_PATTERN` on the save admits
    0 to 9999. So `/cycle/-1` rendered a whole editable page whose every Save was
    a 422 — the read path and the write path disagreeing about which cycles
    exist, and a dead end a person can only find by filling the form in first."""
    assert client.get(f"/cycle/{number}").status_code == 404
    assert client.get("/cycle/9999").status_code == 200, "a real cycle number still is one"


# --- the icon a person picks for themselves ---------------------------------
#
# The first path this server writes that is not named for an id it minted, so
# most of what is checked here is what the endpoint CANNOT do rather than what it
# does. `PUT /api/icon` may express one sentence — this session's login now has
# this icon — and the shape it writes it into is the other half of the feature:
# one record per person, so that two people picking at once touch two paths and
# the merge that destroyed `config/people.yaml` has nothing to run on. The store
# suite owns that claim (`test_two_people_choosing_at_once_...`); what is here is
# the door.

ROSTER_FILE = "config/people.yaml"
ANN_RECORD = "people/ann.md"
ZOE = User(login="zoe", member=True)


def record_of(repo_path: Path, login: str) -> str:
    return file_at(repo_path, git_head(repo_path), f"people/{login}.md")


def paths_at(repo_path: Path) -> list[str]:
    repo = pygit2.Repository(str(repo_path))
    found: list[str] = []

    def walk(tree, prefix: str) -> None:
        for entry in tree:
            name = f"{prefix}{entry.name}"
            if entry.type_str == "tree":
                walk(repo[entry.id], f"{name}/")
            else:
                found.append(name)

    walk(repo[git_head(repo_path)].tree, "")
    return sorted(found)


def test_an_icon_is_written_to_the_record_named_for_the_session(
    client: TestClient, repo_path: Path
):
    """One file per person, named for the login the session carries, and the
    commit authored by the same name — which is the team's only audit trail and
    is worth as much here as on the four routes that already had it."""
    response = client.put("/api/icon", json={"icon": "fox"})

    assert response.status_code == 200, response.text
    assert record_of(repo_path, "ann") == "---\nicon: fox\n---\n"
    commit = commit_at(repo_path, git_head(repo_path))
    assert commit.author.name == "ann"
    assert commit.message == "ann: icon fox"


def test_the_roster_is_not_touched_by_somebody_choosing_a_picture(
    client: TestClient, repo_path: Path
):
    """`config/people.yaml` is the roster, four call sites read it, and the icon
    write does not go near it.

    This is the whole reason the record exists. The abandoned version kept the
    icons in that file, and two people picking at the same moment merged it into
    something that is not YAML — which does not fail loudly: `known_people` falls
    back to empty, the roster check is silently off for everybody, and every
    later icon write answers 422 on a branch nobody can force-push.
    """
    before = file_at(repo_path, git_head(repo_path), ROSTER_FILE)

    assert client.put("/api/icon", json={"icon": "owl"}).status_code == 200

    assert file_at(repo_path, git_head(repo_path), ROSTER_FILE) == before
    # And it still reads as a roster afterwards, asked of a page that shows one
    # rather than of the bytes: what went wrong last time was a file that still
    # looked like a file while `known_people` had quietly fallen back to empty.
    page = client.get("/cycle/37").text
    assert re.findall(r'<tr data-login="([^"]+)"', page) == ["ann", "bo", "cy"]


def test_a_second_person_picking_leaves_the_first_persons_record_alone(
    client: TestClient, repo_path: Path
):
    """Two people, two files, and the second write is not an edit of the first.

    In the arrangement this replaced these two were two keys in one map in one
    file, which is a merge; here it is two paths, which is not. The store suite
    proves the merge is gone — this is the same claim seen from the API, on the
    bytes in git.
    """
    client.put("/api/icon", json={"icon": "fox"})
    ann = record_of(repo_path, "ann")

    client.cookies.set(SESSION_COOKIE, sign_session(ZOE, SECRET))
    assert client.put("/api/icon", json={"icon": "owl"}).status_code == 200

    assert record_of(repo_path, "ann") == ann
    assert record_of(repo_path, "zoe") == "---\nicon: owl\n---\n"


def test_nothing_in_the_request_can_name_somebody_else(client: TestClient, repo_path: Path):
    """A body that could name a login would make this an impersonation the route
    then has to defend against; with no such field there is nothing to defend.

    Refused rather than ignored, and that is the point of the test: a client
    written against the endpoint this deliberately is not would otherwise get a
    200, see its own icon change, and ship believing `login` works.
    """
    was = git_head(repo_path)

    response = client.put("/api/icon", json={"icon": "fox", "login": "bo"})

    assert response.status_code == 422, response.text
    assert "login" in response.json()["detail"]
    assert git_head(repo_path) == was


@pytest.mark.parametrize("route", ("/api/icon/bo", "/api/icon/ann", "/api/icon/config"))
def test_there_is_no_icon_route_that_takes_a_name(client: TestClient, route: str):
    """The other half of the sentence above. A body cannot carry a login, and
    there is no path that carries one either — asked of the router rather than
    read off the source, because a route added later is exactly what this is
    here to notice."""
    assert client.put(route, json={"icon": "fox"}).status_code in (404, 405)


@pytest.mark.parametrize("icon", ("dragon", "", "sun ", "SUN", "../config/defaults", 7, []))
def test_an_icon_the_page_cannot_draw_is_refused_rather_than_stored(
    client: TestClient, repo_path: Path, icon: object
):
    """`render.ICONS` is the vocabulary and it is closed at the door.

    Stored and drawn as nothing later would be the failure this codebase keeps
    having: a person picks something, the page shows no mark, and there is
    nothing on screen to tell "nobody chose" from "the tool is broken".
    """
    was = git_head(repo_path)

    response = client.put("/api/icon", json={"icon": icon})

    assert response.status_code == 422, response.text
    assert "is not an icon" in response.json()["detail"]
    assert git_head(repo_path) == was


def test_an_icon_is_one_of_the_ones_the_picker_offers(client: TestClient):
    """Asked of `render.ICONS` rather than of a list written down here, so a
    thirteenth icon is accepted by the server on the commit that draws it. A list
    restated in a test is a list that goes stale."""
    from openproj.render import ICONS

    assert ICONS, "there is a vocabulary"
    for name in ICONS:
        assert client.put("/api/icon", json={"icon": name}).status_code == 200, name


@pytest.mark.parametrize(
    "login", ("../../etc/passwd", "a/b", "-ann", "ann.md", "a" * 40, "ann name")
)
def test_a_session_login_no_file_can_be_named_for_writes_nothing(
    client: TestClient, repo_path: Path, login: str
):
    """The path is `people/<login>.md` and the login is the session's, so the
    session is the only thing that could ever aim it somewhere else.

    `model.person_path` is the whole of the bound — one pattern, one directory,
    nothing concatenated before the match — and this is that claim asked through
    the door rather than of the function. It cannot happen with a GitHub login,
    which is exactly why it is worth a test: the guarantee has to hold because of
    the shape and not because of who happens to be signing the sessions today.
    """
    client.cookies.set(SESSION_COOKIE, sign_session(User(login=login, member=True), SECRET))
    was = paths_at(repo_path)

    response = client.put("/api/icon", json={"icon": "fox"})

    assert response.status_code == 422, response.text
    assert "is not a name this plan can keep a file under" in response.json()["detail"]
    assert paths_at(repo_path) == was


def test_picking_the_icon_you_already_have_is_not_a_commit(client: TestClient, repo_path: Path):
    """`git log` on a plan is meant to be a record of decisions. A commit that
    changes no byte anybody can see is not one, and a picker is a control people
    press twice."""
    client.put("/api/icon", json={"icon": "fox"})
    was = git_head(repo_path)

    response = client.put("/api/icon", json={"icon": "fox"})

    assert response.json()["outcome"] == "unchanged"
    assert git_head(repo_path) == was


def test_clearing_an_icon_says_so_in_the_record_rather_than_deleting_it(
    client: TestClient, repo_path: Path
):
    """A cleared icon is `icon: null` and the record stays.

    Nothing here deletes a file — `store.write` inserts blobs and there is no
    reason to teach it otherwise for this — and a record saying "no icon" is a
    truer answer than one that never existed: it is what a person chose. Pressing
    it twice is then the unchanged case above, so it costs no commit either.
    """
    client.put("/api/icon", json={"icon": "fox"})

    assert client.put("/api/icon", json={"icon": None}).status_code == 200

    assert record_of(repo_path, "ann") == "---\nicon: null\n---\n"
    # On the row, not on the page: the list below it holds a drawing for every
    # icon there is and is always there for whoever may write.
    row = client.get("/people").text.split('data-login="ann"')[1].split("</tbody>")[0]
    assert '<svg class="icon"' not in row.split('id="picker"')[0]


def test_a_sentence_somebody_wrote_about_themselves_survives_a_pick(
    client: TestClient, repo_path: Path
):
    """The body is nobody's field and this tool offers no box for one — and it is
    still a file a person may write in git, so a pick rewrites the frontmatter
    and hands the prose back byte for byte. That is `patch_text`'s promise, which
    this record gets by being the same shape as every other record here rather
    than by making it again."""
    commit_directly(
        repo_path,
        {**SEED, ANN_RECORD: "---\nicon: fox\n---\n\nAnn, who works on the core solver.\n"},
        "ann writes herself down",
    )

    assert client.put("/api/icon", json={"icon": "owl"}).status_code == 200

    assert record_of(repo_path, "ann") == (
        "---\nicon: owl\n---\n\nAnn, who works on the core solver.\n"
    )


def test_a_record_that_does_not_read_is_not_written_over_and_costs_one_person(
    client: TestClient, repo_path: Path
):
    """The file is already broken; a write on top would bury the break in a commit
    that also looks like somebody picking a picture.

    The second half is the reason for the whole shape. One person's record is
    unreadable and the People page still draws every other person, says which file
    is wrong, and answers 200 — where one file holding everybody's icons took the
    roster and every mark down together.
    """
    commit_directly(
        repo_path, {**SEED, ANN_RECORD: "---\nicon: [fox\n---\n"}, "a hand edit that broke"
    )
    was = git_head(repo_path)

    response = client.put("/api/icon", json={"icon": "owl"})

    assert response.status_code == 422, response.text
    assert "does not read as a person" in response.json()["detail"]
    assert git_head(repo_path) == was
    page = client.get("/people")
    assert page.status_code == 200
    assert ANN_RECORD in page.text, "the banner names the file"
    assert 'data-login="bo"' in page.text, "everybody else is still on the page"


def test_a_stranger_and_a_non_member_are_both_refused(secure_client: TestClient):
    """The gate is `writer`, per request, exactly as on the routes that already
    had it. The non-member holds a *valid* session, which is the case a server
    that only asks about membership at the callback would let through."""
    assert secure_client.put("/api/icon", json={"icon": "fox"}).status_code == 401

    secure_client.cookies.set(SESSION_COOKIE, sign_session(MALLORY, SECRET))

    assert secure_client.put("/api/icon", json={"icon": "fox"}).status_code == 403


def test_the_people_page_offers_the_picker_only_to_whoever_may_use_it(client: TestClient):
    """A control that answers 403 is worse than no control: it is a dead end you
    can only find by using it, which is the defect the `/cycle/-1` page had.

    So the page asks the same function the endpoint does — `writer`, and then
    `person_path` on the login it gives back. Signed in as ann there is exactly
    one picker, on ann's own row and on nobody else's.
    """
    page = client.get("/people").text

    assert page.count('id="picker"') == 1
    assert page.count('id="pick"') == 1
    ann = page.split('data-login="ann"')[1].split("</tbody>")[0]
    assert 'id="pick"' in ann


def test_a_reader_who_cannot_write_is_shown_no_picker(secure_client: TestClient):
    """Reads are public, so this page answers a stranger — and answering them
    with a control they cannot use is the same dead end from the other side."""
    page = secure_client.get("/people").text

    assert 'id="picker"' not in page
    assert 'id="pick"' not in page


def test_a_refusal_has_somewhere_on_this_page_to_be_read(client: TestClient):
    """`announce` writes into `#state` where a page has one and into the shell's
    `.sr-only` region otherwise. This page had none, so the first version of this
    feature failed silently for every sighted reader: the picker was pressed, the
    server said 422, and the button appeared to do nothing.

    Drawn with the picker and inside the same group line, so it is never the case
    that the control is on screen and the sentence about it is not — the filter
    hides a whole person's `tbody` at once.
    """
    page = client.get("/people").text

    ann = page.split('data-login="ann"')[1].split("</tbody>")[0]
    assert page.count('id="state"') == 1
    assert '<span id="state" role="status">' in ann
    # Inside the group line, under the picker: the filter hides a person's whole
    # `tbody` at once, so a region anywhere else on the page can be on screen
    # while the control it speaks for is not.
    line = ann.split('class="groupline"')[1]
    assert line.index('id="picker"') < line.index('id="state"') < line.index("</div></th>")


def test_the_page_a_stranger_reads_has_no_live_region_to_lose(secure_client: TestClient):
    """The other side of it: `#state` exists exactly where a write can be made,
    and the shell's own region is what everything else on the page uses."""
    assert 'id="state"' not in secure_client.get("/people").text


def test_an_icon_request_with_no_icon_in_it_is_not_a_clear(client: TestClient, repo_path: Path):
    """`payload.get("icon")` read a body with no icon key as "clear mine", which
    makes a destructive default out of the exact mistake the extra-key guard
    beside it exists to catch: `JSON.stringify({icon: someUndefinedVar})` is
    `{}`. It answered 200, committed, and somebody's icon was gone.

    Clearing is a thing you ask for and not a thing you fail to say.
    """
    assert client.put("/api/icon", json={"icon": "fox"}).status_code == 200

    refused = client.put("/api/icon", json={})

    assert refused.status_code == 422
    assert "send null to clear it" in refused.json()["detail"]
    # And the explicit ask still works.
    assert client.put("/api/icon", json={"icon": None}).status_code == 200


def test_a_person_record_is_one_directory_deep_and_no_deeper(client: TestClient, repo_path: Path):
    """`login_of` reads the login off the FILENAME and `load_repo` globs this
    directory without recursing, so matching on the first path segment alone let
    a hand-committed `people/team/ann.md` become a second record for `ann`: the
    served page drew it, the CLI never saw it, and `check` said nothing. Two
    halves of one application disagreeing about which record is which — and the
    one a reader gets decided by which of two paths sorts last.

    The version of this test written with the fix asserted `"turtle" not in
    page`, which is a sentence about no version of this code: the picker below
    the table draws every icon by name, so that string is in the page
    whatever `_people_at` does, and the test failed against a correct fix. Both
    halves are asked here instead — on ann's own `<tbody>`, which is where an
    icon says whose it is, and in the banner, which is where a file that is not a
    record has to be named.
    """
    from pages import unreadable_in

    from openproj.render import icon_svg

    commit_directly(
        repo_path,
        {
            **SEED,
            ANN_RECORD: "---\nicon: fox\n---\n",
            "people/team/ann.md": "---\nicon: turtle\n---\n",
        },
        "somebody files a second record for ann one directory down",
    )

    page = client.get("/people").text

    # Ann's own mark: her `<tbody>`, up to the picker that sits inside it —
    # one drawing per icon name, present on every version of this page.
    ann = page.split('data-login="ann"')[1].split("</tbody>")[0].split('id="picker"')[0]
    assert icon_svg("fox") in ann, "the record in people/ is the one that is drawn"
    assert icon_svg("turtle") not in ann, "the nested file is not a second record for ann"
    assert any("people/team/ann.md" in line for line in unreadable_in(page)), (
        "a file somebody committed and nothing reads has to be named, not skipped"
    )


def test_a_commit_message_names_only_fields_this_server_knows(client: TestClient, repo_path: Path):
    """Every write path built "which fields moved" as `', '.join(fields)` — the
    keys of a JSON object off the wire, verbatim, into a commit message. A field
    named

        "title\\n\\nCo-authored-by: Mallory <mallory@users.noreply.github.com>"

    therefore committed exactly that trailer, and it is not decoration: git's own
    parser reads it, `git shortlog --group=trailer:co-authored-by` counts Mallory
    for it, and GitHub puts their avatar on the commit.

    An allowlist and not an escape. Stripping newlines would leave the next
    person to work out which characters git's trailer parser accepts, and there
    is no denylist of those that is ever finished — where a model's own field
    names are Python identifiers and cannot spell a trailer at all.

    The save is refused outright now rather than committed with the name
    counted: the door in front of this asks the models whether a record has a
    field by that name before anything is patched. The claim asserted is
    unchanged and it is asked of git's own parser rather than of a regex written
    here — over the WHOLE log and not only the last commit, because the point is
    that no commit in this repository carries a trailer nobody wrote.
    """
    import subprocess

    forged = "title\n\nCo-authored-by: Mallory <mallory@users.noreply.github.com>\n\nx"
    answer = save(client, TASK, {forged: "y", "priority": "high"})
    assert answer.status_code == 422, answer.text

    named = save(client, TASK, {"priority": "high"})
    assert named.status_code == 200, named.text
    message = subprocess.run(
        ["git", "--git-dir", str(repo_path), "log", "-1", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Co-authored-by" not in message
    assert "Mallory" not in message
    assert "priority" in message

    counted = subprocess.run(
        ["git", "--git-dir", str(repo_path), "log", "--format=%(trailers:key=Co-authored-by)"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Mallory" not in counted, "git's own trailer parser must not see one"


# --- deleting a record ------------------------------------------------------


def test_a_delete_takes_the_file_out_of_the_plan_and_leaves_it_in_the_history(
    client: TestClient, repo_path: Path
):
    """The whole bargain of a delete button on a git-backed tool.

    Both halves are asserted, because only the first one is what the word
    "delete" normally promises and only the second one is what makes the button
    safe to offer: the record is gone from the tip, and the commit before it still
    holds the file, so `git revert` is the undo.
    """
    before = git_head(repo_path)
    assert f"tasks/{DONE}.md" in paths_at(repo_path)

    answer = remove(client, DONE)
    assert answer.status_code == 200, answer.text
    assert answer.json()["outcome"] == "committed"

    assert f"tasks/{DONE}.md" not in paths_at(repo_path)
    assert file_at(repo_path, before, f"tasks/{DONE}.md")
    assert commit_at(repo_path, git_head(repo_path)).author.name == "ann"
    assert DONE in commit_at(repo_path, git_head(repo_path)).message


def test_a_deleted_record_is_gone_from_every_page_that_drew_it(client: TestClient):
    """A 200 from the API and a row still on the table is the failure worth
    testing for: the index is rebuilt per request from the tree, so this is
    really asking whether the delete reached the tree rather than some cache."""
    assert DONE in client.get("/table").text
    assert remove(client, DONE).status_code == 200

    assert DONE not in client.get("/table").text
    assert DONE not in client.get("/api/index.json").text
    assert client.get(f"/detail/{DONE}").status_code == 404


def test_deleting_a_record_deletes_everything_filed_under_it(client: TestClient, repo_path: Path):
    """Cascade, not refusal — jcanton, 2026-08-20.

    Orphaning is not a tidiness problem: `parent: pitch-b20000` on a record whose
    pitch no longer exists is a blocker `validate_all` reports, about three files
    whose owners never touched them. So the subtree goes with it, and the panel
    that asked said which records those were.
    """
    answer = remove(client, PITCH, also=[TASK, OTHER, DONE])
    assert answer.status_code == 200, answer.text

    left = paths_at(repo_path)
    for gone in (PITCH, TASK, OTHER, DONE):
        assert not [path for path in left if gone in path], f"{gone} was left behind"
    # And the project above it is untouched: the cascade goes down, never up.
    assert [path for path in left if PROJECT in path]


def test_the_whole_subtree_goes_however_deep_it_is(client: TestClient, repo_path: Path):
    """Two levels, because a walk that stops at one passes every test written
    against a flat corpus. The seed is project → pitch → tasks, so deleting the
    project has to reach the tasks through the pitch."""
    assert remove(client, PROJECT, also=[PITCH, TASK, OTHER, DONE]).status_code == 200

    left = paths_at(repo_path)
    assert not [path for path in left if path.startswith(("tasks/", "pitches/"))]


def test_one_decision_is_one_commit(client: TestClient, repo_path: Path):
    """Four files leave in one commit, not four.

    `git log` on a plan is the team's record of decisions, and a delete that
    landed as four lines would say four things that are not true. It also removes
    the half-done state: a subtree half deleted, on a protected branch, is not
    something anybody can be asked to repair.
    """
    before = git_head(repo_path)
    assert remove(client, PITCH, also=[TASK, OTHER, DONE]).status_code == 200

    made = commit_at(repo_path, git_head(repo_path))
    assert str(made.parents[0].id) == before, "the cascade landed as more than one commit"
    assert PITCH in made.message and "3" in made.message


def test_a_record_that_merely_depends_on_this_one_keeps_its_file(
    client: TestClient, repo_path: Path
):
    """The line the cascade does not cross.

    Something filed UNDER a record has nowhere to be once it is gone. Something
    that DEPENDS on it is unrelated work that merely waits for it, and deleting
    that would be a two-click gesture reaching across the plan into somebody
    else's task. It keeps its file and loses the dependency, in the same commit,
    because a `depends_on` pointing at a record that is gone is the same blocker
    by another name.
    """
    assert save(client, TASK, {"depends_on": [OTHER]}).status_code == 200

    assert remove(client, OTHER, also=[TASK]).status_code == 200

    assert f"tasks/{TASK}.md" in paths_at(repo_path), "an unrelated task was deleted"
    kept = file_at(repo_path, git_head(repo_path), f"tasks/{TASK}.md")
    assert OTHER not in kept, "the dependency still points at a record that is gone"


def test_the_confirmation_is_binding(client: TestClient, repo_path: Path):
    """The failure a cascade confirmation exists to prevent.

    Somebody files a task under the pitch while the panel is open. The page has
    already drawn its list, the person reads it and presses Delete — and without
    this the cascade takes a record it never named. So the page sends back the ids
    it showed, and the server refuses when its own answer has changed: a
    compare-and-swap on the SHAPE of the deletion, beside the one the store
    already does on the bytes of each file.
    """
    before = git_head(repo_path)
    stale = [TASK, OTHER]  # DONE is filed under it too, and this list predates it

    answer = remove(client, PITCH, also=stale)
    assert answer.status_code == 409
    assert DONE in answer.text, "the refusal did not say what the page had missed"
    assert git_head(repo_path) == before

    # Asked again with what it would really do, it lands.
    assert remove(client, PITCH, also=[TASK, OTHER, DONE]).status_code == 200


def test_shelved_work_is_taken_with_it_rather_than_left_behind(client: TestClient, repo_path: Path):
    """Parked, not exempt. A shelved task under a deleted pitch is orphaned
    exactly as much as a ready one, and leaving it would put a blocker in the plan
    for the sake of a distinction nothing else about a delete makes."""
    assert save(client, DONE, {"status": "shelved"}).status_code == 200

    assert remove(client, PITCH, also=[TASK, OTHER, DONE]).status_code == 200
    assert not [path for path in paths_at(repo_path) if DONE in path]


def test_a_delete_of_something_that_is_not_there_is_a_404(client: TestClient):
    assert remove(client, "task-ffffff").status_code == 404


def test_an_anonymous_visitor_cannot_delete(secure_client: TestClient, repo_path: Path):
    """The gate is `writer`, the same one the other writes use. A destructive
    route with its own idea of who may write is the one that ends up wrong."""
    before = git_head(repo_path)
    assert remove(secure_client, DONE).status_code == 401

    secure_client.cookies.set(SESSION_COOKIE, sign_session(MALLORY, SECRET))
    assert remove(secure_client, DONE).status_code == 403
    assert git_head(repo_path) == before


def test_a_delete_over_somebody_elses_edit_is_refused_rather_than_merged(
    client: TestClient, repo_path: Path
):
    """Two people, one record, no third outcome.

    A delete and an edit cannot both be kept, and the default without this is
    worse than a conflict: the edit commits, the delete commits on top, and the
    work is gone from the tip without anybody having read it.
    """
    base = head(client)
    assert save(client, DONE, {"priority": "high"}).status_code == 200

    answer = remove(client, DONE, base=base)
    assert answer.status_code == 409
    assert "edited this while you were deleting it" in answer.json()["conflict"]
    assert f"tasks/{DONE}.md" in paths_at(repo_path)


def test_two_people_deleting_one_record_do_not_both_report_a_deletion(
    client: TestClient, repo_path: Path
):
    """The second one has not deleted anything; it is about to say it has, and
    hand back a sha belonging to somebody else's commit."""
    base = head(client)
    assert remove(client, DONE).status_code == 200

    answer = remove(client, DONE, base=base)
    assert answer.status_code == 409
    assert "already" in answer.json()["conflict"]


def test_a_delete_tells_the_open_pages_which_record_went(live_server: str):
    """Same announcement as a save, so a table somebody else is looking at hears
    about the row that has just left it.

    Through the live server and a listener thread, like the write broadcast test
    above, because `TestClient` serves the stream on the thread that is asking for
    it: opening the stream and then writing through the same client deadlocks, and
    a test that hangs reports nothing at all.
    """
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}
    seen: queue.Queue[str] = queue.Queue()

    with (
        httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as watcher,
        httpx.Client(base_url=live_server, cookies=cookies, timeout=15) as deleter,
    ):

        def listen() -> None:
            with watcher.stream("GET", "/api/events") as response:
                seen.put(response.headers["content-type"])
                for line in response.iter_lines():
                    if line.startswith("data:"):
                        seen.put(line)
                        return

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        assert seen.get(timeout=15).startswith("text/event-stream")

        commit = remove(deleter, DONE).json()["commit"]

        event = json.loads(seen.get(timeout=15).partition(":")[2])
        listener.join(timeout=15)

    assert event["commit"] == commit
    assert event["changed"] == [DONE]


# --- a record cannot be its own ancestor, or wait for itself -----------------


def test_a_save_cannot_file_a_record_under_its_own_child(client: TestClient, repo_path: Path):
    """openproj reported loops and did not refuse them — jcanton, 2026-08-19:
    "doesn't openproj forbid cycles? if not we should".

    Reporting is right for a plan that ARRIVED with one: a file in git is a fact,
    and refusing to load it would take every page down over somebody else's
    mistake. It is wrong for a plan about to acquire one — the blocker lands after
    the commit, on a protected branch, about a shape nobody can see the cause of.
    """
    before = git_head(repo_path)
    answer = save(client, PROJECT, {"parent": PITCH})

    assert answer.status_code == 409, answer.text
    # And it says which chain, because "that would make a loop" and "the project
    # would be filed under its own pitch" are different amounts of help. Each
    # link named by title AND id: the sentence is read, and then acted on by
    # opening one of these files.
    said = answer.json()["detail"]
    assert f"{PROJECT_TITLE} ({PROJECT})" in said, said
    assert f"{PITCH_TITLE} ({PITCH})" in said, said
    assert git_head(repo_path) == before


def test_a_save_cannot_make_a_record_wait_for_itself(client: TestClient, repo_path: Path):
    """Directly, and round a chain of three."""
    assert save(client, TASK, {"depends_on": [TASK]}).status_code == 409

    assert save(client, TASK, {"depends_on": [OTHER]}).status_code == 200
    assert save(client, OTHER, {"depends_on": [DONE]}).status_code == 200
    before = git_head(repo_path)

    answer = save(client, DONE, {"depends_on": [TASK]})
    assert answer.status_code == 409, "a three-record ring was committed"
    assert git_head(repo_path) == before


def test_the_refusal_names_the_chain_and_not_merely_the_record(client: TestClient):
    """The one that says what to undo. A record's strongly connected component can
    hold loops it is not itself on, and naming one of those would send somebody to
    edit a record that is not the problem.

    Every hop is named twice over — title then id — and both halves are asserted,
    because each does a job the other cannot. Breaking the ring means opening one
    of these records and taking one name out of it: the title is how a reader
    picks which one, and the id is what that file is called in git. A chain of
    three bare ids, which is what this said before, is three lookups before
    anybody can start.
    """
    assert save(client, TASK, {"depends_on": [OTHER]}).status_code == 200
    assert save(client, OTHER, {"depends_on": [DONE]}).status_code == 200

    said = save(client, DONE, {"depends_on": [TASK]}).json()["detail"]
    # Every record on the ring, in the order somebody would walk it.
    for record_id, title in ((DONE, DONE_TITLE), (TASK, TASK_TITLE), (OTHER, OTHER_TITLE)):
        assert f"{title} ({record_id})" in said, (
            f"{record_id} is on the loop and is not named by both: {said}"
        )
    assert said.startswith(f"that would leave {DONE_TITLE} ({DONE}) waiting for itself")


def test_an_honest_dependency_still_lands(client: TestClient):
    """A check nobody can pass is indistinguishable from a check that is broken."""
    assert save(client, TASK, {"depends_on": [OTHER]}).status_code == 200
    assert save(client, DONE, {"parent": PROJECT}).status_code == 200


def test_a_plan_that_already_holds_a_loop_still_loads(client: TestClient):
    """The distinction the whole thing rests on. This tool reports a cycle rather
    than refusing to read the plan, because a file in git is a fact — and the
    pages have to keep working so somebody can see what is wrong and fix it."""
    for route in ("/", "/graph", "/api/index.json"):
        assert client.get(route).status_code == 200, route


# --- the index is not rebuilt for every request ------------------------------


def test_two_reads_of_one_commit_build_the_index_once(client: TestClient, monkeypatch):
    """Reading and parsing every record out of the tree was the cost that grew
    with the plan: measured 19 ms at 31 records, 116 at 208, 502 at 518 — and
    every request paid it, `save` twice over.

    An index is a pure function of a commit and the day it is drawn around, so the
    second request against a head that has not moved can have the first one's
    answer. Counted rather than timed: a timing test on a build this fast is a
    test that fails on somebody's laptop under load.
    """
    from openproj import web

    built = []
    real = web.build_index

    def counted(*a, **kw):
        built.append(1)
        return real(*a, **kw)

    monkeypatch.setattr(web, "build_index", counted)

    assert client.get("/").status_code == 200
    after_first = len(built)
    assert after_first >= 1, "the first read built nothing"

    for _ in range(4):
        assert client.get("/").status_code == 200
        assert client.get("/api/index.json").status_code == 200
    assert len(built) == after_first, (
        f"the index was built {len(built) - after_first} more times for reads of a "
        "commit that had not moved"
    )


def test_a_write_is_seen_by_the_very_next_read(client: TestClient):
    """The half of a cache that matters. Keyed on `store.head()`, so a commit —
    from this route, from a co-editing room's timer, or from a fetch that brought
    somebody else's work in — is a different key and a different answer."""
    assert save(client, TASK, {"title": "a new name for it"}).status_code == 200
    assert "a new name for it" in client.get("/table").text

    assert save(client, TASK, {"title": "and another"}).status_code == 200
    page = client.get("/table").text
    assert "and another" in page
    assert "a new name for it" not in page, "the table is showing the previous commit"


def test_the_index_is_redrawn_when_the_day_moves(repo_path: Path):
    """An index carries the day it was drawn around — today's line on the
    timeline, and which work is overrunning. An instance that lives across
    midnight would serve yesterday's answer until somebody wrote something, so the
    day is part of the key and not only the commit."""
    from datetime import date, timedelta

    from openproj.web import create_app

    # Two instances of the app pinned to two days, which is what an instance that
    # lives across midnight is: the same commit drawn around a different date.
    pages = {}
    for day in (date(2026, 8, 20), date(2026, 8, 20) + timedelta(days=365)):
        app = create_app(repo_path, auth="dev", secret=SECRET, today=day)
        with TestClient(app) as pinned:
            pages[day] = pinned.get("/timeline").text

    early, late = sorted(pages)
    assert pages[early] != pages[late], (
        "the timeline is identical a year apart, so the day it is drawn around is "
        "not reaching the drawing"
    )


def test_a_record_is_parsed_once_however_many_commits_leave_it_alone(
    client: TestClient, monkeypatch
):
    """One edit touches one file. Measured on the generated plans: after a save,
    43 of 44 blobs are unchanged at 31 records, 209 of 210 at 208, 519 of 520 at
    518 — so the reader can keep the answer for every file whose bytes did not
    move, and reading the tree stops being the largest cost in a request.

    Keyed on the blob and not on the path, which is what makes it correct rather
    than merely fast: a file renamed keeps its bytes and keeps its answer, and a
    path-keyed cache would have to be TOLD when a path changed.
    """
    from openproj import web

    parsed = []
    real = web.parse_text

    def counted(text, path):
        parsed.append(path)
        return real(text, path)

    monkeypatch.setattr(web, "parse_text", counted)

    client.get("/")
    parsed.clear()

    assert save(client, TASK, {"title": "one small change"}).status_code == 200
    client.get("/")

    # The one that changed, and nothing else. It may be read more than once — the
    # write parses what it is about to commit — but no OTHER record should be.
    assert set(parsed) <= {PATH}, f"records reparsed for a one-file edit: {sorted(set(parsed))}"


def test_an_edited_record_is_read_again_rather_than_remembered(client: TestClient):
    """The half of a content-keyed cache that would lose work. Editing a file
    changes its bytes, which changes its blob, which is a different key."""
    # Distinctive, because a page this size contains most short English words
    # somewhere — the first attempt used "first" and "second" and found both.
    assert save(client, TASK, {"title": "zzarple"}).status_code == 200
    assert "zzarple" in client.get("/table").text

    assert save(client, TASK, {"title": "qqundle"}).status_code == 200
    page = client.get("/table").text
    assert "qqundle" in page
    assert "zzarple" not in page, "the table is showing the version before the edit"


def test_a_file_that_will_not_parse_is_not_remembered_as_an_answer(
    client: TestClient, repo_path: Path
):
    """It has no answer to hold. And the refusal has to be produced again on every
    read, because the banner that says the plan is incomplete is drawn from it."""
    from test_store import commit_directly

    commit_directly(
        repo_path, {"tasks/broken.md": "---\nid: [\n---\n"}, "a file that will not read"
    )

    for _ in range(3):
        page = client.get("/").text
        assert "broken.md" in page, "the unreadable file stopped being reported"


def test_two_files_with_the_same_bytes_are_two_records(client: TestClient, repo_path: Path):
    """The defect a content-keyed cache buys if the key is only the content.

    `parse_text` stamps `record._source` with the file it came from, and
    `_identity_problems` reads it to report the two blockers that matter most:
    another file claims this id too, and this file is named for something else.
    Keyed on the blob alone, two files with IDENTICAL bytes are one cached object
    carrying the first path's `_source` — and both blockers stop firing.

    Measured with the bug in place: two records, ONE object, no blockers at all.
    The check that stopped firing is the one whose docstring says a save
    otherwise "lands on the wrong file" and answers 200 with no warning.

    None of `tests/test_identity.py` catches this: those drive `load_repo` off the
    filesystem and vary the content, so the cache is never asked and two identical
    files never occur. The regression is invisible on both axes, which is why this
    is a new test rather than an assertion added to an old one.
    """
    from test_store import commit_directly

    # The seed AND the copy in one commit: `commit_directly` writes the tree it is
    # given rather than adding to what is there, so a second call with one file
    # replaces the plan with that file.
    same = SEED[PATH]
    commit_directly(repo_path, {**SEED, f"tasks/{TASK}--copy.md": same}, "a second claimant")

    problems = client.get("/api/index.json").json()["problems"]
    claims = [p for p in problems if p["field"] == "id" and p["severity"] == "blocker"]
    assert claims, "two files claim one id and nothing said so"
    assert any("copy" in p["message"] for p in claims), claims


def test_the_parse_cache_survives_readers_arriving_at_once(client: TestClient):
    """The prune mutates a module-global dict, and 25 of this app's routes are
    sync `def` — which Starlette dispatches through anyio's worker threads. So two
    readers really do prune at the same time.

    Without `list(...)` around the iteration and `pop(..., None)` instead of
    `del`, that is `RuntimeError: dictionary changed size during iteration` and
    `KeyError`, as unhandled 500s on a page route.
    """
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        answers = [pool.submit(client.get, "/") for _ in range(24)]
        codes = [one.result().status_code for one in answers]

    assert set(codes) == {200}, f"concurrent readers got {sorted(set(codes))}"


def test_one_save_does_not_stop_the_rest_of_the_process(tmp_path, monkeypatch):
    """The largest single cost in a save was not the save.

    Every write route is `async def` and called `store.write` bare, so the two
    GitHub round trips ran ON the event loop — and while they did, nothing else in
    the process moved: no other page, no SSE keepalive, no co-editing frame. With
    a team, the lag one person feels is their own save plus everybody else's
    ahead of it.

    Measured against a write slowed to the length of a real one: a reader asking
    for `/healthz` waited 1200 ms before, and 8 ms after.

    `Store._writing` is a real `threading.Lock`, so moving the call to a thread
    preserves the serialisation by construction rather than by hope.
    """
    import threading
    import time

    import pygit2
    from test_store import commit_directly

    from openproj import store as store_mod

    plan = tmp_path / "plan.git"
    pygit2.init_repository(str(plan), bare=True, initial_head="main")
    commit_directly(plan, SEED, "seed")

    real = store_mod.Store.write

    def slow(self, *a, **kw):
        time.sleep(0.6)
        return real(self, *a, **kw)

    monkeypatch.setattr(store_mod.Store, "write", slow)

    app = create_app(plan, auth="dev", secret=SECRET)
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        waits: list[float] = []
        stop = threading.Event()

        def reader():
            while not stop.is_set():
                at = time.perf_counter()
                client.get("/healthz")
                waits.append((time.perf_counter() - at) * 1000)
                time.sleep(0.02)

        watching = threading.Thread(target=reader, daemon=True)
        watching.start()
        time.sleep(0.15)
        assert save(client, TASK, {"title": "while somebody reads"}).status_code == 200
        stop.set()
        watching.join(timeout=3)

    assert waits, "nobody was reading, so nothing was measured"
    assert max(waits) < 300, (
        f"a reader waited {max(waits):.0f} ms while one save was in flight, so the "
        "write is still running on the event loop"
    )


def test_nothing_edits_a_record_after_it_has_been_parsed(client: TestClient):
    """The precondition the parse cache rests on, asserted rather than assumed.

    A cached record is one object handed to every request and, because 25 of this
    app's routes are sync `def` dispatched through anyio's worker threads, to more
    than one at a time. If any reader mutated one — a field reassigned, a list
    sorted in place — the change would leak into every later request and into
    other threads mid-read.

    Grepping says nothing does: the only assignment to a parsed record anywhere is
    `record._source` inside `parse_text` itself, before the object is ever cached.
    This is that grep turned into something that fails when it stops being true,
    by taking a copy of every record, exercising the pages that read them, and
    comparing.
    """
    from openproj import web

    # `_PARSED` is a module global that every earlier test in this process has
    # been filling. Without this clear, `before` holds other tests' leftovers:
    # the non-empty assertion below is satisfied by records this client never
    # served, so the test can pass while the app under test caches nothing —
    # and which leftovers exist depends on which tests ran before this one in
    # this process, which is exactly what splitting CI into shards reshuffles.
    web._PARSED.clear()
    client.get("/")
    before = {key: record.model_dump(mode="json") for key, record in list(web._PARSED.items())}
    assert before, "nothing was cached, so nothing was checked"

    for route in ("/", "/graph", "/timeline", "/people", "/cycles", "/api/index.json"):
        assert client.get(route).status_code == 200, route

    for key, was in before.items():
        now = web._PARSED[key].model_dump(mode="json")
        assert now == was, f"{key[1]} was edited after it was parsed: {was} -> {now}"


def test_all_five_kinds_are_read_through_the_one_cache(repo_path: Path):
    """Records (issues and notes now among them), cycles and people, each
    parsed once per (blob, path).

    It was written for records alone and the others went on doing a full
    walk plus a read and a parse of every file on EVERY request, warm or cold —
    which does not decay, and notes and issues are exactly what a betting table
    accumulates. Measured on a plan with 300 of each, back when the inboxes had
    routes of their own: `/` 52 ms to 19 ms, `/notes` 54 to 15, `/issues` 40 to
    15. The landing now reads every kind, so `/` alone proves issues and notes
    come through the shared blob cache.

    What this asserts is that all five actually go through it, which is the thing
    that silently stops being true when somebody adds a sixth kind or writes a
    loader by hand. It does NOT assert anything about the prune: with the
    threshold measured against the whole tree the prune does not fire on any
    corpus a test can afford to build, so a test claiming to check it would be a
    test that cannot fail. The two numbers it turns on — the keep-set and the
    threshold, both against the whole tree rather than the kind being read — are
    recorded in the comments beside them and were measured, not reasoned.
    """
    from test_store import commit_directly

    from openproj import web

    commit_directly(
        repo_path,
        {
            **SEED,
            "notes/note-000001.md": (
                "---\nid: note-000001\ntitle: a note\nstatus: thinking\n---\n\nx\n"
            ),
            "issues/issue-000001.md": (
                "---\nid: issue-000001\ntitle: an issue\nstatus: open\n---\n\nx\n"
            ),
            "people/ann.md": "---\nlogin: ann\n---\n",
            # A cycle needs its dates: without them `parse_cycle_text` refuses
            # the file, it lands in `unreadable` rather than in the cache, and
            # this test reports a gap that is the fixture's fault.
            "cycles/0037.md": (
                "---\ncycle: 37\nstarts_on: 2026-06-22\nreviews_on: 2026-08-03\n---\n"
            ),
        },
        "one of every kind",
    )

    # The same leftover hazard as the test above: earlier tests in this process
    # have already put tasks/, people/ and cycles/ keys into the module-global
    # cache, so without the clear a kind can look "read through the cache" when
    # it was cached by some OTHER test's app — the assertion passes while the
    # app under test reads that kind around the cache. Cleared, `held` is what
    # this app cached and nothing else, whatever ran before it.
    web._PARSED.clear()
    app = create_app(repo_path, auth="dev", secret=SECRET)
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        for route in ("/", "/cycles", "/people"):
            assert client.get(route).status_code == 200, route

        held = {key[1].split("/")[0] for key in web._PARSED}

    for kind in ("tasks", "notes", "issues", "people", "cycles"):
        assert kind in held, (
            f"{kind} is read on every request without going through the cache; "
            f"cached kinds are {sorted(held)}"
        )


def test_the_service_says_which_version_it_is_running(client: TestClient):
    """A tag names a commit so that "which one is live" has an answer, and for
    two releases the answer was still a sha read out of a deploy log — because
    nothing the service served carried its own version.

    `AGENTS.md`'s deploy runbook told a reader to check the running version
    against the tag, and there was no version string to check. `head` is the
    PLAN's commit and moves whenever anybody saves a record; this is the code's,
    and moves only on a release. One field's worth of confusion apart.
    """
    from openproj import __version__

    answer = client.get("/api/health").json()
    assert answer["version"] == __version__
    # And through the other door, which stays for anything pointed at the
    # convention even though Cloud Run's frontend eats it in production.
    assert client.get("/healthz").json()["version"] == __version__
    # The two are different facts and must not be read for one another.
    assert answer["head"] != answer["version"]


# --------------------------------------------------------------------------- #
# 13. The plan has forked, and the fork is visible without wedging anybody
#
# What a fork IS moved with the deferred push (design/deferred-push.md). Both
# histories merely growing — a stranded save beside a hand-push — used to raise
# `StoreDiverged` out of every write route for the life of the container, 26
# requests over three audit passes all answering 500 while `GET /` said
# healthy. The pusher now replays through that shape on its own, and the first
# test below holds the healing to its word.
#
# The fork that remains is the force-push guard's: the remote no longer
# contains a commit this process positively CONFIRMED it held, which means
# somebody rewrote history underneath a backlog built on it. No automatic
# answer to that is safe — replaying onto rewritten history would launder the
# rewrite into ordinary-looking commits — so the pusher parks, and the rest of
# the section pins what the routes say while it is parked: every write refuses,
# with the 503 and in the guard's own words. Refusing is not the escalation —
# the banner and the pile thresholds are piece 4's (design/deferred-push.md,
# "Saying it on the page") — it is the floor under it: a fork is never resolved
# automatically, no page reads /api/health, and a 200 onto a backlog the parked
# pusher can never land is a save the first idle recycle silently discards.
#
# The fork below is built the way it happens: a save landed and confirmed by
# the pusher, a hard reset plus force-push at a terminal, and the discovery on
# the pusher's next try — nothing patched, nothing faked.
# --------------------------------------------------------------------------- #


def test_a_fork_nobody_forced_is_healed_by_replay_not_refused(with_a_remote):
    """The old wedge, held to its new answer. A commit stranded by an outage
    plus a hand-push was the only route to a divergence the audit could find,
    and it froze every write route until a person merged the histories by
    hand. Neither half of it is a mistake, which is exactly why the recovery
    now resolves it: the hand-push becomes the ground, the stranded commits
    are re-minted on top, and nobody is refused anything on the way.
    """
    client, origin, plan = with_a_remote

    # Both halves of the fork are built while the service's network is away, so
    # the fork provably exists the moment it comes back and the pusher meets it
    # whole. The person's push lands through the renamed path because the
    # outage being modelled is the SERVICE's — a person at a terminal reaches
    # the plan repository even on the afternoon Cloud Run cannot.
    beyond_the_outage = origin.with_name(origin.name + ".offline")
    with unplugged(origin):
        stranded = save(client, TASK, {"priority": "low"})
        assert stranded.status_code == 200, stranded.text
        assert stranded.json()["pushed"] is False, "the remote was not away after all"
        theirs = pushed_from_a_terminal(
            beyond_the_outage,
            {
                f"projects/{PROJECT}.md": SEED[f"projects/{PROJECT}.md"].replace(
                    "more than one rank.", "more than one rank. Revised in a terminal."
                )
            },
            "revise the driver's shaping document",
        )
    assert not contains(origin, git_head(plan)), "origin already has the local commit"
    assert not contains(plan, theirs), "the plan already has the remote commit"

    # The save that used to be answered 503 in `_diverged_message`'s words —
    # a record neither side touched, refused because divergence is a property
    # of the branch. It commits and answers like any other save now.
    response = save(client, OTHER, {"priority": "high"})
    assert response.status_code == 200, response.text
    assert response.json()["pushed"] is False

    # And the whole tangle lands with nobody doing anything: the hand-push
    # kept, both local commits' content on the remote, health green.
    pushed_out(client)
    assert contains(origin, theirs), "the hand-push was discarded"
    files = tree_now(origin)
    assert "Revised in a terminal" in files[f"projects/{PROJECT}.md"]
    assert "priority: low" in files[f"tasks/{TASK}.md"]  # the stranded edit
    assert "priority: high" in files[f"tasks/{OTHER}.md"]  # the one after the fork
    health = client.get("/api/health")
    assert health.status_code == 200 and health.json()["ok"] is True


class Forked(NamedTuple):
    client: TestClient
    plan: Path
    origin: Path
    #: The commit the pusher confirmed the remote held, and the rewrite lost.
    confirmed: str
    #: The rewritten tip origin now holds, which carries nothing of ours.
    rewritten: str
    #: An inbox record made before the fork, so `POST /api/promote` — one of the
    #: seven — is driven with a real source.
    note: str
    #: A thread and its comment on `note`, for the comment routes.
    review: tuple[str, str]


@pytest.fixture
def forked(tmp_path: Path) -> Forked:
    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")

    plan = tmp_path / "plan.git"
    clone = pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    # Cloned rather than seeded separately, because two repositories that merely
    # hold the same files have unrelated histories and every push between them is
    # a divergence — which would make this fixture prove itself. The clone's own
    # `origin` is deleted for `test_remote`'s reason: the Store is TOLD where the
    # remote is, and one quietly working off `.git/config` would pass while
    # ignoring the argument it was given.
    clone.remotes.delete("origin")

    app = create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}")
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        note = client.post(
            "/api/record",
            json={
                "base_commit": head(client),
                "body": "Somebody said the halo exchange feels slow.\n",
                "fields": {"kind": "note", "title": "Halo exchange feels slow"},
            },
        )
        assert note.status_code == 201, note.text
        review = review_on(client, note.json()["id"])

        confirmed, rewritten = force_fork(client, origin, plan)

        yield Forked(client, plan, origin, confirmed, rewritten, note.json()["id"], review)


def review_on(client: TestClient, note: str) -> tuple[str, str]:
    """A suggestion thread on `note`, and the ids of the thread and its comment.

    Planted while the store is still open, so the routes that act on a thread
    are refused by the gate rather than by not finding one: a 404 there would
    be this census watching the wrong refusal."""
    anchor = client.post(
        f"/api/comments/{note}/anchor",
        json={"base_commit": head(client), "selected": "halo exchange", "startline": 1,
              "endline": 1},
    )
    assert anchor.status_code == 200, anchor.text
    made = client.post(
        f"/api/comments/{note}",
        json={"base_commit": head(client), "body": "Which one?", "anchor": anchor.json(),
              "suggestion": "halo swap"},
    )
    assert made.status_code == 200, made.text
    thread = index_of(client)["comments"][note]["threads"][0]
    return thread["id"], thread["comments"][0]["id"]


def wedged_writes(
    client: TestClient, note: str, review: tuple[str, str]
) -> dict[str, object]:
    """Every HTTP write route, driven once, against a store that refuses writes.

    A dict and not a list because the failures are read by name: "the asset
    upload answered 500" is a different piece of news from "the promote route
    did". Shared by the forked plan and the pile past its ceiling (section 14),
    because they are the two conditions the store's gate refuses whole — and a
    route the fork drives that the pile does not is a route that can drift.
    `note` is an inbox record made before the store closed, so `POST
    /api/promote` is driven with a real source, and `review` the thread and
    comment `review_on` planted on it.
    """
    base = head(client)
    thread, comment = review
    said = {"base_commit": base, "body": "x"}
    return {
        "POST /api/comments/{id}": client.post(f"/api/comments/{note}", json=said),
        "POST …/reply": client.post(f"/api/comments/{note}/{thread}/reply", json=said),
        "POST …/edit": client.post(f"/api/comments/{note}/{comment}/edit", json=said),
        "POST …/resolve": client.post(f"/api/comments/{note}/{thread}/resolve", json=said),
        "POST …/delete": client.post(f"/api/comments/{note}/{comment}/delete", json=said),
        "POST …/accept": client.post(f"/api/comments/{note}/{thread}/accept", json=said),
        "PATCH /api/record/{id}": save(client, OTHER, {"priority": "high"}, base=base),
        # The bulk door. Driven with two ids, because one id through this route
        # is the singular route's shape and would not exercise what is different
        # about it — and what is different is exactly what a forked plan has to
        # refuse whole rather than half.
        "PATCH /api/records": save_many(client, [OTHER, PITCH], {"priority": "high"}, base=base),
        # The kind door, driven at the same note `POST /api/promote` uses. It has
        # to be a change this route would otherwise ALLOW, or it refuses on its
        # own terms before the store is ever asked and this census would be
        # watching the wrong refusal: a note has no parent, nothing filed under
        # it, and carries none of the fields an issue does not read, so nothing
        # stands between the request and the wedged store.
        "POST /api/rekind": rekind(client, note, "issue", base=base, confirming=True),
        "POST /api/record": create(client, {"kind": "note", "title": "made while wedged"}),
        "DELETE /api/record/{id}": remove(client, DONE, base=base),
        "POST /api/promote": client.post(
            "/api/promote", json={"source": note, "kind": "pitch", "base_commit": base}
        ),
        "PUT /api/cycle/{number}": client.put(
            "/api/cycle/41",
            json={
                "base_commit": base,
                "fields": {"starts_on": "2026-09-01", "reviews_on": "2026-10-01"},
            },
        ),
        "PUT /api/icon": client.put("/api/icon", json={"icon": "fox"}),
        "POST /api/asset": upload(client, PNG),
        # No pre-existing drawing needed for either: `put_drawing` calls
        # `_refuse_forked`/`_refuse_swamped` before it ever reads a blob, so
        # the gate fires on a minted id and a made-up `if-match` alike.
        "POST /api/drawing": client.post(
            "/api/drawing", content=PNG, headers={"content-type": "image/png"}
        ),
        "PUT /api/drawing/{drawing_id}": client.put(
            "/api/drawing/draw-000000",
            content=PNG,
            headers={"content-type": "image/png", "if-match": '"0000000000000000"'},
        ),
    }


def test_every_write_route_refuses_in_words_while_the_plan_is_forked(forked: Forked):
    """Eleven routes, not the one the audit happened to test — and the refusal
    they briefly lost when the push left the request path, restored at the gate.

    The write path cannot meet the fork any more, and for one revision of this
    branch nothing else refused either: each route committed onto a backlog the
    parked pusher can never land, which on an in-memory filesystem is a pile
    the first idle recycle discards — data loss with a 200 on every step of
    the way in. A fork is never resolved automatically and no page reads
    /api/health, so the person hears about it here, at the moment they act, in
    the force-push guard's own words plus what to do about them. The pile
    thresholds and the banner are piece 4's escalation (design/deferred-push.md,
    "Saying it on the page"); refusing a fork is the floor under it.

    The inventory is checked against the app's own router rather than typed out,
    so an eleventh write route cannot be added without either being driven here or
    being named as one that never touches the store.
    """
    exempt = {
        # Renders markdown and answers with it. No store, no commit, and it
        # answers an anonymous visitor.
        ("POST", "/api/preview"),
        # The same, one level up: it renders one record's SLIDES from settings
        # that have not been saved, so the editor's preview pane and the
        # projector are one drawing rather than two renderers agreeing by
        # accident. A POST because the unsaved slide goes in the body — a
        # personalised slide carries prose, and prose does not belong in a query
        # string. It reads the store to inline the pictures, at a commit, the
        # way every rendered page does; it opens no write and reaches no
        # `store.write`, so a forked plan is not something it can make worse.
        ("POST", "/api/slide/preview"),
        # Clears a cookie.
        ("POST", "/logout"),
        # Sets or clears one: which listed person a shared tailnet device
        # writes as. Reaches no store.
        ("POST", "/api/as"),
        # Reads what a kept edit clashes with against the tip, and the body a
        # choice of sides comes to. A POST because a kept body can be a whole
        # document; it reads the store at two commits and writes nothing, so
        # the save it leads to is the PATCH above, which is driven.
        ("POST", "/api/clashes/{record_id}"),
        # Marks a parked commit settled, which the pusher answers by deleting a
        # branch on the remote; no commit is made and no store write is opened.
        ("POST", "/api/parked/{sha}/settled"),
        # Turns a selection into an anchor: reads the record at a commit and
        # answers where the words are. A POST because a selection is text.
        ("POST", "/api/comments/{record_id}/anchor"),
    }
    answers = wedged_writes(forked.client, forked.note, forked.review)
    driven = {
        ("PATCH", "/api/record/{record_id}"),
        ("PATCH", "/api/records"),
        ("POST", "/api/rekind"),
        ("POST", "/api/record"),
        ("DELETE", "/api/record/{record_id}"),
        ("POST", "/api/promote"),
        ("PUT", "/api/cycle/{number}"),
        ("PUT", "/api/icon"),
        ("POST", "/api/asset"),
        ("POST", "/api/drawing"),
        ("PUT", "/api/drawing/{drawing_id}"),
        ("POST", "/api/comments/{record_id}"),
        ("POST", "/api/comments/{record_id}/{thread_id}/reply"),
        ("POST", "/api/comments/{record_id}/{item_id}/edit"),
        ("POST", "/api/comments/{record_id}/{thread_id}/resolve"),
        ("POST", "/api/comments/{record_id}/{comment_id}/delete"),
        ("POST", "/api/comments/{record_id}/{thread_id}/accept"),
    }
    routed = {
        (method, route.path)
        for route in forked.client.app.routes
        for method in getattr(route, "methods", ())
        if method in {"POST", "PATCH", "PUT", "DELETE"}
    }

    assert routed == driven | exempt, (
        "a write route this suite does not drive: a route added without a line "
        f"here is a route that can go back to answering a traceback — {routed ^ (driven | exempt)}"
    )
    assert len(answers) == len(driven)

    for name, response in answers.items():
        assert response.status_code == 503, f"{name}: {response.status_code} {response.text}"
        assert response.headers["content-type"].startswith("application/json"), (
            f"{name}: an answer nobody can parse is how every page printed 'refused'"
        )
        detail = response.json()["detail"]
        # The guard's own sentence, carrying both shas — not a wording this
        # route invented — and then what to do: a person, not a retry.
        assert forked.confirmed[:7] in detail and forked.rewritten[:7] in detail, (
            f"{name}: {detail}"
        )
        assert "no longer contains" in detail, f"{name}: {detail}"
        assert "by hand" in detail, f"{name} refused without saying what to do: {detail}"


def test_a_refused_save_adds_nothing_to_the_pile_a_recycle_would_discard(forked: Forked):
    """The half of the refusal that is about the person's text.

    `tasks/task-c00002.md` was touched by neither history, so no per-path
    question could refuse this save — the fork is a property of the branch.
    Accepted, the edit would become a commit only this disk holds, behind a
    pusher parked for good; the first idle recycle would discard it, long
    after the editor let go of the draft on the strength of the 200. Refused,
    the only copy stays where the person can still see it: every write site in
    `render/` treats !response.ok as "the edit is still unsaved" (section C8,
    tests/test_writes.py drives the shipped scripts on exactly this answer).
    """
    before = git_head(forked.plan)
    pile = forked.client.get("/api/health").json()["unpushed"]

    response = save(forked.client, OTHER, {"priority": "high"})

    assert response.status_code == 503, response.text
    assert git_head(forked.plan) == before, "refused, but committed anyway"
    assert forked.client.get("/api/health").json()["unpushed"] == pile, (
        "a save the person was told was refused still joined the pile a recycle discards"
    )


def test_a_forked_plan_is_not_spelled_as_the_code_the_pages_read_as_a_conflict(forked: Forked):
    """The status code, checked against what the browser already does with one.

    409 is the code that reads right and is the one that must not be used: four
    JavaScript call sites branch on it before they look at anything else, and
    `refusal()` answers a 409 out of `answer.conflict` — the report naming the
    file and each field that disagreed. A fork carries no such report, so a 409
    would paint the conflict box empty and say "somebody else changed this
    first", which describes something a reload fixes.

    The statuses are read out of the shipped scripts rather than listed here,
    so a page that starts special-casing some other number brings this test
    with it: no answer a forked plan gives, on the write or on health, may be
    a number the pages read as something else, because a page that reads "the
    remote lost your history" as "somebody else edited this record" sends a
    person reloading at a wall.
    """
    response = save(forked.client, OTHER, {"priority": "high"})
    special = {int(n) for n in re.findall(r"status\s*===\s*(\d{3})", render_source())}

    assert special, "the sweep found no status branch at all, so it proved nothing"
    assert response.status_code == 503, response.text
    assert response.status_code not in special, (
        f"a forked plan answers {response.status_code}, which the pages already "
        f"read as something else: {sorted(special)}"
    )
    assert "detail" in response.json(), (
        "every write site in `render/` falls through `!response.ok` to "
        "`refusal(answer, status)`, which reads `answer.detail`"
    )
    health = forked.client.get("/api/health")
    assert health.status_code not in special, (
        f"the fork's own answer, {health.status_code}, is a number the pages "
        f"already read as something else: {sorted(special)}"
    )
    assert "detail" in health.json(), (
        "the other surface that reports the fork has to carry the sentence too"
    )


def test_no_write_route_escapes_the_refusal():
    """Read as syntax, because this is a shape rather than a string.

    Every `store.write`, `store.write_all` and `store.put_asset` in `web.py` is
    either the first argument to `_write_or_refuse` or inside `_commit_room`,
    which answers over its socket instead. `grep -c exception_handler web.py`
    answered 0 for the whole of the outage this fixes, and the seven routes were
    each one missing `except` away from a traceback; nothing held the shape they
    were missing, so nothing said when the eighth was added either.
    """
    import ast

    from openproj import web

    WRITERS = {"write", "write_all", "put_asset", "put_drawing", "remove"}
    tree = ast.parse(Path(web.__file__).read_text(encoding="utf-8"))

    def writes(node) -> list[ast.Attribute]:
        return [
            found
            for found in ast.walk(node)
            if isinstance(found, ast.Attribute)
            and isinstance(found.value, ast.Name)
            and found.value.id == "store"
            and found.attr in WRITERS
        ]

    room = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef) and node.name == "_commit_room"
    )
    refused = {
        id(call.args[0])
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "_write_or_refuse"
        and call.args
    }
    the_rooms = {id(node) for node in writes(room)}

    assert refused, "nothing goes through the refusal, so the fix is not wired up"
    assert len(the_rooms) == 1, (
        "the room is documented as ending in exactly one `store.write`; that is "
        f"what makes it the one exemption here, and it now has {len(the_rooms)}"
    )
    escaped = [node.lineno for node in writes(tree) if id(node) not in refused | the_rooms]
    assert not escaped, (
        f"web.py:{escaped} writes to the store outside `_write_or_refuse`, so a "
        "forked plan answers it with a traceback"
    )


def test_the_other_failures_the_tuple_names_are_answered_too():
    """`WRITE_FAILURES` names five classes and a divergence is one of them.

    The other four went to the same place and got the same twenty-one bytes, so
    they are answered here rather than left for the next audit to find. Each arm
    is a decision: an `HTTPException` is already an answer and passes through
    untouched, so a 404 does not become a 503 on its way out of a write; a held
    writer lock is not a bug in this service either, and its own message already
    names the pid and how to clear it; and a failure nobody has named still says
    its class out loud instead of shrugging — the same last arm, in the same
    words, that `_commit_room` writes for the room.
    """
    from fastapi import HTTPException

    from openproj.store import StoreLocked
    from openproj.web import _refusal

    passed_through = HTTPException(404, "no record 'task-zzzzzz'")
    assert _refusal(passed_through) is passed_through

    locked = _refusal(StoreLocked("another openproj writer already holds x (pid 41)."))
    assert locked.status_code == 503
    assert "pid 41" in locked.detail
    assert "Nothing was written" in locked.detail

    unnamed = _refusal(pygit2.GitError("the odb is not there"))
    assert unnamed.status_code == 500, (
        "a git error really is this service failing at something it should manage"
    )
    assert "GitError" in unnamed.detail and "the odb is not there" in unnamed.detail

    # And the sentence the room writes for the same class, so the two surfaces
    # cannot drift into describing one failure two ways.
    from openproj import web

    room = Path(web.__file__).read_text(encoding="utf-8")
    assert room.count('f"that save did not go through: ') == 2, (
        "the room writes this sentence for the room and `_refusal` writes it for "
        "the pages; one of the two has changed wording, so a person meeting the "
        "same failure on the two surfaces is now told two different things"
    )


# --------------------------------------------------------------------------- #
# 14. The pile says so loudly, and then stops taking more
#
# The escalation's last rung (design/deferred-push.md, "Saying it on the page"):
# past FIFTY unpushed commits or TEN MINUTES since anything landed — whichever
# comes first — every write answers the 503 the forked plan already uses,
# because on Cloud Run the filesystem is memory and a 200 onto a pile that is
# not landing is data loss with a receipt. Below both thresholds nothing
# reddens: every save is briefly unpushed now, and an alarm that fires on the
# ordinary two-second window is an alarm people learn to ignore — which is how
# the one that matters gets missed.
#
# Both numbers are spelled out in these tests rather than imported from
# `store.py`, because the numbers ARE the decision: a test that derived its
# pile from the constant would go on passing however the constant drifted.
# --------------------------------------------------------------------------- #


@contextlib.contextmanager
def draining_nowhere(tmp_path: Path, pile: list[tuple[int | None, str]]):
    """(client, plan) — a live app whose pusher cannot land anything.

    Cloned from a seeded origin so `refs/remotes/origin/main` exists: that
    tracking ref is the floor `unpushed` is counted from, and a pile built
    BEFORE the store opens — the only way to build a ten-minute-old one without
    waiting ten minutes — needs it. This is why, unlike `with_a_remote`, the
    clone's own remote is KEPT: deleting it deletes the tracking ref, and the
    store would then count from the tip it opened at, which is above the pile.
    The store is then told the remote is a path that does not exist, so every
    pass of the pusher answers "unreachable" and the pile stays exactly as
    built. `pile` is (author time, message) per commit, oldest first; None is
    now.
    """
    origin = tmp_path / "origin.git"
    pygit2.init_repository(str(origin), bare=True, initial_head="main")
    commit_directly(origin, SEED, "seed the corpus")
    plan = tmp_path / "plan.git"
    pygit2.clone_repository(f"file://{origin}", str(plan), bare=True)
    for when, message in pile:
        commit_directly(plan, SEED, message, when=when)
    app = create_app(plan, auth="dev", secret=SECRET, remote=f"file://{tmp_path / 'gone'}")
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        yield client, plan


def test_the_fiftieth_stranded_commit_closes_every_write_route(tmp_path: Path):
    """The commit-count half of the pile ceiling, driven with every commit
    FRESH so the ten-minute clock provably cannot be the threshold that fired
    — a count that never fires and a clock that never fires are two different
    regressions, and a test that could pass on either would hold neither.

    Written failing against a store that accepted the fifty-first write with a
    2xx: fifty commits is more than a betting table generates in the ten-minute
    window (design/deferred-push.md, "Saying it on the page"), so a pile that
    deep is a pusher that is not landing, and every commit accepted onto it is
    one more thing the first idle recycle discards.
    """
    with draining_nowhere(tmp_path, [(None, f"stranded save {n}") for n in range(1, 49)]) as (
        client,
        plan,
    ):
        # Two short of the ceiling, so the gate must still be open: this note
        # and the comment thread on it are that proof and the last two commits.
        note = create(
            client,
            {"kind": "note", "title": "the forty-ninth commit"},
            body="Somebody said the halo exchange feels slow.\n",
        )
        assert note.status_code == 201, note.text
        review = review_on(client, note.json()["id"])
        assert client.get("/api/health").json()["unpushed"] == 50

        before = git_head(plan)
        answers = wedged_writes(client, note.json()["id"], review)

        for name, response in answers.items():
            assert response.status_code == 503, f"{name}: {response.status_code} {response.text}"
            detail = response.json()["detail"]
            # What is stranded, by count — the number a person can weigh...
            assert "50 commits" in detail, f"{name}: {detail}"
            assert "not reached GitHub" in detail, f"{name}: {detail}"
            # ...and what to do, in the forked refusal's own frame: the same
            # "nothing was written, whole plan" skeleton, with the one honest
            # difference — this condition clears on its own, so trying again
            # later is the right move here and a lie there.
            assert "nothing was written" in detail, f"{name}: {detail}"
            assert "try again" in detail, f"{name} refused without saying what to do: {detail}"
        assert git_head(plan) == before, "refused, but committed anyway"
        assert client.get("/api/health").json()["unpushed"] == 50, (
            "a refused write still joined the pile a recycle discards"
        )


def test_a_pile_ten_minutes_stale_closes_the_store_however_small_it_is(tmp_path: Path):
    """The clock half of the ceiling, driven with a pile of ONE so the fifty-
    commit count provably cannot be the threshold that fired.

    Ten minutes is long enough to ride out a GitHub outage and short enough
    that a wedged pusher is caught inside one working session
    (design/deferred-push.md, "Saying it on the page"). And past the ceiling
    /api/health goes red with the same sentence, because past it the write half
    of this service is genuinely down — a 200 there would be a flag that is
    honest and unread, which is the fork's outage again.
    """
    aged = int(time.time()) - 11 * 60
    with draining_nowhere(tmp_path, [(aged, "a save nobody landed")]) as (client, plan):
        assert client.get("/api/health").json()["unpushed"] == 1

        before = git_head(plan)
        answer = save(client, TASK, {"priority": "high"})

        assert answer.status_code == 503, answer.text
        detail = answer.json()["detail"]
        assert "11 minutes" in detail, detail
        assert "nothing was written" in detail, detail
        assert "try again" in detail, detail
        assert git_head(plan) == before, "refused, but committed anyway"

        health = client.get("/api/health")
        assert health.status_code == 503, "the write half is down and health said 200"
        payload = health.json()
        assert payload["ok"] is False
        assert "11 minutes" in payload["detail"], payload["detail"]
        # The operator's first instinct is the destructive one, here exactly as
        # on a fork: on this filesystem a restart clears the pile by discarding
        # it.
        assert "restart" in payload["detail"], payload["detail"]


def test_below_the_ceiling_saves_land_and_health_reports_the_pile_quietly(tmp_path: Path):
    """The alarm-fatigue half of the decision, held from both surfaces.

    A pile three commits deep and five minutes old is GitHub having been away
    for a moment: the pusher retries on its own clock and the pile drains with
    nobody doing anything. So a save still answers 2xx, and /api/health answers
    200 while CARRYING the pile — `unpushed`, `oldest_unpushed_age`, `parked`
    are the numbers the shell's banner reads, and a key that appears only when
    things are bad is a key a JSON path breaks on. An alarm that fired here
    would fire on every save and be ignored by the day it mattered.
    """
    pile = [(int(time.time()) - 5 * 60, "a save GitHub missed"), (None, "and another")]
    with draining_nowhere(tmp_path, pile) as (client, plan):
        answer = save(client, TASK, {"priority": "high"})

        assert answer.status_code == 200, answer.text
        assert answer.json()["pushed"] is False

        health = client.get("/api/health")
        assert health.status_code == 200, "a pile below the ceiling went red: alarm fatigue"
        payload = health.json()
        assert payload["ok"] is True
        assert payload["detail"] is None
        assert payload["unpushed"] == 3
        assert 300 <= payload["oldest_unpushed_age"] < 600, payload["oldest_unpushed_age"]
        assert payload["parked"] == 0


def test_the_shells_banner_gets_loud_when_the_pile_stops_draining(client: TestClient):
    """The middle rung of the escalation, between the quiet per-row mark and
    the 503: a banner in the shell — every live page, because the graph, the
    timeline and the cycles rely on it — that says how many saves are stranded
    and where the parked ones went.

    Quiet on the ordinary save's two-second window, for the same alarm-fatigue
    reason /api/health stays green below the ceiling; loud once the oldest
    unpushed save is a minute old, because an ordinary push lands in about two
    seconds; and down again on its own when the pile drains.
    """
    from test_injection import run_js

    answer = run_js(
        client.get("/timeline").text,
        "(() => {"
        "  const look = () => ({hidden: pile.hidden, said: pile.textContent});"
        "  const readings = {};"
        "  showPile({unpushed: 1, oldest_unpushed_age: 2.1, parked: 0});"
        "  readings.ordinary = look();"
        "  showPile({unpushed: 12, oldest_unpushed_age: 241.0, parked: 0});"
        "  readings.stuck = look();"
        "  showPile({unpushed: 12, oldest_unpushed_age: 301.0, parked: 2});"
        "  readings.parked = look();"
        "  showPile({unpushed: 0, oldest_unpushed_age: null, parked: 0});"
        "  readings.drained = look();"
        "  return readings;"
        "})()",
        page=True,
    )

    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    got = answer["value"]
    assert got["ordinary"]["hidden"] is True, (
        "the banner spoke on an ordinary save's two-second window — wallpaper "
        f"by the day it matters: {got['ordinary']['said']!r}"
    )
    assert got["stuck"]["hidden"] is False, "the pile stopped draining and the banner said nothing"
    assert "12 saves" in got["stuck"]["said"], got["stuck"]["said"]
    assert "4 minutes" in got["stuck"]["said"], got["stuck"]["said"]
    assert "not on GitHub" in got["stuck"]["said"], got["stuck"]["said"]
    # The parked ones are named separately, and named as stranded HERE:
    # `Condition.parked` counts the local stranded refs `_settle` deletes on
    # push confirmation, so a nonzero count is saves GitHub does not hold in
    # any form yet — the branch and its pull request exist only after that.
    assert "2 saves" in got["parked"]["said"], got["parked"]["said"]
    assert "openproj/stranded" in got["parked"]["said"], got["parked"]["said"]
    assert "only on this server" in got["parked"]["said"], got["parked"]["said"]
    assert got["drained"]["hidden"] is True, "the pile drained and the banner stayed up"


def test_the_banner_reads_the_numbers_health_reports(client: TestClient):
    """The banner's numbers come from /api/health — the one reading the write
    gate also refuses on, so the banner and the 503 cannot disagree about the
    same pile — and they are read off the BODY whatever the status: past the
    ceiling the route answers 503 and still carries them, and that answer is
    exactly the one this banner exists for.
    """
    from test_injection import run_js

    red = {
        "ok": False,
        "unpushed": 50,
        "oldest_unpushed_age": 660.0,
        "parked": 1,
        "detail": "50 commits saved here...",
    }
    answer = run_js(
        client.get("/table").text,
        "(async () => {"
        "  let asked = null;"
        "  globalThis.fetch = url => {"
        "    asked = String(url);"
        "    return Promise.resolve({status: 503, ok: false,"
        f"     json: () => Promise.resolve({json.dumps(red)})}});"
        "  };"
        "  await readPile();"
        "  return {asked, hidden: pile.hidden, said: pile.textContent};"
        "})()",
        page=True,
    )

    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    got = answer["value"]
    assert got["asked"] == "/api/health", got["asked"]
    assert got["hidden"] is False, "a 503's body carries the numbers and was not read"
    assert "50 saves" in got["said"], got["said"]
    assert "11 minutes" in got["said"], got["said"]


def test_the_banner_does_not_call_a_parked_save_safe_before_its_branch_is_pushed(
    tmp_path: Path,
):
    """`Condition.parked` counts the local `refs/openproj/stranded-*` refs, and
    `_settle` deletes each one the moment its branch push is confirmed on the
    remote — so `parked > 0` names saves GitHub does not hold IN ANY FORM yet,
    the ones this container would still lose. The banner read that number and
    said the opposite: parked on branches in the plan repository, each with a
    pull request to resolve it. That is the state AFTER the push lands, which
    is exactly when the count drops to zero and the sentence disappears — so
    the reassurance showed only while it was false, and a person reading it
    stopped worrying at the one moment the work still dies with the server.

    Asked of a real store in both states: a stranded ref the pusher has not
    landed (parked: 1 — the banner must call the work stranded here), then the
    ref deleted exactly as `_settle` does on confirmation (parked: 0 — nothing
    left to warn about).
    """
    from test_injection import run_js

    with draining_nowhere(tmp_path, [(None, "a save that cannot replay")]) as (
        client,
        plan,
    ):
        repo = pygit2.Repository(str(plan))
        sha = str(repo.head.target)
        # The state `_park` leaves and nothing has settled: the branch push is
        # not confirmed, so this container is the commit's only holder.
        repo.references.create(f"refs/openproj/stranded-{sha}", sha)
        stranded_here = client.get("/api/health").json()
        assert stranded_here["parked"] == 1
        # And the state after `_settle`: the remote confirmed the branch, the
        # ref is dropped, and the store honestly reports nothing at risk.
        repo.references.delete(f"refs/openproj/stranded-{sha}")
        confirmed = client.get("/api/health").json()
        assert confirmed["parked"] == 0

        answer = run_js(
            client.get("/table").text,
            "(() => {"
            "  const look = () => ({hidden: pile.hidden, said: pile.textContent});"
            f"  showPile({json.dumps(stranded_here)});"
            "  const stranded = look();"
            f"  showPile({json.dumps(confirmed)});"
            "  const landed = look();"
            "  return {stranded, landed};"
            "})()",
            page=True,
        )

    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    got = answer["value"]
    assert got["stranded"]["hidden"] is False, "a parked save is the loud case and the banner hid"
    said = got["stranded"]["said"]
    assert "only on this server" in said, said
    assert "openproj/stranded" in said, said
    # The old sentence's promise, verbatim: a pull request exists only once
    # `_settle` has run — and `_settle` is also what removes this count.
    assert "pull request" not in said, f"the banner called stranded work safe: {said!r}"
    assert got["landed"]["hidden"] is True, (
        "the branch is confirmed on the remote and the banner still cried: "
        f"{got['landed']['said']!r}"
    )


def test_the_banner_appears_with_nobody_calling_showpile_by_hand(client: TestClient):
    """The wiring, not the function: an audit deleted the load-time
    `readPile()`, the `setInterval(readPile, PILE_POLL_MS)` poll and the
    `openproj:landed` re-ask from the shell, and every banner test above stayed
    green because each drives `showPile` or `readPile` by hand. In production
    that deletion is a banner that never appears at all. So this one never
    touches either function — the page loads, a landed frame arrives on the
    page's own stream, the minute passes — and the banner must move on its own
    each time, against a different scripted `/api/health` body per ask, so each
    wire is pinned by a state change only that wire can have caused.
    """
    from test_injection import run_js

    loud = {
        "ok": True,
        "unpushed": 12,
        "oldest_unpushed_age": 241.0,
        "parked": 0,
        "detail": None,
    }
    drained = {
        "ok": True,
        "unpushed": 0,
        "oldest_unpushed_age": None,
        "parked": 0,
        "detail": None,
    }
    loud_again = {
        "ok": True,
        "unpushed": 7,
        "oldest_unpushed_age": 130.0,
        "parked": 0,
        "detail": None,
    }
    frame = {"t": "landed", "landed": "a" * 40, "remapped": {}, "parked": []}
    answer = run_js(
        client.get("/table").text,
        "(async () => {"
        "  const look = () => ({hidden: pile.hidden, said: pile.textContent});"
        # readPile's fetch chain settles over a few microtask turns and the
        # driver's clock never fires on its own, so settling is yielding a
        # handful of turns — never a call into the code under test.
        "  const settle = async () => { for (let i = 0; i < 10; i++) await null; };"
        "  await settle();"
        "  const boot = look();"
        f" source.onmessage({{data: JSON.stringify({json.dumps(frame)})}});"
        "  await settle();"
        "  const reasked = look();"
        "  const onTheClock = __interval();"
        "  await settle();"
        "  const polled = look();"
        "  return {boot, reasked, onTheClock, polled};"
        "})()",
        page=True,
        health=[loud, drained, loud_again],
    )

    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    got = answer["value"]
    assert got["boot"]["hidden"] is False, (
        "a loud pile at load and the banner never appeared: the load-time readPile() is gone"
    )
    assert "12 saves" in got["boot"]["said"], got["boot"]["said"]
    # The re-ask: a landed frame is the news changing, and the banner asked
    # again on its own — the second scripted body says the pile drained.
    assert got["reasked"]["hidden"] is True, (
        "the pile drained on a landed frame and the banner never re-asked: the "
        f"openproj:landed listener is gone: {got['reasked']['said']!r}"
    )
    assert got["onTheClock"] >= 1, "nothing registered on the clock: the minute poll is gone"
    # The poll: the banner is down at this point, so only the interval firing
    # can have raised it — and with the third body's numbers, so a stale
    # sentence cannot pass for a fresh read.
    assert got["polled"]["hidden"] is False, (
        "the pile grew back and the minute poll never noticed: the poll is gone"
    )
    assert "7 saves" in got["polled"]["said"], got["polled"]["said"]


def test_a_hidden_tab_lets_its_stream_go_and_catches_up_when_shown(client: TestClient):
    """An open stream is billed instance time on Cloud Run, so a tab left in the
    background kept the service billed all night. Hidden, the page lets the
    stream go when the server closes it and does not poll. Shown again, it
    listens again and says if the plan moved meanwhile."""
    from test_injection import run_js

    quiet = {"ok": True, "unpushed": 0, "oldest_unpushed_age": None, "parked": 0, "detail": None}
    page = client.get("/table").text
    # The first read is the commit the page was drawn from, so it is not news.
    drawn = re.search(r'data-drawn="([0-9a-f]{40})"', page).group(1)
    answer = run_js(
        page,
        "(async () => {"
        # Fifty turns and not ten: shown again, the page asks `/api/news` what it
        # missed after the health read, which is a second fetch to settle.
        "  const settle = async () => { for (let i = 0; i < 50; i++) await null; };"
        "  const look = () => ({streams: __streams(), moved: !moved.hidden,"
        "                       said: moved.innerHTML});"
        "  await settle();"
        "  __drop();"
        "  const visible = look();"
        "  __hide();"
        "  __drop();"
        "  __interval();"
        "  await settle();"
        "  const hidden = look();"
        "  __show();"
        "  await settle();"
        "  return {visible, hidden, shown: look()};"
        "})()",
        page=True,
        health=[{**quiet, "head": drawn}, {**quiet, "head": "b" * 40}],
    )

    assert not answer["errors"], answer["errors"]
    got = answer["value"]
    # A visible tab leaves the reconnect to the browser
    assert got["visible"]["streams"] == {"opened": 1, "open": 1}, got["visible"]
    assert got["hidden"]["streams"]["open"] == 0, "a hidden tab kept its stream open"
    # The second head is only read by a poll, so a hidden poll would raise the banner here
    assert not got["hidden"]["moved"], "a hidden tab polled /api/health"
    assert got["shown"]["streams"] == {"opened": 2, "open": 1}, got["shown"]
    assert got["shown"]["moved"], "the plan moved while the tab was hidden and nobody said so"
    assert "The plan changed." in got["shown"]["said"], got["shown"]["said"]


@pytest.mark.parametrize(
    ("remote", "linked"),
    [
        ("https://github.com/kilnlab/plan.git", "https://github.com/kilnlab/plan"),
        # The remote every test and development run uses, which has no page.
        ("file:///srv/origin.git", None),
        ("", None),
    ],
)
def test_the_footer_links_the_plan_only_when_its_remote_is_on_github(
    repo_path: Path, remote: str, linked: str | None
):
    """The footer's `plan` and sha link into the plan repository on GitHub, and
    only `plan_repository`'s allowlist decides that there is one.

    Without the `with`, so the lifespan never starts a pusher that would try to
    reach github.com: drawing a page does not need one.
    """
    app = create_app(repo_path, auth="dev", secret=SECRET, remote=remote, credentials=object())
    page = TestClient(app).get("/table").text
    (head,) = [el for el in elements(page) if el.attrs.get("id") == "planhead"]
    assert head.attrs.get("data-plan") == linked, head.attrs


@pytest.mark.parametrize(
    ("remote", "plan_url", "linked"),
    [
        # A forge on the loopback: the push address is no page, so it is named.
        (
            "file:///srv/origin.git",
            "https://git.ciccia.synology.me/jacopo/plan-d/",
            "https://git.ciccia.synology.me/jacopo/plan-d",
        ),
        # Named, it wins over the page a GitHub remote would give.
        (
            "https://github.com/kilnlab/plan.git",
            "https://mirror.example.org/kilnlab/plan",
            "https://mirror.example.org/kilnlab/plan",
        ),
    ],
)
def test_a_plan_url_the_deployment_names_is_where_the_footer_links(
    repo_path: Path, remote: str, plan_url: str, linked: str
):
    app = create_app(
        repo_path, auth="dev", secret=SECRET, remote=remote, credentials=object(), plan_url=plan_url
    )
    page = TestClient(app).get("/table").text
    (head,) = [el for el in elements(page) if el.attrs.get("id") == "planhead"]
    assert head.attrs.get("data-plan") == linked, head.attrs
    assert "srv/origin" not in page and "kilnlab/plan.git" not in page, "the remote reached a page"


@pytest.mark.parametrize(
    "plan_url",
    [
        "javascript:alert(1)",
        "https://jacopo:f0rgej0@git.example.org/jacopo/plan",
        "https://git.example.org/jacopo/plan?x=1",
        "https://git.example.org/jacopo/plan#top",
        "//git.example.org/jacopo/plan",
        "ftp://git.example.org/jacopo/plan",
        'https://git.example.org/jacopo/plan" onmouseover="x',
    ],
)
def test_a_plan_url_that_is_not_a_repository_page_refuses_to_start(repo_path: Path, plan_url: str):
    """Refused rather than dropped: dropped, it is a footer with no link and
    nothing saying why. Userinfo would print a credential on every page."""
    with pytest.raises(ValueError, match="OPENPROJ_PLAN_URL"):
        create_app(repo_path, auth="dev", secret=SECRET, plan_url=plan_url)


# --- the open pull requests, live -------------------------------------------


def _plan_that_names_repositories(tmp_path: Path, named: str) -> Path:
    """The corpus, plus the one config key that turns this feature on."""
    path = tmp_path / "prs.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    seeded = dict(SEED)
    seeded["config/defaults.yaml"] = seeded["config/defaults.yaml"] + named
    commit_directly(path, seeded, "seed the corpus")
    return path


def _github_answering(pulls: dict[str, list[dict]], asked: list[str]):
    """A GitHub that answers from a dict, and writes down what was asked."""

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        for repository, open_now in pulls.items():
            if request.url.path == f"/repos/{repository}/issues":
                return httpx.Response(200, json=open_now)
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.MockTransport(answer)


def test_the_open_pull_requests_come_from_the_plan_and_are_cached(tmp_path: Path):
    """jcanton, 2026-08-25: "would it be possible to have a page connect to the
    network to get the actual list of PRs from the repos? ... we can even reduce
    the call frequency to every 5 minutes".

    Three things, and the first is the one that matters most.

    **The route takes no input.** A `?repo=` parameter would make this server a
    proxy that fetches any path on api.github.com that anybody can name, from an
    IP inside our project and with our token on it where the App has access. The
    repositories come from `config/defaults.yaml`, which is a file somebody
    committed to the plan — so the set this can ever ask about is the set the
    plan named, and a query string is ignored rather than honoured.

    **One call per repository per five minutes.** A completion filters as
    somebody types; without the cache the first burst after an expiry is one API
    call per keystroke against a rate limit shared with everything else this
    deployment does.

    **`{value, label}`**, which is the shape the combobox already reads, so the
    page merges this with what the corpus cites and needs no second code path.
    """
    asked: list[str] = []
    repo = _plan_that_names_repositories(
        tmp_path,
        "repositories: [https://github.com/kilnlab/kiln4py, https://github.com/griddle/griddle]\n",
    )
    app = create_app(
        repo,
        auth="dev",
        secret=SECRET,
        github_transport=_github_answering(
            {
                "kilnlab/kiln4py": [
                    {"number": 1403, "title": "Halo exchange drops a rank", "pull_request": {}}
                ],
                "griddle/griddle": [{"number": 1877, "title": "Scan carry"}],
            },
            asked,
        ),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        first = client.get("/api/prs")
        assert first.status_code == 200, first.text
        assert first.json() == {
            "prs": [
                {"value": "kilnlab/kiln4py#1403", "label": "PR · Halo exchange drops a rank"},
                {"value": "griddle/griddle#1877", "label": "issue · Scan carry"},
            ],
            "stale": False,
        }
        # Twice more, one of them naming a repository this plan does not: the
        # answer is the plan's either way, and nothing new is asked of GitHub.
        again = client.get("/api/prs")
        elsewhere = client.get("/api/prs?repo=torvalds/linux")
        assert again.json() == first.json()
        assert elsewhere.json() == first.json(), (
            "a query string reached the repositories this server will fetch"
        )
    assert asked == ["/repos/kilnlab/kiln4py/issues", "/repos/griddle/griddle/issues"], (
        f"three requests cost {len(asked)} calls to GitHub: {asked}"
    )


def test_a_github_that_will_not_answer_costs_the_completion_and_nothing_else(
    tmp_path: Path,
):
    """A refusal is not an error here.

    What this offers is a WIDENING of a list the page already has, so GitHub
    being down, rate-limited or unreachable answers with what is still cached and
    otherwise with nothing at all — the completion goes back to the corpus, which
    is where it was yesterday. `stale` says which, for a reader who wonders why a
    pull request opened a minute ago is not on the list.

    And a failure is retried at the ordinary interval, not on the next request: a
    GitHub that is down must not cost a call per keystroke.
    """
    asked: list[str] = []

    def broken(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(503, text="unavailable")

    repo = _plan_that_names_repositories(tmp_path, "repositories: [https://github.com/kilnlab/kiln4py]\n")
    app = create_app(repo, auth="dev", secret=SECRET, github_transport=httpx.MockTransport(broken))
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        answer = client.get("/api/prs")
        assert answer.status_code == 200, "a broken GitHub is not a broken page"
        assert answer.json() == {"prs": [], "stale": True}
        client.get("/api/prs")
    assert len(asked) == 1, f"the failure was retried per request: {asked}"


def test_the_open_pull_requests_are_not_offered_to_a_signed_out_visitor(tmp_path: Path):
    """The completion is drawn on the pages a writer gets, and this route spends
    a network call and a rate-limit slot every time it is not cached. A route
    that spends them for anybody who asks is a route that can be made to spend
    them all."""
    asked: list[str] = []
    repo = _plan_that_names_repositories(tmp_path, "repositories: [https://github.com/kilnlab/kiln4py]\n")
    app = create_app(
        repo,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        github_transport=_github_answering({"kilnlab/kiln4py": []}, asked),
    )
    with TestClient(app) as client:
        assert client.get("/api/prs").status_code == 403
    assert asked == [], "a signed-out visitor made this server call GitHub"


def _plan_citing(
    tmp_path: Path,
    cited: dict[str, list[str]],
    named: str = "repositories: [https://github.com/kilnlab/kiln4py]\n",
) -> Path:
    """The corpus with these references in `prs:`, and `kilnlab/kiln4py` named."""
    path = tmp_path / "states.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    seeded = dict(SEED)
    seeded["config/defaults.yaml"] += named
    for name, text in seeded.items():
        record = next((rid for rid in cited if name.endswith(f"/{rid}.md")), None)
        if record is None:
            continue
        lines = [line for line in text.split("\n") if not line.startswith("prs:")]
        at = next(i for i, line in enumerate(lines) if line.startswith("status:"))
        lines.insert(at + 1, f"prs: {json.dumps(cited[record])}")
        seeded[name] = "\n".join(lines)
    commit_directly(path, seeded, "seed the corpus")
    return path


def _github_with_states(
    states: dict[int, dict], asked: list[str], left: int = 50, closed: tuple[int, ...] = ()
):
    """A GitHub whose open list is empty, whose closed list holds `closed`, and
    which answers `/issues/N` from a dict.

    The closed list is written down as `.../issues?state=closed`, so that it is
    told apart from the open list, which costs a request nothing, and counted
    with the lookups, which share its budget.
    """

    def answer(request: httpx.Request) -> httpx.Response:
        listed = request.url.path.endswith("/issues")
        shut = request.url.params.get("state") == "closed"
        asked.append(request.url.path + ("?state=closed" if listed and shut else ""))
        if listed:
            body = [{"number": n, **states[n]} for n in closed] if shut else []
        else:
            number = int(request.url.path.rsplit("/", 1)[1])
            body = {"number": number, **states[number]}
        return httpx.Response(200, json=body, headers={"x-ratelimit-remaining": str(left)})

    return httpx.MockTransport(answer)


def _lookups(asked: list[str]) -> list[str]:
    """What a request spent its budget on: everything but the open list."""
    return [path for path in asked if not path.endswith("/issues")]


_MERGED = {"state": "closed", "closed_at": "2026-11-03T09:00:00Z",
           "pull_request": {"merged_at": "2026-11-03T09:00:00Z"}}
_UNMERGED = {"state": "closed", "closed_at": "2026-10-20T09:00:00Z",
             "pull_request": {"merged_at": None}}


def test_a_record_whose_pull_requests_landed_is_offered_done_and_nothing_is_written(
    tmp_path: Path,
):
    """jcanton, 2026-11-11: done once its pull requests are merged, shelved once
    they are all closed unmerged, and "go with the suggested version" — so the
    route says which records disagree with GitHub and writes nothing.

    One landed and one dropped is landed: a pull request closed and replaced by
    one that merged is the ordinary case. A record already done is not offered
    anything, nor is one with a pull request still open, and a reference to a
    repository the plan does not name is never looked up at all.
    """
    asked: list[str] = []
    repo = _plan_citing(
        tmp_path,
        {
            TASK: ["kilnlab/kiln4py#1", "kilnlab/kiln4py#2"],
            OTHER: ["kilnlab/kiln4py#3"],
            DONE: ["kilnlab/kiln4py#4"],
            PITCH: ["kilnlab/kiln4py#4", "kilnlab/kiln4py#5"],
            "proj-a10000": ["acme/elsewhere#9"],
        },
    )
    states = {1: _MERGED, 2: _UNMERGED, 3: _UNMERGED, 4: _MERGED, 5: {"state": "open"}}
    app = create_app(
        repo, auth="dev", secret=SECRET, github_transport=_github_with_states(states, asked)
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        before = head(client)
        first = client.get("/api/pr-states")
        assert first.status_code == 200, first.text
        assert first.json() == {
            "records": {
                TASK: {"verdict": "landed", "count": 2, "at": "2026-11-03"},
                OTHER: {"verdict": "dropped", "count": 1, "at": "2026-10-20"},
            },
            "pending": False,
        }
        looked_up = sorted(path for path in asked if "/issues/" in path)
        again = client.get("/api/pr-states")
        assert again.json() == first.json()
        assert head(client) == before, "asking where the pull requests stand wrote to the plan"
    assert looked_up == [f"/repos/kilnlab/kiln4py/issues/{n}" for n in (1, 2, 3, 4, 5)], asked
    assert not any("acme" in path for path in asked), "an unnamed repository was asked about"
    assert sorted(p for p in asked if "/issues/" in p) == looked_up, (
        "a closed reference was looked up a second time instead of being cached"
    )


def test_the_pull_request_states_spend_a_budget_and_say_what_is_left(tmp_path: Path):
    """Sixty calls an hour is what a deployment gets for a repository the App is
    not installed on. So a request looks up at most a few references, none once
    GitHub says the reserve is reached, and reports `pending` for the rest —
    which the next page that asks resolves."""
    asked: list[str] = []
    repo = _plan_citing(tmp_path, {TASK: [f"kilnlab/kiln4py#{n}" for n in range(1, 13)]})
    states = {n: _MERGED for n in range(1, 13)}
    app = create_app(
        repo, auth="dev", secret=SECRET, github_transport=_github_with_states(states, asked)
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        first = client.get("/api/pr-states").json()
        spent = len(_lookups(asked))
        second = client.get("/api/pr-states").json()
    assert first == {"records": {}, "pending": True}, first
    assert spent == STATE_LOOKUPS, f"one request looked up {spent} references"
    assert second["pending"] is False and TASK in second["records"], second

    asked.clear()
    (tmp_path / "starved").mkdir()
    cited = {TASK: ["kilnlab/kiln4py#1", "kilnlab/kiln4py#2"]}
    starved = _plan_citing(tmp_path / "starved", cited)
    app = create_app(
        starved,
        auth="dev",
        secret=SECRET,
        github_transport=_github_with_states(
            {1: _MERGED, 2: _MERGED}, asked, left=STATE_RESERVE - 1
        ),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        assert client.get("/api/pr-states").json() == {"records": {}, "pending": True}
    assert len(_lookups(asked)) == 1, f"it went on spending under the reserve: {asked}"


def test_a_recent_merge_is_suggested_on_the_first_page_after_a_cold_start(tmp_path: Path):
    """icon4py-plan cited 40 references, and a pull request merged four days
    earlier was 33rd in line at eight lookups a request — in a cache that Cloud
    Run, scaling to zero, wiped every hour or so. So `Mark done` was never
    offered. The repository's hundred most recently closed answer every recent
    merge in one call, and the first page that asks is told."""
    asked: list[str] = []
    cited = [f"kilnlab/kiln4py#{n}" for n in range(1, 41)]
    repo = _plan_citing(tmp_path, {TASK: cited})
    states = {n: _MERGED for n in range(1, 41)}
    app = create_app(
        repo,
        auth="dev",
        secret=SECRET,
        github_transport=_github_with_states(states, asked, closed=tuple(range(1, 41))),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        first = client.get("/api/pr-states").json()
    assert first == {
        "records": {TASK: {"verdict": "landed", "count": 40, "at": "2026-11-03"}},
        "pending": False,
    }
    assert _lookups(asked) == ["/repos/kilnlab/kiln4py/issues?state=closed"], asked


def test_the_references_of_a_record_already_done_are_not_looked_up(tmp_path: Path):
    """A record already done or shelved can be offered nothing, so asking GitHub
    about its pull requests spends the budget on an answer nobody reads — and on
    a plan where most of the work has landed, that was most of the budget."""
    asked: list[str] = []
    repo = _plan_citing(
        tmp_path,
        {DONE: [f"kilnlab/kiln4py#{n}" for n in range(1, 21)], TASK: ["kilnlab/kiln4py#30"]},
    )
    states = {n: _MERGED for n in [*range(1, 21), 30]}
    app = create_app(
        repo, auth="dev", secret=SECRET, github_transport=_github_with_states(states, asked)
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        first = client.get("/api/pr-states").json()
    assert first["records"] == {TASK: {"verdict": "landed", "count": 1, "at": "2026-11-03"}}
    assert first["pending"] is False
    assert [p for p in asked if "/issues/" in p] == ["/repos/kilnlab/kiln4py/issues/30"], asked


def test_where_the_pull_requests_stand_is_not_told_to_a_signed_out_visitor(tmp_path: Path):
    """The same reason `/api/prs` gives: a route that spends rate-limit calls for
    anybody who asks can be made to spend them all."""
    asked: list[str] = []
    repo = _plan_citing(tmp_path, {TASK: ["kilnlab/kiln4py#1"]})
    app = create_app(
        repo,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        github_transport=_github_with_states({1: _MERGED}, asked),
    )
    with TestClient(app) as client:
        assert client.get("/api/pr-states").status_code == 403
    assert asked == [], "a signed-out visitor made this server call GitHub"


def test_a_plan_that_names_no_repository_asks_nothing(tmp_path: Path):
    """Empty is the ordinary state of this setting and means one thing: the
    completion offers what the corpus already cites and the network is not
    touched. A tool that reached out because somebody had not yet said not to
    would be the opposite of the rule every page here is held to."""
    asked: list[str] = []
    repo = _plan_that_names_repositories(tmp_path, "")
    app = create_app(
        repo,
        auth="dev",
        secret=SECRET,
        github_transport=_github_answering({"kilnlab/kiln4py": []}, asked),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        assert client.get("/api/prs").json() == {"prs": [], "stale": False}
    assert asked == []


def test_a_repository_that_is_not_a_page_is_refused_and_named(
    tmp_path: Path,
):
    """This value ends up in a request this server makes, so it is an allowlist
    — `AGENTS.md` records what a denylist of URL spellings is worth.

    Refused rather than filtered, which is the bargain every other config value
    already has: the file is dropped and NAMED on every page, where a silent skip
    would leave somebody looking at a completion that offers nothing and no
    reason anywhere on the screen. `..` is the one worth a line of its own —
    `[\\w.-]+` admits it, and `/repos/../../x/pulls` is a request to an endpoint
    nobody wrote down.
    """
    repo = _plan_that_names_repositories(tmp_path, "repositories: ['../..']\n")
    app = create_app(repo, auth="dev", secret=SECRET)
    with TestClient(app) as client:
        page = client.get("/table")
        assert page.status_code == 200, "one bad config value must not take a page down"
        assert "config/defaults.yaml" in page.text, (
            "the file was dropped and the page does not say so"
        )


_WATCHFACE = "https://git.example.org/jacopo/watchface"


def _forgejo_answering(asked: list[httpx.Request], states: dict[int, dict] | None = None):
    """A Forgejo at git.example.org, and a GitLab at gitlab.com, writing down what was asked."""

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        path = request.url.path
        if request.url.host != "git.example.org":
            return httpx.Response(404, text="<h1>404</h1>")
        if path == "/api/v1/version":
            return httpx.Response(200, json={"version": "15.0.12"})
        if path == "/api/v1/repos/jacopo/watchface/issues":
            return httpx.Response(
                200, json=[{"number": 4, "title": "Second hand", "pull_request": {}}]
            )
        if path.startswith("/api/v1/repos/jacopo/watchface/issues/"):
            number = int(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"number": number, **(states or {})[number]})
        return httpx.Response(404, json={"message": "not found"})

    return httpx.MockTransport(answer)


def test_a_forgejo_repository_is_linked_and_read_on_its_own_forge(tmp_path: Path):
    """plan-d's code is on a Forgejo: `jacopo/watchface#3` links to that host's
    `/pulls/3`, and the completion and the done/shelved offers ask its API,
    never GitHub's."""
    asked: list[httpx.Request] = []
    repo = _plan_citing(
        tmp_path,
        {TASK: ["jacopo/watchface#3"], OTHER: ["jacopo/watchface#4"]},
        named=f"repositories: [{_WATCHFACE}]\n",
    )
    merged = {"state": "closed", "pull_request": {"merged": True, "merged_at": "2026-11-19T10:00Z"}}
    app = create_app(
        repo,
        auth="dev",
        secret=SECRET,
        github_transport=_forgejo_answering(asked, {3: merged}),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        page = client.get(f"/detail/{TASK}").text
        offered = client.get("/api/prs").json()
        states = client.get("/api/pr-states").json()

    links = [e.attrs.get("href") for e in elements(page) if e.tag == "a"]
    assert f"{_WATCHFACE}/pulls/3" in links
    assert not any("github.com/jacopo" in (href or "") for href in links)
    assert offered == {
        "prs": [{"value": "jacopo/watchface#4", "label": "PR · Second hand"}],
        "stale": False,
    }
    assert states["records"] == {TASK: {"verdict": "landed", "count": 1, "at": "2026-11-19"}}
    assert {r.url.host for r in asked} == {"git.example.org"}
    assert [r.url.path for r in asked].count("/api/v1/version") == 1, "the host was asked twice"


def test_a_repository_on_a_forge_openproj_cannot_read_is_named_and_never_read(tmp_path: Path):
    asked: list[httpx.Request] = []
    gitlab = "https://gitlab.com/someone/thing"
    repo = _plan_that_names_repositories(tmp_path, f"repositories: [{gitlab}]\n")
    app = create_app(repo, auth="dev", secret=SECRET, github_transport=_forgejo_answering(asked))
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        page = client.get("/table").text
        offered = client.get("/api/prs").json()

    warning = [e for e in elements(page) if e.attrs.get("id") == "forgewarn"]
    assert warning and gitlab in warning[0].attrs.get("title", ""), "the footer said nothing"
    assert offered == {"prs": [], "stale": False}
    assert [r.url.path for r in asked] == ["/api/v1/version"], "it read a forge it cannot read"


def test_the_push_token_goes_only_to_a_host_the_deployment_names(tmp_path: Path):
    """`repositories:` is a file anybody who can commit to the plan can edit, so a
    host named there must not be handed this server's token. The deployment's own
    `OPENPROJ_PLAN_URL` (or remote) is what says which host may have it."""
    from openproj.forge import ForgeToken

    asked: list[httpx.Request] = []
    elsewhere = "https://git.example.net/someone/else"

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.path == "/api/v1/version":
            return httpx.Response(200, json={"version": "15.0.12"})
        return httpx.Response(200, json=[])

    repo = _plan_that_names_repositories(
        tmp_path, f"repositories: [{_WATCHFACE}, {elsewhere}]\n"
    )
    app = create_app(
        repo,
        auth="dev",
        secret=SECRET,
        credentials=ForgeToken("jacopo", "f0rgej0"),
        plan_url="https://git.example.org/jacopo/plan",
        github_transport=httpx.MockTransport(answer),
    )
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        client.get("/api/prs")

    told = {(r.url.host, r.headers.get("authorization")) for r in asked}
    assert ("git.example.org", "token f0rgej0") in told
    assert {auth for host, auth in told if host == "git.example.net"} == {None}, told


def test_a_column_written_across_a_selection_is_one_commit(client: httpx.Client, repo_path: Path):
    """jcanton, 2026-08-26, on editing the same cell in several rows at once, and
    then on what that should leave behind: "one commit for the whole edit".

    A `git log` on a plan is the team's record of decisions, and it is the reason
    promotion and the cascading delete are one commit each. Six commits saying
    "status ready" describe six decisions that were never made — somebody made
    one, about six records, and the history should be able to say so.

    Asserted on the repository and not on the answer: three files in one commit
    with one parent is the claim, and a route that looped over the singular PATCH
    would answer 200 with a sha just the same.
    """
    before = git_head(repo_path)
    ids = [PROJECT, PITCH, OTHER]
    answer = save_many(client, ids, {"priority": "very_high"})
    assert answer.status_code == 200, answer.text

    after = git_head(repo_path)
    assert after != before
    commit = commit_at(repo_path, after)
    assert len(commit.parents) == 1, "a bulk write is one commit, not a merge"
    assert str(commit.parents[0].id) == before, "and it is written on the commit it was sent"
    touched = {
        delta.new_file.path for delta in commit.tree.diff_to_tree(commit.parents[0].tree).deltas
    }
    assert len(touched) == len(ids), f"one commit should hold {len(ids)} files, held {touched}"
    for record_id in ids:
        path = next(one for one in touched if record_id in one)
        assert "priority: very_high" in file_at(repo_path, after, path), record_id
    # The message names the count and the field, and the field name comes from
    # the model's own order rather than from the payload — see `_named`.
    assert commit.message.splitlines()[0] == f"{len(ids)} records: priority"


def test_a_bulk_write_that_would_refuse_any_record_writes_none(
    client: httpx.Client, repo_path: Path
):
    """The half-done state is the whole reason this route exists rather than a
    loop over the singular one, so it is the thing to test hardest.

    A selection with one impossible record in it — a status no vocabulary
    defines — must leave the repository exactly where it was. Written as a loop,
    the records before the bad one are already committed on a protected branch by
    the time it refuses, and nothing on the client can say which those were.
    """
    before = git_head(repo_path)
    answer = save_many(client, [PROJECT, PITCH], {"status": "nonsense"})
    assert answer.status_code == 422, answer.text
    assert git_head(repo_path) == before, "a refused bulk write moved the plan"

    # And the same for a record that is not there at all: the 404 is about one id
    # and the other one must not have been written on its way to finding out.
    answer = save_many(client, [PROJECT, "task-ffffff"], {"priority": "low"})
    assert answer.status_code == 404
    assert git_head(repo_path) == before, "a 404 on one id still wrote another"
    assert "task-ffffff" in answer.json()["detail"]


def test_a_bulk_write_merges_around_an_edit_it_does_not_overlap(
    client: httpx.Client, repo_path: Path
):
    """`base_commit` makes every write here a compare-and-swap, and a bulk write
    touches more files than any other — so it has the most to lose from a plan
    that moved while the page was open.

    It loses nothing, and that is the store's design rather than this route's:
    `write_all` swaps per path and `_merge` reconciles per FIELD, so somebody
    changing an owner while this page was open does not turn a bulk priority edit
    into a conflict. Written down here because the first draft of this test
    assumed the opposite and the route was right — two people editing two
    different columns is exactly what field-level merge exists to make invisible.
    """
    base = head(client)
    assert save(client, PITCH, {"owner": "cy"}).status_code == 200

    answer = save_many(client, [PROJECT, PITCH], {"priority": "very_low"}, base=base)
    assert answer.status_code == 200, answer.text
    assert answer.json()["outcome"] == "merged"

    at = git_head(repo_path)
    kept = file_at(repo_path, at, f"pitches/{PITCH}.md")
    assert "owner: cy" in kept, "the bulk write overwrote somebody else's column"
    assert "priority: very_low" in kept, "and it did not write its own"


def test_a_bulk_write_refuses_when_it_overlaps_the_same_field(
    client: httpx.Client, repo_path: Path
):
    """The other half: a genuine overlap, on the same field of the same record,
    refuses — and refuses for the WHOLE selection.

    That is what a bulk write has that a loop over the singular route cannot
    have. Written as a loop, the records before the conflicting one are already
    committed on a protected branch by the time it refuses, and nothing on the
    client can say which those were.
    """
    base = head(client)
    assert save(client, PITCH, {"priority": "medium"}).status_code == 200
    moved = git_head(repo_path)

    answer = save_many(client, [PROJECT, PITCH], {"priority": "very_low"}, base=base)
    assert answer.status_code == 409, answer.text
    assert answer.json()["outcome"] == "conflict"
    assert git_head(repo_path) == moved, "a conflicting bulk write committed anyway"
    # Nothing half-applied. The record nobody else touched is in the same
    # selection and must be untouched too.
    assert "priority: very_low" not in file_at(repo_path, moved, f"projects/{PROJECT}.md")


def test_a_bulk_write_refuses_more_records_than_a_gesture_can_mean(client: httpx.Client):
    """A bound and not a policy. The gesture that reaches this route is a
    cmd-click selection in a table, so the realistic number is two to twenty;
    what this stops is a payload naming every record in the plan and holding the
    single writer lock while every one of them is read, patched and parsed.

    Refused out loud and naming the number, because a silent truncation would
    write *some* of the selection — which is the half-done state the route is
    built around not having.
    """
    from openproj.web import MAX_BULK_RECORDS

    answer = save_many(
        client, [f"task-{n:06d}" for n in range(MAX_BULK_RECORDS + 1)], {"priority": "low"}
    )
    assert answer.status_code == 422
    assert str(MAX_BULK_RECORDS) in answer.json()["detail"]


def test_a_bulk_write_needs_a_writer_like_every_other_door(secure_client: httpx.Client):
    """Reads are public here by design and writes are not, and a new write door is
    a new place to forget that. `writer()` is the first line of the route for the
    same reason it is the first line of the other four."""
    answer = secure_client.patch(
        "/api/records", json={"base_commit": "0" * 40, "ids": [PROJECT], "fields": {}}
    )
    assert answer.status_code == 401, answer.text


def _walked(
    url: str,
    profile: Path,
    steps: list[tuple[str, str]],
    report: tuple[int, ...] = (),
):
    """Drive a real browser through a sequence of pages, and report the last answer.

    `in_a_live_page` polls ONE expression until it answers, which is the right
    shape for "wait until this page is ready" and the wrong one for "do this,
    then that": every poll is a fresh evaluation, so a walk with steps has to
    carry its own state on `window` and race its own loop. Two attempts at that
    oscillated and reported nothing.

    So this is explicit: each step is (what to do, how long to wait), the waits
    are real seconds because there is no virtual clock in a live session, and a
    navigation that kills the context mid-evaluate is tolerated — the page still
    goes, and the answer to that step is not the one being read.
    """
    import time

    from browser import _devtools, _evaluated, chrome

    with _devtools(chrome(), url, profile) as (call, said):
        time.sleep(3)
        answers = []
        for expression, seconds in steps:
            try:
                answers.append(_evaluated(call, expression, patient=True))
            except Exception:  # noqa: BLE001 - a navigation took the context with it
                answers.append(None)
            time.sleep(seconds)
        # One answer by default, which is what a walk that only cares where it
        # ended wants. `report` names the steps whose answers a caller keeps, in
        # order, and the last one is always among them — a walk asks its final
        # question for a reason.
        if not report:
            return answers[-1], said
        return [answers[at] for at in (*report, len(answers) - 1)], said


def test_a_deleted_record_sends_a_real_browser_back_where_it_came_from(
    live_server: str,
    tmp_path: Path,
):
    """jcanton, 2026-08-26: "the back path after edit/delete sometimes simply
    goes back to the main page, would be nice if it sent always to the previous
    page". Deleting was the place it did not.

    Away is not optional — the page is about a record that no longer exists, and
    the shell reloads it when it hears the commit — so the only question is
    where. It went to the landing deliberately, on the argument that a deleted
    issue's reader sent to the table lands on a plan view that never showed it.
    The remembered origin is not the table though: it is the view they were
    actually standing on, and it is never this record's own page, because a
    record page does not stamp one.

    A real journey, because the claim is about a store that survives a
    navigation and the two pages either side of it are the only place that is
    true. It is also the only way to see this at all: the decision is
    `location.href = …`, and the shim that could record that cannot run the
    record page — its editor asks the DOM for things a phantom does not have.

    `OTHER` because it is a leaf. A record with work filed under it opens the
    cascade confirmation instead, which is a different button and a bigger claim.
    """
    answer, said = _walked(
        f"{live_server}/table",
        tmp_path / "profile",
        [
            # Standing on the table is what leaves the stamp this is about.
            ("location.pathname", 1),
            (f"location.href = {json.dumps(live_server + '/detail/' + OTHER)}", 3),
            # The bar is drawn by the page's own script; the confirmation by the
            # handler that takes the first press.
            (
                """[...document.querySelectorAll('button')]
                 .find(b => b.textContent.trim() === 'Delete').click()""",
                1,
            ),
            (
                """[...document.querySelectorAll('button')]
                 .find(b => b.textContent.trim() === 'Delete it').click()""",
                4,
            ),
            ("location.pathname + location.search", 0),
        ],
    )
    assert answer == "/table", (answer, said)


def test_changing_a_kind_makes_one_new_record_and_retires_the_old_one(
    client: TestClient, repo_path: Path
):
    """jcanton, 2026-08-26: "I'd like to be able to change the kind for records.
    e.g. from pitch to task."

    **The id carries the kind, so changing the kind changes the id.** That is why
    this is a route and not a field on `PATCH /api/record/{id}`: `ID_PATTERN` and
    `_directory_for` both read the prefix, and `validate_all` refuses a record
    whose prefix and kind disagree. Freeing ids from kinds was the alternative
    and was weighed and refused — it moves the seam that turns an id into a path,
    and points every id in git history at a file that no longer exists.

    So it is one commit that makes a record, moves everything that named the old
    one, and removes it. One, for the reason promotion and the cascading delete
    are one: a `git log` showing a task appear and a pitch vanish separately says
    two things that are not true, and a plan where the new record exists and the
    old file is still there is not a state anybody can be asked to repair on a
    protected branch.
    """
    leaf = a_leaf_pitch(client)
    before = git_head(repo_path)

    answer = rekind(client, leaf, "task")
    assert answer.status_code == 200, answer.text
    new = answer.json()["id"]
    assert new.startswith("task-"), new
    assert answer.json()["was"] == leaf

    commit = commit_at(repo_path, git_head(repo_path))
    assert len(commit.parents) == 1, "a kind change is one commit, not a merge"
    assert str(commit.parents[0].id) == before
    touched = {
        delta.new_file.path for delta in commit.tree.diff_to_tree(commit.parents[0].tree).deltas
    }
    assert touched == {f"pitches/{leaf}.md", f"tasks/{new}.md"}, touched

    plan = index_of(client)["plan"]
    assert leaf not in plan, "the old record is still in the plan"
    assert plan[new]["kind"] == "task"
    # Everything else about it survives. The kind is what changed; a rename that
    # quietly dropped the title or the parent would be a different feature.
    assert plan[new]["title"] == "Chaff optics"
    assert plan[new]["parent"] == PROJECT


def test_a_kind_change_repoints_everything_that_named_the_record(
    client: TestClient, repo_path: Path
):
    """The half that makes this safe rather than merely possible. A record whose
    id has changed and whose dependants still name the old one is a plan with a
    dangling edge in it — reported as a blocker, on a protected branch, about a
    change somebody made on purpose.

    So the four fields that hold an id — `parent`, `depends_on`, `pitched_into`
    and `became` — are rewritten in the SAME commit. `blocks` is not among them
    and must not be: it is derived in `build_index` and never stored, and writing
    it here would be recording a fact the index computes, which is the first
    invariant this repository states.
    """
    leaf = a_leaf_pitch(client)
    assert save(client, TASK, {"depends_on": [leaf]}).status_code == 200

    answer = rekind(client, leaf, "task")
    assert answer.status_code == 200, answer.text
    new = answer.json()["id"]

    commit = commit_at(repo_path, git_head(repo_path))
    touched = {
        delta.new_file.path for delta in commit.tree.diff_to_tree(commit.parents[0].tree).deltas
    }
    assert PATH in touched, f"the record that waited on it was not repointed: {touched}"

    plan = index_of(client)["plan"]
    assert plan[TASK]["depends_on"] == [new]
    assert not [problem for problem in index_of(client)["problems"] if leaf in str(problem)], (
        "the plan still has a problem naming the retired id"
    )


def test_a_kind_change_that_would_strand_a_record_is_refused_by_name(
    client: TestClient, repo_path: Path
):
    """`under` is per rung: a task may be filed under a pitch or a project, and
    nothing at all may be filed under a task. So the corpus's own pitch — which
    has three tasks under it — cannot become one.

    Named, and refused before anything is written. "That is not allowed" sends
    somebody to read the ladder; naming the three records that would be stranded
    tells them what to move.
    """
    before = git_head(repo_path)
    answer = rekind(client, PITCH, "task")

    assert answer.status_code == 409, answer.text
    detail = answer.json()["detail"]
    for stranded in (TASK, OTHER):
        assert stranded in detail, detail
    assert git_head(repo_path) == before, "a refused kind change moved the plan"


def test_a_kind_change_that_would_orphan_the_record_is_refused_by_name(
    client: TestClient, repo_path: Path
):
    """The other direction: the record's own parent. A note is filed under
    nothing, so a pitch under a project cannot become one without being moved
    first — and the refusal says which record it is under, because that is the
    thing to change.
    """
    leaf = a_leaf_pitch(client)
    before = git_head(repo_path)

    answer = rekind(client, leaf, "note")
    assert answer.status_code == 409, answer.text
    assert PROJECT in answer.json()["detail"], answer.json()["detail"]
    assert git_head(repo_path) == before


def a_project_under_a_product(client: httpx.Client) -> tuple[str, str]:
    """A product, and a project filed under it with nothing under the project.

    jcanton, 2026-12-14, on the shape this is: a project under ICON4Py that
    turned out to be a pitch. It cannot become one where it stands — a pitch is
    not filed under a product — and it cannot be moved under a project first,
    because a project is not filed under a project either.
    """
    product = create(client, {"kind": "product", "title": "Spare product"})
    assert product.status_code == 201, product.text
    project = create(
        client,
        {
            "kind": "project",
            "title": "Improve config docs",
            "status": "shaping",
            "owner": "ann",
            "priority": "low",
            "parent": product.json()["id"],
        },
    )
    assert project.status_code == 201, project.text
    return product.json()["id"], project.json()["id"]


def test_a_kind_change_refiles_the_record_in_the_same_commit(
    client: TestClient, repo_path: Path
):
    """The way out of the stalemate, and one decision in one commit.

    Before this the only way through was to take the parent off, save, and come
    back: two commits, and a plan that held for a moment a project nobody had
    filed anywhere. Now the change names where the record goes.
    """
    product, moving = a_project_under_a_product(client)

    refused = rekind(client, moving, "pitch")
    assert refused.status_code == 409, refused.text
    assert product in refused.json()["detail"], refused.json()["detail"]

    before = git_head(repo_path)
    answer = rekind(client, moving, "pitch", parent=PROJECT)
    assert answer.status_code == 200, answer.text
    new = answer.json()["id"]
    assert new.startswith("pitch-"), new

    commit = commit_at(repo_path, git_head(repo_path))
    assert str(commit.parents[0].id) == before, "a refile and a rekind are one commit"
    plan = index_of(client)["plan"]
    assert moving not in plan
    assert plan[new]["kind"] == "pitch"
    assert plan[new]["parent"] == PROJECT
    assert not [p for p in index_of(client)["problems"] if new in str(p)], (
        "the refiled record landed with a problem"
    )


def test_a_kind_change_can_take_the_parent_off_instead(client: TestClient, repo_path: Path):
    """`parent: ""` is nowhere, and the key leaves the file rather than staying
    behind empty — `field:` with nothing after it is a field that is present,
    and `validate_all` reads the difference."""
    _, moving = a_project_under_a_product(client)

    answer = rekind(client, moving, "pitch", parent="")
    assert answer.status_code == 200, answer.text
    new = answer.json()["id"]
    assert index_of(client)["plan"][new]["parent"] is None
    assert "parent" not in file_at(repo_path, git_head(repo_path), f"pitches/{new}.md")


@pytest.mark.parametrize(
    "where, why",
    [
        # A pitch is filed under a project; a product is the thing it is leaving.
        ("product", "cannot be filed under a product"),
        # A task holds nothing, and a pitch under one would be a pitch nowhere.
        (TASK, "cannot be filed under a task"),
        ("proj-ffffff", "no such record"),
        ("itself", "not filed under itself"),
    ],
)
def test_a_kind_change_refiles_only_where_the_new_kind_may_be_filed(
    client: TestClient, repo_path: Path, where: str, why: str
):
    """The ladder judges the new parent exactly as it judged the old one, and
    the refusal is the route's, before any write."""
    product, moving = a_project_under_a_product(client)
    where = {"product": product, "itself": moving}.get(where, where)
    before = git_head(repo_path)

    answer = rekind(client, moving, "pitch", parent=where)
    assert answer.status_code == 409, answer.text
    assert why in answer.json()["detail"], answer.json()["detail"]
    assert git_head(repo_path) == before


def test_a_kind_change_refuses_a_parent_that_is_not_an_id(client: TestClient):
    _, moving = a_project_under_a_product(client)
    answer = rekind(client, moving, "pitch", parent=["proj-a10000"])
    assert answer.status_code == 422, answer.text


def test_losing_a_field_to_a_kind_change_is_asked_before_it_is_done(
    client: TestClient, repo_path: Path
):
    """A rung reads the fields it reads. A product is a container — nobody is
    assigned to a codebase and a codebase is not `in_progress` — so a project
    becoming one loses its owner, its priority and its status.

    Asked, and asked with the LIST beside the sentence rather than only inside
    it: the page has to send the same list back to confirm, and re-deriving it by
    parsing prose the server wrote is how a confirmation comes to mean something
    other than what it said. The same shape as `also` on a cascading delete.
    """
    lone = a_lone_project(client)
    before = git_head(repo_path)
    asked = rekind(client, lone, "product")

    assert asked.status_code == 409, asked.text
    assert asked.json()["drops"] == ["owner", "priority", "status"], asked.json()
    for field in asked.json()["drops"]:
        assert field in asked.json()["detail"], asked.json()["detail"]
    assert git_head(repo_path) == before, "the question wrote something"

    # Confirmed, and the fields LEAVE the file rather than sitting in it empty:
    # a product carrying `status:` is a product reading a field its rung does not
    # have, and `validate_all` knows the difference.
    done = rekind(client, lone, "product", drops=asked.json()["drops"])
    assert done.status_code == 200, done.text
    new = done.json()["id"]
    text = file_at(repo_path, git_head(repo_path), f"products/{new}.md")
    for field in asked.json()["drops"]:
        assert f"{field}:" not in text, f"{field} is still in the file"
    assert not [
        problem for problem in index_of(client)["problems"] if problem["record_id"] == new
    ], "the new record has a problem the change was supposed to prevent"


def test_a_confirmation_collected_for_one_change_cannot_be_spent_on_another(
    client: TestClient, repo_path: Path
):
    """The compare-and-swap on the shape. A reader who was shown "this drops its
    owner" and then lost its appetite as well was not asked — so a `drops` that
    does not match what the server computes is a refusal, not a write.
    """
    lone = a_lone_project(client)
    before = git_head(repo_path)
    answer = rekind(client, lone, "product", drops=["owner"])

    assert answer.status_code == 409, answer.text
    assert "read it again" in answer.json()["detail"], answer.json()["detail"]
    assert git_head(repo_path) == before


def test_a_kind_change_needs_a_writer(secure_client: TestClient):
    """Reads are public here by design and writes are not, and a new write door is
    a new place to forget that.

    Its own test, and not a first line on the one below: the lock in `store.py`
    is per repository, so `client` and `secure_client` cannot both be asked for
    in one test — the second app to open the repository is refused, and the
    failure is a `StoreLocked` at fixture setup rather than anything about the
    route. `live_server` says the same thing in its own docstring.
    """
    assert (
        secure_client.post(
            "/api/rekind", json={"base_commit": "0" * 40, "id": PITCH, "kind": "task"}
        ).status_code
        == 401
    )


def test_a_kind_change_takes_two_closed_vocabularies_and_nothing_else(
    client: TestClient,
):
    """An id matched against the one record pattern, and a kind out of the
    ladder. No path, no directory, no file name.
    """
    assert rekind(client, PITCH, "banana").status_code == 422
    assert rekind(client, "not-an-id", "task").status_code == 400
    assert rekind(client, "task-ffffff", "pitch").status_code == 404
    # Already that kind is a refusal rather than a no-op commit: a plan whose log
    # says a pitch became a pitch is a log nobody can read.
    assert rekind(client, PITCH, "pitch").status_code == 422


def test_the_kind_control_actually_changes_the_kind_in_a_real_browser(
    live_server: str,
    tmp_path: Path,
):
    """The chip, the picker and the press, driven end to end — and **measured**,
    because the first version of this test asked the DOM and shipped a control
    nobody could see.

    Two failures in a row came through here, and they are two different lessons.

    The first: one `querySelector` in the wiring loop named the class the markup
    had before it was renamed, so it threw halfway through — after `onclick` was
    attached to the opener and before it was attached to the confirm. The panel
    opened, the picker worked, pressing Change it did nothing. Only pressing the
    button finds a control that is drawn, reachable and connected to nothing.

    The second, and it is the one this file already had a name for: the picker
    was inside a `.sr-only` label. `getClientRects()` is empty for it, `width` is
    one pixel, and `document.querySelector` finds it perfectly well — so a test
    that asked whether it existed passed while the reader saw "Make Chaff optics
    ?" with nothing to choose from. If a claim is about pixels, look at the
    pixels: this asks for a box with real width, and it would have failed.
    """
    made = httpx.post(
        f"{live_server}/api/record",
        json={
            "base_commit": httpx.get(f"{live_server}/healthz").json()["head"],
            "fields": {
                "kind": "pitch",
                "title": "Chaff optics",
                "parent": PROJECT,
                "status": "shaping",
                "owner": "ann",
                "person_weeks": 2,
            },
            "body": None,
        },
        cookies={SESSION_COOKIE: sign_session(ANN, SECRET)},
        timeout=30,
    )
    assert made.status_code == 201, made.text
    leaf = made.json()["id"]

    # A raw string: the JS regex below carries `\s`, which Python reads as an
    # unknown escape and warns about. A warning in a test file is a line
    # everybody learns to scroll past.
    seen = r"""(() => {
      const box = el => el && el.getBoundingClientRect();
      const chip = document.querySelector('button.kindchip');
      const picker = document.querySelector('select.becomes');
      const panel = document.querySelector('.rekinding');
      return JSON.stringify({
        chip: !!chip && !chip.hidden && box(chip).width > 0,
        picker: !!picker && box(picker).width > 0 && box(picker).height > 0,
        panel: !!panel && !panel.hidden && box(panel).width > 0,
        line: box(document.querySelector('article.record .meta')).height,
        asking: panel
          ? panel.querySelector('.asking').textContent.replace(/\s+/g, ' ').trim()
          : null,
      });
    })()"""

    answer, said = _walked(
        f"{live_server}/detail/{leaf}",
        tmp_path / "kindprofile",
        [
            # Reading is reading: the chip must not answer a press here.
            ("document.querySelector('button.kindchip').click()", 1),
            (seen, 0),
            # Into the side-by-side view, which is one of the two the chip is
            # live in — and the one the request named.
            ("document.getElementById('view-both').click()", 2),
            (seen, 0),
            ("document.querySelector('button.kindchip').click()", 1),
            (seen, 0),
            # A press anywhere else puts the chip back.
            ("document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))", 0),
            (seen, 0),
            ("document.querySelector('button.kindchip').click()", 1),
            (
                """(() => {
                 const picker = document.querySelector('select.becomes');
                 picker.value = 'task';
                 picker.dispatchEvent(new Event('change'));
                 return picker.value;
               })()""",
                1,
            ),
            (seen, 0),
            ("document.querySelector('.rekinding button.really').click()", 5),
            # The new id is the server's, so the claim is the KIND and that the
            # address moved at all — not a string this test could know in advance.
            (
                """location.pathname.startsWith('/detail/task-')
                  + ' ' + document.querySelector('.kindslot .chip').textContent.trim()""",
                0,
            ),
        ],
        report=(1, 3, 5, 7, 10),
    )
    reading, editing, opened, left, asking = answer[:5]

    assert json.loads(reading)["picker"] is False, (
        "the chip opened the picker on a record nobody is editing"
    )
    assert json.loads(opened)["picker"] is True, (
        f"the picker is not on the screen after pressing the chip: {opened}"
    )
    assert json.loads(opened)["chip"] is False, "the chip and its picker are both up"
    # jcanton, 2026-12-11: the chip was 26px of the meta line's own font and the
    # picker 24, so pressing it moved everything under the heading.
    # To a quarter of a pixel: Chrome on Linux lays the select out at 21.125 and
    # the chip at 21.140625, a 64th of a pixel that nobody sees.
    lines = [json.loads(one)["line"] for one in (reading, editing, opened)]
    assert max(lines) - min(lines) < 0.25, (
        f"the meta line changes height as the chip opens: {lines}"
    )
    # And clicking outside the picker without choosing used to leave it up until
    # the page left edit mode.
    put_back = json.loads(left)
    assert put_back["chip"] is True and put_back["picker"] is False, (
        f"a press elsewhere left the picker up: {left}"
    )

    confirming = json.loads(asking)
    assert confirming["panel"] is True, f"choosing a kind asked nothing: {asking}"
    assert confirming["asking"] == "Make Chaff optics a task?", confirming["asking"]

    assert answer[-1] == "true Task", (answer, said)


def test_the_kind_panel_offers_a_new_parent_where_the_old_one_cannot_hold_it(
    live_server: str,
    tmp_path: Path,
):
    """jcanton, 2026-12-14: a project under a product, to become a pitch. The
    panel used to say "Move it first, or take its parent off" and offer neither,
    and moving it first was impossible too.

    Measured, for the reason the test above is: a picker inside the panel that
    `querySelector` finds and nobody can see is the failure this file has
    already shipped once. And Change it waits for a choice, because a default
    would file the record somewhere the reader never looked.
    """
    cookies = {SESSION_COOKIE: sign_session(ANN, SECRET)}

    def made(fields: dict) -> str:
        answer = httpx.post(
            f"{live_server}/api/record",
            json={
                "base_commit": httpx.get(f"{live_server}/healthz").json()["head"],
                "fields": fields,
                "body": None,
            },
            cookies=cookies,
            timeout=30,
        )
        assert answer.status_code == 201, answer.text
        return answer.json()["id"]

    product = made({"kind": "product", "title": "Spare product"})
    moving = made(
        {
            "kind": "project",
            "title": "Improve config docs",
            "status": "shaping",
            "owner": "ann",
            "priority": "low",
            "parent": product,
        }
    )

    seen = r"""(() => {
      const panel = document.querySelector('.rekinding');
      const refile = panel.querySelector('.refile');
      const to = panel.querySelector('select.refileto');
      return JSON.stringify({
        refile: !refile.hidden && refile.getBoundingClientRect().width > 0
          && to.getBoundingClientRect().height > 0,
        why: refile.textContent.replace(/\s+/g, ' ').trim(),
        offered: [...to.options].map(one => one.value),
        disabled: panel.querySelector('button.really').disabled,
      });
    })()"""

    answer, said = _walked(
        f"{live_server}/detail/{moving}",
        tmp_path / "refileprofile",
        [
            ("document.getElementById('view-both').click()", 2),
            ("document.querySelector('button.kindchip').click()", 1),
            (
                """(() => {
                 const picker = document.querySelector('select.becomes');
                 picker.value = 'pitch';
                 picker.dispatchEvent(new Event('change'));
                 return picker.value;
               })()""",
                1,
            ),
            (seen, 0),
            (
                f"""(() => {{
                 const to = document.querySelector('select.refileto');
                 to.value = {json.dumps(PROJECT)};
                 to.dispatchEvent(new Event('change'));
                 return document.querySelector('.rekinding button.really').disabled;
               }})()""",
                0,
            ),
            ("document.querySelector('.rekinding button.really').click()", 5),
            ("location.pathname", 0),
        ],
        report=(3, 4),
    )
    asked, chosen, landed = answer

    asked = json.loads(asked)
    assert asked["refile"] is True, f"no picker on the screen: {asked}"
    assert "cannot be filed under a product" in asked["why"], asked["why"]
    assert "Spare product" in asked["why"], asked["why"]
    assert PROJECT in asked["offered"] and "none" in asked["offered"], asked["offered"]
    # Only what a pitch may be filed under: the product it is leaving is not on
    # offer, and nor is the record itself.
    assert product not in asked["offered"] and moving not in asked["offered"]
    assert asked["disabled"] is True, "Change it went live before a parent was chosen"
    assert chosen is False, "choosing a parent left Change it disabled"

    assert landed and landed.startswith("/detail/pitch-"), (landed, said)
    new = landed.removeprefix("/detail/")
    plan = httpx.get(f"{live_server}/api/index.json", cookies=cookies, timeout=30).json()
    assert plan["plan"][new]["parent"] == PROJECT


# --------------------------------------------------------------------------- #
# §4 and §6: the end date, and the two rules that compare dates to dates
# --------------------------------------------------------------------------- #

# The plan's own calendar, which is what a date is judged against. `SEED` dates
# no cycles at all, and that is deliberate everywhere else in this file: a plan
# with no cycles file switches the far-date rule off, which is the same "no
# roster, no check" bargain the people rule makes and is the ordinary state of a
# repository somebody started this morning. Every test that wants the rule ON
# commits this over the tree first.
DATED_SEED = {
    **SEED,
    "config/cycles.yaml": (
        "cycles:\n  36: [2026-06-22, 2026-08-14]\n  37: [2026-08-17, 2026-10-09]\n"
    ),
}


def test_an_end_date_before_the_start_is_refused_at_every_write_door(
    client: TestClient, repo_path: Path
):
    """Two typed fields with no derivation between them, and nothing compared them.

    `task-c00001` was seeded starting 2026-07-06, so an end in June is a record
    that finished before it began — which `schedule` can only draw by throwing the
    date away, and which no page can present as anything. Both doors, because a
    writable surface is only closed if every way into it is.
    """
    base = git_head(repo_path)

    saved = save(client, TASK, {"end_date": "2026-06-01"})
    assert saved.status_code == 422, saved.text
    assert "end_date" in saved.json()["detail"]
    assert "2026-06-01" in saved.json()["detail"]
    assert "2026-07-06" in saved.json()["detail"], "and the date it is before"

    made = create(
        client,
        {**VALID_TASK, "start_date": "2027-01-04", "status": "done", "prs": ["o/r#1"]}
        | {"end_date": "2026-12-01"},
    )
    assert made.status_code == 422, made.text

    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_a_date_typed_a_year_out_is_refused_rather_than_silently_dropped(
    client: TestClient, repo_path: Path
):
    """§6's failure, stopped where somebody can still fix it.

    `2025-09-11` for `2026-09-11` parses and commits with a 200, and then
    `span.start <= window[1] and span.end >= window[0]` is false for every cycle
    there is — so the record falls out of `counts_in`, out of `Index.load` and out
    of `carried_into` at once while `openproj check` calls the plan clean. The
    only date-range check this application had was the one for cycle files.
    """
    commit_directly(repo_path, DATED_SEED, "the plan dates its cycles")
    base = git_head(repo_path)

    refused = save(client, TASK, {"start_date": "2025-09-11"})
    assert refused.status_code == 422, refused.text
    assert "start_date" in refused.json()["detail"]
    assert "outside every cycle" in refused.json()["detail"]
    assert "Check the year" in refused.json()["detail"]

    # And a date inside the plan's own stretch of cycles is not this refusal. It
    # is refused by the rule beside it — the work has not begun — which is what
    # keeps this assertion honest about which rule answered.
    fine = save(client, TASK, {"start_date": "2026-09-11"})
    assert fine.status_code == 200, fine.text

    assert git_head(repo_path) != base, "the second save landed"


def test_the_far_date_refusal_reaches_the_bulk_door_as_well(client: TestClient, repo_path: Path):
    """One commit for the batch, so a refusal about any row refuses every row —
    which is right for a payload nobody can apply, and this one is exactly that:
    the same impossible date written over every record named."""
    commit_directly(repo_path, DATED_SEED, "the plan dates its cycles")
    base = git_head(repo_path)

    bulk = save_many(client, [TASK, OTHER], {"start_date": "2019-04-01"})

    assert bulk.status_code == 422, bulk.text
    assert "outside every cycle" in bulk.json()["detail"]
    assert git_head(repo_path) == base, "a refusal writes nothing"


def test_a_write_that_names_no_date_is_not_refused_by_a_date_rule(
    client: TestClient, repo_path: Path
):
    """The delta, which the past-date refusal beside these learned the expensive
    way and which they share.

    Both states are reachable without anybody writing to the record: a hand edit
    in git puts contradictory dates in a file, and editing `config/cycles.yaml`
    moves every window out from under a date that was inside one yesterday. Asked
    of the STATE, this door would refuse `{"title": "Renamed"}` on such a record,
    name a field the payload does not carry, refuse a bulk retag over one row in
    the selection, and refuse every flush of a shaping document in the co-editing
    room. What a record that merely holds one gets is the warning beside it.
    """
    strayed = DRIFTED_RECORD.replace("start_date: 2026-07-02", "start_date: 2019-04-01")
    commit_directly(
        repo_path,
        {**DATED_SEED, f"tasks/{DRIFTED}.md": strayed},
        "a hand edit with the year wrong",
    )

    renamed = save(client, DRIFTED, {"title": "Renamed"})

    assert renamed.status_code == 200, renamed.text
    assert index_of(client)["plan"][DRIFTED]["title"] == "Renamed"
    problems = index_of(client)["problems"]
    assert [
        one
        for one in problems
        if one["record_id"] == DRIFTED
        and one["field"] == "start_date"
        and one["severity"] == "warning"
        and "outside every cycle" in one["message"]
    ], "and the plan says so where nobody typed anything"


def test_a_record_created_done_needs_the_date_it_ended(client: TestClient, repo_path: Path):
    """The gate at the create door, where `validate_all`'s blockers are what
    refuse.

    Over a plan at `schema_version: 5`, because that is the half of this change
    that makes the rule bite: a record is created at the repository's own version,
    and a rule newer than the record it judges may only warn. The same create over
    the seeded `schema_version: 2` lands with a warning beside it, which is
    grandfathering doing exactly what it is for.
    """
    commit_directly(
        repo_path,
        {**SEED, "config/defaults.yaml": "schema_version: 5\nnominal_availability: 1.0\n"},
        "the plan moves to schema_version 5",
    )
    finished = {**VALID_TASK, "status": "done", "prs": ["kilnlab/kiln4py#1"]}

    refused = create(client, finished)

    assert refused.status_code == 422, refused.text
    assert [p["field"] for p in refused.json()["problems"]] == ["end_date"]
    assert refused.json()["problems"][0]["message"] == "a done record needs the date it ended"

    made = create(client, {**finished, "end_date": "2026-08-20"})
    assert made.status_code == 201, made.text


def test_the_graph_json_is_the_elements_the_graph_page_embeds(client: TestClient):
    """What the graph re-reads after somebody else's save, so it must be what a
    reload would draw, by the function that drew it."""
    page = client.get("/graph").text
    found = re.search(r'<script id="elements" type="application/json">(.*?)</script>', page, re.S)
    assert found, "the graph page carries no elements"
    answer = client.get("/api/graph.json")
    assert answer.status_code == 200
    assert answer.json() == json.loads(found.group(1))
    assert any(e["data"].get("id") == TASK for e in answer.json())


def test_the_graph_json_answers_where_the_graph_is_unlisted(tmp_path: Path):
    """Unlisted is not off (`reachable`): the Graph answers at its address in a
    plan whose `views` leaves it out, so the page reached there must be able to
    re-read itself. There is no plan in which the Graph is off to refuse in."""
    repo = _plan_saying(tmp_path, "views: [table]\n")
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        assert client.get("/graph").status_code == 200
        assert client.get("/api/graph.json").status_code == 200


def test_a_row_carries_the_end_date_so_the_table_can_tell_what_it_still_needs(
    client: TestClient,
):
    """`missingFor` reads the row, and a field a gate names has to be answerable
    from it. `end_date` is empty on every row anybody is about to mark done, so
    without this the panel would ask again for a date the file already holds."""
    saved = save(client, DONE, {"start_date": "2026-08-03", "end_date": "2026-08-20"})
    assert saved.status_code == 200, saved.text

    rows = client.get("/api/table.json").json()["rows"]
    assert rows[DONE]["end_date"] == "2026-08-20"
    assert rows[TASK]["end_date"] is None
    # And the span ends there rather than at the start date, which is the column
    # a reader of that row is actually looking at: a finished record was a dot,
    # with its End cell showing the day it began.
    assert (rows[DONE]["start"], rows[DONE]["end"]) == ("2026-08-03", "2026-08-20")


# --------------------------------------------------------------------------- #
# 15. A plan says which views and kinds it has
#
# `views` and `kinds` in `config/defaults.yaml` (design/views-and-kinds.md). What
# is held here is the server's half: a view the plan does not list still answers
# its address, and nothing else the server draws leads to it; a list of a kind
# that is off answers the switched-off page; a kind that is off is refused at
# every door that writes one. Every fixture is derived
# — the views off `VIEWS`, the dependants off `VIEW_NEEDS`, the gated routes off
# `web.SWITCHED` — so a ninth view is swept on the commit that adds it.
# --------------------------------------------------------------------------- #

# Every record in `SEED`, each of which has its own page.
SEED_IDS = (PROJECT, PITCH, TASK, OTHER, DONE)
# The one address each gated route with a value in it is opened at. Cycle 37 is in
# no calendar `SEED` has, which is fine: an unrecorded cycle is a page like any
# other, and the nav test above opens the same one.
_OPENED_AT = {"/cycle/{number}": "/cycle/37", "/deck/{number}": "/deck/37"}


def _plan_saying(tmp_path: Path, setting: str) -> Path:
    """The corpus, with `setting` written into its `config/defaults.yaml` — the
    file a plan's switches are documented to live in."""
    path = tmp_path / "switched.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(
        path,
        {**SEED, "config/defaults.yaml": SEED["config/defaults.yaml"] + setting},
        "seed a plan that switches something off",
    )
    return path


def _opened_at(template: str) -> str:
    assert "{" not in template or template in _OPENED_AT, (
        f"{template} is gated and this file has no address to open it at — add one to _OPENED_AT"
    )
    return _OPENED_AT.get(template, template)


def _off_with(view: str) -> set[str]:
    """This view and every view that cannot be listed without it: Cycles takes the
    deck with it. Off `VIEW_NEEDS`, so a second dependant is swept too."""
    return {view, *(other for other, need in VIEW_NEEDS.items() if need == view)}


def _dead_ends(
    client: TestClient, url: str, page: str, views, kinds, own: str | None = None
) -> list[str]:
    """Every link and form on `page` that leads to a view this plan does not list.

    `own` is the view `page` IS, when it is one: an unlisted view reached by its
    address links to itself — `/cycles` to each `/cycle/<n>` — and that is the
    page working, not a link that gives the view away.

    Resolved the way a browser and then Starlette would, not as a substring: the
    href is joined to the address the page was served at, so a relative `?owner=`
    or a blank field lands where it really lands, and the path is walked against
    `app.routes` in order to the first GET route that matches — the one the
    request would reach. That route's row in the gate table says whether it is on.

    `SWITCHED_BY_QUERY` is read by what each of its two rows means, and held to
    being exactly those two, so a third query-gated page fails here until this
    has been taught to read it.

    **Resolving is also what hides a blanked field.** A view that is off has its
    `Links` field set to `""`, so a link site that forgot its guard draws the
    suffix alone — `<a href="37">Review deck →</a>` on `/cycle/37` — and that
    joins to `/cycle/37`, which is on. So a target that is empty, or relative
    without being a query or a fragment, is a dead end by its shape: that is
    what `{{ links.X }}{{ suffix }}` writes when `X` is off, and no page this
    server draws writes one on purpose.
    """
    from fastapi.routing import APIRoute

    from openproj.web import SWITCHED, SWITCHED_BY_QUERY

    assert SWITCHED_BY_QUERY == {"/new": "kind"}
    found = []
    for one in elements(page):
        target = one.attrs.get({"a": "href", "form": "action"}.get(one.tag, ""))
        if target is None:
            continue
        if not re.match(r"[/?#]|[a-zA-Z][a-zA-Z0-9+.-]*:", target):
            found.append(f"<{one.tag}> {target!r} on {url} is a blanked link")
            continue
        where = urlparse(urljoin(f"http://testserver{url}", target))
        if where.netloc != "testserver":
            continue
        route = next(
            (
                route
                for route in client.app.routes
                if isinstance(route, APIRoute)
                and "GET" in route.methods
                and route.path_regex.match(where.path)
            ),
            None,
        )
        if route is None:
            continue
        asked = parse_qs(where.query)
        switch = SWITCHED.get(route.path)
        if switch is not None and switch not in views and switch != own:
            found.append(
                f"<{one.tag}> {target!r} on {url} reaches {route.path}: {switch} is unlisted"
            )
        kind = asked.get("kind", ["task"])[0]
        if route.path == "/new" and kind in KIND_NAMES and kind not in kinds:
            found.append(f"<{one.tag}> {target!r} on {url} creates {_an(kind)}, which is off")
        slide = asked.get("view") == ["slide"]
        if route.path == "/detail/{record_id}" and slide and "deck" not in views and own != "deck":
            found.append(f"<{one.tag}> {target!r} on {url} opens a slide, and the deck is unlisted")
    return found


def _says(page: str, setting: str) -> bool:
    """Whether the page names this setting the way the switched-off page does."""
    return any(one.tag == "code" and one.text == setting for one in elements(page))


@pytest.mark.parametrize("view", VIEWS)
def test_an_unlisted_view_answers_at_its_address_and_nothing_else_links_to_it(
    tmp_path: Path, view: str
):
    """Each view left out of `views` on its own, and swept.

    jcanton, 2026-10-20: "the derived-only views actually exist but are hidden in
    the nav". Its own addresses answer 200 — the slide view of a record too, when
    the deck is the one left out — with the nav the plan lists and nothing more,
    and nothing on the page leads anywhere unlisted but back into the view itself.
    Every page that is listed answers 200 as well, and nothing on any of them — the
    nav, a filter link, a Review deck link, the slide button — leads to the view
    left out. That half is the one that needs a DOM: an unlisted view linked from
    a page is no longer unlisted, and no status code says so.

    Every kind is on here, so the Issues and Notes lists are swept like the
    rest; with their kind off they are not unlisted but gone, which is
    `test_a_kind_that_is_off_is_refused_at_every_door`.
    """
    from pages import nav_of, unusable_banner_says

    from openproj.render.shell import _NAV
    from openproj.web import SWITCHED

    off = _off_with(view)
    views = tuple(one for one in VIEWS if one not in off)
    repo = _plan_saying(tmp_path, f"views: [{', '.join(views)}]\n")
    kinds = frozenset(KIND_NAMES)
    listed_nav = [label for key, label in _NAV if key == "records" or key in views]

    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

        unlisted = [
            (_opened_at(template), one) for template, one in SWITCHED.items() if one in off
        ]
        if "deck" in off:
            unlisted.append((f"/detail/{PITCH}?view=slide", "deck"))
        assert unlisted, f"{view} has no address to leave out"
        for url, own in unlisted:
            got = client.get(url)
            assert got.status_code == 200, f"{url}: {got.status_code}"
            assert unusable_banner_says(got.text) == "", url
            # The nav the plan lists and nothing extra — jcanton chose that over
            # adding the page to the nav while somebody stands on it. Nothing is
            # marked but what the page already belongs to: the deck lights the
            # Cycles it is of, listed or not, as it always has.
            nav = nav_of(got.text)
            assert [label for label, _, _ in nav] == listed_nav, f"{url} draws {nav}"
            belongs = {"Cycles"} if own == "deck" else set()
            assert {label for label, _, marked in nav if marked} <= belongs, f"{url} marks {nav}"
            assert _dead_ends(client, url, got.text, views, kinds, own=own) == [], url

        listed = [
            "/",
            "/help",
            "/detail",
            *(f"/detail/{one}" for one in SEED_IDS),
            "/new?kind=task",
            *(_opened_at(template) for template, one in SWITCHED.items() if one in views),
            *([f"/detail/{PITCH}?view=slide"] if "deck" in views else []),
        ]
        for url in listed:
            got = client.get(url)
            assert got.status_code == 200, f"{url}: {got.status_code}"
            # The setting was written right, so nothing is drawn around it: a
            # banner here would mean the sweep is of whatever the tool made of a
            # typo, not of the plan this test meant.
            assert unusable_banner_says(got.text) == "", url
            assert _dead_ends(client, url, got.text, views, kinds) == [], url

        if "deck" in off:
            record = client.get(f"/detail/{PITCH}").text
            assert not [
                one
                for one in elements(record)
                if one.tag == "a" and "slide-view" in one.attrs.get("class", "").split()
            ], "the record page offers a slide in a plan that does not list the deck"
        if "deck" in off and "cycles" in views:
            # By its words as well as by where it leads: the sweep above would
            # see a guard dropped as a blanked link, and this says which one.
            cycle = elements(client.get("/cycle/37").text)
            assert not [one for one in cycle if one.tag == "a" and "deck" in one.text.lower()], (
                "/cycle/37 offers a Review deck in a plan that does not list the deck"
            )


@pytest.mark.parametrize("kind", OPTIONAL_KINDS)
def test_a_kind_that_is_off_is_refused_at_every_door(tmp_path: Path, kind: str):
    """The create form, the create route and the target of Change kind, each asked
    for a kind the plan has turned off.

    The form is the switched-off page, naming `kinds`; the routes answer 422 with
    `kind_refusal`'s sentence, which is `openproj new`'s word for word. Neither the
    create form's picker nor the kind chip's menu offers it, because every one of
    those choices would end in that 422.

    A file of that kind that is already there is not what this switches off: it
    still loads, is listed on Records and opens on its own page. Hiding it would be
    a list that drops rows and looks normal.
    """
    from pages import selects

    from openproj.model import RUNG, Config, kind_off_warning, kind_refusal
    from openproj.web import SWITCHED

    kinds = [one for one in OPTIONAL_KINDS if one != kind]
    repo = _plan_saying(tmp_path, f"kinds: [{', '.join(kinds)}]\n")
    record_id = f"{RUNG[kind].prefix}-f00001"
    commit_directly(
        repo,
        {
            **tree_now(repo),
            f"{RUNG[kind].directory}/{record_id}.md": (
                f"---\nid: {record_id}\nkind: {kind}\ntitle: Written before the switch\n---\n"
            ),
        },
        f"{_an(kind)} somebody wrote before the plan turned them off",
    )
    sentence = kind_refusal(kind, Config(kinds=frozenset(KIND_NAMES) - {kind}))
    # Bare, because the record page and the 422 banner draw it as text, and a
    # backtick there is a backtick.
    assert sentence is not None and "kinds in config/defaults.yaml" in sentence
    assert "`" not in sentence

    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

        form = client.get(f"/new?kind={kind}")
        assert form.status_code == 404, form.status_code
        assert _says(form.text, "kinds"), "the create form does not say which setting it was"
        # And Records bare as its way out: `kind=` is what was to be created, and
        # handed to Records it would promise the same rows on a page with none.
        assert [
            (one.text, one.attrs.get("href"))
            for one in elements(form.text)
            if one.tag == "a" and one.text in ("Go to Records", "Show the same filters on Records")
        ] == [("Go to Records", "/")]
        # And the list of that kind with it, although `views` was never written:
        # a list of a kind the plan does not have is a list of nothing. Its page
        # names `kinds` for the same reason, and not `views` — this plan never
        # wrote `views`, and `views: [issues]` would not bring the list back.
        listing = [template for template, view in SWITCHED.items() if VIEW_NEEDS.get(view) == kind]
        assert listing, f"no view lists {kind}s"
        for template in listing:
            got = client.get(template)
            assert got.status_code == 404, template
            assert _says(got.text, "kinds") and not _says(got.text, "views"), template

        for url in ("/new?kind=task", f"/detail/{TASK}"):
            offered = {value for options in selects(client.get(url).text) for value, _ in options}
            assert kind not in offered, f"{url} offers {_an(kind)}"

        made = create(client, {"kind": kind, "title": "Halo exchange feels slow"})
        assert made.status_code == 422, made.text
        assert made.json()["detail"] == sentence

        moved = rekind(client, TASK, kind)
        assert moved.status_code == 422, moved.text
        assert moved.json()["detail"] == sentence

        # And a save that names the kind outright, which is not a way to change
        # one at all (D5): refused whether or not the plan has it.
        saved = save(client, TASK, {"kind": kind})
        assert saved.status_code == 422, saved.text

        opened = client.get(f"/detail/{record_id}")
        assert opened.status_code == 200
        # With the warning beside it: the words every door uses, and then how to
        # settle it, which a door has no reason to say and a file already there does.
        warned = [one.text for one in elements(opened.text) if one.tag == "li"]
        said = kind_off_warning(kind, Config(kinds=frozenset(KIND_NAMES) - {kind}))
        assert said is not None and said.startswith(sentence)
        assert said in warned, "the record page does not say its kind is off"
        listed = [
            one.attrs["data-id"]
            for one in elements(client.get("/").text)
            if one.tag == "tr" and "data-id" in one.attrs
        ]
        assert record_id in listed, listed

        # And swept, every page still on, the way a view that is off is swept:
        # nothing may offer to create one. What would fail here is a "New issue"
        # somewhere other than the inbox that went off with its kind — a Table,
        # a cycle page, the deck — which no status code would say.
        views = tuple(one for one in VIEWS if VIEW_NEEDS.get(one) != kind)
        on = frozenset(KIND_NAMES) - {kind}
        still = [
            "/",
            "/help",
            "/detail",
            *(f"/detail/{one}" for one in (*SEED_IDS, record_id)),
            "/new?kind=task",
            *(_opened_at(template) for template, one in SWITCHED.items() if one in views),
            f"/detail/{PITCH}?view=slide",
        ]
        for url in still:
            got = client.get(url)
            assert got.status_code == 200, f"{url}: {got.status_code}"
            assert _dead_ends(client, url, got.text, views, on) == [], url

    # The create form asks the switch after the word and before the sign-in: a
    # signed-out reader told to sign in would sign in and then be told the kind
    # is off. Only a GitHub-authenticated app can say "sign in" — under `dev`
    # every request may write — and nobody is signed in to this one.
    signed_out = create_app(
        repo,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(signed_out) as client:
        form = client.get(f"/new?kind={kind}")
        assert form.status_code == 404, form.status_code
        assert _says(form.text, "kinds")
        assert client.get("/new?kind=task").status_code == 403, "nobody is signed in"
        assert client.get("/new?kind=milestone").status_code == 422, "a typo is a typo"


@pytest.mark.parametrize("kind", OPTIONAL_KINDS)
def test_a_kind_change_from_a_page_drawn_before_the_switch_is_refused(
    repo_path: Path, client: TestClient, kind: str
):
    """The tab was drawn while the kind was on, so its chip still offers it, and
    `kinds` was committed while the tab sat open. Its Change kind carries the
    base it was drawn at, and the gate is asked at HEAD all the same, which is
    what the new record would land on.

    Asked at `base`, this went through: `write_all` compares only the paths it
    writes, the config is never one of them, and the record was committed into
    a plan that had turned its kind off. `confirming` walks the drops question,
    so that the answer without the gate is the write and not a 409; and the task
    is under nothing, because an issue or a note under a pitch is a 409 of its own.
    """
    from openproj.model import RUNG, Config, kind_refusal

    loose = "task-f00009"
    commit_directly(
        repo_path,
        {
            **tree_now(repo_path),
            f"tasks/{loose}.md": f"---\nid: {loose}\nkind: task\ntitle: Under nothing\n---\n",
        },
        "a task under nothing",
    )
    drawn_at = head(client)
    kinds = [one for one in OPTIONAL_KINDS if one != kind]
    tree = tree_now(repo_path)
    assert not any(path.startswith(f"{RUNG[kind].directory}/") for path in tree)
    setting = f"kinds: [{', '.join(kinds)}]\n"
    commit_directly(
        repo_path,
        {**tree, "config/defaults.yaml": tree["config/defaults.yaml"] + setting},
        f"turn {RUNG[kind].directory} off",
    )
    assert head(client) != drawn_at

    moved = rekind(client, loose, kind, base=drawn_at, confirming=True)
    assert moved.status_code == 422, moved.text
    assert moved.json()["detail"] == kind_refusal(kind, Config(kinds=frozenset(kinds)))
    assert not any(path.startswith(f"{RUNG[kind].directory}/") for path in tree_now(repo_path))


def _offered_by(page: str, which) -> list[str]:
    """The values of the options in every `<select>` whose attributes `which`
    accepts, in document order.

    Off `elements`, which is flat, so an option is the select's that precedes it
    most closely — the only element an `<option>` can be inside here, bar a
    `<datalist>`, which is counted as the container it is so that its options are
    never read as the select's before it.
    """
    offered: list[str] = []
    inside = False
    for one in elements(page):
        if one.tag in ("select", "datalist"):
            inside = one.tag == "select" and which(one.attrs)
        elif one.tag == "option" and inside:
            offered.append(one.attrs.get("value", one.text))
    return offered


# `kinds` absent, empty, and naming each optional kind alone.
@pytest.mark.parametrize("listed", [None, (), *((one,) for one in OPTIONAL_KINDS)])
def test_the_create_form_and_the_kind_chip_offer_only_kinds_that_are_on(
    tmp_path: Path, listed: tuple[str, ...] | None
):
    """The create form's picker and a record's Change kind menu, each asked for
    exactly what it offers: every kind the plan has, in the ladder's order, and
    nothing else. The chip leaves out the kind the record already is.

    Exact lists rather than "not the one that is off": a picker that dropped a
    planned kind along with the optional one, or offered them out of order, passes
    a test that only looks for what should be missing.
    """
    on = [
        one
        for one in KIND_NAMES
        if one not in OPTIONAL_KINDS or listed is None or one in listed
    ]
    repo = _plan_saying(tmp_path, "" if listed is None else f"kinds: [{', '.join(listed)}]\n")
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

        form = client.get("/new?kind=task")
        assert form.status_code == 200, form.status_code
        assert _offered_by(form.text, lambda attrs: attrs.get("id") == "kind") == on

        record = client.get(f"/detail/{TASK}")
        assert record.status_code == 200, record.status_code
        chip = _offered_by(record.text, lambda attrs: "becomes" in attrs.get("class", "").split())
        assert chip == ["", *(one for one in on if one != "task")]


def test_nothing_but_records_is_still_a_whole_app(tmp_path: Path):
    """`views: []` and `kinds: []`: the least a plan can list, which is Records,
    every record's page, the create form for the four planned kinds, and Help.

    Every one of those still draws, with a nav of one item and not a single link
    to a view it does not list — the case where a guard missing anywhere shows,
    since everything it could lead to is unlisted at once. Every unlisted view
    still answers at its address, with that same nav of one; only the Issues and
    Notes lists are gone, with their kinds.
    """
    from pages import nav_of

    from openproj.web import SWITCHED

    repo = _plan_saying(tmp_path, "views: []\nkinds: []\n")
    kinds = frozenset(one for one in KIND_NAMES if one not in OPTIONAL_KINDS)
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))

        for url in ("/", "/help", "/detail", *(f"/detail/{one}" for one in SEED_IDS), "/new"):
            got = client.get(url)
            assert got.status_code == 200, f"{url}: {got.status_code}"
            assert [label for label, _, _ in nav_of(got.text)] == ["Records"], url
            assert _dead_ends(client, url, got.text, (), kinds) == [], url

        for template, view in SWITCHED.items():
            got = client.get(_opened_at(template))
            if VIEW_NEEDS.get(view) in OPTIONAL_KINDS:
                assert got.status_code == 404, template
                continue
            assert got.status_code == 200, f"{template}: {got.status_code}"
            assert [label for label, _, _ in nav_of(got.text)] == ["Records"], template
            assert _dead_ends(client, template, got.text, (), kinds, own=view) == [], template
        for kind in OPTIONAL_KINDS:
            assert client.get(f"/new?kind={kind}").status_code == 404, kind


def test_a_committed_views_setting_changes_the_next_page(client: TestClient, repo_path: Path):
    """A `defaults.yaml` committed while the server runs is the plan on the very
    next request — the nav, on every page, the unlisted ones included.

    The links ride the per-commit memo beside the index, so this is the test that
    a cache of them could not be keyed on anything else: one built once, or keyed
    on the day, would go on drawing the Table in the nav until a restart.
    """
    from pages import nav_of

    assert "Table" in [label for label, _, _ in nav_of(client.get("/").text)]
    assert client.get("/table").status_code == 200
    commit_directly(
        repo_path,
        {
            **tree_now(repo_path),
            "config/defaults.yaml": SEED["config/defaults.yaml"] + "views: [graph]\n",
        },
        "the plan keeps the graph and nothing else",
    )

    assert [label for label, _, _ in nav_of(client.get("/").text)] == ["Records", "Graph"]
    table = client.get("/table")
    assert table.status_code == 200, "an unlisted Table is still at its address"
    assert [label for label, _, _ in nav_of(table.text)] == ["Records", "Graph"]
    assert client.get("/graph").status_code == 200


def test_a_switched_off_list_hands_its_filters_to_records(tmp_path: Path):
    """`/issues?owner=ann` in a plan without issues: the switched-off page, and one
    link to Records carrying the same filters and the kind — Records reads every
    filter the other views do, so it lands on the same rows. Without a filter the
    way out is Records bare, and the answer is a page like any other: HTML, with
    the headers every response here carries.

    Only the filters: a sort is not one. And only a list of a kind that is off:
    every other view the plan does not list answers at its address instead, which
    is held here for the one most often bookmarked with a filter on it.
    """
    from openproj.web import SWITCHED

    assert "/issues" in SWITCHED
    repo = _plan_saying(tmp_path, "views: [graph]\nkinds: [note]\n")
    out = {"Show the same filters on Records", "Go to Records"}
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:

        def ways_out(url: str) -> list[tuple[str, str]]:
            got = client.get(url)
            assert got.status_code == 404, f"{url}: {got.status_code}"
            assert got.headers["content-type"].startswith("text/html"), url
            assert "content-security-policy" in got.headers, url
            return [
                (one.text, one.attrs.get("href", ""))
                for one in elements(got.text)
                if one.tag == "a" and one.text in out
            ]

        assert ways_out("/issues?owner=ann&zoom=weeks") == [
            ("Show the same filters on Records", "/?kind=issue&owner=ann")
        ]
        assert ways_out("/issues") == [("Go to Records", "/")]
        assert ways_out("/issues?sort=title&desc=1") == [("Go to Records", "/")]
        assert client.get("/table?owner=ann").status_code == 200
        assert client.get("/notes?owner=ann").status_code == 200


def test_a_records_kind_changes_through_change_kind_and_nowhere_else(
    client: TestClient, repo_path: Path
):
    """`kind` is a field every rung declares, so a save could set it, and nothing
    asked. The id carries the kind, so what that committed was a task's id over a
    pitch's frontmatter — a blocker the plan woke up with, on a protected branch —
    and it went past everything Change kind does: no new id, no children
    repointed, and no kind gate.

    Both save doors refuse it, and write nothing. The record's own kind is let
    through, because a form that sends every field back is not asking for
    anything; the co-editing room is the third door, and `test_coedit` holds it.
    """
    before = git_head(repo_path)
    said = (
        "A record's kind changes through Change kind, which gives it a new id, not through a save."
    )

    one = save(client, TASK, {"kind": "pitch"})
    assert one.status_code == 422, one.text
    assert one.json()["detail"] == said

    # One record in the selection that is not a task refuses all of it: the
    # batch is one commit.
    many = save_many(client, [TASK, PITCH], {"kind": "task"})
    assert many.status_code == 422, many.text
    assert many.json()["detail"] == said
    assert git_head(repo_path) == before, "a refusal writes nothing"

    same = save(client, TASK, {"kind": "task", "priority": "low"})
    assert same.status_code == 200, same.text
    both = save_many(client, [TASK, OTHER], {"kind": "task", "priority": "high"})
    assert both.status_code == 200, both.text


def test_a_cool_cycle_does_not_use_up_a_number(client: TestClient, repo_path: Path):
    """design/cool-cycles.md. The next proper number skips 9001, the next start
    date follows 9001 because it is the latest, and 9001 is listed above 12
    because it starts later, not because its number is bigger."""
    for number, starts in ((12, "2027-01-04"), (9001, "2027-02-15")):
        client.put(
            f"/api/cycle/{number}",
            json={
                "base_commit": git_head(repo_path),
                "fields": {"starts_on": starts, "availability": {"ann": 1.0}},
                "body": None,
            },
        )
    page = client.get("/cycles").text

    assert '<input id="number" class="field" type="number" value="13"' in page
    assert "const NEXT = {proper: 13, cool: 9002};" in page
    # Four weeks from 2027-02-15 builds until Friday 2027-03-12, with no cool-down.
    assert '<input id="starts" class="field" type="date" value="2027-03-13"' in page
    assert page.index('<a href="/cycle/9001">cool01</a>') < page.index(
        '<a href="/cycle/12">Cycle 12</a>'
    )


def test_a_cool_cycles_page_asks_for_no_review_meeting(client: TestClient, repo_path: Path):
    client.put(
        "/api/cycle/9001",
        json={
            "base_commit": git_head(repo_path),
            "fields": {"starts_on": "2027-02-15", "availability": {"ann": 1.0}},
            "body": None,
        },
    )
    page = client.get("/cycle/9001").text

    assert "<h1>cool01</h1>" in page
    assert "<title>cool01" in page
    assert 'id="reviews_on"' not in page
    assert "Cool-down ends" not in page
    assert "· a cool cycle: all build up to the next betting table" in page
