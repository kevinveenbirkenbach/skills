from __future__ import annotations

import functools
import importlib.util
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol

from .signed import CLIENT, opscripts

SCRIPT_TIMEOUT = 60
OUTPUT_LIMIT = 4000
FIRST_LINE_LIMIT = 200
ELIDED = "..."
ADDED_BY = {"KVB_ROW_ADDED_BY": "hub"}
SAFE_PATH = "/usr/local/bin:/usr/bin:/bin"
CONFIG_ENV = "AGENTS_COUNCIL_CONFIG"
RADIO = "kvb-org-radio/scripts/radio.py"
RADIO_ACL = "kvb-org-radio/scripts/acl.py"
RADIO_UNTRUSTED = "kvb-org-radio/scripts/untrusted.py"
RASCI ="kvb-org-rasci/scripts/rasci.py"
NIGHT = "kvb-org-suspend/scripts/night.py"
OPERATOR_SCRIPT = "kvb-org-operator/scripts/operator.py"
ESTIMATE = "kvb-org-queue-estimate/scripts/estimate.py"


def bounded(stdout: str) -> str:
    """Returns:
        stdout when it fits OUTPUT_LIMIT, else its first line, whole or not
        at all once over FIRST_LINE_LIMIT, ELIDED and the last OUTPUT_LIMIT
        characters of the rest: the first line a caller parses, like the ts
        radio.py prints, outlives a long output.
    """
    if len(stdout) <= OUTPUT_LIMIT:
        return stdout
    first, _, rest = stdout.partition("\n")
    return "\n".join([first if len(first) <= FIRST_LINE_LIMIT else "", ELIDED, rest[-OUTPUT_LIMIT:]])


def script_env(home: Path, council: Path) -> dict[str, str]:
    """Returns:
        The whole environment of a skill script: PATH, HOME, the council
        and, when the hub has them, CONFIG_ENV, the read-only mount of the
        queue config, and the read-only mounts of the repository's and the
        installed operator scripts compose.yml passes, with the hub's own
        client directory, whose opscripts.py operator.py add --script loads
        (requirement 307); ADDED_BY, by which operator.py add knows that this
        container holds nothing a row names (requirement 455); nothing else
        of the hub's.
    """
    passed = {name: os.environ[name] for name in (CONFIG_ENV, opscripts.INSTALLED_ENV, opscripts.REPO_ENV) if name in os.environ}
    client = {opscripts.CLIENT_ENV: str(CLIENT)} if opscripts.REPO_ENV in os.environ else {}
    return {"PATH": SAFE_PATH, "HOME": str(home), "AGENTS_COUNCIL_ROOT": str(council), "PYTHONDONTWRITEBYTECODE": "1", **ADDED_BY, **passed, **client}


def script_module(script: Path) -> ModuleType | None:
    """Returns:
        The installed script as a module, loaded again after an install
        changed it, None when it is missing or does not load.
    """
    try:
        changed = script.stat().st_mtime_ns
    except OSError:
        return None
    return loaded(script, changed)


def task_pattern(skills: Path) -> re.Pattern[str] | None:
    """Args:
        skills: the installed skills directory, the hub's --skills mount.

    Returns:
        TASK of the installed kvb-org-rasci rasci.py, the one rule for
        register task ids; None when the script is missing, does not load or
        holds no compiled pattern.
    """
    found = getattr(script_module(skills / RASCI), "TASK", None)
    return found if isinstance(found, re.Pattern) else None


@functools.cache
def loaded(script: Path, changed: int) -> ModuleType | None:
    spec = importlib.util.spec_from_file_location(f"kvb_orchestrator_{script.stem}_{changed}", script)
    if spec is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except (OSError, ImportError, RuntimeError, SyntaxError):
        sys.modules.pop(spec.name, None)
        return None
    return module


class Runner(Protocol):
    skills: Path

    def run(self, script: str, args: list[str]) -> dict: ...


@dataclass(frozen=True)
class Scripts:
    skills: Path
    council: Path
    home: Path

    def run(self, script: str, args: list[str]) -> dict:
        command = " ".join([Path(script).name, *args])
        env = script_env(self.home, self.council)
        try:
            done = subprocess.run(
                [sys.executable, str(self.skills / script), *args],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=SCRIPT_TIMEOUT,
                env=env,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            partial = error.stdout.decode("utf-8", errors="replace") if isinstance(error.stdout, bytes) else error.stdout or ""
            return {"command": command, "code": -1, "stdout": bounded(partial), "stderr": str(error)}
        except OSError as error:
            return {"command": command, "code": -1, "stdout": "", "stderr": str(error)}
        return {"command": command, "code": done.returncode, "stdout": bounded(done.stdout), "stderr": done.stderr[-OUTPUT_LIMIT:]}
