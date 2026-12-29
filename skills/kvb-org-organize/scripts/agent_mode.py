#!/usr/bin/env python3
"""
Args:
    agent_mode.py session-start: the SessionStart hook (hooks.py session-start);
        observes once and appends to $CLAUDE_ENV_FILE the lines that let every
        Bash call of the session run the probe once, inside its sandbox, and
        export KVB_MODE (mode-env.sh).
    agent_mode.py observe: the pre-bash hook; writes the session's mode files.
    agent_mode.py show [--session <id>]: prints the session's mode line.

Environment:
    KVB_MODE_DIR: where the mode files live, default STATE_ROOT; the session's
        sandbox must be able to write its probe file there.
    CLAUDE_PROJECT_DIR: the project whose .claude settings count, else the
        hook's cwd.
    CLAUDE_ENV_FILE: the file Claude Code sources before every Bash call.

Returns:
    <dir>/<session>.json {"mode", "probe", "isolation", "guards"} and <dir>/<session>.mode
    holding the mode alone, the value permission_hook.py sends with its hook
    beat and mode-env.sh exports as KVB_MODE. The exit code is 0, so no
    session fails to start or to run a command on it.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

GUARDED = "guarded"
PARTLY = "partly guarded"
FREE = "free"
UNKNOWN = "unknown"
BLOCKED = "blocked"
WRITABLE = "writable"
PENDING = "pending"
PROBES = (BLOCKED, WRITABLE, PENDING)
MANAGED = Path("/etc/claude-code/managed-settings.json")
STATE_ROOT = f"/tmp/claude-{os.getuid()}/kvb-mode"  # nocheck: security.temp-path -- Claude Code's per-user sandbox root, writable by the unsandboxed hook and every sandboxed Bash call alike; gettempdir() differs between the two
SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
ENV_SCRIPT = Path(__file__).resolve().with_name("mode-env.sh")
GUARDS = ("bubblewrap", "deny read", "write allowlist", "network proxy", "no escape hatch")
NO_ISOLATION = "none"
SANDBOX = "sandbox"
VM = "vm"
ISOLATIONS = (NO_ISOLATION, SANDBOX, VM)
ROOT = Path("/")
CONTAINER_MARKERS = (".dockerenv", "run/.containerenv")
DETECT_VIRT = "systemd-detect-virt"


def mode_dir() -> Path:
    return Path(os.environ.get("KVB_MODE_DIR") or STATE_ROOT)


def settings_files(project: Path, home: Path) -> list[Path]:
    """Returns:
        The settings files from the lowest to the highest precedence: user,
        project, project local, managed.
    """
    return [home / ".claude" / "settings.json", project / ".claude" / "settings.json", project / ".claude" / "settings.local.json", MANAGED]


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def merged(low: object, high: object) -> object:
    """Returns:
        high over low: objects merge key by key, lists join without
        repeats, any other value of high wins.
    """
    if isinstance(low, dict) and isinstance(high, dict):
        return {**low, **{key: merged(low.get(key), value) for key, value in high.items()}}
    if isinstance(low, list) and isinstance(high, list):
        return [*low, *(item for item in high if item not in low)]
    return high


def effective(paths: list[Path]) -> dict:
    """Args:
        paths: settings_files().

    Returns:
        The merged settings, the effective sandbox under "sandbox" and the
        env under "env".
    """
    result: dict = {}
    for path in paths:
        result = merged(result, read_json(path))
    return result


def covers(entry: str, path: Path, home: Path, project: Path) -> bool:
    """Returns:
        Whether the allowWrite entry, ~ and . expanded, is path or lies
        above it.
    """
    text = entry.replace("~", str(home), 1) if entry.startswith("~") else entry
    root = (project / text) if not text.startswith("/") else Path(text)
    try:
        path.relative_to(root.resolve() if root.exists() else root)
    except ValueError:
        return False
    return True


def guards(sandbox: dict, home: Path, project: Path) -> dict[str, bool]:
    """Args:
        sandbox: the effective "sandbox" settings.

    Returns:
        Each of GUARDS: bubblewrap on, a denyRead list, a write allowlist that
        leaves home and / out, the network proxy (on with the sandbox), and
        allowUnsandboxedCommands set false.
    """
    enabled = sandbox.get("enabled") is True
    filesystem = sandbox.get("filesystem") if isinstance(sandbox.get("filesystem"), dict) else {}
    writes = [entry for entry in filesystem.get("allowWrite") or [] if isinstance(entry, str)]
    wide = any(covers(entry, target, home, project) for entry in writes for target in (home, Path("/")))
    return {
        "bubblewrap": enabled,
        "deny read": enabled and bool(filesystem.get("denyRead")),
        "write allowlist": enabled and not wide,
        "network proxy": enabled,
        "no escape hatch": enabled and sandbox.get("allowUnsandboxedCommands") is False,
    }


def derive(held: dict[str, bool], probe: str) -> str:
    """Args:
        held: guards().
        probe: BLOCKED, WRITABLE or PENDING, the write outside the allowlist.

    Returns:
        FREE without bubblewrap; PARTLY when the probe could write or a guard
        is missing, whatever the settings declare; UNKNOWN while the probe is
        pending; GUARDED only with every guard and a blocked probe.
    """
    if not held.get("bubblewrap"):
        return FREE
    if probe == WRITABLE or not all(held.get(name) for name in GUARDS):
        return PARTLY
    if probe != BLOCKED:
        return UNKNOWN
    return GUARDED


def virtualized(root: Path) -> bool:
    """Args:
        root: the file system root, ROOT outside tests.

    Returns:
        Whether the session runs in a container or VM: a CONTAINER_MARKERS
        file under root, or DETECT_VIRT naming a technology; a host without
        DETECT_VIRT counts as bare metal.
    """
    if any((root / marker).exists() for marker in CONTAINER_MARKERS):
        return True
    tool = shutil.which(DETECT_VIRT)
    if tool is None:
        return False
    answer = subprocess.run([tool], capture_output=True, text=True, timeout=5, check=False).stdout.strip()
    return answer not in ("", NO_ISOLATION)


def isolation(held: dict[str, bool], root: Path) -> str:
    """Args:
        held: guards().
        root: the file system root virtualized() looks at.

    Returns:
        VM in a container or VM, else SANDBOX with bubblewrap, else
        NO_ISOLATION (requirement 310).
    """
    if virtualized(root):
        return VM
    return SANDBOX if held.get("bubblewrap") else NO_ISOLATION


def nofollow() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_mode_nofollow", Path(__file__).resolve().with_name("nofollow.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def placed(folder: Path) -> tuple[Path, Path]:
    """Returns:
        The directory that holds the per-user folder, its links resolved,
        and folder below it: from there on no link is followed.
    """
    base = folder.parent.parent.resolve()
    return base, base / folder.parent.name / folder.name


def probe_of(folder: Path, session: str) -> str:
    base, held = placed(folder)
    try:
        text = nofollow().read_text(base, held / f"{session}.probe").strip()
    except OSError:
        return PENDING
    return text if text in PROBES else PENDING


def observe(session: str, project: Path, home: Path, folder: Path) -> dict:
    """Returns:
        {"mode", "probe", "isolation", "guards"} of the session, written to
        its .json and .mode files in folder, each replaced whole.
    """
    settings = effective(settings_files(project, home))
    sandbox = settings.get("sandbox") if isinstance(settings.get("sandbox"), dict) else {}
    held = guards(sandbox, home, project)
    probe = probe_of(folder, session)
    seen = {"mode": derive(held, probe), "probe": probe, "isolation": isolation(held, ROOT), "guards": held}
    base, kept = placed(folder)
    base.mkdir(parents=True, exist_ok=True)
    for name, text in ((f"{session}.json", json.dumps(seen) + "\n"), (f"{session}.mode", seen["mode"] + "\n")):
        nofollow().replace(base, kept / name, text, 0o600)
    return seen


def env_lines(session: str, home: Path, folder: Path) -> str:
    """Returns:
        The lines for $CLAUDE_ENV_FILE: the session's mode file, probe file
        and probe target, a path in home outside the write allowlist, then
        mode-env.sh sourced.
    """
    pairs = (("KVB_MODE_FILE", folder / f"{session}.mode"), ("KVB_MODE_PROBE", folder / f"{session}.probe"), ("KVB_MODE_TARGET", home / f".kvb-mode-probe-{session}"))
    return "".join(f"export {name}={shlex.quote(str(value))}\n" for name, value in pairs) + f". {shlex.quote(str(ENV_SCRIPT))}\n"


def hook_input() -> tuple[str, Path] | None:
    try:
        hook = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return None
    session = str(hook.get("session_id") or "") if isinstance(hook, dict) else ""
    if not SESSION.fullmatch(session):
        return None
    project = os.environ.get("CLAUDE_PROJECT_DIR") or str(hook.get("cwd") or os.getcwd())
    return session, Path(project)


def main() -> int:
    verb = sys.argv[1] if len(sys.argv) > 1 else ""
    home, folder = Path.home(), mode_dir()
    if verb == "show":
        session = sys.argv[3] if sys.argv[2:3] == ["--session"] and len(sys.argv) > 3 else os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        print(json.dumps(read_json(folder / f"{session}.json")) if SESSION.fullmatch(session) else "{}")
        return 0
    if verb not in ("observe", "session-start"):
        print("usage: agent_mode.py session-start|observe|show [--session <id>]", file=sys.stderr)
        return 1
    given = hook_input()
    if given is None:
        return 0
    session, project = given
    try:
        observe(session, project, home, folder)
        target = os.environ.get("CLAUDE_ENV_FILE")
        if verb == "session-start" and target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(env_lines(session, home, folder))
    except OSError as error:
        print(f"agent_mode.py: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
