from __future__ import annotations

import datetime
import json
import re
import secrets
import time
from collections.abc import Callable
from http import HTTPStatus
from urllib.parse import urlsplit

from . import (
    bundles,
    callers,
    enrolment,
    harbour,
    harbour_release,
    harbour_steer,
    principalcalls,
    sso,
)
from .accounts_io import Transfer
from .admitting import ADMISSION_ROUTE, ADMISSIONS_ROUTE
from .agentstarting import START_ACTIONS
from .connections import (
    CALLBACK_ROUTE,
    CONNECT_ACTIONS,
    CONNECTIONS_ROUTE,
    JOBS_ROUTE,
    STATUS_ROUTE,
)
from .containers import CONTAINERS_POST, CONTAINERS_ROUTE
from .diffs import DIFF_BODY_LIMIT
from .engines import INPUT_LIMIT, STT_LIMIT
from .errors import Unsigned
from .exchange import PLAIN_CSP, Exchange
from .externalagents import EXTERNAL_ACTIONS, EXTERNAL_READS
from .fields import single
from .flowing import FLOW_ACTIONS, FLOWS_ROUTE
from .flowtime import FLOW_ROUTE
from .following import FOLLOW_ACTIONS
from .github import GITHUB, history_served
from .github import served as github_served
from .hostpair import HOST_OFFER, HOST_ROUTE, PAIR_ACTIONS, hostkey
from .humans import (
    AVATAR_ROUTE,
    CLIENT_READS,
    HUMAN_ACTIONS,
    HUMANS_ROUTE,
    HUMANS_WANTED,
    MATRIX_CLIENT,
)
from .jobcancel import CANCEL_ACTIONS
from .leaks import LEAK_ACTIONS
from .memory import MEMORY_ROUTE
from .memory import view as memory_view
from .needsyou import NEEDS_ACTIONS
from .openproject import OPENPROJECT
from .openproject import served as openproject_served
from .passkeyswitch import SWITCH_ACTIONS
from .principals import PRINCIPAL_ACTIONS, PRINCIPAL_JOBS, PRINCIPAL_REPORT
from .rates import rated
from .rendering import FRAME_CSP
from .resources import RESOURCES, sampled
from .reviewing import WITHDRAW_ROUTE
from .scores import scored
from .seen import OPERATOR
from .skillindex import SKILLS_INDEX, served
from .ssoserving import SsoServing
from .usage import usage_view
from .wiplimit import WIP_ROUTE

BODY_LIMIT = 1 << 20
UPLOAD_LIMIT = 50 << 20
PAGE_CSP = "sandbox allow-scripts; frame-ancestors 'none'"
SETTINGS_ROUTE = "/api/settings"
TTS_ROUTE = "/api/tts"
WAV_TYPE = "audio/wav"
STT_ROUTE = "/api/stt"
ROUTE = re.compile(r"/reviews/([0-9a-f]{16})/(page|files|approve|reject)")
ITEM = re.compile(r"/api/(asks|decisions)/([0-9a-f]{16})(?:/(allow|deny))?")
ENTRY = re.compile(r"/api/stream/([0-9]{1,12})")
BOARD = re.compile(r"/api/board/([a-z-]{1,32})")
UPLOADS = "/api/uploads"
MATCH_ROUTE = "/api/match"
CLOSED_ROUTE = "/api/match/closed"
PREVIEWS_ROUTE = "/api/runner/previews"
RESTART_ROUTE = "/api/runner/restart"
MATCH_POSTS = {"/api/match/stale": "match_stale", "/api/match/snapshot": "match_snapshot"}
HOOK_POSTS = {"/api/asks": "ask", "/api/decisions": "question"}
ASK_RAN = "/api/asks/ran"
LOCAL_POSTS = {**MATCH_POSTS, ASK_RAN: "ask_ran"}
POSTS = (*HOOK_POSTS, UPLOADS, "/api/messages", *LOCAL_POSTS)
STORED = {
    "page": (".html", "text/html; charset=utf-8", PAGE_CSP),
    "files": (".json", "application/json", PLAIN_CSP),
}
DECISIONS = {"approve": "approved", "reject": "rejected"}
INBOX_ROUTE = re.compile(r"/api/inbox/(approve|mark|dismiss)")
UNDO_ROUTE = re.compile(r"/api/inbox/undo/([0-9a-f]{16})")
RULE_ROUTE = re.compile(r"/api/rules/([0-9a-f]{16})/(enable|disable|delete)")
REQUEST_ROUTE = re.compile(r"/api/rule-requests/([0-9a-f]{16})/(sign|accept)")
RUNNER_ROUTE = re.compile(r"/api/runner/([0-9a-f]{16})/(claim|report|admit)")
PROOF_ROUTE = re.compile(r"/api/reviews/([0-9a-f]{16})")
SIGN_ROUTE = "/api/sign"
RULE_SIGN_ROUTE = "/api/rules/sign"
RULE_MATCH_ROUTE = "/api/rules/match"
RULE_SUGGEST_ROUTE = "/api/rules/suggest"
RULE_ASSIST_ROUTE = "/api/rules/assist"
RULE_ASSIST_JOB = re.compile(r"/api/rules/assist/([0-9a-f]{16})")
HARNESSES_ROUTE = "/api/runner/harnesses"
AUDIT_ROUTE = "/api/audit"
FILE_AUDIT_ROUTE = "/api/audit/file"
DATA_ROUTE = "/api/data"
MODELS_ROUTE = "/api/models"
ROUTING_ROUTE = "/api/routing"
CLAUDE_RULES_ROUTE = "/api/rules/claude"
CLEANUP_ROUTE = "/api/cleanup"
CLEANUP_STATE = re.compile(r"/api/cleanup/([0-9a-f]{16})")
MASTER_ROUTE = "/api/master"
MASTER_PLAN_ROUTE = "/api/master/plan"
MASTER_STATE = re.compile(r"/api/master/([0-9a-f]{16})")
OFFICES_ROUTE = "/api/offices"
OFFICE_STATE = re.compile(r"/api/offices/([0-9a-f]{16})")
TASKS_ROUTE = "/api/tasks"
GATES_ROUTE = "/api/gates"
QUEUE_ROUTE = "/api/queue"
PRUNE_ROUTE = "/api/prune"
DISMISS_ROUTE = "/api/requests/dismiss"
TOKEN_ROUTE = "/api/cleanup/token"
CONNECT_ROUTE = "/api/operator/connect"
VIEW_ROUTE = "/api/view"
USAGE_ROUTE = "/api/usage"
GITHUB_ROUTE = "/api/github"
OPENPROJECT_ROUTE = "/api/openproject"
GITHUB_HISTORY_ROUTE = "/api/github/history"
GITHUB_ACTIONS_ROUTE = "/api/github/actions"
PR_WANTED_ROUTE = "/api/github/wanted"
SOURCES_ROUTE = "/api/sources"
SOURCE_ACTIONS_ROUTE = "/api/sources/actions"
SOURCE_WANT_ROUTE = "/api/sources/want"
SOURCE_WANTED_ROUTE = "/api/sources/wanted"
SOURCE_DETAILS_ROUTE = "/api/sources/details"
SOURCE_UNDO = re.compile(r"/api/sources/undo/([0-9a-f]{16})")
ENCODER_ROUTE = "/gibberlink"
VENDOR_ROUTE = re.compile(r"/vendor/([a-z0-9.-]{1,64})")
STATIC_ROUTE = re.compile(r"/static/([^/]{1,64})")
SCRIPT_TYPE = "text/javascript; charset=utf-8"
FONT_TYPE = "font/woff2"
STYLE_TYPE = "text/css; charset=utf-8"
VENDOR = {
    "3d-force-graph.min.js": ("3d-force-graph/3d-force-graph.min.js", SCRIPT_TYPE),
    "three.module.js": ("three/three.module.js", SCRIPT_TYPE),
    "three.core.js": ("three/three.core.js", SCRIPT_TYPE),
    "ggwave.js": ("ggwave/ggwave.js", SCRIPT_TYPE),
    "mermaid.min.js": ("mermaid/mermaid.min.js", SCRIPT_TYPE),
    "noble-post-quantum.js": ("noble-post-quantum/noble-post-quantum.js", SCRIPT_TYPE),
    "comic-neue.woff2": ("comic-neue/comic-neue-latin-400-normal.woff2", FONT_TYPE),
    "agent-rank-insignia.mjs": ("rank/agent-rank-insignia.mjs", SCRIPT_TYPE),
    "agent-rank-insignia.css": ("rank/agent-rank-insignia.css", STYLE_TYPE),
}
VOICE_ROUTE = "/api/voice"
VOICE_ITEM = re.compile(r"/api/voice/([0-9a-f]{16})(\.wav)?")
MESSAGE_SIGN_ROUTE = "/api/messages/sign"
BOARD_SIGN_ROUTE = "/api/board/sign"
SETTINGS_SIGN_ROUTE = "/api/settings/sign"
CHOICES_ROUTE = "/api/choices"
CHOICES_SIGN_ROUTE = "/api/choices/sign"
DIFF_ROUTE = re.compile(r"/api/diffs/(review|ask)/([0-9a-f]{16})")
FILE_ROUTE = re.compile(r"/api/files/(review|ask|decision)/([0-9a-f]{16})(/frame)?")
REVEAL_ROUTE = re.compile(r"/api/diffs/(review|ask)/([0-9a-f]{16})/reveal(/sign)?")
FIREWALL_ROUTE = "/api/firewall"
FIREWALL_POSTS = {"/api/firewall/preview": "settings_preview", "/api/firewall/settings": "change_settings", "/api/firewall/groups": "add_group", "/api/firewall/sets": "add_set"}
FIREWALL_STATE = re.compile(r"/api/firewall/settings/([0-9a-f]{16})")
FIREWALL_DROP = re.compile(r"/api/firewall/(groups|sets)/([0-9a-f]{16})/delete")
FIREWALL_STATUS = {"settings_preview": HTTPStatus.OK, "change_settings": HTTPStatus.ACCEPTED, "add_group": HTTPStatus.CREATED, "add_set": HTTPStatus.CREATED}
WAV_POSTS = (STT_ROUTE, VOICE_ROUTE)
ACCOUNTS_ROUTE = "/api/accounts"
ACCOUNT_ITEM = re.compile(r"/api/accounts/([0-9a-f]{16})/(delete|calibrate)")
ACCOUNTS_EXPORT = "/api/accounts/export"
ACCOUNTS_IMPORT = {"/api/accounts/import/preview": "preview", "/api/accounts/import/apply": "apply"}
ACCOUNT_PIN_ROUTE = "/api/accounts/pin"
ACCOUNT_PIN_SIGN_ROUTE = "/api/accounts/pin/sign"
SCHEDULES_ROUTE = "/api/schedules"
LIMITS_ROUTE = "/api/limits"
LIMITS_SIGN_ROUTE = "/api/limits/sign"
MACHINE_ROUTE = "/api/machine"
MACHINE_SIGN_ROUTE = "/api/machine/sign"
OPENED_ROUTE = "/api/match/opened"
JOB_LOG_POSTS = {"/api/queue/logs": "job_logs", "/api/queue/log/sign": "sign_job_log", "/api/queue/log/open": "open_job_log", "/api/queue/log/read": "read_job_log", "/api/queue/log/close": "close_job_log", "/api/queue/log/tail": "tail_job_log"}
QUIET_POSTS = ("/api/queue/logs", "/api/queue/log/read", "/api/queue/log/tail")
SESSION_FREE = (sso.LOGIN_ROUTE, sso.CALLBACK_ROUTE, CALLBACK_ROUTE, "/mcp")
CLIENT_GETS = (MATCH_ROUTE, HOST_ROUTE, JOBS_ROUTE, PRINCIPAL_JOBS, *CLIENT_READS, "/api/runner/jobs", PREVIEWS_ROUTE, PR_WANTED_ROUTE, SOURCE_WANTED_ROUTE, ADMISSIONS_ROUTE)
CLIENT_POSTS = (*HOOK_POSTS, *LOCAL_POSTS, STATUS_ROUTE, PRINCIPAL_REPORT, HOST_OFFER, PREVIEWS_ROUTE, RESTART_ROUTE, SOURCE_DETAILS_ROUTE, HARNESSES_ROUTE, CONTAINERS_POST)
COOKIE_VALUE = re.compile(r"[A-Za-z0-9_-]{16,128}")
ACTION_POSTS = (*JOB_LOG_POSTS, ACCOUNTS_ROUTE, *ACCOUNTS_IMPORT, ACCOUNT_PIN_ROUTE, ACCOUNT_PIN_SIGN_ROUTE, SCHEDULES_ROUTE, LIMITS_SIGN_ROUTE, MACHINE_ROUTE, MACHINE_SIGN_ROUTE, OPENED_ROUTE, "/api/rules", "/api/nl", SETTINGS_ROUTE, TTS_ROUTE, STT_ROUTE, SIGN_ROUTE, RULE_SIGN_ROUTE, RULE_MATCH_ROUTE, RULE_SUGGEST_ROUTE, RULE_ASSIST_ROUTE, CLEANUP_ROUTE, MASTER_ROUTE, MASTER_PLAN_ROUTE, OFFICES_ROUTE, TASKS_ROUTE, VOICE_ROUTE, MESSAGE_SIGN_ROUTE, SETTINGS_SIGN_ROUTE, CHOICES_ROUTE, CHOICES_SIGN_ROUTE, GATES_ROUTE, QUEUE_ROUTE, GITHUB_ACTIONS_ROUTE, SOURCE_ACTIONS_ROUTE, SOURCE_WANT_ROUTE, PRUNE_ROUTE, DISMISS_ROUTE, TOKEN_ROUTE, CONNECT_ROUTE, *FIREWALL_POSTS, *NEEDS_ACTIONS, *CANCEL_ACTIONS, *LEAK_ACTIONS, *START_ACTIONS, *harbour_steer.ROUTES.values())
HUB_READS = {
    "/api/tree": "repositories",
    QUEUE_ROUTE: "queue_view",
    LIMITS_ROUTE: "limits_view",
    MACHINE_ROUTE: "machine_view",
    MATCH_ROUTE: "match_cards",
    CLOSED_ROUTE: "match_closed",
    MASTER_ROUTE: "master_view",
    HUMANS_ROUTE: "humans_page",
    FLOWS_ROUTE: "flows_view",
    WIP_ROUTE: "wip_view",
    CONNECTIONS_ROUTE: "connections_view",
    HOST_ROUTE: "host_view",
    SOURCES_ROUTE: "source_view",
    RULE_ASSIST_ROUTE: "assist_choices",
    MODELS_ROUTE: "models_view",
    ROUTING_ROUTE: "routing_view",
    CONTAINERS_ROUTE: "containers_view",
    **EXTERNAL_READS,
}
QUERY_READS = {"/api/stream": "stream", FLOW_ROUTE: "flow_view", "/api/subagents": "subagents", AUDIT_ROUTE: "audit_page", FILE_AUDIT_ROUTE: "file_audit", DATA_ROUTE: "data_view"}
GATED_READS = {
    JOBS_ROUTE: ("connect_jobs", "the connections client calls", True),
    PRINCIPAL_JOBS: ("principal_jobs", "the connections client calls", True),
    **{path: ("human_wanted" if path == HUMANS_WANTED else "matrix_jobs", "the host clients call", False) for path in CLIENT_READS},
    "/api/runner/jobs": ("runner_jobs", "the runner calls", False),
    PREVIEWS_ROUTE: ("preview_rows", "the runner calls", False),
    PR_WANTED_ROUTE: ("pr_wanted", "the runner calls", False),
    SOURCE_WANTED_ROUTE: ("details_wanted", "the runner calls", False),
    ADMISSIONS_ROUTE: ("admission_list", "the runner calls", False),
}
GROUP_READS = ((CLEANUP_STATE, "cleanup_state"), (MASTER_STATE, "master_state"), (OFFICE_STATE, "office_state"), (PROOF_ROUTE, "review_proof"), (RULE_ASSIST_JOB, "assist_reply"))


class Handler(SsoServing, Exchange):
    def speak(self, body: bytes) -> None:
        headers = {"Content-Security-Policy": PLAIN_CSP}
        hub = self.server.hub
        self.attempt(lambda: hub.speech.synthesize(body, hub.speech_gate.admit), lambda wav: self.send(HTTPStatus.OK, WAV_TYPE, wav, headers))

    def hear(self, body: bytes) -> None:
        self.answer(lambda: self.server.hub.speech.transcribe(body), HTTPStatus.OK)

    def export_accounts(self) -> None:
        transfer = Transfer(self.server.hub.accounts.ledger)
        self.attempt(lambda: transfer.exported(single(self.query(), "format") or "", datetime.date.today()), self.send_file)

    def send_file(self, exported: tuple[str, bytes, str]) -> None:
        content_type, data, name = exported
        self.send(HTTPStatus.OK, content_type, data, {"Content-Security-Policy": PLAIN_CSP, "Content-Disposition": f'attachment; filename="{name}"'})

    def avatar(self, record_id: str) -> None:
        self.attempt(lambda: self.server.hub.human_avatar(record_id), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP}))

    def oauth_callback(self) -> None:
        live, page, csp = self.server.hub.callback_view(self.query(), secrets.token_urlsafe(18))
        self.send(HTTPStatus.OK if live else HTTPStatus.BAD_REQUEST, "text/html; charset=utf-8", page, {"Content-Security-Policy": csp, "X-Frame-Options": "DENY"})

    def host_signed(self, body: bytes, run: Callable[[], dict]) -> None:
        """Args:
            body: the request body, b"" for a GET.
            run: what answers once the paired host client signed this very
                request within hostkey.WINDOW seconds for the first time;
                nothing runs otherwise, so a refused take removes no job.
        """
        headers = {name: self.headers.get_all(name) for name in hostkey.HEADERS}
        refusal = self.server.hub.host_refusal(self.command, self.path, headers, body)
        if refusal:
            self.send_text(HTTPStatus.FORBIDDEN, f"forbidden: {refusal}")
        else:
            self.answer(run, HTTPStatus.OK)

    def host_offer(self, body: bytes) -> None:
        headers = {name: self.headers.get_all(name) for name in hostkey.HEADERS}
        self.answer(lambda: self.server.hub.offer_host(self.command, self.path, headers, body), HTTPStatus.OK)

    def cookie(self, name: str) -> str:
        """Returns:
            The value of the one cookie of name, "" when the request carries
            none, several or one of another shape (sso.FLOW_VALUE for the
            flow cookie, COOKIE_VALUE for any other).
        """
        found = [value for header in self.headers.get_all("Cookie") or [] for part in header.split(";") for key, sep, value in [part.strip().partition("=")] if sep and key == name]
        shape = sso.FLOW_VALUE if name == sso.FLOW_COOKIE else COOKIE_VALUE
        return found[0] if len(found) == 1 and shape.fullmatch(found[0]) else ""

    def token(self) -> str:
        found = self.headers.get_all(sso.TOKEN_HEADER) or []
        return found[0] if len(found) == 1 and COOKIE_VALUE.fullmatch(found[0]) else ""

    def own_guarded(self, path: str) -> bool:
        """Returns:
            Whether the route answers under its own guard alone, whoever calls: the
            sign-in routes, the OpenProject callback a cross-site redirect reaches
            without the Strict cookie, the vendored public libraries the sandboxed
            Gibberlink encoder loads from an opaque origin, the page's static bundles
            that hold code and no data, the Harbour's atlas tiles that hold art and no
            data (317), MCP, the hooks, the host-signed routes, the runner, the client
            reads, the principals' token- and key-signed calls (318) and the review
            withdraw (245). Chosen by route and method, never by a header.
        """
        if path in SESSION_FREE or VENDOR_ROUTE.fullmatch(path) or STATIC_ROUTE.fullmatch(path) or harbour.TILE_ROUTE.fullmatch(path):
            return True
        if self.command == "GET":
            item = ITEM.fullmatch(path)
            return path in CLIENT_GETS or bool(item and item.group(3) is None) or PROOF_ROUTE.fullmatch(path) is not None
        return self.command == "POST" and (path in CLIENT_POSTS or any(route.fullmatch(path) is not None for route in (MATRIX_CLIENT, RUNNER_ROUTE, ADMISSION_ROUTE, principalcalls.ROUTE, WITHDRAW_ROUTE, enrolment.ROUTE)))

    def document(self, path: str) -> bool:
        """Returns:
            Whether the route is a page or a subresource a browser loads
            without a header of its own: the hub page, the Gibberlink
            encoder, a stored review page, a file frame, an avatar, a voice
            recording and the accounts export.
        """
        whole = FILE_ROUTE.fullmatch(path)
        voice = VOICE_ITEM.fullmatch(path)
        stored = ROUTE.fullmatch(path)
        return self.command == "GET" and (path in ("/", ENCODER_ROUTE, ACCOUNTS_EXPORT) or bool(whole and whole.group(3)) or bool(voice and voice.group(2))
                                          or bool(stored and stored.group(2) in STORED) or AVATAR_ROUTE.fullmatch(path) is not None)

    def admitted(self, path: str) -> bool:
        """Returns:
            Whether the request goes on to its route's guards. Once SSO binds
            browsers (228) every route but the own_guarded() ones needs a
            live session, whatever headers the request carries: a document()
            route its cookie, every other route the cookie and the session's
            token header, so the cookie alone opens no API. A refused page
            load is sent to the sign-in, anything else answered 401.
        """
        hub = self.server.hub
        if self.own_guarded(path) or not hub.sso_enforced():
            return True
        now = time.time()
        cookie = self.cookie(sso.SESSION_COOKIE)
        document = self.document(path)
        if (hub.sso_document(cookie, now) if document else hub.sso_session(self.token(), cookie, now)) is not None:
            return True
        if document:
            self.see_other(sso.LOGIN_ROUTE, "")
        else:
            self.send_text(HTTPStatus.UNAUTHORIZED, f"sign in first: {sso.LOGIN_ROUTE}")
        return False

    def operator(self) -> str:
        """Returns:
            The principal of this request's SSO session, seen.OPERATOR on a
            hub that enforces no SSO, where one operator signs in. Unsigned
            once that session ended after admitted().
        """
        hub = self.server.hub
        if not hub.sso_enforced():
            return OPERATOR
        session = hub.sso_session(self.token(), self.cookie(sso.SESSION_COOKIE), time.time())
        if session is None:
            raise Unsigned(f"sign in first: {sso.LOGIN_ROUTE}")
        return session["principal"]

    def sso_page(self, status: HTTPStatus, title: str, message: str, onward: str, cookie: str) -> None:
        headers = {"Content-Security-Policy": sso.PAGE_CSP, "X-Frame-Options": "DENY", **({"Set-Cookie": cookie} if cookie else {})}
        self.send(status, "text/html; charset=utf-8", sso.sso_page(title, message, onward), headers)

    def replay_voice(self, note_id: str) -> None:
        headers = {"Content-Security-Policy": PLAIN_CSP}
        self.attempt(lambda: self.server.hub.voice_notes.audio(note_id), lambda wav: self.send(HTTPStatus.OK, WAV_TYPE, wav, headers))

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        host = self.host()
        if host is None:
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden host")
            return
        if not self.admitted(path):
            return
        found = self.reader(path, host)
        if found is not None:
            found()
        elif self.other_method(path):
            self.not_allowed()
        else:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")

    def other_method(self, path: str) -> bool:
        """Returns:
            Whether the path answers another method than GET.
        """
        known = (*POSTS, *ACTION_POSTS, "/mcp", sso.LOGOUT_ROUTE)
        return path in known or any(pattern.fullmatch(path) for pattern in (ROUTE, ITEM, BOARD)) or self.posted(path)

    def replying(self, run: Callable[[], object]) -> Callable[[], None]:
        return lambda: self.answer(run, HTTPStatus.OK)

    def reader(self, path: str, host: str) -> Callable[[], None] | None:
        """Args:
            path: the request path, past admitted().
            host: the Host the browser named.

        Returns:
            What answers the GET of the path, None when no read route owns it.
        """
        hub = self.server.hub
        firewall = self.firewall_reader(path)
        special = self.special_reads(hub, host)
        if path in HUB_READS:
            return self.replying(getattr(hub, HUB_READS[path]))
        if path in QUERY_READS:
            return self.replying(lambda: getattr(hub, QUERY_READS[path])(self.query()))
        if path in GATED_READS:
            return lambda: self.gated(path)
        if path in special:
            return special[path]
        if firewall:
            return self.replying(firewall)
        return self.pattern_reader(path, hub)

    def special_reads(self, hub: object, host: str) -> dict[str, Callable[[], None]]:
        return {
            sso.LOGIN_ROUTE: lambda: self.sso_login(host),
            sso.CALLBACK_ROUTE: self.sso_callback,
            sso.SSO_ROUTE: self.sso_status,
            "/": self.index,
            ENCODER_ROUTE: self.encoder,
            harbour.VIEW_ROUTE: self.replying(self.harbour_view),
            "/api/state": lambda: self.attempt(lambda: hub.window(self.query()), lambda body: self.send_body(HTTPStatus.OK, body)),
            "/api/events": lambda: self.attempt(lambda: hub.events(self.query()), self.send_tagged),
            "/api/skills": self.replying(lambda: served(hub.tree.file.with_name(SKILLS_INDEX))),
            ACCOUNTS_ROUTE: self.replying(lambda: hub.accounts.view(time.time())),
            ACCOUNTS_EXPORT: self.export_accounts,
            CALLBACK_ROUTE: self.oauth_callback,
            GITHUB_ROUTE: self.replying(lambda: {**github_served(hub.kept / GITHUB, hub.settings.get()["github"]["mig"]), "actions": hub.github_actions()}),
            OPENPROJECT_ROUTE: self.replying(lambda: openproject_served(hub.kept / OPENPROJECT)),
            GITHUB_HISTORY_ROUTE: self.replying(lambda: history_served(hub.kept / GITHUB, self.spanned(hub))),
            "/api/resources": self.replying(lambda: sampled(hub.kept / RESOURCES, self.spanned(hub))),
            USAGE_ROUTE: self.replying(lambda: usage_view(hub.kept / RESOURCES, self.query(), time.time())),
            "/api/scores": self.replying(lambda: scored(hub.council, hub.scripts.skills, self.spanned(hub))),
            "/api/rates": self.replying(lambda: rated(hub.council, hub.kept, (now := time.time()), hub.span(self.query(), now))),
            VIEW_ROUTE: self.replying(lambda: hub.view_store.get()),
            MEMORY_ROUTE: self.replying(memory_view),
        }

    def pattern_reader(self, path: str, hub: object) -> Callable[[], None] | None:
        group = next(((method, found.group(1)) for pattern, method in GROUP_READS if (found := pattern.fullmatch(path))), None)
        if group:
            return self.replying(lambda: getattr(hub, group[0])(group[1]))
        for pattern, build in ((FILE_ROUTE, self.file_read), (VENDOR_ROUTE, self.vendor_read), (VOICE_ITEM, self.voice_read), (ITEM, self.item_read), (ROUTE, self.stored_read)):
            found = pattern.fullmatch(path)
            read = build(found) if found else None
            if read:
                return read
        return self.fixed_pattern(path, hub)

    def fixed_pattern(self, path: str, hub: object) -> Callable[[], None] | None:
        diff = DIFF_ROUTE.fullmatch(path)
        bundled = STATIC_ROUTE.fullmatch(path)
        tile = harbour.TILE_ROUTE.fullmatch(path)
        avatar = AVATAR_ROUTE.fullmatch(path)
        entry = ENTRY.fullmatch(path)
        if diff:
            return self.replying(lambda: hub.diff_of(diff.group(1), diff.group(2)))
        if bundled:
            return lambda: self.bundled(bundled.group(1))
        if tile:
            return lambda: self.tile(tile.groups())
        if avatar:
            return lambda: self.avatar(avatar.group(1))
        return self.replying(lambda: hub.entry(int(entry.group(1)))) if entry else None

    def file_read(self, found: re.Match) -> Callable[[], None]:
        hub = self.server.hub
        if found.group(3):
            return lambda: self.frame(found.group(1), found.group(2))
        return self.replying(lambda: hub.file_of(found.group(1), found.group(2), self.query()))

    def vendor_read(self, found: re.Match) -> Callable[[], None] | None:
        return (lambda: self.vendored(*VENDOR[found.group(1)])) if found.group(1) in VENDOR else None

    def voice_read(self, found: re.Match) -> Callable[[], None]:
        if found.group(2):
            return lambda: self.replay_voice(found.group(1))
        return self.replying(lambda: self.server.hub.voice_notes.get(found.group(1)))

    def item_read(self, found: re.Match) -> Callable[[], None] | None:
        hub = self.server.hub
        wait = hub.ask_wait if found.group(1) == "asks" else hub.question_wait
        return self.replying(lambda: wait(found.group(2), self.query())) if found.group(3) is None else None

    def stored_read(self, found: re.Match) -> Callable[[], None] | None:
        return (lambda: self.stored(found.group(1), found.group(2))) if found.group(2) in STORED else None

    def gated(self, path: str) -> None:
        method, who, signed = GATED_READS[path]
        run = getattr(self.server.hub, method)
        if not self.client():
            self.send_text(HTTPStatus.FORBIDDEN, f"forbidden: {who} with the X-Kvb-Orchestrator header and no origin only")
        elif signed:
            self.host_signed(b"", run)
        else:
            self.answer(run, HTTPStatus.OK)

    def spanned(self, hub: object) -> object:
        return hub.span(self.query(), time.time())

    def harbour_view(self) -> dict:
        hub = self.server.hub
        view = harbour_steer.view(harbour.view(hub.tree.get(), hub.council), hub.council, self.operator())
        releases = harbour_release.releases(hub.tree, hub.council, hub.history.rows(), hub.jobs.listed(), hub.kept / GITHUB)
        return {**view, "releases": releases, "cpu": harbour_release.cpu_band(hub.speech_gate.state(), hub.limits_view)}

    def tile(self, groups: tuple) -> None:
        self.attempt(lambda: harbour.picture(self.server.hub.templates, *groups), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": harbour.CACHE}))

    def action(self, path: str) -> Callable[[bytes], None] | None:
        hub = self.server.hub
        route = ROUTE.fullmatch(path)
        item = ITEM.fullmatch(path)
        board = BOARD.fullmatch(path)
        if route and route.group(2) in DECISIONS:
            return lambda body: self.answer(lambda: hub.verdict(route.group(1), DECISIONS[route.group(2)], body), HTTPStatus.OK)
        if item and item.group(3):
            return lambda body: self.answer(lambda: hub.settle(item.group(1), item.group(2), item.group(3), body), HTTPStatus.OK)
        if path == UPLOADS:
            return lambda body: self.answer(lambda: hub.upload(self.query(), body), HTTPStatus.CREATED)
        if path == sso.LOGOUT_ROUTE:
            return self.sso_logout
        if path in harbour_steer.ROUTES.values():
            return lambda body: harbour_steer.answer(self, path, body)
        guarded = {**HUMAN_ACTIONS, **CONNECT_ACTIONS, **FLOW_ACTIONS, **FOLLOW_ACTIONS, **PRINCIPAL_ACTIONS, **SWITCH_ACTIONS, **PAIR_ACTIONS, **NEEDS_ACTIONS, **CANCEL_ACTIONS, **LEAK_ACTIONS, **EXTERNAL_ACTIONS, **callers.CALLER_ACTIONS, **START_ACTIONS}
        if path in guarded:
            method = getattr(hub, guarded[path])
            return lambda body: self.answer(lambda: method(body), HTTPStatus.OK)
        if path == "/api/messages":
            return lambda body: self.answer(lambda: hub.message(body), HTTPStatus.CREATED)
        if path == BOARD_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_board(body), HTTPStatus.OK)
        if board:
            return lambda body: self.answer(lambda: hub.board(board.group(1), body), HTTPStatus.OK)
        account = ACCOUNT_ITEM.fullmatch(path)
        if path == ACCOUNTS_ROUTE:
            return lambda body: self.answer(lambda: hub.accounts.save(body), HTTPStatus.OK)
        if path in ACCOUNTS_IMPORT:
            method = getattr(Transfer(hub.accounts.ledger), ACCOUNTS_IMPORT[path])
            return lambda body: self.answer(lambda: method(body), HTTPStatus.OK)
        if path == ACCOUNT_PIN_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.accounts.sign_pin(body, hub.challenge_for), HTTPStatus.OK)
        if path == ACCOUNT_PIN_ROUTE:
            return lambda body: self.answer(lambda: hub.accounts.pin(body, hub.operator_proven, time.time()), HTTPStatus.OK)
        if account and account.group(2) == "calibrate":
            return lambda body: self.answer(lambda: hub.accounts.calibrate(account.group(1), body, time.time()), HTTPStatus.OK)
        if account:
            return lambda _body: self.answer(lambda: hub.accounts.drop(account.group(1)), HTTPStatus.OK)
        if path == SCHEDULES_ROUTE:
            return lambda body: self.answer(lambda: hub.save_schedule(body), HTTPStatus.OK)
        if path == LIMITS_ROUTE:
            return lambda body: self.answer(lambda: hub.save_limits(body), HTTPStatus.OK)
        if path == LIMITS_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_limits(body), HTTPStatus.OK)
        if path == MACHINE_ROUTE:
            return lambda body: self.answer(lambda: hub.save_machine(body), HTTPStatus.OK)
        if path == MACHINE_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_machine(body), HTTPStatus.OK)
        if path == OPENED_ROUTE:
            return lambda body: self.answer(lambda: hub.match_opened(body, self.operator()), HTTPStatus.OK)
        if path in JOB_LOG_POSTS:
            method = getattr(hub, JOB_LOG_POSTS[path])
            return lambda body: self.answer(lambda: method(body), HTTPStatus.OK)
        reveal = REVEAL_ROUTE.fullmatch(path)
        if reveal:
            method = hub.sign_reveal if reveal.group(3) else hub.reveal
            return lambda body: self.answer(lambda: method(reveal.group(1), reveal.group(2), body), HTTPStatus.OK)
        return self.inbox_action(path)

    def inbox_action(self, path: str) -> Callable[[bytes], None] | None:
        hub = self.server.hub
        inbox = INBOX_ROUTE.fullmatch(path)
        undo = UNDO_ROUTE.fullmatch(path)
        rule = RULE_ROUTE.fullmatch(path)
        request = REQUEST_ROUTE.fullmatch(path)
        if inbox and inbox.group(1) == "approve":
            return lambda body: self.answer(lambda: hub.approve(body), HTTPStatus.ACCEPTED)
        if inbox and inbox.group(1) == "dismiss":
            return lambda body: self.answer(lambda: hub.dismiss(body), HTTPStatus.OK)
        if request and request.group(2) == "sign":
            return lambda body: self.answer(lambda: hub.sign_request(request.group(1), body), HTTPStatus.OK)
        if request:
            return lambda body: self.answer(lambda: hub.accept_request(request.group(1), body), HTTPStatus.CREATED)
        if path == SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign(body), HTTPStatus.OK)
        if path == RULE_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_rule(body), HTTPStatus.OK)
        if path == RULE_MATCH_ROUTE:
            return lambda body: self.answer(lambda: hub.match_rule(body), HTTPStatus.OK)
        if path == RULE_SUGGEST_ROUTE:
            return lambda body: self.answer(lambda: hub.suggest_rule(body), HTTPStatus.OK)
        if path == RULE_ASSIST_ROUTE:
            return lambda body: self.answer(lambda: hub.assist_rule(body), HTTPStatus.ACCEPTED)
        if path == CLEANUP_ROUTE:
            return lambda body: self.answer(lambda: hub.cleanup(body), HTTPStatus.ACCEPTED)
        if path == MASTER_ROUTE:
            return lambda body: self.answer(lambda: hub.master_apply(body), HTTPStatus.ACCEPTED)
        if path == MASTER_PLAN_ROUTE:
            return lambda _body: self.answer(hub.master_plan, HTTPStatus.ACCEPTED)
        if path == OFFICES_ROUTE:
            return lambda body: self.answer(lambda: hub.appoint(body), HTTPStatus.ACCEPTED)
        if path == TASKS_ROUTE:
            return lambda body: self.answer(lambda: hub.change_tasks(body), HTTPStatus.ACCEPTED)
        if path == GATES_ROUTE:
            return lambda body: self.answer(lambda: hub.change_gates(body), HTTPStatus.ACCEPTED)
        if path == QUEUE_ROUTE:
            return lambda body: self.answer(lambda: hub.change_queue(body), HTTPStatus.ACCEPTED)
        if path == GITHUB_ACTIONS_ROUTE:
            return lambda body: self.answer(lambda: hub.act_github(body), HTTPStatus.ACCEPTED)
        if path == SOURCE_ACTIONS_ROUTE:
            return lambda body: self.answer(lambda: hub.act_source(body), HTTPStatus.ACCEPTED)
        if path == SOURCE_WANT_ROUTE:
            return lambda body: self.answer(lambda: hub.want_details(body), HTTPStatus.OK)
        source_undo = SOURCE_UNDO.fullmatch(path)
        if source_undo:
            return lambda _body: self.answer(lambda: hub.undo_source(source_undo.group(1)), HTTPStatus.OK)
        if path == PRUNE_ROUTE:
            return lambda body: self.answer(lambda: hub.prune(body), HTTPStatus.ACCEPTED)
        if path == DISMISS_ROUTE:
            return lambda body: self.answer(lambda: hub.dismiss_requests(body), HTTPStatus.ACCEPTED)
        if path == TOKEN_ROUTE:
            return lambda body: self.answer(lambda: hub.token_row(body), HTTPStatus.CREATED)
        if path == CONNECT_ROUTE:
            return lambda body: self.answer(lambda: hub.connect_row(body), HTTPStatus.CREATED)
        if inbox:
            return lambda body: self.answer(lambda: hub.mark(body), HTTPStatus.OK)
        if undo:
            return lambda _body: self.answer(lambda: hub.undo(undo.group(1)), HTTPStatus.OK)
        if path == "/api/rules":
            return lambda body: self.answer(lambda: hub.add_rule(body), HTTPStatus.CREATED)
        if rule:
            return lambda body: self.answer(lambda: hub.rule_action(rule.group(1), rule.group(2), body), HTTPStatus.OK)
        if path == "/api/nl":
            return lambda body: self.answer(lambda: hub.nl(body), HTTPStatus.OK)
        if path == SETTINGS_ROUTE:
            return lambda body: self.answer(lambda: hub.save_settings(body), HTTPStatus.OK)
        if path == SETTINGS_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_settings(body), HTTPStatus.OK)
        if path == TTS_ROUTE:
            return self.speak
        if path == STT_ROUTE:
            return self.hear
        if path == VOICE_ROUTE:
            return lambda body: self.answer(lambda: hub.voice_notes.submit(body), HTTPStatus.ACCEPTED)
        if path == MESSAGE_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_message(body), HTTPStatus.OK)
        if path == CHOICES_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.sign_choices(body), HTTPStatus.OK)
        if path == CHOICES_ROUTE:
            return lambda body: self.answer(lambda: hub.request_choices(body), HTTPStatus.CREATED)
        return self.firewall_action(path)

    def firewall_reader(self, path: str) -> Callable[[], dict] | None:
        hub = self.server.hub
        job = FIREWALL_STATE.fullmatch(path)
        if path == FIREWALL_ROUTE:
            return hub.firewall
        if path == CLAUDE_RULES_ROUTE:
            return hub.claude_rules
        return (lambda: hub.settings_state(job.group(1))) if job else None

    def firewall_action(self, path: str) -> Callable[[bytes], None] | None:
        hub = self.server.hub
        drop = FIREWALL_DROP.fullmatch(path)
        if path in FIREWALL_POSTS:
            method = getattr(hub, FIREWALL_POSTS[path])
            return lambda body: self.answer(lambda: method(body), FIREWALL_STATUS[FIREWALL_POSTS[path]])
        if drop:
            remove = hub.drop_group if drop.group(1) == "groups" else hub.drop_set
            return lambda _body: self.answer(lambda: remove(drop.group(2)), HTTPStatus.OK)
        return None

    def posted(self, path: str) -> bool:
        return any(pattern.fullmatch(path) for pattern in (INBOX_ROUTE, UNDO_ROUTE, RULE_ROUTE, REQUEST_ROUTE, RUNNER_ROUTE, ADMISSION_ROUTE, FIREWALL_DROP, REVEAL_ROUTE, ACCOUNT_ITEM, SOURCE_UNDO))

    def runner(self, path: str, body: bytes) -> None:
        hub = self.server.hub
        route = RUNNER_ROUTE.fullmatch(path)
        admission = ADMISSION_ROUTE.fullmatch(path)
        if admission is not None:
            job_id, verb = admission.groups()
            self.answer(lambda: hub.admission_hold(job_id) if verb == "hold" else (hub.admission_beat if verb == "beat" else hub.admission_end)(job_id, body), HTTPStatus.OK)
        elif path == RESTART_ROUTE:
            self.answer(lambda: hub.restart_runner(body), HTTPStatus.OK)
        elif path == CONTAINERS_POST:
            self.answer(lambda: hub.record_containers(body), HTTPStatus.OK)
        elif path == HARNESSES_ROUTE:
            self.answer(lambda: hub.record_harnesses(body), HTTPStatus.OK)
        elif path == SOURCE_DETAILS_ROUTE:
            self.answer(lambda: hub.record_details(body), HTTPStatus.OK)
        elif route is None:
            self.answer(lambda: hub.record_preview(body), HTTPStatus.OK)
        elif route.group(2) == "claim":
            self.answer(lambda: hub.claim(route.group(1)), HTTPStatus.OK)
        elif route.group(2) == "admit":
            self.answer(lambda: hub.runner_admit(route.group(1), body), HTTPStatus.OK)
        else:
            self.answer(lambda: hub.report(route.group(1), body), HTTPStatus.OK)

    def receiver(self, path: str, host: str) -> Callable[[bytes], None] | None:
        """Returns:
            What handles the body once every header guard let the request
            pass, or None after a guard answered it.
        """
        if path == "/mcp":
            return self.mcp_receiver(host)
        if principalcalls.ROUTE.fullmatch(path):
            return principalcalls.receiver(self)
        if (withdraw := WITHDRAW_ROUTE.fullmatch(path)) or path in HOOK_POSTS or path in LOCAL_POSTS:
            if self.local(host):
                receive = (lambda body: self.server.hub.withdraw_review(withdraw.group(1), body)) if withdraw else getattr(self.server.hub, LOCAL_POSTS.get(path) or HOOK_POSTS[path])
                return lambda body: self.answer(lambda: receive(body), HTTPStatus.CREATED if path in HOOK_POSTS else HTTPStatus.OK)
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: local POST with the X-Kvb-Orchestrator header and no foreign origin only")
            return None
        if path in (STATUS_ROUTE, PRINCIPAL_REPORT, HOST_OFFER):
            if self.client():
                report = self.server.hub.connect_status if path == STATUS_ROUTE else self.server.hub.principal_report
                return self.host_offer if path == HOST_OFFER else lambda body: self.host_signed(body, lambda: report(body))
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the connections client calls with the X-Kvb-Orchestrator header and no origin only")
            return None
        if MATRIX_CLIENT.fullmatch(path):
            if self.client():
                return lambda body: self.host_signed(body, lambda: self.server.hub.matrix_client(path, body))
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the Matrix client calls with the X-Kvb-Orchestrator header and no origin only")
            return None
        if RUNNER_ROUTE.fullmatch(path) or ADMISSION_ROUTE.fullmatch(path) or path in (PREVIEWS_ROUTE, RESTART_ROUTE, SOURCE_DETAILS_ROUTE, HARNESSES_ROUTE, CONTAINERS_POST):
            if self.client():
                return lambda body: self.runner(path, body)
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the runner calls with the X-Kvb-Orchestrator header and no origin only")
            return None
        action = self.action(path)
        if action is None:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
        elif not self.guarded(host):
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: same-origin POST with the X-Kvb-Orchestrator header only")
        elif path in WAV_POSTS and self.headers.get_content_type() != WAV_TYPE:
            self.send_text(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"use {WAV_TYPE}")
        else:
            return action
        return None

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        length = self.body_length({UPLOADS: UPLOAD_LIMIT, STT_ROUTE: INPUT_LIMIT, VOICE_ROUTE: STT_LIMIT, "/mcp": DIFF_BODY_LIMIT, "/api/asks": DIFF_BODY_LIMIT, PREVIEWS_ROUTE: DIFF_BODY_LIMIT}.get(path, BODY_LIMIT))
        if length is None:
            return
        host = self.host()
        if host is None:
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden host")
            return
        if not self.admitted(path):
            return
        receive = enrolment.receiver(self, host) if enrolment.ROUTE.fullmatch(path) else self.receiver(path, host)
        if receive is not None:
            self.mutating = path not in QUIET_POSTS
            try:
                receive(self.rfile.read(length))
            finally:
                if path not in QUIET_POSTS:
                    self.server.hub.live_state.invalidate()

    def do_PATCH(self) -> None:
        path = urlsplit(self.path).path
        host = self.host()
        if host is None:
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden host")
        elif not self.admitted(path):
            return
        elif path != VIEW_ROUTE:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
        elif not self.guarded(host):
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: same-origin PATCH with the X-Kvb-Orchestrator header only")
        else:
            length = self.body_length(BODY_LIMIT)
            if length is not None:
                body = self.rfile.read(length)
                self.mutating = True
                self.answer(lambda: self.server.hub.view_store.patch(body), HTTPStatus.OK)
                self.server.hub.live_state.invalidate()

    def index(self) -> None:
        nonce = secrets.token_urlsafe(18)
        page, csp = self.server.hub.render(nonce)
        headers = {"Content-Security-Policy": csp, "X-Frame-Options": "DENY"}
        self.send(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"), headers)

    def encoder(self) -> None:
        page, csp = self.server.hub.encoder(secrets.token_urlsafe(18))
        self.send(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"), {"Content-Security-Policy": csp})

    def frame(self, kind_name: str, item_id: str) -> None:
        nonce = secrets.token_urlsafe(18)
        headers = {"Content-Security-Policy": FRAME_CSP.format(nonce), "X-Frame-Options": "SAMEORIGIN", "X-Content-Type-Options": "nosniff"}
        self.attempt(lambda: self.server.hub.frame_of(kind_name, item_id, self.query(), nonce), lambda data: self.send(HTTPStatus.OK, "text/html; charset=utf-8", data, headers))

    def vendored(self, name: str, content_type: str) -> None:
        headers = {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": "private, max-age=86400"}
        self.attempt((self.server.hub.vendor / name).read_bytes, lambda data: self.send(HTTPStatus.OK, content_type, data, headers))

    def bundled(self, name: str) -> None:
        found = self.server.hub.bundles.named(name)
        if found is None:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
            return
        self.send(HTTPStatus.OK, found.content_type, found.body, {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": bundles.CACHE})

    def stored(self, review_id: str, name: str) -> None:
        suffix, content_type, csp = STORED[name]
        reviews = self.server.hub.reviews
        path = reviews.stored(review_id, suffix)
        if reviews.get(review_id) is None or not path.is_file():
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
            return
        self.attempt(path.read_bytes, lambda data: self.send(HTTPStatus.OK, content_type, data, {"Content-Security-Policy": csp}))

    def mcp_receiver(self, host: str) -> Callable[[bytes], None] | None:
        origins = self.headers.get_all("Origin")
        if origins is not None and origins != [f"http://{host}"]:
            self.send_text(HTTPStatus.FORBIDDEN, "foreign origin")
        elif self.headers.get_content_type() != "application/json":
            self.send_text(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "use application/json")
        else:
            return self.mcp
        return None

    def mcp(self, body: bytes) -> None:
        signed = {name: self.headers.get_all(name) for name in callers.HEADERS}
        status, reply, opened = self.server.hub.rpc_session(body, self.headers.get("Mcp-Session-Id") or "", (self.command, self.path, signed))
        if reply is not None:
            self.send(status, "application/json", json.dumps(reply).encode(), {"Content-Security-Policy": PLAIN_CSP, **({"Mcp-Session-Id": opened} if opened else {})})
            return
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()
