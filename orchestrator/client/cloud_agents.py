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
SILENT = "cloud-silent.json"
VERSION = 2
ROUNDS = "rows/cloud-*/"
CLAIMS = ("*/claim.json", "*/*/claim.json")
RADIO = "kvb-org-radio/scripts/radio.py"
CHAIR = "chair/claim.json"
VACANT = "nobody holds the chair, so nobody was told; appoint one on the hub's page Agents, and the next run tells it"
LAPTOP = "laptop"
SECONDS = 100
RADIO_SECONDS = 30
DAY = 86400
WEEK = 7 * DAY
POSTS_A_DAY = 20
CALL_AFTER = 3600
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


def chairman(council: Path, read: Read) -> str:
    """Returns:
        Who coordinates: the name in the claim of the chair, the session of
        one without a name, "" while nobody holds it or the Claude Code
        session that claimed it has ended.
    """
    claim = read(council / CHAIR)
    if not isinstance(claim, dict):
        return ""
    if claim.get("runtime") == "claude-code":
        live = [found.get("sessionId") for found in map(read, (Path.home() / ".claude" / "sessions").glob("*.json")) if isinstance(found, dict)]
        if claim.get("session") not in live:
            return ""
    return next((name.strip() for name in (claim.get("name"), claim.get("session")) if isinstance(name, str) and name.strip()), "")


def present(council: Path, read: Read) -> tuple[list[str], str]:
    """Returns:
        (names(), chairman()): whom receiver() picks from.
    """
    return names(council, read), chairman(council, read)


def receiver(owner: str, agents: list[str], coordinator: str) -> str:
    """Returns:
        The agent of that name, else the first whose name starts with it,
        upper and lower case alike, else the coordinator: whom the page shows
        as the owner of a cloud agent.
    """
    wanted = owner.lower()
    fits = [name for name in agents if name.lower() == wanted] or [name for name in agents if wanted and name.lower().startswith(wanted)]
    return fits[0] if fits else coordinator


def question_text(lane: dict, question: dict) -> str:
    return (f"Cloud agent {lane['topic']} asks ({question['id']}): {question['text']} Way it took meanwhile: {question['way']} Pull request: {lane['pull']['url']} "
            f"Answer with the hub's tool cloud_message: repo {lane['repository']}, number {lane['pull']['number']}, kind answer, answers {question['id']}.")


def posted(radio: Path, council: Path, sender: str, call: tuple[str, str]) -> str:
    """Args:
        sender: the cloud agent, by its own name and never the operator's:
            the words are foreign.
        call: (the receiver, the text); "" receives while nobody holds the
            chair.

    Returns:
        Why the radio did not take the post, "" once it did.
    """
    if not call[0]:
        return VACANT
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


def silence_text(lane: dict, now: float) -> str:
    where = lane["pull"]["url"] if lane["pull"] else "none yet"
    session = f" Session: {lane['url']}" if lane["url"] else ""
    return f"Cloud agent {lane['topic']} gives no sign of life for {int((now - lane['beat']) // 60)} minutes. Pull request: {where}{session}"


def told_before(raw: object, due: dict[str, tuple[str, str, str]], now: float) -> dict[str, float]:
    """Args:
        raw: what the ledger holds, None without it.
        due: as tell() takes it.

    Returns:
        When each post went out, by its key, without those of more than a
        WEEK ago that are not due any longer.
    """
    before = raw["told"] if isinstance(raw, dict) and isinstance(raw.get("told"), dict) else {}
    return {key: at for key, at in before.items() if key in due or now - at < WEEK}


def tell(paths: tuple[Path, Path, Path], posts: tuple[str, dict[str, tuple[str, str, str]]], now: float, read: Read, write: Write) -> None:
    """Sends each due post once, as a radio post by the name of its cloud agent.

    Args:
        paths, now, read, write: as sync() takes them.
        posts: (ledger, due). ledger is the file of the sampler's directory
            that holds what went out, written after each post; one the radio
            refused goes out with the next run, as does one without a
            receiver. due holds (topic, receiver, text) by a key that starts
            with the topic. A topic with
            POSTS_A_DAY posts within a day is heard on the page alone.
    """
    (out, council, script), (ledger, due) = paths, posts
    told, errors = told_before(read(out / ledger), due, now), []
    for key, (topic, *call) in due.items():
        today = sum(now - at < DAY for other, at in told.items() if other.startswith(f"{topic} "))
        if key in told or today >= POSTS_A_DAY:
            continue
        error = posted(script.parents[2] / RADIO, council, f"cloud/{topic}", tuple(call))
        if error:
            errors.append(f"{topic}: {error}")
            continue
        told[key] = now
        write(out / ledger, json.dumps({"v": 1, "told": told, "error": ""}, sort_keys=True))
    write(out / ledger, json.dumps({"v": 1, "told": told, "error": "; ".join(errors)}, sort_keys=True))


def tell_owners(paths: tuple[Path, Path, Path], lanes: list[dict], now: float, read: Read, write: Write) -> None:
    """Sends each open question to the laptop once to the agent that ordered the work.

    Args:
        paths, now, read, write: as sync() takes them; ASKED is the ledger.
        lanes: those of the list.
    """
    here = present(paths[1], read)
    due = {key: (lane["topic"], receiver(lane["owner"], *here), question_text(lane, question)) for key, (lane, question) in open_questions(lanes).items()}
    tell(paths, (ASKED, due), now, read, write)


def tell_coordinator(paths: tuple[Path, Path, Path], lanes: list[dict], now: float, read: Read, write: Write) -> None:
    """Calls the coordinator once for each cloud agent silent for CALL_AFTER.

    Args:
        paths, now, read, write: as sync() takes them; SILENT is the ledger,
            whose key holds the last sign of life, so only a silence after a
            new one is told again.
        lanes: those of a list GitHub answered for; one it did not answer for
            may have given a sign nobody read.
    """
    mute = [lane for lane in lanes if lane["silent"] and not lane["unread"] and lane["beat"] is not None and now - lane["beat"] >= CALL_AFTER]
    coordinator = chairman(paths[1], read)
    due = {f"{lane['topic']} {lane['beat']:.0f}": (lane["topic"], coordinator, silence_text(lane, now)) for lane in mute}
    tell(paths, (SILENT, due), now, read, write)


def sync(paths: tuple[Path, Path, Path], now: float, read: Read, write: Write) -> None:
    """Writes the list of cloud agents, tells their owners what they ask and the coordinator who is silent.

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
    if not error:
        tell_coordinator(paths, found["lanes"], now, read, write)
