"""A laptop's own server, `serve --auth local` (design/offline.md, track two).

One person, a clone on a disk that outlives the process, and commits that say
where they were made. Each test below is one of the things that makes it that
and not a development server with a different name.
"""

from __future__ import annotations

from pathlib import Path

import pygit2
import pytest
from fastapi.testclient import TestClient
from test_store import commit_directly
from test_web import SECRET, SEED, TASK

from openproj.auth import User, sign_session
from openproj.cli import main
from openproj.model import LATEST_SCHEMA_VERSION
from openproj.store import Condition, Store, StoreSwamped
from openproj.web import SESSION_COOKIE, create_app


@pytest.fixture
def plan(tmp_path: Path) -> Path:
    repo = tmp_path / "plan.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, SEED, "seed the corpus")
    return repo


def tip(repo: Path) -> pygit2.Commit:
    found = pygit2.Repository(str(repo))
    return found[found.references["refs/heads/main"].target]


def save_a_title(client: TestClient) -> int:
    base = client.get("/healthz").json()["head"]
    return client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base, "fields": {"title": "Written on a train"}, "body": None},
    ).status_code


def test_a_local_server_writes_as_the_person_it_was_started_for(plan: Path):
    """Every commit is authored as `--as`, with the address the hosted server
    would give that login, so `git log --format=%an` cannot tell a laptop's
    commit from the hosted one's."""
    with TestClient(create_app(plan, auth="local", dev_login="ann", secret=SECRET)) as client:
        assert client.get("/api/me").json()["login"] == "ann"
        assert save_a_title(client) == 200
    with TestClient(create_app(plan, auth="dev", dev_login="ann", secret=SECRET)) as client:
        assert save_a_title(client) == 200

    local, hosted = tip(plan).parents[0], tip(plan)
    assert (local.author.name, local.author.email) == (hosted.author.name, hosted.author.email)


def test_a_local_server_ignores_a_cookie_naming_somebody_else(plan: Path):
    """A cookie is scoped to a host and not to a port, so a session from any
    other openproj on 127.0.0.1 reaches this one. It must not change who writes."""
    with TestClient(create_app(plan, auth="local", dev_login="ann", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(User(login="bo", member=True), SECRET))
        assert client.get("/api/me").json()["login"] == "ann"
        assert save_a_title(client) == 200

    assert tip(plan).author.name == "ann"


def test_a_local_server_says_where_each_commit_was_made(plan: Path):
    """`Saved-offline:` is a git trailer, at the end after a blank line, so git
    reads it; it survives the pusher's rebase, which keeps a message verbatim."""
    with TestClient(create_app(plan, auth="local", dev_login="ann", secret=SECRET)) as client:
        assert save_a_title(client) == 200

    message = tip(plan).message
    body, _, trailer = message.rstrip("\n").rpartition("\n\n")
    assert body == f"{TASK}: title"
    assert trailer.startswith("Saved-offline: ") and trailer != "Saved-offline: "


def test_no_other_server_adds_the_trailer(plan: Path):
    with TestClient(create_app(plan, auth="dev", secret=SECRET)) as client:
        assert save_a_title(client) == 200

    assert "Saved-offline" not in tip(plan).message


def swamped_store(plan: Path, durable: bool) -> Store:
    """A store whose backlog reads as a day of commits that never landed."""
    store = Store(plan, durable=durable)
    deep = Condition(
        head="0" * 40,
        remote="origin",
        diverged=False,
        unpushed=500,
        oldest_unpushed_age=24 * 3600.0,
        parked=0,
        refusal=None,
    )
    store.condition = lambda: deep  # type: ignore[method-assign]
    return store


def test_the_pile_ceiling_is_kept_where_the_disk_is_memory(plan: Path):
    """The default, which is every server but a laptop's: a backlog past the
    ceiling is refused, because on Cloud Run a recycle discards it."""
    store = swamped_store(plan, durable=False)
    try:
        with pytest.raises(StoreSwamped):
            store._refuse_swamped()
    finally:
        store.close()


def test_the_pile_ceiling_is_off_on_a_laptop(plan: Path):
    """A day offline is five hundred commits on a disk that keeps them; refusing
    there would refuse every save ten minutes into a tunnel."""
    store = swamped_store(plan, durable=True)
    try:
        store._refuse_swamped()
    finally:
        store.close()


def test_a_local_server_refuses_a_plan_newer_than_it_knows(plan: Path, tmp_path: Path):
    """An old laptop install writing to a plan it cannot fully read is how one
    record comes to fail for everybody, so it stops and says what to run."""
    config = "config/defaults.yaml"
    assert "schema_version: 2" in SEED[config]
    newer = {
        **SEED,
        config: SEED[config].replace(
            "schema_version: 2", f"schema_version: {LATEST_SCHEMA_VERSION + 1}"
        ),
    }
    repo = tmp_path / "newer.git"
    pygit2.init_repository(str(repo), bare=True, initial_head="main")
    commit_directly(repo, newer, "a plan from a newer openproj")

    with pytest.raises(ValueError, match="uv tool upgrade openproj"):
        create_app(repo, auth="local", dev_login="ann", secret=SECRET)


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        ([], "nothing says who"),
        (["--as", "ann", "--host", "0.0.0.0"], "listens on 127.0.0.1 or ::1 only"),
    ],
)
def test_serve_refuses_a_local_server_it_cannot_make_safe(
    plan: Path, extra: list[str], said: str, capsys: pytest.CaptureFixture
):
    assert main(["serve", "--repo", str(plan), "--auth", "local", *extra]) == 2
    assert said in capsys.readouterr().err
