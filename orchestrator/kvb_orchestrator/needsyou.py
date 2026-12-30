from __future__ import annotations

import threading
from dataclasses import dataclass, field

from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import decode, expect
from .fields import field as id_field
from .signed import client_module

prompts = client_module("prompts", {})

NEEDS_YOU = "needs_you"
ANSWER_ROUTE = "/api/needs-you/answer"
ANSWER_SIGN_ROUTE = "/api/needs-you/answer/sign"
NEEDS_ACTIONS = {ANSWER_ROUTE: "answer_prompt", ANSWER_SIGN_ROUTE: "sign_answer"}
ANSWER_KIND = "needs-you"
ANSWERS = {"yes": "y", "no": "n", "enter": ""}
CODE_LIMIT = 16
CLI_LIMIT = 300


@dataclass
class PromptAnswers:
    """
    Args:
        answers: per job id the text the runner writes to its input, held
            until the runner's next report of that job takes it.
    """

    answers: dict[str, str] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def put(self, job_id: str, text: str) -> None:
        with self.lock:
            self.answers[job_id] = text

    def take(self, job_id: str) -> str | None:
        with self.lock:
            return self.answers.pop(job_id, None)


def text_of(raw: object, limit: int) -> str | None:
    return prompts.cut(raw)[:limit] if isinstance(raw, str) and raw.strip() else None


def needs_of(raw: object) -> dict | None:
    """Args:
        raw: the needs_you of a runner report: None, or prompts.classify()
            of the job's output with until, the epoch second a parked job
            goes to the CLI.

    Returns:
        {kind, prompt, code, url, enter, until} with prompt cut to its one
        line (prompts.cut()), a code of at most CODE_LIMIT characters and
        only an http(s) URL (prompts.url_of()); None for None.

    Raises:
        ToolError for any other shape.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("kind") not in prompts.KINDS:
        raise ToolError(f"needs_you must be null or an object whose kind is one of {', '.join(prompts.KINDS)}")
    prompt = text_of(raw.get("prompt"), prompts.PROMPT_LIMIT)
    code = text_of(raw.get("code"), CODE_LIMIT)
    url = prompts.url_of(raw["url"]) if isinstance(raw.get("url"), str) else None
    until = raw.get("until")
    return {"kind": raw["kind"], "prompt": prompt or "", "code": code, "url": url, "enter": raw.get("enter") is True,
            "until": until if isinstance(until, int | float) and not isinstance(until, bool) else None}


def cli_of(raw: object) -> str | None:
    """Returns:
        The why of a runner's final report that cancelled the job for the
        CLI, one line of at most CLI_LIMIT characters; None without one.

    Raises:
        ToolError for a value that is no text.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ToolError("cli must be text or null")
    return text_of(raw, CLI_LIMIT)


def answerable(needs: dict | None) -> bool:
    """Returns:
        Whether the hub may write an answer to the job's input: a confirm or
        enter prompt, or a device prompt that also asks for Enter; never a
        secret (requirement 277, decision 3).
    """
    return isinstance(needs, dict) and (needs.get("kind") in (prompts.CONFIRM, prompts.ENTER) or (needs.get("kind") == prompts.DEVICE and needs.get("enter") is True))


def needs_rows(jobs: list[dict]) -> list[dict]:
    """Args:
        jobs: the hub job records, at least every running one.

    Returns:
        One {job, task, command, kind, prompt, code, url, enter, until} per
        running job whose command waits for the operator, oldest first:
        the stamp every view shows (requirement 277, decision 5).
    """
    waiting = [job for job in jobs if job.get("status") == "running" and isinstance(job.get(NEEDS_YOU), dict)]
    return [{"job": job["id"], "task": job["task"], "command": job.get("command", ""), **job[NEEDS_YOU]} for job in sorted(waiting, key=lambda job: job.get("created_ts") or 0)]


def answer_item(job_id: str, answer: str) -> dict:
    """Args:
        job_id: the running job whose prompt the operator answers.
        answer: yes, no or enter.

    Returns:
        The item the passkey signs for exactly that answer to exactly that
        job, so a proof never carries over to another job or answer.
    """
    return {"kind": ANSWER_KIND, "job": job_id, "answer": answer}


class NeedsYou:
    def asked(self, payload: dict) -> tuple[str, str]:
        """Returns:
            (job id, answer) of a page body, once the job runs and its
            prompt takes that answer from the hub.

        Raises:
            ToolError for an unknown answer, Missing for an unknown job,
            Conflict while the job does not run or its prompt takes no
            answer from the hub.
        """
        job_id = id_field(payload, "id")
        answer = payload["answer"]
        if answer not in ANSWERS:
            raise ToolError(f"answer must be one of {', '.join(ANSWERS)}")
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record["status"] != "running" or not answerable(record.get(NEEDS_YOU)):
            raise Conflict({"id": job_id, "status": record["status"], NEEDS_YOU: record.get(NEEDS_YOU)})
        return job_id, answer

    def sign_answer(self, body: bytes) -> dict:
        """Args:
            body: {"id", "answer"}: the job and yes, no or enter.

        Returns:
            challenge_for() over answer_item() of exactly that answer.
        """
        payload = decode(body)
        expect(payload, ("id", "answer"))
        return self.challenge_for([answer_item(*self.asked(payload))])

    def answer_prompt(self, body: bytes) -> dict:
        """Args:
            body: {"id", "answer", "proof"} from the page: the job, yes, no
                or enter, and the passkey proof over answer_item() of
                exactly that job and answer; a missing proof counts as none.

        Returns:
            {"id", "answer"} once the answer waits for the runner's next
            report of that job (PromptAnswers); Conflict as asked() says;
            Unsigned (403) for no proof or one no pinned key signed for that
            job and answer, which stores nothing.
        """
        payload = {"proof": None, **decode(body)}
        expect(payload, ("id", "answer", "proof"))
        job_id, answer = self.asked(payload)
        try:
            self.operator_proven(payload["proof"], answer_item(job_id, answer))
        except ToolError as error:
            raise Unsigned(str(error)) from None
        self.prompt_answers.put(job_id, ANSWERS[answer])
        return {"id": job_id, "answer": answer}
