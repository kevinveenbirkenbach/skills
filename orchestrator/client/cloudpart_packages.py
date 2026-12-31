"""Fetches and checks the packages the cloud agents handed over (requirement 439)."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import cloudunpack
import github_actions

if TYPE_CHECKING:
    from cloudparts import Turn

SETTINGS = Path.home() / ".config" / "kvb-orchestrator" / "cloud-packages.json"
FOLDER = ("private", "packages")
STAMP = "%Y-%m-%dT%H:%M:%SZ"
COMMIT = re.compile(r"[0-9a-f]{40}")
ABSENT = ("HTTP 404", "HTTP 422")
PATIENCE = 1800
SHORT = 10
SECONDS = 120


def row(state: str, reason: str, handover: dict | None, settled: bool) -> dict:
    """Args:
        state: none, asked, on-its-way, checked or refused.
        handover: the package as the status names it, None without one.
        settled: whether it needs no second look.
    """
    return {"state": state, "reason": reason, "handover": handover, "settled": settled}


def standing(lane: dict, last: dict | None) -> dict:
    """Args:
        lane: one agent of the list.
        last: its row() of the last run, None without one.

    Returns:
        Its row before this run looks: last while the status still says the
        same of the package, else what the list alone tells.
    """
    handover = (lane.get("status") or {}).get("handover")
    if not handover:
        asked = any(message.get("kind") == "handover" for message in lane.get("messages") or [])
        return row("asked" if asked else "none", "", None, False)
    if last and last["handover"] == handover:
        return last
    return row("on-its-way", "", handover, False)


def settings() -> tuple[str, str]:
    """Returns:
        (address, path of the access file) of SETTINGS. Only curl ever opens
        the access file; no message names it.

    Raises:
        ValueError: SETTINGS is missing or names something else.
    """
    try:
        found = json.loads(SETTINGS.read_text(encoding="utf-8"))
        url, access = found["url"], Path(found["access"])
        mode = access.lstat().st_mode
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{SETTINGS} does not name url and access, a file that exists") from error
    if not isinstance(url, str) or not url.startswith("https://") or not url.endswith("/"):
        raise ValueError(f"url in {SETTINGS} is no https address of a folder")
    if not access.is_absolute() or not stat.S_ISREG(mode) or mode & 0o077:
        raise ValueError(f"access in {SETTINGS} is no absolute path of a file only its owner reads")
    return url, str(access)


def week_of(turn: Turn, at: datetime) -> Path:
    """Returns:
        The folder of the week below the council root, open to its owner alone.
    """
    spec = importlib.util.spec_from_file_location("kvb_cloudpart_roots", turn.scripts.parents[1] / "kvb-org-organize" / "scripts" / "councilroot.py")
    roots = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(roots)
    year, week, _ = at.isocalendar()
    folder = roots.directory(turn.council, *FOLDER, f"{year}-{week:02}")
    for level in (folder.parent, folder):
        os.chmod(level, 0o700)
    return folder


def on_github(repo: str, commit: str) -> bool:
    """Raises:
        cloudunpack.Silent: GitHub gave no answer.
    """
    gh = shutil.which("gh")
    if gh is None:
        raise cloudunpack.Silent("gh is not installed")
    code, _, said = github_actions.gh_runner(Path(gh))(["api", f"repos/{repo}/commits/{commit}", "--jq", ".sha"], None)
    if code and not any(word in said for word in ABSENT):
        raise cloudunpack.Silent("GitHub did not answer")
    return code == 0


def unlike(lane: dict) -> str:
    """Args:
        lane: an agent whose status names a package.

    Returns:
        Why nobody may join the package: the last commit it names is not the
        one the draft shows; "" when it is.

    Raises:
        cloudunpack.Silent: GitHub gave no answer, or the list is from before
            it named the last commit of a draft.
    """
    commit, head = lane["status"]["handover"]["commit"], lane.get("head")
    if not head:
        raise cloudunpack.Silent("the list does not say which commit the draft shows")
    there = on_github(lane["repository"], commit)
    if commit != head:
        return f"its last commit {commit[:SHORT]} is not the one the draft shows, {head[:SHORT]}"
    return "" if there else "the commit it names is not on GitHub"


def looked(turn: Turn, lane: dict, places: tuple[str, str]) -> dict:
    """Args:
        lane: an agent whose status names a package.
        places: settings().

    Returns:
        Its row() after this look. The commit comes first: a push may still
        bring it, so its absence is not settled and costs no load. Of a draft
        somebody took over no push comes any more: that package is refused
        too, but it is unpacked, for it holds what the agent never pushed.

    Raises:
        cloudunpack.Silent: the folder or GitHub gave no answer.
    """
    handover = lane["status"]["handover"]
    try:
        at = datetime.strptime(handover["at"], STAMP).replace(tzinfo=UTC)
    except (KeyError, TypeError, ValueError):
        return row("refused", "its status names no time for it", handover, True)
    try:
        cloudunpack.named(lane["topic"], handover)
        if not COMMIT.fullmatch(handover["commit"]):
            raise cloudunpack.Refused("its status names no commit")
        odd = unlike(lane)
        if odd and not lane.get("taken"):
            return row("refused", odd, handover, False)
        cloudunpack.keep(*places, handover, week_of(turn, at))
    except cloudunpack.Missing:
        if turn.now - at.timestamp() < PATIENCE:
            return row("on-its-way", "", handover, False)
        return row("refused", "it did not arrive within 30 minutes", handover, False)
    except cloudunpack.Refused as error:
        return row("refused", str(error), handover, True)
    except (KeyError, TypeError):
        return row("refused", "its status names it in another form", handover, True)
    return row("refused", f"{odd}; it lies unpacked for whoever took the draft over", handover, True) if odd else row("checked", "", handover, True)


def unsettled(packages: dict[str, dict]) -> list[str]:
    return [topic for topic, found in packages.items() if found["handover"] and not found["settled"]]


def run(turn: Turn) -> None:
    """Returns:
        Nothing; looks at every package that is not settled, within SECONDS,
        the rest follows in the next run. While a side is silent the last
        state stays and the error is named.
    """
    last, begun = turn.held().get("packages", {}), time.monotonic()
    lanes = {lane["topic"]: lane for lane in turn.listed.get("lanes", [])}
    packages = {topic: standing(lane, last.get(topic)) for topic, lane in lanes.items()}
    errors = []
    for topic in unsettled(packages):
        if time.monotonic() - begun >= SECONDS:
            break
        try:
            packages[topic] = looked(turn, lanes[topic], settings())
        except (ValueError, OSError, cloudunpack.Silent) as error:
            errors.append(str(error))
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; one package must not end the run of the others
            errors.append(f"{topic}: {type(error).__name__}")
    turn.save({"at": turn.now, "error": "; ".join(dict.fromkeys(errors)), "packages": packages})
