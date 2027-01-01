"""Returns:
    The host runner's side of the words to cloud agents: KIND, an order the
    operator signed (requirements 435, 439, 440), REPLY_KIND, his signed
    answer to the question of one agent (437), and MESSAGE_KIND, what a bound
    agent on this laptop says without a signature. Each goes out as one
    comment per pull request through cloudsend.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import cloudanswer
import cloudswitch
import cloudtakeover
import drain
import github_actions
import signing
import verifier

KIND = "cloud-order"
MESSAGE_KIND = "cloud-message"
REPLY_KIND = "cloud-reply"
KINDS = (KIND, MESSAGE_KIND, REPLY_KIND)
OPERATOR = "Operator"
SENT, FAILED, WAITING = "sent", "failed", "waiting"
OUTCOMES = {SENT: SENT, FAILED: FAILED, "unknown": WAITING, WAITING: WAITING}
WORDS = {
    "handover": "Please hand over now: put your state into your handover package as your brief says, then stop.",
    "stop": "Stop now: put your work down and push nothing more. Wait for the message that lets you go on.",
    "go": "Go on with your work.",
}
TURNS = 6
RULE_TURNS = 3
SILENT = 2
PAUSE = 20.0
REASON_LIMIT = 300
RULE_LINES = 40
REPOSITORIES = "cloud-repositories.json"
CLOUD_BRANCHES = ("cloud/", "claude/")
NO_PULL = re.compile(r"HTTP 4(?:04|10)\b")
NOT_RUN = (126, 127)
REFUSED = "refused: no valid operator signature for this order"
OVER = "a stop or go signed later took its place"
QUIET = "GitHub does not answer; it is tried again by itself"
GAVE_UP = "GitHub did not answer; it may still have arrived"
NO_SENDER = "this runner has no cloudsend.py: install the hub again"
NO_RULES = "no cloud_rules.py of kvb-org-parallel is installed, so GitHub still takes changes"

Report = Callable[[dict], object]


class Desk(NamedTuple):
    """Args:
        gh: github_actions.gh_runner() of the runner's gh.
        ledger: the file cloudsend writes every message into.
        rules: the installed cloud_rules.py, None without a register.
        state: where the hub reads the state of the stop, None without a
            GitHub sample.
        standing: the stop or go signed last.
        agents: the list of cloud agents the timer of this host wrote, None
            without a GitHub sample.
    """

    gh: github_actions.Gh
    ledger: Path
    rules: Path | None
    state: Path | None
    standing: cloudswitch.Standing
    agents: Path | None


class Known(NamedTuple):
    """Args:
        cloud: the GitHub login of the cloud agents.
        operator: the login of the operator, under which the first cloud
            agents still write, but only from a branch of CLOUD_BRANCHES.
        repositories: the lower-case names of those cloud agents work in.
    """

    cloud: str
    operator: str
    repositories: frozenset[str]


class Tools(NamedTuple):
    gh: github_actions.Gh
    now: Callable[[], float]


def mailer() -> ModuleType | None:
    try:
        return importlib.import_module("cloudsend")
    except ImportError:
        return None


def key_of(target: dict) -> str:
    return f"{target['repo']}#{target['number']}"


def one_line(text: str) -> str:
    return " ".join(text.split())[:REASON_LIMIT]


class Delivery:
    """Args:
        targets: the pull requests the words go to.
        over: whether an order signed later took the place of this one.
        report: the runner's report of the job.
    """

    def __init__(self, targets: list[dict], over: Callable[[], bool], report: Report) -> None:
        self.rows = {key_of(target): (WAITING, "") for target in targets}
        self.rule: list[str] = []
        self.switched = True
        self.ran = threading.Event()
        self.over = over
        self.report = report
        self.lock = threading.Lock()

    def text(self) -> str:
        rows = [f"{state} {key}: {reason}" if reason else f"{state} {key}" for key, (state, reason) in self.rows.items()]
        return "\n".join([*self.rule, *rows])

    def tell(self) -> None:
        with self.lock:
            self.report({"output": self.text(), "code": None, "refused": False})

    def mark(self, mails: list[dict], state: str, reason: str) -> None:
        with self.lock:
            self.rows.update({key_of(mail): (state, one_line(reason)) for mail in mails})
        self.tell()

    def ruled(self, code: int | None, word: str, lines: list[str]) -> None:
        with self.lock:
            self.switched = code == 0
            self.rule = [f"GitHub {word}", *(f"GitHub | {one_line(line)}" for line in lines[-RULE_LINES:])]
        self.tell()

    def pause(self) -> bool:
        """Returns:
            False as soon as an order signed later ends this one, True after
            PAUSE seconds.
        """
        until = time.monotonic() + PAUSE
        while time.monotonic() < until:
            if self.over():
                return False
            time.sleep(cloudswitch.BEAT)
        return not self.over()

    def turn(self, pending: list[dict], post: Callable[[dict], tuple[str, str]]) -> list[dict]:
        """Returns:
            The mails GitHub gave no answer for, those not tried yet first:
            after SILENT of them in a row the turn ends, so a silent GitHub
            costs two time-outs and not one per agent.
        """
        tried: list[dict] = []
        silent = 0
        for index, mail in enumerate(pending):
            if self.over():
                return [*pending[index:], *tried]
            state, reason = post(mail)
            self.mark([mail], state, reason)
            silent = silent + 1 if state == WAITING else 0
            if state == WAITING:
                tried.append(mail)
            if silent == SILENT:
                self.mark(pending[index + 1:], WAITING, QUIET)
                return [*pending[index + 1:], *tried]
        return tried

    def deliver(self, mails: list[dict], post: Callable[[dict], tuple[str, str]]) -> None:
        for turn in range(TURNS):
            mails = self.turn(mails, post)
            if not mails or (turn < TURNS - 1 and not self.pause()):
                break
        if mails:
            self.mark(mails, FAILED, OVER if self.over() else GAVE_UP)

    def end(self) -> None:
        done = self.switched and all(state == SENT for state, _ in self.rows.values())
        self.report({"output": self.text(), "code": 0 if done else 1, "refused": False})


def poster(desk: Desk, sender: ModuleType) -> Callable[[dict], tuple[str, str]]:
    """Returns:
        The one call of cloudsend.send() per mail as (SENT, FAILED or
        WAITING, reason); a program error fails this mail alone.
    """

    def post(mail: dict) -> tuple[str, str]:
        try:
            (result,) = sender.send([mail], Tools(desk.gh, time.time), desk.ledger)
            return OUTCOMES[result["result"]], str(result["reason"] or "")
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- one agent that cannot be reached must not end the stop of the others
            return FAILED, f"failed on this host: {type(error).__name__}"

    return post


def order_poster(desk: Desk, sender: ModuleType, delivery: Delivery, switches: bool) -> Callable[[dict], tuple[str, str]]:
    """Returns:
        poster() behind a look at the pull request before every comment. That
        of a stop or go goes out under standing.words, so none is on its way
        once one signed later begins to speak.
    """
    post = poster(desk, sender)

    def checked(mail: dict) -> tuple[str, str]:
        try:
            closed = unreachable(desk, mail)
        except signing.Refused as error:
            return FAILED, str(error)
        if closed is not None:
            return closed
        with desk.standing.words if switches else contextlib.nullcontext():
            return (WAITING, OVER) if delivery.over() else post(mail)

    return checked


def told(desk: Desk, sender: ModuleType, action: str) -> set[str]:
    """Returns:
        The pull requests that got the words of the stop or go that stands
        already, before a restart of the runner cut it off.
    """
    since = desk.standing.since()
    return {key_of(row) for row in sender.read(desk.ledger) if (row.get("sender"), row.get("kind"), row.get("result")) == (OPERATOR, action, SENT) and row["at"] >= since}


def mail_of(target: dict, made: tuple[str, str], words: dict) -> dict:
    """Args:
        target: {repo, number, topic} of the pull request.
        made: the (id, body) cloudsend composed.
        words: {kind, sender, text, answers} it was composed of.
    """
    return {**{key: target[key] for key in signing.CLOUD_TARGET_KEYS}, "id": made[0], "body": made[1], **words}


def refusal(job: dict, trust: verifier.Trust, standing: cloudswitch.Standing) -> str | None:
    """Returns:
        Why nothing may be sent or switched: a malformed item or message, a
        signed rule in place of an approval, no pinned key's fresh approval
        of the whole item, or a go an order signed later overtook. The stop
        that stands goes on without a fresh one.
    """
    if job.get("kind") == MESSAGE_KIND:
        problem = signing.cloud_message_problem(job.get("message"))
        return f"refused: {problem}" if problem else None
    if job.get("kind") == REPLY_KIND:
        return cloudanswer.refusal(job, trust, time.time())
    item, proof = job.get("item"), job.get("proof")
    problem = signing.cloud_problem(item)
    if problem:
        return f"refused: {problem}"
    if verifier.rule_proof(proof):
        return f"{REFUSED}: a signed rule never speaks to a cloud agent"
    if standing.resumes(proof, item):
        return None
    try:
        verifier.check(proof, item, "", trust, time.time())
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return standing.take(proof["payload"], item["action"]) if item["action"] in signing.CLOUD_SWITCHES else None


def switch(action: str, desk: Desk, delivery: Delivery) -> None:
    """Returns:
        Nothing; runs cloud_rules.py stop or go, again while a repository did
        not answer, and sets delivery.ran after its first run. Only one runs
        at a time, and an order signed later ends it.
    """
    try:
        if desk.rules is None or not desk.rules.is_file():
            delivery.ruled(None, f"{action}: failed", [NO_RULES])
            return
        for _ in range(RULE_TURNS):
            with desk.standing.rules:
                if delivery.over():
                    return
                code, out, err = cloudswitch.run(desk.rules, [action], delivery.over)
            delivery.ruled(code, f"{action}: {ending(code)}", [*out.splitlines(), *err.splitlines()])
            delivery.ran.set()
            if code not in (1, None) or not delivery.pause():
                return
    finally:
        delivery.ran.set()


def ending(code: int | None) -> str:
    """Returns the word for how a run of cloud_rules.py ended, None for one that was cut short."""
    if code is None:
        return "ended before its end"
    return "done" if code == 0 else f"exit {code}"


def keep_state(desk: Desk, over: Callable[[], bool]) -> None:
    """Returns:
        Nothing; the hub reads what cloud_rules.py check says now, instead
        of what the timer of this host found before the order.
    """
    if desk.rules is None or desk.state is None or not desk.rules.is_file():
        return
    code, out, _ = cloudswitch.run(desk.rules, ["check", "--json"], over)
    try:
        found = json.loads(out)
        if not isinstance(found, dict) or not isinstance(found.get("repositories"), list):
            raise TypeError("it lists no repositories")
        verifier.write_private(desk.state, found)
    except (ValueError, TypeError, OSError) as error:
        print(f"runner: the hub shows the cloud rules as they were before the order, {desk.rules.name} check {ending(code)}: {error}; its timer must read them again", file=sys.stderr)


def kept_back(text: str, sender: ModuleType) -> None:
    """Raises:
        signing.Refused: the words hold a secret, named by its place alone.
    """
    leaked = sender.leaks(text)
    if leaked:
        raise signing.Refused(f"refused: the text would publish a secret: {'; '.join(map(str, leaked))}")


def order_text(item: dict, sender: ModuleType | None) -> str:
    """Returns:
        The words of the order, those of WORDS without any of its own and
        for a stop or go whose own words may not leave: it is never held up.

    Raises:
        signing.Refused: the words of any other order hold a secret.
    """
    if not item["text"].strip():
        return WORDS[item["action"]]
    try:
        if sender:
            kept_back(item["text"], sender)
    except signing.Refused:
        if item["action"] not in signing.CLOUD_SWITCHES:
            raise
        return WORDS[item["action"]]
    return item["text"]


def mail_order(item: dict, text: str, desk: Desk, sender: ModuleType, delivery: Delivery) -> None:
    """Args:
        item: the order.
        text: its order_text().
        desk: what it is sent with.
        sender: mailer().
        delivery: keeps what became of each target; one a stop or go has
            reached already gets no second comment.
    """
    action = item["action"]
    switches = action in signing.CLOUD_SWITCHES
    words = {"kind": action, "sender": OPERATOR, "text": text, "answers": None}
    done = told(desk, sender, action) if switches else set()
    delivery.mark([target for target in item["targets"] if key_of(target) in done], SENT, "")
    delivery.deliver([mail_of(target, sender.signed_body(action, text, None), words) for target in item["targets"] if key_of(target) not in done], order_poster(desk, sender, delivery, switches))


def send_order(job: dict, desk: Desk, report: Report) -> None:
    """Args:
        job: a claimed order refusal() let pass.
        report: called with {"output", "code", "refused"} after every
            target, code None while the order runs.

    Raises:
        signing.Refused for a text that holds a secret.
    """
    item, sender = job["item"], mailer()
    action, nonce = item["action"], job["proof"]["payload"]["nonce"]
    switches = action in signing.CLOUD_SWITCHES
    text = order_text(item, sender)
    delivery = Delivery(item["targets"], (lambda: desk.standing.over(nonce)) if switches else (lambda: False), report)
    delivery.tell()
    rules = threading.Thread(target=switch, args=(action, desk, delivery), daemon=True)
    if switches:
        delivery.switched = False
        rules.start()
    if action == cloudswitch.GO:
        delivery.ran.wait()
    try:
        if sender is None:
            delivery.mark(item["targets"], FAILED, NO_SENDER)
        else:
            mail_order(item, text, desk, sender, delivery)
    finally:
        if switches:
            rules.join()
            keep_state(desk, delivery.over)
    delivery.end()


def known(rules: Path | None) -> Known:
    """Returns:
        What the list beside the installed cloud_rules.py says.

    Raises:
        signing.Refused without the logins or the repositories.
    """
    found = drain.read(rules.parents[1] / REPOSITORIES) if rules else None
    found = found if isinstance(found, dict) else {}
    operator, listed = found.get("operator"), found.get("repositories")
    names = [found.get("cloud_login"), operator.get("login") if isinstance(operator, dict) else None]
    if not isinstance(listed, list) or not all(isinstance(name, str) and name for name in names):
        raise signing.Refused(f"refused: no {REPOSITORIES} on this host names the GitHub users of the cloud agents and of the operator, and the repositories")
    return Known(names[0].lower(), names[1].lower(), frozenset(str(row.get("name")).lower() for row in listed if isinstance(row, dict)))


def pull_problem(repo: str, pull: dict, those: Known) -> str:
    """Args:
        repo: the repository of the pull request.
        pull: the pull request as GitHub describes it.

    Returns:
        Why no words go there, "" when they may.
    """
    if repo.lower() not in those.repositories:
        return "the repository is not one cloud agents work in"
    user, head = (pull[key] if isinstance(pull.get(key), dict) else {} for key in ("user", "head"))
    author = str(user.get("login")).lower()
    if author != those.cloud and not (author == those.operator and str(head.get("ref")).startswith(CLOUD_BRANCHES)):
        return "the pull request is not one of a cloud agent"
    return "" if pull.get("state") == "open" else "the pull request is closed"


def unreachable(desk: Desk, target: dict) -> tuple[str, str] | None:
    """Args:
        target: {repo, number, kind} of a mail.

    Returns:
        FAILED or, while GitHub does not answer, WAITING and why no words go
        to the pull request now, or an answer its agent would not hear; None
        when they may.

    Raises:
        signing.Refused as known() does.
    """
    those = known(desk.rules)
    code, pull, error = github_actions.call(desk.gh, ["api", f"repos/{target['repo']}/pulls/{target['number']}"], None)
    if code != 0 or not isinstance(pull, dict):
        return FAILED if code in NOT_RUN or NO_PULL.search(error) else WAITING, error or QUIET
    problem = pull_problem(target["repo"], pull, those) or cloudtakeover.unheard(target, pull, those.cloud)
    return (FAILED, problem) if problem else None


def send_message(job: dict, desk: Desk, report: Report) -> None:
    """Args:
        job: a claimed message refusal() let pass; the hub took its sender
            from the binding of the session that called.
        report: as send_order() takes it.

    Raises:
        signing.Refused with the reason, never with a value that leaked.
    """
    message, sender = job["message"], mailer()
    if sender is None:
        raise signing.Refused(f"refused: {NO_SENDER}")
    words = {key: message[key] for key in ("kind", "sender", "text", "answers")}
    pull = github_actions.read(desk.gh, f"repos/{message['repo']}/pulls/{message['number']}")
    mail = mail_of(message, sender.composed(*words.values()), words)
    those = known(desk.rules)
    taking = message["kind"] == cloudtakeover.KIND
    problem = pull_problem(message["repo"], pull, those) or (taking and cloudtakeover.unheard(message, pull, those.cloud)) or sender.refusal(mail, pull, desk.ledger, time.time())
    if problem:
        raise signing.Refused(f"refused: {problem}")
    if taking:
        cloudtakeover.after(desk.gh, message)
    delivery = Delivery([message], lambda: False, report)
    delivery.deliver([mail], poster(desk, sender))
    if taking and delivery.rows[key_of(message)][0] == SENT:
        delivery.mark([message], SENT, cloudtakeover.told(desk.gh, message))
    delivery.end()
