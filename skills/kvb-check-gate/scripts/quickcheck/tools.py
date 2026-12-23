from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Collection
from pathlib import Path, PurePosixPath
from posixpath import basename

from quickcheck.documents import SKILL_WORDS
from quickcheck.staged import CODE_CLEAN, Finding, NotChecked, Staged

QUALITY_CHECK = CODE_CLEAN / "quality_check.py"
INSTALL = {
    "git": "install git: https://git-scm.com/downloads",
    "quality": "nix profile install github:infinito-nexus/quality/<release-tag>",
    "jscpd": "npm install --global --ignore-scripts jscpd",
    "ruff": "pipx install ruff",
    "shellcheck": "pipx install shellcheck-py",
    "markdownlint-cli2": "npm install --global --ignore-scripts markdownlint-cli2",
}
PYTHON = frozenset({".py", ".pyi"})
NOTEBOOK = ".ipynb"
RUFF = PYTHON | {NOTEBOOK}
RUFF_FILES = frozenset({"ruff.toml", ".ruff.toml"})
MARKDOWN = frozenset({".md", ".markdown"})
MARKDOWNLINT_FILES = re.compile(r"\.markdownlint(?:-cli2)?\.(?:jsonc?|ya?ml|cjs|mjs)")
MARKDOWNLINT_FIX = re.compile(rb"(\bfix[\"']?\s*:\s*)true\b", re.IGNORECASE)
MARKDOWNLINT_ROW = re.compile(r"(?P<path>.+?):(?P<line>\d+)(?::\d+)? (?:(?P<severity>error|warning) )?(?P<message>\S+/\S+ .+)")
GLOB_SIGNS = re.compile(r"^-|[^\w./ -]+", re.ASCII)
SHELL = frozenset({".sh", ".bash", ".ksh", ".dash"})
SHELL_LINE = re.compile(rb"#!\s*(?:\S*/)?(?:env\s+(?:-\S+\s+)*)?(?:\S*/)?(?:ba|da|k)?sh\b")
CODE = PYTHON | SHELL | {
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".java", ".kt", ".scala", ".go", ".rs", ".swift",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".lua", ".pl", ".dart", ".sql", ".css", ".scss",
}
NO_SHELL = CODE | {
    ".j2", ".jinja", ".jinja2", ".tmpl", ".tpl", ".template", ".gotmpl", ".erb", ".epp", ".ejs", ".hbs", ".mustache", ".mako", ".in",
    ".tcl", ".tk", ".exp", ".el",
}
JSCPD_KEY = re.compile(r'"jscpd"\s*:\s*\{')
CLONE_LIMITS = ("--min-tokens", "50", "--max-size", "100mb", "--no-gitignore")
BUDGET = "scripts/budget.py"
BUDGET_OVER = re.compile(r"(?P<what>.*\bover \d+): (?P<name>\S+)")
BUDGET_TOTAL = re.compile(r"total (?P<words>\d+)/(?P<limit>\d+) words")
REASON_CHARS = 200


def run(tool: str, command: list[str], cwd: Path, answers: dict[int, bool]) -> tuple[str, str, bool]:
    """Args:
        tool: the name a missing or failing answer is reported under.
        answers: each exit code that is an answer, and whether it says the
            tool has findings.

    Returns:
        stdout, stderr and whether the tool has findings.
    """
    if shutil.which(command[0]) is None:
        raise NotChecked(tool, "not installed", INSTALL[tool])
    result = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode not in answers:
        raise failed(tool, f"exited {result.returncode}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout, result.stderr, answers[result.returncode]


def failed(tool: str, reason: str) -> NotChecked:
    return NotChecked(tool, " ".join(reason.split())[:REASON_CHARS], INSTALL[tool])


def report(tool: str, text: str) -> list | dict:
    try:
        return json.loads(text)
    except ValueError as error:
        raise failed(tool, f"unreadable report: {error}") from error


def answered(tool: str, found: list[Finding], has_findings: bool) -> list[Finding]:
    if has_findings and not found:
        raise failed(tool, "reports findings that could not be read")
    return found


def line_of(entry: dict) -> int:
    return 1 if entry.get("line") is None else entry["line"]


def quality(staged: Staged) -> list[Finding]:
    if not staged.status:
        return []
    result = subprocess.run(
        [sys.executable, str(QUALITY_CHECK), "--repo", str(staged.root), "--staged", "--json"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode == 0:
        return []
    if result.returncode != 1:
        *said, verdict = ["", *result.stderr.strip().splitlines()]
        raise failed("quality", " ".join([verdict.removeprefix("quality_check: ").split("; ")[0], *said[-1:]]))
    data = report("quality", result.stdout)
    found = [
        Finding(
            entry["path"], line_of(entry), "quality",
            f"{entry['rule']} [{entry['severity']}] {entry.get('message') or entry.get('summary')}",
            "repair it, or except it with its reason in .qualityignore.yml",
        )
        for entry in data["findings"]
    ]
    return answered("quality", found, True)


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


def has_clone_limits(staged: Staged) -> bool:
    return ".jscpd.json" in staged.tracked or ("package.json" in staged.regular and JSCPD_KEY.search(staged.text("package.json")) is not None)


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
        is part. The limits are those the .jscpd.json or package.json of the
        repository sets, else those kvb-code-clean gives principles.py.
    """
    paths = staged.added.keys() & set(staged.suffixed(CODE))
    if not paths:
        return []
    ignoring = any(basename(path) == ".ignore" for path in staged.tracked)
    tree = twin(staged, "unignored", os.link, ".ignore") if ignoring else staged.tree
    output = staged.scratch / "clones"
    limits = () if has_clone_limits(staged) else CLONE_LIMITS
    run("jscpd", ["jscpd", *limits, "--reporters", "json", "--output", str(output), "--silent", "."], tree, {0: False, 1: True})
    try:
        text = (output / "jscpd-report.json").read_text(encoding="utf-8")
    except OSError as error:
        raise failed("jscpd", f"wrote no report: {error.strerror}") from error
    found = [clone_finding(staged, tree, paths, clone) for clone in report("jscpd", text)["duplicates"]]
    return [finding for finding in found if finding is not None]


def is_ruff_settings(staged: Staged, path: str) -> bool:
    if basename(path) == "pyproject.toml":
        return (staged.tree / path).is_file() and "[tool.ruff" in staged.text(path)
    return basename(path) in RUFF_FILES


def ruff_finding(path: str, row: dict) -> Finding:
    """Args:
        row: an entry of the ruff report; in a notebook it counts the lines of
            each cell from 1, so the finding stands at line 1 and names both.
    """
    code = "syntax" if row["code"] is None else row["code"]
    repair = f"ruff check --fix {shlex.quote(path)}" if row["fix"] else f"ruff rule {code} explains it"
    line = row["location"]["row"]
    if PurePosixPath(path).suffix.lower() == NOTEBOOK:
        return Finding(path, 1, "ruff", f"cell {row['cell']} line {line}: {code} {row['message']}", repair)
    return Finding(path, line, "ruff", f"{code} {row['message']}", repair)


def ruff(staged: Staged) -> list[Finding]:
    settings = [path for path in staged.tracked if is_ruff_settings(staged, path)]
    paths = [path for path in staged.suffixed(RUFF) if staged.governed(path, settings)]
    if not paths:
        return []
    out, _, has_findings = run("ruff", ["ruff", "check", "--no-cache", "--no-fix", "--no-fix-only", "--force-exclude", "--output-format", "json", "--", *paths], staged.tree, {0: False, 1: True})
    tree = staged.tree.resolve()
    found = [ruff_finding(Path(row["filename"]).resolve().relative_to(tree).as_posix(), row) for row in report("ruff", out)]
    return answered("ruff", found, has_findings)


def is_shell(staged: Staged, path: str) -> bool:
    """Returns:
        Whether the suffix or the #! line says shell; a template and a script
        whose shell line only starts another interpreter are no shell.
    """
    suffix = PurePosixPath(path).suffix.lower()
    return suffix in SHELL or (suffix not in NO_SHELL and SHELL_LINE.match(staged.raw(path)) is not None)


def shellcheck(staged: Staged) -> list[Finding]:
    paths = [path for path in staged.files() if is_shell(staged, path)]
    if not paths:
        return []
    out, _, has_findings = run("shellcheck", ["shellcheck", "--format=json1", "--external-sources", "--", *paths], staged.tree, {0: False, 1: True})
    found = [
        Finding(row["file"], row["line"], "shellcheck", f"SC{row['code']} {row['message']}", f"https://www.shellcheck.net/wiki/SC{row['code']}")
        for row in report("shellcheck", out)["comments"]
    ]
    return answered("shellcheck", found, has_findings)


def markdownlint_paths(staged: Staged) -> list[str]:
    settings = [path for path in staged.tracked if MARKDOWNLINT_FILES.fullmatch(basename(path))]
    return [path for path in staged.suffixed(MARKDOWN) if staged.governed(path, settings)]


def unfixed(staged: Staged) -> Path:
    """Returns:
        The staged files with `fix: true` turned off in the settings of
        markdownlint-cli2, which has no flag against it: it would repair the
        files the other checks read and name nothing.
    """
    settings = [path for path in staged.tracked if MARKDOWNLINT_FILES.fullmatch(basename(path))]
    fixing = [path for path in settings if (staged.tree / path).is_file() and MARKDOWNLINT_FIX.search(staged.raw(path))]
    if not fixing:
        return staged.tree
    tree = twin(staged, "unfixed", shutil.copy2, "")
    for path in fixing:
        (tree / path).write_bytes(MARKDOWNLINT_FIX.sub(rb"\1false", staged.raw(path)))
    return tree


def markdownlint_errors(staged: Staged, output: str) -> list[re.Match[str]]:
    rows = [row for line in output.splitlines() if (row := MARKDOWNLINT_ROW.fullmatch(line.strip())) and row["severity"] != "warning"]
    if not rows or any(row["path"] not in staged.tracked for row in rows):
        raise failed("markdownlint-cli2", "reports findings that could not be read")
    return rows


def markdownlint(staged: Staged) -> list[Finding]:
    """Args:
        staged: each path goes in as a pattern with `*` for the signs a
            pattern could read otherwise, because markdownlint-cli2 lints a
            literal `:path` even where the ignores of the repository name it.
    """
    paths = markdownlint_paths(staged)
    if not paths:
        return []
    tool, tree = "markdownlint-cli2", unfixed(staged)
    before = [staged.raw(path) for path in paths]
    _, err, has_findings = run(tool, [tool, "--no-globs", *(GLOB_SIGNS.sub("*", path) for path in paths)], tree, {0: False, 1: True})
    if before != [(tree / path).read_bytes() for path in paths]:
        raise failed(tool, "its settings make it rewrite the files it should judge")
    rows = markdownlint_errors(staged, err) if has_findings else []
    return [
        Finding(row["path"], int(row["line"]), "markdownlint", row["message"], f"markdownlint-cli2 --fix {shlex.quote(row['path'])}, or by hand")
        for row in rows if row["path"] in paths
    ]


def over_budget(output: str) -> list[tuple[str, str]]:
    """Returns:
        Per line of scripts/budget.py that names something over its limit the
        SKILL.md it is about, empty for the whole listing, and the line.
    """
    rows = []
    for row in output.splitlines():
        total = BUDGET_TOTAL.match(row)
        over = BUDGET_OVER.match(row)
        if over:
            rows.append((f"skills/{over['name']}/SKILL.md", row))
        elif total and int(total["words"]) > int(total["limit"]):
            rows.append(("", row))
    return rows


def budget_report(tree: Path) -> str:
    """Returns:
        What scripts/budget.py prints about the skills over their limits,
        empty when it ends with 0.
    """
    command = [sys.executable, BUDGET, "--repo", ".", "--top", "0"]
    result = subprocess.run(command, cwd=tree, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode == 0:
        return ""
    if result.returncode != 1 or not over_budget(result.stdout):
        raise NotChecked(BUDGET, f"exited {result.returncode}: {result.stderr.strip()[-REASON_CHARS:]}", f"run python3 {BUDGET} by hand")
    return result.stdout


def budget(staged: Staged) -> list[Finding]:
    """Returns:
        What scripts/budget.py of the repository says about the staged skills;
        skill_words() names a staged SKILL.md over its own limit, and one this
        change leaves alone is an old fault.
    """
    skills = [path for path in staged.files() if basename(path) == "SKILL.md"]
    if not skills or BUDGET not in staged.regular:
        return []
    return [
        Finding(path if path in staged.regular else skills[0], 1, "budget", row, f"shorten it until python3 {BUDGET} --repo . --top 5 ends with 0")
        for path, row in over_budget(budget_report(staged.tree))
        if path not in staged.regular or (path in staged.status and not row.startswith(f"SKILL.md over {SKILL_WORDS}:"))
    ]
