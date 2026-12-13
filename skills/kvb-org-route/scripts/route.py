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
        appends the spawn to the spawn log under DESCRIPTION.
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
        planned, a downgrade the evidence does not hold, or a hub models.json
        or routing.json that does not parse; without a hub the shipped
        matrix applies.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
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
REFUSED = 2
INHERIT = "inherit"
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
    """

    agent: str | None = None
    package: str | None = None
    files: list[str] = field(default_factory=list)
    busy: list[str] = field(default_factory=list)
    red: bool = False
    planner: bool = False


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
        Hub tier to model from Controls -> Models; None without a hub.

    Raises:
        LookupError: the hub's models.json exists but does not parse.
    """
    models = perform("models")
    path = models.council_models()
    if not path.exists():
        return None
    try:
        return models.tier_models(models.load(path)["resolved"], harness)
    except (AttributeError, KeyError, TypeError) as error:
        raise LookupError(f"{path}: no resolved table ({error})") from error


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
        The model of tier on harness and its source: inherit where the
        adapter says so, else the hub's model, else the shipped one, else
        inherit.
    """
    shipped = matrix["adapters"][harness]["tiers"][tier]
    if shipped == INHERIT:
        return INHERIT, "adapter"
    hub = hub_tiers(harness)
    if hub and hub.get(matrix["hub_tiers"][tier]):
        return hub[matrix["hub_tiers"][tier]], "hub"
    return (shipped, "shipped") if shipped else (INHERIT, "no hub model")


def flags(adapter: dict, model: str, effort: str) -> list[str]:
    lines = [] if model == INHERIT else [adapter["model_flag"].format(model=model)]
    return lines if effort == INHERIT else [*lines, adapter["effort_flag"].format(effort=effort)]


def routed_tier(matrix: dict, name: str, found: dict, ask: Ask) -> tuple[str, str]:
    """Returns:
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
    if cell.get("checked") and not ask.red:
        tier = tiers[max(0, tiers.index(tier) - 1)]
    tier = EFFECTIVE.allowed_tier(tier, tiers, allowed)
    if ask.red:
        return tier, f"{tier}: one escalation on red"
    point = found["point"][0]
    tier, why = choose(tier, cells(perform("log").tasks(name)), point, allowed)
    return tier, f"{why}; point q={point['quality']} s={point['speed']} t={point['tokens']}"


def resolve(matrix: dict, name: str, harness: str, ask: Ask) -> tuple[list[str], dict]:
    """Args:
        matrix: the routing matrix.
        name: the task class.
        harness: the harness that spawns.
        ask: what the spawn names beyond class and harness.

    Returns:
        The lines resolve prints and the spawn {harness, tier, model, effort,
        mode} they describe.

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
    found = EFFECTIVE.effective(matrix, hub_routing(), name, ask.agent, ask.package)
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
        tier, why = routed_tier(matrix, name, found, ask)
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
    spawn = {"harness": harness, "tier": tier, "model": model, "effort": effort, "mode": mode}
    return [*lines, *flags(adapter, model, effort), mode_line, EFFECTIVE.described(found), f"reason: {name} on {harness}: {why}; mode {mode_why}"], spawn


def logged(name: str, description: str, spawn: dict) -> None:
    """Args:
        name: the task class.
        description: the spawn's description, which later run lines name.
        spawn: resolve()'s spawn.
    """
    session = next((os.environ[key] for key in SESSIONS if os.environ.get(key)), "")
    line = {"kind": "spawn", "time": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "session": session, "description": description,
            "subagent_type": "", "task_class": name, **spawn}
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
    state = hub_file(RAISED)
    try:
        raised = set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    except (ValueError, TypeError) as error:
        raise LookupError(f"{state}: {error}") from error
    for item in proposals:
        key = f"{item['class']}:{item['to']}"
        if key in raised:
            continue
        done = subprocess.run(card(item, repo), capture_output=True, text=True, check=False)
        if done.returncode:
            raise LookupError(f"the decision row for {key} failed: {(done.stderr.strip().splitlines() or ['no output'])[0]}")
        raised.add(key)
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps(sorted(raised)), encoding="utf-8")
        lines.append(f"card: {key}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="route.py", description="route.py resolve CLASS --harness HARNESS [--agent NAME] [--package ID] [--files ...] [--busy ...] [--red] [--planner] [--log D]")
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
        ask = Ask(args.agent, args.package, args.files, args.busy, args.red, args.planner)
        lines, spawn = resolve(matrix, args.task_class, args.harness, ask)
    except LookupError as error:
        print(f"route: {error}", file=sys.stderr)
        return REFUSED
    if args.log:
        logged(args.task_class, args.log, spawn)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
