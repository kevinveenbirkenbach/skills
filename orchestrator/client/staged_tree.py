from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import NamedTuple

import committing
import provenance
import staged_diff
from signing import RESOLUTION, UPSTREAM_URL, UPSTREAM_VIEW, Refused, review_item

PROXY_ENV = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
CA_BUNDLES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem")
REMOTE_SECONDS = 60
FILTER_KEYS = r"^filter\..*\.(clean|smudge|process)$"
OPERATOR_SCOPES = ("global", "system")
CONFIG_SECONDS = 5
GITLINK = b"160000 "
SUBMODULE_LIMIT = 16
SUBMODULE_DEPTH = 3


def configured(directory: str, env: dict) -> bool:
    """Returns:
        Whether git config, run as staged_diff.SAFE in directory with env,
        lists a FILTER_KEYS entry of a scope other than OPERATOR_SCOPES, or
        the call fails or outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "config", "--show-scope", "--includes", "--get-regexp", FILTER_KEYS], cwd=directory, capture_output=True,
                              text=True, timeout=CONFIG_SECONDS, check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return True
    if done.returncode not in (0, 1) or (done.returncode == 1 and done.stdout):
        return True
    return any(line.partition("\t")[0] not in OPERATOR_SCOPES for line in done.stdout.splitlines())


def gitlinks(directory: str, env: dict) -> list[str] | None:
    """Returns:
        The absolute folders of the gitlinks in the index of the whole
        repository that hold a .git entry, the submodules git status and
        git diff enter, as git ls-files lists them without refreshing the
        index; None when the call fails, also outside a work tree, or
        outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "ls-files", "--stage", "-z", "--", ":/"], cwd=directory, capture_output=True, timeout=CONFIG_SECONDS,
                              check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    paths = [record.partition(b"\t")[2].decode("utf-8", "surrogateescape") for record in done.stdout.split(b"\0") if record.startswith(GITLINK)]
    folders = [os.path.normpath(os.path.join(directory, path)) for path in paths]
    return [folder for folder in folders if os.path.lexists(os.path.join(folder, ".git"))]


def reaches_filter(directory: str, env: dict, depth: int) -> bool:
    """Args:
        depth: how many levels of submodules below directory are checked.

    Returns:
        Whether configured() holds in directory or, through gitlinks(), in
        a submodule down to depth levels; also when gitlinks() fails, finds
        more than SUBMODULE_LIMIT, or finds one below depth.
    """
    if configured(directory, env):
        return True
    folders = gitlinks(directory, env)
    if folders is None or len(folders) > SUBMODULE_LIMIT or (folders and depth == 0):
        return True
    return any(reaches_filter(folder, env, depth - 1) for folder in folders)


def filtered(directory: str) -> bool:
    """Args:
        directory: the absolute directory the line runs in.

    Returns:
        Whether git may run a filter driver of the repository's own there,
        or of a submodule it enters: reaches_filter() down SUBMODULE_DEPTH
        levels, run in staged_diff.git_env() with the account's own home and
        global config.
    """
    if not directory.startswith("/"):
        return True
    env = {**{key: value for key, value in staged_diff.git_env().items() if key != "GIT_CONFIG_GLOBAL"}, "HOME": str(staged_diff.ACCOUNT_HOME)}
    return reaches_filter(directory, env, SUBMODULE_DEPTH)


def git(cwd: Path, args: list[str]) -> str:
    try:
        return staged_diff.git(cwd, args, None).decode("utf-8", "surrogateescape").strip()
    except staged_diff.DiffError as error:
        raise Refused(str(error)) from error


def staged(cwd: Path, review_id: str, diff: str) -> dict:
    return subject(cwd, review_id, diff, git(cwd, ["write-tree"]))


def subject(cwd: Path, review_id: str, diff: str, tree: str) -> dict:
    """Returns:
        The review item of tree in cwd's repository, worktree and the
        branch HEAD names there; Refused for a detached HEAD.
    """
    repo = git(cwd, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    worktree = git(cwd, ["rev-parse", "--show-toplevel"])
    branch = git(cwd, ["symbolic-ref", "--short", "HEAD"])
    return review_item(review_id, repo, worktree, branch, tree, diff)


def committed(cwd: Path, commit: str) -> tuple[str, str, str]:
    """Args:
        commit: a commit as git rev-parse takes it.

    Returns:
        (commit, tree, parents) of that existing commit as its object
        records them: its full id, its tree and its parents space-joined,
        as bound_parents() writes them; Refused when it names no commit.
    """
    full = git(cwd, ["rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}"])
    tree = git(cwd, ["rev-parse", "--verify", f"{full}^{{tree}}"])
    return full, tree, " ".join(git(cwd, ["rev-list", "--parents", "-n", "1", full]).split()[1:])


def commit_message(cwd: Path, commit: str) -> str:
    """Returns:
        The message the commit object records, stripped as approval.py
        request strips a --message file.
    """
    return git(cwd, ["cat-file", "commit", commit]).partition("\n\n")[2].strip()


class History(NamedTuple):
    """Args:
        bare: a staged_diff.neutral_repo() of the worktree.
        known: committing.recorded_commits() of the ledger.
        head: the upstream head whose ancestors count as reviewed, "" for
            none.
    """

    bare: Path
    known: dict[str, dict]
    head: str


def reviewed_view(cwd: Path, parents: str, ledger: Path, upstream: str) -> tuple[str, str]:
    """Args:
        parents: the parents the review binds (bound_parents(), committed()).
        ledger: committing.LEDGER outside tests.
        upstream: "<url> <head>" (signing.UPSTREAM) whose head's ancestors
            count as reviewed, "" for none.

    Returns:
        (view, gap): signing.RESOLUTION and "" for a merge of exactly two
        parents whose first parent is covered (gap_of()) and whose second
        parent's side is closed under review (unreviewed()), walked in a
        staged_diff.neutral_repo() without commit-graph; else
        signing.UPSTREAM_VIEW and "" when the second parent itself is an
        ancestor of the upstream head (upstreamed()), the diff then drawn
        against it, so everything it does not show is that upstream
        commit; else "" and the first commit that is not covered, "" too
        for a commit that is no merge of two parents, whose diff is drawn
        against its first parent. Refused when the history cannot be read
        or the upstream head is no commit here.
    """
    merged = parents.split()
    if len(merged) != 2:
        return "", ""
    head = upstream.rpartition(" ")[2]
    try:
        with staged_diff.neutral_repo(staged_diff.toplevel(cwd)) as bare:
            if head and exit_code(bare, ["rev-parse", "--verify", "--quiet", f"{head}^{{commit}}"]):
                raise Refused(f"the upstream head {head} is not here; fetch {upstream.partition(' ')[0]} first")
            history = History(bare, committing.recorded_commits(ledger), head)
            seen: set[tuple[str, str]] = set()
            first = walked(bare, ["-n", "1", merged[0]])[0]
            gap = "" if upstreamed(history, first[0]) else gap_of(history, first, seen)
            gap = gap or unreviewed(history, merged[0], merged[1], seen)
            if gap and upstreamed(history, merged[1]):
                return UPSTREAM_VIEW, ""
    except (OSError, IndexError, staged_diff.DiffError) as error:
        raise Refused(f"the history of {parents} cannot be read: {error}") from error
    return ("", gap) if gap else (RESOLUTION, "")


def exit_code(bare: Path, args: list[str]) -> int:
    """Returns:
        The exit code of git args in bare, 0 or 1; DiffError for any other
        or a git that does not start or outlasts staged_diff.GIT_TIMEOUT.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, *args], cwd=bare, capture_output=True, timeout=staged_diff.GIT_TIMEOUT, check=False, env=staged_diff.git_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        raise staged_diff.DiffError(f"git {args[0]} failed to start: {error}") from error
    if done.returncode not in (0, 1):
        raise staged_diff.DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.returncode


def upstreamed(history: History, commit: str) -> bool:
    return bool(history.head) and exit_code(history.bare, ["merge-base", "--is-ancestor", commit, history.head]) == 0


def remote_head(url: str) -> str:
    """Args:
        url: the --upstream URL, an https://github.com/<owner>/<repo>
            (signing.UPSTREAM_URL), never a remote of the worktree.

    Returns:
        The commit the remote's HEAD names, the one line whose ref is
        exactly HEAD, as git ls-remote <url> HEAD reads it outside any
        repository, with no config, credential helper or terminal prompt,
        only https, TLS verified against the system CA_BUNDLES and no
        caller variable but the proxies (PROXY_ENV), so no GIT_* or SSL_*
        trust setting reaches it; with a proxy set, its credentials go
        with the first CONNECT (http.proxyAuthMethod=basic), which the
        agent sandbox's proxy needs and otherwise aborts; Refused for
        another URL and for any failure, so nothing counts as reviewed on
        a guess.
    """
    if not UPSTREAM_URL.fullmatch(url):
        raise Refused(f"--upstream {url!r} is no https://github.com/<owner>/<repo> URL")
    proxies = {key: os.environ[key] for key in PROXY_ENV if key in os.environ}
    env = {**staged_diff.git_env(), **proxies, "GIT_TERMINAL_PROMPT": "0"}
    trust = next((["-c", f"http.sslCAInfo={bundle}"] for bundle in CA_BUNDLES if os.path.isfile(bundle)), [])
    auth = ["-c", "http.proxyAuthMethod=basic"] if proxies else []
    command = [*staged_diff.SAFE, "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "credential.helper=", "-c", "http.sslVerify=true", *trust, *auth, "ls-remote", url, "HEAD"]
    try:
        done = subprocess.run(command, cwd="/", capture_output=True, timeout=REMOTE_SECONDS, check=False, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"git ls-remote {url} failed: {error}") from error
    heads = [line.split("\t")[0] for line in done.stdout.decode("ascii", "replace").splitlines() if line.split("\t")[1:] == ["HEAD"]]
    if done.returncode != 0 or len(heads) != 1 or not staged_diff.OBJECT_ID.fullmatch(heads[0]):
        raise Refused(f"git ls-remote {url} HEAD gave no head: {done.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return heads[0]


def upstream_holds(cwd: Path, upstream: str) -> None:
    """Args:
        upstream: the "<url> <head>" a review binds.

    Raises:
        Refused unless remote_head() of url is still head, or a commit here
        that head is an ancestor of, as a staged_diff.neutral_repo() reads
        them.
    """
    url, _, head = upstream.partition(" ")
    now = remote_head(url)
    if now == head:
        return
    try:
        with staged_diff.neutral_repo(staged_diff.toplevel(cwd)) as bare:
            if exit_code(bare, ["rev-parse", "--verify", "--quiet", f"{now}^{{commit}}"]):
                raise Refused(f"the upstream head moved to {now}, which is not here; fetch {url} first")
            if exit_code(bare, ["merge-base", "--is-ancestor", head, now]):
                raise Refused(f"the upstream head moved to {now}, which does not descend from the reviewed {head}; request a new review")
    except (OSError, staged_diff.DiffError) as error:
        raise Refused(f"the upstream head {now} cannot be checked: {error}") from error


def walked(bare: Path, args: list[str]) -> list[tuple[str, str, str]]:
    """Returns:
        (commit, tree, parents space-joined) of every commit git rev-list
        args lists in bare, in its order.
    """
    listed = staged_diff.git(bare, ["rev-list", "--no-commit-header", "--format=%H %T %P", *args], None).decode("ascii").splitlines()
    return [(commit, tree, " ".join(rest)) for commit, tree, *rest in (line.split() for line in listed if line)]


def approved(known: dict[str, dict], fact: tuple[str, str, str]) -> bool:
    return committing.approved_commit(known, *fact)


def gap_of(history: History, fact: tuple[str, str, str], seen: set[tuple[str, str]]) -> str:
    """Returns:
        "" when the commit itself is covered, else the first commit that
        is not: an approved() commit is, a merge approved in the RESOLUTION
        view only with its second parent's side closed (unreviewed()); a
        merge the ledger lacks is, when it is a merge of two parents whose
        tree is the remerged() tree of them, an empty remerge-diff, and its
        second parent's side is closed. A merge approved in the first-parent
        view, or by a tree-commit ask, whose operator saw the diff against
        its first parent, covers its own second parent.
    """
    commit, tree, parents = fact
    inner = parents.split()
    if approved(history.known, fact):
        resolved = len(inner) > 1 and history.known[commit].get("view", "") == RESOLUTION
        if not resolved:
            return ""
    elif len(inner) != 2 or staged_diff.remerged(history.bare, inner) != tree:
        return commit
    if len(inner) != 2:
        return commit
    return unreviewed(history, inner[0], inner[1], seen)


def unreviewed(history: History, first: str, second: str, seen: set[tuple[str, str]]) -> str:
    """Args:
        first, second: the parents of a merge.
        seen: the parent pairs already walked, which this call adds to.

    Returns:
        The first commit of git rev-list --first-parent second --not the
        merge bases of first and second, newest first, that gap_of() finds
        uncovered, or what gap_of() names below it; the walk ends at the
        first commit upstreamed() counts as reviewed, with every commit
        below it; "" when there is none.
    """
    if (first, second) in seen:
        return ""
    seen.add((first, second))
    try:
        bases = staged_diff.git(history.bare, ["merge-base", "--all", first, second], None).decode("ascii").split()
    except staged_diff.DiffError:
        bases = []
    for fact in walked(history.bare, ["--first-parent", second, "--not", *bases]):
        if upstreamed(history, fact[0]):
            return ""
        gap = gap_of(history, fact, seen)
        if gap:
            return gap
    return ""


def born_head(cwd: Path) -> str:
    """Returns:
        The commit HEAD's branch names, "" while it has no commit yet;
        Refused for a detached HEAD.
    """
    return git(cwd, ["for-each-ref", "--format=%(objectname)", git(cwd, ["symbolic-ref", "HEAD"])])


def bound_parents(cwd: Path, head: str) -> str:
    """Returns:
        The parents the reviewed commit gets, as the review binds them: head,
        then each commit MERGE_HEAD names while a merge is in progress,
        space-joined; head alone otherwise. Refused for a MERGE_HEAD line that
        is no full object id or a merge on a branch with no commit yet.
    """
    path = Path(git(cwd, ["rev-parse", "--path-format=absolute", "--git-path", "MERGE_HEAD"]))
    try:
        merged = path.read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return head
    except OSError as error:
        raise Refused(f"MERGE_HEAD cannot be read: {error}") from error
    if not head or not merged or not all(staged_diff.OBJECT_ID.fullmatch(sha) for sha in merged):
        raise Refused("MERGE_HEAD names no full commit ids on top of a born branch; finish or abort the merge first")
    return " ".join([head, *merged])


def reviewed_diff(cwd: Path, tree: str, parents: str, view: str, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    """Args:
        parents: the parents the review binds, space-joined.
        view: reviewed_view() of them.

    Returns:
        staged_diff.remerge_review() of tree for RESOLUTION, else
        staged_diff.commit_tree_review() against the second parent for
        UPSTREAM_VIEW and against the first parent otherwise, each entry
        marked with its provenance.reviewed_marks(); Refused when it cannot
        be read.
    """
    try:
        if view == RESOLUTION:
            diff, sealed, files = staged_diff.remerge_review(cwd, tree, parents.split(), rules)
            against = []
        else:
            against = parents.split()[1:2] if view == UPSTREAM_VIEW else parents.split()[:1]
            diff, sealed, files = staged_diff.commit_tree_review(cwd, tree, against, rules)
        return provenance.marked(diff, provenance.reviewed_marks(cwd, tree, parents.split(), against)), sealed, files
    except (OSError, ValueError, staged_diff.DiffError) as error:
        raise Refused(f"the staged diff cannot be read: {error}") from error
