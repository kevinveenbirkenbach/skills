from __future__ import annotations

import collections
import hashlib
import json
import re
import threading
import time

from . import readonly
from .errors import Missing, ToolError
from .fields import decode, expect
from .reviewmodels import HARNESS, MODEL
from .signed import suggester
from .skill_scripts import OUTPUT_LIMIT

SHOWN_KEPT = 8192
KIND = "assistant"
TASK = "work/allow-assistant"
ASSIST_INPUT = ("ask", "harness", "model", "picks", "message", "history")
RECENT_LIMIT = 8
RECENT_CHARS = 160
HISTORY_LIMIT = 3
MESSAGE_LIMIT = 500
REASON_LIMIT = 400
MASK = "***"
MASKED_RUN = 40
KEYED = (
    re.compile(r"(?i)\b(token|secret|password|passwd|api[_-]?key)(\s*[=:]\s*)([^\s'\"]+)"),
    re.compile(r"(?i)(--(?:token|secret|password|api-key))(\s+)([^\s'\"]+)"),
    re.compile(r"(?i)\b(bearer)(\s+)([^\s'\"]+)"),
)
SHAPED = (
    re.compile(r"\b(?:gh[pousr]_|github_pat_|sk-|xox[abpr]-|glpat-)[A-Za-z0-9_\-]{8,}"),
    re.compile(rf"\b[A-Za-z0-9+/_\-]{{{MASKED_RUN},}}={{0,2}}"),
)
REPLY = re.compile(r"\{.*\}", re.DOTALL)
OWN_PATTERN = ("pattern", "regex")
INSTRUCTION = (
    "You help an operator write one allow rule for a shell command an AI agent asked to run. "
    "The rule is one pick per word: literal keeps the word; number, sha, word or path:<dir> let it vary within that class, "
    "and a word only takes the classes listed for it. Instead of picks you may name one listed readonly form as "
    "\"readonly:<id>\". Let vary what recurs harmlessly, keep anything that could widen the effect literal. Answer with "
    "JSON only: {\"picks\": [one pick per word] or \"readonly:<id>\", \"reason\": \"one plain sentence on what the rule "
    "allows, no class names\"}."
)


def masked(text: str) -> str:
    """Returns:
        text with every credential-shaped part replaced by MASK: the value
        after a secret keyword, a known token prefix, a long token string.
    """
    for pattern in KEYED:
        text = pattern.sub(lambda found: f"{found[1]}{found[2]}{MASK}", text)
    for pattern in SHAPED:
        text = pattern.sub(MASK, text)
    return text


def masked_spans(text: str) -> list[tuple[int, int]]:
    """Returns:
        The [start, end) of every part of text masked() replaces.
    """
    return [found.span(3) for pattern in KEYED for found in pattern.finditer(text)] + [found.span() for pattern in SHAPED for found in pattern.finditer(text)]


SHOWN: collections.OrderedDict[bytes, str] = collections.OrderedDict()
SHOWN_LOCK = threading.Lock()


def shown_output(output: str) -> str:
    """Returns:
        The output a page gets of a job: its last OUTPUT_LIMIT characters
        after masked() replaced every credential-shaped part, so
        no console, list or live log (requirement 280) shows one; masked
        once per output text, which every state build shows again. SHOWN
        keeps the last SHOWN_KEPT results by a digest of their output, never
        the output itself: a running job's output grows on every poll, and
        a cache keyed by the whole text held each of those copies.
    """
    key = hashlib.blake2b(output.encode("utf-8", "surrogatepass"), digest_size=16).digest()
    with SHOWN_LOCK:
        hit = SHOWN.get(key)
        if hit is not None:
            SHOWN.move_to_end(key)
            return hit
    shown = masked(output)[-OUTPUT_LIMIT:]
    with SHOWN_LOCK:
        SHOWN[key] = shown
        while len(SHOWN) > SHOWN_KEPT:
            SHOWN.popitem(last=False)
    return shown


def recent_commands(command: str, asks: list[dict]) -> list[str]:
    """Args:
        command: the ask's command.
        asks: recent asks, oldest first, each with a command.

    Returns:
        Up to RECENT_LIMIT distinct other commands sharing its first two
        words, newest first, masked and cut to RECENT_CHARS.
    """
    head = command.split()[:2]
    found = [ask["command"] for ask in reversed(asks) if ask["command"] != command and ask["command"].split()[:2] == head]
    return [masked(item)[:RECENT_CHARS] for item in dict.fromkeys(found)][:RECENT_LIMIT]


def assist_prompt(words: list[dict], picks: list[str], context: dict, message: str, history: list[dict]) -> str:
    """Args:
        words: the command's word rows {text, classes}.
        picks: the current picks, one per word, or the chosen read-only
            form as readonly.PREFIX plus its id.
        context: {tool, cwd, recent, rules, readonly}: the ask's tool and
            directory, recent_commands(), how many stored rules already
            match and the read-only forms the command fits, each
            readonly.shown().
        message: the operator's question, "" for the first suggestion.
        history: earlier exchanges {message, reply}; the last
            HISTORY_LIMIT travel.

    Returns:
        INSTRUCTION, then one compact JSON line with every command masked.
    """
    shown = {
        "words": [{"text": masked(word["text"]), "classes": word["classes"]} for word in words],
        "picks": picks, "tool": context["tool"], "cwd": masked(context["cwd"]), "recent": context["recent"], "rules": context["rules"],
        "readonly": [{"id": form["id"], "allows": form["sentence"]} for form in context["readonly"]],
        "history": [{"message": entry["message"][:MESSAGE_LIMIT], "reply": entry["reply"][:REASON_LIMIT]} for entry in history[-HISTORY_LIMIT:]],
        "message": message[:MESSAGE_LIMIT],
    }
    return f"{INSTRUCTION}\n{json.dumps(shown, separators=(',', ':'), ensure_ascii=False)}\n"


def answered(output: str) -> tuple[str, int | None]:
    """Args:
        output: what the harness printed; Claude Code's JSON envelope keeps
            the text under result and the token usage under usage.

    Returns:
        (text, tokens): the assistant's text and the reported input plus
        output tokens, None for an output without an envelope or usage.
    """
    try:
        envelope = json.loads(output)
    except ValueError:
        return output, None
    if not isinstance(envelope, dict) or not isinstance(envelope.get("result"), str):
        return output, None
    usage = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else {}
    counted = [usage.get(key) for key in ("input_tokens", "output_tokens") if isinstance(usage.get(key), int)]
    return envelope["result"], sum(counted) if counted else None


def answer_in(text: str) -> dict | None:
    """Returns:
        The {picks, reason} JSON object in the assistant's text, None when
        it holds none.
    """
    found = REPLY.search(text)
    try:
        answer = json.loads(found[0]) if found else None
    except ValueError:
        return None
    shaped = isinstance(answer, dict) and isinstance(answer.get("picks"), (list, str)) and isinstance(answer.get("reason"), str)
    return answer if shaped else None


def taken(word: dict, pick: object) -> str | None:
    """Returns:
        pick as the rule takes it for word, path as path:<directory>, or
        None for a class the word does not take.
    """
    name = pick.split(":", 1)[0] if isinstance(pick, str) else ""
    if name not in word["classes"]:
        return None
    return f"path:{word['directory']}" if name == "path" else name


def safe_picks(answer: dict, words: list[dict], offered: list[dict]) -> tuple[list[str] | str | None, str]:
    """Returns:
        (picks, problem) as reply_of() gives them for one answer_in().
    """
    if any(key in answer for key in OWN_PATTERN):
        return None, "the assistant wrote a pattern of its own; it may only pick the safe classes"
    picks = answer["picks"]
    if isinstance(picks, str):
        known = picks in {f"{readonly.PREFIX}{form['id']}" for form in offered}
        return (picks, "") if known else (None, f"the assistant proposed {picks[:60]}, which is no safe form for this command")
    if len(picks) != len(words):
        return None, f"the assistant gave {len(picks)} picks for {len(words)} words"
    checked = [taken(word, pick) for word, pick in zip(words, picks, strict=True)]
    if None in checked:
        word, pick = words[checked.index(None)], picks[checked.index(None)]
        return None, f"the assistant picked {str(pick)[:40]} for {word['text'][:40]}, which takes only {', '.join(word['classes'])}"
    return checked, ""


def reply_of(output: str, words: list[dict], offered: list[dict]) -> dict:
    """Args:
        output: what the harness printed, as answered() reads it.
        words: the command's word rows {text, classes, directory}.
        offered: the read-only forms the command fits, each with its id.

    Returns:
        {picks, reason, tokens, problem}: picks one per word, each a class
        of its word (path takes path:<directory>), or readonly.PREFIX plus
        the id of an offered form; the reason cut to REASON_LIMIT, tokens
        the reported input plus output tokens or None; problem names why no
        picks came back, picks then None: a pattern of its own, a form not
        offered or a class its word does not take lie outside the safe
        classes.
    """
    text, tokens = answered(output)
    answer = answer_in(text)
    if answer is None:
        return {"picks": None, "reason": "", "tokens": tokens, "problem": "the assistant answered no {picks, reason} JSON"}
    picks, problem = safe_picks(answer, words, offered)
    return {"picks": picks, "reason": answer["reason"][:REASON_LIMIT], "tokens": tokens, "problem": problem}


def talk_checked(message: object, history: object) -> None:
    """Raises:
        ToolError unless message is text within MESSAGE_LIMIT and history
        lists earlier {message, reply}.
    """
    if not isinstance(message, str) or len(message) > MESSAGE_LIMIT:
        raise ToolError(f"message must be text of at most {MESSAGE_LIMIT} characters")
    if not isinstance(history, list) or not all(isinstance(entry, dict) and isinstance(entry.get("message"), str) and isinstance(entry.get("reply"), str) for entry in history):
        raise ToolError("history must list {message, reply}")


class Assisting:
    def record_harnesses(self, body: bytes) -> dict:
        """Args:
            body: {"installed"}: the harness names whose program is on the
                runner host's PATH.
        """
        payload = decode(body)
        expect(payload, ("installed",))
        installed = payload["installed"]
        if not isinstance(installed, list) or not all(isinstance(name, str) and HARNESS.fullmatch(name) for name in installed):
            raise ToolError("installed must list harness names")
        self.runner_seen.harnesses = sorted(set(installed))
        return {"installed": self.runner_seen.harnesses}

    def assist_choices(self) -> dict:
        """Returns:
            {"harnesses": [{name, models, installed}]}: every harness of
            harness_models() in the order of the matrix, weakest model
            first, and whether the runner reported it installed.
        """
        configured = self.harness_models()
        installed = set(self.runner_seen.harnesses)
        return {"harnesses": [{"name": name, "models": models, "installed": name in installed} for name, models in configured.items()]}

    def harness_checked(self, harness: object, model: object) -> None:
        """Raises:
            ToolError unless harness is configured and installed on the
            runner host and harness_models() lists model for it.
        """
        configured = self.harness_models()
        if harness not in configured or harness not in self.runner_seen.harnesses:
            raise ToolError("harness must be configured and installed on the runner host")
        if not isinstance(model, str) or not MODEL.fullmatch(model) or model not in configured[harness]:
            raise ToolError(f"model must be one of the models the routing matrix and Controls → Models name for {harness}")

    def assist_rule(self, body: bytes) -> dict:
        """Args:
            body: ASSIST_INPUT: ask, the id of a stored ask; harness and
                model, an installed harness and a model harness_models() lists;
                picks, the dialog's current picks or its read-only form as
                readonly.PREFIX plus the id; message, the operator's
                sentence or ""; history, earlier {message, reply}.

        Returns:
            {"job"}: the queued runner job of kind KIND, which runs the
            harness once with assist_prompt() on stdin.
        """
        payload = decode(body)
        expect(payload, ASSIST_INPUT)
        ask = self.asks.get(payload["ask"]) if isinstance(payload["ask"], str) else None
        if ask is None:
            raise Missing(str(payload["ask"])[:40])
        harness, model = payload["harness"], payload["model"]
        self.harness_checked(harness, model)
        words = suggester.word_rows(ask["command"])
        offered = readonly.matching(self.settings.get()["readonly"], ask["tool"], ask["command"])
        picks = payload["picks"]
        if readonly.chosen(picks, offered) is None and (not isinstance(picks, list) or len(picks) != len(words) or not all(isinstance(pick, str) for pick in picks)):
            raise ToolError("picks must hold one text per word")
        talk_checked(payload["message"], payload["history"])
        asks = self.kind_records("ask")
        count = self.suggest_rule(json.dumps({"ask": payload["ask"], "picks": picks, "tool": None, "scope": None, "agents": None}).encode())
        context = {"tool": ask["tool"], "cwd": ask["cwd"], "recent": recent_commands(ask["command"], asks), "rules": count["matched"] or 0, "readonly": [readonly.shown(form) for form in offered]}
        prompt = assist_prompt(words, picks, context, payload["message"], payload["history"])
        fields = {"kind": KIND, "task": TASK, "harness": harness, "model": model, "prompt": prompt, "ask": payload["ask"], "command": f"{harness} {model}", "directory": "", "sha256": "", "status": "queued", "proof": None}
        job = self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": True})
        return {"job": job["id"]}

    def assist_reply(self, job_id: str) -> dict:
        """Returns:
            {"status", "picks", "reason", "tokens", "problem"} of an
            assistant job: status as the ledger holds it; once it ended,
            reply_of() its output, or its output as the problem when it
            failed or was refused.
        """
        job = self.jobs.get(job_id)
        if job is None or job.get("kind") != KIND:
            raise Missing(job_id)
        if job["status"] in ("queued", "running"):
            return {"status": job["status"], "picks": None, "reason": "", "tokens": None, "problem": ""}
        if job["status"] != "done":
            return {"status": job["status"], "picks": None, "reason": "", "tokens": None, "problem": job["output"][-300:] or job["status"]}
        ask = self.asks.get(job["ask"])
        if ask is None:
            raise Missing(job["ask"])
        offered = readonly.matching(self.settings.get()["readonly"], ask["tool"], ask["command"])
        return {"status": job["status"], **reply_of(job["output"], suggester.word_rows(ask["command"]), offered)}
