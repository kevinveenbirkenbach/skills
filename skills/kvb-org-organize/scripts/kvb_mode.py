#!/usr/bin/env python3
"""
Args:
    kvb_mode.py setup guarded|free [--repo <owner/name>]: run each declared
        step's setup for that mode, then check. Only the operator's own
        terminal runs it (make mode-setup, the hub's settings row); inside an
        agent or its sandbox it exits 2 without touching anything.
    kvb_mode.py check guarded|free [--repo <owner/name>]: one line per
        declared step, `OK`, `WARN` or `FAIL`, then exit 1 on any FAIL.

Inputs:
    CONFIGURE next to each skill's SKILL.md, its configure steps:
    {"steps": [step, ...]}, a step {"name", "modes": [mode, ...],
    "kind", ...} of one kind:
        env: "var", "value", optional "write": true. Check: the effective
            settings env holds var with value; with write the value lies
            inside the write allowlist in guarded mode. Setup: writes var
            into the user settings env, makes the folder of a write value.
        path: "path", "access" read or write. Check: read is not under
            denyRead and exists; write lies inside the write allowlist in
            guarded mode. Setup: makes a write folder.
        script: "check" and optional "setup", argv lists whose first word
            is a path below the skill folder; exit 0 is OK, any other FAIL.
        sandbox: the effective sandbox holds every agent_mode.GUARDS in
            guarded mode and is off in free mode; setup only points at
            Quality's sandbox stage row, since agents never edit settings.
    Values expand {home}, {tmp} (TMP_ROOT, the sandbox's own temp root),
    {runner_uid} (the uid of RUNNER) and {repo} (--repo). A step of the other
    mode prints OK as not needed.

Environment:
    KVB_SKILLS: the skills folder to read, default the one holding this
        script's skill.
    CLAUDE_PROJECT_DIR: the project whose .claude settings count, default
        the current directory.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pwd
import subprocess
import sys
from pathlib import Path
from types import ModuleType

CONFIGURE = "configure.json"
MODES = ("guarded", "free")
KINDS = ("env", "path", "script", "sandbox")
RUNNER = "kvb-runner"
TMP_ROOT = f"/tmp/claude-{os.getuid()}"  # nocheck: security.temp-path -- Claude Code's per-user sandbox temp root that {tmp} names in settings; gettempdir() differs inside and outside the sandbox
AGENT_MARKERS = ("CLAUDECODE", "SANDBOX_RUNTIME")
STAGE_HINT = "the sandbox keys come from Quality's managed-settings stage; release its install row"
SCRIPT_TIMEOUT = 300


def sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"kvb_mode_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODE = sibling("agent_mode")


def skills_root() -> Path:
    return Path(os.environ.get("KVB_SKILLS") or Path(__file__).resolve().parents[2])


def declared(root: Path) -> list[tuple[str, dict]]:
    """Returns:
        (skill name, step) per step of every skill's CONFIGURE under root,
        sorted by skill; a file that does not parse or a step without a
        known kind yields a step of kind "broken".
    """
    found = []
    for path in sorted(root.glob(f"*/{CONFIGURE}")):
        data = MODE.read_json(path)
        steps = data.get("steps") if isinstance(data.get("steps"), list) else None
        if steps is None:
            found.append((path.parent.name, {"name": CONFIGURE, "kind": "broken", "modes": list(MODES)}))
            continue
        for step in steps:
            good = isinstance(step, dict) and step.get("kind") in KINDS and isinstance(step.get("name"), str)
            found.append((path.parent.name, step if good else {"name": str(step)[:60], "kind": "broken", "modes": list(MODES)}))
    return found


def runner_uid() -> str:
    try:
        return str(pwd.getpwnam(RUNNER).pw_uid)
    except KeyError:
        return ""


def expand(text: str, repo: str) -> str | None:
    """Returns:
        text with {home}, {tmp}, {runner_uid} and {repo} filled in; None when
        a placeholder it holds has no value (no --repo, no RUNNER user).
    """
    values = {"home": str(Path.home()), "tmp": TMP_ROOT, "runner_uid": runner_uid(), "repo": repo}
    for key, value in values.items():
        if f"{{{key}}}" in text:
            if not value:
                return None
            text = text.replace(f"{{{key}}}", value)
    return text


class Context:
    def __init__(self, mode: str, repo: str) -> None:
        self.mode, self.repo = mode, repo
        self.home = Path.home()
        self.project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        self.settings = MODE.effective(MODE.settings_files(self.project, self.home))
        sandbox = self.settings.get("sandbox")
        self.sandbox = sandbox if isinstance(sandbox, dict) else {}
        env = self.settings.get("env")
        self.env = env if isinstance(env, dict) else {}

    def writable(self, path: Path) -> bool:
        """Returns:
            Whether a guarded agent may write path: below TMP_ROOT or an
            allowWrite entry of the effective sandbox.
        """
        filesystem = self.sandbox.get("filesystem") if isinstance(self.sandbox.get("filesystem"), dict) else {}
        entries = [TMP_ROOT, *(entry for entry in filesystem.get("allowWrite") or [] if isinstance(entry, str))]
        return any(MODE.covers(entry, path, self.home, self.project) for entry in entries)

    def denied(self, path: Path) -> bool:
        filesystem = self.sandbox.get("filesystem") if isinstance(self.sandbox.get("filesystem"), dict) else {}
        return any(MODE.covers(entry, path, self.home, self.project) for entry in filesystem.get("denyRead") or [] if isinstance(entry, str))


def check_env(step: dict, ctx: Context) -> tuple[str, str]:
    value = expand(str(step.get("value", "")), ctx.repo)
    var = str(step.get("var", ""))
    if value is None:
        return "WARN", f"{var}: a placeholder of {step.get('value')!r} has no value here"
    held = ctx.env.get(var)
    if held != value:
        return "FAIL", f"{var} is {held or 'unset'} in the settings env, expected {value}"
    if step.get("write") and ctx.mode == "guarded" and not ctx.writable(Path(value)):
        return "FAIL", f"{var}={value} lies outside the sandbox write allowlist"
    return "OK", f"{var}={value}"


def check_path(step: dict, ctx: Context) -> tuple[str, str]:
    path = expand(str(step.get("path", "")), ctx.repo)
    if path is None:
        return "WARN", f"a placeholder of {step.get('path')!r} has no value here"
    if step.get("access") == "write":
        if ctx.mode == "guarded" and not ctx.writable(Path(path)):
            return "FAIL", f"{path} lies outside the sandbox write allowlist"
        return "OK", f"{path} writable"
    if ctx.mode == "guarded" and ctx.denied(Path(path)):
        return "FAIL", f"{path} lies under denyRead"
    if not Path(path).exists():
        return "WARN", f"{path} does not exist yet"
    return "OK", f"{path} readable"


def script_argv(skill: Path, words: list, repo: str) -> list[str] | None:
    filled = [expand(str(word), repo) for word in words]
    if not filled or any(word is None for word in filled):
        return None
    script = skill / filled[0]
    return [sys.executable, str(script), *filled[1:]] if script.suffix == ".py" else [str(script), *filled[1:]]


def run_script(skill: Path, words: list, repo: str) -> tuple[str, str]:
    argv = script_argv(skill, words, repo)
    if argv is None:
        return "WARN", f"{' '.join(map(str, words))}: needs --repo or the {RUNNER} user"
    script = Path(argv[1] if argv[0] == sys.executable else argv[0])
    if not script.is_file():
        return "FAIL", f"{script} is missing"
    try:
        done = subprocess.run(argv, cwd=skill, capture_output=True, text=True, timeout=SCRIPT_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return "FAIL", f"{script.name}: {error}"
    last = (done.stdout.strip().splitlines() or done.stderr.strip().splitlines() or [""])[-1]
    return ("OK" if done.returncode == 0 else "FAIL"), f"{script.name} exit {done.returncode} {last}".strip()


def check_sandbox(ctx: Context) -> tuple[str, str]:
    held = MODE.guards(ctx.sandbox, ctx.home, ctx.project)
    missing = [name for name in MODE.GUARDS if not held[name]]
    if ctx.mode == "free":
        return ("OK", "sandbox off") if not held["bubblewrap"] else ("WARN", "sandbox still on for a free agent")
    return ("OK", "every guard set") if not missing else ("FAIL", f"missing guards: {', '.join(missing)}; {STAGE_HINT}")


def check_step(skill: Path, step: dict, ctx: Context) -> tuple[str, str]:
    """Returns:
        (level, text) of one declared step for ctx.mode: OK, WARN or FAIL.
    """
    if step["kind"] == "broken":
        return "FAIL", f"{CONFIGURE} holds no valid step here"
    if ctx.mode not in step.get("modes", MODES):
        return "OK", f"not needed for {ctx.mode} agents"
    if step["kind"] == "env":
        return check_env(step, ctx)
    if step["kind"] == "path":
        return check_path(step, ctx)
    if step["kind"] == "script":
        return run_script(skill, step.get("check") or [], ctx.repo)
    return check_sandbox(ctx)


def write_env(var: str, value: str, settings: Path) -> None:
    data = MODE.read_json(settings)
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    data["env"] = {**env, var: value}
    settings.parent.mkdir(parents=True, exist_ok=True)
    temp = settings.with_name(f".{settings.name}.{os.getpid()}")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, settings)


def setup_step(skill: Path, step: dict, ctx: Context) -> str:
    """Returns:
        What the step's setup did for ctx.mode, one line.
    """
    if step["kind"] == "broken" or ctx.mode not in step.get("modes", MODES):
        return "nothing to set up"
    if step["kind"] == "sandbox":
        return STAGE_HINT
    if step["kind"] == "script":
        return " ".join(run_script(skill, step["setup"], ctx.repo)) if step.get("setup") else "no setup"
    value = expand(str(step.get("value" if step["kind"] == "env" else "path", "")), ctx.repo)
    if value is None:
        return "a placeholder has no value here"
    if step["kind"] == "env":
        write_env(str(step["var"]), value, ctx.home / ".claude" / "settings.json")
    if step.get("write") or step.get("access") == "write":
        Path(value).mkdir(mode=0o700, parents=True, exist_ok=True)
    return f"set {value}"


def check(ctx: Context, root: Path, out=sys.stdout) -> int:
    failed = False
    for skill, step in declared(root):
        level, text = check_step(root / skill, step, ctx)
        failed = failed or level == "FAIL"
        print(f"{level:<4} {skill}/{step['name']}: {text}", file=out, flush=True)
    return 1 if failed else 0


def setup(ctx: Context, root: Path, out=sys.stdout) -> int:
    for skill, step in declared(root):
        print(f"setup {skill}/{step['name']}: {setup_step(root / skill, step, ctx)}", file=out, flush=True)
    return check(Context(ctx.mode, ctx.repo), root, out)


def main(argv: list[str] | None = None) -> int:
    cli = argparse.ArgumentParser(prog="kvb-mode", description="kvb-mode: set up and check every skill for guarded or free agents (requirement 283).")
    cli.add_argument("verb", choices=("setup", "check"))
    cli.add_argument("mode", choices=MODES)
    cli.add_argument("--repo", default="")
    args = cli.parse_args(argv)
    if args.verb == "setup" and any(os.environ.get(name) for name in AGENT_MARKERS):
        print("kvb-mode: setup runs only in the operator's own terminal, never in an agent or its sandbox", file=sys.stderr)
        return 2
    ctx = Context(args.mode, args.repo)
    return (setup if args.verb == "setup" else check)(ctx, skills_root())


if __name__ == "__main__":
    sys.exit(main())
