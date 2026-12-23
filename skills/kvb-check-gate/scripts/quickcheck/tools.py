from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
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
RUFF = PYTHON | {".ipynb"}
RUFF_FILES = frozenset({"ruff.toml", ".ruff.toml"})
MARKDOWN = frozenset({".md", ".markdown"})
MARKDOWNLINT_FILES = re.compile(r"\.markdownlint(?:-cli2)?\.(?:jsonc?|ya?ml|cjs|mjs)")
MARKDOWNLINT_ROW = re.compile(r"(?P<path>.+?):(?P<line>\d+)(?::\d+)? (?:(?P<severity>error|warning) )?(?P<message>\S+/\S+ .+)")
GLOB_SIGNS = re.compile(r"^-|[^\w./ -]+", re.ASCII)
SHELL = frozenset({".sh", ".bash", ".ksh", ".dash"})
SHELL_LINE = re.compile(rb"#!\s*(?:\S*/)?(?:env\s+(?:-\S+\s+)*)?(?:\S*/)?(?:ba|da|k)?sh\b")
CODE = PYTHON | SHELL | {
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".java", ".kt", ".scala", ".go", ".rs", ".swift",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".lua", ".pl", ".dart", ".sql", ".css", ".scss",
}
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


def unignored(staged: Staged) -> Path:
    """Returns:
        The staged files without any .ignore, which jscpd obeys whatever its
        flags: a hard-linked twin, since the other checks read the tree too.
    """
    if all(basename(path) != ".ignore" for path in staged.tracked):
        return staged.tree.resolve()
    twin = staged.tree.parent / "unignored"
    shutil.copytree(staged.tree, twin, symlinks=True, copy_function=os.link, ignore=shutil.ignore_patterns(".ignore"))
    return twin.resolve()


def clones(staged: Staged) -> list[Finding]:
    """Returns:
        One finding per pair of equal blocks of which a line this change adds
        is part. The limits are the .jscpd.json of the repository, else those
        kvb-code-clean gives principles.py.
    """
    paths = staged.added.keys() & set(staged.suffixed(CODE))
    if not paths:
        return []
    tree, output = unignored(staged), staged.tree.parent / "jscpd"
    limits = () if ".jscpd.json" in staged.tracked else CLONE_LIMITS
    run("jscpd", ["jscpd", *limits, "--reporters", "json", "--output", str(output), "--absolute", "--silent", str(tree)], tree, {0: False, 1: True})
    try:
        text = (output / "jscpd-report.json").read_text(encoding="utf-8")
    except OSError as error:
        raise failed("jscpd", f"wrote no report: {error.strerror}") from error
    found = []
    for clone in report("jscpd", text)["duplicates"]:
        sides = [(Path(side["name"]).resolve().relative_to(tree).as_posix(), side["start"], side["end"]) for side in (clone["firstFile"], clone["secondFile"])]
        for (path, start, end), (other, other_start, other_end) in (sides, sides[::-1]):
            if path in paths and not staged.added[path].isdisjoint(range(start, end + 1)):
                message = f"lines {start}-{end} also stand in {other}:{other_start}-{other_end} ({clone['tokens']} tokens)"
                found.append(Finding(path, start, "jscpd", message, "keep the block once and call it from both places"))
                break
    return found


def is_ruff_settings(staged: Staged, path: str) -> bool:
    if basename(path) == "pyproject.toml":
        return (staged.tree / path).is_file() and "[tool.ruff" in staged.text(path)
    return basename(path) in RUFF_FILES


def ruff_finding(path: str, row: dict) -> Finding:
    code = "syntax" if row["code"] is None else row["code"]
    repair = f"ruff check --fix {shlex.quote(path)}" if row["fix"] else f"ruff rule {code} explains it"
    return Finding(path, row["location"]["row"], "ruff", f"{code} {row['message']}", repair)


def ruff(staged: Staged) -> list[Finding]:
    settings = [path for path in staged.tracked if is_ruff_settings(staged, path)]
    paths = [path for path in staged.suffixed(RUFF) if staged.governed(path, settings)]
    if not paths:
        return []
    out, _, has_findings = run("ruff", ["ruff", "check", "--no-cache", "--force-exclude", "--output-format", "json", "--", *paths], staged.tree, {0: False, 1: True})
    tree = staged.tree.resolve()
    found = [ruff_finding(Path(row["filename"]).resolve().relative_to(tree).as_posix(), row) for row in report("ruff", out)]
    return answered("ruff", found, has_findings)


def shellcheck(staged: Staged) -> list[Finding]:
    paths = [
        path for path in staged.files()
        if PurePosixPath(path).suffix.lower() in SHELL or (not PurePosixPath(path).suffix and SHELL_LINE.match(staged.raw(path)))
    ]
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
    tool = "markdownlint-cli2"
    _, err, has_findings = run(tool, [tool, "--no-globs", *(GLOB_SIGNS.sub("*", path) for path in paths)], staged.tree, {0: False, 1: True})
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
        skill_words() names a staged SKILL.md over its own limit.
    """
    skills = [path for path in staged.files() if basename(path) == "SKILL.md"]
    if not skills or BUDGET not in staged.regular:
        return []
    return [
        Finding(path if path in staged.regular else skills[0], 1, "budget", row, f"shorten it until python3 {BUDGET} --repo . --top 5 ends with 0")
        for path, row in over_budget(budget_report(staged.tree)) if not (row.startswith(f"SKILL.md over {SKILL_WORDS}:") and path in staged.status)
    ]
