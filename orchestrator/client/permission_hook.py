#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1; the signature's origin is
        http://localhost:<port>.
    --timeout: seconds to wait for the operator's decision; keep it below the
        hook's timeout in settings.json.
    --approvers: the pinned passkeys, e.g. ~/.config/kvb-orchestrator/approvers.json.
    --replay: this hook's replay store, outside the hub's reach, e.g.
        ~/.local/state/kvb-orchestrator-approvals/hook.json; the closer
        tokens live beside it (closer_path()).
    --bound: set when the same registration runs this client on CLOSING
        too (scripts/orchestrator.sh hook), so the hub keeps a card whose
        wait ran out as open in Claude until a closing event ends it; each
        registration then carries the session's closer_token(), the only
        token a closing report closes its cards with.
    stdin: the Claude Code PermissionRequest hook input, or the input of a
        CLOSING event: the PostToolUse input of a call that ran, a Stop,
        UserPromptSubmit, SubagentStop or SessionEnd input, which report_ran() tells the
        hub and which prints nothing.

Returns:
    stdout: the PermissionRequest decision JSON: allow only when a pinned
        passkey signed exactly this tool, command (summary()), cwd, session
        and ask id; deny when the operator denied in the Orchestrator, with
        the reason only when a pinned passkey signed it. Nothing on timeout,
        error, a missing or invalid signature, a value longer than the hub
        takes or a hub that is down, so Claude Code shows its own dialog.
        The exit code is 0. An ask for a Bash git commit of exactly the
        staged index with -m messages or one -F message file
        (staged_diff.commit_parts), also behind env with one -C
        (git_lines.env_git), pins the tree its directory stages, the commit
        its branch names and that branch (staged_diff.pinned_commit), for a
        -F file also the message the commit records of the text
        staged_diff.message_text() reads, and carries the diff of that tree
        against that parent, with that parent, branch and -F message bound
        into its digest (signing.ask_digest), secrets masked per the MEDUSA
        rules of the pipx install, and the sealed clear patches of its
        masked files apart, with the masked whole files of
        staged_diff.collected; none when it cannot be built, without the
        files and then without all three when the body would pass
        DIFF_BODY_LIMIT. An allow of such an ask turns into a deny with
        REWRITTEN when its -F file no longer yields the pinned message, with
        CHANGED when the staged index differs right before answering from
        the pinned one, and with UNBOUND when either cannot be read;
        otherwise its updatedInput runs approval.py
        tree-commit of the pinned tree in place of the agent's command
        (reviewed_commit()), handing it the signed ask, so no git hook runs
        and tree-commit checks the signature itself; a signed rule never
        allows a commit ask (verifier.check_approved()). The allow of a
        read-only git call of the allow-list carries updatedInput that runs
        git_lines.hardened_line() of it (hardened()). A Bash line that
        git_lines.git_grant() refuses, a call outside the sandbox and a gh
        call with another login than the agents' own (unapprovable()) go to
        the hub as a raw ask only when raw_card() holds, never for a git
        line, their signed item bound by signing.raw_digest(), so no rule
        and no read-only form answers them; an allow of it only under
        an approval that lists it alone (verifier.check_alone()) is the
        plain ALLOW, so it runs exactly as typed. Any other such line never
        reaches the hub: stderr gets WORKTREE and Claude Code shows its own
        dialog. An AskUserQuestion call becomes one hub decision per
        question; once a pinned passkey signed the pick of every question,
        the allow carries updatedInput with the questions and their
        answers, the labels of a multi-select pick joined by ", ".
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import committing
import gh_calls
import git_lines
import hub_api
import hub_limits
import passkey
import rule_match
import shell_segments
import signing
import signing_env
import staged_diff
import verifier
from sessions import closer_path, closer_token, read_closer, session_mode

POLL = 25.0
NAME_LIMIT = 200
COMMAND_LIMIT = 4000
PATH_LIMIT = hub_limits.PATH_LIMIT
LIMITS = {"tool": NAME_LIMIT, "command": COMMAND_LIMIT, "cwd": PATH_LIMIT, "session": NAME_LIMIT, "agent": NAME_LIMIT}
DENIED = "The operator denied this in the Orchestrator."
CHANGED = "staged tree changed since the preview"
REWRITTEN = "the commit message file changed since the preview"
UNBOUND = "the staged tree cannot be read, so the allow is not bound to it"
WORKTREE = "the hub grants git only as a read-only call of its allow-list or a plain git commit -m or -F of the staged index; any other git line, and a line that hides the program it runs, stays with Claude Code's dialog"
TREE_REPLAY = committing.TREE_REPLAY
UNSHOWN_COMMIT = "the commit ask reached the hub without its diff, so no grant binds what it records; Claude Code asks instead"
SALT_BYTES = 32
ALLOW = {"behavior": "allow"}
REASON_LIMIT = 2000
FAILURES = (OSError, ValueError, staged_diff.DiffError)
MESSAGE_FAILURES = (signing.Refused, OSError, subprocess.SubprocessError)
QUESTION_TOOL = "AskUserQuestion"
SHELL = "Bash"
SHELL_KEYS = frozenset({"command", "description", "timeout", "run_in_background"})
OPTION_KEYS = ("label", "description", "preview")
RAN_EVENT = "PostToolUse"
SESSION_END = "SessionEnd"
SUBAGENT_STOP = "SubagentStop"
CLOSING = (RAN_EVENT, "Stop", "UserPromptSubmit", SESSION_END, SUBAGENT_STOP)
RAN_TIMEOUT = 2.0
ANSWERS_LIMIT = 8
QUESTION_LIMIT = 20_000
ANSWER_LIMIT = 4000


def summary(tool: str, tool_input: object) -> str:
    """Returns:
        What the hub shows and the passkey signs: a Bash call's command when
        it sets nothing beyond SHELL_KEYS and runs in the foreground, else
        the whole input as sorted JSON, whose lines no rule reads. A call
        with dangerouslyDisableSandbox is one of the latter.
    """
    if tool == SHELL and isinstance(tool_input, dict) and isinstance(tool_input.get("command"), str) and set(tool_input) <= SHELL_KEYS and not tool_input.get("run_in_background"):
        return tool_input["command"]
    return json.dumps(tool_input, ensure_ascii=False, indent=1, sort_keys=True)


def subagent_id(hook: dict) -> dict:
    """Returns:
        {"agent_id": ...} of a subagent's hook input, by which its SubagentStop
        closes its cards; empty for the main agent's.
    """
    found = str(hook.get("agent_id") or "")
    return {"agent_id": found} if found else {}


def facts(hook: dict) -> dict:
    tool = str(hook.get("tool_name") or "?")
    return {
        "tool": tool,
        "command": summary(tool, hook.get("tool_input")),
        "cwd": str(hook.get("cwd") or ""), "repo": signing.rule_scopes.repo_root(hook.get("cwd")),
        "session": str(hook.get("session_id") or ""),
        "agent": str(hook.get("agent_type") or ""),
        **subagent_id(hook),
    }


def commit_parts(ask: dict) -> tuple[Path, list[str], list[str], bool, bool] | None:
    return staged_diff.commit_parts(ask["command"], ask["cwd"]) if ask["tool"] == SHELL and ask["cwd"] else None


def recorded_message(parts: tuple[Path, list[str], list[str], bool, bool]) -> str:
    """Returns:
        The message a granted commit of these commit_parts() records
        (committing.message_of(), signed off as the global identity).

    Raises:
        signing.Refused for an empty message; it, OSError or
        SubprocessError when it cannot be built.
    """
    message = committing.message_of(parts[1], parts[2], parts[3], committing.global_config() if parts[3] else no_config)
    if not message:
        raise signing.Refused("the commit message is empty")
    return message


def filed_message(ask: dict) -> str | None:
    """Returns:
        recorded_message() of a commit ask whose command names a -F file
        as that file reads now; None when it names none, the file is
        refused (staged_diff.message_text()) or the message cannot be built.
    """
    parts = commit_parts(ask)
    try:
        return recorded_message(parts) if parts is not None and parts[4] else None
    except MESSAGE_FAILURES:
        return None


def commit_target(ask: dict) -> Path | None:
    parts = commit_parts(ask)
    return None if parts is None else parts[0]


def other_login(command: str) -> bool:
    """Returns:
        Whether a gh call of the line (rule_match.gh_words()) would run with
        another login than the agents' own, the folder signing_env
        FIXED_VALUES names: this process's environment, which Claude Code
        gives the call too, holds a token of gh_calls.LOGIN_TOKENS, or names
        another gh_calls.LOGIN_FOLDER or none. A folder the call's own env
        prefix names is left to rule_match.env_refusal().
    """
    folder = os.environ.get(gh_calls.LOGIN_FOLDER) in signing_env.FIXED_VALUES[gh_calls.LOGIN_FOLDER]
    token = any(os.environ.get(name) for name in gh_calls.LOGIN_TOKENS)
    calls = [shell_segments.environment(part) for part in shell_segments.parsed(command)[0] if rule_match.gh_words(part) is not None]
    return any(token or not (folder or gh_calls.LOGIN_FOLDER in given) for given in calls)


def unapprovable(ask: dict) -> bool:
    """Returns:
        Whether the hook cannot verify a Bash ask: git_lines.git_grant()
        refuses its line in its directory, or grants the commit verb to a
        command that is no commit_target(), or a gh call of it would run
        with another login than the agents' own (other_login()). Such an
        ask reaches the hub only raw, and only when raw_card() holds. A
        segment behind a plain env prefix (shell_segments.program()) is
        verified as the program it runs, so a rule may cover it, its
        variables matched apart (rule_match.env_allowed()).
    """
    if ask["tool"] != SHELL:
        return False
    grant = git_lines.git_grant(ask["command"], ask["cwd"])
    return grant is None or (grant == git_lines.GRANTS["commit"] and commit_target(ask) is None) or other_login(ask["command"])


def raw_card(hook: dict) -> bool:
    """Returns:
        Whether the Bash call of an unapprovable() ask may reach the hub
        raw: git_lines.raw_card() of the command it runs, never of its
        summary(), whose JSON hides a tab or a newline as an escape.
    """
    command = hook["tool_input"].get("command") if isinstance(hook.get("tool_input"), dict) else None
    return isinstance(command, str) and git_lines.raw_card(command)


def no_config(key: str) -> str:
    return ""


def encoded_text(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def reviewed_commit(hook: dict, ask: dict, pinned: dict, grant: dict) -> dict | None:
    """Args:
        pinned: commit_diff()'s pinned commit when the ask was made, with
            the message its digest binds for a -F file.
        grant: {"ask": its id, "salt": the salt its diff digest binds,
            "proof": the signature decision() checked, "port", "approvers",
            "replay": the hook's options}.

    Returns:
        The allow that runs, in place of the agent's git commit, approval.py
        tree-commit of exactly the pinned tree on the pinned parent and
        branch with the message the granted command names
        (recorded_message()), for a -F file the pinned one, never the file
        as it reads now, so no hook, config, index or file change after the
        grant reaches the commit; it carries the signed ask (id, command,
        cwd, session, salt and proof), which tree-commit checks again against
        the pinned approvers with its own TREE_REPLAY store beside the hook's,
        so no unsigned tree, parent, branch or message is committed. None
        when that message cannot be built.
    """
    parts = commit_parts(ask)
    try:
        if parts is None:
            raise signing.Refused("the command names no commit message")
        message = pinned.get("message", "") if parts[4] else recorded_message(parts)
        if not message:
            raise signing.Refused("the commit message is empty")
    except MESSAGE_FAILURES as error:
        print(f"kvb-orchestrator: the granted commit cannot be built, Claude Code asks instead: {error}", file=sys.stderr)
        return None
    top = staged_diff.toplevel(parts[0])
    words = [sys.executable, str(Path(__file__).resolve().with_name("approval.py")), "tree-commit", "--dir", str(top), "--tree", pinned["tree"], "--parent", pinned["parent"],
             "--branch", pinned["branch"], "--message", encoded_text(message), "--ask", grant["ask"], "--command", encoded_text(ask["command"]), "--cwd", ask["cwd"],
             "--session", ask["session"], "--salt", grant["salt"], "--proof", encoded_text(json.dumps(grant["proof"], sort_keys=True)), "--port", str(grant["port"]),
             "--approvers", str(grant["approvers"]), "--replay", str(Path(grant["replay"]).with_name(TREE_REPLAY))]
    return {"behavior": "allow", "updatedInput": {**hook["tool_input"], "command": shlex.join(words)}}


def hardened(hook: dict, ask: dict) -> dict:
    """Returns:
        The allow of a granted ask: for a Bash read-only git call of the
        allow-list, its updatedInput runs git_lines.hardened_line() of the
        signed command in its place; ALLOW for any other ask.
    """
    shell = ask["tool"] == SHELL and isinstance(hook.get("tool_input"), dict) and hook["tool_input"].get("command") == ask["command"]
    line = git_lines.hardened_line(ask["command"]) if shell else None
    return ALLOW if line is None else {"behavior": "allow", "updatedInput": {**hook["tool_input"], "command": line}}


def commit_diff(ask: dict, rules: Path | None) -> tuple[dict | None, dict]:
    """Returns:
        For a commit ask, what the commit records (staged_diff.pinned_commit,
        with "message", its recorded_message(), for a command naming a -F
        file; None when either cannot be read) and {"diff": the preview of
        exactly that tree against the pinned parent, "sealed": the clear
        patches of its masked files, "files": its masked whole files,
        "parent": that parent, "branch": the branch it lands on, and that
        "message" for a -F file}, {} when it cannot be built; None and {}
        for any other ask.
    """
    parts = commit_parts(ask)
    if parts is None:
        return None, {}
    target = parts[0]
    try:
        pinned = {**staged_diff.pinned_commit(target), **({"message": recorded_message(parts)} if parts[4] else {})}
    except (*FAILURES, *MESSAGE_FAILURES) as error:
        print(f"kvb-orchestrator: the ask goes without its diff and an allow of it turns into a deny: {error}", file=sys.stderr)
        return None, {}
    try:
        diff, sealed, files = staged_diff.commit_tree_review(target, pinned["tree"], [pinned["parent"]] if pinned["parent"] else [], rules)
        filed = {"message": pinned["message"]} if "message" in pinned else {}
        return pinned, {"diff": diff, "sealed": sealed, "files": files, "parent": pinned["parent"], "branch": pinned["branch"], **filed}
    except FAILURES as error:
        print(f"kvb-orchestrator: the ask goes without its diff: {error}", file=sys.stderr)
        return pinned, {}


def clean(text: str) -> str:
    """Returns:
        text on one line for the terminal and the agent: every character
        signing.unseen() names, a C0 or C1 control, a bidi or zero-width
        character among them, shown as ?, but a selector signing.presented()
        accepts; cut at REASON_LIMIT.
    """
    stripped = text.strip()
    return "".join("?" if signing.unseen(char) and not signing.presented(stripped, index) else char for index, char in enumerate(stripped))[:REASON_LIMIT]


def refusal(error: urllib.error.HTTPError) -> str:
    """Returns:
        The reason the hub sent with an error status, on one line, or the
        status text when its body cannot be read.
    """
    try:
        body = error.read().decode("utf-8", "replace")
    except OSError:
        body = ""
    return clean(body or str(error.reason))


def bound(chosen: dict | None, ask: dict, pinned: dict | None) -> dict | None:
    """Args:
        pinned: commit_diff()'s pinned commit when the ask was made, None
            when it could not be read.

    Returns:
        chosen, or for an allow of a commit ask a deny with REWRITTEN when
        its -F file no longer yields the pinned message (filed_message()),
        with CHANGED when what it records now differs from pinned, with
        UNBOUND and the error when either cannot be read; None for an allow
        of an otherwise unapprovable ask.
    """
    if chosen != ALLOW:
        return chosen
    if pinned is not None and "message" in pinned and filed_message(ask) != pinned["message"]:
        return {"behavior": "deny", "message": REWRITTEN}
    if unapprovable(ask):
        return None
    target = commit_target(ask)
    if target is None:
        return chosen
    try:
        now = staged_diff.binding(target)
    except FAILURES as error:
        return {"behavior": "deny", "message": f"{UNBOUND}: {clean(str(error))}"}
    if pinned is None:
        return {"behavior": "deny", "message": UNBOUND}
    return chosen if now == pinned["binding"] else {"behavior": "deny", "message": CHANGED}


def encoded(payload: dict) -> bytes:
    return json.dumps(payload).encode()


def call_key_of(hook: dict) -> str:
    """Returns:
        signing.call_key() of the hook input's tool_name and tool_input, the
        same for the PermissionRequest and the PostToolUse input of one call,
        an AskUserQuestion input keyed without the answers its PostToolUse
        input may carry; empty when they cannot be encoded, so the ask goes
        without it and never becomes an expired Match card.
    """
    tool_input = hook.get("tool_input")
    if hook.get("tool_name") == QUESTION_TOOL and isinstance(tool_input, dict):
        tool_input = {name: value for name, value in tool_input.items() if name != "answers"}
    try:
        return signing.call_key(hook.get("tool_name"), tool_input)
    except (TypeError, ValueError):
        return ""


def ran_answers(hook: dict) -> dict[str, str] | None:
    """Returns:
        The {question: answer} an AskUserQuestion call that ran carries in
        its tool_response, else in its tool_input; None for another tool or
        no such map of texts within the hub's ANSWERS_LIMIT, QUESTION_LIMIT
        and ANSWER_LIMIT, so the report still closes the decisions.
    """
    if hook.get("tool_name") != QUESTION_TOOL:
        return None
    for source in (hook.get("tool_response"), hook.get("tool_input")):
        answers = source.get("answers") if isinstance(source, dict) else None
        if isinstance(answers, dict) and 0 < len(answers) <= ANSWERS_LIMIT and all(isinstance(question, str) and isinstance(answer, str) and len(question) <= QUESTION_LIMIT and len(answer) <= ANSWER_LIMIT for question, answer in answers.items()):
            return answers
    return None


def report_ran(base: str, hook: dict, replay: Path) -> None:
    """Args:
        hook: the input of a CLOSING event; the hub closes, of exactly that
            session_id, for a PostToolUse the oldest still pending ask and
            per question the oldest decision of call_key_of() as answered in
            Claude, the decisions with ran_answers(); for Stop and
            UserPromptSubmit every still open card of the main agent; for
            SubagentStop every still open card of its agent_id; for
            SessionEnd every one as ended. Every report carries the
            session's closer token when its file exists (closer_token()),
            and the hub closes a card registered with a closer only for that
            token; Stop, UserPromptSubmit, SubagentStop and SessionEnd send
            nothing without one. SessionEnd deletes the token file after its report,
            even a failed one. Every report also carries session_mode(),
            the session's observed mode (requirement 283). One POST, no
            read; the report approves and denies nothing.
        replay: --replay (closer_path()).
    """
    event, session = hook.get("hook_event_name"), str(hook.get("session_id") or "")
    if event not in CLOSING or not session or len(session) > NAME_LIMIT:
        return
    path = closer_path(replay, session)
    try:
        token = None if path is None else read_closer(path)
        closer = {} if token is None else {"closer": token}
        if event == RAN_EVENT:
            key, answers = call_key_of(hook), ran_answers(hook)
            if not key:
                return
            body = {"event": event, "call_key": key, "session": session, **({"answers": answers} if answers else {}), **closer}
        elif token is None:
            return
        elif event == SUBAGENT_STOP:
            stopped = subagent_id(hook)
            if not stopped:
                return
            body = {"event": event, "session": session, **stopped, **closer}
        else:
            body = {"event": event, "session": session, **closer}
        body = {**body, **session_mode(session)}
        request = urllib.request.Request(f"{base}/api/asks/ran", data=encoded(body), headers={"Content-Type": "application/json", **hub_api.GUARD}, method="POST")
        hub_api.call(request, RAN_TIMEOUT)
    finally:
        if event == SESSION_END and path is not None:
            path.unlink(missing_ok=True)


def bound_shown(shown: dict, salt: str, rules_sha256: str) -> dict:
    """Returns:
        commit_diff()'s shown with the salt and the rules digest its diff
        digest binds, {} for none.
    """
    return {**shown, "salt": salt, "rules_sha256": rules_sha256} if "diff" in shown else {}


def shown_digest(shown: dict) -> str:
    """Args:
        shown: bound_shown() of the ask's diff, {} for none.

    Returns:
        The signing.ask_digest() of its diff, sealed patches and whole files
        with the parent and branch the commit lands on and the message of a
        -F file; "" for none.
    """
    if not shown:
        return ""
    sealed, files = (signing.part_digest(shown.get(name, {}), shown["salt"]) for name in ("sealed", "files"))
    return signing.ask_digest(shown["diff"], {"sealed_sha256": sealed, "files_sha256": files, "rules_sha256": shown["rules_sha256"], "parent": shown.get("parent", ""), "branch": shown.get("branch", ""),
                                              "message": shown.get("message", "")})


def called_fields(key: str, closers: bool, closer: str, raw: bool) -> dict:
    """Args:
        key: the call's call_key_of(), sent only when not empty.
        closers: --bound, sent as bound only when set.
        closer: the session's closer_token(), sent only when not empty.
        raw: whether the ask goes raw (unapprovable()), sent as raw only when
            set, with no diff.

    Returns:
        The fields create() sends beside the ask.
    """
    return {**({"call_key": key} if key else {}), **({"bound": True} if closers else {}), **({"closer": closer} if closer else {}), **({"raw": True} if raw else {})}


def create(base: str, ask: dict, timeout: float, shown: dict, called: dict) -> tuple[str, str]:
    """Args:
        shown: bound_shown() of the ask's diff, {} for none.
        called: called_fields() of the call.

    Returns:
        The ask id and the signing.ask_digest() of the diff, sealed
        patches and whole files the hub got, with the parent and branch the
        commit lands on and the message of a -F file, or signing.raw_digest()
        of a raw ask; "" when the ask went without a diff. The hook signs
        nothing else for it (signing.diff_ask_item()).
    """
    digest = signing.raw_digest() if called.get("raw") else shown_digest(shown)
    data = encoded({**ask, "timeout": timeout, **called, **shown})
    if len(data) > hub_limits.DIFF_BODY_LIMIT:
        print(f"kvb-orchestrator: the ask goes without its whole files, its {len(data)} bytes pass the hub's {hub_limits.DIFF_BODY_LIMIT}", file=sys.stderr)
        named = {"files_sha256": signing.part_digest(shown.get("files", {}), shown["salt"])}
        data = encoded({**ask, "timeout": timeout, **called, **{key: value for key, value in shown.items() if key != "files"}, **named})
    if len(data) > hub_limits.DIFF_BODY_LIMIT:
        print(f"kvb-orchestrator: the ask goes without its diff, its {len(data)} bytes pass the hub's {hub_limits.DIFF_BODY_LIMIT}", file=sys.stderr)
        data, digest = encoded({**ask, "timeout": timeout, **called}), ""
    headers = {"Content-Type": "application/json", **hub_api.GUARD}
    request = urllib.request.Request(f"{base}/api/asks", data=data, headers=headers, method="POST")
    ask_id = hub_api.call(request, hub_api.SLACK)["id"]
    if not isinstance(ask_id, str) or not signing.ID.fullmatch(ask_id):
        raise ValueError("the hub answered no ask id")
    return ask_id, digest


def status(base: str, ask_id: str, wait: float) -> dict:
    answer = hub_api.call(urllib.request.Request(f"{base}/api/asks/{ask_id}?wait={wait:.1f}"), wait + hub_api.SLACK)
    if not isinstance(answer.get("status"), str):
        raise TypeError("the hub answered no status")
    return answer


def denied(answer: dict, item: dict, trust: verifier.Trust) -> str:
    reason, channel, to = answer.get("reason"), answer.get("channel"), answer.get("to")
    if not all(isinstance(value, str) for value in (reason, channel, to)) or not reason.strip():
        return DENIED
    try:
        verifier.check(answer.get("proof"), signing.denial_item(item, channel, reason, to), "", trust, time.time())
    except (signing.Refused, OSError) as error:
        print(f"kvb-orchestrator: the reason is not signed, the agent gets the denial without it: {error}", file=sys.stderr)
        return DENIED
    return f"{DENIED} Reason: {clean(reason)}"


def decision(answer: dict, item: dict, trust: verifier.Trust, raw: bool) -> dict | None:
    """Args:
        raw: whether the hook itself sent the ask raw (unapprovable()).

    Returns:
        The deny or allow the hub's answer carries for item, an allow only
        under a signature verifier.check_here() holds; for a raw ask only
        under an approval the operator signed for it alone
        (verifier.check_alone()); for a commit ask (signing.commit_ask())
        only under an approval the operator signed for it, never a rule
        (verifier.check_approved()); None otherwise.
    """
    if answer["status"] == "denied":
        return {"behavior": "deny", "message": denied(answer, item, trust)}
    if answer["status"] != "allowed":
        return None
    check = verifier.check_alone if raw else verifier.check_approved if signing.commit_ask(item) else verifier.check_here
    try:
        check(answer.get("proof"), item, "", trust, time.time())
    except (signing.Refused, OSError) as error:
        print(f"kvb-orchestrator: not signed, Claude Code asks instead: {error}", file=sys.stderr)
        return None
    return {"behavior": "allow"}


def asked_questions(hook: dict) -> list[dict] | None:
    """Returns:
        The questions of an AskUserQuestion call, None for any other tool
        call and for input of another shape.
    """
    if hook.get("tool_name") != QUESTION_TOOL or not isinstance(hook.get("tool_input"), dict):
        return None
    questions = hook["tool_input"].get("questions")
    if not isinstance(questions, list) or not questions:
        return None
    if not all(isinstance(question, dict) and isinstance(question.get("question"), str) and isinstance(question.get("options"), list) for question in questions):
        print("kvb-orchestrator: a malformed question stays in the terminal", file=sys.stderr)
        return None
    return questions


def ask_question(base: str, question: dict, hook: dict, timeout: float, closers: bool, closer: str) -> str:
    """Args:
        hook: the PermissionRequest input of the AskUserQuestion call; its
            session_id, call_key_of() and agent_type (a subagent's) go with
            the decision, so the CLOSING events close it.
        closers: --bound, sent as bound only when set.
        closer: the session's closer_token(), sent only when not empty.
    """
    options = [{key: option[key] for key in OPTION_KEYS if key in option} if isinstance(option, dict) else option for option in question["options"]]
    key, subagent = call_key_of(hook), str(hook.get("agent_type") or "")
    tied = {**({"call_key": key} if key else {}), **({"subagent": subagent} if subagent else {}), **subagent_id(hook), **({"bound": True} if closers else {}), **({"closer": closer} if closer else {})}
    data = encoded({"question": question["question"], "options": options, "session": str(hook.get("session_id") or ""), "timeout": timeout, "multi": question.get("multiSelect") is True, **tied})
    request = urllib.request.Request(f"{base}/api/decisions", data=data, headers={"Content-Type": "application/json", **hub_api.GUARD}, method="POST")
    decision_id = hub_api.call(request, hub_api.SLACK)["id"]
    if not isinstance(decision_id, str) or not signing.ID.fullmatch(decision_id):
        raise ValueError("the hub answered no decision id")
    return decision_id


def picked(base: str, decision_id: str, question: dict, deadline: float) -> tuple[dict, str] | None:
    """Returns:
        The hub's decided answer for the decision decision_id and the answer
        to the question it holds, its signature not yet checked: the
        option's label, for a multi-select question the picked labels in
        option order joined by ", ", or the one line of other text that
        names no option; None when the decision expires, the deadline
        passes or a multi-line pick holds a line that is no option of the
        question.
    """
    answer = {"status": "pending"}
    while answer["status"] == "pending" and (left := deadline - time.monotonic()) > 0:
        wait = min(left, POLL)
        answer = hub_api.call(urllib.request.Request(f"{base}/api/decisions/{decision_id}?wait={wait:.1f}"), wait + hub_api.SLACK)
        if not isinstance(answer.get("status"), str):
            raise TypeError("the hub answered no status")
    choice, to = answer.get("choice"), answer.get("to")
    if answer["status"] != "decided" or not isinstance(choice, str) or not isinstance(to, str):
        return None
    labels = [option["label"] for option in question["options"] if isinstance(option, dict) and isinstance(option.get("label"), str)]
    parts = choice.split(signing.PICKED) if question.get("multiSelect") is True else [choice]
    chosen = [label for label in labels if label.strip() in parts]
    other = signing.PICKED not in choice and not chosen
    if [label.strip() for label in chosen] != parts and not other:
        return None
    return answer, choice if other else ", ".join(chosen)


def counter_of(answer: dict) -> int:
    """Returns:
        The signature counter the pick's assertion claims, unchecked: it only
        orders the signature checks, so the picks of an authenticator that
        counts up pass in the order they were signed; 0 when it cannot be read.
    """
    try:
        data = passkey.b64decode(answer["proof"]["assertion"]["authenticatorData"], "authenticatorData")
    except (signing.Refused, KeyError, TypeError):
        return 0
    return int.from_bytes(data[33:37], "big")


def signed(answer: dict, decision_id: str, question: dict, trust: verifier.Trust) -> bool:
    try:
        verifier.check(answer.get("proof"), signing.choice_item(answer["to"], decision_id, question["question"], answer["choice"], ""), "", trust, time.time())
    except (signing.Refused, OSError) as error:
        print(f"kvb-orchestrator: the pick is not signed, Claude Code asks instead: {error}", file=sys.stderr)
        return False
    return True


def answers_of(base: str, hook: dict, questions: list[dict], timeout: float, trust: verifier.Trust, deadline: float, closers: bool, closer: str) -> dict | None:
    """Returns:
        The PermissionRequest allow that answers every question with the
        option the operator picked and signed in the Orchestrator;
        None as soon as one question goes unanswered or one signature does
        not hold.
    """
    asked = [(ask_question(base, question, hook, timeout, closers, closer), question) for question in questions]
    picks = []
    for decision_id, question in asked:
        pick = picked(base, decision_id, question, deadline)
        if pick is None:
            return None
        picks.append((decision_id, question, *pick))
    for decision_id, question, answer, _ in sorted(picks, key=lambda pick: counter_of(pick[2])):
        if not signed(answer, decision_id, question, trust):
            return None
    return {"behavior": "allow", "updatedInput": {**hook["tool_input"], "answers": {question["question"]: label for _, question, _, label in picks}}}


def granted(hook: dict, ask: dict, chosen: dict | None, pinned: dict | None, grant: dict) -> dict | None:
    """Args:
        chosen: bound() of the decision() of an ask the hook verified.
        pinned: commit_diff()'s pinned commit, None for none.
        grant: what reviewed_commit() hands tree-commit, with "digest", the
            digest create() returned for the ask.

    Returns:
        chosen, an allow of it as it runs: reviewed_commit() of a pinned
        commit, hardened() of any other ask; None for an allow of a commit
        whose diff never reached the hub (UNSHOWN_COMMIT) or of an ask that
        became unapprovable().
    """
    if chosen == ALLOW and not grant["digest"] and commit_target(ask) is not None:
        print(f"kvb-orchestrator: {UNSHOWN_COMMIT}", file=sys.stderr)
        return None
    if chosen == ALLOW and pinned is not None:
        return reviewed_commit(hook, ask, pinned, grant)
    if chosen == ALLOW:
        return None if unapprovable(ask) else hardened(hook, ask)
    return chosen


def arguments(argv: list[str] | None) -> argparse.Namespace:
    """Args:
        argv: the hook's command line without the program name, None for
            sys.argv.

    Returns:
        The parsed hook options.
    """
    parser = argparse.ArgumentParser(prog="permission_hook")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--timeout", type=float, required=True)
    parser.add_argument("--approvers", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--bound", action="store_true")
    return parser.parse_args(argv)


def serve(args: argparse.Namespace, rules: Callable[[], Path | None]) -> int:
    """Args:
        args: the hook options, as arguments() parses them.
        rules: yields the MEDUSA rules directory a commit ask's diff is
            masked with, staged_diff.rules_root outside tests; called only
            for an ask that reaches the hub.

    Returns:
        0; the decision, if any, goes to stdout.
    """
    base = hub_api.base_url(args.port)
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    deadline = time.monotonic() + args.timeout
    try:
        hook = json.load(sys.stdin)
        if hook.get("hook_event_name") in CLOSING:
            report_ran(base, hook, args.replay)
            return 0
        questions = asked_questions(hook)
        if questions is not None:
            closer = closer_token(args.replay, str(hook.get("session_id") or "")) if args.bound else ""
            chosen = answers_of(base, hook, questions, args.timeout, trust, deadline, args.bound, closer)
            if chosen is not None:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": chosen}}))
            return 0
        ask = facts(hook)
        too_long = [name for name, limit in LIMITS.items() if len(ask[name]) > limit]
        if too_long:
            print(f"kvb-orchestrator: {', '.join(too_long)} too long to sign in full, Claude Code asks instead", file=sys.stderr)
            return 0
        raw = unapprovable(ask)
        if raw and not raw_card(hook):
            print(f"kvb-orchestrator: {WORKTREE}", file=sys.stderr)
            return 0
        masking = None if raw else rules()
        pinned, shown = (None, {}) if raw else commit_diff(ask, masking)
        salt = secrets.token_hex(SALT_BYTES)
        called = called_fields(call_key_of(hook), args.bound, closer_token(args.replay, ask["session"]) if args.bound else "", raw)
        ask_id, digest = create(base, ask, args.timeout, bound_shown(shown, salt, staged_diff.rules_digest(masking)), called)
        answer = {"status": "pending"}
        while answer["status"] == "pending" and (left := deadline - time.monotonic()) > 0:
            answer = status(base, ask_id, min(left, POLL))
    except urllib.error.HTTPError as error:
        print(f"kvb-orchestrator: the hub answered {error.code}, Claude Code asks instead: {refusal(error)}", file=sys.stderr)
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0
    decided = decision(answer, signing.diff_ask_item(signing.ask_item(ask_id, ask["tool"], ask["command"], ask["cwd"], ask["session"]), digest), trust, raw)
    chosen = decided if raw else granted(hook, ask, bound(decided, ask, pinned), pinned, {"ask": ask_id, "digest": digest, "salt": salt, "proof": answer.get("proof"), "port": args.port, "approvers": args.approvers, "replay": args.replay})
    if chosen is not None:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": chosen}}))
    return 0


def main() -> int:
    return serve(arguments(None), staged_diff.rules_root)


if __name__ == "__main__":
    raise SystemExit(main())
