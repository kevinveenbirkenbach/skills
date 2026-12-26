#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --tree: the tree file `pkgmgr branch tree` writes; it names the
        checkouts and the branch tips read.
    --secret-tool: the secret-tool binary the host client key is read with.

Returns:
    Exit 0; a failure goes to stderr. The host half of the galaxy's
    checkout facts (397 decisions 7 and 8): for each planet the hub lists at
    WANTED_ROUTE, facts_of() its checkout, posted host-signed to
    FACTS_ROUTE, so the hub container never reads a checkout.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

import hostkey
import hub_api

WANTED_ROUTE = "/api/galaxy/wanted"
FACTS_ROUTE = "/api/galaxy/facts"
NAME_PARTS = 3
GIT_SECONDS = 20
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
REGULAR = ("100644", "100755")
README = re.compile(r"readme(?:\.(?:md|markdown|rst|txt))?", re.IGNORECASE)
REQUIREMENTS = "docs/requirements/"
DOC = re.compile(r"[0-9]{1,6}-[^/]+\.md")
BUILDINGS = 40
TAGS_LIMIT = 64
HOUSE_LIMIT = 50
README_LIMIT = 64 * 1024
DOC_LIMIT = 256 * 1024
BOX = re.compile(r"\s*[-*+]\s+\[([ xX])\](?:\s|$)")
HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*")
FENCE = re.compile(r"\s*(?:```|~~~)")
NUMBER = re.compile(r"([0-9]{1,6})-")
CRITERIA = "acceptance criteria"
ROOF = "tests"
TITLE_LIMIT = 200
OUTPUT_LIMIT = 300
NO_HOST_KEY = "no host client key in the Secret Service yet: kvb-orchestrator-connections makes one and the operator pairs it in the account popup; the hub takes galaxy facts signed by it only"
Box = tuple[str, str, bool]
Row = tuple[str, str, int, str]


def git(checkout: Path, args: list[str], given: bytes) -> bytes | None:
    """Args:
        checkout: the work tree git reads in.
        args: the arguments of a reading git command.
        given: what git reads on stdin, b"" for nothing.

    Returns:
        git's stdout; None when git is missing, fails or runs longer than
        GIT_SECONDS. The system's and the user's git configuration stay out
        and git never asks a promisor remote, so a read reaches no network.
    """
    try:
        done = subprocess.run(["git", *args], cwd=checkout, input=given, env={**os.environ, **GIT_ENV}, capture_output=True, timeout=GIT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def checkout_of(path: object) -> Path | None:
    """Returns:
        The checkout at an absolute path that is no link and holds a .git
        entry that is no link; None for any other path, so a planet without
        such a checkout reads nothing and no read leaves through a link.
    """
    if not isinstance(path, str) or not path.startswith("/"):
        return None
    found = Path(path)
    marker = found / ".git"
    return found if found.is_dir() and not found.is_symlink() and os.path.lexists(marker) and not marker.is_symlink() else None


def oid_of(value: object) -> str | None:
    return value if isinstance(value, str) and OID.fullmatch(value) else None


def listed(checkout: Path, commit: str, below: list[str]) -> list[Row] | None:
    """Returns:
        (mode, object, size, path) of every file git tracks at commit under
        the paths below ([] for all), a submodule with size 0; None when git
        fails.
    """
    out = git(checkout, ["ls-tree", "-r", "-z", "-l", "--full-tree", commit, "--", *below], b"")
    if out is None:
        return None
    found = []
    for record in out.split(b"\0"):
        meta, tab, name = record.partition(b"\t")
        fields = meta.split()
        if tab and len(fields) == 4:
            size = int(fields[3]) if fields[3].isdigit() else 0
            found.append((fields[0].decode("ascii", "replace"), fields[2].decode("ascii", "replace"), size, name.decode("utf-8", "replace")))
    return found


def regular_of(rows: list[Row]) -> list[tuple[str, int, str]]:
    return [(oid, size, path) for mode, oid, size, path in rows if mode in REGULAR]


def storeys(files: int) -> int:
    """Returns:
        The storeys of a building over files tracked files, on a logarithmic
        scale: 1 for one file, one more per doubling, 0 for none.
    """
    return files.bit_length()


def district(name: str, counts: Counter) -> dict:
    """Args:
        name: a top-level folder, "" for the repository's root.
        counts: tracked files per direct subfolder, "" for the folder's own.

    Returns:
        {name, root, files, buildings, block}: the BUILDINGS largest
        buildings, each {name, own, files, storeys}, and block {buildings,
        files} of the rest, None when nothing is left over.
    """
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shown = [{"name": building or name, "own": not building, "files": files, "storeys": storeys(files)} for building, files in ranked[:BUILDINGS]]
    rest = ranked[BUILDINGS:]
    block = {"buildings": len(rest), "files": sum(files for _, files in rest)} if rest else None
    return {"name": name, "root": not name, "files": sum(counts.values()), "buildings": shown, "block": block}


def districts(paths: list[str]) -> list[dict]:
    """Returns:
        district() of the root's own files first, then of every top-level
        folder by name: one building per direct subfolder plus one for the
        folder's own files.
    """
    counts: dict[str, Counter] = {}
    for path in paths:
        parts = path.split("/")
        top = parts[0] if len(parts) > 1 else ""
        below = parts[1] if len(parts) > 2 else ""
        counts.setdefault(top, Counter())[below] += 1
    return [district(name, counts[name]) for name in sorted(counts)]


def readme_in(regular: list[tuple[str, int, str]]) -> dict | None:
    """Returns:
        {path, oid, size} of the root README among regular (oid, size, path)
        blobs, README.md first; None without one.
    """
    found = sorted((path.lower() != "readme.md", path, oid, size) for oid, size, path in regular if "/" not in path and README.fullmatch(path))
    return {"path": found[0][1], "oid": found[0][2], "size": found[0][3]} if found else None


def docs_in(regular: list[tuple[str, int, str]]) -> list[dict]:
    return [{"path": path, "oid": oid, "size": size} for oid, size, path in regular if path.startswith(REQUIREMENTS) and DOC.fullmatch(path.removeprefix(REQUIREMENTS))]


def stamped(out: bytes | None) -> list[tuple[int, str]] | None:
    """Returns:
        (seconds, commit) of each line of `rev-list --timestamp`; None for
        None.
    """
    if out is None:
        return None
    found = [line.split() for line in out.decode("ascii", "replace").splitlines()]
    return [(int(parts[0]), parts[1]) for parts in found if len(parts) == 2 and parts[0].isdigit()]


def counted(checkout: Path, base: str, tip: str) -> tuple[int, int] | None:
    """Returns:
        (behind, ahead): the commits base has and tip lacks, and those tip
        has and base lacks; None when git fails.
    """
    out = git(checkout, ["rev-list", "--left-right", "--count", f"{base}...{tip}"], b"")
    found = out.split() if out is not None else []
    return (int(found[0]), int(found[1])) if len(found) == 2 and all(part.isdigit() for part in found) else None


def houses(checkout: Path, base: str, tip: str) -> list[dict]:
    """Returns:
        {commit, ts} of the newest HOUSE_LIMIT commits tip has and base
        lacks, newest first; [] when git fails.
    """
    found = stamped(git(checkout, ["rev-list", "--timestamp", f"--max-count={HOUSE_LIMIT}", tip, f"^{base}"], b""))
    return [] if found is None else [{"commit": commit, "ts": ts} for ts, commit in sorted(found, key=lambda pair: -pair[0])]


def commit_times(checkout: Path, since: int) -> list[int]:
    """Returns:
        The commit time of every commit of any ref since the epoch second
        since; [] when git fails.
    """
    found = stamped(git(checkout, ["rev-list", "--all", f"--since=@{since}", "--timestamp"], b""))
    return [] if found is None else [ts for ts, _ in found]


def tags(checkout: Path) -> list[dict]:
    """Returns:
        {name, ts} of the TAGS_LIMIT newest tags, newest first, ts the
        tagger's or the commit's date; [] when git fails.
    """
    out = git(checkout, ["for-each-ref", f"--count={TAGS_LIMIT}", "--sort=-creatordate", "--format=%(creatordate:unix)%09%(refname:short)", "refs/tags"], b"")
    found = [line.partition("\t") for line in out.decode("utf-8", "replace").splitlines()] if out is not None else []
    return [{"name": name, "ts": int(ts)} for ts, tab, name in found if tab and ts.isdigit()]


def batch_of(out: bytes) -> dict[str, bytes]:
    """Returns:
        The content of every object of `cat-file --batch` output by its id;
        a missing object, which has no size, carries none.
    """
    found: dict[str, bytes] = {}
    at = 0
    while (end := out.find(b"\n", at)) >= 0:
        header = out[at:end].split()
        at = end + 1
        if len(header) == 3 and header[2].isdigit():
            size = int(header[2])
            found[header[0].decode("ascii", "replace")] = out[at:at + size]
            at += size + 1
    return found


def blobs(checkout: Path, oids: list[str]) -> dict[str, bytes]:
    """Returns:
        The content of each blob of oids git holds, read out of the object
        store, so a work tree file or a link is never opened.
    """
    asked = [oid for oid in oids if OID.fullmatch(oid)]
    out = git(checkout, ["cat-file", "--batch"], "".join(f"{oid}\n" for oid in asked).encode()) if asked else None
    return batch_of(out) if out is not None else {}


def heading_of(line: str) -> tuple[int, str]:
    """Returns:
        (level, text) of a Markdown heading line, (0, "") for any other.
    """
    found = HEADING.fullmatch(line)
    return (len(found.group(1)), found.group(2)) if found else (0, "")


def unfenced(text: str) -> list[str]:
    """Returns:
        The lines of text outside fenced code blocks, the fences dropped.
    """
    kept, fenced = [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            kept.append(line)
    return kept


def boxes(text: str) -> tuple[str, list[Box]]:
    """Args:
        text: a requirement document.

    Returns:
        (title, boxes): title the first level-one heading, "" without one;
        boxes (section, group, ticked) of every checkbox item outside a
        fenced code block, section the level-two heading above it and group
        the level-three heading below that section, "" for none.
    """
    title, found, section, group = "", [], "", ""
    for line in unfenced(text):
        level, words = heading_of(line)
        box = BOX.match(line)
        if level == 1 and not title:
            title = words
        elif level == 2:
            section, group = words, ""
        elif level == 3:
            group = words
        elif box:
            found.append((section, group, box.group(1) != " "))
    return title, found


def storeys_of(found: list[Box]) -> tuple[list[dict], list[bool]]:
    """Returns:
        (storeys, roof): one storey {title, boxes} per level-three group
        under Acceptance Criteria and per other section holding boxes, in
        document order; roof the boxes of the Tests group under Acceptance
        Criteria. A box is True when ticked.
    """
    groups: dict[tuple[str, str], list[bool]] = {}
    roof: list[bool] = []
    for section, group, ticked in found:
        criteria = section.lower() == CRITERIA
        if criteria and group.lower() == ROOF:
            roof.append(ticked)
        else:
            groups.setdefault((section, group if criteria else ""), []).append(ticked)
    return [{"title": group or section, "boxes": ticks} for (section, group), ticks in groups.items()], roof


def requirement(name: str, text: str) -> dict:
    """Args:
        name: the document's file name, NNN-slug.md.
        text: its content, untrusted.

    Returns:
        {file, number, title, open, total, storeys, roof}: number the file
        name's leading digits as an integer, title the first level-one
        heading cut to TITLE_LIMIT (the file name without one), open and
        total its boxes, storeys and roof storeys_of() its boxes.
    """
    title, found = boxes(text)
    storeys_found, roof = storeys_of(found)
    number = NUMBER.match(name)
    return {
        "file": name, "number": int(number.group(1)) if number else None, "title": (title or name)[:TITLE_LIMIT],
        "open": sum(1 for _, _, ticked in found if not ticked), "total": len(found), "storeys": storeys_found, "roof": roof,
    }


def parsed(checkout: Path, docs: list[dict]) -> list[dict]:
    """Returns:
        requirement() of every document of docs ({path, oid, size}) of at
        most DOC_LIMIT bytes, by path, its blob read out of the object store.
    """
    small = sorted((doc for doc in docs if doc["size"] <= DOC_LIMIT), key=lambda one: one["path"])
    texts = blobs(checkout, [doc["oid"] for doc in small])
    return [requirement(doc["path"].rsplit("/", 1)[-1], texts[doc["oid"]].decode("utf-8", "replace")) for doc in small if doc["oid"] in texts]


def readme_of(checkout: Path, entry: dict | None) -> dict:
    """Returns:
        {path, text, length, truncated} of the root README blob: text its
        first README_LIMIT bytes as text, untrusted, length its size in
        bytes; path None and length 0 without a README.
    """
    if entry is None:
        return {"path": None, "text": "", "length": 0, "truncated": False}
    body = blobs(checkout, [entry["oid"]]).get(entry["oid"])
    text = body[:README_LIMIT].decode("utf-8", "replace") if body is not None else ""
    return {"path": entry["path"], "text": text, "length": entry["size"], "truncated": entry["size"] > README_LIMIT}


def moon_facts(checkout: Path, base: str, head: object, known: set[tuple[str, str]]) -> dict | None:
    """Args:
        checkout: the planet's checkout.
        base: the default branch's tip.
        head: a branch row's tip.
        known: (path, oid) of the default branch's documents.

    Returns:
        {ahead, behind, houses, requirements} of the branch against base:
        houses() it is ahead by, requirements the parsed() documents its tip
        holds in another version than base or alone; None without a tip or
        when git fails.
    """
    tip = oid_of(head)
    if tip == base:
        return {"behind": 0, "ahead": 0, "houses": [], "requirements": []}
    counts = counted(checkout, base, tip) if tip is not None else None
    if counts is None:
        return None
    behind, ahead = counts
    rows = listed(checkout, tip, [REQUIREMENTS])
    changed = [doc for doc in docs_in(regular_of(rows)) if (doc["path"], doc["oid"]) not in known] if rows is not None else []
    return {"behind": behind, "ahead": ahead, "houses": houses(checkout, base, tip) if ahead else [], "requirements": parsed(checkout, changed)}


def facts_of(repo: dict, since: int) -> dict | None:
    """Args:
        repo: a planet of planets_of().
        since: the earliest commit time the hub's activity window counts.

    Returns:
        {size, commits, readme, requirements, folders, tags, moons} of its
        checkout at the default branch's tip, the FACTS the hub's
        galaxy/checkouts.py takes: read out of the object store, so an
        untracked file never counts and no link is ever followed, moons
        moon_facts() per branch; None without a checkout or a readable
        default branch tip.
    """
    checkout = checkout_of(repo["path"])
    base = oid_of(repo["heads"].get(repo["default"]))
    rows = listed(checkout, base, []) if checkout is not None and base is not None else None
    if rows is None:
        return None
    regular = regular_of(rows)
    docs = docs_in(regular)
    known = {(doc["path"], doc["oid"]) for doc in docs}
    moons = {branch: found for branch, head in repo["heads"].items() if (found := moon_facts(checkout, base, head, known)) is not None}
    return {
        "size": sum(size for _, _, size, _ in rows), "commits": commit_times(checkout, since), "readme": readme_of(checkout, readme_in(regular)),
        "requirements": parsed(checkout, docs), "folders": districts([path for _, _, _, path in rows]), "tags": tags(checkout), "moons": moons,
    }


def planets_of(tree: dict) -> dict[str, dict]:
    """Args:
        tree: the file `pkgmgr branch tree` writes.

    Returns:
        {path, default, heads} of each repository by its planet id, the
        last NAME_PARTS parts of its path, the first of an id, heads the tip
        of each branch item: the hub's kvb_orchestrator/tree.py names
        planets and branch tips the same way.
    """
    found: dict[str, dict] = {}
    for entry in tree["repos"]:
        heads = {item["branch"]: item["local_sha"] or item["head"] or next(iter(item["remotes"].values()), "") for item in entry["items"] if item["branch"]}
        found.setdefault("/".join(Path(entry["path"]).parts[-NAME_PARTS:]), {"path": entry["path"], "default": entry.get("default"), "heads": heads})
    return found


def cycle(base: str, key: object, tree_file: Path) -> list[str]:
    """Args:
        base: the hub's base URL.
        key: the paired host client key (hostkey.HostKey).
        tree_file: the pkgmgr tree file.

    Returns:
        The planets whose facts the hub took: of the ones it lists at
        WANTED_ROUTE, those the tree names, each posted with facts_of() to
        FACTS_ROUTE signed by key; a refused post goes to stderr.
    """
    wanted = f"{base}{WANTED_ROUTE}"
    asked = hub_api.call(urllib.request.Request(wanted, headers=dict(hub_api.GUARD)), hub_api.SLACK)
    repos = planets_of(json.loads(tree_file.read_text(encoding="utf-8")))
    since = int(asked["since"])
    posted = []
    for planet in (one for one in asked["planets"] if one in repos):
        payload = {"planet": planet, "facts": facts_of(repos[planet], since)}
        try:
            hub_api.call(hostkey.signed_request(base, key, "POST", FACTS_ROUTE, payload, time.time()), hub_api.SLACK)
        except (OSError, ValueError) as error:
            print(f"planets: {planet}: {type(error).__name__}: {error}"[:OUTPUT_LIMIT], file=sys.stderr)
            continue
        posted.append(planet)
    return posted


def main() -> int:
    parser = argparse.ArgumentParser(prog="planets")
    for flag, kind in (("--port", int), ("--tree", Path), ("--secret-tool", Path)):
        parser.add_argument(flag, type=kind, required=True)
    args = parser.parse_args()
    try:
        key = hostkey.looked_up(str(args.secret_tool))
        if key is None:
            print(f"planets: {NO_HOST_KEY}", file=sys.stderr)
            return 0
        cycle(hub_api.base_url(args.port), key, args.tree)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"planets: {type(error).__name__}: {error}"[:OUTPUT_LIMIT], file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
