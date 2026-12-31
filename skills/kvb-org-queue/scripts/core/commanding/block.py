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
    ADMITS,
    ALIASES,
    BASH_RULE,
    DESCRIPTION,
    GATE,
    LESSON_LAG,
    RULE_PART,
    SCRIPT,
    THROUGH_QUEUE,
    TITLE_WAIT,
    TITLES,
    TITLES_LOCK,
    cores,
    corespan,
    lightgate,
    nofollow,
    priorities,
    sibling,
    strategies,
    titles,
    watch,
)
from kvbq_learning import learned
from kvbq_load import (
    admitted_ram,
    core_shares,
    footprint,
    load_reason,
    ram_share,
    ramping_cpu,
    ramping_ram,
)
from kvbq_settings import band, cap_problem
from kvbq_signatures import aliases, workdir
from kvbq_store import living, store

HELP = (["--help"], ["-h"])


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
    """Returns:
        The argv each `queue.py hold` of command runs, none for one that is
        nothing but HELP: the shell may drop a word this split keeps, as in
        `git push ${x:+ --help }`, so a hold that names a command never
        counts as a call for help.

    Raises:
        SystemExit: a hold the parser refuses, or one that asks for help
            beside other words.
    """
    return [cli().parse_args(["hold", *words]).command for words in held_words(command) if words not in HELP]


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


def admit(cfg: dict, kind: str, argv: list[str], *sample: tuple[float, float, dict[int, float]] | bool) -> str | None:
    """Args:
        cfg: the config.
        kind: the kind of the light job that asks to start outside the queue.
        argv: its command, run in the current directory.
        sample: (CPU busy, RAM used, {core: busy}) now, in percent, then
            whether the memory stage is ok; the live active jobs' ramp
            (ramping_ram()) counts only when it is not.

    Returns:
        cap_problem() of cfg first; else cores.budget_reason() while a
        pinned job runs, its cores.committed() plus the young jobs'
        ramping_cpu(), as a queue grant books them; else load_reason() over the job's RAM share plus
        the live admit records (admitted_ram()) and the ramp; under the
        store lock, a grant records the share for policy.admit_seconds and
        expired records leave.
    """
    if (problem := cap_problem(cfg)) is not None:
        return problem
    (cpu, mem, busy), calm = sample
    now = time.time()
    signatures, kinds = learned(cfg, now, LESSON_LAG)
    mine = {"id": ADMIT, "status": "waiting", "kind": kind, ALIASES: list(aliases(workdir(), argv, os.getcwd()))}
    share = ram_share(mine, signatures, kinds)
    need = (footprint(mine, signatures, kinds) or {"cpu": 0.0})["cpu"]
    policy = strategies.policy(cfg)
    with store() as data:
        active = [e for e in data["entries"] if e["status"] == "active" and living(e)]
        ramp = 0.0 if calm else ramping_ram(active, now, signatures, kinds, mem, policy["ramp_seconds"])
        taken = cores.committed(active, busy, core_shares(active, signatures, len(busy))) + ramping_cpu(active, now, signatures, kinds, cpu, policy["ramp_seconds"])
        reason = cores.budget_reason(taken, need, band(cfg)["high"]["cpu"]) \
            or load_reason(cfg["load_limits"], cpu, mem, share + admitted_ram(data, now) + ramp)
        granted = [{"ram": share, "expires": now + policy["admit_seconds"]}] if reason is None else []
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


def cmd_gate() -> int:
    event = json.load(sys.stdin)
    cfg, _ = watch.settled_config()
    held = lightgate.settings(cfg, band)
    reply = lightgate.answer(event, held, lambda: watch.quick_cpu(held.window), watch)
    if reply is not None:
        print(json.dumps(reply))
    return 0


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
    hold.add_argument("--max-gb", type=float)
    hold.add_argument("--seed-gb", type=float)
    hold.add_argument("--cpus", type=int)
    hold.add_argument("--hotfix")
    hold.add_argument("--session")
    hold.add_argument("--receipt")
    hold.add_argument("--log")
    hold.add_argument("command", nargs="+")
    listing = sub.add_parser("list")
    listing.add_argument("--json", action="store_true")
    listing.add_argument("--trace", action="store_true")
    halting = sub.add_parser("pause")
    halting.add_argument("--for", dest="hours", type=float)
    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")
    cancel.add_argument("--session")
    cancel.add_argument("--operator", action="store_true")
    cancel.add_argument("--reason")
    parking_parsers(sub)
    move = sub.add_parser("move")
    move.add_argument("id")
    move.add_argument("--before", required=True)
    override = sub.add_parser("override")
    override.add_argument("ids", nargs="+")
    override.add_argument("--mode", default=priorities.FLEXIBLE)
    priority_parsers(sub)
    sub.add_parser("jump").add_argument("ids", nargs="+")
    barrier = sub.add_parser("barrier")
    barrier.add_argument("ids", nargs="+")
    barrier.add_argument("--lift", action="store_true")
    value_parsers(sub)
    sub.add_parser("learned").add_argument("--json", action="store_true", required=True)
    setter = sub.add_parser("config").add_subparsers(dest="action", required=True).add_parser("set")
    setter.add_argument("key")
    setter.add_argument("value")
    setter.add_argument("more", nargs="*")
    sub.add_parser("ended").add_argument("--session")
    for name in ("history", "resume", "block", "gate", "session-start"):
        sub.add_parser(name)
    return parser


def priority_parsers(sub: argparse._SubParsersAction) -> None:
    ruling = sub.add_parser("priority").add_subparsers(dest="action", required=True)
    for action in ("set", "rm"):
        rule = ruling.add_parser(action)
        for field in priorities.MATCHERS:
            rule.add_argument(f"--{field}")
        if action == "set":
            rule.add_argument("--mode", required=True)
    ruling.add_parser("list").add_argument("--json", action="store_true")
    shaping = ruling.add_parser("profile").add_subparsers(dest="verb", required=True)
    shaped = shaping.add_parser("set")
    shaped.add_argument("name")
    shaped.add_argument("--order", choices=priorities.ORDERS, required=True)
    shaped.add_argument("--admit", choices=priorities.ADMITS, required=True)
    shaped.add_argument("--others", choices=priorities.OTHERS, required=True)
    shaped.add_argument("--colour", required=True)
    shaped.add_argument("--style", choices=priorities.STYLES, required=True)
    shaped.add_argument("--width", type=int, required=True)
    shaped.add_argument("--rename")
    shaping.add_parser("rm").add_argument("name")
    shaping.add_parser("reset")
    shaping.add_parser("list").add_argument("--json", action="store_true")


def value_parsers(sub: argparse._SubParsersAction) -> None:
    values = sub.add_parser("overrides").add_subparsers(dest="action", required=True)
    pinning = values.add_parser("set")
    pinning.add_argument("scope")
    pinning.add_argument("--repo")
    pinning.add_argument("--job")
    pinning.add_argument("--slots", type=int)
    for field in ("ram", "cpu", "disk"):
        pinning.add_argument(f"--{field}", type=float)
    for field in corespan.FIELDS:
        pinning.add_argument(f"--{field.replace('_', '-')}", type=int)
    pinning.add_argument("--hours", type=float)
    pinning.add_argument("--permanent", action="store_true")
    resetting = values.add_parser("reset")
    resetting.add_argument("ids", nargs="*")
    resetting.add_argument("--all", action="store_true")


def parking_parsers(sub: argparse._SubParsersAction) -> None:
    parked = sub.add_parser("park")
    parked.add_argument("--reason", required=True)
    for parser in (parked, sub.add_parser("unpark")):
        parser.add_argument("id")
        parser.add_argument("--session")
