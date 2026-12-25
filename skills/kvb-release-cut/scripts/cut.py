#!/usr/bin/env python3
"""
Args:
    request --repo DIR --budget N --profile NAME [--range A..B | --first]:
        derives the release on its own: the HEAD tree of a clean checkout,
        the range from the commit of the newest vX.Y.Z tag on the
        first-parent line of HEAD (or of --range's start, whose end must be
        HEAD; or, with --first and no such tag, the empty tree) to HEAD,
        profile, budget and the upstream commit of pin.json; a range that
        changes no file or a root no pkgmgr repository holds is refused.
    pinned --quality DIR:
        checks the installed kvb-quality-audit and kvb-quality-security in
        the skills directory DIR, the quality package, the interpreter and
        node against pin.json.
    prepare --repo DIR --budget N --profile NAME [--range A..B] --out DIR --quality DIR:
        runs a private copy of the pinned audit.py prepare and judges the
        document it printed.
    attest <prepare options> --invocations N --tokens N --minutes N:
        runs the pinned audit.py attest the same way and judges the
        attestation.
    row <prepare options> --bump KIND --message FILE --pkgmgr PROGRAM:
        prepares again, which reuses the stored attestation without an audit
        run, and once it is green and that pkgmgr carries the release-cwd
        fix prints the operator.py add line of the release row: the sha256
        check of the installed cut.py, its `verify` of the attested tree,
        then `pkgmgr release` with the message inline and no terminal on
        its stdin, each program by absolute path, and `released` as the
        row's exit code.
    verify --repo DIR --tree ID:
        asks the branch's upstream for its tip and is green only while
        HEAD's tree is ID, the checkout is clean and that tip is HEAD or an
        ancestor of it, so pkgmgr's pull adds nothing; the release row runs
        it right before pkgmgr. Every command refuses a repository whose
        local config or attributes make git run a program.
    released --repo DIR --tree ID --bump KIND --message TEXT:
        is green only once the release of exactly this row is out: HEAD
        follows tree ID and changes release files only, and the remote
        pkgmgr pushes to, asked again for PROOF_SECONDS while it does not
        answer, lists on it the newest vX.Y.Z tag before it plus KIND, with
        TEXT. It is due while HEAD's tree is still ID; the release row asks
        it before its verify and after pkgmgr.

Output:
    One JSON document: `state` (green, plan, due, partial, blocked or
    refused), `reason`, the derived `request`, and from an attestation its
    verdict, accepted MEDUSA rows, tokens and minutes; row adds `row`.

Exit codes:
    0 green; 1 partial, blocked or refused; 2 usage error; 3 plan written,
    the audit is still to run, or due, the release is still to cut.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve()
SKILL = SCRIPT.parents[1]
PIN = SKILL / "pin.json"
OPERATOR = SKILL.parent / "kvb-org-operator" / "scripts" / "operator.py"
INSTALLED = Path(".agents") / "skills" / SKILL.name / "scripts" / SCRIPT.name
ROW_SCRIPT = "release-row.sh"
TAGS = "v[0-9]*.[0-9]*.[0-9]*"
RELEASE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
RELEASE_FILE = re.compile(
    r"pyproject\.toml|CHANGELOG\.md|flake\.nix|Cargo\.(?:toml|lock)|(?:packaging/arch/)?PKGBUILD"
    r"|(?:packaging/)?debian/changelog|(?:packaging/fedora/)?[^/]+\.spec|.+/__init__\.py"
)
CHANGELOGS = ("CHANGELOG.md", "debian/changelog")
VERSIONED = re.compile(r"""(version(?:__)?\s*=\s*|^pkg(?:ver|rel)\s*=\s*|^(?:Version|Release):\s*)(["']?[^"'\n]+["']?)""", re.MULTILINE)
SIGNATURE = "-----BEGIN "
PROFILES = ("quick", "standard", "deep")
BUMPS = ("major", "minor", "patch")
BOUND = ("tree", "range", "profile", "budget", "upstream")
ATTESTED = frozenset({*BOUND, "medusa", "sha256", "invocations", "verdicts", "severities", "coverage", "accepted", "tokens", "minutes", "verdict"})
PLANNED = frozenset({*BOUND, "medusa", "out", "files", "deleted", "seeds", "skill"})
VERDICTS = ("confirmed", "needs_validation", "rejected")
SEVERITIES = ("critical", "high", "medium", "low", "informational")
FINISHED_UNITS = frozenset({"covered", "candidate", "not_applicable", "out_of_scope"})
UNITS = FINISHED_UNITS | {"deferred", "blocked"}
RUN_COUNTS = ("invocations", "tokens", "minutes")
PASS = "pass"
SKIPPED = "skipped: docs-only"
BLOCKED = "blocked"
BLOCKING = ("critical", "high")
GREEN = "green"
PLAN = "plan"
PARTIAL = "partial"
REFUSED = "refused"
DUE = "due"
EXITS = {GREEN: 0, PARTIAL: 1, BLOCKED: 1, REFUSED: 1, PLAN: 3, DUE: 3}
REPORTED = ("verdict", "accepted", "tokens", "minutes")
REASON_CHARS = 200
PKGMGR_SECONDS = 60
PROOF_SECONDS = 300
ASK_SECONDS = 15
SHARED_WRITE = 0o022
PRIVATE = 0o700
SLUG = re.compile(r"[^a-z0-9._-]+")
TREE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
ANSI_C = str.maketrans({"\\": "\\\\", "'": "\\x27", "!": "\\x21", "\n": "\\n", "\t": "\\t"})
OPERATOR_SLOT = re.compile(r"<(?=[A-Za-z][^<>@:/]*>)")
SLOT_ESCAPE = r"\\x3c"
GIT_FLAGS = (
    "--no-pager",
    "-c", "core.fsmonitor=false",
    "-c", "core.hooksPath=/dev/null",
    "-c", "hook.reference-transaction.enabled=false",
    "-c", "hook.post-index-change.enabled=false",
    "-c", "core.pager=cat",
    "-c", "gc.auto=0",
    "-c", "maintenance.auto=false",
    "-c", "log.showSignature=false",
)
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
REFUSED_PREFIXES = ("filter.", "credential.", "include.", "includeif.", "protocol.", "uploadpack.", "pager.")
REFUSED_KEYS = frozenset({
    "core.fsmonitor", "core.hookspath", "core.sshcommand", "core.askpass", "core.gitproxy", "core.pager",
    "core.editor", "core.worktree", "core.attributesfile", "core.alternaterefscommand", "diff.external",
    "gpg.program", "sequence.editor",
})
REFUSED_TAILS = {
    "diff": frozenset({"textconv", "command"}),
    "merge": frozenset({"driver"}),
    "url": frozenset({"insteadof", "pushinsteadof"}),
    "remote": frozenset({"uploadpack", "receivepack", "vcs"}),
    "gpg": frozenset({"program"}),
}
DRIVER_ATTRIBUTE = re.compile(r"(?:^|\s)(?:filter|diff|merge)=")
CONFIG_FILES = ("config", "config.worktree")
GIT_UNSET = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_EXTERNAL_DIFF", "GIT_PAGER", "PAGER")
AUDIT_ENV = ("HOME", "TMPDIR", "XDG_STATE_HOME", "AGENTS_COUNCIL_ROOT")
BOOT = """import os, runpy, sys
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.path[0:1] = [os.path.dirname(script), {lib}]
sys.executable = {wrapper}
runpy.run_path(script, run_name="__main__")
"""


class Refused(Exception):
    pass


def git_run(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if key not in GIT_UNSET} | GIT_ENV
    return subprocess.run(["git", *GIT_FLAGS, *args], cwd=root, env=env, capture_output=True, text=True, check=False)


def git(root: Path, *args: str) -> str:
    result = git_run(root, *args)
    if result.returncode != 0:
        raise Refused(f"git {' '.join(args)} exited {result.returncode}: {result.stderr.strip()[:REASON_CHARS]}")
    return result.stdout


def git_unset(root: Path, *args: str) -> str | None:
    """
    Returns:
        The output of a git query, None when it exits 1 (an unset key, a
        detached HEAD); any other failure is refused.
    """
    result = git_run(root, *args)
    if result.returncode == 1:
        return None
    if result.returncode != 0:
        raise Refused(f"git {' '.join(args)} exited {result.returncode}: {result.stderr.strip()[:REASON_CHARS]}")
    return result.stdout.strip()


def git_dirs(repo: Path) -> tuple[Path, Path, Path]:
    """
    Returns:
        The work tree, its git directory and the common git directory, found
        by reading files only: `.git` as a directory or as a `gitdir:` file,
        and the `commondir` file of a linked worktree.
    """
    for top in (repo, *repo.parents):
        dotgit = top / ".git"
        if dotgit.is_dir():
            gitdir = dotgit
        elif dotgit.is_file():
            text = dotgit.read_text(encoding="utf-8").strip()
            if not text.startswith("gitdir: "):
                raise Refused(f"{dotgit} names no gitdir")
            gitdir = (top / text.removeprefix("gitdir: ")).resolve()
        else:
            continue
        commondir = gitdir / "commondir"
        common = (gitdir / commondir.read_text(encoding="utf-8").strip()).resolve() if commondir.is_file() else gitdir
        return top, gitdir, common
    raise Refused(f"{repo} lies in no git work tree")


def refused_key(name: str) -> bool:
    lower = name.lower()
    section, _, rest = lower.partition(".")
    variable = rest.rpartition(".")[2]
    return lower.startswith(REFUSED_PREFIXES) or lower in REFUSED_KEYS or (section in REFUSED_TAILS and variable in REFUSED_TAILS[section])


def config_keys(path: Path) -> list[str]:
    result = git_run(Path("/"), "config", "--file", str(path), "--no-includes", "--list", "-z")
    if result.returncode != 0:
        raise Refused(f"{path} does not parse as git config: {result.stderr.strip()[:REASON_CHARS]}")
    return [item.split("\n", 1)[0] for item in result.stdout.split("\0") if item]


def driven(top: Path, common: Path) -> list[Path]:
    """
    Returns:
        Every .gitattributes of the work tree, tracked or not, and the
        repository's info/attributes that sets a filter, diff or merge
        driver, which git status or pkgmgr would run.
    """
    found = [common / "info" / "attributes"]
    for folder, children, names in os.walk(top):
        children[:] = [child for child in children if child != ".git"]
        if ".gitattributes" in names:
            found.append(Path(folder) / ".gitattributes")
    return [path for path in found if path.is_file() and DRIVER_ATTRIBUTE.search(path.read_text(encoding="utf-8", errors="replace"))]


def trusted(repo: str) -> Path:
    """
    Args:
        repo: The --repo value.

    Returns:
        The work tree, once no local config file of it names a key that
        makes git run a program or reach elsewhere and no attributes file
        sets a driver. The files are read before any git call reads them,
        since -c overrides cannot cover wildcard keys such as filter.*.
    """
    top, gitdir, common = git_dirs(Path(repo).resolve())
    for path in dict.fromkeys(folder / name for folder in (common, gitdir) for name in CONFIG_FILES):
        if path.is_file():
            bad = sorted({name for name in config_keys(path) if refused_key(name)})
            if bad:
                raise Refused(f"{path} sets {', '.join(bad)}, which make git run a program: remove them before a release")
    attributes = driven(top, common)
    if attributes:
        raise Refused(f"{attributes[0]} sets a filter, diff or merge driver: remove it before a release")
    return top


def toplevel(repo: str) -> Path:
    top = trusted(repo)
    root = Path(git(top, "rev-parse", "--show-toplevel").strip())
    if root != top:
        raise Refused(f"git names {root} as the work tree, the files {top}")
    return root


def clean(root: Path) -> None:
    if git(root, "status", "--porcelain", "--ignore-submodules=all"):
        raise Refused(f"{root} has uncommitted or untracked changes: a release cuts a clean HEAD")


def commit_of(root: Path, ref: str) -> str:
    if ref.startswith("-"):
        raise Refused(f"{ref!r} is no revision")
    return git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").strip()


def newest_tag(root: Path) -> str | None:
    line = set(git(root, "rev-list", "--first-parent", "HEAD").split())
    for tag in git(root, "tag", "--merged", "HEAD", "--list", TAGS, "--sort=-v:refname").split():
        if commit_of(root, tag) in line:
            return tag
    return None


def ranged(root: Path, option: str | None, first: bool = False) -> tuple[str, str]:
    """
    Args:
        root: The checkout to release.
        option: The --range value, None for the newest release tag to HEAD.
        first: --first: a first release, its range starting at the empty
            tree so every file of HEAD enters the audit; refused once a
            vX.Y.Z tag lies on the first-parent line of HEAD.

    Returns:
        The range's start ref and its commit, or the empty tree for a first
        release; an end other than HEAD's commit is refused, since the
        release cuts HEAD.
    """
    if first:
        if option is not None:
            raise Refused("--first and --range exclude each other")
        tag = newest_tag(root)
        if tag is not None:
            raise Refused(f"{tag} lies on the first-parent line of HEAD: --first is for a first release only")
        return "first release", git(root, "hash-object", "-t", "tree", "/dev/null").strip()
    if option is None:
        start = newest_tag(root)
        if start is None:
            raise Refused("no vX.Y.Z tag lies on the first-parent line of HEAD: pass --range <tag>..HEAD, or --first for a first release")
        return start, commit_of(root, start)
    start, separator, end = option.partition("..")
    if not separator or not start or not end:
        raise Refused(f"--range wants <a>..<b>, got {option!r}")
    commit = commit_of(root, start)
    if commit_of(root, end) != commit_of(root, "HEAD"):
        raise Refused(f"--range ends at {end}, not at HEAD: a release cuts HEAD")
    return start, commit


def requested(args: argparse.Namespace, pin: dict) -> dict:
    """
    Args:
        args: The --repo, --budget, --profile and --range options.
        pin: pin.json.

    Returns:
        The release request every attestation must answer, derived here and
        never read from the audit's output. Its range starts at a commit id,
        so a moved tag never matches an older attestation; a checkout with
        changes is refused, since its HEAD tree is not what would ship.
    """
    root = toplevel(args.repo)
    clean(root)
    start, commit = ranged(root, args.range, args.first)
    listed = git(root, "diff", "--name-only", "--diff-filter=d", "-z", "--end-of-options", commit, commit_of(root, "HEAD"))
    if not [name for name in listed.split("\0") if name]:
        raise Refused(f"{start}..HEAD changes no file: nothing to release")
    return {
        "root": str(root),
        "start": start,
        "tree": git(root, "rev-parse", "HEAD^{tree}").strip(),
        "range": f"{commit}..HEAD",
        "profile": args.profile,
        "budget": args.budget,
        "upstream": pin["upstream"],
    }


def synced(root: Path) -> str:
    """
    Returns:
        Why pkgmgr's fetch and `pull --ff-only` add no commit: no upstream
        to pull, or a remote tip of the branch's merge ref, asked by
        ls-remote as the pull asks it and so free of the fetch refspec, that
        is HEAD or one of its ancestors; a tip HEAD lacks is refused.
    """
    branch = git_unset(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    remote = None if branch is None else git_unset(root, "config", "--get", f"branch.{branch}.remote")
    merge = None if remote is None else git_unset(root, "config", "--get", f"branch.{branch}.merge")
    if merge is None:
        return "no upstream to pull"
    listed = git(root, "ls-remote", "--end-of-options", remote, merge)
    tips = [line.split("\t")[0] for line in listed.splitlines() if line.endswith(f"\t{merge}")]
    if len(tips) != 1:
        raise Refused(f"{remote} lists {len(tips)} tips for {merge}: pkgmgr's pull cannot be checked")
    tip = tips[0]
    if git_run(root, "merge-base", "--is-ancestor", "--end-of-options", tip, "HEAD").returncode != 0:
        raise Refused(f"the upstream of {branch} is at {tip}, which HEAD lacks: pkgmgr's pull would ship unaudited commits")
    return f"upstream {tip} is in HEAD"


def verified(repo: str, tree: str) -> dict:
    root = toplevel(repo)
    if not TREE.fullmatch(tree):
        raise Refused(f"--tree {tree!r} is no tree id")
    clean(root)
    head = git(root, "rev-parse", "HEAD^{tree}").strip()
    if head != tree:
        raise Refused(f"HEAD's tree is {head}, the attested tree {tree}: audit the new commits first")
    return {"state": GREEN, "reason": f"HEAD's tree is the attested {tree}; {synced(root)}"}


def push_remote(root: Path) -> str:
    """
    Returns:
        The remote pkgmgr pushes a release to, by the keys it reads in its
        order.
    """
    branch = git_unset(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    named = (git_unset(root, "config", "--get", key) for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"))
    return next(filter(None, named), "origin")


def remote_tags(root: Path, remote: str, seconds: int) -> dict[str, str]:
    """
    Args:
        root: The checkout.
        remote: push_remote().
        seconds: How long a remote that does not answer is asked again.

    Returns:
        The object each version tag of the remote names, and under the
        tag's name with ^{} the commit an annotated one stands on.
    """
    deadline = time.monotonic() + seconds
    while (listed := git_run(root, "ls-remote", "--end-of-options", remote, f"refs/tags/{TAGS}")).returncode != 0:
        if time.monotonic() >= deadline:
            raise Refused(f"{remote} does not answer, so no release is proven: {listed.stderr.strip()[:REASON_CHARS]}")
        time.sleep(ASK_SECONDS)
    return {name.removeprefix("refs/tags/"): sha for sha, _, name in (line.partition("\t") for line in listed.stdout.splitlines())}


def numbers(tag: str) -> tuple[int, ...]:
    return tuple(int(part) for part in tag.removeprefix("v").split("."))


def follows(tag: str, last: str | None, bump: str) -> bool:
    """
    Args:
        tag: A vX.Y.Z tag.
        last: The newest one in the history of the attested commit, None for
            a first release.
        bump: major, minor or patch.

    Returns:
        Whether tag is exactly last plus the bump; for a first release,
        whose version pkgmgr takes from the version files, whether that bump
        ends in such a version.
    """
    at, new = BUMPS.index(bump), numbers(tag)
    kept, raised = (new[:at], new[at]) if last is None else (numbers(last)[:at], numbers(last)[at] + 1)
    return raised > 0 and new == (*kept, raised, *(0,) * (len(BUMPS) - 1 - at))


def said(text: str) -> list[str]:
    """
    Returns:
        The words of a release message that reach its tag: pkgmgr marks code
        and headings anew, and git drops every line that starts with #.
    """
    return re.findall(r"\w+", "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")))


def stamped(root: Path, commits: tuple[str, str], name: str, version: str) -> bool:
    """
    Args:
        root: The checkout.
        commits: The attested commit and the one after it.
        name: A RELEASE_FILE the second one changes.
        version: The released version without its v.

    Returns:
        Whether a release of version changes the file like this: a changelog
        freely, any other one only in values of VERSIONED, each now the
        version or, of a package release, 1, and in a spec after %changelog.
    """
    if name.endswith(CHANGELOGS):
        return True
    old, new = (VERSIONED.split(git_run(root, "cat-file", "blob", f"{commit}:{name}").stdout.partition("\n%changelog")[0].rstrip()) for commit in commits)
    pairs = enumerate(zip(old, new, strict=False))
    return len(old) == len(new) and all(was == now or (at % 3 == 2 and now.strip("\"'") == (version if "ver" in new[at - 1].lower() else re.sub(r"^\d*", "1", was))) for at, (was, now) in pairs)


def released(repo: str, tree: str, bump: str, message: str) -> dict:
    """
    Args:
        repo: The --repo value.
        tree: The attested tree.
        bump: The row's bump.
        message: The row's release message.

    Returns:
        Green once this very release is out: HEAD has the attested commit as
        its only parent and changes only files a release writes, each but a
        changelog stamped(), and push_remote() lists on it the tag that
        follows() the newest one before, with the row's message. Due while
        HEAD's tree is still the attested one and the remote lists no
        release its history lacks, from which pkgmgr would count on.
        Everything else is refused, another version by its name. pkgmgr's
        exit code proves nothing: 0 also follows a declined question, 1 a
        branch that takes only pull requests while its tag went out.
    """
    root = toplevel(repo)
    head = commit_of(root, "HEAD")
    parents = git(root, "rev-parse", "HEAD^@").split()
    due = git(root, "rev-parse", "HEAD^{tree}").strip() == tree
    if not due and [git(root, "rev-parse", f"{parent}^{{tree}}").strip() for parent in parents] != [tree]:
        raise Refused(f"HEAD {head} is neither the attested tree {tree} nor the one commit after it: no release of it is here")
    attested = head if due else parents[0]
    merged = git(root, "tag", "--merged", attested, "--list", TAGS, "--sort=-v:refname").split()
    last = next(filter(RELEASE_TAG.fullmatch, merged), None)
    named = "no other" if last is None else last
    remote = push_remote(root)
    listed = remote_tags(root, remote, 0 if due else PROOF_SECONDS)
    tags = [tag for tag in listed if RELEASE_TAG.fullmatch(tag)]
    if due:
        ahead = [tag for tag in tags if last is None or numbers(tag) > numbers(last)]
        if ahead:
            raise Refused(f"{remote} lists {max(ahead, key=numbers)}, which the history of the attested tree {tree} lacks: pkgmgr would count on from it, so nothing is cut")
        return {"state": DUE, "reason": f"the {bump} release after {named} is still to cut from the attested tree {tree}"}
    changed = git(root, "diff-tree", "-r", "-z", "--no-renames", "--name-only", attested, head).split("\0")[:-1]
    foreign = [name for name in changed if not RELEASE_FILE.fullmatch(name)]
    if foreign:
        raise Refused(f"HEAD {head} changes {foreign[0]}, which no release writes: it is no release of the attested tree {tree}")
    here = [tag for tag in tags if listed.get(f"{tag}^{{}}") == head]
    if not here:
        raise Refused(f"{remote} lists no annotated vX.Y.Z tag on {head}: the release is not out")
    wanted = [tag for tag in here if follows(tag, last, bump)]
    if not wanted:
        raise Refused(f"{remote} lists {here[0]} on {head}, not the {bump} release after {named}: another version is out, this row's is not")
    mixed = [name for name in changed if not stamped(root, (attested, head), name, wanted[0].removeprefix("v"))]
    if mixed:
        raise Refused(f"HEAD {head} changes more than the version in {mixed[0]}: it is no release of the attested tree {tree}")
    text = git(root, "cat-file", "tag", listed[wanted[0]]).partition("\n\n")[2].partition(SIGNATURE)[0]
    if said(text) != said(message):
        raise Refused(f"{remote} lists {wanted[0]} on {head} with another message than this row's: this row's release is not out")
    return {"state": GREEN, "reason": f"{remote} lists {wanted[0]} on {head}, the {bump} release of the attested tree {tree} with this row's message"}


def owners() -> set[int]:
    """
    Returns:
        Root and the caller, plus the overflow uid in a user namespace that
        maps no root, where root's files show up as that uid.
    """
    trusted = {0, os.getuid()}
    try:
        rows = [[int(field) for field in row.split()] for row in Path("/proc/self/uid_map").read_text(encoding="utf-8").splitlines()]
        if not any(inside <= 0 < inside + length for inside, _outside, length in rows):
            trusted.add(int(Path("/proc/sys/kernel/overflowuid").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return trusted


def pinned_program(pin: dict, key: str) -> Path:
    """
    Args:
        pin: pin.json.
        key: interpreter or node.

    Returns:
        The file the pinned path resolves to, resolved once: the file hashed
        is the file run. It must match the pinned sha256 and belong to root
        or the caller, writable by no one else; a PATH lookup never happens.
    """
    spec = pin[key]
    path = Path(spec["path"]).expanduser()
    if not path.is_absolute():
        raise Refused(f"pin.json names {path} for {key}, no absolute path")
    target = path.resolve()
    if not target.is_file():
        raise Refused(f"{path} is missing: install quality {pin['quality']['tag']}")
    status = target.stat()
    if status.st_uid not in owners() or status.st_mode & SHARED_WRITE:
        raise Refused(f"{target} belongs to another user or is writable by others")
    found = hashlib.sha256(target.read_bytes()).hexdigest()
    if spec["sha256"] is None or found != spec["sha256"]:
        raise Refused(f"{target} has sha256 {found}, pin.json pins {spec['sha256']} for {key}")
    return target


def copied(root: Path, name: str, expected: str, target: Path) -> None:
    path = root / name
    if path.resolve() != path:
        raise Refused(f"{path} is a symlink or lies under one")
    try:
        data = path.read_bytes()
    except OSError:
        raise Refused(f"{path} is missing") from None
    if hashlib.sha256(data).hexdigest() != expected:
        raise Refused(f"{path} differs from its pin")
    target.parent.mkdir(mode=PRIVATE, parents=True, exist_ok=True)
    target.write_bytes(data)


def launcher(into: Path, name: str, program: Path) -> Path:
    """
    Args:
        into: The private copy.
        name: python or node.
        program: The pinned program the launcher runs.

    Returns:
        into/bin/name, a copy of this skill's <name>-launcher.sh, which
        reads program from into/pinned/name.
    """
    if "\n" in str(program):
        raise Refused(f"the pinned {name} path {str(program)!r} holds a newline")
    pinned = into / "pinned" / name
    pinned.parent.mkdir(mode=PRIVATE, parents=True, exist_ok=True)
    pinned.write_text(f"{program}\n", encoding="utf-8")
    source = SCRIPT.with_name(f"{name}-launcher.sh")
    try:
        text = source.read_bytes()
    except OSError:
        raise Refused(f"{source} is missing") from None
    path = into / "bin" / name
    path.parent.mkdir(mode=PRIVATE, parents=True, exist_ok=True)
    path.write_bytes(text)
    path.chmod(PRIVATE)
    return path


def snapshot(quality: Path, pin: dict, into: Path) -> Path:
    """
    Args:
        quality: The installed skills directory.
        pin: pin.json.
        into: A private, empty directory.

    Returns:
        The python launcher of the copy in into. Every pinned skill and
        quality package file and every upstream file the pinned lock names
        is read once and its hashed bytes are the ones written, so a file
        swapped after the check never runs. The launcher runs the pinned
        interpreter with -E -s -S through boot.py, which puts the script's
        directory and the copied package first on sys.path and makes itself
        sys.executable, so security.py, which audit.py starts, runs the same
        way; -I would drop the script directory audit.py imports scope from.
    """
    python, node = pinned_program(pin, "interpreter"), pinned_program(pin, "node")
    root = quality.resolve()
    for name, expected in sorted(pin["files"].items()):
        copied(root, name, expected, into / name)
    package = Path(pin["package"]["root"]).expanduser().resolve()
    for name, expected in sorted(pin["package"]["files"].items()):
        copied(package, name, expected, into / "lib" / name)
    try:
        lock = json.loads((into / pin["lock"]).read_text(encoding="utf-8"))
        commit, files = lock["commit"], [(item["name"], item["sha256"]) for item in lock["files"]]
    except (OSError, ValueError, KeyError, TypeError):
        raise Refused(f"{root / pin['lock']} names no upstream commit and files") from None
    if commit != pin["upstream"]:
        raise Refused(f"{root / pin['lock']} pins upstream {commit}, {PIN.name} pins {pin['upstream']}")
    for name, expected in files:
        if "/" in name or name.startswith("."):
            raise Refused(f"{root / pin['lock']} names {name!r}, no upstream file name")
        copied(root, f"{pin['upstream_dir']}/{name}", expected, into / pin["upstream_dir"] / name)
    wrapper = launcher(into, "python", python)
    launcher(into, "node", node)
    (into / "boot.py").write_text(BOOT.format(lib=json.dumps(str(into / "lib")), wrapper=json.dumps(str(wrapper))), encoding="utf-8")
    return wrapper


def foreign_folders(root: Path) -> list[str]:
    """
    Returns:
        The absolute entries of the caller's PATH outside root, outside the
        checkout root is a linked worktree of and outside every checkout
        around it: the audit scans a copy, so it cannot tell
        that a program lies in the repository it judges.
    """
    barred = [root, git_dirs(root)[2].parent, *(parent for parent in root.parents if (parent / ".git").exists())]
    entries = [entry for entry in os.environ["PATH"].split(os.pathsep) if os.path.isabs(entry)]
    return [entry for entry in entries if not any(Path(entry).resolve().is_relative_to(folder) for folder in barred)]


def audit_env(into: Path, medusa: str, root: Path) -> dict:
    """
    Args:
        into: The private copy snapshot() filled.
        medusa: The folder pin.json names for the medusa the audit runs; without one there the audit is refused.
        root: The audited checkout.

    Returns:
        The allow-listed environment of the audit: PATH holds the
        copy's launchers, git's directory, medusa's and then
        foreign_folders(), where medusa finds its linters: the audit takes
        medusa only at the digest its lock names. LC_ALL is C.UTF-8, and only
        HOME, TMPDIR and the council-root variables pass, so no PYTHON*,
        NODE_OPTIONS or NODE_PATH reach it.
    """
    found = shutil.which("git")
    if found is None:
        raise Refused("missing git")
    kept = {name: os.environ[name] for name in AUDIT_ENV if name in os.environ}
    scanner = Path(medusa).expanduser() / "medusa"
    if not (scanner.is_file() and os.access(scanner, os.X_OK)):
        raise Refused(f"{scanner} is no program: install the quality {PIN.name} names")
    folders = (str(into / "bin"), str(Path(found).resolve().parent), str(scanner.parent), *foreign_folders(root.resolve()))
    return {**kept, "PATH": os.pathsep.join(folders), "LC_ALL": "C.UTF-8"}


def audited(quality: Path, pin: dict, argv: list[str], root: Path) -> dict:
    """
    Args:
        quality: The installed skills directory.
        pin: pin.json.
        argv: The audit.py command and options.
        root: The audited checkout.

    Returns:
        The JSON object the private copy of audit.py printed. Its exit code
        is never judged: 0 means a plan as well as a pass.
    """
    with tempfile.TemporaryDirectory(prefix="release-cut-") as folder:
        into = Path(folder)
        python = snapshot(quality, pin, into)
        result = subprocess.run([str(python), str(into / pin["audit"]), *argv], cwd=folder, env=audit_env(into, pin["medusa"], root), capture_output=True, text=True, check=False)
    try:
        document = json.loads(result.stdout)
    except ValueError:
        raise Refused(f"audit.py printed no document (exit {result.returncode}): {result.stderr.strip()[:REASON_CHARS]}") from None
    if not isinstance(document, dict):
        raise Refused("audit.py printed no JSON object")
    return document


def bound(document: dict, request: dict) -> None:
    for key in BOUND:
        value = document.get(key)
        if type(value) is not type(request[key]) or value != request[key]:
            raise Refused(f"the audit's {key} {value!r} is not the release's {request[key]!r}")


def keys(document: dict, wanted: frozenset) -> None:
    if set(document) != wanted:
        raise Refused(f"the document's keys differ: extra {sorted(set(document) - wanted)}, missing {sorted(wanted - set(document))}")


def whole(value: object) -> bool:
    return type(value) is int and value >= 0


def tally(document: dict, key: str, names: frozenset) -> dict:
    """
    Returns:
        document[key] once it is an object whose keys lie in names and whose
        values are whole numbers; a bool, float or string count is refused.
    """
    table = document[key]
    if type(table) is not dict or not set(table) <= names or not all(whole(value) for value in table.values()):
        raise Refused(f"the attestation's {key} {table!r} is no table of whole counts over {sorted(names)}")
    return table


def judged(document: dict, request: dict) -> dict:
    """
    Args:
        document: What audit.py printed.
        request: The release request.

    Returns:
        The state: plan for a plan, green for a pass over finished units or
        a documentation-only skip with every count 0, partial for deferred
        units or MEDUSA findings the operator has to accept, blocked for a blocked verdict or a pass its counts
        contradict; any other key, type or verdict is refused.
    """
    bound(document, request)
    if "verdict" not in document:
        keys(document, PLANNED)
        return {"state": PLAN, "reason": f"audit.py wrote plan-{request['tree']}.json: run the audit, then attest"}
    keys(document, ATTESTED)
    verdicts = tally(document, "verdicts", frozenset(VERDICTS))
    severities = tally(document, "severities", frozenset(SEVERITIES))
    coverage = tally(document, "coverage", UNITS)
    if set(verdicts) != set(VERDICTS) or set(severities) != set(SEVERITIES):
        raise Refused("the attestation lacks a verdict or severity count")
    if not all(whole(document[key]) for key in RUN_COUNTS) or type(document["accepted"]) is not list or not all(type(document[key]) is dict for key in ("medusa", "sha256")):
        raise Refused("the attestation's invocations, tokens, minutes, accepted rows, medusa or digests are malformed")
    verdict = document["verdict"]
    reported = {key: document[key] for key in REPORTED}
    if verdict == SKIPPED:
        if any(verdicts.values()) or any(severities.values()) or coverage or any(document[key] for key in RUN_COUNTS) or document["accepted"]:
            raise Refused("a documentation-only skip carries audit counts")
        return {"state": GREEN, "reason": "documentation-only range: the audit is skipped", **reported}
    if verdict not in (PASS, PARTIAL, BLOCKED):
        raise Refused(f"verdict {verdict!r} is no release verdict")
    blocking = sum(severities[name] for name in BLOCKING)
    stuck = sum(units for status, units in coverage.items() if status == BLOCKED)
    if verdict == BLOCKED or verdicts["needs_validation"] or blocking or stuck:
        reason = f"{blocking} confirmed critical or high, {verdicts['needs_validation']} needs_validation, {stuck} blocked units"
        return {"state": BLOCKED, "reason": reason, **reported}
    if not sum(coverage.values()):
        raise Refused("a pass whose coverage ledger holds no unit")
    deferred = sum(units for status, units in coverage.items() if status == "deferred")
    if verdict == PARTIAL or deferred or document["accepted"]:
        reason = f"{deferred} ledger units deferred, {len(document['accepted'])} MEDUSA findings the operator has to accept: a partial audit never passes"
        return {"state": PARTIAL, "reason": reason, **reported}
    return {"state": GREEN, "reason": "the audit passed for the HEAD tree", **reported}


def audit_argv(command: str, args: argparse.Namespace, request: dict) -> list[str]:
    argv = [command, "--repo", request["root"], "--out", args.out, "--budget", str(request["budget"])]
    argv += ["--profile", request["profile"], "--range", request["range"]]
    if command == "attest":
        argv += ["--invocations", str(args.invocations), "--tokens", str(args.tokens), "--minutes", str(args.minutes)]
    return argv


def absolute_program(name: str) -> Path:
    found = shutil.which(name)
    if found is None:
        raise Refused(f"missing {name} on PATH")
    return Path(found).resolve()


def probe():
    spec = importlib.util.spec_from_file_location("kvb_release_cut_probe", SCRIPT.with_name("probe.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configured(root: str, pkgmgr: Path) -> None:
    if reason := probe().unconfigured(Path(root), pkgmgr, PKGMGR_SECONDS):
        raise Refused(reason)


def guarded(program: Path, pin: dict) -> None:
    needed = tuple(int(part) for part in pin["pkgmgr"]["minimum"].split("."))
    found = probe().version(program, PKGMGR_SECONDS)
    if found is None or found < needed:
        shown = "no version" if found is None else ".".join(str(part) for part in found)
        raise Refused(f"{program} reports {shown}; the release needs {pin['pkgmgr']['minimum']} or later, with {pin['pkgmgr']['fix']}")


def ansi_c(text: str) -> str:
    """
    Returns:
        text as one bash or zsh $'...' word: backslash, quote and newline
        escaped, `!` and `'` as hex escapes so interactive history expansion
        never sees them, a `<` that opens a word up to `>` as a hex escape
        so operator.py reads no placeholder in the row, `$` and backticks
        literal; a control character other than newline and tab is refused.
    """
    if not all(char.isprintable() or char in "\n\t" for char in text):
        raise Refused("the release message holds a control character")
    escaped = OPERATOR_SLOT.sub(SLOT_ESCAPE, text.translate(ANSI_C))
    return f"$'{escaped}'"


def installed_script(name: str = SCRIPT.name) -> tuple[Path, str]:
    """
    Args:
        name: cut.py or another file of this skill's scripts/.

    Returns:
        The installed file under ~/.agents/skills and its sha256, once its
        bytes are the ones beside the running cut.py: the row never names a
        worktree copy.
    """
    path = (Path.home() / INSTALLED).with_name(name)
    if path.resolve() != path or not path.is_file():
        raise Refused(f"{path} is missing or a symlink: install the skills first")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != hashlib.sha256(SCRIPT.with_name(name).read_bytes()).hexdigest():
        raise Refused(f"{path} differs from the running {SCRIPT.with_name(name)}: install the skills first")
    return path, digest


def release_row(request: dict, result: dict, bump: str, message: str, pkgmgr: Path) -> str:
    """
    Args:
        request: The release request.
        result: Its green judgement.
        bump: major, minor or patch.
        message: The kvb-release-changelog message.
        pkgmgr: The absolute pkgmgr the version check ran.

    Returns:
        The operator.py add line. Its command is one bash call of the
        installed release-row.sh, which checks the installed cut.py against
        the sha256 shown in the row, runs that file's verify of the attested
        tree, so a commit, a change or an upstream commit after the audit
        stops it, then `pkgmgr release` with the message inline, which the
        operator's card shows, and ends with that file's released(); the
        reason names release-row.sh's sha256, and --pin of both files makes
        the row run only their checked bytes.
    """
    script, digest = installed_script()
    row, row_digest = installed_script(ROW_SCRIPT)
    python, checker, shell = absolute_program("python3"), absolute_program("sha256sum"), absolute_program("bash")
    command = shlex.join([
        str(shell), str(row), digest, str(script), str(checker), str(python), request["root"], request["tree"], str(pkgmgr), bump,
    ]) + f" {ansi_c(message)}"
    slug = SLUG.sub("-", f"release-{Path(request['root']).name.lower()}-{request['tree'][:12]}").strip("-")
    reason = (
        f"release {bump} of tree {request['tree']}: attestation {result['verdict']} for {request['range']},"
        f" profile {request['profile']}, budget {request['budget']}; message sha256"
        f" {hashlib.sha256(message.encode('utf-8')).hexdigest()}; {ROW_SCRIPT} sha256 {row_digest};"
        " only the operator's passkey signs"
    )
    pins = ["--pin", f"{row}={row_digest}", "--pin", f"{script}={digest}"]
    return shlex.join([str(python), str(OPERATOR), "add", slug, "--dir", request["root"], "--command", command, "--reason", reason, "--check", "manual", "--kind", "operator", *pins])


def message_of(path: str) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8").rstrip("\n")
    except (OSError, UnicodeDecodeError):
        raise Refused(f"{path} is no readable release message") from None
    if not text.strip():
        raise Refused(f"{path} holds no release message")
    return text


def run(args: argparse.Namespace, pin: dict) -> dict:
    request = requested(args, pin)
    if args.command == "request":
        configured(request["root"], absolute_program("pkgmgr"))
        return {"state": GREEN, "reason": "request derived", "request": request}
    command = "attest" if args.command == "attest" else "prepare"
    result = {**judged(audited(Path(args.quality), pin, audit_argv(command, args, request), Path(request["root"])), request), "request": request}
    if args.command != "row" or result["state"] != GREEN:
        return result
    message = message_of(args.message)
    pkgmgr = absolute_program(args.pkgmgr)
    guarded(pkgmgr, pin)
    configured(request["root"], pkgmgr)
    return {**result, "row": release_row(request, result, args.bump, message, pkgmgr)}


def pinned(quality: Path, pin: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="release-cut-") as folder:
        snapshot(quality, pin, Path(folder))
    return {"state": GREEN, "reason": "the install matches the pin"}


def count(text: str) -> int:
    if not text.isdecimal():
        raise argparse.ArgumentTypeError(f"want a whole number, got {text!r}")
    return int(text)


def options(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="cut.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pinned").add_argument("--quality", required=True)
    for name in ("verify", "released"):
        command = commands.add_parser(name)
        for flag in ("--repo", "--tree"):
            command.add_argument(flag, required=True)
    command.add_argument("--bump", choices=BUMPS, required=True)
    command.add_argument("--message", required=True)
    for name in ("request", "prepare", "attest", "row"):
        command = commands.add_parser(name)
        command.add_argument("--repo", required=True)
        command.add_argument("--budget", type=count, required=True)
        command.add_argument("--profile", choices=PROFILES, required=True)
        command.add_argument("--range")
        command.add_argument("--first", action="store_true")
        if name == "request":
            continue
        for flag in ("--out", "--quality"):
            command.add_argument(flag, required=True)
        if name == "attest":
            for flag in ("--invocations", "--tokens", "--minutes"):
                command.add_argument(flag, type=count, required=True)
        if name == "row":
            command.add_argument("--bump", choices=BUMPS, required=True)
            for flag in ("--message", "--pkgmgr"):
                command.add_argument(flag, required=True)
    return parser.parse_args(argv)


def dispatched(args: argparse.Namespace) -> dict:
    if args.command == "verify":
        return verified(args.repo, args.tree)
    if args.command == "released":
        return released(args.repo, args.tree, args.bump, args.message)
    pin = json.loads(PIN.read_text(encoding="utf-8"))
    return pinned(Path(args.quality), pin) if args.command == "pinned" else run(args, pin)


def main(argv: list[str]) -> int:
    args = options(argv)
    try:
        document = dispatched(args)
    except Refused as refusal:
        document = {"state": REFUSED, "reason": str(refusal)}
    print(json.dumps(document, indent=2, sort_keys=True))
    return EXITS[document["state"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
