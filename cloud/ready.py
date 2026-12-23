#!/usr/bin/env python3
"""Make a cloud machine ready from the checked files; the text setup.sh prints calls it.

Args:
    commit: the commit the files come from; the page shows it as the version.
    account: the label of the Claude account, as account-2.
    login: the GitHub user the sessions write as.
    operator: the number of the GitHub user whose messages count.

    A program that cannot be installed is named and left out: the skill that
    needs it prints the same command, and a failing setup would keep every
    session of the environment from starting.

Exit codes:
    0 ready, otherwise the code of install.py and nothing else was done.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "cloud"), str(ROOT / "skills" / "kvb-code-clean" / "scripts"), str(ROOT / "skills" / "kvb-check-security" / "scripts" / "cloud")]
import clean_cloud
import install
import scan

EVENTS = ("PostToolUse", "Stop")


def linked(program: Path, name: str) -> None:
    folder = Path.home() / ".local" / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).unlink(missing_ok=True)
    (folder / name).symlink_to(program)


def kept(name: str) -> Path:
    """Returns:
        The folder of the checked files copied to where it stays.
    """
    place = Path.home() / ".local" / "share" / "cloud-agent" / name
    shutil.rmtree(place, ignore_errors=True)
    shutil.copytree(ROOT / name, place)
    return place


def settled(commit: str, account: str, login: str, operator: str) -> None:
    """Returns:
        Nothing; writes what the tool cloud-agent reads. While the sessions
        write as the operator's own user, it hears nothing but a stop.
    """
    path = Path.home() / ".config" / "cloud-agent" / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "operator_id": int(operator), "cloud_login": login, "account": account, "setup": commit, "upload": ""}), encoding="utf-8")


def hooked(command: str) -> None:
    """Returns:
        Nothing; adds the command to the hooks of the machine once and keeps
        every other setting.
    """
    path = Path.home() / ".claude" / "settings.json"
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hooks = settings.setdefault("hooks", {})
    for event in EVENTS:
        groups = hooks.setdefault(event, [])
        if not any(hook.get("command") == command for group in groups for hook in group["hooks"]):
            groups.append({"hooks": [{"type": "command", "command": command}]})
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def ran(command: str) -> bool:
    """Tells whether a command the skills print went through."""
    argv = ["bash", "-c", command]
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=sys.stderr, check=False).returncode == 0


def tools() -> list[str]:
    """Returns:
        The commands that failed, each as the skill that needs it prints it.
    """
    node = kept("tools")
    commands = [scan.INSTALL, clean_cloud.INSTALL["ruff"], clean_cloud.INSTALL["lizard"], f"npm ci --ignore-scripts --prefix {shlex.quote(str(node))}"]
    failed = [command for command in commands if not ran(command)]
    for name in ("jscpd", "markdownlint-cli2"):
        linked(node / "node_modules" / ".bin" / name, name)
    return failed


def main(commit: str, account: str, login: str, operator: str) -> int:
    refused = install.main(["--skills", str(ROOT / "skills"), "--config", str(ROOT / "cloud" / "cloud.json"), "--contract", str(ROOT / "cloud" / "CLAUDE.md"), "--home", str(Path.home())])
    if refused:
        return refused
    agent = kept("cloud/agent") / "cloud-agent"
    linked(agent, "cloud-agent")
    settled(commit, account, login, operator)
    hooked(f"{shlex.quote(str(agent))} hook")
    for command in tools():
        print(f"setup: not installed, run it when a skill asks for it: {command}", file=sys.stderr)
    print(f"setup: ready, commit {commit}, {account}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
