from __future__ import annotations

import base64
import copy
import errno
import fnmatch
import functools
import hashlib
import json
import os
import pwd
import re
import re._constants
import re._parser
import unicodedata
from pathlib import Path
from typing import NamedTuple

import hub_limits
import rule_scopes
from glyphs import EMOJI_BASES, unseen
from signing_env import ENV, ENV_LIMIT, ENV_NAME, ENV_VALUE_LIMIT, env_value_problem

RP_ID = "localhost"
SCRATCH = (".local", "state", "kvb-orchestrator-approvals", "scratch")
NOT_PERMITTED = (errno.EACCES, errno.EPERM, errno.EROFS)
VERSION = 1
LIFETIME = 900
EXPIRED = "the signature has expired"
REVIEW_LIFETIME = 7200
RULE_LIFETIME = 366 * 86400
NEVER_FROM = 253370764800
NEVER = 253402300799
PRUNE_KIND = "prune"
DISMISS_KIND = "dismiss"
PRUNE_WINDOW = 3600
PRUNE_LIFETIME = LIFETIME + PRUNE_WINDOW
ALGORITHMS = {-7: "ES256", -8: "EdDSA", -257: "RS256"}
HASH = re.compile(r"[0-9a-f]{64}")
NONCE = re.compile(r"[0-9a-f]{32}")
ID = re.compile(r"[0-9a-f]{16}")
VERIFY_STEP = re.compile(r"approval\.py (?:verify|commit|record)(?=[^;&|]*--port (?P<port>[0-9]+))(?=[^;&|]*--review (?P<review>[0-9a-f]{16}))")
OFFICE = re.compile(r"chair|[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}")
SESSION = re.compile(r"(?!-)[A-Za-z0-9_-]{1,128}")
WORK = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,300}")
HOLDER = re.compile(r"[^\x00-\x1f\x7f]{0,200}")
OFFICE_ACTIONS = ("appoint", "takeover", "recall")
OFFICE_KEYS = ("action", "office", "holder", "session", "work")
TASK = re.compile(r"[a-z0-9][a-z0-9._-]{0,99}(?:/[a-z0-9][a-z0-9._-]{0,99}){0,7}")
TASK_REF = re.compile(r"github:[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/(?!\.\.?#)[A-Za-z0-9._-]{1,100}#[1-9][0-9]{0,9}|openproject:[1-9][0-9]{0,9}")
REF_ADD = "--ref"
REF_DROP = "--drop-ref"
PRIO = re.compile(r"[1-9][0-9]{0,2}")
WORKER = re.compile(r"(?![-\s])[^\x00-\x1f\x7f;]{1,64}")
FIBONACCI = ("1", "2", "3", "5", "8", "13", "21", "34", "55", "89")
ESTIMATOR = "Operator"
CHOICE_CLASS = "call"
QUESTION_SHOWN = 200
PICKED = "\n"
COMMANDS = "operator/"
DOCKER_JOB = "kvb-docker-job"
DOCKER_SCOPE = "docker"
STATUSES = ("queued", "running", "blocked", "done", "stopped")
GATE_LEVELS = ("none", "quick", "test", "quality-high", "e2e")
GATE_ACTIONS = ("commit", "merge", "push", "pr")
GATE_REPO = re.compile(r"/[^\x00-\x1f\x7f]{0,4095}")
GATE_BRANCH = re.compile(r"(?![-/])(?!.*\.\.)(?!.*@\{)(?!.*//)[^\x00-\x20\x7f~^:?*\[\\]{1,255}(?<![/.])")
QUEUE_KIND = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
QUEUE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}-[0-9]{1,12}")
QUEUE_VALUE = re.compile(r"(0|[1-9][0-9]{0,5})(\.[0-9]{1,3})?")
QUEUE_VERBS = ("override", "jump", "barrier")
QUEUE_IDS = 32
LIFT = "--lift"
OVERRIDE_SCOPE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}(?:/[a-z0-9][a-z0-9_-]{0,31})?")
OVERRIDE_ID = re.compile(r"o[0-9]{1,12}")
OVERRIDE_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
OVERRIDE_SLOTS = re.compile(r"0|[1-9][0-9]{0,3}")
OVERRIDE_CORES = re.compile(r"[1-9][0-9]{0,3}")
OVERRIDE_OPTIONS = {"--repo": OVERRIDE_REPO, "--job": QUEUE_ID, "--slots": OVERRIDE_SLOTS, "--ram": QUEUE_VALUE, "--cpu": QUEUE_VALUE,
                    "--disk": QUEUE_VALUE, "--cores-min": OVERRIDE_CORES, "--cores-max": OVERRIDE_CORES, "--hours": QUEUE_VALUE}
OVERRIDE_VALUE_OPTIONS = ("--slots", "--ram", "--cpu", "--disk", "--cores-min", "--cores-max")
PERMANENT = "--permanent"
MODE = "--mode"
START_MODES = ("absolute", "flexible")
PRIORITY_MODES = (*START_MODES, "normal")
PROFILE_MODE = re.compile(r"(?![- ])[A-Za-z0-9 _-]{1,32}(?<! )")
PRIORITY_AGENT = re.compile(r"(?![- ])[A-Za-z0-9 ._-]{1,64}(?<! )")
PRIORITY_SUBKIND = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
PRIORITY_SCOPES = {"--agent": PRIORITY_AGENT, "--kind": QUEUE_KIND, "--subkind": PRIORITY_SUBKIND}
PRIORITY_VERBS = {"set": True, "rm": False}
PROFILE_KNOBS = {"--order": re.compile(r"leads|keeps_rank"), "--admit": re.compile(r"past_band|reserve|queue"), "--others": re.compile(r"beside|alone"),
                 "--colour": re.compile(r"#[0-9a-f]{6}"), "--style": re.compile(r"solid|dashed|dotted"), "--width": re.compile(r"[1-4]")}
QUEUE_SETTINGS = {"budget_percent": ("ram", "cpu"), "load_limits": ("cpu_percent", "mem_percent", "sample_seconds", "band_low", "band_high", "light_nice", "core_ceiling", "core_floor", "held_nice", "cpu_overbook_percent", "thermal.polls", *(f"thermal.{step}.{side}.{metric}" for step in ("hold", "light") for side in ("upper", "lower") for metric in ("package", "min", "median", "second", "max"))),
                  "strategy": ("backfill",), "policy": ("drain_after_minutes", "idle_minutes", "ramp_seconds", "admit_seconds", "log_cap_mb", "log_age_hours", "override_hours", "warn_minutes"),
                  "pause": ("who", "start_now", "light", "card_rows"), "slot_limits": None, "ram_cap_percent": None}
QUEUE_WORDS = {"strategy": re.compile(r"balanced|throughput|fair|hotfix|cool"), "strategy.order": re.compile(r"fifo|lifo|shortest|fair|wsjf|smallest_ram"),
               "priority_ladder": re.compile(r"[a-z_]{1,16}(?::off)?(?:,[a-z_]{1,16}(?::off)?){6}")}
PAUSE_SHAPES = (["pause"], ["resume"])
SCHEDULE_UNIT = re.compile(r"(?!kvb-orchestrator-)[A-Za-z0-9][A-Za-z0-9_.@:\\-]{0,200}\.timer")
SCHEDULE_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
SCHEDULE_CALENDAR = re.compile(r"(?![ -])[A-Za-z0-9*:,./~_+ -]{1,128}(?<! )")
SCHEDULE_TIMES = 6
SCHEDULE_SWITCHES = (["--on"], ["--off"], ["--reset"])
TASK_FILE = re.compile(r"/[^\x00-\x1f\x7f]{1,4000}/\.claude/scheduled_tasks\.json")
TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
CRON = re.compile(r"[0-9*,/-]{1,64}(?: [0-9*,/-]{1,64}){4}")
RESOLUTION = "resolution"
UPSTREAM_VIEW = "upstream"
VIEWS = ("", RESOLUTION, UPSTREAM_VIEW)
UPSTREAM_URL = re.compile(r"https://github\.com/[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}")
UPSTREAM_BRANCH = re.compile(r"(?![-/.]|refs/|HEAD(?: |$)|[^ ]*(?:\.\.|//|/\.|\.lock/|\.lock(?: |$)))[A-Za-z0-9._/+-]{1,200}(?<![/.])")
UPSTREAM = re.compile(rf"(?P<url>{UPSTREAM_URL.pattern}) (?:(?P<branch>{UPSTREAM_BRANCH.pattern}) )?(?P<head>[0-9a-f]{{40}}|[0-9a-f]{{64}})")
APPROVAL_KEYS = {"v", "kind", "items", "nonce", "expires"}
RULE_KEYS = {"v", "kind", "id", "kinds", "tool", "pattern", "scope", "expires"}
TARGET = "agents"
ALL_AGENTS = "*"
AGENT_LIMIT = 50
SYNTAX = "syntax"
REGEX = "regex"
REGEX_LIMIT = 300
REGEX_CACHE = 256
REGEX_PARTS = re.compile(r"\\(?P<escaped>.)|(?P<group>\(\?(?:P=|\(|<?[=!]))|.", re.DOTALL)
REFERENCES = "123456789"
LOOKAROUNDS = ("(?=", "(?!", "(?<=", "(?<!")
REPEATS = (re._constants.MAX_REPEAT, re._constants.MIN_REPEAT, re._constants.POSSESSIVE_REPEAT)
CATEGORIES = {
    re._constants.CATEGORY_DIGIT: str.isdigit,
    re._constants.CATEGORY_NOT_DIGIT: lambda char: not char.isdigit(),
    re._constants.CATEGORY_SPACE: str.isspace,
    re._constants.CATEGORY_NOT_SPACE: lambda char: not char.isspace(),
    re._constants.CATEGORY_WORD: lambda char: char.isalnum() or char == "_",
    re._constants.CATEGORY_NOT_WORD: lambda char: not (char.isalnum() or char == "_"),
}
SETTINGS_FILE = "/.claude/settings.json"
SETTINGS_KEYS = ("file", "base", "changes")
SETTINGS_SECTIONS = ("permissions", "sandbox")
SETTINGS_LISTS = ("permissions.allow", "permissions.ask", "permissions.deny", "sandbox.filesystem.allowWrite", "sandbox.filesystem.denyRead", "sandbox.network.allowedDomains")
SETTINGS_OPS = ("add", "remove")
MCP_NAME = re.compile(r"(?=.{1,128}\Z)[A-Za-z0-9]+(?:[ ._:-][A-Za-z0-9]+)*")
PLUGIN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}@[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SWITCHES = ("enableArtifact",)
CAPABILITIES = {"deniedMcpServers": MCP_NAME, "enabledPlugins": PLUGIN_ID, "switches": re.compile("|".join(SWITCHES))}
CHANGE_KEYS = ("list", "op", "entry")
CHANGE_LIMIT = 50
ENTRY = re.compile(r"(?=[^\x00-\x1f\x7f\ud800-\udfff]*\S)[^\x00-\x1f\x7f\ud800-\udfff]{1,500}")
SETTINGS_PATH = re.compile(r"/[^\x00-\x1f\x7f\ud800-\udfff]{0,4095}")
SURROGATE = re.compile(r"[\ud800-\udfff]")
PRESENTATION = (chr(0xFE0E), chr(0xFE0F))
FREE_TEXT = ("command", "text", "reason", "question", "description", "preview", "body", "intent")
GITHUB_KIND = "github"
GITHUB_KEYS = ("kind", "action", "repo", "number", "target", "head", "base", "body", "comments", "labels")
GITHUB_ACTIONS = {"approve": ("pr",), "request_changes": ("pr",), "merge": ("pr",), "comment": ("pr", "issue"), "close": ("pr", "issue"), "reopen": ("pr", "issue"), "label_add": ("pr", "issue"), "label_remove": ("pr", "issue")}
GITHUB_HEADED = ("approve", "request_changes", "merge")
GITHUB_BASE = re.compile(r"(?![-/])[^\x00-\x20\x7f~^:?*\[\\]{1,244}")
GITHUB_REVIEWS = ("approve", "request_changes")
GITHUB_BODIED = ("request_changes", "comment")
GITHUB_LABELLING = ("label_add", "label_remove")
GITHUB_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/(?!\.\.?\Z)[A-Za-z0-9._-]{1,100}")
GITHUB_HEAD = re.compile(r"[0-9a-f]{40}")
GITHUB_PATH = re.compile(r"(?![/.])(?!.*(?:^|/)\.\.(?:/|\Z))[^\x00-\x1f\x7f]{1,300}")
GITHUB_LABEL = re.compile(r"(?!\.\.?\Z)(?=[^\x00-\x1f\x7f,/]*\S)[^\x00-\x1f\x7f,/]{1,50}")
GITHUB_BODY_LIMIT = 20000
GITHUB_COMMENTS_LIMIT = 50
GITHUB_LABELS_LIMIT = 10
GITHUB_NUMBER_LIMIT = 10**9
GITHUB_LINE_LIMIT = 10**6
CLOUD_KIND = "cloud"
CLOUD_KEYS = ("kind", "action", "targets", "text", "id")
CLOUD_TARGET_KEYS = ("repo", "number", "topic")
CLOUD_SWITCHES = ("stop", "go")
CLOUD_ACTIONS = ("say", "handover", *CLOUD_SWITCHES)
CLOUD_TARGETS_LIMIT = 60
CLOUD_MESSAGE_KEYS = ("sender", *CLOUD_TARGET_KEYS, "kind", "text", "answers")
CLOUD_TEXT_LIMIT = 19000
LOOKALIKES = str.maketrans("01", "ol")
CLOUD_NAMED = {"answer": re.compile(r"[A-Za-z0-9-]{1,32}"), "takeover": GITHUB_HEAD}
CLOUD_TOPIC = re.compile(r"(?=.{1,120}\Z)[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*")
BREAKS = "\t\n"
DEPTH_LIMIT = 64
WARNINGS = (*((label, re.compile(pattern)) for label, pattern in hub_limits.GIT_GRANTS["warnings"].items()),
            ("root", re.compile(rf"\b(?:{'|'.join(map(re.escape, hub_limits.GIT_GRANTS['root']))})\b")))


def scratch_root() -> str | None:
    """Returns:
        The folder for temporary files other programs read back, beside the
        trust stores, where no agent's sandbox can write; None, tempfile's own
        default, for a process that may not write there either.

    Raises:
        OSError naming the folder when it cannot be made for another reason.
    """
    try:
        root = Path(pwd.getpwuid(os.getuid()).pw_dir, *SCRATCH)
    except KeyError:
        return None
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as error:
        if error.errno in NOT_PERMITTED:
            return None
        raise OSError(error.errno, error.strerror, str(root)) from error
    return str(root) if os.access(root, os.W_OK | os.X_OK) else None


class Refused(Exception):
    pass


def origin_of(port: int) -> str:
    return f"http://{RP_ID}:{port}"


def b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def call_key(tool_name: object, tool_input: object) -> str:
    """Args:
        tool_name: the hook input's tool_name.
        tool_input: the hook input's tool_input.

    Returns:
        The sha256 hex digest of the canonical JSON of both: the key the
        PermissionRequest hook gives an ask and the PostToolUse hook gives the
        call that ran, as neither input carries a shared call id.
    """
    return hashlib.sha256(canonical({"tool_name": tool_name, "tool_input": tool_input})).hexdigest()


def challenge(payload: dict) -> str:
    return b64encode(hashlib.sha256(canonical(payload)).digest())


def item_hash(item: dict) -> str:
    return hashlib.sha256(canonical(item)).hexdigest()


def ask_item(ask_id: str, tool: str, command: str, cwd: str, session: str) -> dict:
    return {"kind": "ask", "id": ask_id, "tool": tool, "command": command, "cwd": cwd, "session": session}


def diff_ask_item(item: dict, diff: str) -> dict:
    """Args:
        item: an ask_item().
        diff: ask_digest() of the diff, sealed patches and whole files
            the permission hook built for a commit ask, "" for none.

    Returns:
        The item the operator signs: item with that digest as "diff" when
        there is one, so a grant of a commit binds the diff it showed.
    """
    return {**item, "diff": diff} if diff else item


def part_digest(value: dict, salt: str) -> str:
    """Args:
        value: the sealed clear patches or the whole files of a review as
            staged_diff.tree_review() returns them, {} for none.
        salt: the review's salt, 64 hex digits its requester drew.

    Returns:
        The sha256 hex of the canonical {salt, value}: the salt keeps a
        low-entropy secret of a sealed patch from being guessed off it.
    """
    return hashlib.sha256(canonical({"salt": salt, "value": value})).hexdigest()


def bound_digest(diff: list[dict] | None, sealed_sha256: str, files_sha256: str, rules_sha256: str, message: str, parent: str, view: str, upstream: str) -> str:
    """Args:
        diff: a review or commit ask diff as staged_diff.tree_review() writes
            it and the hub serves it, None when it carries none.
        sealed_sha256: part_digest() of its sealed clear patches.
        files_sha256: part_digest() of its whole files.
        rules_sha256: staged_diff.rules_digest() of the MEDUSA rules the
            diff was masked with.
        message: the commit message approval.py commit records for a
            review, "" for an ask whose command holds its own
            (ask_digest()).
        parent: the commit the diff is drawn against and the commit gets
            as its parent, "" for a branch with no commit yet or an ask
            that commits no tree of its own.
        view: what the diff is drawn against: "" for the first parent,
            RESOLUTION for a merge of two parents the ledger holds as
            approved, drawn against the automatic re-merge of them
            (staged_diff.remerge_review()); UPSTREAM_VIEW for a merge whose
            second parent is an ancestor of the upstream head while its
            first side is not approved, drawn against that second parent.
        upstream: the UPSTREAM whose head's ancestors that view counted
            as reviewed, "" for none.

    Returns:
        The digest the operator's signature binds: the sha256 hex of the
        canonical {diff, sealed, files, rules, message, parent}, with view
        and upstream too when they are not "", so every digest signed
        before views existed stays as it was and no resolution view digest
        equals a full one or one that counted another upstream; "" for no
        diff.
    """
    return "" if diff is None else hashlib.sha256(canonical(bound_fields(diff, sealed_sha256, files_sha256, rules_sha256, message, parent, view, upstream))).hexdigest()


def bound_fields(diff: list[dict], sealed_sha256: str, files_sha256: str, rules_sha256: str, message: str, parent: str, view: str, upstream: str) -> dict:
    found = {"diff": diff, "files": files_sha256, "message": message, "parent": parent, "rules": rules_sha256, "sealed": sealed_sha256}
    return {**found, **({"view": view} if view else {}), **({"upstream": upstream} if upstream else {})}


def ask_digest(diff: list[dict] | None, parts: dict) -> str:
    """Args:
        diff: a commit ask's diff as bound_digest() takes it.
        parts: sealed_sha256, files_sha256, rules_sha256 and parent as
            bound_digest() takes them; branch, the branch a commit ask's
            granted commit lands on, without refs/heads/, "" for none; and
            message, the commit message approval.py tree-commit records for
            a commit whose command names a -F file, which the command does
            not hold, "" for one whose command holds its message, which
            keeps its digest as it was.

    Returns:
        The digest a commit ask's signed item binds: bound_digest() with
        that message, the canonical object holding the branch too when
        there is one (page SignItems.boundAsk()); "" for no diff.
    """
    if diff is None:
        return ""
    fields = bound_fields(diff, parts["sealed_sha256"], parts["files_sha256"], parts["rules_sha256"], parts["message"], parts["parent"], "", "")
    return hashlib.sha256(canonical({**fields, **({"branch": parts["branch"]} if parts["branch"] else {})})).hexdigest()


def raw_digest() -> str:
    """Returns:
        The digest the signed item of a raw ask binds, a Bash line the
        permission hook cannot verify (permission_hook.unapprovable()) that
        runs exactly as typed: the sha256 hex of the canonical {"raw": true},
        so its signed item never equals one of any other ask.
    """
    return hashlib.sha256(canonical({"raw": True})).hexdigest()


def review_digest(diff: list[dict] | None, sealed: dict, files: dict, salt: str, rules_sha256: str, message: str, parent: str, view: str, upstream: str) -> str:
    """Returns:
        bound_digest() of the whole triple staged_diff.tree_review() returns,
        the digest of the rules it masked with, the commit message, the
        parent, the view and the upstream.
    """
    return bound_digest(diff, part_digest(sealed, salt), part_digest(files, salt), rules_sha256, message, parent, view, upstream)


def review_item(review_id: str, repo: str, worktree: str, branch: str, tree: str, diff: str) -> dict:
    """Args:
        diff: review_digest() of the diff, sealed patches and whole files
            the hub serves for the review, so approval.py verify refuses a
            commit whose staged tree reviews to anything else.
    """
    return {"kind": "review", "id": review_id, "repo": repo, "worktree": worktree, "branch": branch, "tree": tree, "diff": diff}


def verified_reviews(command: str) -> list[str]:
    """Returns:
        The review ids the approval.py verify, commit or record steps of an operator command
        check, in order and each once: a commit row whose run needs them
        approved first.
    """
    return list(dict.fromkeys(step["review"] for step in VERIFY_STEP.finditer(command)))


def operator_item(task: str, command: str, directory: str) -> dict:
    return {"kind": "operator", "id": task, "command": command, "directory": directory}


def docker_row(command: object) -> bool:
    """Returns:
        Whether an operator command is a Docker job of requirement 282, its
        first word DOCKER_JOB: only the rootless runner under its own user
        claims it, and only its restart fails it.
    """
    return isinstance(command, str) and command.split(None, 1)[:1] == [DOCKER_JOB]


def match_item(card_id: str, payload: str) -> dict:
    """Args:
        card_id: the Match card of an operator command, operator:<task>.
        payload: the payload hash the card showed: command, directory and
            the state of every file the command names.
    """
    return {"kind": "match", "id": card_id, "hash": payload}


def cleanup_item(repository: str, branch: str, worktree: str, tip: str) -> dict:
    return {"kind": "cleanup", "repository": repository, "branch": branch, "worktree": worktree, "tip": tip}


def master_item(item_id: str, fingerprint: str) -> dict:
    """Args:
        item_id: the master cleanup plan's id of the item (requirement 198).
        fingerprint: its fingerprint in the plan the operator saw.
    """
    return {"kind": "master", "id": item_id, "fingerprint": fingerprint}


def dismiss_item(target: str, item_id: str, request: str, mark: str) -> dict:
    """Args:
        target: the inbox kind of the dismissed request.
        item_id: its id.
        request: its request kind as the operator saw it: open, expired,
            stale or failed.
        mark: the hub's digest of the command and hub job the request
            showed.

    Returns:
        The item a dismissal signs; the hub acts on it alone and no executor
        approves anything by it.
    """
    return {"kind": DISMISS_KIND, "target": target, "id": item_id, "request": request, "mark": mark}


def office_item(action: str, office: str, holder: str, session: str, work: str) -> dict:
    return {"kind": "office", "action": action, "office": office, "holder": holder, "session": session, "work": work}


def office_problem(order: object) -> str | None:
    """Args:
        order: {"action", "office", "holder", "session", "work"}: appoint
            gives a vacant office to the session, takeover hands the
            holder's office to the session, recall takes it from the
            holder; work is the claim's one-line --work.

    Returns:
        Why the order is malformed, or None.
    """
    if not isinstance(order, dict) or set(order) != set(OFFICE_KEYS) or not all(isinstance(order[name], str) for name in OFFICE_KEYS):
        return "an office order holds exactly action, office, holder, session and work as text"
    action, office, holder, session, work = (order[name] for name in OFFICE_KEYS)
    if action not in OFFICE_ACTIONS:
        return f"action must be one of {', '.join(OFFICE_ACTIONS)}"
    if not OFFICE.fullmatch(office):
        return "office must be chair, <dimension>/<line>, cluster/<slug> or work/<slug>"
    if not HOLDER.fullmatch(holder) or (action == "appoint") != (holder == ""):
        return "appoint names no holder, takeover and recall the current one"
    if action == "recall":
        return None if session == work == "" else "a recall names no successor and no work"
    if not SESSION.fullmatch(session) or session == holder:
        return "session must be the successor's session id, not the holder's"
    if not WORK.fullmatch(work):
        return "work must be one line of 1 to 300 characters"
    return None


def rule_request_item(request_id: str, kind: str, tool: str, pattern: str, scope: str, expires: int) -> dict:
    return {"kind": "rule-request", "id": request_id, "rule": kind, "tool": tool, "pattern": pattern, "scope": scope, "expires": expires}


def denial_item(subject: dict, channel: str, reason: str, to: str) -> dict:
    """Args:
        subject: the item an approval of it would sign.
        channel: the radio class that tells the requesting agent.
        reason: the operator's reason, possibly empty.
        to: the requesting agent's name for a direct channel, "*" for a
            class to all.

    Returns:
        The item a denial signs: its hash never equals the subject's, so no
        denial signature approves anything.
    """
    return {"kind": "deny", "subject": item_hash(subject), "channel": channel, "reason": reason, "to": to}


def message_item(to: str, cls: str, text: str, upload: str, voice: str, voice_sha256: str) -> dict:
    return {"kind": "message", "to": to, "class": cls, "text": text, "upload": upload, "voice": voice, "voice_sha256": voice_sha256}


def choice_question(question: str) -> str:
    return " ".join(question.split())[:QUESTION_SHOWN]


def choice_text(decision_id: str, question: str, label: str) -> str:
    return f"Choice for decision {decision_id} ({choice_question(question)}): {label}"


def cloud_question(question: dict) -> str:
    """Args:
        question: {text, way} of an open question of a cloud agent.

    Returns:
        The words of its card, which the answer repeats.
    """
    return f"{question['text']} It went on meanwhile: {question['way']}" if question["way"] else question["text"]


def pictures_shown(pictures: list[dict]) -> dict:
    """Args:
        pictures: what a decision's card keeps of its pictures (483), each
            with n, option, text and sha256.

    Returns:
        What documents_digest() takes of them beside the documents: per
        picture the option it stands at, its text and its sha256.
    """
    return {f"picture:{one['n']}": {key: one[key] for key in ("option", "text", "sha256")} for one in pictures}


def documents_digest(documents: dict) -> str:
    """Args:
        documents: a decision's documents as the hub stores them, path to
            {old, new} (210), and pictures_shown() of its pictures, {} for
            none.

    Returns:
        The sha256 hex of their canonical JSON, "" for none.
    """
    return hashlib.sha256(canonical(documents)).hexdigest() if documents else ""


def choice_item(to: str, decision_id: str, question: str, label: str, documents: str) -> dict:
    """Args:
        to: the asking agent the answer is posted to.
        documents: documents_digest() of the decision's documents, "" for
            none, which keeps the item of a decision without documents.

    Returns:
        The post that a pick of the option label of the decision decision_id
        signs, its question on one line and cut at QUESTION_SHOWN.
    """
    item = message_item(to, CHOICE_CLASS, choice_text(decision_id, question, label), "", "", "")
    return {**item, "documents": documents} if documents else item


def board_item(action: str, agents: list[str]) -> dict:
    """Args:
        action: the board action.
        agents: the session ids a night action is limited to, sorted; empty
            for every agent, which keeps the item of a board action without
            agents unchanged; for the action order every agent's name, the
            first in rank first.

    Returns:
        The item the operator's passkey signs.
    """
    return {"kind": "board", "action": action, **({"agents": agents} if agents else {})}


def stream_item(origins: list[str], urls: list[str]) -> dict:
    return {"kind": "streams", "origins": origins, "urls": urls}


def threshold_item(threshold: int) -> dict:
    return {"kind": "speech-threshold", "threshold": threshold}


def popups_item(popups: dict) -> dict:
    return {"kind": "popups", "popups": popups}


def sso_item(sso: dict) -> dict:
    return {"kind": "sso", "sso": sso}


def routing_item(routing: dict) -> dict:
    return {"kind": "routing", "routing": routing}


def wip_item(wip: dict) -> dict:
    return {"kind": "wip", "wip": wip}


def never_item(never: list[str]) -> dict:
    return {"kind": "never-diff", "never": never}


def pages_item(pages: dict) -> dict:
    return {"kind": "card-pages", "pages": pages}


def limits_item(limits: dict) -> dict:
    return {"kind": "limits", "limits": limits}


def task_item(task: str, argv: list[str]) -> dict:
    return {"kind": "task", "id": task, "argv": argv}


def board_flags(task: str, flags: list[str]) -> bool:
    if flags == ["--unpin"]:
        return True
    if len(flags) != 2:
        return False
    flag, value = flags
    if flag in (REF_ADD, REF_DROP):
        return bool(TASK_REF.fullmatch(value))
    if flag == "--prio":
        return bool(PRIO.fullmatch(value))
    if flag == "--status":
        return value in STATUSES
    if flag == "--worker":
        return bool(WORKER.fullmatch(value))
    linked = flag in ("--after", "--drop-after")
    return linked and value != task and bool(TASK.fullmatch(value)) and not value.startswith(COMMANDS)


def task_argv(task: object, argv: object) -> list[str]:
    """Args:
        task: the register task the change is for, a rasci.py slug outside
            operator/.
        argv: the rasci.py arguments, one of `set <task>` with exactly one
            of `--prio <1-999>`, `--unpin`, `--status <status>`,
            `--worker <name>` (one line of 1 to 64 characters, no leading
            dash or blank, no `;`; requirement 323),
            `--after <other>` or `--drop-after <other>` (other a register
            slug outside operator/), `--ref <ref>` or `--drop-ref <ref>`
            (ref a TASK_REF to a PR, issue or work package, requirement
            153), `estimate <task> Operator --value <fib>
            --complexity <fib>`, `estimate <task> Operator --value <fib>`
            (the operator's business value alone) or
            `estimate <task> Operator --drop`, or `keep <task>`, which sets
            the change time of an open task to now so it leaves the stale
            count and a pending prune keeps it.

    Returns:
        argv, the hub and the runner check it the same way.

    Raises:
        Refused for every other task or argv.
    """
    if not isinstance(task, str) or not TASK.fullmatch(task) or task.startswith(COMMANDS):
        raise Refused("the task is no register task slug outside operator/")
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise Refused("the argv is no list of texts")
    rest = argv[3:]
    valued = len(rest) in (2, 4) and rest[0] == "--value" and rest[1] in FIBONACCI
    estimated = valued and (len(rest) == 2 or (rest[2] == "--complexity" and rest[3] in FIBONACCI))
    if argv == ["keep", task] or (argv[:2] == ["set", task] and board_flags(task, argv[2:])) or (argv[:3] == ["estimate", task, ESTIMATOR] and (estimated or rest == ["--drop"])):
        return argv
    raise Refused("the argv is no task priority, status, worker, dependency, keep or WSJF estimate change of this task")


def gate_item(argv: list[str]) -> dict:
    return {"kind": "gate", "argv": argv}


def gate_argv(argv: object) -> list[str]:
    """Args:
        argv: the gates.py arguments, one of `rule set --repo R --branch B
            --action A --level L`, `rule drop --repo R --branch B --action A`,
            `parents add --repo R --branch B --parent P` (source operator) or
            `parents drop --repo R --branch B --parent P`; R an absolute path,
            B and P branch names, P not B.

    Returns:
        argv, the hub and the runner check it the same way.

    Raises:
        Refused for every other argv.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise Refused("the argv is no list of texts")
    head, values = argv[:2], dict(zip(argv[2::2], argv[3::2]))
    names = {("rule", "set"): ("--repo", "--branch", "--action", "--level"), ("rule", "drop"): ("--repo", "--branch", "--action"), ("parents", "add"): ("--repo", "--branch", "--parent"), ("parents", "drop"): ("--repo", "--branch", "--parent")}.get(tuple(head))
    if names is None or argv[2::2] != list(names) or len(argv) != 2 + 2 * len(names):
        raise Refused("the argv is no gates.py rule set|drop or parents add|drop of one branch")
    repo = values["--repo"]
    if not GATE_REPO.fullmatch(repo) or "/../" in f"{repo}/" or "/./" in f"{repo}/":
        raise Refused("the repository is no absolute path")
    branches = [values[name] for name in ("--branch", "--parent") if name in values]
    if not all(GATE_BRANCH.fullmatch(name) for name in branches) or len(set(branches)) != len(branches):
        raise Refused("the branch or parent is no branch name, or the branch is its own parent")
    if values.get("--action", GATE_ACTIONS[0]) not in GATE_ACTIONS or values.get("--level", GATE_LEVELS[0]) not in GATE_LEVELS:
        raise Refused(f"the action must be one of {', '.join(GATE_ACTIONS)} and the level one of {', '.join(GATE_LEVELS)}")
    return argv


def queue_item(argv: list[str]) -> dict:
    return {"kind": "queue", "argv": argv}


def several(ids: list[str], pattern: re.Pattern) -> bool:
    return 1 <= len(ids) <= QUEUE_IDS and len(set(ids)) == len(ids) and all(pattern.fullmatch(entry_id) for entry_id in ids)


def override_set(rest: list[str]) -> bool:
    """Args:
        rest: the arguments after `overrides set`: a scope OVERRIDE_SCOPE
            matches, then options of OVERRIDE_OPTIONS each with its value
            and at most once, at least one of OVERRIDE_VALUE_OPTIONS, and
            PERMANENT alone at most once, never beside --hours.

    Returns:
        Whether rest is such a `queue.py overrides set`.
    """
    if not rest or not OVERRIDE_SCOPE.fullmatch(rest[0]):
        return False
    seen: set[str] = set()
    words = iter(rest[1:])
    for word in words:
        if word in seen or (word != PERMANENT and word not in OVERRIDE_OPTIONS):
            return False
        seen.add(word)
        if word != PERMANENT and not OVERRIDE_OPTIONS[word].fullmatch(next(words, "")):
            return False
    return bool(seen & set(OVERRIDE_VALUE_OPTIONS)) and not {PERMANENT, "--hours"} <= seen


def priority_rule(rest: list[str], mode: bool) -> bool:
    """Args:
        rest: the arguments after `priority set` or `priority rm`
            (requirement 285): options of PRIORITY_SCOPES, each with a
            value its pattern matches and at most once, at least one of
            them, --subkind (the part after `<kind>/`) only beside --kind;
            MODE with a profile name PROFILE_MODE matches exactly for a
            set (requirement 285 decision 11; queue.py checks the profile
            exists).
        mode: whether rest belongs to a set.

    Returns:
        Whether rest is such a `queue.py priority set|rm`.
    """
    pairs = dict(zip(rest[::2], rest[1::2]))
    if len(rest) % 2 or len(pairs) != len(rest) // 2 or (MODE in pairs) != mode:
        return False
    scopes = set(pairs) - {MODE}
    if not scopes or not scopes <= set(PRIORITY_SCOPES) or ("--subkind" in scopes and "--kind" not in scopes):
        return False
    return all(PRIORITY_SCOPES[name].fullmatch(pairs[name]) for name in scopes) and bool(PROFILE_MODE.fullmatch(pairs.get(MODE, PRIORITY_MODES[0])))


def profile_change(rest: list[str]) -> bool:
    """Args:
        rest: the arguments after `priority profile` (requirement 285
            decision 11): `reset`; `rm <name>`; `set <name>` with every
            option of PROFILE_KNOBS once, each value its pattern matches,
            and optionally `--rename <name>`; names PROFILE_MODE matches.

    Returns:
        Whether rest is such a `queue.py priority profile` change.
    """
    if rest == ["reset"]:
        return True
    if len(rest) == 2 and rest[0] == "rm":
        return bool(PROFILE_MODE.fullmatch(rest[1]))
    if len(rest) < 2 or rest[0] != "set" or not PROFILE_MODE.fullmatch(rest[1]) or len(rest[2:]) % 2:
        return False
    pairs = dict(zip(rest[2::2], rest[3::2]))
    known = {**PROFILE_KNOBS, "--rename": PROFILE_MODE}
    return (len(pairs) == len(rest[2:]) // 2 and set(PROFILE_KNOBS) <= set(pairs) <= set(known)
            and all(known[name].fullmatch(value) for name, value in pairs.items()))


def started_ids(argv: list[str]) -> list[str]:
    """Returns:
        The ids of a `queue.py override <id>... [--mode <mode>]`: the
        arguments before a trailing MODE with a profile name PROFILE_MODE
        matches other than normal, else all of them.

    Raises:
        Refused for a MODE with another value.
    """
    if MODE not in argv:
        return argv[1:]
    if argv[-2:-1] != [MODE] or not PROFILE_MODE.fullmatch(argv[-1]) or argv[-1] == PRIORITY_MODES[-1]:
        raise Refused(f"queue.py override takes {MODE} <profile> last")
    return argv[1:-2]


def queue_argv(argv: object) -> list[str]:
    """Args:
        argv: the queue.py arguments: `override`, `jump` or `barrier` with 1 to QUEUE_IDS different ids QUEUE_ID
            matches (a barrier optionally ending in --lift, an override in MODE with one of START_MODES, requirement
            285); `priority set|rm` (priority_rule()); `move <id> --before <id>` with two different such ids
            (requirement 249); `cancel <id> --operator --reason <text>` with such an id and a reason of 1 to 300
            characters, none a control, line separator or bidirectional override, that starts with neither a dash nor
            a space and ends without a space; `overrides set <scope> ...` (override_set()); `overrides reset --all` or
            `overrides reset` with 1 to QUEUE_IDS different ids OVERRIDE_ID matches; or `config set <key> <value>`
            with a key of QUEUE_SETTINGS (`<section>.<name>`, a kind QUEUE_KIND matches for a section mapped to None)
            and a value QUEUE_VALUE matches, several such pairs all of load_limits.thermal (410), or a key of
            QUEUE_WORDS with a value its pattern matches (334, 335); `priority profile ...` (profile_change(), 285);
            `pause`, `pause --for <hours>` (QUEUE_VALUE) or `resume` (322).

    Returns:
        argv, the hub and the runner check it the same way; queue.py checks the values against the config and the
        queue itself.

    Raises:
        Refused for every other argv.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise Refused("the argv is no list of texts")
    if argv[:1] and argv[0] in QUEUE_VERBS:
        ids = argv[1:-1] if argv[0] == "barrier" and argv[-1:] == [LIFT] else started_ids(argv) if argv[0] == "override" else argv[1:]
        if several(ids, QUEUE_ID):
            return argv
        raise Refused(f"queue.py {argv[0]} takes 1 to {QUEUE_IDS} different queue ids")
    if argv in PAUSE_SHAPES or len(argv) == 3 and argv[:2] == ["pause", "--for"] and QUEUE_VALUE.fullmatch(argv[2]):
        return argv
    if argv[:2] == ["priority", "profile"]:
        if profile_change(argv[2:]):
            return argv
        raise Refused("queue.py priority profile takes reset, rm <name> or set <name> with --order, --admit, --others, --colour, --style and --width")
    if len(argv) == 4 and argv[:2] == ["config", "set"] and argv[2] in QUEUE_WORDS:
        if QUEUE_WORDS[argv[2]].fullmatch(argv[3]):
            return argv
        raise Refused(f"{argv[2]} takes no value {argv[3]!r}")
    if argv[:1] == ["priority"] and argv[1:2] and argv[1] in PRIORITY_VERBS:
        if priority_rule(argv[2:], PRIORITY_VERBS[argv[1]]):
            return argv
        raise Refused(f"queue.py priority {argv[1]} takes --agent, --kind or --subkind{' and --mode <profile>' if PRIORITY_VERBS[argv[1]] else ''}")
    if len(argv) == 4 and argv[0] == "move" and argv[2] == "--before" and QUEUE_ID.fullmatch(argv[1]) and QUEUE_ID.fullmatch(argv[3]) and argv[1] != argv[3]:
        return argv
    if argv[:2] == ["overrides", "set"] and override_set(argv[2:]):
        return argv
    if argv[:2] == ["overrides", "reset"] and (argv[2:] == ["--all"] or several(argv[2:], OVERRIDE_ID)):
        return argv
    if len(argv) == 5 and argv[0] == "cancel" and argv[2:4] == ["--operator", "--reason"] and QUEUE_ID.fullmatch(argv[1]) and re.fullmatch(r"(?![- ])[^\x00-\x1f\x7f-\x9f\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}\N{LEFT-TO-RIGHT EMBEDDING}-\N{RIGHT-TO-LEFT OVERRIDE}\N{LEFT-TO-RIGHT ISOLATE}-\N{POP DIRECTIONAL ISOLATE}]{1,300}(?<! )", argv[4]):
        return argv
    refused = config_refusal(argv)
    if refused is not None:
        raise Refused(refused)
    return argv


def config_refusal(argv: list[str]) -> str | None:
    """Returns:
        Why argv is no `config set` queue_argv() takes, None when it is one.
    """
    if len(argv) < 4 or len(argv) % 2 or argv[:2] != ["config", "set"] or not all(QUEUE_VALUE.fullmatch(value) for value in argv[3::2]):
        return "the argv is no queue.py override|jump|barrier <id>..., move <id> --before <id>, cancel <id> --operator --reason <text>, overrides set|reset, priority set|rm or config set <key> <value> with a plain number"
    return next((f"{key} is no queue setting the hub may change{' with others' * (len(argv) > 4)}" for key in argv[2::2] if not settable(key, len(argv) > 4)), None)


def settable(key: str, together: bool) -> bool:
    section, _, name = key.partition(".")
    names = QUEUE_SETTINGS.get(section, ())
    return bool(QUEUE_KIND.fullmatch(name) if names is None else name in names) and (not together or key.startswith("load_limits.thermal."))


def schedule_item(argv: list[str]) -> dict:
    return {"kind": "schedule", "argv": argv}


def timer_change(rest: list[str]) -> bool:
    if rest in SCHEDULE_SWITCHES:
        return True
    if len(rest) == 2 and rest[0] == "--calendar":
        return bool(SCHEDULE_CALENDAR.fullmatch(rest[1]))
    times = rest[1:]
    return rest[:1] == ["--at"] and 1 <= len(times) <= SCHEDULE_TIMES and len(set(times)) == len(times) and all(SCHEDULE_CLOCK.fullmatch(item) for item in times)


def task_file(path: str) -> bool:
    return bool(TASK_FILE.fullmatch(path)) and "/../" not in path and "/./" not in path and "//" not in path


def schedule_argv(argv: object) -> list[str]:
    """Args:
        argv: the schedules.py arguments of one foreign row: `timer <unit>` (a user timer SCHEDULE_UNIT matches,
            never a kvb-orchestrator- one) with exactly one of `--on`, `--off`, `--reset`, `--calendar <expr>`
            (SCHEDULE_CALENDAR) or `--at <HH:MM> ...` (1 to SCHEDULE_TIMES distinct times), or `cron <file> <id>` (an
            absolute .claude/scheduled_tasks.json, a TASK_ID) with `--cron <5 fields>` (CRON) or `--remove`.

    Returns:
        argv, the hub and the runner check it the same way; schedules.py validates the calendar with systemd-analyze
        and accepts only the task files it lists itself.

    Raises:
        Refused for every other argv.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise Refused("the argv is no list of texts")
    if len(argv) >= 3 and argv[0] == "timer" and SCHEDULE_UNIT.fullmatch(argv[1]) and timer_change(argv[2:]):
        return argv
    rest = argv[3:]
    if len(argv) >= 4 and argv[0] == "cron" and task_file(argv[1]) and TASK_ID.fullmatch(argv[2]) and (rest == ["--remove"] or (len(rest) == 2 and rest[0] == "--cron" and CRON.fullmatch(rest[1]))):
        return argv
    raise Refused("the argv is no schedules.py timer <unit> change or cron <file> <id> change of a foreign row")


class GithubItem(NamedTuple):
    """Args:
        action: one of GITHUB_ACTIONS.
        repo: owner/name of the repository.
        number: the PR or issue number.
        target: pr or issue.
        head: the PR head commit the card showed for GITHUB_HEADED, else "".
        base: the branch the card showed it goes into, likewise.
        body: the review, comment or reply text, "" where the action takes none.
        comments: the review comments {path, line, body} of GITHUB_REVIEWS,
            line 0 for a comment on the whole file; [] for every other action.
        labels: the labels of GITHUB_LABELLING, [] for every other action.
    """

    action: str
    repo: str
    number: int
    target: str
    head: str
    base: str
    body: str
    comments: list[dict]
    labels: list[str]


def github_item(item: GithubItem) -> dict:
    """Returns:
        The item the operator's passkey signs for one GitHub write.
    """
    return {"kind": GITHUB_KIND, **item._asdict()}


def github_comment_problem(comment: object) -> str | None:
    if not isinstance(comment, dict) or set(comment) != {"path", "line", "body"}:
        return "a review comment holds exactly path, line and body"
    path, line, body = comment["path"], comment["line"], comment["body"]
    if not isinstance(path, str) or not GITHUB_PATH.fullmatch(path):
        return "a review comment names a relative file path of 1 to 300 characters without .."
    if isinstance(line, bool) or not isinstance(line, int) or not 0 <= line <= GITHUB_LINE_LIMIT:
        return f"a review comment's line is a whole number from 0 (the whole file) to {GITHUB_LINE_LIMIT}"
    if not isinstance(body, str) or not body.strip() or len(body) > GITHUB_BODY_LIMIT:
        return f"a review comment's body is text of 1 to {GITHUB_BODY_LIMIT} characters"
    return None


def github_shape_problem(item: dict) -> str | None:
    action, target, number, head, base = item["action"], item["target"], item["number"], item["head"], item["base"]
    if not isinstance(action, str) or action not in GITHUB_ACTIONS or target not in GITHUB_ACTIONS[action]:
        return f"action must be one of {', '.join(GITHUB_ACTIONS)}, and approve, request_changes and merge take a pr"
    if not isinstance(item["repo"], str) or not GITHUB_REPO.fullmatch(item["repo"]):
        return "repo must be owner/name of a GitHub repository"
    if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= GITHUB_NUMBER_LIMIT:
        return "number must be the whole number of the PR or issue"
    headed = action in GITHUB_HEADED
    if not isinstance(head, str) or (headed and not GITHUB_HEAD.fullmatch(head)) or (not headed and head):
        return "head must be the 40-hex PR head the card showed for approve, request_changes and merge, else empty"
    if not isinstance(base, str) or (headed and not GITHUB_BASE.fullmatch(base)) or (not headed and base):
        return "base must be the branch the card showed for approve, request_changes and merge, else empty"
    return None


def github_text_problem(item: dict) -> str | None:
    action, body, comments, labels = item["action"], item["body"], item["comments"], item["labels"]
    if not isinstance(body, str) or len(body) > GITHUB_BODY_LIMIT:
        return f"body must be text of at most {GITHUB_BODY_LIMIT} characters"
    if action in GITHUB_BODIED and not body.strip():
        return f"{action} needs a body"
    if body and action not in (*GITHUB_REVIEWS, "comment"):
        return f"{action} takes no body"
    if not isinstance(comments, list) or len(comments) > GITHUB_COMMENTS_LIMIT or (comments and action not in GITHUB_REVIEWS):
        return f"comments must list at most {GITHUB_COMMENTS_LIMIT} review comments, only on approve or request_changes"
    problem = next(filter(None, map(github_comment_problem, comments)), None)
    if problem:
        return problem
    shaped = isinstance(labels, list) and all(isinstance(label, str) and GITHUB_LABEL.fullmatch(label) for label in labels) and len(set(labels)) == len(labels)
    if not shaped or (action in GITHUB_LABELLING) != bool(labels) or len(labels) > GITHUB_LABELS_LIMIT:
        return f"labels must list 1 to {GITHUB_LABELS_LIMIT} distinct label names without a comma or a slash, neither . nor .., for label_add and label_remove, none for every other action"
    return None


def github_problem(item: object) -> str | None:
    """Args:
        item: a github_item() as the page or the hub relayed it.

    Returns:
        Why the item is malformed, or None; the hub and the host runner
        check it the same way before either acts on it.
    """
    if not isinstance(item, dict) or set(item) != set(GITHUB_KEYS) or item.get("kind") != GITHUB_KIND:
        return f"a GitHub action holds exactly {', '.join(GITHUB_KEYS)} with kind {GITHUB_KIND}"
    return github_shape_problem(item) or github_text_problem(item) or encoding_problem(item, "github") or hidden_problem(item, "github")


def cloud_item(action: str, targets: list[dict], text: str, order_id: str) -> dict:
    """Args:
        action: one of CLOUD_ACTIONS.
        targets: the cloud agents it goes to, each {repo, number, topic} of
            its pull request; a stop or go may name none.
        text: what a say or a handover tells them, "" for a stop or go.
        order_id: 16 hex digits of the page's own, one per order.

    Returns:
        The item the operator's passkey signs for one order to cloud agents.
    """
    return {"kind": CLOUD_KIND, "action": action, "targets": targets, "text": text, "id": order_id}


def cloud_long(text: str) -> bool:
    """Returns:
        Whether text, as cloudsend writes it with every comment start escaped,
        leaves no room for the head of a comment of GITHUB_BODY_LIMIT.
    """
    return len(text.replace("<!--", "&lt;!--")) > CLOUD_TEXT_LIMIT


def cloud_target_problem(target: object) -> str | None:
    if not isinstance(target, dict) or set(target) != set(CLOUD_TARGET_KEYS):
        return f"a target holds exactly {', '.join(CLOUD_TARGET_KEYS)}"
    repo, number, topic = target["repo"], target["number"], target["topic"]
    if not isinstance(repo, str) or not GITHUB_REPO.fullmatch(repo):
        return "repo must be owner/name of a GitHub repository"
    if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= GITHUB_NUMBER_LIMIT:
        return "number must be the whole number of the pull request"
    return None if isinstance(topic, str) and CLOUD_TOPIC.fullmatch(topic) else "topic must be the plain name of a cloud agent"


def cloud_problem(item: object) -> str | None:
    """Args:
        item: a cloud_item() as the page or the hub relayed it.

    Returns:
        Why the item is malformed, or None; the hub and the host runner
        check it the same way before either acts on it.
    """
    if not isinstance(item, dict) or set(item) != set(CLOUD_KEYS) or item["kind"] != CLOUD_KIND:
        return f"an order to cloud agents holds exactly {', '.join(CLOUD_KEYS)} with kind {CLOUD_KIND}"
    action, targets, text = item["action"], item["targets"], item["text"]
    if action not in CLOUD_ACTIONS or not isinstance(item["id"], str) or not ID.fullmatch(item["id"]):
        return f"action must be one of {', '.join(CLOUD_ACTIONS)} and id 16 hex digits"
    if not isinstance(targets, list) or len(targets) > CLOUD_TARGETS_LIMIT or (not targets and action not in CLOUD_SWITCHES):
        return f"targets must list 1 to {CLOUD_TARGETS_LIMIT} cloud agents; only a stop or go may name none"
    problem = next(filter(None, map(cloud_target_problem, targets)), None)
    if problem:
        return problem
    if len({(target["repo"].lower(), target["number"]) for target in targets}) != len(targets):
        return "targets must be distinct"
    if not isinstance(text, str) or cloud_long(text) or (action == "say" and not text.strip()) or (text and action in CLOUD_SWITCHES):
        return f"text holds at most {CLOUD_TEXT_LIMIT} characters; a say needs one and a stop or go takes none"
    return encoding_problem(text, "text") or hidden_problem(text, "text")


def cloud_sender_problem(sender: object) -> str | None:
    """Args:
        sender: the bound name of the agent on this laptop that speaks.

    Returns:
        Why no comment may carry the name: it reads as Operator or Hub, whose
        words only a signature or the hub itself sends, also behind accents,
        digits and signs, holds letters of another alphabet or ends with a
        dot; None for any other name.
    """
    if not isinstance(sender, str) or not HOLDER.fullmatch(sender) or not sender.strip():
        return "sender must be one line of 1 to 200 characters"
    plain = unicodedata.normalize("NFKD", sender.casefold())
    read = ["".join(filter(str.isalpha, text)) for text in (plain, plain.translate(LOOKALIKES))]
    if not all(map(str.isascii, read)) or any("operator" in text or text == "hub" for text in read) or plain.rstrip().endswith("."):
        return "sender must be an agent's own name in Latin letters without a dot at its end, never Operator or Hub"
    return hidden_problem(sender, "sender")


def cloud_message_problem(message: object) -> str | None:
    """Args:
        message: {sender, repo, number, topic, kind, text, answers}, what a
            bound agent on this laptop tells a cloud agent without a
            signature: kind say, answer with the id of the question, or
            takeover with the last commit it took from the draft.

    Returns:
        Why the message is malformed, or None; the hub and the host runner
        check it the same way.
    """
    if not isinstance(message, dict) or set(message) != set(CLOUD_MESSAGE_KEYS):
        return f"a message to a cloud agent holds exactly {', '.join(CLOUD_MESSAGE_KEYS)}"
    kind, text, answers = message["kind"], message["text"], message["answers"]
    problem = cloud_sender_problem(message["sender"]) or cloud_target_problem({key: message[key] for key in CLOUD_TARGET_KEYS})
    if problem:
        return problem
    named = any(kind == word and isinstance(answers, str) and form.fullmatch(answers) for word, form in CLOUD_NAMED.items())
    if not (kind == "say" and answers is None) and not named:
        return "kind must be say without answers, answer with the id of the question, or takeover with the 40 digits of the last commit you took"
    if not isinstance(text, str) or not text.strip() or cloud_long(text):
        return f"text must hold 1 to {CLOUD_TEXT_LIMIT} characters"
    return encoding_problem(text, "text") or hidden_problem(text, "text")


def encoding_problem(value: object, name: str) -> str | None:
    """Returns:
        Why the first text of value, an object's texts named by their keys,
        is no UTF-8 text: a lone surrogate, which a JSON escape can carry but
        neither GitHub nor the audit log can encode; None when every text
        encodes.
    """
    if isinstance(value, dict):
        return next(filter(None, (encoding_problem(child, str(key)) for key, child in value.items())), None)
    if isinstance(value, list):
        return next(filter(None, (encoding_problem(child, name) for child in value)), None)
    found = SURROGATE.search(value) if isinstance(value, str) else None
    return None if found is None else f"{name} must be UTF-8 text without a lone surrogate such as U+{ord(found.group()):04X}"


def github_checked(item: object) -> dict:
    """Raises:
        Refused with github_problem() for a malformed item.
    """
    problem = github_problem(item)
    if problem:
        raise Refused(problem)
    return item


def approval_payload(hashes: list[str], nonce: str, expires: int) -> dict:
    return {"v": VERSION, "kind": "approve", "items": sorted(set(hashes)), "nonce": nonce, "expires": expires}


def rule_payload(rule_id: str, kinds: list[str], tool: str, pattern: str, scope: str, expires: int) -> dict:
    return {"v": VERSION, "kind": "rule", "id": rule_id, "kinds": kinds, "tool": tool, "pattern": pattern, "scope": scope, "expires": expires}


def targeted(rule: dict, agents: list[str]) -> dict:
    """Args:
        rule: a rule_payload().
        agents: [ALL_AGENTS], or the sorted session ids of one agent or of a
            named group, resolved when the operator signs.

    Returns:
        The rule payload limited to those agents.
    """
    return {**rule, TARGET: agents}


def regex_rule(rule: dict) -> dict:
    """Args:
        rule: a rule_payload() of kind ask.

    Returns:
        The rule payload whose pattern is a regex that must match the whole
        command. A payload without SYNTAX keeps its glob, so every rule
        signed before regex rules existed verifies unchanged.
    """
    return {**rule, SYNTAX: REGEX}


def env_problem(env: object) -> str | None:
    """Returns:
        Why env is no ENV of an ask rule, or None: 1 to ENV_LIMIT variables
        env_value_problem() accepts, each an ENV_NAME with a value glob of at
        most ENV_VALUE_LIMIT characters that hidden_problem() accepts.
    """
    if not isinstance(env, dict) or not 1 <= len(env) <= ENV_LIMIT:
        return f"env must map 1 to {ENV_LIMIT} variable names to value globs"
    for name, value in env.items():
        if not ENV_NAME.fullmatch(name) or not isinstance(value, str) or len(value) > ENV_VALUE_LIMIT:
            return f"env must map names like LANG to a value glob of at most {ENV_VALUE_LIMIT} characters"
        if problem := env_value_problem(name, value):
            return f"{name}: {problem}"
    return hidden_problem(list(env.values()), ENV)


def regex_problem(pattern: object) -> str | None:
    """Returns:
        Why pattern lies outside the safe subset a regex rule takes, or
        None: one to REGEX_LIMIT characters that compile, without a
        backreference or a lookaround.
    """
    if not isinstance(pattern, str) or not pattern:
        return "the regex is empty"
    if len(pattern) > REGEX_LIMIT:
        return f"the regex has {len(pattern)} characters, at most {REGEX_LIMIT} are allowed"
    for part in REGEX_PARTS.finditer(pattern):
        if (part["escaped"] and part["escaped"] in REFERENCES) or part["group"] in ("(?P=", "(?("):
            return f"a backreference is not allowed: {part.group()}"
        if part["group"] in LOOKAROUNDS:
            return f"a lookaround is not allowed: {part.group()}"
    try:
        re.compile(pattern)
    except re.error as error:
        return f"the regex does not compile: {error}"
    if backtracks(re._parser.parse(pattern)):
        return "a repeated group holding another repeat or an alternation is not allowed: it can backtrack without end"
    return None


def backtracks(items: object, repeated: bool = False) -> bool:
    """Args:
        items: a parsed regex (re._parser.parse()) or one of its subpatterns.
        repeated: whether items sit inside a repeat that can match more than once.

    Returns:
        Whether a repeat that can match more than once holds any other repeat
        (an optional one too) or an alternation, the shapes that backtrack
        exponentially.
    """
    for op, value in items:
        if op in REPEATS:
            if repeated:
                return True
            if value[1] > 1 and separated(unwrapped(value[2])):
                continue
            if backtracks(value[2], value[1] > 1):
                return True
        elif op is re._constants.BRANCH:
            if repeated or any(backtracks(branch, repeated) for branch in value[1]):
                return True
        elif (op is re._constants.SUBPATTERN and backtracks(value[3], repeated)) or (op is re._constants.ATOMIC_GROUP and backtracks(value, repeated)):
            return True
    return False


def unwrapped(items: object) -> object:
    while len(items) == 1 and items[0][0] is re._constants.SUBPATTERN:
        items = items[0][1][3]
    return items


def separated(body: object) -> bool:
    """Args:
        body: the parsed body of a repeat that can match more than once.

    Returns:
        Whether it starts with a literal separator that none of its inner
        repeats (each over one character class) can match, like the path
        segments `(?:/[\\w-][\\w.-]*)+`: every pass then splits one way only.
    """
    if not body or body[0][0] is not re._constants.LITERAL:
        return False
    char = chr(body[0][1])
    flat = all(op in REPEATS or op in (re._constants.LITERAL, re._constants.NOT_LITERAL, re._constants.IN) for op, _ in body[1:])
    inner = [value for op, value in body[1:] if op in REPEATS]
    return flat and all(len(value[2]) == 1 and not class_matches(value[2][0], char) for value in inner)


def class_matches(item: tuple, char: str) -> bool:
    """Returns:
        Whether the one-character item (literal, not-literal or class) can
        match char; any other item counts as matching.
    """
    op, value = item
    if op is re._constants.LITERAL:
        return chr(value) == char
    if op is re._constants.NOT_LITERAL:
        return chr(value) != char
    if op is not re._constants.IN:
        return True
    negate = any(part is re._constants.NEGATE for part, _ in value)
    hit = any(set_matches(part, entry, char) for part, entry in value if part is not re._constants.NEGATE)
    return hit != negate


def set_matches(op: object, value: object, char: str) -> bool:
    if op is re._constants.LITERAL:
        return chr(value) == char
    if op is re._constants.RANGE:
        return value[0] <= ord(char) <= value[1]
    if op is re._constants.CATEGORY and value in CATEGORIES:
        return CATEGORIES[value](char)
    return True


@functools.lru_cache(maxsize=REGEX_CACHE)
def safe_regex(pattern: str) -> re.Pattern | None:
    return None if regex_problem(pattern) else re.compile(pattern)


def command_allowed(rule: dict, command: str) -> bool:
    """Args:
        rule: an ask rule payload or record; SYNTAX regex makes its pattern,
            as hub_limits.tightened() writes it, a safe_regex() that must
            match the whole command, else it is a glob.
        command: the command of the ask.
    """
    if rule.get(SYNTAX) == REGEX:
        compiled = safe_regex(hub_limits.tightened(rule["pattern"]))
        return compiled is not None and compiled.fullmatch(command) is not None
    return fnmatch.fnmatchcase(command, rule["pattern"])


def enable_item(rule: dict) -> dict:
    """Args:
        rule: the signed payload of a stored rule.

    Returns:
        The item a fresh approval lists to turn exactly that rule on again.
    """
    return {"kind": "enable", "rule": rule}


def agents_problem(agents: object) -> str | None:
    """Returns:
        Why agents is neither [ALL_AGENTS] nor 1 to AGENT_LIMIT sorted,
        distinct session ids, or None.
    """
    if agents == [ALL_AGENTS]:
        return None
    if not isinstance(agents, list) or not 1 <= len(agents) <= AGENT_LIMIT or not all(isinstance(agent, str) and SESSION.fullmatch(agent) for agent in agents):
        return f'agents must be ["{ALL_AGENTS}"] or 1 to {AGENT_LIMIT} session ids'
    return None if agents == sorted(set(agents)) else "agents must be sorted and distinct"


def checked_target(rule: dict) -> None:
    """Raises:
        Refused when the rule carries agents that agents_problem() refuses.
    """
    problem = agents_problem(rule[TARGET]) if TARGET in rule else None
    if problem:
        raise Refused(f"the rule names no target: {problem}")


def item_sessions(item: dict) -> set[str]:
    """Returns:
        The session an ask comes from; empty for every other item, which
        names none.
    """
    return {item["session"]} if item["kind"] == "ask" else set()


def reaches(rule: dict, sessions: set[str]) -> bool:
    """Args:
        rule: a checked rule payload.
        sessions: the sessions the item comes from; empty when the item names
            none, which only a rule for every agent reaches.

    Returns:
        True when the rule carries no agents or [ALL_AGENTS], or names one of
        the sessions.
    """
    return TARGET not in rule or rule[TARGET] == [ALL_AGENTS] or bool(sessions & set(rule[TARGET]))


def settings_item(file: str, base: str, changes: list[dict]) -> dict:
    return {"kind": "settings", "file": file, "base": base, "changes": changes}


def presented(text: str, index: int) -> bool:
    """Returns:
        True when text[index] is a variation selector of PRESENTATION right
        after a code point of EMOJI_BASES, a standardized emoji variation
        sequence such as the stopwatch of the score block that every prompt
        draws as the symbol itself; page-reveal.js skips the same pairs.
    """
    return text[index] in PRESENTATION and index > 0 and ord(text[index - 1]) in EMOJI_BASES


CUSTOM = re.compile(r"customField[1-9][0-9]{0,5}")


def hidden_char(text: str, name: str) -> str | None:
    """Returns:
        The first character of text that unseen() names, a tab or a line
        break only outside FREE_TEXT and customField<n>, no presented() one;
        None when there is none.
    """
    allowed = BREAKS if name in FREE_TEXT or CUSTOM.fullmatch(name) else ""
    return next((char for index, char in enumerate(text) if unseen(char) and char not in allowed and not presented(text, index)), None)


def removal(value: dict) -> bool:
    return set(value) == set(CHANGE_KEYS) and value["op"] == "remove" and value["list"] in SETTINGS_LISTS


def hidden_problem(value: object, name: str) -> str | None:
    """Args:
        value: a text, or an object or list of them, that reaches a signed
            payload or the approval prompt; an object's texts are named by
            their keys. Only the entry of a settings change of op remove is
            exempt: removing an allow entry narrows access, but removing a
            deny, ask or denyRead entry widens it, and that is safe only
            because the writer removes exactly the signed text and the page
            marks every character unseen() names.
        name: the field a text sits in.

    Returns:
        Why the first text holding a character unseen() names (a bidi
        control, a zero-width character, a carriage return, a no-break space,
        a Hangul filler) is refused, since the prompt would show other text
        than what is signed; None when no text holds one.
    """
    if isinstance(value, dict):
        named = {key: child for key, child in value.items() if not (key == "entry" and removal(value))}
        return next(filter(None, (hidden_problem(child, str(key)) for key, child in named.items())), None)
    if isinstance(value, list):
        return next(filter(None, (hidden_problem(child, name) for child in value)), None)
    hidden = hidden_char(value, name) if isinstance(value, str) else None
    return None if hidden is None else f"{name} must hold no invisible, format, control or look-alike character such as U+{ord(hidden):04X}, which shows other text than what is signed"


def settings_file_problem(file: object) -> str | None:
    if not isinstance(file, str) or not SETTINGS_PATH.fullmatch(file) or not file.endswith(SETTINGS_FILE):
        return f"file must be the absolute path of a {SETTINGS_FILE.lstrip('/')}"
    if any(part in f"{file}/" for part in ("/../", "/./", "//")):
        return "file must name no . or .. and no empty part"
    return hidden_problem(file, "file")


def change_problem(change: object) -> str | None:
    if not isinstance(change, dict) or set(change) != set(CHANGE_KEYS) or not all(isinstance(change[name], str) for name in CHANGE_KEYS):
        return "a change holds exactly list, op and entry as text"
    lists = (*SETTINGS_LISTS, *CAPABILITIES)
    if change["list"] not in lists or change["op"] not in SETTINGS_OPS:
        return f"list must be one of {', '.join(lists)} and op one of {', '.join(SETTINGS_OPS)}"
    if change["list"] in CAPABILITIES:
        return None if CAPABILITIES[change["list"]].fullmatch(change["entry"]) else f"entry is no valid {change['list']} name"
    return hidden_problem(change, "change") if ENTRY.fullmatch(change["entry"]) else "entry must be one line of 1 to 500 characters"


def settings_problem(item: object) -> str | None:
    """Args:
        item: {"file", "base", "changes"}: file the absolute path of a
            .claude/settings.json, base the sha256 of its bytes or "" while it
            is missing, changes 1 to CHANGE_LIMIT {"list", "op", "entry"},
            each list and entry once.

    Returns:
        Why the item is malformed, or None; the hub and the writer check it
        the same way.
    """
    if not isinstance(item, dict) or set(item) != set(SETTINGS_KEYS):
        return "a settings change holds exactly file, base and changes"
    if not isinstance(item["base"], str) or not (item["base"] == "" or HASH.fullmatch(item["base"])):
        return "base must be the sha256 of the file, or empty for a missing file"
    return settings_file_problem(item["file"]) or changes_problem(item["changes"])


def changes_problem(changes: object) -> str | None:
    if not isinstance(changes, list) or not 1 <= len(changes) <= CHANGE_LIMIT:
        return f"changes must list 1 to {CHANGE_LIMIT} changes"
    problem = next(filter(None, map(change_problem, changes)), None)
    if problem:
        return problem
    pairs = {(change["list"], change["entry"]) for change in changes}
    return None if len(pairs) == len(changes) else "each list and entry is changed once"


def settings_view(settings: dict) -> dict:
    """Returns:
        The only part of a settings object the Orchestrator receives:
        the permissions and sandbox sections, the deniedMcpServers rules that
        name a server and nothing else, the enabledPlugins entries of a
        PLUGIN_ID and the SWITCHES. A capability key of the wrong type and a
        plugin or switch value that is no boolean show as null, so the hub
        refuses a change to it as switch_capability() refuses it in the file.
    """
    view = {name: settings[name] for name in SETTINGS_SECTIONS if isinstance(settings.get(name), dict)}
    if "deniedMcpServers" in settings:
        view["deniedMcpServers"] = denied_view(settings["deniedMcpServers"])
    if "enabledPlugins" in settings:
        view["enabledPlugins"] = plugins_view(settings["enabledPlugins"])
    return view | {name: settings[name] if isinstance(settings[name], bool) else None for name in SWITCHES if name in settings}


ASK_HOOK = "kvb-orchestrator/client/permission_hook.py"


def ask_hook(settings: dict) -> bool:
    """Returns:
        Whether the settings register the Orchestrator's PermissionRequest
        hook for every tool: an entry with matcher "*" whose hook command
        runs ASK_HOOK, as `orchestrator.sh check` tests it.
    """
    hooks = settings.get("hooks")
    entries = hooks.get("PermissionRequest") if isinstance(hooks, dict) else None
    if not isinstance(entries, list):
        return False
    return any(
        isinstance(entry, dict) and entry.get("matcher") == "*" and isinstance(entry.get("hooks"), list)
        and any(isinstance(hook, dict) and ASK_HOOK in str(hook.get("command", "")) for hook in entry["hooks"])
        for entry in entries
    )


def denied_view(denied: object) -> list[dict] | None:
    if not isinstance(denied, list):
        return None
    return [rule for rule in denied if isinstance(rule, dict) and list(rule) == ["serverName"] and isinstance(rule["serverName"], str) and MCP_NAME.fullmatch(rule["serverName"])]


def plugins_view(plugins: object) -> dict | None:
    if not isinstance(plugins, dict):
        return None
    return {name: on if isinstance(on, bool) else None for name, on in plugins.items() if PLUGIN_ID.fullmatch(name)}


def names_of(found: object, pattern: re.Pattern) -> list[str]:
    """Returns:
        The texts among found (a list, or a dict's keys) that pattern fully
        matches, sorted and each once; anything else is dropped.
    """
    return sorted({name for name in found if isinstance(name, str) and pattern.fullmatch(name)}) if isinstance(found, (list, dict)) else []


def plain_problem(value: object, depth: int) -> str | None:
    """Args:
        value: a parsed JSON value.
        depth: how many objects and lists hold it.

    Returns:
        Why value is unsafe to copy or write, a lone surrogate in any text or
        more than DEPTH_LIMIT levels, or None.
    """
    if isinstance(value, str):
        return "the file holds a lone surrogate" if SURROGATE.search(value) else None
    if not isinstance(value, (dict, list)):
        return None
    if depth >= DEPTH_LIMIT:
        return f"the file nests deeper than {DEPTH_LIMIT} levels"
    children = [*value, *value.values()] if isinstance(value, dict) else value
    return next(filter(None, (plain_problem(child, depth + 1) for child in children)), None)


def plain_copy(settings: dict) -> dict:
    """Raises:
        Refused for settings plain_problem() refuses, before deepcopy could
        recurse into them.
    """
    problem = plain_problem(settings, 0)
    if problem:
        raise Refused(problem)
    return copy.deepcopy(settings)


def apply_changes(settings: dict, changes: list[dict]) -> dict:
    """Args:
        settings: the parsed settings object.
        changes: changes settings_problem() accepts.

    Returns:
        A copy of settings with each change applied in order and every other
        key kept.

    Raises:
        Refused when settings nest deeper than DEPTH_LIMIT or hold a lone
        surrogate, an object on a list's path is no object, a list holds
        anything but text, an added entry is listed already or a removed one
        is not.
    """
    result = plain_copy(settings)
    for change in changes:
        if change["list"] in CAPABILITIES:
            switch_capability(result, change["list"], change["entry"], change["op"] == "add")
        else:
            change_list(result, change)
    return result


def change_list(settings: dict, change: dict) -> None:
    *path, leaf = change["list"].split(".")
    node = settings
    for name in path:
        node = node.setdefault(name, {})
        if not isinstance(node, dict):
            raise Refused(f"{name} is no object")
    entries = node.setdefault(leaf, [])
    if not isinstance(entries, list) or not all(isinstance(entry, str) for entry in entries):
        raise Refused(f"{change['list']} is no list of texts")
    listed = change["entry"] in entries
    if listed == (change["op"] == "add"):
        raise Refused(f"{change['list']} {'lists' if listed else 'does not list'} {change['entry']}")
    if listed:
        entries.remove(change["entry"])
    else:
        entries.append(change["entry"])


def switch_capability(settings: dict, name: str, entry: str, add: bool) -> None:
    """Args:
        settings: the settings copy, changed in place.
        name: a CAPABILITIES key; add lists entry in it: a deniedMcpServers
            rule {"serverName": entry} blocks the server before it loads, an
            enabledPlugins entry turns true, a switch drops its false and
            falls back to its default, on.
        entry: the server name, plugin id or switch.
        add: True for op add, False for op remove.

    Raises:
        Refused when the key or entry holds the wrong type or entry is in
        the state already; removing a blocked server drops every copy of its
        rule.
    """
    if name == "switches":
        switch_feature(settings, entry, add)
        return
    blocked = name == "deniedMcpServers"
    held = settings.setdefault(name, [] if blocked else {})
    if not isinstance(held, list if blocked else dict):
        raise Refused(f"{name} holds the wrong type")
    (block_server if blocked else switch_plugin)(held, entry, add)


def switch_feature(settings: dict, entry: str, add: bool) -> None:
    held = entry in settings
    if held and not isinstance(settings[entry], bool):
        raise Refused(f"{entry} holds the wrong type")
    if (not held or settings[entry]) == add:
        raise Refused(f"{entry} is {'on' if add else 'off'} already")
    if add:
        del settings[entry]
    else:
        settings[entry] = False


def switch_plugin(held: dict, entry: str, add: bool) -> None:
    enabled = held.get(entry, False)
    if not isinstance(enabled, bool):
        raise Refused(f"{entry} holds the wrong type")
    if enabled == add:
        raise Refused(f"{entry} is {'enabled' if add else 'disabled'} already")
    held[entry] = add


def block_server(held: list, entry: str, add: bool) -> None:
    rule = {"serverName": entry}
    if (rule in held) == add:
        raise Refused(f"{entry} is {'blocked' if add else 'not blocked'} already")
    if add:
        held.append(rule)
    else:
        held[:] = [kept for kept in held if kept != rule]


def warnings(command: str) -> list[str]:
    return [label for label, pattern in WARNINGS if pattern.search(command)]


def expiry(value: object, now: float, cap: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise Refused("the expiry is no whole number of epoch seconds")
    if value <= now:
        raise Refused(EXPIRED)
    if value > now + cap:
        raise Refused("the expiry lies too far ahead")
    return value


def review_like(item: dict) -> bool:
    """Returns:
        True for a review, for its commit row, whose command runs approval.py
        verify or commit, and for the match item of a card without a payload.
    """
    if item.get("kind") == "review" or (item.get("kind") == "match" and item.get("hash") == ""):
        return True
    return item.get("kind") == "operator" and isinstance(item.get("command"), str) and VERIFY_STEP.search(item["command"]) is not None


def lifetime(items: list[dict]) -> int:
    """Returns:
        How long an approval of items may live: REVIEW_LIFETIME when every
        item is review_like, whose approval names one exact tree and is used
        once at the commit, so a commit row may run well after the clicks;
        PRUNE_LIFETIME when every item is a stale task prune, whose apply
        job waits for its deadline up to PRUNE_WINDOW seconds; LIFETIME for
        any other mix.
    """
    if items and all(review_like(item) for item in items):
        return REVIEW_LIFETIME
    return PRUNE_LIFETIME if items and all(item.get("kind") == PRUNE_KIND for item in items) else LIFETIME


def checked_approval(payload: object, now: float, cap: int) -> dict:
    if not isinstance(payload, dict) or set(payload) != APPROVAL_KEYS or payload["v"] != VERSION or payload["kind"] != "approve":
        raise Refused("the payload is no approval")
    items = payload["items"]
    if not isinstance(items, list) or not items or not all(isinstance(entry, str) and HASH.fullmatch(entry) for entry in items):
        raise Refused("the approval lists no item hashes")
    if not isinstance(payload["nonce"], str) or not NONCE.fullmatch(payload["nonce"]):
        raise Refused("the approval holds no nonce")
    expiry(payload["expires"], now, cap)
    return payload


def checked_rule(payload: object, now: float) -> dict:
    if not isinstance(payload, dict) or set(payload) - {TARGET, SYNTAX, ENV} != RULE_KEYS or payload["v"] != VERSION or payload["kind"] != "rule":
        raise Refused("the payload is no rule")
    checked_target(payload)
    checked_env(payload)
    if not isinstance(payload["id"], str) or not ID.fullmatch(payload["id"]):
        raise Refused("the rule holds no id")
    kinds = payload["kinds"]
    if not isinstance(kinds, list) or not kinds or not all(isinstance(kind, str) for kind in kinds):
        raise Refused("the rule names no kinds")
    if not isinstance(payload["tool"], str) or not all(isinstance(payload[name], str) and payload[name] for name in ("pattern", "scope")):
        raise Refused("the rule needs a tool text, a pattern and a scope")
    checked_syntax(payload)
    scoped = rule_scopes.scope_problem(payload["scope"], kinds)
    if scoped:
        raise Refused(f"the scope is refused: {scoped}")
    if type(payload["expires"]) is not int or payload["expires"] != NEVER:
        expiry(payload["expires"], now, RULE_LIFETIME)
    return payload


def checked_env(payload: dict) -> None:
    """Raises:
        Refused when the rule carries ENV on a rule other than one ask rule,
        or one env_problem() refuses.
    """
    if ENV not in payload:
        return
    if payload["kinds"] != ["ask"]:
        raise Refused("only an ask rule names variables")
    problem = env_problem(payload[ENV])
    if problem:
        raise Refused(f"the env is refused: {problem}")


def checked_syntax(payload: dict) -> None:
    """Raises:
        Refused when the rule carries SYNTAX other than REGEX, on a rule
        other than one ask rule, or with a pattern regex_problem() refuses.
    """
    if SYNTAX not in payload:
        return
    if payload[SYNTAX] != REGEX or payload["kinds"] != ["ask"]:
        raise Refused("only an ask rule takes a regex")
    problem = regex_problem(payload["pattern"])
    if problem:
        raise Refused(f"the regex is refused: {problem}")


def commit_ask(item: dict) -> bool:
    """Returns:
        Whether item is an ask that carries a digest (diff_ask_item()): a
        commit ask's of the diff the permission hook bound, or a raw ask's
        (raw_ask()), which only an approval the operator signed for that very
        item decides, never a rule.
    """
    return item.get("kind") == "ask" and "diff" in item


def raw_ask(item: dict) -> bool:
    """Returns:
        Whether item is the signed item of a raw ask: an ask whose digest is
        raw_digest(), which only an approval that lists it alone decides.
    """
    return item.get("kind") == "ask" and item.get("diff") == raw_digest()


def load_pinned(path: Path) -> list[dict]:
    try:
        mode = path.stat().st_mode
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"the pinned keys in {path} are unreadable") from error
    if mode & 0o022:
        raise Refused(f"{path} is writable by others")
    entries = data.get("credentials") if isinstance(data, dict) else None
    shaped = isinstance(entries, list) and all(isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry.get("alg") in ALGORITHMS and isinstance(entry.get("spki"), str) for entry in entries)
    if not shaped:
        raise Refused(f"the pinned keys in {path} are malformed")
    return entries
