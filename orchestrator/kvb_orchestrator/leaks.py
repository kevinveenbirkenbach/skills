from __future__ import annotations

import itertools
import math
import re
from collections import Counter

from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import decode, expect
from .fields import field as id_field
from .records import stamp

LEAKS_FILE = "leaks.json"
LEAK_TOOLS = ("credential_leak_report", "credential_rotated", "credential_leak_list")
CLASSES = ("general", "project")
OPEN, ROTATED, NOT_NEEDED = "open", "rotated", "not-needed"
NOT_NEEDED_LABEL = "Not needed"
LIMITS = {"name": 200, "class": 20, "owner": 80, "where": 300, "when": 80, "script": 300}
REPORTED = ("name", "class", "owner", "where", "when")
SCRIPT = "script"
CLOSERS = ("job", "decision")
SHOWN = ("id", "name", "class", "owner", "where", "when", SCRIPT, "status", "job", "decision", "closed", "created")
CLOSE_ROUTE = "/api/leaks/close"
CLOSE_SIGN_ROUTE = "/api/leaks/close/sign"
LEAK_ACTIONS = {CLOSE_ROUTE: "close_leak_signed", CLOSE_SIGN_ROUTE: "sign_close_leak"}
CLOSE_KIND = "leak-close"
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
SHAPES = (
    re.compile(r"(?<![A-Za-z0-9])(?:gh[opusr]_|github_pat_|glpat-|xox[abposr]-|sk-|hf_|npm_|pypi-|AIza)[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"),
    re.compile(r"-----BEGIN[ A-Z0-9]*PRIVATE KEY"),
    re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}"),
    re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),
)
WORD = re.compile(r"[A-Za-z0-9+=_-]{20,}")
HEX = re.compile(r"[0-9a-fA-F-]+")
SWITCHES = 0.3
ENTROPY = 3.5


def kind_of(char: str) -> str:
    return "upper" if char.isupper() else "lower" if char.islower() else "digit" if char.isdigit() else ""


def random_word(word: str) -> bool:
    """Args:
        word: a run of WORD characters, 20 or more; dots and slashes end a
            run, so each part of a path or a host name counts on its own.

    Returns:
        Whether it reads as a random token: not hex and dashes alone (a
        digest or a session id names a thing, it unlocks nothing), at least two of upper, lower and digit,
        the kind changing between at least SWITCHES of its neighbouring
        letters and digits, and at least ENTROPY bits per character.
        CamelCase and kebab-case names change kind far less often.
    """
    if HEX.fullmatch(word):
        return False
    kinds = [kind for kind in map(kind_of, word) if kind]
    if len(set(kinds)) < 2:
        return False
    switches = sum(one != two for one, two in itertools.pairwise(kinds)) / max(1, len(kinds) - 1)
    counts = Counter(word)
    entropy = -sum(count / len(word) * math.log2(count / len(word)) for count in counts.values())
    return switches >= SWITCHES and entropy >= ENTROPY


def secret_shaped(text: str) -> bool:
    """Returns:
        Whether text holds what looks like a credential value: a known token
        prefix with its body, an AWS key id, a private key header, a JWT,
        a URL carrying a login, or a random_word().
    """
    return any(shape.search(text) for shape in SHAPES) or any(random_word(word) for word in WORD.findall(text))


def refused_field(fields: dict[str, str]) -> str | None:
    """Args:
        fields: the texts of a report by field name.

    Returns:
        The name of the first field secret_shaped() matches, None when none
        does; the caller names that field and never its text.
    """
    return next((name for name, text in fields.items() if secret_shaped(text)), None)


def report_fields(arguments: dict) -> dict[str, str]:
    """Args:
        arguments: credential_leak_report's arguments: REPORTED, and SCRIPT
            optionally.

    Returns:
        The stripped texts, SCRIPT "" when left out.

    Raises:
        ToolError naming the field, never its text: for a field that looks
        like a credential (refused_field(), checked first), that is no one
        line within LIMITS, or a class outside CLASSES.
    """
    expect(arguments, REPORTED + ((SCRIPT,) if SCRIPT in arguments else ()))
    raw = {name: arguments.get(name, "") for name in (*REPORTED, SCRIPT)}
    wrong = [name for name, value in raw.items() if not isinstance(value, str)]
    if wrong:
        raise ToolError(f"{wrong[0]} must be text")
    refused = refused_field(raw)
    if refused:
        raise ToolError(f"{refused} looks like a credential value and was not stored; name the credential and where it leaked, never the value")
    fields = {name: value.strip() for name, value in raw.items()}
    for name, value in fields.items():
        if (name != SCRIPT and not value) or len(value) > LIMITS[name] or CONTROL.search(value):
            raise ToolError(f"{name} must be one non-empty line of at most {LIMITS[name]} characters")
    if fields["class"] not in CLASSES:
        raise ToolError(f"class must be one of {', '.join(CLASSES)}")
    return fields


def runs_script(command: str, script: str) -> bool:
    """Returns:
        Whether a word of command is script itself or a path ending in it.
    """
    return any(word == script or word.endswith(f"/{script.lstrip('/')}") for word in command.split())


def job_refusal(job: dict | None, leak: dict) -> str:
    """Args:
        job: the hub job the close names, None when there is none.
        leak: the leak row it should close.

    Returns:
        Why the job does not prove the leak rotated (requirement 276,
        decision 5), "" when it does: an operator command job that ran the
        row's rotation script, ended done with exit 0, and whose check, the
        script's verify step, the runner saw pass.
    """
    if job is None:
        return "no hub job has that id"
    if job.get("kind"):
        return "the job is no operator command"
    if job.get("status") != "done" or job.get("code") != 0:
        return "the job did not end with exit 0"
    if job.get("checked") is not True:
        return "the job's verify check did not pass"
    if not leak.get(SCRIPT):
        return "the leak names no rotation script; report it again with its script"
    if not runs_script(job.get("command", ""), leak[SCRIPT]):
        return "the job did not run the leak's rotation script"
    return ""


def decision_refusal(decision: dict | None, leak: dict) -> str:
    """Returns:
        Why the decision card does not close the leak as not needed
        (requirement 276, decision 6), "" when it does: the operator
        answered it with the passkey, the answer is NOT_NEEDED_LABEL and its
        question names the leak's id.
    """
    if decision is None:
        return "no decision card has that id"
    if decision.get("status") != "decided" or not (decision.get("message") or decision.get("proof")):
        return "the operator has not answered the decision card with the passkey"
    if decision.get("choice") != NOT_NEEDED_LABEL:
        return f"the decision's answer is not {NOT_NEEDED_LABEL}"
    if leak["id"] not in decision.get("question", ""):
        return "the decision's question does not name the leak's id"
    return ""


def closer_of(arguments: dict) -> tuple[str, str]:
    """Returns:
        (kind, id) of the one closer the arguments name: job or decision.

    Raises:
        ToolError for none, both or an id of another shape.
    """
    named = [kind for kind in CLOSERS if arguments.get(kind)]
    if len(named) != 1:
        raise ToolError("name exactly one of job (a passed rotation job) or decision (a Not needed card)")
    return named[0], id_field({"id": arguments[named[0]]}, "id")


def close_item(leak_id: str, kind: str, ref: str) -> dict:
    """Returns:
        The item the operator's passkey signs to close exactly that leak by
        exactly that job or decision on the page.
    """
    return {"kind": CLOSE_KIND, "leak": leak_id, "job": ref if kind == "job" else "", "decision": ref if kind == "decision" else ""}


def leak_row(record: dict) -> dict:
    return {key: record.get(key) for key in SHOWN}


class Leaks:
    def credential_leak_report(self, arguments: dict) -> dict:
        """Returns:
            {"id", "added"}: the open row report_fields() of the arguments
            adds, or the row that already holds the same name and where,
            added false; such a report only fills in a script the row
            lacks, it never reopens a row or replaces its script.
        """
        fields = report_fields(arguments)
        with self.leaks.changed:
            known = next((row for row in self.leaks.listed() if row["name"] == fields["name"] and row["where"] == fields["where"]), None)
            if known is not None:
                if fields[SCRIPT] and not known.get(SCRIPT):
                    self.leaks.change(known["id"], {SCRIPT: fields[SCRIPT]})
                return {"id": known["id"], "added": False}
            record = self.leaks.add({**fields, "status": OPEN, "job": None, "decision": None, "closed": None})
        return {"id": record["id"], "added": True}

    def credential_rotated(self, arguments: dict) -> dict:
        """Returns:
            close_leak() of the arguments' row by its one closer; an unknown
            or closed row is a ToolError here, as MCP reports no status.
        """
        expect(arguments, ("id", *(kind for kind in CLOSERS if kind in arguments)))
        kind, ref = closer_of(arguments)
        try:
            return self.close_leak(id_field(arguments, "id"), kind, ref)
        except Missing:
            raise ToolError("not closed: no leak row has that id") from None
        except Conflict as conflict:
            raise ToolError(f"not closed: the row is already {conflict.payload['status']}") from None

    def credential_leak_list(self, arguments: dict) -> dict:
        expect(arguments, ())
        return self.leak_view()

    def leak_view(self) -> dict:
        """Returns:
            {"rows", "open"}: every leak row without a value, and how many
            are open, the tab's alert count.
        """
        rows = [leak_row(record) for record in self.leaks.listed()]
        return {"rows": rows, "open": sum(row["status"] == OPEN for row in rows)}

    def close_leak(self, leak_id: str, kind: str, ref: str) -> dict:
        """Returns:
            {"id", "status", kind}: the leak closed as rotated by a job that
            job_refusal() accepts, or as not needed by a decision card that
            decision_refusal() accepts.

        Raises:
            Missing for an unknown leak, Conflict for one already closed,
            ToolError with the refusal otherwise.
        """
        leak = self.leaks.get(leak_id)
        if leak is None:
            raise Missing(leak_id)
        if leak["status"] != OPEN:
            raise Conflict({"id": leak_id, "status": leak["status"]})
        refusal = job_refusal(self.jobs.get(ref), leak) if kind == "job" else decision_refusal(self.decisions.get(ref), leak)
        if refusal:
            raise ToolError(f"not closed: {refusal}")
        status = ROTATED if kind == "job" else NOT_NEEDED
        closed, changed = self.leaks.transition(leak_id, OPEN, {"status": status, kind: ref, "closed": stamp()})
        if not changed:
            raise Conflict({"id": leak_id, "status": closed["status"]})
        return {"id": leak_id, "status": status, kind: ref}

    def close_asked(self, payload: dict) -> tuple[str, str, str]:
        leak_id = id_field(payload, "id")
        kind, ref = closer_of(payload)
        return leak_id, kind, ref

    def sign_close_leak(self, body: bytes) -> dict:
        """Args:
            body: {"id", "job"} or {"id", "decision"} from the tab.

        Returns:
            challenge_for() over close_item() of exactly that close.
        """
        payload = decode(body)
        expect(payload, ("id", *(kind for kind in CLOSERS if kind in payload)))
        return self.challenge_for([close_item(*self.close_asked(payload))])

    def close_leak_signed(self, body: bytes) -> dict:
        """Args:
            body: as sign_close_leak() with "proof", the passkey proof over
                close_item(); a missing proof counts as none.

        Returns:
            close_leak() once a pinned key signed exactly that close; Unsigned
            (403) otherwise, which changes nothing. The proof alone closes
            nothing: the job or decision must still pass close_leak().
        """
        payload = {"proof": None, **decode(body)}
        expect(payload, ("id", "proof", *(kind for kind in CLOSERS if kind in payload)))
        leak_id, kind, ref = self.close_asked(payload)
        try:
            self.operator_proven(payload["proof"], close_item(leak_id, kind, ref))
        except ToolError as error:
            raise Unsigned(str(error)) from None
        return self.close_leak(leak_id, kind, ref)
