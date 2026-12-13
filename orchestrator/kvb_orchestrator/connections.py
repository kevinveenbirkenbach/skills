from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError
from .fields import decode, expect
from .github import GITHUB, GITHUB_FILE
from .hostpair import UNPAIRED
from .humans import GRAVATAR_KEY, LOGIN, sample
from .openproject import sources
from .records import epoch, read_json, write_atomic
from .signed import signing

CONNECTIONS_ROUTE = "/api/connections"
STATUS_ROUTE = "/api/connect/status"
JOBS_ROUTE = "/api/connect/jobs"
TOKEN_SIGN = "/api/connect/openproject/token/sign"
TOKEN_ROUTE = "/api/connect/openproject/token"
OAUTH_SIGN = "/api/connect/openproject/oauth/sign"
OAUTH_ROUTE = "/api/connect/openproject/oauth"
CALLBACK_ROUTE = "/api/connect/openproject/callback"
CODE_ROUTE = "/api/connect/openproject/code"
SERVICE_TOKEN_SIGN = "/api/connect/token/sign"
SERVICE_TOKEN_ROUTE = "/api/connect/token"
LOGIN_SIGN = "/api/connect/matrix/login/sign"
LOGIN_ROUTE = "/api/connect/matrix/login"
ACCOUNT_SIGN = "/api/connect/openproject/account/sign"
ACCOUNT_ROUTE = "/api/connect/openproject/account"
ACCOUNT_CANCEL = "/api/connect/openproject/account/cancel"
CONNECT_ACTIONS = {
    TOKEN_SIGN: "sign_openproject_token", TOKEN_ROUTE: "connect_openproject_token", OAUTH_SIGN: "sign_openproject_oauth", OAUTH_ROUTE: "start_openproject_oauth",
    SERVICE_TOKEN_SIGN: "sign_service_token", SERVICE_TOKEN_ROUTE: "connect_service_token", LOGIN_SIGN: "sign_matrix_login", LOGIN_ROUTE: "connect_matrix_login",
    CODE_ROUTE: "connect_openproject_code", ACCOUNT_SIGN: "sign_openproject_account", ACCOUNT_ROUTE: "confirm_openproject_account", ACCOUNT_CANCEL: "cancel_openproject_account",
}
ACCOUNT_KIND = "connect-account"
ACCOUNT_FIELDS = ("service", "url", "client_id", "account", "nonce")
NO_PENDING = "no OpenProject sign-in waits for confirmation: sign in again from the account popup"
STATUS_FILE = "connections.json"
CONNECT_KIND = "connect"
SERVICES = ("matrix", "openproject", "github")
METHODS = ("token", "oauth")
SERVICE_METHODS = {"matrix": ("token", "password"), "openproject": ("token", "oauth"), "github": ("token",)}
ITEM_KEYS = ("kind", "service", "method", "url", "credential")
GITHUB_URL = "https://github.com"
MATRIX_HOMESERVER = "https://matrix.infinito.nexus"
OAUTH_CLIENT = "infinito-hub"
LABELS = {"matrix": "Matrix", "openproject": "OpenProject", "github": "GitHub"}
POLL_SECONDS = 60
FLOW_SECONDS = 600
JOB_SECONDS = 900
FLOWS_LIMIT = 8
SPENT = "connection: this setup was sent before; start it again"
NONCE =re.compile(r"[A-Za-z0-9_-]{43}")
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
TOKEN =re.compile(r"[\x21-\x7e]{8,512}")
MATRIX_USER = re.compile(r"@?[a-z0-9._=/+-]{1,255}(?::[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?)?")
CLIENT_ID = re.compile(r"[A-Za-z0-9._~-]{8,200}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ACCOUNT = re.compile(r"[^\x00-\x1f\x7f]{1,200}")
REASON_LIMIT = 300
SCOPE = "api_v3"
CALLBACK_CSP = "default-src 'none'; frame-ancestors 'none'"
SEALING_CSP = "default-src 'none'; script-src 'nonce-{0}'; style-src 'nonce-{0}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
CODE_PURPOSE = "oauth-code"
NOT_REPORTED = "the host client kvb-orchestrator-connections has not reported yet"


def connect_item(method: str, url: str, credential: str, service: str = "openproject", account: str = "", nonce: str = "", challenge: str = "") -> dict:
    """Args:
        method: token for a pasted token, oauth for an OpenProject
            authorization code flow with PKCE, password for a Matrix
            sign-in with user name and password.
        url: the https base of the service (GITHUB_URL for GitHub).
        credential: for token and password hostkey.sealed_digest() of the
            secret the page sealed, for oauth the OAuth client id.
        service: matrix, openproject or github.
        account: the Matrix user name of a password sign-in, so the passkey
            prompt names whom it signs for; unused otherwise.
        nonce: the random nonce the page drew for this setup, spent by its
            first accepted proof; an OAuth flow's state is its nonce.
        challenge: an OAuth flow's PKCE S256 challenge, the sha256 of the
            verifier the page sealed to the host client, which checks the
            verifier it opens against it; unused otherwise.

    Returns:
        The item the operator's passkey signs; the host client checks the
        same signature again before it stores anything in the Secret
        Service, so a forged hub job stores nothing.
    """
    extra = {"account": account} if method == "password" else {"challenge": challenge} if method == "oauth" else {}
    return {"kind": CONNECT_KIND, "service": service, "method": method, "url": url, "credential": credential, "nonce": nonce, **extra}


def connect_problem(item: object) -> str | None:
    method = item.get("method") if isinstance(item, dict) else None
    keys = (*ITEM_KEYS, "nonce", *(("account",) if method == "password" else ("challenge",) if method == "oauth" else ()))
    if not isinstance(item, dict) or set(item) != set(keys) or item.get("kind") != CONNECT_KIND or not all(isinstance(item[key], str) for key in keys):
        return f"a connection holds exactly {', '.join(keys)} as text with kind {CONNECT_KIND}"
    if item["method"] not in SERVICE_METHODS.get(item["service"], ()):
        return "service and method must be one of " + ", ".join(f"{name} {method}" for name, methods in SERVICE_METHODS.items() for method in methods)
    if not sources.URL.fullmatch(item["url"]) or (item["service"] == "github" and item["url"] != GITHUB_URL):
        return f"url must be an https base like https://openproject.example without user info, query or trailing slash ({GITHUB_URL} for GitHub)"
    if item["method"] == "password" and not MATRIX_USER.fullmatch(item["account"]):
        return "account must be a Matrix user name such as kevin or @kevin:matrix.example"
    if not NONCE.fullmatch(item["nonce"]):
        return "nonce must be 43 base64url characters the page drew for this setup"
    if item["method"] == "oauth" and not CHALLENGE.fullmatch(item["challenge"]):
        return "challenge must be the base64url S256 challenge of the PKCE verifier"
    shaped = CLIENT_ID.fullmatch(item["credential"]) if item["method"] == "oauth" else DIGEST.fullmatch(item["credential"])
    return signing.hidden_problem(item, CONNECT_KIND) if shaped else "credential must be the sha256 of the sealed token or password, or the OAuth client id"


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def redirect_uri(port: int) -> str:
    return f"http://localhost:{port}{CALLBACK_ROUTE}"


def authorize_url(url: str, client_id: str, redirect: str, state: str, challenge: str) -> str:
    """Args:
        challenge: pkce_challenge() of the verifier the page made and sealed
            to the host client; the hub never sees the verifier.
    """
    query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": SCOPE, "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{url}/oauth/authorize?{urllib.parse.urlencode(query)}"


def reported(raw: object) -> dict:
    """Args:
        raw: one service as the host client reports it: {connected, account,
            expiry, reason, method}.

    Returns:
        Only connected, account, expiry, reason and method, each checked;
        nothing else of the report, a secret least of all, is kept.
    """
    row = raw if isinstance(raw, dict) else {}
    account = row.get("account")
    method = row.get("method")
    return {
        "connected": row.get("connected") is True, "account": account if isinstance(account, str) and ACCOUNT.fullmatch(account) else "",
        "expiry": epoch(row.get("expiry")), "reason": str(row.get("reason") or "")[:REASON_LIMIT], "method": method if method in METHODS else "",
    }


def pending_of(raw: object, now: float) -> dict | None:
    """Args:
        raw: the OpenProject sign-in the host client holds pending, as it
            reports it: {nonce, url, client_id, account, expires}, account
            the login OpenProject names.

    Returns:
        Those fields, each checked, while the sign-in has not expired; None
        otherwise. The tokens stay on the host and are never reported.
    """
    row = raw if isinstance(raw, dict) else {}
    texts = [row.get(name) for name in ("nonce", "url", "client_id", "account")]
    expires = row.get("expires")
    if not all(isinstance(text, str) for text in texts) or type(expires) is not int or expires <= now:
        return None
    nonce, url, client_id, account = texts
    if not (NONCE.fullmatch(nonce) and sources.URL.fullmatch(url) and CLIENT_ID.fullmatch(client_id) and ACCOUNT.fullmatch(account)):
        return None
    return {"nonce": nonce, "url": url, "client_id": client_id, "account": account, "expires": expires}


def account_item(pending: dict) -> dict:
    """Returns:
        The item the passkey signs to confirm the OpenProject account the
        host client signed in as; the host client activates the pending
        tokens only when OpenProject names this account for them again.
    """
    return {"kind": ACCOUNT_KIND, "service": "openproject", "url": pending["url"], "client_id": pending["client_id"], "account": pending["account"], "nonce": pending["nonce"]}


@dataclass
class ConnectQueue:
    """Args:
        flows: the started OAuth flows by state, in memory only.
        jobs: the connections waiting for the host client, in memory only;
            each secret in them is sealed to the paired host client, so the
            hub holds ciphertext only, and a restart drops them.
        spent: the setup nonces a passkey proof already used, each until
            its approval expires, in memory only; the page draws a fresh
            nonce per setup, so nothing is issued to an unproven caller and
            only signed setups take room here.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    flows: dict[str, dict] = field(default_factory=dict)
    jobs: dict[str, dict] = field(default_factory=dict)
    spent: dict[str, float] = field(default_factory=dict)

    def used(self, nonce: str, now: float) -> bool:
        with self.lock:
            until = self.spent.get(nonce)
        return until is not None and until > now

    def spend(self, nonce: str, until: float, now: float) -> bool:
        with self.lock:
            self.spent = {key: end for key, end in self.spent.items() if end > now}
            if nonce in self.spent:
                return False
            self.spent[nonce] = until
        return True

    def flow(self, state: str, record: dict, now: float) -> None:
        with self.lock:
            self.flows = {key: value for key, value in self.flows.items() if now - value["created"] < FLOW_SECONDS}
            if len(self.flows) >= FLOWS_LIMIT:
                raise ToolError(f"at most {FLOWS_LIMIT} OAuth flows wait at once; finish or let one expire")
            self.flows[state] = {**record, "created": now}

    def started(self, state: str, now: float) -> bool:
        with self.lock:
            record = self.flows.get(state)
        return record is not None and now - record["created"] < FLOW_SECONDS

    def finish(self, state: str, now: float) -> dict | None:
        with self.lock:
            record = self.flows.pop(state, None)
        return record if record is not None and now - record["created"] < FLOW_SECONDS else None

    def add(self, job: dict, now: float) -> str:
        job_id = secrets.token_hex(8)
        with self.lock:
            self.jobs = {key: value for key, value in self.jobs.items() if now - value["created"] < JOB_SECONDS}
            self.jobs[job_id] = {**job, "id": job_id, "created": now}
        return job_id

    def take(self) -> list[dict]:
        with self.lock:
            taken, self.jobs = list(self.jobs.values()), {}
        return taken


class Connections:
    def connections_file(self) -> Path:
        return self.humans.file.with_name(STATUS_FILE)

    def connections_view(self) -> dict:
        """Returns:
            {services, gravatar, redirect, poll, defaults, host}: per service
            connected, account, expiry, reason and method as the host client
            reported them (GitHub also connected by the token state of the
            Repos menu and named by the viewer of the GitHub sample), the
            operator's Gravatar e-mail, the OAuth redirect URI, the poll
            interval, what the setup sheets start with, the paired host
            client (host_view()) and the OpenProject sign-in that waits for
            the operator to confirm its account (pending_of()); never a
            secret.
        """
        raw = read_json(self.connections_file())
        stored = raw if isinstance(raw, dict) else {}
        rows = stored.get("services") if isinstance(stored.get("services"), dict) else {}
        services = {name: reported(rows.get(name)) if stored else {**reported(None), "reason": NOT_REPORTED} for name in SERVICES}
        scan = self.repositories()
        github = sample(self.kept / GITHUB / GITHUB_FILE)
        viewer = github.get("viewer") if isinstance(github, dict) else None
        told = services["github"]
        ready = scan.get("delete_ready") is True or told["connected"]
        scan_reason = str(scan.get("delete_reason") or scan.get("error") or "")
        services["github"] = {
            "connected": ready, "account": viewer if isinstance(viewer, str) and LOGIN.fullmatch(viewer) else told["account"], "expiry": None,
            "reason": "" if ready else ((told["reason"] if rows.get("github") else "") or scan_reason)[:REASON_LIMIT], "method": "token",
        }
        defaults = {"matrix": MATRIX_HOMESERVER, "client_id": OAUTH_CLIENT}
        return {"services": services, "t": epoch(stored.get("t")), "gravatar": self.humans.profile(GRAVATAR_KEY), "redirect": redirect_uri(self.public_port), "poll": POLL_SECONDS, "defaults": defaults,
                "host": self.host_view(), "pending": pending_of(stored.get("pending"), time.time())}

    def connection_change(self, service: str, method: str, url: object, credential: object, account: object = "", nonce: object = "", challenge: object = "") -> dict:
        texts = [value if isinstance(value, str) else "" for value in (service, url, credential, account, nonce, challenge)]
        item = connect_item(method, texts[1], texts[2], texts[0], texts[3], texts[4], texts[5])
        problem = connect_problem(item)
        if problem:
            raise ToolError(f"connection: {problem}")
        return item

    def fresh_nonce(self, nonce: str) -> None:
        if self.connects.used(nonce, time.time()):
            raise ToolError(SPENT)

    def spend_nonce(self, nonce: str, proof: dict) -> None:
        """Args:
            proof: the checked proof of the setup; the nonce stays spent
                until its approval expires, FLOW_SECONDS while signing is
                off.

        Raises:
            ToolError when a proof already used the nonce, so one setup
            queues once.
        """
        now = time.time()
        payload = proof.get("payload") if isinstance(proof.get("payload"), dict) else {}
        until = payload.get("expires") if isinstance(payload.get("expires"), int) else now + FLOW_SECONDS
        if not self.connects.spend(nonce, until, now):
            raise ToolError(SPENT)

    def signable(self, service: object, method: str, payload: dict) -> list[dict]:
        """Returns:
            The item a sign route answers a challenge for, unless its nonce
            is spent; the connect route spends it once the proof holds.
        """
        item = self.connection_change(service if isinstance(service, str) else "", method, payload["url"], payload["digest"], payload.get("user", ""), payload["nonce"], payload.get("challenge", ""))
        self.fresh_nonce(item["nonce"])
        return [item]

    def spent_item(self, service: object, method: str, url: object, digest: object, nonce: object, account: object = "", challenge: object = "") -> dict:
        """Returns:
            The item whose signature a connect route checks: its credential
            is the digest the page sent, hostkey.sealed_digest() of the
            sealed secret, which the hub and the host client check against
            the ciphertext; a spent nonce is refused before any signature
            is checked.
        """
        item = self.connection_change(service if isinstance(service, str) else "", method, url, digest, account, nonce, challenge)
        self.fresh_nonce(item["nonce"])
        return item

    def queued_secret(self, item: dict, method: str, sealed: object, proof: object) -> str:
        """Args:
            item: the spent item of the connect route.
            sealed: the secret, sealed by the page to the paired host client.
            proof: covers item.

        Returns:
            The job id: the sealed secret waits in memory for the host
            client, which alone opens it, checks its digest against the
            signed item and stores it in the Secret Service.
        """
        held = self.sealed_secret(sealed, item["credential"])
        proven = self.operator_proven(proof, item)
        self.spend_nonce(item["nonce"], proven)
        return self.connects.add({"service": item["service"], "method": method, "item": item, "proof": proven, "sealed": held}, time.time())

    def queued_token(self, payload: dict, service: object) -> dict:
        """Args:
            payload: {"url", "nonce", "digest", "sealed", "proof"}: the proof
                covers connect_item("token", url, digest, service, "", nonce).
            service: matrix, openproject or github.

        Returns:
            {"job", "status": "queued"}: the host client stores the token in
            the Secret Service within POLL_SECONDS.
        """
        item = self.spent_item(service, "token", payload["url"], payload["digest"], payload["nonce"])
        job = self.queued_secret(item, "token", payload["sealed"], payload["proof"])
        self.log.add({"kind": "approval", "title": f"{LABELS[item['service']]} token signed", "text": item["url"], "ref": {"connection": item["service"]}})
        return {"job": job, "status": "queued"}

    def sign_openproject_token(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("url", "nonce", "digest"))
        return self.challenge_for(self.signable("openproject", "token", payload))

    def connect_openproject_token(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("url", "nonce", "digest", "sealed", "proof"))
        return self.queued_token(payload, "openproject")

    def sign_service_token(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("service", "url", "nonce", "digest"))
        return self.challenge_for(self.signable(payload["service"], "token", payload))

    def connect_service_token(self, body: bytes) -> dict:
        """Args:
            body: {"service", "url", "nonce", "digest", "sealed", "proof"} of
                a Matrix, OpenProject or GitHub token, signed by its
                nonce-bound digest and sealed to the host client.
        """
        payload = decode(body)
        expect(payload, ("service", "url", "nonce", "digest", "sealed", "proof"))
        return self.queued_token(payload, payload["service"])

    def sign_matrix_login(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("url", "user", "nonce", "digest"))
        return self.challenge_for(self.signable("matrix", "password", payload))

    def connect_matrix_login(self, body: bytes) -> dict:
        """Args:
            body: {"url", "user", "nonce", "digest", "sealed", "proof"}: the
                proof covers connect_item("password", url, digest, "matrix",
                user, nonce), sealed holds the password.

        Returns:
            {"job", "status": "queued"}: the host client signs in once,
            keeps only the access token in the Secret Service and drops the
            password; the hub never holds it in clear.
        """
        payload = decode(body)
        expect(payload, ("url", "user", "nonce", "digest", "sealed", "proof"))
        item = self.spent_item("matrix", "password", payload["url"], payload["digest"], payload["nonce"], payload["user"])
        job = self.queued_secret(item, "password", payload["sealed"], payload["proof"])
        self.log.add({"kind": "approval", "title": "Matrix sign-in signed", "text": f"{item['account']} at {item['url']}", "ref": {"connection": "matrix"}})
        return {"job": job, "status": "queued"}

    def sign_openproject_oauth(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("url", "client_id", "nonce", "challenge"))
        return self.challenge_for(self.signable("openproject", "oauth", {**payload, "digest": payload["client_id"]}))

    def start_openproject_oauth(self, body: bytes) -> dict:
        """Args:
            body: {"url", "client_id", "nonce", "challenge", "verifier",
                "proof"}: the page made the PKCE verifier; the passkey signs
                its S256 challenge with the item, and the verifier comes
                sealed to the host client for "oauth-verifier:<nonce>".

        Returns:
            {"authorize", "redirect"}: the URL the operator's browser opens
            at OpenProject, with the spent nonce as state and the challenge;
            redirect is the callback OpenProject sends the code to.
        """
        payload = decode(body)
        expect(payload, ("url", "client_id", "nonce", "challenge", "verifier", "proof"))
        item = self.spent_item("openproject", "oauth", payload["url"], payload["client_id"], payload["nonce"], challenge=payload["challenge"])
        verifier = self.sealed_secret(payload["verifier"])
        proof = self.operator_proven(payload["proof"], item)
        self.spend_nonce(item["nonce"], proof)
        redirect = redirect_uri(self.public_port)
        self.connects.flow(item["nonce"], {"item": item, "proof": proof, "verifier": verifier, "redirect": redirect}, time.time())
        return {"authorize": authorize_url(item["url"], item["credential"], redirect, item["nonce"], item["challenge"]), "redirect": redirect}

    def openproject_callback(self, query: dict[str, list[str]]) -> tuple[bool, str, dict]:
        """Returns:
            (live, message, host): live once the state names a flow this hub
            started less than FLOW_SECONDS ago and OpenProject sent a code;
            host is {seal, fingerprint} of the paired host client, {} when
            not live. The page seals the code for "oauth-code:<state>" only
            when that key is the one this browser pinned when it paired, and
            sends it to CODE_ROUTE. The
            code still crosses this request's query, since the redirect URI
            must be this hub and OpenProject answers the code flow in the
            query; the hub keeps nothing of it, and without the verifier,
            sealed to the host client, PKCE lets no one redeem it.
        """
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        if not state or not self.connects.started(state, time.time()):
            return False, "This OpenProject authorization is unknown or expired: start it again from the account popup.", {}
        if not code or not TOKEN.fullmatch(code):
            self.connects.finish(state, time.time())
            reason = (query.get("error") or ["no code"])[0][:REASON_LIMIT]
            return False, f"OpenProject sent no authorization code ({reason}).", {}
        host = self.paired_host()
        if host is None:
            return False, UNPAIRED, {}
        return True, "Sealing the authorization for the host client …", {"seal": host["seal"], "fingerprint": host["fingerprint"]}

    def connect_openproject_code(self, body: bytes) -> dict:
        """Args:
            body: {"state", "sealed"}: the code OpenProject sent, sealed by
                the callback page to the paired host client.

        Returns:
            {"status": "queued"}: the sealed code and verifier wait for the
            host client, which opens both, exchanges them and stores the
            tokens in the Secret Service; the flow ends here, used or not.
        """
        payload = decode(body)
        expect(payload, ("state", "sealed"))
        flow = self.connects.finish(payload["state"], time.time()) if isinstance(payload["state"], str) else None
        if flow is None:
            raise ToolError("This OpenProject authorization is unknown or expired: start it again from the account popup.")
        code = self.sealed_secret(payload["sealed"])
        self.connects.add({"service": "openproject", "method": "oauth", "item": flow["item"], "proof": flow["proof"], "sealed": code, "verifier": flow["verifier"], "redirect": flow["redirect"]}, time.time())
        self.log.add({"kind": "approval", "title": "OpenProject authorized", "text": flow["item"]["url"], "ref": {"connection": "openproject"}})
        return {"status": "queued", "message": f"OpenProject authorized: the host client finishes the connection within {POLL_SECONDS} seconds. You can close this tab."}

    def connect_jobs(self) -> dict:
        """Returns:
            {"jobs"}: every waiting connection with its signed item, proof
            and sealed secret, handed out once to the paired host client's
            signed request; the hub forgets them as it answers.
        """
        return {"jobs": [{key: job[key] for key in ("id", "service", "method", "item", "proof", "sealed", "verifier", "redirect") if key in job} for job in self.connects.take()]}

    def pending_sign_in(self, nonce: object) -> dict:
        """Returns:
            The OpenProject sign-in the host client last reported pending,
            when nonce names it; ToolError otherwise.
        """
        raw = read_json(self.connections_file())
        pending = pending_of(raw.get("pending") if isinstance(raw, dict) else None, time.time())
        if pending is None or not isinstance(nonce, str) or nonce != pending["nonce"]:
            raise ToolError(NO_PENDING)
        return pending

    def drop_pending(self) -> None:
        raw = read_json(self.connections_file())
        if isinstance(raw, dict) and "pending" in raw:
            write_atomic(self.connections_file(), json.dumps({key: value for key, value in raw.items() if key != "pending"}).encode("utf-8"))

    def shown_account(self, payload: dict) -> dict:
        """Args:
            payload: {"service", "url", "client_id", "account", "nonce"}: the
                account item the page built from the sign-in it showed.

        Returns:
            account_item() of the pending sign-in once every field equals
            what the page showed; ToolError otherwise, so a sign-in swapped
            after the page drew it is never signed.
        """
        item = account_item(self.pending_sign_in(payload.get("nonce")))
        if any(payload.get(name) != item[name] for name in ("service", "url", "client_id", "account")):
            raise ToolError("the OpenProject sign-in changed since the page showed it: open the account popup again")
        return item

    def sign_openproject_account(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ACCOUNT_FIELDS)
        return self.challenge_for([self.shown_account(payload)])

    def confirm_openproject_account(self, body: bytes) -> dict:
        """Args:
            body: {"service", "url", "client_id", "account", "nonce",
                "proof"}: the proof covers account_item() of the pending
                sign-in, which must equal these fields.

        Returns:
            {"status": "queued"}: the host client asks OpenProject who the
            pending tokens belong to once more and activates them only when
            that is the signed account; it discards them otherwise.
        """
        payload = decode(body)
        expect(payload, (*ACCOUNT_FIELDS, "proof"))
        item = self.shown_account(payload)
        proven = self.operator_proven(payload["proof"], item)
        self.connects.add({"service": "openproject", "method": "confirm", "item": item, "proof": proven}, time.time())
        self.drop_pending()
        self.log.add({"kind": "approval", "title": "OpenProject account confirmed", "text": f"{item['account']} at {item['url']}", "ref": {"connection": "openproject"}})
        return {"status": "queued", "message": f"Confirmed: the host client activates the sign-in of {item['account']} within {POLL_SECONDS} seconds."}

    def cancel_openproject_account(self, body: bytes) -> dict:
        """Returns:
            {"status": "cancelled"}: nothing is signed; the host client
            discards the pending tokens the nonce names.
        """
        payload = decode(body)
        expect(payload, ("nonce",))
        pending = self.pending_sign_in(payload["nonce"])
        self.connects.add({"service": "openproject", "method": "cancel", "item": {"nonce": pending["nonce"]}}, time.time())
        self.drop_pending()
        return {"status": "cancelled", "message": "Cancelled: the host client discards the sign-in within a minute."}

    def connect_status(self, body: bytes) -> dict:
        """Args:
            body: {"services"} and, while an OpenProject sign-in waits for
                its account to be confirmed, {"pending"} (pending_of()).
        """
        payload = decode(body)
        expect(payload, ("services", "pending") if "pending" in payload else ("services",))
        raw = payload["services"]
        if not isinstance(raw, dict) or set(raw) - set(SERVICES):
            raise ToolError(f"services must be an object of {', '.join(SERVICES)}")
        pending = pending_of(payload.get("pending"), time.time())
        status = {"services": {name: reported(raw.get(name)) for name in SERVICES}, "t": time.time(), **({"pending": pending} if pending else {})}
        write_atomic(self.connections_file(), json.dumps(status).encode("utf-8"))
        return status


    def callback_view(self, query: dict[str, list[str]], nonce: str) -> tuple[bool, bytes, str]:
        """Args:
            nonce: the response's script nonce.

        Returns:
            (live, page, csp): for a live flow the page that seals the code
            in the browser and posts it to CODE_ROUTE, under a CSP that runs
            only its own script and connects only to the hub; a plain
            refusal without any script otherwise.
        """
        live, message, host = self.openproject_callback(query)
        if not live:
            return False, callback_page(False, message), CALLBACK_CSP
        state = (query.get("state") or [""])[0]
        page = self.templates.get_template("callback.html.j2").render(nonce=nonce, seal=host["seal"], fingerprint=host["fingerprint"], message=message, route=CODE_ROUTE, purpose=f"{CODE_PURPOSE}:{state}")
        return True, page.encode("utf-8"), SEALING_CSP.format(nonce)


def callback_page(done: bool, message: str) -> bytes:
    title = "OpenProject authorized" if done else "OpenProject not connected"
    return f"<!doctype html><meta charset=utf-8><title>{title}</title><h1>{title}</h1><p>{html.escape(message)}</p>".encode()
