#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1; the signature's origin is
        http://localhost:<port>.
    --interval: seconds between two polls of the hub.
    --approvers: the pinned passkeys, e.g. ~/.config/kvb-orchestrator/approvers.json.
    --replay: the runner's replay store, outside the hub's reach, e.g.
        ~/.local/state/kvb-orchestrator-approvals/runner.json.
    --state: the hub state dir, e.g. ~/.local/state/kvb-orchestrator, where
        the runner keeps one marker per running job in runner-jobs/.
    --rasci: the installed register script, e.g.
        ~/.claude/skills/kvb-org-rasci/scripts/rasci.py; optional.
    --council: the council directory holding rasci.json, the agents'
        AGENTS_COUNCIL_ROOT; optional, task changes need both.
    --gates: the installed gates script, e.g.
        ~/.claude/skills/kvb-check-gate/scripts/gates.py; optional, gate
        changes need it.
    --queue: the installed queue script, e.g.
        ~/.agents/skills/kvb-org-queue/scripts/queue.py; optional, queue
        changes need it and --council; with it every operator command runs
        as a job of that queue (requirement 279, held()), and every Docker
        job of the rootless runner waits in it for the slot this runner
        holds as `queue.py hold --kind docker` (requirement 284,
        admit_cycle()).
    --schedules: the installed schedules script, e.g.
        ~/.claude/skills/kvb-org-organize/scripts/schedules.py; optional,
        schedule changes need it and --council.
    --radio: the installed radio script, e.g.
        ~/.claude/skills/kvb-org-radio/scripts/radio.py; optional, stale
        task prunes need it, --rasci and --council.
    --notes: the folder of the installed history.py and backup.py, e.g.
        ~/.claude/skills/kvb-dream/scripts; optional, bringing back a note
        and setting the copies need it, --rasci and --council.
    --kept: the host-only root no agent can write, e.g.
        ~/.local/state/agents-council; optional, the signed settings per
        agent (requirement 501) stand there and need it, --rasci and
        --council.
    --operator: the installed operator script, e.g.
        ~/.claude/skills/kvb-org-operator/scripts/operator.py; optional,
        without it no row closes done after exit 0. With --council, before
        every cycle the climark.py beside it drops the CLI marks of this
        host whose process is gone (sweep_marks()); and every operator
        command row carries the HUB mark of `climark.py hub-mark` with the
        runner's pid while its job runs, a row a live CLI mark holds is
        refused, the mark goes when the job ends, and `climark.py
        hub-reset` drops every HUB mark of this host at start (requirement
        263, hub_mark()).
    --github: the host sampler's github.json, e.g.
        ~/.local/state/agents-council/github/github.json; optional, signed
        GitHub actions need it and --gh.
    --gh: the gh executable, e.g. /usr/bin/gh, run with the operator's
        HOME and its own login; optional.
    --sources: the GitHub owners and sources, e.g.
        ~/.config/kvb-orchestrator/github-sources.json, a host file the hub
        mounts read-only; optional, signed GitHub actions need it.
    --notify: notify-send, e.g. /usr/bin/notify-send, which asks on the
        operator's desktop before a merge, close or request changes and
        waits CONFIRM_SECONDS for Allow; optional, without it or without a
        session bus those three are refused.
    --openproject: the OpenProject sampler's openproject.json, e.g.
        ~/.local/state/agents-council/openproject/openproject.json; with
        --op-config, the OpenProject host file, signed source writes of
        work packages (requirements 151 to 153) run with the token of the
        operator's keyring; optional.
    --once: handle the queued jobs once and exit.

Environment:
    SHELL: the operator's shell, else the login shell of the runner's uid.
    SUDO_ASKPASS: the graphical askpass operator rows show, else the first
        of desktop.CANDIDATES installed; also read from the systemd user
        environment.

Returns:
    Runs as the operator, outside any sandbox, every operator command a
    pinned passkey signed in the Orchestrator: exactly the signed
    text, as `$SHELL -ic <text>` like `operator.py run`, in the signed
    directory, each signature once and before its expiry, each in a
    thread of its own, at most ROWS side by side (Rows); with --queue
    inside `queue.py hold` under the row's queue kind, task and session,
    the queue entry naming only `runner-row <job id>` (held()); only
    --ask-become-pass becomes the askpass become of desktop.prepare(), whose
    environment shows every password prompt on the operator's desktop, and
    a prompting row without a desktop fails at once. After exit 0 it
    runs `operator.py checked <slug>` the same way and reports whether the
    row's check passes on this host; the hub keeps the row open unless it
    does.
    Runs every signed task change (priority pin, status, dependency or WSJF
    estimate; a board batch is one job per change) as
    `python3 -I -B <rasci> <argv>` from / without a shell, after checking the
    argv shape itself, and kills its process group after 30 s; rasci.py
    refuses a cycle or a done with an open key result, and its reason is the
    job's output. Runs every signed gate change (rule set|drop, parents
    add|drop) the same way as `python3 -I -B <gates> <argv>` with the
    operator's HOME, so gates.py writes its default gates.db. Runs every
    signed queue change (`override <id>` or `config set <key> <value>`,
    signing.queue_argv()) the same way as `python3 -I -B <queue> <argv>`
    with the operator's HOME and the council, so queue.py marks the entry
    in its queue and writes the operator's queue config. Runs every
    signed schedule change of a System timer or a Claude task
    (`timer <unit> ...` or `cron <file> <id> ...`,
    signing.schedule_argv()) the same way as
    `python3 -I -B <schedules> <argv>` with the operator's HOME and the
    council, so schedules.py writes the timer's drop-in or the task's cron
    and refreshes schedules-view.json. Runs a signed stale task prune
    (pruning.prune_argv()) as two jobs of one signature: the announce job
    as `python3 -I -B <radio> send security <part> --session Operator` per
    part of the text naming every task and the deadline, the apply job as
    `python3 -I -B <rasci> prune --since <epoch> <task>...`; every job
    whose not_before lies ahead stays queued, unclaimed, until a later
    cycle. Runs a signed GitHub batch of one card (signing.github_item():
    review, comment, merge, close, reopen, labels) as one job through
    github_actions.act(), its items in the signed order, a close after a
    failed comment never, the approve of an approve + merge batch done
    even when its merge is refused: only when one approval signs exactly these items,
    only for a repository of the owners of --sources and the items the host
    sampler's github.json lists, only allow-listed `gh api` argv lists
    without a shell and with every text as JSON on stdin, after a merge,
    close or request changes got Allow on the desktop notification of
    --notify, and after it checked that a PR's head is still the one the
    card showed and, for a merge, that every check is green; one line per
    item goes to the append-only github-actions.jsonl beside the replay
    store, rotated once at 1 MiB. Runs a signed source write of
    requirements 151 to 153 (source_items: edit, create, comment, a board
    drop, link, unlink, delete of a PR, issue or work package) through
    source_edits.act() once its one item is signed, due and inside the
    samples; between cycles it posts the read-only details the hub lists
    as wanted for the task popup (post_details()) and the checks of the
    pull requests an opened card merges (livechecks.Reader), and starts the
    radio's waker for a call that waits for it (radiowake). An unlink of a task
    reference (--drop-ref) waits for the host Allow too. Refuses task
    changes without --rasci and --council or into a council that is a
    symlink or another uid's, gate changes without --gates, queue changes
    without --queue and --council or into such a council, schedule changes
    without --schedules and --council or into such a council, prunes
    without --radio, --rasci and --council or into such a council, GitHub
    actions without --github, --gh and --sources, and every other job. Runs
    a signed agent start (requirement 324) through agentrun.launch() once
    agentrun.refusal() lets it pass, one at a time, and a signed answer to a
    cloud agent (requirement 423) through cloudanswer.launch() once
    cloudanswer.refusal() lets it pass. Posts the last 200 output lines
    back while it runs and the exit code at its end. A command row reads
    the operator's answers on a pipe and its output is watched for a
    prompt (requirement 277, prompts.classify()): the job is reported
    needs_you and parked, which frees its row thread; the hub's answer to a
    yes/no or Enter prompt is written to its input; a password prompt
    cancels it at once and a prompt left PARK_SECONDS without input
    cancels it too, both reported with cli so the hub hands its row to the
    CLI; nothing after a password prompt is posted. Before a poll, at most
    every PREVIEW_SECONDS, it posts, for each open operator row that is a git merge of a full commit
    id (staged_diff.merge_of) whose HEAD differs from the preview the hub
    holds, staged_diff.merge_preview, which its Match card shows; right
    before it runs such a merge it builds the preview again and refuses it
    unless that is the one signed (shown_merge.refusal()).
    For each open operator row and each pending Bash ask that shipped no
    diff that is a git commit-tree with a parent (staged_diff.commit_tree_of)
    and has no preview of that parent at the hub, it posts
    staged_diff.commit_tree_preview, or the git error line that kept it.
    At start, before its first cycle, it removes every leftover marker
    (drain.reset()), stamp and the restart request (drain.resume()), and
    posts /api/runner/restart once, so the hub fails every job an earlier
    runner left running; a failed post is printed to stderr. While it runs
    a job it keeps the job's marker (drain.mark()), removed when that job
    ends, whatever the outcome; a job whose marker cannot be written is
    refused. While an install drains it (drain.state(), requirement 304) it
    claims no job and takes no Docker admission, runner-row starts no row
    the queue grants and the hub hears of no Docker grant; while the
    restart request stands it claims none either and exits once no row and
    no hold is left. The exit code is 0.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import os
import pwd
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import agentlines
import agentrun
import assistant
import cloudanswer
import cloudlane
import cloudorders
import councilfolder
import desktop
import docker_jobs
import drain
import filemarks
import github_actions
import github_owners
import hub_api
import hub_limits
import imageparts
import imagesides
import livechecks
import notes
import openproject
import openproject_hosts
import openproject_instances
import opscripts
import prompts
import pruning
import radiowake
import rowneed
import rowverdict
import runnercall
import sandbox_paths
import shown_files
import shown_merge
import signing
import source_edits
import source_items
import staged_diff
import verifier

LINES = 200
CHUNK = 4096
PARK_SECONDS = 900.0
ANSWERS = frozenset({"y", "n", ""})
SECRET_CLI, TERMINAL_CLI = "it asked for a password or passphrase, which the hub never takes", "it needs a terminal, which the hub has none of: run it with operator.py run"
PARKED_CLI = "it waited {minutes} min in the hub for your input"
PREVIEWS = "/api/runner/previews"
HARNESSES = "/api/runner/harnesses"
RESTART = "/api/runner/restart"
PLACES = "/api/runner/places"
MARKER, MARKERS, MARKED = drain.LEGACY, drain.MARKERS, drain.MARKED
ROWS = 8
ASLEEP = 32
ORDERS = 16
ROW_WRAPPER = "runner-row"
ROW_DIR = Path(__file__).resolve().parent
ROW_COMMAND = "KVB_ROW_COMMAND"
ROW_SHELL = "KVB_ROW_SHELL"
ROW_PATH = "KVB_ROW_PATH"
ROW_PYTHON = "KVB_ROW_PYTHON"
ROW_SESSION = "Operator"
ROW_KIND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
SESSION_LIMIT = 128
AGENT_SESSION = "CLAUDE_CODE_SESSION_ID"
ERROR_LIMIT = 500
PREVIEW_FAILURES = shown_merge.FAILURES
BEAT = 2.0
DRAIN = 2.0
DETACHED = "the command exited; a child it left running still holds the output, so later lines are not kept\n"
CANCELLED = "cancelled by the operator's signed ⏹ Cancel row in the hub\n"
PREVIEW_SECONDS = 10.0
FILES_KIND = "files"
SAFE_PATH = "/usr/bin:/bin"
TASK_JOB = "task"
TASK_LIMIT = 30.0
NOTES_LIMIT = 180.0
NOTES_NEED = ("XDG_STATE_HOME", "SSH_AUTH_SOCK")
NOTES_PATH = f"/usr/local/bin:{SAFE_PATH}"
GATE_JOB = "gate"
QUEUE_JOB = "queue"
SCHEDULE_JOB = "schedule"
PRUNE_JOB = signing.PRUNE_KIND
NOTES_JOB = notes.KIND
LINES_JOB = agentlines.KIND
GITHUB_JOB = signing.GITHUB_KIND
SOURCE_JOB = source_items.KIND
HEADLESS = {agentrun.KIND: agentrun, cloudanswer.KIND: cloudanswer}
DISPATCHED = frozenset({assistant.KIND, GITHUB_JOB, SOURCE_JOB, TASK_JOB, GATE_JOB, QUEUE_JOB, SCHEDULE_JOB, PRUNE_JOB, NOTES_JOB, LINES_JOB})
DETAILS_WANTED = "/api/sources/wanted"
DETAILS_POST = "/api/sources/details"
DETAILS_LIMIT = 5
AUDIT = "github-actions.jsonl"
CONFIRM_SECONDS = 120
OPERATOR = "operator/"
REGISTER = "rasci.json"
CLIMARK = "climark.py"
HELD = 1
REFUSED = "refused: no valid operator signature for this command"
UNREGISTERED = "refused: this runner was started without --rasci and --council; reinstall its unit with make orchestrator-runner"
UNGATED = "refused: this runner was started without --gates; reinstall its unit with make orchestrator-runner"
UNQUEUED = "refused: this runner was started without --queue and --council; reinstall its unit with make orchestrator-runner"
UNSCHEDULED = "refused: this runner was started without --schedules and --council; reinstall its unit with make orchestrator-runner"
UNLINED = "refused: this runner was started without --rasci, --council and --kept; reinstall its unit with make orchestrator-runner"
UNPRUNED = "refused: this runner was started without --radio, --rasci and --council; reinstall its unit with make orchestrator-runner"
UNNOTED = "refused: this runner was started without --notes, --rasci and --council; reinstall its unit with make orchestrator-runner"
UNFORGED = "refused: this runner was started without --github, --gh and --sources; reinstall its unit with make orchestrator-runner"
UNSOURCED = "refused: a GitHub write needs --github, --gh and --sources, an OpenProject write --openproject and --op-config; reinstall the runner unit with make orchestrator-runner"
UNKINDED = "refused: this row names no queue kind, so the runner cannot hold it in the queue; add it again with operator.py add --kind <kind>"
ADMISSIONS = "/api/runner/admissions"
ADMIT_WRAPPER = "runner-admit"
ADMIT_GRANT = "KVB_ADMIT_GRANT"
ADMIT_KIND = "docker"
GRANT_SUFFIX = ".grant"
HOLDS = 16
ADMIT_LOST = 30.0
REASON_LIMIT = 500


class Register(NamedTuple):
    """Args:
        rasci: the installed rasci.py.
        council: the council directory.
        kept: the host-only root, which holds the lines of the agent settings
            (requirement 501); None signs and starts with none.
    """

    rasci: Path
    council: Path
    kept: Path | None = None


class Scripts(NamedTuple):
    register: Register | None
    gates: Path | None
    queue: Path | None
    schedules: Path | None
    radio: Path | None
    notes: Path | None


class Host(NamedTuple):
    """Args:
        shell: the operator's shell.
        operator: the installed operator.py, None without --operator.
        council: the council directory, None without --council.
        markers: runner-jobs/ in the hub state dir, one marker per running
            job.
        session: the desktop session lookup of desktop.prepare().
        queue: the installed queue.py every command row is held in, None
            without --queue, which runs rows unqueued.
        docker: the rootless runner's settings (docker_runner.py,
            requirement 282), which then claims only Docker jobs; None for
            the operator's runner, which leaves them queued.
        scripts_dir: the installed operator scripts of requirement 307,
            opscripts.INSTALLED outside tests.
        script_path: the PATH a script row runs with, whose sudo it calls.
        drain: the folder of the replay store, which holds the install's
            drain flag (drain.py, requirement 304); None never drains.
        hub: the hub's base url on loopback, whose /mcp a hub-started
            agent's signing proxy calls (requirement 324); "" starts none.
        rules: the MEDUSA rules directory previews mask with.
    """

    shell: str
    operator: Path | None
    council: Path | None
    markers: Path
    session: Callable[[], dict[str, str]] = desktop.session
    queue: Path | None = None
    docker: docker_jobs.Docker | None = None
    scripts_dir: Path = opscripts.INSTALLED
    script_path: str = SAFE_PATH
    drain: Path | None = None
    hub: str = ""
    rules: Path | None = None


class Park(NamedTuple):
    """Args:
        hold: called from the row's thread with True while its job waits for
            the operator or says that it waits for something outside
            (prompts.WAITS, requirement 469), which frees its place among
            the Rows, and with False once it runs on or ends.
        seconds: how long a job waits for input before it is
            cancelled and handed to the CLI (requirement 277).
    """

    hold: Callable[[bool], None]
    seconds: float


class Rows:
    """Args:
        cap: how many command rows run side by side, each in a thread of
            its own; a row past it stays queued at the hub until a thread
            ends or parks (park(), requirement 277). ASLEEP rows more than
            that are the most this runner keeps at all.
    """

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.threads: list[threading.Thread] = []
        self.parked: set[threading.Thread] = set()
        self.waiting: list[str] = []
        self.lock = threading.Lock()

    def free(self) -> bool:
        with self.lock:
            self.threads = [thread for thread in self.threads if thread.is_alive()]
            self.parked &= set(self.threads)
            return len(self.threads) - len(self.parked) < self.cap and len(self.threads) < self.cap + ASLEEP

    def park(self, on: bool) -> None:
        thread = threading.current_thread()
        with self.lock:
            if on:
                self.parked.add(thread)
            else:
                self.parked.discard(thread)

    def start(self, work: Callable[[], None]) -> None:
        thread = threading.Thread(target=work, daemon=True)
        with self.lock:
            self.threads.append(thread)
        thread.start()

    def join(self) -> None:
        with self.lock:
            threads = list(self.threads)
        for thread in threads:
            thread.join()

    def idle(self) -> bool:
        with self.lock:
            return not any(thread.is_alive() for thread in self.threads)


class Swept(NamedTuple):
    register: tuple[int, int, int]
    kept: int


class Forge(NamedTuple):
    """Args:
        sample: the host sampler's github.json, None without --github.
        gh: the gh executable, None without --gh.
        audit: the append-only audit log of the GitHub actions.
        sources: the host file of the GitHub owners, None without --sources.
        confirm: the host confirmation of merge, close and request changes,
            github_actions.notifier() of --notify.
        op_sample: the OpenProject sampler's openproject.json, None
            without --openproject.
        op_config: the OpenProject host file, None without --op-config.
        op_token: the keyring lookup of the OpenProject token by url.
        op_send: the HTTP call of openproject.Client.
    """

    sample: Path | None
    gh: Path | None
    audit: Path
    sources: Path | None
    confirm: github_actions.Confirm
    op_sample: Path | None = None
    op_config: Path | None = None
    op_token: Callable[[str], tuple[str, str]] = openproject.keyring_token
    op_send: openproject.Send = openproject.send_http


call = runnercall.call


def collect(stream: object, tail: prompts.Tail, lock: threading.Lock, given: agentrun.agentbounds.Given | None) -> None:
    # The reader closes the pipe at EOF: a close in execute() would block on the buffer lock this read holds and SIGPIPE a command still running.
    with stream:
        while chunk := stream.read1(CHUNK):
            if given is not None and given.heard is not None:
                given.heard(chunk)
            with lock:
                tail.feed(chunk)
        with lock:
            tail.feed(b"", True)


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed job with task, command, directory and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the job must not run, or None when a pinned key signed it.
    """
    try:
        verifier.check(job.get("proof"), rowneed.bound(signing.operator_item(job["task"], job["command"], job["directory"]), job), "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def task_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed task change with task, argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when its argv has one of the
        shapes signing.task_argv() allows and a pinned key signed it.
    """
    try:
        argv = signing.task_argv(job["task"], job["argv"])
        verifier.check(job.get("proof"), signing.task_item(job["task"], argv), "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def gate_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed gate change with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when signing.gate_argv()
        accepts its argv and a pinned key signed it.
    """
    return argv_refusal(job, trust, now, signing.gate_argv, signing.gate_item)


def argv_refusal(job: dict, trust: verifier.Trust, now: float, shape: Callable[[object], list[str]],
                 item: Callable[[list[str]], dict]) -> str | None:
    """Args:
        job: the claimed change with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.
        shape: the signing check of its argv, raising signing.Refused.
        item: the signed item of that argv.

    Returns:
        Why the change must not run, or None when shape accepts its argv
        and a pinned key signed its item.
    """
    try:
        argv = shape(job["argv"])
        verifier.check(job.get("proof"), item(argv), "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def queue_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed queue change with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when signing.queue_argv()
        accepts its argv and a pinned key signed it.
    """
    return argv_refusal(job, trust, now, signing.queue_argv, signing.queue_item)


def schedule_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed schedule change with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when signing.schedule_argv()
        accepts its argv and a pinned key signed it.
    """
    return argv_refusal(job, trust, now, signing.schedule_argv, signing.schedule_item)


def notes_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed notes change with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when notes.notes_argv() accepts
        its argv and a pinned key signed it.
    """
    return argv_refusal(job, trust, now, notes.notes_argv, notes.notes_item)


def lines_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed change of the agent settings with argv and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the change must not run, or None when agentlines.argv_of()
        accepts its argv and a pinned key signed it.
    """
    return argv_refusal(job, trust, now, agentlines.argv_of, agentlines.item_of)


def prune_refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    """Args:
        job: the claimed prune job with argv, not_before and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.

    Returns:
        Why the job must not run, or None when pruning.prune_argv() accepts
        its argv with its not_before, it is due (pruning.timely()) and a
        pinned key signed its item, not_before included.
    """
    try:
        not_before = job.get("not_before")
        argv = pruning.prune_argv(job["argv"], not_before)
        pruning.timely(argv, not_before, now)
        verifier.check(job.get("proof"), pruning.prune_item(argv, not_before), "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def covered(proof: object, items: list[dict]) -> None:
    """Raises:
        signing.Refused unless proof is an approval whose item hashes are
        exactly those of items: a hash of another card, another kind or an
        item the job does not carry refuses the whole job.
    """
    payload = proof.get("payload") if isinstance(proof, dict) else None
    if not isinstance(payload, dict) or payload.get("kind") != "approve" or not isinstance(payload.get("items"), list):
        raise signing.Refused("no signature")
    if sorted(set(map(str, payload["items"]))) != sorted({signing.item_hash(item) for item in items}) or len(payload["items"]) != len(items):
        raise signing.Refused("the signature covers other items than this card's batch")


def github_refusal(job: dict, trust: verifier.Trust, now: float, forged: Forge) -> str | None:
    """Args:
        job: the claimed GitHub job with items and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.
        forged: the sample, the host sources file and the rest of --github.

    Returns:
        Why the job must not run, or None when github_actions.batch()
        accepts its items (one card), every repository is inside the scope
        of the host sources file and the sample
        (github_actions.source_problem()), and a pinned key signed exactly
        these items in one approval (covered()), each used here for the
        first time.
    """
    try:
        items = github_actions.batch(job.get("items"))
        owners = github_owners.host_config(forged.sources)
        if owners[1]:
            raise signing.Refused(owners[1])
        found = github_actions.sample(forged.sample)
        outside = next(filter(None, (github_actions.source_problem(item, owners[0], found) for item in items)), None)
        if outside:
            raise signing.Refused(outside)
        covered(job.get("proof"), items)
        for item in items:
            verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def forge(job: dict, gh: github_actions.Gh, forged: Forge, report: Callable[[dict], None]) -> int | None:
    """Args:
        job: the claimed and verified GitHub job with id and items.
        gh: the gh call.
        forged: the audit log, the sample (the card's title) and the host
            confirmation.
        report: called once with github_actions.act()'s result.

    Returns:
        Its code, None for a refused precondition. The audit lines are
        written before the hub hears the result; whatever fails around
        act(), the audit or the title, never swallows a write that ran: a
        failure after the writes reports them as done with a warning, code
        0, never retried, and one line on stderr.
    """
    items = github_actions.batch(job["items"])
    try:
        title = github_actions.title_of(github_actions.sample(forged.sample), items[0])
    except (signing.Refused, OSError):
        title = "(no sampled title)"
    try:
        result = github_actions.act(items, gh, forged.confirm, title)
    except Exception as error:  # noqa: BLE001
        result = {"output": f"failed on host: {type(error).__name__}: {error}"[:ERROR_LIMIT], "code": 1, "refused": False, "done": 0}
    try:
        github_actions.audit(forged.audit, job["id"], items, result)
    except Exception as error:  # noqa: BLE001
        print(f"runner: no audit line for {job['id']}: {error}", file=sys.stderr)
        result = {**result, "output": f"{result['output']}; warning: no audit line on the host: {error}"[:ERROR_LIMIT]}
    shown = {key: result[key] for key in ("output", "code", "refused")}
    try:
        report(shown)
    except Exception as error:  # noqa: BLE001
        print(f"runner: the hub did not hear {job['id']}: {shown['output']}: {error}", file=sys.stderr)
    return shown["code"]


def source_sides(item: dict) -> set[str]:
    sides = {item["source"]}
    other = item["changes"].get("other") if item["action"] in ("link", "unlink") else None
    return sides | ({"openproject" if "id" in other else "github"} if isinstance(other, dict) else set())


def source_samples(item: dict, forged: Forge) -> tuple[tuple[dict, dict], dict]:
    """Returns:
        ((GitHub host sources, github.json), openproject.json) for the
        sources the item writes to, {} for one it does not touch.

    Raises:
        signing.Refused when the runner lacks the flags of a touched source
        (UNSOURCED) or its host file is refused.
    """
    sides = source_sides(item)
    if ("github" in sides and None in (forged.sample, forged.gh, forged.sources)) or ("openproject" in sides and None in (forged.op_sample, forged.op_config)):
        raise signing.Refused(UNSOURCED)
    github: tuple[dict, dict] = ({}, {})
    if "github" in sides:
        owners = github_owners.host_config(forged.sources)
        if owners[1]:
            raise signing.Refused(owners[1])
        github = (owners[0], github_actions.sample(forged.sample))
    found = openproject.read_json(openproject_instances.sample_of(forged.op_sample, source_items.instance_of(item["target"]))) if "openproject" in sides else {}
    if not isinstance(found, dict):
        raise signing.Refused(f"the OpenProject sample {forged.op_sample} is unreadable")
    return github, found


def source_refusal(job: dict, trust: verifier.Trust, now: float, forged: Forge) -> str | None:
    """Args:
        job: the claimed source write with items (exactly one) and proof.
        trust: the pinned keys, the runner's replay store and the origin.
        now: the current time in epoch seconds.
        forged: the samples and host files of GitHub and OpenProject.

    Returns:
        Why the job must not run, or None when its one item has the shape
        source_items.problem() accepts, it is due, both sides of it lie in
        the configured sources (source_edits.scope_problem()) and a pinned
        key signed exactly it, used here for the first time.
    """
    raw = job.get("items")
    try:
        if not isinstance(raw, list) or len(raw) != 1:
            raise signing.Refused("a source job holds exactly one item")
        item = source_items.checked(raw[0])
        if item["not_before"] is not None and item["not_before"] > now:
            raise signing.Refused("its undo window has not ended")
        github, found = source_samples(item, forged)
        outside = source_edits.scope_problem(item, github, found)
        if outside:
            raise signing.Refused(outside)
        covered(job.get("proof"), [item])
        verifier.check(job.get("proof"), item, "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def op_client(forged: Forge, instance: str) -> source_edits.Op:
    """Returns:
        A maker of the OpenProject client of the url the host file names for
        instance with the keyring token of that url, which stays in this process.
    """

    def make() -> openproject.Client:
        config, problem = openproject.host_config(forged.op_config) if instance == openproject_instances.DEFAULT else openproject_hosts.config_of(forged.op_config, instance)
        if problem or not config["url"]:
            raise openproject.ApiError(problem or "the OpenProject host file names no url")
        token, why = forged.op_token(config["url"])
        if not token:
            raise openproject.ApiError(why)
        return openproject.Client(config["url"], token, forged.op_send)

    return make


def source_title(item: dict, forged: Forge) -> str:
    target = item["target"]
    try:
        if item["source"] == "github":
            return github_actions.title_of(github_actions.sample(forged.sample), target)
        found = source_edits.sampled_wp(openproject.read_json(forged.op_sample) or {}, target["id"])
        return str(found.get("subject")) if found else "(no sampled title)"
    except (signing.Refused, OSError, AttributeError, KeyError):
        return "(no sampled title)"


def edit_source(job: dict, gh: github_actions.Gh, forged: Forge, report: Callable[[dict], None]) -> int | None:
    """Args:
        job: the claimed and verified source write.
        gh: the gh call.
        forged: the OpenProject host file, the keyring and the host
            confirmation.
        report: called once with source_edits.act()'s result.

    Returns:
        Its code, None for a refusal or a conflict.
    """
    item = source_items.checked(job["items"][0])
    try:
        found = source_edits.act(item, gh, op_client(forged, source_items.instance_of(item["target"])), forged.confirm, source_title(item, forged))
    except Exception as error:  # noqa: BLE001
        found = {"output": f"failed on host: {type(error).__name__}: {error}"[:ERROR_LIMIT], "code": 1, "refused": False}
    try:
        report(found)
    except Exception as error:  # noqa: BLE001
        print(f"runner: the hub did not hear {job['id']}: {found['output'][:ERROR_LIMIT]}: {error}", file=sys.stderr)
    return found["code"]


def post_details(base: str, forged: Forge) -> None:
    """Reads the keys the hub lists at DETAILS_WANTED, at most DETAILS_LIMIT,
    each a PR, issue or work package of the host samples, and posts their
    source_edits.details(): reads only, through the same allow-list, no
    signature needed and no write possible.
    """
    wanted = call(base, DETAILS_WANTED, None).get("keys")
    found = []
    for key in (wanted if isinstance(wanted, list) else [])[:DETAILS_LIMIT]:
        target = source_items.details_target(key)
        if target is None:
            continue
        try:
            github, sample = source_samples(target, forged)
            outside = source_edits.scope_problem(target, github, sample)
        except (signing.Refused, OSError) as error:
            outside = str(error)
        found.append({"key": key, "error": outside} if outside else source_edits.details(key, github_actions.gh_runner(forged.gh) if forged.gh else None, op_client(forged, openproject_instances.DEFAULT)))
    if found:
        call(base, DETAILS_POST, {"details": found})


def not_due(job: dict, now: float) -> bool:
    """Returns:
        Whether a listed job carries a not_before after now; the cycle
        leaves it queued and unclaimed until then instead of waiting on it.
    """
    not_before = job.get("not_before")
    return pruning.whole(not_before) and not_before > now


def needs_card(command: str, directory: str) -> bool:
    """Returns:
        Whether changed_since() refuses the command once it is approved where
        no card showed its files or its merge; never for a Docker row, whose
        files docker_jobs.run() compares.
    """
    if signing.docker_row(command):
        return False
    job = {"command": command, "directory": directory, "shown": None}
    return shown_merge.unpreviewed(job) or shown_files.veiled(command, directory) or shown_files.crowded(job) or shown_files.unseen(job) is not None


def files_shown(row: dict) -> dict | None:
    """Args:
        row: an open operator row with task, command, directory and files,
            the hash of the list the hub holds, None for none; an older hub,
            which takes no list, sends no files.

    Returns:
        The list to post of the files the command names on this host
        (shown_files.listed()), with kind FILES_KIND and whether the row
        needs_card(); None while the hub holds the same one or takes none,
        and for a row shown_merge.preview() previews.
    """
    if "files" not in row or shown_merge.named(row["command"], row["directory"]) is not None:
        return None
    try:
        roots = sandbox_paths.denied_roots(Path(row["directory"]))
    except sandbox_paths.Unreadable:
        roots = None
    files = shown_files.listed(row["command"], row["directory"], roots)
    if shown_files.payload_hash(row["command"], row["directory"], shown_files.bound(files)) == row["files"]:
        return None
    return {**{key: row[key] for key in ("task", "command", "directory")}, "kind": FILES_KIND, "files": files, "needs_card": needs_card(row["command"], row["directory"])}


def ask_preview(ask: dict, rules: Path | None) -> dict | None:
    """Args:
        ask: a pending Bash ask that shipped no diff, with id, command, cwd
            and head, the parent of the preview the hub holds, None for none.
        rules: the MEDUSA rules directory.

    Returns:
        {ask, ...shown_merge.built()} for a git commit-tree with a parent whose
        preview the hub lacks; None for every other ask.
    """
    found = staged_diff.commit_tree_of(ask["command"], ask["cwd"])
    return None if found is None or found[2] == ask["head"] else {"ask": ask["id"], **shown_merge.built((shown_merge.TREE, found), rules)}


def review_preview(row: dict, rules: Path | None) -> dict | None:
    """Args:
        row: a pending review that shipped no diff, with id, worktree, tree,
            salt and head, the HEAD the hub last saw, None for none.
        rules: the MEDUSA rules directory.

    Returns:
        {id, head, diff, files, sealed_sha256, files_sha256, rules_sha256}:
        the review's tree against its worktree's HEAD, the whole files of
        its File mode (staged_diff.tree_review), its changed pictures as
        images (imagesides) while they fit, signing.part_digest() of
        its sealed patches and whole files with the row's salt and
        staged_diff.rules_digest() of the rules, without files when
        they would pass the hub's body limit, or {id, head, error} when it
        cannot be built; None while HEAD is the one the hub saw.
    """
    try:
        head = staged_diff.head_of(Path(row["worktree"]))
    except PREVIEW_FAILURES as error:
        head, shown = "", {"error": str(error)[:ERROR_LIMIT]}
    else:
        shown = None
    images: dict[str, dict] = {}
    if head == row["head"]:
        return None
    if shown is None:
        try:
            diff, sealed, files = staged_diff.tree_review(Path(row["worktree"]), row["tree"], rules)
            images = imagesides.changed_images(Path(row["worktree"]), row["tree"], [head], diff, files)
            shown = {"diff": diff, "files": files, "sealed": sealed, "sealed_sha256": signing.part_digest(sealed, row["salt"]), "files_sha256": signing.part_digest(files, row["salt"]), "rules_sha256": staged_diff.rules_digest(rules)}
        except PREVIEW_FAILURES as error:
            shown = {"error": str(error)[:ERROR_LIMIT]}
    found = {"id": row["id"], "head": head, **shown}
    for part in ("files", "sealed"):
        if part in found and len(json.dumps(found).encode()) > hub_limits.DIFF_BODY_LIMIT:
            del found[part]
    return imageparts.pictured(found, images, len(json.dumps(found).encode()))


def oversized(shown: dict, keys: tuple[str, ...]) -> dict:
    if len(json.dumps(shown).encode()) <= hub_limits.DIFF_BODY_LIMIT:
        return shown
    return {**{key: shown[key] for key in keys}, "error": f"the preview passes the hub's {hub_limits.DIFF_BODY_LIMIT} bytes"}


def post_preview(base: str, shown: dict | None, keys: tuple[str, ...]) -> list[urllib.error.HTTPError]:
    """Args:
        shown: the preview, None for nothing new.
        keys: what stays of one too large to post.

    Returns:
        The error of a preview the hub refused, so the ones after it are
        still posted; empty once it took it.
    """
    try:
        if shown is not None:
            call(base, PREVIEWS, oversized(shown, tuple(key for key in keys if key in shown)))
    except urllib.error.HTTPError as error:
        return [error]
    return []


def previews(base: str, rules: Path | None) -> None:
    call(base, HARNESSES, {"installed": assistant.installed()})
    listed = call(base, PREVIEWS, None)
    failed: list[urllib.error.HTTPError] = []
    for row in listed["rows"]:
        failed += post_preview(base, shown_merge.preview(row, rules) or files_shown(row), ("task", "command", "kind", "head"))
    for row in listed["reviews"]:
        failed += post_preview(base, review_preview(row, rules), ("id", "head"))
    for ask in listed["asks"]:
        failed += post_preview(base, ask_preview(ask, rules), ("ask", "head"))
    if failed:
        raise failed[0]


def checked(job: dict, host: Host) -> bool | None:
    """Args:
        job: an operator command that exited 0, its task operator/<slug>.
        host: the operator's shell, operator.py and council.

    Returns:
        Whether the row's check passes on this host, from `operator.py
        checked <slug>` in the operator's shell as `operator.py run` sees it;
        None without --operator, for a task whose slug signing.TASK does not
        match, or when that call cannot tell.
    """
    task = job.get("task")
    if host.operator is None or not isinstance(task, str) or not task.startswith(OPERATOR) or not signing.TASK.fullmatch(task.removeprefix(OPERATOR)):
        return None
    council = [f"AGENTS_COUNCIL_ROOT={host.council}"] if host.council else []
    command = shlex.join(["env", *council, sys.executable, "-I", "-B", str(host.operator), "checked", task.removeprefix(OPERATOR)])
    try:
        code = subprocess.run([host.shell, "-ic", command], cwd="/", stdin=subprocess.DEVNULL, capture_output=True, timeout=TASK_LIMIT, check=False, start_new_session=True).returncode
    except (OSError, subprocess.TimeoutExpired):
        return None
    return {0: True, 1: False}.get(code)


def register_stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_size, found.st_mtime_ns


def sweep_marks(host: Host, last: Swept | None) -> Swept | None:
    """Args:
        host: the operator's operator.py, beside which climark.py lies, and
            the council.
        last: what the sweep of an earlier cycle saw, None before the first.

    Returns:
        What this cycle saw: the register's inode, size and mtime, and the
        CLI marks of this host left once `climark.py sweep` dropped those
        whose process is gone (requirement 154); the sweep runs only while
        the register changed since last or last kept a mark, and a failed
        one counts as keeping none and is printed to stderr. None without
        --operator and --council or without a register.
    """
    if host.operator is None or host.council is None:
        return None
    register = host.council / REGISTER
    seen = register_stamp(register)
    if seen is None or last == Swept(seen, 0):
        return None if seen is None else last
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(host.operator.with_name(CLIMARK)), "sweep"], cwd="/", env={**os.environ, "AGENTS_COUNCIL_ROOT": str(host.council)},
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TASK_LIMIT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"runner: no sweep of dead CLI marks: {error}", file=sys.stderr)
        return Swept(seen, 0)
    found = done.stdout.split()
    if done.returncode != 0 or len(found) != 2 or found[0] != "kept" or not found[1].isdigit():
        print(f"runner: no sweep of dead CLI marks: exit {done.returncode}: {done.stderr.strip()[-ERROR_LIMIT:]}", file=sys.stderr)
        return Swept(seen, 0)
    return Swept(register_stamp(register) or seen, int(found[1]))


def climark(host: Host, *argv: str) -> subprocess.CompletedProcess | None:
    """Args:
        host: the operator's operator.py, beside which climark.py lies, and
            the council; both set.
        argv: the climark.py subcommand and its options.

    Returns:
        The finished `climark.py <argv>`, None when it cannot start or
        outlasts TASK_LIMIT, printed to stderr.
    """
    try:
        return subprocess.run(
            [sys.executable, "-I", "-B", str(host.operator.with_name(CLIMARK)), *argv], cwd="/", env={**os.environ, "AGENTS_COUNCIL_ROOT": str(host.council)},
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TASK_LIMIT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"runner: climark.py {argv[0]}: {error}", file=sys.stderr)
        return None


def marks_rows(host: Host, job: dict) -> bool:
    """Returns:
        Whether the job is an operator command row whose register row the
        runner marks HUB (requirement 263): it has --operator and --council
        and the job names an operator/ task.
    """
    task = job.get("task")
    return host.operator is not None and host.council is not None and isinstance(task, str) and task.startswith(OPERATOR)


def hub_mark(host: Host, job: dict) -> str | None:
    """Args:
        host: the operator's operator.py and council.
        job: the claimed command row about to run.

    Returns:
        Why the row must not run: it was stopped meanwhile, or a live CLI
        mark holds it (`climark.py hub-mark` exit HELD with its reason); None once
        the row carries the runner's HUB mark with this process id, for a
        job marks_rows() leaves out, or when climark.py fails, which is
        printed to stderr and lets the row run.
    """
    if not marks_rows(host, job):
        return None
    done = climark(host, "hub-mark", "--task", job["task"], "--pid", str(os.getpid()))
    if done is None:
        return None
    if done.returncode == HELD:
        return f"refused: {done.stdout.strip()}"
    if done.returncode != 0:
        print(f"runner: no hub mark on {job['task']}: exit {done.returncode}: {done.stderr.strip()[-ERROR_LIMIT:]}", file=sys.stderr)
    return None


def hub_unmark(host: Host, job: dict) -> None:
    if marks_rows(host, job):
        climark(host, "hub-drop", "--task", job["task"], "--pid", str(os.getpid()))


def hub_reset(host: Host) -> None:
    if host.operator is not None and host.council is not None:
        climark(host, "hub-reset")


def execute(job: dict, host: Host, report: Callable[[dict], object], park: Park | None = None) -> int | None:
    """Args:
        job: the claimed and verified job with task, command and directory.
        host: the operator's shell, operator.py, council and desktop session.
        report: called with {"output", "code", "refused"}; code None while
            the command runs; after exit 0 also "checked" from checked();
            needs_you and cli as spawn() adds them.
        park: the row thread's Park, which spawn() watches the command's
            prompts with; None runs it unwatched with no input.

    Returns:
        The exit code of `$SHELL -ic <command>` in the signed directory,
        command and environment from desktop.prepare(), so its password
        prompts show on the desktop, run as held() runs it; 1 at once with
        desktop.UNAVAILABLE and its cause when the command prompts and no
        desktop can; None for a row held() refuses and for one the wrapper
        never started since what its card showed changed while it waited in
        the queue (rowverdict), reported refused with the reason.
    """
    prepared = desktop.prepare(job["command"], os.environ, host.session())
    if isinstance(prepared, str):
        report({"output": prepared, "code": 1, "refused": False})
        return 1
    found = held(job, host, prepared)
    if isinstance(found, str):
        report({"output": found, "code": None, "refused": True})
        return None
    argv, env = found

    def final(result: dict) -> object:
        return report({**result, "checked": checked(job, host)} if result["code"] == 0 else result)

    if host.queue is None:
        return spawn(argv, job["directory"], env, final, None, park)
    try:
        verdict = rowverdict.Verdict()
    except OSError as error:
        report({"output": f"refused: the runner cannot make the file the row's wrapper answers in: {error}", "code": None, "refused": True})
        return None
    with verdict:
        ends: list[dict] = []
        code = spawn(argv, job["directory"], {**env, **verdict.env}, lambda result: final(result) if result["code"] is None else ends.append(result), None, park)
        reason = verdict.refusal()
    if reason is not None:
        report({"output": reason, "code": None, "refused": True})
        return None
    final(ends[-1])
    return code


def scripted(job: dict, host: Host, report: Callable[[dict], object]) -> int | None:
    """Args:
        job: the claimed and verified job whose command names the installed
            operator scripts folder (requirement 307).
        host: its scripts_dir and script_path.
        report: as execute() takes it.

    Returns:
        The exit code of the script's argv, run without a shell in /: for a
        needs_root script `sudo -n <wrapper> ...` with the job's task,
        directory and proof on stdin, which the wrapper checks again as
        root; None, reported refused, for a command opscripts.parse()
        refuses or a file whose sha256 is not the installed manifest's.
    """
    try:
        found = opscripts.parse(job["command"], host.scripts_dir, opscripts.read_manifest(host.scripts_dir))
        if found is None:
            raise opscripts.Refused("the command names no operator script")
        script, values = found
        opscripts.installed_file(host.scripts_dir, script, None)
    except (opscripts.Refused, OSError) as error:
        report({"output": f"refused: {error}", "code": None, "refused": True})
        return None
    given = agentrun.agentbounds.Given(json.dumps({"task": job["task"], "directory": job["directory"], "proof": job.get("proof")}).encode(), None) if script.needs_root else None
    env = {"PATH": host.script_path, "LANG": "C.UTF-8", **{key: os.environ[key] for key in ("HOME", "XDG_RUNTIME_DIR", "DOCKER_HOST") if key in os.environ}}

    def final(result: dict) -> object:
        return report({**result, "checked": checked(job, host)} if result["code"] == 0 else result)

    return spawn(opscripts.argv(script, host.scripts_dir, values), "/", env, final, given=given)


def held(job: dict, host: Host, prepared: desktop.Prepared) -> tuple[list[str], dict[str, str]] | str:
    """Args:
        job: the claimed command row with id and task, and queue_kind,
            session and need_gb when its register row names them.
        host: the operator's shell, the council and the queue.
        prepared: desktop.prepare() of its command.

    Returns:
        The argv and environment that run the row, with shown_merge.git_env()
        for a merge its card showed. Without host.queue
        `$SHELL -ic <command>` itself. Else `python3 -I -B <queue> hold
        --kind=<queue_kind> --task=<task> --session=<session>
        [--need-gb=<need_gb>] -- runner-row <job id>` (session ROW_SESSION
        when the row names none, the need its card showed),
        whose admission decides when the row starts; the command reaches the
        ROW_WRAPPER in held/, a folder no client without the comparison has,
        so none put in place meanwhile runs it, only through the environment
        (ROW_COMMAND, the shell in ROW_SHELL, the row's PATH in ROW_PATH and
        what it compares once more after the wait with ROW_PYTHON: the marks
        of listed files in filemarks.ROW_FILES, or shown_merge.row_env()), so neither queue.json nor `queue.py list` ever holds its argv;
        with host.drain none starts while an install drains the runner
        (drain.gate()). UNKINDED for a row without a queue kind, a refusal
        for what queue.py would misread or a stamp drain.gate() cannot write.
    """
    plain = {**prepared.env, **shown_merge.git_env(job)}
    if host.queue is None:
        return [host.shell, "-ic", prepared.command], plain
    kind, session = job.get("queue_kind"), job.get("session") or ROW_SESSION
    if not kind:
        return UNKINDED
    if not isinstance(kind, str) or not ROW_KIND.fullmatch(kind):
        return f"refused: the queue kind {kind!r} is no word queue.py takes"
    if not isinstance(session, str) or not session.isprintable() or len(session) > SESSION_LIMIT:
        return "refused: the row's session is no printable name"
    if (stated := rowneed.flags(job)) is None:
        return "refused: the row's disk need is no whole number of GB"
    if not MARKED.fullmatch(job["id"]):
        return f"refused: the job id {job['id']!r} is no queue entry name"
    gated = drain.gate(host.drain, job["id"])
    if isinstance(gated, str):
        return gated
    env = {key: value for key, value in plain.items() if key != AGENT_SESSION}
    path = env.get("PATH", SAFE_PATH)
    marks = shown_files.marks_of(job)
    compared = {**({filemarks.ROW_FILES: json.dumps(marks)} if marks else {}), **shown_merge.row_env(job, host.rules)}
    if compared:
        env.update({**compared, ROW_PYTHON: sys.executable})
    env.update({ROW_COMMAND: prepared.command, ROW_SHELL: host.shell, ROW_PATH: path, "PATH": f"{ROW_DIR / 'held'}{os.pathsep}{path}", **gated})
    if host.council is not None:
        env["AGENTS_COUNCIL_ROOT"] = str(host.council)
    argv = [sys.executable, "-I", "-B", str(host.queue), "hold", f"--kind={kind}", f"--task={job['task']}", f"--session={session}", *stated, "--", ROW_WRAPPER, job["id"]]
    return argv, env


def admission_argv(admission: dict, host: Host, grant: Path) -> tuple[list[str], dict[str, str]] | str:
    """Args:
        admission: an admission the hub handed this runner to hold, {id,
            task, session, workdir} (requirement 284).
        host: the operator's queue and council.
        grant: the file ADMIT_WRAPPER writes once the queue grants the hold.

    Returns:
        `python3 -I -B <queue> hold --kind=docker --task=<task>
        --session=<session> -- runner-admit <job id>` and its environment,
        the operator's own with the council, ADMIT_GRANT and ADMIT_WRAPPER's
        directory first on PATH; a refusal for a task, session, job id or
        workdir queue.py would misread.
    """
    task, session, workdir = admission.get("task"), admission.get("session") or ROW_SESSION, admission.get("workdir")
    if not isinstance(task, str) or not task.isprintable() or len(task) > SESSION_LIMIT:
        return "refused: the admission's task is no printable name"
    if not isinstance(session, str) or not session.isprintable() or len(session) > SESSION_LIMIT:
        return "refused: the admission's session is no printable name"
    if not isinstance(admission.get("id"), str) or not MARKED.fullmatch(admission["id"]):
        return "refused: the admission names no job id"
    if not isinstance(workdir, str) or not os.path.isabs(workdir) or not os.path.isdir(workdir):
        return f"refused: the Docker job's workdir {workdir!r} is no directory on this host"
    env = {key: value for key, value in os.environ.items() if key != AGENT_SESSION}
    env.update({"PATH": f"{ROW_DIR}{os.pathsep}{env.get('PATH', SAFE_PATH)}", "AGENTS_COUNCIL_ROOT": str(host.council), ADMIT_GRANT: str(grant)})
    argv = [sys.executable, "-I", "-B", str(host.queue), "hold", f"--kind={ADMIT_KIND}", f"--task={task}", f"--session={session}", "--", ADMIT_WRAPPER, admission["id"]]
    return argv, env


def release(process: subprocess.Popen) -> int:
    """Returns:
        The hold's exit code once its input closed, which ends ADMIT_WRAPPER
        after a grant, or after stop() of a hold that still waits.
    """
    with contextlib.suppress(OSError):
        process.stdin.close()
    try:
        return process.wait(DRAIN)
    except subprocess.TimeoutExpired:
        return stop(process)


def admission_beat(base: str, path: str, granted: bool, heard: float) -> tuple[bool, float]:
    """Returns:
        (whether the hold must end, when the hub last answered): the hub's
        end, an admission it no longer knows, or ADMIT_LOST seconds without
        an answer.
    """
    try:
        reply = call(base, f"{path}/beat", {"granted": granted})
    except urllib.error.HTTPError:
        return True, heard
    except (OSError, ValueError, TypeError):
        return time.monotonic() - heard > ADMIT_LOST, heard
    return isinstance(reply, dict) and reply.get("end") is True, time.monotonic()


def hold_slot(base: str, admission: dict, host: Host) -> int | None:
    """Exception: admission_argv() reads a pipe only this runner writes, so
    the hold ends when this runner dies.

    Returns:
        The hold's exit code, None when it never started.
    """
    path = f"{ADMISSIONS}/{admission['id']}"
    grant = host.markers / f"{admission['id']}{GRANT_SUFFIX}"
    found = admission_argv(admission, host, grant)
    if isinstance(found, str):
        tell_end(base, path, found)
        return None
    try:
        host.markers.mkdir(mode=0o700, parents=True, exist_ok=True)
        grant.unlink(missing_ok=True)
        drain.stamp(host.drain, admission["id"], None)
        process = subprocess.Popen(found[0], cwd=admission["workdir"], env=found[1], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as error:
        tell_end(base, path, f"could not start the hold: {error}")
        return None
    tail, lock = prompts.Tail(LINES), threading.Lock()
    threading.Thread(target=collect, args=(process.stdout, tail, lock, None), daemon=True).start()
    heard = time.monotonic()
    try:
        while True:
            try:
                code = process.wait(BEAT)
                break
            except subprocess.TimeoutExpired:
                end, heard = admission_beat(base, path, drain.admitted(host.drain, admission["id"], grant, process.pid, time.time()), heard)
            if end:
                code = release(process)
                break
    finally:
        with contextlib.suppress(OSError):
            process.stdin.close()
        grant.unlink(missing_ok=True)
        drain.unstamp(host.drain, admission["id"])
    with lock:
        last = tail.text().strip().splitlines()[-1:]
    tell_end(base, path, f"exit {code}" + (f": {last[0]}" if last else ""))
    return code


def tell_end(base: str, path: str, reason: str) -> None:
    try:
        call(base, f"{path}/end", {"reason": reason[:REASON_LIMIT]})
    except (OSError, ValueError, TypeError) as error:
        print(f"runner: the hub did not take the end of {path}: {error}", file=sys.stderr)


def admit_cycle(base: str, host: Host, holds: Rows) -> None:
    if host.queue is None or host.council is None or host.docker is not None:
        return
    for asked in call(base, ADMISSIONS, None)["admissions"]:
        if not holds.free():
            return
        try:
            taken = call(base, f"{ADMISSIONS}/{asked['id']}/hold", {})
        except urllib.error.HTTPError:
            continue
        holds.start(functools.partial(hold_slot, base, taken, host))


def unlink_refusal(task: str, argv: list[str], confirm: github_actions.Confirm | None) -> str | None:
    """Returns:
        Why an unlink of a task reference (--drop-ref) must not run: the
        host Allow was not given or this runner has no notifier; None for
        every other change.
    """
    if signing.REF_DROP not in argv:
        return None
    given, why = confirm(f"Unlink {argv[-1]} from {task}") if confirm else (False, github_actions.NO_NOTIFIER)
    return None if given else why or f"{github_actions.ON_HOST}: not confirmed; nothing was sent"


def change(job: dict, register: Register, report: Callable[[dict], None], confirm: github_actions.Confirm | None = None) -> int | None:
    """Args:
        job: the claimed and verified task change with task and argv.
        register: the register script and the council it writes.
        report: called with {"output", "code", "refused"}.
        confirm: the host confirmation an unlink (--drop-ref) waits for;
            None refuses every unlink.

    Returns:
        The exit code of rasci.py, run from / on the argv task_argv() checked;
        None when the host Allow of an unlink is not given.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    argv = signing.task_argv(job["task"], job["argv"])
    why = unlink_refusal(job["task"], argv, confirm)
    if why:
        report({"output": why, "code": None, "refused": True})
        return None
    env = {"PATH": SAFE_PATH, "HOME": str(Path.home()), "AGENTS_COUNCIL_ROOT": str(register.council)}
    return spawn([sys.executable, "-I", "-B", str(register.rasci), *argv], "/", env, report, TASK_LIMIT)


def gate(job: dict, gates: Path, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified gate change with argv.
        gates: the gates script.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of gates.py, run from / on the argv gate_argv() checked.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    argv = signing.gate_argv(job["argv"])
    env = {"PATH": SAFE_PATH, "HOME": str(Path.home())}
    return spawn([sys.executable, "-I", "-B", str(gates), *argv], "/", env, report, TASK_LIMIT)


def queue(job: dict, scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified queue change with argv.
        scripts: the runner's scripts; queue and the register's council set.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of queue.py, run from / on the argv queue_argv()
        checked, with the operator's HOME and the council as its
        AGENTS_COUNCIL_ROOT.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    return council_script(scripts.queue, signing.queue_argv(job["argv"]), scripts, report)


def schedule(job: dict, scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified schedule change with argv.
        scripts: the runner's scripts; schedules and the register's council
            set.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of schedules.py, run from / on the argv
        schedule_argv() checked, with the operator's HOME and the council as
        its AGENTS_COUNCIL_ROOT.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    return council_script(scripts.schedules, signing.schedule_argv(job["argv"]), scripts, report)


def note(job: dict, scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified notes change with argv.
        scripts: the runner's scripts; notes and the register's council set.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of the script notes.SCRIPTS names for the argv, which
        gets NOTES_LIMIT seconds, for a target may be a server, the
        NOTES_NEED of this process, by which its timer finds the same store
        and the same keys, and NOTES_PATH, on which that timer finds restic.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    argv = notes.notes_argv(job["argv"])
    needs = {name: os.environ[name] for name in NOTES_NEED if name in os.environ}
    return spawn(isolated(scripts.notes / notes.SCRIPTS[argv[0]], argv), "/", {**needs, **council_env(scripts), "PATH": NOTES_PATH}, report, NOTES_LIMIT)


def keep_line(job: dict, scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified change of the agent settings with argv.
        scripts: the runner's scripts; the register's kept set.
        report: called with {"output", "code", "refused"}.

    Returns:
        0 once agentlines.apply() wrote the line, 1 when the file cannot be
        read or written or takes no further line, which keeps it as it was.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    argv = agentlines.argv_of(job["argv"])
    try:
        output, code = agentlines.apply(scripts.register.kept, argv), 0
    except (LookupError, OSError, signing.Refused) as error:
        output, code = f"nothing changed: {error}", 1
    report({"output": output, "code": code, "refused": False})
    return code


def prune(job: dict, scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        job: the claimed and verified prune job with argv and not_before.
        scripts: the runner's scripts; radio and the register set.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of pruning.announce() for the announce job, else of
        rasci.py prune on the apply job's argv.

    Raises:
        signing.Refused for an argv of any other shape.
    """
    not_before = job.get("not_before")
    argv = pruning.prune_argv(job["argv"], not_before)
    if not_before is None:
        return pruning.announce(argv, scripts.radio, lambda run, told: council_script(scripts.radio, run, scripts, told), report)
    return council_script(scripts.register.rasci, argv, scripts, report)


def isolated(script: Path, argv: list[str]) -> list[str]:
    return [sys.executable, "-I", "-B", str(script), *argv]


def council_env(scripts: Scripts) -> dict[str, str]:
    """Returns:
        The operator's HOME and the council as AGENTS_COUNCIL_ROOT, all a
        skill script gets of this process.
    """
    return {"PATH": SAFE_PATH, "HOME": str(Path.home()), "AGENTS_COUNCIL_ROOT": str(scripts.register.council)}


def council_script(script: Path, argv: list[str], scripts: Scripts, report: Callable[[dict], None]) -> int:
    """Args:
        script: the skill script to run.
        argv: its arguments, already checked against their signing shape.
        scripts: the runner's scripts; the register's council set.
        report: called with {"output", "code", "refused"}.

    Returns:
        The exit code of `python3 -I -B <script> <argv>`, run from / without
        a shell in council_env(), killed after TASK_LIMIT seconds.
    """
    return spawn(isolated(script, argv), "/", council_env(scripts), report, TASK_LIMIT)


class Waiting:
    """
    Args:
        park: the row thread's Park.
        stdin: the command's input, which the operator's answers reach.
    """

    def __init__(self, park: Park, stdin: object) -> None:
        self.park = park
        self.stdin = stdin
        self.since: float | None = None

    def needs(self, found: dict | None) -> tuple[dict | None, str | None]:
        """Args:
            found: prompts.Tail.prompt() of the output now.

        Returns:
            (needs_you, cli): the prompt as the hub shows it, with until, the
            epoch second a parked job goes to the CLI, None while none waits;
            and why the job must be cancelled and handed to the CLI now: a
            password or passphrase (SECRET_CLI) or a missing terminal
            (TERMINAL_CLI) at once, any other prompt after park.seconds
            without input (PARKED_CLI), else None.
        """
        if found is None:
            self.since = None
            return None, None
        if found["kind"] in (prompts.SECRET, prompts.TERMINAL):
            return found, SECRET_CLI if found["kind"] == prompts.SECRET else TERMINAL_CLI
        if self.since is None:
            self.since = time.monotonic()
        left = self.park.seconds - (time.monotonic() - self.since)
        if left <= 0:
            return found, PARKED_CLI.format(minutes=round(self.park.seconds / 60))
        return {**found, "until": time.time() + left}, None

    def answer(self, found: dict | None, reply: object) -> None:
        answer = reply.get("answer") if isinstance(reply, dict) else None
        if found is None or answer not in ANSWERS or not (found["kind"] in (prompts.CONFIRM, prompts.ENTER) or found.get("enter")):
            return
        with contextlib.suppress(OSError, ValueError):
            self.stdin.write(f"{answer}\n".encode())
            self.stdin.flush()
        self.since = time.monotonic()


def stop(process: subprocess.Popen) -> int:
    """Returns:
        The exit code once SIGTERM reached the process group, which
        queue.py hold forwards to its job, or SIGKILL after DRAIN seconds.
    """
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        return process.wait(DRAIN)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        return process.wait()


def spawn(argv: list[str], cwd: str, env: dict[str, str] | None, report: Callable[[dict], object], limit: float | None = None, park: Park | None = None, given: agentrun.agentbounds.Given | None = None) -> int:
    """Args:
        argv: the program and its arguments, run without a shell.
        cwd: the directory it runs in.
        env: its whole environment, or None for the runner's own.
        report: called with {"output", "code", "refused"}; code None while
            the program runs. With park, also needs_you, Waiting.needs() of
            the output, on each beat, its answer read by Waiting.answer();
            and cli, why the runner cancelled the job for the CLI, on the
            final report.
        limit: seconds until its whole process group is killed, or None to
            let it run.
        park: the row thread's Park; with it the program's input is a pipe
            the operator's answers reach, else it reads /dev/null.
        given: without park, what is written to the program's input, and
            who hears what it writes.

    Returns:
        The exit code, -9 after the kill. A child the program left running
        that still holds the pipe (setsid -f, a daemon) gets DRAIN seconds,
        then the result goes out with DETACHED and its reader stays behind.
        Nothing the program writes after a password prompt is kept
        (prompts.Tail).
    """
    tail = prompts.Tail(LINES)
    lock = threading.Lock()
    try:
        process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL if park is None and given is None else subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as error:
        report({"output": f"could not start: {error}", "code": 127, "refused": False})
        return 127
    if park is None and given is not None:
        with contextlib.suppress(OSError):
            process.stdin.write(given.text)
        with contextlib.suppress(OSError):
            process.stdin.close()
    reader = threading.Thread(target=collect, args=(process.stdout, tail, lock, given), daemon=True)
    reader.start()
    waiting = None if park is None else Waiting(park, process.stdin)
    deadline = None if limit is None else time.monotonic() + limit
    handed: dict = {}
    try:
        while True:
            try:
                code = process.wait(BEAT if deadline is None else max(0.0, min(BEAT, deadline - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                if deadline is not None and time.monotonic() >= deadline:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    code = process.wait()
                    with lock:
                        tail.note(f"killed after {limit:g} s\n")
                    break
                handed, cancelled = beat(tail, lock, waiting, report)
                if cancelled:
                    with lock:
                        tail.note(cancelled)
                if handed or cancelled:
                    code = stop(process)
                    break
    finally:
        if waiting:
            waiting.park.hold(False)
            with contextlib.suppress(OSError):
                process.stdin.close()
    reader.join(DRAIN)
    with lock:
        if reader.is_alive():
            tail.note(DETACHED)
        output = tail.text()
    report({"output": output, "code": code, "refused": False, **handed})
    return code


def cancel_asked(reply: object) -> str | None:
    """Returns:
        The line the output notes when the hub's reply to a report carries
        the cancel of the job: why, for a Docker job whose queue grant is
        gone (requirement 284), else the operator's signed cancel
        (requirement 280, CANCELLED); None without a cancel.
    """
    if not isinstance(reply, dict) or reply.get("cancel") is not True:
        return None
    why = reply.get("why")
    return f"stopped: {why}\n" if isinstance(why, str) and why else CANCELLED


def beat(tail: prompts.Tail, lock: threading.Lock, waiting: Waiting | None, report: Callable[[dict], object]) -> tuple[dict, str | None]:
    """
    Returns:
        ({cli, needs_you}, None) once Waiting.needs() hands the job to the
        CLI, which then reports nothing this beat; ({}, cancel_asked()) of
        the hub's reply otherwise.
    """
    with lock:
        output, found, waits = tail.text(), tail.prompt() if waiting else None, tail.waits()
    if waiting is None:
        return {}, cancel_asked(report({"output": output, "code": None, "refused": False}))
    needs, cli = waiting.needs(found)
    waiting.park.hold(waits or needs is not None)
    if cli:
        return {"cli": cli, "needs_you": needs}, None
    reply = report({"output": output, "code": None, "refused": False, "needs_you": needs})
    waiting.answer(found, reply)
    return {}, cancel_asked(reply)


def sender(base: str, job_id: str) -> Callable[[dict], dict]:
    """Returns:
        The report of the job to the hub, which returns the hub's reply,
        {} when it fails.
    """

    def send(result: dict) -> dict:
        try:
            post = functools.partial(call, base, f"/api/runner/{job_id}/report", result)
            found = runnercall.patient(post) if result["code"] is not None or result["refused"] else post()
        except (OSError, ValueError, TypeError):
            return {}
        return found if isinstance(found, dict) else {}

    return send


def changed_since(claimed: dict, host: Host) -> str | None:
    """Returns:
        shown_merge.refusal() or shown_files.refusal() of a claimed operator
        command, by what its card showed; shown_files.UNPREVIEWED for a merge
        whose card listed files instead, or none; of a Docker job only
        shown_files.unsigned(), as docker_jobs.run() compares the files
        outside its checkout; None for every other kind.
    """
    if claimed.get("kind"):
        return None
    if host.docker is not None:
        return shown_files.unsigned(claimed)
    if shown_merge.is_merge(claimed):
        return shown_merge.refusal(claimed, host.rules)
    if shown_merge.unpreviewed(claimed):
        return shown_files.UNPREVIEWED
    return shown_files.refusal(claimed)


def refused(claimed: dict, trust: verifier.Trust, scripts: Scripts, forged: Forge) -> str | None:
    kind, register = claimed.get("kind"), scripts.register
    if kind == assistant.KIND:
        return assistant.refusal(claimed)
    if kind in HEADLESS:
        return HEADLESS[kind].refusal(claimed, trust, time.time())
    if kind == GITHUB_JOB:
        return UNFORGED if forged.sample is None or forged.gh is None or forged.sources is None else github_refusal(claimed, trust, time.time(), forged)
    if kind == SOURCE_JOB:
        return source_refusal(claimed, trust, time.time(), forged)
    if kind == TASK_JOB:
        return UNREGISTERED if register is None else councilfolder.council_refusal(register.council) or task_refusal(claimed, trust, time.time())
    if kind == GATE_JOB:
        return UNGATED if scripts.gates is None else gate_refusal(claimed, trust, time.time())
    if kind == QUEUE_JOB:
        return UNQUEUED if scripts.queue is None or register is None else councilfolder.council_refusal(register.council) or queue_refusal(claimed, trust, time.time())
    if kind == SCHEDULE_JOB:
        return UNSCHEDULED if scripts.schedules is None or register is None else councilfolder.council_refusal(register.council) or schedule_refusal(claimed, trust, time.time())
    if kind == NOTES_JOB:
        return UNNOTED if scripts.notes is None or register is None else councilfolder.council_refusal(register.council) or notes_refusal(claimed, trust, time.time())
    if kind == LINES_JOB:
        return UNLINED if register is None or register.kept is None else councilfolder.council_refusal(register.kept) or lines_refusal(claimed, trust, time.time())
    if kind == PRUNE_JOB:
        return UNPRUNED if scripts.radio is None or register is None else councilfolder.council_refusal(register.council) or prune_refusal(claimed, trust, time.time())
    return refusal(claimed, trust, time.time())


def run(claimed: dict, scripts: Scripts, host: Host, forged: Forge, send: Callable[[dict], object], park: Park | None = None) -> None:
    kind = claimed.get("kind")
    if kind == assistant.KIND:
        assistant.run(claimed, send)
    elif kind in HEADLESS:
        HEADLESS[kind].launch(claimed, scripts.register, host.hub, send, spawn)
    elif kind == GITHUB_JOB:
        forge(claimed, github_actions.gh_runner(forged.gh), forged, send)
    elif kind == SOURCE_JOB:
        edit_source(claimed, github_actions.gh_runner(forged.gh) if forged.gh else None, forged, send)
    elif kind == TASK_JOB:
        change(claimed, scripts.register, send, forged.confirm)
    elif kind == GATE_JOB:
        gate(claimed, scripts.gates, send)
    elif kind == QUEUE_JOB:
        queue(claimed, scripts, send)
    elif kind == SCHEDULE_JOB:
        schedule(claimed, scripts, send)
    elif kind == NOTES_JOB:
        note(claimed, scripts, send)
    elif kind == LINES_JOB:
        keep_line(claimed, scripts, send)
    elif kind == PRUNE_JOB:
        prune(claimed, scripts, send)
    elif host.docker is not None:
        docker_jobs.run(claimed, host.docker, send, lambda staged, report: execute(staged, host, report, park))
    elif str(host.scripts_dir) in claimed["command"]:
        scripted(claimed, host, send)
    else:
        execute(claimed, host, send, park)


def threaded(job: dict) -> bool:
    """Returns:
        Whether run() hands the job to execute(), an operator command row,
        which runs in a thread of its own (requirement 279); every other
        kind runs in the cycle, one after the other.
    """
    return job.get("kind") not in DISPATCHED


def finish(claimed: dict, scripts: Scripts, host: Host, forged: Forge, send: Callable[[dict], object], park: Park | None = None) -> None:
    try:
        run(claimed, scripts, host, forged, send, park)
    finally:
        drain.unmark(host.markers, host.drain, claimed)
        if threaded(claimed):
            hub_unmark(host, claimed)


def guarded(claimed: dict, scripts: Scripts, host: Host, forged: Forge, send: Callable[[dict], object], park: Park | None = None) -> Callable[[], None]:
    def work() -> None:
        try:
            finish(claimed, scripts, host, forged, send, park)
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failing row must not end its runner thread
            print(f"runner: row {claimed['id']} ended with {type(error).__name__}: {error}", file=sys.stderr)

    return work


def tell_places(base: str, rows: Rows, waiting: list[str]) -> None:
    """Args:
        rows: the row threads, whose waiting holds the ids told last.
        waiting: the ids of the due rows this cycle left queued, as every
            place is taken; the hub hears of them each cycle, so one that
            started again knows them too, and once when none waits any more.
            A hub that does not take them is named once per change.
    """
    if not waiting and not rows.waiting:
        return
    try:
        call(base, PLACES, {"waiting": waiting})
    except (OSError, ValueError, TypeError) as error:
        if waiting != rows.waiting:
            print(f"runner: the hub does not hear which rows wait for a place: {error}; the next cycle tells it again, see the log of the hub if this stays", file=sys.stderr)
    rows.waiting = waiting


def cycle(base: str, trust: verifier.Trust, scripts: Scripts, host: Host, forged: Forge, rows: Rows | None = None) -> None:
    """Args:
        rows: the row threads of the serving runner, which outlive the
            cycle; None gives the cycle threads of its own and waits for
            them before it returns, as a --once pass does.
    """
    own, waiting = rows or Rows(ROWS), []
    for job in call(base, "/api/runner/jobs", None)["jobs"]:
        if job.get("kind") in cloudorders.KINDS or not_due(job, time.time()) or not docker_jobs.ours(job, host.docker):
            continue
        if threaded(job) and not own.free():
            waiting.append(job["id"])
            continue
        try:
            claimed = call(base, f"/api/runner/{job['id']}/claim", {"shown": True})
        except urllib.error.HTTPError:
            continue
        send = sender(base, claimed["id"])
        reason = refused(claimed, trust, scripts, forged) or docker_jobs.refusal(claimed, trust, host.docker, time.time()) or changed_since(claimed, host) or drain.mark(host.markers, claimed)
        if reason is None and threaded(claimed):
            reason = hub_mark(host, claimed)
            if reason is not None:
                drain.unmark(host.markers, host.drain, claimed)
        if reason is not None:
            send({"output": reason, "code": None, "refused": True})
            continue
        if threaded(claimed):
            own.start(guarded(claimed, scripts, host, forged, send, Park(own.park, PARK_SECONDS)))
        else:
            finish(claimed, scripts, host, forged, send)
    if host.docker is None:
        tell_places(base, own, waiting)
    if rows is None:
        own.join()


def cloud_lane(base: str, trust: verifier.Trust, host: Host, forged: Forge, scripts: Scripts) -> cloudlane.Lane:
    hub = cloudlane.Hub(jobs=lambda: call(base, "/api/runner/jobs", None)["jobs"], claim=lambda job_id: call(base, f"/api/runner/{job_id}/claim", {"shown": True}), sender=lambda job_id: sender(base, job_id), trust=trust)
    desk = cloudlane.desk_of(github_actions.gh_runner(forged.gh) if forged.gh else lambda _argv, _stdin: (127, "", UNFORGED), trust.replay, scripts.register and scripts.register.rasci, forged.sample)
    return cloudlane.Lane(hub, (host.markers, host.drain), desk, cloudlane.Rows(orders=Rows(ORDERS), messages=Rows(1)))


def restart(base: str, markers: Path, scope: dict | None = None) -> None:
    """
    Args:
        scope: docker_jobs.SCOPE from the rootless runner, whose restart
            fails only Docker jobs; None from the operator's runner, whose
            restart fails every other job.
    """
    drain.reset(markers)
    try:
        runnercall.patient(lambda: call(base, RESTART, scope or {}))
    except (OSError, ValueError, TypeError) as error:
        print(f"runner: the hub keeps the jobs an earlier runner left running: {error}", file=sys.stderr)


def post_previews(base: str, rules: Path | None, told: str) -> str:
    """Returns:
        The error this post failed with, printed unless it equals told, the
        one printed last; "" once a post succeeds.
    """
    try:
        previews(base, rules)
    except (OSError, ValueError, KeyError, TypeError) as error:
        if str(error) != told:
            print(f"runner: no merge previews: {error}", file=sys.stderr)
        return str(error)
    return ""


def arguments(argv: list[str] | None) -> argparse.Namespace:
    """Args:
        argv: the runner's command line without the program name, None for
            sys.argv.

    Returns:
        The parsed runner options.
    """
    parser = argparse.ArgumentParser(prog="runner")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--interval", type=float, required=True)
    parser.add_argument("--approvers", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--rasci", type=Path)
    parser.add_argument("--council", type=Path)
    parser.add_argument("--gates", type=Path)
    parser.add_argument("--queue", type=Path)
    parser.add_argument("--schedules", type=Path)
    parser.add_argument("--radio", type=Path)
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--kept", type=Path)
    parser.add_argument("--operator", type=Path)
    parser.add_argument("--github", type=Path)
    parser.add_argument("--gh", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--notify", type=Path)
    parser.add_argument("--openproject", type=Path)
    parser.add_argument("--op-config", type=Path)
    parser.add_argument("--secret-tool")
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def serve(args: argparse.Namespace, rules: Path | None) -> int:
    """Args:
        args: the runner options, as arguments() parses them.
        rules: the MEDUSA rules directory previews mask with,
            staged_diff.rules_root() outside tests.

    Returns:
        0 once a --once pass ends, or once the restart request stands and
        no row and no hold is left (drain.SWAPPING); otherwise it loops for
        good.
    """
    base, runnercall.DOOR.secret_tool = hub_api.base_url(args.port), args.secret_tool
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    scripts = Scripts(register=Register(rasci=args.rasci, council=args.council, kept=args.kept) if args.rasci and args.council else None, gates=args.gates, queue=args.queue, schedules=args.schedules, radio=args.radio, notes=args.notes)
    host = Host(shell=os.environ.get("SHELL") or pwd.getpwuid(os.geteuid()).pw_shell, operator=args.operator, council=args.council, markers=args.state / MARKERS, queue=args.queue, drain=args.replay.parent, hub=base, rules=rules)
    forged = Forge(sample=args.github, gh=args.gh, audit=args.replay.with_name(AUDIT), sources=args.sources, confirm=github_actions.notifier(args.notify, CONFIRM_SECONDS),
                   op_sample=args.openproject, op_config=args.op_config)
    told, previewed, swept, rows, holds, steps, live = "", None, None, Rows(ROWS), Rows(HOLDS), runnercall.Steps(), livechecks.Reader()
    waker = radiowake.Waker()
    restart(base, host.markers)
    rowverdict.clear_ended()
    drain.resume(host.drain)
    hub_reset(host)
    lane = cloud_lane(base, trust, host, forged, scripts)
    if args.once:
        lane.once()
    else:
        lane.start(args.interval)
    while True:
        if previewed is None or time.monotonic() - previewed >= PREVIEW_SECONDS:
            previewed = time.monotonic()
            told = post_previews(base, rules, told)
        swept = sweep_marks(host, swept)
        paused = drain.state(host.drain, time.time())
        if paused is None:
            steps.run("the waiting rows are not run", functools.partial(cycle, base, trust, scripts, host, forged, rows))
            steps.run("the asked holds are not started", functools.partial(admit_cycle, base, host, holds))
        steps.run("the hub gets no details of its sources", functools.partial(post_details, base, forged))
        steps.run(livechecks.LOST, functools.partial(live.step, base, github_actions.gh_runner(forged.gh) if forged.gh else None, steps))
        if scripts.radio and scripts.register:
            steps.run(radiowake.LOST, functools.partial(waker.step, scripts.register.council, isolated(scripts.radio, ["wake"]), council_env(scripts)))
        if args.once:
            live.join()
            rows.join()
            lane.close()
            return 0
        shut = runnercall.DOOR.shut()
        if (shut or paused == drain.SWAPPING) and rows.idle() and holds.idle() and lane.idle():
            lane.close()
            if shut:
                print(f"runner: {runnercall.SHUT}; if this goes on, check in the hub that this computer is still linked", file=sys.stderr)
                return 1
            print("runner: no row and no hold left; it restarts on the newly installed code", file=sys.stderr)
            return 0
        time.sleep(args.interval)


def main() -> int:
    return serve(arguments(None), staged_diff.rules_root())


if __name__ == "__main__":
    raise SystemExit(main())
