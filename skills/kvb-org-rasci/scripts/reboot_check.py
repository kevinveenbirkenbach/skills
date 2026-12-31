#!/usr/bin/env python3
"""Tell an agent once per boot what the reboot left behind.

Args:
    reboot_check.py hook: the SessionStart hook (hooks.py session-start);
        reads the hook event on stdin and prints one hook answer whose
        additionalContext holds report() once the host booted after the
        agent's last check, else nothing; it always exits 0.
    reboot_check.py run [--agent <name>] [--session <id>] [--tree <dir>]...:
        prints report() whatever the last check (kvb-agent-resume step 4).

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council root rasci.py
        resolves; the last check per agent is
        <root>/logs/<agent>/reboot-check.json.
    CLAUDE_CODE_SESSION_ID: the session `run` reports for without --session.

Returns:
    report(): `unread<TAB><path><TAB><why>` for a queue file nobody can read,
    then one line per finding, grouped as (1) register tasks and claims
    started before the boot (`rasci.py audit --since-boot --worker`), (2)
    operator rows of the agent that failed, and any whose hub job failed
    because the runner restarted, (3) the agent's queue jobs enqueued before
    the boot, which died with their holds, (4) git trees of the agent's open
    tasks with staged, unstaged or unpushed work, a HEAD GitHub answers 404
    for marked never pushed.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType

SCRIPTS = Path(__file__).resolve().parent
RASCI = SCRIPTS / "rasci.py"
MARK = "reboot-check.json"
RESTARTED = "runner restarted"
DEAD = ("active", "waiting")
NOTHING = "audit: nothing started before the boot"
NOFOLLOW = SCRIPTS.parents[1] / "kvb-org-organize" / "scripts" / "nofollow.py"
GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
INDEXED = re.compile(r"([^\0]+)\0  ctime: .*\n  mtime: (\d+):(\d+)\n.*\n.*\n  size: (\d+)\tflags: ([0-9a-f]+)(?:\n|\Z)")
SKIPPED = 0x40000000
SIZE_BITS = 0xFFFFFFFF
GIT_TIMEOUT = 30
GH_TIMEOUT = 10
TREES_CHECKED = 12
GITHUB = re.compile(r"github\.com[:/]([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
UNSAFE = re.compile(r"[^A-Za-z0-9 ._-]")
HEAD = "Reboot check: the host booted after this agent's last check; resume or close each item."


def script(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def agent_of(rasci: ModuleType, session: str) -> str:
    """Returns:
        The name of the first council claim the session holds, else the
        name ~/.claude/sessions gives it, else the session id.
    """
    council = rasci.council_module()
    if council is None:
        return session
    names = [claim["name"] for _, claim in council.claims() if claim.get("session") == session and claim.get("name")]
    return names[0] if names else council.live_sessions().get(session) or session


def mark_of(root: Path, agent: str) -> Path:
    return root / "logs" / (UNSAFE.sub("_", agent).strip(". ") or "unknown") / MARK


def audited(agent: str) -> list[str]:
    done = subprocess.run([sys.executable, str(RASCI), "audit", "--since-boot", "--worker", agent], capture_output=True, text=True, timeout=GIT_TIMEOUT, check=False)
    if done.returncode != 0:
        return [f"audit failed: {done.stderr.strip()}"]
    return [line for line in done.stdout.splitlines() if line and line != NOTHING]


def owns(row: dict, agent: str, session: str) -> bool:
    sessions = row.get("sessions") if isinstance(row.get("sessions"), dict) else {}
    return agent in sessions or session in sessions.values()


def failed_rows(tasks: dict[str, dict], agent: str, session: str) -> list[str]:
    """Returns:
        `failed<TAB><task><TAB><why>` for every stopped operator row with a
        failure that the agent or session added, or whose failure names the
        runner's restart.
    """
    found = []
    for task, row in sorted(tasks.items()):
        failed = row.get("failed")
        if not task.startswith("operator/") or row.get("status") != "stopped" or not isinstance(failed, dict):
            continue
        why = str(failed.get("why") or "")
        if RESTARTED in why or owns(row, agent, session):
            found.append(f"failed\t{task}\t{why}")
    return found


def dead_jobs(store: dict, agent: str, session: str, boot: float) -> list[str]:
    """Returns:
        `queue<TAB><id><TAB><status><TAB><command>` for every active or
        waiting entry of the agent or session enqueued before the boot.
    """
    entries = store.get("entries") if isinstance(store, dict) else None
    if not isinstance(entries, list):
        return []
    return [
        f"queue\t{entry.get('id')}\t{entry.get('status')}\t{entry.get('cmd') or ''}"
        for entry in entries if isinstance(entry, dict)
        and entry.get("status") in DEAD and (entry.get("name") == agent or entry.get("session") == session)
        and isinstance(entry.get("enqueued"), (int, float)) and entry["enqueued"] < boot
    ]


def git(tree: Path, *args: str) -> str | None:
    """Returns:
        The output of one git command that starts no program the tree's
        settings name and fetches nothing, None when it failed.
    """
    try:
        done = subprocess.run([*GIT, *args], cwd=tree, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True, text=True,
                              errors="surrogateescape", timeout=GIT_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def pushed(tree: Path, head: str) -> str:
    """Returns:
        "never pushed" when GitHub answers 404 for HEAD on the tree's origin,
        "on GitHub" when it knows it, else "push state unknown".
    """
    found = GITHUB.search(git(tree, "remote", "get-url", "origin") or "")
    if found is None:
        return "push state unknown"
    try:
        done = subprocess.run(["gh", "api", f"repos/{found[1]}/{found[2]}/compare/{head}...{head}", "--silent"],
                              capture_output=True, text=True, timeout=GH_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "push state unknown"
    if done.returncode == 0:
        return "on GitHub"
    return "never pushed" if "404" in done.stderr else "push state unknown"


def differs(path: Path, seconds: int, nanoseconds: int, size: int) -> bool:
    try:
        now = path.lstat()
    except OSError:
        return True
    if stat.S_ISDIR(now.st_mode):
        return False
    return divmod(now.st_mtime_ns, 10**9) != (seconds, nanoseconds) or now.st_size & SIZE_BITS != size


def unstaged(tree: Path) -> int:
    """Returns:
        How many files of the tree changed since the index last saw them, by
        time and size alone: a comparison of their content by git would run
        the filter programs the tree's settings name.
    """
    top = Path(git(tree, "rev-parse", "--show-toplevel") or tree)
    listed = INDEXED.findall(git(tree, "ls-files", "-z", "--debug", "--full-name", ":/") or "")
    return len({name for name, seconds, nanoseconds, size, flags in listed if not int(flags, 16) & SKIPPED and differs(top / name, int(seconds), int(nanoseconds), int(size))})


def tree_line(tree: Path) -> str | None:
    """Returns:
        `tree<TAB><path><TAB><branch><TAB>staged=N<TAB>unstaged=N<TAB>ahead=N<TAB><push state>`
        for a git tree with staged, unstaged or unpushed work, else None.
    """
    head = git(tree, "rev-parse", "HEAD")
    if head is None:
        return None
    staged = len((git(tree, "diff-index", "--cached", "--name-only", "--ignore-submodules=dirty", "HEAD", "--") or "").splitlines())
    changed = unstaged(tree)
    ahead = git(tree, "rev-list", "--count", "@{upstream}..HEAD")
    unpushed = ahead is None or ahead != "0"
    if not (staged or changed or unpushed):
        return None
    branch = git(tree, "rev-parse", "--abbrev-ref", "HEAD") or "?"
    state = pushed(tree, head) if unpushed else "pushed"
    if not (staged or changed) and state == "on GitHub":
        return None
    return f"tree\t{tree}\t{branch}\tstaged={staged}\tunstaged={changed}\tahead={ahead or 'no upstream'}\t{state}"


def trees_of(tasks: dict[str, dict], agent: str, extra: list[str]) -> list[Path]:
    dirs = [row.get("workdir") for row in tasks.values() if agent in str(row.get("worker") or "") and row.get("status") not in ("done", "stopped")]
    return [Path(d) for d in dict.fromkeys([*extra, *dirs]) if isinstance(d, str) and d and Path(d).is_dir()][:TREES_CHECKED]


def nofollow() -> ModuleType:
    return script("kvb_reboot_nofollow", NOFOLLOW)


def read_store(root: Path, path: Path) -> tuple[dict, list[str]]:
    """Returns:
        The store, {} without one, and `unread<TAB><path><TAB><why>` for one
        that is there and cannot be read.
    """
    try:
        return json.loads(nofollow().read_text(root, path)), []
    except FileNotFoundError:
        return {}, []
    except (OSError, ValueError) as error:
        return {}, [f"unread\t{path}\t{error}"]


def report(rasci: ModuleType, agent: str, session: str, boot: float, extra: list[str]) -> str:
    tasks = rasci.load()
    queue, unread = read_store(rasci.ROOT, rasci.QUEUE)
    lines = [
        *unread,
        *audited(agent),
        *failed_rows(tasks, agent, session),
        *dead_jobs(queue, agent, session, boot),
        *filter(None, (tree_line(tree) for tree in trees_of(tasks, agent, extra))),
    ]
    return "\n".join([HEAD, *lines]) if lines else ""


def boot_now(rasci: ModuleType) -> float | None:
    with contextlib.suppress(OSError):
        return rasci.boot_time(rasci.STAT.read_text(encoding="utf-8"))
    return None


def hook(rasci: ModuleType, raw: str) -> str | None:
    """Args:
        raw: the SessionStart hook event.

    Returns:
        The hook answer to print, None when the agent was already checked
        after this boot, the event names no session or the boot is unknown.
    """
    event = json.loads(raw) if raw.strip() else {}
    session = str(event.get("session_id") or "") if isinstance(event, dict) else ""
    boot = boot_now(rasci)
    if not session or boot is None:
        return None
    agent = agent_of(rasci, session)
    mark = mark_of(rasci.ROOT, agent)
    if read_store(rasci.ROOT, mark)[0].get("boot") == boot:
        return None
    text = report(rasci, agent, session, boot, [])
    try:
        nofollow().replace(rasci.ROOT, mark, json.dumps({"boot": boot}), 0o600)
    except OSError as error:
        print(f"reboot check: {mark} is not kept: {error}", file=sys.stderr)
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}) if text else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    run = sub.add_parser("run")
    run.add_argument("--agent")
    run.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    run.add_argument("--tree", action="append", default=[])
    args = parser.parse_args()
    rasci = script("kvb_reboot_rasci", RASCI)
    if args.cmd == "hook":
        try:
            answer = hook(rasci, sys.stdin.read())
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- a broken check must never keep a session from starting
            print(f"reboot check: {error}", file=sys.stderr)
            return 0
        if answer:
            print(answer)
        return 0
    boot = boot_now(rasci)
    if boot is None:
        print("reboot check: /proc/stat names no boot time", file=sys.stderr)
        return 2
    agent = args.agent or (agent_of(rasci, args.session) if args.session else "")
    if not agent:
        print("reboot check: pass --agent or --session", file=sys.stderr)
        return 2
    print(report(rasci, agent, args.session, boot, args.tree) or f"reboot check: nothing left behind for {agent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
