"""A laptop's own openproj, set up once and kept running (design/offline.md).

`openproj offline setup` makes a bare clone of the plan, writes the token and
the server's settings into one env file only its owner can read, and installs a
service that runs `openproj offline run <name>` for as long as the laptop is
on: launchd on macOS, `systemd --user` on Linux, and on anything else the line
to run by hand. The service keeps the clone fresh, because the pusher asks the
remote every minute it is reachable, so the copy a laptop goes offline with is
the one it had a minute before.

Nothing here talks to a hosted openproj. The hosted page learns about this
server when the person opens it with `?local=<port>`, and that is a link, not a
request (`connect-src 'self'`).
"""

from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

# The port a laptop's server listens on unless told otherwise. One fixed number
# so the hosted page's "Work offline" link, which cannot ask the laptop anything,
# has an address to point at.
PORT = 8765

# The names a plan may be filed under: what the URL ends in, and nothing a path
# could be made of.
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class Places(NamedTuple):
    """Where one plan's offline server keeps its things."""

    clone: Path
    env: Path
    service: Path | None
    log: Path


def name_of(url: str) -> str:
    """The plan's name, from the last segment of its URL."""
    tail = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    name = tail[:-4] if tail.endswith(".git") else tail
    if not _NAME.match(name):
        raise ValueError(f"{url!r} does not end in a name a plan can be filed under")
    return name


def https_only(url: str) -> str:
    """The plan's address, refused unless the token can push to it.

    The token rides as a password, which is an HTTPS thing: an `ssh://` or
    `git@host:` address would push with the laptop's SSH key instead, a key that
    opens every repository its owner can reach, where a fine-grained token opens
    this one.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc or parts.username or parts.password:
        raise ValueError(
            f"{url!r} is not an https address with no name or password in it. Give the "
            "plan's https URL, e.g. https://github.com/org/plan.git: the token pushes "
            "over https, never over ssh."
        )
    return url


def places(name: str, home: Path | None = None, system: str | None = None) -> Places:
    home = home or Path.home()
    system = system or platform.system()
    if system == "Darwin":
        data = home / "Library" / "Application Support" / "openproj"
        service = home / "Library" / "LaunchAgents" / f"org.openproj.offline.{name}.plist"
        log = home / "Library" / "Logs" / f"openproj-{name}.log"
    else:
        data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "openproj"
        service = (
            Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
            / "systemd"
            / "user"
            / f"openproj-offline-{name}.service"
            if system == "Linux"
            else None
        )
        log = data / f"{name}.log"
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "openproj"
    return Places(data / f"{name}.git", config / f"{name}.env", service, log)


def env_text(settings: dict[str, str]) -> str:
    """The env file: `KEY="value"` lines, the shape of `deploy/example.env`."""
    lines = [
        "# Written by `openproj offline setup`. Mode 0600: it holds a token that can",
        "# push to the plan. Read by `openproj offline run`, never by a shell.",
    ]
    lines += [f"{key}={shlex.quote(value)}" for key, value in settings.items()]
    return "\n".join(lines) + "\n"


def read_env(path: Path) -> dict[str, str]:
    """The env file back, as `env_text` wrote it."""
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        parsed = shlex.split(value)
        found[key.strip()] = parsed[0] if parsed else ""
    return found


def write_private(path: Path, text: str) -> None:
    """Write a file nobody but its owner can read, at no moment readable by
    anybody else: created 0600 rather than written and then narrowed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, 0o600)


def launch_agent(name: str, program: list[str], log: Path) -> str:
    """A launchd agent that keeps the server running while the person is logged in."""
    arguments = "\n".join(f"    <string>{_xml(part)}</string>" for part in program)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>org.openproj.offline.{_xml(name)}</string>
  <key>ProgramArguments</key>
  <array>
{arguments}
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardErrorPath</key>
  <string>{_xml(str(log))}</string>
  <key>StandardOutPath</key>
  <string>{_xml(str(log))}</string>
</dict>
</plist>
"""


def systemd_unit(name: str, program: list[str]) -> str:
    return f"""[Unit]
Description=openproj offline server for {name}

[Service]
ExecStart={" ".join(shlex.quote(part) for part in program)}
Restart=on-failure

[Install]
WantedBy=default.target
"""


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def program(name: str) -> list[str]:
    """How the service starts the server: this same openproj, by its full path,
    because a service does not have the login shell's PATH."""
    found = shutil.which("openproj")
    if found:
        return [found, "offline", "run", name]
    return [sys.executable, "-m", "openproj.cli", "offline", "run", name]


def install(
    name: str,
    where: Places,
    run: Callable[[list[str]], object] = lambda command: subprocess.run(command, check=False),
    system: str | None = None,
) -> str:
    """Install and start the service, and say what was done. Started again if it
    was already there, so a second `setup` picks up a changed env file."""
    system = system or platform.system()
    command = program(name)
    if system == "Darwin" and where.service:
        where.service.parent.mkdir(parents=True, exist_ok=True)
        where.log.parent.mkdir(parents=True, exist_ok=True)
        where.service.write_text(launch_agent(name, command, where.log), encoding="utf-8")
        domain = f"gui/{os.getuid()}"
        run(["launchctl", "bootout", domain, str(where.service)])
        run(["launchctl", "bootstrap", domain, str(where.service)])
        return f"a launchd agent, {where.service}, logging to {where.log}"
    if system == "Linux" and where.service:
        where.service.parent.mkdir(parents=True, exist_ok=True)
        where.service.write_text(systemd_unit(name, command), encoding="utf-8")
        unit = where.service.name
        run(["systemctl", "--user", "daemon-reload"])
        run(["systemctl", "--user", "enable", "--now", unit])
        run(["systemctl", "--user", "restart", unit])
        return f"a systemd user unit, {unit} (`journalctl --user -u {unit}` for its log)"
    return (
        "no service: this system has neither launchd nor systemd, so run this "
        f"whenever you want the offline copy, and keep it running: {shlex.join(command)}"
    )
