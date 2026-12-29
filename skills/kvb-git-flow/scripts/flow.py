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
        a running kvb-org-queue job in it, or settings of its own that name
        a filter, hook or merge driver waits (grey). No hook runs. A conflict is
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
import fcntl
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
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
FILES_SHOWN = 20
SCRIPT_SECONDS = 60
REFUSED = 2
BUSY = 75
HOOK_TEXT = Path(__file__).with_name(f"{HOOK}.sh").read_text(encoding="utf-8")


def module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


merging = module("kvb_git_flow_merging", Path(__file__).with_name("merging.py"))
Failed, first_line, git, git_out = merging.Failed, merging.first_line, merging.git, merging.git_out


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


def register_workers(worktree: Path) -> list[str]:
    rows = module("kvb_git_flow_rasci", RASCI).merged(False)
    return sorted({row["worker"] for row in rows.values() if row.get("worker") and merging.inside(row.get("workdir"), worktree)})


def flows_module(hub: Path) -> ModuleType:
    if not (hub / "kvb_orchestrator" / "flows.py").is_file():
        raise Failed(f"{hub} holds no kvb_orchestrator/flows.py; install the Orchestrator or pass --hub")
    sys.path.insert(0, str(hub))
    flows = importlib.import_module("kvb_orchestrator.flows")
    if not hasattr(flows, "Run"):
        raise Failed(f"{hub} holds an older kvb_orchestrator/flows.py than this script; run 'make install'")
    return flows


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


def survey(repo: str, edges_store: object) -> tuple[dict[str, Path] | str, str]:
    """Returns:
        (worktrees() of repo, or why git could not list them; hook_state(),
        or why the hook is not installed).
    """
    try:
        places: dict[str, Path] | str = merging.worktrees(Path(repo))
    except Failed as error:
        places = str(error)
    try:
        hook = hook_state(Path(repo), edges_store.listed())
    except (Failed, OSError) as error:
        hook = f"not installed: {error}"
    return places, hook


def announced(edge: dict, done: dict, worktree: Path | None, host: Host) -> list[str]:
    """Args:
        edge: the edge as stored before this run.
        done: what attempt() made of it.
        worktree: the target's worktree, None without one.

    Returns:
        What failed while raising the card and the calls of a new conflict
        or closing the card of one that is gone.
    """
    if done["result"] == "conflict" and not done.get("again"):
        return conflict_notices(edge, done, worktree, host)
    if edge["result"] == "conflict" and done["result"] in ("merged", "up-to-date"):
        code, output = host.run([sys.executable, str(OPERATOR), "done", f"flow-{edge['id']}", "--session", SENDER])
        return [f"closing flow-{edge['id']}: {first_line(output)}"] if code else []
    return []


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
        if edge["repo"] not in checked:
            checked[edge["repo"]], hooks[edge["repo"]] = survey(edge["repo"], edges_store)
        places = checked[edge["repo"]]
        done = merging.attempt(edge, places, jobs)
        worktree = None if isinstance(places, str) else places.get(edge["to"])
        notices += announced(edge, done, worktree, host)
        if not edge["mirrored"] and worktree is not None:
            problem = mirror(host.pkgmgr, worktree, edge["from"], True)
            if problem is None:
                edges_store.mirror_done(edge["id"])
            else:
                notices.append(f"mirror of edge {edge['id']}: {problem}")
        edges_store.record(flows.Run(edge=edge["id"], result=done["result"], reason=done["reason"], files=done["files"], behind=done["behind"], heads=done["heads"], now=now))
        report.append({key: edge[key] for key in ("id", "repo", "from", "to")} | {key: done[key] for key in ("result", "reason", "files", "behind")})
    return {"edges": report, "hooks": hooks, "notices": notices}


def pkgmgr_flow(pkgmgr: str, worktree: Path) -> tuple[dict | None, str]:
    """Returns:
        (the flow file of worktree with its pull and push lists, None when
        pkgmgr fails or names no such file; pkgmgr's output).
    """
    code, output = run_script([pkgmgr, "worktree", "flow", str(worktree), "--json"])
    try:
        flow = json.loads(output) if code == 0 else None
    except ValueError:
        flow = None
    if not isinstance(flow, dict) or flow.get("source") == "invalid" or not isinstance(flow.get("pull"), list) or not isinstance(flow.get("push"), list):
        return None, output
    return flow, output


def side_flags(side: str, names: list[str]) -> list[str]:
    return [part for name in names for part in (f"--{side}", name)] or [f"--no-{side}"]


def mirror(pkgmgr: str, worktree: Path, source: str, joined: bool) -> str | None:
    """Args:
        joined: True puts source on the pull list of worktree's pkgmgr
            flow.yml, False takes it off; the push list stays.

    Returns:
        Why the flow file could not be read or written, None once it holds
        the wanted pull list.
    """
    flow, output = pkgmgr_flow(pkgmgr, worktree)
    if flow is None:
        return f"pkgmgr worktree flow {worktree} failed: {first_line(output)}"
    if (source in flow["pull"]) == joined:
        return None
    pull = [*flow["pull"], source] if joined else [name for name in flow["pull"] if name != source]
    code, output = run_script([pkgmgr, "worktree", "flow", "set", str(worktree), *side_flags("pull", pull), *side_flags("push", flow["push"])])
    return None if code == 0 else f"pkgmgr worktree flow set {worktree} failed: {first_line(output)}"


def write_sources(repo: Path, edges: list[dict]) -> None:
    """Args:
        edges: every edge; the source branches of those of repo go to the
            list its reference-transaction hook reads, when that changes.
    """
    current = Path(git_out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")) / SOURCES
    listed = "".join(f"{name}\n" for name in sorted({edge["from"] for edge in edges if edge["repo"] == str(repo)}))
    if current.is_symlink():
        raise Failed(f"{current} is a link; remove it")
    if not current.is_file() or current.read_text(encoding="utf-8") != listed:
        current.write_text(listed, encoding="utf-8")


def hook_state(repo: Path, edges: list[dict]) -> str:
    """Returns:
        How the repository's reference-transaction hook stands, after the
        list of its source branches the hook reads was written: installed
        or current when it is ours, kept when the repository has one of
        its own or a core.hooksPath, so the timer alone serves it.
    """
    write_sources(repo, edges)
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
    notes = [f"branch {name} does not exist yet; apply waits until it does" for name in (args.source, args.target) if merging.tip(repo, name) is None]
    target = merging.worktrees(repo).get(args.target)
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
    target = merging.worktrees(repo).get(args.target)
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


def status_line(row: dict) -> str:
    waits = f", busy: {row['live']['busy']}" if row["live"]["busy"] else ""
    return f"{edge_line(row)} behind now: {row['live']['behind']}{waits}"


def cmd_status(args: argparse.Namespace) -> int:
    _, edges = store(args)
    try:
        jobs: list[dict] | str = queue_jobs()
    except Failed as error:
        jobs = str(error)
    checked: dict[str, dict[str, Path]] = {}
    rows = [{**edge, "live": merging.live_state(edge, checked, jobs)} for edge in edges.listed()]
    emit(args, {"edges": rows}, [status_line(row) for row in rows] or ["no flows"])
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
