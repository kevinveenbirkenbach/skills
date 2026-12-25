#!/usr/bin/env python3
"""
Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves; the registry, the ETags and
        the sent calls live in its tend/ directory, the findings in track/.

Args:
    add <owner/repo> --owner <agent>: register a repository and its owner;
        its tasks row tend/<owner/repo> carries the delivery state.
    remove <owner/repo>: forget it; its tracked targets stay with track.py.
    list [--json]: one line per repository: repo, owner, listening or
        `agent not listening`.
    poll: one pass; per repository and area (AREAS) one conditional request;
        a 304 starts nothing, an area without an answer is named on stderr. A
        changed area polls its track.py targets; its ETag is kept once all of
        them answered. Every fingerprint no call named yet and no ack
        silences becomes one radio call to the owner, without its text. One
        the radio did not take goes out again; one not acked within RESEND
        seconds is sent once more and marks `agent not listening`.
    merge [--owner <agent>]: name the agent the merge cards go to, or without
        --owner run one round of merge_routine.py for it (tend_merge.py).

Exit codes:
    0 done; 1 the merge round or its call failed; 2 a bad argument.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
TRACK = SKILLS / "kvb-ci-observe" / "scripts" / "track.py"
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
MERGE = Path(__file__).resolve().with_name("tend_merge.py")
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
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
STATION = "kvb-ci-tend"
NOT_LISTENING = "agent not listening"
STATUS = re.compile(r"^HTTP/[0-9.]+ (\d{3})")
ETAG = re.compile(r"^etag:\s*(.+)$", re.IGNORECASE)


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_tend_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def folder() -> Path:
    return Path(load("councilroot", SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py").root())


def read(path: Path) -> dict:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def task_of(repo: str) -> str:
    return f"tend/{repo.lower()}"


def complaint(stderr: str, silent: str) -> str:
    """Returns:
        The first line of stderr, silent when it holds none.
    """
    lines = stderr.strip().splitlines()
    return lines[0] if lines else silent


def conditional(repo: str, path: str, etag: str) -> tuple[int, str, object]:
    """Args:
        etag: the ETag of the last 200 answer, "" for none.

    Returns:
        (status, etag, body): the HTTP status, the answer's ETag and its
        JSON body; status 0 when gh failed to answer. For any status but 200
        and 304 the body is why: GitHub's message, else gh's error line.
    """
    argv = ["gh", "api", "-i", *(["-H", f"If-None-Match: {etag}"] if etag else []), f"repos/{repo}/{path}"]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    head, _, body = done.stdout.replace("\r\n", "\n").partition("\n\n")
    lines = head.splitlines()
    found = STATUS.match(lines[0]) if lines else None
    status = int(found[1]) if found else 0
    tag = next((match[1].strip() for line in lines if (match := ETAG.match(line))), "")
    try:
        parsed = json.loads(body)
    except ValueError:
        parsed = None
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


def fresh(repo: str, area: str, etags: dict) -> Iterator[str]:
    """Args:
        etags: the ETag per repository and area; the answer's enters it only
            after every target of the area was polled without an error.

    Returns:
        Each fingerprint track.py prints, target by target.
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
            yield from filter(None, (line.split("\t", 1)[0] for line in said.splitlines()))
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


def call(owner: str, text: str) -> bool:
    return subprocess.run([sys.executable, str(RADIO), "send", "call", text, "--to", owner, "--session", STATION], capture_output=True, text=True, check=False).returncode == 0


def marked(repo: str, listening: bool, owner: str) -> None:
    words = ["--status", "running", "--description", f"tended for {owner}"] if listening else ["--status", "blocked", "--description", f"{NOT_LISTENING}: {owner} did not ack within {RESEND // 60} minutes"]
    subprocess.run([sys.executable, str(RASCI), "set", task_of(repo), *words], capture_output=True, text=True, check=False)


def message(skill: str, repo: str, fp: str) -> str:
    return f"tend: new finding {fp} in {repo}; run the {skill} skill on it, then ack it with track.py ack {fp} --verdict \"<what you did>\"."


def reach(fp: str, entry: dict, owner: str, now: float) -> None:
    """Args:
        entry: the row of the fingerprint in sent.json; "at" is when the
            radio took its call, None until then.
    """
    waits = entry["at"] is None
    if not waits and (entry["resent"] or now - entry["at"] < RESEND):
        return
    if not call(owner, message(entry["skill"], entry["repo"], fp)):
        print(f"tend: {entry['repo']} {fp}: the call to {owner} failed, the next pass sends it again", file=sys.stderr)
    elif waits:
        entry["at"] = now
    else:
        entry["resent"] = True


def mark_deaf(registry: dict, sent: dict) -> None:
    for repo, entry in registry.items():
        deaf = any(item["repo"] == repo and item["resent"] for item in sent.values())
        if deaf != entry.get("deaf", False):
            entry["deaf"] = deaf
            marked(repo, not deaf, entry["owner"])


def poll(root: Path, now: float) -> None:
    tend, acks = root / "tend", read(root / "track" / "acks.json")
    registry, etags = read(tend / "registry.json"), read(tend / "etags.json")
    sent = {fp: entry for fp, entry in read(tend / "sent.json").items() if fp not in acks}
    for fp, entry in sent.items():
        if entry["repo"] in registry:
            reach(fp, entry, registry[entry["repo"]]["owner"], now)
    write(tend / "sent.json", sent)
    for repo, area in itertools.product(registry, AREAS):
        for fp in fresh(repo, area, etags):
            if fp not in sent and fp not in acks:
                sent[fp] = {"repo": repo, "skill": AREAS[area][0], "at": None, "resent": False}
                write(tend / "sent.json", sent)
                reach(fp, sent[fp], registry[repo]["owner"], now)
                write(tend / "sent.json", sent)
        write(tend / "etags.json", etags)
    mark_deaf(registry, sent)
    write(tend / "registry.json", registry)


def listing(registry: dict, as_json: bool) -> str:
    rows = [{"repo": repo, "owner": entry["owner"], "listening": not entry.get("deaf", False)} for repo, entry in sorted(registry.items())]
    return json.dumps(rows, indent=1) if as_json else "\n".join(f"{row['repo']}\t{row['owner']}\t{'listening' if row['listening'] else NOT_LISTENING}" for row in rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Wake the owning agent only when a registered repository has something new (requirement 206).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("repo")
    p.add_argument("--owner", required=True)
    sub.add_parser("remove").add_argument("repo")
    sub.add_parser("list").add_argument("--json", action="store_true")
    sub.add_parser("poll")
    sub.add_parser("merge").add_argument("--owner")
    args = parser.parse_args()
    root = folder()
    if args.cmd == "merge":
        return load("merge", MERGE).turn(root / "tend" / "merge.json", args.owner, sys.modules[__name__])
    registry_path = root / "tend" / "registry.json"
    registry = read(registry_path)
    if args.cmd == "add":
        if not REPO.fullmatch(args.repo) or not AGENT.fullmatch(args.owner):
            parser.error("add takes owner/repo and an agent name")
        registry[args.repo] = {"owner": args.owner, "deaf": False}
        write(registry_path, registry)
        subprocess.run([sys.executable, str(RASCI), "set", task_of(args.repo), "--title", f"Tend {args.repo}", "--worker", args.owner], capture_output=True, text=True, check=False)
        marked(args.repo, True, args.owner)
        print(f"tending {args.repo} for {args.owner}")
    elif args.cmd == "remove":
        if registry.pop(args.repo, None) is None:
            parser.error(f"{args.repo} is not registered")
        write(registry_path, registry)
        subprocess.run([sys.executable, str(RASCI), "set", task_of(args.repo), "--status", "stopped"], capture_output=True, text=True, check=False)
        print(f"no longer tending {args.repo}")
    elif args.cmd == "list":
        print(listing(registry, args.json))
    else:
        poll(root, time.time())
    return 0


if __name__ == "__main__":
    sys.exit(main())
