#!/usr/bin/env python3
"""Queue the heavy jobs of parallel agents and grant them in a fixed order, without messages.

Usage:
    queue.py hold --kind KIND --task TASK [--need-gb N] [--max-gb N] [--seed-gb N] [--hotfix SLUG] [--session ID]
        [--receipt LEVEL --log PATH] -- CMD...
    queue.py list [--json]
    queue.py history
    queue.py cancel ID [--session ID]
    queue.py cancel ID --operator --reason TEXT
    queue.py park ID --reason TEXT [--session ID]
    queue.py unpark ID [--session ID]
    queue.py move ID --before ID
    queue.py override ID...
    queue.py jump ID...
    queue.py barrier ID... [--lift]
    queue.py overrides set SCOPE [--repo R] [--job ID] [--slots N] [--ram P] [--cpu P] [--disk GB]
        [--cores-min N] [--cores-max N] [--hours H | --permanent]
    queue.py overrides reset (ID... | --all)
    queue.py learned --json
    queue.py ended [--session ID]
    queue.py config set KEY VALUE
    queue.py session-start  hook (SessionStart through hooks.py session-start)
    queue.py block     hook (PreToolUse on Bash through hooks.py pre-bash)
    queue.py gate      hook (PreToolUse on Bash through hooks.py pre-bash, on Agent through pre-agent)

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the shared state directory the
        kvb-org-organize councilroot.py resolves. The queue is <root>/queue.json,
        every read-modify-write holds <root>/queue.lock. Each hold keeps an
        exclusive flock on <root>/holds/<tag>.lock, shared with its command,
        from before its entry exists until it leaves; an entry whose lock
        nobody holds is dead. Every finished job appends a row (history.py) to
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
    hold: say the expected wait of a job that will wait on stderr
        (foretold(), told_held()), enqueue CMD, then have the whole queue
        evaluated under the lock every POLL_SECONDS, by one hold for all
        (core/waiting/turns.py), until this entry is granted (a raising poll or job keeps the
        entry: wait(), cmd_hold(), failsafe.py); while the head waits blocked,
        that poll escalates over kvb-org-radio by ESCALATION, starts the
        watch.py low-risk cleanup once per head when disk alone (its stage
        or the floor) blocks it and nothing waiting fits, logs its report
        once and posts to Main once when disk still blocks the head
        (stalled()); its mayday sets no radio silence, and any silence
        stops grants; a drain starts only after DEBOUNCE_SECONDS of polls
        proposing it (latched()); measure disk, RAM and CPU, run CMD in the
        current directory with inherited stdin in a session of its own, its
        stdout and stderr through channels() (a pty for a stream whose
        destination is a terminal, a pipe otherwise) that a detached copier (detach(), pump())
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
        CMD's process group, measure every POLL_SECONDS and at its end, end
        its process tree once the tree stood still for standstill.HUNG_SECONDS
        (supervise()), record its history row and leave the queue once the copier forwarded what CMD wrote
        (flushed(), at most PUMP_SECONDS). The entry carries its code (a hash of this
        file, its parts under core/ and the SIBLINGS); a poll that finds other code installed in
        ~/.agents/skills leaves the queue ungranted and restarts the same hold
        with the installed queue.py, which keeps its entry id, place and
        enqueue time (hand_over()).
        --kind: a key of slot_need_gb in the config, optionally with a
            subkind as `<kind>/<sub>`; without one the subkind comes from
            the command (history.subkind(): `pytest tests/e2e` test/e2e,
            `make lint` or ruff test/lint, else test/unit). The entry also
            names its repository and branch, the keys of its learning
            layers (requirement 270). A light kind
            (light_kinds or watch.LIGHT_KIND) refuses a command watch.light()
            does not recognise, naming watch.queue_hold(). For the hub
            runner's row wrapper `runner-row <job id>` (requirement 279) held
            inside the runner's unit, that command is KVB_ROW_COMMAND of the
            environment (hubrows.command()), so the row's argv never enters
            the entry, nor its text a refusal.
        --task: an open task of the kvb-org-rasci register; its rank orders
            the queue, and the operator's agent order (`rasci.py agents
            order`) of the holding session breaks ties. While one of its
            `after` tasks in the register is neither done nor stopped, the
            entry waits with `waits for <task>` (the reason names the
            `rasci.py set --drop-after` that lifts it), after every other
            entry, and reserves nothing.
        --need-gb: disk the job takes, in GB; when omitted the need
            learned for the command's signature, for an operator row else
            that of its kind, else slot_need_gb[kind]. The hub runner names
            the need the approval of its row holds; a 0 of it is held by no
            disk stage and no floor (diskless(), requirement 476).
        --max-gb: the most resident GiB the command's process tree may
            hold (memcap.py); the first poll past it prints and logs the
            reason, sets it as the entry's reason, ends the tree like a hung
            one (stop()) and exits memcap.CAPPED_EXIT; the history row
            carries memcap.CAPPED and the peak, which learning keeps.
        --seed-gb: the RAM in GiB the job books in place of its learned
            kind's share until its command signature has history.MIN_RUNS
            runs of its own under the kind (load.footprint()); an unlearned
            kind but a review still books budget_percent; the kind's
            ram_cap_percent binds all of them.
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
        the limits source (targets()) and `outside <n> %`, the host CPU over
        the load window (load_limits.sample_seconds) less the active jobs'
        trees (outside_of(); `-` while a reading is missing), then one line per entry: position (run for active jobs),
        id, status, kind, task, need GB, minutes waited, ETA minutes (until a
        running job ends or a waiting one starts, from learned medians; - while
        one is unknown), workdir, reason (the one the last poll found for
        it, host load included, such as `waits in line behind <id>`,
        `load 72 % RAM >= 70 % band`, `would reach 93 % RAM > target 84.0 %`,
        `settles: the last grant was 2 s ago, one grant per 5 s`,
        `reserved for <id>` or `drained for <id>`, the head's after `escalated <step>: ` once the
        stall reached it; `backfilled` for a job started past a blocked one;
        led by `suspect hung (<runtime> min)` for an active job past
        standstill.suspect_seconds() (suspected()); prefixed when the entry
        runs other code than the installed one).
        Entries of dead holders are dropped first, with their job logs
        (prune()); sweep_logs() drops the logs of finished jobs after
        LOG_SECONDS. A raising pass lists in arrival order, marked (failsafe.banner(), marked()).
        --json: print the same rows as a JSON list (listed()), each with
            the trace of the evaluate() pass that set its reason, what it
            needs (needs_of()), where each value comes from (learning_of():
            the source layer, learned, override, effective) and what the
            host has free (free_of(), CPU
            and RAM as the last hold poll measured them, kept as SAMPLE)
            and outside_cpu, the header's outside share or null, then its
            times (timing_of(): enqueued, granted, the expected start and
            run seconds by the ETA step-down and its source).
    history: a markdown table per command signature and one per kind of what
        the last 30 days of history teach, with each slot limit's source.
    cancel ID: remove the caller's waiting entry ID; its hold exits 3.
        --operator: remove the waiting entry ID of any session and send its
            agent a radio call with --reason (operator_cancel()); the
            operator runs it, through the hub's signed Cancel. A running
            job is never cut short while its session lives; one whose
            session is gone (ALONE) ends at its hold's next poll.
    ended: print once which jobs of the caller's session ended while it was
        gone, each with its exit code and log, and which go on (told()).
    session-start: the SessionStart hook (hooks.py session-start); the same
        as context.
    park ID: set the caller's waiting entry ID aside for the event --reason
        names (PARKED, parked_waits()): it keeps polling, holds no line,
        reserves nothing and shows `parked: <reason>`, after every other
        entry; unpark ID ends it, and the entry waits in its old place.
        A Start now ends it too. Its parked seconds go on its history row.
    move ID --before ID: pin the waiting entry ID right before the waiting
        entry --before (MOVED, moved_order()) when job_class() puts both in
        one band; it stays ahead of that entry and of every one that stands
        behind it now, also once some of them started or left, while an
        entry that joins later ranks as ever. No entry without --hotfix
        lands above one with it, and the pin ends when ID starts. The operator runs it, through the
        hub's signed drag.
    override ID... [--mode flexible|absolute]: mark each waiting entry ID,
        of any session, with OVERRIDE {ts, at, mode}, flexible by default;
        a record without mode counts as absolute. A flexible one leads the
        order and starts while the band, its slots and the disk allow, else
        reserves like a head. Every pass puts the absolute ones at the
        front, oldest mark first and one batch in the order given, and
        grants them skipping the band and its target, slot limits,
        reservations, rank, `after` waits and the wait in their line, while
        the hard guards allow: the live guard (load_limits), the memory
        stage, radio silence, the disk stage and floor, and beside another
        absolute job the band's high (forced(), requirements 265 and 285);
        else its reason starts with `override held by`. Its history row
        carries override true. The operator runs it, through the hub's
        signed Start now.
    priority set [--agent A] [--kind K] [--subkind S] --mode
        absolute|flexible|normal: put the rule into priority_rules, in
        place of the one with the same matchers (priority.py); rm drops
        that rule; list [--json] prints every rule. A rule's mode applies to
        every job it matches (mode_of()): absolute jobs start like an
        absolute override and go first, not alone: the rest starts beside
        them within the band; flexible jobs lead
        the order and reserve like a head.
    jump ID...: pin each waiting entry with JUMP {ts, at}: it moves ahead
        of every waiting entry, the newest jump first, and still waits for
        the band, the limits and its line (jumped()); the pin ends when it
        starts.
    barrier ID... [--lift]: pin each waiting entry with BARRIER {ts,
        ahead}: no entry behind it starts first, not by backfill, rank,
        hotfix or agent order; only a Start now or a jump passes it
        (barred(), evaluate()); it ends when the entry starts or on --lift.
    overrides set SCOPE ...: set operator values for a kind or
        `<kind>/<sub>`, optionally for one repository (--repo) or one job
        (--job, which ends with the job): --slots (kind or subkind only),
        --ram and --cpu (percent of the host), --disk (GB), --cores-min and
        --cores-max (the core span, whole cores from 1); for --hours (1
        to 168, default 24) or --permanent (override_records()). An
        override beats every learned layer; learning goes on underneath.
    overrides reset ID... | --all: drop overrides; the learned values
        apply at the next poll.
    learned --json: print what learnings() lists and late_waits, the share
        of jobs that waited more than ten minutes before the lane for short
        jobs first let one start and since (shortlane.late_waits()),
        writing nothing.
    config set KEY VALUE [KEY VALUE ...]: set one setting of the config
        file (SETTINGS, KIND_SETTINGS) or one or more load_limits.thermal
        values at once (config_change()) to the number VALUE, or
        strategy.order to one of
        ORDER_RULES (fifo, the default, lifo, shortest, fair, wsjf,
        smallest_ram), after the config check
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
    gate: the load band gate of light runs and Agent spawns (lightgate.py,
        requirement 256) on the hook payload on stdin: it reads the band,
        load_limits.light_nice and sample_seconds at every call and the CPU
        through watch.quick_cpu(); without a config the lightgate defaults
        apply.

Config keys: budget_percent {ram, cpu}, required: the footprint booked for a
job whose kind is not learned yet (history.footprint); load_limits.band_low
and band_high, optional (BAND: 70 and 90), percentages above 0 with band_low
below band_high; load_limits.light_nice, optional (lightgate.NICE), the nice
level 1 to 19 of a light run between them (gate); load_limits.thermal,
optional, laid value by value over the steps of ../thermal.json, which holds
every thermal value and the bounds config set checks it against: polls, the
readings whose median each metric is, and the steps hold (a job without a
Start now waits) and light (only light kinds start), each an upper and a
lower {metric: whole °C} map over package, min, median, second (the second
hottest core; requirement 554) and max (the coretemp
hwmon found by name under KVB_QUEUE_SYS where set, else /sys:
thermal.readings()); a step starts once a value reaches its upper and lasts
until every value is at or under its lower, each metric with both or
neither, each lower below its upper, no light upper over its hold upper
(heat_step(), the step and one reading per poll interval kept in the
store), missing core inputs leaving the package to decide, no sensor
turning that gate off (requirements 308, 337, 410); without it,
load_limits.temp_cap_c and light_span_c, legacy, build package-only steps
with polls 1 (gate_of()), the first thermal config set turns them into
those steps (migrated()), and config set refuses both while it is set;
load_limits.held_nice, optional (thermal.json), 1 runs held jobs under nice
and ionice (niced()), 0 runs them plain; load_limits.cpu_overbook_percent,
optional (OVERBOOK: 110), a whole percent from 100 to 150 every CPU limit
of the band and its target is booked at (overbooked(), decision 334/10);
load_limits.core_ceiling
(percent of the online cores, default cores.SHARE) and core_floor (cores,
default cores.FLOOR), optional, read at every grant, span the budget of
pinned cores (sizing(), cores.capped()); each kind has a core span min..max
(corespan.SPANS, its OTHER entry for an unlisted kind; --cpus caps it; the cores_min and
cores_max overrides beat both; clamped to the budget, so no floor waits
forever): a job starts only once at least min budget cores are free
(corespan.floor_reason(); a light kind then shares cores) and is pinned to
the free ones up to max, cores.WORKER_VARIABLES holding max (ceiling()) and
cores.JOB naming its entry; every measurement of a running job widens its pin toward
max with the free budget cores a waiting job's min leaves (widen()), and
the first job in line for cores, past any that waits on something else,
shrinks running jobs' cores above their own min, the largest surplus first, until it fits (reclaim());
while a queue job runs or was granted in the pass, a job
starts only while the live load (measured, plus what young jobs and admits
still add, plus the pass's grants; live_load()) lies below band_low on CPU
and RAM and, with the job's learned footprint added, stays at or below
band_high (band_reason()), a job alone always fits; while a pinned job
runs, the CPU load is at least cores.committed(): every core as measured,
a held one too, so a widened pin never inflates it, one budget for the queue and
for self-admits (admit(), cores.budget_reason()); slot_limits {kind: N},
optional, the operator's hard cap of concurrent jobs of a kind, a kind
missing there has no count cap (history.slot_limits only reports what
history would fit); ram_cap_percent {kind: percent above 0 up to
100}, optional, caps the RAM share history.footprint and history.ceiling
book for a job of that kind, and its share before it is learned, the learned shares stay raw; exclusive_kinds [kind] and light_kinds [kind],
optional: a job of an exclusive kind runs only beside jobs of light kinds, and
no job of another kind starts beside it; queue_enforce (bool), optional, read by block only;
no setting moves a job by the time it waited: equal priority runs first in,
first out (priority(), decision 334/11); learn_window {kind: N
runs from 1}, optional (history.WINDOW_RUNS): the memory window of every
learning layer of the kind (history.layer_stats()); priority_rules
[{agent?, kind?, subkind?, mode}], optional (priority.problem()): a job's
own mode beats every rule, else the most specific matching rule decides,
the strictest among equally specific ones; a config still holding
priority_agents is ported into it once (ported()). The watch.py keys
disk, thresholds_gb (stop is the floor every grant leaves free), slot_need_gb (the disk seed per kind), load_limits (every grant
also needs CPU busy below cpu_percent and RAM used plus the job's learned RAM
share, the live admit records (admit()) and the young jobs' ramp
(ramping_ram()) below mem_percent, the live guard above the band; swap_used_percent,
swap_out_mb_min, swap_out_samples and editor_gb, the swap and editor lines
spawnguard.lines() shares with the spawn gate, join that guard through
swapgate.held(), requirement 327), memory_limits (no
grant at memory stage stop), heavy_commands and never_block are used as
watch.py documents them. A signature is `<repository>: <command signature>`
(aliases()).

Short jobs (requirement 454): a waiting job whose command shortlane.proven()
measured as short starts past every job before it through the lane of
core/waiting/lane.py, at most shortlane.PLACES at once, while every limit of the host
and the line of its worktree allow (through()); its reason and trace name the
lane. The lane stays shut while a longer job waits for it alone
(kept_waiting()) and rests shortlane.REST_SECONDS after every OPEN_SECONDS
while one waits (resting()), so no longer job starves.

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
        standstill.HUNG_EXIT (124) when hold ended it for standing still,
        memcap.CAPPED_EXIT (137) when it ended it at --max-gb;
        a command exiting 75 (EX_TEMPFAIL: it did no work, such as a declined
        `operator.py granted`) leaves no history row;
        before the command started 2 on a usage or config error or when it
        cannot start or cannot restart with the installed code, 3 when cancel
        removed the entry, 128+N when signal N reached hold; after a restart,
        the installed hold's exit code.
    list, history: 0 done, 2 config error.
    cancel: 0 removed, 2 no waiting entry of the caller with that id;
        with --operator 2 for an empty reason or an entry that is not
        waiting, the queue unchanged.
    park, unpark: 0 done, 2 no waiting entry of the caller with that id, an
        empty reason, an entry the operator starts now or one that is not
        parked; the queue stays unchanged.
    move: 0 pinned, 2 the same id twice, an id that waits nowhere or two
        bands; the queue stays unchanged.
    override, jump, barrier: 0 marked, 2 an id named twice or no waiting
        entry with an id; the queue stays unchanged.
    overrides: 0 written, 2 a scope, value or id that does not fit; the
        queue stays unchanged.
    learned: 0 done, 2 config error.
    priority: 0 written or listed, also for rm of a rule that is not there;
        2 no matcher, a subkind without its kind or a config error, the
        file unchanged.
    config set: 0 written, 2 an unknown key, a value the config check
        refuses or a config it cannot read; the file stays byte-identical.
    block: 0 allow, or ask when it prints an ask decision, or a council root
        that watch.py refuses; 2 refuse the tool call; every other error allows.
    gate: 0 always; a deny, nice rewrite or note travels as printed JSON, and
        an error prints its cause to stderr and leaves the call untouched.
    list, history, cancel, park, unpark, move, override, learned, config, hold: 2 on a council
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
        name: a module under CORE, <folder>/<name> for one in a subfolder,
            loaded fresh and registered as kvbq_<name>, so every part loaded
            after it imports this very instance.

    Returns:
        The loaded part.
    """
    spec = importlib.util.spec_from_file_location(f"kvbq_{Path(name).name}", CORE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


common = part("common")
parts = {"common": common, **{Path(name).name: part(name) for name in common.PART_NAMES}}
globals().update({key: value for loaded in parts.values() for key, value in vars(loaded).items() if not key.startswith("__")})

from kvbq_block import cli, cmd_block, cmd_gate
from kvbq_commands import cmd_history, cmd_list
from kvbq_common import CODE, CODE_FILES, EXE, HOST_SKILLS, SKILLS, Stale, fail, watch
from kvbq_configure import cmd_config, cmd_learned, cmd_priority
from kvbq_controls import (
    cmd_barrier,
    cmd_cancel,
    cmd_jump,
    cmd_move,
    cmd_override,
    cmd_overrides,
    cmd_park,
    cmd_pause,
    cmd_resume,
    cmd_unpark,
)
from kvbq_holder import cmd_hold
from kvbq_joblog import forwarded
from kvbq_results import cmd_ended, cmd_session_start


def main() -> int:
    hooked = sys.argv[1:] in (["block"], ["gate"], ["session-start"])
    args = argparse.Namespace(cmd=sys.argv[1], session=None) if hooked else cli().parse_args()
    refused = watch.guard_root(hook=hooked)
    if refused is not None:
        return refused
    if args.cmd == "gate":
        try:
            return cmd_gate()
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failing gate lets the call pass instead of blocking every tool call
            print(f"kvb-org-queue: the load band gate failed ({error!r}), so the call passes untouched.", file=sys.stderr)
            return 0
    if args.cmd == "block":
        try:
            return cmd_block()
        except Exception as error:  # noqa: BLE001
            print(f"kvb-org-queue: the block hook failed ({error!r}), so the command counts as heavy and is refused.",
                  file=sys.stderr)
            return 2
    commands = {
        "hold": cmd_hold, "list": cmd_list, "history": cmd_history, "cancel": cmd_cancel, "move": cmd_move, "override": cmd_override,
        "jump": cmd_jump, "barrier": cmd_barrier, "overrides": cmd_overrides, "learned": cmd_learned, "config": cmd_config,
        "priority": cmd_priority, "pause": cmd_pause, "resume": cmd_resume, "park": cmd_park, "unpark": cmd_unpark, "ended": cmd_ended,
        "session-start": cmd_session_start,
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
