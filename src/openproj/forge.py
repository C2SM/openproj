"""An access token for a plan remote that is not on GitHub: Forgejo, Gitea, or any
host that takes a username and a token over HTTP basic auth.

Why a token and not an App: `github.py` says why GitHub gets an App, and its
argument is about properties a self-hosted forge does not offer. Forgejo has no
installation tokens, so the narrowest credential it has is a personal token with
the `write:repository` scope. It lives until revoked and belongs to one person,
which is the trade the App was chosen to avoid, and on a forge one person runs
for a plan they share with a handful of others it is the credential that exists.

A value and not a path, unlike the App's key. The key is a multi-line PEM, which
is why it is mounted as a file; a token is one line, and both places this runs
hand a secret over as a variable: compose through an `env_file`, Cloud Run
through `--set-secrets`.

The token is imported only when a deployment configures it. The reads at the
foot of this file are for the repositories a plan names, which may be on any
Forgejo, and are imported by whoever asks a forge about one.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx


@dataclass
class ForgeToken:
    """Pushes as `user` with `token` as the password.

    The user is the token's owner: Forgejo and Gitea check that the two belong
    together, and refuse a token presented under any other name. GitHub takes
    any name beside a token, which is how a laptop's openproj pushes there with
    a fine-grained one (design/offline.md).

    `remote` is the deployment's own `OPENPROJ_REMOTE`, and it is what lets a
    parked branch become a pull request (`offer_pull_request`): on the laptop
    the person is right there, but the pull request is what makes a parked
    commit survive the laptop. The token is sent only to that host, the one the
    deployment names, never to one a plan file names.
    """

    user: str
    token: str = field(repr=False)
    remote: str = ""

    NEEDS = ("OPENPROJ_REMOTE_USER", "OPENPROJ_REMOTE_TOKEN")

    @classmethod
    def missing(cls, environ: dict[str, str]) -> list[str]:
        return [name for name in cls.NEEDS if not environ.get(name, "").strip()]

    @classmethod
    def from_environment(cls, environ: dict[str, str]) -> ForgeToken | None:
        if cls.missing(environ):
            return None
        return cls(
            environ["OPENPROJ_REMOTE_USER"].strip(),
            environ["OPENPROJ_REMOTE_TOKEN"].strip(),
            environ.get("OPENPROJ_REMOTE", "").strip(),
        )

    def callbacks(self):
        import pygit2

        return pygit2.RemoteCallbacks(credentials=pygit2.UserPass(self.user, self.token))

    def offer_pull_request(self, branch: str, title: str, body: str) -> None:
        """Open a pull request from a parked branch onto main, on the remote's
        own host: GitHub's REST API for github.com, and Forgejo's and Gitea's
        shared one for anything else. Raises on a refusal; the store logs it,
        because the branch is already on the remote by the time this is asked.
        """
        from urllib.parse import urlsplit

        from .github import plan_repository

        wanted = {"title": title, "head": branch, "base": "main", "body": body}
        if repository := plan_repository(self.remote):
            url = f"https://api.github.com/repos/{repository}/pulls"
            headers = {
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
            }
        else:
            parts = urlsplit(self.remote)
            path = parts.path.strip("/").removesuffix(".git").split("/")
            if parts.scheme != "https" or len(path) != 2 or not all(path):
                raise ValueError(
                    "the plan's remote is not an https address of one repository, so "
                    "there is nowhere to open the pull request"
                )
            url = f"https://{parts.netloc}/api/v1/repos/{path[0]}/{path[1]}/pulls"
            headers = {"Authorization": f"token {self.token}"}
        with httpx.Client(timeout=10.0) as client:
            client.post(url, headers=headers, json=wanted).raise_for_status()


# How long a host has to say which forge it is. A page waits on the first answer,
# so this is short, and an unanswered host is asked again later, not given up on.
_PROBE_SECONDS = 4.0
# Forgejo's page size ceiling unless an admin raised it, so asking for more gets this
_OPEN_LIMIT = 50


def forge_of(origin: str, token: str = "", transport: httpx.BaseTransport | None = None) -> str:
    """Which forge answers at `origin`: `github`, `forgejo`, `unsupported` or
    `unreachable`.

    github.com by its name, and anything else by asking `/api/v1/version`, which
    Forgejo and Gitea (and therefore Codeberg) answer and GitLab does not. A
    Forgejo that requires sign-in refuses an anonymous caller there with its own
    JSON error, whose `url` points at its API docs, so that refusal is an answer
    too. `token` only for a host the deployment names, see `create_app`'s `token_for`.
    """
    if origin == "https://github.com":
        return "github"
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"token {token}"
    try:
        with httpx.Client(transport=transport, timeout=_PROBE_SECONDS) as client:
            response = client.get(f"{origin}/api/v1/version", headers=headers)
    except httpx.HTTPError:
        return "unreachable"
    try:
        said = response.json()
    except ValueError:
        return "unsupported"
    if not isinstance(said, dict):
        return "unsupported"
    if response.status_code == 200 and isinstance(said.get("version"), str):
        return "forgejo"
    if str(said.get("url", "")).endswith("/api/swagger"):
        return "forgejo"
    return "unsupported"


def _ask(
    origin: str,
    path: str,
    params: dict[str, object] | None,
    token: str,
    transport: httpx.BaseTransport | None,
) -> httpx.Response:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"token {token}"
    with httpx.Client(transport=transport, timeout=10.0) as client:
        response = client.get(f"{origin}/api/v1{path}", headers=headers, params=params)
    response.raise_for_status()
    return response


def open_references(
    origin: str,
    repository: str,
    token: str = "",
    transport: httpx.BaseTransport | None = None,
) -> list[dict[str, object]]:
    """The open pull requests and issues in one Forgejo repository.

    The shape `github.open_references` answers, for the reason it gives: the
    issues endpoint lists both, and marks a pull request with `pull_request`.
    Raises on a refusal, and the caller decides what that means.
    """
    response = _ask(
        origin,
        f"/repos/{repository}/issues",
        {"state": "open", "limit": _OPEN_LIMIT},
        token,
        transport,
    )
    return [
        {
            "number": int(one["number"]),
            "title": str(one.get("title") or ""),
            # Present on a pull request and null on an issue, so asked for being
            # there and not for being truthy
            "pull": one.get("pull_request") is not None,
        }
        for one in response.json()
    ]


def reference_state(
    origin: str,
    repository: str,
    number: int,
    token: str = "",
    transport: httpx.BaseTransport | None = None,
) -> tuple[dict[str, object], int | None]:
    """Where one Forgejo pull request or issue stands, in `github.reference_state`'s
    shape.

    A closed issue is landed: Forgejo records no reason for closing one, so
    "not planned" cannot be told from "done". No rate limit comes back, because
    Forgejo sends none by default.
    """
    one = _ask(origin, f"/repos/{repository}/issues/{number}", None, token, transport).json()
    return _state_of(one), None


def closed_references(
    origin: str,
    repository: str,
    token: str = "",
    transport: httpx.BaseTransport | None = None,
) -> tuple[dict[int, dict[str, object]], int | None]:
    """The most recently closed pull requests and issues in one Forgejo
    repository, in `github.closed_references`' shape and for its reason."""
    response = _ask(
        origin,
        f"/repos/{repository}/issues",
        {"state": "closed", "limit": _OPEN_LIMIT},
        token,
        transport,
    )
    return {int(one["number"]): _state_of(one) for one in response.json()}, None


def _state_of(one: dict) -> dict[str, object]:
    if one.get("state") != "closed":
        return {"state": "open", "at": None}
    pull = one.get("pull_request")
    landed = bool(pull.get("merged")) if pull is not None else True
    merged = pull.get("merged_at") if pull is not None else None
    when = str(merged or one.get("closed_at") or "")[:10]
    return {"state": "landed" if landed else "dropped", "at": when or None}
