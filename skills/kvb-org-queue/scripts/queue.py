#!/usr/bin/env python3
"""Queue the heavy jobs of parallel agents and grant them in a fixed order, without messages.

Usage:
    queue.py hold --kind KIND --task TASK [--need-gb N] [--hotfix SLUG] [--session ID]
        [--receipt LEVEL --log PATH] -- CMD...
    queue.py list [--json]
    queue.py history
    queue.py cancel ID [--session ID]
    queue.py override ID
    queue.py learned --json
    queue.py config set KEY VALUE
    queue.py block     hook (PreToolUse on Bash through hooks.py pre-bash)

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the shared state directory the
        kvb-org-organize councilroot.py resolves, on which every agent on the
        host agrees. The queue is
        <root>/queue.json, every read-modify-write holds <root>/queue.lock.
        Each hold keeps an exclusive flock on <root>/holds/<tag>.lock, shared
        with its command, from before its entry exists until it leaves; an
        entry whose lock nobody holds is dead. Pids cannot tell, because every
        sandboxed tool call has its own PID namespace.
        Every finished job appends a row (history.py) to
        <root>/queue-history.jsonl; the watch hook of watch.py keeps a copy in
        ~/.local/state/agents-council/queue-history.jsonl, and reading merges
        both by row id.
    AGENTS_COUNCIL_CONFIG: the config of the kvb-org-organize watch.py;
        ~/.claude/agents-council/config.json unless set.
    CLAUDE_CODE_SESSION_ID: the caller's session, taken over --session; other
        runtimes pass --session.
    CLAUDE_PROJECT_DIR: block reads the project's .claude/settings.json and
        settings.local.json there, next to the managed and user settings.

Args:
    hold: enqueue CMD, then every POLL_SECONDS evaluate the whole queue under
        the lock until this entry is granted; while the head waits blocked,
        that poll escalates over kvb-org-radio by ESCALATION, starts the
        watch.py low-risk cleanup once per head when disk alone (its stage
        or the floor) blocks it and nothing waiting fits, logs its report
        once and posts to Main once when disk still blocks the head
        (stalled()); its mayday sets no radio silence, and any silence
        stops grants; a drain starts only after DEBOUNCE_SECONDS of polls
        proposing it (latched()); measure disk, RAM and CPU, run
        CMD in the current directory with inherited stdin in a session of its
        own, its stdout and stderr through channels() (a pty for a stream
        whose destination is a terminal, so buffering and colours stay as
        before; a pipe otherwise) that a detached copier (detach(), pump())
        copies at once to hold's own stdout and stderr (or --log) and,
        combined, to the job's log <root>/logs/<entry id>-<ns>.log (JobLog:
        mode 0600, created without following a link, at most LOG_CAP bytes
        keeping the newest; named in the entry and the history row as
        `log`, the row also naming the task); without a channel or copier
        CMD writes to them itself and gets no log. The copier outlives
        hold: a process CMD left in the background still reaches the
        caller's descriptors and the log until it ends, and never meets
        SIGPIPE because hold left; a reader of hold's output that leaves
        makes CMD meet EPIPE or SIGPIPE on its next write, and a killed hold
        leaves CMD running and its output flowing, both as when CMD wrote
        to hold's descriptors itself. Forward SIGINT, SIGTERM and SIGHUP
        (forwarded(): not one hold inherited as ignored, as under nohup) to
        CMD's process group, measure every
        POLL_SECONDS and at its end, end its process tree once the tree stood
        still for standstill.HUNG_SECONDS (supervise()), record its history
        row and leave the queue once the copier forwarded what CMD wrote
        (flushed(), at most PUMP_SECONDS). The entry carries its code (a hash of this
        file, its parts under core/ and the SIBLINGS); a poll that finds other code installed in
        ~/.agents/skills leaves the queue ungranted and restarts the same hold
        with the installed queue.py, which keeps its entry id, place and
        enqueue time (hand_over()).
        --kind: a key of slot_need_gb in the config; a light one
            (light_kinds or watch.LIGHT_KIND) refuses a command watch.light()
            does not recognise, naming watch.queue_hold().
        --task: an open task of the kvb-org-rasci register; its rank orders
            the queue, and the operator's agent order (`rasci.py agents
            order`) of the holding session breaks ties. While one of its
            `after` tasks in the register is neither done nor stopped, the
            entry waits with `waits for <task>` (the reason names the
            `rasci.py set --drop-after` that lifts it), after every other
            entry, and reserves nothing.
        --need-gb: disk the job takes, in GB; when omitted the need learned
            for the command's signature, else slot_need_gb[kind].
        --hotfix: the slug of the register row hotfix/<slug> the job proves;
            hotfix jobs go first.
        --session: the caller's session for runtimes other than Claude Code.
        --receipt: a gate level of kvb-check-gate's gates.py above none; the
            command's stdout and stderr go to --log instead, and when it
            exits 0 on the tree it started on (gates.py tree of the workdir
            before and after) hold records a receipt for that tree, level
            and log, with INFINITO_TEST_GPU of its environment.
        The entry's title is the description the hook kept for the hold's
        own words after `hold` and directory in its own Claude Code session,
        claimed first thing so it titles this job alone (title_of(),
        titles.py), None for a hold started by hand; display text only.
    list: a header whose reason column names the AIMD target, the band and
        the limits source (targets()), then one line per entry: position (run for active jobs),
        id, status, kind, task, need GB, minutes waited, ETA minutes (until a
        running job ends or a waiting one starts, from learned medians; - while
        one is unknown), workdir, reason (the one the holder saw at its last
        poll, host load included, such as `waits in line behind <id>`,
        `load 72 % RAM >= 70 % band`, `would reach 93 % RAM > target 84.0 %`,
        `settles: the last grant was 2 s ago, one grant per 5 s`,
        `reserved for <id>` or `drained for <id>`, the head's after `escalated <step>: ` once the
        stall reached it; `backfilled` for a job started past a blocked one;
        led by `suspect hung (<runtime> min)` for an active job past
        standstill.suspect_seconds() (suspected()); prefixed when the entry
        runs other code than the installed one).
        Entries of dead holders are dropped first, with their job logs
        (prune()); sweep_logs() drops the logs of finished jobs after
        LOG_SECONDS.
        --json: print the same rows as a JSON list (listed()), each with
            the trace of the evaluate() pass that set its reason.
    history: a markdown table per command signature and one per kind of what
        the last 30 days of history teach, with each slot limit's source.
    cancel ID: remove the caller's waiting entry ID; its hold exits 3.
    override ID: mark the waiting entry ID, of any session, with OVERRIDE
        {ts}; every pass grants the marked entries first, oldest mark
        first, skipping the band, slot limits, reservations, rank and
        `after` waits, while the live guard (load_limits), the memory
        stage, radio silence, the disk stage and floor and the lines of
        running jobs allow (forced()); else its reason starts with
        `override held by`. Its history row carries override true. The
        operator runs it, through the hub's signed Start now.
    learned --json: print what learnings() lists, writing nothing.
    config set KEY VALUE: set one setting of the config file (SETTINGS,
        KIND_SETTINGS) to the number VALUE after the config check
        (config_problem(), bound_problem()), rewriting the file atomically
        as indented JSON in its mode, every other key kept; a link or an
        unusable file is refused.
    block: read the hook payload on stdin and, unless it refuses the call,
        keep the Bash call's description for each `queue.py hold` in it
        (keep_title(), which never blocks on its own failure). The permission matcher sees only
        `queue.py hold`, so every hold in the command is parsed like hold
        itself, and a held command any of whose word-started tails meets a
        Bash deny rule of the settings is refused, one meeting an ask rule
        asks the operator, with or without queue_enforce; a hold that cannot
        be parsed or checked is refused. With queue_enforce true in the config,
        refuse a command that watch.heavy() calls heavy or that runs
        `gate.py run|hold`, unless it matches never_block or runs `queue.py
        hold`.

Config keys: budget_percent {ram, cpu}, required: the footprint booked for a
job whose kind is not learned yet (history.footprint); load_limits.band_low
and band_high, optional (BAND: 70 and 90), percentages above 0 with band_low
below band_high: while a queue job runs or was granted in the pass, a job
starts only while the live load (measured, plus what young jobs and admits
still add, plus the pass's grants; live_load()) lies below band_low on CPU
and RAM and, with the job's learned footprint added, stays at or below
band_high (band_reason()), a job alone always fits; slot_limits {kind: N},
optional, the operator's hard cap of concurrent jobs of a kind, a kind
missing there has no count cap (history.slot_limits only reports what
history would fit); ram_cap_percent {kind: percent above 0 up to
100}, optional, caps the RAM share history.footprint and history.ceiling
book for a job of that kind, the learned shares stay raw; exclusive_kinds [kind] and light_kinds [kind],
optional: a job of an exclusive kind runs only beside jobs of light kinds, and
no job of another kind starts beside it; queue_enforce (bool), optional, read by block only. The watch.py keys
disk, thresholds_gb (stop is the floor every grant leaves free), slot_need_gb (the disk seed per kind), load_limits (every grant
also needs CPU busy below cpu_percent and RAM used plus the job's learned RAM
share, the live admit records (admit()) and the young jobs' ramp
(ramping_ram()) below mem_percent, the live guard above the band), memory_limits (no
grant at memory stage stop), heavy_commands and never_block are used as
watch.py documents them. A signature is `<repository>: <command signature>`
(aliases()).

Self-tuning (requirement 083): the limits file <root>/limits.json of the
kvb-org-organize limits.py, while in force, sets the band from cpu and ram
lower and upper and the live guard from their stop. Every poll steps the
AIMD target (aimd.py, at most once per POLL_SECONDS, kept in
<root>/limits-target.json): a job starts only while the load plus its
footprint stays at or below the target (`would reach <n> % RAM > target
<t> %`), and while a queue job runs at most one grant lands per
load_limits.sample_seconds after the last (settle_reason()). The footprint
is history.footprint: the p95 of the command's shares times its learned
margin.

Exit codes:
    hold: the command's exit code unchanged, 128+N when signal N ended it,
        standstill.HUNG_EXIT (124) when hold ended it for standing still;
        a command exiting 75 (EX_TEMPFAIL: it did no work, such as a declined
        `operator.py granted`) leaves no history row;
        before the command started 2 on a usage or config error or when it
        cannot start or cannot restart with the installed code, 3 when cancel
        removed the entry, 128+N when signal N reached hold; after a restart,
        the installed hold's exit code.
    list, history: 0 done, 2 config error.
    cancel: 0 removed, 2 no waiting entry of the caller with that id.
    override: 0 marked, 2 no waiting entry with that id; the queue stays
        unchanged.
    learned: 0 done, 2 config error.
    config set: 0 written, 2 an unknown key, a value the config check
        refuses or a config it cannot read; the file stays byte-identical.
    block: 0 allow, or ask when it prints an ask decision, or a council root
        that watch.py refuses; 2 refuse the tool call; every other error allows.
    list, history, cancel, override, learned, config, hold: 2 on a council
        root that watch.py refuses.
"""

from __future__ import annotations

# Trip-wire: run as a script, this file shadows the stdlib queue module, so nothing here
# may import a module that imports queue (logging.handlers, concurrent.futures, multiprocessing).
import argparse
import importlib.util
import os
import signal
import sys
from pathlib import Path
from types import ModuleType

CORE = Path(__file__).resolve().parent / "core"


def part(name: str) -> ModuleType:
    """Args:
        name: a module under CORE, loaded fresh and registered as kvbq_<name>,
            so every part loaded after it imports this very instance.

    Returns:
        The loaded part.
    """
    spec = importlib.util.spec_from_file_location(f"kvbq_{name}", CORE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


common = part("common")
parts = {"common": common, **{name: part(name) for name in common.PART_NAMES}}
globals().update({key: value for loaded in parts.values() for key, value in vars(loaded).items() if not key.startswith("__")})

from kvbq_block import cli, cmd_block
from kvbq_commands import (
    cmd_cancel,
    cmd_config,
    cmd_history,
    cmd_learned,
    cmd_list,
    cmd_override,
)
from kvbq_common import CODE, CODE_FILES, EXE, HOST_SKILLS, SKILLS, Stale, fail, watch
from kvbq_hold import cmd_hold
from kvbq_joblog import forwarded


def main() -> int:
    args = argparse.Namespace(cmd="block") if sys.argv[1:] == ["block"] else cli().parse_args()
    refused = watch.guard_root(hook=args.cmd == "block")
    if refused is not None:
        return refused
    if args.cmd == "block":
        try:
            return cmd_block()
        except Exception as error:  # noqa: BLE001
            print(f"kvb-org-queue: the block hook failed ({error!r}), so the command counts as heavy and is refused.",
                  file=sys.stderr)
            return 2
    commands = {
        "hold": cmd_hold, "list": cmd_list, "history": cmd_history, "cancel": cmd_cancel, "override": cmd_override,
        "learned": cmd_learned, "config": cmd_config,
    }
    try:
        return commands[args.cmd](args)
    except Stale as stale:
        host, caught = stale.args
        for signum in forwarded():
            signal.signal(signum, signal.SIG_DFL)
        if caught:
            return 128 + caught[0]
        script = HOST_SKILLS / CODE_FILES[0]
        print(
            f"queue: this hold ran queue code {CODE} from {SKILLS}, but the queue code installed on this host is "
            f"{host} in {HOST_SKILLS}. Holders on different code each apply their own rules to the shared queue "
            f"and together overrun the RAM and CPU budget, so this hold grants nothing on its own code. "
            f"Restarting this hold with {script}; run every queue.py command from that path.",
            file=sys.stderr, flush=True,
        )
        try:
            os.execv(EXE, [EXE, str(script), *sys.argv[1:]])
        except OSError as error:
            fail(f"cannot restart with {script}: {error.strerror}; run the same hold with {script}")


if __name__ == "__main__":
    sys.exit(main())
