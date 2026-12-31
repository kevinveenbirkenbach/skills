from __future__ import annotations

import contextlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

from .backlog import backlog_in
from .boardcolumns import LAPTOP, NAMED, REMOTE, task_column
from .council import HUMAN
from .errors import Conflict, Missing, ToolError, Unavailable
from .fields import decode, expect
from .github import GITHUB
from .jobs import TASK_JOB
from .records import read_json, write_atomic
from .register import REGISTER, read_register, status_of
from .skill_scripts import RASCI
from .tasks import editable

BOARD_ROUTE = "/api/board"
BOARD_ACTIONS = {"/api/board/limit/sign": "sign_limit", "/api/board/limit": "change_limit", "/api/board/back/sign": "sign_back", "/api/board/back": "take_back"}
STEER_TOOL = "board_steer"
BOARD_FILE = "board-limits.json"
DEFAULTS = {REMOTE: 25}
LIMIT_MOST = 999
HISTORY_KEPT = 500
OUTPUT_SHOWN = 300
LIMIT, LANE = "limit", "lane"
REGULAR = "regular"
LANES = ("P1", "P2", "P3", REGULAR)
EMPTY = {"limits": {}, "lanes": {}, "history": []}
CHANGE = ("id", "at", "by", "what", "old", "new")
LIMIT_FIELDS = ("column", "old", "new")
STALE = "the board changed since this view loaded it: it is {0} now; set the change again"
BROKEN = f"{BOARD_FILE} in the hub's state folder does not read, so no limit is known: put a copy back, or remove the file to start with the defaults"


def limit_item(column: str, old: int | None, new: int | None) -> dict:
    return {"kind": "board-limit", "column": column, "old": old, "new": new}


def readable(kept: object) -> bool:
    if not isinstance(kept, dict) or any(not isinstance(kept.get(name), type(empty)) for name, empty in EMPTY.items()):
        return False
    return all(allowed(value) for value in kept["limits"].values()) and all(isinstance(lane, str) for lane in kept["lanes"].values()) and all(isinstance(change, dict) and set(change) == set(CHANGE) for change in kept["history"])


def back_item(change: dict) -> dict:
    """Returns:
        The item the operator signs to take one change of the history back.
    """
    return {"kind": "board-back", **{name: change[name] for name in ("id", "what", "old", "new")}}


def allowed(value: object) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= LIMIT_MOST)


def checked_limit(value: object) -> int | None:
    if allowed(value):
        return value
    raise ToolError(f"a limit is a whole number from 0 to {LIMIT_MOST}, or null for no limit")


def lane_of(row: dict) -> str:
    """Returns:
        P and the pin of a register row, REGULAR without one; P1 to P3 are
        the Priority lane, everything else is the Regular lane.
    """
    pin = row.get("prio")
    return f"P{pin}" if isinstance(pin, int) and not isinstance(pin, bool) else REGULAR


def lane_argv(task: str, lane: str) -> list[str]:
    return ["set", task, "--unpin"] if lane == REGULAR else ["set", task, "--prio", lane.removeprefix("P")]


def pins(argv: list[str]) -> bool:
    return argv[:1] == ["set"] and argv[2:3] in (["--prio"], ["--unpin"])


def lane_after(argv: list[str]) -> str:
    return f"P{int(argv[3])}" if argv[2] == "--prio" else REGULAR


class BoardStore:
    """Args:
        file: the hub's own file, {limits: {column: number or null}, lanes:
            {task: its lane, no row for REGULAR}, history: the last
            HISTORY_KEPT changes, oldest first}. The host's timer reads limits
            and lanes there, so each has to come from a signed change.
    """

    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.RLock()
        self.lanes = threading.RLock()

    def turn(self, what: str) -> threading.RLock:
        """Returns:
            The lock a change of what holds from its check to its history: a
            lane its own one, since it waits for rasci.py, and nobody's limit
            waits with it.
        """
        return self.lanes if what.startswith(f"{LANE}:") else self.lock

    def read(self) -> dict:
        """Raises:
            Unavailable for a file that does not read, so a lost limit never
            counts as no limit.
        """
        if not os.path.lexists(self.file):
            return EMPTY
        kept = read_json(self.file)
        if not readable(kept):
            raise Unavailable(BROKEN)
        return kept

    def limits(self) -> dict[str, int | None]:
        return {**DEFAULTS, **self.read()["limits"]}

    def signed_lane(self, task: str) -> str:
        """Returns:
            The lane a signed change gave the task last, whatever the register
            says since, for any agent may write a pin there.
        """
        return {task: REGULAR, **self.read()["lanes"]}[task]

    def add(self, by: str, what: str, old: object, new: object) -> dict:
        """Args:
            by: who changed it.
            what: limit:<column> or lane:<task>.

        Returns:
            The change as kept; the new value counts from here.
        """
        with self.lock:
            kept = self.read()
            change = {"id": secrets.token_hex(8), "at": time.time(), "by": by, "what": what, "old": old, "new": new}
            subject, _, name = what.partition(":")
            limits = {**kept["limits"], name: new} if subject == LIMIT else kept["limits"]
            lanes = {**{task: lane for task, lane in kept["lanes"].items() if what != f"{LANE}:{task}"}, **({name: new} if subject == LANE and new != REGULAR else {})}
            write_atomic(self.file, json.dumps({"limits": limits, "lanes": lanes, "history": [*kept["history"], change][-HISTORY_KEPT:]}, sort_keys=True).encode("utf-8"))
            return change


class BoardSteering:
    def board_view(self, may_steer: bool) -> dict:
        """Args:
            may_steer: whether who asks may change the board.

        Returns:
            {limits, working, may_steer, history}: the limit of every column,
            null for none, how many cards it holds now, null while no source
            says, and the changes, newest first; last marks the newest of its
            kind, the only one a click takes back.
        """
        kept, working = self.board_store.read(), self.column_work()
        limits = {**dict.fromkeys((*NAMED, *working)), **DEFAULTS, **kept["limits"]}
        history, seen = [], set()
        for change in reversed(kept["history"]):
            history.append({**change, "last": change["what"] not in seen})
            seen.add(change["what"])
        return {"limits": limits, "working": working, "may_steer": may_steer, "history": history}

    def operator_board(self) -> dict:
        """Returns:
            board_view() for the page of the operator, and backlog, what
            could become a task (backlog_in()).
        """
        return {**self.board_view(bool(self.keys())), "backlog": backlog_in(self.kept / GITHUB)}

    def board_hold(self, column: str) -> str | None:
        """Returns:
            Why nothing more starts in the column now, None while a place is
            free: also while nobody knows its limit or how many work.
        """
        try:
            limit = self.board_store.limits().get(column)
        except Unavailable as error:
            return str(error)
        if limit is None:
            return None
        working = self.column_work()[column]
        if working is None:
            return f"nobody knows how many work in {column} now"
        return f"{column} is at its limit: {working} of {limit}" if working >= limit else None

    def laptop_hold(self, row: dict) -> str | None:
        """Returns:
            board_hold() of the laptop for a register row that would be one
            more in its column, None for one that has its place there already.
        """
        return None if task_column(row) == LAPTOP else self.board_hold(LAPTOP)

    def board_value(self, what: str) -> object:
        """Raises:
            Missing for a task the register does not hold.
        """
        subject, _, name = what.partition(":")
        if subject == LIMIT:
            return self.board_store.limits().get(name)
        row = read_register(self.council / REGISTER).get(name)
        if row is None:
            raise Missing(name)
        return lane_of(row)

    def changed_from(self, what: str, held: object, new: object) -> object:
        """Returns:
            The value a change of what to new starts from: held, and for a
            lane only the register holds the one signed last, so that signing
            a pin of an agent is a change too. It is new when nothing changes.
        """
        subject, _, task = what.partition(":")
        return self.board_store.signed_lane(task) if held == new and subject == LANE else held

    def steer(self, by: str, what: str, old: object, new: object) -> dict:
        """Args:
            by: who changes it, proven before.
            what: limit:<column> or lane:<task>.
            old: the value the change starts from.
            new: the value it gets.

        Returns:
            The kept change.

        Raises:
            Conflict when old is no longer the value; ToolError for a change
            of nothing or one rasci.py refuses.
        """
        with self.board_store.turn(what):
            held = self.board_value(what)
            if held != old:
                raise Conflict({"reason": STALE.format("no limit" if held is None else held)})
            before = self.changed_from(what, held, new)
            if before == new:
                raise ToolError(f"{what} is {'no limit' if held is None else held} already")
            if what.startswith(f"{LANE}:"):
                self.board_store.read()
                self.pin_task(what.removeprefix(f"{LANE}:"), str(new))
            change = self.board_store.add(by, what, before, new)
        self.log.add({"kind": "approval", "title": f"Board: {what} {before} → {new}"[:200], "text": f"changed by {by}", "ref": {"board": change["id"]}})
        return change

    def pin_task(self, task: str, lane: str) -> None:
        row = read_register(self.council / REGISTER).get(task)
        if row is None or not editable(task, row):
            raise ToolError(f"{task!s:.200} is no open task of the register{'' if row is None else f': {status_of(row)}'}")
        run = self.scripts.run(RASCI, lane_argv(task, lane))
        if run["code"] != 0:
            raise ToolError(f"rasci.py refused the lane ({run['code']}): {run['stderr'].strip()[-OUTPUT_SHOWN:]}")

    def known_column(self, column: object) -> str:
        known = (*NAMED, *self.column_work(), *self.board_store.limits())
        if not isinstance(column, str) or column not in known:
            raise ToolError(f"column must be one of {', '.join(dict.fromkeys(known))}")
        return column

    def limit_change(self, payload: dict) -> dict:
        """Returns:
            The limit_item() of a request that names a known column, the
            limit in force and the wanted one.
        """
        column, old, new = self.known_column(payload["column"]), checked_limit(payload["old"]), checked_limit(payload["new"])
        held = self.board_value(f"{LIMIT}:{column}")
        if held != old:
            raise Conflict({"reason": STALE.format("no limit" if held is None else held)})
        return limit_item(column, old, new)

    def sign_limit(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, LIMIT_FIELDS)
        return self.challenge_for([self.limit_change(payload)])

    def change_limit(self, body: bytes) -> dict:
        """Args:
            body: {column, old, new, proof}: the passkey proof over
                limit_item() of the three.

        Returns:
            operator_board() after the change.
        """
        payload = decode(body)
        expect(payload, (*LIMIT_FIELDS, "proof"))
        item = self.limit_change(payload)
        self.operator_proven(payload["proof"], item)
        self.steer(HUMAN, f"{LIMIT}:{item['column']}", item["old"], item["new"])
        return self.operator_board()

    def kept_change(self, change_id: object) -> dict:
        found = next((change for change in self.board_store.read()["history"] if change["id"] == change_id), None)
        if found is None:
            raise Missing(str(change_id))
        return found

    def sign_back(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("id",))
        return self.challenge_for([back_item(self.kept_change(payload["id"]))])

    def take_back(self, body: bytes) -> dict:
        """Args:
            body: {id, proof}: a change of the history and the passkey proof
                over its back_item().

        Returns:
            operator_board() once the value from before counts again; a
            Conflict when somebody changed it since.
        """
        payload = decode(body)
        expect(payload, ("id", "proof"))
        change = self.kept_change(payload["id"])
        self.operator_proven(payload["proof"], back_item(change))
        self.steer(HUMAN, change["what"], change["new"], change["old"])
        return self.operator_board()

    def lane_before(self, job: dict) -> dict:
        """Args:
            job: a job the runner starts now; one that moves a task between
                the lanes takes along the lane it finds.

        Returns:
            job, which runs also when nobody can write that lane down.
        """
        if job.get("kind") == TASK_JOB and pins(job["argv"]):
            try:
                self.jobs.change(job["id"], {"lane": lane_of(read_register(self.council / REGISTER).get(job["task"], {}))})
            except OSError as error:
                self.unkept(f"Lane of {job['task']} is not in the history", job, error)
        return job

    def unkept(self, title: str, job: dict, error: Exception) -> None:
        """Says what a job that is done could not write; a disk that takes no word of it either stops no job."""
        with contextlib.suppress(OSError):
            self.log.add({"kind": "run", "title": title[:200], "text": str(error), "ref": {"task": job["task"], "status": "failed"}})

    def keep_lane(self, job: dict) -> None:
        """Args:
            job: a task job of the operator that just ended; one that moved a
                task between the lanes goes to the history. One whose lane
                before is unknown started from the lane signed last.
        """
        if job["status"] != "done" or not pins(job["argv"]):
            return
        what, new = f"{LANE}:{job['task']}", lane_after(job["argv"])
        try:
            before = self.changed_from(what, {"lane": new, **job}["lane"], new)
            if before != new:
                self.board_store.add(HUMAN, what, before, new)
        except (Unavailable, OSError) as error:
            self.unkept(f"Lane of {job['task']} is not in the history", job, error)

    def wanted_change(self, arguments: dict) -> tuple[str, object]:
        """Returns:
            (what, new value) of the arguments of STEER_TOOL, which name
            either a column and its limit or a task and its lane.
        """
        if "column" in arguments:
            expect(arguments, ("column", "limit"))
            return f"{LIMIT}:{self.known_column(arguments['column'])}", checked_limit(arguments["limit"])
        expect(arguments, ("task", "lane"))
        if arguments["lane"] not in LANES:
            raise ToolError(f"lane must be one of {', '.join(LANES)}")
        if not isinstance(arguments["task"], str):
            raise ToolError("task must be a task of the register")
        return f"{LANE}:{arguments['task']}", arguments["lane"]

    def board_steer(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: {column, limit} or {task, lane}.
            caller: mcp_caller() of the call.

        Returns:
            board_view() after the change, which only the key of the
            chairman makes (chair_refusal(), asked right before the change).
        """
        try:
            what, new = self.wanted_change(arguments)
            with self.board_store.turn(what):
                refusal = self.chair_refusal(caller)
                if refusal:
                    raise ToolError(refusal)
                self.steer(caller["agent"], what, self.board_value(what), new)
        except Missing as error:
            raise ToolError(f"{error} is no task of the register") from None
        except Conflict as error:
            raise ToolError(error.payload["reason"]) from None
        except Unavailable as error:
            raise ToolError(str(error)) from None
        return self.board_view(True)
