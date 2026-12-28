from __future__ import annotations

import json
import os
import re
import resource
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Collection
from pathlib import Path, PurePosixPath
from posixpath import basename

from quickcheck.content import is_template
from quickcheck.documents import BUDGET
from quickcheck.staged import (
    CLONE_TOKENS,
    IGNORE_FILE,
    OWNED_INSTALL,
    QUALITY_BY_DESIGN,
    QUALITY_CHECK,
    QUALITY_MISSING,
    QUALITY_UNREAD,
    Finding,
    NotChecked,
    Staged,
    Unchecked,
    is_lfs_pointer,
)

INSTALL = OWNED_INSTALL | {
    "git": "install git: https://git-scm.com/downloads",
    "shellcheck": "pipx install shellcheck-py",
    "markdownlint-cli2": "npm install --global --ignore-scripts markdownlint-cli2@0.25.0",
}
PYTHON = frozenset({".py", ".pyi"})
NOTEBOOK = ".ipynb"
RUFF = PYTHON | {NOTEBOOK}
NO_RULE = frozenset({None, "invalid-syntax"})
PYPROJECT = "pyproject.toml"
RUFF_FILES = frozenset({"ruff.toml", ".ruff.toml", PYPROJECT})
SHELL = frozenset({".sh", ".bash", ".ksh", ".dash"})
SHELL_LINE = re.compile(rb"#!\s*(?:\S*/)?(?:env\s+(?:(?:-|\w+=)\S*\s+)*)?(?:\S*/)?(?:busybox\s+)?(?:ba|da|k|a)?sh\b")
CODE = PYTHON | {
    ".sh", ".bash", ".ksh",
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".vue", ".svelte", ".coffee", ".css", ".scss", ".sass", ".less", ".styl",
    ".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx", ".m", ".mm", ".cs", ".fs", ".fsx", ".vb", ".rs", ".go", ".swift", ".zig", ".nim",
    ".java", ".kt", ".kts", ".scala", ".groovy", ".gradle", ".clj", ".cljs", ".ex", ".exs", ".erl", ".hs", ".ml", ".dart", ".sol",
    ".rb", ".php", ".lua", ".pl", ".pm", ".r", ".jl", ".ps1", ".psm1", ".sql",
}
NO_SHELL = CODE | {
    ".j2", ".jinja", ".jinja2", ".tmpl", ".tpl", ".template", ".gotmpl", ".erb", ".epp", ".ejs", ".hbs", ".mustache", ".mako", ".in",
    ".tcl", ".tk", ".exp", ".el",
}
PACKAGE_FILE = "package.json"
CLONE_FILES = frozenset({".jscpd.json", ".config/jscpd.json", ".config/.jscpd.json"})
CLONE_ANSWERS = dict.fromkeys(range(256), True)
CLONE_LIMITS = (*CLONE_TOKENS, "--max-lines", "1000000", "--max-size", "100mb", "--no-gitignore")
BUDGET_OVER = re.compile(r".*\bover \d+: (?:\d+ words|(?P<name>\S+))")
BUDGET_TOTAL = re.compile(r"total (?P<words>\d+)/(?P<limit>\d+) words")
SHELLCHECK_BYTES = 1 << 30
ABOVE = {"jscpd": (".ignore",), "markdownlint-cli2": ("node_modules", "package.json"), "ruff": (), "shellcheck": (".shellcheckrc", "shellcheckrc")}
REASON_CHARS = 200


def small_environment(staged: Staged, program: str) -> dict[str, str]:
    """Args:
        program: names the program, whose HOME is a new empty folder.

    Returns:
        All the environment of a program that reads files or runs code of the
        repository.
    """
    home = staged.scratch / f"home-{program}"
    home.mkdir()
    return {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "C.UTF-8"}


def run(staged: Staged, command: list[str], cwd: Path, answers: dict[int, bool]) -> tuple[str, str, bool]:
    """Args:
        command: the tool, which a missing or failing answer is reported
            under, and its arguments.
        answers: each exit code that is an answer, and whether it says the
            tool has findings.

    Returns:
        stdout, stderr and whether the tool has findings.
    """
    tool = command[0]
    env = small_environment(staged, tool)
    if shutil.which(tool) is None:
        raise NotChecked(tool, "not installed", INSTALL[tool])
    above = [folder / name for folder in staged.scratch.parents for name in ABOVE[tool] if (folder / name).exists()]
    if above:
        raise NotChecked(tool, f"{above[0]} would count as its settings and is none of the repository", "set TMPDIR to a folder without it above")
    result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode not in answers:
        raise failed(tool, f"exited {result.returncode}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout, result.stderr, answers[result.returncode]


def by_hand(tool: str) -> str:
    return f"run {tool} on the staged files by hand to see why"


def failed(tool: str, reason: str) -> NotChecked:
    return NotChecked(tool, " ".join(reason.split())[:REASON_CHARS], by_hand(tool))


def report(tool: str, text: str) -> list | dict:
    try:
        return json.loads(text)
    except ValueError as error:
        raise failed(tool, f"unreadable report: {error}") from error


def answered(tool: str, found: list, has_findings: bool) -> list:
    if has_findings and not found:
        raise failed(tool, "reports findings that could not be read")
    return found


def line_of(entry: dict) -> int:
    return 1 if entry["line"] is None else entry["line"]


def left_out(staged: Staged, data: dict) -> list[str]:
    """Returns:
        What quality says it did not judge. A file that is no text and the
        rules clean_cloud.py calls left out by design are none of it.
    """
    binary = {path for path in staged.files() if b"\0" in staged.raw(path)} | (staged.tracked - staged.regular)
    files = [entry for entry in (*data["unchecked"], *data["parse_incomplete"]) if entry not in binary]
    return files + [note for note in data["notes"] if QUALITY_UNREAD.match(note) and not QUALITY_BY_DESIGN.fullmatch(note)]


def quality(staged: Staged) -> list[Finding | Unchecked]:
    """Returns:
        The findings of quality and what it did not judge. Its temporary files
        lie in the folder this run deletes, as a late one leaves them there.
    """
    if not staged.status:
        return []
    own = staged.scratch / "quality"
    own.mkdir()
    result = subprocess.run(
        [sys.executable, QUALITY_CHECK, "--repo", str(staged.root), "--staged", "--json"], env={**os.environ, "TMPDIR": str(own)},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode not in (0, 1):
        *said, verdict = ["", *result.stderr.strip().splitlines()]
        reason = verdict.removeprefix("quality_check: ").split("; ")[0]
        if QUALITY_MISSING in verdict:
            raise NotChecked("quality", reason, INSTALL["quality"])
        raise failed("quality", " ".join([reason, *said[-1:]]))
    data = report("quality", result.stdout)
    found = [
        Finding(
            entry["path"], line_of(entry), "quality",
            f"{entry['rule']} [{entry['severity']}] {entry['summary']}",
            f"repair it, or except it with its reason in {IGNORE_FILE}",
        )
        for entry in data["findings"]
    ]
    unread = left_out(staged, data)
    if unread:
        reason = " ".join(f"left out {', '.join(unread)}".split())[:REASON_CHARS]
        found.append(Unchecked("quality", reason, "run quality check --staged to see all of it"))
    return answered("quality", found, result.returncode == 1)


def twin(staged: Staged, purpose: str, copy: Callable, left_out: str) -> Path:
    """Args:
        purpose: names the tool that needs the staged files another way than
            the checks beside it, which read the same tree.
        copy: puts one file from the first path to the second.
        left_out: the file name the twin does not get.
    """
    place = staged.scratch / purpose / staged.tree.name
    shutil.copytree(staged.tree, place, symlinks=True, copy_function=copy, ignore=shutil.ignore_patterns(left_out))
    return place


def there(staged: Staged, tool: str, settings: list[str]) -> list[str]:
    """Returns:
        The settings files. When one of them was not written the tool would
        judge by others, so the check ends as not checked.
    """
    for path in settings:
        if not (staged.tree / path).is_file():
            raise NotChecked(tool, f"its settings in {path} are unmerged or a link to no file of the repository", f"stage {shlex.quote(path)} as a file")
    return settings


def has_package_settings(staged: Staged, tool: str) -> bool:
    """Returns:
        Whether the package.json of the top folder holds settings under the
        name of the tool; a version number under it is a dependency.
    """
    if not there(staged, tool, [PACKAGE_FILE] if PACKAGE_FILE in staged.tracked else []):
        return False
    try:
        package = json.loads(staged.raw(PACKAGE_FILE))
    except ValueError as error:
        raise NotChecked(tool, f"{PACKAGE_FILE} is unreadable: {error}", f"repair {PACKAGE_FILE}") from error
    return isinstance(package, dict) and tool in package and isinstance(package[tool], dict)


def has_clone_limits(staged: Staged) -> bool:
    return bool(there(staged, "jscpd", sorted(CLONE_FILES & staged.tracked))) or has_package_settings(staged, "jscpd")


def clone_finding(staged: Staged, tree: Path, paths: Collection[str], clone: dict) -> Finding | None:
    """Args:
        tree: the folder jscpd ran in.
        paths: the staged files a finding may stand in.
        clone: an entry of the jscpd report.

    Returns:
        None when no line the change adds is part of the clone.
    """
    sides = [((tree / side["name"]).resolve().relative_to(tree).as_posix(), side["start"], side["end"]) for side in (clone["firstFile"], clone["secondFile"])]
    for (path, start, end), (other, other_start, other_end) in (sides, sides[::-1]):
        if path in paths and not staged.added[path].isdisjoint(range(start, end + 1)):
            message = f"lines {start}-{end} also stand in {other}:{other_start}-{other_end} ({clone['tokens']} tokens)"
            return Finding(path, start, "jscpd", message, "keep the block once and call it from both places")
    return None


def clones(staged: Staged) -> list[Finding]:
    """Returns:
        One finding per pair of equal blocks of which a line this change adds
        is part. The limits are those the jscpd settings of the repository
        set, else those kvb-code-clean gives principles.py. They also set the
        exit code and the name of the report, so any report is an answer.
    """
    paths = staged.added.keys() & set(staged.suffixed(CODE))
    if not paths:
        return []
    ignoring = any(basename(path) == ".ignore" for path in staged.tracked)
    tree = twin(staged, "unignored", os.link, ".ignore") if ignoring else staged.tree
    output = staged.scratch / "clones"
    limits = () if has_clone_limits(staged) else CLONE_LIMITS
    out, err, _ = run(staged, ["jscpd", *limits, "--reporters", "json", "--output", str(output), "--silent", "."], tree, CLONE_ANSWERS)
    reports = list(output.glob("*.json"))
    if len(reports) != 1:
        raise failed("jscpd", f"wrote no report: {err.strip() or out.strip()}")
    found = [clone_finding(staged, tree, paths, clone) for clone in report("jscpd", reports[0].read_text(encoding="utf-8"))["duplicates"]]
    return [finding for finding in found if finding is not None]


def is_ruff_settings(staged: Staged, path: str) -> bool:
    """Returns:
        Whether ruff takes its settings from the file; it says itself what is
        wrong with a pyproject.toml nobody can read.
    """
    if basename(path) != PYPROJECT:
        return True
    try:
        data = tomllib.loads(staged.text(path))
    except tomllib.TOMLDecodeError:
        return True
    return "tool" in data and "ruff" in data["tool"]


def ruff_finding(path: str, row: dict) -> Finding:
    """Args:
        row: an entry of the ruff report; in a notebook it counts the lines of
            each cell from 1, so the finding stands at line 1 and names both.
    """
    code = "syntax" if row["code"] in NO_RULE else row["code"]
    repair = "repair the syntax on this line" if code == "syntax" else f"ruff rule {code} explains it"
    if row["fix"] and row["fix"]["applicability"] == "safe":
        repair = f"ruff check --fix -- {shlex.quote(path)}"
    line = row["location"]["row"]
    if PurePosixPath(path).suffix.lower() == NOTEBOOK:
        return Finding(path, 1, "ruff", f"cell {row['cell']} line {line}: {code} {row['message']}", repair)
    return Finding(path, line, "ruff", f"{code} {row['message']}", repair)


def ruff(staged: Staged) -> list[Finding]:
    python = staged.suffixed(RUFF)
    files = there(staged, "ruff", [path for path in staged.tracked if basename(path) in RUFF_FILES]) if python else []
    settings = [path for path in files if is_ruff_settings(staged, path)]
    paths = [path for path in python if staged.governed(path, settings)]
    if not paths:
        return []
    out, _, has_findings = run(staged, ["ruff", "check", "--no-cache", "--no-fix", "--no-fix-only", "--force-exclude", "--output-format", "json", "--", *paths], staged.tree, {0: False, 1: True})
    tree = staged.tree.resolve()
    found = [ruff_finding(Path(row["filename"]).resolve().relative_to(tree).as_posix(), row) for row in report("ruff", out)]
    return answered("ruff", found, has_findings)


def is_shell(staged: Staged, path: str) -> bool:
    """Returns:
        Whether the #! line, or without one the suffix, says shell; a
        template, a file git lfs holds and a script whose shell line only
        starts another interpreter are no shell.
    """
    raw, suffix = staged.raw(path), PurePosixPath(path).suffix.lower()
    if is_lfs_pointer(raw) or is_template(path, raw.decode("utf-8", "replace")):
        return False
    if raw.startswith(b"#!"):
        return (suffix in SHELL or suffix not in NO_SHELL) and SHELL_LINE.match(raw) is not None
    return suffix in SHELL


def shellcheck(staged: Staged) -> list[Finding]:
    paths = [path for path in staged.files() if is_shell(staged, path)]
    if not paths:
        return []
    _, most = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (SHELLCHECK_BYTES if most == resource.RLIM_INFINITY else min(SHELLCHECK_BYTES, most), most))
    out, _, has_findings = run(staged, ["shellcheck", "--format=json1", "--external-sources", "--", *paths], staged.tree, {0: False, 1: True})
    found = [
        Finding(row["file"], row["line"], "shellcheck", f"SC{row['code']} {row['message']}", f"https://www.shellcheck.net/wiki/SC{row['code']}")
        for row in report("shellcheck", out)["comments"]
    ]
    return answered("shellcheck", found, has_findings)


def over_budget(output: str) -> list[tuple[str, str]]:
    """Returns:
        Per line of scripts/budget.py that names something over its limit the
        SKILL.md it is about, empty for the sum of several, and the line.
    """
    rows = []
    for row in output.splitlines():
        total = BUDGET_TOTAL.match(row)
        over = BUDGET_OVER.match(row)
        if over:
            rows.append((f"skills/{over['name']}/SKILL.md" if over["name"] else "", row))
        elif total and int(total["words"]) > int(total["limit"]):
            rows.append(("", row))
    return rows


def budget_report(staged: Staged) -> str:
    """Returns:
        What scripts/budget.py prints about the skills over their limits,
        empty when it ends with 0.
    """
    command = [sys.executable, BUDGET, "--repo", ".", "--top", "0"]
    result = subprocess.run(command, cwd=staged.tree, env=small_environment(staged, "budget"), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode == 0:
        return ""
    if result.returncode != 1 or not over_budget(result.stdout):
        raise NotChecked(BUDGET, f"exited {result.returncode}: {(result.stderr.strip() or result.stdout.strip())[-REASON_CHARS:]}", by_hand(BUDGET))
    return result.stdout


def budget(staged: Staged) -> list[Finding]:
    """Returns:
        What scripts/budget.py of the repository says about the staged skills;
        one this change leaves alone is an old fault. The sum of several
        skills stands at the first staged one.
    """
    skills = [path for path in staged.files() if basename(path) == "SKILL.md"]
    if not skills or BUDGET not in staged.regular:
        return []
    return [
        Finding(path if path in staged.regular else skills[0], 1, "budget", row, f"shorten it until python3 {BUDGET} --repo . --top 5 ends with 0")
        for path, row in over_budget(budget_report(staged))
        if path not in staged.regular or path in staged.status
    ]
