#!/usr/bin/env python3
"""Measure a staged bundle with every scoring script and print its commit table and message block.

Args:
    --repo: the worktree of the commit.
    --base: git ref the change starts from, HEAD for staged work.
    --fix: fix confidence in percent, from kvb-check-confidence.
    --break: break risk in percent, from kvb-check-break-risk.
    --transcripts: transcripts root for tokens.py of kvb-check-efficiency, given
        when skill text changed: it adds 💸 tokens and 💰 value.
    --saves: tokens per day the change saves, tokens.py's --value; needs
        --evidence and --transcripts.
    --evidence: the line that derives --saves.
    --queue: the script of the queue whose `hold` gives this call a place
        when it needs one. Without it, as where no queue runs, and outside a
        queue job, it runs at once and a finished block says so on stderr.
    --task: the register task it waits under there; both go together.
    --session: the caller's session for that wait, where the runtime sets no
        CLAUDE_CODE_SESSION_ID.
    -- <command...>: the targeted tests or a CLI call of the changed code for
        measure.py of kvb-check-efficiency, run from the current directory: it
        adds 💸 tokens and ⏱️ velocity. With --transcripts too, the higher
        tokens figure counts.

Place:
    security.py --kept is asked first. When it answers for every file and no
    command is measured, everything below runs at once and takes no place.
    Else the same call goes through the hold of --queue, kind KIND, unless it
    already runs inside a queue job (the JOB variable).

Runs:
    tokens.py and measure.py as given, security.py --repo --base of
    kvb-check-security and gate.py status --repo of kvb-check-gate, then
    the score with --commit-table and with --message-block: Quality's
    kvb-quality-score score.py through kvb-quality-python, with ⚖️ legal and
    🏛️ architecture from `quality check --json` over the same change, once
    all three are installed; else score.py of this skill, naming the gap on
    stderr. Without --transcripts and a command, tokens and velocity are `-`.

Output:
    score.py's commit table, the verdict line of gate.py status and score.py's
    message block, each after a blank line, then `after the commit:` with the
    score.py call that prints the table of the commit, `<hash>` to fill in.

Exit codes:
    score.py's: 0 pass, 1 below 90/5, 3 ask the operator again, 4 a critical
    finding. 2 usage error, or a script that failed or printed no figure,
    named on stderr with its exit code and last output line.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from score import DASH, NEW, UNKNOWN, percent

SKILLS = HERE.parents[1]
SCORE = HERE / "score.py"
TOKENS = SKILLS / "kvb-check-efficiency" / "scripts" / "tokens.py"
MEASURE = SKILLS / "kvb-check-efficiency" / "scripts" / "measure.py"
SECURITY = SKILLS / "kvb-check-security" / "scripts" / "security.py"
GATE = SKILLS / "kvb-check-gate" / "scripts" / "gate.py"
JOB = "KVB_QUEUE_JOB"
KIND = "test"
UNKEPT = 5
FIGURE = re.compile(r"\b(new)\b|~?(\d+(?:\.\d+)?) %")
PERCENT = re.compile(r"~?(\d+(?:\.\d+)?) %")
VALUE = re.compile(r"value (\d+(?:\.\d+)?:\d+(?:\.\d+)?|\?:\?)")
SAFETY = re.compile(r"(\d+(?:\.\d+)?) % critical (\d+)")
VERDICT = "gate: "
UNPRICED = "?:?"
QUALITY_PYTHON = "kvb-quality-python"
QUALITY_CLI = "quality"
UNSCORED = "legal and architecture unscored: install kvb-quality-score and the quality CLI (Quality repository)"
UNPLACED = "no --queue and --task, so this ran without a place in the queue"


def last_line(*texts: str) -> str:
    for text in texts:
        lines = text.strip().splitlines()
        if lines:
            return lines[-1]
    return "no output"


def ran(script: Path, args: list[str], accepted: set[int]) -> subprocess.CompletedProcess:
    """Args:
        script: the scoring script.
        args: its arguments.
        accepted: the exit codes that carry a result.

    Returns:
        The finished run; LookupError naming the script, its exit code and last
        output line on any other exit code.
    """
    done = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, check=False)
    if done.returncode not in accepted:
        raise LookupError(f"{script.name} exited {done.returncode}: {last_line(done.stderr, done.stdout)}")
    return done


def run(script: Path, args: list[str], accepted: set[int]) -> str:
    return ran(script, args, accepted).stdout


def match(pattern: re.Pattern, text: str, script: Path) -> re.Match:
    found = pattern.search(text)
    if not found:
        raise LookupError(f"{script.name} printed no figure: {last_line(text)}")
    return found


def tokens(args: argparse.Namespace) -> tuple[str, str]:
    command = ["--repo", args.repo, "--base", args.base, "--transcripts", args.transcripts]
    if args.saves:
        command += ["--value", args.saves, "--evidence", args.evidence]
    out = run(TOKENS, command, {0, 3})
    figure = match(FIGURE, out, TOKENS)
    quotient = match(VALUE, out, TOKENS).group(1)
    return figure.group(2) or NEW, UNKNOWN if quotient == UNPRICED else quotient


def measured(command: list[str], base: str) -> tuple[str, str]:
    out = run(MEASURE, ["--base", base, "--", *command], {0, 3})
    figures = PERCENT.findall(out)
    if len(figures) < 2:
        raise LookupError(f"{MEASURE.name} printed no figure: {last_line(out)}")
    return figures[0], figures[1]


def worse(first: str, second: str) -> str:
    if NEW in (first, second):
        return NEW
    if DASH in (first, second):
        return second if first == DASH else first
    return max(first, second, key=float)


def remembered(args: argparse.Namespace) -> str | None:
    """Returns:
        What security.py prints from kept findings alone; None when it would
        have to scan a file.
    """
    done = ran(SECURITY, ["--repo", args.repo, "--base", args.base, "--kept"], {0, 1, 3, UNKEPT})
    return None if done.returncode == UNKEPT else done.stdout


def placed(args: argparse.Namespace) -> str | None:
    """Returns:
        remembered() of a call without a command. A call that has to scan or
        to measure goes on inside the queue instead and never returns here;
        None once it runs there, or at once without --queue.
    """
    if os.environ.get(JOB):
        return None
    kept = None if args.command else remembered(args)
    if kept is None and args.task:
        call = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]]
        caller = ["--session", args.session] if args.session else []
        os.execv(sys.executable, [sys.executable, args.queue, "hold", "--kind", KIND, "--task", args.task, *caller, "--", *call])
    return kept


def figures(args: argparse.Namespace, kept: str | None) -> list[str]:
    """Args:
        args: the parsed arguments and the measure.py command.
        kept: what placed() returned, else security.py runs now.

    Returns:
        The score.py arguments from --fix through --critical, and --value
        when tokens.py ran.
    """
    efficiency, speed, value = DASH, DASH, None
    if args.transcripts:
        efficiency, value = tokens(args)
    if args.command:
        cost, speed = measured(args.command, args.base)
        efficiency = worse(efficiency, cost)
    safety = match(SAFETY, kept or run(SECURITY, ["--repo", args.repo, "--base", args.base], {0, 1, 3}), SECURITY)
    values = [
        "--fix", f"{args.fix:g}", "--break", f"{args.risk:g}", "--efficiency", efficiency, "--speed", speed,
        "--security", safety.group(1), "--critical", safety.group(2),
    ]
    return values + (["--value", value] if value else [])


def verdict(repo: str) -> str:
    lines = [line for line in run(GATE, ["status", "--repo", repo], {0, 1}).splitlines() if line.startswith(VERDICT)]
    if not lines:
        raise LookupError(f"{GATE.name} printed no verdict")
    return lines[-1]


def quality_score() -> Path:
    return Path.home() / ".claude" / "skills" / "kvb-quality-score" / "scripts" / "score.py"


def quality_values(repo: str, base: str) -> list[str]:
    """Returns:
        --legal, --legal-blockers and --architecture from `quality check
        --json` over the staged change (base HEAD) or the change since base,
        legal `~<n>` with unchecked dependencies; [] when Quality's score,
        its interpreter or its CLI is missing or the report lacks a value.
    """
    if not quality_score().is_file() or not shutil.which(QUALITY_PYTHON) or not shutil.which(QUALITY_CLI):
        return []
    scope = ["--staged"] if base == "HEAD" else ["--base", base]
    done = subprocess.run([QUALITY_CLI, "check", *scope, "--json"], cwd=repo, capture_output=True, text=True, check=False)
    try:
        report = json.loads(done.stdout)
    except ValueError:
        return []
    legal, blockers, architecture = (report.get(key) if isinstance(report, dict) else None for key in ("legal", "legal_blockers", "architecture"))
    if not all(isinstance(value, int | float) and not isinstance(value, bool) for value in (legal, blockers, architecture)):
        return []
    return ["--legal", f"{'~' if report.get('legal_unchecked') else ''}{legal:g}", "--legal-blockers", str(int(blockers)), "--architecture", f"{architecture:g}"]


def scorer(quality: list[str]) -> list[str]:
    return [QUALITY_PYTHON, str(quality_score())] if quality else [sys.executable, str(SCORE)]


def score(command: list[str], values: list[str], *layout: str) -> int:
    return subprocess.run([*command, *values, *layout], check=False).returncode


def parse(argv: list[str]) -> argparse.Namespace:
    split = argv.index("--") if "--" in argv else len(argv)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--fix", type=percent, required=True)
    parser.add_argument("--break", dest="risk", type=percent, required=True)
    parser.add_argument("--transcripts")
    parser.add_argument("--saves")
    parser.add_argument("--evidence")
    parser.add_argument("--queue")
    parser.add_argument("--task")
    parser.add_argument("--session")
    args = parser.parse_args(argv[:split])
    args.command = argv[split + 1:]
    if bool(args.saves) != bool(args.evidence) or (args.saves and not args.transcripts):
        parser.error("--saves needs --evidence and --transcripts")
    if bool(args.queue) != bool(args.task):
        parser.error("--queue and --task go together; pass both")
    return args


def main() -> int:
    args = parse(sys.argv[1:])
    try:
        kept = placed(args)
        values = figures(args, kept)
        gate = verdict(args.repo)
    except LookupError as error:
        print(f"block: {error}", file=sys.stderr)
        return 2
    if kept is None and not os.environ.get(JOB):
        print(f"block: {UNPLACED}; pass both", file=sys.stderr, flush=True)
    quality = quality_values(args.repo, args.base)
    if not quality:
        print(f"block: {UNSCORED}", file=sys.stderr, flush=True)
    values += quality
    command = scorer(quality)
    if score(command, values, "--commit-table", args.repo) == 2:
        return 2
    print(f"\n{gate}\n", flush=True)
    code = score(command, values, "--message-block")
    shown = ["python3", *command[1:]] if not quality else command
    print(f"\nafter the commit: {shlex.join([*shown, *values, '--commit-table', args.repo])} --commit <hash>")
    return code


if __name__ == "__main__":
    sys.exit(main())
