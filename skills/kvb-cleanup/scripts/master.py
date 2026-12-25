#!/usr/bin/env python3
"""
Args:
    plan: every item with id (stable for the same area and name), area,
        name, size_bytes (null when unmeasured), risk (low, medium, high:
        the sheet's blue, orange, red), owner, breaks, signed (whether the
        apply needs the operator's signature), fingerprint, command, cwd,
        operator (a sudo step that becomes a terminal operator row), script
        (an operator script row such as swap relief) and earliest (epoch seconds of the earliest delete, or null); plus
        warnings, generated_at, partial and pending. --out writes the JSON atomically,
        first the plan so far before each slow source (partial true, pending
        the sources still running), then the whole plan. --repo plans
        only that repository's pkgmgr items instead of every managed one.
    apply: plans again and runs each id whose fresh fingerprint equals its
        --expect (when given) through its command; an item with signed true
        runs only when its id is among --signed. Prints one JSON result per
        id: done, refused or failed with a reason.

Exit codes:
    0 done, 1 an item failed or was refused, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ramswap

RAMSWAP = Path(ramswap.__file__)
QUEUE_CLEANUP = SKILLS / "kvb-org-queue-cleanup" / "scripts" / "cleanup.py"
LEGACY = SKILLS / "kvb-skill-cleanup" / "scripts" / "legacy.py"
OPERATOR = SKILLS / "kvb-org-operator" / "scripts" / "operator.py"
HOME = Path.home()
SKILL_ROOTS = (HOME / ".claude" / "skills", HOME / ".agents" / "skills", HOME / ".codex" / "skills")
TIMEOUT = 900
UNIT_TIMEOUT = 900
HEADROOM = 120
LEGACY_SECONDS = 60
TIMED_OUT = 124
QUEUE_WINDOW = 900
SCRATCH = "/tmp/"  # nocheck: security.temp-path -- a cache under the system /tmp is scratch and needs no signature; gettempdir() would follow TMPDIR and sign those caches
LOW, MEDIUM, HIGH = "low", "medium", "high"
GIT_KINDS = ("worktree", "branch")
PICKABLE = ("objects", "clone", "remote-ref", "ignored", "compose-container", "compose-network", "compose-image", "nix-generation", "nix-garbage", "nix-optimise")
SIZE = re.compile(r"([\d.]+)\s*([KMGT]?)B?\b")
UNITS = {"": 1, "K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}
SUDO_ROWS = (
    ("journal", "sudo journalctl --vacuum-time=14d", MEDIUM, "journal entries older than 14 days"),
    ("paccache", "sudo paccache -rk2", MEDIUM, "package versions beyond the newest two; a downgrade needs a download"),
    ("coredumps", "sudo find /var/lib/systemd/coredump -type f -delete", LOW, "the stored core dumps; a crash analysis needs a new one"),
    ("flatpak", "flatpak uninstall --unused -y", MEDIUM, "runtimes no installed app uses"),
)
MEMINFO = Path("/proc/meminfo")
SWAP_SCRIPT = "swap_relief"
SWAP_HEADROOM_MB = 4096
CALL_GLOB = "kvb-call-*.json"
CALL_AGE_MINUTES = 1440
CALL_OLDER = f"+{CALL_AGE_MINUTES}"
SWAP_KEYS = ("SwapTotal", "SwapFree", "MemAvailable")


def ran(argv: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    return ran_until(argv, cwd, TIMEOUT)


def ran_until(words: list[str], cwd: str | None, timeout: float) -> tuple[int, str, str]:
    """Returns:
        (exit code, stdout, stderr); TIMED_OUT once timeout seconds pass,
        127 when words cannot start.
    """
    try:
        done = subprocess.run(words, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        return TIMED_OUT, "", str(error)
    except OSError as error:
        return 127, "", str(error)
    return done.returncode, done.stdout, done.stderr


def du(path: Path) -> int | None:
    if not path.exists():
        return None
    code, out, _ = ran(["du", "-sb", str(path)])
    return int(out.split()[0]) if code == 0 and out.split() else None


def item(area: str, name: str, risk: str, owner: str, breaks: str, command: list[str] | str, **facts: object) -> dict:
    """Args:
        area: the owning area, part of the id.
        name: the item within its area, part of the id.
        risk: LOW, MEDIUM or HIGH.
        owner: the skill whose tool deletes it.
        breaks: what is lost when the pick was wrong.
        command: the argv that deletes it, or the shell line of an operator row.
        facts: size_bytes, cwd, signed, operator, earliest, script (command
            is an operator script's name and KEY=VALUE params), state; state
            enters the fingerprint, size does not.
    """
    key = f"{area}\x00{name}"
    state = facts.get("state", "")
    entry = {"id": hashlib.sha256(key.encode()).hexdigest()[:16], "area": area, "name": name, "risk": risk, "owner": owner, "breaks": breaks, "command": command,
             "size_bytes": facts.get("size_bytes"), "cwd": facts.get("cwd", str(HOME)), "signed": facts.get("signed", True), "operator": facts.get("operator", False), "earliest": facts.get("earliest"),
             "script": facts.get("script", False)}
    entry["fingerprint"] = hashlib.sha256(json.dumps([key, risk, command, state], sort_keys=True).encode()).hexdigest()
    return entry


def pkgmgr_plan(pkgmgr: str, scope: list[str], repo: str | None, timeout: float) -> tuple[dict | None, str]:
    """Args:
        pkgmgr: the pkgmgr executable.
        scope: ["--all"], or [] for repo alone.
        repo: the one repository planned, None for every managed one.
        timeout: the seconds pkgmgr may plan.

    Returns:
        (pkgmgr's gc plan, ""), or (None, the warning why there is none:
        pkgmgr too slow for timeout, or failed).
    """
    code, out, err = ran_until([pkgmgr, "gc", *scope, "--risk", HIGH, "--json"], repo or str(HOME), timeout)
    if code == TIMED_OUT:
        return None, f"pkgmgr gc --risk high is too slow: no plan within {int(timeout)} s, so the plan holds no pkgmgr items"
    try:
        return json.loads(out), ""
    except ValueError:
        return None, f"pkgmgr gc --risk high failed ({code}): {err.strip()[-300:]}"


def pkgmgr_items(pkgmgr: str, repo: str | None, timeout: float) -> tuple[list[dict], list[str]]:
    """Args:
        pkgmgr: the pkgmgr executable.
        repo: plan only this repository; None plans every managed one.
        timeout: the seconds pkgmgr may plan; past them the plan goes on
            without its items and warns that pkgmgr is too slow.
    """
    scope = [] if repo else ["--all"]
    plan, failed = pkgmgr_plan(pkgmgr, scope, repo, timeout)
    if plan is None:
        return [], [failed]
    items, git_low, rest, rest_size = [], [], [], 0
    for entry in plan.get("items", []):
        kind, name, risk, where = entry["kind"], entry["name"], entry["risk"], entry.get("repo") or repo or str(HOME)
        size, why = entry.get("size_bytes"), entry.get("reason", "")
        if kind in GIT_KINDS:
            if risk == LOW:
                items.append(item("pkgmgr", f"{kind}:{name}", MEDIUM, "kvb-pkgmgr-gc", f"the {kind} {name}: {why}", [pkgmgr, "gc", "--apply", "--json", "--branch", name], cwd=where, size_bytes=size, state=entry.get("head", "")))
                git_low.append(name)
        elif risk == LOW:
            rest.append(f"{kind}:{name}")
            rest_size += size or 0
        elif kind in PICKABLE and risk == MEDIUM:
            items.append(item("pkgmgr", f"{kind}:{name}", MEDIUM, "kvb-pkgmgr-gc", why, [pkgmgr, "gc", *scope, "--risk", HIGH, "--json", "--pick", f"{kind}:{name}"], cwd=where, size_bytes=size))
        elif kind == "compose-volume":
            items.append(item("pkgmgr", f"{kind}:{name}", HIGH, "kvb-pkgmgr-gc", f"the volume's data: {why}", "", size_bytes=size))
    if rest:
        excluded = [argument for name in sorted(git_low) for argument in ("--exclude", name)]
        items.append(item("pkgmgr", "low items", LOW, "kvb-pkgmgr-gc", f"{len(rest)} low items pkgmgr re-checks: {', '.join(sorted(rest))[:400]}",
                          [pkgmgr, "gc", *scope, "--apply", "--risk", LOW, "--json", *excluded], cwd=repo or str(HOME), size_bytes=rest_size, state=sorted(rest)))
    return items, [str(warning) for warning in plan.get("warnings", [])]


def cache_items() -> list[dict]:
    found = []
    for tool, locate, command in (("uv", ["uv", "cache", "dir"], ["uv", "cache", "prune"]), ("pre-commit", None, ["pre-commit", "gc"]),
                                  ("pip", ["pip", "cache", "dir"], ["pip", "cache", "purge"]), ("npm", None, ["npm", "cache", "clean", "--force"])):
        if not shutil.which(tool):
            continue
        if locate:
            code, out, _ = ran(locate)
            path = Path(out.strip()) if code == 0 and out.strip() else None
        else:
            path = HOME / (".cache/pre-commit" if tool == "pre-commit" else ".npm/_cacache")
        if path is not None and path.exists():
            found.append(item("cache", tool, LOW, "kvb-cleanup", f"the {tool} cache; the next run downloads again", command, size_bytes=du(path), signed=not str(path).startswith(SCRATCH)))
    return found


def queue_earliest(now: float) -> float | None:
    """Returns:
        When dead queue jobs leave at the earliest: the delete time of the
        round kvb-org-queue-cleanup runs now (`cleanup.py status --json`),
        else the end of both windows of a round requested as soon as it
        accepts a request; None when status fails or names neither, since a
        round may run whose delete time is unknown.
    """
    code, out, _ = ran([sys.executable, str(QUEUE_CLEANUP), "status", "--json"])
    try:
        found = json.loads(out) if code == 0 else {}
    except ValueError:
        found = {}
    found = found if isinstance(found, dict) else {}
    if isinstance(found.get("delete"), (int, float)):
        return float(found["delete"])
    start = found.get("request")
    return max(now, start) + 2 * QUEUE_WINDOW if isinstance(start, (int, float)) else None


def queue_items(now: float) -> list[dict]:
    if not QUEUE_CLEANUP.is_file():
        return []
    return [item("queue", "dead jobs", LOW, "kvb-org-queue-cleanup", "queue jobs no living process holds, after two announced windows", [sys.executable, str(QUEUE_CLEANUP), "request"], earliest=queue_earliest(now))]


def legacy_items(skills_repo: str | None) -> tuple[list[dict], list[str]]:
    roots = [root for root in SKILL_ROOTS if root.is_dir()]
    if not skills_repo or not roots or not LEGACY.is_file():
        return [], []
    code, out, err = ran_until([sys.executable, str(LEGACY), "--skills-repo", skills_repo, *[part for root in roots for part in ("--root", str(root))], "--json"], None, LEGACY_SECONDS)
    try:
        rows = json.loads(out)
    except ValueError:
        return [], [f"legacy.py failed ({code}): {err.strip()[-300:]}"]
    return [item("skills", row["path"], MEDIUM, "kvb-skill-cleanup", f"{row['verdict']} skill directory" + (f", successor {row['successor']}" if row.get("successor") else ""),
                 ["rm", "-r", row["path"]], size_bytes=du(Path(row["path"]))) for row in rows if row["verdict"] in ("legacy", "removed")], []


def journal_size() -> int | None:
    code, out, _ = ran(["journalctl", "--disk-usage"])
    found = SIZE.search(out.split("take up", 1)[-1]) if code == 0 else None
    return int(float(found[1]) * UNITS[found[2]]) if found else None


def sudo_items() -> list[dict]:
    probes = {"journal": (shutil.which("journalctl"), journal_size), "paccache": (shutil.which("paccache"), lambda: du(Path("/var/cache/pacman/pkg"))),
              "coredumps": (Path("/var/lib/systemd/coredump").is_dir(), lambda: du(Path("/var/lib/systemd/coredump"))), "flatpak": (shutil.which("flatpak"), lambda: None)}
    found = []
    for name, line, risk, breaks in SUDO_ROWS:
        present, size = probes[name]
        if present:
            found.append(item("sudo", name, risk, "kvb-cleanup", breaks, line, size_bytes=size(), operator=True))
    return found


def meminfo(path: Path) -> dict[str, int]:
    """Args:
        path: the meminfo file, MEMINFO on the machine.

    Returns:
        Each /proc/meminfo field in bytes; empty when the file is unreadable.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    return {key: int(value.split()[0]) << 10 for key, _, value in (line.partition(":") for line in lines) if value.split() and value.split()[0].isdigit()}


def scratch_items(here: ramswap.Host) -> tuple[list[dict], list[str]]:
    """Returns:
        One item for the old scratch on the RAM disk; a warning when nobody
        can say what a task or a process still uses.
    """
    try:
        old = [entry for entry in ramswap.old(here, time.time()) if not entry.kept]
    except (OSError, ValueError) as error:
        return [], [f"old scratch on the RAM disk not planned: {type(error).__name__}: {error}"]
    if not old:
        return [], []
    largest = ", ".join(entry.path.name for entry in old[:ramswap.SHOWN])
    return [item("memory", "RAM disk", MEDIUM, "kvb-cleanup", f"{len(old)} scratch entries nobody read or wrote for {ramswap.DAYS} days, the largest {largest}; frees RAM and swap at once",
                 [sys.executable, str(RAMSWAP), "expire"], size_bytes=sum(entry.size for entry in old), state=sorted(str(entry.path) for entry in old))], []


def swap_items(info: dict[str, int], holders: list[str]) -> tuple[list[dict], list[str]]:
    """Args:
        info: meminfo() fields.
        holders: ramswap.holders(), who holds the swap.

    Returns:
        The swap relief item when RAM can take back all used swap plus
        SWAP_HEADROOM_MB, else a warning that says how much is missing, who
        holds the swap and what helps first; nothing without used swap; a
        warning when info lacks one of SWAP_KEYS.
    """
    missing = [key for key in SWAP_KEYS if key not in info]
    if missing:
        return [], [f"{MEMINFO} lacks {', '.join(missing)}: swap relief not planned"]
    used = info["SwapTotal"] - info["SwapFree"]
    if used <= 0:
        return [], []
    available, headroom = info["MemAvailable"], SWAP_HEADROOM_MB << 20
    if available < used + headroom:
        return [], [(f"swap holds {used >> 20} MB but RAM has {available >> 20} MB available, {(used + headroom - available) >> 20} MB too little to pull it back with {SWAP_HEADROOM_MB} MB to spare: "
                    f"no swap relief offered. First delete the old scratch on the RAM disk, then close idle windows, then plan again. Most swap: {', '.join(holders) if holders else 'unknown'}")]
    return [item("memory", "swap", MEDIUM, "kvb-cleanup", f"{used >> 20} MB of swap pulled back into RAM and swappiness 10; the machine stalls briefly while swapoff runs",
                 [SWAP_SCRIPT, f"headroom_mb={SWAP_HEADROOM_MB}"], size_bytes=used, operator=True, script=True)], []


def call_items() -> list[dict]:
    """Returns:
        One item per temp folder holding prepared hub calls older than
        CALL_AGE_MINUTES; the hub reads a call within seconds of its writing.
    """
    found, cutoff = [], time.time() - CALL_AGE_MINUTES * 60
    for folder in dict.fromkeys((Path(tempfile.gettempdir()), Path(SCRATCH) / f"claude-{os.getuid()}")):
        stale = [path.stat().st_size for path in folder.glob(CALL_GLOB) if path.is_file() and path.stat().st_mtime < cutoff]
        if stale:
            found.append(item("scratch", f"prepared calls {folder}", LOW, "kvb-cleanup", f"{len(stale)} prepared hub calls older than one day; an agent re-prepares a call it still needs",
                              ["find", str(folder), "-maxdepth", "1", "-type", "f", "-name", CALL_GLOB, "-mmin", CALL_OLDER, "-delete"],
                              size_bytes=sum(stale), signed=not str(folder).startswith(SCRATCH)))
    return found


def plan(pkgmgr: str | None, skills_repo: str | None, repo: str | None = None, progress: Callable[[dict], None] | None = None) -> dict:
    """Args:
        progress: called with the plan so far before each slow source runs,
            partial true and pending naming the sources still to come, so the
            sheet shows the fast items while pkgmgr plans (requirement 224).

    Returns:
        The whole plan, partial false and pending empty, within
        UNIT_TIMEOUT - HEADROOM + LEGACY_SECONDS seconds: pkgmgr gets what
        is left of UNIT_TIMEOUT - HEADROOM when it starts.
    """
    now, started = time.time(), time.monotonic()
    here = ramswap.host()
    swap, warnings = swap_items(meminfo(MEMINFO), ramswap.holders(here.groups))
    items = [*queue_items(now), *cache_items(), *call_items(), *sudo_items(), *swap]

    def left() -> float:
        return max(1.0, started + UNIT_TIMEOUT - HEADROOM - time.monotonic())

    slow = (("RAM disk", lambda: scratch_items(here)), ("pkgmgr", lambda: pkgmgr_items(pkgmgr, repo, left()) if pkgmgr else ([], ["no pkgmgr: repository items skipped"])), ("skills", lambda: legacy_items(skills_repo)))

    def shaped(pending: list[str]) -> dict:
        return {"generated_at": now, "items": list(items), "warnings": list(warnings), "partial": bool(pending), "pending": pending}

    for index, (_, source) in enumerate(slow):
        if progress:
            progress(shaped([name for name, _ in slow[index:]]))
        found, said = source()
        items += found
        warnings += said
    return shaped([])


def executed(entry: dict) -> tuple[int, str]:
    """Returns:
        The exit code and the last output line of the item's command; a
        sudo item adds a terminal operator row (--cli) instead of running
        it, an operator script item a hub row of that script.
    """
    if entry.get("script"):
        name, *params = entry["command"]
        argv = [sys.executable, str(OPERATOR), "add", f"master-{entry['name']}", "--script", name, *[part for param in params for part in ("--param", param)],
                "--reason", f"master cleanup, {entry['breaks']}", "--session", "Master cleanup"]
        code, _, err = ran(argv)
        return code, "operator row added" if code == 0 else err.strip()[-300:]
    if entry["operator"]:
        argv = [sys.executable, str(OPERATOR), "add", f"master-{entry['name']}", "--dir", "/", "--command", entry["command"],
                "--reason", f"master cleanup, {entry['breaks']}", "--check", "manual", "--session", "Master cleanup", "--cli"]
        code, _, err = ran(argv)
        return code, "operator row added" if code == 0 else err.strip()[-300:]
    code, _, err = ran(entry["command"], entry["cwd"])
    return code, "" if code == 0 else err.strip()[-300:]


def apply(ids: list[str], expect: dict[str, str], signed: set[str], pkgmgr: str | None, skills_repo: str | None, repo: str | None = None) -> list[dict]:
    fresh = {entry["id"]: entry for entry in plan(pkgmgr, skills_repo, repo)["items"]}
    results = []
    for wanted in dict.fromkeys(ids):
        entry = fresh.get(wanted)
        if entry is None:
            results.append({"id": wanted, "status": "refused", "reason": "gone from the fresh plan"})
        elif wanted in expect and expect[wanted] != entry["fingerprint"]:
            results.append({"id": wanted, "name": entry["name"], "status": "refused", "reason": "changed since the plan"})
        elif entry["signed"] and wanted not in signed:
            results.append({"id": wanted, "name": entry["name"], "status": "refused", "reason": "needs the operator's signature"})
        elif not entry["command"]:
            results.append({"id": wanted, "name": entry["name"], "status": "refused", "reason": f"{entry['owner']} applies no {entry['risk']} item; remove it by hand"})
        else:
            code, said = executed(entry)
            results.append({"id": wanted, "name": entry["name"], "status": "done" if code == 0 else "failed", "reason": said})
    return results


def write_out(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=f".{path.name}-", delete=False, encoding="utf-8") as handle:
        handle.write(text)
    os.replace(handle.name, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="master.py", description="master.py plan [--json] [--out FILE] [--pkgmgr PATH] [--skills-repo DIR] [--repo DIR]")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pkgmgr", default=shutil.which("pkgmgr"))
    common.add_argument("--skills-repo")
    common.add_argument("--repo")
    commands = parser.add_subparsers(dest="command", required=True)
    planning = commands.add_parser("plan", parents=[common])
    planning.add_argument("--json", action="store_true")
    planning.add_argument("--out", type=Path)
    applying = commands.add_parser("apply", parents=[common])
    applying.add_argument("--id", action="append", required=True)
    applying.add_argument("--expect", action="append", default=[])
    applying.add_argument("--signed", action="append", default=[])
    args = parser.parse_args(argv)
    if args.command == "plan":
        out = args.out
        found = plan(args.pkgmgr, args.skills_repo, args.repo, (lambda partial: write_out(out, json.dumps(partial, indent=1, sort_keys=True))) if out else None)
        text = json.dumps(found, indent=1, sort_keys=True)
        if args.out:
            write_out(args.out, text)
        if args.json or not args.out:
            print(text if args.json else "\n".join(f"{entry['risk']:6} {entry['area']:7} {entry['name']} ({entry['owner']})" for entry in found["items"]))
        return 0
    try:
        expect = dict(pair.split("=", 1) for pair in args.expect)
    except ValueError:
        parser.error("--expect takes ID=FINGERPRINT")
    results = apply(args.id, expect, set(args.signed), args.pkgmgr, args.skills_repo, args.repo)
    print(json.dumps(results, indent=1))
    return 0 if all(result["status"] == "done" for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
