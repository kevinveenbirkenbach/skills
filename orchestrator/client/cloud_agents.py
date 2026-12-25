from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

OUTPUT = "cloud-agents.json"
ASKED = "cloud-questions.json"
VERSION = 2
ROUNDS = "rows/cloud-*/"
CLAIMS = ("*/claim.json", "*/*/claim.json")
RADIO = "kvb-org-radio/scripts/radio.py"
COORDINATOR = "EOC"
LAPTOP = "laptop"
SECONDS = 100
RADIO_SECONDS = 30
DAY = 86400
WEEK = 7 * DAY
POSTS_A_DAY = 20
NEVER = {"version": VERSION, "t": None, "lanes": [], "read": {}, "over": {}, "accounts": []}

Read = Callable[[Path], object]
Write = Callable[[Path, str], None]


def listed(paths: tuple[Path, Path, Path]) -> tuple[dict | None, str]:
    """Args:
        paths: as sync() takes them.

    Returns:
        (what cloudstat.py --json prints for every round folder and every
        open pull request of a cloud agent, ""); (None, error) when it
        printed no list.
    """
    out, council, script = paths
    rounds = sorted(str(folder) for folder in council.glob(ROUNDS))
    try:
        done = subprocess.run([sys.executable, str(script), "--json", "--kept", str(out / OUTPUT), *rounds], capture_output=True, encoding="utf-8", timeout=SECONDS, check=False)
        found = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError) as error:
        return None, str(error)
    except ValueError:
        return None, f"{script} printed no list, exit {done.returncode}"
    return found, ""


def names(council: Path, read: Read) -> list[str]:
    """Returns:
        The names of the agents on this laptop, those of sessions first, then
        those of claims; of each kind the shortest first, so a word means
        Walle Support and not Walle Support 2.
    """
    kinds = ((Path.home() / ".claude" / "sessions").glob("*.json"), (file for pattern in CLAIMS for file in council.glob(pattern)))
    held = [{found["name"].strip() for found in map(read, files) if isinstance(found, dict) and isinstance(found.get("name"), str)} for files in kinds]
    return [name for found in held for name in sorted(found, key=lambda name: (len(name), name)) if name]


def receiver(owner: str, agents: list[str]) -> str:
    """Returns:
        The agent of that name, else the first whose name starts with it,
        upper and lower case alike, else the coordinator: whom the page shows
        as the owner of a cloud agent.
    """
    wanted = owner.lower()
    fits = [name for name in agents if name.lower() == wanted] or [name for name in agents if wanted and name.lower().startswith(wanted)]
    return fits[0] if fits else COORDINATOR


def question_text(lane: dict, question: dict) -> str:
    return (f"Cloud agent {lane['topic']} asks ({question['id']}): {question['text']} Way it took meanwhile: {question['way']} Pull request: {lane['pull']['url']} "
            f"Answer with the hub's tool cloud_message: repo {lane['repository']}, number {lane['pull']['number']}, kind answer, answers {question['id']}.")


def posted(radio: Path, council: Path, sender: str, call: tuple[str, str]) -> str:
    """Args:
        sender: the cloud agent, by its own name and never the operator's:
            the words are foreign.
        call: (the receiver, the text).

    Returns:
        Why the radio did not take the post, "" once it did.
    """
    argv = [sys.executable, str(radio), "post", "--to", call[0], "--session", sender, call[1]]
    env = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "AGENTS_COUNCIL_ROOT": str(council)}
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=RADIO_SECONDS, check=False, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        return str(error)
    if done.returncode == 0:
        return ""
    trouble = done.stderr.strip()[-200:]
    return trouble if trouble else f"exit {done.returncode}"


def open_questions(lanes: list[dict]) -> dict[str, tuple[dict, dict]]:
    """Returns:
        (lane, question) of each open question to the laptop, by topic and a
        digest: the same words under a new id are a new question.
    """
    asked = ((lane, one) for lane in lanes if lane["pull"] for one in lane["questions"] if one["to"] == LAPTOP)
    return {f"{lane['topic']} {hashlib.sha256(json.dumps([lane['repository'], one['id'], one['text']]).encode()).hexdigest()}": (lane, one) for lane, one in asked}


def told_before(raw: object, due: dict[str, tuple[dict, dict]], now: float) -> dict[str, float]:
    """Args:
        raw: what ASKED holds, None without it.
        due: open_questions().

    Returns:
        When each question went out, by its key, without those of more than
        a WEEK ago that nobody asks any longer.
    """
    before = raw["told"] if isinstance(raw, dict) and isinstance(raw.get("told"), dict) else {}
    return {key: at for key, at in before.items() if key in due or now - at < WEEK}


def tell_owners(paths: tuple[Path, Path, Path], lanes: list[dict], now: float, read: Read, write: Write) -> None:
    """Sends each open question to the laptop once, as a radio post to the agent that ordered the work.

    Args:
        paths, now, read, write: as sync() takes them. ASKED holds what went
            out, written after each post; one the radio refused goes out with
            the next run.
        lanes: those of the list. One that asks more than POSTS_A_DAY times a
            day is heard on the page alone.
    """
    out, council, script = paths
    due = open_questions(lanes)
    told = told_before(read(out / ASKED), due, now)
    agents, errors = names(council, read), []
    for key, (lane, question) in due.items():
        today = sum(now - at < DAY for other, at in told.items() if other.startswith(f"{lane['topic']} "))
        if key in told or today >= POSTS_A_DAY:
            continue
        error = posted(script.parents[2] / RADIO, council, f"cloud/{lane['topic']}", (receiver(lane["owner"], agents), question_text(lane, question)))
        if error:
            errors.append(f"{lane['topic']}: {error}")
            continue
        told[key] = now
        write(out / ASKED, json.dumps({"v": 1, "told": told, "error": ""}, sort_keys=True))
    write(out / ASKED, json.dumps({"v": 1, "told": told, "error": "; ".join(errors)}, sort_keys=True))


def sync(paths: tuple[Path, Path, Path], now: float, read: Read, write: Write) -> None:
    """Writes the list of cloud agents and tells their owners what they ask.

    Args:
        paths: the sampler's directory, where OUTPUT holds the list with
            checked, the epoch of this run; the council root, whose
            rows/cloud-*/ are the rounds of cloud agents; and cloudstat.py of
            the installed kvb-org-parallel, which reads them and asks GitHub.
            A run without a list keeps the last one and names the error.
        now: epoch seconds of the run.
        read: reads a JSON file, None for a missing or broken one.
        write: replaces a file with a text atomically.
    """
    out = paths[0]
    found, error = listed(paths)
    if found is None:
        raw = read(out / OUTPUT)
        found = {**(raw if isinstance(raw, dict) and raw.get("version") == VERSION else NEVER), "error": error}
    write(out / OUTPUT, json.dumps({**found, "checked": now}, sort_keys=True, separators=(",", ":")))
    tell_owners(paths, found["lanes"], now, read, write)
