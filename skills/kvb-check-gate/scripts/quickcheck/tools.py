from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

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
MARKDOWNLINT_ROW = re.compile(r"(?P<path>.+?):(?P<line>\d+)(?::\d+)? (?:error |warning )?(?P<message>\S+/\S+ .+)")
GLOB_SIGNS = re.compile(r"^-|[^\w./ -]", re.ASCII)
SHELL = frozenset({".sh", ".bash", ".ksh", ".dash"})
SHELL_LINE = re.compile(rb"#!\s*\S*?/?(?:env\s+(?:-\S+\s+)*)?(?:\S*/)?(?:ba|da|k)?sh\b")
CODE = PYTHON | SHELL | {
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".java", ".kt", ".scala", ".go", ".rs", ".swift",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".lua", ".pl", ".dart", ".sql", ".css", ".scss",
}
CLONE_TOKENS = "50"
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
        *said, verdict = result.stderr.strip().splitlines() or [f"exited {result.returncode}"]
        raise failed("quality", "; ".join([verdict.removeprefix("quality_check: ").split("; ")[0], *said[-1:]]))
    data = report("quality", result.stdout)
    found = [
        Finding(
            str(entry["path"]), entry.get("line") or 1, "quality",
            f"{entry.get('rule')} [{entry.get('severity')}] {entry.get('message') or entry.get('summary')}",
            "repair it, or except it with its reason in .qualityignore.yml",
        )
        for entry in data["findings"]
    ]
    return answered("quality", found, True)


def clones(staged: Staged) -> list[Finding]:
    """Returns:
        One finding per pair of equal blocks of which a line this change adds
        is part. The limits are the .jscpd.json of the repository, else those
        kvb-code-clean gives principles.py.
    """
    paths = staged.added.keys() & set(staged.suffixed(CODE))
    if not paths:
        return []
    output = staged.tree.parent / "jscpd"
    own = [] if ".jscpd.json" in staged.regular else ["--min-tokens", CLONE_TOKENS, "--no-gitignore"]
    run("jscpd", ["jscpd", *own, "--reporters", "json", "--output", str(output), "--absolute", "--silent", str(staged.tree)], staged.tree, {0: False, 1: True})
    try:
        text = (output / "jscpd-report.json").read_text(encoding="utf-8")
    except OSError as error:
        raise failed("jscpd", f"wrote no report: {error.strerror}") from error
    tree = staged.tree.resolve()
    found = []
    for clone in report("jscpd", text)["duplicates"]:
        sides = [(Path(side["name"]).resolve().relative_to(tree).as_posix(), side["start"], side["end"]) for side in (clone["firstFile"], clone["secondFile"])]
        for (path, start, end), (other, other_start, other_end) in (sides, sides[::-1]):
            if path in paths and not staged.added[path].isdisjoint(range(start, end + 1)):
                message = f"lines {start}-{end} also stand in {other}:{other_start}-{other_end} ({clone['tokens']} tokens)"
                found.append(Finding(path, start, "jscpd", message, "keep the block once and call it from both places"))
                break
    return found


def ruff(staged: Staged) -> list[Finding]:
    paths = staged.suffixed(RUFF)
    settings = any(
        name in RUFF_FILES or (name == "pyproject.toml" and "[tool.ruff" in staged.text(path))
        for path in staged.regular if (name := PurePosixPath(path).name) in RUFF_FILES or name == "pyproject.toml"
    )
    if not paths or not settings:
        return []
    out, _, has_findings = run("ruff", ["ruff", "check", "--no-cache", "--force-exclude", "--output-format", "json", "--", *paths], staged.tree, {0: False, 1: True})
    tree = staged.tree.resolve()
    found = []
    for row in report("ruff", out):
        path = Path(row["filename"]).resolve().relative_to(tree).as_posix()
        code = row["code"] or "syntax"
        repair = f"ruff check --fix {path}" if row["fix"] else f"ruff rule {code} explains it"
        found.append(Finding(path, row["location"]["row"], "ruff", f"{code} {row['message']}", repair))
    return answered("ruff", found, has_findings)


def shellcheck(staged: Staged) -> list[Finding]:
    paths = [
        path for path in staged.files()
        if PurePosixPath(path).suffix.lower() in SHELL or (not PurePosixPath(path).suffix and SHELL_LINE.match(staged.raw(path)))
    ]
    if not paths:
        return []
    out, _, has_findings = run("shellcheck", ["shellcheck", "--format=json1", "--", *paths], staged.tree, {0: False, 1: True})
    found = [
        Finding(row["file"], row["line"], "shellcheck", f"SC{row['code']} {row['message']}", f"https://www.shellcheck.net/wiki/SC{row['code']}")
        for row in report("shellcheck", out)["comments"]
    ]
    return answered("shellcheck", found, has_findings)


def markdownlint(staged: Staged) -> list[Finding]:
    """Args:
        staged: each path goes in as a pattern with `?` for every sign a
            pattern could read otherwise, because markdownlint-cli2 lints a
            literal `:path` even where the ignores of the repository name it.
    """
    paths = staged.suffixed(MARKDOWN)
    if not paths or not any(MARKDOWNLINT_FILES.fullmatch(PurePosixPath(path).name) for path in staged.regular):
        return []
    tool = "markdownlint-cli2"
    _, err, has_findings = run(tool, [tool, "--no-globs", *(GLOB_SIGNS.sub("?", path) for path in paths)], staged.tree, {0: False, 1: True})
    rows = [row for line in err.splitlines() if (row := MARKDOWNLINT_ROW.fullmatch(line.strip()))]
    if rows and not any(row["path"] in paths for row in rows):
        return []
    found = [Finding(row["path"], int(row["line"]), "markdownlint", row["message"], f"markdownlint-cli2 --fix {row['path']}, or by hand") for row in rows if row["path"] in paths]
    return answered(tool, found, has_findings)


def budget(staged: Staged) -> list[Finding]:
    """Returns:
        What scripts/budget.py of the repository says about the staged skills;
        skill_words() names a staged SKILL.md over its own limit.
    """
    skills = [path for path in staged.files() if path.rsplit("/", 1)[-1] == "SKILL.md"]
    if not skills or BUDGET not in staged.regular:
        return []
    command = [sys.executable, BUDGET, "--repo", ".", "--top", "0"]
    result = subprocess.run(command, cwd=staged.tree, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode == 0:
        return []
    if result.returncode != 1:
        raise NotChecked(BUDGET, f"exited {result.returncode}: {result.stderr.strip()[-REASON_CHARS:]}", f"run python3 {BUDGET} by hand")
    found, known = [], False
    for row in result.stdout.splitlines():
        total = BUDGET_TOTAL.match(row)
        over = BUDGET_OVER.match(row)
        if not over and not (total and int(total["words"]) > int(total["limit"])):
            continue
        known = True
        named = f"skills/{over['name']}/SKILL.md" if over else ""
        path = named if named in staged.regular else skills[0]
        if not (over and over["what"].startswith("SKILL.md") and path in staged.status):
            found.append(Finding(path, 1, "budget", row, f"shorten it until python3 {BUDGET} --repo . --top 5 ends with 0"))
    if not known:
        raise NotChecked(BUDGET, f"exited 1: {result.stderr.strip()[-REASON_CHARS:]}", f"run python3 {BUDGET} by hand")
    return found
