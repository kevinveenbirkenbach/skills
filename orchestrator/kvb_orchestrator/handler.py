from __future__ import annotations

import datetime
import functools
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
    galaxy,
    harbour,
    oidc,
    principalcalls,
    runnerdoor,
    sso,
)
from .accounts_io import Transfer
from .admitting import ADMISSION_ROUTE, ADMISSIONS_ROUTE
from .agentsettings import LINES_READS, LINES_ROUTE
from .agentstarting import START_ACTIONS
from .boardlimits import BOARD_ACTIONS, BOARD_ROUTE
from .cardpages import CARD_KINDS
from .channels import CHANNEL_ACTIONS, CHANNELS_READS
from .circles import CIRCLES_READS
from .cloudagents import CLOUD_ROUTE, PACKAGES_ROUTE
from .cloudordering import ORDER_ACTIONS, ORDERS_ROUTE
from .connections import (
    CALLBACK_ROUTE,
    CONNECT_ACTIONS,
    CONNECTIONS_ROUTE,
    JOBS_ROUTE,
    STATUS_ROUTE,
)
from .containers import CONTAINERS_ROUTE
from .diffs import DIFF_BODY_LIMIT
from .engines import INPUT_LIMIT, STT_LIMIT
from .errors import ToolError, Unsigned
from .exchange import MATCH_READS, PLAIN_CSP, Exchange
from .externalagents import EXTERNAL_ACTIONS, EXTERNAL_READS
from .fields import single
from .flowing import FLOW_ACTIONS, FLOWS_ROUTE
from .flowtime import FLOW_ROUTE
from .following import FOLLOW_ACTIONS
from .github import GITHUB, history_served
from .github import served as github_served
from .handover import RETRY_ACTIONS
from .hostpair import HOST_OFFER, HOST_ROUTE, PAIR_ACTIONS, hostkey
from .humans import (
    AVATAR_ROUTE,
    HUMAN_ACTIONS,
    HUMANS_ROUTE,
    HUMANS_WANTED,
    MATRIX_CLIENT,
    MATRIX_JOBS,
)
from .instances import served as openproject_served
from .jobcancel import CANCEL_ACTIONS
from .leaks import LEAK_ACTIONS
from .livechecks import CHECK_ACTIONS, CHECKS_ROUTE
from .livechecks import WANTED_ROUTE as CHECKS_WANTED
from .mailmessages import MAIL_CLIENT, MAIL_JOBS
from .memory import MEMORY_ROUTE
from .memory import view as memory_view
from .needsyou import NEEDS_ACTIONS
from .notecover import NOTE_ACTIONS
from .notes import NOTES_READS, NOTES_ROUTE
from .openproject import OPENPROJECT
from .pageplace import HEADERS as PLACE_HEADERS
from .passkeyswitch import SWITCH_ACTIONS
from .principals import PRINCIPAL_ACTIONS, PRINCIPAL_JOBS, PRINCIPAL_REPORT
from .rates import rated
from .rendering import FRAME_CSP
from .resources import RESOURCES, sampled
from .reviewing import WITHDRAW_ROUTE
from .scores import scored
from .seen import OPERATOR
from .skillindex import SKILLS_INDEX, served
from .usage import usage_with_mail
from .vendorfiles import VENDOR
from .wiplimit import WIP_ROUTE

BODY_LIMIT = 1 << 20
UPLOAD_LIMIT = 50 << 20
PAGE_CSP = "sandbox allow-scripts; frame-ancestors 'none'"
SETTINGS_ROUTE = "/api/settings"
TTS_ROUTE = "/api/tts"
WAV_TYPE = "audio/wav"
STT_ROUTE = "/api/stt"
ROUTE = re.compile(r"/reviews/([0-9a-f]{16})/(page|files|approve|reject)")
CARD_ROUTE = re.compile(rf"/api/cards/({'|'.join(CARD_KINDS)})/([0-9a-f]{{16}})")
PICTURE_ROUTE = re.compile(r"/api/pictures/([0-9a-f]{16})/([1-9][0-9]?)")
PAGE_GONE = "The page of this card left the store. Its question, answer and signature stay."
ITEM = re.compile(r"/api/(asks|decisions)/([0-9a-f]{16})(?:/(allow|deny))?")
ENTRY = re.compile(r"/api/stream/([0-9]{1,12})")
BOARD = re.compile(r"/api/board/([a-z-]{1,32})")
UPLOADS = "/api/uploads"
CLOSED_ROUTE = "/api/match/closed"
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
PROOF_ROUTE = re.compile(r"/api/reviews/([0-9a-f]{16})")
SIGN_ROUTE = "/api/sign"
RULE_SIGN_ROUTE = "/api/rules/sign"
RULE_MATCH_ROUTE = "/api/rules/match"
RULE_SUGGEST_ROUTE = "/api/rules/suggest"
RULE_ASSIST_ROUTE = "/api/rules/assist"
RULE_ASSIST_JOB = re.compile(r"/api/rules/assist/([0-9a-f]{16})")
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
HEADS_WANTED_ROUTE = "/api/github/heads"
SOURCES_ROUTE = "/api/sources"
SOURCE_ACTIONS_ROUTE = "/api/sources/actions"
SOURCE_WANT_ROUTE = "/api/sources/want"
SOURCE_WANTED_ROUTE = "/api/sources/wanted"
SOURCE_UNDO = re.compile(r"/api/sources/undo/([0-9a-f]{16})")
ENCODER_ROUTE = "/gibberlink"
VENDOR_ROUTE = re.compile(r"/vendor/([a-z0-9.-]{1,64})")
STATIC_ROUTE = re.compile(r"/static/([^/]{1,64})")
VOICE_ROUTE = "/api/voice"
VOICE_ITEM = re.compile(r"/api/voice/([0-9a-f]{16})(\.wav)?")
MESSAGE_SIGN_ROUTE = "/api/messages/sign"
MESSAGE_PARTS_ROUTE = "/api/messages/parts"
BOARD_SIGN_ROUTE = "/api/board/sign"
SETTINGS_SIGN_ROUTE = "/api/settings/sign"
CHOICES_ROUTE = "/api/choices"
CHOICES_SIGN_ROUTE = "/api/choices/sign"
DIFF_ROUTE = re.compile(r"/api/diffs/(review|ask)/([0-9a-f]{16})")
IMAGE_ROUTE = re.compile(r"/api/diffs/(review|ask)/([0-9a-f]{16})/images(?:/([0-9a-f]{40}|[0-9a-f]{64}))?")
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
MARKS_ROUTE = "/api/match/marks"
JOB_LOG_POSTS = {"/api/queue/logs": "job_logs", "/api/queue/log/sign": "sign_job_log", "/api/queue/log/open": "open_job_log", "/api/queue/log/read": "read_job_log", "/api/queue/log/close": "close_job_log", "/api/queue/log/tail": "tail_job_log"}
QUIET_POSTS = ("/api/queue/logs", "/api/queue/log/read", "/api/queue/log/tail", OPENED_ROUTE, MARKS_ROUTE, ASK_RAN)
SESSION_FREE = (sso.LOGIN_ROUTE, sso.CALLBACK_ROUTE, CALLBACK_ROUTE, "/mcp")
SIGNED_JOBS = {JOBS_ROUTE: "connect_jobs", PRINCIPAL_JOBS: "principal_jobs", MAIL_JOBS: "mail_jobs", MATRIX_JOBS: "matrix_jobs"}
CLIENT_GETS = (*MATCH_READS, *SIGNED_JOBS, HOST_ROUTE, HUMANS_WANTED,"/api/runner/jobs", runnerdoor.PREVIEWS_ROUTE, PR_WANTED_ROUTE, HEADS_WANTED_ROUTE, SOURCE_WANTED_ROUTE, CHECKS_WANTED, ADMISSIONS_ROUTE, galaxy.WANTED_ROUTE)
CLIENT_POSTS = (*HOOK_POSTS, *LOCAL_POSTS, STATUS_ROUTE, PRINCIPAL_REPORT, HOST_OFFER, *runnerdoor.RECORDS, galaxy.FACTS_ROUTE)
VIEWS = {HUMANS_ROUTE: "humans_page", FLOWS_ROUTE: "flows_view", BOARD_ROUTE: "operator_board", WIP_ROUTE: "wip_view", CHECKS_ROUTE: "live_checks", PACKAGES_ROUTE: "packages_page"}
COOKIE_VALUE = re.compile(r"[A-Za-z0-9_-]{16,128}")
ACTION_POSTS = (*JOB_LOG_POSTS, ACCOUNTS_ROUTE, *ACCOUNTS_IMPORT, ACCOUNT_PIN_ROUTE, ACCOUNT_PIN_SIGN_ROUTE, *NOTE_ACTIONS, SCHEDULES_ROUTE, NOTES_ROUTE, LINES_ROUTE, LIMITS_SIGN_ROUTE, MACHINE_ROUTE, MACHINE_SIGN_ROUTE, OPENED_ROUTE, MARKS_ROUTE, "/api/rules", "/api/nl", SETTINGS_ROUTE, TTS_ROUTE, STT_ROUTE, SIGN_ROUTE, RULE_SIGN_ROUTE, RULE_MATCH_ROUTE, RULE_SUGGEST_ROUTE, RULE_ASSIST_ROUTE, CLEANUP_ROUTE, MASTER_ROUTE, MASTER_PLAN_ROUTE, OFFICES_ROUTE, TASKS_ROUTE, VOICE_ROUTE, MESSAGE_SIGN_ROUTE, MESSAGE_PARTS_ROUTE, SETTINGS_SIGN_ROUTE, CHOICES_ROUTE, CHOICES_SIGN_ROUTE, GATES_ROUTE, QUEUE_ROUTE, GITHUB_ACTIONS_ROUTE, SOURCE_ACTIONS_ROUTE, SOURCE_WANT_ROUTE, PRUNE_ROUTE, DISMISS_ROUTE, TOKEN_ROUTE, CONNECT_ROUTE, *FIREWALL_POSTS, *NEEDS_ACTIONS, *CANCEL_ACTIONS, *RETRY_ACTIONS, *LEAK_ACTIONS, *START_ACTIONS, *ORDER_ACTIONS, *BOARD_ACTIONS, *CHECK_ACTIONS, *galaxy.ANSWERS)


class Handler(Exchange):
    def speak(self, body: bytes) -> None:
        headers = {"Content-Security-Policy": PLAIN_CSP}
        hub = self.server.hub
        self.attempt(lambda: hub.speech.synthesize(body, hub.speech_gate.admit), lambda wav: self.send(HTTPStatus.OK, WAV_TYPE, wav, headers))

    def hear(self, body: bytes) -> None:
        self.answer(lambda: self.server.hub.speech.transcribe(body), HTTPStatus.OK)

    def export_accounts(self) -> None:
        self.attempt(lambda: Transfer(self.server.hub.accounts).exported(single(self.query(), "format") or "", datetime.date.today()), self.send_file)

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
            that hold code and no data, the Harbour's atlas tiles, poses and galaxy
            models that hold art and no data (317, 346, 407), MCP, the hooks, the host-signed routes, the runner, the client
            reads, the principals' token- and key-signed calls (318) and the review
            withdraw (245). Chosen by route and method, never by a header.
        """
        if path in SESSION_FREE or VENDOR_ROUTE.fullmatch(path) or STATIC_ROUTE.fullmatch(path) or any(route.fullmatch(path) for route in (harbour.TILE_ROUTE, harbour.POSE_ROUTE, harbour.MODEL_ROUTE)):
            return True
        if self.command == "GET":
            item = ITEM.fullmatch(path)
            return path in CLIENT_GETS or bool(item and item.group(3) is None) or PROOF_ROUTE.fullmatch(path) is not None
        return self.command == "POST" and (path in CLIENT_POSTS or any(route.fullmatch(path) is not None for route in (MATRIX_CLIENT, MAIL_CLIENT, runnerdoor.JOB_ROUTE, ADMISSION_ROUTE, principalcalls.ROUTE, WITHDRAW_ROUTE, enrolment.ROUTE)))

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

    def see_other(self, location: str, cookie: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        for name, value in {"Location": location, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Length": "0", **({"Set-Cookie": cookie} if cookie else {})}.items():
            self.send_header(name, value)
        self.end_headers()

    def sso_page(self, status: HTTPStatus, title: str, message: str, onward: str, cookie: str) -> None:
        headers = {"Content-Security-Policy": sso.PAGE_CSP, "X-Frame-Options": "DENY", **({"Set-Cookie": cookie} if cookie else {})}
        self.send(status, "text/html; charset=utf-8", sso.sso_page(title, message, onward), headers)

    def sso_login(self, host: str) -> None:
        """Args:
            host: the Host the browser named; the login starts on
                localhost:<port> only, where the callback lands, so the
                flow cookie goes along.
        """
        local = f"localhost:{self.server.hub.public_port}"
        if host != local:
            self.see_other(f"http://{local}{sso.LOGIN_ROUTE}", "")
            return
        try:
            authorize, binding = self.server.hub.sso_start(self.cookie(sso.SESSION_COOKIE), time.time())
        except oidc.Refused as refusal:
            self.sso_page(HTTPStatus.SERVICE_UNAVAILABLE, "Sign-in not possible", str(refusal), "", "")
            return
        self.see_other(authorize, sso.flow_cookie(binding))

    def sso_callback(self) -> None:
        hub = self.server.hub
        try:
            token, cookie, record = hub.sso_finish(self.query(), self.cookie(sso.FLOW_COOKIE), time.time())
        except (oidc.Refused, ToolError) as refusal:
            self.sso_page(HTTPStatus.FORBIDDEN, "Not signed in", str(refusal), sso.LOGIN_ROUTE, "")
            return
        nonce = secrets.token_urlsafe(18)
        headers = {"Content-Security-Policy": sso.SIGNED_IN_CSP.format(nonce), "X-Frame-Options": "DENY", **({"Set-Cookie": sso.session_cookie(cookie, sso.ABSOLUTE_SECONDS)} if cookie else {})}
        self.send(HTTPStatus.OK, "text/html; charset=utf-8", sso.signed_in_page(record["name"], token, nonce), headers)

    def sso_logout(self, _body: bytes) -> None:
        hub = self.server.hub
        payload = hub.sso_logout(hub.sso_session(self.token(), self.cookie(sso.SESSION_COOKIE), time.time()))
        self.send(HTTPStatus.OK, "application/json", json.dumps(payload).encode(), {"Content-Security-Policy": PLAIN_CSP, "Set-Cookie": sso.session_cookie("", 0)})

    def sso_status(self) -> None:
        hub = self.server.hub
        self.answer(lambda: hub.sso_view(hub.sso_session(self.token(), self.cookie(sso.SESSION_COOKIE), time.time())), HTTPStatus.OK)

    def replay_voice(self, note_id: str) -> None:
        headers = {"Content-Security-Policy": PLAIN_CSP}
        self.attempt(lambda: self.server.hub.voice_notes.audio(note_id), lambda wav: self.send(HTTPStatus.OK, WAV_TYPE, wav, headers))

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        hub = self.server.hub
        route = ROUTE.fullmatch(path)
        item = ITEM.fullmatch(path)
        card = CARD_ROUTE.fullmatch(path)
        shown = PICTURE_ROUTE.fullmatch(path)
        entry = ENTRY.fullmatch(path)
        proof = PROOF_ROUTE.fullmatch(path)
        vendored = VENDOR_ROUTE.fullmatch(path)
        bundled = STATIC_ROUTE.fullmatch(path)
        tile = harbour.TILE_ROUTE.fullmatch(path)
        posed = harbour.POSE_ROUTE.fullmatch(path)
        modelled = harbour.MODEL_ROUTE.fullmatch(path)
        cleanup = CLEANUP_STATE.fullmatch(path)
        master = MASTER_STATE.fullmatch(path)
        office = OFFICE_STATE.fullmatch(path)
        voice = VOICE_ITEM.fullmatch(path)
        diff = DIFF_ROUTE.fullmatch(path)
        image = IMAGE_ROUTE.fullmatch(path)
        whole = FILE_ROUTE.fullmatch(path)
        firewall = self.firewall_reader(path)
        host = self.host()
        if host is None:
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden host")
        elif not self.admitted(path):
            return
        elif path == sso.LOGIN_ROUTE:
            self.sso_login(host)
        elif path == sso.CALLBACK_ROUTE:
            self.sso_callback()
        elif path == sso.SSO_ROUTE:
            self.sso_status()
        elif path == "/":
            self.index()
        elif path == ENCODER_ROUTE:
            self.encoder()
        elif firewall:
            self.answer(firewall, HTTPStatus.OK)
        elif diff:
            self.answer(lambda: hub.diff_of(diff.group(1), diff.group(2)), HTTPStatus.OK)
        elif image and image.group(3):
            self.attempt(lambda: hub.image_of(*image.groups()), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP}))
        elif image:
            self.answer(lambda: hub.images_of(image.group(1), image.group(2)), HTTPStatus.OK)
        elif whole and whole.group(3):
            self.frame(whole.group(1), whole.group(2))
        elif whole:
            self.answer(lambda: hub.file_of(whole.group(1), whole.group(2), self.query()), HTTPStatus.OK)
        elif vendored and vendored.group(1) in VENDOR:
            self.vendored(*VENDOR[vendored.group(1)])
        elif bundled:
            self.bundled(bundled.group(1))
        elif tile:
            self.attempt(lambda: harbour.picture(hub.templates, harbour.Tile(*tile.groups())), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": harbour.CACHE}))
        elif posed:
            self.attempt(lambda: harbour.pose(hub.templates, *posed.groups()), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": harbour.CACHE}))
        elif modelled:
            self.attempt(lambda: harbour.model(hub.templates, *modelled.groups()), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP, "Cache-Control": harbour.CACHE}))
        elif path in galaxy.READS:
            self.answer(lambda: galaxy.READS[path](self), HTTPStatus.OK)
        elif voice and voice.group(2):
            self.replay_voice(voice.group(1))
        elif voice:
            self.answer(lambda: hub.voice_notes.get(voice.group(1)), HTTPStatus.OK)
        elif cleanup:
            self.answer(lambda: hub.cleanup_state(cleanup.group(1)), HTTPStatus.OK)
        elif master:
            self.answer(lambda: hub.master_state(master.group(1)), HTTPStatus.OK)
        elif path == MASTER_ROUTE:
            self.answer(hub.master_view, HTTPStatus.OK)
        elif office:
            self.answer(lambda: hub.office_state(office.group(1)), HTTPStatus.OK)
        elif proof:
            self.answer(lambda: hub.review_proof(proof.group(1)), HTTPStatus.OK)
        elif path == "/api/state":
            self.attempt(lambda: hub.window(self.query()), lambda body: self.send_body(HTTPStatus.OK, body))
        elif path == "/api/stream":
            self.answer(lambda: hub.stream(self.query()), HTTPStatus.OK)
        elif path == "/api/events":
            self.attempt(lambda: hub.events(self.query()), self.send_tagged)
        elif path == "/api/tree":
            self.answer(hub.repositories, HTTPStatus.OK)
        elif path == QUEUE_ROUTE:
            self.answer(hub.queue_view, HTTPStatus.OK)
        elif path == LIMITS_ROUTE:
            self.answer(hub.limits_view, HTTPStatus.OK)
        elif path == MACHINE_ROUTE:
            self.answer(hub.machine_view, HTTPStatus.OK)
        elif path == "/api/skills":
            self.answer(lambda: served(hub.tree.file.with_name(SKILLS_INDEX)), HTTPStatus.OK)
        elif path in MATCH_READS:
            self.match_read(path)
        elif path == CLOSED_ROUTE:
            self.answer(hub.match_closed, HTTPStatus.OK)
        elif path == ACCOUNTS_ROUTE:
            self.answer(lambda: hub.accounts.view(time.time()), HTTPStatus.OK)
        elif path == ACCOUNTS_EXPORT:
            self.export_accounts()
        elif path in VIEWS:
            self.answer(getattr(hub, VIEWS[path]), HTTPStatus.OK)
        elif path == FLOW_ROUTE:
            self.answer(lambda: hub.flow_view(self.query()), HTTPStatus.OK)
        elif AVATAR_ROUTE.fullmatch(path):
            self.avatar(AVATAR_ROUTE.fullmatch(path).group(1))
        elif path == CONNECTIONS_ROUTE:
            self.answer(hub.connections_view, HTTPStatus.OK)
        elif path == CALLBACK_ROUTE:
            self.oauth_callback()
        elif path in EXTERNAL_READS:
            self.answer(getattr(hub, EXTERNAL_READS[path]), HTTPStatus.OK)
        elif path == HOST_ROUTE:
            self.answer(hub.host_view, HTTPStatus.OK)
        elif path in SIGNED_JOBS:
            if self.client():
                self.host_signed(b"", getattr(hub, SIGNED_JOBS[path]))
            else:
                self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the host clients call with the X-Kvb-Orchestrator header and no origin only")
        elif path == HUMANS_WANTED:
            if self.client():
                self.answer(hub.human_wanted, HTTPStatus.OK)
            else:
                self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the host clients call with the X-Kvb-Orchestrator header and no origin only")
        elif path in CHANNELS_READS:
            self.answer(lambda: getattr(hub, CHANNELS_READS[path])(self.query()), HTTPStatus.OK)
        elif path == GITHUB_ROUTE:
            self.answer(lambda: {**github_served(hub.kept / GITHUB, hub.settings.get()["github"]["mig"]), "actions": hub.github_actions()}, HTTPStatus.OK)
        elif path == CLOUD_ROUTE:
            self.answer(hub.cloud_agents, HTTPStatus.OK)
        elif path == ORDERS_ROUTE:
            self.answer(hub.cloud_orders, HTTPStatus.OK)
        elif path == OPENPROJECT_ROUTE:
            self.answer(lambda: openproject_served(hub.kept / OPENPROJECT), HTTPStatus.OK)
        elif path == SOURCES_ROUTE:
            self.answer(hub.source_view, HTTPStatus.OK)
        elif path == GITHUB_HISTORY_ROUTE:
            self.answer(lambda: history_served(hub.kept / GITHUB, hub.span(self.query(), time.time())), HTTPStatus.OK)
        elif path == "/api/resources":
            self.answer(lambda: sampled(hub.kept / RESOURCES, hub.span(self.query(), time.time())), HTTPStatus.OK)
        elif path == USAGE_ROUTE:
            self.answer(lambda: usage_with_mail(hub.kept / RESOURCES, hub.council, self.query(), time.time()), HTTPStatus.OK)
        elif path == "/api/scores":
            self.answer(lambda: scored(hub.council, hub.scripts.skills, hub.span(self.query(), time.time())), HTTPStatus.OK)
        elif path == "/api/rates":
            self.answer(lambda: rated(hub.council, hub.kept, (now := time.time()), hub.span(self.query(), now)), HTTPStatus.OK)
        elif path == VIEW_ROUTE:
            self.answer(hub.view_store.get, HTTPStatus.OK)
        elif path == "/api/subagents":
            self.answer(lambda: hub.subagents(self.query()), HTTPStatus.OK)
        elif path == RULE_ASSIST_ROUTE:
            self.answer(hub.assist_choices, HTTPStatus.OK)
        elif assisted := RULE_ASSIST_JOB.fullmatch(path):
            self.answer(lambda: hub.assist_reply(assisted.group(1)), HTTPStatus.OK)
        elif path == AUDIT_ROUTE:
            self.answer(lambda: hub.audit_page(self.query()), HTTPStatus.OK)
        elif path == FILE_AUDIT_ROUTE:
            self.answer(lambda: hub.file_audit(self.query()), HTTPStatus.OK)
        elif path == DATA_ROUTE:
            self.answer(lambda: hub.data_view(self.query()), HTTPStatus.OK)
        elif path == MODELS_ROUTE:
            self.answer(hub.models_view, HTTPStatus.OK)
        elif path == ROUTING_ROUTE:
            self.answer(hub.routing_view, HTTPStatus.OK)
        elif path == CONTAINERS_ROUTE:
            self.answer(hub.containers_view, HTTPStatus.OK)
        elif path in CIRCLES_READS:
            self.answer(lambda: getattr(hub, CIRCLES_READS[path])(self.query()), HTTPStatus.OK)
        elif path in LINES_READS:
            self.answer(lambda: getattr(hub, LINES_READS[path])(self.query()), HTTPStatus.OK)
        elif path in NOTES_READS:
            self.answer(lambda: getattr(hub, NOTES_READS[path])(self.query()), HTTPStatus.OK)
        elif path == MEMORY_ROUTE:
            self.answer(memory_view, HTTPStatus.OK)
        elif path in ("/api/runner/jobs", runnerdoor.PREVIEWS_ROUTE, PR_WANTED_ROUTE, HEADS_WANTED_ROUTE, SOURCE_WANTED_ROUTE, CHECKS_WANTED, ADMISSIONS_ROUTE, galaxy.WANTED_ROUTE):
            if self.client():
                self.answer({"/api/runner/jobs": hub.runner_jobs, runnerdoor.PREVIEWS_ROUTE: hub.preview_rows, PR_WANTED_ROUTE: hub.pr_wanted, HEADS_WANTED_ROUTE: hub.heads_wanted, SOURCE_WANTED_ROUTE: hub.details_wanted, CHECKS_WANTED: hub.checks_wanted, ADMISSIONS_ROUTE: hub.admission_list, galaxy.WANTED_ROUTE: functools.partial(galaxy.wanted, hub)}[path], HTTPStatus.OK)
            else:
                self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the runner calls with the X-Kvb-Orchestrator header and no origin only")
        elif entry:
            self.answer(lambda: hub.entry(int(entry.group(1))), HTTPStatus.OK)
        elif item and item.group(3) is None:
            self.answer(lambda: (hub.ask_wait if item.group(1) == "asks" else hub.question_wait)(item.group(2), self.query()), HTTPStatus.OK)
        elif route and route.group(2) in STORED:
            self.stored(route.group(1), route.group(2))
        elif shown:
            self.attempt(lambda: hub.picture(shown.group(1), int(shown.group(2))), lambda found: self.send(HTTPStatus.OK, found[0], found[1], {"Content-Security-Policy": PLAIN_CSP}))
        elif card:
            self.answer(lambda: hub.opened_card(card.group(1), card.group(2)), HTTPStatus.OK)
        elif route or item or path in ("/mcp", sso.LOGOUT_ROUTE) or path in POSTS or path in ACTION_POSTS or BOARD.fullmatch(path) or self.posted(path):
            self.not_allowed()
        else:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")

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
        if path in galaxy.ANSWERS:
            return lambda body: galaxy.ANSWERS[path](self, path, body)
        guarded = {**HUMAN_ACTIONS, **CHANNEL_ACTIONS, **CONNECT_ACTIONS, **FLOW_ACTIONS, **FOLLOW_ACTIONS, **PRINCIPAL_ACTIONS, **SWITCH_ACTIONS, **PAIR_ACTIONS, **NEEDS_ACTIONS, **CANCEL_ACTIONS, **RETRY_ACTIONS, **LEAK_ACTIONS, **EXTERNAL_ACTIONS, **callers.CALLER_ACTIONS, **START_ACTIONS, **ORDER_ACTIONS, **BOARD_ACTIONS, **CHECK_ACTIONS, **NOTE_ACTIONS, SOURCE_WANT_ROUTE: "want_details"}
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
            method = getattr(Transfer(hub.accounts), ACCOUNTS_IMPORT[path])
            return lambda body: self.answer(lambda: method(body), HTTPStatus.OK)
        if path == ACCOUNT_PIN_SIGN_ROUTE:
            return lambda body: self.answer(lambda: hub.accounts.sign_pin(body, hub.challenge_for), HTTPStatus.OK)
        if path == ACCOUNT_PIN_ROUTE:
            return lambda body: self.answer(lambda: hub.accounts.pin(body, hub.operator_proven, time.time()), HTTPStatus.OK)
        if account and account.group(2) == "calibrate":
            return lambda body: self.answer(lambda: hub.accounts.calibrate(account.group(1), body, time.time()), HTTPStatus.OK)
        if account:
            return lambda _body: self.answer(lambda: hub.accounts.drop(account.group(1)), HTTPStatus.OK)
        if path == LINES_ROUTE:
            return lambda body: self.answer(lambda: hub.save_agent_lines(body), HTTPStatus.OK)
        if path == NOTES_ROUTE:
            return lambda body: self.answer(lambda: hub.save_notes(body), HTTPStatus.OK)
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
        if path == MARKS_ROUTE:
            return lambda body: self.answer(lambda: hub.match_marks(body, self.operator()), HTTPStatus.OK)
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
        if path == MESSAGE_PARTS_ROUTE:
            return lambda body: self.answer(lambda: hub.message_parts(body), HTTPStatus.OK)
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
        return any(pattern.fullmatch(path) for pattern in (INBOX_ROUTE, UNDO_ROUTE, RULE_ROUTE, REQUEST_ROUTE, runnerdoor.JOB_ROUTE, ADMISSION_ROUTE, FIREWALL_DROP, REVEAL_ROUTE, ACCOUNT_ITEM, SOURCE_UNDO))

    def runner(self, path: str, body: bytes) -> None:
        run = runnerdoor.run_of(self.server.hub, path, body)
        if runnerdoor.signed(self.server.hub, path, body):
            self.host_signed(body, run)
        else:
            self.answer(run, HTTPStatus.OK)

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
        if MAIL_CLIENT.fullmatch(path):
            if self.client():
                return lambda body: self.host_signed(body, lambda: self.server.hub.mail_client(path, body))
            self.send_text(HTTPStatus.FORBIDDEN, "forbidden: the mail client calls with the X-Kvb-Orchestrator header and no origin only")
            return None
        if runnerdoor.taken(path):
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
        length = self.body_length({UPLOADS: UPLOAD_LIMIT, STT_ROUTE: INPUT_LIMIT, VOICE_ROUTE: STT_LIMIT, "/mcp": DIFF_BODY_LIMIT, "/api/asks": DIFF_BODY_LIMIT, runnerdoor.PREVIEWS_ROUTE: DIFF_BODY_LIMIT, galaxy.FACTS_ROUTE: galaxy.FACTS_LIMIT}.get(path, BODY_LIMIT))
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
                self.dropped()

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
                try:
                    self.answer(lambda: self.server.hub.view_store.patch(body), HTTPStatus.OK)
                finally:
                    self.dropped()

    def index(self) -> None:
        nonce = secrets.token_urlsafe(18)
        page, csp = self.server.hub.render(nonce)
        headers = {"Content-Security-Policy": csp, "X-Frame-Options": "DENY", **PLACE_HEADERS}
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
        if reviews.get(review_id) is None:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
            return
        if not path.is_file():
            self.send_text(HTTPStatus.GONE, PAGE_GONE)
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
        status, reply, opened = self.server.hub.rpc_session(body, self.headers.get("Mcp-Session-Id") or "", (self.command, self.path, signed, self.connected))
        if reply is not None:
            self.send(status, "application/json", json.dumps(reply).encode(), {"Content-Security-Policy": PLAIN_CSP, **({"Mcp-Session-Id": opened} if opened else {})})
            return
        self.dropped()
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()
