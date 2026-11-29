"""A hosted server and a laptop's, against one real remote (design/offline.md).

The claim is about two servers and the network between them, so these tests
have two of each: a "hosted" and a "laptop" clone of one bare remote, the
remote made unreachable by moving its directory away, edits on both sides, the
remote put back, and then either the two converge on the remote or the laptop's
commit is parked and settled there, the way the record page settles it.
"""

from __future__ import annotations

import time
from pathlib import Path

import pygit2
import pytest
from fastapi.testclient import TestClient
from test_store import commit_directly
from test_web import ANN, PATH, SECRET, SEED, TASK

from openproj.auth import sign_session
from openproj.web import SESSION_COOKIE, create_app

OTHER = "tasks/task-c00002.md"
DRAWING = "draw-a1b2c3"
DRAWN = f"drawings/{DRAWING}.png"
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    path = tmp_path / "origin.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    drawn = SEED[PATH].rstrip("\n") + f"\n\n![sketch]({DRAWN})\n"
    commit_directly(path, {**SEED, PATH: drawn, DRAWN: PNG + b"seed"}, "seed the corpus")
    return path


def clone(origin: Path, name: str) -> Path:
    path = origin.with_name(name)
    pygit2.clone_repository(f"file://{origin}", str(path), bare=True).remotes.delete("origin")
    return path


def hosted(plan: Path, origin: Path) -> TestClient:
    client = TestClient(create_app(plan, auth="dev", secret=SECRET, remote=f"file://{origin}"))
    client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
    return client


def laptop(plan: Path, origin: Path) -> TestClient:
    return TestClient(
        create_app(plan, auth="local", dev_login="ann", secret=SECRET, remote=f"file://{origin}")
    )


def away(origin: Path) -> Path:
    gone = origin.with_name(origin.name + ".offline")
    origin.rename(gone)
    return gone


def read(origin: Path, path: str, ref: str = "refs/heads/main") -> bytes | None:
    repo = pygit2.Repository(str(origin))
    try:
        return repo[repo.references[ref].target].tree[path].data
    except KeyError:
        return None


def branches(origin: Path) -> list[str]:
    repo = pygit2.Repository(str(origin))
    return sorted(name for name in repo.branches.local if name.startswith("openproj/stranded-"))


def until(question, seconds: float = 20.0):
    deadline = time.time() + seconds
    while time.time() < deadline:
        answer = question()
        if answer:
            return answer
        time.sleep(0.05)
    return question()


def patch(client: TestClient, path_id: str, fields: dict) -> str:
    head = client.get("/api/health").json()["head"]
    answer = client.patch(
        f"/api/record/{path_id}", json={"base_commit": head, "fields": fields, "body": None}
    )
    assert answer.status_code == 200, answer.text
    return answer.json()["commit"]


def redraw(client: TestClient, data: bytes) -> str:
    stored = client.get(f"/drawings/{DRAWING}.png").headers["etag"]
    answer = client.put(
        f"/api/drawing/{DRAWING}",
        content=data,
        headers={"content-type": "image/png", "if-match": stored},
    )
    assert answer.status_code == 200, answer.text
    return answer.json()["commit"]


def test_edits_on_both_sides_converge_and_a_clash_is_parked_then_settled_on_the_laptop(
    origin: Path,
):
    """The laptop edits two records with the remote out of reach. The hosted
    server, which can reach it, changes one of the same fields and a different
    field of the other record. Back online, the laptop's disjoint edit lands
    beside the hosted one, the clashing one parks on a branch, and settling it
    from the laptop saves "yours" on top and takes the branch off the remote."""
    on_laptop, on_hosted = clone(origin, "laptop.git"), clone(origin, "hosted.git")

    gone = away(origin)
    with laptop(on_laptop, origin) as client:
        clashing = patch(client, TASK, {"owner": "cy"})
        patch(client, "task-c00002", {"priority": "low"})
    gone.rename(origin)

    with hosted(on_hosted, origin) as client:
        patch(client, TASK, {"owner": "bo"})
        patch(client, "task-c00002", {"title": "Named on the hosted server"})
        assert until(lambda: b"Named on the hosted server" in (read(origin, OTHER) or b""))

    with laptop(on_laptop, origin) as client:
        assert until(lambda: b"priority: low" in (read(origin, OTHER) or b"")), (
            "the laptop's edit to the other record never reached the remote"
        )
        assert b"Named on the hosted server" in read(origin, OTHER), "the hosted edit was lost"
        assert until(lambda: f"openproj/stranded-{clashing}" in branches(origin)), (
            f"the clash was not parked on the remote: {branches(origin)}"
        )
        listed = client.get("/api/parked").json()
        assert [one["records"] for one in listed] == [[TASK]]

        # What the record page does: read the clash, keep yours, save, settle.
        found = client.post(f"/api/clashes/{TASK}", json={"parked": clashing, "keep": {}}).json()
        assert [clash["key"] for clash in found["fields"]] == ["owner"]
        saved = client.patch(
            f"/api/record/{TASK}",
            json={"base_commit": found["head"], "fields": found["yours_fields"], "body": None},
        )
        assert saved.status_code == 200, saved.text
        assert client.post(f"/api/parked/{clashing}/settled", json={}).status_code == 200
        assert until(lambda: not branches(origin)), "the settled branch is still on the remote"
        assert until(lambda: b"owner: cy" in (read(origin, PATH) or b""))
        assert client.get("/api/parked").json() == []


def test_a_drawing_redrawn_on_both_sides_is_settled_on_the_laptop(origin: Path):
    """Two PNGs have no lines to merge, so the laptop's redraw parks whole. The
    laptop lists it under the record that draws it, serves its own copy beside
    the stored one, and keeping it is the drawing's own save naming the stored
    blob, after which the branch goes."""
    on_laptop, on_hosted = clone(origin, "laptop.git"), clone(origin, "hosted.git")

    gone = away(origin)
    with laptop(on_laptop, origin) as client:
        mine = redraw(client, PNG + b"drawn on a train")
    gone.rename(origin)

    with hosted(on_hosted, origin) as client:
        redraw(client, PNG + b"drawn in the office")
        assert until(lambda: read(origin, DRAWN) == PNG + b"drawn in the office")

    with laptop(on_laptop, origin) as client:
        assert until(lambda: f"openproj/stranded-{mine}" in branches(origin)), (
            f"the redraw was not parked on the remote: {branches(origin)}"
        )
        stored = client.get(f"/drawings/{DRAWING}.png")
        assert stored.content == PNG + b"drawn in the office"
        (entry,) = client.get("/api/parked").json()
        assert entry["records"] == [TASK], "a drawing is settled on the record that draws it"
        assert entry["drawings"] == [{"id": DRAWING, "stored": stored.headers["etag"].strip('"')}]

        yours = client.get(f"/api/parked/{mine}/drawings/{DRAWING}.png")
        assert yours.content == PNG + b"drawn on a train"
        assert client.get(f"/api/parked/{'0' * 40}/drawings/{DRAWING}.png").status_code == 404
        assert client.get(f"/api/parked/{mine}/drawings/draw-000000.png").status_code == 404

        kept = client.put(
            f"/api/drawing/{DRAWING}",
            content=yours.content,
            headers={"content-type": "image/png", "if-match": stored.headers["etag"]},
        )
        assert kept.status_code == 200, kept.text
        assert client.post(f"/api/parked/{mine}/settled", json={}).status_code == 200
        assert until(lambda: not branches(origin)), "the settled branch is still on the remote"
        assert until(lambda: read(origin, DRAWN) == PNG + b"drawn on a train")
