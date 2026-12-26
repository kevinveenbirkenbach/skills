from __future__ import annotations

import datetime
import importlib.util
import re
from collections.abc import Callable
from pathlib import Path

import signing

UNTRUSTED = "untrusted.py"
ANNOUNCE = "announce"
APPLY = "prune"
WINDOW_MIN = 60
SKEW = 300
SENDER = "Operator"
RECORDS = ("operator/", "hotfix/")
DAYS = re.compile(r"[1-9][0-9]{0,2}")
EPOCH = re.compile(r"[1-9][0-9]{9}")
TOKEN_FREE_MERGE = "ancestor"
LOCAL_DELETE = ["local-branch"]


def names_default(ref: object, default: object) -> bool:
    """Args:
        ref: a ref as pkgmgr names it, bare such as main or behind one
            remote such as origin/main, the remote-tracking ref it compares
            against when the remote has a HEAD; `branch cleanup --local`
            names it in full, refs/remotes/origin/main.
        default: the repository's default branch as the tree file names it,
            without the remote (pkgmgr tree.py strips it).

    Returns:
        True when ref is the default branch.
    """
    if not isinstance(ref, str) or not isinstance(default, str) or not default:
        return False
    remote, _, name = ref.removeprefix("refs/remotes/").partition("/")
    return ref == default or (bool(remote) and name == default)


def token_free(entry: dict, default: object) -> bool:
    """Args:
        entry: a pkgmgr tree or gc plan item with merged_by, merged_into and
            remotes.
        default: the repository's default branch as the tree file names it.

    Returns:
        True for a local branch merged by ancestry into the default branch
        (names_default) that has no remote branch: deleting it needs no
        GitHub token.
    """
    return entry.get("merged_by") == TOKEN_FREE_MERGE and names_default(entry.get("merged_into"), default) and not entry.get("remotes")


def local_keeps(entry: dict) -> str:
    """Args:
        entry: one item of `pkgmgr branch cleanup --local --json`, the dry
            run of what `--apply --local` does to this branch's local tip.

    Returns:
        Why that dry run keeps the branch, in pkgmgr's words where it gives
        them: a state other than merged-clean, its skip reason (for a tip
        that is no ancestor of the default branch "merged by patch, tip is
        no ancestor of refs/remotes/origin/main"), a remote branch delete,
        or a plan without exactly the local-branch delete; "" when it
        deletes exactly the local branch, the only case the hub offers and
        the host runs.
    """
    if entry.get("state") != "merged-clean":
        return f"state is {entry.get('state')}, not merged-clean"
    if entry.get("skip"):
        return str(entry["skip"])
    actions = [str(action) for action in entry.get("actions") or []]
    remote = [action for action in actions if action.startswith("remote-branch")]
    if remote:
        return f"the plan also deletes {', '.join(remote)[:200]}; a signed delete is local only"
    if actions != LOCAL_DELETE:
        return f"the dry run plans {', '.join(actions)[:200] or 'no delete'}, not exactly the local branch"
    return ""


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def checked_tasks(tasks: list[str]) -> list[str]:
    """Returns:
        tasks: at least one distinct register slug signing.TASK matches,
        none an operator/ or hotfix/ record; the hub's body limit is the
        only bound on their number.

    Raises:
        signing.Refused for any other list.
    """
    if not tasks or len(set(tasks)) != len(tasks):
        raise signing.Refused("a prune names at least one task, each once")
    if not all(signing.TASK.fullmatch(task) and not task.startswith(RECORDS) for task in tasks):
        raise signing.Refused("a pruned task is no register task slug outside operator/ and hotfix/")
    return tasks


def announced(argv: list[str]) -> bool:
    return len(argv) >= 6 and argv[0] == ANNOUNCE and argv[1] == "--days" and argv[3] == "--deadline" and bool(DAYS.fullmatch(argv[2]) and EPOCH.fullmatch(argv[4]))


def applied(argv: list[str], not_before: object) -> bool:
    if len(argv) < 4 or argv[:2] != [APPLY, "--since"] or not EPOCH.fullmatch(argv[2]) or not whole(not_before):
        return False
    return WINDOW_MIN <= not_before - int(argv[2]) <= signing.PRUNE_WINDOW


def prune_argv(argv: object, not_before: object) -> list[str]:
    """Args:
        argv: the announce job's `announce --days <N> --deadline <epoch>
            <task>...` (N 1 to 999 DAYS, an EPOCH) with not_before None, or
            the apply job's rasci.py arguments `prune --since <epoch>
            <task>...` with not_before the deadline, WINDOW_MIN to
            signing.PRUNE_WINDOW seconds after since; the tasks as
            checked_tasks() takes them.
        not_before: the epoch the runner holds the job back until, signed
            with it.

    Returns:
        argv, the hub and the runner check it the same way.

    Raises:
        signing.Refused for every other argv or not_before.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise signing.Refused("the argv is no list of texts")
    if not_before is None and announced(argv):
        checked_tasks(argv[5:])
        return argv
    if applied(argv, not_before):
        checked_tasks(argv[3:])
        return argv
    raise signing.Refused(f"the argv is no prune announce with --days and --deadline, nor rasci.py prune --since with a deadline {WINDOW_MIN} to {signing.PRUNE_WINDOW} s later")


def prune_item(argv: list[str], not_before: int | None) -> dict:
    item = {"kind": signing.PRUNE_KIND, "argv": argv}
    return item if not_before is None else {**item, "not_before": not_before}


def tasks_of(argv: list[str]) -> list[str]:
    return argv[5:] if argv[0] == ANNOUNCE else argv[3:]


def deadline_of(argv: list[str]) -> int:
    return int(argv[4])


def timely(argv: list[str], not_before: int | None, now: float) -> None:
    """Raises:
        signing.Refused for an announce whose deadline passed or lies over
        signing.PRUNE_WINDOW + SKEW seconds ahead, and for an apply job
        before its not_before.
    """
    if not_before is not None and not_before > now:
        raise signing.Refused(f"the prune is not due before {stamp(not_before)}")
    if not_before is None and not now < deadline_of(argv) <= now + signing.PRUNE_WINDOW + SKEW:
        raise signing.Refused(f"the prune deadline {stamp(deadline_of(argv))} passed or lies over {signing.PRUNE_WINDOW} s ahead")


def stamp(epoch: int) -> str:
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def announcement(argv: list[str]) -> str:
    """Returns:
        The Securite text of an announce argv: every task, the deadline in
        local HH:MM and ISO 8601, and how an agent keeps a task.
    """
    deadline = datetime.datetime.fromtimestamp(deadline_of(argv)).astimezone()
    names = ", ".join(tasks_of(argv))
    return (
        f"Stale task prune at {deadline:%H:%M} ({deadline.isoformat(timespec='seconds')}): {names}. "
        f"Each had no register change for {argv[2]} days; at the deadline the hub runner sets every one still unchanged to stopped. "
        "Keep a task with rasci.py keep <task>; any register change of it keeps it too."
    )


def radio_argv(text: str) -> list[str]:
    return ["send", "security", text, "--session", SENDER]


def announce(argv: list[str], radio: Path, run: Callable[[list[str], Callable[[dict], object]], int], report: Callable[[dict], object]) -> int:
    """Args:
        argv: an announce argv prune_argv() accepted.
        radio: the radio.py the runner runs; the parts() of the UNTRUSTED
            beside it split the announcement within the radio's limit.
        run: runs one radio.py argv with a report callback and returns its
            exit code.
        report: the job's report: every run's progress reaches it, then one
            final, the first failed run's or else the last run's, or a
            refusal when UNTRUSTED does not load.

    Returns:
        The exit code of that final, 2 for the refusal.
    """
    try:
        spec = importlib.util.spec_from_file_location("pruning_radio_untrusted", radio.with_name(UNTRUSTED))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        texts = module.parts(announcement(argv))
    except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; any load error of the radio's untrusted.py refuses the announcement
        report({"output": f"refused: the radio's {UNTRUSTED} does not load ({type(error).__name__}): nothing is announced", "code": None, "refused": True})
        return 2
    finals: list[dict] = []
    code = 0
    for text in texts:
        code = run(radio_argv(text), lambda status: finals.append(status) if status["code"] is not None or status["refused"] else report(status))
        if code != 0:
            break
    report(finals[-1])
    return code
