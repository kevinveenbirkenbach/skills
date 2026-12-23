from __future__ import annotations

import datetime
import itertools
import json
import os
import shlex
import socket
import sqlite3
from pathlib import Path

import review_github
import review_scope
import review_store
import review_tiers
from parsers import SEVERITIES
from review_lenses import BLOCKING

CLEAN = "clean"
BLOCKED = "blocked"
PENDING = "pending"
UNJUDGED = "unjudged"
WAIVED = "waived"
MISSING = "missing"
CONFIRMED = "confirmed"
REFUTED = "refuted"
WAIVE = "Waive"
KEEP = "Keep blocked"
SPEND, REREAD, SPENT = "waive", "waived", "confirmed"
HUB_SECONDS = 10
OPERATORS = ("&&", "||", ";", "|")
PUSHED = "pushed:"
FLAGS = ("--check", "--dir", "--command")
PUSH_TOOLS = ("gipsn", "git-sign-push")
APPROVAL = "approval.py"
DIRECT = ("push", "commit", "tree-commit")
HOOK_ONLY = ("tree-commit",)
PUSH_WORDS = ("push", "gipsn")
COLUMNS = ("Severity", "Lens", "File:line", "Finding", "Skeptic", "Evidence")
QUOTES = "'\""
DOOR_FOLDER = "kvb-mcp-proxy"
DOOR_LIMIT = 1 << 16
ANCESTRY_LIMIT = 64
NO_SESSION = ("no agent session's MCP proxy answers this process: a waiver is re-read only from a hook of the agent session that spent it, "
              "whose kvb-orchestrator MCP server is the stdio proxy (make orchestrator-install)")


class Refused(Exception):
    pass


def skeptic(entry: dict, verdicts: dict, tier: str = review_tiers.FULL) -> str:
    """Returns:
        CONFIRMED or REFUTED once every skeptic role the tier gives the
        finding judged it, PENDING before, UNJUDGED when the tier gives it
        none.
    """
    roles = review_tiers.skeptic_roles(entry["severity"], tier, BLOCKING)
    if not roles:
        return UNJUDGED
    found = [verdicts.get(f"{entry['key']}:{role}") for role in roles]
    if any(item is not None and item["verdict"] == REFUTED for item in found):
        return REFUTED
    return PENDING if None in found else CONFIRMED


def decide(findings: list[dict], verdicts: dict, unreviewed: list[str], tier: str = review_tiers.FULL) -> str:
    states = [(entry, skeptic(entry, verdicts, tier)) for entry in findings]
    if any(entry["severity"] in BLOCKING and state == CONFIRMED for entry, state in states):
        return BLOCKED
    return PENDING if unreviewed or any(state == PENDING for _, state in states) else CLEAN


def cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def table(findings: list[dict], verdicts: dict, tier: str = review_tiers.FULL) -> str:
    ranked = sorted(findings, key=lambda entry: (SEVERITIES.index(entry["severity"]), entry["lens"], entry["path"], entry["line"] or 0))
    rows = [f"| {' | '.join(COLUMNS)} |", f"| {' | '.join('---' for _ in COLUMNS)} |"]
    for entry in ranked:
        state = skeptic(entry, verdicts, tier)
        proof = verdicts.get(f"{entry['key']}:lens", {}).get("evidence") or entry["evidence"]
        place = entry["path"] if entry["line"] is None else f"{entry['path']}:{entry['line']}"
        rows.append(f"| {' | '.join(cell(item) for item in (entry['severity'], entry['lens'], place, entry['message'], state, proof))} |")
    return "\n".join(rows)


def recorded(repo: Path, tree: str, entry: dict) -> None:
    with review_store.opened() as connection:
        review_store.adopt(connection, review_scope.common_dir(repo))
        review_store.written(connection, "stamps", [(tree, entry, None)])


def now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def parents(repo: Path, merge: str) -> list[str]:
    return review_scope.git(repo, "rev-list", "--parents", "-n", "1", merge).split()[1:]


def on_default(repo: Path, commit: str) -> bool:
    """Returns:
        Whether main or master of the remote holds the commit already.
    """
    where = f"refs/remotes/{review_scope.remote(repo)}"
    return any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", commit, f"{where}/{name}") for name in review_scope.DEFAULTS)


def told_left(repo: Path, commit: str) -> bool | None:
    """Returns:
        What the stamp of the commit says of its quality check, None without
        a clean one; one from before 2026-12-23 always ran it here.
    """
    entry = stamp_of(repo, review_scope.git(repo, "rev-parse", f"{commit}^{{tree}}").strip())
    if entry is None or entry.get("verdict") != CLEAN:
        return None
    return "left" in entry and entry["left"]


def left(repo: Path, scope: review_scope.Scope, versions: dict[str, str | None]) -> bool | None:
    """Args:
        versions: per lens of the review its version, None for one that did
            not run.

    Returns:
        Whether the quality check of anything on_default() lacks was left to
        GitHub without a run here since, by this review and what is
        told_left() of the commit it starts at or of the merge's parents. None
        when nobody knows: no run this time, no stamp, or a waiver; in a
        pinned() repository that counts as left.
    """
    merge = scope.kind == review_scope.MERGE
    told = [told_left(repo, commit) for commit in (parents(repo, scope.head) if merge else [scope.base]) if not on_default(repo, commit)]
    if not merge and versions.get("quality") is None:
        told.append(None)
    if None in told and True not in told:
        return bool(review_github.pinned(repo)) or None
    return True in told


def whole(repo: Path, scope: review_scope.Scope) -> str:
    """Returns:
        The commit the change starts at; Refused when the target is less than
        the push sends: it is a range to HEAD from review_scope.push_base(),
        an earlier commit or one of the default branch, or a MERGE scope at
        HEAD, which remerge.scope() resolves only once every parent is pushed
        or stamped clean.
    """
    base = scope.base if scope.kind == review_scope.MERGE else review_scope.push_base(repo)
    reached = scope.base == base or any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", scope.base, ref) for ref in (base, review_scope.default_ref(repo)) if ref)
    if base is None or not reached or scope.head != review_scope.commit(repo, "HEAD"):
        raise Refused(f"the target must be everything the push sends: range {base or '<upstream>'}..HEAD, not {scope.spec}")
    return scope.base


def stamp(repo: Path, scope: review_scope.Scope, verdict: str, versions: dict[str, str | None], tiered: tuple[str, str] = (review_tiers.FULL, review_tiers.PUSH)) -> str:
    """Args:
        versions: as left() takes them.
        tiered: the review's tier and occasion, which the push hook checks
            against the push's destination.

    Returns:
        The stamped tree; Refused when the tracked tree is dirty, the review
        is pending, its target is not whole(), or a merge into the default
        branch or a release would rest on a check left() to GitHub.
    """
    if review_scope.dirty(repo):
        raise Refused("the tracked tree is dirty; commit or drop the changes first")
    base = whole(repo, scope)
    if verdict == PENDING:
        raise Refused("the review is pending: a lens or a skeptic has not answered")
    gone = left(repo, scope, versions)
    if tiered[1] != review_tiers.PUSH and gone:
        raise Refused(f"part of it left the quality check to GitHub: review range {review_scope.default_ref(repo)}..HEAD with --occasion {tiered[1]}, before a merge at each parent")
    tree = review_scope.tree(repo)
    recorded(repo, tree, {"verdict": verdict, "target": scope.spec, "base": base, "head": scope.head, "left": gone, "stamped": now(), "lenses": versions, "tier": tiered[0], "occasion": tiered[1]})
    return tree


def entry_of(repo: Path) -> tuple[str, dict | None]:
    """Returns:
        HEAD^{tree} and its stamp in the review store, None without one;
        ValueError for a stamp that holds no JSON object.
    """
    tree = review_scope.tree(repo)
    return tree, stamp_of(repo, tree)


def stamp_of(repo: Path, tree: str) -> dict | None:
    """Returns:
        The stamp of tree in the review store of repo, None without one;
        ValueError for a stamp that holds no JSON object.
    """
    with review_store.opened() as connection:
        review_store.adopt(connection, review_scope.common_dir(repo))
        record = review_store.fetched(connection, "stamps", [tree]).get(tree)
    if record is not None and not isinstance(record["value"], dict):
        raise ValueError(f"the stamp of tree {tree} holds no JSON object")
    return None if record is None else record["value"]


def question(repo: Path) -> str:
    return f"Waive the review for the push of tree {review_scope.tree(repo)} in {repo}?"


def parent_of(pid: int) -> int:
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return 0
    fields = text.rsplit(")", 1)[-1].split()
    return int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0


def session_door() -> Path:
    """Returns:
        The socket the stdio MCP proxy of this process's agent session
        listens on: <runtime pid>.sock in DOOR_FOLDER of XDG_RUNTIME_DIR, for
        the first ancestor of this process that has one; Refused outside
        every agent session (a terminal, a timer) and in a sandbox.
    """
    folder = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / DOOR_FOLDER
    pid, seen = os.getpid(), 0
    while pid > 1 and seen < ANCESTRY_LIMIT:
        if (folder / f"{pid}.sock").is_socket():
            return folder / f"{pid}.sock"
        pid, seen = parent_of(pid), seen + 1
    raise Refused(NO_SESSION)


def reread(message: str, answer: str, agent: str) -> dict:
    """Returns:
        The hub's operator_message answer for the waiver REREAD, sent through
        the session's proxy door and so signed by the session key: the hub
        matches only the waiver spent for agent, the name that session is
        bound to, and spends nothing. Refused for no session, no answer or a
        refusal.
    """
    path = session_door()
    request = json.dumps({"tool": "operator_message", "arguments": {"id": message, "text": answer, "to": agent, "purpose": REREAD}}).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as door:
            door.settimeout(HUB_SECONDS)
            door.connect(str(path))
            door.sendall(request)
            data = json.loads(door.makefile("rb").readline(DOOR_LIMIT))
    except (OSError, ValueError) as error:
        raise Refused(f"the session's MCP proxy at {path} did not answer: {error}") from error
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict) or result.get("isError") or not isinstance(result.get("structuredContent"), dict):
        content = result.get("content") if isinstance(result, dict) else None
        error = data.get("error") if isinstance(data, dict) else None
        reason = content[0].get("text") if content else error.get("message") if isinstance(error, dict) else data
        raise Refused(f"the hub refused the waiver: {reason}")
    return result["structuredContent"]


def checked(signed: object, answer: str, tree: str) -> dict:
    """Args:
        signed: the hub's operator_message answer to the waiver.

    Returns:
        signed, once it matches, its text is answer and answer waives tree;
        Refused otherwise.
    """
    if not isinstance(signed, dict) or signed.get("match") is not True:
        raise Refused(f"the hub matched no waiver: {signed.get('reason') if isinstance(signed, dict) else signed}")
    if " ".join(str(signed.get("text")).split()) != " ".join(answer.split()):
        raise Refused("the signed text differs from the waiver")
    if f"tree {tree}" not in answer or not answer.endswith(f"): {WAIVE}"):
        raise Refused(f"the signed answer does not waive tree {tree}")
    return signed


def waive(repo: Path, message: str, answer: str, agent: str, signed: object) -> str:
    """Args:
        signed: what the hub answered the agent's own MCP call
            operator_message with id message, text answer and purpose SPEND,
            which spends the waiver once for the agent's bound name; this
            record proves nothing yet, the push row's REREAD through the
            session's door is the check.
    """
    tree = review_scope.tree(repo)
    recorded(repo, tree, {"verdict": WAIVED, "message": message, "answer": answer, "agent": agent, "waived": now(), "hub": checked(signed, answer, tree)})
    return tree


def options(tokens: list[str], flags: tuple[str, ...]) -> dict[str, str]:
    """Args:
        tokens: the shell words after `operator.py add` or `approval.py push`.
        flags: the options to read, FLAGS for a row.

    Returns:
        The last value of each of flags up to the first shell operator, as
        `--flag value` or `--flag=value`.
    """
    found = {}
    for position, item in enumerate(tokens):
        if item in OPERATORS:
            break
        name, joined, value = item.partition("=")
        if joined and name in flags:
            found[name] = value
        elif item in flags and position + 1 < len(tokens):
            found[item] = tokens[position + 1]
    return found


def approval_steps(words: list[str]) -> list[tuple[int, str]]:
    """Returns:
        (position, step) of each approval.py step the words run: the word
        after one whose name is APPROVAL.
    """
    return [(position, words[position + 1]) for position, word in enumerate(words[:-1]) if word == APPROVAL]


def pushes(command: str) -> bool:
    try:
        words = [Path(word.strip(QUOTES)).name for part in shlex.split(command) for word in part.split()]
    except ValueError:
        return any(word in command for word in PUSH_WORDS)
    pushed = any(step == "push" for _, step in approval_steps(words))
    return pushed or any(word in PUSH_TOOLS for word in words) or any(word == "git" and "push" in words[position + 1:] for position, word in enumerate(words))


def pushed_value(command: str, flag: str) -> str | None:
    """Returns:
        The value of flag of the first approval.py push the command runs;
        None for a command without one.
    """
    try:
        words = [word for part in shlex.split(command) for word in part.split()]
    except ValueError:
        return None
    for position, step in approval_steps([Path(word).name for word in words]):
        if step == "push":
            return options(words[position + 2 :], (flag,)).get(flag)
    return None


def pushed_tree(command: str) -> str | None:
    """Returns:
        The tree the push names, which its stamp must cover.
    """
    return pushed_value(command, "--tree")


def named_remotes(words: list[str]) -> list[str | None]:
    """Returns:
        The remote or address each git push in the words names, None for one
        that names none.
    """
    named = []
    for start in [at for at, word in enumerate(words) if word == "push" and "git" in {Path(before).name for before in words[:at]}]:
        rest = list(itertools.takewhile(lambda word: word not in OPERATORS, words[start + 1 :]))
        named.append(next((word for word in rest if not word.startswith("-")), options(rest, ("--repo",)).get("--repo")))
    return named


def pushed_to(repo: Path, command: str) -> list[str]:
    """Returns:
        The address of every push of the command: the --url of approval.py
        push, else that of the remote each git push names, else of the
        branch's own one; the name itself for one the repository does not
        know, empty for a command nobody can read.
    """
    url = pushed_value(command, "--url")
    if url is not None:
        return [url]
    try:
        words = [word.strip(QUOTES) for part in shlex.split(command) for word in part.split()]
    except ValueError:
        return [""]
    known, named = review_scope.git(repo, "remote").split(), named_remotes(words)
    names = [name if name else review_scope.remote(repo) for name in (named if named else [None])]
    return [review_scope.git(repo, "remote", "get-url", "--push", name).strip() if name in known else name for name in names]


def unchecked(repo: Path, entry: dict, command: str) -> bool:
    """Returns:
        Whether the quality check was left() to GitHub and GitHub will not
        run it: the last commit of the push tells it to run nothing, or the
        push goes to a place review_github.json does not list or straight
        into main or master.
    """
    if entry.get("left") is not True:
        return False
    current, sha = review_scope.branch(repo), pushed_value(command, "--sha")
    nowhere = not all(map(review_github.pins, pushed_to(repo, command))) or any(review_tiers.occasion_of(command, current, name) == review_tiers.MERGE for name in review_scope.DEFAULTS)
    return nowhere or review_github.silent(repo, sha if sha else "HEAD")


def direct_step(command: str) -> str | None:
    """Returns:
        The DIRECT step of approval.py the agent's command runs itself, as
        a word or inside a shell word (bash -c), outside the --command of an
        operator.py add row, or a HOOK_ONLY step anywhere, a row's --command
        included: only the permission hook's own rewrite runs it; None when
        it runs none.
    """
    try:
        tokens = shlex.split(command)
    except ValueError:
        return next((step for step in DIRECT if f"{APPROVAL} {step}" in command), None)
    handed = {start + offset + 1 for start in adds(tokens) for offset, token in enumerate(tokens[start:]) if token == "--command"}
    handed |= {start + offset for start in adds(tokens) for offset, token in enumerate(tokens[start:]) if token.startswith("--command=")}
    every = [(at, Path(word.strip(QUOTES)).name) for at, token in enumerate(tokens) for word in token.split()]
    hooked = next((step for _, step in approval_steps([word for _, word in every]) if step in HOOK_ONLY), None)
    if hooked is not None:
        return hooked
    words = [word for at, word in every if at not in handed]
    return next((step for _, step in approval_steps(words) if step in DIRECT), None)


def target(found: dict[str, str]) -> str | None:
    check = found.get("--check")
    if check is not None and check.startswith(PUSHED):
        return check.removeprefix(PUSHED)
    if "--command" in found and "--dir" in found and pushes(found["--command"]):
        return found["--dir"]
    return None


def adds(tokens: list[str]) -> list[int]:
    return [start + 2 for start, token in enumerate(tokens[:-1]) if Path(token).name == "operator.py" and tokens[start + 1] == "add"]


def pushed_rows(command: str) -> list[tuple[str, str]]:
    """Returns:
        Per push row in the shell command, in order, its directory and its
        --command, empty for a `--check pushed:<dir>` row without one: each
        `operator.py add` with `--check pushed:<dir>`, or whose --command
        runs git push, gipsn or git-sign-push in its --dir.
    """
    if "operator.py" not in command or not any(word in command for word in PUSH_WORDS):
        return []
    try:
        tokens = shlex.split(command)
    except ValueError:
        return []
    rows = []
    for start in adds(tokens):
        found = options(tokens[start:], FLAGS)
        directory = target(found)
        if directory is not None:
            rows.append((directory, found.get("--command", "")))
    return rows


def pushed_dirs(command: str) -> list[str]:
    return [directory for directory, _ in pushed_rows(command)]


def unverified(entry: dict, tree: str) -> str | None:
    """Returns:
        Why the waiver of tree does not hold: the hub holds no spent check for
        its agent, or one spent at another time than the stamp recorded.
    """
    try:
        spent = checked(reread(entry["message"], entry["answer"], entry["agent"]), entry["answer"], tree)[SPENT]
        if spent != entry["hub"][SPENT]:
            raise Refused(f"the hub holds the waiver spent at {spent}, not at the stamp's {entry['hub'][SPENT]}")
    except (Refused, KeyError, TypeError) as error:
        return f"no clean review for tree {tree}: the waiver did not verify ({error})"
    return None


def refusal(directory: str, command: str = "") -> str | None:
    """Args:
        command: the push row's --command, whose destination sets the tier
            the stamp needs.

    Returns:
        Why a push row for the directory may not be added, or None when the
        tree it pushes (the --tree of an approval.py push, else HEAD's)
        carries a clean stamp of a tier the push's occasion accepts, or a
        waiver that is not unverified().
    """
    repo = Path(directory)
    named = pushed_tree(command)
    try:
        tree, entry = entry_of(repo) if named is None else (named, stamp_of(repo, named))
        occasion = review_tiers.occasion_of(command, review_scope.branch(repo), review_scope.default_branch(repo))
        verdict = None if entry is None else entry.get("verdict")
        nowhere = verdict == CLEAN and unchecked(repo, entry, command)
    except (review_scope.ScopeError, ValueError, TypeError, OSError, sqlite3.Error) as error:
        return f"no clean review: {error}"
    if verdict not in (CLEAN, WAIVED):
        return f"no clean review for tree {tree}"
    if verdict == WAIVED:
        return unverified(entry, tree)
    if nowhere:
        return f"the review of tree {tree} left the quality check to GitHub, which will not run it for this commit message or this target: review range {review_scope.default_ref(repo)}..HEAD with --occasion merge"
    if not review_tiers.covers(entry, occasion):
        return f"the review of tree {tree} is {entry.get('tier', review_tiers.FULL)} for a {entry.get('occasion', review_tiers.PUSH)}; a {occasion} needs a full review with --occasion {occasion}"
    return None
