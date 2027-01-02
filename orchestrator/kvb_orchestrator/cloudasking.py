from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from .accounts import resolve
from .cloudagents import CLOUD_FILE, OPERATOR, served
from .frozen import derived
from .github import GITHUB
from .jobs import CLOUD_JOB, CLOUD_REPLY
from .packagedesk import KIND, Packaging
from .records import digest, epoch, read_json
from .signed import signing
from .takingback import WITHDRAWN

PREFIX = "cloud/"
LABEL = re.compile(r"\baccount-[1-9][0-9]*\b")
ANSWERS = [
    {"label": "Yes", "description": "Yes, or: go on the way you took meanwhile."},
    {"label": "No", "description": "No; type what the agent should do instead."},
]
PUBLIC = "It is written below the pull request, where everybody who may see it reads it."
DELIVERY = {None: "queued", True: "sent", False: "failed"}


@dataclass
class CloudDesk:
    """Args:
        stamp: the modification time of the last list whose questions became
            cards and the label of the account signed in then, so a poll
            between two lists asks nothing.
        shelf: the modification time of the last shelf of packages whose
            causes became cards.
    """

    stamp: tuple[int, str] = (0, "")
    shelf: int = 0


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


def way_to(lane: dict, question: dict, label: str) -> str:
    """Returns:
        The kind of the job an answer to the question goes out as: CLOUD_JOB
        into the session of a start log on the account label, else
        CLOUD_REPLY below the open pull request of an agent that numbers its
        questions, "" when no answer can reach it.
    """
    if label and lane["account"] == label and lane["answerable"]:
        return CLOUD_JOB
    return CLOUD_REPLY if question["id"] and lane["pull"] and lane["ended"] is None else ""


def way_of(record: dict) -> str:
    """Returns:
        The kind of the job the answer to that card goes out as, CLOUD_JOB
        for a card from before cards named their way.
    """
    return {"way": CLOUD_JOB, **record}["way"]


def options(way: str) -> list[dict[str, str]]:
    """Returns:
        ANSWERS, which say so where the answer becomes a public comment.
    """
    return [{**one, "description": f"{one['description']} {PUBLIC}"} for one in ANSWERS] if way == CLOUD_REPLY else ANSWERS


def reachable(lanes: list[dict], label: str) -> dict[str, tuple[dict, dict, str]]:
    """Args:
        lanes: those of served().
        label: that of the account the host is signed in to, "" without one.

    Returns:
        (lane, question, way_to() it) by question_key() of each question to
        the operator that an answer can reach.
    """
    asked = [(lane, question, way_to(lane, question, label)) for lane in lanes for question in lane["questions"] if question["to"] == OPERATOR]
    return {question_key(lane, question): (lane, question, way) for lane, question, way in asked if way}


def card_of(record: dict | None) -> dict | None:
    """Returns:
        {id, status} of the card of a question: pending, or once the operator
        answered it how far the answer is: queued, sent or failed.
    """
    return None if record is None else {"id": record["id"], "status": "pending" if record["status"] == "pending" else DELIVERY[record["sent"]]}


def asked_in_lanes(decisions: list[dict]) -> dict[str, dict]:
    return {record["lane"]: record for record in decisions if "lane" in record and KIND not in record and record["status"] != WITHDRAWN}


class CloudAsking(Packaging):
    def signed_in(self) -> str:
        """Returns:
            The label, such as account-1, that the operator wrote into the
            note of the active account (Accounts page), "" without one. An
            answer reaches only the sessions of the account the host is
            signed in to, and the start log names a session's account by the
            same label.
        """
        listed = self.accounts.ledger.listed()
        email = resolve(listed, *self.accounts.standing(listed))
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
        """Keeps one card per reachable() question and withdraws the others.

        Returns:
            Nothing. A waiting card whose answer would take another way now
            is one of the others: its question is asked anew, so nothing the
            operator signed for a session is ever written in public.
        """
        self.ask_packages()
        self.remind_windows()
        try:
            changed = (self.kept / GITHUB / CLOUD_FILE).stat().st_mtime_ns
        except OSError:
            return
        label = self.signed_in()
        stamp = (changed, label)
        with self.decisions.changed:
            if stamp == self.cloud_desk.stamp:
                return
            self.cloud_desk.stamp = stamp
            lanes = served(self.kept / GITHUB)["lanes"]
            if lanes is None:
                return
            asked, cards = reachable(lanes, label), self.lane_cards()
            moved = {key for key in asked.keys() & cards.keys() if cards[key]["status"] == "pending" and way_of(cards[key]) != asked[key][2]}
            for key in moved | (cards.keys() - asked.keys()):
                self.decisions.decide(cards[key]["id"], {"status": WITHDRAWN})
            for key in moved | (asked.keys() - cards.keys()):
                self.ask_lane(key, *asked[key])

    def ask_lane(self, key: str, lane: dict, asked: dict, way: str) -> None:
        asker, question = f"{PREFIX}{lane['topic']}", signing.cloud_question(asked)
        fields = {"question": question, "options": options(way), "agent": asker, "recommended": "", "documents": [], "documents_sha256": "", "lane": key, "way": way, "sent": None}
        record = self.decisions.add({**fields, "status": "pending", "choice": None, "decided": None, "created_ts": time.time()})
        self.audit.append("decision.created", asker, f"decision:{record['id']}", {"question": question, "options": [option["label"] for option in ANSWERS], "recommended": ""})

    def answer_lane(self, item: dict, proof: dict) -> str:
        """Args:
            item: a checked decision item whose question a cloud agent asked.
            proof: its verified signature, which the runner verifies again.

        Returns:
            The outcome words for the stream: the answer goes to the runner,
            which sends exactly the signed text to the agent the way the
            card named, into its session for a card from before cards named
            one. A card whose way no longer holds is withdrawn first. Its
            job is stored before the card closes, so a hub that ends in
            between loses no answer, and a card with a job takes no second.
        """
        if KIND in self.decisions.get(item["id"]):
            return self.answer_package(self.decisions.get(item["id"]), item)
        self.ask_lanes()
        to = item["signed"]["to"]
        fields = {"kind": way_of(self.decisions.get(item["id"])), "task": to, "decision": item["id"], "choice": item["label"], "item": item["signed"], "command": f"answer to {to}", "directory": "", "sha256": "", "status": "queued", "proof": proof}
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
