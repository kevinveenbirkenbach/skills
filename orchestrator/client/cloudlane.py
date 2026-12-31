"""Returns:
    Lane: the runner's own way for words to cloud agents, beside its cycle,
    so an emergency stop never waits for a row thread, a long GitHub write or
    an install that drains the runner (requirements 304, 440).
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import cloudorders
import cloudreply
import cloudswitch
import drain
import signing
import verifier

LAUNCH = {cloudorders.KIND: cloudorders.send_order, cloudorders.MESSAGE_KIND: cloudorders.send_message, cloudorders.REPLY_KIND: cloudreply.send_reply}
ENDINGS = 20
ENDING_PAUSE = 3.0


class Hub(NamedTuple):
    """Args:
        jobs: lists the queued jobs of the hub.
        claim: claims the job of an id.
        sender: gives the report of the job of an id, which returns {} when
            the hub did not take it.
        trust: the pinned keys, the runner's replay store and the origin a
            job of the hub is checked against.
    """

    jobs: Callable[[], list[dict]]
    claim: Callable[[str], dict]
    sender: Callable[[str], Callable[[dict], dict]]
    trust: verifier.Trust


class Rows(NamedTuple):
    """Args:
        orders: the threads of signed orders.
        messages: the one thread of messages, so two of them never pass the
            limit of one sender together, and of signed answers, which take
            no place from a stop there.
    """

    orders: object
    messages: object


class Lane:
    """Args:
        hub: the calls of the hub and the trust in its jobs.
        places: (runner-jobs/ of the hub state dir, the folder of the drain
            flag or None).
        desk: what cloudorders sends and switches with.
        rows: the threads both kinds run in.
    """

    def __init__(self, hub: Hub, places: tuple[Path, Path | None], desk: cloudorders.Desk, rows: Rows) -> None:
        self.hub = hub
        self.markers, self.approvals = places
        self.desk = desk
        self.rows = rows
        self.closing = threading.Event()
        self.thread: threading.Thread | None = None
        self.told = ""
        self.unsure: dict | None = None

    def rows_for(self, job: dict, draining: bool) -> object | None:
        rows = {cloudorders.KIND: self.rows.orders, cloudorders.MESSAGE_KIND: self.rows.messages, cloudorders.REPLY_KIND: self.rows.messages}.get(job.get("kind"))
        item = job.get("item")
        stops = isinstance(item, dict) and item.get("action") == cloudswitch.STOP
        return rows if rows is not None and (stops or not draining) and rows.free() else None

    def turn(self) -> None:
        """Returns:
            Nothing; claims what waits, while an install drains the runner
            only a stop, and starts each in its own thread. A job whose claim
            got no answer, the unsure one, is begun by the next look when the
            hub no longer lists it, since then the hub took the claim.
        """
        draining = drain.state(self.approvals, time.time()) is not None
        jobs = self.hub.jobs()
        if self.unsure is not None and all(job["id"] != self.unsure["id"] for job in jobs):
            self.begin(self.unsure)
        self.unsure = None
        for job in jobs:
            if self.rows_for(job, draining) is None:
                continue
            self.unsure = job
            with contextlib.suppress(urllib.error.HTTPError):
                self.begin(self.hub.claim(job["id"]))
            self.unsure = None

    def begin(self, claimed: dict) -> None:
        send = self.hub.sender(claimed["id"])
        reason = cloudorders.refusal(claimed, self.hub.trust, self.desk.standing) or drain.mark(self.markers, claimed)
        if reason is None:
            (self.rows.orders if claimed["kind"] == cloudorders.KIND else self.rows.messages).start(self.work(claimed, send))
        else:
            self.tell(send, {"output": reason, "code": None, "refused": True})

    def tell(self, send: Callable[[dict], dict], result: dict) -> dict:
        """Returns:
            The hub's reply; an end is told again while the hub restarts,
            since an order that never ends keeps the next one of its kind out.
        """
        ends = result["refused"] or result["code"] is not None
        for _ in range(ENDINGS if ends else 1):
            reply = send(result)
            if reply or not ends:
                return reply
            time.sleep(ENDING_PAUSE)
        return {}

    def work(self, claimed: dict, send: Callable[[dict], dict]) -> Callable[[], None]:
        def run() -> None:
            try:
                LAUNCH[claimed["kind"]](claimed, self.desk, lambda result: self.tell(send, result))
            except signing.Refused as error:
                self.tell(send, {"output": str(error), "code": None, "refused": True})
            except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- a job that ends without a report would block every later order of its kind
                self.tell(send, {"output": f"failed on this host: {type(error).__name__}", "code": 1, "refused": False})
            finally:
                drain.unmark(self.markers, self.approvals, claimed)

        return run

    def once(self) -> None:
        try:
            self.turn()
            self.told = ""
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- whatever goes wrong in one look, the next stop must be found
            text = f"runner: no look for words to cloud agents: {type(error).__name__}: {error}"
            if text != self.told:
                print(text, file=sys.stderr)
            self.told = text

    def start(self, interval: float) -> None:
        def poll() -> None:
            while not self.closing.wait(interval):
                self.once()

        self.thread = threading.Thread(target=poll, daemon=True)
        self.thread.start()

    def idle(self) -> bool:
        return self.rows.orders.idle() and self.rows.messages.idle()

    def close(self) -> None:
        """Returns:
            Nothing once no order is claimed any more and those claimed ended.
        """
        self.closing.set()
        if self.thread is not None:
            self.thread.join()
        self.rows.orders.join()
        self.rows.messages.join()


def desk_of(gh: Callable, replay: Path, rasci: Path | None, sample: Path | None) -> cloudorders.Desk:
    """Args:
        gh: github_actions.gh_runner() of the runner.
        replay: the runner's replay store, whose folder keeps the ledger of
            the messages and the order that stands.
        rasci: the installed rasci.py, beside whose skill kvb-org-parallel is
            installed; None without a register.
        sample: the host's github.json, beside which the hub reads the state
            of the stop; None without --github.
    """
    return cloudorders.Desk(
        gh=gh, ledger=replay.with_name("cloud-messages.jsonl"), rules=rasci.parents[2] / "kvb-org-parallel" / "scripts" / "cloud_rules.py" if rasci else None,
        state=sample.with_name("cloud-rules.json") if sample else None, standing=cloudswitch.Standing(replay.with_name("cloud-standing.json")),
        agents=sample.with_name("cloud-agents.json") if sample else None,
    )
