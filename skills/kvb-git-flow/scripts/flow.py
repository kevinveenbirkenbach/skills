#!/usr/bin/env python3
"""
Args:
    add --repo R --from A --to B: store the edge A -> B of the repository R
        (any worktree of it; the main worktree's path is stored). A second
        identical edge, an edge onto itself and one that closes a cycle,
        directly or over other edges, are refused with exit 2. When B has a
        worktree, A joins the pull list of its pkgmgr flow.yml (`pkgmgr
        worktree flow set`); the reference-transaction hook is installed
        unless R has such a hook of its own or a core.hooksPath.
    remove --repo R --from A --to B: drop the edge and A from B's pull
        list; exit 2 when no such edge exists.
    list: every edge with its last run, result, reason and conflicting
        files, as stored.
    status: list, plus per edge the commits the target lacks now, the
        target's worktree and why it is busy; changes nothing.
    apply: per repository in topological order, merge every edge whose
        source has commits the target lacks: `git merge --no-edit
        --no-verify <source>` in the target's worktree, in a temporary
        worktree removed afterwards when it has none. A target worktree with
        tracked changes, an unfinished merge, cherry-pick, revert or rebase,
        or a running kvb-org-queue job in it waits (grey). A conflict is
        aborted, leaves the target unchanged, turns the edge red with its
        files, raises a kvb-org-operator decision row and radios a call to
        every agent the kvb-org-rasci register places in that worktree; it
        is retried only once a side moved. Nothing is ever pushed. Exit 75
        while another apply runs.
    --jobs DIR (apply): the hub's spool of signed Run now requests; each
        file is removed, the run applies every edge.
    --json: print JSON instead of text.
    --state DIR: the hub's state directory holding flows.db,
        ~/.local/state/kvb-orchestrator unless given; it must exist.
    --hub DIR: the installed Orchestrator holding kvb_orchestrator,
        ~/.local/share/kvb-orchestrator unless given.
    --pkgmgr PATH: the pkgmgr binary, pkgmgr on PATH unless given.
    --session ID: the caller where CLAUDE_CODE_SESSION_ID is unset.

Returns:
    Exit 0 done, 1 an environment failure, 2 refused, 75 apply busy.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

HUB = Path.home() / ".local" / "share" / "kvb-orchestrator"
STATE = Path.home() / ".local" / "state" / "kvb-orchestrator"
SKILLS = Path(__file__).resolve().parents[2]
QUEUE = Path.home() / ".agents" / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
RADIO = SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
OPERATOR = SKILLS / "kvb-org-operator" / "scripts" / "operator.py"
UNIT = "kvb-orchestrator-flows.service"
HOOK = "reference-transaction"
HOOK_MARK = "KVB_GIT_FLOW=nudge"
SOURCES = "kvb-git-flow-sources"
SENDER = "kvb-git-flow"
LOCK = "flows.lock"
GIT = ("git", "-c", "maintenance.auto=false")
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
FILES_SHOWN = 20
SCRIPT_SECONDS = 60
REFUSED = 2
BUSY = 75
HOOK_TEXT = Path(__file__).with_name(f"{HOOK}.sh").read_text(encoding="utf-8")


class Failed(Exception):
    pass


class Refusal(Exception):
    pass


class Host(NamedTuple):
    """Args:
        jobs: the running kvb-org-queue jobs, each with workdir; raises
            Failed when the queue cannot be read.
        workers: the agent names the register places in a worktree.
        run: runs a sibling script's argv, returning exit code and output.
        pkgmgr: the pkgmgr binary.
    """

    jobs: Callable[[], list[dict]]
    workers: Callable[[Path], list[str]]
    run: Callable[[list[str]], tuple[int, str]]
    pkgmgr: str


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([*GIT, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, check=False)
    except OSError as error:
        return subprocess.CompletedProcess([*GIT, *args], 128, "", str(error))


def git_out(cwd: Path, *args: str) -> str:
    done = git(cwd, *args)
    if done.returncode:
        raise Failed(f"git {' '.join(args)} in {cwd}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def first_line(text: str) -> str:
    return (text.strip().splitlines() or [""])[0]


def shown(files: list[str]) -> str:
    names = [name.encode("unicode_escape").decode("ascii") if not name.isprintable() else name for name in files[:FILES_SHOWN]]
    more = f" and {len(files) - FILES_SHOWN} more" if len(files) > FILES_SHOWN else ""
    return ", ".join(names) + more


def run_script(argv: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=SCRIPT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stdout + done.stderr).strip()


def queue_jobs() -> list[dict]:
    code, output = run_script([sys.executable, str(QUEUE), "list", "--json"])
    if code:
        raise Failed(f"queue.py list failed: {first_line(output)}")
    try:
        rows = json.loads(output)
    except ValueError as error:
        raise Failed(f"queue.py list printed no JSON: {error}") from None
    return [row for row in rows if isinstance(row, dict) and row.get("status") == "active"]


def module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def inside(path: object, worktree: Path) -> bool:
    if not isinstance(path, str) or not path:
        return False
    resolved = Path(path).resolve()
    return resolved == worktree or worktree in resolved.parents


def register_workers(worktree: Path) -> list[str]:
    rows = module("kvb_git_flow_rasci", RASCI).merged(False)
    return sorted({row["worker"] for row in rows.values() if row.get("worker") and inside(row.get("workdir"), worktree)})


def flows_module(hub: Path) -> ModuleType:
    if not (hub / "kvb_orchestrator" / "flows.py").is_file():
        raise Failed(f"{hub} holds no kvb_orchestrator/flows.py; install the Orchestrator or pass --hub")
    sys.path.insert(0, str(hub))
    return importlib.import_module("kvb_orchestrator.flows")


def store(args: argparse.Namespace) -> tuple[ModuleType, object]:
    if not args.state.is_dir():
        raise Failed(f"the Orchestrator state {args.state} does not exist; install the Orchestrator or pass --state")
    flows = flows_module(args.hub)
    return flows, flows.Flows(args.state / flows.FLOWS_DB)


def main_worktree(path: Path) -> Path:
    if not path.is_dir():
        raise Refusal(f"{path} is no directory")
    listing = git(path, "worktree", "list", "--porcelain")
    if listing.returncode:
        raise Refusal(f"{path} is no git repository: {first_line(listing.stderr)}")
    return Path(listing.stdout.splitlines()[0].removeprefix("worktree "))


def worktrees(repo: Path) -> dict[str, Path]:
    """Returns:
        Each checked-out local branch of repo with its worktree, the
        prunable ones left out.
    """
    found, path, branch, prunable = {}, None, None, False
    for line in [*git_out(repo, "worktree", "list", "--porcelain").splitlines(), ""]:
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line.startswith("branch refs/heads/"):
            branch = line.removeprefix("branch refs/heads/")
        elif line.startswith("prunable"):
            prunable = True
        elif not line:
            if path is not None and branch is not None and not prunable and path.is_dir():
                found[branch] = path
            path, branch, prunable = None, None, False
    return found


def tip(repo: Path, branch: str) -> str | None:
    done = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    return done.stdout.strip() if done.returncode == 0 else None


def job_in(worktree: Path, jobs: list[dict]) -> dict | None:
    return next((job for job in jobs if inside(job.get("workdir"), worktree)), None)


def busy(worktree: Path, jobs: list[dict] | str) -> str | None:
    """Args:
        jobs: the running queue jobs, or why the queue could not be read.

    Returns:
        Why a merge into worktree must wait: tracked changes, an unfinished
        merge or similar, a queue job running there, or an unread queue;
        None when it is free.
    """
    if git_out(worktree, "status", "--porcelain", "--untracked-files=no"):
        return f"uncommitted changes in {worktree}"
    git_dir = Path(git_out(worktree, "rev-parse", "--absolute-git-dir"))
    unfinished = [name for name in UNFINISHED if (git_dir / name).exists()]
    if unfinished:
        return f"unfinished {unfinished[0]} in {worktree}"
    if isinstance(jobs, str):
        return f"queue unknown, so {worktree} waits: {jobs}"
    job = job_in(worktree, jobs)
    return None if job is None else f"queue job {job.get('id')} runs in {worktree}"


def outcome(result: str, reason: str, behind: int | None, files: list[str] | None = None, heads: str | None = None) -> dict:
    return {"result": result, "reason": reason, "files": files or [], "behind": behind, "heads": heads}


def merge_in(worktree: Path, source: str, behind: int, heads: str) -> dict:
    done = git(worktree, "merge", "--no-edit", "--no-verify", source)
    if done.returncode == 0:
        return outcome("merged", "", behind)
    if git(worktree, "rev-parse", "--quiet", "--verify", "MERGE_HEAD").returncode == 0:
        files = git_out(worktree, "diff", "--name-only", "--diff-filter=U").splitlines()
        git_out(worktree, "merge", "--abort")
        return outcome("conflict", f"merging {source} conflicts in {len(files)} files", behind, files, heads)
    return outcome("waiting", f"git merge refused: {first_line(done.stderr or done.stdout)}", behind)


@contextlib.contextmanager
def scratch_worktree(repo: Path, branch: str) -> Iterator[Path]:
    root = Path(tempfile.mkdtemp(prefix="kvb-git-flow-"))
    place = root / "worktree"
    try:
        git_out(repo, "worktree", "add", "--quiet", str(place), branch)
        yield place
    finally:
        git(repo, "worktree", "remove", "--force", str(place))
        shutil.rmtree(root, ignore_errors=True)
        git(repo, "worktree", "prune")


def apply_edge(edge: dict, checked_out: dict[str, Path], jobs: list[dict] | str) -> dict:
    repo = Path(edge["repo"])
    source, target = tip(repo, edge["from"]), tip(repo, edge["to"])
    missing = [name for name, sha in ((edge["from"], source), (edge["to"], target)) if sha is None]
    if missing:
        return outcome("waiting", f"branch {missing[0]} does not exist in {repo}", None)
    behind = int(git_out(repo, "rev-list", "--count", f"{target}..{source}"))
    if behind == 0:
        return outcome("up-to-date", "", 0)
    heads = f"{source} {target}"
    if edge["result"] == "conflict" and edge["heads"] == heads:
        return {**outcome("conflict", edge["reason"], behind, edge["files"], heads), "again": True}
    worktree = checked_out.get(edge["to"])
    if worktree is None:
        with scratch_worktree(repo, edge["to"]) as place:
            return merge_in(place, edge["from"], behind, heads)
    reason = busy(worktree, jobs)
    if reason:
        return outcome("waiting", reason, behind)
    return merge_in(worktree, edge["from"], behind, heads)


def conflict_notices(edge: dict, done: dict, worktree: Path | None, host: Host) -> list[str]:
    """Returns:
        What failed while raising the hub card (a kvb-org-operator decision row flow-<id>) and the radio calls, in untrusted.parts() and ended by a refused part, to the agents in worktree.
    """
    place = f"{edge['from']} -> {edge['to']} in {edge['repo']}"
    files = shown(done["files"])
    card = [
        sys.executable, str(OPERATOR), "add", f"flow-{edge['id']}", "--dir", str(worktree or edge["repo"]),
        "--command", f"Merge conflict {place}: {files}",
        "--reason", f"kvb-git-flow aborted the merge and left {edge['to']} unchanged; the edge stays red until a side moves.",
        "--check", "decision", "--option", f"resolve=The agent in {edge['to']} merges {edge['from']} and resolves the files",
        "--option", "remove=Remove the edge in Artifacts Flow", "--recommended", "resolve", "--session", SENDER,
    ]
    code, output = host.run(card)
    failures = [f"card: {first_line(output)}"] if code else []
    for name in host.workers(worktree) if worktree is not None else []:
        text = f"kvb-git-flow: merging {place} conflicts in {files}; the merge was aborted, please merge {edge['from']} and resolve."
        for part in module("kvb_git_flow_untrusted", RADIO.with_name("untrusted.py")).parts(text):
            code, output = host.run([sys.executable, str(RADIO), "send", "call", part, "--to", name, "--session", SENDER])
            if code:
                failures.append(f"call {name}: {first_line(output)}")
                break
    return failures


def apply(flows: ModuleType, edges_store: object, host: Host, now: float) -> dict:
    """Returns:
        {edges, hooks, notices}: each edge in the order applied with its
        result, reason, files and behind; the hook state per repository; what
        failed while raising cards and calls.
    """
    try:
        jobs: list[dict] | str = host.jobs()
    except Failed as error:
        jobs = str(error)
    report, notices, hooks, checked = [], [], {}, {}
    for edge in flows.ordered(edges_store.listed()):
        repo = Path(edge["repo"])
        if edge["repo"] not in checked:
            try:
                checked[edge["repo"]] = worktrees(repo)
            except Failed as error:
                checked[edge["repo"]] = str(error)
            try:
                hooks[edge["repo"]] = hook_state(repo, edges_store.listed())
            except (Failed, OSError) as error:
                hooks[edge["repo"]] = f"not installed: {error}"
        places = checked[edge["repo"]]
        if isinstance(places, str):
            places, done = {}, outcome("waiting", places, None)
        else:
            try:
                done = apply_edge(edge, places, jobs)
            except Failed as error:
                done = outcome("waiting", str(error), None)
        if done["result"] == "conflict" and not done.get("again"):
            notices += conflict_notices(edge, done, places.get(edge["to"]), host)
        if edge["result"] == "conflict" and done["result"] in ("merged", "up-to-date"):
            code, output = host.run([sys.executable, str(OPERATOR), "done", f"flow-{edge['id']}", "--session", SENDER])
            if code:
                notices.append(f"closing flow-{edge['id']}: {first_line(output)}")
        if not edge["mirrored"] and edge["to"] in places:
            problem = mirror(host.pkgmgr, places[edge["to"]], edge["from"], True)
            if problem is None:
                edges_store.mirror_done(edge["id"])
            else:
                notices.append(f"mirror of edge {edge['id']}: {problem}")
        edges_store.record(flows.Run(edge=edge["id"], result=done["result"], reason=done["reason"], files=done["files"], behind=done["behind"], heads=done["heads"], now=now))
        report.append({key: edge[key] for key in ("id", "repo", "from", "to")} | {key: done[key] for key in ("result", "reason", "files", "behind")})
    return {"edges": report, "hooks": hooks, "notices": notices}


def mirror(pkgmgr: str, worktree: Path, source: str, joined: bool) -> str | None:
    """Args:
        joined: True puts source on the pull list of worktree's pkgmgr
            flow.yml, False takes it off; the push list stays.

    Returns:
        Why the flow file could not be read or written, None once it holds
        the wanted pull list.
    """
    code, output = run_script([pkgmgr, "worktree", "flow", str(worktree), "--json"])
    try:
        flow = json.loads(output) if code == 0 else None
    except ValueError:
        flow = None
    if not isinstance(flow, dict) or flow.get("source") == "invalid" or not isinstance(flow.get("pull"), list) or not isinstance(flow.get("push"), list):
        return f"pkgmgr worktree flow {worktree} failed: {first_line(output)}"
    if (source in flow["pull"]) == joined:
        return None
    pull = [*flow["pull"], source] if joined else [name for name in flow["pull"] if name != source]
    argv = [pkgmgr, "worktree", "flow", "set", str(worktree)]
    argv += [part for name in pull for part in ("--pull", name)] or ["--no-pull"]
    argv += [part for name in flow["push"] for part in ("--push", name)] or ["--no-push"]
    code, output = run_script(argv)
    return None if code == 0 else f"pkgmgr worktree flow set {worktree} failed: {first_line(output)}"


def hook_state(repo: Path, edges: list[dict]) -> str:
    """Returns:
        How the repository's reference-transaction hook stands, after the
        list of its source branches the hook reads was written: installed
        or current when it is ours, kept when the repository has one of
        its own or a core.hooksPath, so the timer alone serves it.
    """
    common = Path(git_out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    sources = sorted({edge["from"] for edge in edges if edge["repo"] == str(repo)})
    listed = "".join(f"{name}\n" for name in sources)
    current = common / SOURCES
    if not current.is_file() or current.read_text(encoding="utf-8") != listed:
        current.write_text(listed, encoding="utf-8")
    custom = git(repo, "config", "--get", "core.hooksPath").stdout.strip()
    if custom:
        return f"kept: core.hooksPath is {custom}; the timer alone serves {repo}"
    hook = Path(git_out(repo, "rev-parse", "--path-format=absolute", "--git-path", f"hooks/{HOOK}"))
    if hook.is_symlink() or (hook.exists() and HOOK_MARK not in hook.read_text(encoding="utf-8", errors="replace")):
        return f"kept: {hook} is the repository's own; the timer alone serves {repo}"
    if hook.is_file() and hook.read_text(encoding="utf-8") == HOOK_TEXT:
        return f"current: {hook}"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(HOOK_TEXT, encoding="utf-8")
    hook.chmod(0o755)
    return f"installed: {hook}"


def host_of(args: argparse.Namespace) -> Host:
    return Host(jobs=queue_jobs, workers=register_workers, run=run_script, pkgmgr=args.pkgmgr)


def caller(args: argparse.Namespace) -> str:
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or args.session or "host"


def emit(args: argparse.Namespace, data: object, text: list[str]) -> None:
    print(json.dumps(data, indent=1) if args.json else "\n".join(text))


def edge_line(edge: dict) -> str:
    ran = time.strftime("%Y-%m-%d %H:%M", time.localtime(edge["last_run"])) if edge.get("last_run") else "never"
    files = f" files: {shown(edge['files'])}" if edge.get("files") else ""
    reason = f" ({edge['reason']})" if edge.get("reason") else ""
    return f"#{edge['id']} {edge['repo']}: {edge['from']} -> {edge['to']} {edge.get('result') or 'not run'} {ran}{reason}{files}"


def cmd_add(args: argparse.Namespace) -> int:
    flows, edges = store(args)
    repo = main_worktree(args.repo.resolve())
    try:
        edge = edges.add(flows.NewEdge(repo=str(repo), source=args.source, target=args.target, added_by=caller(args), proof=None, now=time.time()))
    except flows.Refused as error:
        raise Refusal(str(error)) from None
    notes = [f"branch {name} does not exist yet; apply waits until it does" for name in (args.source, args.target) if tip(repo, name) is None]
    target = worktrees(repo).get(args.target)
    if target is not None:
        problem = mirror(args.pkgmgr, target, args.source, True)
        if problem is None:
            edges.mirror_done(edge["id"])
        notes.append(problem or f"{args.source} joined the pull list of {target}")
    notes.append(hook_state(repo, edges.listed()))
    emit(args, {"edge": edges.get(edge["id"]), "notes": notes}, [f"added {edge_line(edge)}", *notes])
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    flows, edges = store(args)
    repo = main_worktree(args.repo.resolve())
    try:
        edge = edges.remove(str(repo), args.source, args.target)
    except flows.Refused as error:
        raise Refusal(str(error)) from None
    notes = []
    target = worktrees(repo).get(args.target)
    if target is not None:
        notes.append(mirror(args.pkgmgr, target, args.source, False) or f"{args.source} left the pull list of {target}")
    notes.append(hook_state(repo, edges.listed()))
    emit(args, {"edge": edge, "notes": notes}, [f"removed {edge_line(edge)}", *notes])
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    _, edges = store(args)
    listed = edges.listed()
    emit(args, {"edges": listed}, [edge_line(edge) for edge in listed] or ["no flows"])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    _, edges = store(args)
    try:
        jobs: list[dict] | str = queue_jobs()
    except Failed as error:
        jobs = str(error)
    rows, checked = [], {}
    for edge in edges.listed():
        repo = Path(edge["repo"])
        live = {"behind": None, "worktree": None, "busy": None}
        try:
            if edge["repo"] not in checked:
                checked[edge["repo"]] = worktrees(repo)
            source, target = tip(repo, edge["from"]), tip(repo, edge["to"])
            if source and target:
                live["behind"] = int(git_out(repo, "rev-list", "--count", f"{target}..{source}"))
            place = checked[edge["repo"]].get(edge["to"])
            live["worktree"] = None if place is None else str(place)
            live["busy"] = None if place is None else busy(place, jobs)
        except Failed as error:
            live["busy"] = str(error)
        rows.append({**edge, "live": live})
    emit(args, {"edges": rows}, [f"{edge_line(row)} behind now: {row['live']['behind']}" + (f", busy: {row['live']['busy']}" if row["live"]["busy"] else "") for row in rows] or ["no flows"])
    return 0


def consume(jobs: Path | None) -> int:
    if jobs is None or not jobs.is_dir():
        return 0
    taken = sorted(jobs.glob("*.json"))
    for job in taken:
        job.unlink(missing_ok=True)
    return len(taken)


def cmd_apply(args: argparse.Namespace) -> int:
    flows, edges = store(args)
    with (args.state / LOCK).open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("flow: another apply runs", file=sys.stderr)
            return BUSY
        requested = consume(args.jobs)
        done = apply(flows, edges, host_of(args), time.time())
    lines = [edge_line({**edge, "last_run": time.time()}) for edge in done["edges"]]
    lines += [f"hook {repo}: {state}" for repo, state in done["hooks"].items()]
    lines += [f"notice: {notice}" for notice in done["notices"]]
    emit(args, {**done, "requested": requested}, lines or ["no flows"])
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Keep the branch flows of requirement 218 and merge new commits along them, locally only.")
    sub = root.add_subparsers(dest="cmd", required=True)
    commands = {"add": cmd_add, "remove": cmd_remove, "list": cmd_list, "status": cmd_status, "apply": cmd_apply}
    for name, func in commands.items():
        command = sub.add_parser(name)
        command.set_defaults(func=func)
        command.add_argument("--json", action="store_true")
        command.add_argument("--state", type=Path, default=STATE)
        command.add_argument("--hub", type=Path, default=HUB)
        command.add_argument("--pkgmgr", default="pkgmgr")
        command.add_argument("--session")
        if name in ("add", "remove"):
            command.add_argument("--repo", type=Path, required=True)
            command.add_argument("--from", dest="source", required=True)
            command.add_argument("--to", dest="target", required=True)
        if name == "apply":
            command.add_argument("--jobs", type=Path)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except Refusal as error:
        print(f"flow: refused: {error}", file=sys.stderr)
        return REFUSED
    except Failed as error:
        print(f"flow: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
