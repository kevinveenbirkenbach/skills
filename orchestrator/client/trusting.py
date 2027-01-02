from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import committing
import imageparts
import imagesides
import staged_diff
from hub_api import GUARD, SLACK, base_url, load
from passkey import attested, b64decode
from signing import ALGORITHMS, ID, Refused, ask_digest, origin_of, part_digest
from staged_tree import RESOLUTION, commit_message, compared
from verifier import pin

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


def fetch(port: int, path: str) -> dict:
    request = urllib.request.Request(f"{base_url(port)}{path}", headers=GUARD)
    try:
        data = load(request, SLACK)
    except (OSError, ValueError) as error:
        raise Refused(f"no answer from the Orchestrator: {error}") from error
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


def review_body(arguments: dict) -> bytes:
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "review_request", "arguments": arguments}}
    return json.dumps(call, ensure_ascii=False).encode("utf-8")


def with_images(cwd: Path, parents: str, view: str, arguments: dict) -> dict:
    """Args:
        parents, view: as reviewed_diff() takes them.
        arguments: the review with its tree, diff and whole files.

    Returns:
        arguments with the changed pictures that fit, none for RESOLUTION,
        whose old side is an automatic merge and no file of a commit.
    """
    if view == RESOLUTION:
        return arguments
    images = imagesides.changed_images(cwd, arguments["tree"], compared(parents, view), arguments["diff"], arguments["files"])
    return imageparts.pictured(arguments, images, len(review_body(arguments)))


def requested_message(args: argparse.Namespace, cwd: Path, commit: str) -> str:
    """Returns:
        The commit message a review request names: the one the existing
        commit records, or the --message file's text, stripped; Refused
        for both or neither.
    """
    if bool(commit) == bool(args.message):
        raise Refused("name the commit message with --message, or with --commit the commit that records it, never both")
    if commit:
        return commit_message(cwd, commit)
    try:
        return args.message.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise Refused(f"the review cannot be prepared: {error}") from error
