"""What a line and the operator say about the packages of the cloud agents (requirement 464)."""

from __future__ import annotations

import functools
import hashlib
import secrets
import time

from .callers import SIGNED
from .cloudagents import served
from .errors import Conflict, ToolError, Unavailable
from .fields import decode, expect
from .github import GITHUB
from .leaks import detector
from .linebook import LINES_FILE, LineBook, given
from .operatorwords import asks_for
from .packages import (
    JOINED,
    MERGED,
    SHELF_FILE,
    STANDS,
    answers_in,
    merged_in,
    shelf_in,
    texts_in,
    visible,
    withheld,
)
from .signed import signing
from .skill_scripts import script_module
from .takingback import WITHDRAWN

PACKAGE_ACTIONS = {"/api/packages/text": "package_text", "/api/packages/answers/sign": "sign_answers", "/api/packages/answers": "switch_answers"}
STAND_TOOL, ANSWER_TOOL = "cloud_package", "cloud_answer"
PREFIX, KIND = "cloud/", "package"
SETTINGS_SCRIPT = "kvb-org-parallel/scripts/package_settings.py"
HOLD, ASKS, FOURTH = "hold", "asks", "fourth"
TEXT_LIMIT, REASON_LIMIT, MARK_CHARS = 4000, 300, 12
OPERATOR = "Operator"
LIFTS = ("New credential made", "It is no secret")
SEND = "Send it"
BELOW = "If its session takes no message, this goes below its pull request, where everybody who may see it reads it."
OPTIONS = {
    HOLD: [{"label": LIFTS[0], "description": "The old value opens nothing any more. The package is shown and its line is called."}, {"label": LIFTS[1], "description": "It only looks like one. The package is shown and its line is called."}],
    ASKS: [{"label": "Yes", "description": f"Yes, or: go on the way you took meanwhile. {BELOW}"}, {"label": "No", "description": f"No; type what the agent should do instead. {BELOW}"}],
    FOURTH: [{"label": SEND, "description": f"The agent gets these words with the next run of this computer. {BELOW}"}, {"label": "Do not send it", "description": "The agent goes on the way it took."}],
}
UNBOUND = "only a session the operator bound to an agent name speaks for a line"


def answers_item(stopped: bool) -> dict:
    return {"kind": "line-answers", "stopped": stopped}


def owned(row: dict, name: str) -> bool:
    return bool(row["owner"]) and row["owner"].casefold() == name.casefold()


def hold_text(row: dict) -> str:
    return f"The package of cloud agent {row['topic']}, version {row['version']}, holds what looks like a secret: {'; '.join(row['held'])}. Nobody sees it until you answer. Did you make a new credential in its place?"


def stood(book: dict, row: dict) -> dict[str, str]:
    """Returns:
        {stands, by, reason}: what its line says about this very version of
        the package, empty while it says nothing.
    """
    said = {"fingerprint": "", **book["standing"].get(row["topic"], {})}
    return {name: said[name] if said["fingerprint"] == row["fingerprint"] else "" for name in ("stands", "by", "reason")}


def written(book: dict, row: dict, sent: dict[str, dict]) -> list[dict]:
    """Args:
        sent: answers_in() of the host.

    Returns:
        What the lines wrote the agent of this order, and what became of it.
    """
    return [
        {**{name: visible(answer[name]) for name in ("question", "text", "by")}, "at": answer["at"], **({"state": "waits", "reason": ""} | sent.get(answer["id"], {}))}
        for answer in book["answers"] if answer["topic"] == row["topic"] and answer["order"] == row["order"]
    ]


def outlived(asked: dict[str, dict], due: dict) -> list[dict]:
    """Returns:
        The waiting cards whose cause is gone; the one for a later answer has
        no cause in a package.
    """
    return [record for key, record in asked.items() if key not in due and record["status"] == "pending" and record[KIND]["kind"] != FOURTH]


class Packaging:
    @functools.cached_property
    def lines(self) -> LineBook:
        return LineBook(self.own_state / LINES_FILE)

    def packages_fit(self, cloud: dict) -> dict:
        """Args:
            cloud: the cloud part of the routing setting.

        Returns:
            Every level of its packages.

        Raises:
            ToolError for an entry that means nothing, by its place, and for
            any entry while the script that knows them is not installed.
        """
        packages = {"packages": {}, **cloud}["packages"]
        script = script_module(self.scripts.skills / SETTINGS_SCRIPT)
        if script is None and packages:
            raise ToolError(f"routing.cloud.packages needs {SETTINGS_SCRIPT}, which is not installed: run make install")
        try:
            return script.checked(packages) if script else {}
        except ValueError as error:
            raise ToolError(str(error)) from error

    def package_settings(self, row: dict) -> dict:
        """Returns:
            {value, level} of each field for the order of the package, {}
            while nobody can read what is set.
        """
        try:
            setting = self.packages_fit(self.settings.get()["routing"]["cloud"])
        except ToolError:
            return {}
        return script_module(self.scripts.skills / SETTINGS_SCRIPT).valued(setting, row["repository"], row["topic"]) if setting else {}

    def free_answers(self, row: dict) -> int:
        """Returns:
            How many answers a line gives this agent without a click; none
            while nobody can read what is set.
        """
        found = self.package_settings(row)
        return found["answers"]["value"] if found else 0

    def packages_page(self) -> dict:
        """Returns:
            shelf_in() with pull, the pull request of its topic, stands, by
            and reason of each package, how it stands with its line, and
            answers, what the lines wrote its agent;
            settings, package_settings() of its order; stopped, whether the
            operator stopped the answers; free, how many a line gives without
            his click where no finer level says less.
        """
        folder, book = self.kept / GITHUB, self.lines.read()
        found, sent, merged = shelf_in(folder), answers_in(folder), merged_in(folder)
        pulls = {row["topic"]: None for row in found["packages"]} | {lane["topic"]: lane["pull"] for lane in served(folder)["lanes"] or [] if lane["pull"]}
        for row in found["packages"]:
            commit = merged.get(row["fingerprint"], "")
            row |= {"pull": pulls[row["topic"]], "settings": self.package_settings(row), "answers": written(book, row, sent), **stood(book, row), "commit": commit} | ({"stands": MERGED} if commit else {})
        return {**found, "stopped": book["stopped"], "free": self.free_answers({"repository": "", "topic": ""})}

    def package_text(self, body: bytes) -> dict:
        """Args:
            body: {topic}.

        Returns:
            texts_in() of its package.

        Raises:
            Conflict for one that is held or gone.
        """
        payload = decode(body)
        expect(payload, ("topic",))
        row = self.package_of(payload["topic"])
        if row is None or withheld(row):
            raise Conflict({"status": "held" if row else "gone"})
        return texts_in(self.kept / GITHUB, row["topic"])

    def package_of(self, topic: object) -> dict | None:
        return next((row for row in shelf_in(self.kept / GITHUB)["packages"] if row["topic"] == topic), None)

    def answers_change(self, payload: dict) -> list[dict]:
        """Args:
            payload: {stopped}: whether every answer of a line stays here,
                also those that wait.

        Returns:
            What the passkey signs: letting them go on. A stop needs none.
        """
        expect(payload, ("stopped",))
        if not isinstance(payload["stopped"], bool):
            raise ToolError("stopped is true or false")
        return [] if payload["stopped"] else [answers_item(payload["stopped"])]

    def sign_answers(self, body: bytes) -> dict:
        return self.challenge_for(self.answers_change(decode(body)))

    def switch_answers(self, body: bytes) -> dict:
        """Args:
            body: as answers_change() takes it, with the proof.
        """
        payload = decode(body)
        proof = payload.pop("proof", None)
        for item in self.answers_change(payload):
            self.operator_proven(proof, item)
        with self.lines.changed() as book:
            book["stopped"] = payload["stopped"]
        self.log.add({"kind": "settings", "title": "answers of the lines to cloud agents", "text": "stopped" if payload["stopped"] else "go on", "ref": {}})
        return {"stopped": payload["stopped"]}

    def line_of(self, topic: object, caller: dict | None) -> tuple[dict, str]:
        """Returns:
            (the package of the topic, the bound name of the caller).

        Raises:
            ToolError unless the caller owns the topic of a package that is
            shown, and while the book of the lines does not read.
        """
        name = caller["agent"] if caller is not None and caller["state"] == SIGNED else ""
        if not name:
            raise ToolError(UNBOUND)
        row = self.package_of(topic)
        if row is None or withheld(row):
            raise ToolError("topic must name a package the hub shows")
        try:
            self.lines.read()
        except Unavailable as error:
            raise ToolError(str(error)) from error
        if not owned(row, name):
            raise ToolError(f"the topic belongs to {row['owner']}, whose order it answers; only that line speaks here")
        return row, name

    def stand_package(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: {topic, stands, fingerprint, reason}: the fingerprint
                of the package.json the line read, and why it declines.
            caller: mcp_caller() of the call.

        Returns:
            {topic, version, stands}, and for joined the trailer the line
            writes into its commit, so that the merge is seen.
        """
        expect({"reason": "", **arguments}, ("topic", "stands", "fingerprint", "reason"))
        row, name = self.line_of(arguments["topic"], caller)
        stands, reason = arguments["stands"], arguments.get("reason", "")
        if stands not in STANDS:
            raise ToolError(f"stands is one of {', '.join(STANDS)}")
        if arguments["fingerprint"] != row["fingerprint"]:
            raise ToolError(f"version {row['version']} has another fingerprint than the one you read: read the newest package first")
        if not isinstance(reason, str) or len(reason) > REASON_LIMIT or (stands == "declined" and not reason.strip()):
            raise ToolError(f"a declined package needs a reason of at most {REASON_LIMIT} characters")
        with self.lines.changed() as book:
            book["standing"][row["topic"]] = {"fingerprint": row["fingerprint"], "version": row["version"], "stands": stands, "by": name, "at": time.time(), "reason": " ".join(reason.split())}
        return {"topic": row["topic"], "version": row["version"], "stands": stands} | ({"trailer": f"Package: {row['topic']} {row['fingerprint'][:MARK_CHARS]}"} if stands == JOINED else {})

    def answer_agent(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: {topic, question, text}: the title of an open question
                of the package, and the answer.
            caller: mcp_caller() of the call.

        Returns:
            {status, left}: queued for the next run of the host's timer, or
            card once the free_answers() went out, and how many are left.
        """
        expect(arguments, ("topic", "question", "text"))
        row, name = self.line_of(arguments["topic"], caller)
        question = self.open_question(row, arguments["question"])
        text = self.answer_checked(arguments["text"])
        answer = {"id": secrets.token_hex(8), "topic": row["topic"], "order": row["order"], "question": question["title"], "text": text, "by": name, "at": time.time(), "decision": ""}
        with self.lines.changed() as book:
            if book["stopped"]:
                raise ToolError("the operator stopped the answers to cloud agents; the agent goes on the way it took")
            sent = given(book, row["topic"], row["order"])
            left = self.free_answers(row) - sent
            if left > 0:
                book["answers"].append(answer)
        if left > 0:
            return {"status": "queued", "left": left - 1}
        self.package_card(f"{FOURTH} {answer['id']}", f"{name} gave cloud agent {row['topic']} {sent} answers already. Send this one to its question “{question['title']}”?\n\n{text}", {"kind": FOURTH, "answer": answer})
        return {"status": "card", "left": 0}

    def open_question(self, row: dict, title: object) -> dict:
        """Raises:
            ToolError for a title that is no question of the package, and for
            a question only the operator answers.
        """
        asked = [question for question in texts_in(self.kept / GITHUB, row["topic"])["questions"] if question["title"] == title]
        if not asked:
            raise ToolError("question must be the title of a question in the newest package of the topic, word by word")
        wanted = asks_for(f"{title}\n{asked[0]['text']}")
        if wanted:
            raise ToolError(f"it asks for {wanted}, which no line gives: the operator has its card")
        return asked[0]

    def answer_checked(self, text: object) -> str:
        if not isinstance(text, str) or not text.strip() or len(text) > TEXT_LIMIT:
            raise ToolError(f"an answer is a text of at most {TEXT_LIMIT} characters")
        problem = signing.hidden_problem(text, "text")
        if problem:
            raise ToolError(problem)
        if detector(self.scripts.skills)(text):
            raise ToolError("the text looks like it holds a secret; an answer never carries one")
        return text.strip()

    def package_card(self, key: str, question: str, about: dict) -> None:
        topic = about.get("topic") or about["answer"]["topic"]
        fields = {"question": question, "options": OPTIONS[about["kind"]], "agent": f"{PREFIX}{topic}", "recommended": "", "documents": [], "documents_sha256": "", "lane": key, KIND: about, "sent": None}
        record = self.decisions.add({**fields, "status": "pending", "choice": None, "decided": None, "created_ts": time.time()})
        self.audit.append("decision.created", fields["agent"], f"decision:{record['id']}", {"question": fields["question"], "options": [option["label"] for option in fields["options"]], "recommended": ""})

    def packages_due(self) -> dict[str, tuple[str, dict]]:
        """Returns:
            (question, about) by the key of every card that has a cause now:
            a package that is held, and a question only the operator answers.
        """
        folder, due = self.kept / GITHUB, {}
        standing, merged = self.lines.read()["standing"], merged_in(folder)
        for row in shelf_in(folder)["packages"]:
            if withheld(row):
                due[f"{HOLD} {row['fingerprint']}"] = (hold_text(row), {"kind": HOLD, "topic": row["topic"], "fingerprint": row["fingerprint"]})
                continue
            if row["fingerprint"] in merged or standing.get(row["topic"], {}).get("fingerprint") == row["fingerprint"] and standing[row["topic"]]["stands"] == "declined":
                continue
            for question in texts_in(folder, row["topic"])["questions"]:
                wanted = asks_for(f"{question['title']}\n{question['text']}")
                if wanted:
                    about = {"kind": ASKS, "topic": row["topic"], "order": row["order"], "question": question["title"]}
                    whole = f"{question['title']}\n\n{question['text']}".strip()
                    due[f"{ASKS} {row['topic']} {row['order']} {hashlib.sha256(whole.encode()).hexdigest()}"] = (whole, about)
        return due

    def ask_packages(self) -> None:
        """Keeps one card per packages_due() and withdraws a waiting one whose cause is gone."""
        try:
            changed = (self.kept / GITHUB / SHELF_FILE).stat().st_mtime_ns
        except OSError:
            return
        with self.decisions.changed:
            if changed == self.cloud_desk.shelf:
                return
            self.cloud_desk.shelf = changed
            due = self.packages_due()
            asked = {record["lane"]: record for record in self.decisions.rows() if KIND in record and record["status"] != WITHDRAWN}
            for record in outlived(asked, due):
                self.decisions.decide(record["id"], {"status": WITHDRAWN})
            for key in due.keys() - asked.keys():
                self.package_card(key, *due[key])

    def answer_package(self, record: dict, item: dict) -> str:
        """Args:
            record: the pending card package_card() made.
            item: the checked decision item of the operator's click.

        Returns:
            The outcome words for the stream.
        """
        about, label = record[KIND], item["label"]
        with self.lines.changed() as book:
            if about["kind"] == HOLD and label in LIFTS:
                book["released"][about["fingerprint"]] = record["id"]
            if about["kind"] == FOURTH and label == SEND:
                book["answers"].append({**about["answer"], "decision": record["id"]})
            if about["kind"] == ASKS:
                book["answers"].append({"id": secrets.token_hex(8), "topic": about["topic"], "order": about["order"], "question": about["question"], "text": item["signed"]["text"], "by": OPERATOR, "at": time.time(), "decision": record["id"]})
        self.decisions.decide(record["id"], {"status": "decided", "choice": label})
        return "decided · kept for the next run of this computer"
