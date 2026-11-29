"""The switch between the team's openproj and a laptop's (design/offline.md).

A page may reach its own server and nothing else, so the team's page learns of a
laptop's copy from a link it is opened with, and hands kept edits across in the
part of an address no server is sent. These drive the shell's own script with
the answers the two servers really give.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
import pygit2
import pytest
from fastapi.testclient import TestClient
from test_injection import run_js
from test_store import commit_directly
from test_web import ANN, SECRET, SEED, TASK

from openproj.auth import sign_session
from openproj.web import SESSION_COOKIE, create_app

BASE = "b" * 40
LAPTOP = {"auth": "local", "login": "ann", "member": True, "hosted": "https://team.example",
          "team_version": None}
LANDED = {"json": {"outcome": "committed", "commit": "c0ffee", "pushed": False}}


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> str:
    repo = tmp_path_factory.mktemp("switch") / "plan.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, SEED, "seed the corpus")
    with TestClient(create_app(repo, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        return client.get("/").text


def packed(entries: dict) -> str:
    """What `packKept` writes: url-safe base64 of the JSON, unpadded."""
    raw = base64.urlsafe_b64encode(json.dumps(entries).encode()).decode()
    return raw.rstrip("=")


def unpacked(text: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))


def drive(html: str, expression: str, **options) -> dict:
    answer = run_js(html, expression, page=True, **options)
    assert answer["settled"], "the page never settled"
    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    return answer


# Waits for the corner's `/api/me` to be answered and handed on.
SETTLED = "for (let i = 0; i < 500; i++) await Promise.resolve();"


def test_a_page_opened_with_local_remembers_the_laptop_and_offers_the_switch(page: str):
    """`offline setup --hosted` opens the team's page once with `?local=<port>`;
    from then on that browser offers "Work offline", to the same page there."""
    answer = drive(
        page,
        f"(async () => {{ {SETTLED}"
        "  return {shown: SWITCH.parentNode === LAPTOP.parentNode,"
        "          said: SWITCH.textContent, href: SWITCH.href}; })()",
        here="/?local=8765",
    )

    assert answer["stored"]["openproj:local-port"] == "8765"
    assert answer["value"] == {
        "shown": True,
        "said": "Work offline",
        "href": "http://127.0.0.1:8765/",
    }


def test_a_browser_that_never_opted_in_is_offered_no_switch(page: str):
    """Nobody else sees a link that leads to nothing."""
    answer = drive(
        page,
        f"(async () => {{ {SETTLED} return Boolean(SWITCH.parentNode); }})()",
    )
    assert answer["value"] is False


def test_work_offline_carries_the_kept_edits_and_marks_them_handed(page: str):
    """The waiting edits go across in the fragment, and stay here marked handed
    rather than sent, since this tab cannot see whether the laptop took them."""
    held = {TASK: {"base": BASE, "fields": {"title": "on a train"}, "body": None,
                   "since": 1, "turn": 1, "name": "A task", "state": "waiting"}}
    answer = drive(
        page,
        f"(async () => {{ {SETTLED}"
        "  SWITCH.onclick({preventDefault() {}});"
        "  return location.href; })()",
        storage={"openproj:local-port": "8765", "openproj:outbox": json.dumps(held)},
        # Offline, as the person pressing it is: a page that can reach its server
        # sends what it kept at load, and there is nothing left to hand over.
        replies=[{"reject": "Failed to fetch"}],
    )

    target = answer["value"]
    assert target.startswith("http://127.0.0.1:8765/#kept=")
    assert unpacked(target.split("#kept=", 1)[1])[TASK]["fields"] == {"title": "on a train"}
    assert json.loads(answer["stored"]["openproj:outbox"])[TASK]["state"] == "handed"
    # The one PATCH is the send at load that the network refused; handing over
    # sends nothing of its own.
    assert len([call for call in answer["calls"] if call["method"] == "PATCH"]) == 1


ASK = f"""
(async () => {{ {SETTLED}
  const list = document.getElementById('outboxlist');
  const buttons = [...list.querySelectorAll('button')];
  return {{open: !list.hidden, buttons: buttons.map(button => button.textContent),
           mark: !document.getElementById('laptop').hidden}};
}})()
"""

APPLY = f"""
(async () => {{ {SETTLED}
  const list = document.getElementById('outboxlist');
  [...list.querySelectorAll('button')].find(b => b.textContent === 'Apply them').onclick();
  await (outboxSending || Promise.resolve());
  return null;
}})()
"""


def test_the_laptop_asks_before_it_applies_what_a_link_carries(page: str):
    """A link anybody can write must not write anything by being followed."""
    link = packed({TASK: {"base": BASE, "fields": {"title": "on a train"}, "body": None,
                          "name": "A task"}})
    answer = drive(page, ASK, here=f"/#kept={link}", me=LAPTOP)

    assert answer["value"] == {"open": True, "buttons": ["Apply them", "Not now"], "mark": True}
    assert not [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert "openproj:outbox" not in answer["stored"]


def test_applying_a_link_sends_the_edits_from_the_laptop(page: str):
    link = packed({TASK: {"base": BASE, "fields": {"title": "on a train"}, "body": None,
                          "name": "A task"}})
    answer = drive(page, APPLY, here=f"/#kept={link}", me=LAPTOP, replies=[LANDED])

    sent = [call for call in answer["calls"] if call["method"] == "PATCH"]
    assert [call["url"] for call in sent] == [f"/api/record/{TASK}"]
    assert json.loads(sent[0]["body"]) == {
        "base_commit": BASE,
        "fields": {"title": "on a train"},
        "body": None,
    }
    assert "openproj:outbox" not in answer["stored"]


def test_a_link_with_nothing_that_has_the_shape_of_an_edit_asks_nothing(page: str):
    """Not a record id, not a commit, not fields: dropped, not shown."""
    link = packed({
        "../etc": {"base": BASE, "fields": {}, "body": None},
        TASK: {"base": "not-a-commit", "fields": {"title": "x"}, "body": None},
        "task-c00002": {"base": BASE, "fields": ["title"], "body": None},
    })
    answer = drive(page, ASK, here=f"/#kept={link}", me=LAPTOP)
    assert answer["value"]["open"] is False


def test_the_team_s_page_applies_no_link(page: str):
    """Only a laptop's server takes edits from a link: on the team's, a `#kept=`
    address is somebody's link, and the person is not asked anything."""
    link = packed({TASK: {"base": BASE, "fields": {"title": "x"}, "body": None, "name": "A"}})
    answer = drive(page, ASK, here=f"/#kept={link}")
    assert answer["value"]["open"] is False
    assert answer["value"]["mark"] is False


@pytest.mark.parametrize(
    ("mine", "theirs", "advised"),
    [("0.87.1", "0.88.0", True), ("0.88.0", "0.87.1", False), ("0.87.1", "0.87.1", False)],
)
def test_the_laptop_says_so_only_when_the_team_runs_a_newer_openproj(
    page: str, mine: str, theirs: str, advised: bool
):
    answer = drive(
        page,
        f"(async () => {{ {SETTLED} return document.getElementById('laptop').textContent; }})()",
        me={**LAPTOP, "team_version": theirs},
        health=[{"ok": True, "head": "", "version": mine, "unpushed": 2,
                 "oldest_unpushed_age": 1.0, "parked": 0, "detail": None}],
    )
    said = answer["value"]
    assert said.startswith("On this laptop · 2 not sent")
    assert ("uv tool upgrade openproj" in said) is advised


def test_a_laptop_server_says_what_it_is_and_what_the_team_runs(tmp_path: Path):
    repo = tmp_path / "plan.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, SEED, "seed the corpus")
    asked = []

    def team(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, json={"ok": True, "version": "9.9.9"})

    app = create_app(
        repo,
        auth="local",
        dev_login="ann",
        secret=SECRET,
        hosted_url="https://team.example/",
        hosted_transport=httpx.MockTransport(team),
    )
    with TestClient(app) as client:
        first = client.get("/api/me").json()
        client.get("/api/me")

    assert first == {"auth": "local", "login": "ann", "member": True,
                     "hosted": "https://team.example", "team_version": "9.9.9"}
    assert asked == ["https://team.example/api/health"], "asked again inside five minutes"
