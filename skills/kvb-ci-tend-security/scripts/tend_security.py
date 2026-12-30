#!/usr/bin/env python3
"""
Args:
    secret <owner/repo> <number> --fp <fingerprint>: one radio call to the
        operator naming the secret type and the alert's link, never the
        value: gh filters the alert to those two fields before this script
        reads it. Then the fingerprint's ack.
    fix <owner/repo> <kind> <number> --fp <fingerprint> --evidence <text>
        --dir <clone> --base <ref> --path <absolute dir>: a real alert's
        kvb-org-parallel sidetree: `pkgmgr worktree up` in the clone checks the
        branch fix/security/<kind>-<number> out at --path, new from --base
        unless the branch already exists; the register task
        tend/<owner/repo>/<kind>-<number> records branch, the base pkgmgr
        reports (none for an existing branch) and workdir, is set blocked
        unless it already runs and the hook ran, gets the open key result
        of the 90/5 bar and is set running last; then the ack. A failed
        register step leaves the alert unacked and no task running that did
        not run before. After a failed worktree-init hook the task is
        blocked with a second open key result, to run the hook at the path,
        and the alert stays unacked (exit 1); a rerun after the hook was
        repaired and that worktree removed marks that key result met and
        removes one left for another path. kind is dependabot or
        code-scanning. Nothing reaches GitHub but pkgmgr's fetch; the fix
        lands later through the push row of kvb-git-push.
    dismiss-card <owner/repo> <kind> <number> --fp <fingerprint> --reason
        <r> --evidence <text> --dir <dir> --title <question> --keep-label
        <text> --dismiss-label <text> [--recommend keep|dismiss]
        [--session <id>]: a decision row whose
        title is the question, with the alert's repository, kind, number,
        dismiss reason and a digest of repository, question, labels and
        evidence. Its task name holds them too, so two alerts never share one row and no
        signed answer, which names the task, counts for another reason, other
        labels or new evidence.
        Its reason is the alert's page on GitHub and the evidence. The two
        labels are never Yes and No.
        The first option keeps the alert open; the second holds in its
        description what dismisses it with the reason. --recommend names the
        answer the evidence supports, and without it the card recommends
        none. What the evidence shows is said in the question. The output
        names the dismiss call for the answer. Title and labels are written in the operator's
        language. No text may hold <owner>/<repo>#<number>,
        which the Orchestrator reads as a pull request. kind is dependabot,
        code-scanning or secret-scanning. Then the ack.
    dismiss <owner/repo> <kind> <number> --reason <r> --evidence <text>
        --title <question> --keep-label <text> --dismiss-label <text>
        --message <id> --agent <name>: dismisses the alert once the hub
        proves that the operator signed the dismiss answer of the card with
        exactly these words, for this alert and reason, as message <id> to
        <name>, the name this session is bound to. That agent has spent the
        message before with its own MCP call operator_message, purpose waive.

Exit codes:
    0 done; 1 a gh, pkgmgr, register, radio, operator or ack step failed,
    none after it ran and no ack, fix's worktree-init hook failed, or the
    hub proves no dismiss answer; 2 a bad argument.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

SKILLS = Path(__file__).resolve().parents[2]
OPERATOR = SKILLS / "kvb-org-operator" / "scripts" / "operator.py"
REVIEW = SKILLS / "kvb-code-review" / "scripts"
spec = importlib.util.spec_from_file_location("kvb_tend_security_tend", SKILLS / "kvb-ci-tend" / "scripts" / "tend.py")
TEND = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TEND)
TRACK = TEND.load("track", TEND.TRACK)
REGISTER = TEND.load("rasci", TEND.RASCI)
KINDS = {
    "dependabot": ("dependabot/alerts", "dismissed", "dismissed_reason", ("inaccurate", "not_used", "tolerable_risk", "no_bandwidth")),
    "code-scanning": ("code-scanning/alerts", "dismissed", "dismissed_reason", ("false positive", "won't fix", "used in tests")),
    "secret-scanning": ("secret-scanning/alerts", "resolved", "resolution", ("false_positive", "wont_fix", "used_in_tests")),
}
ALERT_PAGE = "https://github.com/{repo}/security/{kind}/{number}"
SHORT_REF = re.compile(r"(?<![A-Za-z0-9_./:-])[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9]")
SECRET_FIELDS = "{type: .secret_type_display_name, url: .html_url}"
FIXED = ("dependabot", "code-scanning")
SIDETREE = "fix/security/{kind}-{number}"
NEW_FROM = "new from "
HOOK_FAILED = 1
BAR = "kvb-check-score block meets the kvb-org-parallel bar (90/5)"
INIT_HOOK = "worktree-init"
ASKED_DIGITS = 10
PART_CHARS = 100
ASKED = ("reason", "evidence", "title", "keep_label", "dismiss_label")


class Failed(Exception):
    pass


class Alert(NamedTuple):
    """Args:
        repo: owner/repo.
        kind: one of KINDS.
        number: the alert's number at the forge.
    """

    repo: str
    kind: str
    number: int


def dismiss_command(repo: str, kind: str, number: int, reason: str) -> str:
    path, state, field, reasons = KINDS[kind]
    if reason not in reasons:
        raise ValueError(f"{kind} dismisses with {', '.join(reasons)}, got {reason!r}")
    return shlex.join(["gh", "api", "-X", "PATCH", f"repos/{repo}/{path}/{number}", "-f", f"state={state}", "-f", f"{field}={reason}"])


def card_text(flag: str, text: str) -> str:
    """Args:
        flag: the option the text came with, named when it is refused.
        text: what the caller wrote for the card.

    Returns:
        text without outer blanks; ValueError when nothing is left or it
        holds <owner>/<repo>#<number>.
    """
    words = text.strip()
    if not words:
        raise ValueError(f"a dismiss card needs its {flag}")
    if SHORT_REF.search(words):
        raise ValueError(f"{flag} holds <owner>/<repo>#<number>, which the card reads as a pull request: write the page's address")
    return words


def asked(args: argparse.Namespace) -> tuple[str, str, str, dict[str, str]]:
    """Args:
        args: the parsed options of dismiss-card or dismiss.

    Returns:
        (the slug of the card's row, its question, its evidence, its labels
        by keep and dismiss); ValueError for a wrong reason or a text the
        card cannot hold. The slug names the alert and the reason and holds
        a digest of the rest, so a signed answer that names it counts for
        nothing else.
    """
    dismiss_command(args.repo, args.kind, args.number, args.reason)
    evidence = card_text("--evidence", args.evidence)
    title = card_text("--title", args.title)
    raw = {"keep": card_text("--keep-label", args.keep_label), "dismiss": card_text("--dismiss-label", args.dismiss_label)}
    labels = {answer: " ".join(label.split()) for answer, label in raw.items()}
    if labels["keep"] == labels["dismiss"]:
        raise ValueError("both answers read the same, as the hub counts each run of blanks as one: name what each does")
    if any("=" in label for label in labels.values()):
        raise ValueError("an answer's label holds no =, which starts its description")
    if {label.lower() for label in labels.values()} == {"yes", "no"}:
        raise ValueError("the Orchestrator accepts a Yes/No card as Yes and hides its answers: name what each label does")
    said = re.sub(r"[^a-z0-9]+", "-", args.reason.lower()).strip("-")
    digest = hashlib.sha256(json.dumps([args.repo.lower(), title, labels["keep"], labels["dismiss"], evidence]).encode()).hexdigest()[:ASKED_DIGITS]
    owner, _, name = args.repo.lower().partition("/")
    part = f"r-{name}"[:PART_CHARS]
    return f"dismiss-{args.kind}-{owner}/{part}/{args.number}-{said}-{digest}", title, evidence, labels


def card_argv(args: argparse.Namespace) -> list[str]:
    """Args:
        args: the parsed options of dismiss-card.

    Returns:
        The operator.py add call of its decision row; ValueError as asked().
    """
    slug, title, evidence, labels = asked(args)
    command = dismiss_command(args.repo, args.kind, args.number, args.reason)
    return [sys.executable, str(OPERATOR), "add", slug, "--dir", args.dir,
            "--command", f"{title} ({args.repo} {args.kind} {args.number}, {args.reason}, {slug[-ASKED_DIGITS:]})", "--check", "decision",
            "--reason", f"{ALERT_PAGE.format(repo=args.repo, kind=args.kind, number=args.number)} {evidence}",
            "--option", labels["keep"], "--option", f"{labels['dismiss']}={command}",
            *(["--recommended", labels[args.recommend]] if args.recommend else [])]


def dismiss_call(args: argparse.Namespace) -> str:
    """Args:
        args: the parsed options of dismiss-card.

    Returns:
        The dismiss call for the answer to that card, its message id and
        agent name still to be filled in.
    """
    words = [f"--{name.replace('_', '-')}={getattr(args, name)}" for name in ASKED]
    return f"{shlex.join([sys.executable, str(Path(__file__).resolve()), 'dismiss', args.repo, args.kind, str(args.number), *words])} --message <id> --agent <your name>"


def secret_text(repo: str, number: int, alert: dict) -> str:
    return f"SECURITY: secret scanning alert {repo}#{number}: a {alert.get('type') or 'secret'} leaked. Rotate it at its issuer now, then resolve the alert as revoked: {alert.get('url') or '-'}"


def sidetree_branch(kind: str, number: int) -> str:
    if kind not in FIXED:
        raise ValueError(f"a real {kind} alert has no code fix: kind must be {' or '.join(FIXED)}; a leaked secret goes through `secret`")
    return SIDETREE.format(kind=kind, number=number)


def base_of(made: dict) -> str | None:
    """Returns:
        The start pkgmgr made the branch from; None when it checked out an
        existing or tracked branch and ignored --base.
    """
    return made["origin"].removeprefix(NEW_FROM) if made["origin"].startswith(NEW_FROM) else None


def close_hooks(task: str, results: list[dict], path: str) -> None:
    """Args:
        task: the alert's register task.
        results: the task's key results before this run, in the register's
            order. The open hook_result() of path is met; one left for
            another path goes, the last one first, so each place stays that
            of the register.
        path: the worktree its init hook ran at now.
    """
    hooks = [(place, result["text"]) for place, result in enumerate(results, 1) if not result.get("met") and str(result.get("text")).startswith(hook_result(""))]
    for place, text in reversed(hooks):
        registered("close the hook's key result", "kr", task, "met" if text == hook_result(path) else "rm", str(place))


def register(alert: Alert, made: dict, evidence: str, ready: bool) -> None:
    """Args:
        made: `pkgmgr worktree up --json`'s answer, with path, branch and
            origin.
        ready: whether pkgmgr's worktree-init hook ran.
    """
    repo, kind, number = alert
    task = f"{TEND.task_of(repo)}/{kind}-{number}"
    base = base_of(made)
    found = recorded(task)
    kept = ready and found.get("status") == "running"
    registered("record the task" if kept else "set the task blocked", "set", task, "--title", f"Fix {kind} alert {repo}#{number}", f"--description={evidence}",
               f"--branch={made['branch']}", *([f"--base={base}"] if base else []), f"--workdir={made['path']}", "--artifact", f"worktree:{made['path']}",
               *([] if kept else ["--status", "blocked"]))
    registered("add the bar's key result", "kr", task, "add", BAR)
    if not ready:
        registered("add the hook's key result", "kr", task, "add", hook_result(made["path"]))
        return
    close_hooks(task, found.get("key_results", []), made["path"])
    registered("set the task running", "set", task, "--status", "running")


def hook_result(path: str) -> str:
    return f"run {INIT_HOOK} at {path}"


def recorded(task: str) -> dict:
    """Returns:
        The task's register row as rasci.py merges it, {} for a task the
        register does not hold.
    """
    try:
        return REGISTER.merged(True).get(task) or {}
    except SystemExit:
        raise Failed("the register step to read the task failed: rasci.py could not read the register") from None


def registered(step: str, *argv: str) -> str:
    """Args:
        step: what the rasci.py call does, named when it fails.
        argv: rasci.py's arguments.

    Returns:
        rasci.py's output.
    """
    try:
        return run([sys.executable, str(TEND.RASCI), *argv], None)
    except Failed as error:
        raise Failed(f"the register step to {step} failed: {error}") from None


def failure(argv: list[str], done: subprocess.CompletedProcess) -> Failed:
    return Failed(f"{Path(argv[0]).name} {argv[1] if len(argv) > 1 else ''} failed with exit {done.returncode}: {TRACK.masked((done.stderr.strip().splitlines() or ['no output'])[0])}")


def run(argv: list[str], cwd: str | None) -> str:
    """Args:
        cwd: the directory argv runs in; None for this process's.
    """
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    if done.returncode:
        raise failure(argv, done)
    return done.stdout


def acked(fp: str, verdict: str) -> None:
    failed = TEND.ack(fp, verdict)
    if failed:
        raise Failed(f"the ack failed: {failed}")


def cmd_secret(args: argparse.Namespace) -> str:
    alert = json.loads(run(["gh", "api", f"repos/{args.repo}/secret-scanning/alerts/{args.number}", "--jq", SECRET_FIELDS], None) or "{}")
    if not TEND.call("Operator", secret_text(args.repo, args.number, alert)):
        raise Failed("the radio call to the operator failed")
    acked(args.fp, "secret: operator called to rotate")
    return f"called the operator on {args.repo}#{args.number}"


def cmd_dismiss_card(args: argparse.Namespace) -> str:
    out = run([*card_argv(args), *(["--session", args.session] if args.session else [])], None)
    acked(args.fp, f"dismiss card: {args.reason}")
    command = dismiss_command(args.repo, args.kind, args.number, args.reason)
    return (f"{out.strip()}\non the dismiss answer call operator_message with its id and text and purpose waive, then run: {dismiss_call(args)}\n"
            f"it runs, only once the hub proves that answer: {command}")


def cmd_dismiss(args: argparse.Namespace) -> str:
    if str(REVIEW) not in sys.path:
        sys.path.insert(0, str(REVIEW))
    import review_stamp

    slug, _, _, labels = asked(args)
    try:
        proven = review_stamp.reread(args.message, f"Decision operator/{slug}\nAnswer: {labels['dismiss']}", args.agent)
    except review_stamp.Refused as error:
        raise Failed(f"nothing dismissed, {error}; where no proxy answers, as in a sandbox, hand the card's command over as an operator row") from error
    if proven.get("match") is not True:
        raise Failed(f"nothing dismissed, the hub proves no dismiss answer: {proven.get('reason')}")
    run(shlex.split(dismiss_command(args.repo, args.kind, args.number, args.reason)), None)
    return f"dismissed {ALERT_PAGE.format(repo=args.repo, kind=args.kind, number=args.number)} on operator/{slug}"


def sidetree(clone: str, branch: str, base: str, path: str) -> tuple[dict, bool]:
    """Args:
        clone: the local clone pkgmgr runs in.
        branch: the sidetree branch, sidetree_branch() of the alert.
        base: the ref a new branch starts from.
        path: the absolute, normalized directory it is checked out at.

    Returns:
        (answer, ready): `pkgmgr worktree up --json`'s answer with path,
        branch, origin, hook and warnings, and whether its worktree-init
        hook ran (False after exit HOOK_FAILED with the answer). Failed when
        pkgmgr refuses, fails otherwise, prints no such answer or names
        another branch or path; then nothing is registered or acked.
    """
    argv = ["pkgmgr", "worktree", "up", branch, "--base", base, "--path", path, "--json"]
    done = subprocess.run(argv, cwd=clone, capture_output=True, text=True, check=False)
    if done.returncode not in (0, HOOK_FAILED):
        raise failure(argv, done)
    try:
        made = json.loads(done.stdout)
    except ValueError:
        raise Failed(f"{failure(argv, done) if done.returncode else 'pkgmgr worktree up printed no JSON answer'}; a worktree may stay at {path}") from None
    if not isinstance(made, dict) or not all(isinstance(made.get(key), str) and made[key] for key in ("path", "branch", "origin", "hook")) or not isinstance(made.get("warnings"), list):
        raise Failed(f"pkgmgr worktree up named no path, branch, origin, hook and warnings; a worktree may stay at {path}")
    if (made["path"], made["branch"]) != (path, branch):
        raise Failed(f"pkgmgr worktree up checked {TRACK.masked(made['branch'])} out at {TRACK.masked(made['path'])}, not {branch} at {path}")
    return made, done.returncode == 0


def cmd_fix(args: argparse.Namespace) -> str:
    if not args.evidence.strip():
        raise ValueError("a real alert needs its evidence: the call chain from a shipped path")
    if not os.path.isabs(args.path):
        raise ValueError(f"--path must be an absolute directory, got {args.path!r}")
    made, ready = sidetree(args.dir, sidetree_branch(args.kind, args.number), args.base, os.path.normpath(args.path))
    try:
        register(Alert(args.repo, args.kind, args.number), made, args.evidence.strip(), ready)
    except Failed as error:
        raise Failed(f"{error}; the sidetree stays at {made['path']} and the alert stays unacked; remove that worktree before you run fix again") from None
    if not ready:
        raise Failed(f"{TRACK.masked(made['hook'])} at {made['path']}: the task is registered blocked and the alert stays unacked; once {INIT_HOOK} is repaired, "
                     f"remove that worktree and run fix again: it marks the hook's key result met, sets the task running and acks")
    acked(args.fp, f"real: fixing in sidetree {made['branch']}")
    warned = [f"warning: {TRACK.masked(str(item))}" for item in made["warnings"]]
    return "\n".join([f"sidetree {made['branch']} at {made['path']} ({made['origin']}) for {args.repo}#{args.number}; fix it there to the bar: {BAR}", *warned])


def main() -> int:
    parser = argparse.ArgumentParser(description="Route a security alert: a leaked secret to the operator at once, a real one to its sidetree, a dismiss to a decision card (requirement 209).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("secret")
    p.add_argument("repo")
    p.add_argument("number", type=int)
    p.add_argument("--fp", required=True)
    p = sub.add_parser("fix")
    p.add_argument("repo")
    p.add_argument("kind", choices=list(FIXED))
    p.add_argument("number", type=int)
    p.add_argument("--fp", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--path", required=True)
    for name, required in (("dismiss-card", ("--fp", "--dir")), ("dismiss", ("--message", "--agent"))):
        p = sub.add_parser(name)
        p.add_argument("repo")
        p.add_argument("kind", choices=list(KINDS))
        p.add_argument("number", type=int)
        for flag in (*(f"--{word.replace('_', '-')}" for word in ASKED), *required):
            p.add_argument(flag, required=True)
    sub.choices["dismiss-card"].add_argument("--recommend", choices=("keep", "dismiss"))
    sub.choices["dismiss-card"].add_argument("--session")
    args = parser.parse_args()
    if not TEND.REPO.fullmatch(args.repo):
        parser.error(f"{args.repo!r} is no owner/repo")
    try:
        print({"secret": cmd_secret, "fix": cmd_fix, "dismiss-card": cmd_dismiss_card, "dismiss": cmd_dismiss}[args.cmd](args))
    except ValueError as error:
        parser.error(str(error))
    except Failed as error:
        print(f"tend-security: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
