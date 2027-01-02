from __future__ import annotations

import argparse
import importlib.util
import os
import shlex
from collections import Counter
from pathlib import Path

import parsers
import review_accepted
import review_lenses
import review_own
import review_progress
import review_scope
import review_store

SHELF = importlib.util.spec_from_file_location("kvb_review_shelf", review_lenses.SECURITY.with_name("shelf.py"))
shelf = importlib.util.module_from_spec(SHELF)
SHELF.loader.exec_module(shelf)
FAILED = "failed: "
BROKEN = ("failed", "capped")
REVIEW = "review.py"


def started_with(pid: int, name: str) -> bool:
    """Returns:
        Whether a word of the command line of the running process pid names a
        file called name.
    """
    try:
        words = (review_lenses.PROC / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return any(Path(os.fsdecode(word)).name == name for word in words)


def own_hold() -> bool:
    """Returns:
        Whether review.py took this hold itself (review_lenses.taken()), never
        a caller whose lenses would nest holds; that review.py may have ended
        with its session (requirement 475), while its hold still stands above
        this process.
    """
    marker, table = os.environ.get(review_lenses.REVIEW_HOLD, ""), review_lenses.processes()
    if not marker.isdigit():
        return False

    def below(pid: int) -> bool:
        return os.getpid() in review_lenses.tree(table, pid)

    asked = (review_lenses.held_value(lambda cores: cores.ABOVE) or "").split(",")
    held = marker in asked and any(started_with(pid, review_lenses.QUEUE.name) and below(pid) for pid in table)
    if int(marker) not in table:
        return held
    return (held or below(int(marker))) and started_with(int(marker), REVIEW)


def unanswered(lens: review_lenses.Lens, held: dict) -> bool:
    """Args:
        held: what the memory holds of the lens.

    Returns:
        Whether it leaves the lens unreviewed: it broke off, or it is strict
        and did not run.
    """
    reason = held.get("skipped")
    return bool(reason) and (lens.strict or reason.startswith(FAILED))


def due(item: dict, files: dict[str, str]) -> bool:
    """Returns:
        Whether the lens still has to run; SECRETS and DESIGN also for a
        change that leaves no file: its commits may have held one, and a page
        may miss it.
    """
    wanted = files or item["lens"] in (review_lenses.SECRETS, review_lenses.DESIGN)
    return bool(item["lens"].script and wanted and (item["missing"] or item["skipped"] is not None))


def given_to(lens: review_lenses.Lens, files: tuple[dict[str, str], dict[str, str], dict[str, str], list[str]]) -> dict[str, str]:
    """Args:
        files: what a lens with a file list reads, the code, the catalogs and
            the paths the change deletes, which DESIGN counts as well.
    """
    listed, code, catalogs, gone = files
    if lens == review_lenses.DESIGN:
        return {**code, **dict.fromkeys(gone, "")}
    if lens.scope == "file":
        return listed
    return catalogs if lens == review_lenses.CATALOGS else code


def inputs(found: dict, lens: review_lenses.Lens) -> list[list[str]]:
    """Returns:
        Per process of the lens the paths review_lenses.command() takes: for
        security one process per part of the change, each excluding every
        other path; the catalogs for CATALOGS and for waivers, which
        excludes them; else once every file but the catalogs and the ones
        left out.
    """
    catalogs = set(review_scope.catalogs(list(found["files"])))
    code = sorted(found["files"].keys() - catalogs)
    if lens.name == "security":
        return [sorted(found["files"].keys() - set(part)) for part in shelf.parts(code)]
    if lens == review_lenses.CATALOGS or lens.name in review_lenses.RANGED:
        return [sorted(catalogs)]
    return [[path for path in code if path not in found["left_out"]]]


def lens_jobs(found: dict, args: argparse.Namespace) -> tuple[list[review_lenses.Job], dict[str, str]]:
    """Returns:
        The argv of every script lens the memory lacks or skipped before, one
        per inputs() entry, each run inline inside the run's one hold, and
        per lens that cannot run the reason it is skipped.

    Raises:
        ValueError: a lens is due and --task is empty, before any lens
            starts.
    """
    measure = shlex.split(args.measure) if args.measure else []
    jobs, skipped = [], {}
    for lens in (item["lens"] for item in found["lenses"] if due(item, found["files"])):
        for files in inputs(found, lens):
            argv = review_lenses.command(lens, args.repo, found["scope"], files, measure)
            if isinstance(argv, str):
                skipped[lens.name] = argv
            else:
                jobs.append((lens, argv))
    if jobs and not args.task:
        raise ValueError(f"{', '.join(dict.fromkeys(lens.name for lens, _ in jobs))} only run through queue.py hold: pass --task <register task>")
    return jobs, skipped


def shown(jobs: list[review_lenses.Job]) -> dict[str, list]:
    """Returns:
        Per lens its argv for --dry-run, the list of them for a lens in
        parts.
    """
    named = {}
    for lens, argv in jobs:
        named.setdefault(lens.name, []).append(argv)
    return {name: argvs[0] if len(argvs) == 1 else argvs for name, argvs in named.items()}


def problems_of(answers: list[tuple[list[dict], str | None]]) -> list[str]:
    """Returns:
        The problem of every part without an answer, by its number when there
        are several.
    """
    return [f"part {number} of {len(answers)}: {problem}" if len(answers) > 1 else problem for number, (_, problem) in enumerate(answers, 1) if problem]


def ran(name: str, results: list[dict]) -> tuple[dict, dict]:
    """Args:
        results: what each part of the lens ended with, one for a lens
            without parts.

    Returns:
        The record and the report of the lens: every finding of the parts
        that answered, once each, and as its skip reason the problem of
        every part that did not, behind FAILED unless none broke off or the
        lens says why nobody had to look.
    """
    answers = [parsers.parsed(name, result) for result in results]
    findings = [dict(entry) for entry in dict.fromkeys(tuple(entry.items()) for entries, _ in answers for entry in entries)]
    problems = problems_of(answers)
    report = {"status": "ran", "started": results[0]["started"], "findings": len(findings)}
    if not problems:
        return {"findings": findings}, report
    reason = "; ".join(problems)
    if reason.startswith(parsers.NOT_LOOKED):
        return {"findings": findings, "skipped": reason}, {**report, "status": "skipped", "reason": reason}
    if all(problem is None or problem.startswith(parsers.NOTHING) for _, problem in answers):
        reason = f"{parsers.NOTHING}{reason.replace(parsers.NOTHING, '')}"
        return {"findings": findings, "skipped": reason}, {**report, "status": "skipped", "reason": reason}
    return {"findings": findings, "skipped": f"{FAILED}{reason}"}, {**report, "status": "failed", "reason": reason}


def version_of(item: dict) -> str | None:
    """Returns:
        The version of the lens that answered, also when it found nothing to
        read in the change; None for one that did not run.
    """
    ran = not item["skipped"] or item["skipped"].startswith(parsers.NOTHING)
    return item["version"] if ran and not item["missing"] else None


def recorded(found: dict, skipped: dict[str, str], results: dict[str, list[dict]]) -> tuple[list[tuple[str, dict, None]], dict]:
    """Returns:
        The diffs records of the script lenses that ran or were skipped, and
        per lens its outcome for the report; a lens with a part stopped at
        its memory cap gets no record, so it stays unreviewed and the verdict
        pending.
    """
    rows, report = [], {}
    for item in found["lenses"]:
        name = item["lens"].name
        capped = next((result for result in results.get(name, []) if "capped" in result), None)
        if name in skipped:
            rows.append((item["key"], {"skipped": skipped[name]}, None))
            report[name] = {"status": "skipped", "reason": skipped[name]}
        elif capped is not None:
            report[name] = {"status": "capped", "started": capped["started"], "reason": f"{capped['capped']}; unreviewed, the verdict stays pending"}
        elif name in results:
            value, report[name] = ran(name, results[name])
            rows.append((item["key"], value, None))
        elif item["lens"].script:
            report[name] = {"status": "cached"}
    return rows, report


def counting(found: dict, rows: list[tuple[str, dict, None]]) -> list[dict]:
    """Args:
        rows: recorded() rows of one lens.

    Returns:
        Its findings that count: on what the change itself brings, and not
        accepted unless the list of the accepted ones cannot be read.
    """
    findings = review_own.own(found["repo"], found["scope"], [entry for _, value, _ in rows if "findings" in value for entry in value["findings"]])
    try:
        return review_accepted.parted(found["repo"], findings)[0]
    except ValueError:
        return findings


def executed(found: dict, jobs: list[review_lenses.Job], skipped: dict[str, str]) -> dict:
    """Returns:
        Per script lens its outcome once every job ran inline, one at a time,
        each lens's record written as soon as its last part ended; a found
        with "run" says so in that run's record too (review_progress.py).
    """
    with review_store.opened() as connection:
        review_store.written(connection, "diffs", recorded(found, skipped, {})[0])
    expected, results, run = Counter(lens.name for lens, _ in jobs), {}, found.get("run", "")
    for name, result in review_lenses.run_all(found["repo"], review_progress.running(run, jobs)):
        results.setdefault(name, []).append(result)
        if len(results[name]) == expected[name]:
            rows, report = recorded(found, {}, {name: results[name]})
            with review_store.opened() as connection:
                review_store.written(connection, "diffs", rows)
            review_progress.ended(run, name, report[name], counting(found, rows))
    return recorded(found, skipped, results)[1]
