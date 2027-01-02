"""Everything an agent holds, read at that moment from where it is kept.

Returns:
    listed() gives one line per thing: {"source", "id", "text", "marks",
    "running", "unknown"}. A source that cannot be read gives one line with
    unknown true that says why, never none.
"""

from __future__ import annotations

import importlib.util
import json
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import workfolders

SKILLS = Path(__file__).resolve().parents[2]
HUB = "http://127.0.0.1:{0}"
HUB_SECONDS = 15
GUARD = {"X-Kvb-Orchestrator": "1"}
ROWS = "operator/"
ENDED = ("done", "stopped")
CLICKED = ("queued", "running")
OVER = "done"
FORK = "from a fork"
FOLDER_KINDS = ("worktree:", "dir:")
TEXT = 160


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def sibling(path: str) -> ModuleType:
    """Args:
        path: a script of another skill, below the folder of the skills.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_signoff_{Path(path).stem}", SKILLS / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


council = sibling("kvb-org-organize/scripts/council.py")
councilroot = sibling("kvb-org-organize/scripts/councilroot.py")
rasci = sibling("kvb-org-rasci/scripts/rasci.py")
untrusted = sibling("kvb-org-radio/scripts/untrusted.py")


def asked(port: int) -> Callable[[str], object]:
    def ask(path: str) -> object:
        with OPENER.open(urllib.request.Request(HUB.format(port) + path, headers=GUARD), timeout=HUB_SECONDS) as answer:
            return json.loads(answer.read())

    return ask


class Places(NamedTuple):
    """Args:
        hub: what the hub answers a program of the host on a path.
        folders: folders of the agent nobody recorded.
    """

    hub: Callable[[str], object]
    folders: tuple[Path, ...]


@dataclass(frozen=True)
class Agent:
    name: str
    sessions: frozenset[str]

    def called(self, name: object) -> bool:
        return isinstance(name, str) and rasci.plain_agent(name.strip()).casefold() == self.name.casefold()

    def works(self, session: object, name: object) -> bool:
        return (isinstance(session, str) and session in self.sessions) or self.called(name)


class Seen(NamedTuple):
    """Args:
        agent: whose lines these are.
        lines: every line of it, read at one moment.
        counts: how many each source gave, -1 for an unread one.
        forks: pull requests from a fork whose branch has the name of one of
            the agent: anybody can open such a one, so none is a line of it.
    """

    agent: Agent
    lines: list[dict]
    counts: dict[str, int]
    forks: list[dict]


def agent_of(name: str) -> Agent:
    plain = rasci.plain_agent(name.strip())
    held = {claim["session"] for _, claim in council.claims() if isinstance(claim.get("name"), str) and rasci.plain_agent(claim["name"]).casefold() == plain.casefold()}
    live = {session for session, title in council.live_sessions().items() if isinstance(title, str) and rasci.plain_agent(title).casefold() == plain.casefold()}
    return Agent(plain, frozenset(held | live))


def plain(value: object) -> str:
    """Returns:
        str(value) as one line that hides nothing: each white space but the
        blank as [U+XXXX], every other character as the radio shows it. Two
        names stay two, as a bracket before a written U+ is shown that way too.
    """
    written = str(value).replace("[U+", "[U+005B]U+")
    return "".join(f"[U+{ord(char):04X}]" if char.isspace() and char != " " else untrusted.shown(char) for char in written)


def line(source: str, name: object, text: object, marks: list[str]) -> dict:
    """Args:
        name, text, marks: as others wrote them; the line holds them escaped,
            and key() is made of that name.
    """
    return {"source": source, "id": plain(name), "text": untrusted.cut(untrusted.escaped(text), TEXT), "marks": [plain(mark) for mark in marks], "running": False, "unknown": False}


def unknown(source: str, error: object, name: str) -> dict:
    words = f"cannot be read: {error}"
    return {**line(source, name, words, [words]), "unknown": True}


def stored(path: Path, empty: object) -> object:
    """Returns:
        The JSON at path, empty while there is no file; below the council
        folder no link counts as one.
    """
    try:
        return json.loads(council.nofollow.read_text(council.ROOT, path) if path.is_relative_to(council.ROOT) else path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty


def kept(name: str) -> dict:
    """Returns:
        What the timers of the hub last wrote into the file about GitHub and
        the cloud; without the file nobody knows, so that is an error.
    """
    return json.loads((councilroot.durable() / "github" / name).read_text(encoding="utf-8"))


def recorded() -> dict[str, dict]:
    """Returns:
        Every row of the register, the ended ones too.
    """
    rows = stored(council.ROOT / rasci.DB.name, {})
    if not isinstance(rows, dict) or not all(isinstance(row, dict) for row in rows.values()):
        raise ValueError("the register is no list of tasks")
    return rows


def register() -> dict[str, dict]:
    return {task: row for task, row in recorded().items() if row.get("status") not in ENDED}


def holds(agent: Agent, row: dict) -> bool:
    roles = row.get("roles")
    return agent.called(row.get("worker")) or (isinstance(roles, dict) and any(agent.called(party) and "A" in str(letters) for party, letters in roles.items()))


def cards(agent: Agent, places: Places) -> Iterator[dict]:
    for card in places.hub("/api/match")["cards"]:
        if card["kind"] != "command" and card.get("blocked_kind") != OVER and agent.called(card.get("agent")):
            title = next((card[name] for name in ("title", "question", "command") if card.get(name)), "")
            yield line("card", card["id"], title, [])


def pinned(row: dict) -> list[str]:
    """Returns:
        The files an operator row pins by their hash.
    """
    return sorted(row["pins"]) if isinstance(row.get("pins"), dict) else []


def rows(agent: Agent, _: Places) -> Iterator[dict]:
    for task, row in register().items():
        if task.startswith(ROWS) and holds(agent, row):
            mark = row.get("cli")
            yield {**line("row", task, row.get("title"), [f"pins {path}" for path in pinned(row)]), "running": isinstance(mark, dict) and mark.get("state") in CLICKED}


def jobs(agent: Agent, _: Places) -> Iterator[dict]:
    for job in stored(council.ROOT / "queue.json", {"entries": []})["entries"]:
        if agent.works(job["session"], job.get("name")):
            yield line("job", job["id"], f"{job['status']}: {job['cmd']}", [])


def helpers(agent: Agent, _: Places) -> Iterator[dict]:
    for session in sorted(agent.sessions):
        for helper in stored(council.ROOT / "subagents" / f"{session}.json", {"live": []})["live"]:
            yield line("helper", helper["key"], helper["name"] or helper["type"], [])


def offices(agent: Agent, _: Places) -> Iterator[dict]:
    for office in council.walked():
        claim = council.read_claim(council.ROOT / office)
        if claim is None:
            yield unknown("office", "its claim has another form", office)
        elif agent.works(claim["session"], claim.get("name")):
            yield line("office", office, claim.get("work"), [])


def tasks(agent: Agent, places: Places) -> Iterator[dict]:
    held = {entry["id"] for entry in offices(agent, places)}
    for task, row in register().items():
        if not task.startswith(ROWS) and plain(task) not in held and holds(agent, row):
            yield line("task", task, row.get("title") or row.get("status"), [])


def packages(agent: Agent, _: Places) -> Iterator[dict]:
    joined = stored(councilroot.durable() / "github" / "cloud-merged.json", {"merged": {}})["merged"]
    for topic, package in kept("cloud-shelf.json")["packages"].items():
        if agent.called(package.get("owner")) and package["fingerprint"] not in joined:
            yield line("package", topic, f"version {package['version']}" + (f" for {package['branch']}" if package.get("branch") else ""), ["not joined"])


def branches(agent: Agent) -> set[str]:
    return {row["branch"] for row in register().values() if row.get("branch") and holds(agent, row)}


def headed(agent: Agent) -> dict[str, dict]:
    """Returns:
        Each open pull request whose branch has the name of one of the agent,
        by its repository and number; foreign is one somebody else sent from
        a fork.
    """
    named, found = branches(agent), kept("github.json")
    pulls = [pull for pull in found["prs"] if pull["head"] in named and pull["state"].casefold() == "open"]
    if any("fork" not in pull for pull in pulls):
        raise ValueError("github.json is older than this program and names no forks: wait for the next full run of its timer, then run the same step again")
    return {f"{pull['repo']}#{pull['number']}": {**pull, "foreign": pull["fork"] and pull["author"] != found["viewer"]} for pull in pulls}


def pulls(agent: Agent, _: Places) -> Iterator[dict]:
    for name, pull in headed(agent).items():
        yield line("pull", name, pull["title"], [FORK] if pull["foreign"] else [])


def watches(agent: Agent, _: Places) -> Iterator[dict]:
    named = branches(agent) | {name for name, pull in headed(agent).items() if not pull["foreign"]}
    for path in sorted((council.ROOT / "track").glob("*.json")):
        entry = stored(path, {})
        if path.stem != "acks" and not entry.get("terminal") and (str(entry.get("ref")) in named or f"{entry.get('repo')}#{entry.get('ref')}" in named):
            yield line("watch", path.stem, f"{entry.get('kind')} {entry.get('repo')} {entry.get('ref')}", [])


def places_of(row: dict) -> list[Path]:
    """Returns:
        The absolute folders a task of the register names.
    """
    kept = row.get("artifacts") if isinstance(row.get("artifacts"), list) else []
    refs = [entry.get("ref") if isinstance(entry, dict) else entry for entry in kept]
    named = [ref.partition(":")[2] for ref in refs if isinstance(ref, str) and ref.startswith(FOLDER_KINDS)]
    return [Path(name) for name in (row.get("workdir"), *named) if isinstance(name, str) and name.startswith("/")]


def folders_of(agent: Agent, places: Places) -> list[Path]:
    """Returns:
        The folders the agent's tasks, rows left out, and its caller name,
        each once and only where there is one.
    """
    found = [path for task, row in register().items() if not task.startswith(ROWS) and holds(agent, row) for path in places_of(row)]
    return sorted({path.resolve() for path in (*found, *places.folders) if path.is_dir()})


def around(folders: list[Path]) -> list[Path]:
    """Returns:
        Every clone known to this account that may read objects from one of
        the folders: those beside them and those the register names.
    """
    named = {path.resolve() for row in recorded().values() for path in places_of(row) if path.is_dir()}
    return workfolders.neighbours(sorted({*folders, *named}))


def clones(agent: Agent, places: Places) -> Iterator[dict]:
    mine = folders_of(agent, places)
    near = around(mine)
    for folder in mine:
        if not (folder / ".git").exists():
            yield line("folder", folder, "no clone: nothing says what of it is kept elsewhere", ["not in git"])
            continue
        kind = "clone" if workfolders.real(folder / ".git") else "work copy"
        try:
            yield line("clone", folder, kind, workfolders.marks(folder, near))
        except (workfolders.Unread, OSError) as error:
            yield unknown("clone", error, str(folder))


SOURCES = {"card": cards, "row": rows, "job": jobs, "helper": helpers, "office": offices, "task": tasks, "package": packages, "pull": pulls, "watch": watches, "clone": clones}


def listed(agent: Agent, places: Places) -> Seen:
    found, counts, forks = [], {}, []
    for source, read in SOURCES.items():
        try:
            given = list(read(agent, places))
            lines = [entry for entry in given if entry["marks"] != [FORK]]
            forks += [entry for entry in given if entry["marks"] == [FORK]]
            counts[source] = len(lines)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            lines, counts[source] = [unknown(source, f"{type(error).__name__}: {error}", "unknown")], -1
        found += lines
    return Seen(agent, found, counts, forks)


def key(entry: dict) -> str:
    return f"{entry['source']}:{entry['id']}"


def openly(entry: dict) -> bool:
    """Returns:
        Whether the line is work somebody still has to do: every one but a
        folder without a mark.
    """
    return entry["source"] not in ("clone", "folder") or bool(entry["marks"]) or entry["unknown"]
