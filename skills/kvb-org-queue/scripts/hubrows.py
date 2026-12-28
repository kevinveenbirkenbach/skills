from __future__ import annotations

import math
import os
import pwd
import re
import shlex
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

WRAPPER = "runner-row"
COMMAND = "KVB_ROW_COMMAND"
UNIT = "kvb-orchestrator-runner.service"
CGROUP = Path("/proc/self/cgroup")
UNIFIED = "0::"
ROW = "row"
NEED = "need_gb"
STATED = "need_stated"
OPERATOR_KIND = "operator"
APPROVAL = "approval.py"
INTERPRETER = "python3"
STEPS = frozenset({"request", "commit", "verify"})


class Learned(NamedTuple):
    """Args:
        signatures: the signature map of history.learn().
        kinds: the kind map of history.learn().
        history: the kvb-org-queue history module.
        light: watch.LIGHT_KIND.
    """

    signatures: dict
    kinds: dict
    history: ModuleType
    light: str


def home() -> Path:
    """Returns:
        The account's home from the password database; HOME for an account
        the database lacks.
    """
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        return Path.home()


CLIENT = home() / ".local" / "share" / "kvb-orchestrator" / "client"
INSTALLED = frozenset({str(CLIENT / APPROVAL), f"~/{(CLIENT / APPROVAL).relative_to(home())}"})
HEAD = re.compile(rf" *(?:cd +[^\s'\"();<>|&]+ *&& *)?{INTERPRETER} +(?P<path>\S+) +(?P<step>\S+)(?P<rest> .*)?", re.DOTALL)
UNMODELED = re.compile(r"[\\`$!\x00-\x1f\x7f-\x9f]")


def cgroup() -> str:
    """Returns:
        The text of CGROUP, "" where it is unreadable.
    """
    try:
        return CGROUP.read_text(encoding="utf-8")
    except OSError:
        return ""


def in_unit() -> bool:
    """Returns:
        Whether this process is a member of the cgroup of UNIT, the hub
        runner's systemd unit: the last element of its UNIFIED cgroup path
        in cgroup() is UNIT (requirement 287).
    """
    return any(line.startswith(UNIFIED) and line.rstrip("/").rpartition("/")[2] == UNIT for line in cgroup().splitlines())


def command(argv: list[str]) -> str | None:
    """Returns:
        The row command of a hold of the runner's wrapper `WRAPPER <job id>`
        inside its unit (in_unit()): COMMAND of the environment the runner
        set, "" while unset; None for any other hold, which counts by its
        own argv.
    """
    return os.environ.get(COMMAND, "") if len(argv) == 2 and argv[0] == WRAPPER and in_unit() else None


def light_kinds(cfg: dict, *extra: str) -> set[str]:
    """Returns:
        The light_kinds of the watch config cfg and extra: the kinds that
        reserve nothing and run beside exclusive ones.
    """
    return {*extra, *cfg.get("light_kinds", [])}


def approval_steps(command: str, watch: ModuleType) -> bool:
    """Args:
        command: the shell command line of a hub row.
        watch: the kvb-org-organize watch module.

    Returns:
        Whether it is, by its text alone, `INTERPRETER <path> <one of STEPS>`
        with arguments, behind at most `cd <dir> &&`, words apart by spaces:
        the path written unquoted as one of INSTALLED, no interpreter option
        or prefix, no UNMODELED character (a control character, or one
        whose shell meaning shlex does not follow), and no shell operator
        but that `&&` (requirement 287). operator.py's add and the queue's
        hold read one row alike.
    """
    head = None if UNMODELED.search(command) else HEAD.fullmatch(command)
    if not head or head["path"] not in INSTALLED or head["step"] not in STEPS:
        return False
    lexer = shlex.shlex(head["rest"] or "", posix=True, punctuation_chars=watch.PUNCTUATION)
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " ", True, ""
    try:
        return not any(watch.SEPARATOR.fullmatch(token) for token in lexer)
    except ValueError:
        return False


def stated_gb(row: dict) -> float | None:
    """Args:
        row: a row of the kvb-org-rasci register.

    Returns:
        The disk need in GB `operator.py add --need-gb` stated for it, None
        without one; raises ValueError for a value that is no number from 0
        (requirement 476).
    """
    need = row.get(NEED)
    if need is None:
        return None
    if isinstance(need, bool) or not isinstance(need, int | float) or not math.isfinite(need) or need < 0:
        raise ValueError(f"its stated disk need {need!r} is no number of GB from 0")
    return need


def learned_gb(kind: str, kinds: dict[str, dict]) -> int | None:
    """Args:
        kinds: the kind map of history.learn().

    Returns:
        What the rows of OPERATOR_KIND took of the disk, for the next one, as
        its script is nearly always a new one; None for every other kind and
        while that one is not learned.
    """
    return kinds[kind]["need_gb"] if kind == OPERATOR_KIND and kind in kinds else None


def seeded(entry: dict, aliases: tuple[str, ...], learned: Learned) -> dict[str, float] | None:
    """Args:
        entry: a waiting queue entry whose kind history.footprint() does not
            know yet.
        aliases: its aliases.
        learned: what the history learned so far.

    Returns:
        For a row (ROW) of OPERATOR_KIND, history.footprint() under light
        once that kind is learned (requirement 287, decision 3); None for
        every other entry and while light is not learned either, so it
        books budget_percent (need_of()).
    """
    if not entry.get(ROW) or entry["kind"] != OPERATOR_KIND:
        return None
    return learned.history.footprint(learned.light, aliases, learned.signatures, learned.kinds)
