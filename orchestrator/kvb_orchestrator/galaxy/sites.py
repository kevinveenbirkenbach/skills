from __future__ import annotations

import re

from ..council import agent as worker_named
from ..records import iso_epoch
from ..register import ENDED, status_of
from ..tasks import placed
from .facts import short_name

STAGES = ("staked", "blueprint", "scaffold", "inspection", "finished", "launched")
UNFINISHED = STAGES[:4]
BEAMS = {"SUCCESS": "green", "FAILURE": "red", "ERROR": "red", "PENDING": "amber", "EXPECTED": "amber"}
PART_LIMIT = 60
PART_BOXES = 5
TASK_NUMBER = re.compile(r"(?<![0-9])([0-9]{3,6})(?![0-9])")
RUNNING = "running"
OPEN = "open"
MERGED = "merged"
Task = tuple[str, dict, str | None]


def number_of(slug: str, row: dict) -> int | None:
    """Returns:
        The requirement number a register task names: the first group of
        three to six digits of its slug, else of its title; None for none.
    """
    found = [TASK_NUMBER.search(text) for text in (slug, row.get("title")) if isinstance(text, str)]
    hit = next((one for one in found if one), None)
    return int(hit.group(1)) if hit else None


def home_of(row: dict, trees: list[dict]) -> tuple[str, str | None] | None:
    """Returns:
        (repository, branch) of a register row: the repository of the
        worktree tasks.placed() finds, else the one its repo field names (a
        build order, 401 decision 2); branch the row's own, else that
        worktree's, None for neither; None for a row of no repository.
    """
    tree = placed(row, trees)
    own = row.get("branch") if isinstance(row.get("branch"), str) else None
    if tree is not None:
        return tree["repo"], own or tree["branch"] or None
    repo = row.get("repo")
    return (repo, own or None) if isinstance(repo, str) and repo else None


def grouped(register: dict[str, dict], trees: list[dict]) -> dict[str, list[Task]]:
    """Args:
        register: the register's rows by task.
        trees: tasks.worktrees() of the tree.

    Returns:
        Per repository name (slug, row, branch) of every task home_of()
        places.
    """
    found: dict[str, list[Task]] = {}
    for slug, row in register.items():
        home = home_of(row, trees)
        if home is not None:
            found.setdefault(home[0], []).append((slug, row, home[1]))
    return found


def parts_of(boxes: list[bool], total: int) -> list[bool]:
    """Returns:
        The parts a storey draws: one per box, filled when ticked; for a
        site of more than PART_LIMIT boxes one per PART_BOXES boxes, filled
        once all of them are ticked.
    """
    if total <= PART_LIMIT:
        return list(boxes)
    return [all(boxes[at:at + PART_BOXES]) for at in range(0, len(boxes), PART_BOXES)]


def state_of(pr: dict) -> str:
    return str(pr.get("state", "")).lower()


def pr_of(prs: list[dict], branch: str | None) -> dict | None:
    """Returns:
        The pull request of a task's branch: the open one, else the newest
        merged one; a closed one is no stage. None without.
    """
    mine = sorted((pr for pr in prs if branch and pr.get("head") == branch), key=lambda pr: str(pr.get("updated", "")))
    found = [pr for pr in mine if state_of(pr) == OPEN] or [pr for pr in mine if state_of(pr) == MERGED]
    return found[-1] if found else None


def launched(pr: dict | None, tags: list[int]) -> bool:
    """Returns:
        Whether a tag was made after a merged pull request's merge, its
        last update, so the tag contains the merge.
    """
    merged = iso_epoch(pr.get("updated")) if pr is not None and state_of(pr) == MERGED else None
    return merged is not None and any(ts >= merged for ts in tags)


def begun(doc: dict | None, row: dict | None) -> bool:
    return (doc is not None and doc["open"] < doc["total"]) or (row is not None and status_of(row) == RUNNING)


def stage_of(doc: dict | None, row: dict | None, pr: dict | None, tags: list[int]) -> str:
    """Returns:
        The stage of a site by 401 decision 3: launched once a tag contains
        the merge, finished once the pull request is merged, inspection
        while it has checks, scaffold once a box is ticked or the task runs
        (begun()), blueprint while the document exists, else staked.
    """
    if pr is not None and state_of(pr) == MERGED:
        return STAGES[5] if launched(pr, tags) else STAGES[4]
    if pr is not None and pr.get("checks"):
        return STAGES[3]
    if begun(doc, row):
        return STAGES[2]
    return STAGES[1] if doc is not None else STAGES[0]


def built(doc: dict | None) -> dict:
    """Returns:
        {storeys, roof, ticked, total} of a document's boxes as parts_of()
        draws them; nothing but zeros for a site without a document.
    """
    if doc is None:
        return {"storeys": [], "roof": [], "ticked": 0, "total": 0}
    total = doc["total"]
    storeys = [{"title": storey["title"], "parts": parts_of(storey["boxes"], total)} for storey in doc["storeys"]]
    return {"storeys": storeys, "roof": parts_of(doc["roof"], total), "ticked": total - doc["open"], "total": total}


def label_of(doc: dict | None, slug: str | None, row: dict | None) -> str:
    """Returns:
        The sign of a site: its document's title, else its task's title,
        else the task's slug.
    """
    if doc is not None:
        return doc["title"]
    title = row.get("title") if row is not None else None
    return title if isinstance(title, str) and title else str(slug)


def site(planet: str, doc: dict | None, task: Task | None, pr: dict | None, tags: list[int]) -> dict:
    """Returns:
        One construction site {id, title, number, task, worker, stage, beam,
        pr, storeys, roof, ticked, total}: beam the light of the pull
        request's checks, green, amber or red, None without.
    """
    slug, row, _ = task if task is not None else (None, None, None)
    worker = worker_named(row.get("worker")) if row is not None else ""
    key = f"requirement-{doc['number']}" if doc is not None else f"task-{slug}"
    lit = {"beam": BEAMS.get(pr.get("checks")), "pr": pr["number"]} if pr is not None else {"beam": None, "pr": None}
    return {
        "id": f"{planet}#{key}", "title": label_of(doc, slug, row), "number": doc["number"] if doc is not None else None, "task": slug, "worker": worker or None,
        "stage": stage_of(doc, row, pr, tags), **lit, **built(doc),
    }


def task_doc(number: int | None, branch_docs: list[dict], default: dict[int, dict]) -> dict | None:
    """Returns:
        The document of a task: the one of its number on its branch, else on
        the default branch; for a task without a number the first document
        its branch adds to the default branch's.
    """
    mine = {doc["number"]: doc for doc in branch_docs}
    if number is not None:
        return mine.get(number) or default.get(number)
    fresh = sorted(found for found in mine if found not in default)
    return mine[fresh[0]] if fresh else None


def changed_of(row: dict) -> float:
    """Returns:
        When a register row last changed, epoch seconds; a row without a
        readable change time ranks as the oldest, 0.
    """
    found = iso_epoch(row.get("updated"))
    return found if found is not None else 0.0


def ranked(tasks: list[Task]) -> list[Task]:
    return sorted(tasks, key=lambda task: (status_of(task[1]) in ENDED, -changed_of(task[1]), task[0]))


def joined(tasks: list[Task], branch_docs: dict[str, list[dict]], default: dict[int, dict]) -> tuple[dict[int, tuple], list[tuple]]:
    """Returns:
        (claimed, loose): per document number the task that wins it with
        that document, open tasks first, then the latest changed; and every
        open task without a document.
    """
    claimed: dict[int, tuple] = {}
    loose = []
    for task in ranked(tasks):
        doc = task_doc(number_of(task[0], task[1]), branch_docs.get(task[2] or "", []), default)
        if doc is None and status_of(task[1]) not in ENDED:
            loose.append(task)
        elif doc is not None and doc["number"] not in claimed:
            claimed[doc["number"]] = (task, doc)
    return claimed, loose


def sites(planet: str, docs: list[dict], branch_docs: dict[str, list[dict]], tasks: list[Task], forge: tuple[list[dict], list[int]]) -> list[dict]:
    """Args:
        planet: the planet id.
        docs: the parsed requirement documents of the default branch.
        branch_docs: per branch those its tip holds in another version than
            the default branch or alone.
        tasks: the planet's (slug, row, branch) of grouped().
        forge: (prs, tags): the planet's pull requests and its tag times.

    Returns:
        One site per requirement document, joined() with the task of its
        number or the task whose branch adds it, and one per open task
        without a document.
    """
    prs, tags = forge
    default = {doc["number"]: doc for doc in docs}
    claimed, loose = joined(tasks, branch_docs, default)
    numbered = {number: (None, doc) for number, doc in default.items()} | claimed
    found = [site(planet, doc, task, pr_of(prs, task[2]) if task else None, tags) for _, (task, doc) in sorted(numbered.items())]
    return found + [site(planet, None, task, pr_of(prs, task[2]), tags) for task in loose]


def planet_sites(name: str, tasks: list[Task], forge: dict, found: dict | None, tags: list[int]) -> list[dict]:
    """Args:
        name: the planet id.
        tasks: its tasks of grouped().
        forge: facts.forge_view().
        found: the host client's facts of its checkout, None without.
        tags: its tag times, [] where launched and finished need not part.

    Returns:
        sites() of the planet: the documents of its default branch and of
        each branch's tip the host client parsed; tasks and pull requests
        alone without its facts.
    """
    docs = found["requirements"] if found is not None else []
    branch_docs = {branch: moon["requirements"] for branch, moon in found["moons"].items()} if found is not None else {}
    prs = [pr for pr in forge["prs"] if pr["repo"].lower() == short_name(name)]
    return sites(name, docs, branch_docs, tasks, (prs, tags))


def unfinished(found: list[dict]) -> int:
    return sum(1 for one in found if one["stage"] in UNFINISHED)
