from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import review_accepted
import review_scope
import review_tiers
import review_words

SKILLS = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parents[1]
SECURITY = SKILLS / "kvb-check-security" / "scripts" / "security.py"
PRINCIPLES = SKILLS / "kvb-check-principles" / "scripts" / "principles.py"
MEASURE = SKILLS / "kvb-check-efficiency" / "scripts" / "measure.py"
QUEUE = SKILLS / "kvb-org-queue" / "scripts" / "queue.py"
CORES = QUEUE.with_name("cores.py")
LEGAL, AUTONOMY = SKILLS / "kvb-check-legal" / "checks.md", SKILLS / "kvb-check-autonomy" / "checks.md"
TESTS = HERE / "tests.md"
WAIVERS, CATALOG_CHECK = HERE / "scripts" / "waivers.py", HERE / "scripts" / "catalogs.py"
QUALITY_DB = Path.home() / ".cache" / "quality" / "db"
PRINCIPLE_LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
BLOCKING = ("critical", "high")
LENS_SECONDS = 3600
TAIL = 2000
STANDARD_FILES = ("AGENTS.md", "CONTRIBUTING.md")
STANDARD_DIRS = ("docs/contributing/",)
ROLE = re.compile(r"^roles/([^/]+)/")
HEADING = re.compile(r"^#{1,6}\s+\S")
HARNESS = "harness:"
QUEUE_KIND, HOTFIX = "review", "hotfix/"
SIZE_BUCKETS = ((20, "s"), (150, "m"))
LARGEST_BUCKET = "l"
SCANNED = "-quality"
SEED_GB = 12
REVIEW_HOLD = "KVB_REVIEW_HOLD"
HELD = "held-"
HELD_MODES = ("staged", "all", "base")
LENS_MEMORY_GB = 30
HOLD_MEMORY_GB = LENS_MEMORY_GB + 2
MEMORY_POLL_SECONDS = 1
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


Job = tuple[Lens, list[str]]
SECRETS = Lens("secrets", "diff", True, False, True)
SCRIPTS = (
    Lens("quality", "diff", True, False),
    SECRETS,
    Lens("security", "diff", True, False),
    Lens("principles", "diff", True, False),
    Lens("performance", "diff", True, False),
    Lens("waivers", "diff", True, False),
)
QUALITY = SCRIPTS[0]
SECRET_RULES = ("security.secret", "security.binary-code", "security.oversized-code")
EVERY_COMMIT = "every commit"
CATALOGS = Lens("catalogs", "diff", True, False, True)
RANGED = ("security", "waivers")
JUDGES = (
    Lens("standards", "file", False, True),
    Lens("legal", "file", False, False),
    Lens("autonomy", "file", False, False),
)
REVIEWER = Lens("reviewer", "file", False, True)
LENSES = (*SCRIPTS, *JUDGES)
SOURCES = {"security": SECURITY, "principles": PRINCIPLES, "performance": MEASURE, "waivers": WAIVERS, "catalogs": CATALOG_CHECK, "legal": LEGAL, "autonomy": AUTONOMY}
CHECKS = {"security": "kvb-check-security", "principles": "kvb-check-principles", "performance": "kvb-check-efficiency", "legal": "kvb-check-legal", "autonomy": "kvb-check-autonomy"}
SCORE_BLOCK = ("kvb-check-break-risk", "kvb-check-confidence", "kvb-check-score")


def every(harness: list[str], tier: str = review_tiers.FULL, paths: list[str] | None = None, github: bool = False) -> list[Lens]:
    """Args:
        github: whether review_github.quality_left() names a workflow.

    Returns:
        The script lenses, for github without QUALITY but always with SECRETS;
        CATALOGS when paths hold a generated catalog; one reviewer in SMALL,
        every judge above it; what review_tiers.harness_lenses() keeps.
    """
    judges = (REVIEWER,) if tier == review_tiers.SMALL else JUDGES
    kept = review_tiers.harness_lenses(tier, harness, paths or [])
    catalogs = (CATALOGS,) if review_scope.catalogs(paths or []) else ()
    scripts = [lens for lens in SCRIPTS if not (github and lens == QUALITY)]
    return [*scripts, *catalogs, *judges, *(Lens(f"{HARNESS}{name}", "diff", False, False) for name in kept)]


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else "absent"


def version(lens: Lens, paths: Container[str]) -> str:
    """Returns the version of a script lens; for security also the findings accepted on paths."""
    if lens.name == "security":
        return file_digest(SECURITY) + review_accepted.digest(paths)
    if lens in (QUALITY, SECRETS):
        binary = shutil.which("quality")
        if binary is None:
            return "absent"
        done = subprocess.run([binary, "--version"], capture_output=True, text=True, check=False)
        return " ".join(done.stdout.split()) or f"exit {done.returncode}"
    return file_digest(SOURCES[lens.name])


def versions(lens: Lens, paths: Container[str]) -> tuple[str, ...]:
    """Returns the key new findings get, then the earlier ones whose findings still count."""
    if lens.standards or lens.name.startswith(HARNESS):
        rules = (TESTS, AUTONOMY) if lens == REVIEWER else (TESTS,) if lens.standards else ()
        return review_words.keys("".join(map(file_digest, rules)))
    return (version(lens, paths),)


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


def secret_mode(repo: Path, scope: review_scope.Scope) -> list[str] | str:
    """Returns:
        quality's mode flags that look through every commit the change
        sends, or why none does: a merge from its first parent, and a first
        push only as one commit, since --all reads the last one alone.
    """
    if scope.head is None:
        return ["--staged"]
    if scope.kind == review_scope.MERGE:
        return ["--base", f"{scope.head}^1"]
    if scope.base != review_scope.root_base(repo):
        return ["--base", scope.base]
    if len(review_scope.git(repo, "rev-list", "--max-count=2", scope.head).split()) == 1:
        return ["--all"]
    return "a first push shows every old commit and this looks only at the last one: make it one commit first"


def quality_command(lens: Lens, repo: Path, scope: review_scope.Scope) -> list[str] | str:
    """Returns:
        The argv of the whole quality check, for SECRETS of SECRET_RULES
        without a database update, or why it cannot run. quality reads the
        commit checked out, never another one.
    """
    if scope.head is not None and scope.head != review_scope.commit(repo, "HEAD"):
        return "quality reads the commit checked out, and the change ends at another one"
    if scope.kind == review_scope.MERGE and lens == QUALITY:
        return "quality checks from the merge base with HEAD, never a remerge diff, so a merge target leaves it out"
    binary = shutil.which("quality")
    if binary is None:
        return "quality is not installed; quality 003 brings it with kvb-quality-review"
    if lens == QUALITY:
        return [binary, "check", *quality_mode(repo, scope), "--db", str(QUALITY_DB), "--json", *threads()]
    mode = secret_mode(repo, scope)
    return mode if isinstance(mode, str) else [binary, "check", *mode, "--db", str(QUALITY_DB), "--json", "--no-db-update", *(word for rule in SECRET_RULES for word in ("--rule", rule)), *threads()]


def threads() -> list[str]:
    """Returns:
        quality's --threads with the most cores the queue gives the held
        job, [] outside a hold: quality sizes semgrep by the host's cores,
        so on a job's four cores it held 24 GB instead of 6 (requirement
        428).
    """
    workers = held_value(lambda cores: cores.WORKER_VARIABLES[0]) if held_job() else None
    return ["--threads", workers] if workers else []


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
        files: the file list a lens gets, the changed catalogs for CATALOGS,
            the paths a RANGED lens excludes (review_run.inputs()).

    Returns:
        The argv of a script lens for this change, or the reason it cannot
        run, which the review lists in place of its findings.
    """
    if lens.name == CATALOGS.name:
        return catalogs_command(repo, scope, files)
    if lens in (QUALITY, SECRETS):
        return quality_command(lens, repo, scope)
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


def hold(argv: list[str], task: str, files: int, lenses: list[str]) -> list[str]:
    """Args:
        argv: the held argv.
        task: the register task; one of HOTFIX goes first in the queue.
        files: the run's changed files (review_scope.counted()).
        lenses: the names of the script lenses the run starts.

    Returns:
        The one queue.py hold of a review run's held argv, its kind
        QUEUE_KIND and its subkind the size_bucket() of files, with
        SCANNED behind it when the quality lens runs, which alone takes
        several times the RAM of the others, so the queue learns both runs
        apart (requirement 417, decision 5); without --need-gb, so the queue
        books the disk and RAM it learned for that command, SEED_GB of RAM
        until it learned it, and with --max-gb HOLD_MEMORY_GB on the whole
        tree, above LENS_MEMORY_GB, so watched() stops a lens past its cap
        first and the run goes on with the next lens.
    """
    kind = f"{QUEUE_KIND}/{size_bucket(files)}{SCANNED if 'quality' in lenses else ''}"
    return [sys.executable, "-I", str(QUEUE), "hold", "--kind", kind, "--task", task, *(["--hotfix", task.removeprefix(HOTFIX)] if task.startswith(HOTFIX) else []), "--max-gb", str(HOLD_MEMORY_GB), "--seed-gb", str(SEED_GB), "--", *argv]


def taken(command: list[str], repo: Path) -> int:
    """Args:
        command: the hold command.
        repo: the reviewed work tree the hold starts in, since the queue
            names its workdir, line and learned RAM by it, never by the
            folder review.py was called from.

    Returns:
        The exit code of the hold command, run with REVIEW_HOLD naming this
        process, which own_hold() of the held review.py checks. An interrupt
        reaches the hold as SIGTERM, which it forwards to its tree, and is
        raised once the hold ended, never the SIGKILL of subprocess.run that
        would leave the held tree outside the queue's accounting.
    """
    with subprocess.Popen(command, cwd=repo, env={**os.environ, REVIEW_HOLD: str(os.getpid())}) as process:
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
    return held_value(lambda cores: cores.JOB)


def held_value(name: Callable[[ModuleType], str]) -> str | None:
    """Args:
        name: the queue's cores.py -> the name of an environment variable
            its environment() sets for a held command.

    Returns:
        Its value, None when unset, empty or without an installed queue.
    """
    if not CORES.is_file():
        return None
    spec = importlib.util.spec_from_file_location("kvb_review_queue_cores", CORES)
    cores = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cores)
    return os.environ.get(name(cores)) or None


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


def run_all(repo: Path, jobs: list[Job]) -> Iterator[tuple[str, dict]]:
    """Returns:
        Per lens, as soon as it ends, its name with its start time and exit
        code, stdout and stderr tail, or the problem that kept it from
        running; the jobs run one at a time, as parallel MEDUSA and quality
        runs of several reviews filled the RAM until systemd-oomd killed
        every agent (2026-12-01).
    """
    for job in jobs:
        yield run_one(repo, job)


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
        The index of the sections the lens may cite and where they live: own
        checks, the standards files for standards, all of them for REVIEWER.
    """
    if lens in JUDGES and not lens.standards:
        return index(SKILLS, [f"{SOURCES[lens.name].relative_to(SKILLS)}"]), f"{SKILLS}"
    parts, places = [index(repo, names), index(TESTS.parent, [TESTS.name])], f"{repo} and {TESTS}"
    if lens == REVIEWER:
        parts, places = [*parts, index(SKILLS, [f"{path.relative_to(SKILLS)}" for path in (LEGAL, AUTONOMY)])], f"{places} and {SKILLS}"
    return "\n".join(filter(None, parts)), places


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
        review_words.ORDER.format(lens=lens.name, spec=scope.spec),
        f"Files: {', '.join(paths) or 'none'}",
        review_words.CITE.format(source=source),
        sections or "none",
        "Hunks:",
        review_scope.hunks(repo, scope, paths) or "none",
        review_words.ANSWER,
    ])
