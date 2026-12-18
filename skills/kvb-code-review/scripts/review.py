#!/usr/bin/env python3
"""Review a change against every standard and lens, remember what was reviewed, and gate its push.

Args:
    target --repo <root>: prints the recommended target: staged, pr <n>,
        branch <default>, range <a>..<b>, range root..HEAD before a first
        push, range for the operator to name, or merge <sha> (remerge.py).
    plan --repo <root> --target <spec> [--harness <name>]...: prints as JSON
        what the memory holds and what still has to run: per lens its
        status, the files a judging lens lacks, and every finding with the
        skeptic roles it still needs.
    run --repo <root> --target <spec> [--task <register task>]
        [--measure <command>] [--dry-run]: takes one queue.py hold
        (review_lenses.hold()) under the register task --task names (refused
        without it while a lens is due) and inside it runs every script lens
        the memory lacks inline, one at a time, the quality lens included,
        through `held-<mode>` (review_lenses.held_mode()), records their
        findings and prints per lens its start time and outcome as JSON;
        exits with the hold's exit code; without an installed queue, which
        holds nothing, the lenses run inline without a hold; --dry-run
        prints the hold and each lens's command and runs none. A lens whose process tree holds more
        than review_lenses.LENS_MEMORY_GB resident is killed and reported
        `capped`, unrecorded, so the verdict stays pending; binary files and
        files over review_scope.MAX_BYTES are left out of the file lists the
        lenses get and listed. Refused with exit 2 inside a queue.py hold
        (review_lenses.held_job()), whose slot would wrap the run's own
        hold, and for a target of more than
        review_lenses.MAX_FILES files, its generated gettext catalogs
        (review_scope.domain()) counted as one: the catalogs lens checks
        them with catalogs.py, no other lens gets them in its file list or
        its plan's missing list, and the review_lenses.RANGED lenses, which
        scan the whole range, take them as --exclude.
    held-staged|held-all|held-base: run's lenses inside the hold run took;
        refused with exit 2 anywhere else (review_lenses.own_hold()).
    brief --repo <root> --target <spec> --lens <name>: prints the brief of
        a judging lens's subagent for the files the memory lacks.
    record --repo <root> --target <spec> --lens <name> --findings <file>
        [--harness <name>]...: records a judging or harness lens's JSON
        array of findings.
    judge --repo <root> --target <spec> --verdicts <file>: records skeptic
        verdicts, a JSON array of {key, role: lens|blocker, verdict:
        confirmed|refuted, evidence}.
    verdict --repo <root> --target <spec> [--harness <name>]...: prints the
        ranked table, the standards read, every skipped or unreviewed lens,
        every left-out file, the harness lenses and
        `verdict: clean|blocked|pending`.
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
    Every result lives once per content in the review store, shared by all
        clones, with the model, effort and tier it was made at; a review
        reuses it only at or above the level it needs
        (review_tiers.reaches()) and redoes the rest.
    plan, run, brief, record, judge, verdict and stamp also take --occasion
        push|merge|release (default push), --tier small|medium|full to set
        this review's tier instead of the automatic one, and --runtime
        <harness> (default claude-code), whose models the review section
        of ~/.local/state/kvb-orchestrator/settings.json names per tier and
        lens.

Returns:
    Exit 0 on success, a clean verdict, or a clean or waived status; 1 for a
    blocked or pending verdict, or a blocked or missing status; 2 for a
    usage error, a run inside a queue hold or a refused stamp, waiver or
    push row.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import review_lenses
import review_memory
import review_scope
import review_stamp
import review_store
import review_tiers

ROLES = ("lens", "blocker")
OK = 0
NOT_CLEAN = 1
REFUSED = 2


def kept(record: dict | None, required: dict | None, order: list[str]) -> bool:
    return record is not None and review_tiers.reaches(record["level"], required, order)


def file_records(connection: sqlite3.Connection, lens: review_lenses.Lens, files: dict[str, str], context: str) -> tuple[dict[str, str], dict[str, dict | None]]:
    version, extra = review_lenses.version(lens), context if lens.standards else ""
    keys = {path: review_memory.file_key(lens.name, version, path, blob, extra) for path, blob in files.items()}
    found = review_store.fetched(connection, "files", keys.values())
    return keys, {path: found.get(key) for path, key in keys.items()}


def judged(connection: sqlite3.Connection, files: dict[str, str], context: str, need: tuple[dict, list[str]]) -> dict[str, list]:
    """Returns:
        Per file both judges of a larger tier reviewed at the level a SMALL
        review's reviewer needs, their findings together, so such a file
        is never reviewed again in SMALL.
    """
    parts = [file_records(connection, lens, files, context)[1] for lens in review_lenses.JUDGES]
    return {path: [item for records in parts for item in records[path]["value"]] for path in files if all(kept(records[path], *need) for records in parts)}


def file_state(connection: sqlite3.Connection, lens: review_lenses.Lens, files: dict[str, str], context: str, need: tuple[dict | None, list[str]]) -> dict:
    keys, records = file_records(connection, lens, files, context)
    stored = {path: record["value"] for path, record in records.items() if kept(record, *need)}
    if lens.name == review_lenses.REVIEWER.name:
        stored = {**judged(connection, {path: blob for path, blob in files.items() if path not in stored}, context, need), **stored}
    found = [item for entries in stored.values() for item in entries]
    return {"lens": lens, "version": review_lenses.version(lens), "keys": keys, "required": need[0], "missing": [path for path in keys if path not in stored], "findings": found, "skipped": None}


def diff_state(connection: sqlite3.Connection, lens: review_lenses.Lens, files: dict[str, str], patch: str, context: str, need: tuple[dict | None, list[str]]) -> dict:
    version = review_lenses.version(lens)
    key = review_memory.diff_key(lens.name, version, patch, context if lens.standards else "")
    record = review_store.fetched(connection, "diffs", [key]).get(key)
    held = record["value"] if kept(record, *need) else None
    missing = sorted(files) if held is None or (lens.strict and held.get("skipped")) else []
    held = held or {}
    return {"lens": lens, "version": version, "key": key, "required": need[0], "missing": missing, "findings": held.get("findings", []), "skipped": held.get("skipped")}


def required(found: dict, lens: review_lenses.Lens) -> dict | None:
    """Returns:
        The level a remembered result of the lens needs in this review: the
        model the table names for it and the occasion's effort; None for a
        script lens, which no model or effort changes.
    """
    return None if lens.script else review_tiers.level(model_of(found, lens.name), found["effort"], found["tier"])


def role_level(found: dict, role: str) -> dict:
    return review_tiers.level(model_of(found, "blocker" if role == "blocker" else "skeptic"), found["effort"], found["tier"])


def lens_state(connection: sqlite3.Connection, found: dict, lens: review_lenses.Lens, files: dict[str, str], patch: str, context: str) -> dict:
    need = (required(found, lens), found["order"])
    if lens.scope == "file":
        return file_state(connection, lens, files, context, need)
    return diff_state(connection, lens, files, patch, context, need)


def remembered_verdicts(connection: sqlite3.Connection, found: dict, findings: list[dict]) -> dict[str, dict]:
    roles = {f"{entry['key']}:{role}": role for entry in findings for role in ROLES}
    records = review_store.fetched(connection, "verdicts", roles)
    return {key: record["value"] for key, record in records.items() if kept(record, role_level(found, roles[key]), found["order"])}


def keyed(repo: Path, files: dict[str, str], left_out: dict[str, str], findings: list[dict]) -> list[dict]:
    out = []
    for entry in findings:
        blob = files.get(entry["path"], "")
        flagged = review_scope.line_text(repo, blob, entry["line"]) if blob and entry["path"] not in left_out else ""
        out.append({**entry, "key": review_memory.finding_key(entry, blob, flagged)})
    return out


def state(repo: Path, spec: str, harness: list[str], tiering: argparse.Namespace | None = None) -> dict:
    """Args:
        tiering: --occasion, --tier and --runtime of the call; None reviews
            a push at the automatic tier for the default runtime.

    Returns:
        The change's scope, files, the ones file-list lenses leave out
        (review_scope.left_out()), patch id and standards, its tier,
        occasion, effort, runtime and model table, per lens what the memory
        holds, every remembered finding with its key, and the remembered
        skeptic verdicts.
    """
    scope = review_scope.resolve(repo, spec)
    files = review_scope.changed(repo, scope)
    left_out = review_scope.left_out(repo, scope, files)
    catalogs = {path: files[path] for path in review_scope.catalogs(list(files))}
    code = {path: blob for path, blob in files.items() if path not in catalogs}
    inputs = {path: blob for path, blob in code.items() if path not in left_out}
    patch = review_scope.patch_id(repo, scope)
    names = review_lenses.standards(repo, list(files))
    context = review_lenses.standards_digest(repo, names)
    models = review_tiers.table()
    occasion = getattr(tiering, "occasion", None) or review_tiers.PUSH
    tier = review_tiers.tier_of(review_scope.changed_lines(repo, scope), list(files), occasion, review_tiers.limit_of(models), getattr(tiering, "tier", None) or None)
    runtime = getattr(tiering, "runtime", None) or review_tiers.RUNTIME
    found = {"repo": repo, "scope": scope, "files": files, "left_out": left_out, "standards": names, "tier": tier, "occasion": occasion, "effort": review_tiers.EFFORT[occasion],
             "runtime": runtime, "models": models, "order": review_tiers.ranks(models, runtime)}
    with review_store.opened() as connection:
        review_store.adopt(connection, review_scope.common_dir(repo))
        lenses = [lens_state(connection, found, lens, inputs if lens.scope == "file" else catalogs if lens == review_lenses.CATALOGS else code, patch, context)
                  for lens in review_lenses.every(harness, tier, list(files))]
        findings = keyed(repo, files, left_out, [entry for item in lenses for entry in item["findings"]])
        verdicts = remembered_verdicts(connection, found, findings)
    return {**found, "lenses": lenses, "findings": findings, "verdicts": verdicts}


def model_of(found: dict, lens: str) -> str:
    return review_tiers.model(found["models"], found["runtime"], found["tier"], lens)


def item_of(found: dict, name: str) -> dict:
    matches = [item for item in found["lenses"] if item["lens"].name == name]
    if not matches:
        raise ValueError(f"no lens {name}; lenses: {', '.join(item['lens'].name for item in found['lenses'])}")
    return matches[0]


def needed(entry: dict, verdicts: dict, tier: str) -> list[str]:
    roles = review_tiers.skeptic_roles(entry["severity"], tier, review_lenses.BLOCKING)
    return [role for role in roles if f"{entry['key']}:{role}" not in verdicts]


def cmd_target(args: argparse.Namespace) -> int:
    print(review_scope.detect(args.repo))
    return OK


def skeptic_models(found: dict, roles: list[str]) -> dict[str, str]:
    return {role: model_of(found, "blocker" if role == "blocker" else "skeptic") for role in roles}


def cmd_plan(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, args.harness, args)
    lenses = [{
        "lens": item["lens"].name, "script": item["lens"].script, "version": item["version"],
        "status": "skipped" if item["skipped"] else "run" if item["missing"] else "cached",
        "missing": item["missing"], **({"reason": item["skipped"]} if item["skipped"] else {}),
        **({} if item["lens"].script else {"model": model_of(found, item["lens"].name), "effort": found["effort"]}),
    } for item in found["lenses"]]
    skeptics = [{**{key: entry[key] for key in ("key", "lens", "severity", "path", "line", "message")}, "roles": roles, "models": skeptic_models(found, roles)}
                for entry in found["findings"] if (roles := needed(entry, found["verdicts"], found["tier"]))]
    print(json.dumps({"target": args.target, "tier": found["tier"], "occasion": found["occasion"], "effort": found["effort"], "runtime": found["runtime"],
                      "files": len(found["files"]), "left_out": found["left_out"], "standards": found["standards"], "lenses": lenses, "skeptics": skeptics}, indent=1))
    return OK


def due(item: dict, files: dict[str, str]) -> bool:
    return bool(item["lens"].script and files and (item["missing"] or item["skipped"] is not None))


def lens_jobs(found: dict, args: argparse.Namespace) -> tuple[list[tuple[review_lenses.Lens, list[str]]], dict[str, str]]:
    """Returns:
        The argv of every script lens the memory lacks or skipped before,
        each run inline inside the run's one hold, and per lens that cannot
        run the reason it is skipped.

    Raises:
        ValueError: a lens is due and --task is empty, before any lens
            starts.
    """
    measure = shlex.split(args.measure) if args.measure else []
    catalogs = review_scope.catalogs(list(found["files"]))
    inputs = sorted(path for path in found["files"] if path not in found["left_out"] and path not in catalogs)
    jobs, skipped = [], {}
    for item in (entry for entry in found["lenses"] if due(entry, found["files"])):
        lens = item["lens"]
        given = catalogs if lens == review_lenses.CATALOGS or lens.name in review_lenses.RANGED else inputs
        argv = review_lenses.command(lens, args.repo, found["scope"], given, measure)
        if isinstance(argv, str):
            skipped[lens.name] = argv
            continue
        jobs.append((lens, argv))
    if jobs and not args.task:
        raise ValueError(f"{', '.join(lens.name for lens, _ in jobs)} only run through queue.py hold: pass --task <register task>")
    return jobs, skipped


def held_command(found: dict, args: argparse.Namespace) -> list[str]:
    """Returns:
        The argv the run's one hold runs: this review.py under
        review_lenses.held_mode() with the run's own arguments.
    """
    tiered = ["--tier", args.tier] if args.tier else []
    return [sys.executable, "-I", str(Path(__file__).resolve()), review_lenses.held_mode(args.repo, found["scope"]), "--repo", str(args.repo), "--target", args.target,
            "--task", args.task, "--measure", args.measure, "--occasion", args.occasion, "--runtime", args.runtime, *tiered]


def ran(name: str, result: dict) -> tuple[dict, dict]:
    findings, problem = review_lenses.parsed(name, result)
    if problem:
        return {"skipped": f"failed: {problem}"}, {"status": "failed", "started": result["started"], "findings": 0, "reason": problem}
    return {"findings": findings}, {"status": "ran", "started": result["started"], "findings": len(findings)}


def recorded(found: dict, skipped: dict[str, str], results: dict[str, dict]) -> tuple[list[tuple[str, dict, None]], dict]:
    """Returns:
        The diffs records of the script lenses that ran or were skipped, and
        per lens its outcome for the report; a lens stopped at its memory cap
        gets no record, so it stays unreviewed and the verdict pending.
    """
    rows, report = [], {}
    for item in found["lenses"]:
        name = item["lens"].name
        if name in skipped:
            rows.append((item["key"], {"skipped": skipped[name]}, None))
            report[name] = {"status": "skipped", "reason": skipped[name]}
        elif name in results and "capped" in results[name]:
            report[name] = {"status": "capped", "started": results[name]["started"], "reason": f"{results[name]['capped']}; unreviewed, the verdict stays pending"}
        elif name in results:
            value, report[name] = ran(name, results[name])
            rows.append((item["key"], value, None))
        elif item["lens"].script:
            report[name] = {"status": "cached"}
    return rows, report


def cmd_run(args: argparse.Namespace) -> int:
    job = review_lenses.held_job()
    if job is not None:
        print(f"review: run refused inside queue job {job}: review.py run takes its own queue hold for every lens; start review.py run outside queue.py hold",
              file=sys.stderr)
        return REFUSED
    found = state(args.repo, args.target, [], args)
    count = review_scope.counted(list(found["files"]))
    if count > review_lenses.MAX_FILES:
        print(f"review: run refused: {args.target} changes {count} files (generated catalogs count as one), over {review_lenses.MAX_FILES}; "
              "run the lenses on the part this side wrote as its own range, "
              "or ask the operator for the waiver card (review.py question)", file=sys.stderr)
        return REFUSED
    jobs, skipped = lens_jobs(found, args)
    held = review_lenses.hold(held_command(found, args), args.task, count) if jobs and review_lenses.QUEUE.is_file() else None
    if args.dry_run:
        print(json.dumps({"hold": held, "jobs": {lens.name: argv for lens, argv in jobs}, "skipped": skipped}, indent=1))
        return OK
    if held is not None:
        return review_lenses.taken(held)
    return executed(found, jobs, skipped)


def cmd_held(args: argparse.Namespace) -> int:
    if not review_lenses.own_hold():
        print(f"review: {args.cmd} refused: it runs only inside the queue hold review.py run takes; start review.py run", file=sys.stderr)
        return REFUSED
    os.environ.pop(review_lenses.REVIEW_HOLD)
    found = state(args.repo, args.target, [], args)
    return executed(found, *lens_jobs(found, args))


def executed(found: dict, jobs: list[tuple[review_lenses.Lens, list[str]]], skipped: dict[str, str]) -> int:
    """Returns:
        OK once every job ran inline, one at a time, each lens's record
        written as it ends and the report printed as JSON.
    """
    with review_store.opened() as connection:
        review_store.written(connection, "diffs", recorded(found, skipped, {})[0])
    results = {}
    for name, result in review_lenses.run_all(found["repo"], jobs):
        results[name] = result
        with review_store.opened() as connection:
            review_store.written(connection, "diffs", recorded(found, {}, {name: result})[0])
    print(json.dumps(recorded(found, skipped, results)[1], indent=1))
    return OK


def cmd_brief(args: argparse.Namespace) -> int:
    found = state(args.repo, args.target, [], args)
    item = item_of(found, args.lens)
    if item["lens"].script:
        raise ValueError(f"{args.lens} is a script lens: run it with review.py run")
    print(review_lenses.brief(item["lens"], args.repo, found["scope"], item["missing"], found["standards"], (model_of(found, item["lens"].name), found["effort"])))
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
    entries = [{**review_lenses.finding(args.lens, entry, str(entry.get("severity", "")).lower(), str(entry.get("rule") or ""), str(entry.get("message") or "")), "evidence": str(entry.get("evidence") or "")}
               for entry in loaded(args.findings)]
    with review_store.opened() as connection:
        if item["lens"].scope == "file":
            review_store.written(connection, "files", [(item["keys"][path], [entry for entry in entries if entry["path"] == path], item["required"]) for path in item["missing"]])
        else:
            review_store.written(connection, "diffs", [(item["key"], {"findings": entries}, item["required"])])
    print(f"recorded {len(entries)} finding(s) of {args.lens}")
    return OK


def cmd_record_verdicts(args: argparse.Namespace) -> int:
    entries = loaded(args.verdicts)
    for entry in entries:
        if entry.get("role") not in ROLES or entry.get("verdict") not in (review_stamp.CONFIRMED, review_stamp.REFUTED) or not isinstance(entry.get("key"), str):
            raise ValueError(f"a verdict needs key, role lens|blocker and verdict confirmed|refuted: {entry}")
    found = state(args.repo, args.target, [], args)
    rows = [(f"{entry['key']}:{entry['role']}", {"verdict": entry["verdict"], "evidence": str(entry.get("evidence") or "")}, role_level(found, entry["role"])) for entry in entries]
    with review_store.opened() as connection:
        review_store.written(connection, "verdicts", rows)
    print(f"recorded {len(entries)} verdict(s)")
    return OK


def shown(item: dict) -> str:
    name = item["lens"].name
    status = "skipped" if item["skipped"] else "unreviewed" if item["missing"] else "ran"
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
        *(f"skipped: {item['lens'].name}: {item['skipped']}" for item in found["lenses"] if item["skipped"]),
        *(f"left out: {path}: {reason}" for path, reason in sorted(found["left_out"].items())),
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
    tree = review_stamp.stamp(args.repo, found["scope"], verdict, {item["lens"].name: item["version"] for item in found["lenses"]}, (found["tier"], found["occasion"]))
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
    for directory, pushed in review_stamp.pushed_rows(command if isinstance(command, str) else ""):
        reason = review_stamp.refusal(directory, pushed)
        if reason is not None:
            print(f"kvb-code-review: {reason}; review {directory} with kvb-code-review or get the operator's signed waiver first", file=sys.stderr)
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
        ("target", cmd_target, ()), ("plan", cmd_plan, ("target", "harness", "tiering")), ("run", cmd_run, ("target", "task", "measure", "dry-run", "tiering")),
        ("brief", cmd_brief, ("target", "lens", "tiering")), ("record", cmd_record, ("target", "lens", "findings", "harness", "tiering")),
        ("judge", cmd_record_verdicts, ("target", "verdicts", "tiering")), ("verdict", cmd_verdict, ("target", "harness", "tiering")),
        ("stamp", cmd_stamp, ("target", "harness", "tiering")), ("status", cmd_status, ()), ("question", cmd_question, ()),
        ("waive", cmd_waive, ("message", "answer", "agent", "hub")),
        *((f"{review_lenses.HELD}{mode}", cmd_held, ("target", "task", "measure", "tiering")) for mode in review_lenses.HELD_MODES),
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
            elif flag == "dry-run":
                command.add_argument("--dry-run", action="store_true")
            elif flag in ("task", "measure"):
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
