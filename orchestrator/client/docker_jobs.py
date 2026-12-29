"""Returns:
    The admission and run of a Docker job (requirement 282): an operator row
    whose signed command is

        kvb-docker-job --repo <git dir> --tree <sha> --commit <sha>
            [--review <id> --worktree <path> --branch <name>] -- <argv>...

    which only the rootless runner under its own user claims (ours()). The
    tree is the operator's: either the row itself is an approval the
    operator signed, never a rule, or --review names an approved review card
    whose signature binds that repository, worktree, branch and tree.
    refusal() refuses before any Docker call; run() checks the tree out into
    the runner's own workspace (docker_workspace.checkout()), checks the
    compose config against Quality's policy (docker_policy) and the files
    the argv names outside of the checkout against the signed card
    (outside()), waits for the queue slot the hub holds for it in the
    operator's council (admission(), requirement 284), checks those files
    again and only then hands the argv to the runner's execute() under a
    Lease, which stops it once the grant is gone.
"""

from __future__ import annotations

import csv
import itertools
import os
import re
import shlex
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import commandpaths
import docker_policy
import docker_status
import docker_workspace
import filemarks
import shown_files
import signing
import verifier

WORD = signing.DOCKER_JOB
OBJECT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
TEXT = re.compile(r"[^\x00-\x1f\x7f]{1,4096}")
REQUIRED = ("--repo", "--tree", "--commit")
CARD = ("--review", "--worktree", "--branch")
REFUSED = "refused"
SCOPE = {"scope": signing.DOCKER_SCOPE}
VM_PROFILE = "the VM profile"
VM_ONLY = (
    ("swarm", re.compile(r"(?i)(?<![a-z])(?:swarm|roundtrip)")),
    ("NFS", re.compile(r"(?i)(?<![a-z])nfs")),
    ("LUKS", re.compile(r"(?i)(?<![a-z])(?:luks|cryptsetup)")),
    ("filesystem-axis", re.compile(r"(?i)filesystem\w*=(?:btrfs|zfs|ext4)|(?<![a-z])(?:losetup|mkfs)")),
    ("GPU", re.compile(r"(?i)(?<![a-z])gpus?(?![a-z])")),
)
JOB_ENV = ("DOCKER_HOST", "XDG_RUNTIME_DIR", "HOME")
FAILED = "failed"
GRANTED = "granted"
ENDED = "ended"
WAITING = ("asked", "held")
BEAT = 2.0
LOST_SECONDS = 30.0
HIDDEN = (filemarks.UNREADABLE, filemarks.CLOSED)
UNSEEN = (filemarks.ABSENT, *HIDDEN)
NO_FILE = frozenset((*filemarks.NOTHING, *UNSEEN))
VOLUME = re.compile(r"(?:-[ditqPT]*v=?|--volume=)([^:]+):(?!:).*")
MOUNT = re.compile(r"--mount=(.+)")
SOURCE = re.compile(r"(?i)(?:source|src|volume-opt=device)=(.+)")
DEVICE = re.compile(r"(?:-o=?|--opt=)device=(.+)")
VALUED = re.compile(r"-[ditqPT]*v|--volume|--mount|-o|--opt")
VARIABLE = re.compile(r"\$(?:\{\w+\}|\w+)?")
OWN = re.compile(r"/dev/(?:stdin|stdout|stderr|fd/[0-9]+)|/proc/(?:self|thread-self)/fd/[0-9]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
UNMOUNTED = f"{REFUSED}: this runner does not see {{}} as the card showed it, so no container may mount it; put it into the repository or into a folder both users can read"
EXPANDABLE = f"{REFUSED}: {{}} reads like a mount and holds a $, which a shell may replace; write its path out"
NO_GRANT = 1
UNADMITTED = "this runner has no admission route to the hub, so no queue slot can grant the job"
LOST_HUB = f"lost the hub: no answer for {LOST_SECONDS:g} s"


class Spec(NamedTuple):
    repo: str
    tree: str
    commit: str
    review: str | None
    worktree: str
    branch: str
    argv: list[str]


class Docker(NamedTuple):
    """Args:
        workspaces: the runner's own workspace root, e.g.
            /var/lib/kvb-runner/workspaces.
        policy: Quality's policy file, docker_policy.POLICY outside tests.
        review: the hub's served review of an id (GET /api/reviews/<id>):
            status, tree, diff_sha256 and proof.
        owner: the uid that owns the policy file, 0 outside tests.
        docker: the docker client program.
        admit: the hub's admission of a job id (POST
            /api/runner/<id>/admit with {"workdir"}): {"state", "reason"};
            None refuses every job, as no slot can grant it.
    """

    workspaces: Path
    policy: Path
    review: Callable[[str], dict]
    owner: int = 0
    docker: str = "docker"
    admit: Callable[[str, dict], dict] | None = None


class Lease:
    """
    Args:
        report: the job's report to the hub; its reply carries cancel and
            why once the hub took the grant back.
        clock: monotonic seconds.
    """

    def __init__(self, report: Callable[[dict], object], clock: Callable[[], float] = time.monotonic) -> None:
        self.report = report
        self.clock = clock
        self.heard = clock()
        self.ended: str | None = None

    def __call__(self, result: dict) -> object:
        """Returns:
            The hub's reply to the report; for a running job that the hub
            told to stop, or whose reports found no hub for LOST_SECONDS,
            {"cancel": true, "why"}, on which the runner stops it, with
            ended set to that why.
        """
        reply = self.report(result)
        if result.get("code") is not None or result.get("refused"):
            return reply
        if isinstance(reply, dict) and reply:
            self.heard = self.clock()
            if reply.get("cancel"):
                self.ended = str(reply.get("why") or "cancelled")
            return reply
        if self.clock() - self.heard > LOST_SECONDS:
            self.ended = LOST_HUB
            return {"cancel": True, "why": LOST_HUB}
        return reply


def ours(job: dict, docker: Docker | None) -> bool:
    """Returns:
        Whether this runner claims the listed job: the rootless runner
        (docker set) only Docker jobs, the operator's runner every job but
        those, which it leaves queued for the rootless one.
    """
    return (job.get("kind") is None and signing.docker_row(job.get("command"))) == (docker is not None)


def options(words: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    if len(words) % 2:
        raise signing.Refused(f"the Docker job's options {words} are no --name value pairs")
    for name, value in zip(words[::2], words[1::2], strict=True):
        if name not in (*REQUIRED, *CARD) or name in found:
            raise signing.Refused(f"the Docker job names {name} twice or names no option of {[*REQUIRED, *CARD]}")
        found[name] = value
    return found


def plain(argv: list[str]) -> list[str]:
    """Raises:
        signing.Refused for a word with a control character, such as a
        line break, at which sources() would stop reading it.
    """
    broken = next(filter(CONTROL.search, argv), None)
    if broken is not None:
        raise signing.Refused(f"the Docker job's word {broken!r} holds a control character; use a script of the repository instead")
    return argv


def parse(command: str) -> Spec:
    """Args:
        command: the signed command of a Docker job.

    Returns:
        Its repository, tree, commit, review card fields and argv.

    Raises:
        signing.Refused naming the missing signature for a job without
        repository, tree or commit, and for every other malformed part.
    """
    try:
        words = shlex.split(command)
    except ValueError as error:
        raise signing.Refused(f"the Docker job is no shell word list: {error}") from error
    if words[:1] != [WORD] or "--" not in words:
        raise signing.Refused(f"a Docker job reads {WORD} <options> -- <argv>")
    split = words.index("--")
    found, argv = options(words[1:split]), plain(words[split + 1:])
    missing = [name for name in REQUIRED if name not in found]
    if missing:
        raise signing.Refused(f"no operator-signed tree: the Docker job names no {' and no '.join(missing)}, so nothing binds the tree it would run")
    if not argv:
        raise signing.Refused("the Docker job names no argv after --")
    card = [name for name in CARD if name in found]
    if card and len(card) != len(CARD):
        raise signing.Refused(f"a review card needs {', '.join(CARD)} together")
    if not os.path.isabs(found["--repo"]) or not TEXT.fullmatch(found["--repo"]):
        raise signing.Refused(f"--repo {found['--repo']!r} is no absolute path")
    if not OBJECT.fullmatch(found["--tree"]) or not OBJECT.fullmatch(found["--commit"]):
        raise signing.Refused("--tree and --commit name no full object ids")
    if card and (not signing.ID.fullmatch(found["--review"]) or not all(TEXT.fullmatch(found[name]) for name in CARD)):
        raise signing.Refused("--review names no review id, or --worktree or --branch is no plain text")
    return Spec(found["--repo"], found["--tree"], found["--commit"], found.get("--review"), found.get("--worktree", ""), found.get("--branch", ""), argv)


def vm_refusal(argv: list[str]) -> str | None:
    """Returns:
        Why a job core 073 routes to the VM profile (swarm, NFS, LUKS, the
        filesystem axis, GPU) is refused at entry, naming the VM profile;
        None for every other argv.
    """
    for what, pattern in VM_ONLY:
        if any(pattern.search(word) for word in argv):
            return f"{REFUSED}: a {what} job runs only in {VM_PROFILE}, which this host does not offer yet; the rootless runner started no container for it (requirement 282, core 073)"
    return None


def signed_tree(job: dict, spec: Spec, trust: verifier.Trust, docker: Docker, now: float) -> None:
    """Raises:
        signing.Refused unless the operator signed the tree: without
        --review the row's own proof, which refusal() of the runner already
        verified, must be an approval, never a rule; with --review the
        served review must be approved for exactly this tree and its proof
        an approval of signing.review_item() of these fields, used here for
        the first time.
    """
    if spec.review is None:
        proof = job.get("proof")
        payload = proof.get("payload") if isinstance(proof, dict) else None
        if not isinstance(payload, dict) or payload.get("kind") != "approve":
            raise signing.Refused(f"tree {spec.tree} carries no operator signature: a rule approved this row, and a rule never signs a tree; approve the row yourself or name an approved review card with --review")
        return
    review = docker.review(spec.review)
    if not isinstance(review, dict) or review.get("status") != "approved":
        raise signing.Refused(f"tree {spec.tree} carries no operator signature: review {spec.review} is not approved")
    if review.get("tree") != spec.tree:
        raise signing.Refused(f"tree mismatch: review {spec.review} signed tree {review.get('tree')}, not tree {spec.tree} this job names")
    item = signing.review_item(spec.review, spec.repo, spec.worktree, spec.branch, spec.tree, str(review.get("diff_sha256", "")))
    verifier.check_approved(review.get("proof"), item, "", trust, now)


def refusal(job: dict, trust: verifier.Trust, docker: Docker | None, now: float) -> str | None:
    """Args:
        job: a claimed job whose row signature the runner's refused()
            already verified.
        trust: the pinned keys, the runner's replay store and the origin.
        docker: the rootless runner's settings, None for the operator's
            runner, which never claims a Docker job.
        now: the current time in epoch seconds.

    Returns:
        Why the Docker job must not start, before any Docker call: no
        repository, tree or commit, a tree the operator did not sign
        (signed_tree()), a VM-only argv (vm_refusal()), or no readable
        policy file; None once it may be checked out.
    """
    if docker is None:
        return None
    try:
        spec = parse(job["command"])
        signed_tree(job, spec, trust, docker, now)
        vm = vm_refusal(spec.argv)
        if vm:
            return vm
        docker_policy.load(docker.policy, docker.owner)
    except (signing.Refused, OSError, ValueError, TypeError, KeyError) as error:
        return f"{REFUSED}: {error}"
    return None


def job_env(own: dict[str, str]) -> dict[str, str]:
    return {key: own[key] for key in JOB_ENV if key in own}


def workdir_of(spec: Spec) -> str:
    """Returns:
        The directory the queue lines the job up in: its review card's
        worktree, else the repository, the work tree above a .git dir.
    """
    if spec.worktree:
        return spec.worktree
    repo = Path(spec.repo)
    return str(repo.parent if repo.name == ".git" else repo)


def admission(job: dict, spec: Spec, docker: Docker, wait: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> str | None:
    """Args:
        job: the claimed Docker job with its id.
        spec: parse() of its command.
        docker: the rootless runner's settings; docker.admit asks the hub.
        wait: sleeps BEAT seconds between two asks.
        clock: monotonic seconds.

    Returns:
        None once the hub tells the queue slot it holds for the job in the
        operator's council granted; else why the job starts no container:
        no admission route (UNADMITTED), the hub ended the admission (its
        reason), refused the ask, answered no known state, or did not answer
        for LOST_SECONDS.
    """
    if docker.admit is None:
        return UNADMITTED
    heard = clock()
    while True:
        try:
            reply = docker.admit(job["id"], {"workdir": workdir_of(spec)})
        except urllib.error.HTTPError as error:
            return f"the hub refused the admission: {error}"
        except (OSError, ValueError, TypeError):
            if clock() - heard > LOST_SECONDS:
                return LOST_HUB
            wait(BEAT)
            continue
        heard = clock()
        state = reply.get("state") if isinstance(reply, dict) else None
        if state == GRANTED:
            return None
        if state == ENDED:
            return f"no queue slot: {reply.get('reason')}"
        if state not in WAITING:
            return f"no queue slot: the hub answered the state {state!r}"
        wait(BEAT)


def beyond(named: list[str], workspace: Path) -> list[str]:
    """Returns:
        Each path one of the named may stand for in the workspace that
        lies outside it, as it is written or once its links are followed,
        before or after each .. took a folder away, as Docker does it.
    """
    top = os.path.realpath(workspace)
    paths = dict.fromkeys(path for value in named for path in commandpaths.joined(value, top))
    return [path for path in paths if any(os.path.commonpath([top, place]) != top for place in (os.path.normpath(path), os.path.realpath(path), os.path.realpath(os.path.normpath(path))))]


def values(words: list[str]) -> list[str]:
    return [value for word in words for value in commandpaths.values_of(word)]


def sources(words: list[str]) -> list[str]:
    """Args:
        words: commandpaths.parts_of() a command.

    Returns:
        What it hands the Docker daemon as the source of a mount: with -v,
        --volume or --mount, or as the device of a volume, each option
        glued to its value, joined by = or before it as a word; the whole
        option when it holds a $.
    """
    named = []
    for option in (*words, *("=".join(pair) for pair in itertools.pairwise(words) if VALUED.fullmatch(VARIABLE.sub("", pair[0])))):
        plain = option.replace("$", "")
        mount = MOUNT.fullmatch(plain)
        fields = next(csv.reader([mount[1]])) if mount else []
        matches = (VOLUME.fullmatch(plain), DEVICE.fullmatch(plain), *map(SOURCE.fullmatch, fields))
        named += [found[1] if plain == option else option for found in matches if found]
    return named


def same(path: str, shown: str | None) -> bool:
    """Args:
        shown: the mark the card listed for the path, None for none.

    Returns:
        Whether this user finds what the card showed, no file where the
        card showed none either, as for a path of the container, one of
        the OWN open files of a process, or the runner's own Docker
        socket in a folder closed to who drew the card; never for a path
        that is filemarks.shifting().
    """
    if filemarks.shifting(path):
        return False
    now = filemarks.mark_of(path, False)
    if shown is None:
        return now in (*UNSEEN, filemarks.FOLDER) or (now == filemarks.DEVICE and OWN.fullmatch(path) is not None)
    return (shown in NO_FILE and now in UNSEEN) or (shown in HIDDEN and filemarks.own_socket(path)) or filemarks.changed([[path, shown]]) is None


def mountable(path: str, shown: str | None) -> bool:
    """Returns:
        Whether the daemon, which opens the path outside this user's view
        of /home and /tmp, finds what the card showed: same(), but never
        for a path the card did not show, that this user cannot see or
        that holds a .., which the daemon resolves before any link.
    """
    now = filemarks.mark_of(path, False)
    return shown not in (None, filemarks.ABSENT) and os.path.normpath(path) == path and same(path, shown) and (now not in UNSEEN or now == shown == filemarks.UNREADABLE)


def unmountable(mounts: list[str], listed: dict[str, str], workspace: Path) -> str | None:
    """Args:
        mounts: the sources() of the argv.
        listed: each path of the card's list with its mark.
        workspace: the checkout of the signed tree the argv runs in.

    Returns:
        Why one of the mounts must not reach the daemon: it holds a $, or it
        lies beyond() the workspace and is not mountable(). None otherwise.
    """
    expandable = next((mount for mount in mounts if "$" in mount), None)
    if expandable:
        return EXPANDABLE.format(repr(expandable))
    unmounted = next((path for path in beyond(mounts, workspace) if not mountable(path, listed.get(path))), None)
    return UNMOUNTED.format(repr(unmounted)) if unmounted else None


def outside(job: dict, spec: Spec, workspace: Path) -> str | None:
    """Args:
        job: the claimed Docker job, whose card's list is signed.
        spec: parse() of its command.
        workspace: the checkout of the signed tree the argv runs in.

    Returns:
        Why the argv must not run: one of its sources() is unmountable(), or
        another path it names beyond() the workspace is not the same() as on
        the card. None otherwise, and for a job no card listed files for.
    """
    if job["shown"] is None:
        return None
    listed = {path: mark for path, _, _, mark in job["shown"]["files"]}
    words = commandpaths.parts_of(shlex.join(spec.argv))
    refused = unmountable(sources(words), listed, workspace)
    if refused:
        return refused
    other = next((path for path in beyond(values(words), workspace) if not same(path, listed.get(path))), None)
    if other:
        return (filemarks.CHANGED if other in listed else shown_files.UNLISTED).format(repr(other))
    return None


def stop_containers(job_id: str, docker: Docker, env: dict[str, str]) -> list[str]:
    """Returns:
        The ids of the job's running containers (docker_status.sample()),
        each stopped with `docker stop`.
    """
    found = [entry["id"] for entry in docker_status.sample(docker.docker, docker.workspaces, env) if entry["job"] == job_id and entry["state"] == "running"]
    if found:
        docker_status.read([docker.docker, "stop", *found], env)
    return found


def run(job: dict, docker: Docker, report: Callable[[dict], object], execute: Callable[[dict, Callable[[dict], object]], int | None]) -> int | None:
    """Args:
        job: the claimed Docker job refusal() admitted.
        docker: the rootless runner's settings.
        report: the job's report to the hub.
        execute: the runner's execute() of a command row and the report it
            sends through.

    Returns:
        execute()'s code of the argv, shell-quoted, run in the runner's own
        checkout of the signed tree once admission() granted its queue
        slot, reported through a Lease; once the Lease ended, the job's
        containers are stopped (stop_containers()). None after a refusal
        reported to the hub: the checkout failed or its tree is not the
        signed one, the compose config cannot be read, an entry breaks
        Quality's policy, which the refusal names, or outside() refuses,
        before the wait or after it; None too after a failure
        reported with NO_GRANT and the reason when no grant came, and no
        container started.
    """
    spec = parse(job["command"])
    env = job_env(dict(os.environ))
    try:
        workspace = docker_workspace.checkout(spec.repo, spec.commit, spec.tree, docker.workspaces, job["id"])
        policy = docker_policy.load(docker.policy, docker.owner)
        problem = docker_policy.config_problem(docker_policy.compose_config(workspace, docker.docker, env), policy, workspace)
    except (signing.Refused, OSError) as error:
        problem = str(error)
    refused = f"{REFUSED}: {problem}" if problem else outside(job, spec, workspace)
    if refused:
        report({"output": refused, "code": None, "refused": True})
        return None
    denied = admission(job, spec, docker)
    if denied:
        report({"output": f"{FAILED}: {denied}; the rootless runner started no container for it (requirement 284)", "code": NO_GRANT, "refused": False})
        return None
    late = outside(job, spec, workspace)
    if late:
        report({"output": late, "code": None, "refused": True})
        return None
    lease = Lease(report)
    code = execute({**job, "command": shlex.join(spec.argv), "directory": str(workspace)}, lease)
    if lease.ended:
        stop_containers(job["id"], docker, env)
    return code
