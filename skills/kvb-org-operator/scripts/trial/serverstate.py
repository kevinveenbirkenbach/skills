"""Returns:
    compared(): why a push, a merge or a tag of an operator row starts from a
    state its server left behind (requirement 455). What the server holds is
    asked with git ls-remote, never read from the local copy of it.
"""

from __future__ import annotations

import dataclasses
import os
import re
from collections.abc import Callable, Iterator
from types import ModuleType
from typing import NamedTuple

GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "--no-pager", "--no-optional-locks"]
QUIET = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never", "GIT_NO_LAZY_FETCH": "1"}
SECONDS = 20
OUTSIDE = "/"
SERVED = re.compile(r"[^/]*:|-")
HEADS, TAGS, TRACKED = "refs/heads/", "refs/tags/", "refs/remotes/"
ORIGIN = "origin"
CURRENT = ("HEAD", "@")
UNSURE = re.compile(r"[$`*?\[\]{}]|^-_")
SECRET = re.compile(r"//[^/]*@")
PUSH_VALUED = frozenset({"-o", "--push-option", "--receive-pack", "--exec"})
MERGE_VALUED = frozenset({"-m", "-F", "-s", "-X", "--message", "--file", "--strategy", "--strategy-option", "--into-name", "--cleanup"})
TAG_VALUED = frozenset({"-m", "-F", "-u", "--message", "--file", "--local-user", "--cleanup"})
MANY = frozenset({"--all", "--branches", "--mirror", "--tags", "--prune", "--repo"})
FORCED = frozenset({"-f", "--force"})
DELETED = frozenset({"-d", "--delete"})
LEASE = "--force-with-lease"
NO_NEW_TAG = frozenset({"-d", "--delete", "-l", "--list", "-v", "--verify", "--contains", "--points-at", "--merged", "--no-merged"})
NO_NEW_MERGE = frozenset({"--abort", "--continue", "--quit"})
MOVED = "starts from an old state: {ref} moved to {there} on the server, which {here} does not hold; fetch it, bring it in and add the row again"
GONE = "starts from an old state: the server no longer holds {ref}; fetch with --prune and decide anew"
TAKEN = "cannot create {ref}: the server already holds it at {there}"
UNSEEN = "the forced push drops {there}, which {ref} holds on the server and this folder never fetched"
UNREACHED = "{url} gave no answer from here, so {ref} was not compared with the server"
UNREAD = "git {step} was not compared with its server: it names no single branch or commit, or the shell writes a word of it first"

UNBOUND = "gh pr merge was not compared with GitHub: it does not name its pull request by number, its --repo and the commit --match-head-commit merges"
GITHUB = "https://github.com/"
PULL = re.compile(rf"(?:{re.escape(GITHUB)}([\w.-]+/[\w.-]+)/pull/)?(\d+)")


class Unknown(Exception):
    pass


class Call(NamedTuple):
    """Args:
        folder: the folder git runs in.
        step: push, merge, tag or another git command; approval push for the
            push of approval.py, pr merge for the one of gh.
        args: the words behind it.
        sure: whether it runs in any case and nothing but git in front of it
            may bring in what the server holds.
    """

    folder: str
    step: str
    args: list[str]
    sure: bool


class Target(NamedTuple):
    """Args:
        url: where the ref is asked for.
        ref: its full name there.
        source: the local ref or commit the row sends, "" for a deletion.
        known: what the local copy of the server says about it, "" for nothing.
        forced: whether the push may drop commits.
        lease: the commit --force-with-lease names, None for none.
    """

    url: str
    ref: str
    source: str
    known: str
    forced: bool
    lease: str | None


@dataclasses.dataclass
class State:
    """Args:
        fetched: whether an earlier step of the row fetches, so the local
            copy of the server is fresh once a later step runs.
        branch: the branch an earlier step checks out, "" for none.
        tags: the tags earlier steps create.
    """

    fetched: bool = False
    branch: str = ""
    tags: set[str] = dataclasses.field(default_factory=set)


class Repository:
    """Args:
        folder: a folder of the repository the row works in.
        ended: childrun.ended().
    """

    def __init__(self, folder: str, ended: Callable[..., tuple[int | None, str]]) -> None:
        self.folder, self.ended = folder, ended

    def git(self, *args: str, folder: str = "") -> tuple[int | None, str]:
        try:
            return self.ended([*GIT, *args], folder or self.folder, {**os.environ, **QUIET}, SECONDS)
        except OSError:
            return None, ""

    def read(self, *args: str) -> str:
        """Returns:
            What git prints, "" when it fails.
        """
        code, output = self.git(*args)
        return output.strip() if code == 0 else ""

    def commit(self, name: str) -> str:
        return self.read("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}")

    def object(self, name: str) -> str:
        return self.read("rev-parse", "--verify", "--quiet", "--end-of-options", name)

    def holds(self, commit: str, name: str) -> bool:
        """Returns:
            Whether commit is known here and part of the history of name.
        """
        return self.git("merge-base", "--is-ancestor", commit, name)[0] == 0

    def branch(self) -> str:
        return self.read("symbolic-ref", "--quiet", "--short", "HEAD")

    def url(self, remote: str) -> str:
        """Returns:
            Where a push to the remote goes, a relative path as an absolute
            one.
        """
        url = self.read("remote", "get-url", "--push", "--", remote) or remote
        return url if SERVED.match(url) else os.path.normpath(os.path.join(self.read("rev-parse", "--show-toplevel") or self.folder, url))

    def tied(self, branch: str, side: str) -> tuple[str, str]:
        """Args:
            side: push or upstream.

        Returns:
            The remote and the full ref there the branch pushes to or
            follows; those of ORIGIN by the same name when git names none and
            the local copy of ORIGIN knows it, else two empty words.
        """
        found = self.read("for-each-ref", f"--format=%({side}:remotename) %({side}:remoteref)", f"{HEADS}{branch}").split(" ")
        if len(found) == 2 and all(found) and found[0] != ".":
            return found[0], found[1]
        return (ORIGIN, f"{HEADS}{branch}") if self.object(f"{TRACKED}{ORIGIN}/{branch}") else ("", "")

    def known(self, remote: str, ref: str) -> str:
        return self.object(f"{TRACKED}{remote}/{ref.removeprefix(HEADS)}") if ref.startswith(HEADS) else ""

    def there(self, url: str, ref: str) -> str:
        """Returns:
            The object the server at url names as ref now, "" for none. It
            is asked from OUTSIDE the repository, whose own git settings may
            name programs, so only the user's settings count.

        Raises:
            Unknown: it gave no answer.
        """
        code, output = (None, "") if url.startswith("-") else self.git("ls-remote", "--", url, ref, folder=OUTSIDE)
        if code != 0:
            raise Unknown(UNREACHED.format(url=SECRET.sub("//", url), ref=ref))
        return next((line.partition("\t")[0] for line in output.splitlines() if line.partition("\t")[2] == ref), "")


def flags_of(args: list[str]) -> set[str]:
    return {word.partition("=")[0] for word in args if word.startswith("-")}


def named(args: list[str], valued: frozenset[str]) -> list[str]:
    found, skip = [], False
    for word in args:
        if not skip and not word.startswith("-"):
            found.append(word)
        skip = not skip and word in valued
    return found


def old(ref: str, there: str, here: str) -> str:
    return MOVED.format(ref=ref, there=there[:12], here=here) if there else GONE.format(ref=ref)


def is_tag(repo: Repository, state: State, name: str) -> bool:
    return name in state.tags or bool(name and repo.object(f"{TAGS}{name}") and not repo.object(f"{HEADS}{name}"))


def sent(repo: Repository, state: State, spec: str) -> tuple[str, str]:
    """Args:
        spec: one refspec of a push without its +.

    Returns:
        The local source, "" for a deletion, and the full ref it goes to.
    """
    source, _, goal = spec.partition(":")
    if source in CURRENT:
        source = state.branch or repo.branch()
    goal = goal or source
    if not goal:
        raise Unknown(UNREAD.format(step="push"))
    return source, goal if goal.startswith("refs/") else f"{TAGS if is_tag(repo, state, source) else HEADS}{goal}"


def lease_of(repo: Repository, args: list[str], ref: str, known: str) -> str | None:
    """Returns:
        The commit a --force-with-lease of the push expects at ref, None when
        no lease covers it.
    """
    leases = [word.partition("=")[2] for word in args if word.partition("=")[0] == LEASE]
    if not leases:
        return None
    short = ref.removeprefix(HEADS)
    pinned = next((lease.partition(":")[2] for lease in leases if ":" in lease and lease.partition(":")[0] in (short, ref)), None)
    return known if pinned is None else repo.commit(pinned) or pinned


def pairs_of(repo: Repository, state: State, given: list[str]) -> tuple[str, list[tuple[str, str, bool]]]:
    """Args:
        given: the remote and the refspecs a push names.

    Returns:
        The remote it goes to and, per ref, the local source, its full name
        there and whether a + forces it; without a refspec the branch checked
        out and the ref it pushes to by itself.

    Raises:
        Unknown: it names no ref and no branch is checked out.
    """
    branch = state.branch or repo.branch()
    tied, ref = repo.tied(branch, "push") if branch else ("", "")
    remote = next(iter(given), "") or tied or ORIGIN
    if given[1:]:
        return remote, [(*sent(repo, state, spec.lstrip("+")), spec.startswith("+")) for spec in given[1:]]
    if not branch:
        raise Unknown(UNREAD.format(step="push"))
    return remote, [(branch, ref if ref else f"{HEADS}{branch}", False)]


def targets(repo: Repository, state: State, args: list[str]) -> Iterator[Target]:
    """Yields:
        Every ref the push names.

    Raises:
        Unknown: it names none this can read.
    """
    flags = flags_of(args)
    if flags & MANY or any(UNSURE.search(word) for word in args):
        raise Unknown(UNREAD.format(step="push"))
    remote, pairs = pairs_of(repo, state, named(args, PUSH_VALUED))
    for source, ref, plus in pairs:
        known = repo.known(remote, ref)
        yield Target(repo.url(remote), ref, "" if flags & DELETED else source, known, plus or bool(flags & FORCED), lease_of(repo, args, ref, known))


def push_target(repo: Repository, target: Target) -> str | None:
    there = repo.there(target.url, target.ref)
    if target.lease is not None:
        return None if there == target.lease else old(target.ref, there, "the lease")
    if not there:
        return GONE.format(ref=target.ref) if target.known else None
    if not target.source:
        return None if target.known in ("", there) else old(target.ref, there, "the local copy")
    return (tag_problem if target.ref.startswith(TAGS) else branch_problem)(repo, target, there)


def tag_problem(repo: Repository, target: Target, there: str) -> str | None:
    return None if target.forced or repo.object(target.source) == there else TAKEN.format(ref=target.ref, there=there[:12])


def branch_problem(repo: Repository, target: Target, there: str) -> str | None:
    """Raises:
        Unknown: a forced push without a local copy of the branch, such as
            one to a url, drops a commit nobody here has seen.
    """
    if target.forced and not target.known:
        if repo.commit(there):
            return None
        raise Unknown(UNSEEN.format(ref=target.ref, there=there[:12]))
    seen = target.forced and there == target.known
    return None if seen or not repo.commit(target.source) or repo.holds(there, target.source) else old(target.ref, there, target.source)


def push(repo: Repository, state: State, args: list[str]) -> str | None:
    if state.fetched or "--dry-run" in args or "-n" in args or not repo.object("HEAD"):
        return None
    return next((why for target in targets(repo, state, args) if (why := push_target(repo, target))), None)


def behind(repo: Repository, branch: str, others: list[str]) -> str | None:
    """Args:
        branch: a local branch, "" for a detached HEAD.
        others: what else the step brings into it.

    Returns:
        Why the branch it follows on the server moved past it, None for one
        that follows none.
    """
    remote, ref = repo.tied(branch, "upstream") if branch else ("", "")
    if not remote:
        return None
    there = repo.there(repo.url(remote), ref)
    if there and any(repo.holds(there, name) for name in (f"{HEADS}{branch}", *others)):
        return None
    return old(ref, there, branch)


def merged(repo: Repository, name: str) -> str | None:
    """Returns:
        Why the branch a merge names is no longer what its server holds, None
        for a commit or a branch no server holds.
    """
    full = repo.read("rev-parse", "--symbolic-full-name", "--end-of-options", name).removeprefix("--end-of-options").strip()
    if full.startswith(HEADS):
        return behind(repo, full.removeprefix(HEADS), [])
    if not full.startswith(TRACKED):
        return None
    remote = next((found for found in repo.read("remote").split() if full.startswith(f"{TRACKED}{found}/")), "")
    if not remote:
        return None
    ref = f"{HEADS}{full.removeprefix(f'{TRACKED}{remote}/')}"
    there = repo.there(repo.url(remote), ref)
    return None if there == repo.object(full) else old(ref, there, name)


def merge(repo: Repository, state: State, args: list[str]) -> str | None:
    if state.fetched or flags_of(args) & NO_NEW_MERGE:
        return None
    names = named(args, MERGE_VALUED)
    if any(UNSURE.search(name) for name in names):
        raise Unknown(UNREAD.format(step="merge"))
    return next((why for name in names if (why := merged(repo, name))), None) or behind(repo, state.branch or repo.branch(), names)


def new_tag(args: list[str]) -> list[str]:
    """Returns:
        The tag a git tag creates and the commit it names, empty for one that
        creates none.

    Raises:
        Unknown: the shell writes one of them first.
    """
    names = [] if flags_of(args) & NO_NEW_TAG else named(args, TAG_VALUED)
    if any(UNSURE.search(name) for name in names):
        raise Unknown(UNREAD.format(step="tag"))
    return names


def tag(repo: Repository, state: State, args: list[str]) -> str | None:
    names = new_tag(args)
    if not names:
        return None
    state.tags.add(names[0])
    branch = state.branch or repo.branch()
    held = None if flags_of(args) & FORCED else held_tag(repo, branch, f"{TAGS}{names[0]}")
    if held or state.fetched or names[1:2] not in ([], *([name] for name in CURRENT)):
        return held
    return behind(repo, branch, [])


def held_tag(repo: Repository, branch: str, ref: str) -> str | None:
    """Returns:
        Why a new tag cannot be ref: the remote of the branch, else ORIGIN,
        holds it already; None when it does not or there is no remote.
    """
    known = repo.read("remote").split()
    remote = (repo.tied(branch, "upstream")[0] if branch else "") or next((name for name in known if name == ORIGIN), "")
    there = repo.there(repo.url(remote), ref) if remote else ""
    return TAKEN.format(ref=ref, there=there[:12]) if there else None


def options_of(args: list[str]) -> dict[str, str]:
    given = {}
    for word, following in zip(args, [*args[1:], ""], strict=True):
        name, _, value = word.partition("=")
        if name.startswith("--"):
            given[name.removeprefix("--")] = value or following
    return given


def approval_push(repo: Repository, _: State, args: list[str]) -> str | None:
    """Args:
        args: the words behind approval.py push, whose --url, --branch and
            --expected name the server's state it starts from.
    """
    given = options_of(args)
    if not {"url", "branch"} <= given.keys() or any(UNSURE.search(word) for word in args):
        raise Unknown(UNREAD.format(step="push"))
    ref = f"{HEADS}{given['branch']}"
    there = repo.there(given["url"], ref)
    if "new" in given:
        return TAKEN.format(ref=ref, there=there[:12]) if there else None
    return None if there == given.get("expected") else old(ref, there, "--expected")


def pull_merge(repo: Repository, _: State, args: list[str]) -> str | None:
    """Args:
        args: the words behind gh pr merge.
    """
    given = options_of(["--repo" if word == "-R" else word for word in args])
    pull = next(filter(None, map(PULL.fullmatch, args)), None)
    place, commit = (pull and pull[1]) or given.get("repo", ""), given.get("match-head-commit", "")
    if not (pull and place and commit) or UNSURE.search(f"{place} {commit}"):
        raise Unknown(UNBOUND)
    ref = f"refs/pull/{pull[2]}/head"
    there = repo.there(f"{GITHUB}{place}", ref)
    return None if there == commit else old(ref, there, "--match-head-commit")


def checked_out(repo: Repository, state: State, args: list[str]) -> None:
    names = named(args, frozenset())
    fresh = not {"-b", "-B", "-c", "-C"}.isdisjoint(args)
    if names and "--" not in args and (fresh or repo.object(f"{HEADS}{names[0]}")):
        state.branch = names[0]


def fetched(_: Repository, state: State, __: list[str]) -> None:
    state.fetched = True


STEPS = {"push": push, "merge": merge, "tag": tag, "approval push": approval_push, "pr merge": pull_merge, "checkout": checked_out, "switch": checked_out, "fetch": fetched, "pull": fetched}


def compared(calls: list[Call], childrun: ModuleType) -> Iterator[tuple[bool, str]]:
    """Args:
        calls: the git steps of the row in their order.
        childrun: the module whose ended() runs git.

    Yields:
        (True, why the row is refused) for a step whose server moved,
        (False, why) for one that is not sure, and (False, why nothing was
        compared) for one the server gave no answer about, which is no
        refusal: an agent often has no way to it.
    """
    states: dict[str, State] = {}
    for call in calls:
        judge = STEPS.get(call.step)
        if judge is None:
            continue
        try:
            why = judge(Repository(call.folder, childrun.ended), states.setdefault(call.folder, State()), call.args)
        except Unknown as unknown:
            yield False, str(unknown)
            continue
        if why:
            yield call.sure, why
