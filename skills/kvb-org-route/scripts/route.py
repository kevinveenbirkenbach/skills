#!/usr/bin/env python3
"""
Args:
    resolve CLASS --harness HARNESS [--agent NAME] [--package ID] [--files
        PATH ...] [--busy PATH ...] [--red] [--planner] [--log DESCRIPTION]:
        prints the spawn parameters of CLASS for HARNESS, one per line: the
        harness when a pin moves the spawn to another one, the model flag
        (none when the tier maps to inherit), the effort flag (none for
        inherit), the mode with its lanes, every effective setting with its
        level (package, agent, general) and one reason line. --files names
        the package's files, --busy those of the packages running beside
        it; --planner resolves the deep planner of a planned class; --log
        appends the spawn to the spawn log under DESCRIPTION. A where: line
        follows the mode: cloud unless the harness has no passing cloud
        smoke test, its agent place is not cloud or auto, no file is named, a file matches
        a secret rule of the hub's Rules › Routing, or leaks.py scan finds a
        secret in one. A cloud task then gets start: agent and the cloud:
        command the agent runs itself, or in operator-row mode start:
        operator-row with the one row raised per --round ROUND (default the
        task). Each decision appends one line to routing.jsonl beside the
        hub's files: time, task, harness, class, where, the rule or the scan
        finding's name and file, never a value, and the session.
    session TASK --agent NAME --url URL [--closed]: records the cloud
        session of TASK run by NAME in routing.jsonl, which the hub shows as
        the cloud plate and link on NAME's avatar; --closed ends it.
    classes: prints class, tier, effort, flags and task per line.
    downgrades [--card --dir REPO]: prints one line per class whose next
        cheaper tier holds 20 tasks at 90 % ok; --card raises one decision
        row per proposal not raised before, whose pick runs downgrade on the
        matrix of REPO.
    downgrade CLASS TIER: moves CLASS of --matrix one tier down to TIER
        while the evidence still holds.
    --matrix FILE: the matrix, default matrix.json beside this folder.

Exit codes:
    2 unknown class, harness or pin harness, a planner for a class not
        planned, a downgrade the evidence does not hold, a hub models.json
        without a tier table, a hub file that does not parse, an operator
        row that could not be raised, or a session URL outside
        claude.ai/code; without a hub the shipped matrix applies.
"""

from __future__ import annotations

import argparse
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
LEAKS = SCRIPTS.parents[1] / "kvb-check-leaks" / "scripts"
ROUTING = "routing.json"
RAISED = "routing-downgrades.json"
ROUNDS = "routing-rounds.json"
DECISIONS = "routing.jsonl"
REFUSED = 2
PLANNER = ("deep", "high")
SESSIONS = ("CLAUDE_CODE_SESSION_ID", "CODEX_SESSION_ID")
CLOUD, LOCAL, AUTO = "cloud", "local", "auto"
AGENT_START, ROW_START = "agent", "operator-row"
PASSED = "passed"
SESSION_URL = re.compile(r"https://claude\.ai/code/[A-Za-z0-9_/-]{1,200}")
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def load(folder: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_route_{name}", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def perform(name: str) -> ModuleType:
    return load(PERFORM, name)


EVIDENCE = load(SCRIPTS, "evidence")
EFFECTIVE = load(SCRIPTS, "effective")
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
    """

    agent: str | None = None
    package: str | None = None
    files: list[str] = field(default_factory=list)
    busy: list[str] = field(default_factory=list)
    red: bool = False
    planner: bool = False
    round: str | None = None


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
    tier, why = choose(tier, cells(tasks(name)), point, allowed)
    return tier, f"{why}; point q={point['quality']} s={point['speed']} t={point['tokens']}"


def resolve(matrix: dict, name: str, harness: str, ask: Ask) -> tuple[list[str], dict]:
    """Args:
        matrix: the routing matrix.
        name: the task class.
        harness: the harness that spawns.
        ask: what the spawn names beyond class and harness.

    Returns:
        The lines resolve prints and the spawn {harness, tier, model, effort,
        mode, place, cloud} they describe: place is placed()'s, cloud the
        effective cloud_setting().

    Raises:
        LookupError: unknown class, harness or pin harness, or a planner for
            a class not planned.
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
    pin = found["pin"][0]
    lines = []
    if pin and not ask.planner:
        target, model = pin.split(":", 1)
        if target not in adapters:
            raise LookupError(f"pin {pin!r} names a harness without adapter")
        tier, why = "pin", f"pinned {pin} ({found['pin'][1]})"
        if target != harness:
            lines.append(f"harness: {target}")
            why += f", not {harness}"
        harness = target
    else:
        tier, why = routed_tier(matrix, name, found, ask, perform("log").tasks)
        model, source = model_of(matrix, harness, tier)
        why += f"; model {model} ({source})"
    if cell.get("planned") and not ask.planner:
        why += "; planned: the executor runs the brief of the planner --planner resolves"
    adapter = adapters[harness]
    effort = adapter["efforts"][PLANNER[1] if ask.planner else found["effort"][0]]
    if not adapter["verified"]:
        why += f"; {harness} adapter unverified"
    mode, mode_why = EVIDENCE.choose_mode(found["mode"][0], found["mode"][1] == "package", ask.files, ask.busy, cells(perform("log").packages(), "mode"), found["point"][0])
    mode_line = f"mode: {mode}" + (f", lanes {found['lanes'][0]}" if mode == "parallel" else "")
    cloud = cloud_setting(matrix, routing)
    place = placed(matrix, (name, found["agent"][0]), harness, ask.files, cloud["secrets"])
    spawn = {"harness": harness, "tier": tier, "model": model, "effort": effort, "mode": mode, "place": place, "cloud": cloud}
    return [*lines, *flags(adapter, model, effort), mode_line, f"where: {place['where']}", EFFECTIVE.described(found),
            f"reason: {name} on {harness}: {why}; mode {mode_why}; where {place['where']}: {placed_why(place)}"], spawn


def cloud_setting(matrix: dict, routing: dict | None) -> dict:
    """Returns:
        {start, secrets}: the hub's cloud setting of Rules › Routing where it
        sets one, else the matrix's.
    """
    return {**matrix["cloud"], **((routing or {}).get("cloud") or {})}


def rule_pattern(rule: str) -> re.Pattern[str]:
    """Args:
        rule: a secret rule, a glob in which ** spans folders and * and ?
            stay inside one; a rule starting with ~/ or / is anchored at the
            home or root folder, any other matches at any depth.

    Returns:
        The pattern a path's full text must match.
    """
    anchored = rule.startswith(("~/", "/"))
    text = os.path.expanduser(rule) if anchored else rule
    parts, at = [], 0
    while at < len(text):
        step = next((item for item in (("**/", "(?:.*/)?"), ("**", ".*"), ("*", "[^/]*"), ("?", "[^/]")) if text.startswith(item[0], at)), None)
        parts.append(step[1] if step else re.escape(text[at]))
        at += len(step[0]) if step else 1
    body = "".join(parts)
    return re.compile(body if anchored else f"(?:.*/)?{body}")


def secret_rule(path: str, rules: list[str]) -> str | None:
    """Returns:
        The first rule of rules that path matches, as given or resolved, None
        when none does.
    """
    given = path.removeprefix("./")
    seen = (given, str(Path(path).expanduser().resolve()))
    return next((rule for rule in rules if any(rule_pattern(rule).fullmatch(text) for text in seen)), None)


def placed(matrix: dict, task: tuple[str, str], harness: str, files: list[str], rules: list[str]) -> dict:
    """Args:
        matrix: the routing matrix.
        task: the task class and its effective agent place; auto checks as
            cloud does.
        harness: the harness the spawn runs on.
        files: the files the task needs.
        rules: the secret rules.

    Returns:
        {where, rule[, file]} or {where, scan, file}: local for a harness without a
        passing cloud smoke test (rule smoke:HARNESS), a class whose agent place is
        neither cloud nor auto (class:NAME), no file named (no-files), a file matching a secret rule
        (that rule and file), a secret leaks.py scan finds (its name and file,
        never the value) or a missing scanner (no-scan); else cloud (default).
    """
    name, agent = task
    if (matrix["adapters"][harness].get("cloud") or {}).get("smoke") != PASSED:
        return {"where": LOCAL, "rule": f"smoke:{harness}"}
    if agent not in (CLOUD, AUTO):
        return {"where": LOCAL, "rule": f"class:{name}"}
    if not files:
        return {"where": LOCAL, "rule": "no-files"}
    matched = next(((rule, path) for path in files if (rule := secret_rule(path, rules))), None)
    if matched:
        return {"where": LOCAL, "rule": matched[0], "file": matched[1]}
    try:
        found = load(LEAKS, "leaks").findings([Path(path).expanduser() for path in files])
    except (OSError, ImportError, AttributeError):
        return {"where": LOCAL, "rule": "no-scan"}
    if found:
        return {"where": LOCAL, "scan": found[0]["name"], "file": found[0]["file"]}
    return {"where": CLOUD, "rule": "default"}


def placed_why(place: dict) -> str:
    return f"scan {place['scan']} in {place['file']}" if "scan" in place else f"rule {place['rule']}"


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


def raised_keys(name: str) -> set[str]:
    """Returns:
        The keys the hub file name records as raised, none without it.

    Raises:
        LookupError: the file exists but does not parse.
    """
    state = hub_file(name)
    try:
        return set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    except (ValueError, TypeError) as error:
        raise LookupError(f"{state}: {error}") from error


def keep_raised(name: str, keys: set[str]) -> None:
    state = hub_file(name)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(sorted(keys)), encoding="utf-8")


def started(matrix: dict, spawn: dict, task: str, ask: Ask) -> tuple[list[str], dict]:
    """Args:
        matrix: the routing matrix.
        spawn: resolve()'s spawn of a cloud task.
        task: the task the decision is logged under.
        ask: the spawn's ask, whose round names the swarm round.

    Returns:
        The start lines and what the decision line records of them: in agent
        mode start: agent and the cloud: command the agent runs itself; in
        operator-row mode start: operator-row with the row's slug, the row
        raised once per round.

    Raises:
        LookupError: the operator row could not be raised.
    """
    log = hub_file(f"cloud-{UNSAFE.sub('-', task)[:80]}.log")
    command = matrix["adapters"][spawn["harness"]]["cloud"]["start"].format(log=shlex.quote(str(log)))
    if spawn["cloud"]["start"] != ROW_START:
        return [f"start: {AGENT_START}", f"cloud: {command}"], {"start": AGENT_START}
    rounds = ask.round or task
    slug = f"cloud-round-{UNSAFE.sub('-', rounds)[:80]}"
    raised = raised_keys(ROUNDS)
    if slug not in raised:
        argv = [sys.executable, str(OPERATOR), "add", slug, "--dir", os.getcwd(), "--command", command, "--check", "manual", "--cli",
                "--reason", f"cloud session for swarm round {rounds} ({spawn['harness']}): needs your login in the CLI"]
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode:
            raise LookupError(f"the operator row {slug} failed: {(done.stderr.strip().splitlines() or ['no output'])[0]}")
        keep_raised(ROUNDS, raised | {slug})
    return [f"start: {ROW_START} {slug}"], {"start": ROW_START, "row": slug}


def decided(name: str, task: str, spawn: dict, start: dict) -> None:
    """Args:
        name: the task class.
        task: the package, else the spawn's description, else the class.
        spawn: resolve()'s spawn.
        start: started()'s record, {} for a local task.
    """
    appended({"kind": "decision", "time": now_iso(), "task": task, "harness": spawn["harness"], "class": name, **spawn["place"], **start, "session": session_id()})


def session(task: str, agent: str, url: str, closed: bool) -> None:
    """Raises:
        LookupError: url is not a claude.ai/code session.
    """
    if not SESSION_URL.fullmatch(url):
        raise LookupError("the session URL must be a https://claude.ai/code/ session")
    appended({"kind": "session", "time": now_iso(), "task": task, "agent": agent, "url": url, "open": not closed, "session": session_id()})


def logged(name: str, description: str, spawn: dict) -> None:
    """Args:
        name: the task class.
        description: the spawn's description, which later run lines name.
        spawn: resolve()'s spawn.
    """
    shown = {key: spawn[key] for key in ("harness", "tier", "model", "effort", "mode")}
    line = {"kind": "spawn", "time": now_iso(), "session": session_id(), "description": description, "subagent_type": "", "task_class": name, **shown, "where": spawn["place"]["where"]}
    try:
        perform("log").append(line)
    except OSError as error:
        print(f"route: the spawn was not logged: {error}", file=sys.stderr)


def downgraded_text(text: str, name: str, old: str, new: str) -> str:
    """Returns:
        text with the tier of class name moved from old to new, the rest
        byte for byte.

    Raises:
        LookupError: the class or its tier is not found.
    """
    start = text.find(json.dumps(name) + ": {")
    found = re.compile(r'"tier":\s*"' + re.escape(old) + '"').search(text, start) if start >= 0 else None
    if found is None:
        raise LookupError(f"class {name!r} with tier {old!r} not found in the matrix")
    return text[:found.start()] + f'"tier": "{new}"' + text[found.end():]


def downgrade(path: Path, name: str, tier: str) -> str:
    matrix = load_matrix(path)
    if name not in matrix["classes"]:
        raise LookupError(f"unknown class {name!r}")
    held = [item for item in EVIDENCE.downgrades(matrix, perform("log").tasks) if item["class"] == name and item["to"] == tier]
    if not held:
        raise LookupError(f"no evidence holds {name} on {tier}: it needs the next cheaper tier at {MIN_RUNS} tasks and {EVIDENCE.DOWNGRADE_OK:.0%} ok")
    old = matrix["classes"][name]["tier"]
    text = downgraded_text(path.read_text(encoding="utf-8"), name, old, tier)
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
    raised = raised_keys(RAISED)
    for item in proposals:
        key = f"{item['class']}:{item['to']}"
        if key in raised:
            continue
        done = subprocess.run(card(item, repo), capture_output=True, text=True, check=False)
        if done.returncode:
            raise LookupError(f"the decision row for {key} failed: {(done.stderr.strip().splitlines() or ['no output'])[0]}")
        raised.add(key)
        keep_raised(RAISED, raised)
        lines.append(f"card: {key}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="route.py", description="route.py resolve CLASS --harness HARNESS [--agent NAME] [--package ID] [--files ...] [--busy ...] [--red] [--planner] [--log D] [--round R]")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--matrix", type=Path, default=MATRIX)
    commands = parser.add_subparsers(dest="command", required=True)
    resolving = commands.add_parser("resolve", parents=[common])
    resolving.add_argument("task_class")
    resolving.add_argument("--harness", required=True)
    resolving.add_argument("--agent")
    resolving.add_argument("--package")
    resolving.add_argument("--files", nargs="*", default=[])
    resolving.add_argument("--busy", nargs="*", default=[])
    resolving.add_argument("--red", action="store_true")
    resolving.add_argument("--planner", action="store_true")
    resolving.add_argument("--log")
    resolving.add_argument("--round")
    recording = commands.add_parser("session")
    recording.add_argument("task")
    recording.add_argument("--agent", required=True)
    recording.add_argument("--url", required=True)
    recording.add_argument("--closed", action="store_true")
    commands.add_parser("classes", parents=[common])
    proposing = commands.add_parser("downgrades", parents=[common])
    proposing.add_argument("--card", action="store_true")
    proposing.add_argument("--dir", type=Path)
    moving = commands.add_parser("downgrade", parents=[common])
    moving.add_argument("task_class")
    moving.add_argument("tier")
    args = parser.parse_args(argv)
    if args.command == "downgrades" and args.card and args.dir is None:
        parser.error("--card needs --dir, the skills repository whose matrix a picked card changes")
    try:
        if args.command == "session":
            session(args.task, args.agent, args.url, args.closed)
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
        ask = Ask(args.agent, args.package, args.files, args.busy, args.red, args.planner, args.round)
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
    sys.exit(main())
