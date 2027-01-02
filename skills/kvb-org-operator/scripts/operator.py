#!/usr/bin/env python3
"""Keep the commands only the operator can run in the kvb-org-rasci register, each with a done test.

Environment:
    AGENTS_COUNCIL_ROOT: council directory of the kvb-org-rasci register, read
        by rasci.py; the rows are its tasks operator/<slug>.
    CLAUDE_CODE_SESSION_ID: the calling session: add records it as A, list
        and done leave it out of their messages; other runtimes pass
        --session.
    NO_COLOR: when set and not empty, run prints without colors
        (https://no-color.org).
    PATH: searched by the binary check.
    KVB_ROW_ADDED_BY: hub when the Orchestrator adds the row: its container
        holds neither the programs nor the files of the host, so the row is
        not tried.
    SHELL: run executes each approved command with `$SHELL -ic`, so the
        operator's aliases and functions work; required by run.

Args:
    add <slug> --dir <abs dir> --command "<cmd>" --reason "<why>"
        --check <kind>[:<arg>] [--option "<label>=<description>" ...]
        [--recommended <label>] [--session <id>] [--sid <id>] [--cli]
        [--not-before <ISO time> | --in <N>{s,m,h,d}] [--not-after <ISO time>]
        [--after-check <kind>:<arg>] [--after <slug>]
        [--pin <abs path>=<sha256> ...] [--kind <queue kind>] [--need-gb <GB>]
        [--handover review:<id>|decision:<id>]: record a command, or update
        the row of that slug, as queued with Operator R and the adder A, its
        session id under `sessions`. --sid names that session id where
        --session names the adder by its agent name, as the Orchestrator
        adds a Match card's row. --cli, or a command PROMPTED names
        (sudo, gpg, ssh-keygen, passwd, gh auth login|refresh, git
        credential, --ask-become-pass, -K; requirement 277) that --command
        or a pinned shell script runs, also in code for eval, trap, su -c or
        script -c or from a variable (needs_terminal(); the word as an
        argument, or in a pinned file of another kind, is data), stores
        `terminal: true`: the row runs
        only through `run` in a terminal, the Orchestrator greys its card as
        CLI only and never runs it. --option, required with --check
        decision OPTION_FLOOR to OPTION_LIMIT times and refused otherwise,
        gives the answers the Orchestrator shows as numbered rows
        beside a free Other answer, as an AskUserQuestion does; the
        operator's pick arrives as a signed post to the adder. --recommended
        names one of them. The gates (req 170) store `gate` and hold the row
        WAITING until every one opens: the clock passes --not-before (or now
        plus --in), the --after-check check passes (pushed, installed,
        binary or absent), the --after row is done; one that failed, that the
        operator cancelled or that was dismissed keeps the row waiting and is
        named with how it ended, until it is added again and ends done;
        `waits` names the first closed one ("Waits until 10:08 UTC"). Past
        --not-after, before or after the release, the row is MISSED. Neither
        a waiting nor a missed row runs. Each --pin names a file the command,
        one simple command, holds as a word and the bytes it holds now; the
        stored command runs it through pins.py run, which every runner of the
        row (run, granted, the hub runner) thus executes and the signed
        command and its Match card show: it re-hashes each pinned file right
        before the start and runs a private copy of the checked bytes, or
        refuses naming the file. `pins` keeps them on the row; run sets a
        row whose pinned file changed FAILED with that reason. `queue_kind`
        (requirement 279) holds the kvb-org-queue kind the hub runner holds
        the row under (queue_kind_of()): watch.LIGHT_KIND for a command
        watch.light() or hubrows.approval_steps() accepts, whatever --kind says, else --kind, a word the
        watch config's slot_need_gb names and no light kind; a row without
        --kind that is not light is refused with the reason, never guessed.
        A decision or terminal row, which the hub runner never runs, needs
        no --kind. --need-gb stores `need_gb` (requirement 476), the disk the
        row takes: the card shows it, the approval signs it, the queue books
        it instead of a learned or default need, and a row that states 0
        starts on a full disk; a value that is no whole number from 0 and a
        row the hub runner never holds are refused, and the row keeps no need
        without the flag.
        trial.py tries the command first (requirement 455) and add refuses
        the row with the reason it finds; what it could not try stands
        behind the row's reason as [not tried: ...].
        A command running approval.py commit is refused unless
        --handover names review:<id> of the one review its --review flags
        name: the marker the Orchestrator passes when an approved commit
        card hands its row over (requirement 383); --handover names the
        card a row comes from, review or decision; such an add, its
        --dry-run too, never replaces an open row of the slug with another
        command or directory, nor a failed one added without a handover,
        whoever added it, and never joins a twin row.
    add <slug> --script <name> [--param KEY=VALUE ...] [--reason "<why>"]
        [--dir <abs dir>] [--check <kind>]: instead of --command, a script
        of the operator scripts folder (requirement 307): the installed
        manifest (/usr/local/lib/kvb-operator-scripts, read from
        KVB_OPERATOR_SCRIPTS when set) wins over the repository's
        operator-scripts/manifest.json (KVB_OPERATOR_SCRIPTS_REPO with
        KVB_ORCHESTRATOR_CLIENT in the hub); the params must fit its
        schema; the stored command is exactly the argv the hub runner runs
        (`sudo -n <wrapper> <name> <sha256> key=value...` for a needs_root
        script), with `script` and `params`, never terminal and without a
        queue kind; --dir defaults to /, --check to manual, --reason to the
        manifest description. A name neither manifest knows fails with the
        known names; the hub shows a script the installed manifest does not
        hold with that command as not installed yet and never runs it. A
        --command naming a manifest script's file fails and names the
        script.
        Kinds, never a shell command:
            pushed:<repo dir>  `git rev-list --count @{u}..HEAD` is 0 there, or
                origin/<branch>..HEAD without an upstream; neither counts as open.
            installed:<source dir>=<installed dir>  both trees hold the same
                files with the same bytes, __pycache__ ignored.
            binary:<name>  the name is on PATH.
            absent:<path>  the path does not exist.
            manual  only `done` closes it, or `run` once the command exits 0.
            decision  a decision with no command to run: listed in the table
                only, never in a block or `run`; only `done` closes it.
        Paths are absolute; no argument holds a shell metacharacter; the
        command is one line without control characters. Unless the check is
        decision, the command starts, after VAR=value words, with a program
        on PATH, a path to one or a shell builtin and holds no <placeholder>;
        an alias, a slash command or prose is refused, and an older row
        holding one stays in the table only.
    release: judge the gates of every open gated row, store `waits` and
        `missed`, and stamp `released` on each row whose gates all opened,
        with one radio post to Operator and the row's adders; list and run
        release first, the Orchestrator every RELEASE_SECONDS.
    list [--json] [--session <id>]: run the check of every queued or blocked
        operator row and set the passing ones done, with a message; a
        waiting or missed row is listed with its `waits` words only.
    run: walk the open rows that hold a directory and a command, in list
        order. Per row it prints a separator line with number and task, then
        directory, command, reason and check in a label column (control
        characters made visible; on a terminal values wrap under their
        column, and unless NO_COLOR is set the separator is bold, labels dim,
        the command bold cyan and preview commands yellow). A commit row
        whose approval.py verify or commit steps name a review the Orchestrator
        on their --port does not hold approved, or holds approved with a
        passkey proof that has expired (re-approve it in the hub), or whose
        hub does not answer, is skipped with the reason and stays open
        (unready()).
        Otherwise a preview of what the command changes, its output indented, and asks [y]es /
        [s]kip / [c]ancel / [d]iff / [q]uit; d shows the full diff. A repo
        whose git config names filter commands outside the system and global
        config gets no preview. c asks for a
        reason (empty: back to the question), sets the row as shown stopped
        with it and sends it as a message; a row changed since it was shown
        is not cancelled. y runs the command in its directory, its output
        passed through to the terminal (failtail.py execute()), then
        sets the row done when its check passes (manual: when the command
        exits 0), else keeps it open, with a message either way. A command
        that exits non-zero or cannot start leaves the
        queue the same way: the row is set stopped with the exit and where
        its output stays (failtail.py kept(): its masked last 60 lines in
        operator-logs/<slug>.log) under `failed`, sent as a message with
        the request to queue the corrected command under the same slug. Exit 130 or a
        signal is the operator's interrupt: the row stays open, no message.
        While a command runs, or waits in queue.py hold, the row carries the
        climark.py mark running or queued with this process id, so the
        hub's Match greys its card; the mark goes when the command ends,
        whatever the outcome. A row the hub runner runs (a live climark.py
        HUB mark, requirement 263) is skipped with `skipped <row>: running
        in the hub since N min`, before its preview and again right before
        its command would start, and run goes on with the next row. A command
        the kvb-org-organize watch config calls heavy also shows the memory
        stage and the position, id, status, task and eta_min columns of
        `queue.py list`; once the config holds the queue keys and
        slot_need_gb.operator, and the command runs no sudo, [h]old runs
        `granted` through `queue.py hold --kind operator --task <row>
        --session Operator`; its exit 75 means nothing ran and is no
        failure. End of input quits. There is no flag that answers for the
        operator.
    granted <task> --dir <dir> --check <check> -- $SHELL -ic <cmd>: what
        [h]old queues. On the grant it shows the row and its preview again
        and asks [y]es / [s]kip / [c]ancel / [d]iff / [q]uit, then runs the command in
        the row's directory, the row marked running with its process id
        meanwhile; a row no longer open with exactly that
        directory, check and command runs nothing, nor does a question left
        unanswered for GRANT_SECONDS or a row the hub runner runs.
    done <slug> [--session <id>]: mark a row done, whatever its check, with
        a message unless it was done; a stale `failed` or `cancelled` goes
        as in ran. Without a session the caller is Operator.
    dismiss <slug>: drop a row a failed run stopped from list and run; exit 2
        for a row that is not such a failed row.
    remind: the Stop hook; reads the hook JSON on stdin and, for a main
        session's first stop (no agent_id, no stop_hook_active), prints
        REMIND and one line per own failed row (its `sessions` holds the
        session id) with both commands to stderr and exits 2; else nothing,
        exit 0.
    ran <slug> --command "<cmd>" --dir <dir> [--check-failed]: the hub's
        report of a job that exited 0: the row set done from every status
        but done, or with --check-failed (the runner's `checked` on the host
        did not pass) kept open with a message like run's; a stale `failed`
        or `cancelled` goes.
    checked <slug>: exit 0 when the row's check passes here as run would
        close it, 1 when it does not, 2 for a slug the register lacks; the
        hub's runner calls it on the host after a job's exit 0.
    failures: the failed rows per ISO week and agent as a table, one column
        per failures.py word (requirement 455). Every failure stays on its
        row under `failures` when the row is added again, and goes with it.
    failed <slug> --why "<text>" --command "<cmd>" --dir <dir> [--where
        "<text>"] [--word "<word>"]: the hub's report of a job that failed,
        --word one of failures.py WORDS, by why alone without it: the row set
        stopped with why and where its output stays (the hub's job console)
        under `failed`, sent as a message like a failure in run.
        Unlike run, the hub counts exit 130 and a signal (why `killed by
        signal <n>`) as failures.
        ran and failed change a row only while it holds exactly that command
        and directory, failed only while it is open; else nothing changes
        and nobody is told.
    refused <slug> --why "<text>" --command "<cmd>" --dir <dir>: the hub's
        report of a job that was refused before its start: the open row
        holding exactly that command and directory stays queued with why
        under `refused`, which its Match card shows until the row ends, is
        refused again or is added again; why goes to its agents as a
        message like a failure in run.
    --adding <id> of ran, failed, noted, cli and refused: which adding of
        the row the hub ran. add gives a row a new id under `adding` each
        time; a report that names another one changes nothing and tells
        nobody.
    cli <slug> --why "<text>" --command "<cmd>" --dir <dir>: the hub's
        report of a job the runner cancelled because it waits for the
        operator (requirement 277: a password prompt, or 15 minutes parked
        without input): the open row holding exactly that command and
        directory stays queued with `terminal: true` and `cli_why`, so the
        Orchestrator shows it stamped CLI with why and its command to
        copy; nobody is told, the row's close tells its agents.

Output:
    list: the open rows as `| # | Directory | Command | Why | Check |`, rows
        naming `commit` first, then by kind in the order above, insertion
        order inside a kind; then one bash block per row with a directory,
        each holding `cd <dir>` and the command, and a last block with the
        `run` invocation; a row the hub runner runs gets no block and
        `running in the hub since N min` in its check cell. `operator:
        nothing open` when none is. --json prints the same rows as a JSON
        list, each with hub, those minutes or null.
    message: one line from Operator to every agent holding A but Operator
        and the caller, by the party name and the session id `add` stored
        (--sid), never resolved again, on a row without one by the party
        name alone; a party name the caller holds now is left out and the
        id alone, as the --to label too, carries the message. Channel and
        content per outcome come from feedback.py's settings (205; default a
        short post on success, a short call on failure and cancel), never
        the command or its output; the texts below are content `full`. A
        row that closes is told once, by whichever step closed it:
            run and ran done: `Operator ran <row>: done, exit 0`
            run, check open: `Operator ran <row>; exit 0, but <check> does
                not pass yet; the row stays open`
            the check sweep of list, run and granted: `<row> done: check
                passed (<check>)`, and on stderr `operator: <row> done; <how
                it went>`
            done: `<row> marked done by <caller name>`
            cancel: the reason; failure and failed: the slug, the exit,
                `no start` with the errno name, or the hub's why, and where
                the output stays, which `failed.where` holds.
        A row changed or closed since it was shown gets no message.

Exit codes:
    0 done, 2 usage error. granted: the command's exit code, or 75
    (EX_TEMPFAIL, which queue.py hold does not learn from) when nothing ran.
"""

from __future__ import annotations

import os
import sys

# Trip-wire: this file shadows the stdlib operator module; without this, argparse's
# import of collections, which imports operator, loads this script when site has not.
sys.path.sort(key=lambda entry: os.path.realpath(entry) == os.path.dirname(os.path.realpath(__file__)))

import argparse
import contextlib
import datetime
import errno
import hashlib
import importlib.util
import io
import json
import re
import secrets
import select
import shlex
import shutil
import subprocess
import termios
import textwrap
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

SKILLS = Path(__file__).resolve().parents[2]
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
WATCH = SKILLS / "kvb-org-organize" / "scripts" / "watch.py"
QUEUE = SKILLS / "kvb-org-queue" / "scripts" / "queue.py"
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
COUNCIL = SKILLS / "kvb-org-organize" / "scripts" / "council.py"
CLIMARK = SKILLS / "kvb-org-operator" / "scripts" / "climark.py"
FEEDBACK = SKILLS / "kvb-org-operator" / "scripts" / "feedback.py"
PINS = Path(__file__).resolve().with_name("pins.py")
SOURCE = Path.home() / ".local" / "state" / "kvb-orchestrator" / "source.json"
INSTALLED_SCRIPTS = Path("/usr/local/lib/kvb-operator-scripts")
SCRIPTS_DIR = "KVB_OPERATOR_SCRIPTS"
SCRIPTS_REPO = "KVB_OPERATOR_SCRIPTS_REPO"
SCRIPTS_CLIENT = "KVB_ORCHESTRATOR_CLIENT"
ADDED_BY = "KVB_ROW_ADDED_BY"
HUB_API = Path.home() / ".local" / "share" / "kvb-orchestrator" / "client" / "hub_api.py"
VERIFY_STEP = re.compile(r"approval\.py (?:verify|commit|record)(?=[^;&|]*--port (?P<port>[0-9]+))(?=[^;&|]*--review (?P<review>[0-9a-f]{16}))")
WHOLE = re.compile(r"[0-9]{1,6}")
HUB_SECONDS = 5
PORT_LIMIT = 65535
REVIEWS_SHOWN = 5
HOLD_SESSION = "Operator"
NOT_RUN = 75
GRANT_SECONDS = 600
INTERRUPTED = 130
BECOME = re.compile(r"(?<![\w-])(?:--ask-become-pass|-[A-Za-z]*K[A-Za-z]*)(?![\w-])")
PROMPTED = re.compile(
    r"(?<![\w.-])(?:sudo|gpg2?|ssh-keygen|cryptroot-unlock)(?![\w./-])"
    r"|(?<![\w.-])(?<!/etc/)passwd(?![\w./-])|(?<![\w.-])ssh(?:\s+-[A-Za-z]+(?:\s+[^\s-]\S*)?)*\s+-[A-Za-z]*t[A-Za-z]*(?![\w=-])"
    r"|(?<![\w.-])gh\s+auth\s+(?:login|refresh)(?![\w-])"
    r"|(?<![\w.-])git\s+credential(?![\w.-])"
    rf"|{BECOME.pattern}"
)
LOOKUP = re.compile(r"\bcommand -[vV]\b")
LOOKED_UP = re.compile(r"(?:\$\(|`)\s*(?:command\s+-v|which|type\s+-P)\s+([\w./-]+)[^)`]*[)`]")
ASSIGNED = re.compile(r"\b([A-Za-z_]\w*)=(\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;&|()]+)")
VARIABLE = re.compile(r"\$\{?([A-Za-z_]\w*)(?::?[-=+]([^}]*))?\}?")
CODE_TAKERS = frozenset({"su", "runuser", "script", "flock"})
CODE_OPTION = re.compile(r"(?:-[A-Za-z]*?c|--command(?:=|$))(.*)", re.DOTALL)
PREFIX = "operator/"
KINDS = ("pushed", "installed", "binary", "absent", "manual", "decision")
GATE_KINDS = ("pushed", "installed", "binary", "absent")
DURATION = re.compile(r"(\d+)([smhd])")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
OPTION_FLOOR = 2
OPTION_LIMIT = 4
LABEL_LIMIT = 80
OPEN = ("queued", "blocked")
CLOSED = ("done", "stopped")
WAIT_POLL = 2.0
META = re.compile(r"[\s|&;()<>$`\\\"'*?\[\]{}~!#]")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
COMMIT = re.compile(r"\bcommit\b")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SLOT = re.compile(r"<[A-Za-z][^<>@:/]*>")
TEE = re.compile(r"\|&?\s*(?:\S*/)?tee\b")
QUEUE_HOLD = re.compile(r"\bqueue\.py\s+hold\b")
SENT = re.compile(r"^sent (call|post) to (.+)$")
BEFORE = "sent before to "
WAKE = "wake: SendMessage to "
HEADER = "| # | Directory | Command | Why | Check |"
REMIND = "operator: your failed rows wait; in this turn add each again corrected or dismiss it:"
GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false", "--no-pager", "--no-optional-locks"]
DIFF = [*GIT, "diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"]
STYLES = {"head": "\x1b[1m", "label": "\x1b[2m", "command": "\x1b[1;36m", "preview": "\x1b[33m"}
RESET = "\x1b[0m"
INDENT = "  "
LABEL = 11
OUTPUT = "    "
QUEUE_COLUMNS = ("position", "id", "status", "task", "eta_min")
IUTF8 = getattr(termios, "IUTF8", 0o40000)
TRUSTED_SCOPES = frozenset({"system", "global"})
CONFIG_ANSWERS = (0, 1)


def fail(message: str) -> None:
    print(f"operator: {message}", file=sys.stderr)
    sys.exit(2)


def module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


HUBROWS = module("kvb_operator_hubrows", QUEUE.with_name("hubrows.py"))
HANDING = module("kvb_operator_handing", PINS.with_name("handing.py"))
TAIL = module("kvb_operator_failtail", PINS.with_name("failtail.py"))
TRIAL = module("kvb_operator_trial", PINS.parent / "trial" / "trial.py")
FAILURES = module("kvb_operator_failures", PINS.with_name("failures.py"))
stopped_failed = HANDING.stopped_failed
LEFT = (
    "cancelled", "failed", "code", "options", "recommended", "terminal", "cli_why", "gate", "waits", "missed", "released", "pins", "queue_kind", "script", "params", "script_installed", "handover", "refused",
    HUBROWS.NEED,
)


def task_of(rasci: ModuleType, slug: str) -> str:
    if not rasci.TASK.fullmatch(slug):
        fail(f"invalid slug {slug!r}; use lowercase letters, digits, '.', '_', '-' and '/'")
    return PREFIX + slug


def path_problem(path: str, what: str) -> str | None:
    if not path.isprintable():
        return f"{what} {visible(path, '')!r} holds a control character"
    if META.search(path):
        return f"{what} {path!r} holds a shell metacharacter"
    if not os.path.isabs(path):
        return f"{what} {path!r} is not an absolute path"
    return None


def problem(check: str) -> str | None:
    kind, sep, arg = check.partition(":")
    if kind not in KINDS:
        return f"unknown check kind {kind!r}; use one of {', '.join(KINDS)}"
    if kind in ("manual", "decision"):
        return f"{kind} takes no argument" if sep else None
    if not arg:
        return f"{kind} needs an argument"
    if META.search(arg):
        return f"check argument {arg!r} holds a shell metacharacter"
    if kind == "binary":
        return None if NAME.match(arg) else f"binary takes a name, not {arg!r}"
    if kind == "installed":
        source, sep, target = arg.partition("=")
        if not sep or "=" in target:
            return "installed takes <source dir>=<installed dir>"
        return path_problem(source, "source") or path_problem(target, "installed dir")
    return path_problem(arg, kind)


def unrunnable(command: str, directory: str) -> str | None:
    if SLOT.search(command):
        return "holds a <...> slot to fill in"
    try:
        words = [word for word in shlex.split(command) if not ASSIGNMENT.match(word)]
    except ValueError:
        return "does not parse as a shell command"
    program = os.path.expanduser(next((word.lstrip("(") for word in words if word.lstrip("(")), ""))
    if program in TRIAL.SHELL_WORDS or shutil.which(os.path.join(directory, program) if "/" in program else program):
        return None
    return f"names no program on PATH ({program!r})"


def pipeline_problem(command: str) -> str | None:
    """Returns:
        Why the hub runner, which runs one row at a time and judges it by its
        exit code, must not run command: a queue.py hold that parks the
        runner in a queue wait, or a pipe into tee without pipefail whose exit
        code is tee's; None otherwise.
    """
    if QUEUE_HOLD.search(command):
        return "waits for a queue slot and holds the hub runner, which runs one row at a time, meanwhile; queue it yourself with queue.py hold"
    if TEE.search(command) and "pipefail" not in command:
        return "pipes into tee without pipefail, so its exit code is tee's and a failure reads as success; put set -o pipefail; before it or run it with bash -o pipefail -c"
    return None


def git_env() -> dict[str, str]:
    return {**os.environ, "GIT_NO_LAZY_FETCH": "1"}


def ahead(repo: str) -> int | None:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([*GIT, *args], cwd=repo, env=git_env(), capture_output=True, text=True, check=False)
    try:
        for base in ("@{u}", "refs/remotes/origin/" + git("symbolic-ref", "--short", "HEAD").stdout.strip()):
            if (result := git("rev-list", "--count", f"{base}..HEAD")).returncode == 0:
                return int(result.stdout)
    except OSError:
        return None


def digests(root: str) -> dict[str, bytes] | None:
    if not os.path.isdir(root):
        return None
    found = {}
    try:
        for top, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in names:
                path = os.path.join(top, name)
                with open(path, "rb") as handle:
                    found[os.path.relpath(path, root)] = hashlib.file_digest(handle, "sha256").digest()
    except OSError:
        return None
    return found


def passed(check: str) -> bool:
    kind, _, arg = check.partition(":")
    if kind == "pushed":
        return ahead(arg) == 0
    if kind == "installed":
        source, _, target = arg.partition("=")
        tree = digests(source)
        return tree is not None and tree == digests(target)
    if kind == "binary":
        return shutil.which(arg) is not None
    if kind == "absent":
        return not os.path.lexists(arg)
    return False


def cell(text: object) -> str:
    return visible(" ".join(str(text).split()), "").replace("|", "\\|")


def moment(text: str, flag: str) -> int:
    """Returns:
        The epoch seconds of the ISO time text; exits 2 for a malformed one
        or one without a zone.
    """
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        when = None
    if when is None or when.tzinfo is None:
        fail(f"{flag} {text!r} needs an ISO time with a zone, such as 2026-12-02T10:08Z")
    return int(when.timestamp())


def gate_of(args: argparse.Namespace, now: float) -> dict:
    """Returns:
        The `gate` of the add arguments: not_before, not_after (epoch
        seconds), check and after (a task) where given; exits 2 for
        --not-before with --in, a malformed --in, a --not-after before the
        release time, or an --after-check of another kind than GATE_KINDS.
    """
    gate = {}
    if args.not_before and args.within:
        fail("--not-before and --in name the same gate; give one")
    if args.not_before:
        gate["not_before"] = moment(args.not_before, "--not-before")
    if args.within:
        found = DURATION.fullmatch(args.within)
        if not found:
            fail(f"--in {args.within!r} needs a number and a unit, such as 90s, 30m, 2h or 1d")
        gate["not_before"] = int(now) + int(found[1]) * UNITS[found[2]]
    if args.not_after:
        gate["not_after"] = moment(args.not_after, "--not-after")
        if gate["not_after"] <= gate.get("not_before", int(now)):
            fail("--not-after must lie after the release time")
    if args.after_check:
        if problem(args.after_check) or args.after_check.partition(":")[0] not in GATE_KINDS:
            fail(f"--after-check {args.after_check!r} needs one of {', '.join(GATE_KINDS)} with its argument")
        gate["check"] = args.after_check
    return gate


def clock(epoch: int) -> str:
    return time.strftime("%H:%M UTC", time.gmtime(epoch))


def gate_state(entry: dict, tasks: dict[str, dict], now: float) -> tuple[str, str]:
    """Args:
        entry: a register entry of an operator row.
        tasks: the register, for the status of the --after row.
        now: epoch seconds.

    Returns:
        ("missed", words) past not_after; ("waiting", words) naming the first
        closed gate while the row is not released; ("", "") otherwise.
    """
    gate = entry.get("gate") if isinstance(entry.get("gate"), dict) else {}
    if "not_after" in gate and now > gate["not_after"]:
        return "missed", f"Window missed: it closed at {clock(gate['not_after'])}; add the row again"
    if not gate or entry.get("released"):
        return "", ""
    if now < gate.get("not_before", 0):
        return "waiting", f"Waits until {clock(gate['not_before'])}"
    after = gate.get("after")
    if after in tasks and tasks[after].get("status") != "done":
        return "waiting", f"Waits for {after}{ended_words(tasks[after])}"
    if gate.get("check") and not passed(gate["check"]):
        return "waiting", f"Waits for {gate['check']}"
    return "", ""


def ended_words(entry: dict) -> str:
    """Args:
        entry: a register entry an --after row waits for, not done.

    Returns:
        How it ended and what frees the row behind it, "" while it is open.
    """
    if entry.get("status") != "stopped":
        return ""
    how = "failed" if entry.get("failed") else "the operator cancelled" if entry.get("cancelled") else "was dropped"
    return f", which {how}; add that row again, or this one without --after"


def judged(entry: dict, kind: str, words: str, now: float) -> bool:
    """Returns:
        Whether this judgement releases the entry, after storing `waits`,
        `missed` and, on the release, `released` on it.
    """
    entry.pop("waits", None)
    entry.pop("missed", None)
    if words:
        entry["waits"] = words
    if kind == "missed":
        entry["missed"] = True
    if kind or entry.get("released"):
        return False
    entry["released"] = int(now)
    return True


def release(rasci: ModuleType) -> list[str]:
    """Returns:
        The tasks this pass released, each announced by one radio post in untrusted.parts() to Operator and the row's adders,
        a refused part ending it on stderr. Checks run outside the register lock, which no gated row means no pass takes; a row whose gate changed meanwhile waits.
    """
    now, rows = time.time(), {task: row for task, row in rasci.merged(include_done=True).items() if task.startswith(PREFIX)}
    gated = {task: gate_state(row, rows, now) for task, row in rows.items() if row.get("status") in OPEN and row.get("gate")}
    if not gated:
        return []
    with rasci.database() as tasks:
        freed = [(task, dict(entry)) for task, state in gated.items() if (entry := tasks.get(task)) and entry.get("status") in OPEN
                 and entry.get("gate") == rows[task].get("gate") and judged(entry, *state, now)]
    for task, entry in freed:
        announce(rasci, task, entry)
    return [task for task, _ in freed]


def announce(rasci: ModuleType, task: str, entry: dict) -> None:
    holders = accountable(rasci, entry)
    sender, targets = next((sid for _, sid in holders if sid), HOLD_SESSION), [f"--to={name}" for name in [rasci.OPERATOR, *(party for party, _ in holders)]]
    for part in module("kvb_operator_untrusted", RADIO.with_name("untrusted.py")).parts(f"{task} released: its gates opened, `{entry.get('title')}` may run now"):
        posted = subprocess.run([sys.executable, str(RADIO), "post", *targets, f"--session={sender}", part], capture_output=True, text=True, env=as_operator(), check=False)
        if posted.returncode != 0:
            print(f"operator: the release post of {visible(task, '')} failed: {visible(posted.stderr.strip(), '')}", file=sys.stderr)
            break


def cmd_release(rasci: ModuleType, args: argparse.Namespace) -> int:
    for task in release(rasci):
        print(f"released {task}")
    return 0


def choices(raw: list[str] | None, recommended: str | None, check: str) -> list[dict]:
    """Args:
        raw: the --option values, each "<label>=<description>" or "<label>".
        recommended: the --recommended label, or None.
        check: the row's --check kind.

    Returns:
        [{"label", "description"}] in the given order; [] for another check.
        Exits 2 when options or a pick come with another check than
        decision, when a decision holds fewer than OPTION_FLOOR or more than
        OPTION_LIMIT options, repeats a label, holds an empty, multi-line or
        longer than LABEL_LIMIT label, or when --recommended names no option.
    """
    if check != "decision":
        if raw or recommended:
            fail("--option and --recommended are only for --check decision")
        return []
    if not OPTION_FLOOR <= len(raw or []) <= OPTION_LIMIT:
        fail(f"--check decision needs {OPTION_FLOOR} to {OPTION_LIMIT} --option values, as an AskUserQuestion offers")
    options = []
    for text in raw:
        label, _, description = text.partition("=")
        label = label.strip()
        if not label or not label.isprintable() or len(label) > LABEL_LIMIT:
            fail(f"--option {text!r} needs a label of one line and at most {LABEL_LIMIT} characters before the =")
        options.append({"label": label, "description": " ".join(description.split())})
    labels = [option["label"] for option in options]
    if len(set(labels)) != len(labels):
        fail("--option labels must be distinct")
    if recommended and recommended not in labels:
        fail(f"--recommended {recommended!r} names none of {', '.join(labels)}")
    return options


def twin_of(tasks: dict, task: str, directory: str, command: str, sid: str) -> str | None:
    """Args:
        sid: the adding session; its own rows never count, since one agent
            may record the same command for two steps on purpose.

    Returns:
        The first other open operator row of another session holding the
        same directory and command, None without one.
    """
    return next((
        other for other, entry in sorted(tasks.items())
        if other != task and other.startswith(PREFIX) and entry.get("status") in OPEN
        and (entry.get("workdir"), entry.get("title")) == (directory, command)
        and sid not in sessions_of(entry).values()
    ), None)


def sessions_of(entry: dict) -> dict:
    sessions = entry.get("sessions")
    return sessions if isinstance(sessions, dict) else {}


def join(rasci: ModuleType, entry: dict, party: str, sid: str) -> None:
    roles = entry.get("roles", {})
    entry["roles"] = {**roles, party: rasci.staffing.letters_of(roles.get(party, ""), "A")}
    entry["sessions"] = {**sessions_of(entry), party: sid}


def pins_of(command: str, specs: list[str], check: str, directory: str) -> list[tuple[str, str]]:
    """Args:
        specs: the --pin values, <abs path>=<sha256> each.
        directory: the row's --dir.

    Returns:
        The (path, sha256) pairs, once each path is a word of command, one
        simple command, and holds those bytes now, and every script of command
        this process may change is among them; fails otherwise.
    """
    pins = module("kvb_operator_pins", PINS)
    changeable = [] if check == "decision" else pins.changeable_scripts(command, directory)
    if not specs and not changeable:
        return []
    if check == "decision" or not pins.simple(command):
        why = f"; {changeable[0]} is a script this sandbox can change, so the row must pin it" if changeable else ""
        fail(f"--pin needs a command that is one simple command, no pipe, list or redirection{why}")
    words = {os.path.expanduser(word) for word in shlex.split(command)}
    found = []
    for spec in specs:
        try:
            path, digest = pins.spec_of(spec)
            pins.read_pinned(path, digest)
        except pins.Refused as refusal:
            fail(str(refusal))
        if path not in words:
            fail(f"--pin {path} is no word of the command")
        found.append((path, digest))
    held = {path for path, _ in found}
    missing = [
        f"{path} is a script this sandbox can change: add --pin {path}={hashlib.sha256(Path(path).read_bytes()).hexdigest()}"
        + ("" if path in words else f" and write it as {path} in --command")
        for path in changeable if path not in held
    ]
    if missing:
        fail("; ".join(missing))
    return found


def kinds_of(watch: ModuleType, kind: str) -> dict:
    """Returns:
        The config of watch, {} for one nobody can use, which stderr tells
        with the kind it leaves unchecked.
    """
    try:
        cfg = watch.load_config()
    except (OSError, ValueError) as error:
        print(f"operator: --kind {kind} is not checked, {watch.CONFIG} is unusable: {error}; fix it before this row runs", file=sys.stderr)
        return {}
    return cfg if isinstance(cfg, dict) else {}


def queue_kind_of(command: str, directory: str, kind: str | None, exempt: bool) -> str | None:
    """Args:
        command: the row's command as stored, pins wrapped.
        directory: the directory it runs in.
        kind: the --kind value, None without it.
        exempt: a decision or terminal row, which the hub runner never runs.

    Returns:
        The queue kind the hub runner holds the row under: watch.LIGHT_KIND
        when watch.light() or HUBROWS.approval_steps() (requirement 287)
        accepts the command, else kind; None for an exempt row without
        --kind. Fails for any other row without --kind, a kind that is no
        word, a light kind for a heavy command, a kind slot_need_gb lacks.
    """
    if exempt and kind is None:
        return None
    watch = module("kvb_operator_watch", WATCH)
    if not exempt and (watch.light(command, directory) or HUBROWS.approval_steps(command, watch)):
        return watch.LIGHT_KIND
    if kind is None:
        fail(f"--kind is required: watch.light() does not accept {command!r} as a light run, so name the kvb-org-queue kind the hub runner holds it under, such as --kind {HUBROWS.OPERATOR_KIND}")
    if not NAME.fullmatch(kind):
        fail(f"--kind {visible(kind, '')!r} is no queue kind")
    cfg = kinds_of(watch, kind)
    if kind in HUBROWS.light_kinds(cfg, watch.LIGHT_KIND):
        fail(f"--kind {kind} is a light kind, which watch.light() refuses for {command!r}; name a heavy kind such as {HUBROWS.OPERATOR_KIND}")
    if isinstance(slots := cfg.get("slot_need_gb"), dict) and kind not in slots:
        fail(f"--kind {kind} is no key of slot_need_gb in {watch.CONFIG}; use one of {', '.join(sorted(slots))}")
    return kind


def need_of(stated: str | None, held: bool) -> int | None:
    """Args:
        stated: the --need-gb value, None without it.
        held: whether the hub runner holds the row in the queue.

    Returns:
        It in GB, None without it; fails for a row nothing holds and for all
        but a whole number of at most six digits, which the hub and the page
        write alike.
    """
    if stated is None:
        return None
    if not held:
        fail("--need-gb needs a row the hub runner holds in the queue: no decision, --script or terminal row")
    if not WHOLE.fullmatch(stated):
        fail(f"--need-gb {visible(stated, '')!r} is no whole number of GB from 0 to 999999")
    return int(stated)


def recorded_repo() -> Path | None:
    try:
        return Path(json.loads(SOURCE.read_text(encoding="utf-8"))["repo"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def repo_scripts() -> tuple[ModuleType, dict] | None:
    """Returns:
        The opscripts module and the repository manifest: in the hub its
        read-only mounts (SCRIPTS_REPO and the hub client of SCRIPTS_CLIENT),
        else the skills repository this file runs from, else the one `make
        orchestrator-install` recorded in its source.json; None when none
        holds operator-scripts/ and orchestrator/client/opscripts.py.
    """
    if os.environ.get(SCRIPTS_REPO) and os.environ.get(SCRIPTS_CLIENT):
        pairs = [(Path(os.environ[SCRIPTS_REPO]), Path(os.environ[SCRIPTS_CLIENT]) / "opscripts.py")]
    else:
        pairs = [(repo / "operator-scripts", repo / "orchestrator" / "client" / "opscripts.py") for repo in (SKILLS.parent, recorded_repo()) if repo is not None]
    found = next(((folder, library) for folder, library in pairs if (folder / "manifest.json").is_file() and library.is_file()), None)
    if found is None:
        return None
    folder, library = found
    ops = module("kvb_operator_opscripts", library)
    try:
        return ops, ops.load(ops.read_regular(folder / "manifest.json"))
    except ops.Refused:
        return None


def script_row(name: str, specs: list[str]) -> dict:
    """Args:
        name: the --script value.
        specs: the --param values, KEY=VALUE each.

    Returns:
        title, the command the runner runs from INSTALLED_SCRIPTS and the
        card signs; script; params; description. The entry of the installed
        manifest, read from SCRIPTS_DIR when set (the hub's read-only
        mount), wins over the repository's; fails for a name neither knows,
        a repeated key or params outside the schema. Whether the script is
        installed the hub judges at every read of the row.
    """
    found = repo_scripts()
    if found is None:
        fail("--script needs the skills repository's operator-scripts/; run make orchestrator-install from it")
    ops, known = found
    try:
        installed = ops.read_manifest(Path(os.environ.get(SCRIPTS_DIR) or INSTALLED_SCRIPTS))
    except ops.Refused:
        installed = {}
    script = installed.get(name) or known.get(name)
    if script is None:
        fail(f"--script {name!r} is unknown; known: {', '.join(sorted({*known, *installed}))}")
    given: dict[str, str] = {}
    for spec in specs:
        key, sep, value = spec.partition("=")
        if not sep or key in given:
            fail(f"--param {spec!r} needs KEY=VALUE, each key once")
        given[key] = value
    try:
        values = ops.checked(script, given)
    except ops.Refused as refusal:
        fail(str(refusal))
    return {"title": ops.shown(script, INSTALLED_SCRIPTS, values), "script": script.name, "params": given, "description": script.description}


def covering(command: str) -> str | None:
    """Returns:
        The manifest script whose file, also with dashes for underscores,
        command names, which then must be added with --script; None.
    """
    found = repo_scripts()
    for script in found[1].values() if found else ():
        for spelled in {script.file, script.file.replace("_", "-")}:
            if re.search(rf"(?<![\w-]){re.escape(spelled)}(?![\w.-])", command):
                return script.name
    return None


def refuse(words: str | None, subject: str) -> None:
    if words:
        fail(f"{subject} {words}")


def checked_words(args: argparse.Namespace) -> tuple[str, str]:
    """Args:
        args: the add arguments, its --dir and --check already checked.

    Returns:
        The stripped command and the reason of the row, its lines and an
        indent of two spaces or a tab kept as two spaces, the spaces inside
        them single; ends the run for an empty text, an unprintable command
        and a session id of no shape.
    """
    command = args.command.strip()
    reason = "\n".join((INDENT * line.expandtabs().startswith(INDENT) + " ".join(line.split())).rstrip() for line in args.reason.strip().splitlines())
    if not command or not reason:
        fail("--command and --reason must not be empty")
    if args.sid is not None and not NAME.fullmatch(args.sid):
        fail(f"--sid {visible(args.sid, '')!r} is no session id")
    if not command.isprintable():
        fail(f"--command {visible(command, '')!r} holds a control character; record one line")
    return command, reason


def checked_runnable(command: str, args: argparse.Namespace, scripted: dict | None) -> None:
    """Args:
        command: the row's command.
        args: the add arguments.
        scripted: the script row of --script, None for --command.

    Returns:
        Nothing; ends the run for a pipeline or command that cannot run,
        and for an approval.py commit no handover marker names.
    """
    if not (args.check == "decision" or scripted):
        refuse(pipeline_problem(command), f"--command {command!r}")
        refused = unrunnable(command, args.dir)
        if refused:
            fail(f"--command {command!r} {refused}; write the real command, or ask the step as --check decision with {OPTION_FLOOR} to {OPTION_LIMIT} --option answers")
    refuse(HANDING.commit_refusal(command, args.handover), f"--command {command!r}")


def tried(command: str, directory: str, attended: bool, gated: bool = False) -> NamedTuple:
    """Returns:
        trial.tried() of the row: why it must not run, None to go on, and
        what could not be tried (requirement 455).
    """
    watch = module("kvb_operator_watch", WATCH)
    commands: list[list[str]] = []
    with contextlib.suppress(ValueError):
        commands.extend(simple_commands(watch, command))
    return TRIAL.tried(TRIAL.Row(command, directory, commands, attended, gated), watch, module("kvb_operator_pins", PINS))


def first_try(adding: Adding, args: argparse.Namespace, gate: dict | None) -> str:
    """Args:
        adding: the row; a --script row is checked by its start.
        args: the add arguments, whose --command the refusal names.
        gate: gate_of(args).

    Returns:
        What the row says about itself behind its reason: what could not be
        tried, empty for nothing, for a decision, a --script row and a row
        the hub adds, whose container holds neither the programs nor the
        files of the host; ends the run for a row that would fail.
    """
    if adding.scripted or args.check == "decision" or os.environ.get(ADDED_BY) == "hub":
        return ""
    found = tried(adding.command, args.dir, adding.terminal, bool(gate or args.after))
    refuse(found.refusal, f"--command {args.command!r}")
    for why in found.untried:
        print(f"operator: not tried: {why}; check it by hand", file=sys.stderr)
    return f" [not tried: {'; '.join(found.untried)}]" if found.untried else ""


def need_field(need: int | None) -> dict[str, int]:
    return {} if need is None else {HUBROWS.NEED: need}


def need_kept(need: int | None, twin: dict) -> str:
    """Args:
        need: need_of() of the row that joins, None without one.
        twin: the row it joins.

    Returns:
        That the row keeps the need it states, "" when the joining one
        states no other.
    """
    held = twin.get(HUBROWS.NEED)
    if need is None or need == held:
        return ""
    return f"; --need-gb {need} is not taken, the row states {'no need' if held is None else f'{held} GB'}"


class Adding(NamedTuple):
    """Args:
        command: as the row keeps it, its pins wrapped in.
        reason: what it is for.
        scripted: script_row() of --script, None without it.
        pinned: pins_of() the command.
        options: the choices of a decision.
        terminal: whether only a terminal can run it.
        kind: its queue kind, None for a row the hub runner never holds.
        need: the stated GB of disk, None without --need-gb.
    """

    command: str
    reason: str
    scripted: dict | None
    pinned: list[tuple[str, str]]
    options: list[dict]
    terminal: bool
    kind: str | None
    need: int | None


def check_commanded(args: argparse.Namespace) -> None:
    """Ends the call when a row without --script lacks a word or runs an operator script itself."""
    missing = [flag for flag, value in (("--dir", args.dir), ("--reason", args.reason), ("--check", args.check)) if value is None]
    if missing:
        fail(f"{', '.join(missing)} required with --command")
    if args.param:
        fail("--param needs --script")
    args.command = TRIAL.LINES.spelled(args.command)
    covered = covering(args.command)
    if covered:
        fail(f"--command {args.command!r} runs the operator script {covered}; add it with --script {covered} --param KEY=VALUE")


def scripted_of(args: argparse.Namespace) -> dict:
    """Returns:
        script_row() of --script, which fills the words args left out.
    """
    scripted = script_row(args.script, args.param or [])
    if args.pin or args.cli:
        fail("--script takes no --pin or --cli: the hub runner checks the installed script's sha256 and runs it with your passkey")
    args.dir, args.check, args.command = args.dir or "/", args.check or "manual", scripted["title"]
    args.reason = args.reason or scripted["description"]
    return scripted


def check_places(args: argparse.Namespace) -> None:
    for error in (path_problem(args.dir, "--dir"), problem(args.check)):
        if error:
            fail(error)


def wrapped(command: str, pinned: list[tuple[str, str]]) -> str:
    """Returns:
        command behind the check of its pins, as it is without any.
    """
    if not pinned:
        return command
    return module("kvb_operator_pins", PINS).wrapped(command, pinned, str(Path(shutil.which("python3") or sys.executable).resolve()))


def by_hand(args: argparse.Namespace, command: str, pinned: list[tuple[str, str]]) -> bool:
    """Returns:
        Whether only a terminal of the operator can run command.
    """
    return bool(args.cli or needs_terminal(command, *module("kvb_operator_pins", PINS).shell_texts(pinned)))


def adding_of(args: argparse.Namespace) -> Adding:
    """Returns:
        What the row of these args holds; a wrong one ends the call.
    """
    scripted = None if args.script is None else scripted_of(args)
    if scripted is None:
        check_commanded(args)
    check_places(args)
    command, reason = checked_words(args)
    checked_runnable(command, args, scripted)
    pinned = [] if scripted else pins_of(command, args.pin or [], args.check, args.dir)
    command, options = wrapped(command, pinned), choices(args.option, args.recommended, args.check)
    decision = args.check == "decision"
    plain = scripted is None and not decision
    terminal = plain and by_hand(args, command, pinned)
    kind = None if scripted else queue_kind_of(command, args.dir, args.kind, decision or terminal)
    return Adding(command, reason, scripted, pinned, options, terminal, kind, need_of(args.need_gb, plain and not terminal))


def after_of(rasci: ModuleType, args: argparse.Namespace, tasks: dict[str, dict], task: str) -> dict[str, str]:
    """Returns:
        The part of the gate --after names, {} without it.
    """
    if not args.after:
        return {}
    after = task_of(rasci, args.after)
    if after not in tasks or after == task:
        fail(f"--after {args.after!r} names no other operator row")
    return {"after": after}


def row_of(tasks: dict[str, dict], task: str) -> dict:
    """Returns:
        The entry of task without what an adding before left in it, new ones
        behind every other row.
    """
    # Trip-wire: the register is dumped with sort_keys, so insertion order needs its own field.
    seq = max((e.get("seq", 0) for t, e in tasks.items() if t.startswith(PREFIX)), default=0) + 1
    entry = tasks.setdefault(task, {})
    entry.setdefault("seq", seq)
    for name in LEFT:
        entry.pop(name, None)
    return entry


def fill(entry: dict, adding: Adding, args: argparse.Namespace) -> None:
    entry.update(title=adding.command, workdir=args.dir, description=adding.reason, check=args.check, adding=secrets.token_hex(8))
    entry.update(**HANDING.marker(args.handover), **need_field(adding.need))
    if adding.scripted:
        entry.update(script=adding.scripted["script"], params=adding.scripted["params"])
    if adding.pinned:
        entry["pins"] = dict(adding.pinned)
    if adding.terminal:
        entry["terminal"] = True
    if adding.kind is not None:
        entry["queue_kind"] = adding.kind
    if adding.options:
        entry.update(options=adding.options, recommended=args.recommended or "")


def staff(rasci: ModuleType, entry: dict, party: str, sid: str) -> None:
    """Makes the operator run the row and party answer for it, whoever else has a part in it."""
    roles = {p: v.replace("A", "") for p, v in entry.get("roles", {}).items()}
    roles[rasci.OPERATOR] = rasci.staffing.letters_of(roles.get(rasci.OPERATOR, ""), "R")
    roles[party] = rasci.staffing.letters_of(roles.get(party, ""), "A")
    entry["roles"] = {p: v for p, v in roles.items() if v}
    entry["sessions"] = {party: sid}


def cmd_add(rasci: ModuleType, args: argparse.Namespace) -> int:
    task = task_of(rasci, args.slug)
    adding, now = adding_of(args), time.time()
    gate = gate_of(args, now)
    adding = adding._replace(reason=adding.reason + first_try(adding, args, gate))
    if args.dry_run:
        refuse(HANDING.foreign_refusal(rasci.load().get(task), adding.command, args.dir, args.handover, CLOSED), task)
        print(f"valid {task}")
        return 0
    council = module("council", rasci.COUNCIL)
    caller, _ = council.caller(args.session)
    party = council.live_sessions().get(caller) or caller
    sid = args.sid or caller
    with rasci.database() as tasks:
        gate.update(after_of(rasci, args, tasks, task))
        refuse(HANDING.foreign_refusal(tasks.get(task), adding.command, args.dir, args.handover, CLOSED), task)
        twin = twin_of(tasks, task, args.dir, adding.command, sid) if HANDING.joinable(gate, args.handover) else None
        if twin is not None:
            join(rasci, tasks[twin], party, sid)
            print(f"joined {twin}: it holds the same command in the same directory{need_kept(adding.need, tasks[twin])}")
            return 0
        entry = row_of(tasks, task)
        fill(entry, adding, args)
        if gate:
            entry["gate"] = gate
            judged(entry, *gate_state(entry, tasks, now), now)
        staff(rasci, entry, party, sid)
        rasci.apply_status(entry, "queued")
    print(f"added {task}")
    return 0


def open_rows(rasci: ModuleType, caller: str | None) -> list[dict]:
    """Args:
        caller: the session left out of the messages for rows whose check
            passes, None for the operator.

    Returns:
        The open operator rows in list order, once release() ran and the
        passing ones are set done, then the rows a failed run stopped
        (172), which stay listed until added again, done or dismissed; a
        waiting, missed or failed row is never set done or run and carries
        its `waits` words, a failed one also `failed`.
    """
    release(rasci)
    rows = {
        task: row for task, row in rasci.merged(include_done=False).items()
        if task.startswith(PREFIX) and row["status"] in OPEN
    }
    rows.update({task: row for task, row in rasci.load().items() if task.startswith(PREFIX) and stopped_failed(row)})
    checks = {task: row.get("check") or "manual" for task, row in rows.items()}
    held = {task for task, row in rows.items() if row.get("waits") or row.get("missed") or stopped_failed(row)}
    finished = {task for task, check in checks.items() if task not in held and not problem(check) and passed(check)}
    closed = {}
    if finished:
        with rasci.database() as tasks:
            for task in finished:
                entry = tasks.get(task)
                if entry and entry.get("check") == checks[task] and entry.get("status") in OPEN:
                    rasci.apply_status(entry, "done")
                    closed[task] = accountable(rasci, entry)
    for task, holders in sorted(closed.items()):
        agents = addressees(holders, caller)
        if agents:
            text = f"{visible(task, '')} done: check passed ({visible(checks[task], '')})"
            print(f"operator: {visible(task, '')} done" + reported(agents, text), file=sys.stderr)

    def rank(task: str) -> tuple:
        kind = "manual" if problem(checks[task]) else checks[task].partition(":")[0]
        first = COMMIT.search(rows[task].get("title") or "")
        return (0 if first else 1 + KINDS.index(kind), rows[task].get("seq", 0), task)

    order = sorted(rows.keys() - finished, key=rank)
    cli = module("kvb_operator_climark", CLIMARK)
    return [
        {
            "task": task,
            "directory": rows[task].get("workdir"),
            "command": rows[task].get("title"),
            "why": rows[task].get("description"),
            "check": checks[task],
            "waits": failure_of(task, rows[task]) if stopped_failed(rows[task]) else rows[task].get("waits") or "",
            "failed": stopped_failed(rows[task]),
            "hub": cli.hub_minutes(rows[task]),
            "script": rows[task].get("script") or "",
            "adding": rows[task].get("adding"),
        }
        for task in order
    ]


def failure_of(task: str, row: dict) -> str:
    failed = row["failed"]
    where = f"; output: {failed['where']}" if failed.get("where") else ""
    slug = task.removeprefix(PREFIX)
    return visible(f"FAILED with {failed.get('why')}{where}; add it again with operator.py add {slug}, or operator.py dismiss {slug}", "")


def cmd_list(rasci: ModuleType, args: argparse.Namespace) -> int:
    listed = open_rows(rasci, os.environ.get("CLAUDE_CODE_SESSION_ID") or args.session)
    if args.json:
        print(json.dumps(listed, indent=1))
        return 0
    if not listed:
        print("operator: nothing open")
        return 0
    first: dict[tuple, dict] = {}
    for row in listed:
        first.setdefault((row["directory"], row["command"]), row)
    listed = list(first.values())
    steps = [(number, row) for number, row in enumerate(listed, 1) if runnable(row)]
    numbered = {number for number, _ in steps}
    print(HEADER)
    print("|---|---|---|---|---|")
    for number, row in enumerate(listed, 1):
        command = f"step {number}" if number in numbered else row["command"] or "-"
        note = row.get("waits") or (in_hub(row["hub"]) if row.get("hub") is not None else "")
        values = (number, row["directory"] or "-", command, row["why"] or "-", f"{row['check']} ({note})" if note else row["check"])
        print("| " + " | ".join(cell(v) for v in values) + " |")
    for number, row in steps:
        print()
        print(f"{number}. {visible(row['task'], '')}")
        print("```bash")
        print(f"cd {shlex.quote(visible(row['directory'], ''))}")
        print(visible(row["command"], ""))
        print("```")
    if steps:
        print()
        print("Every step with preview and yes/skip:")
        print("```bash")
        print(f"python3 {shlex.quote(str(Path(__file__).resolve()))} run")
        print("```")
    return 0


def runnable(row: dict) -> bool:
    return (
        not row.get("waits") and not row.get("script") and row.get("hub") is None and bool(row["directory"] and row["command"]) and row["command"].isprintable() and row["check"] != "decision"
        and not unrunnable(row["command"], row["directory"])
    )


def in_hub(minutes: int) -> str:
    return module("kvb_operator_climark", CLIMARK).hub_words(minutes)

def visible(text: str, keep: str) -> str:
    return "".join(c if c.isprintable() or c in keep else c.encode("unicode_escape").decode() for c in text)


def painted(text: str, style: str) -> str:
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR"):
        return f"{STYLES[style]}{text}{RESET}"
    return text


def columns() -> int | None:
    return shutil.get_terminal_size().columns if sys.stdout.isatty() else None


def field(label: str, value: str, style: str | None = None) -> str:
    """Returns:
        The label in the label column, then the value; on a terminal the value
        wraps to its width, each further line indented under the value.
    """
    room = columns()
    lines = (textwrap.wrap(value, max(room - len(INDENT) - LABEL, 20), break_on_hyphens=False) if room else [value]) or [""]
    styled = [painted(line, style) if style else line for line in lines]
    return "\n".join(f"{INDENT}{painted(label.ljust(LABEL), 'label') if not n else ' ' * LABEL}{line}" for n, line in enumerate(styled))


def headline(title: str) -> str:
    return painted(f"── {title} {'─' * max((columns() or 80) - len(title) - 4, 4)}", "head")


def queue_table(listing: str) -> str:
    rows = [line.split("\t") for line in listing.splitlines() if line]
    if not rows or not set(QUEUE_COLUMNS) <= set(rows[0]):
        return "".join(f"{OUTPUT}{line}\n" for line in listing.splitlines())
    picked = [[row[rows[0].index(name)] if rows[0].index(name) < len(row) else "" for name in QUEUE_COLUMNS] for row in rows]
    widths = [max(len(row[n]) for row in picked) for n in range(len(QUEUE_COLUMNS))]
    return "".join(OUTPUT + "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() + "\n" for row in picked)


def git_tree(directory: str) -> bool:
    try:
        return subprocess.run(
            [*GIT, "rev-parse", "--is-inside-work-tree"], cwd=directory, env=git_env(), capture_output=True, check=False
        ).returncode == 0
    except OSError:
        return False


def filtered(directory: str) -> bool:
    try:
        found = subprocess.run(
            [*GIT, "config", "--show-scope", "--name-only", "--get-regexp", r"^filter\."],
            cwd=directory, env=git_env(), capture_output=True, text=True, check=False,
        )
    except OSError:
        return False
    if found.returncode not in CONFIG_ANSWERS:
        return True
    return any(line.partition("\t")[0] not in TRUSTED_SCOPES for line in found.stdout.splitlines())


def evidence(check: str, directory: str, full: bool) -> list[tuple[list[str], str]]:
    kind, _, arg = check.partition(":")
    if kind == "pushed":
        if full:
            return [([*DIFF, "@{u}..HEAD"], arg)]
        return [([*GIT, "log", "--oneline", "@{u}..HEAD"], arg), ([*DIFF, "--stat", "@{u}..HEAD"], arg)]
    if kind == "installed":
        source, _, target = arg.partition("=")
        return [(["diff", "-ru" if full else "-rq", "--exclude=__pycache__", target, source], directory)]
    if kind == "absent":
        return [(["ls", "-la" if full else "-ld", "--", arg], directory)]
    if kind == "manual" and git_tree(directory) and not filtered(directory):
        if full:
            return [([*DIFF, "HEAD"], directory)]
        return [([*GIT, "log", "-1", "--oneline"], directory), ([*GIT, "status", "--short", "--ignore-submodules=all"], directory)]
    return []


def show(commands: list[tuple[list[str], str]]) -> None:
    print(flush=True)
    if not commands:
        print(f"{INDENT}(nothing to compare)", flush=True)
    for argv, cwd in commands:
        print(INDENT + painted(f"$ {visible(shlex.join(argv), '')}", "preview"), flush=True)
        try:
            done = subprocess.run(
                argv, cwd=cwd, env=git_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", check=False
            )
        except OSError as error:
            print(f"{OUTPUT}{visible(str(error), '')}", flush=True)
            continue
        for line in done.stdout.splitlines():
            print(f"{OUTPUT}{visible(line, chr(9))}", flush=True)
    print(flush=True)


def ask(holdable: bool, read: Callable[[str], str | None]) -> str:
    options = ["[y]es", *(["[h]old in the queue"] if holdable else []), "[s]kip", "[c]ancel", "[d]iff", "[q]uit"]
    choices = tuple(option[1] for option in options)
    prompt = f"Run it? {' / '.join(options)}: "
    while True:
        answer = read(prompt)
        if answer is None:
            return "q"
        if answer.strip().lower() in choices:
            return answer.strip().lower()


def whole_characters(read: Callable[[str], str | None]) -> Callable[[str], str | None]:
    """Returns:
        read with IUTF8 set on a terminal stdin while it waits for a line and
        the previous terminal mode restored afterwards.
    """
    def reading(prompt: str) -> str | None:
        if not sys.stdin.isatty():
            return read(prompt)
        mode = termios.tcgetattr(sys.stdin.fileno())
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, [mode[0] | IUTF8, *mode[1:]])
        try:
            return read(prompt)
        finally:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, mode)
    return reading


@whole_characters
def typed(prompt: str) -> str | None:
    try:
        return input(prompt)
    except EOFError:
        return None


@whole_characters
def timed(prompt: str) -> str | None:
    """Returns:
        One line read unbuffered from stdin, None at its end or when no line
        came within GRANT_SECONDS, so an unanswered grant frees its slot;
        what was typed while the job waited is dropped first.
    """
    if sys.stdin.isatty():
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    print(prompt, end="", flush=True)
    deadline = time.monotonic() + GRANT_SECONDS
    line = b""
    while not line.endswith(b"\n"):
        ready, _, _ = select.select([sys.stdin.fileno()], [], [], max(0.0, deadline - time.monotonic()))
        byte = os.read(sys.stdin.fileno(), 1) if ready else b""
        if not byte:
            print(flush=True)
            return None
        line += byte
    return line.decode(errors="replace")


def simple_commands(watch: ModuleType, text: str) -> Iterator[list[str]]:
    """Args:
        watch: the kvb-org-organize watch module, whose shell reader this uses.
        text: a command line or a shell script.

    Yields:
        The words of every simple command text runs, as watch.heavy() finds
        them: also behind pins.py run and a wrapper inner_start() knows, in
        `sh -c` code and the code handed() finds, in command substitutions
        and in here-documents a shell reads.

    Raises:
        ValueError: on an unbalanced quote.
    """
    marked, heredocs = watch.marked_heredocs(text)
    plain, codes = watch.substituted(watch.uncommented(marked))
    left = [words for words in watch.segments(plain) if words]
    codes += watch.expanded_codes(heredocs) + watch.fed_bodies(left)
    while left:
        words = left.pop(0)
        yield words
        run = watch.program(words)
        at = watch.inner_start(run)
        left += [started for started in (watch.pinned_argv(run), at and run[at:]) if started]
        codes += [watch.inline_code(run) or "", *handed(run)]
    for code in codes:
        yield from simple_commands(watch, code)


def handed(run: list[str]) -> list[str]:
    """Args:
        run: a simple command from its program on.

    Returns:
        The code it has a shell run: the words of eval, the action of trap,
        the -c or --command value of a program in CODE_TAKERS.
    """
    name, args = os.path.basename(run[0]) if run else "", run[1:]
    if name == "eval":
        return [" ".join(args)]
    if name == "trap":
        return [word for word in args if not word.startswith("-")][:1]
    if name not in CODE_TAKERS:
        return []
    return [found[1] or following for word, following in zip(args, [*args[1:], ""], strict=True) if (found := CODE_OPTION.fullmatch(word))]


def holds_asking(text: str, asking: set[str]) -> bool:
    return any(name in asking or PROMPTED.search(default) is not None for name, default in VARIABLE.findall(text))


def asking_variables(texts: list[str]) -> set[str]:
    """Returns:
        The variables texts set to a command PROMPTED names, straight, as
        the default of another variable or through one that holds such a
        command.
    """
    values = [found for text in texts for found in ASSIGNED.findall(text)]
    asking: set[str] = set()
    while more := {name for name, value in values if name not in asking and (PROMPTED.search(value) or holds_asking(value, asking))}:
        asking |= more
    return asking


def prompts(watch: ModuleType, words: list[str], asking: set[str]) -> bool:
    """Args:
        watch: as in simple_commands().
        words: a simple command.
        asking: asking_variables() of the texts it stands in.

    Returns:
        Whether it asks on the terminal: sudo starts it, its program is one
        PROMPTED names or a variable that holds one, or an argument is
        ansible's -K or --ask-become-pass; its other arguments are data.
    """
    run = watch.program(words)
    before = words[: len(words) - len(run)]
    if "sudo" in map(os.path.basename, before) and not LOOKUP.search(" ".join(before)):
        return True
    if not run:
        return False
    named = PROMPTED.match(" ".join([os.path.basename(run[0]), *run[1:]])) is not None
    return named or (VARIABLE.fullmatch(run[0]) is not None and holds_asking(run[0], asking)) or any(BECOME.fullmatch(word) for word in run[1:])


def needs_terminal(*texts: str) -> bool:
    """Args:
        texts: shell text each: a row's command, its pinned shell scripts.

    Returns:
        Whether a command one of them runs asks on the terminal (prompts()),
        `$(command -v sudo)` read as a variable with the default sudo; a
        text with an unbalanced quote counts by the bare words in it.
    """
    watch = module("kvb_operator_watch", WATCH)
    plain = [LOOKED_UP.sub(r"${_:-\1}", text) for text in texts]
    asking = asking_variables(plain)

    def asks(text: str) -> bool:
        try:
            return any(prompts(watch, words, asking) for words in simple_commands(watch, text))
        except ValueError:
            return PROMPTED.search(text) is not None

    return any(asks(text) for text in plain)


def heavy_row(watch: ModuleType, cfg: dict | None, row: dict) -> bool:
    """Returns:
        Whether [h]old can queue the row's command: a heavy job by the
        kvb-org-organize watch config, which holds every queue key and the
        kind operator, and no sudo, whose prompt needs the terminal a queued
        command lacks; prints the memory stage and `queue.py list` for a
        heavy one, its output control characters made visible.
    """
    if cfg is None or not watch.heavy(row["command"], cfg, tuple(cfg["never_block"]), row["directory"]):
        return False
    problem = watch.missing(cfg, (*watch.MEMORY_KEYS, "budget_percent.ram", "budget_percent.cpu", f"slot_need_gb.{HUBROWS.OPERATOR_KIND}"))
    if problem is None and needs_terminal(row["command"]):
        problem = "sudo asks on the terminal, which a queued command lacks"
    if problem is None:
        sample = watch.memory()
        print(field("heavy", f"memory stage {watch.memory_stage(sample, cfg)} ({watch.memory_text(sample)}); the queue:"), flush=True)
    else:
        print(field("heavy", f"{problem}; no [h]old until it does. The queue:"), flush=True)
    listing = subprocess.run([sys.executable, str(QUEUE), "list"], cwd=row["directory"], capture_output=True, text=True, check=False)
    print(queue_table(visible(listing.stdout, "\t\n")) + visible(listing.stderr, "\n"), end="", flush=True)
    return problem is None


def reason_of(read: Callable[[str], str | None]) -> str | None:
    """Returns:
        The operator's reason for a cancel; "" for an empty answer, which
        goes back to the question; None at the end of input.
    """
    answer = read("Why cancel? The reason goes to the agent that added the row (empty: back): ")
    return None if answer is None else " ".join(answer.split())


def decide(row: dict, holdable: bool, read: Callable[[str], str | None]) -> tuple[str, str | None]:
    """Returns:
        The answer and, for a cancel, its reason (None at the end of input).
    """
    while True:
        answer = review(row, holdable, read)
        if answer != "c":
            return answer, None
        reason = reason_of(read)
        if reason != "":
            return answer, reason


def accountable(rasci: ModuleType, entry: dict) -> list[tuple[str, str | None]]:
    """Returns:
        Every party but Operator holding A on the register entry, with the
        session id `add` stored for it, None on a row from before that.
    """
    sessions = entry.get("sessions") if isinstance(entry.get("sessions"), dict) else {}
    found = []
    for party, letters in sorted(entry.get("roles", {}).items()):
        sid = sessions.get(party)
        if "A" in letters and party != rasci.OPERATOR:
            found.append((party, sid if isinstance(sid, str) else None))
    return found


def addressees(holders: list[tuple[str, str | None]], caller: str | None) -> list[tuple[str, str | None]]:
    """Args:
        holders: the parties holding A and their stored session ids.
        caller: the session running this script, None for the operator.

    Returns:
        Each holder's address as stored when the row was added, the name for
        --to and the session id, without the caller's own parts: a holder
        whose session is the caller is left out, a party name that is the
        caller's current name gives way to the session id as the --to label.
    """
    live = module("council", COUNCIL).live_sessions()
    me = {caller, live.get(caller) or caller} if caller else set()
    return sorted((sid if party in me else party, sid) for party, sid in holders if sid not in me and (sid or party not in me))


def as_operator() -> dict[str, str]:
    """Returns:
        This script's environment without CLAUDE_CODE_SESSION_ID, for the
        children that act as Operator.
    """
    return {key: value for key, value in os.environ.items() if key != "CLAUDE_CODE_SESSION_ID"}


def radioed(command: list[str], text: str) -> list[str]:
    """Args:
        command: the radio's command and options.

    Returns:
        What the radio printed for each of its untrusted.parts() of text.

    Raises:
        OSError: the radio did not start or failed on a part; the parts before it went out.
    """
    lines = []
    for part in module("kvb_operator_untrusted", RADIO.with_name("untrusted.py")).parts(text):
        sent = subprocess.run([sys.executable, str(RADIO), *command, f"--session={HOLD_SESSION}", "--", part], capture_output=True, text=True, env=as_operator(), check=False)
        if sent.returncode != 0:
            raise OSError(sent.stderr.strip())
        lines += sent.stdout.splitlines()
    return lines


def sent_as(name: str, sid: str | None, channel: str, once_since: float | None) -> list[str]:
    """Args:
        name, sid, channel, once_since: as sent_to() takes them.

    Returns:
        The radio's command and options for it.
    """
    once = [] if once_since is None else [f"--once-since={once_since!r}"]
    if channel == "post":
        return ["post", f"--to={name}", *once]
    return ["send", channel, f"--to={name}", *([f"--sid={sid}"] if sid else []), *once]


def sent_to(name: str, sid: str | None, text: str, channel: str, once_since: float | None) -> str:
    """Args:
        channel: call (at once) or post (read at the agent's turn end).
        once_since: as the radio's --once-since takes it, None to send in any case.

    Returns:
        How text, in the radio's untrusted.parts(), went from Operator over the radio: `<name> as a call` or `as a post`,
        or `<name> queued as a call;` and the radio's wake lines, each once, when no listener takes it; `<name> before`
        when once_since kept every part back.

    Raises:
        OSError: as radioed() raises it.
    """
    lines = radioed(sent_as(name, sid, channel, once_since), text)
    if lines and all(line.startswith(BEFORE) for line in lines):
        return f"{visible(name, '')} before"
    how = next((found[1] for found in map(SENT.match, lines) if found), "post")
    wakes = [visible(line, "") for line in dict.fromkeys(lines) if line.startswith(WAKE)]
    if how == "call" and wakes:
        return f"{visible(name, '')} queued as a call; " + "; ".join(wakes)
    return f"{visible(name, '')} as a {how}"


def told(agents: list[tuple[str, str | None]], text: str, what: str, channel: str, once_since: float | None) -> str:
    """Args:
        agents: each agent's name and stored session id, None on a row from
            before that field.
        channel: call, post or off; off sends nothing, the row keeps its code;
            post becomes a call for an agent whose session add stored, since
            that agent waits on the row (205, card 49dde1bf97e342bf).
        once_since: as sent_to() takes it.

    Returns:
        How text went to the agents, named as what.
    """
    if not agents:
        return "no agent holds A, so nothing was sent"
    if channel == "off":
        return f"{what} stays on the row only, agent feedback is off"
    ways, errors = [], []
    for name, sid in agents:
        try:
            ways.append(sent_to(name, sid, text, "call" if channel == "post" and sid else channel, once_since))
        except OSError as error:
            errors.append(f"the message to {visible(name, '')} failed: {visible(str(error), '')}")
    return "; ".join(([f"{what} went to {', '.join(ways)}"] if ways else []) + errors)


def reported(agents: list[tuple[str, str | None]], text: str, channel: str = "call") -> str:
    """Returns:
        "; " and how text went to the agents, or "" when there is none.
    """
    return f"; {told(agents, text, 'the result', channel, None)}" if agents else ""


def feedback_of(outcome: str, row: dict, code: int | None, note: str, full: str, content: str | None = None) -> tuple[str, str]:
    """Args:
        content: overrides the setting's content; None keeps it.

    Returns:
        (text, channel) of the outcome's message per the operator's feedback
        settings (205): the short line or full, and call, post or off; a
        refused row follows the settings of a failure.
    """
    found = feedback().settings()["failure" if outcome == "refused" else outcome]
    slug = visible(row["task"].removeprefix(PREFIX), "")
    texts = feedback().Message(visible(note, ""), full, content or found["content"])
    return feedback().line(outcome, slug, code, texts), found["channel"]


def feedback() -> ModuleType:
    return module("feedback", FEEDBACK)


def finish(rasci: ModuleType, entry: dict) -> None:
    rasci.apply_status(entry, "done")
    entry.pop("failed", None)
    entry.pop("cancelled", None)


def settle(rasci: ModuleType, row: dict, status: str | None, fields: dict, statuses: tuple[str, ...]) -> list[tuple[str, str | None]] | None:
    """Args:
        status: the status the row gets, None to keep it.
        fields: the keys the row gets besides.
        statuses: the statuses the row may have to be settled.

    Returns:
        The agents holding A on the row once the row as shown is settled;
        None when it changed, was added again or left statuses since it was
        shown, which leaves it as it is.
    """
    with rasci.database() as tasks:
        entry = tasks.get(row["task"])
        shown = (row["command"], row["directory"], row["check"])
        if not entry or entry.get("status") not in statuses or (entry.get("title"), entry.get("workdir"), entry.get("check") or "manual") != shown:
            return None
        if row.get("adding") and entry.get("adding") != row["adding"]:
            return None
        entry.pop("refused", None)
        if status == "done":
            finish(rasci, entry)
        elif status:
            rasci.apply_status(entry, status)
        entry.update(fields)
        holders = accountable(rasci, entry)
    return addressees(holders, None)


def holds(row: dict) -> bool:
    """Returns:
        Whether the row's check passes here; manual and an unreadable check
        pass at once.
    """
    check = "manual" if problem(row["check"]) else row["check"]
    return check == "manual" or passed(check)


def succeeded(rasci: ModuleType, row: dict, hub: bool, complete: bool) -> str:
    """Args:
        hub: the hub's report: the row closes from every status but done;
            else only while open.
        complete: whether its check passed where the command ran.

    Returns:
        What an exit 0 did: the row as shown set done, or kept open while
        its check does not pass, the agents holding A called either way; a
        row changed or closed since it was shown stays as it is and nobody
        is told.
    """
    name = visible(row["task"], "")
    check = "manual" if problem(row["check"]) else row["check"]
    statuses = tuple(status for status in rasci.STATUSES if status != "done") if hub else OPEN
    agents = settle(rasci, row, "done" if complete else None, {"code": 0}, statuses)
    if agents is None:
        return f"ran {name}; it changed or closed meanwhile and stays as it is"
    if complete:
        return f"done {name}" + reported(agents, *feedback_of("success", row, 0, "", f"Operator ran {name}: done, exit 0"))
    pending = f"{visible(check, '')} does not pass yet; the row stays open"
    text, channel = feedback_of("success", row, 0, pending, f"Operator ran {name}; exit 0, but {pending}")
    return f"ran {name}, but {pending}" + reported(agents, text if text.endswith(pending) else f"{text}; {pending}", channel)


def shown_as(row: dict) -> str:
    return f"{visible(row['task'], '')} ({visible(row['command'], '')} in {visible(row['directory'], '')})"


def cancel(rasci: ModuleType, row: dict, reason: str, noted: bool = False) -> str:
    """Args:
        noted: the hub's 📝 reject (205): the reason stays on the row and
            the agent gets the code alone.

    Returns:
        What happened: the row as shown set stopped with its reason, and the
        reason called to every agent holding A on it.
    """
    name = visible(row["task"], "")
    agents = settle(rasci, row, "stopped", {"cancelled": reason, "code": feedback().CANCEL_CODE}, OPEN)
    if agents is None:
        return f"{name} changed or closed since it was shown; nothing cancelled"
    text, channel = feedback_of("cancel", row, feedback().CANCEL_CODE, reason, f"Operator cancelled {shown_as(row)}: {visible(reason, '')}", "code" if noted else None)
    return f"cancelled {name}; " + told(agents, text, "the reason" if visible(reason, "") in text else "the code", channel, None)


def failure(rasci: ModuleType, row: dict, why: str, where: str, word: str = "") -> str:
    """Args:
        where: where the command's output stays with the operator, "" when
            it never started.
        word: its failures.word_of() where the output was read, "" to judge
            by why alone.

    Returns:
        What happened: the row as shown set stopped with why and where
        under `failed`, and slug, why and where called to every agent
        holding A on it with the request to queue the corrected command;
        no output line goes into the message.
    """
    name = visible(row["task"], "")
    code = feedback().code_of(why)
    if code is None and not where:
        code = feedback().NO_START_CODE
    failures = FAILURES.noted(rasci.load().get(row["task"], {}), word or FAILURES.word_of(why, ""), time.time())
    agents = settle(rasci, row, "stopped", {"failed": {"why": why, "where": where}, "code": code, "failures": failures}, OPEN)
    if agents is None:
        return f"failed {name}: {why}; it changed or closed meanwhile and stays as it is"
    slug = visible(row["task"].removeprefix(PREFIX), "")
    output = f"Its output stays with the operator: {where}." if where else "It wrote no output."
    full = (
        f"Operator ran {shown_as(row)}; it failed with {why} and stays listed as FAILED. {output} "
        f"Find the cause, then queue the corrected command with operator.py add {slug}, or drop the step with operator.py dismiss {slug}."
    )
    text, channel = feedback_of("failure", row, code, f"{why}; operator.py show {slug}", full)
    return f"failed {name}: {why}; listed as FAILED until added again or dismissed, " + told(agents, text, "the error", channel, None)


def kept_back(rasci: ModuleType, row: dict, why: str, once_since: float | None) -> str:
    """Args:
        once_since: when the job was refused, for a hub that stopped before
            it could note whether the agents heard of it; None at first.

    Returns:
        What happened: the row as shown kept open for a new approval with
        why under `refused`, and slug and why called to every agent holding
        A on it.
    """
    name = visible(row["task"], "")
    agents = settle(rasci, row, None, {"refused": why}, OPEN)
    if agents is None:
        return f"refused {name}: {why}; it changed or closed meanwhile and stays as it is"
    full = f"Operator approved {shown_as(row)}, but it did not start: {why}. The row stays open and its card waits for a new approval."
    text, channel = feedback_of("refused", row, None, why, full)
    return f"refused {name}: {why}; the row stays open, " + told(agents, text, "the reason", channel, once_since)


def held(row: dict, shell: str) -> list[str]:
    return [
        sys.executable, str(QUEUE), "hold", "--kind", HUBROWS.OPERATOR_KIND, "--task", row["task"], "--session", HOLD_SESSION,
        "--", sys.executable, str(Path(__file__).resolve()), "granted", row["task"], "--dir", row["directory"],
        "--check", row["check"], "--", shell, "-ic", row["command"],
    ]


def review(row: dict, holdable: bool, read: Callable[[str], str | None]) -> str:
    check = "manual" if problem(row["check"]) else row["check"]
    show(evidence(check, row["directory"], full=False))
    answer = ask(holdable, read)
    while answer == "d":
        show(evidence(check, row["directory"], full=True))
        answer = ask(holdable, read)
    return answer


def cmd_granted(rasci: ModuleType, args: argparse.Namespace) -> int:
    shell = os.environ.get("SHELL")
    listed = open_rows(rasci, None)
    hub = next((row["hub"] for row in listed if row["task"] == args.task and row["hub"] is not None), None)
    if hub is not None:
        print(f"operator: {visible(args.task, '')} is {in_hub(hub)}; nothing ran", file=sys.stderr)
        return NOT_RUN
    approved = [
        row for row in listed
        if runnable(row) and (row["task"], row["directory"], row["check"]) == (args.task, args.dir, args.check)
        and args.argv == [shell, "-ic", row["command"]]
    ]
    if not shell or not approved:
        print(f"operator: {visible(args.task, '')} is no longer open with the approved directory, check and command; nothing ran",
              file=sys.stderr)
        return NOT_RUN
    row = approved[0]
    name = visible(row["task"], "")
    print()
    print(headline(f"granted {name}: the queue lets it run now; its tree may have changed while it waited"))
    print(field("directory", visible(row["directory"], "")))
    print(field("command", visible(row["command"], ""), "command"), flush=True)
    try:
        answer, reason = decide(row, False, timed)
    except KeyboardInterrupt:
        answer, reason = "q", None
    if answer == "c" and reason is not None:
        print(cancel(rasci, row, reason))
    if answer != "y":
        print(f"not run {name}")
        return NOT_RUN
    return module("kvb_operator_climark", CLIMARK).run_marked(rasci, row, args.argv, NOT_RUN)


def lapsed(review: dict, now: float) -> bool:
    """Returns:
        True for an approved review whose passkey proof expires by now, so
        its approval.py verify would refuse with 'the signature has expired'.
    """
    proof = review.get("proof")
    payload = proof.get("payload") if isinstance(proof, dict) else None
    expires = payload.get("expires") if isinstance(payload, dict) else None
    return isinstance(expires, int) and not isinstance(expires, bool) and expires <= now


def unapproved(command: str) -> dict[str, str] | None:
    """Returns:
        The review ids the approval.py verify or commit steps of command name whose
        review the Orchestrator on their --port does not hold approved,
        each with `pending`, or approved with a proof that has expired, each
        with `expired`, in order; {} when every one is approved and live or
        command names none; None
        when the hub does not answer, a --port lies above PORT_LIMIT (the
        resolver would wrap it onto another port), or
        the client's hub_api.py, whose
        loopback opener sends no proxy and follows no redirect, is missing,
        so the commit would fail at its verify.
    """
    steps = list(VERIFY_STEP.finditer(command))
    if not steps:
        return {}
    if not HUB_API.is_file():
        return None
    api = module("kvb_operator_hub_api", HUB_API)
    waiting: dict[str, str] = {}
    for step in steps:
        port = int(step["port"])
        if port > PORT_LIMIT:
            return None
        try:
            review = api.call(urllib.request.Request(f"{api.base_url(port)}/api/reviews/{step['review']}", headers=api.GUARD), HUB_SECONDS)
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(review, dict) or review.get("status") != "approved":
            waiting.setdefault(step["review"], "pending")
        elif lapsed(review, time.time()):
            waiting.setdefault(step["review"], "expired")
    return waiting


def named_reviews(ids: list[str]) -> str:
    more = " …" if len(ids) > REVIEWS_SHOWN else ""
    return f"{', '.join(ids[:REVIEWS_SHOWN])}{more}"


def unready(row: dict) -> str | None:
    """Returns:
        Why run skips row for now: reviews its commit verifies that the
        operator has not approved yet or whose approval has expired, or a
        hub that does not answer about them; None when it may run.
    """
    waiting = unapproved(row["command"])
    if waiting is None:
        return f"the hub does not answer about the reviews its commit verifies, or {HUB_API} is missing; start or install it, then run again"
    expired = [review for review, why in waiting.items() if why == "expired"]
    if expired:
        return f"the approval of {len(expired)} reviews its commit verifies has expired ({named_reviews(expired)}); re-approve them in the hub, then run again"
    if not waiting:
        return None
    return f"{len(waiting)} reviews its commit verifies are not approved yet ({named_reviews(list(waiting))}); approve them in the hub, then run again"


def broken_pin(row: dict) -> str | None:
    """Returns:
        Why the pins of row do not hold; None when they do.
    """
    pins = module("kvb_operator_pins", PINS)
    return pins.mismatch(pins.pinned_in(row["command"])) or pins.unpinned(row["command"], row["directory"])


def cmd_run(rasci: ModuleType, args: argparse.Namespace) -> int:
    shell = os.environ.get("SHELL")
    if not shell:
        fail("SHELL is not set; run executes each command in the operator's own shell")
    if isinstance(sys.stdin, io.TextIOWrapper):
        sys.stdin.reconfigure(errors="replace")
    listed = open_rows(rasci, None)
    for row in listed:
        if row["failed"]:
            print(f"failed {visible(row['task'], '')}: {row['waits']}")
        elif row["waits"]:
            print(f"waits {visible(row['task'], '')}: {row['waits']}; the row stays open")
        elif row["hub"] is not None:
            print(f"skipped {visible(row['task'], '')}: {in_hub(row['hub'])}")
    steps = [row for row in listed if runnable(row)]
    if not steps:
        print("operator: nothing to run")
        return 1 if any(row["waits"] for row in listed) else 0
    watch = module("kvb_operator_watch", WATCH)
    cli = module("kvb_operator_climark", CLIMARK)
    cfg = watch.load_config()
    for number, row in enumerate(steps, 1):
        check = "manual" if problem(row["check"]) else row["check"]
        name = visible(row["task"], "")
        print()
        print(headline(f"[{number}/{len(steps)}] {name}"))
        print(field("directory", visible(row["directory"], "")))
        print(field("command", visible(row["command"], ""), "command"))
        print(field("why", visible(" ".join((row["why"] or "-").split()), "")))
        print(field("check", visible(check, "")), flush=True)
        why = unready(row)
        if why:
            print(f"waits {name}: {why}; the row stays open")
            continue
        holdable = heavy_row(watch, cfg, row)
        answer, reason = decide(row, holdable, typed)
        if answer == "q" or (answer == "c" and reason is None):
            print("operator: stopped")
            return 0
        if answer == "c":
            print(cancel(rasci, row, reason))
            continue
        if answer == "s":
            print(f"skipped {name}")
            continue
        broken = broken_pin(row)
        if broken:
            print(failure(rasci, row, broken, ""))
            continue
        argv = held(row, shell) if answer == "h" else [shell, "-ic", row["command"]]
        if not cli.marked(rasci, row, "queued" if answer == "h" else "running", os.getpid()):
            print(f"skipped {name}: it runs in the hub or another terminal, or is no longer open as shown")
            continue
        try:
            code, output = TAIL.execute(argv, row["directory"], as_operator() if answer == "h" else None)
        except OSError as error:
            print(failure(rasci, row, f"no start ({errno.errorcode.get(error.errno) or type(error).__name__})", ""))
            continue
        finally:
            cli.unmarked(rasci, os.getpid())
        if answer == "h" and code == NOT_RUN:
            print(f"not run {name}")
        elif code == INTERRUPTED or code < 0:
            print(f"interrupted {name}: exit {code}; the row stays open")
        elif code != 0:
            print(failure(rasci, row, f"exit {code}", TAIL.kept(row["task"], output), FAILURES.word_of(f"exit {code}", output.decode(errors="replace"))))
        else:
            print(succeeded(rasci, row, False, holds(row)))
    return 0


def cmd_done(rasci: ModuleType, args: argparse.Namespace) -> int:
    task = task_of(rasci, args.slug)
    caller = os.environ.get("CLAUDE_CODE_SESSION_ID") or args.session
    with rasci.database() as tasks:
        if task not in tasks:
            fail(f"{task}: not in the register")
        closing = tasks[task].get("status") != "done"
        finish(rasci, tasks[task])
        holders = accountable(rasci, tasks[task])
    by = (module("council", COUNCIL).live_sessions().get(caller) or caller) if caller else HOLD_SESSION
    agents = addressees(holders, caller) if closing else []
    print(f"done {task}" + reported(agents, f"{visible(task, '')} marked done by {visible(by, '')}"))
    return 0


def cmd_dismiss(rasci: ModuleType, args: argparse.Namespace) -> int:
    task = task_of(rasci, args.slug)
    with rasci.database() as tasks:
        if task not in tasks:
            fail(f"{task}: not in the register")
        if not stopped_failed(tasks[task]):
            fail(f"{task}: no failed row to dismiss")
        tasks[task].pop("failed", None)
    print(f"dismissed {task}")
    return 0


def ran_row(rasci: ModuleType, args: argparse.Namespace) -> dict:
    """Returns:
        The row as the hub's job ran it: slug, --command, --dir and, once
        the job names it, --adding, with the register's current check.
    """
    task = task_of(rasci, args.slug)
    entry = rasci.load().get(task)
    if entry is None:
        fail(f"{task}: not in the register")
    return {"task": task, "command": args.command, "directory": args.dir, "check": entry.get("check") or "manual", "adding": args.adding}


def cmd_ran(rasci: ModuleType, args: argparse.Namespace) -> int:
    print(succeeded(rasci, ran_row(rasci, args), True, not args.check_failed))
    return 0


def cmd_checked(rasci: ModuleType, args: argparse.Namespace) -> int:
    """Returns:
        0 when the row's check passes here, the way run closes a row after
        exit 0; 1 when it does not; exit 2 for a task the register lacks.
    """
    task = task_of(rasci, args.slug)
    entry = rasci.load().get(task)
    if entry is None:
        fail(f"{task}: not in the register")
    return 0 if holds({"check": entry.get("check") or "manual"}) else 1


def cmd_failed(rasci: ModuleType, args: argparse.Namespace) -> int:
    why = visible(" ".join(args.why.split()), "")
    if not why:
        fail("--why must not be empty")
    print(failure(rasci, ran_row(rasci, args), why, visible(" ".join(args.where.split()), ""), args.word))
    return 0


def cmd_failures(rasci: ModuleType, _: argparse.Namespace) -> int:
    print(FAILURES.table({task: row for task, row in rasci.load().items() if task.startswith(PREFIX)}))
    return 0


def cmd_refused(rasci: ModuleType, args: argparse.Namespace) -> int:
    why = visible(" ".join(args.why.split()), "")
    if not why:
        fail("--why must not be empty")
    print(kept_back(rasci, ran_row(rasci, args), why, args.once_since))
    return 0


def cmd_cli(rasci: ModuleType, args: argparse.Namespace) -> int:
    why = visible(" ".join(args.why.split()), "")
    if not why:
        fail("--why must not be empty")
    row = ran_row(rasci, args)
    name = visible(row["task"], "")
    if settle(rasci, row, None, {"terminal": True, "cli_why": why}, OPEN) is None:
        print(f"{name} changed or closed since the hub ran it; nothing handed to the CLI")
    else:
        print(f"handed {name} to the CLI: {why}")
    return 0


def cmd_noted(rasci: ModuleType, args: argparse.Namespace) -> int:
    print(cancel(rasci, ran_row(rasci, args), visible(" ".join(args.reason.split()), ""), noted=True))
    return 0


def closed_code(row: dict) -> int | None:
    """Returns:
        The exit code of a closed row (205): its recorded code, 0 for a done
        row from before codes, 1 for a failed and CANCEL_CODE for a cancelled
        one without; None while the row is open.
    """
    if row.get("status") not in CLOSED:
        return None
    if row.get("code") is not None:
        return int(row["code"])
    return 0 if row["status"] == "done" else feedback().CANCEL_CODE if row.get("cancelled") else 1


def cmd_show(rasci: ModuleType, args: argparse.Namespace) -> int:
    task = task_of(rasci, args.slug)
    row = rasci.load().get(task)
    if row is None:
        fail(f"{task}: not in the register")
    failed = row.get("failed") if isinstance(row.get("failed"), dict) else {}
    code = closed_code(row)
    lines = {
        "task": task, "status": rasci.registerfile.shown(row), "command": row.get("title", ""), "directory": row.get("workdir", ""),
        "exit": "-" if code is None else str(code), "output": failed.get("where") or "-", "note": row.get("cancelled") or failed.get("why") or "-",
    }
    print("\n".join(f"{key}: {visible(str(value), '')}" for key, value in lines.items()))
    return 0


def cmd_wait(rasci: ModuleType, args: argparse.Namespace) -> int:
    """Returns:
        The row's closed_code() once it closes, TIMEOUT_CODE after --timeout
        seconds; exit 2 for a task the register lacks.
    """
    task = task_of(rasci, args.slug)
    deadline = time.monotonic() + args.timeout if args.timeout is not None else None
    while True:
        row = rasci.load().get(task)
        if row is None:
            fail(f"{task}: not in the register")
        code = closed_code(row)
        if code is not None:
            print(f"{task}: exit {code}")
            return code
        if deadline is not None and time.monotonic() >= deadline:
            print(f"{task}: still open after {args.timeout:g} s")
            return feedback().TIMEOUT_CODE
        time.sleep(WAIT_POLL)


def cmd_remind(rasci: ModuleType, _: argparse.Namespace) -> int:
    try:
        payload = json.load(sys.stdin)
        sid = payload.get("session_id")
        if payload.get("stop_hook_active") or payload.get("agent_id") or not sid:
            return 0
        rows = rasci.load()
        mine = sorted(task for task, row in rows.items() if task.startswith(PREFIX) and stopped_failed(row) and sid in sessions_of(row).values())
    except Exception:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; an unreadable register reminds of nothing instead of failing the hook
        return 0
    if not mine:
        return 0
    print("\n".join([REMIND, *(f"{visible(task, '')}: {failure_of(task, rows[task])}" for task in mine)]), file=sys.stderr)
    return 2


def reports(sub: argparse._SubParsersAction) -> None:
    """Adds what the hub and its runner ask and say of a row."""
    for name, func, flags in (("ran", cmd_ran, ("--command", "--dir")), ("failed", cmd_failed, ("--why", "--command", "--dir")), ("noted", cmd_noted, ("--reason", "--command", "--dir")),
                              ("cli", cmd_cli, ("--why", "--command", "--dir")), ("refused", cmd_refused, ("--why", "--command", "--dir"))):
        p = sub.add_parser(name)
        p.add_argument("slug")
        for flag in (*flags, "--adding"):
            p.add_argument(flag, required=flag in flags)
        p.set_defaults(func=func)
        if name == "ran":
            p.add_argument("--check-failed", action="store_true")
        elif name == "failed":
            p.add_argument("--where", default="")
            p.add_argument("--word", choices=FAILURES.WORDS, default="")
        elif name == "refused":
            p.add_argument("--once-since", type=float)
    sub.add_parser("failures").set_defaults(func=cmd_failures)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    # Exception: the review hook reads the full names of the flags, so a row with --comm would go past it.
    p = sub.add_parser("add", allow_abbrev=False)
    p.add_argument("slug")
    for flag in ("--dir", "--reason", "--check", "--recommended", "--session", "--sid", "--not-before", "--not-after", "--after-check", "--after", "--kind", "--handover", "--need-gb"):
        p.add_argument(flag)
    chosen = p.add_mutually_exclusive_group(required=True)
    chosen.add_argument("--command")
    chosen.add_argument("--script")
    p.add_argument("--param", action="append")
    p.add_argument("--option", action="append")
    p.add_argument("--cli", action="store_true")
    p.add_argument("--in", dest="within")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--pin", action="append")
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("release")
    p.set_defaults(func=cmd_release)
    p = sub.add_parser("list")
    p.add_argument("--json", action="store_true")
    p.add_argument("--session")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("run")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("granted")
    p.add_argument("task")
    p.add_argument("--dir", required=True)
    p.add_argument("--check", required=True)
    p.add_argument("argv", nargs="+")
    p.set_defaults(func=cmd_granted)
    p = sub.add_parser("done")
    p.add_argument("slug")
    p.add_argument("--session")
    p.set_defaults(func=cmd_done)
    p = sub.add_parser("dismiss")
    p.add_argument("slug")
    p.set_defaults(func=cmd_dismiss)
    sub.add_parser("remind").set_defaults(func=cmd_remind)
    reports(sub)
    p = sub.add_parser("checked")
    p.add_argument("slug")
    p.set_defaults(func=cmd_checked)
    p = sub.add_parser("show")
    p.add_argument("slug")
    p.set_defaults(func=cmd_show)
    p = sub.add_parser("wait")
    p.add_argument("slug")
    p.add_argument("--timeout", type=float)
    p.set_defaults(func=cmd_wait)
    args = parser.parse_args()
    return args.func(module("rasci", RASCI), args)


if __name__ == "__main__":
    sys.exit(main())
