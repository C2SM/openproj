"""`openproj offline setup` and `offline run` (design/offline.md, track two).

Everything here writes into a temporary home: no launchd agent, no systemd unit
and no clone of anybody's plan is made on the machine running the suite.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pygit2
import pytest
from test_store import commit_directly
from test_web import SEED

from openproj import offline
from openproj.cli import main


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    where = tmp_path / "home"
    where.mkdir()
    monkeypatch.setenv("HOME", str(where))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("OPENPROJ_REMOTE_USER", raising=False)
    return where


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:org/plan.git",
        "ssh://git@github.com/org/plan.git",
        "http://github.com/org/plan.git",
        "https://someone:secret@github.com/org/plan.git",
    ],
)
def test_a_plan_is_reached_over_https_with_nothing_in_the_address(url: str):
    """The token is a password, which rides over https; an ssh address would push
    with a key that opens everything its owner can reach."""
    with pytest.raises(ValueError, match="https"):
        offline.https_only(url)


def test_a_plan_is_filed_under_the_last_part_of_its_address():
    assert offline.name_of("https://github.com/C2SM/icon4py-plan.git") == "icon4py-plan"
    assert offline.name_of("https://git.example.org/me/plan-d/") == "plan-d"
    with pytest.raises(ValueError):
        offline.name_of("https://github.com/")


def test_each_system_keeps_the_copy_where_it_keeps_such_things(home: Path):
    mac = offline.places("plan", home, "Darwin")
    assert mac.clone == home / "Library/Application Support/openproj/plan.git"
    assert mac.service == home / "Library/LaunchAgents/org.openproj.offline.plan.plist"
    linux = offline.places("plan", home, "Linux")
    assert linux.clone == home / ".local/share/openproj/plan.git"
    assert linux.service == home / ".config/systemd/user/openproj-offline-plan.service"
    assert offline.places("plan", home, "Windows").service is None
    assert mac.env == linux.env == home / ".config/openproj/plan.env"


def test_the_env_file_reads_back_what_was_written_and_only_its_owner_can_read_it(home: Path):
    settings = {"OPENPROJ_AS": "ann", "OPENPROJ_REMOTE_TOKEN": "t0k'en with \"quotes\" $HOME"}
    path = home / ".config/openproj/plan.env"
    offline.write_private(path, offline.env_text(settings))

    assert offline.read_env(path) == settings
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_service_starts_this_openproj_and_is_started_again_on_a_second_setup(home: Path):
    ran: list[list[str]] = []
    where = offline.places("plan", home, "Darwin")
    said = offline.install("plan", where, run=ran.append, system="Darwin")

    plist = where.service.read_text()
    assert "<string>org.openproj.offline.plan</string>" in plist
    assert "<string>offline</string>" in plist and "<string>run</string>" in plist
    assert [command[:2] for command in ran] == [
        ["launchctl", "bootout"],
        ["launchctl", "bootstrap"],
    ]
    assert str(where.service) in said

    ran.clear()
    where = offline.places("plan", home, "Linux")
    offline.install("plan", where, run=ran.append, system="Linux")
    assert "ExecStart=" in where.service.read_text()
    assert ["systemctl", "--user", "enable", "--now", where.service.name] in ran

    said = offline.install("plan", offline.places("plan", home, "Windows"), run=ran.append,
                           system="Windows")
    assert "offline run plan" in said


def test_setup_clones_the_plan_and_writes_the_token_where_only_you_can_read_it(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    """End to end against a repository on disk standing in for the forge: the
    https rule is the one thing replaced, because the suite has no forge."""
    plan = tmp_path / "remote" / "plan.git"
    pygit2.init_repository(str(plan), bare=True, initial_head="main")
    commit_directly(plan, SEED, "seed the corpus")
    monkeypatch.setattr(offline, "https_only", lambda url: url)
    monkeypatch.setenv("OPENPROJ_REMOTE_TOKEN", "a-token")

    argv = ["offline", "setup", "--plan", str(plan), "--as", "ann", "--user", "ann",
            "--no-service"]
    assert main(argv) == 0, capsys.readouterr().err
    where = offline.places("plan")
    assert pygit2.Repository(str(where.clone)).is_bare
    settings = offline.read_env(where.env)
    assert settings["OPENPROJ_REMOTE_TOKEN"] == "a-token"
    assert settings["OPENPROJ_AUTH"] == "local" and settings["OPENPROJ_AS"] == "ann"
    assert stat.S_IMODE(where.env.stat().st_mode) == 0o600
    assert "a-token" not in capsys.readouterr().out, "the token was printed"

    # A second setup keeps the clone it made and rewrites the rest.
    assert main(argv) == 0
    assert "kept the clone" in capsys.readouterr().out


def test_setup_refuses_a_token_it_has_no_owner_for(home: Path, capsys: pytest.CaptureFixture,
                                                   monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENPROJ_REMOTE_TOKEN", "a-token")
    argv = ["offline", "setup", "--plan", "https://git.example.org/me/plan.git", "--as", "ann"]
    assert main(argv) == 2
    assert "--user" in capsys.readouterr().err


def test_run_without_a_setup_says_what_to_do(home: Path, capsys: pytest.CaptureFixture):
    assert main(["offline", "run", "nothing-here"]) == 2
    assert "offline setup" in capsys.readouterr().err
