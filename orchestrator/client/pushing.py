"""Args:
    worktree: the worktree whose repository holds the commit.
    sha: the full id of the commit to push, the one the gate ran on.
    tree: the gated tree, which sha must record.
    url: the literal remote URL the operator's row names and the card shows.
    branch: the remote branch, without refs/heads/.
    expected: the full id of the commit the remote branch names now, the
        lease; for a new branch, a commit the remote advertises as the head
        of one of its refs/heads/ branches or as its HEAD, or an ancestor of
        the commit its HEAD names, which the pushed line starts from.
    new: True when the remote branch does not exist yet; the lease then
        expects it absent.
    protocols: the transports the push may use, PROTOCOLS outside tests.
    config: the value of one key of the operator's GLOBAL git config,
        committing.global_config() outside tests.
    ledger: committing.LEDGER outside tests.

Returns:
    push(): what it pushed; sha's objects reach a fresh bare repository in a
        temporary directory through an alternates file, never by running a
        git command that reads the worktree's config past rev-parse, and that
        repository pushes sha:refs/heads/<branch> to url under
        staged_diff.SAFE and FIXED_ENV (no global or system config, so no
        insteadOf rewrites url) with only the listed protocols (a URL of
        another scheme is refused before git starts), ssh as plain ssh, no
        credential helper, no terminal prompt, no push signing, no hook, and
        --force-with-lease on expected. Only when the remote, read with git
        ls-remote from that bare repository, advertises expected as the
        branch's head (with new: the branch is absent and expected is the
        head of another advertised branch or HEAD, or an ancestor of the
        HEAD commit fetched into that bare repository, so the remote holds
        its whole history), expected is an ancestor of sha, every commit of
        expected..sha has exactly one parent, the one before it, approval.py
        recorded it with that tree and parent, for this branch and the
        worktree's repository (committing.recorded_commits(),
        committing.repository()), and its signature verifies under the global
        signing setup (verified_signature()).
    Refused (signing.Refused) for anything else.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import committing
import staged_diff
from signing import Refused

PROTOCOLS = ("ssh",)
PUSH_TIMEOUT = 600
PASSED = ("SSH_AUTH_SOCK",)
GOOD_SSH = 'Good "git" signature for '
VALIDSIG = re.compile(r"^\[GNUPG:\] VALIDSIG ([0-9A-F]+) .* ([0-9A-F]+)$", re.MULTILINE)
GOODSIG = "[GNUPG:] GOODSIG "
KEY_ID = re.compile(r"(?:0x)?([0-9A-Fa-f]{8,40})!?")


@dataclass(frozen=True, slots=True)
class Push:
    """Args:
        The arguments of the module, in the order push() takes them.
    """

    worktree: Path
    sha: str
    tree: str
    url: str
    branch: str
    expected: str
    new: bool
    protocols: tuple[str, ...]
    config: Callable[[str], str]
    ledger: Path


def pushed_config(protocols: tuple[str, ...]) -> list[str]:
    allowed = [part for name in protocols for part in ("-c", f"protocol.{name}.allow=always")]
    return ["-c", "protocol.allow=never", *allowed, "-c", "core.sshCommand=ssh", "-c", "credential.helper=", "-c", "push.gpgSign=false"]


def passed_env() -> dict[str, str]:
    return {key: os.environ[key] for key in PASSED if key in os.environ}


def run(cwd: Path, args: list[str], data: bytes | None) -> str:
    env = {**staged_diff.git_env(), **passed_env(), "GIT_TERMINAL_PROMPT": "0"}
    try:
        done = subprocess.run([*staged_diff.SAFE, *args], cwd=cwd, input=data, capture_output=True, timeout=PUSH_TIMEOUT, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"git {args[0]} failed to start: {error}") from error
    if done.returncode != 0:
        raise Refused(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "surrogateescape").strip()


def account_path(value: str) -> str:
    return str(staged_diff.ACCOUNT_HOME / value[2:]) if value.startswith("~/") else value


def signer_settings(config: Callable[[str], str]) -> list[str]:
    """Returns:
        The -c options git verify-commit checks a signature with: the
        global gpg.format and its program, for ssh the global
        gpg.ssh.allowedSignersFile; Refused for another format or ssh
        without allowed signers.
    """
    kind = config("gpg.format") or "openpgp"
    if kind == "openpgp":
        return ["-c", "gpg.format=openpgp", "-c", f"gpg.program={config('gpg.openpgp.program') or config('gpg.program') or 'gpg'}"]
    allowed = config("gpg.ssh.allowedSignersFile")
    if kind != "ssh" or not allowed:
        raise Refused(f"gpg.format {kind} with allowed signers {allowed or 'unset'} cannot verify a reviewed commit; set gpg.ssh.allowedSignersFile for ssh")
    return ["-c", "gpg.format=ssh", "-c", f"gpg.ssh.program={config('gpg.ssh.program') or 'ssh-keygen'}", "-c", f"gpg.ssh.allowedSignersFile={account_path(allowed)}"]


def signed_by(said: str, key: str) -> bool:
    """Args:
        said: what git verify-commit --raw printed.
        key: a key id, hexadecimal digits only.

    Returns:
        Whether a VALIDSIG line of said names a fingerprint ending with key.
    """
    return any(found.upper().endswith(key.upper()) for match in VALIDSIG.finditer(said) for found in match.groups())


def verified_signature(bare: Path, commit: str, config: Callable[[str], str]) -> None:
    """Raises:
        Refused unless git verify-commit, run with signer_settings() only and
        the account's HOME and default keyring, finds a good signature on
        commit: for ssh one by a principal of the allowed signers; for
        openpgp a GOODSIG whose VALIDSIG fingerprint ends with the global
        user.signingkey when that is a key id.
    """
    env = {**staged_diff.git_env(), "HOME": str(staged_diff.ACCOUNT_HOME), **passed_env()}
    try:
        done = subprocess.run([*staged_diff.SAFE, *signer_settings(config), "verify-commit", "--raw", commit], cwd=bare, capture_output=True, timeout=PUSH_TIMEOUT, check=False, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"the signature of {commit} cannot be checked: {error}") from error
    said = (done.stdout + done.stderr).decode("utf-8", "replace")
    if done.returncode != 0 or not (GOOD_SSH in said or GOODSIG in said):
        raise Refused(f"commit {commit} carries no signature the operator's global signing setup verifies")
    key = KEY_ID.fullmatch(config("user.signingkey").strip())
    if GOODSIG in said and key and not signed_by(said, key.group(1)):
        raise Refused(f"commit {commit} is signed by another key than the global user.signingkey")


def advertised(bare: Path, url: str, protocols: tuple[str, ...]) -> dict[str, str]:
    """Returns:
        Every ref url advertises and the object id it names, as git
        ls-remote run in the neutral bare repository under pushed_config()
        lists them.
    """
    listed = run(bare, [*pushed_config(protocols), "ls-remote", url], None)
    return {ref: oid for oid, _, ref in (line.partition("\t") for line in listed.splitlines())}


def default_holds(bare: Path, url: str, protocols: tuple[str, ...], head: str, expected: str) -> bool:
    """Args:
        head: the commit the remote's HEAD names in advertised(), "" for none.

    Returns:
        Whether expected is an ancestor of head, after head is fetched from
        url into the neutral bare repository; Refused when the fetched HEAD
        is no longer head.
    """
    if not head:
        return False
    run(bare, [*pushed_config(protocols), "fetch", "--no-tags", "-q", url, "HEAD"], None)
    if run(bare, ["rev-parse", "--verify", "FETCH_HEAD^{commit}"], None) != head:
        raise Refused("the remote's HEAD moved while it was read; run the row again")
    try:
        run(bare, ["merge-base", "--is-ancestor", expected, head], None)
    except Refused:
        return False
    return True


def branch_heads(found: dict[str, str]) -> set[str]:
    return {oid for name, oid in found.items() if name == "HEAD" or name.startswith("refs/heads/")}


def leased(found: dict[str, str], branch: str, expected: str, new: bool, held: Callable[[str], bool]) -> None:
    """Args:
        found: advertised() of the remote.
        held: default_holds() bound to the push, called with the remote's HEAD.

    Raises:
        Refused unless the remote's branch names expected, or with new the
        branch is absent and expected is what another refs/heads/ branch
        or the remote's HEAD names, or an ancestor of the remote's HEAD; a
        pull request, merge request or tag ref is no branch the remote's
        own history holds.
    """
    ref = f"refs/heads/{branch}"
    if new and ref in found:
        raise Refused(f"the remote already has {ref} at {found[ref]}; push without --new and name that head as --expected")
    if new and expected not in branch_heads(found) and not held(found.get("HEAD", "")):
        raise Refused(f"--expected {expected} is no head the remote advertises for a branch and no ancestor of its HEAD; a new branch starts from a commit the remote's history holds")
    if not new and found.get(ref) != expected:
        raise Refused(f"the remote's {ref} names {found.get(ref) or 'nothing'}, not --expected {expected}")


def first_parent_line(bare: Path, expected: str, sha: str) -> list[list[str]]:
    """Returns:
        [commit, *parents] of each first-parent commit of expected..sha,
        oldest first; Refused unless expected is an ancestor of sha and
        there is one.
    """
    try:
        run(bare, ["merge-base", "--is-ancestor", expected, sha], None)
    except Refused as error:
        raise Refused(f"{expected} is no ancestor of {sha} here; fetch the remote branch and name its head as --expected") from error
    line = [entry.split() for entry in run(bare, ["rev-list", "--reverse", "--first-parent", "--parents", f"{expected}..{sha}"], None).splitlines()]
    if not line:
        raise Refused(f"{sha} adds nothing to {expected}")
    return line


def reviewed_line(bare: Path, order: Push, repo: str) -> list[str]:
    """Args:
        repo: committing.repository() of the worktree, which every ledger
            entry of the line must name beside the branch pushed.

    Returns:
        The first-parent commits of expected..sha, oldest first; Refused
        unless expected is an ancestor of sha and each is a hub-approved
        reviewed commit: its first parent the commit before it, all its
        parents as the ledger records them, with its tree, that
        branch and repository, and signed (verified_signature()). The
        second parent of a merge is not walked here: what it brings was
        reviewed by the merge's own card, against its first parent, or in
        the resolution view only when approval.py found that parent's side
        closed under review (staged_tree.reviewed_view()).
    """
    line = first_parent_line(bare, order.expected, order.sha)
    known, before = committing.recorded_commits(order.ledger), order.expected
    for commit, *parents in line:
        entry = known.get(commit, {})
        if parents[:1] != [before] or entry.get("parent") != " ".join(parents) or entry.get("tree") != run(bare, ["rev-parse", "--verify", f"{commit}^{{tree}}"], None):
            raise Refused(f"commit {commit} is no hub-approved reviewed commit on {before}; only commits approval.py commit, tree-commit or record recorded are pushed")
        if (entry.get("branch"), entry.get("repo")) != (order.branch, repo):
            raise Refused(f"commit {commit} was recorded for branch {entry.get('branch')} of {entry.get('repo') or 'no repository'}, not for {order.branch} of {repo}")
        verified_signature(bare, commit, order.config)
        before = commit
    return [commit for commit, *_ in line]


def push(*asked: "*tuple[Path, str, str, str, str, str, bool, tuple[str, ...], Callable[[str], str], Path]") -> str:
    """Args:
        asked: the fields of Push in their order, by position only.
    """
    order = Push(*asked)
    if not all(staged_diff.OBJECT_ID.fullmatch(oid) for oid in (order.sha, order.tree, order.expected)):
        raise Refused("the commit, the tree and the expected remote head must be full object ids")
    if not order.url or order.url.startswith("-") or "::" in order.url:
        raise Refused(f"{order.url!r} is no remote URL")
    scheme, _, rest = order.url.partition("://")
    if rest and scheme not in order.protocols:
        raise Refused(f"a {scheme} URL cannot push here: no credential helper runs and git may not prompt; use the ssh URL (git@host:owner/repo.git)")
    repo = committing.repository(order.worktree)
    with tempfile.TemporaryDirectory(prefix="kvb-push-") as scratch:
        bare = Path(scratch)
        run(bare, ["init", "--bare", "-q", "."], None)
        (bare / "objects" / "info" / "alternates").write_text(f"{Path(repo) / 'objects'}\n", encoding="utf-8")
        run(bare, ["check-ref-format", f"refs/heads/{order.branch}"], None)
        if run(bare, ["rev-parse", "--verify", f"{order.sha}^{{tree}}"], None) != order.tree:
            raise Refused(f"commit {order.sha} does not record the gated tree {order.tree}")
        leased(advertised(bare, order.url, order.protocols), order.branch, order.expected, order.new, lambda head: default_holds(bare, order.url, order.protocols, head, order.expected))
        line = reviewed_line(bare, order, repo)
        lease = f"--force-with-lease=refs/heads/{order.branch}:{'' if order.new else order.expected}"
        run(bare, [*pushed_config(order.protocols), "push", "--no-verify", lease, order.url, f"{order.sha}:refs/heads/{order.branch}"], None)
    return f"pushed {order.sha} (tree {order.tree}, {len(line)} reviewed commits after {order.expected}) to {order.url} as refs/heads/{order.branch}"
