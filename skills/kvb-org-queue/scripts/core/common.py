from __future__ import annotations

import ast
import functools
import hashlib
import importlib.util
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
PART_NAMES = (
    "host/heat", "commanding/settings", "signatures", "host/learning", "commanding/overrides", "store", "host/load", "waiting/waitmark",
    "running/terminals", "running/joblog", "waiting/disk", "reasons", "waiting/backfill", "order", "waiting/lane", "running/grant", "decision",
    "host/escalation", "commanding/block", "host/widen", "waiting/turns", "running/hold", "running/bond", "running/results", "commanding/commands", "waiting/forecast",
    "waiting/granted", "running/poll", "running/holder", "commanding/controls", "commanding/configure",
)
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
    "cores": HERE / "cores.py",
    "corespan": HERE / "corespan.py",
    "lightgate": HERE / "lightgate.py",
    "priority": HERE / "priority.py",
    "thermal": HERE / "thermal.py",
    "failsafe": HERE / "failsafe.py",
    "signing": HERE / "signing.py",
    "hubrows": HERE / "hubrows.py",
    "tables": HERE / "tables.py",
    "quarantine": HERE / "quarantine.py",
    "strategy": HERE / "strategy.py",
    "ladder": HERE / "ladder.py",
    "pausing": HERE / "pausing.py",
    "starving": HERE / "core" / "waiting" / "starving.py",
    "memcap": HERE / "memcap.py",
    "swapgate": HERE / "swapgate.py",
    "shortlane": HERE / "core" / "waiting" / "shortlane.py",
    "spawnguard": SKILLS / "kvb-org-organize" / "scripts" / "spawnguard.py",
}
TOOLS = {"gates": SKILLS / "kvb-check-gate" / "scripts" / "gates.py", "untrusted": SKILLS / "kvb-org-radio" / "scripts" / "untrusted.py"}
HOST_SKILLS = Path.home() / ".agents" / "skills"
EXE = os.path.realpath(sys.executable)
THERMAL_FILE = HERE.parent / "thermal.json"
CODE_FILES = tuple(
    path.relative_to(SKILLS)
    for path in (SCRIPT, *(HERE / "core" / f"{name}.py" for name in ("common", *PART_NAMES)), *SIBLINGS.values(), THERMAL_FILE)
)
POLL_SECONDS = 20
CLAIM_SECONDS = 3 * POLL_SECONDS
HOUR = 3600
CANCELLED = 3
NOT_RUN = 75
RAMP_SECONDS = 300
FORWARDED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
GATE = re.compile(r"\bgate\.py\s+(run|hold)\b")
THROUGH_QUEUE = re.compile(r"\bqueue\.py\s+hold\b")
BASH_RULE = re.compile(r"Bash(?:\((.*)\))?", re.DOTALL)
RULE_PART = re.compile(r"( \*|\*)")
BUDGET_KEYS = ("budget_percent.ram", "budget_percent.cpu")
OVERRIDE = "override"
Footprints = dict[str, dict[str, float]]
SETTINGS = {
    "budget_percent": ("ram", "cpu"),
    "load_limits": ("cpu_percent", "mem_percent", "sample_seconds", "band_low", "band_high", "light_nice", "core_ceiling", "core_floor", "temp_cap_c", "held_nice", "light_span_c", "cpu_overbook_percent"),
}
BOOKED_RAM = "booked_ram"
OVERBOOK_KEY = "cpu_overbook_percent"
OVERBOOK = 110
OVERBOOKS = (100, 150)
PERCENT_KEYS = ("load_limits.cpu_percent", "load_limits.mem_percent", "load_limits.band_low", "load_limits.band_high", "load_limits.core_ceiling")
BAND = {"band_low": 70, "band_high": 90}
GRANTED_CPU = "granted_cpu"
SLOT_LIMITS = "slot_limits"
NUMBER = re.compile(r"(0|[1-9][0-9]{0,5})(\.[0-9]{1,3})?")
HISTORY_SHOWN = 20
HOTFIX = "hotfix/"
FROZEN = "footprint"
SEED = "seed_ram"
CAP_RAM = "cap_ram"
ALIASES = "aliases"
ADMIT = "admit"
ADMITS = "admits"
ADMIT_SECONDS = 120
GRANTED_MEM = "granted_mem"
SETTLED = "settled"
HELD_RAM = "held_ram"
HELD_STEP = 1.0
SETTLE_POLLS = 3
PAGE_BYTES = os.sysconf("SC_PAGE_SIZE")
TREE_RSS = "tree_rss"
TREE_TICKS = "tree_ticks"
TREE_AWAY = "tree_away"
FITS_SINCE = "fits_since"
OUTSIDE_SINCE = "outside_since"
MARGIN_LEFT = "margin_left"
FULL_RAM = "full_ram"
EASED_MARKS = (OUTSIDE_SINCE, MARGIN_LEFT, FULL_RAM)
NEVER_FITS = "never fits even with the queue empty"
NEVER_FITS_AT = "never_fits_at"
DAMP_SECONDS = 300
MINUTES = "minutes"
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
IN_LINE = "waits in line behind "
AFTER = "waits for "
BACKFILLED = "backfilled"
DRAINED = "drained for "
STACK_COMMAND = re.compile(r"\b(?:make|docker|compose|podman|act|swarm)\b")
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
MOVED = "moved"
JUMP = "jump"
BARRIER = "barrier"
HELD_BY_BARRIER = "held by barrier "
OVERRIDES = "overrides"
OVERRIDE_SEQ = "override_seq"
SHARE_FIELDS = ("ram", "cpu")
OVERRIDE_HOURS = (1, 168)
SCOPE = re.compile(r"([a-z0-9][a-z0-9_-]{0,63})(?:/([a-z0-9][a-z0-9_-]{0,31}))?")
REPOSITORY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
PARKED = "parked"
PARKED_BY = "parked: "
PARK_SHOWN = 200
SAMPLE = "sample"
OPERATOR = "Operator"
SPEAKER = "kvb-org-queue"
CALLER = "CLAUDE_CODE_SESSION_ID"
STAYS = "stays"
DOCKER = "docker"
SANDBOX = "sandbox"
SESSION = "session"
ALONE = "alone"
PARENT = "session_process"
STOPPED = "stopped"
ENDED = "ended"
ENDED_KEPT = 100
ENDED_SECONDS = 7 * 86400
TIE = "KVB_QUEUE_TIE"
SESSION_GRACE = 5.0
UNTOLD = 1
CALL_SHOWN = 200
NICE = ("nice", "-n", "10")
IONICE = ("ionice", "-c3")
SYS_ENV = "KVB_QUEUE_SYS"
SYS = Path(os.environ.get(SYS_ENV) or "/sys")
NO_SENSOR = "no coretemp sensor: thermal gate off"
FULL, SMALL, NONE = "full", "small", "none"
THERMAL = "thermal_step"
READINGS = "thermal_readings"
COUNTS = "thermal_counts"
THERMAL_LIMITS = "thermal_limits"
REVIEW_NEED_GB = 0
REVIEW_KIND = "review"
REVIEW_SLOTS = 2
REVIEW_FLOOR = 20.0
LATCH_SLACK = 3.0


@functools.cache
def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_queue_{name}", {**SIBLINGS, **TOOLS}[name])
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


watch = sibling("watch")
history = sibling("history")
standstill = sibling("standstill")
nofollow = sibling("nofollow")
limit_file = sibling("limits")
cores = sibling("cores")
corespan = sibling("corespan")
OVERRIDE_FIELDS = ("slots", "ram", "cpu", "disk", *corespan.FIELDS)
lightgate = sibling("lightgate")
aimd = sibling("aimd")
titles = sibling("titles")
priorities = sibling("priority")
thermal = sibling("thermal")
failsafe = sibling("failsafe")
signing = sibling("signing")
starving = sibling("starving")
hubrows = sibling("hubrows")
strategies = sibling("strategy")
ladders = sibling("ladder")
pausing = sibling("pausing")
memcap = sibling("memcap")
swapgate = sibling("swapgate")
shortlane = sibling("shortlane")
PINS = (OVERRIDE, MOVED, JUMP, BARRIER, PARKED, shortlane.PARKED_SECONDS)
STRATEGY, ORDER = strategies.KEY, strategies.ORDER
FIFO, LIFO, SHORTEST, FAIR, WSJF, SMALLEST_RAM = strategies.ORDER_RULES
ORDER_RULES = strategies.ORDER_RULES
STORE = watch.ROOT / "queue.json"
TITLES = watch.ROOT / titles.NAME
TITLES_LOCK = watch.ROOT / titles.LOCK
TITLE_WAIT = 0.5
TARGET = watch.ROOT / aimd.NAME
LESSON = watch.ROOT / "queue-learned.json"
LESSON_LOCK = watch.ROOT / "queue-learned.lock"
LESSON_WAIT = 30.0
LESSON_LAG = 60.0
LOCK = watch.ROOT / "queue.lock"
HOLDS = watch.ROOT / "holds"
TAG = re.compile(r"\d+-\d+")
BELL = ".bell"
LEASE = watch.ROOT / "queue-evaluate.lock"
EVALUATED = "evaluated"
AFFINITY = "affinity"
SILENCE = watch.ROOT / "radio-silence.json"
LOGS = watch.ROOT / "logs"
LOG = "log"
LOG_SUFFIX = ".log"
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
LOG_TEMP = re.compile(r"\.[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.[0-9a-f]{16}")
TEMP_SECONDS = 600
LOG_GENERATION = "user.kvb.generation"
LOG_WAITS = "user.kvb.waits"
WAITS_LINE = b"KVB-WAITS "
LINE_KEPT = 4096
LOG_CAP = 20 * 1024 * 1024
LOG_SECONDS = 86400
LOG_CHUNK = 1 << 16
PUMP_SECONDS = 5
READY = b"r"
PRE_SPLIT = "pre-split"
HISTORIES = (watch.HISTORY, watch.KEPT_HISTORY)
KIND_SETTINGS = (SLOT_LIMITS, history.RAM_CAP)
SIZING = {"core_ceiling": cores.SHARE, "core_floor": cores.FLOOR}
LEARNED: dict[tuple[str, str], tuple[dict, dict]] = {}
DURATIONS: dict[str, dict] = {}
ROWS: dict[str, list[dict]] = {}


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


class Slot(str):
    pass


def fail(message: str) -> NoReturn:
    print(f"queue: {message}", file=sys.stderr)
    sys.exit(2)


def unmark(entry: dict) -> None:
    """Args:
        entry: a queue entry, its EASED_MARKS dropped in place.
    """
    for mark in EASED_MARKS:
        entry.pop(mark, None)
