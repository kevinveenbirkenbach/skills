#!/usr/bin/env python3
"""
Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves; the registry, the ETags and
        the sent calls live in its tend/ directory, the findings in track/.

Args:
    add <owner/repo> --owner <agent> [--watch]: register a repository and
        its owner; its tasks row tend/<owner/repo> carries the delivery
        state. --watch: watched.py looks at its pull requests, runs and
        issues and tells the line that works on each, in one message; remove
        alone ends that.
    owner <owner/repo> <number> --to <agent>: the line that is told about
        this pull request of a watched repository.
    open <owner/repo>: everything open there, most urgent first.
    remove <owner/repo>: forget it; its tracked targets stay with track.py.
    found <owner/repo> [--skill <skill>]: every finding poll holds that nobody
        acked yet, the newest call first, one line each: fingerprint, skill,
        when its first call went out (UTC, - for not yet), and what track.py knows
        of it.
    list [--json]: one line per repository: repo, owner, listening or
        `agent not listening`.
    poll: one pass; first what the last one left to send, then the look at
        each watched repository, then per repository and area (AREAS) one
        conditional request; a 304 starts nothing, an area without an answer
        is named on stderr. A changed area polls its track.py targets; its
        ETag is kept once all of them answered. The fingerprints no call
        named yet and no ack silences go to the owner in one radio call per
        repository and skill, without their text; several are named by their
        number and `found`. An alert of a style rule calls nobody. One the
        radio did not take goes out again; one not acked within RESEND seconds
        is sent once more and marks `agent not listening`. What a call named
        is kept before the next call.
    merge [--owner <agent>]: name the agent the merge cards go to, or without
        --owner run one round of merge_routine.py for it (tend_merge.py).

Exit codes:
    0 done; 1 the merge round or its call failed; 2 a bad argument.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import itertools
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
TRACK = SKILLS / "kvb-ci-observe" / "scripts" / "track.py"
SCANNED = SKILLS / "kvb-ci-observe" / "scripts" / "scanned.py"
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
MERGE = Path(__file__).resolve().with_name("tend_merge.py")
WATCH = Path(__file__).resolve().with_name("watched.py")
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
ORGANIZE = SKILLS / "kvb-org-organize" / "scripts"
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
AGENT = re.compile(r"[^\x00-\x1f\x7f]{1,80}")
AREAS = {
    "prs": ("kvb-ci-tend-prs", "pulls?state=open&per_page=100"),
    "issues": ("kvb-ci-tend-issues", "issues?state=open&per_page=100"),
    "code scanning": ("kvb-ci-tend-security", "code-scanning/alerts?state=open&per_page=100"),
    "secret scanning": ("kvb-ci-tend-security", "secret-scanning/alerts?state=open&per_page=100&hide_secret=true"),
    "Dependabot": ("kvb-ci-tend-security", "dependabot/alerts?state=open&per_page=100"),
}
ALERTS = {"code scanning": "--codeql", "secret scanning": "--secrets", "Dependabot": "--dependabot"}
POLLED = (0, 10, 20, 30)
RESEND = 1800
ANSWER_SECONDS = 60
STATION = "kvb-ci-tend"
WATCHED = ("prs", "issues")
NOT_LISTENING = "agent not listening"
STATUS = re.compile(r"^HTTP/[0-9.]+ (\d{3})")
ETAG = re.compile(r"^etag:[ \t]*(.+)$", re.IGNORECASE | re.MULTILINE)


class Usage(Exception):
    pass


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_tend_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.cache
def nofollow() -> ModuleType:
    return load("nofollow", ORGANIZE / "nofollow.py")


def folder() -> Path:
    return Path(load("councilroot", ORGANIZE / "councilroot.py").root())


def read(path: Path) -> dict:
    try:
        found = json.loads(nofollow().read_text(path.parents[1], path))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def write(path: Path, data: dict) -> None:
    path.parents[1].mkdir(parents=True, exist_ok=True)
    nofollow().replace(path.parents[1], path, json.dumps(data, indent=1, sort_keys=True), 0o600)


def file_of(root: Path) -> Path:
    return root / "tend" / "registry.json"


@contextlib.contextmanager
def changing(root: Path) -> Iterator[dict]:
    """Yields:
        The registry, for one holder at a time, kept once it differs.
    """
    root.mkdir(parents=True, exist_ok=True)
    with nofollow().locked(root, file_of(root).with_suffix(".lock"), 0o600, None):
        registry = read(file_of(root))
        before = json.dumps(registry, sort_keys=True)
        yield registry
        if json.dumps(registry, sort_keys=True) != before:
            write(file_of(root), registry)


def task_of(repo: str) -> str:
    return f"tend/{repo.lower()}"


def complaint(stderr: str, silent: str) -> str:
    """Returns:
        The first line of stderr, silent when it holds none.
    """
    lines = stderr.strip().splitlines()
    return lines[0] if lines else silent


def parted(answer: str) -> tuple[int, str, object]:
    """Returns:
        The HTTP status in what `gh api -i` printed, 0 without one, its ETag
        and its JSON body, None for no JSON.
    """
    head, _, body = answer.replace("\r\n", "\n").partition("\n\n")
    status, tag = STATUS.match(head), ETAG.search(head)
    try:
        parsed = json.loads(body)
    except ValueError:
        parsed = None
    return int(status[1]) if status else 0, tag[1].strip() if tag else "", parsed


def conditional(repo: str, path: str, etag: str) -> tuple[int, str, object]:
    """Args:
        etag: the ETag of the last 200 answer, "" for none.

    Returns:
        (status, etag, body): the HTTP status, the answer's ETag and its
        JSON body; status 0 when gh failed to answer. For any status but 200
        and 304 the body is why: GitHub's message, else gh's error line.
    """
    argv = ["gh", "api", "-i", *(["-H", f"If-None-Match: {etag}"] if etag else []), f"repos/{repo}/{path}"]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=ANSWER_SECONDS)
    except subprocess.TimeoutExpired:
        return 0, "", f"no answer within {ANSWER_SECONDS} s"
    status, tag, parsed = parted(done.stdout)
    if status in (200, 304):
        return status, tag, parsed
    said = parsed.get("message") if isinstance(parsed, dict) else None
    return status, tag, said or complaint(done.stderr, "gh gave no answer")


def targets(area: str, repo: str, body: object) -> list[list[str]]:
    """Returns:
        The track.py add argv per target of the area: one comments target
        per open pull request, one issues target, one alerts target per
        source, so a source that fails never takes the others with it.
    """
    if area == "prs":
        return [["add", "comments", repo, str(item["number"])] for item in body if isinstance(item, dict) and isinstance(item.get("number"), int)] if isinstance(body, list) else []
    if area == "issues":
        return [["add", "issues", repo]]
    return [["add", "alerts", repo, ALERTS[area]]]


def track(argv: list[str]) -> tuple[int, str]:
    """Returns:
        track.py's exit code and what it printed; its errors go to stderr.
    """
    done = subprocess.run([sys.executable, str(TRACK), *argv], stdout=subprocess.PIPE, text=True, check=False)
    return done.returncode, done.stdout


def fresh(repo: str, area: str, etags: dict) -> Iterator[list[list[str]]]:
    """Args:
        etags: the ETag per repository and area; the answer's enters it only
            after every target of the area was polled without an error.

    Returns:
        Target by target, the rows track.py prints, each split into cells.
    """
    key = f"{repo} {area}"
    status, tag, body = conditional(repo, AREAS[area][1], etags.get(key, ""))
    if status != 200:
        if status != 304:
            print(f"tend: {repo} {area}: {f'HTTP {status}: ' if status else ''}{body}", file=sys.stderr)
        return
    whole = isinstance(body, list)
    for argv in targets(area, repo, body):
        code, said = track(argv)
        if code == 0:
            code, said = track(["poll", said.strip()])
            yield [line.split("\t") for line in said.splitlines() if line]
        whole = whole and code in POLLED
    if whole:
        etags[key] = tag


def ack(fp: str, verdict: str) -> str | None:
    """Returns:
        None once track.py acked the fingerprint with the verdict, else the
        first line of its error.
    """
    done = subprocess.run([sys.executable, str(TRACK), "ack", fp, "--verdict", verdict], capture_output=True, text=True, check=False)
    return None if done.returncode == 0 else complaint(done.stderr, "track.py ack failed")


def radio(owner: str, *words: str) -> bool:
    return subprocess.run([sys.executable, str(RADIO), *words, "--to", owner, "--session", STATION], capture_output=True, text=True, check=False).returncode == 0


def call(owner: str, text: str) -> bool:
    return radio(owner, "send", "call", text)


def tell(owner: str, urgent: bool, text: str) -> bool:
    return call(owner, text) if urgent else radio(owner, "post", text)


def marked(repo: str, listening: bool, owner: str) -> None:
    words = ["--status", "running", "--description", f"tended for {owner}"] if listening else ["--status", "blocked", "--description", f"{NOT_LISTENING}: {owner} did not ack within {RESEND // 60} minutes"]
    subprocess.run([sys.executable, str(RASCI), "set", task_of(repo), *words], capture_output=True, text=True, check=False)


def message(skill: str, repo: str, fps: list[str], new: int) -> str:
    """Args:
        fps: what the call is about.
        new: how many of them no call named before.
    """
    counted = " and ".join(f"{count} {word}" for count, word in ((new, "new"), (len(fps) - new, "unacked")) if count)
    if len(fps) == 1:
        return f"tend: {counted} finding in {repo}: {fps[0]}; tend.py found {repo} --skill {skill} lists it. Run the {skill} skill on it, then ack it with track.py ack {fps[0]} --verdict \"<what you did>\"."
    return f"tend: {counted} findings in {repo}; tend.py found {repo} --skill {skill} lists them, the newest first. Run the {skill} skill on them, then ack each with track.py ack <fingerprint> --verdict \"<what you did>\"."


def due(entry: dict, now: float) -> bool:
    return entry["at"] is None or (not entry["resent"] and now - entry["at"] >= RESEND)


def reach(registry: dict, sent: dict, now: float, told: set[tuple[str, str]], keep: Callable[[], None]) -> None:
    """Args:
        sent: the row of each fingerprint in sent.json; "at" is when the
            radio took its call, None until then.
        told: the repositories and skills this pass called for already; each
            gets one call at most, what is left waits for the next pass.
        keep: writes sent down, before the next call.
    """
    bundles: dict[tuple[str, str], list[str]] = {}
    for fp, entry in sent.items():
        if entry["repo"] in registry and (entry["repo"], entry["skill"]) not in told and due(entry, now):
            bundles.setdefault((entry["repo"], entry["skill"]), []).append(fp)
    for (repo, skill), fps in bundles.items():
        owner = registry[repo]["owner"]
        told.add((repo, skill))
        if not call(owner, message(skill, repo, fps, sum(sent[fp]["at"] is None for fp in fps))):
            print(f"tend: {repo}: the call to {owner} failed, the next pass sends it again ({len(fps)} for {skill})", file=sys.stderr)
            continue
        for fp in fps:
            sent[fp].update({"at": now} if sent[fp]["at"] is None else {"resent": True})
        keep()


def seen_of(root: Path, repo: str) -> Path:
    return root / "tend" / "watch" / f"{repo.replace('/', '__')}.json"


def watch(root: Path, registry: dict, now: float) -> None:
    """Looks at each watched repository whose last look is long ago; a silent GitHub changes nothing."""
    watching = load("watch", WATCH)
    live = set(load("council", ORGANIZE / "council.py").live_sessions().values())
    for repo, entry in registry.items():
        state = read(seen_of(root, repo))
        if not entry.get("watch") or (state and now - state["at"] < watching.PAUSE):
            continue
        try:
            state = watching.look(repo, entry, state, read(root / "rasci.json"), now)
            watching.deliver(repo, entry["owner"], state, lambda line, urgent, text: (line in live or not live) and tell(line, urgent, text))
        except (watching.Silent, LookupError, TypeError, ValueError) as error:
            print(f"tend: {repo} watch: {error if isinstance(error, watching.Silent) else f'an answer of an unknown shape ({error!r})'}", file=sys.stderr)
            continue
        with changing(root) as tended:
            if repo in tended:
                write(seen_of(root, repo), state)


def mark_deaf(root: Path, sent: dict) -> None:
    changed = []
    with changing(root) as registry:
        for repo, entry in registry.items():
            deaf = any(item["repo"] == repo and item["resent"] for item in sent.values())
            if deaf != entry.get("deaf", False):
                entry["deaf"] = deaf
                changed.append((repo, not deaf, entry["owner"]))
    for repo, listening, owner in changed:
        marked(repo, listening, owner)


def known(root: Path) -> dict[str, dict]:
    """Returns:
        What track.py keeps of each fingerprint: its label and its text.
    """
    return {fp: cluster for file in sorted((root / "track").glob("*.json")) for fp, cluster in read(file).get("clusters", {}).items()}


def silenced(entry: dict, label: str, registry: dict, quiet: Callable[[str], bool]) -> bool:
    """Args:
        entry: a row of sent.json.
        label: what known() has of it, "" for nothing.
        quiet: whether a label names a rule on style (scanned.py).

    Returns:
        Whether it calls nobody: an alert of a style rule, or one the watch
        of its repository took over.
    """
    return quiet(label) or entry["skill"] in {AREAS[area][0] for area in WATCHED} and entry["repo"] in registry and bool(registry[entry["repo"]].get("watch"))


def ask(tend: Path, registry: dict, sent: dict, acks: dict) -> None:
    """Args:
        sent: gets a row for every fingerprint that is new and whose rule
            is about more than style, kept before the next question.
    """
    etags, quiet = read(tend / "etags.json"), load("scanned", SCANNED).quiet
    for repo, area in itertools.product(registry, AREAS):
        if area in WATCHED and registry[repo].get("watch"):
            continue
        for rows in fresh(repo, area, etags):
            sent.update({fp: {"repo": repo, "skill": AREAS[area][0], "at": None, "resent": False} for fp, _, label, *_ in rows if not quiet(label) and fp not in sent and fp not in acks})
            write(tend / "sent.json", sent)
        write(tend / "etags.json", etags)


def waiting(root: Path, acks: dict) -> dict:
    """Returns:
        The rows of sent.json nobody acked, those silenced() left out.
    """
    held, registry, quiet = known(root), read(file_of(root)), load("scanned", SCANNED).quiet
    return {fp: entry for fp, entry in read(root / "tend" / "sent.json").items() if fp not in acks and not silenced(entry, held[fp]["label"] if fp in held else "", registry, quiet)}


def poll(root: Path, now: float) -> None:
    tend, acks = root / "tend", read(root / "track" / "acks.json")
    registry, sent, told = read(file_of(root)), waiting(root, acks), set()
    keep = functools.partial(write, tend / "sent.json", sent)
    keep()
    reach(registry, sent, now, told, keep)
    mark_deaf(root, sent)
    watch(root, registry, now)
    ask(tend, registry, sent, acks)
    reach(registry, sent, now, told, keep)


def listing(registry: dict, as_json: bool) -> str:
    rows = [{"repo": repo, "owner": entry["owner"], "listening": not entry.get("deaf", False)} for repo, entry in sorted(registry.items())]
    return json.dumps(rows, indent=1) if as_json else "\n".join(f"{row['repo']}\t{row['owner']}\t{'listening' if row['listening'] else NOT_LISTENING}" for row in rows)


def cmd_add(args: argparse.Namespace, root: Path) -> int:
    if not REPO.fullmatch(args.repo) or not AGENT.fullmatch(args.owner):
        raise Usage("add takes owner/repo and an agent name")
    with changing(root) as registry:
        held = {"watch": False, "lines": {}, **registry.get(args.repo, {})}
        watched = args.watch or held["watch"]
        registry[args.repo] = {"owner": args.owner, "deaf": False, "watch": watched, "lines": held["lines"]}
    subprocess.run([sys.executable, str(RASCI), "set", task_of(args.repo), "--title", f"Tend {args.repo}", "--worker", args.owner], capture_output=True, text=True, check=False)
    marked(args.repo, True, args.owner)
    print(f"{'watching' if watched else 'tending'} {args.repo} for {args.owner}")
    return 0


def needs_watch(registry: dict, repo: str) -> None:
    if repo not in registry or not registry[repo].get("watch"):
        raise Usage(f"{repo} is not watched")


def cmd_owner(args: argparse.Namespace, root: Path) -> int:
    if not AGENT.fullmatch(args.to):
        raise Usage("--to takes an agent name")
    with changing(root) as registry:
        needs_watch(registry, args.repo)
        registry[args.repo]["lines"][str(args.number)] = {"to": args.to, "at": time.time()}
    print(f"{args.repo}#{args.number} is told to {args.to} from the next look on")
    return 0


def cmd_open(args: argparse.Namespace, root: Path) -> int:
    needs_watch(read(file_of(root)), args.repo)
    state = read(seen_of(root, args.repo))
    print(load("watch", WATCH).listing(state["items"], time.time()) if state else "no look yet")
    return 0


def cmd_found(args: argparse.Namespace, root: Path) -> int:
    if args.repo not in read(file_of(root)):
        raise Usage(f"{args.repo} is not registered")
    held, printable = known(root), load("track", TRACK).printable
    rows = [(fp, entry) for fp, entry in waiting(root, read(root / "track" / "acks.json")).items() if entry["repo"] == args.repo and args.skill in (None, entry["skill"])]
    for fp, entry in sorted(rows, key=lambda row: float("-inf") if row[1]["at"] is None else -row[1]["at"]):
        called = "-" if entry["at"] is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(entry["at"]))
        print("\t".join(map(printable, [fp, entry["skill"], called, *((held[fp]["label"], held[fp]["text"]) if fp in held else ())])))
    return 0


def cmd_remove(args: argparse.Namespace, root: Path) -> int:
    with changing(root) as registry:
        if registry.pop(args.repo, None) is None:
            raise Usage(f"{args.repo} is not registered")
    seen_of(root, args.repo).unlink(missing_ok=True)
    subprocess.run([sys.executable, str(RASCI), "set", task_of(args.repo), "--status", "stopped"], capture_output=True, text=True, check=False)
    print(f"no longer tending {args.repo}")
    return 0


def cmd_list(args: argparse.Namespace, root: Path) -> int:
    print(listing(read(file_of(root)), args.json))
    return 0


def cmd_poll(_args: argparse.Namespace, root: Path) -> int:
    poll(root, time.time())
    return 0


def cmd_merge(args: argparse.Namespace, root: Path) -> int:
    return load("merge", MERGE).turn(root / "tend" / "merge.json", args.owner, sys.modules[__name__])


def main() -> int:
    parser = argparse.ArgumentParser(description="Wake the owning agent only when a registered repository has something new (requirements 206 and 466).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    words = {name: sub.add_parser(name) for name in ("add", "owner", "open", "found", "remove", "list", "poll", "merge")}
    for name in ("add", "owner", "open", "found", "remove"):
        words[name].add_argument("repo")
    words["add"].add_argument("--owner", required=True)
    words["add"].add_argument("--watch", action="store_true")
    words["found"].add_argument("--skill")
    words["owner"].add_argument("number", type=int)
    words["owner"].add_argument("--to", required=True)
    words["list"].add_argument("--json", action="store_true")
    words["merge"].add_argument("--owner")
    args, root = parser.parse_args(), folder()
    try:
        return {"add": cmd_add, "owner": cmd_owner, "open": cmd_open, "found": cmd_found, "remove": cmd_remove, "list": cmd_list, "poll": cmd_poll, "merge": cmd_merge}[args.cmd](args, root)
    except Usage as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
