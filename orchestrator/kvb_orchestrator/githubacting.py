from __future__ import annotations

import time

from .errors import Conflict, ToolError
from .fields import decode, expect
from .github import GITHUB, served
from .jobs import GITHUB_JOB, JOB_OPEN
from .signed import signing

GITHUB_TASK = "github"
BATCH_LIMIT = 20
RED = ("FAILURE", "ERROR")
KINDS = {"pr": "prs", "issue": "issues"}
OUTPUT_LINE = 300
ACTIONS_KEPT = 5


def github_request(raw: object) -> bool:
    return isinstance(raw, list) and bool(raw) and all(isinstance(entry, dict) and entry.get("kind") == GITHUB_JOB for entry in raw)


def item_key(item: dict) -> str:
    return f"{item['repo']}#{item['number']}"


def shown_command(item: dict) -> str:
    head = f" @{item['head'][:12]}" if item["head"] else ""
    labels = f" {', '.join(item['labels'])}" if item["labels"] else ""
    return f"gh {item['action']} {item_key(item)}{head}{labels}"


def sampled(view: dict, item: dict) -> dict | None:
    """Returns:
        The served PR or issue the item names, None when the host sample
        holds none.
    """
    return next((row for row in view[KINDS[item["target"]]] if row["repo"] == item["repo"] and row["number"] == item["number"]), None)


def sample_problem(found: dict | None, item: dict) -> str:
    """Returns:
        Why the hub refuses the item before it offers a signature: no
        sampled item, a PR whose head moved or that goes into another branch
        since the card showed it, a
        merge while the sampled checks are red or of a draft; "" otherwise.
    """
    if found is None:
        return f"{item_key(item)} is not in the GitHub sample; wait for the next sample"
    if item["action"] in signing.GITHUB_HEADED and found.get("sha") != item["head"]:
        return f"the head of {item_key(item)} moved since the card showed it; the card shows the new one at the next draw"
    if item["action"] in signing.GITHUB_HEADED and found.get("base") != item["base"]:
        return f"{item_key(item)} goes into another branch than the card showed; the card shows it at the next draw"
    if item["action"] == "merge" and (found.get("checks") in RED or found.get("draft") is True):
        return f"merge refused: {item_key(item)} is a draft or its checks are red"
    return ""


def last_line(text: str) -> str:
    return next((line.strip()[:OUTPUT_LINE] for line in reversed(text.splitlines()) if line.strip()), "")


def job_items(job: dict) -> list[dict]:
    """Returns:
        The signed items of a GitHub job: its items, or the one item of a
        job queued before batches; [] for neither.
    """
    if isinstance(job.get("items"), list):
        return [item for item in job["items"] if isinstance(item, dict)]
    return [job["item"]] if isinstance(job.get("item"), dict) else []


class GithubActing:
    def github_changes(self, raw: object) -> list[dict]:
        """Args:
            raw: the page's items, each a signing.github_item(); one passkey
                assertion signs them all.

        Returns:
            The items as signed, each checked by signing.github_problem() and
            against the served host sample (sample_problem()), all of one
            card: one repo, number and target.
        """
        if not isinstance(raw, list) or not 1 <= len(raw) <= BATCH_LIMIT:
            raise ToolError(f"items must be a list of 1 to {BATCH_LIMIT} GitHub actions")
        view = served(self.kept / GITHUB, "")
        items: list[dict] = []
        for entry in raw:
            problem = signing.github_problem(entry)
            if problem:
                raise ToolError(f"GitHub action: {problem}")
            refused = sample_problem(sampled(view, entry), entry)
            if refused:
                raise ToolError(refused)
            if entry in items:
                raise ToolError("items must be distinct")
            items.append(entry)
        if len({(item_key(item).lower(), item["target"]) for item in items}) != 1:
            raise ToolError("one signature covers the GitHub actions of one card only")
        return items

    def github_busy(self, items: list[dict]) -> list[str]:
        """Returns:
            The repo#number of the card when a queued or running GitHub job
            already carries one of its items; a second click waits for its
            result.
        """
        open_cards = {item_key(item) for job in self.jobs.listed() if job.get("kind") == GITHUB_JOB and job["status"] in JOB_OPEN for item in job_items(job)}
        return sorted({item_key(item) for item in items if item_key(item) in open_cards})

    def act_github(self, body: bytes) -> dict:
        """Args:
            body: {"items", "proof"} from the page: the GitHub actions of one
                card and the passkey assertion over all of them.

        Returns:
            {"jobs": [id], "status": "queued"}: one runner job of the whole
            batch once a pinned key signed it, its items in page order, so
            the host runs them in that order and stops at the first that
            fails (a close never follows a failed comment), and one log line;
            the host runner verifies the batch again and runs gh.

        Raises:
            Conflict while a job of the same card is still open.
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = self.github_changes(payload["items"])
        busy = self.github_busy(items)
        if busy:
            raise Conflict({"status": "running", "items": busy})
        proof = self.proven(payload["proof"], items)
        command = " + ".join(shown_command(item) for item in items)
        actions = [item["action"] for item in items]
        fields = {"kind": GITHUB_JOB, "task": GITHUB_TASK, "argv": [], "items": items, "command": command, "directory": "", "sha256": "", "status": "queued", "proof": proof}
        job = self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})
        self.log.add({"kind": "run", "title": f"GitHub {' + '.join(actions)} signed: {item_key(items[0])}", "text": command, "ref": {"job": job["id"], "github": item_key(items[0]), "action": actions[-1], "actions": actions, "status": "queued"}})
        return {"jobs": [job["id"]], "status": "queued"}

    def github_actions(self) -> dict[str, list[dict]]:
        """Returns:
            Per repo#number the last ACTIONS_KEPT GitHub jobs, oldest first:
            {id, action (the batch's last), actions, status, code, output
            (its last line), created_ts, finished}, for the status line of
            its Match card.
        """
        rows: dict[str, list[dict]] = {}
        for job in sorted((job for job in self.jobs.listed() if job.get("kind") == GITHUB_JOB and job_items(job)), key=lambda job: job["created_ts"]):
            items = job_items(job)
            actions = [str(item.get("action")) for item in items]
            shown = {"id": job["id"], "action": actions[-1], "actions": actions, "status": job["status"], "code": job["code"], "output": last_line(job["output"]), "created_ts": job["created_ts"], "finished": job["finished"]}
            rows.setdefault(item_key(items[0]), []).append(shown)
        return {key: kept[-ACTIONS_KEPT:] for key, kept in rows.items()}
