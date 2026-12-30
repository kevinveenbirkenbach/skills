from __future__ import annotations

import argparse
import sys
from pathlib import PurePosixPath
from types import ModuleType

HARNESS = "claude-code"
LANES = 3
LAPTOP = ("session", "downgrades", "downgrade")
REFUSED = 2


def family(model: str, costs: list[str]) -> str:
    """Args:
        model: a Claude model name or alias.
        costs: the families of the matrix, cheapest first.

    Returns:
        The family model belongs to.

    Raises:
        LookupError: model names none of them.
    """
    found = next((name for name in costs if name in model.lower()), None)
    if found is None:
        raise LookupError(f"{model!r} is no Claude model; known: {', '.join(costs)}")
    return found


def model_of(adapter: dict, tier: str, caller: str | None, inherit: str) -> tuple[str, str]:
    """Args:
        adapter: the matrix's column of HARNESS, whose strength lists its
            families from the cheapest on.
        tier: the tier the class starts on.
        caller: the family of the model that spawns, None when not named.
        inherit: the word for a spawn without a model of its own.

    Returns:
        The model of the spawn and why; never one that costs more than the
        caller's.

    Raises:
        LookupError: the model of the tier is of no family in strength.
    """
    wanted, costs = adapter["tiers"][tier], adapter["strength"]
    if family(wanted, costs) == costs[0]:
        return wanted, f"{wanted} for small work"
    if caller is None:
        return inherit, f"your own model, since no --caller names it; --caller fable moves the spawn to {wanted}"
    if costs.index(caller) < costs.index(family(wanted, costs)):
        return inherit, f"your own model, since {wanted} costs more than {caller}"
    return wanted, f"{wanted} for deep and normal work"


def outside(paths: list[str]) -> list[str]:
    """Returns:
        The paths that no file of a pull request or lane can match.
    """
    return [path for path in paths if not path or path.startswith(("/", "~/")) or ".." in PurePosixPath(path).parts or "*" in path or "?" in path]


def shared(files: list[str], busy: list[str]) -> str | None:
    """Returns:
        The first of files that a path of busy names, holds or lies below;
        None when they are disjoint.
    """
    taken = [PurePosixPath(path) for path in busy]
    return next((path for path in files if any(PurePosixPath(path).is_relative_to(other) or other.is_relative_to(path) for other in taken)), None)


def mode_of(files: list[str], busy: list[str]) -> tuple[str, str]:
    """Returns:
        The mode of a package and why: serial without declared files or with
        one a running package touches, else parallel.
    """
    if not files:
        return "serial", "the package declares no files"
    common = shared(files, busy)
    if common is not None:
        return "serial", f"{common} is touched by a running package"
    return "parallel", "its files share nothing with --busy" if busy else "--busy names no running package"


def resolved(route: ModuleType, matrix: dict, args: argparse.Namespace, caller: str | None) -> tuple[list[str], dict]:
    """Args:
        route: the running route.py.
        matrix: the routing matrix.
        args: the resolve command's arguments.
        caller: family() of --caller, None without it.

    Returns:
        The lines resolve prints and the spawn {harness, tier, model, effort,
        mode, where} they describe, from the matrix alone.

    Raises:
        LookupError: another harness, an unknown class, or a planner for a
            class not planned.
    """
    if args.harness != HARNESS:
        raise LookupError(f"a cloud session runs {HARNESS} alone, not {args.harness!r}")
    if args.task_class not in matrix["classes"]:
        raise LookupError(f"unknown class {args.task_class!r}; known: {', '.join(matrix['classes'])}")
    cell, adapter = matrix["classes"][args.task_class], matrix["adapters"][HARNESS]
    if args.planner and not cell.get("planned"):
        raise LookupError(f"class {args.task_class!r} is not planned; resolve it without --planner")
    tier = route.EFFECTIVE.start_tier(matrix["tiers"], cell["tier"], bool(cell.get("checked")), args.red)
    tier, effort = route.PLANNER if args.planner else (tier, cell["effort"])
    effort = route.INHERIT if effort == route.EFFECTIVE.OCCASION else effort
    model, model_why = model_of(adapter, tier, caller, route.INHERIT)
    mode, mode_why = mode_of(args.files, args.busy)
    pin_why = f"; the pin {cell['pin']} counts on the laptop only" if cell.get("pin") else ""
    lines = [
        *route.flags(adapter, model, effort),
        f"mode: {mode}" + (f", lanes {LANES}" if mode == "parallel" else ""),
        f"where: {route.LOCAL}",
        f"reason: {args.task_class} in a cloud session: tier {tier}; model: {model_why}{pin_why}; mode: {mode_why}; where: a cloud session starts no other one",
    ]
    return lines, {"harness": HARNESS, "tier": tier, "model": model, "effort": effort, "mode": mode, "where": route.LOCAL}


def logged(route: ModuleType, args: argparse.Namespace, spawn: dict) -> None:
    """Args:
        route: the running route.py.
        args: the resolve command's arguments, whose log describes the spawn.
        spawn: resolved()'s spawn. No hook logs it here, so its line comes
            from this call; a log that cannot be written stops nothing.
    """
    line = {"kind": "spawn", "time": route.now_iso(), "session": route.session_id(), "description": args.log, "subagent_type": "", "task_class": args.task_class, **spawn}
    try:
        route.perform("log").record(line)
    except OSError as error:
        print(f"route: the spawn was not logged: {error}", file=sys.stderr)


def main(route: ModuleType, argv: list[str]) -> int:
    """Args:
        route: the running route.py, whose matrix, parser and flags count.
        argv: its command line, with --caller MODEL, the model that spawns.

    Returns:
        route.py's exit code. No hub, plan, log or register of the laptop is
        read; the commands of LAPTOP are refused.
    """
    own = argparse.ArgumentParser(prog="route.py", add_help=False, allow_abbrev=False)
    own.add_argument("--caller")
    named, rest = own.parse_known_args(argv)
    args = route.CLI.parsed(rest, route.MATRIX)
    if args.command == "resolve" and (lost := outside(args.files + args.busy)):
        own.error(f"--files and --busy take files or folders relative to the repository root, not {', '.join(map(repr, lost))}")
    if args.command in LAPTOP:
        print(f"route: {args.command} belongs to the laptop: a cloud session starts no other one and never changes the matrix", file=sys.stderr)
        return REFUSED
    if args.command != "resolve":
        return route.main(rest)
    try:
        matrix = route.load_matrix(args.matrix)
        caller = family(named.caller, matrix["adapters"][HARNESS]["strength"]) if named.caller else None
        lines, spawn = resolved(route, matrix, args, caller)
    except LookupError as error:
        print(f"route: {error}", file=sys.stderr)
        return REFUSED
    if args.log:
        logged(route, args, spawn)
    print("\n".join(lines))
    return 0
