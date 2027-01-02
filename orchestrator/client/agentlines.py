#!/usr/bin/env python3
"""The lines of the agent settings (requirement 501): model, effort and the size at which
a session compacts, per agent, for the agents started from the hub and for cloud agents.
The hub and the runner check a signed change the same way here; only the runner writes it.

Args:
    --kept: the host-only root, whose agent-settings.json holds the lines;
        without it agents-council below $XDG_STATE_HOME or ~/.local/state, as
        councilroot.py durable names it.
    show: print the line of an agent, or every line without a name.
    start: run Claude Code as an agent with its line: model and effort as
        options, the size as CLAUDE_CODE_AUTO_COMPACT_WINDOW; what follows --
        goes to Claude Code. Changes no settings.

Exit codes:
    0 done, 2 usage error or a file that cannot be read; start ends with the
    code of Claude Code.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import signing
from notes import a_name

KIND = "agent-settings"
FILE = "agent-settings.json"
SET, CLEAR = "set", "clear"
AGENT, HUB, CLOUD = "agent", "hub", "cloud"
KINDS = (AGENT, HUB, CLOUD)
ALL = "all"
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
SIZES = (100_000, 1_000_000)
SIZE = re.compile(r"[1-9][0-9]{5,6}")
OPTIONS = {"model": "--model", "effort": "--effort", "compact": "--compact"}
VARIABLE = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
NAMES = 200
PROGRAM = "claude"
SHAPE = (f"an agent settings change is set or clear, then agent <name>, {HUB} {ALL} or {CLOUD} {ALL}; set takes at least one of --model <name>, "
         f"--effort {'|'.join(EFFORTS)} and --compact <{SIZES[0]} to {SIZES[1]} tokens> in this order")
NO_CLOUD_SIZE = "the size of a cloud agent is a variable of its cloud environment, which only the operator can set on claude.ai"


def home() -> Path:
    """Returns:
        The host-only root of this account.
    """
    state = os.environ.get("XDG_STATE_HOME", "")
    return (Path(state) if os.path.isabs(state) else Path.home() / ".local" / "state") / "agents-council"


def value_problem(key: str, text: object) -> str | None:
    """Args:
        key: a key of OPTIONS.
        text: its value as the argument gives it.

    Returns:
        Why no session can start with it, None for a value that is fine.
    """
    if not isinstance(text, str):
        return f"{key} is no text"
    if key == "model":
        return None if MODEL.fullmatch(text) else f"{text[:80]!r} is no model name"
    if key == "effort":
        return None if text in EFFORTS else f"effort is one of {', '.join(EFFORTS)}"
    low, high = SIZES
    return None if SIZE.fullmatch(text) and low <= int(text) <= high else f"the size is a whole number of tokens from {low} to {high}"


def named(kind: str, name: str) -> bool:
    """Returns:
        Whether a line of that kind may stand under that name.
    """
    return kind in KINDS and (a_name(name) if kind == AGENT else name == ALL)


def flagged(verb: str, rest: list[str]) -> bool:
    """Returns:
        Whether rest holds what the verb takes: each option of OPTIONS once
        and in its order with a value for a set, nothing for a clear.
    """
    flags = list(OPTIONS.values())
    places = [flags.index(flag) if flag in flags else -1 for flag in rest[::2]]
    return verb in (SET, CLEAR) and len(rest) % 2 == 0 and bool(rest) == (verb == SET) and -1 not in places and places == sorted(set(places))


def shaped(argv: object) -> bool:
    return isinstance(argv, list) and len(argv) >= 3 and all(isinstance(part, str) for part in argv) and named(argv[1], argv[2]) and flagged(argv[0], argv[3:])


def argv_of(argv: object) -> list[str]:
    """Args:
        argv: the arguments of one change, as SHAPE says.

    Returns:
        argv.

    Raises:
        signing.Refused: any other shape or value.
    """
    if not shaped(argv):
        raise signing.Refused(SHAPE)
    problem = next(filter(None, (value_problem(key, value) for key, value in told(argv).items())), None)
    if problem:
        raise signing.Refused(problem)
    if argv[1] == CLOUD and OPTIONS["compact"] in argv[3:]:
        raise signing.Refused(NO_CLOUD_SIZE)
    return argv


def item_of(argv: list[str]) -> dict:
    """Returns:
        The item the operator's passkey signs for one change.
    """
    return {"kind": KIND, "argv": argv}


def told(argv: list[str]) -> dict[str, str]:
    """Returns:
        Per key of OPTIONS the text a set names, in the order of argv.
    """
    keys = {flag: key for key, flag in OPTIONS.items()}
    return {keys[flag]: value for flag, value in zip(argv[3::2], argv[4::2], strict=True)}


def held_problem(key: str, value: object) -> str | None:
    if key == "compact" and type(value) is not int:
        return "the size is no whole number"
    return value_problem(key, str(value) if key == "compact" else value)


def line_problem(kind: str, line: object) -> str | None:
    if not isinstance(line, dict) or not line or not set(line) <= set(OPTIONS):
        return f"a line holds {', '.join(OPTIONS)} and nothing else"
    if kind == CLOUD and "compact" in line:
        return NO_CLOUD_SIZE
    return next(filter(None, (held_problem(key, value) for key, value in line.items())), None)


def lines_problem(raw: object) -> str | None:
    if not isinstance(raw, dict) or set(raw) != set(KINDS) or not all(isinstance(raw[kind], dict) for kind in KINDS):
        return f"it does not hold exactly {', '.join(KINDS)}"
    lines = ((kind, name, line_problem(kind, line) if named(kind, name) else "no such name") for kind in KINDS for name, line in raw[kind].items())
    return next((f"{kind} {name[:80]}: {problem}" for kind, name, problem in lines if problem), None)


def empty() -> dict[str, dict]:
    return {kind: {} for kind in KINDS}


def read(kept: Path) -> dict[str, dict]:
    """Args:
        kept: the folder of the lines, which no agent can write.

    Returns:
        Per kind of KINDS its lines by name; none while no change ran yet.

    Raises:
        LookupError: the file is there and one part of it is no line.
    """
    path = kept / FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty()
    except (OSError, ValueError) as error:
        raise LookupError(f"{path} cannot be read ({type(error).__name__}); put it right or move it away") from error
    problem = lines_problem(raw)
    if problem:
        raise LookupError(f"{path}: {problem}; put it right or move it away")
    return raw


def changed(lines: dict[str, dict], argv: list[str]) -> dict[str, dict]:
    """Args:
        lines: read().
        argv: argv_of() of a change.

    Returns:
        The lines after the change: a set replaces the whole line, so a value
        it leaves out goes back to the default.

    Raises:
        signing.Refused: a line more than NAMES agents.
    """
    verb, kind, name = argv[:3]
    rest = {one: line for one, line in lines[kind].items() if one != name}
    line = {key: int(value) if key == "compact" else value for key, value in told(argv).items()}
    if verb == SET and len(rest) >= NAMES:
        raise signing.Refused(f"at most {NAMES} agents have a line of their own; set one back to the default first")
    return {**lines, kind: {**rest, name: line} if verb == SET else rest}


def apply(kept: Path, argv: list[str]) -> str:
    """Writes the change into the file, whole or not at all.

    Returns:
        What stands there now, in words.

    Raises:
        LookupError: the file cannot be read, which changes nothing.
        signing.Refused: changed() refuses it.
    """
    lines = changed(read(kept), argv)
    path = kept / FILE
    beside = path.with_name(f".{FILE}.{os.getpid()}")
    try:
        beside.write_text(json.dumps(lines, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        beside.replace(path)
    finally:
        beside.unlink(missing_ok=True)
    return f"{argv[1]} {argv[2]}: {words(lines[argv[1]].get(argv[2]))}"


def words(line: dict | None) -> str:
    return ", ".join(f"{key} {line[key]}" for key in OPTIONS if key in line) if line else "no line, the default counts"


def chosen(lines: dict[str, dict], name: str, kind: str) -> dict:
    """Args:
        lines: read().
        name: the agent that starts.
        kind: AGENT, or HUB for one the hub starts, whose name is new each
            time.

    Returns:
        The line of exactly that name, else the one all of its kind share,
        {} without either.
    """
    return lines[AGENT].get(name) or lines[kind].get(ALL) or {}


def options(line: dict) -> list[str]:
    """Returns:
        The options of Claude Code for the line's model and effort.
    """
    return [part for key in ("model", "effort") if key in line for part in (OPTIONS[key], line[key])]


def variables(line: dict) -> dict[str, str]:
    """Returns:
        The environment for the line's size, {} without one.
    """
    return {VARIABLE: str(line["compact"])} if "compact" in line else {}


def started(name: str, line: dict, rest: list[str]) -> int:
    """Args:
        name: the agent.
        line: what chosen() returned for it.
        rest: further words for Claude Code.

    Returns:
        2 when Claude Code did not start; else it took the place of this
        process.
    """
    print(f"agentlines: {name}: {words(line)}; see Controls › Agents to change it", file=sys.stderr)
    try:
        os.execvpe(PROGRAM, [PROGRAM, "--name", name, *options(line), *rest], {**os.environ, **variables(line)})
    except OSError as error:
        print(f"agentlines: {PROGRAM} did not start: {error}; install it or put it on PATH", file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(prog="agentlines", description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--kept", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("show").add_argument("name", nargs="?")
    starting = commands.add_parser("start")
    starting.add_argument("name")
    starting.add_argument("rest", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        lines = read(args.kept if args.kept else home())
    except LookupError as error:
        print(f"agentlines: {error}; fix that and start the agent again", file=sys.stderr)
        return 2
    if args.command == "show":
        rows = [(kind, name, line) for kind in KINDS for name, line in sorted(lines[kind].items()) if args.name in (None, name)]
        print("\n".join(f"{kind} {name}: {words(line)}" for kind, name, line in rows) or words(None))
        return 0
    return started(args.name, chosen(lines, args.name, AGENT), args.rest[1:] if args.rest[:1] == ["--"] else args.rest)


if __name__ == "__main__":
    sys.exit(main())
