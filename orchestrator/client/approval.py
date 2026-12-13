#!/usr/bin/env python3
"""Args:
    pin --port <port> --approvers <file> --credential <blob>: pins the passkey
        that the Orchestrator settings panel registered (the blob it shows) in
        <file>, written with mode 0600. Run it on the host, outside every
        sandbox, e.g. --approvers ~/.config/kvb-orchestrator/approvers.json.
    verify --port <port> --approvers <file> --replay <file> --review <id>
        --gate <pass|fail> [--record <file>]: run in the
        worktree right before the commit; fetches the review's signature
        from the Orchestrator on 127.0.0.1:<port>, or reads it from <file>,
        the JSON object the MCP tool review_wait or review_status answered,
        where a sandbox blocks that port; checks it against the repository,
        worktree, branch and the tree git write-tree prints, as this process
        sees them, and against signing.review_digest() of the diff, sealed
        patches and whole files of that tree (staged_diff.tree_review,
        masked per the pinned MEDUSA rules, staged_diff.rules_root()) with
        the review's salt and the rules_digest() of those rules, which the
        operator's signature binds, an approval and never a rule; --approvers
        must lie under APPROVERS_ROOT and --replay under REPLAY_ROOT, owned by
        this account, writable by nobody else, with no symlink on the way
        (trust_store()), as for commit and tree-commit; a review that
        showed no diff, or whose diff ships a text file without its patch
        (staged_diff.unshown_paths), is refused, and so is every verify and
        request where no MEDUSA secret rule loads (masking_rules). The
        digest also binds the review's commit message.
    commit: verify's options; verify, then record the commit itself
        (committing.commit_tree): the commit object of the verified tree on
        the signed parent, with the review's signed commit message, built
        from the GLOBAL git config only and moved onto the signed branch
        only while it still names that parent (compare and swap), so no
        index, HEAD or repository config change after the check reaches
        the commit. No hook runs. Commit rows run this instead of verify
        and git commit. The new commit goes into committing.LEDGER with the
        review id.
    tree-commit --dir <dir> --tree <id> --parent <id|""> --branch <name>
        --message <base64> --ask <id> --command <base64> --cwd <dir>
        --session <id> --salt <hex> --proof <base64> --port <port>
        --approvers <file> --replay <file>: what a granted commit ask runs
        in place of the agent's git commit, and only that
        (permission_hook.reviewed_commit): commit_pinned() checks the
        signed ask against exactly this tree, parent and branch, takes the
        message from the signed command, or from the -F file it names under
        the digest that binds the message, and --dir as its worktree root,
        consumes the approval, never a rule, then writes the commit object
        of the pinned tree, as commit builds it, recorded in
        committing.LEDGER as an ask's.
    push --worktree <dir> --sha <id> --tree <id> --url <url> --branch
        <name> --expected <id> [--new]: the push row; pushing.push() of the
        gated commit to the literal URL the row names, never through a
        remote of the worktree, only when the remote advertises --expected
        (the branch's head, or with --new another ref's head) and every
        commit after it is a ledger commit of this branch and repository
        the global signing setup verifies, with --force-with-lease on
        --expected (absent with --new).
    request --port <port> --title <subject> --page <file> --notes <file>
        --message <file> --gate <pass|fail> --score <line> --agent <name>:
        run in the worktree; asks the operator to approve the staged tree,
        with the repository, worktree, branch and tree as git prints them
        here, the notes file's text and the commit message file's text
        (each refused past NOTES_LIMIT characters, an empty message too),
        and the diff of the tree git write-tree prints against the commit
        the branch names, sent as the parent the digest binds
        (staged_diff.commit_tree_review, secrets masked per the pinned MEDUSA rules
        of the pipx install, whose rules_digest() it names) with the sealed clear
        patches of its masked files apart, and the masked whole files of
        staged_diff.collected for the File mode, and a salt of SALT_BYTES
        random bytes for signing.part_digest(); without the files, naming
        their digest instead, then without diff and sealed, when the body
        would pass DIFF_BODY_LIMIT. CLAUDE_CODE_SESSION_ID, when set, goes
        along as agent_session, so the --row the approval adds stores that
        session and its outcome reaches it. It never posts: the review_request
        goes to a file (mcp_proxy.prepared()) that the agent named --agent
        sends with its MCP tool call_prepared, signed by its session key
        (325); the hub refuses it from any other session. --port is unused.
    withdraw --port <port> --review <id> --reason <text> [--token-file <file>]:
        pulls back the agent's own review while it is pending (245); the
        token is the withdraw_token request printed, read from the file or,
        without one, from the first line of standard input, never from an
        argument; the reason is the one line the operator sees.

Returns:
    pin: exit code 0 and the pinned credential on stdout; 1 and the reason
        on stderr when the blob is no valid registration.
    request: exit code 0 and {"call", "path", "sha256"} of the prepared
        review_request on stdout, whose call_prepared answer is the hub's
        {"id", "status", "url", "withdraw_token"}; 1 and the reason on
        stderr.
    withdraw: exit code 0 and the review's state, now withdrawn, on stdout;
        1 and the hub's refusal on stderr: 403 for a wrong token, 409 with
        the state of a review no longer pending, 400 for a bad reason.
    verify: exit code 0 when a pinned key signed this exact commit; 1 and
        the reason on stderr otherwise.
    commit, tree-commit: exit code 0 and the new commit on stdout; 1 and
        the reason on stderr, the branch unchanged.
    push: exit code 0 and what was pushed on stdout; 1 and the reason.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import committing
import pushing
import staged_diff
from hub_api import GUARD, SLACK, base_url, load
from hub_limits import DIFF_BODY_LIMIT, NOTES_LIMIT
from mcp_proxy import prepared
from passkey import attested, b64decode
from permission_hook import SHELL
from signing import (
    ALGORITHMS,
    ID,
    Refused,
    ask_digest,
    ask_item,
    diff_ask_item,
    origin_of,
    part_digest,
    review_digest,
)
from staged_tree import born_head, bound_parents, git, reviewed_diff, staged
from verifier import Trust, check_approved, pin

SALT_BYTES = 32
APPROVERS_ROOT = staged_diff.ACCOUNT_HOME / ".config" / "kvb-orchestrator"
REPLAY_ROOT = staged_diff.ACCOUNT_HOME / ".local" / "state" / "kvb-orchestrator-approvals"
LOOSE = stat.S_IWGRP | stat.S_IWOTH


def trust_store(path: Path, root: Path) -> Path:
    """Args:
        path: an --approvers or --replay file as the command line names it.
        root: APPROVERS_ROOT or REPLAY_ROOT, the only directory it may lie in.

    Returns:
        path made absolute; Refused unless it lies under root with no symlink
        on any component of it (os.path.realpath() names it as given), root
        and every part below it that exists belong to this uid and are
        neither group- nor world-writable, and the file itself, when it
        exists, is a regular file.
    """
    given = Path(os.path.abspath(path))
    if not given.is_relative_to(root) or os.path.realpath(given) != str(given):
        raise Refused(f"{path} is no file under {root} reached without a symlink; a trust store lives only there")
    below = given.relative_to(root).parts
    for part in (root.joinpath(*below[:count]) for count in range(len(below) + 1)):
        try:
            found = part.lstat()
        except FileNotFoundError:
            break
        if found.st_uid != os.getuid() or found.st_mode & LOOSE:
            raise Refused(f"{part} is not owned by this account alone or others may write it, so {path} is no trust store")
    if given.exists() and not given.is_file():
        raise Refused(f"{path} is no regular file")
    return given


def pinned_trust(approvers: Path, replay: Path, port: int) -> Trust:
    """Returns:
        The verifier.Trust of the operator's pinned approvers and a replay
        store, each a trust_store() under its root, so no command line names
        a key the operator never pinned or a fresh store that forgets a used
        approval.
    """
    return Trust(approvers=trust_store(approvers, APPROVERS_ROOT), replay=trust_store(replay, REPLAY_ROOT), origin=origin_of(port))


def fetch(port: int, path: str) -> dict:
    request = urllib.request.Request(f"{base_url(port)}{path}", headers=GUARD)
    try:
        data = load(request, SLACK)
    except (OSError, ValueError) as error:
        raise Refused(f"the Orchestrator did not answer: {error}") from error
    if not isinstance(data, dict):
        raise Refused("the Orchestrator answered no object")
    return data


def recorded(path: Path, review_id: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"the record {path} cannot be read as JSON: {error}") from error
    if not isinstance(data, dict) or data.get("id") != review_id:
        raise Refused(f"the record {path} is not review {review_id}")
    return data


def masking_rules(rules: Path | None) -> str:
    """Args:
        rules: the MEDUSA rules directory, staged_diff.rules_root() outside
            tests.

    Returns:
        staged_diff.rules_digest() of the rules; Refused when no secret
        rule pattern loads from them, so no review ships every file
        withheld.
    """
    if not staged_diff.any_pattern(staged_diff.secret_rules(rules)):
        raise Refused(f"no MEDUSA secret rule loads from {rules}; install MEDUSA, a review never ships every file withheld")
    return staged_diff.rules_digest(rules)


def verify_commit(args: argparse.Namespace, rules: Path | None) -> str:
    item, _, _ = verified(args, rules)
    return f"verified: the operator signed review {args.review}, tree {item['tree']} on {item['branch']} in {item['worktree']}"


def commit_reviewed(args: argparse.Namespace, rules: Path | None, config: Callable[[str], str], ledger: Path) -> str:
    """Args:
        config: as committing.commit_tree() takes it.
        ledger: as committing.record_commit() takes it.

    Returns:
        What approval.py commit did: after verified(), committing.commit_tree()
        of exactly the verified tree on the parents the signature binds (a
        merge keeps every MERGE_HEAD commit as a parent, and git merge --quit
        then ends the merge), with the signed commit message, onto the signed
        branch only while that branch still names the first parent, recorded
        in the ledger; the index stays as it is and is named when it no
        longer holds the verified tree. Refused otherwise.
    """
    item, review, parents = verified(args, rules)
    message = review.get("message", "")
    if not message.strip():
        raise Refused("the review names no commit message; request a new review with --message")
    cwd = Path.cwd()
    commit = committing.commit_tree(cwd, item["tree"], parents, item["branch"], message, config, time.time())
    committing.record_commit(ledger, commit, item["tree"], parents, item["branch"], committing.repository(cwd), f"review {args.review}")
    quit_note = ""
    if " " in parents:
        try:
            git(cwd, ["merge", "--quit"])
        except Refused as error:
            quit_note = f"; MERGE_HEAD stays, run git merge --quit: {error}"
    index = git(cwd, ["write-tree"])
    left = "" if index == item["tree"] else f"; the index moved to tree {index} after verify and stays as it is"
    return f"committed {commit}: tree {item['tree']} on {item['branch']} after {parents or 'no commit'}{left}{quit_note}"


def pinned_review(args: argparse.Namespace, parts: tuple, rules: Path | None, config: Callable[[str], str]) -> tuple[Path, str, str]:
    """Args:
        args: tree-commit's options (commit_pinned()).
        parts: staged_diff.commit_parts() of the signed command.

    Returns:
        The worktree root the signed command commits in, the message it
        names (committing.message_of()) and signing.ask_digest() of the
        pinned tree's review against the pinned parent there, as the hook
        built it, binding that message for a -F file; Refused when one
        cannot be read.
    """
    try:
        top = staged_diff.toplevel(parts[0])
        diff, sealed, files = staged_diff.commit_tree_review(top, args.tree, [args.parent] if args.parent else [], rules)
        message = committing.message_of(parts[1], parts[2], parts[3], config)
    except (OSError, ValueError, subprocess.SubprocessError, staged_diff.DiffError) as error:
        raise Refused(f"the pinned tree or the signed message cannot be read: {error}") from error
    bound = {"sealed_sha256": part_digest(sealed, args.salt), "files_sha256": part_digest(files, args.salt), "rules_sha256": staged_diff.rules_digest(rules), "parent": args.parent, "branch": args.branch,
             "message": message if parts[4] else ""}
    return top, message, ask_digest(diff, bound)


def commit_pinned(args: argparse.Namespace, rules: Path | None, config: Callable[[str], str], ledger: Path) -> str:
    """Args:
        args: tree-commit's options as permission_hook.reviewed_commit()
            writes them after the operator granted the commit ask they pin:
            --dir, --tree, --parent, --branch, --message (base64 of UTF-8),
            and the signed ask: --ask, --command (base64 of UTF-8), --cwd,
            --session, --salt, --proof (base64 of its JSON), --port,
            --approvers and --replay, this step's own replay store.
        rules: the MEDUSA rules directory the hook masked the ask's diff
            with, staged_diff.rules_root() outside tests.
        config: as committing.commit_tree() takes it.
        ledger: as committing.record_commit() takes it.

    Returns:
        What committing.commit_tree() committed, recorded in the ledger,
        only once verifier.check_approved() finds that a pinned key signed
        an approval, never a rule, of this ask over signing.ask_digest() of
        exactly this tree against this parent, landing on this branch, as
        the hook built it, in the worktree root that command commits in,
        and consumed it in the replay store; the message is the one the
        signed command names (staged_diff.commit_parts(),
        committing.message_of()), which that digest binds too when the
        signed command reads it from a -F file, so a file that reads
        otherwise now than when the operator saw it refuses before the
        approval is consumed. Refused otherwise, before anything is
        written, a replay store that cannot be written and an approvers
        file or replay store that is no trust_store() under its root
        (pinned_trust()) and a replay store other than REPLAY_ROOT /
        committing.TREE_REPLAY included; a --dir
        other than that root or a --message other than that message is
        refused only after the approval is consumed, so no row or agent
        commits a tree, parent, branch, message or repository nobody
        granted, and such a run leaves no proof to use again.
    """
    try:
        sent, command = (base64.b64decode(value, validate=True).decode("utf-8") for value in (args.message, args.command))
        proof = json.loads(base64.b64decode(args.proof, validate=True))
    except (ValueError, RecursionError) as error:
        raise Refused("the commit message, the command or the proof is no base64 of UTF-8 or JSON") from error
    parts = staged_diff.commit_parts(command, args.cwd)
    if parts is None:
        raise Refused("the signed command is no git commit -m or -F of the staged index, or its -F file cannot be read")
    top, message, digest = pinned_review(args, parts, rules, config)
    item = diff_ask_item(ask_item(args.ask, SHELL, command, args.cwd, args.session), digest)
    trust = pinned_trust(Path(args.approvers), Path(args.replay), int(args.port))
    if trust.replay != REPLAY_ROOT / committing.TREE_REPLAY:
        raise Refused(f"--replay {args.replay} is not {REPLAY_ROOT / committing.TREE_REPLAY}, the one trust store that remembers used tree-commit grants")
    try:
        check_approved(proof, item, "", trust, time.time())
    except OSError as error:
        raise Refused(f"the replay store {args.replay} cannot consume the grant, so nothing is committed: {error}") from error
    if Path(args.dir) != top:
        raise Refused(f"--dir {args.dir} is not {top}, the worktree root the signed command commits in; the grant is used up")
    if not message or message != sent:
        raise Refused("--message is not the commit message the signed command names; the grant is used up")
    commit = committing.commit_tree(top, args.tree, args.parent, args.branch, message, config, time.time())
    committing.record_commit(ledger, commit, args.tree, args.parent, args.branch, committing.repository(top), "ask")
    return f"committed {commit}: tree {args.tree} on {args.branch} after {args.parent or 'no commit'}"


def verified(args: argparse.Namespace, rules: Path | None) -> tuple[dict, dict, str]:
    """Returns:
        (item, review, parents): the signed review item of the staged tree,
        the review as the hub or the record gives it, and bound_parents() of
        the commit its branch named when the check began, the parents the
        review digest binds ("" on a branch with no commit yet, which
        update-ref then requires to stay so); the diff is drawn against the
        first one; Refused unless a pinned key signed an
        approval, never a rule (verifier.check_approved()), of exactly
        this staged tree, its diff against that parent, the parent and the
        commit message, checked against the pinned_trust() of --approvers
        and --replay.
    """
    review = recorded(args.record, args.review) if args.record else fetch(args.port, f"/api/reviews/{args.review}")
    if review.get("status") != "approved":
        raise Refused(f"the review is {review.get('status')}, not approved")
    cwd = Path.cwd()
    head = born_head(cwd)
    shown = review.get("diff_sha256", "")
    item = staged(cwd, args.review, shown)
    if review.get("tree") != item["tree"]:
        raise Refused(f"the staged tree {item['tree']} is not the reviewed tree {review.get('tree')}; stage exactly the reviewed tree here")
    parents = bound_parents(cwd, head)
    if review.get("parent", "") != parents:
        raise Refused(f"the branch or the merge moved to {parents or 'no commit'} since the review showed parents {review.get('parent') or 'none'}; request a new review")
    if not shown:
        raise Refused("the operator was shown no diff of this review; request a new review")
    rules_sha256 = masking_rules(rules)
    if staged_diff.fresh_rules(rules) != staged_diff.secret_rules(rules):
        raise Refused(f"the cached MEDUSA rules in {staged_diff.CACHE} differ from the rule files; delete the cache and verify again")
    diff, sealed, files = reviewed_diff(cwd, item["tree"], head, rules)
    if review_digest(diff, sealed, files, review.get("salt", ""), rules_sha256, review.get("message", ""), parents) != shown:
        raise Refused(f"the staged diff of tree {item['tree']} is not the diff the operator was shown; request a new review")
    unshown = staged_diff.unshown_paths(diff)
    if unshown:
        raise Refused(f"Diff too large to review: split the commit; {len(unshown)} files shipped no patch, first {unshown[0]}")
    check_approved(review.get("proof"), item, args.gate, pinned_trust(args.approvers, args.replay, args.port), time.time())
    return item, review, parents


def review_body(arguments: dict) -> bytes:
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "review_request", "arguments": arguments}}
    return json.dumps(call, ensure_ascii=False).encode("utf-8")


def request_review(args: argparse.Namespace, rules: Path | None) -> str:
    cwd = Path.cwd()
    head = born_head(cwd)
    item = staged(cwd, "0" * 16, "")
    rules_sha256 = masking_rules(rules)
    try:
        notes = args.notes.read_text(encoding="utf-8")
        message = args.message.read_text(encoding="utf-8").strip()
        row = json.loads(args.row.read_text(encoding="utf-8")) if args.row else None
    except (OSError, ValueError) as error:
        raise Refused(f"the review cannot be prepared: {error}") from error
    diff, sealed, files = reviewed_diff(cwd, item["tree"], head, rules)
    for name, text in (("notes", notes), ("message", message)):
        if len(text) > NOTES_LIMIT:
            raise Refused(f"the {name} hold {len(text)} characters, the hub takes at most {NOTES_LIMIT}")
    if not message:
        raise Refused("the commit message file is empty")
    salt = secrets.token_hex(SALT_BYTES)
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    arguments = {key: item[key] for key in ("repo", "worktree", "branch", "tree")}
    arguments.update(title=args.title, page=str(args.page), notes=notes, message=message, parent=bound_parents(cwd, head), gate=args.gate, score=args.score, agent=args.agent, salt=salt, rules_sha256=rules_sha256, **({"agent_session": session} if session else {}), **({"row": row} if row is not None else {}))
    body = review_body({**arguments, "diff": diff, "sealed": sealed, "files": files})
    if len(body) > DIFF_BODY_LIMIT:
        print(f"approval: the review goes without its whole files, its {len(body)} bytes pass the hub's {DIFF_BODY_LIMIT}", file=sys.stderr)
        body = review_body({**arguments, "diff": diff, "sealed": sealed, "files_sha256": part_digest(files, salt)})
    if len(body) > DIFF_BODY_LIMIT:
        print(f"approval: the review goes without its diff, its {len(body)} bytes pass the hub's {DIFF_BODY_LIMIT}", file=sys.stderr)
        body = review_body(arguments)
    return json.dumps(prepared(body))


def withdraw_review(args: argparse.Namespace) -> str:
    token = (args.token_file.read_text(encoding="utf-8") if args.token_file else sys.stdin.readline()).strip()
    body = json.dumps({"token": token, "reason": args.reason}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(f"{base_url(args.port)}/api/reviews/{args.review}/withdraw", data=body, headers={**GUARD, "Content-Type": "application/json"}, method="POST")
    try:
        answer = load(request, SLACK)
    except urllib.error.HTTPError as error:
        raise Refused(f"the Orchestrator answered {error.code}: {error.read().decode('utf-8', 'replace').strip()[:500]}") from error
    except (OSError, ValueError) as error:
        raise Refused(f"the Orchestrator gave no answer: {error}") from error
    return json.dumps(answer)


def pin_credential(args: argparse.Namespace) -> str:
    try:
        credential = json.loads(b64decode(args.credential, "credential"))
    except (ValueError, RecursionError) as error:
        raise Refused("the credential blob is no JSON") from error
    entry = attested(credential, origin_of(args.port))
    entries = pin(args.approvers, entry, time.time())
    return f"pinned {entry['id']} ({ALGORITHMS[entry['alg']]}) in {args.approvers}; {len(entries)} key(s) pinned"


def review_id(text: str) -> str:
    if not ID.fullmatch(text):
        raise argparse.ArgumentTypeError("a review id is 16 hex digits")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(prog="approval")
    commands = parser.add_subparsers(dest="action", required=True)
    pinning = commands.add_parser("pin")
    checking = [commands.add_parser("verify"), commands.add_parser("commit")]
    for sub in (pinning, *checking):
        sub.add_argument("--port", type=int, required=True)
        sub.add_argument("--approvers", type=Path, required=True)
    pinning.add_argument("--credential", required=True)
    for sub in checking:
        sub.add_argument("--replay", type=Path, required=True)
        sub.add_argument("--review", type=review_id, required=True)
        sub.add_argument("--gate", choices=("pass", "fail"), required=True)
        sub.add_argument("--record", type=Path)
    requesting = commands.add_parser("request")
    requesting.add_argument("--port", type=int, required=True)
    for name in ("--title", "--score", "--agent"):
        requesting.add_argument(name, required=True)
    requesting.add_argument("--page", type=Path, required=True)
    requesting.add_argument("--notes", type=Path, required=True)
    requesting.add_argument("--message", type=Path, required=True)
    requesting.add_argument("--gate", choices=("pass", "fail"), required=True)
    requesting.add_argument("--row", type=Path)
    withdrawing = commands.add_parser("withdraw", allow_abbrev=False)
    withdrawing.add_argument("--port", type=int, required=True)
    withdrawing.add_argument("--review", type=review_id, required=True)
    withdrawing.add_argument("--reason", required=True)
    withdrawing.add_argument("--token-file", type=Path)
    committing_tree = commands.add_parser("tree-commit")
    for name in ("--tree", "--parent", "--branch", "--message", "--ask", "--command", "--cwd", "--session", "--salt", "--proof"):
        committing_tree.add_argument(name, required=True)
    committing_tree.add_argument("--port", type=int, required=True)
    for name in ("--dir", "--approvers", "--replay"):
        committing_tree.add_argument(name, type=Path, required=True)
    pushing_commit = commands.add_parser("push")
    for name in ("--sha", "--tree", "--url", "--branch", "--expected"):
        pushing_commit.add_argument(name, required=True)
    pushing_commit.add_argument("--new", action="store_true")
    pushing_commit.add_argument("--worktree", type=Path, required=True)
    args = parser.parse_args()
    steps = {"verify": verify_commit, "commit": lambda found, rules: commit_reviewed(found, rules, committing.global_config(), committing.LEDGER), "request": request_review}
    direct = {"pin": pin_credential, "withdraw": withdraw_review, "tree-commit": lambda found: commit_pinned(found, staged_diff.rules_root(), committing.global_config(), committing.LEDGER),
              "push": lambda found: pushing.push(found.worktree, found.sha, found.tree, found.url, found.branch, found.expected, found.new, pushing.PROTOCOLS, committing.global_config(), committing.LEDGER)}
    run = direct.get(args.action) or (lambda found: steps[args.action](found, staged_diff.rules_root()))
    try:
        print(run(args))
    except (Refused, OSError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
