from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

from kvbq_common import (
    ADMIT,
    ADMIT_SECONDS,
    ADMITS,
    ALIASES,
    BASH_RULE,
    DESCRIPTION,
    GATE,
    RULE_PART,
    SCRIPT,
    THROUGH_QUEUE,
    TITLE_WAIT,
    TITLES,
    TITLES_LOCK,
    cap_problem,
    learned,
    nofollow,
    sibling,
    titles,
    watch,
)
from kvbq_decision import admitted_ram, load_reason, ram_share, ramping_ram
from kvbq_signatures import aliases, workdir
from kvbq_store import living, store


def settings_files(project: Path) -> list[Path]:
    return sibling("councilroot").settings_files(project)


def bash_rule(rule: str) -> re.Pattern | None:
    match = BASH_RULE.fullmatch(rule)
    if match is None:
        return None
    body = match.group(1) or "*"
    if body.endswith(":*"):
        body = body[:-2] + " *"
    return re.compile(
        "".join(
            r"(?:\s.*)?" if part == " *" else ".*" if part == "*" else re.escape(part)
            for part in RULE_PART.split(body)
        ),
        re.DOTALL,
    )


def permissions_of(project: Path) -> list[dict]:
    settings = []
    for path in settings_files(project):
        with contextlib.suppress(FileNotFoundError):
            text = path.read_text(encoding="utf-8")
            settings.append((json.loads(text).get("permissions") or {}) if text.strip() else {})
    return settings


def permission(commands: list[str], project: Path) -> str | None:
    settings = permissions_of(project)
    for decision in ("deny", "ask"):
        rules = [bash_rule(rule) for permissions in settings for rule in permissions.get(decision) or []]
        if any(rule and rule.fullmatch(command) for rule in rules for command in commands):
            return decision
    return None


def held_words(command: str) -> list[list[str]]:
    """Returns:
        The words after `hold` of each `queue.py hold` in command, split by
        watch.segments().
    """
    return [
        part[at + 2 :]
        for part in watch.segments(command)
        for at, token in enumerate(part)
        if token.endswith("queue.py") and part[at + 1 : at + 2] == ["hold"]
    ]


def held_commands(command: str) -> list[list[str]]:
    return [cli().parse_args(["hold", *words]).command for words in held_words(command)]


def expanded(word: str) -> str:
    return os.path.expandvars(os.path.expanduser(word))


def held_places(command: str, cwd: str | None) -> list[dict]:
    """Args:
        command: the Bash call's command.
        cwd: the hook payload's cwd (watch.payload_cwd()), None when unknown.

    Returns:
        One {"argv", "cwd"} per `queue.py hold` of command: argv its words
        after `hold`, cwd the real path it starts in (watch.segment_bases()
        moved by every cd before it, then watch.started_in()) or None when
        unknown. Every word has `~` and $VAR or ${VAR} expanded first, as
        the agent's shell does; quoting is gone by then, so a quoted `$X`
        expands here too and leaves its hold untitled.
    """
    parts = [[expanded(word) for word in part] for part in watch.segments(command)]
    found = []
    for part, base in zip(parts, watch.segment_bases(parts, cwd), strict=True):
        for at, token in enumerate(part):
            if token.endswith("queue.py") and part[at + 1 : at + 2] == ["hold"]:
                start = watch.started_in(part[:at], base)
                found.append({"argv": part[at + 2 :], "cwd": None if start is None else os.path.realpath(start)})
    return found


def stored_titles() -> list[dict]:
    try:
        return titles.entries_of(nofollow.read_tail(watch.ROOT, TITLES, 2 * titles.BYTE_CAP))
    except OSError:
        return []


def keep_title(payload: object) -> None:
    """Args:
        payload: the PreToolUse hook event; a Bash call whose command holds
            `queue.py hold` keeps its description for those holds under
            TITLES (titles.recorded()), mode 0600, replaced atomically under
            TITLES_LOCK. Any failure, a lock held past TITLE_WAIT included,
            keeps nothing and leaves the hook's answer as it is.
    """
    try:
        tool = payload.get("tool_input") or {}
        command = tool.get("command")
        if not isinstance(command, str) or not THROUGH_QUEUE.search(command):
            return
        now = time.time()
        new = titles.entry(payload.get("session_id"), command, tool.get("description"), held_places(command, watch.payload_cwd(payload)), now)
        if new is None:
            return
        with nofollow.locked(watch.ROOT, TITLES_LOCK, 0o600, TITLE_WAIT):
            nofollow.replace(watch.ROOT, TITLES, titles.dumped(titles.recorded(stored_titles(), new, now)), 0o600)
    except Exception:  # noqa: BLE001
        return


def title_of(argv: list[str]) -> str | None:
    """Args:
        argv: the hold's own words after `hold`.

    Returns:
        titles.claimed() of the stored entries for the hold's
        CLAUDE_CODE_SESSION_ID (the hook's own session id; council.caller()
        names it claude-code) and real working directory, the claimed hold
        removed under TITLES_LOCK; None without the session id, a match or
        on any failure.
    """
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session or not any(row["session"] == session for row in stored_titles()):
        return None
    try:
        with nofollow.locked(watch.ROOT, TITLES_LOCK, 0o600, TITLE_WAIT):
            stored = stored_titles()
            title, kept = titles.claimed(stored, session, argv, os.path.realpath(os.getcwd()), time.time())
            if kept is not stored:
                nofollow.replace(watch.ROOT, TITLES, titles.dumped(kept), 0o600)
            return title
    except OSError:
        return None


def enforced(cfg: dict) -> dict:
    return {**cfg, "heavy_commands": [*cfg["heavy_commands"], GATE.pattern]}


def admit(cfg: dict, kind: str, argv: list[str], *sample: float | bool) -> str | None:
    """Args:
        cfg: the config.
        kind: the kind of the light job that asks to start outside the queue.
        argv: its command, run in the current directory.
        sample: CPU busy now and RAM used now, in percent, then whether the
            memory stage is ok; the live active jobs' ramp (ramping_ram())
            counts only when it is not.

    Returns:
        cap_problem() of cfg first; else load_reason() over the job's RAM
        share plus the live admit records (admitted_ram()) and the ramp;
        under the store lock, a grant records the share for ADMIT_SECONDS
        and expired records leave.
    """
    if (problem := cap_problem(cfg)) is not None:
        return problem
    cpu, mem, calm = sample
    now = time.time()
    signatures, kinds = learned(cfg, now)
    mine = {"id": ADMIT, "status": "waiting", "kind": kind, ALIASES: list(aliases(workdir(), argv, os.getcwd()))}
    share = ram_share(mine, signatures, kinds)
    with store() as data:
        active = [e for e in data["entries"] if e["status"] == "active" and living(e)]
        ramp = 0.0 if calm else ramping_ram(active, now, signatures, kinds, mem)
        reason = load_reason(cfg["load_limits"], cpu, mem, share + admitted_ram(data, now) + ramp)
        granted = [{"ram": share, "expires": now + ADMIT_SECONDS}] if reason is None else []
        data[ADMITS] = [record for record in data.get(ADMITS, []) if record["expires"] > now] + granted
    return reason


def tails(argv: list[str]) -> list[str]:
    return [shlex.join(argv[at:]) for at, word in enumerate(argv) if not word.startswith("-")]


def cmd_block() -> int:
    payload = json.load(sys.stdin)
    code = block_answer(payload)
    if code == 0:
        keep_title(payload)
    return code


def block_answer(payload: dict) -> int:
    raw = (payload.get("tool_input") or {}).get("command") or ""
    answer = settings_answer(raw)
    return enforce_answer(raw, payload) if answer is None else answer


def settings_answer(raw: str) -> int | None:
    """Returns:
        2 when a held command of raw meets a deny rule of the settings, or
        cannot be checked while raw names the queue; 0 after printing the
        ask decision for one meeting an ask rule; else None.
    """
    try:
        holds = held_commands(raw)
        commands = [t for argv in holds for t in tails(argv)]
        decision = permission(commands, Path(os.environ["CLAUDE_PROJECT_DIR"])) if commands else None
    except (ValueError, KeyError, OSError, SystemExit) as error:
        if "queue" in raw:
            print(
                f"kvb-org-queue: cannot check the held command against the settings ({error!r}); "
                "fix the settings or run the command outside queue.py hold.",
                file=sys.stderr,
            )
            return 2
        holds, decision = [], None
    shown = " ; ".join(shlex.join(argv) for argv in holds)
    if decision == "deny":
        print(f"kvb-org-queue: the held command `{shown}` meets a deny rule of the settings.", file=sys.stderr)
        return 2
    if decision == "ask":
        reason = f"kvb-org-queue: the held command `{shown}` meets an ask rule of the settings"
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason,
        }}))
        return 0
    return None


def enforce_answer(raw: str, payload: dict) -> int:
    """Returns:
        2 when queue_enforce holds and raw is heavy outside the queue, else 0.
    """
    cfg, _ = watch.announced_config()
    if cfg is None or cfg.get("queue_enforce") is not True:
        return 0
    if watch.heavy(raw, enforced(cfg), (THROUGH_QUEUE.pattern, *cfg["never_block"]), watch.payload_cwd(payload)):
        print(
            f"kvb-org-queue: heavy jobs run through the queue: start `python3 {SCRIPT} hold "
            "--kind <kind> --task <register task> -- <command>` in the background; it runs the command on its grant.",
            file=sys.stderr,
        )
        return 2
    return 0


def cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    sub = parser.add_subparsers(dest="cmd", required=True)
    hold = sub.add_parser("hold")
    hold.add_argument("--kind", required=True)
    hold.add_argument("--task", required=True)
    hold.add_argument("--need-gb", type=float)
    hold.add_argument("--hotfix")
    hold.add_argument("--session")
    hold.add_argument("--receipt")
    hold.add_argument("--log")
    hold.add_argument("command", nargs="+")
    sub.add_parser("list").add_argument("--json", action="store_true")
    sub.add_parser("history")
    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")
    cancel.add_argument("--session")
    sub.add_parser("override").add_argument("id")
    sub.add_parser("learned").add_argument("--json", action="store_true", required=True)
    setter = sub.add_parser("config").add_subparsers(dest="action", required=True).add_parser("set")
    setter.add_argument("key")
    setter.add_argument("value")
    sub.add_parser("block")
    return parser
