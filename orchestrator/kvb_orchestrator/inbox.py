from __future__ import annotations

import time

from .approving import INBOX_KINDS
from .asking import IN_CLAUDE_WORDS
from .carddiffs import drawn_files
from .choosing import answered, decision_status
from .council import read_claims
from .denying import requester_of
from .errors import ToolError
from .fields import decode, expect
from .handover import handed_row, shown_options
from .jobs import (
    cli_fields,
    cli_marks,
    console_of,
    consoles_of,
    open_tasks,
    row_blocked,
)
from .ledger import LAPSE_WINDOW
from .names import Directory
from .pictures import shown_on
from .records import digest, iso_epoch, linked_status
from .register import adder, operator_rows, runnable
from .signed import signing
from .skill_scripts import task_pattern

SNOOZE_LIMIT = 8 * 86400
WAIVER_QUESTION = "Waive the review for the push of tree "


def item_base() -> dict:
    return {"agent": "", "to": "", "detail": "", "green": False, "gate": "", "score": "", "warnings": [], "options": [], "recommended": "", "multi": False, "waiver": False, "check": "", "command": "", "directory": "", "sha256": "", "runnable": False, "on_card": "", "deniable": False, "job": None, "rule": None, "dry_run": None, "diff": None, "settled": False, "answered": "", "reviews": [], "blocked": "", "stale": False, "claude": False, "failed": "", "documents": []}


def undrawn_words(why: str) -> str:
    """Args:
        why: no_diff of a commit question, the hook's reason for sending no
            diff, "" for none.

    Returns:
        The sentence its card shows, which names the editor as the place to
        answer; "" for none.
    """
    return f"{why[0].upper()}{why[1:]}, please answer in the editor window" if why else ""


def review_fields(review: dict) -> dict:
    """Returns:
        What the page shows of a review to compute the items its approval
        signs (239): repo, worktree, branch, tree, the diff digest of
        review_signed() with the part digests the page recomputes it from
        the diff it rendered (signing.bound_digest()), the file count of
        that diff, the commit message, parent, view and upstream the digest binds,
        and the handed_row() it hands over, None for none.
    """
    digests = {name: review.get(name, "") for name in ("diff_sha256", "sealed_sha256", "files_sha256", "rules_sha256", "message", "parent", "view", "upstream")}
    return {"repo": review.get("repo", ""), "worktree": review["worktree"], "branch": review["branch"], "tree": review["tree"], **digests, "diff": drawn_files(review), "handover": handed_row(review["row"], review["id"]) if review.get("row") else None}


def lapsed_item(item: dict, record: dict) -> dict:
    """Args:
        item: the inbox item of a record lapsed_of() keeps.
        record: that ask or decision.

    Returns:
        The item with its expires; a bound record's (asking.dialog_state()
        IN_CLAUDE) also with claude true and IN_CLAUDE_WORDS as blocked, as
        its dialog is open in Claude and the hub learns when it closes.
    """
    claude = {"claude": True, "blocked": IN_CLAUDE_WORDS} if record.get("bound") else {}
    return {**item, "expires": record["expires"], **claude}


def lapsed_of(records: list[dict], now: float, called: bool) -> list[dict]:
    """Args:
        records: asks or decisions; a decision without expires never lapses.
        now: the current time in epoch seconds.
        called: True for asks, which count only with the call_key of their
            call: an ask of an older hook has none, and one whose call ran is
            no longer pending (ask_ran()).

    Returns:
        The records still pending whose expires passed at most LAPSE_WINDOW
        ago: what expired before the operator decided it. A decided record
        is never among them.
    """
    return [record for record in records if record.get("status") == "pending" and now - LAPSE_WINDOW <= record.get("expires", now + 1) <= now and (record.get("call_key") or not called)]


def decision_item(base: dict, decision: dict) -> dict:
    """Args:
        base: item_base().
        decision: a pending decision.

    Returns:
        Its inbox item; a review waiver (the question of kvb-code-review's
        review_stamp.question()) carries waiver true and is never green, so
        neither Grant all green nor a selection grants it with other items;
        the card of a window names whose it is in window.
    """
    mark = decision.get("window")
    recommended = decision.get("recommended", "")
    waiver = decision["question"].startswith(WAIVER_QUESTION)
    fields = {"title": decision["question"], "agent": decision["agent"], "green": recommended != "" and not waiver and not any(option.get("row") for option in decision["options"]), "options": shown_options(decision["id"], decision["options"]), "recommended": recommended, "multi": bool(decision.get("multi")), "waiver": waiver,
              "documents": decision.get("documents", []), "documents_sha256": decision.get("documents_sha256", ""), **shown_on(decision), **({"window": mark["agent"]} if mark else {})}
    return {**base, "kind": "decision", "id": decision["id"], "ts": decision["created_ts"], **fields}


class Inbox:
    def inbox(self, now: float, tasks: dict[str, dict], directory: Directory) -> list[dict]:
        self.ask_lanes()
        return self.inbox_of(self.jobs.rows(), now, tasks, directory)

    def inbox_of(self, jobs: list[dict], now: float, tasks: dict[str, dict], directory: Directory) -> list[dict]:
        """Args:
            jobs: one read of the hub jobs, the only one the items show, so
                they fit whatever else the caller builds from it.
        """
        claims = read_claims(self.council)
        base = item_base()
        items = self.review_items(base, now, claims) + self.open_dialogs(base, now, claims, directory)
        marks, hub = cli_marks(tasks), open_tasks(jobs)
        held = hub | set(marks)
        reasons = self.blocked_rows(jobs, marks, now)
        consoles = consoles_of(jobs)
        pattern = task_pattern(self.scripts.skills)
        rows = [row for row in operator_rows(tasks) if pattern is not None and pattern.fullmatch(row["task"])]
        for row in rows:
            busy = row["task"] in held
            answer = self.answers.get(row["task"])
            fields = {"answered": answer["label"] if answered(answer, row) else "", "title": row["command"], "detail": row["why"], "agent": adder(tasks[row["task"]]), "to": requester_of(claims, adder(tasks[row["task"]]))[0], "command": row["command"], "directory": row["directory"], "need_gb": row["need_gb"], "sha256": digest(row["command"]), "check": row["check"], "options": row["options"], "recommended": row["recommended"]}
            state = {"runnable": runnable(row) and not busy, "deniable": not busy, "job": console_of(consoles.get(row["task"])), "reviews": self.linked(row["command"]), "blocked": row_blocked(row, reasons), "on_card": self.on_card(row), "stale": self.row_moved(row), "failed": row["failed"], **cli_fields(row["task"], marks, hub)}
            items.append({**base, "kind": "operator", "id": row["task"], "ts": self.watch.first(row["task"], now), **fields, **state})
        listed = {row["task"] for row in rows}
        for task, job in consoles.items():
            if task not in listed:
                fields = {"title": job["command"], "command": job["command"], "directory": job["directory"], "job": console_of(job), "settled": True}
                items.append({**base, "kind": "operator", "id": task, "ts": job["created_ts"], **fields})
        items += self.request_items(base, now, claims)
        return self.marked_items(self.triaged(items), now)

    def review_items(self, base: dict, now: float, claims: list[dict]) -> list[dict]:
        items = []
        for review in self.reviews.pending():
            created = iso_epoch(review["created"]) or now
            gate = review.get("gate", "")
            agent = review.get("agent", "")
            gap = self.diff_gap("review", review, agent)
            fields = {"title": review["title"], "detail": review["branch"], "green": gate == "pass" and not gap, "gate": gate, "score": review.get("score", ""), "directory": review["worktree"], "agent": agent, "to": requester_of(claims, agent)[0], "diff": drawn_files(review), "undrawn": gap, "stale": self.review_moved(review)}
            items.append({**base, "kind": "review", "id": review["id"], "ts": created, **fields, **review_fields(review)})
        return items

    def open_dialogs(self, base: dict, now: float, claims: list[dict], directory: Directory) -> list[dict]:
        bound = self.bound_sessions(now)
        asks = [self.inbox_ask(ask, claims, directory, bound) for ask in self.asks.waiting(now) if ask["expires"] > now]
        return asks + [decision_item(base, decision) for decision in self.decisions.waiting(now) if decision_status(decision, now) == "pending"]

    def marked_items(self, items: list[dict], now: float) -> list[dict]:
        for item in items:
            mark = self.marks.get(f"{item['kind']}:{item['id']}")
            item.update(pinned=mark["pinned"], until=mark["until"] if mark["until"] > now else 0.0, held=self.batches.holds(item["kind"], item["id"]))
        return sorted(items, key=lambda item: (not item["pinned"], -item["ts"], item["id"]))

    def inbox_ask(self, ask: dict, claims: list[dict], directory: Directory, bound: dict[str, str]) -> dict:
        warnings = signing.warnings(ask["command"])
        raw = bool(ask.get("raw"))
        name = bound.get(ask["session"], "")
        who = name or directory.told(ask["session"])
        undrawn = undrawn_words(ask.get("no_diff", "")) or self.diff_gap("ask", ask, who)
        fields = {"title": f"{ask['tool']}: {ask['command'][:200]}", "agent": who, "to": name or requester_of(claims, ask["session"])[0], "green": not warnings and not raw and not undrawn, "warnings": warnings, "deniable": True, "diff": ask.get("diff_files")}
        return {**item_base(), "kind": "ask", "id": ask["id"], "ts": ask["created_ts"], **fields, "command": ask["command"], "directory": ask["cwd"], "tool": ask["tool"], "cwd": ask["cwd"], "session": ask["session"], "raw": raw,
                **{name: ask.get(name, "") for name in ("diff_sha256", "sealed_sha256", "files_sha256", "rules_sha256", "parent", "branch", "message")}, "undrawn": undrawn}

    def lapsed_items(self, now: float, directory: Directory) -> list[dict]:
        """Returns:
            An item as inbox() builds it, through lapsed_item(), of every ask
            and decision lapsed_of() keeps and no dismissal hides; the
            snapshot lists them apart from the inbox, Match keeps each greyed
            until the operator denies it or, for a bound one, a hook closes
            it (asking.CLOSING).
        """
        claims = read_claims(self.council)
        base = item_base()
        bound = self.bound_sessions(now)
        asks = [lapsed_item(self.inbox_ask(ask, claims, directory, bound), ask) for ask in lapsed_of(self.asks.waiting(now), now, True)]
        decisions = [lapsed_item({**decision_item(base, decision), "to": requester_of(claims, decision["agent"])[0]}, decision) for decision in lapsed_of(self.decisions.waiting(now), now, False)]
        return self.marked_items(self.triaged(asks + decisions), now)

    def linked(self, command: str) -> list[dict]:
        """Returns:
            {"id", "status", "gate"} of each review the approval.py verify
            steps of command check; status unknown for one the hub lacks,
            expired for an approved one whose proof has expired, which also
            carries the repo, worktree, branch, tree and handover its
            re-approval signs (239).
        """
        records = {review_id: self.reviews.get(review_id) for review_id in signing.verified_reviews(command)}
        now = time.time()
        rows = [(review_id, record, linked_status(record, now)) for review_id, record in records.items()]
        return [{"id": review_id, "status": status, "gate": record.get("gate", "") if record else "", **(review_fields(record) if status == "expired" else {})} for review_id, record, status in rows]

    def mark(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("kind", "id", "until", "pinned"))
        kind_name, until, pinned = payload["kind"], payload["until"], payload["pinned"]
        if kind_name not in INBOX_KINDS or not isinstance(payload["id"], str) or not 0 < len(payload["id"]) <= 200:
            raise ToolError(f"kind must be one of {', '.join(INBOX_KINDS)} and id an item id")
        now = time.time()
        if isinstance(until, bool) or not isinstance(until, int | float) or not (until == 0 or now < until <= now + SNOOZE_LIMIT):
            raise ToolError("until must be 0 or a moment within the next 8 days")
        if not isinstance(pinned, bool):
            raise ToolError("pinned must be true or false")
        mark = {"until": float(until), "pinned": pinned}
        self.marks.put(f"{kind_name}:{payload['id']}", mark)
        return {"kind": kind_name, "id": payload["id"], **mark}
