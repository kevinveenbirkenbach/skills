#!/usr/bin/env python3
"""Run the skills' Bash and Agent hooks in one interpreter.

pre-bash       radio.py block, watch.py block, queue.py block, queue.py gate, graph.py hook, review_hook.py, body.py hook, merge_gate.py hook, branch_rule.py hook, agent_mode.py observe
post-bash      watch.py watch, log.py persist
pre-agent      queue.py gate
session-start  agent_mode.py session-start, reboot_check.py hook, queue.py block

Every handler reads the same hook event; exit 2 of any handler blocks with the
stderr of each handler that exited 2, otherwise their JSON answers merge. A
script runs its module code once per call, however many handlers it serves.
A handler of QUICK first asks its quick file, which answers the calls it can
settle alone the same way and leaves every other one to the handler. queue.py
at the session start has no command to judge: it loads the queue once, so a
queue that cannot load shows there and not only at the next heavy command.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
BLOCK = 2
HANDLERS = {
    "pre-bash": (
        ("kvb-org-radio/scripts/radio.py", "block"),
        ("kvb-org-organize/scripts/watch.py", "block"),
        ("kvb-org-queue/scripts/queue.py", "block"),
        ("kvb-org-queue/scripts/queue.py", "gate"),
        ("kvb-agent-optimize/scripts/graph.py", "hook"),
        ("kvb-code-review/scripts/review_hook.py", "hook"),
        ("kvb-git-pr-create/scripts/body.py", "hook"),
        ("kvb-git-pr-merge/scripts/merge_gate.py", "hook"),
        ("kvb-git-push/scripts/branch_rule.py", "hook"),
        ("kvb-org-organize/scripts/agent_mode.py", "observe"),
    ),
    "post-bash": (
        ("kvb-org-organize/scripts/watch.py", "watch"),
        ("kvb-org-perform/scripts/log.py", "persist"),
    ),
    "pre-agent": (
        ("kvb-org-queue/scripts/queue.py", "gate"),
    ),
    "session-start": (
        ("kvb-org-organize/scripts/agent_mode.py", "session-start"),
        ("kvb-org-rasci/scripts/reboot_check.py", "hook"),
        ("kvb-org-queue/scripts/queue.py", "block"),
    ),
}
QUICK = {"kvb-org-queue/scripts/queue.py": "kvb-org-queue/scripts/quickhook.py"}
MODULES: dict[Path, ModuleType] = {}
RANK = {"allow": 0, "ask": 1, "deny": 2}
JOINED = ("additionalContext", "systemMessage")


def exit_code(stop: SystemExit) -> int:
    if stop.code is None or isinstance(stop.code, int):
        return stop.code or 0
    print(stop.code, file=sys.stderr)
    return 1


def imported(path: Path) -> ModuleType:
    name = f"kvb_hook_{path.parent.parent.name.replace('-', '_')}_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    MODULES[path] = module
    return module


def quickly(script: str, sub: str, raw: str) -> str | None:
    """Returns:
        What the QUICK file of script prints for a call it settles with exit
        0; None when script itself has to answer: without such a file, when
        that file leaves the call to script, and on any error in it.
    """
    path = SKILLS / QUICK[script] if script in QUICK else None
    if path is None or not path.is_file():
        return None
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return out.getvalue() if (MODULES.get(path) or imported(path)).settled(sub, raw) else None
    except (Exception, SystemExit):  # noqa: BLE001
        return None


def handle(script: str, sub: str, raw: str) -> tuple[int, str, str]:
    """Args:
        script: the handler's path below SKILLS.
        sub: the subcommand its main() parses.
        raw: the hook event, given to the handler as its stdin.

    Returns:
        The handler's exit code, stdout and stderr; a missing script answers
        0 without output, a crash 1 with its traceback.
    """
    path = SKILLS / script
    if not path.is_file():
        return 0, "", ""
    if (answer := quickly(script, sub, raw)) is not None:
        return 0, answer, ""
    out, err = io.StringIO(), io.StringIO()
    sys.argv, sys.stdin = [str(path), sub], io.StringIO(raw)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            module = MODULES.get(path) or imported(path)
            code = module.main()
        except SystemExit as stop:
            code = exit_code(stop)
        except Exception:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            code = 1
    return code if isinstance(code, int) else 1, out.getvalue(), err.getvalue()


def merge_specific(into: dict, given: dict) -> None:
    decision = given.get("permissionDecision")
    held = into.get("permissionDecision")
    if decision in RANK and (held not in RANK or RANK[decision] > RANK[held]):
        into["permissionDecision"], into["permissionDecisionReason"] = decision, given.get("permissionDecisionReason", "")
    elif decision in RANK and decision == held and given.get("permissionDecisionReason"):
        into["permissionDecisionReason"] = "\n".join(filter(None, (into.get("permissionDecisionReason"), given["permissionDecisionReason"])))
    for key, value in given.items():
        if key in ("permissionDecision", "permissionDecisionReason"):
            continue
        if key in JOINED and isinstance(value, str) and isinstance(into.get(key), str):
            into[key] = f"{into[key]}\n{value}"
        else:
            into.setdefault(key, value)


def merged(outputs: list[str]) -> tuple[dict, list[str]]:
    """Returns:
        One hook answer from the handlers' JSON objects, and every other
        non-empty stdout text, which a hook answer cannot carry.
    """
    answer: dict = {}
    loose = []
    for text in filter(None, (output.strip() for output in outputs)):
        try:
            given = json.loads(text)
        except ValueError:
            given = None
        if not isinstance(given, dict):
            loose.append(text)
            continue
        for key, value in given.items():
            if key == "hookSpecificOutput" and isinstance(value, dict) and isinstance(answer.get(key, {}), dict):
                merge_specific(answer.setdefault(key, {}), value)
            elif key in JOINED and isinstance(value, str) and isinstance(answer.get(key), str):
                answer[key] = f"{answer[key]}\n{value}"
            else:
                answer.setdefault(key, value)
    return answer, loose


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in HANDLERS:
        print(f"usage: hooks.py {'|'.join(HANDLERS)}", file=sys.stderr)
        return 1
    stdin, stdout, stderr = sys.stdin, sys.stdout, sys.stderr
    raw = stdin.read()
    results = [handle(script, sub, raw) for script, sub in HANDLERS[sys.argv[1]]]
    sys.stdin = stdin
    blocked = [err for code, _, err in results if code == BLOCK]
    if blocked:
        stderr.write("".join(blocked))
        return BLOCK
    answer, loose = merged([out for _, out, _ in results])
    stderr.write("".join(err for _, _, err in results) + "".join(f"{text}\n" for text in loose))
    if answer:
        stdout.write(json.dumps(answer) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
