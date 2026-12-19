from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import review_scope
import review_tiers

SKILLS = Path(__file__).resolve().parents[2]
SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"
SECURITY = SKILLS / "kvb-check-security" / "scripts" / "security.py"
PRINCIPLES = SKILLS / "kvb-check-principles" / "scripts" / "principles.py"
MEASURE = SKILLS / "kvb-check-efficiency" / "scripts" / "measure.py"
QUEUE = SKILLS / "kvb-org-queue" / "scripts" / "queue.py"
CORES = QUEUE.with_name("cores.py")
LEGAL = SKILLS / "kvb-check-legal" / "checks.md"
TESTS = SKILL.parent / "tests.md"
WAIVERS = SKILL.parent / "scripts" / "waivers.py"
WATCH = SKILLS / "kvb-org-organize" / "scripts" / "watch.py"
CATALOG_CHECK = SKILL.parent / "scripts" / "catalogs.py"
QUALITY_DB = Path.home() / ".cache" / "quality" / "db"
PRINCIPLE_LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
SEVERITIES = ("critical", "high", "medium", "low", "info")
BLOCKING = ("critical", "high")
LIMIT = 100
LENS_SECONDS = 3600
TAIL = 2000
STANDARD_FILES = ("AGENTS.md", "CONTRIBUTING.md")
STANDARD_DIRS = ("docs/contributing/",)
ROLE = re.compile(r"^roles/([^/]+)/")
HEADING = re.compile(r"^#{1,6}\s+\S")
HARNESS = "harness:"
QUEUE_KIND = "review"
SIZE_BUCKETS = ((20, "s"), (150, "m"))
LARGEST_BUCKET = "l"
SEED_GB = 20
REVIEW_HOLD = "KVB_REVIEW_HOLD"
HELD = "held-"
HELD_MODES = ("staged", "all", "base")
LENS_MEMORY_GB = 30
HOLD_MEMORY_GB = LENS_MEMORY_GB + 2
MEMORY_POLL_SECONDS = 1
MAX_FILES = 50
GB = 1024**3
PROC = Path("/proc")
PAGE_BYTES = os.sysconf("SC_PAGE_SIZE")


@dataclass(frozen=True)
class Lens:
    """Args:
        name: the lens name findings carry.
        scope: "file" for a lens keyed per file, "diff" for one keyed by the
            whole change's patch id.
        script: whether review.py runs it as a process, inside the run's
            one queue.py hold (hold()); else a subagent or a harness skill
            judges and review.py records its answer.
        standards: whether its key carries the standards digest.
        strict: whether a skip or a failure leaves it unreviewed, so the
            verdict stays pending, instead of being listed as skipped.
    """

    name: str
    scope: str
    script: bool
    standards: bool
    strict: bool = False


SCRIPTS = (
    Lens("quality", "diff", True, False),
    Lens("security", "diff", True, False),
    Lens("principles", "diff", True, False),
    Lens("performance", "diff", True, False),
    Lens("waivers", "diff", True, False),
)
CATALOGS = Lens("catalogs", "diff", True, False, True)
RANGED = ("security", "waivers")
JUDGES = (
    Lens("standards", "file", False, True),
    Lens("legal", "file", False, False),
)
REVIEWER = Lens("reviewer", "file", False, True)
LENSES = (*SCRIPTS, *JUDGES)
SOURCES = {"security": SECURITY, "principles": PRINCIPLES, "performance": MEASURE, "waivers": WAIVERS, "catalogs": CATALOG_CHECK, "standards": SKILL, "legal": LEGAL, "reviewer": SKILL}
CHECKS = {"security": "kvb-check-security", "principles": "kvb-check-principles", "performance": "kvb-check-efficiency", "legal": "kvb-check-legal"}
SCORE_BLOCK = ("kvb-check-break-risk", "kvb-check-confidence", "kvb-check-score")


def every(harness: list[str], tier: str = review_tiers.FULL, paths: list[str] | None = None) -> list[Lens]:
    """Returns:
        The lenses of the tier: the script lenses always, CATALOGS when paths
        hold a generated catalog, one reviewer for standards and legal in
        SMALL, both judges above it, and the harness lenses
        review_tiers.harness_lenses() keeps.
    """
    judges = (REVIEWER,) if tier == review_tiers.SMALL else JUDGES
    kept = review_tiers.harness_lenses(tier, harness, paths or [])
    catalogs = (CATALOGS,) if review_scope.catalogs(paths or []) else ()
    return [*SCRIPTS, *catalogs, *judges, *(Lens(f"{HARNESS}{name}", "diff", False, False) for name in kept)]


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else "absent"


def accepted_digest() -> str:
    if not WATCH.is_file():
        return "absent"
    spec = importlib.util.spec_from_file_location("kvb_review_watch", WATCH)
    council = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(council)
    return file_digest(council.ACCEPTED) + file_digest(council.KEPT_ACCEPTED)


def version(lens: Lens) -> str:
    if lens.name == "security":
        return file_digest(SECURITY) + accepted_digest()
    if lens.name == "quality":
        binary = shutil.which("quality")
        if binary is None:
            return "absent"
        done = subprocess.run([binary, "--version"], capture_output=True, text=True, check=False)
        return " ".join(done.stdout.split()) or f"exit {done.returncode}"
    if lens.name.startswith(HARNESS):
        return file_digest(SKILL)
    if lens.standards:
        return file_digest(SKILL) + file_digest(TESTS)
    return file_digest(SOURCES[lens.name])


def quality_mode(repo: Path, scope: review_scope.Scope) -> list[str]:
    """Returns:
        quality's mode flags; a root range shares no merge base with the
        empty root commit, so it checks the whole tree with --all.
    """
    if scope.head is None:
        return ["--staged"]
    if scope.base == review_scope.root_base(repo):
        return ["--all"]
    return ["--base", scope.base]


def quality_command(repo: Path, scope: review_scope.Scope) -> list[str] | str:
    if scope.kind == review_scope.MERGE:
        return "quality checks from the merge base with HEAD, never a remerge diff, so a merge target leaves it out"
    binary = shutil.which("quality")
    if binary is None:
        return "quality is not installed; quality 003 brings it with kvb-quality-review"
    return [binary, "check", *quality_mode(repo, scope), "--db", str(QUALITY_DB), "--json"]


def principles_command(repo: Path, scope: review_scope.Scope, files: list[str]) -> list[str] | str:
    chosen = ["--staged"] if scope.head is None else [item for path in files for item in ("--file", path)]
    if not chosen:
        return "no changed file"
    return [sys.executable, "-I", str(PRINCIPLES), "--repo", str(repo), *chosen, *PRINCIPLE_LIMITS, "--json"]


def performance_command(scope: review_scope.Scope, measure: list[str]) -> list[str] | str:
    if not measure:
        return "no runnable code to measure: pass --measure <command> for a change to runnable code"
    return [sys.executable, "-I", str(MEASURE), "--base", scope.base, "--json", "--", *measure]


def catalogs_command(repo: Path, scope: review_scope.Scope, files: list[str]) -> list[str] | str:
    msgfmt = shutil.which("msgfmt")
    if msgfmt is None:
        return "msgfmt is not installed (gettext); the catalogs stay unreviewed and the verdict pending"
    where = ["--staged"] if scope.head is None else ["--rev", scope.head]
    return [sys.executable, "-I", str(CATALOG_CHECK), "--repo", str(repo), *where, "--msgfmt", msgfmt, *(item for path in files for item in ("--file", path))]


def command(lens: Lens, repo: Path, scope: review_scope.Scope, files: list[str], measure: list[str]) -> list[str] | str:
    """Args:
        files: the file list a lens gets; the changed catalogs for CATALOGS
            and for the RANGED lenses, which exclude them.

    Returns:
        The argv of a script lens for this change, or the reason it cannot
        run, which the review lists in place of its findings.
    """
    if lens.name == CATALOGS.name:
        return catalogs_command(repo, scope, files)
    if lens.name == "quality":
        return quality_command(repo, scope)
    if lens.name == "security":
        return [sys.executable, "-I", str(SECURITY), "--repo", str(repo), "--base", scope.base, "--json", *review_scope.excludes(files)]
    if lens.name == "principles":
        return principles_command(repo, scope, files)
    if lens.name == "waivers":
        return [sys.executable, "-I", str(WAIVERS), "--repo", str(repo), *(["--staged"] if scope.head is None else ["--base", scope.base, "--head", scope.head]), "--json",
                *review_scope.excludes(files)]
    return performance_command(scope, measure)


def held_mode(repo: Path, scope: review_scope.Scope) -> str:
    """Returns:
        The review.py subcommand a run's hold runs: HELD and the mode of
        quality_mode(), so the queue learns a staged, a whole-tree and a
        ranged run under signatures of their own (`review.py held-staged`,
        `held-all`, `held-base`), their peaks being far apart.
    """
    return HELD + quality_mode(repo, scope)[0].lstrip("-")


def size_bucket(files: int) -> str:
    """Returns:
        The subkind a run of that many changed files names (requirement 337,
        decision 4): `S` up to 20 files, `M` up to 150, `L` above.
    """
    return next((name for limit, name in SIZE_BUCKETS if files <= limit), LARGEST_BUCKET)


def hold(argv: list[str], task: str, files: int) -> list[str]:
    """Args:
        argv: the held argv.
        task: the register task.
        files: the run's changed files (review_scope.counted()).

    Returns:
        The one queue.py hold of a review run's held argv, its kind
        QUEUE_KIND and its subkind the size_bucket() of files, without --need-gb, so the queue books the disk and RAM
        it learned for that command, SEED_GB of RAM until it learned it,
        and with --max-gb HOLD_MEMORY_GB on the whole tree, above
        LENS_MEMORY_GB, so watched() stops a lens past its cap first and the
        run goes on with the next lens.
    """
    return [sys.executable, "-I", str(QUEUE), "hold", "--kind", f"{QUEUE_KIND}/{size_bucket(files)}", "--task", task, "--max-gb", str(HOLD_MEMORY_GB), "--seed-gb", str(SEED_GB), "--", *argv]


def taken(command: list[str]) -> int:
    """Returns:
        The exit code of the hold command, run with REVIEW_HOLD naming this
        process, which own_hold() of the held review.py checks. An interrupt
        reaches the hold as SIGTERM, which it forwards to its tree, and is
        raised once the hold ended, never the SIGKILL of subprocess.run that
        would leave the held tree outside the queue's accounting.
    """
    with subprocess.Popen(command, env={**os.environ, REVIEW_HOLD: str(os.getpid())}) as process:
        try:
            return process.wait()
        except KeyboardInterrupt:
            process.terminate()
            process.wait()
            raise


def own_hold() -> bool:
    """Returns:
        Whether REVIEW_HOLD names an ancestor of this process that runs
        review.py, as taken() sets it: a hold review.py took itself, never
        one a caller wrapped around it, whose lenses would nest holds.
    """
    marker = os.environ.get(REVIEW_HOLD, "")
    if not marker.isdigit() or os.getpid() not in tree(processes(), int(marker)):
        return False
    try:
        words = (PROC / marker / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return any(Path(os.fsdecode(word)).name == "review.py" for word in words)


def held_job() -> str | None:
    """Returns:
        The queue job id that queue.py hold put into the environment of its
        command under the variable cores.py names (JOB), None outside a hold
        and without an installed queue, which holds nothing.
    """
    if not CORES.is_file():
        return None
    spec = importlib.util.spec_from_file_location("kvb_review_queue_cores", CORES)
    cores = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cores)
    return os.environ.get(cores.JOB) or None


def processes() -> dict[int, tuple[int, int]]:
    """Returns:
        Per running process id its parent id and resident bytes, read from
        /proc; a process that ends while it is read is left out.
    """
    found = {}
    for entry in PROC.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            parent = int((entry / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1])
            pages = int((entry / "statm").read_text(encoding="utf-8").split()[1])
        except (OSError, ValueError, IndexError):
            continue
        found[int(entry.name)] = (parent, pages * PAGE_BYTES)
    return found


def tree(table: dict[int, tuple[int, int]], root: int) -> list[int]:
    """Returns:
        root and every descendant of it in processes() table, parents first;
        [] once root has ended.
    """
    members, at = ([root] if root in table else []), 0
    while at < len(members):
        members += [pid for pid, (parent, _) in table.items() if parent == members[at]]
        at += 1
    return members


def halt(pids: list[int]) -> None:
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)


def stop_reason(used: int, started: float) -> dict | None:
    if used > LENS_MEMORY_GB * GB:
        return {"capped": f"lens stopped at its memory cap of {LENS_MEMORY_GB} GB with {used / GB:.1f} GB resident"}
    if time.time() - started > LENS_SECONDS:
        return {"problem": f"timed out after {LENS_SECONDS} seconds"}
    return None


def watched(process: subprocess.Popen, started: float) -> tuple[str, str, dict | None]:
    """Returns:
        The stdout and stderr of process, with None when it ended on its own,
        else stop_reason(): its tree is killed once it holds more than
        LENS_MEMORY_GB resident or past LENS_SECONDS.
    """
    while True:
        try:
            out, err = process.communicate(timeout=MEMORY_POLL_SECONDS)
            return out, err, None
        except subprocess.TimeoutExpired:
            table = processes()
        members = tree(table, process.pid)
        reason = stop_reason(sum(table[pid][1] for pid in members), started) if members else None
        if reason is not None:
            halt(members)
            out, err = process.communicate()
            return out, err, reason


def run_one(repo: Path, item: tuple[Lens, list[str]]) -> tuple[str, dict]:
    lens, argv = item
    started = time.time()
    try:
        process = subprocess.Popen(argv, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError as error:
        return lens.name, {"started": started, "problem": str(error)}
    with process:
        out, err, reason = watched(process, started)
    if reason is not None:
        return lens.name, {"started": started, **reason}
    return lens.name, {"started": started, "code": process.returncode, "stdout": out, "stderr": err[-TAIL:]}


def run_all(repo: Path, jobs: list[tuple[Lens, list[str]]]) -> Iterator[tuple[str, dict]]:
    """Returns:
        Per lens, as soon as it ends, its name with its start time and exit
        code, stdout and stderr tail, or the problem that kept it from
        running; the jobs run one at a time, as parallel MEDUSA and quality
        runs of several reviews filled the RAM until systemd-oomd killed
        every agent (2026-12-01).
    """
    for job in jobs:
        yield run_one(repo, job)


def finding(lens: str, entry: dict, severity: str, rule: str, message: str) -> dict:
    line = entry.get("line")
    return {
        "lens": lens, "rule": rule, "severity": severity if severity in SEVERITIES else "medium",
        "path": str(entry.get("path") or entry.get("file") or "-"), "line": line if isinstance(line, int) else None,
        "message": message, "evidence": "",
    }


def security_findings(data: object) -> tuple[list[dict], str | None]:
    if not isinstance(data, dict):
        return [], "unreadable report"
    if data.get("security") is None:
        return [], str(data.get("problem"))
    return [finding("security", entry, entry["severity"], entry.get("rule") or "", f"MEDUSA {entry.get('rule') or 'finding'}") for entry in data.get("findings", [])], None


def principle_findings(data: list[dict]) -> tuple[list[dict], str | None]:
    return [finding("principles", entry, "medium", f"{entry['tool']}:{entry['lens']}", entry["message"]) for entry in data], None


def performance_findings(data: dict) -> tuple[list[dict], str | None]:
    return [finding("performance", {}, "medium", key, f"{key} {data[key]} % of the base") for key in ("efficiency", "speed") if data.get(key, 0) > LIMIT], None


def quality_findings(data: object) -> tuple[list[dict], str | None]:
    entries = data.get("findings", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    return [finding("quality", entry, str(entry.get("severity", "")).lower(), str(entry.get("rule") or entry.get("rule_id") or ""), str(entry.get("message") or entry.get("summary") or "")) for entry in entries if isinstance(entry, dict)], None


def waiver_findings(data: list[dict]) -> tuple[list[dict], str | None]:
    return [finding("waivers", entry, "high", entry["rule"], entry["message"]) for entry in data], None


def catalog_findings(data: object) -> tuple[list[dict], str | None]:
    if not isinstance(data, list):
        return [], "unreadable report"
    return [finding(CATALOGS.name, entry, "high", entry["rule"], entry["message"]) for entry in data], None


PARSERS = {"quality": quality_findings, "security": security_findings, "principles": principle_findings, "performance": performance_findings, "waivers": waiver_findings,
           "catalogs": catalog_findings}


def parsed(lens: str, result: dict) -> tuple[list[dict], str | None]:
    """Returns:
        The findings a script lens printed, or the problem that makes its
        output unusable.
    """
    if "problem" in result:
        return [], result["problem"]
    try:
        data = json.loads(result["stdout"])
    except ValueError:
        return [], f"exit {result['code']} without JSON: {result['stderr'].strip()[-300:]}"
    return PARSERS[lens](data)


def standards(repo: Path, paths: list[str]) -> list[str]:
    tracked = set(review_scope.git(repo, "ls-files", "-z").split("\0"))
    picked = {name for name in tracked if name in STANDARD_FILES or name.startswith(STANDARD_DIRS)}
    roles = {match.group(1) for path in paths if (match := ROLE.match(path))}
    picked |= {f"roles/{role}/AGENTS.md" for role in roles} & tracked
    return sorted(picked)


def standards_digest(repo: Path, names: list[str]) -> str:
    return hashlib.sha256("\0".join(f"{name}\0{file_digest(repo / name)}" for name in names).encode()).hexdigest()


def index(root: Path, names: list[str]) -> str:
    rows = []
    for name in names:
        path = root / name
        if path.is_file():
            rows += [f"{name}:{number} {text.strip()}" for number, text in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if HEADING.match(text)]
    return "\n".join(rows)


def cited(lens: Lens, repo: Path, names: list[str]) -> tuple[str, str]:
    """Returns:
        The index of the sections the lens may cite and where they live: the
        legal checks for legal, the standards files for standards, both for
        the reviewer of a SMALL review.
    """
    legal = index(LEGAL.parent, [LEGAL.name])
    if lens.name == "legal":
        return legal, f"{LEGAL}"
    rules = index(TESTS.parent, [TESTS.name])
    if lens.name == REVIEWER.name:
        return "\n".join(part for part in (index(repo, names), rules, legal) if part), f"{repo}, {TESTS} and {LEGAL}"
    return "\n".join(part for part in (index(repo, names), rules) if part), f"{repo} and {TESTS}"


def brief(lens: Lens, repo: Path, scope: review_scope.Scope, paths: list[str], names: list[str], run: tuple[str, str] = (review_tiers.DEFAULT_MODEL, review_tiers.EFFORT[review_tiers.PUSH])) -> str:
    """Args:
        paths: the files this subagent reviews, the ones the memory lacks.
        names: the standards files of the change.
        run: the model and effort the subagent is spawned with.

    Returns:
        The subagent's brief: only the hunks of its files and the index of
        the sections it may cite, never a whole standards document.
    """
    sections, source = cited(lens, repo, names)
    return "\n".join([
        "task-class: judgement",
        f"model: {run[0]}; effort: {run[1]}",
        f"Lens {lens.name} of kvb-code-review on {scope.spec}; read-only: never edit, stage, commit or push.",
        f"Files: {', '.join(paths) or 'none'}",
        f"Sections you may cite (read only those a hunk touches, by file:line under {source}):",
        sections or "none",
        "Hunks:",
        review_scope.hunks(repo, scope, paths) or "none",
        ('Answer one JSON array and nothing else: per finding {"rule": "<file:line of the cited rule>", "severity": "critical|high|medium|low", '
         '"path": "<file>", "line": <number>, "message": "<one line>", "evidence": "<quote or command>"}; [] when nothing holds.'),
    ])
