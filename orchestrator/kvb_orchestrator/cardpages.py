from __future__ import annotations

import json
import os
import stat
import sys
import threading
import time
from itertools import batched

from .denying import request_status, request_words
from .diffs import DIFF_SUFFIX, DROPPED_SUFFIXES
from .errors import Missing
from .handover import done_recently, latest_handed
from .inbox import LAPSE_WINDOW
from .pictures import SUFFIX, SUFFIXES, shown_on
from .records import iso_epoch, read_json, write_atomic
from .register import REGISTER, operator_rows, read_register
from .signed import signing

DAY = 86400
JUMP = 2 * DAY
PASS_FILE = "card-pages.json"
CHECK_SECONDS = 600.0
STEP = 100
PAUSE = 0.02
PAGE = ".html"
LISTING = ".json"
OWNERS = {PAGE: "review", LISTING: "review", **{suffix: kind_name for kind_name, suffix in DIFF_SUFFIX.items()}, **{suffix: kind_name for kind_name, suffixes in DROPPED_SUFFIXES.items() for suffix in suffixes}, **dict.fromkeys(SUFFIXES, "decision")}
SHOWN = {"review": PAGE, "ask": DIFF_SUFFIX["ask"]}
CARD_KINDS = ("review", "ask", "decision", "rule")


def answered(record: dict, changed: float, now: float) -> float | None:
    """Args:
        record: a review or an ask.
        changed: when its file last changed, in epoch seconds.
        now: the current time in epoch seconds.

    Returns:
        When its card left the deck: its answer, its replacement or its
        withdrawal; for an ask nobody answered, the end of the LAPSE_WINDOW
        Match still shows it in; changed for an answered record without a
        date. None while the card is open.
    """
    if record["status"] == "pending":
        gone = record["expires"] + LAPSE_WINDOW if "expires" in record else now + DAY
        return gone if gone <= now else None
    decided = iso_epoch(record.get("decided"))
    return changed if decided is None else decided


class CardPages:
    def register_known(self) -> bool:
        """Returns:
            Whether the register can tell which rows are open: a hub without
            one has none, a file that holds no object tells nothing.
        """
        register = self.council / REGISTER
        return not register.exists() or isinstance(read_json(register), dict)

    def deck_sources(self, now: float) -> set[str] | None:
        """Args:
            now: the current time in epoch seconds.

        Returns:
            The card id of every answered review and decision the deck still
            shows: the reviews the verify steps of an open operator row name,
            the card its handover marker names, the one its newest job came
            from and the one of a job done_recently(). None unless
            register_known().
        """
        if not self.register_known():
            return None
        tasks = read_register(self.council / REGISTER)
        shown = {row["task"]: row["command"] for row in operator_rows(tasks)}
        verified = {f"review:{review_id}" for command in shown.values() for review_id in signing.verified_reviews(command)}
        marked = {str(tasks[task]["handover"]) for task in shown if "handover" in tasks[task]}
        handed = latest_handed(self.jobs.listed()).items()
        return verified | marked | {job["source"] for task, job in handed if task in shown or done_recently(job, now)}

    def page_left(self, name: str, changed: float, now: float, kept: set[str] | None) -> float | None:
        """Args:
            name: a file of the store, <card id><suffix>.
            changed: when it last changed, in epoch seconds.
            now: the current time in epoch seconds.
            kept: deck_sources(), whose files all stay; None keeps those of
                every answered review and decision.

        Returns:
            Since when nobody needs the file: answered() of its card, and
            its last change when nobody knows a card for it. None while it
            stays, as the LISTING of a known review always does, since the
            branch tree counts the files the review touched from it.
        """
        item_id, dot, rest = name.partition(".")
        kind_name = OWNERS.get(f"{dot}{rest}")
        record = {"review": self.reviews, "ask": self.asks, "decision": self.decisions}[kind_name].get(item_id) if kind_name else None
        if record is not None and (f"{dot}{rest}" == LISTING or (kind_name != "ask" and (kept is None or f"{kind_name}:{item_id}" in kept))):
            return None
        return changed if record is None else answered(record, changed, now)

    def drop_pages(self, now: float, stop: threading.Event) -> dict:
        """Args:
            now: the time the pass counts from, in epoch seconds.
            stop: ends the pass between two steps once set.

        Returns:
            {files, bytes} the pass removed, STEP files at a time with a
            PAUSE between them, so no request waits for it.
        """
        folder, days = self.reviews.pages, self.settings.get()["pages"]["days"]
        files = freed = 0
        for names in batched(sorted(os.listdir(folder)), STEP):
            kept = self.deck_sources(now)
            for name in names:
                try:
                    found = os.lstat(folder / name)
                except FileNotFoundError:
                    continue
                left = self.page_left(name, found.st_mtime, now, kept)
                if stat.S_ISREG(found.st_mode) and left is not None and now - left > days * DAY:
                    (folder / name).unlink(missing_ok=True)
                    files, freed = files + 1, freed + found.st_size
            if stop.wait(PAUSE):
                break
        return {"files": files, "bytes": freed}

    def pages_pass(self, now: float, stop: threading.Event) -> bool:
        """Args:
            now: the current time in epoch seconds.
            stop: ends the pass once set.

        Returns:
            Whether a pass ran: once a DAY, counted over restarts in
            PASS_FILE. The first one over a store that holds files and each
            that removed one write a line into the log. After more than a
            JUMP only the time is noted and nothing removed until a DAY
            later, as the clock may be wrong.
        """
        file = self.reviews.file.with_name(PASS_FILE)
        last = read_json(file)
        first = not isinstance(last, dict) or not isinstance(last.get("at"), int | float)
        if not first and 0 <= now - last["at"] < DAY:
            return False
        if not first and now - last["at"] > JUMP:
            write_atomic(file, json.dumps({"at": now, "files": 0, "bytes": 0}).encode("utf-8"))
            return False
        filled = any(self.reviews.pages.iterdir())
        found = self.drop_pages(now, stop)
        write_atomic(file, json.dumps({"at": now, **found}).encode("utf-8"))
        if found["files"] or (first and filled):
            noun = "file" if found["files"] == 1 else "files"
            self.log.add({"kind": "run", "agent": "hub", "title": f"Card pages: {found['files']} {noun} left, {found['bytes'] / 1e6:.1f} MB freed", "ref": {"status": "done", "pages": found}})
        return True

    def opened_card(self, kind_name: str, item_id: str) -> dict:
        """Args:
            kind_name: one of CARD_KINDS.
            item_id: the card's id.

        Returns:
            {kind, id, question, options, answer, note, agent, created,
            decided, page, pictures} of a card, answered or open: page is
            the path its page opens under, "gone" once it or the pictures
            of the card left the store, "" for a card without either;
            pictures the ones the store still holds.

        Raises:
            Missing for a card the hub holds no record of.
        """
        record = {"review": self.reviews, "ask": self.asks, "decision": self.decisions, "rule": self.rule_requests}[kind_name].get(item_id)
        if record is None:
            raise Missing(item_id)
        facts = {
            "review": lambda: {"question": record["title"], "answer": record["status"], "note": record.get("notes", "")},
            "ask": lambda: {"question": f"{record['tool']}: {record['command']}", "answer": record["status"], "note": record.get("reason", "")},
            "decision": lambda: {"question": record["question"], "options": [option["label"] for option in record["options"]], "answer": record["choice"] or record["status"], "note": ""},
            "rule": lambda: {"question": request_words(record), "answer": request_status(record, time.time()), "note": record["why"]},
        }[kind_name]()
        suffix = SHOWN.get(kind_name)
        held = suffix is not None and (self.reviews.pages / f"{item_id}{suffix}").is_file()
        pictures = [entry for entry in shown_on(record).get("pictures", []) if (self.reviews.pages / f"{item_id}{SUFFIX.format(entry['n'])}").is_file()]
        return {"kind": kind_name, "id": item_id, "options": [], **facts, "agent": record.get("agent", ""), "created": iso_epoch(record.get("created")), "decided": iso_epoch(record.get("decided")), "page": self.page_state(kind_name, record, held or bool(pictures)), "pictures": pictures}

    def page_state(self, kind_name: str, record: dict, held: bool) -> str:
        if kind_name == "review" and held:
            return f"/reviews/{record['id']}/page"
        return "gone" if not held and (kind_name == "review" or record.get("diff_files") or record.get("pictures")) else ""


def paging(hub: CardPages, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose store of card pages is kept small.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs pages_pass() at the start and
        looks every CHECK_SECONDS whether the next one is due, printing a
        failed pass.
    """

    def run() -> None:
        while True:
            try:
                hub.pages_pass(time.time(), stop)
            except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed pass must not end the thread, the next one tries again
                print(f"card pages: {type(error).__name__}: {error}; the next pass will retry it", file=sys.stderr, flush=True)
            if stop.wait(CHECK_SECONDS):
                return

    thread = threading.Thread(target=run, name="card pages", daemon=True)
    thread.start()
    return thread
