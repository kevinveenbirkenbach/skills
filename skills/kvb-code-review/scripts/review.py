#!/usr/bin/env python3
"""Review a change against every standard and lens, remember what was reviewed, and gate its push.

Args:
    target --repo <root>: prints the recommended target: staged, pr <n>,
        branch <default>, range <a>..<b>, range root..HEAD before a first
        push, range for the operator to name, or merge <sha> (remerge.py).
    plan --repo <root> --target <spec> [--harness <name>]... [--names]:
        prints as JSON what the memory holds and what still has to run: per
        lens its status, of how many files it lacks a part and its model or,
        where the routing matrix names none, the sentence that says so, and
        every finding with the skeptic roles it still needs; --names lists
        those files and the ones left out instead of counting them.
    run --repo <root> --target <spec> [--task <register task>]
        [--measure <command>] [--dry-run]: takes one queue.py hold
        (review_lenses.hold()) under the register task --task names (refused
        without it while a lens is due) and inside it runs every script lens
        the memory lacks inline, one at a time, the quality lens included,
        through `held-<mode>` (review_lenses.held_mode()), records their
        findings and prints per lens its start time and outcome as JSON;
        exits with the hold's exit code; on the occasion push the quality
        lens is left to GitHub where a workflow runs it on every pull
        request (review_github.quality_left()); the secrets lens always runs
        here, over every commit the change sends, and without an answer of it
        the verdict stays pending; the security lens is left to GitHub too
        where review_answer.left() says so and its findings are not in the
        memory yet, --here runs it nevertheless; without an installed queue, which
        holds nothing, the lenses run inline without a hold; --dry-run
        prints the hold and each lens's command and runs none. The security
        lens scans a change of more than PART_FILES of shelf.py files in parts
        and answers for the whole change. A lens whose process tree holds
        more than review_lenses.LENS_MEMORY_GB resident is killed and
        reported `capped`, unrecorded, so the verdict stays pending; binary
        files and files over review_scope.MAX_BYTES are left out of the file
        lists the lenses get and listed. Refused with exit 2 inside a
        queue.py hold (review_lenses.held_job()), whose slot would wrap the
        run's own hold. Generated gettext catalogs (review_scope.domain())
        go to the catalogs lens alone (catalogs.py): no other lens gets them
        in its file list or its plan's missing list, and the
        review_lenses.RANGED lenses, which scan the whole range, take them
        as --exclude.
    held-staged|held-all|held-base: run's lenses inside the hold run took;
        refused with exit 2 anywhere else (review_run.own_hold()).
    brief --repo <root> --target <spec> --lens <name>: prints the brief of
        a judging lens's subagent for the parts the memory lacks.
    record --repo <root> --target <spec> --lens <name> --findings <file>
        [--harness <name>]...: records a judging or harness lens's JSON
        array of findings, for the parts the memory lacks.
    judge --repo <root> --target <spec> --verdicts <file>: records skeptic
        verdicts, a JSON array of {key, role: lens|blocker, verdict:
        confirmed|refuted, evidence}.
    verdict --repo <root> --target <spec> [--harness <name>]...: prints the
        ranked table, the standards read, every skipped or unreviewed lens,
        every left-out file, the harness lenses and
        `verdict: clean|blocked|pending`.
    findings --repo <root> --target <spec> [--harness <name>]...: prints as
        JSON every raw finding of the memory, `accepted` true for one the
        list of accepted findings takes out of the verdict.
    stamp --repo <root> --target <spec> [--harness <name>]...: records that
        verdict for HEAD^{tree} in the review store (review_store.py).
    status --repo <root>: prints `review: clean|blocked|waived|missing` for
        HEAD^{tree}.
    question --repo <root>: prints the waiver card's question, options and
        recommended option as JSON for the hub's decision_request.
    waive --repo <root> --message <id> --answer <text> --agent <name>
        --hub <file>: records the operator's signed waiver; <file> holds the
        structuredContent the agent's own MCP call operator_message (id,
        text, purpose waive) answered, which must match it. The hook re-reads
        it through the session's MCP proxy (review_stamp.reread()).
    hook: the pre-bash handler of kvb-org-organize/scripts/hooks.py: refuses
        every push row, `operator.py add ... --check pushed:<dir>` or one
        whose --command runs git push, gipsn or git-sign-push in --dir,
        while that directory's HEAD^{tree} has neither a clean stamp nor a
        waiver the hub verifies again, or whose stamp's tier and occasion
        do not cover the push's destination.
    A judging lens keeps its result per changed part of a file
        (review_parts.split()) and the rules that apply to that file
        (review_rules.py), so a change elsewhere in the file asks nothing
        again.
    Every result lives once per content in the review store, shared by all
        clones, with the model, effort and tier it was made at; a review
        reuses it only at or above the level it needs
        (review_tiers.reaches()) and redoes the rest.
    plan, run, brief, record, judge, verdict, findings and stamp also take --occasion
        push|merge|release (default push), --tier small|medium|full to set
        this review's tier instead of the automatic one, --here to leave
        no scan to GitHub, and --runtime
        <harness> (default claude-code), whose models the review section
        of ~/.local/state/kvb-orchestrator/settings.json names per tier and
        lens.

Returns:
    Exit 0 on success, a clean verdict, or a clean or waived status; 1 for a
    blocked or pending verdict, a blocked or missing status, or a run in
    which a lens failed or was capped and so stays unreviewed; 2 for a
    usage error, a run inside a queue hold or a refused stamp, waiver or
    push row.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import parsers
import review_accepted
import review_answer
import review_brief
import review_files
import review_github
import review_judged
import review_lenses
import review_memory
import review_origin
import review_own
import review_parts
import review_plan
import review_progress
import review_rules
import review_run
import review_scope
import review_stamp
import review_store
import review_tiers
import review_words

ROLES = ("lens", "blocker")
OK = 0
NOT_CLEAN = 1
REFUSED = 2


def diff_state(connection: sqlite3.Connection, lens: review_lenses.Lens, files: dict[str, str], patch: str, context: str, need: tuple[dict | None, list[str]]) -> dict:
    versions = review_lenses.versions(lens, files)
    keys = [review_memory.diff_key(lens.name, version, patch, context if lens.standards else "") for version in versions]
    record = review_words.first(review_store.fetched(connection, "diffs", keys), keys)
    held = record["value"] if review_tiers.kept(record, *need) else None
    whole = sorted(files) if lens != review_lenses.SECRETS else [review_lenses.EVERY_COMMIT] if patch else []
    missing = whole if held is None or review_run.unanswered(lens, held) else []
    held = held or {}
    return {"lens": lens, "version": versions[0], "key": keys[0], "required": need[0], "missing": missing, "findings": held.get("findings", []), "skipped": held.get("skipped")}


def read_of(lens: review_lenses.Lens, given: tuple[str, str, str]) -> str:
    """Args:
        given: the change, what it makes public, and its review_scope.ends().

    Returns:
        What the answer of the lens holds for: the ends for DESIGN, as a page
        changes with every file it shows.
    """
    patch, sent, ends = given
    if lens == review_lenses.SECRETS:
        return sent
    return ends if lens == review_lenses.DESIGN else patch


def required(found: dict, lens: review_lenses.Lens) -> dict | None:
    """Returns:
        The level a remembered result of the lens needs in this review: the
        model the table names for it and the occasion's effort; None for a
        script lens, which no model or effort changes.
    """
    return None if lens.script else review_tiers.level(review_plan.model_of(found, lens.name), found["effort"], found["tier"])


def role_level(found: dict, role: str) -> dict:
    return review_tiers.level(review_plan.model_of(found, review_plan.part_of(role)), found["effort"], found["tier"])


def lens_state(connection: sqlite3.Connection, found: dict, lens: review_lenses.Lens, files: dict[str, str], patch: str) -> dict:
    need = (required(found, lens), found["order"])
    if lens.scope == "file":
        contexts = {path: review_rules.digest(review_rules.applying(found["rules"], [path])) for path in files}
        return review_files.file_state(connection, lens, {path: found["parts"][path] for path in files}, contexts, need)
    return diff_state(connection, lens, files, patch, review_rules.digest(found["rules"]), need)


def remembered_verdicts(connection: sqlite3.Connection, found: dict, findings: list[dict]) -> dict[str, dict]:
    roles = {f"{entry['key']}:{role}": role for entry in findings for role in ROLES}
    records = review_store.fetched(connection, "verdicts", roles)
    return {key: record["value"] for key, record in records.items() if review_tiers.kept(record, role_level(found, roles[key]), found["order"])}


def state(repo: Path, spec: str, harness: list[str], tiering: argparse.Namespace | None = None) -> dict:
    """Args:
        tiering: --occasion, --tier and --runtime of the call; None reviews
            a push at the automatic tier for the default runtime.

    Returns:
        The change's scope, files, the ones file-list lenses leave out
        (review_scope.left_out()), the workflow the quality lens is left to
        (review_github.quality_left()), the changed parts of each file it
        reads, the rules that apply to one of them, its tier, occasion,
        effort, runtime and model table, per lens what the memory holds,
        every remembered finding with its key, apart from them the ones the
        operator accepted, and the remembered skeptic verdicts; the security
        lens is not among them while it is left to the workflow "scan" names.
    """
    scope = review_scope.resolve(repo, spec)
    files = review_scope.changed(repo, scope)
    left_out = review_scope.left_out(repo, scope, files)
    catalogs = {path: files[path] for path in review_scope.catalogs(list(files))}
    code = {path: blob for path, blob in files.items() if path not in catalogs}
    inputs = {path: blob for path, blob in code.items() if path not in left_out}
    patch = review_scope.patch_id(repo, scope)
    sent = review_scope.sent(repo, scope)
    rules = review_rules.standards(repo, list(files))
    changes = review_parts.changes(repo, scope, sorted(inputs))
    occasion, runtime = review_tiers.asked(tiering, "occasion", review_tiers.PUSH), review_tiers.asked(tiering, "runtime", review_tiers.RUNTIME)
    tier = review_tiers.tier_of(review_scope.changed_lines(repo, scope), list(files), occasion, review_tiers.limit_of(review_tiers.TABLE), review_tiers.asked(tiering, "tier", None))
    github, models = review_github.quality_left(repo, scope, occasion), review_tiers.models(runtime)
    scan = review_answer.left(repo, scope, tiering)
    found = {"repo": repo, "scope": scope, "files": files, "left_out": left_out, "github": github, "scan": scan, "standards": review_rules.names(rules), "rules": rules, "changes": changes,
             "parts": review_parts.split_all(changes), "tier": tier, "occasion": occasion, "effort": review_tiers.EFFORT[occasion],
             "runtime": runtime, "models": models, "order": models["order"]}
    gone = review_scope.gone(repo, scope)
    given = (patch, sent, review_scope.ends(repo, scope))
    with review_store.opened() as connection:
        review_store.adopt(connection, review_scope.common_dir(repo))
        lenses = [lens_state(connection, found, lens, review_run.given_to(lens, (inputs, code, catalogs, gone)), read_of(lens, given))
                  for lens in review_lenses.every(harness, tier, list(files), github is not None, gone)]
        lenses = review_answer.without(lenses, scan)
        raw = review_files.settled(repo, files, [entry for item in lenses for entry in item["findings"]])
        findings, accepted = review_accepted.parted(repo, review_files.keyed(found, review_own.own(repo, scope, raw), sent))
        verdicts = remembered_verdicts(connection, found, findings)
    return {**found, "lenses": lenses, "findings": findings, "accepted": accepted, "verdicts": verdicts}


def item_of(found: dict, name: str) -> dict:
    matches = [item for item in found["lenses"] if item["lens"].name == name]
    if not matches:
        raise ValueError(f"no lens {name}; lenses: {', '.join(item['lens'].name for item in found['lenses'])}")
    return matches[0]


def cmd_target(args: argparse.Namespace) -> int:
    print(review_scope.detect(args.repo))
    return OK


def cmd_plan(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, args.harness, args)
    told = (lambda names: names) if args.names else len
    print(json.dumps({"target": args.target, "tier": found["tier"], "occasion": found["occasion"], "effort": found["effort"], "runtime": found["runtime"],
                      "files": len(found["files"]), "left_out": told(found["left_out"]), "left_to_github": found["github"], "scan_left_to_github": found["scan"], "standards": found["standards"], "lenses": [review_plan.lens_row(found, item, told) for item in found["lenses"]], "skeptics": review_plan.skeptic_rows(found)}, indent=1))
    return OK


def held_command(found: dict, args: argparse.Namespace) -> list[str]:
    """Returns:
        The argv the run's one hold runs: this review.py under
        review_lenses.held_mode() with the run's own arguments.
    """
    tiered = [*(["--tier", args.tier] if args.tier else []), *(["--here"] if args.here else [])]
    return [sys.executable, "-I", str(Path(__file__).resolve()), review_lenses.held_mode(args.repo, found["scope"]), "--repo", str(args.repo), "--target", args.target,
            "--task", args.task, "--measure", args.measure, "--occasion", args.occasion, "--runtime", args.runtime, *tiered]


def executed(found: dict, jobs: list[review_lenses.Job], skipped: dict[str, str]) -> int:
    report = review_run.executed(found, jobs, skipped)
    print(json.dumps(report, indent=1))
    return NOT_CLEAN if any(entry["status"] in review_run.BROKEN for entry in report.values()) else OK


def cmd_run(args: argparse.Namespace) -> int:
    job = review_lenses.held_job()
    if job is not None:
        print(f"review: run refused inside queue job {job}: review.py run takes its own queue hold for every lens; start review.py run outside queue.py hold", file=sys.stderr)
        return REFUSED
    found = state(args.repo, args.target, [], args)
    count = review_scope.counted(list(found["files"]))
    jobs, skipped = review_run.lens_jobs(found, args)
    held = review_lenses.hold(held_command(found, args), args.task, count, [lens.name for lens, _ in jobs]) if jobs and review_lenses.QUEUE.is_file() else None
    if args.dry_run:
        print(json.dumps({"hold": held, "jobs": review_run.shown(jobs), "skipped": skipped}, indent=1))
        return OK
    if held is not None:
        return review_lenses.taken(review_progress.announced(found, jobs, skipped, held), args.repo)
    return executed(found, jobs, skipped)


def cmd_held(args: argparse.Namespace) -> int:
    if not review_run.own_hold():
        print(f"review: {args.cmd} refused: it runs only inside the queue hold review.py run takes; start review.py run", file=sys.stderr)
        return REFUSED
    os.environ.pop(review_lenses.REVIEW_HOLD)
    found = {**state(args.repo, args.target, [], args), "run": args.run}
    return executed(found, *review_run.lens_jobs(found, args))


def cmd_brief(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, [], args)
    item = item_of(found, args.lens)
    if item["lens"].script:
        raise ValueError(f"{args.lens} is a script lens: run it with review.py run")
    review_plan.runnable(found, [args.lens])
    text = review_brief.brief(found, item, (review_plan.model_of(found, args.lens), found["effort"], review_tiers.task_class(found["models"], args.lens)))
    review_judged.told(item)
    print(text)
    return OK


def cmd_findings(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, args.harness, args)
    marked = [{**entry, "accepted": accepted} for accepted, entries in ((False, found["findings"]), (True, found["accepted"])) for entry in entries]
    print(json.dumps(marked, indent=1))
    return OK


def loaded(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(entry, dict) for entry in data):
        raise ValueError(f"{path} must hold a JSON array of objects")
    return data


def cmd_record(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, args.harness, args)
    item = item_of(found, args.lens)
    if item["lens"].script:
        raise ValueError(f"{args.lens} is a script lens: review.py run records it")
    review_plan.runnable(found, [args.lens])
    entries = [{**parsers.finding(args.lens, entry, str(entry.get("severity", "")).lower(), str(entry.get("rule") or ""), str(entry.get("message") or "")), "evidence": str(entry.get("evidence") or "")}
               for entry in loaded(args.findings)]
    review_judged.kept(item, entries, functools.partial(review_files.flagged, found))
    print(f"recorded {len(entries)} finding(s) of {args.lens}")
    return OK


def cmd_record_verdicts(args: argparse.Namespace) -> int:
    entries = loaded(args.verdicts)
    for entry in entries:
        if entry.get("role") not in ROLES or entry.get("verdict") not in (review_stamp.CONFIRMED, review_stamp.REFUTED) or not isinstance(entry.get("key"), str):
            raise ValueError(f"a verdict needs key, role lens|blocker and verdict confirmed|refuted: {entry}")
    found = state(args.repo, args.target, [], args)
    review_plan.runnable(found, sorted({review_plan.part_of(entry["role"]) for entry in entries}))
    rows = [(f"{entry['key']}:{entry['role']}", {"verdict": entry["verdict"], "evidence": str(entry.get("evidence") or "")}, role_level(found, entry["role"])) for entry in entries]
    with review_store.opened() as connection:
        review_store.written(connection, "verdicts", rows)
    print(f"recorded {len(entries)} verdict(s)")
    return OK


def shown(item: dict) -> str:
    name = item["lens"].name
    status = "unreviewed" if item["missing"] else "skipped" if item["skipped"] else "ran"
    return f"{name} ({review_lenses.CHECKS[name]}) {status}" if name in review_lenses.CHECKS else f"{name} {status}"


def summary(found: dict, harness: list[str]) -> tuple[str, str]:
    unreviewed = [item["lens"].name for item in found["lenses"] if item["missing"]]
    verdict = review_stamp.decide(found["findings"], found["verdicts"], unreviewed, found["tier"])
    lines = [
        review_stamp.table(found["findings"], found["verdicts"], found["tier"]),
        "",
        f"tier: {found['tier']} for a {found['occasion']}, effort {found['effort']}, runtime {found['runtime']}",
        f"lenses: {', '.join(shown(item) for item in found['lenses'])}",
        f"score block (step 5): {', '.join(review_lenses.SCORE_BLOCK)}",
        f"standards: {', '.join(found['standards']) or 'none'}",
        *review_github.left_aside(found),
        *(f"unreviewed: {name}" for name in unreviewed),
        f"harness: {', '.join(harness) or 'none'}",
        f"verdict: {verdict}",
    ]
    return verdict, "\n".join(lines)


def cmd_verdict(args: argparse.Namespace) -> int:
    verdict, text = summary(state(args.repo, args.target, args.harness, args), args.harness)
    print(text)
    return OK if verdict == review_stamp.CLEAN else NOT_CLEAN


def cmd_stamp(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, args.harness, args)
    verdict, _ = summary(found, args.harness)
    tree = review_stamp.stamp(args.repo, found["scope"], verdict, {item["lens"].name: review_run.version_of(item) for item in found["lenses"]}, (found["tier"], found["occasion"]))
    review_origin.noted(found, tree)
    print(f"stamped {verdict} ({found['tier']}, {found['occasion']}) for tree {tree}")
    return OK


def cmd_status(args: argparse.Namespace) -> int:
    _, entry = review_stamp.entry_of(args.repo)
    verdict = entry["verdict"] if entry else review_stamp.MISSING
    print(f"review: {verdict}")
    return OK if verdict in (review_stamp.CLEAN, review_stamp.WAIVED) else NOT_CLEAN


def cmd_question(args: argparse.Namespace) -> int:
    options = [
        {"label": review_stamp.KEEP, "description": "The push waits for a clean review."},
        {"label": review_stamp.WAIVE, "description": "This one push goes ahead without a clean review; the hook lets its row through."},
    ]
    print(json.dumps({"question": review_stamp.question(args.repo), "options": options, "recommended": review_stamp.KEEP}, indent=1))
    return OK


def cmd_waive(args: argparse.Namespace) -> int:
    signed = json.loads(args.hub.read_text(encoding="utf-8"))
    print(f"waived tree {review_stamp.waive(args.repo, args.message, args.answer, args.agent, signed)}")
    return OK


def cmd_hook(_args: argparse.Namespace) -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return OK
    tool_input = event.get("tool_input") if isinstance(event, dict) else None
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    step = review_stamp.direct_step(command if isinstance(command, str) else "")
    if step is not None:
        print(f"kvb-code-review: an agent never runs approval.py {step} itself; hand it over as an operator row (operator.py run drops the session), a commit ask is rewritten by the permission hook", file=sys.stderr)
        return REFUSED
    reason = review_stamp.refused(command if isinstance(command, str) else "")
    if reason is not None:
        print(f"kvb-code-review: {reason}", file=sys.stderr)
        return REFUSED
    return OK


def repository(value: str) -> Path:
    path = Path(value).resolve()
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{value} is no directory")
    return path


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = main_parser.add_subparsers(dest="cmd", required=True)
    for name, func, flags in (
        ("target", cmd_target, ()), ("plan", cmd_plan, ("target", "harness", "tiering", "names")), ("run", cmd_run, ("target", "task", "measure", "dry-run", "tiering")),
        ("brief", cmd_brief, ("target", "lens", "tiering")), ("record", cmd_record, ("target", "lens", "findings", "harness", "tiering")),
        ("judge", cmd_record_verdicts, ("target", "verdicts", "tiering")), ("verdict", cmd_verdict, ("target", "harness", "tiering")),
        ("findings", cmd_findings, ("target", "harness", "tiering")),
        ("stamp", cmd_stamp, ("target", "harness", "tiering")), ("status", cmd_status, ()), ("question", cmd_question, ()),
        ("waive", cmd_waive, ("message", "answer", "agent", "hub")),
        *((f"{review_lenses.HELD}{mode}", cmd_held, ("target", "task", "measure", "run", "tiering")) for mode in review_lenses.HELD_MODES),
    ):
        command = sub.add_parser(name)
        command.add_argument("--repo", type=repository, required=True)
        for flag in flags:
            if flag == "harness":
                command.add_argument("--harness", action="append", default=[])
            elif flag == "tiering":
                command.add_argument("--occasion", choices=review_tiers.OCCASIONS, default=review_tiers.PUSH)
                command.add_argument("--tier", choices=review_tiers.TIERS, default=None)
                command.add_argument("--runtime", default=review_tiers.RUNTIME)
                command.add_argument("--here", action="store_true")
            elif flag in ("dry-run", "names"):
                command.add_argument(f"--{flag}", action="store_true")
            elif flag in ("task", "measure", "run"):
                command.add_argument(f"--{flag}", default="")
            elif flag in ("findings", "verdicts", "hub"):
                command.add_argument(f"--{flag}", type=Path, required=True)
            else:
                command.add_argument(f"--{flag}", required=True)
        command.set_defaults(func=func)
    sub.add_parser("hook").set_defaults(func=cmd_hook)
    return main_parser


def main() -> int:
    args = parser().parse_args()
    try:
        return args.func(args)
    except (review_stamp.Refused, review_scope.ScopeError, ValueError, TypeError, OSError, sqlite3.Error) as error:
        print(f"review: {error}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
