#!/usr/bin/env python3
"""Args:
    accounts: run linking.py, which links this computer to the hub and opens
        the set up of each service in turn (requirement 422).
    openproject --url URL: write URL into the OpenProject host file through
        openproject.py pick, keeping the ticked projects and boards while the
        URL stays the same, then store the API token in the keyring.
    matrix --homeserver URL: write ~/.config/kvb-orchestrator/matrix.json
        once matrix.homeserver_of() accepts it, then store the access token
        in the keyring.
    hooks: run `make install` and `make orchestrator-hook` in the skills
        checkout that installed the Orchestrator (state/source.json), which
        writes every agent hook into ~/.claude/settings.json again.
    mode-guarded, mode-free: run `make mode-setup MODE=<mode>` in that
        checkout, the same kvb-mode setup the make target runs (requirement
        283).

Returns:
    The operator's CLI step behind the hub's connect and restore menu
    items: secret-tool asks for the token on the terminal, so the token never
    reaches the hub, an agent or a shell history. Exit code 2 without
    touching anything when CLAUDECODE or SANDBOX_RUNTIME is set or an input
    is refused, else the exit code of the first step that failed, INTERRUPTED
    after Ctrl+C, 0 after the last one.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
from pathlib import Path

import matrix
import openproject_sources
from matrix import KEYRING as LOOKUP

AGENT_MARKERS = ("CLAUDECODE", "SANDBOX_RUNTIME")
OUTSIDE = "connect.py runs only in the operator's own terminal, never in an agent or its sandbox"
CONFIG = Path.home() / ".config" / "kvb-orchestrator"
MATRIX_FILE = CONFIG / "matrix.json"
SOURCE = Path.home() / ".local" / "state" / "kvb-orchestrator" / "source.json"
HUB = Path(__file__).resolve().parent.parent
PORT_LINE = "KVB_ORCHESTRATOR_PORT="
STORE_PROGRAM = "/usr/bin/secret-tool"
MATRIX_STORE = ["secret-tool", "store", "--label=Orchestrator Matrix", *LOOKUP]
RESTART = "Restart every Claude Code session (or run /hooks in each) so it loads the restored hooks."
MODES = {"mode-guarded": "guarded", "mode-free": "free"}
MODE_RESTART = "Restart every Claude Code session so it starts in the new mode."
INTERRUPTED = 128 + signal.SIGINT


class Refused(Exception):
    pass


def run(step: list[str]) -> int:
    print(f"connect: {shlex.join(step)}", flush=True)
    done = subprocess.run(step, check=False)
    return done.returncode


def openproject(url: str) -> list[list[str]]:
    """Returns:
        The pick of URL, keeping the stored ticks while the URL is the same,
        and the keyring store for it; Refused for a URL the host file
        refuses.
    """
    if not openproject_sources.URL.fullmatch(url):
        raise Refused(f"{url!r} is no https base like https://openproject.example")
    path = Path(os.path.expanduser(openproject_sources.HOST_PATH))
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stored = {}
    kept = openproject_sources.picks(stored) if isinstance(stored, dict) and stored.get("url") == url else []
    script = str(Path(__file__).with_name("openproject.py"))
    return [[sys.executable, script, "pick", "--file", str(path), "--url", url, *kept], shlex.split(openproject_sources.store_command(url))]


def homeserver(url: str) -> None:
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = MATRIX_FILE.with_name(f".{MATRIX_FILE.name}.{os.getpid()}")
    temp.write_text(json.dumps({"homeserver": url}) + "\n", encoding="utf-8")
    os.chmod(temp, 0o600)
    if matrix.homeserver_of(temp) is None:
        temp.unlink()
        raise Refused(f"{url!r} is no https homeserver (http only on a loopback host), without user info, query or fragment")
    os.replace(temp, MATRIX_FILE)


def checkout() -> str:
    """Returns:
        The skills checkout source.json names; Refused when it is missing or
        names no directory with a Makefile.
    """
    try:
        repo = json.loads(SOURCE.read_text(encoding="utf-8")).get("repo")
    except (OSError, ValueError, AttributeError):
        repo = None
    if not isinstance(repo, str) or not (Path(repo) / "Makefile").is_file():
        raise Refused(f"{SOURCE} names no skills checkout; run make install in the skills repository once")
    return repo


def accounts() -> list[str]:
    """Returns:
        linking.py for the port this install's .env names, run by its
        client-venv, which holds python-cryptography; Refused without a port
        or without that environment.
    """
    try:
        lines = (HUB / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    ports = [line.removeprefix(PORT_LINE) for line in lines if line.startswith(PORT_LINE)]
    if not ports or not ports[-1].isdigit():
        raise Refused(f"{HUB / '.env'} names no port; run make orchestrator-install in the skills repository once")
    python = HUB / "client-venv" / "bin" / "python"
    if not python.is_file():
        raise Refused(f"{python} is missing; run make orchestrator-install in the skills repository once")
    return [str(python), str(HUB / "client" / "linking.py"), "--port", ports[-1], "--secret-tool", STORE_PROGRAM]


def steps(args: argparse.Namespace) -> list[list[str]]:
    if args.kind == "accounts":
        return [accounts()]
    if args.kind == "openproject":
        return openproject(args.url)
    if args.kind == "matrix":
        homeserver(args.homeserver)
        print(f"connect: wrote {MATRIX_FILE}", flush=True)
        return [MATRIX_STORE]
    repo = checkout()
    if args.kind in MODES:
        return [["make", "-C", repo, "mode-setup", f"MODE={MODES[args.kind]}"]]
    return [["make", "-C", repo, "install"], ["make", "-C", repo, "orchestrator-hook"]]


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="connect.py", description=__doc__.splitlines()[1].strip())
    kinds = top.add_subparsers(dest="kind", required=True)
    kinds.add_parser("accounts")
    kinds.add_parser("openproject").add_argument("--url", required=True)
    kinds.add_parser("matrix").add_argument("--homeserver", required=True)
    kinds.add_parser("hooks")
    for kind in MODES:
        kinds.add_parser(kind)
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if any(os.environ.get(name) for name in AGENT_MARKERS):
        print(f"connect: {OUTSIDE}", file=sys.stderr)
        return 2
    try:
        planned = steps(args)
    except Refused as error:
        print(f"connect: {error}", file=sys.stderr)
        return 2
    for step in planned:
        try:
            code = run(step)
        except KeyboardInterrupt:
            code = INTERRUPTED
        if code != 0:
            return code
    if args.kind == "hooks":
        print(f"connect: {RESTART}", flush=True)
    if args.kind in MODES:
        print(f"connect: {MODE_RESTART}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
