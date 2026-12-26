"""Args:
    config: the value of one key of the operator's GLOBAL git config, "" for
        none; global_config() outside tests.
    cwd: a directory of the worktree whose repository gets the commit.
    tree, parent: full object ids; parent "" for a branch with no commit yet,
        else the first parent, then each merged commit, space-joined.
    branch: the branch the operator's signature names, without refs/heads/.
    message: the commit message as signed, without an encoding header.
    now: the commit time in seconds since the epoch.

Returns:
    commit_tree(): the id of a commit object built here byte by byte from
        the arguments and the global config only (author and committer
        user.name and user.email, a signature when commit.gpgsign or
        user.signingkey is set, as gpg.format names it), written with git
        hash-object under staged_diff.SAFE and FIXED_ENV, so no repository
        config key, hook or helper changes a byte, and moved onto
        refs/heads/<branch> itself (update-ref --no-deref) only while that
        ref still names the first parent; a symbolic refs/heads/<branch> is
        refused.
        The signer runs with the account's HOME and default keyring
        (signer_env(): no GNUPGHOME from the caller); an OpenPGP signature
        is verified over the exact payload before the commit is written,
        signed again up to SIGN_ATTEMPTS times, else refused.
    recorded_commits(), record_commit(): the ledger of the commits
        approval.py commit and tree-commit made and approval.py record
        recorded, which approval.py push reads; approved_commit() whether
        it holds one; listed_upstream() whether the operator's allowlist
        beside it names an upstream.
    Refused (signing.Refused) for anything that cannot be built that way.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import gitobjects
import staged_diff
import verifier
from signing import Refused, scratch_root

SIGN_TIMEOUT = 300
TRUE = ("true", "yes", "on", "1")
IDENT = re.compile(r"[^<>\n\0]*[^<>\n\0 ][^<>\n\0]*")
SIGNED = "[GNUPG:] SIG_CREATED "
VERIFIED = "[GNUPG:] GOODSIG "
SIGN_ATTEMPTS = 2
SSH_LITERAL = ("key::", "ssh-", "ecdsa-", "sk-")
SIGNER_ENV = ("GPG_TTY", "SSH_AUTH_SOCK", "LANG")
LEDGER = staged_diff.ACCOUNT_HOME / ".local" / "state" / "kvb-orchestrator-approvals" / "commits.json"
TREE_REPLAY = "tree-commit.json"
UPSTREAMS = "upstreams.json"


def global_settings() -> dict[str, str]:
    """Returns:
        Every key of the operator's global git config (~/.gitconfig and
        ~/.config/git/config of the account, includes followed), the last
        value of a key winning; read outside any repository, with no system
        config and no inherited GIT_ variable.
    """
    env = {"PATH": gitobjects.TRUSTED_PATH, "HOME": str(staged_diff.ACCOUNT_HOME), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_SYSTEM": os.devnull}
    done = subprocess.run([gitobjects.GIT, "config", "--global", "--includes", "--list", "-z"], cwd="/", env=env, capture_output=True, timeout=gitobjects.GIT_TIMEOUT, check=False)
    if done.returncode not in (0, 1):
        raise Refused(f"the global git config cannot be read: {done.stderr.decode('utf-8', 'replace').strip()}")
    found = {}
    for entry in done.stdout.decode("utf-8", "surrogateescape").split("\0"):
        key, _, value = entry.partition("\n")
        if key:
            found[key.lower()] = value
    return found


def global_config() -> Callable[[str], str]:
    settings = global_settings()
    return lambda key: settings.get(key.lower(), "")


def ident(config: Callable[[str], str], when: float) -> str:
    name, email = config("user.name").strip(), config("user.email").strip()
    if not IDENT.fullmatch(name) or not IDENT.fullmatch(email):
        raise Refused("the global git config names no usable user.name and user.email to commit as")
    offset = time.localtime(when).tm_gmtoff
    zone = f"{'-' if offset < 0 else '+'}{abs(offset) // 3600:02d}{abs(offset) % 3600 // 60:02d}"
    return f"{name} <{email}> {int(when)} {zone}"


def signer_env() -> dict[str, str]:
    return {"PATH": gitobjects.TRUSTED_PATH, "HOME": str(staged_diff.ACCOUNT_HOME), **{key: os.environ[key] for key in SIGNER_ENV if key in os.environ}}


def openpgp_run(program: str, args: list[str], payload: bytes) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([program, *args], input=payload, capture_output=True, timeout=SIGN_TIMEOUT, check=False, env=signer_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"{program} failed: {error}") from error


def verified_openpgp(program: str, payload: bytes, signature: bytes) -> bool:
    with tempfile.NamedTemporaryFile(prefix="kvb-commit-sig-", suffix=".asc", dir=scratch_root()) as detached:
        detached.write(signature)
        detached.flush()
        done = openpgp_run(program, ["--status-fd=1", "--verify", detached.name, "-"], payload)
    return done.returncode == 0 and f"\n{VERIFIED}" in "\n" + done.stdout.decode("utf-8", "replace")


def signed_openpgp(payload: bytes, config: Callable[[str], str], key: str) -> bytes:
    program = config("gpg.openpgp.program") or config("gpg.program") or "gpg"
    for _ in range(SIGN_ATTEMPTS):
        done = openpgp_run(program, ["--status-fd=2", "-bsau", key], payload)
        if done.returncode != 0 or f"\n{SIGNED}" not in "\n" + done.stderr.decode("utf-8", "replace"):
            raise Refused(f"{program} did not sign: {done.stderr.decode('utf-8', 'replace').strip()[:500]}")
        if verified_openpgp(program, payload, done.stdout):
            return done.stdout
    raise Refused(f"{program} made {SIGN_ATTEMPTS} signatures that do not verify over the commit; nothing was written, run the row again")


def signed_ssh(payload: bytes, config: Callable[[str], str], key: str) -> bytes:
    program = config("gpg.ssh.program") or "ssh-keygen"
    with tempfile.TemporaryDirectory(prefix="kvb-commit-sign-", dir=scratch_root()) as scratch:
        literal = key.startswith(SSH_LITERAL)
        keyfile = Path(scratch) / "key.pub" if literal else staged_diff.ACCOUNT_HOME / key[2:] if key.startswith("~/") else Path(key)
        if literal:
            keyfile.write_text(key.removeprefix("key::") + "\n", encoding="utf-8")
        body = Path(scratch) / "payload"
        body.write_bytes(payload)
        try:
            done = subprocess.run([program, "-Y", "sign", "-n", "git", "-f", str(keyfile), *(["-U"] if literal else []), str(body)], capture_output=True, timeout=SIGN_TIMEOUT, check=False, env=signer_env(), stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Refused(f"{program} failed: {error}") from error
        signature = body.with_name("payload.sig")
        if done.returncode != 0 or not signature.is_file():
            raise Refused(f"{program} did not sign: {done.stderr.decode('utf-8', 'replace').strip()[:500]}")
        return signature.read_bytes()


def signature(payload: bytes, config: Callable[[str], str]) -> bytes | None:
    key = config("user.signingkey")
    if config("commit.gpgsign").lower() not in TRUE and not key:
        return None
    kind = config("gpg.format") or "openpgp"
    if kind == "openpgp":
        return signed_openpgp(payload, config, key or ident(config, 0).rsplit(" ", 2)[0])
    if kind == "ssh":
        if not key:
            raise Refused("gpg.format is ssh but the global git config names no user.signingkey")
        return signed_ssh(payload, config, key)
    raise Refused(f"gpg.format {kind} is not supported for a reviewed commit")


def cleaned(paragraphs: list[str]) -> str:
    """Returns:
        The -m paragraphs joined by blank lines as git commit's whitespace
        cleanup leaves them: trailing blanks cut, runs of empty lines
        folded, none leading or trailing.
    """
    kept: list[str] = []
    for line in "\n\n".join(paragraphs).split("\n"):
        line = line.rstrip()
        if line or (kept and kept[-1]):
            kept.append(line)
    while kept and not kept[-1]:
        kept.pop()
    return "\n".join(kept) + "\n" if kept else ""


def message_of(paragraphs: list[str], trailers: list[str], signoff: bool, config: Callable[[str], str]) -> str:
    """Returns:
        The commit message git commit -m ... --trailer ... [-s] records:
        cleaned() paragraphs with the trailers git interpret-trailers adds,
        run outside any repository without config, and a Signed-off-by
        trailer of the global identity for signoff.
    """
    message = cleaned(paragraphs)
    added = [*trailers, *([f"Signed-off-by: {ident(config, 0).rsplit(' ', 2)[0]}"] if signoff else [])]
    if not message or not added:
        return message
    env = {"PATH": gitobjects.TRUSTED_PATH, "HOME": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    command = [gitobjects.GIT, "interpret-trailers", *(part for trailer in added for part in ("--trailer", trailer))]
    done = subprocess.run(command, cwd="/", env=env, input=message.encode("utf-8"), capture_output=True, timeout=gitobjects.GIT_TIMEOUT, check=False)
    if done.returncode != 0:
        raise Refused(f"the trailers cannot be added: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8")


def commit_bytes(tree: str, parent: str, message: str, config: Callable[[str], str], now: float) -> bytes:
    if not message.strip() or "\0" in message:
        raise Refused("the commit message is empty or holds a NUL")
    who = ident(config, now)
    head = "".join([f"tree {tree}\n", *(f"parent {one}\n" for one in parent.split()), f"author {who}\n", f"committer {who}\n"]).encode("utf-8")
    body = (message if message.endswith("\n") else message + "\n").encode("utf-8")
    sig = signature(head + b"\n" + body, config)
    if sig is None:
        return head + b"\n" + body
    lines = sig.decode("ascii").rstrip("\n").split("\n")
    field = "gpgsig-sha256" if len(tree) == 64 else "gpgsig"
    return head + f"{field} {lines[0]}\n".encode("ascii") + "".join(f" {line}\n" for line in lines[1:]).encode("ascii") + b"\n" + body


def symbolic(cwd: Path, ref: str) -> bool:
    try:
        staged_diff.git(cwd, ["symbolic-ref", "-q", ref], None)
    except staged_diff.DiffError:
        return False
    return True


def commit_tree(cwd: Path, tree: str, parent: str, branch: str, message: str, config: Callable[[str], str], now: float) -> str:
    parents = parent.split(" ") if parent else []
    if not staged_diff.OBJECT_ID.fullmatch(tree) or not all(staged_diff.OBJECT_ID.fullmatch(one) for one in parents) or len(set(parents)) != len(parents):
        raise Refused("the tree or a parent is no full object id, or a parent repeats")
    data = commit_bytes(tree, parent, message, config, now)
    ref = f"refs/heads/{branch}"
    try:
        staged_diff.git(cwd, ["check-ref-format", ref], None)
        if symbolic(cwd, ref):
            raise Refused(f"{ref} is a symbolic ref; a reviewed commit lands only on the branch the signature names, never through a link")
        commit = staged_diff.git(cwd, ["hash-object", "-t", "commit", "-w", "--stdin"], data).decode("ascii").strip()
        staged_diff.git(cwd, ["update-ref", "--no-deref", "-m", f"commit (reviewed): {message.splitlines()[0]}", ref, commit, parents[0] if parents else ""], None)
    except staged_diff.DiffError as error:
        raise Refused(f"the reviewed tree was not committed: {error}") from error
    return commit


def repository(cwd: Path) -> str:
    """Returns:
        The identity of the repository cwd belongs to, which the ledger
        binds a commit to: its git common directory, absolute and resolved.
    """
    try:
        common = staged_diff.git(cwd, ["rev-parse", "--path-format=absolute", "--git-common-dir"], None).decode("utf-8", "surrogateescape").strip()
    except staged_diff.DiffError as error:
        raise Refused(f"{cwd} is in no repository: {error}") from error
    return str(Path(common).resolve())


def recorded_commits(ledger: Path) -> dict[str, dict]:
    """Args:
        ledger: the commit ledger, LEDGER outside tests.

    Returns:
        The commits approval.py commit and tree-commit made, by id, each
        {tree, parent, branch, repo, source}; {} before the first.
    """
    try:
        data = json.loads(ledger.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"the commit ledger {ledger} is unreadable: {error}") from error
    if not isinstance(data, dict) or not all(isinstance(entry, dict) for entry in data.values()):
        raise Refused(f"the commit ledger {ledger} is malformed")
    return data


def upstream_entries(ledger: Path) -> list[str]:
    """Args:
        ledger: the commit ledger, LEDGER outside tests; the allowlist is
            UPSTREAMS beside it, a JSON list only an operator row writes,
            whose entries are exact texts: an
            https://github.com/<owner>/<repo> URL counts its default HEAD,
            "<url> <branch> <head>" the ancestors of that head on that
            branch, never another branch or a later head.

    Returns:
        The entries; Refused, naming the allowlist, for a missing,
        unreadable or malformed one, which lists none.
    """
    allowlist = ledger.with_name(UPSTREAMS)
    try:
        listed = json.loads(allowlist.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"no upstream counts as reviewed: the allowlist {allowlist} is unreadable: {error}") from error
    if not isinstance(listed, list) or not all(isinstance(entry, str) for entry in listed):
        raise Refused(f"no upstream counts as reviewed: the allowlist {allowlist} is no JSON list of texts")
    return listed


def listed_upstream(ledger: Path, source: str) -> None:
    """Args:
        source: "<url>" or "<url> <branch> <head>" of an upstream.

    Raises:
        Refused, naming the allowlist, unless upstream_entries() lists
        source exactly.
    """
    if source not in upstream_entries(ledger):
        raise Refused(f"the upstream {source} is not in the allowlist {ledger.with_name(UPSTREAMS)}")


def approved_commit(known: dict[str, dict], commit: str, tree: str, parent: str) -> bool:
    """Args:
        known: recorded_commits() of the ledger.
        commit, tree, parent: an existing commit, the tree and the parents
            its object records.

    Returns:
        Whether the ledger holds commit as approved: an entry with exactly
        that tree and those parents, on any branch of any repository, as
        the commit id names the same content in every clone.
    """
    entry = known.get(commit, {})
    return (entry.get("tree"), entry.get("parent")) == (tree, parent)


def record_commit(ledger: Path, commit: str, tree: str, parent: str, branch: str, repo: str, source: str, view: str, upstream: str) -> None:
    """Args:
        ledger: as recorded_commits() takes it.
        repo: repository() of the worktree the commit was made in.
        source: what approved the commit: "review <id>" or "ask".
        view: the view its review was signed in, signing.RESOLUTION,
            signing.UPSTREAM_VIEW or "" for the first-parent view, which
            the entry leaves out, as every entry written before views
            existed does.
        upstream: the signing.UPSTREAM its review counted as reviewed, ""
            for none, which the entry leaves out.
    """
    ledger.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(ledger.with_name(f"{ledger.name}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        entry = {"tree": tree, "parent": parent, "branch": branch, "repo": repo, "source": source, **({"view": view} if view else {}), **({"upstream": upstream} if upstream else {})}
        verifier.write_private(ledger, {**recorded_commits(ledger), commit: entry})
    finally:
        os.close(descriptor)
