from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from .accounts import active, resolve
from .cloudagents import CLOUD_FILE, OPERATOR, served
from .frozen import derived
from .github import GITHUB
from .jobs import CLOUD_JOB
from .records import digest, epoch, read_json
from .takingback import WITHDRAWN

PREFIX = "cloud/"
LABEL = re.compile(r"\baccount-[1-9][0-9]*\b")
ANSWERS = [
    {"label": "Yes", "description": "Yes, or: go on the way you took meanwhile."},
    {"label": "No", "description": "No; type what the agent should do instead."},
]
DELIVERY = {None: "queued", True: "sent", False: "failed"}


@dataclass
class CloudDesk:
    """Args:
        stamp: the modification time of the last list whose questions became
            cards, so a poll between two lists asks nothing.
    """

    stamp: int = 0


def last_read(folder: Path) -> dict[str, float | None]:
    """Args:
        folder: as served() takes it.

    Returns:
        When GitHub last answered for a cloud agent, by topic, {} while the
        host's list does not tell.
    """
    data = read_json(folder / CLOUD_FILE)
    read = data.get("read") if isinstance(data, dict) else None
    return {topic: epoch(moment) for topic, moment in read.items()} if isinstance(read, dict) else {}


def question_key(lane: dict, question: dict) -> str:
    return digest("\n".join(filter(None, (lane["topic"], question["id"], question["text"]))))


def question_words(question: dict) -> str:
    return f"{question['text']} It went on meanwhile: {question['way']}" if question["way"] else question["text"]


def reachable(lanes: list[dict], label: str) -> dict[str, tuple[dict, dict]]:
    """Args:
        lanes: those of served().
        label: that of the account the host is signed in to, "" without one.

    Returns:
        (lane, question) by question_key() of each question to the operator
        that an answer can reach: in the session of a start log, on that
        account.
    """
    reached = [lane for lane in lanes if label and lane["account"] == label and lane["answerable"]]
    return {question_key(lane, question): (lane, question) for lane in reached for question in lane["questions"] if question["to"] == OPERATOR}


def card_of(record: dict | None) -> dict | None:
    """Returns:
        {id, status} of the card of a question: pending, or once the operator
        answered it how far the answer is: queued, sent or failed.
    """
    return None if record is None else {"id": record["id"], "status": "pending" if record["status"] == "pending" else DELIVERY[record["sent"]]}


def asked_in_lanes(decisions: list[dict]) -> dict[str, dict]:
    return {record["lane"]: record for record in decisions if "lane" in record and record["status"] != WITHDRAWN}


class CloudAsking:
    def signed_in(self) -> str:
        """Returns:
            The label, such as account-1, that the operator wrote into the
            note of the active account (Accounts page), "" without one. An
            answer reaches only the sessions of the account the host is
            signed in to, and the start log names a session's account by the
            same label.
        """
        listed = self.accounts.ledger.listed()
        email = resolve(listed, active(self.accounts.sessions), self.accounts.pinned(listed))
        found = LABEL.search(" ".join(account["note"] for account in listed if account["email"] == email))
        return found.group(0) if found else ""

    def lane_cards(self) -> dict[str, dict]:
        """Returns:
            The decisions cloud agents asked, by question_key(), without the
            withdrawn ones.
        """
        return derived(self.decisions.rows(), asked_in_lanes)

    def cloud_agents(self) -> dict:
        """Returns:
            served() of the host's list, each question with card, card_of()
            it, None without one, and each lane with read: when GitHub last
            answered for a lane it is silent on now, None for never and for
            every other lane, which stays the same from list to list.
        """
        folder, cards = self.kept / GITHUB, self.lane_cards()
        found, read = served(folder), last_read(folder)
        for lane in found["lanes"] or []:
            lane["questions"] = [{**question, "card": card_of(cards.get(question_key(lane, question)))} for question in lane["questions"]]
            lane["read"] = read.get(lane["topic"]) if lane["unread"] else None
        return found

    def ask_lanes(self) -> None:
        """Turns each reachable() question into one decision card, and withdraws a waiting one nobody asks now."""
        try:
            stamp = (self.kept / GITHUB / CLOUD_FILE).stat().st_mtime_ns
        except OSError:
            return
        with self.decisions.changed:
            if stamp == self.cloud_desk.stamp:
                return
            self.cloud_desk.stamp = stamp
            lanes = served(self.kept / GITHUB)["lanes"]
            if lanes is None:
                return
            asked, cards = reachable(lanes, self.signed_in()), self.lane_cards()
            for key in asked.keys() - cards.keys():
                self.ask_lane(key, *asked[key])
            for key in cards.keys() - asked.keys():
                self.decisions.decide(cards[key]["id"], {"status": WITHDRAWN})

    def ask_lane(self, key: str, lane: dict, asked: dict) -> None:
        asker, question = f"{PREFIX}{lane['topic']}", question_words(asked)
        fields = {"question": question, "options": ANSWERS, "agent": asker, "recommended": "", "documents": [], "documents_sha256": "", "lane": key, "sent": None}
        record = self.decisions.add({**fields, "status": "pending", "choice": None, "decided": None, "created_ts": time.time()})
        self.audit.append("decision.created", asker, f"decision:{record['id']}", {"question": question, "options": [option["label"] for option in ANSWERS], "recommended": ""})

    def answer_lane(self, item: dict, proof: dict) -> str:
        """Args:
            item: a checked decision item whose question a cloud agent asked.
            proof: its verified signature, which the runner verifies again.

        Returns:
            The outcome words for the stream: the answer goes to the runner,
            which sends exactly the signed text into the agent's session. Its
            job is stored before the card closes, so a hub that ends in
            between loses no answer, and a card with a job takes no second.
        """
        to = item["signed"]["to"]
        fields = {"kind": CLOUD_JOB, "task": to, "decision": item["id"], "choice": item["label"], "item": item["signed"], "command": f"answer to {to}", "directory": "", "sha256": "", "status": "queued", "proof": proof}
        with self.decisions.changed:
            status = self.decisions.get(item["id"])["status"]
            if status != "pending":
                return f"already {status}"
            if self.jobs.copied(lambda job: job.get("decision") == item["id"]):
                return "already handed to the runner"
            self.close_card(self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None}))
        return "decided · handed to the runner"

    def close_card(self, job: dict) -> None:
        """Args:
            job: the stored answer to a card, which closes unless it has.
        """
        self.decisions.decide(job["decision"], {"status": "decided", "choice": job["choice"], "job": job["id"]})

    def lane_answered(self, job: dict) -> None:
        """Args:
            job: an answer that just left the runner; one that did not arrive
                stays with its output in Waits on Operator.
        """
        sent = job["status"] == "done"
        self.close_card(job)
        self.decisions.change(job["decision"], {"sent": sent})
        if not sent:
            self.jobs.change(job["id"], {"dismissed": False})
