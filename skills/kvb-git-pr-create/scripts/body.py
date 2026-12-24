#!/usr/bin/env python3
"""
Args:
    render: write templates/pr-body.md.j2 into --out.
        --repo: the worktree, whose .github pull request template sections
            are kept below the own ones, and where score.py reads --commits.
        --what, --why: one paragraph each.
        --score: the value flags of Quality's score.py (--fix ... --architecture),
            one shell-quoted string; rendered with --pr-table, and --commits
            when given.
        --commits: BASE..HEAD for the per-commit table.
        --proven, --derived, --open, --closes, --footer: repeatable lines;
            --closes takes an issue number.
        --out: the body file for `gh pr create --body-file`.
        In a cloud session (CLAUDE_CODE_REMOTE=true) without Quality the
        table holds the --score values as given and says so; --commits is
        not read then. A text that would close an issue --closes does not
        name is refused there.
    hook: the pre-bash handler of kvb-org-organize hooks.py; the hook event
        arrives on stdin.

Returns:
    render: 0 with the file written; 2 when Quality's score.py or its
        interpreter is missing on the laptop or prints no table, for a
        refused text, and without jinja2, naming its install command.
    hook: 2 with the reason on stderr for `gh pr create` without
        --body-file, any inline --body, or `gh pr edit` with a body flag,
        whose body file does not end in the marker of an unchanged render;
        0 otherwise. Only agents run the hook, so the operator's own PRs
        stay untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "templates" / "pr-body.md.j2"
QUALITY_PYTHON = "kvb-quality-python"
REPO_TEMPLATES = (".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md", "pull_request_template.md", "docs/pull_request_template.md")
OWN = {"what", "why", "confidence", "evidence", "open points"}
MARKER = "<!-- kvb-git-pr-create sha256:{digest} -->"
SEALED = re.compile(r"\n<!-- kvb-git-pr-create sha256:([0-9a-f]{64}) -->\n?\Z")
SEPARATORS = {"&&", "||", ";", "|", "&"}
BODY_FILE = ("--body-file", "-F")
INLINE = ("--body", "-b")
REFUSED = 2
SURE = r"\n|[-*+][ \t]|#{1,6}[ \t]|`{3}|~{3}|(?:-+|=+|[*_]{3,})[ \t]*(?:\n|$)"
UNSURE = r"\d+[.)][ \t]|[|<>]"
BLOCKS = tuple(re.compile(rf"\n(?=[ \t]*(?:{starts}))") for starts in (SURE, f"{SURE}|{UNSURE}"))
HEADING = re.compile(r"^([ \t]*#{1,6}[ \t].*)$", re.MULTILINE)
CODE = re.compile(r"(?<![\\`])(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)
MARKS = str.maketrans("", "", "*_~[<\\")
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+((?:https://github\.com/)?[\w./-]{0,200}?(?:#|/issues/|\bGH-)(\d+))", re.IGNORECASE)
PR_CALL = re.compile(r"\bgh\s+pr\s+(create|edit)\b")


def quality_score() -> Path:
    return Path.home() / ".claude" / "skills" / "kvb-quality-score" / "scripts" / "score.py"


def kept_sections(repo: Path) -> list[str]:
    """Returns:
        Each `## ` section of the repository's own pull request template
        whose title is not one of OWN, with its checkboxes, trailing `---`
        rules dropped; [] without a template.
    """
    found = next((repo / name for name in REPO_TEMPLATES if (repo / name).is_file()), None)
    if found is None:
        return []
    sections: list[list[str]] = []
    for line in found.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sections.append([line])
        elif sections:
            sections[-1].append(line)
    kept = []
    for lines in sections:
        while lines and lines[-1].strip() in ("", "---"):
            lines.pop()
        if lines[0][3:].strip().lower() not in OWN:
            kept.append("\n".join(lines))
    return kept


def confidence(repo: Path, score: str, commits: str | None) -> str:
    script = quality_score()
    if not script.is_file() or not shutil.which(QUALITY_PYTHON):
        raise LookupError(f"install kvb-quality-score (Quality repository): {script} or {QUALITY_PYTHON} is missing")
    done = subprocess.run([QUALITY_PYTHON, str(script), *shlex.split(score), "--pr-table", *(["--commits", commits] if commits else [])], cwd=repo, capture_output=True, text=True, check=False)
    if done.returncode == 2 or not done.stdout.strip():
        raise LookupError(f"score.py exited {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout.strip()


def as_given(score: str) -> str:
    """Returns:
        The --score values as a table, for a cloud session without Quality.
    """
    try:
        words = shlex.split(score)
        pairs = list(zip(words[::2], words[1::2], strict=True))
    except ValueError as error:
        raise LookupError(f"--score takes `--name value` pairs: {error}") from error
    if not pairs or not all(re.fullmatch(r"--\w[\w-]*", name) and not value.startswith("--") for name, value in pairs):
        raise LookupError("--score takes `--name value` pairs")
    rows = "\n".join(f"| {name[2:]} | {value} |" for name, value in pairs)
    return f"As the agent gave them; Quality, which computes score and gate, is not in this cloud session.\n\n| Value | Given |\n| --- | --- |\n{rows}"


def cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def blocks(text: str) -> list[str]:
    """Returns:
        The blocks of the markdown, in which code marks pair, read twice: a
        line that starts like a quote, a table, a tag or a numbered item
        begins a block or goes on with one, as the lines before it decide.
    """
    whole = HEADING.sub(r"\1\n", text.replace("\r\n", "\n"))
    return [block for split in BLOCKS for block in split.split(whole)]


def strays(texts: list[str], closes: list[int]) -> list[str]:
    """Args:
        texts: each stands in the body as a block of its own.

    Returns:
        What GitHub would close on the merge beyond closes. Code marks keep a
        number from closing, other markdown does not; in doubt it closes.
    """
    read = (CODE.sub("\0", block).translate(MARKS) for text in texts for block in blocks(text))
    found = (match.groups() for block in read for match in CLOSING.finditer(block))
    return sorted({whole for whole, number in found if whole != f"#{number}" or int(number) not in closes})


def table_of(args: argparse.Namespace) -> str:
    if cloud() and not (quality_score().is_file() and shutil.which(QUALITY_PYTHON)):
        print("body: Quality is not in this cloud session; the table holds the values as given", file=sys.stderr)
        return as_given(args.score)
    return confidence(args.repo, args.score, args.commits)


def seal(text: str) -> str:
    return f"{text}{MARKER.format(digest=hashlib.sha256(text.encode()).hexdigest())}\n"


def sealed(text: str) -> bool:
    found = SEALED.search(text)
    return bool(found) and hashlib.sha256(text[: found.start() + 1].encode()).hexdigest() == found.group(1)


def render(args: argparse.Namespace) -> int:
    try:
        table = table_of(args)
    except LookupError as error:
        print(f"body: {error}", file=sys.stderr)
        return REFUSED
    try:
        import jinja2
    except ImportError:
        print(f"body: jinja2 is missing: {sys.executable} -m pip install jinja2", file=sys.stderr)
        return REFUSED

    environment = jinja2.Environment(autoescape=jinja2.select_autoescape(default_for_string=False), keep_trailing_newline=True, undefined=jinja2.StrictUndefined)
    text = environment.from_string(TEMPLATE.read_text(encoding="utf-8")).render(
        what=args.what, why=args.why, confidence=table, proven=args.proven, derived=args.derived, open_points=args.open,
        kept=kept_sections(args.repo), closes=args.closes, footer=args.footer,
    )
    own = [args.what, args.why, table, *args.proven, *args.derived, *args.open, *args.footer]
    beyond = strays(own, args.closes) if cloud() else []
    if beyond:
        print(f"body: the merge would also close {', '.join(beyond)}; put the number in code marks, write it without that word before it, or name it with --closes when this change solves it", file=sys.stderr)
        return REFUSED
    args.out.write_text(seal(text.rstrip("\n") + "\n"), encoding="utf-8")
    print(f"body: wrote {args.out}")
    return 0


def pr_calls(command: str) -> list[tuple[str, list[str]]]:
    """Returns:
        Each `gh pr create` or `gh pr edit` in command with its arguments up
        to the next separator; ValueError for a command shlex cannot split.
    """
    tokens = shlex.split(command)
    calls = []
    for index in range(len(tokens) - 2):
        if tokens[index] == "gh" and tokens[index + 1] == "pr" and tokens[index + 2] in ("create", "edit"):
            rest = tokens[index + 3:]
            end = next((position for position, token in enumerate(rest) if token in SEPARATORS), len(rest))
            calls.append((tokens[index + 2], rest[:end]))
    return calls


def option(arguments: list[str], names: tuple[str, ...]) -> list[str | None]:
    values = []
    for index, token in enumerate(arguments):
        for name in names:
            if token == name:
                values.append(arguments[index + 1] if index + 1 < len(arguments) else None)
            elif token.startswith(f"{name}="):
                values.append(token.split("=", 1)[1])
    return values


def refusal(verb: str, arguments: list[str], cwd: Path) -> str:
    files = option(arguments, BODY_FILE)
    if option(arguments, INLINE):
        return "an inline --body"
    if verb == "edit" and not files:
        return ""
    if not files:
        return "no --body-file"
    for name in files:
        path = cwd / os.path.expanduser(name) if name not in (None, "-") else None
        try:
            ok = path is not None and sealed(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            ok = False
        if not ok:
            return f"--body-file {name} is no unchanged body.py render"
    return ""


def hook(_args: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    if not PR_CALL.search(raw):
        return 0
    try:
        event = json.loads(raw)
    except ValueError:
        return 0
    tool_input = event.get("tool_input") if isinstance(event, dict) else None
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return 0
    cwd = Path(event.get("cwd") or os.getcwd())
    try:
        calls = pr_calls(command)
    except ValueError:
        calls = [("create", [])] if PR_CALL.search(command) else []
    for verb, arguments in calls:
        reason = refusal(verb, arguments, cwd)
        if reason:
            print(f"kvb-git-pr-create: gh pr {verb} refused, {reason}; render the body with {Path(__file__).resolve()} render and pass it with --body-file", file=sys.stderr)
            return REFUSED
    return 0


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description="Render the pull request body of kvb-git-pr-create and guard agent PR calls.")
    sub = top.add_subparsers(dest="cmd", required=True)
    made = sub.add_parser("render")
    made.add_argument("--repo", type=Path, default=Path.cwd())
    made.add_argument("--what", required=True)
    made.add_argument("--why", required=True)
    made.add_argument("--score", required=True)
    made.add_argument("--commits")
    for name in ("--proven", "--derived", "--open", "--footer"):
        made.add_argument(name, action="append", default=[])
    made.add_argument("--closes", type=int, action="append", default=[])
    made.add_argument("--out", type=Path, required=True)
    made.set_defaults(func=render)
    sub.add_parser("hook").set_defaults(func=hook)
    return top


def main() -> int:
    args = parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
