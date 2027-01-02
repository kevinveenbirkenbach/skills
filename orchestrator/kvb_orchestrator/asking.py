from __future__ import annotations

import time

from . import pictures
from .agentmode import reported
from .choosing import EVERYONE, PICKED, answer_text, decision_status
from .clientload import limits
from .closers import (
    AGENT_ID_LIMIT,
    agent_id_of,
    closer_of,
    closes,
    ran_answers,
    ran_closes,
    sent_of,
    taken_before,
)
from .council import agent, read_claims
from .diffimages import store_asked, taken_images
from .diffs import (
    ask_digests,
    drop_sealed,
    shipped_diff,
    store_files,
    valid_documents,
)
from .errors import Conflict, Missing, ToolError
from .fields import (
    COMMAND_LIMIT,
    DESCRIPTION_LIMIT,
    MCP_WAIT_CAP,
    OPTION_LIMIT,
    PATH_LIMIT,
    WAIT_CAP,
    bounded,
    decode,
    expect,
    field,
    flag_of,
    instant,
    message_text,
    seconds,
    visible,
)
from .handover import option_keys, row_of
from .multichoice import distinct_rows, multi_of, recommended_of
from .signed import ask_signed, scopes, signing
from .takingback import withdrawal

ASK_LIFETIME = 3600
ASK_KEPT = 7 * 86400
PREVIEW_LIMIT = 4000
ASK_TEXTS = {"command": COMMAND_LIMIT, "cwd": PATH_LIMIT, "session": 200, "agent": AGENT_ID_LIMIT}
ANSWERS = {"allow": "allowed", "deny": "denied"}
RECOMMENDED = "(Recommended)"
TERMINAL = "terminal"
ENDED = "ended"
IN_CLAUDE = "claude"
IN_CLAUDE_WORDS = "Open in Claude: answer it there; its hook stopped waiting for the hub"
RAN = "PostToolUse"
TURN_ENDS = ("Stop", "UserPromptSubmit")
SESSION_END = "SessionEnd"
SUBAGENT_STOP = "SubagentStop"
HOOK_LEFT = "HookLeft"
CLOSING = (RAN, *TURN_ENDS, SESSION_END, SUBAGENT_STOP, HOOK_LEFT)


def dialog_state(record: dict, now: float) -> str:
    """Args:
        record: an ask or a decision.
        now: the current time in epoch seconds.

    Returns:
        Where its card stands over the lifecycle of its Claude dialog:
        pending while the hook waits for the hub; IN_CLAUDE once the hook
        stopped waiting on a bound record (the hook registration closes it
        by CLOSING), expired on an unbound one; allowed, denied or decided
        once the hub answered; TERMINAL once Claude answered it, ENDED once
        its session ended.
    """
    if record["status"] != "pending" or record.get("expires", now + 1) > now:
        return record["status"]
    return IN_CLAUDE if record.get("bound") else "expired"


def ask_state(ask: dict, now: float) -> dict:
    status = "expired" if ask["status"] == "pending" and ask["expires"] <= now else ask["status"]
    return {"id": ask["id"], "status": status, "decided": ask["decided"], "proof": ask.get("proof"), "channel": ask.get("channel", ""), "reason": ask.get("reason", ""), "to": ask.get("to", "")}


def ask_row(ask: dict, names: dict[str, str]) -> dict:
    keys = ("id", "tool", "command", "cwd", "session", "created_ts", "expires")
    return {**{key: ask[key] for key in keys}, "agent": names.get(ask["session"], ""), "subagent": ask["agent"]}


def decision_state(decision: dict) -> dict:
    """Returns:
        The status and choice, with the id and text of the operator's
        passkey-signed answer when a click chose it, else None for both, and
        the withdrawal() of one its agent took back.
    """
    message = decision.get("message")
    answer = None if message is None else answer_text(decision, decision["choice"])
    return {**{key: decision[key] for key in ("id", "status", "choice", "decided")}, "message": message, "answer": answer, **withdrawal(decision)}


def decision_row(decision: dict) -> dict:
    return {key: decision[key] for key in ("id", "question", "options", "agent", "created_ts")}


def option_of(option: object, bindable: bool) -> dict:
    """Args:
        option: {"label", "description"} and an optional "preview", a
            multi-line mockup, snippet or table shown beside the options,
            and, where bindable, an optional "row": the handover.row_spec()
            of the action its pick runs (383).
        bindable: whether the decision may bind rows; a decision the
            permission hook asks never does.

    Returns:
        The option with its texts stripped; "preview" only when it was given
        and is not empty; "row" as row_spec() takes it.
    """
    if not isinstance(option, dict):
        raise ToolError("every option must be an object with label and description")
    expect(option, option_keys(option, bindable))
    label = field(option, "label").strip()
    description = bounded(option, "description", DESCRIPTION_LIMIT).strip()
    preview = bounded(option, "preview", PREVIEW_LIMIT).rstrip() if "preview" in option else ""
    visible({"description": description, "preview": preview})
    return {"label": label, "description": description, **({"preview": preview} if preview.strip() else {}), **row_of(option)}


def choice_of(arguments: dict, bindable: bool) -> tuple[str, list[dict]]:
    """Returns:
        The question and the options of a decision, each passed by
        option_of(), once the labels are distinct.
    """
    question = message_text(arguments, "question")
    visible({"question": question})
    options = arguments["options"]
    if not isinstance(options, list) or not 1 <= len(options) <= OPTION_LIMIT:
        raise ToolError(f"options must be a list of 1 to {OPTION_LIMIT} objects")
    parsed = [option_of(option, bindable) for option in options]
    if len({option["label"] for option in parsed}) != len(parsed):
        raise ToolError("option labels must be distinct")
    return question, parsed


def raw_digests(raw: bool, tool: str, diff: list[dict] | None, digests: dict) -> dict:
    """Args:
        raw: the raw flag of an ask (flag_of()).
        tool: its tool.
        diff: its shipped diff, None for none.
        digests: diffs.ask_digests() of it.

    Returns:
        digests; for a raw ask {"diff_sha256": signing.raw_digest()}, and
        ToolError for one that is no Bash ask without a diff.
    """
    if not raw:
        return digests
    if diff is not None or tool != "Bash":
        raise ToolError("only a Bash ask without a diff goes raw")
    return {"diff_sha256": signing.raw_digest()}


class Asking:
    def ask(self, body: bytes) -> dict:
        """Args:
            body: the hook's ask: tool, ASK_TEXTS, timeout, optionally its diff,
                sealed patches and whole files (or their files_sha256), the salt,
                rules_sha256, parent, branch and, for a commit whose command
                names a -F file, the message (diffs.ask_message_of()) the hook
                bound them with into the diff digest (signing.ask_digest())
                its signed ask item names (signing.diff_ask_item()),
                which the ask keeps as diff_sha256 with its part digests for
                the page to recompute, the call's signing.call_key(), which
                an older hook leaves out (ask_ran() closes the ask by it),
                agent_id (agent_id_of()), repo (rule_scopes.repo_field()), bound and raw (flag_of()) and closer
                (closer_of()), whose digest alone the ask keeps as
                closer_digest. A raw ask, a Bash one without a diff, keeps
                signing.raw_digest() as diff_sha256; a commit ask without a
                diff keeps no_diff, why the hook sent none. No rule answers an ask whose
                timeout is 0, which only its dialog can (permission_hook.told()).
                An ask sent again in the same words under its sent (sent_of())
                is the one the hub took before (taken_before()).
        """
        payload = decode(body)
        shipped = shipped_diff(payload, self.settings.get()["diffs"]["never"])
        images = taken_images(payload, shipped[0], shipped[2])
        digests = ask_digests(payload, shipped)
        key = field(payload, "call_key") if "call_key" in payload else ""
        payload.pop("call_key", None)
        agent_id, repo = agent_id_of(payload), scopes.repo_field(payload)
        bound, raw = flag_of(payload, "bound"), flag_of(payload, "raw")
        closer, sent = closer_of(payload), sent_of(payload)
        no_diff = bounded(payload, "no_diff", limits.NO_DIFF_LIMIT) if "no_diff" in payload else ""
        payload.pop("no_diff", None)
        expect(payload, ("tool", *ASK_TEXTS, "timeout"))
        values = {name: bounded(payload, name, limit) for name, limit in ASK_TEXTS.items()}
        visible({**values, "no_diff": no_diff})
        tool, diff = field(payload, "tool").strip(), shipped[0]
        digests = raw_digests(raw, tool, diff, digests)
        lifetime = seconds(payload, "timeout", ASK_LIFETIME)
        created = time.time()
        fields = {**values, "tool": tool, "call_key": key, "agent_id": agent_id, "bound": bound, "raw": raw, "closer_digest": closer, "sent": sent, "status": "pending", "decided": None, "proof": None, "diff_files": None if diff is None else len(diff), "no_diff": no_diff if diff is None else "", **repo, **digests}
        with self.asks.changed:
            if before := taken_before(self.asks.listed(), sent, values["session"], {**values, "tool": tool, **digests}):
                return {"id": before["id"], "status": before["status"]}
            self.forget_lapsed(created)
            ask_id = self.asks.fresh()
            store_asked(self.reviews.pages, ask_id, shipped, images)
            record = self.asks.insert(ask_id, {**fields, "created_ts": created, "expires": created + lifetime})
        if lifetime:
            self.automate("ask", record)
        return {"id": record["id"], "status": record["status"]}

    def forget_lapsed(self, now: float) -> None:
        lapsed = {ask["id"] for ask in self.asks.pending() if ask["expires"] <= now - ASK_KEPT}
        self.asks.keep(lambda ask: ask["id"] not in lapsed)
        for ask_id in lapsed:
            drop_sealed(self.reviews.pages, "ask", ask_id)

    def ask_ran(self, body: bytes) -> dict:
        """Returns:
            closed_dialogs(); only a report that closed one, or failed on
            the way, voids live_state.
        """
        closed = {"failed": [body]}
        try:
            closed = self.closed_dialogs(body)
        finally:
            if any(closed.values()):
                self.live_state.invalidate()
        return closed

    def closed_dialogs(self, body: bytes) -> dict:
        """Args:
            body: what a hook of the CLOSING events reports, each with the
                session_id of its stdin: {"event": RAN, "call_key", "session"}
                and for an AskUserQuestion call its "answers" (ran_answers())
                once a tool call ran, keyed by signing.call_key(); an older
                hook sends only call_key and session, which counts as RAN.
                {"event", "session"} for a TURN_ENDS event, which ends a turn
                with every dialog of the main agent closed (a denial or an
                interrupt in Claude), and for SESSION_END.
                {"event": SUBAGENT_STOP, "session", "agent_id"} once a
                subagent stopped, its every dialog closed with it.
                {"event": HOOK_LEFT, "call_key", "session"} once the hook of a
                call waits for none of its questions, as the hub refused one
                of them (permission_hook.asked_all()). Each
                optionally carries closer, the session's token (closer_of()),
                and mode, the session's observed {"mode", "probe"}
                (agentmode.reported(), requirement 283), which the hub keeps
                with the beat.

        Returns:
            {"asks", "decisions"}: the ids of the records now closed, each
            created before the report and of exactly that session. RAN closes
            the oldest pending ask of that key and, per question, the oldest
            pending decision of that key that ran_closes() admits, the
            decision with its answer as choice only when closes() holds, all
            TERMINAL (answered in Claude); a TURN_ENDS event closes every
            pending record of the main agent that closes() admits TERMINAL,
            never one of a subagent, whose dialog may still be open while the
            main agent waits; SUBAGENT_STOP closes every pending record of
            that agent_id that closes() admits TERMINAL, which a denial in
            Claude leaves without a RAN; SESSION_END closes every pending
            record that closes() admits ENDED. HOOK_LEFT closes nothing: it
            ends the wait of every pending decision of that key that closes()
            admits, so it stays listed as open in Claude (lapsed_item()) until
            RAN or a turn's end closes it. A record of another session,
            one already decided or, for the events without a call_key, one
            without the matching closer digest stays as it is. Nothing is
            approved or denied, and no signature is relayed.
        """
        payload = decode(body)
        event = payload.get("event", RAN)
        if not isinstance(event, str) or event not in CLOSING:
            raise ToolError(f"event must be one of {', '.join(CLOSING)}")
        keyed, stopped = event in (RAN, HOOK_LEFT), event == SUBAGENT_STOP
        optional = ("event", "answers", "closer", "mode") if event == RAN else ("event", "closer", "mode")
        expect(payload, (*(("call_key",) if keyed else ()), *(("agent_id",) if stopped else ()), "session", *(name for name in optional if name in payload)))
        session = bounded(payload, "session", ASK_TEXTS["session"])
        if not session:
            raise ToolError("session must not be empty")
        agent_id = agent_id_of(payload)
        if stopped and not agent_id:
            raise ToolError("agent_id must not be empty")
        presented = closer_of(payload)
        mode = reported(payload["mode"]) if "mode" in payload else None
        now = time.time()
        self.hook_seen.see(session, now, mode)
        if event == HOOK_LEFT:
            return {"asks": [], "decisions": self.end_waits(session, field(payload, "call_key"), presented, now)}
        if keyed:
            key = field(payload, "call_key")
            answers = ran_answers(payload["answers"]) if "answers" in payload else {}
            return {"asks": self.close_ran(session, key, presented, now), "decisions": self.close_answered(session, key, answers, presented, now)}
        status, main = ENDED if event == SESSION_END else TERMINAL, event in TURN_ENDS

        def closing(record: dict, subagent: str) -> bool:
            born = record["created_ts"]
            own = not stopped or record.get("agent_id") == agent_id
            return record["session"] == session and born <= now and not (main and subagent) and own and closes(record, presented)

        asks = [ask["id"] for ask in self.asks.pending() if closing(ask, ask["agent"]) and self.asks.decide(ask["id"], {"status": status})[1]]
        decisions = [decision["id"] for decision in self.decisions.pending() if decision.get("hooked") and closing(decision, decision.get("subagent")) and self.decisions.decide(decision["id"], {"status": status})[1]]
        for closed_ask in asks:
            drop_sealed(self.reviews.pages, "ask", closed_ask)
        return {"asks": asks, "decisions": decisions}

    def end_waits(self, session: str, key: str, presented: str, now: float) -> list[str]:
        """Args:
            presented: closer_of() the report, empty without a closer.

        Returns:
            The ids of the pending decisions the hook asked for session and
            key by now that closes() admits, each expired from now on.
        """
        ended = [decision["id"] for decision in self.decisions.pending() if decision.get("hooked") and decision.get("call_key") == key and decision["session"] == session and decision["created_ts"] <= now and closes(decision, presented)]
        for decision_id in ended:
            self.decisions.change(decision_id, {"expires": now})
        return ended

    def close_ran(self, session: str, key: str, presented: str, now: float) -> list[str]:
        """Args:
            presented: closer_of() the report, empty without a closer.

        Returns:
            The id of the oldest pending ask of session and key created by
            now that ran_closes() admits, closed TERMINAL; empty when none is.
        """
        found = sorted((ask for ask in self.asks.pending() if ask.get("call_key") == key and ask["session"] == session and ask["created_ts"] <= now and ran_closes(ask, presented)), key=lambda ask: (ask["created_ts"], ask["id"]))
        closed = next((ask["id"] for ask in found if self.asks.decide(ask["id"], {"status": TERMINAL})[1]), None)
        if closed is None:
            return []
        drop_sealed(self.reviews.pages, "ask", closed)
        return [closed]

    def close_answered(self, session: str, key: str, answers: dict[str, str], presented: str, now: float) -> list[str]:
        """Args:
            answers: ran_answers() of the call, empty for a call of another
                tool.
            presented: closer_of() the report, empty without a closer.

        Returns:
            The ids of the decisions closed TERMINAL: per question, the
            oldest pending decision the hook asked for session and key by
            now that ran_closes() admits, its choice the answer to its
            question when closes() holds, else None, as when answers lacks
            it.
        """
        found = sorted((decision for decision in self.decisions.pending() if decision.get("hooked") and decision.get("call_key") == key and decision["session"] == session and decision["created_ts"] <= now and ran_closes(decision, presented)), key=lambda decision: (decision["created_ts"], decision["id"]))
        closed: list[str] = []
        asked: set[str] = set()
        for decision in found:
            choice = answers.get(decision["question"]) if closes(decision, presented) else None
            if decision["question"] not in asked and self.decisions.decide(decision["id"], {"status": TERMINAL, "choice": choice})[1]:
                asked.add(decision["question"])
                closed.append(decision["id"])
        return closed

    def ask_wait(self, key: str, query: dict[str, list[str]]) -> dict:
        wait = instant(query, "wait")
        record = self.asks.get(key)
        if record is None:
            raise Missing(key)
        left = max(record["expires"] - time.time(), 0.0)
        record = self.asks.wait(key, min(wait or 0.0, WAIT_CAP, left))
        state = ask_state(record, time.time())
        if state["status"] == "expired":
            drop_sealed(self.reviews.pages, "ask", key)
        return state

    def settle(self, kind_name: str, item_id: str, verb: str, body: bytes) -> dict:
        if kind_name == "asks" and verb in ANSWERS:
            record = self.asks.get(item_id)
            if record is None:
                raise Missing(item_id)
            if ask_state(record, time.time())["status"] == "expired":
                raise Conflict(ask_state(record, time.time()))
            proof = None
            if verb == "allow":
                payload = decode(body)
                expect(payload, ("proof",))
                proof = self.covered(payload["proof"], [ask_signed(record)], time.time())
            decided, changed = self.asks.decide(item_id, {"status": ANSWERS[verb], "proof": proof})
            if not changed:
                raise Conflict(ask_state(decided, time.time()))
            return ask_state(decided, time.time())
        raise Missing(verb)

    def question(self, body: bytes) -> dict:
        """Args:
            body: {"question", "options", "session", "timeout", "multi"}: one
                question of an AskUserQuestion call the permission hook
                mirrors as a decision; it expires after timeout seconds, a
                multi one takes several options as a pick (choosing.picks),
                its recommendation is the options labelled RECOMMENDED
                (the first of them for a single one), and a signed pick is
                kept for the hook instead of being posted. Optionally the
                call's signing.call_key() and subagent, the agent_type of a
                subagent's call, by which ask_ran() closes it, agent_id
                (agent_id_of()), bound (flag_of()) and closer (closer_of()),
                whose digest alone the decision keeps as closer_digest, and
                sent (sent_of()), by which a question sent again is the one
                the hub took before; an older hook leaves them out.
        """
        payload = decode(body)
        key = field(payload, "call_key") if "call_key" in payload else ""
        subagent = bounded(payload, "subagent", ASK_TEXTS["agent"]) if "subagent" in payload else ""
        visible({"subagent": subagent})
        agent_id = agent_id_of(payload)
        bound = flag_of(payload, "bound")
        closer, sent = closer_of(payload), sent_of(payload)
        for name in ("call_key", "subagent"):
            payload.pop(name, None)
        expect(payload, ("question", "options", "session", "timeout", "multi"))
        question, parsed = choice_of(payload, False)
        multi = multi_of(payload)
        session = bounded(payload, "session", ASK_TEXTS["session"]).strip()
        if not session:
            raise ToolError("session must not be empty")
        visible({"session": session})
        created = time.time()
        asker = self.bound_sessions(created).get(session) or self.directory(read_claims(self.council), [], created).told(session) or session
        if EVERYONE in asker:
            raise ToolError(f"the asking session's name holds {EVERYONE}")
        marked = [option["label"] for option in parsed if option["label"].endswith(RECOMMENDED)]
        recommended = PICKED.join(marked) if multi else next(iter(marked), "")
        fields = {"question": question, "options": parsed, "agent": asker, "recommended": recommended, "session": session, "hooked": True, "multi": multi, "call_key": key, "subagent": subagent, "agent_id": agent_id, "bound": bound, "closer_digest": closer, "sent": sent}
        expires = created + seconds(payload, "timeout", ASK_LIFETIME)
        with self.decisions.changed:
            if before := taken_before(self.decisions.listed(), sent, session, {"question": question, "options": parsed, "multi": multi}):
                return {"id": before["id"], "status": before["status"]}
            record = self.decisions.add({**fields, "status": "pending", "choice": None, "decided": None, "proof": None, "created_ts": created, "expires": expires})
        self.audit.append("decision.created", asker, f"decision:{record['id']}", {"question": question, "options": [option["label"] for option in parsed], "recommended": recommended})
        return {"id": record["id"], "status": record["status"]}

    def question_wait(self, decision_id: str, query: dict[str, list[str]]) -> dict:
        """Returns:
            The state of a decision the permission hook asked: status
            (pending, decided or expired), the choice, the operator's
            signature over the pick and the to it was signed for.
        """
        wait = instant(query, "wait")
        record = self.decisions.get(decision_id)
        if record is None or not record.get("hooked"):
            raise Missing(decision_id)
        record = self.decisions.wait(decision_id, min(wait or 0.0, WAIT_CAP, max(record["expires"] - time.time(), 0.0)))
        return {"id": decision_id, "status": decision_status(record, time.time()), "choice": record["choice"], "proof": record["proof"], "to": agent(record["agent"])}

    def decision_request(self, arguments: dict, principal: str) -> dict:
        """Args:
            arguments: question, options, agent and recommended (recommended_of()); documents,
                optional, the Markdown files the operator reads on the card (valid_documents(), 210);
                multi, optional (multi_of(), 414), for a card that takes several options as one pick;
                pictures, optional on the card and on each option (pictures.taken(), 483);
                replaces, optional, the asker's own open decision this one takes the place of: it
                leaves the deck as this one is listed (withdraw_own()).
            principal: the id of the asking principal (318), "" for an agent.
        """
        arguments, shown = pictures.taken(self.pages, arguments)
        expect(arguments, ("question", "options", "agent", "recommended", *(name for name in ("documents", "scores", "multi", "replaces") if name in arguments)))
        multi = multi_of(arguments)
        documents = valid_documents(arguments["documents"]) if "documents" in arguments else {}
        question, parsed = choice_of(arguments, True)
        parsed = self.score_options(parsed, arguments["scores"]) if "scores" in arguments else parsed
        recommended = recommended_of(arguments["recommended"], parsed, multi)
        asker = field(arguments, "agent").strip()
        if EVERYONE in asker:
            raise ToolError(f"agent names the asking agent, never a name with {EVERYONE}")
        distinct_rows(parsed, multi)
        self.check_bound_rows(parsed, asker)
        replaced = field({"id": arguments["replaces"]}, "id") if "replaces" in arguments else ""
        kept = [entry for entry, _ in shown]
        fields = {"question": question, "options": parsed, "agent": asker, "recommended": recommended, "documents": list(documents), "documents_sha256": signing.documents_digest({**documents, **signing.pictures_shown(kept)}),
                  **({"multi": True} if multi else {}), **({"principal": principal} if principal else {}), **({"pictures": kept} if kept else {})}
        record = self.put_in_place(fields, shown, replaced)
        self.audit.append("decision.created", asker, f"decision:{record['id']}", {"question": question, "options": [option["label"] for option in parsed], "recommended": recommended})
        if "scores" in arguments:
            self.record_scores(record["id"], asker, {option["label"]: {metric: {key: entry[key] for key in ("value", "reason")} for metric, entry in option["scores"].items()} for option in parsed if option.get("scores")}, "agent")
            fill = self.queue_fill(record)
            if fill:
                self.decisions.change(record["id"], {"fill_job": fill})
        if documents:
            store_files(self.reviews.pages, "decision", record["id"], documents)
        self.automate("decision", record)
        return {"id": record["id"], "status": record["status"], "url": self.url()}

    def decision_wait(self, arguments: dict) -> dict:
        expect(arguments, ("id", "timeout_seconds"))
        decision_id = field(arguments, "id")
        record = self.decisions.wait(decision_id, seconds(arguments, "timeout_seconds", MCP_WAIT_CAP))
        if record is None:
            raise ToolError(f"no decision {decision_id}")
        return decision_state(record)
