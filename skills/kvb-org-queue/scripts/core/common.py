from __future__ import annotations

import ast
import functools
import hashlib
import importlib.util
import json
import math
import os
import re
import signal
import sys
from pathlib import Path
from types import ModuleType
from typing import NoReturn

HERE = Path(__file__).resolve().parents[1]
SKILLS = HERE.parents[1]
SCRIPT = HERE / "queue.py"
DESCRIPTION = ast.get_docstring(ast.parse(SCRIPT.read_text(encoding="utf-8"))).splitlines()[0]
PART_NAMES = ("signatures", "store", "joblog", "reasons", "grant", "decision", "escalation", "block", "hold", "commands")
SIBLINGS = {
    "watch": SKILLS / "kvb-org-organize" / "scripts" / "watch.py",
    "council": SKILLS / "kvb-org-organize" / "scripts" / "council.py",
    "rasci": SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py",
    "history": HERE / "history.py",
    "standstill": HERE / "standstill.py",
    "nofollow": SKILLS / "kvb-org-organize" / "scripts" / "nofollow.py",
    "councilroot": SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py",
    "limits": SKILLS / "kvb-org-organize" / "scripts" / "limits.py",
    "aimd": HERE / "aimd.py",
    "titles": HERE / "titles.py",
}
TOOLS = {"gates": SKILLS / "kvb-check-gate" / "scripts" / "gates.py"}
HOST_SKILLS = Path.home() / ".agents" / "skills"
EXE = os.path.realpath(sys.executable)
CODE_FILES = tuple(
    path.relative_to(SKILLS)
    for path in (SCRIPT, *(HERE / "core" / f"{name}.py" for name in ("common", *PART_NAMES)), *SIBLINGS.values())
)
POLL_SECONDS = 20
CLAIM_SECONDS = 3 * POLL_SECONDS
HOUR = 3600
CANCELLED = 3
NOT_RUN = 75
RAMP_SECONDS = 900
SETUP =frozenset({"cd", "pushd", "set", "source", ".", "export", "umask", "shopt", "trap"})
FORWARDED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
GATE = re.compile(r"\bgate\.py\s+(run|hold)\b")
THROUGH_QUEUE = re.compile(r"\bqueue\.py\s+hold\b")
BASH_RULE = re.compile(r"Bash(?:\((.*)\))?", re.DOTALL)
RULE_PART = re.compile(r"( \*|\*)")
BUDGET_KEYS = ("budget_percent.ram", "budget_percent.cpu")
OVERRIDE = "override"
SETTINGS = {
    "budget_percent": ("ram", "cpu"), "load_limits": ("cpu_percent", "mem_percent", "sample_seconds", "band_low", "band_high"),
}
PERCENT_KEYS = ("load_limits.cpu_percent", "load_limits.mem_percent", "load_limits.band_low", "load_limits.band_high")
BAND = {"band_low": 70, "band_high": 90}
GRANTED_CPU = "granted_cpu"
SLOT_LIMITS = "slot_limits"
NUMBER = re.compile(r"(0|[1-9][0-9]{0,5})(\.[0-9]{1,3})?")
HISTORY_SHOWN = 20
HOTFIX = "hotfix/"
PYTEST = frozenset({"pytest", "py.test"})
XDIST = frozenset({"-n", "--numprocesses"})
XDIST_LONG = "--numprocesses="
ADDOPTS = "PYTEST_ADDOPTS="
FROZEN = "footprint"
ALIASES = "aliases"
ADMIT = "admit"
ADMITS = "admits"
ADMIT_SECONDS = 120
GRANTED_MEM = "granted_mem"
CLAIMS = "claims"
DRAIN = "drain"
GRANTED = "granted_at"
STALL = "stall"
CLEANUP = "cleanup"
HANDOVER = "handover"
STACK = "stack:"
COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
PROJECT_ENV = re.compile(r"^COMPOSE_PROJECT_NAME=(.*)$", re.MULTILINE)
COMPOSE_NAME = re.compile(r"^name:[ \t]*([^#\n]*)", re.MULTILINE)
PROJECT_CHARS = re.compile(r"[a-z0-9_-]")
SLOT = "slot:"
SLOT_ENV = re.compile(r"^INFINITO_INSTANCE=(.*)$", re.MULTILINE)
SLOT_FILES = ("custom.env", ".env", "default.env")
BLOCKED = "blocked_since"
DEBOUNCE_SECONDS = 3 * POLL_SECONDS
DRAIN_AFTER_SECONDS = HOUR
IDLE_SECONDS = 30 * 60
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
RADIO_SECONDS = 30
PREFIX = "kvb-org-queue: "
TEXT = "<text>"
ESCALATION = (
    (30, "post", ("post", TEXT, "--to", "Main")),
    (60, "call", ("send", "call", TEXT, "--to", "Main")),
    (120, "security", ("send", "security", TEXT)),
    (240, "pan-pan", ("send", "pan-pan", TEXT)),
    (24 * 60, "mayday", ("send", "mayday", TEXT, "--no-silence")),
)
STEPS = {step: (minutes, argv) for minutes, step, argv in ESCALATION}


@functools.cache
def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_queue_{name}", {**SIBLINGS, **TOOLS}[name])
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


watch = sibling("watch")
history = sibling("history")
standstill = sibling("standstill")
nofollow = sibling("nofollow")
limit_file = sibling("limits")
aimd = sibling("aimd")
titles = sibling("titles")
STORE = watch.ROOT / "queue.json"
TITLES = watch.ROOT / titles.NAME
TITLES_LOCK = watch.ROOT / titles.LOCK
TITLE_WAIT = 0.5
TARGET = watch.ROOT / aimd.NAME
LOCK = watch.ROOT / "queue.lock"
HOLDS = watch.ROOT / "holds"
TAG = re.compile(r"\d+-\d+")
SILENCE = watch.ROOT / "radio-silence.json"
LOGS = watch.ROOT / "logs"
LOG = "log"
LOG_SUFFIX = ".log"
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
LOG_TEMP = re.compile(r"\.[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.[0-9a-f]{16}")
TEMP_SECONDS = 600
LOG_GENERATION = "user.kvb.generation"
LOG_CAP = 20 * 1024 * 1024
LOG_SECONDS = 86400
LOG_CHUNK = 1 << 16
PUMP_SECONDS = 5
READY = b"r"
PRE_SPLIT = "pre-split"
HISTORIES = (watch.HISTORY, watch.KEPT_HISTORY)
KIND_SETTINGS = (SLOT_LIMITS, history.RAM_CAP)
LEARNED: dict[str, tuple[dict, dict]] = {}


def code_bytes(root: Path, name: Path) -> bytes:
    """Returns:
        The bytes of root / name, else a marker naming the unreadable name.
    """
    try:
        return (root / name).read_bytes()
    except OSError:
        return b"\0unreadable\0" + bytes(name)


def code_of(root: Path) -> str | None:
    """Returns:
        The short hash of the queue code under root, an unreadable module of
        CODE_FILES hashed as its marker of code_bytes(); PRE_SPLIT when root
        holds a queue.py without core/ (an install from before the split),
        None when it holds no queue.py.
    """
    script = root / CODE_FILES[0]
    if not script.is_file():
        return None
    if not (script.parent / "core").is_dir():
        return PRE_SPLIT
    return hashlib.sha256(b"".join(code_bytes(root, name) for name in CODE_FILES)).hexdigest()[:12]


CODE = code_of(SKILLS)


class Stale(Exception):
    pass


class Disk(str):
    pass


class Outside(str):
    pass


def fail(message: str) -> NoReturn:
    print(f"queue: {message}", file=sys.stderr)
    sys.exit(2)


def config() -> dict:
    cfg, _ = watch.announced_config()
    if cfg is None:
        fail(f"no config at {watch.CONFIG}; the queue reads the kvb-org-organize watch config")
    problem = config_problem(cfg)
    if problem is not None:
        fail(problem)
    return cfg


def config_problem(cfg: dict) -> str | None:
    return watch.missing(cfg, (*BUDGET_KEYS, *watch.MEMORY_KEYS)) or cap_problem(cfg) or band_problem(cfg)


def band_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.band_low and band_high (BAND where unset) are no
        finite numbers above 0 with band_low below band_high, None when
        they are.
    """
    limits = cfg.get("load_limits")
    values = [limits.get(key, BAND[key]) if isinstance(limits, dict) else None for key in BAND]
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in values) and values[0] < values[1]:
        return None
    return "load_limits.band_low and load_limits.band_high are percentages above 0, band_low below band_high"


def band(cfg: dict) -> dict[str, dict[str, float]]:
    """Returns:
        {low: {ram, cpu}, high: {ram, cpu}}: the lower and upper limit of
        cpu and ram under the limits file in force (limit_file.KEY), else
        load_limits.band_low and band_high of the config, BAND where unset,
        for both resources.
    """
    held = cfg.get(limit_file.KEY)
    if held is not None:
        return {"low": {r: held[r]["lower"] for r in history.RESOURCES}, "high": {r: held[r]["upper"] for r in history.RESOURCES}}
    limits = cfg["load_limits"]
    low, high = (limits.get(key, BAND[key]) for key in BAND)
    return {"low": dict.fromkeys(history.RESOURCES, low), "high": dict.fromkeys(history.RESOURCES, high)}


def cap_problem(cfg: dict) -> str | None:
    """Returns:
        Why history.RAM_CAP is no {kind: percent above 0 up to 100} map, None
        when it is one or unset.
    """
    caps = cfg.get(history.RAM_CAP, {})
    if isinstance(caps, dict) and all(
        isinstance(cap, (int, float)) and not isinstance(cap, bool) and 0 < cap <= 100 for cap in caps.values()
    ):
        return None
    return f"{history.RAM_CAP} is no {{kind: percent above 0 up to 100}} map"


def fresh(cfg: dict) -> dict:
    """Returns:
        The config as it stands now under the limits file in force
        (watch.with_limits()), else cfg while the file is missing, unusable
        (watch.checked_config()) or incomplete, so a half-saved edit never
        ends a wait.
    """
    try:
        now = watch.with_limits(watch.checked_config(watch.load_config()))[0]
    except watch.UNUSABLE:
        return cfg
    if config_problem(now) is not None:
        return cfg
    return now


def caps(cfg: dict) -> dict[str, int]:
    return cfg.get(SLOT_LIMITS, {})


def marks(paths: tuple[Path, ...]) -> tuple[tuple[int, int, int] | None, ...]:
    found = []
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            found.append(None)
        else:
            found.append((info.st_ino, info.st_mtime_ns, info.st_size))
    return tuple(found)


def learned(cfg: dict, now: float) -> tuple[dict[str, dict], dict[str, dict]]:
    """Returns:
        history.learn over HISTORIES, computed once per process while both
        files keep their inode, mtime and size and cfg its learning keys; a
        row that leaves the window meanwhile counts until the next change.
    """
    key = json.dumps([marks(HISTORIES), cfg.get("light_kinds"), cfg.get(history.RAM_CAP), cfg.get("load_limits")], sort_keys=True)
    if key not in LEARNED:
        LEARNED.clear()
        LEARNED[key] = history.learn(history.read(HISTORIES), now, cfg)
    return LEARNED[key]


def limits(cfg: dict, kinds: dict[str, dict], entries: list[dict]) -> dict[str, tuple[int, str]]:
    return history.slot_limits(kinds, caps(cfg), {*cfg["slot_need_gb"], *(e["kind"] for e in entries)})
