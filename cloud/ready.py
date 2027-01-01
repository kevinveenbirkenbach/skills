#!/usr/bin/env python3
"""Make a cloud machine ready from the checked files; the text setup.sh prints calls it.

Args:
    commit: the commit the files come from; the page shows it as the version.
    account: the label of the Claude account, as account-2.
    login: the GitHub user the sessions write as.
    operator: the number of the GitHub user whose messages count.

    A program that cannot be loaded is named in the marker and left out: a
    failing setup would keep every session of the environment from starting.

Exit codes:
    0 ready, also with programs left out; otherwise the code of install.py
    and nothing else was done.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "cloud"), str(ROOT / "cloud" / "machine")]
import install
import loading
import marker

EVENTS = ("PostToolUse", "Stop")
STANDS = ("ready", "partial")


def linked(program: Path) -> None:
    folder = loading.programs()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / program.name).unlink(missing_ok=True)
    (folder / program.name).symlink_to(program)


def kept(name: str) -> Path:
    """Returns:
        The folder of the checked files copied to where it stays.
    """
    place = loading.share() / name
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


def main(commit: str, account: str, login: str, operator: str) -> int:
    earlier, started = marker.earlier(), {"state": "partial", "commit": commit, "reason": "the setup did not come to its end", "installed": {}}
    marker.write(started)
    refused = install.main(["--skills", str(ROOT / "skills"), "--config", str(ROOT / "cloud" / "cloud.json"), "--contract", str(ROOT / "cloud" / "CLAUDE.md"), "--home", str(Path.home())])
    if refused:
        marker.write(earlier if earlier.get("state") in STANDS else {**started, "state": "nothing", "reason": f"the skills were refused with code {refused}"})
        return refused
    kept("tools")
    cloud = kept("cloud")
    agent = cloud / "agent" / "cloud-agent"
    linked(agent)
    linked(cloud / "machine" / "cloud-ready")
    settled(commit, account, login, operator)
    hooked(f"{shlex.quote(str(agent))} hook")
    (loading.share() / "nix" / "result").unlink(missing_ok=True)
    marker.write({**started, "reason": marker.UNLOADED, "skills": len(list((Path.home() / ".claude" / "skills").glob("*/SKILL.md")))})
    subprocess.run([sys.executable, "-I", str(cloud / "machine" / "cloud-ready"), "load"], stdin=subprocess.DEVNULL, check=False)
    print(f"setup: {marker.read()['state']}, commit {commit}, {account}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
