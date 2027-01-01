#!/usr/bin/env python3
"""
Args:
    resolve CLASS --harness HARNESS [--agent NAME] [--package ID] [--files
        PATH ...] [--busy PATH ...] [--needs NEED ...] [--red] [--planner]
        [--log DESCRIPTION] [--round ROUND] [--branch BRANCH] [--ci-jobs N]:
        prints the spawn parameters of CLASS for HARNESS, one per line: the
        harness when a pin moves the spawn to another one, the model flag
        (none when the tier maps to inherit), the effort flag (none for
        inherit), the mode with its lanes, every effective setting with its
        level (package, agent, general) and one reason line. --files names
        the package's files, --busy those of the packages running beside
        it; --needs names what its jobs need beyond the class's own needs,
        such as privileged-docker, and the job: line the first of the
        matrix's jobs that offers it all, none when no place does; --planner
        resolves the deep planner of a planned class; --log
        appends the spawn to the spawn log under DESCRIPTION, or prints it
        as log.py's pending: line while that log is read-only, and leaves a
        local spawn on claude-code to log.py's Agent hook. A where: line
        follows the mode: cloud only when every check of place() holds, else
        local naming the first that fails. A cloud task then gets start:
        operator-row with the one row per --round ROUND (default the task)
        that runs the adapter's operator-cli argv on the council's
        rows/cloud-ROUND/round.json, or with what that row waits for, or
        start: hub, which the hub starts. Each decision appends one line to
        routing.jsonl beside the hub's files: time, task, harness, class,
        where, the rule or the scan finding's name and file, never a value.
    session TASK --harness HARNESS --agent NAME --url URL [--closed]:
        records the cloud session of TASK run by NAME in routing.jsonl,
        which the hub shows as the cloud plate and link on NAME's avatar;
        URL must match the session pattern of HARNESS's adapter; --closed
        ends it.
    classes: prints class, tier, effort, flags and task per line.
    downgrades [--card --dir REPO]: prints one line per class whose next
        cheaper tier holds 20 tasks at 90 % ok; --card raises one decision
        row per proposal not raised before, whose pick runs downgrade on the
        matrix of REPO.
    downgrade CLASS TIER: moves CLASS of --matrix one tier down to TIER
        while the evidence still holds.
    --matrix FILE: the matrix, default matrix.json beside this folder.

Exit codes:
    2 unknown class, harness, pin harness or need, a planner for a class not
        planned, a downgrade the evidence does not hold, a hub models.json
        without a tier table, a hub file that does not parse, an operator
        row that could not be raised, or a session URL its harness adapter
        has no session pattern for or whose pattern it does not match;
        without a hub the shipped matrix applies.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

SCRIPTS = Path(__file__).resolve().parent
MATRIX = SCRIPTS.parent / "matrix.json"
MATRIX_IN_REPO = Path("skills") / "kvb-org-route" / "matrix.json"
PERFORM = SCRIPTS.parents[1] / "kvb-org-perform" / "scripts"
OPERATOR = SCRIPTS.parents[1] / "kvb-org-operator" / "scripts" / "operator.py"
ROUTING = "routing.json"
RAISED = "routing-downgrades.json"
ROUNDS = "routing-rounds.json"
DECISIONS = "routing.jsonl"
REFUSED = 2
PLANNER = ("deep", "high")
SESSIONS = ("CLAUDE_CODE_SESSION_ID", "CODEX_SESSION_ID")


def load(folder: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_route_{name}", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def perform(name: str) -> ModuleType:
    return load(PERFORM, name)


EVIDENCE = load(SCRIPTS, "evidence")
EFFECTIVE = load(SCRIPTS, "effective")
CLI = load(SCRIPTS, "cli")
PLACE = load(SCRIPTS, "place")
CLOUD_ROUND = load(SCRIPTS, "rounds")
PARTS = load(SCRIPTS, "parts")
JOBS = load(SCRIPTS, "jobplace")
CLOUD, LOCAL, ROW_START, HUB_START, STARTS = PLACE.CLOUD, PLACE.LOCAL, PLACE.ROW_START, PLACE.HUB_START, PLACE.STARTS
cloud_setting, place, placed_why, secret_rule, rule_pattern = PLACE.cloud_setting, PLACE.place, PLACE.placed_why, PLACE.secret_rule, PLACE.rule_pattern
INHERIT = EFFECTIVE.INHERIT
MIN_RUNS = EVIDENCE.MIN_RUNS
cells, scores, choose = EVIDENCE.cells, EVIDENCE.scores, EVIDENCE.choose


@dataclass
class Ask:
    """Args:
        agent: the spawning agent's profile name.
        package: the work package id.
        files: the files the package declares.
        busy: the files the packages running beside it touch.
        red: the checked class came back red on its start tier.
        planner: resolve the planner of a planned class.
        round: the swarm round an operator-row start raises its one row for.
        branch: the own branch a cloud session pushes its result
            to, one per lane (348 decision 3).
        jobs: the CI jobs the lane starts, which the CI cap counts (348
            decision 4).
        needs: what the package's jobs need beyond the class's own needs.
    """

    agent: str | None = None
    package: str | None = None
    files: list[str] = field(default_factory=list)
    busy: list[str] = field(default_factory=list)
    red: bool = False
    planner: bool = False
    round: str | None = None
    branch: str | None = None
    jobs: int | None = None
    needs: list[str] = field(default_factory=list)


def load_matrix(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LookupError(f"{path}: {error}") from error


def hub_file(name: str) -> Path:
    return perform("models").council_models().with_name(name)


def hub_tiers(harness: str) -> dict[str, str] | None:
    """Args:
        harness: the harness whose models count.

    Returns:
        Hub tier to model, the tier table of Controls -> Models that
        models.json carries; None without a hub or for a models.json written
        before the tier table (350), so the shipped adapter models apply.

    Raises:
        LookupError: the hub's models.json exists but does not parse, or
            its tier table holds none for harness.
    """
    models = perform("models")
    path = models.council_models()
    found = models.load(path) if path.exists() else {}
    if isinstance(found, dict) and "tiers" not in found:
        return None
    try:
        return dict(found["tiers"][harness])
    except (KeyError, TypeError, ValueError) as error:
        raise LookupError(f"{path}: no tier table for {harness} ({error}); the hub writes it at its start") from error


def hub_routing() -> dict | None:
    """Returns:
        The hub's routing setting as routing.json mirrors it; None without
        that file.

    Raises:
        LookupError: routing.json exists but holds no JSON object.
    """
    path = hub_file(ROUTING)
    if not path.exists():
        return None
    found = load_matrix(path)
    try:
        return dict(found)
    except (TypeError, ValueError) as error:
        raise LookupError(f"{path}: no routing object") from error


def model_of(matrix: dict, harness: str, tier: str) -> tuple[str, str]:
    """Returns:
        EFFECTIVE.spawned_model() of the adapter's and the hub's model of
        tier on harness.
    """
    return EFFECTIVE.spawned_model(matrix["adapters"][harness]["tiers"][tier], (hub_tiers(harness) or {}).get(matrix["hub_tiers"][tier], ""))


def flags(adapter: dict, model: str, effort: str) -> list[str]:
    lines = [] if model == INHERIT else [adapter["model_flag"].format(model=model)]
    return lines if effort == INHERIT else [*lines, adapter["effort_flag"].format(effort=effort)]


def routed_tier(matrix: dict, name: str, found: dict, ask: Ask, tasks: Callable[[str], list[dict]]) -> tuple[str, str]:
    """Args:
        tasks: log.py tasks() of the spawn log the evidence reads.

    Returns:
        The tier of an unpinned class and why: the package's own tier, the
        planner's, one escalation on red, else the evidence over the allowed
        tiers starting from the class's tier, one lower for a checked class.
        A part of a review stays on its own tier whatever the evidence says:
        the next logged run could move it between its brief and its record.
    """
    tiers, cell = matrix["tiers"], matrix["classes"][name]
    if ask.planner:
        return PLANNER[0], f"{PLANNER[0]}: planner of the planned class"
    tier, level = found["tier"]
    if level == "package":
        return tier, f"{tier}: set by the package"
    allowed = [item for item in tiers if item in found["tiers"][0]] or list(tiers)
    tier = EFFECTIVE.allowed_tier(EFFECTIVE.start_tier(tiers, tier, bool(cell.get("checked")), ask.red), tiers, allowed)
    if ask.red:
        return tier, f"{tier}: one escalation on red"
    point = found["point"][0]
    tier, why = choose(tier, {} if cell.get("part") else cells(tasks(name)), point, allowed)
    return tier, f"{why}; point q={point['quality']} s={point['speed']} t={point['tokens']}"


def picked(matrix: dict, name: str, harness: str, ask: Ask, found: dict) -> tuple[str, str, str, str, str]:
    """Args:
        matrix: the routing matrix.
        name: the task class.
        harness: the harness that spawns.
        ask: what the spawn names beyond class and harness.
        found: EFFECTIVE.effective() of the class.

    Returns:
        (harness, tier, model, source, why): the pin's harness and model,
        else the model of routed_tier() on harness with its source as
        EFFECTIVE.spawned_model() names it.

    Raises:
        LookupError: a pin names a harness without adapter.
    """
    pin, level = found["pin"]
    if not pin or ask.planner:
        tier, why = routed_tier(matrix, name, found, ask, perform("log").tasks)
        model, source = model_of(matrix, harness, tier)
        return harness, tier, model, source, f"{why}; model {model} ({source})"
    target, model = pin.split(":", 1)
    if target not in matrix["adapters"]:
        raise LookupError(f"pin {pin!r} names a harness without adapter")
    return target, "pin", model, "pin", f"pinned {pin} ({level})" + ("" if target == harness else f", not {harness}")


def resolve(matrix: dict, name: str, harness: str, ask: Ask) -> tuple[list[str], dict]:
    """Args:
        matrix: the routing matrix.
        name: the task class.
        harness: the harness that spawns.
        ask: what the spawn names beyond class and harness.

    Returns:
        The lines resolve prints and the spawn {harness, tier, model, effort,
        mode, place, job, cloud} they describe: place is place()'s, job
        where its jobs run, cloud the effective cloud_setting().

    Raises:
        LookupError: unknown class, harness, pin harness or need, or a
            planner for a class not planned.
    """
    classes, adapters = matrix["classes"], matrix["adapters"]
    if name not in classes:
        raise LookupError(f"unknown class {name!r}; known: {', '.join(classes)}")
    if harness not in adapters:
        raise LookupError(f"unknown harness {harness!r}; known: {', '.join(adapters)}")
    cell = classes[name]
    if ask.planner and not cell.get("planned"):
        raise LookupError(f"class {name!r} is not planned; resolve it without --planner")
    routing = hub_routing()
    found = EFFECTIVE.effective(matrix, routing, name, ask.agent, ask.package)
    target, tier, model, _, why = picked(matrix, name, harness, ask, found)
    lines = [] if target == harness else [f"harness: {target}"]
    harness = target
    if cell.get("planned") and not ask.planner:
        why += "; planned: the executor runs the brief of the planner --planner resolves"
    adapter = adapters[harness]
    wanted = PLANNER[1] if ask.planner else found["effort"][0]
    effort = INHERIT if wanted == EFFECTIVE.OCCASION else adapter["efforts"][wanted]
    if wanted == EFFECTIVE.OCCASION:
        why += "; effort by the occasion of the review"
    if not adapter["verified"]:
        why += f"; {harness} adapter unverified"
    mode, mode_why = EVIDENCE.choose_mode(found["mode"][0], found["mode"][1] == "package", ask.files, ask.busy, cells(perform("log").packages(), "mode"), found["point"][0])
    mode_line = f"mode: {mode}" + (f", lanes {found['lanes'][0]}" if mode == "parallel" else "")
    cloud = cloud_setting(matrix, routing)
    spot = place(matrix, (name, found["agent"][0]), harness, ask, {**cloud, "hub": hub_file(ROUTING).parent})
    job, job_why = JOBS.job_place(matrix, found["job"][0], list(dict.fromkeys([*cell["needs"], *ask.needs])))
    spawn = {"harness": harness, "tier": tier, "model": model, "effort": effort, "mode": mode, "place": spot, "job": job, "cloud": cloud}
    return [*lines, *flags(adapter, model, effort), mode_line, f"where: {spot['where']}", f"job: {job}", EFFECTIVE.described(found),
            f"reason: {name} on {harness}: {why}; mode {mode_why}; job {job}: {job_why}; where {spot['where']}: {placed_why(spot)}"], spawn


def session_id() -> str:
    return next((os.environ[key] for key in SESSIONS if os.environ.get(key)), "")


def now_iso() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def appended(line: dict) -> None:
    """Args:
        line: one routing.jsonl line, appended beside the hub's files; a
            failed write is said on stderr and stops nothing.
    """
    path = hub_file(DECISIONS)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
    except OSError as error:
        print(f"route: the routing decision was not logged: {error}", file=sys.stderr)



def started(matrix: dict, spawn: dict, task: str, ask: Ask) -> tuple[list[str], dict]:
    """Args:
        matrix: the routing matrix.
        spawn: resolve()'s spawn of a cloud task.
        task: the task the decision is logged under.
        ask: the spawn's ask, whose round names the swarm round.

    Returns:
        The start lines and what the decision line records of them: in hub
        mode start: hub, which the hub starts through the adapter's routine
        (348 stage 2); in operator-row mode start: operator-row with the
        slug of the row that runs the adapter's operator-cli argv, raised
        once per content of the round file, or what the row waits for.

    Raises:
        LookupError: the round file or the operator row failed.
    """
    if spawn["cloud"]["start"] == HUB_START:
        return [f"start: {HUB_START}"], {"start": HUB_START}
    rounds = ask.round or task
    slug, file, digest, waits = CLOUD_ROUND.round_of(hub_file("rows"), rounds)
    if waits:
        return [f"start: {ROW_START} {waits}"], {"start": ROW_START}
    argv = matrix["adapters"][spawn["harness"]]["cloud"]["starts"][STARTS[ROW_START]]
    command = shlex.join(item.format(starter=CLOUD_ROUND.STARTER, round=file) for item in argv)
    raised, key = EVIDENCE.raised_keys(hub_file(ROUNDS)), f"{slug}:{digest}"
    if key not in raised:
        argv = [sys.executable, str(OPERATOR), "add", slug, "--dir", os.getcwd(), "--command", command, "--pin", f"{file}={digest}", "--check", "manual", "--cli",
                "--reason", f"cloud session for swarm round {rounds} ({spawn['harness']}): needs your login in the CLI"]
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode:
            raise LookupError(f"the operator row {slug} failed: {(done.stderr.strip().splitlines() or ['no output'])[0]}")
        EVIDENCE.keep_raised(hub_file(ROUNDS), raised | {key})
    return [f"start: {ROW_START} {slug}"], {"start": ROW_START, "row": slug}


def decided(name: str, task: str, spawn: dict, start: dict) -> None:
    """Args:
        name: the task class.
        task: the package, else the spawn's description, else the class.
        spawn: resolve()'s spawn.
        start: started()'s record, {} for a local task.
    """
    appended({"kind": "decision", "time": now_iso(), "task": task, "harness": spawn["harness"], "class": name, **spawn["place"], **start, "session": session_id()})


def session(matrix: dict, args: object) -> None:
    """Args:
        matrix: the routing matrix.
        args: the session command's harness, task, agent, url and closed.

    Raises:
        LookupError: harness has no adapter, its adapter no cloud entry, or
            url does not match that entry's session pattern.
    """
    harness, url = args.harness, args.url
    if harness not in matrix["adapters"]:
        raise LookupError(f"unknown harness {harness!r}; known: {', '.join(matrix['adapters'])}")
    cloud = matrix["adapters"][harness].get("cloud")
    if not cloud:
        raise LookupError(f"the {harness} adapter has no cloud entry, so it has no session to record")
    if not re.fullmatch(cloud["session"], url):
        raise LookupError(f"the session URL must match the {harness} adapter's session pattern {cloud['session']}")
    appended({"kind": "session", "time": now_iso(), "task": args.task, "agent": args.agent, "url": url, "open": not args.closed, "session": session_id()})


def logged(name: str, description: str, spawn: dict) -> None:
    """Args:
        name: the task class.
        description: the spawn's description, which later run lines name.
        spawn: resolve()'s spawn; a local one on claude-code is left to
            log.py's Agent hook, which logs it, so it counts once. While the
            sandbox keeps the log read-only, log.py record() prints the line
            as pending:, which its persist hook appends.
    """
    log = perform("log")
    if (spawn["harness"], spawn["place"]["where"]) == (log.HARNESS, LOCAL):
        return
    shown = {key: spawn[key] for key in ("harness", "tier", "model", "effort", "mode")}
    log.record({"kind": "spawn", "time": now_iso(), "session": session_id(), "description": description, "subagent_type": "", "task_class": name, **shown, "where": spawn["place"]["where"]})


def downgrade(path: Path, name: str, tier: str) -> str:
    matrix = load_matrix(path)
    if name not in matrix["classes"]:
        raise LookupError(f"unknown class {name!r}")
    held = [item for item in EVIDENCE.downgrades(matrix, perform("log").tasks) if item["class"] == name and item["to"] == tier]
    if not held:
        raise LookupError(f"no evidence holds {name} on {tier}: it needs the next cheaper tier at {MIN_RUNS} tasks and {EVIDENCE.DOWNGRADE_OK:.0%} ok")
    old = matrix["classes"][name]["tier"]
    text = EVIDENCE.downgraded_text(path.read_text(encoding="utf-8"), name, old, tier)
    changed = json.loads(text)
    matrix["classes"][name]["tier"] = tier
    if changed != matrix:
        raise LookupError(f"moving {name} to {tier} would change more of the matrix")
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    return f"{name}: {old} -> {tier}"


def card(item: dict, repo: Path) -> list[str]:
    keep, move = f"Keep {item['tier']}", f"Downgrade to {item['to']}"
    command = ["python3", str(SCRIPTS / "route.py"), "downgrade", item["class"], item["to"], "--matrix", str(repo / MATRIX_IN_REPO)]
    return [sys.executable, str(OPERATOR), "add", f"route-downgrade-{item['class']}-{item['to']}", "--dir", str(repo), "--command", " ".join(command), "--check", "decision",
            "--reason", f"{item['class']}: {item['runs']} tasks on {item['to']} at {item['ok']:.0%} ok; the matrix runs it on {item['tier']}",
            "--option", keep, "--option", move, "--recommended", keep]


def downgrades(matrix: dict, repo: Path | None) -> list[str]:
    """Args:
        repo: the skills repository whose matrix a picked card changes; None
            prints the proposals only.

    Returns:
        One line per proposal; with repo, a decision row is raised for each
        proposal no earlier call raised, and recorded in RAISED.
    """
    proposals = EVIDENCE.downgrades(matrix, perform("log").tasks)
    lines = [f"{item['class']}\t{item['tier']}\t{item['to']}\t{item['runs']}\t{item['ok']:.0%}" for item in proposals]
    if repo is None:
        return lines
    raised = EVIDENCE.raised_keys(hub_file(RAISED))
    for item in proposals:
        key = f"{item['class']}:{item['to']}"
        if key in raised:
            continue
        done = subprocess.run(card(item, repo), capture_output=True, text=True, check=False)
        if done.returncode:
            raise LookupError(f"the decision row for {key} failed: {(done.stderr.strip().splitlines() or ['no output'])[0]}")
        raised.add(key)
        EVIDENCE.keep_raised(hub_file(RAISED), raised)
        lines.append(f"card: {key}")
    return lines


def main(argv: list[str] | None = None) -> int:
    args = CLI.parsed(argv, MATRIX)
    try:
        if args.command == "session":
            session(load_matrix(args.matrix), args)
            return 0
        if args.command == "downgrade":
            print(downgrade(args.matrix, args.task_class, args.tier))
            return 0
        matrix = load_matrix(args.matrix)
        if args.command == "classes":
            for name, cell in matrix["classes"].items():
                marks = ",".join(flag for flag in ("planned", "checked") if cell.get(flag)) or "-"
                print(f"{name}\t{cell['tier']}\t{cell['effort']}\t{marks}\t{cell['task']}")
            return 0
        if args.command == "downgrades":
            print("\n".join(downgrades(matrix, args.dir if args.card else None)))
            return 0
        ask = Ask(args.agent, args.package, args.files, args.busy, args.red, args.planner, args.round, args.branch, args.ci_jobs, args.needs)
        lines, spawn = resolve(matrix, args.task_class, args.harness, ask)
        task = args.package or args.log or args.task_class
        start_lines, start = started(matrix, spawn, task, ask) if spawn["place"]["where"] == CLOUD else ([], {})
    except LookupError as error:
        print(f"route: {error}", file=sys.stderr)
        return REFUSED
    lines[-2:-2] = start_lines
    decided(args.task_class, task, spawn, start)
    if args.log:
        logged(args.task_class, args.log, spawn)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(load(SCRIPTS, "cloud").main(sys.modules[__name__], sys.argv[1:]) if os.environ.get("CLAUDE_CODE_REMOTE") == "true" else main())
