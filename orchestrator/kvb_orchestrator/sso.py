from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import oidc, transport
from .errors import ToolError
from .humans import identity_item
from .people import EXTERNAL
from .principals import ACTING_ROLES
from .records import read_json, write_atomic
from .signed import signing, verifier

SSO_ROUTE = "/api/sso"
LOGIN_ROUTE = "/api/sso/login"
CALLBACK_ROUTE = "/api/sso/callback"
LOGOUT_ROUTE = "/api/sso/logout"
SESSION_COOKIE = "__Host-kvb_session"
FLOW_COOKIE = "kvb_sso_flow"
FLOW_VALUE = re.compile(r"[A-Za-z0-9_-]{43}\.[0-9]{1,12}\.(?:[0-9a-f]{64})?\.[0-9a-f]{64}")
TOKEN_HEADER = "X-Kvb-Session"
TOKEN_KEY = "kvb-session"
IDENTITY = "sso"
IDLE_SECONDS = 2 * 3600
ABSOLUTE_SECONDS = 12 * 3600
FLOW_SECONDS = 600
SESSIONS_LIMIT = 64
VERIFIED_LIMIT = 256
SSO_PROOF_FILE = "sso-proof.json"
PROVIDER_SECONDS = 3600
REFETCH_SECONDS = 60
FETCH_SECONDS = 10.0
FETCH_LIMIT = 1 << 18
ACCEPT = {"Accept": "application/json"}
PAGE_CSP = "default-src 'none'; frame-ancestors 'none'"
SIGNED_IN_CSP = "default-src 'none'; script-src 'nonce-{0}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
LOGIN_KIND, REFUSED_KIND, LOGOUT_KIND = "sso.login", "sso.refused", "sso.logout"
LOOPBACK_OFF = "the issuer is an http loopback URL, which only a hub built for tests (sso_loopback) dials"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def proof_key(config: dict) -> str:
    return signing.item_hash(signing.sso_item(config))


def session_cookie(value: str, seconds: int) -> str:
    """Args:
        value: the browser's cookie value, "" to clear the cookie.
        seconds: its Max-Age, 0 to clear it.

    Returns:
        The Set-Cookie value: __Host- prefixed, Secure, HttpOnly,
        SameSite=Strict, Path=/. Chromium and Firefox treat
        http://localhost as a secure context and keep a Secure cookie
        there; the cookie alone never opens an API route, which also needs
        the session's token header (TOKEN_HEADER).
    """
    return f"{SESSION_COOKIE}={value}; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age={seconds}"


def flow_cookie(value: str) -> str:
    """Returns:
        The Set-Cookie value binding one login to this browser (SsoDesk.flow()). SameSite=Lax,
        since the issuer's redirect back is a cross-site navigation that
        carries no Strict cookie; Path limits it to the callback.
    """
    return f"{FLOW_COOKIE}={value}; Secure; HttpOnly; SameSite=Lax; Path={CALLBACK_ROUTE}; Max-Age={FLOW_SECONDS}"


def sso_page(title: str, message: str, onward: str) -> bytes:
    """Args:
        onward: the link the page offers, "" for none.
    """
    link = f'<p><a href="{html.escape(onward)}">Continue</a></p>' if onward else ""
    return f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title><h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>{link}".encode()


def signed_in_page(name: str, token: str, nonce: str) -> bytes:
    """Args:
        token: the session's token; the page's own script keeps it in this
            tab's sessionStorage, which no other origin, another localhost
            port included, can read, and then opens the hub, a same-site
            navigation that carries the Strict cookie.
        nonce: the script nonce of SIGNED_IN_CSP.
    """
    script = f'sessionStorage.setItem({json.dumps(TOKEN_KEY)}, {json.dumps(token)});window.location.replace("/");'
    return (f"<!doctype html><meta charset=utf-8><title>Signed in</title><h1>Signed in</h1><p>Signed in as {html.escape(name)}.</p>"
            f'<p><a href="/">Continue</a></p><script nonce="{html.escape(nonce)}">{script}</script>').encode()


def fetched_json(url: str, body: bytes | None) -> object:
    headers = {**ACCEPT, **({"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})}
    try:
        raw = transport.get(url, headers, FETCH_LIMIT, FETCH_SECONDS) if body is None else transport.post(url, body, headers, FETCH_LIMIT, FETCH_SECONDS)
        return json.loads(raw)
    except transport.Failure as failure:
        raise oidc.Refused(f"the issuer {url.split('?', 1)[0][:200]} {failure}") from None
    except (ValueError, RecursionError):
        raise oidc.Refused(f"the issuer {url.split('?', 1)[0][:200]} answered no JSON") from None


def live(record: dict, now: float) -> bool:
    return now - record["seen"] < IDLE_SECONDS and now - record["created"] < ABSOLUTE_SECONDS


@dataclass
class SsoDesk:
    """Args:
        lock: guards the other fields.
        secret: seals each started login into its flow cookie and derives
            its nonce and PKCE verifier, so the hub keeps nothing per started
            login and a flood of starts fills nothing; a restart ends every
            login under way.
        used: when each login finished here started, by state, kept for
            FLOW_SECONDS so no flow cookie finishes twice.
        sessions: the signed-in tabs by the digest of their token, in memory
            only, so a hub restart signs every browser out: principal, name,
            issuer, client_id, browser (the digest of the browser cookie),
            created, seen.
        verified: per digest of an item, its stored proof and the pinned key
            ids, whether a pinned key signed it (SsoLogin.sso_signed()), at
            most VERIFIED_LIMIT.
        providers: per issuer its endpoints and keys with when they expire.
        refetched: when each issuer's JWKS was last fetched for an unknown
            kid, so a token naming a random kid triggers at most one fetch
            per REFETCH_SECONDS.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))
    used: dict[str, int] = field(default_factory=dict)
    sessions: dict[str, dict] = field(default_factory=dict)
    verified: dict[str, bool] = field(default_factory=dict)
    providers: dict[str, dict] = field(default_factory=dict)
    refetched: dict[str, float] = field(default_factory=dict)

    def sealed(self, state: str, created: str, browser: str, config: dict) -> str:
        text = "|".join((state, created, browser, config["issuer"], config["client_id"]))
        return hmac.new(self.secret, text.encode("utf-8"), hashlib.sha256).hexdigest()

    def flow(self, state: str, browser: str, config: dict, now: float) -> str:
        """Args:
            browser: the digest of the browser cookie the login keeps, "" for
                a new one.
            config: the sso settings the login starts under.

        Returns:
            The flow cookie value: state, start, browser and their seal,
            which also covers the issuer and client of config.
        """
        created = str(int(now))
        return ".".join((state, created, browser, self.sealed(state, created, browser, config)))

    def derived(self, purpose: str, state: str) -> str:
        """Returns:
            The nonce or PKCE verifier (purpose) of the login of state, which
            only this desk can derive and which never leaves the hub.
        """
        return base64.urlsafe_b64encode(hmac.new(self.secret, f"{purpose}|{state}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode("ascii")

    def finish(self, state: str, cookie: str, config: dict, now: float) -> dict | None:
        """Returns:
            {state, browser} once the flow cookie names state, carries this
            desk's seal over config, started less than FLOW_SECONDS ago and
            never finished before; None otherwise.
        """
        parts = cookie.split(".") if cookie.isascii() and state.isascii() else []
        if len(parts) != 4 or not parts[1].isdigit() or not hmac.compare_digest(parts[0], state) or not hmac.compare_digest(parts[3], self.sealed(*parts[:3], config)):
            return None
        created = int(parts[1])
        if not 0 <= now - created < FLOW_SECONDS:
            return None
        with self.lock:
            self.used = {key: start for key, start in self.used.items() if now - start < FLOW_SECONDS}
            if state in self.used:
                return None
            self.used[state] = created
        return {"state": state, "browser": parts[2]}

    def open(self, record: dict, now: float) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {key: value for key, value in self.sessions.items() if live(value, now)}
            while len(self.sessions) >= SESSIONS_LIMIT:
                self.sessions.pop(min(self.sessions, key=lambda key: self.sessions[key]["seen"]))
            self.sessions[digest(token)] = {**record, "created": now, "seen": now}
        return token

    def touch(self, token: str, now: float) -> dict | None:
        key = digest(token)
        with self.lock:
            record = self.sessions.get(key)
            if record is None or not live(record, now):
                self.sessions.pop(key, None)
                return None
            record["seen"] = now
            return {**record, "key": key}

    def of_browser(self, browser: str, now: float) -> dict | None:
        """Returns:
            The live session of the browser cookie's digest seen last,
            touched, None for none.
        """
        with self.lock:
            found = sorted(((key, record) for key, record in self.sessions.items() if live(record, now) and hmac.compare_digest(record["browser"], browser)), key=lambda pair: pair[1]["seen"])
            if not found:
                return None
            key, record = found[-1]
            record["seen"] = now
            return {**record, "key": key}

    def close(self, key: str) -> None:
        with self.lock:
            self.sessions.pop(key, None)

    def close_browser(self, browser: str) -> None:
        with self.lock:
            self.sessions = {key: value for key, value in self.sessions.items() if value["browser"] != browser}

    def close_principal(self, principal: str) -> None:
        with self.lock:
            self.sessions = {key: value for key, value in self.sessions.items() if value["principal"] != principal}


class SsoLogin:
    def sso_proof_file(self) -> Path:
        return self.humans.file.with_name(SSO_PROOF_FILE)

    def sso_proof(self, config: dict) -> object:
        """Returns:
            The proof SSO_PROOF_FILE keeps under proof_key(config); the whole
            file when it is one bare proof (its keys are PROOF_KEYS); None
            otherwise.
        """
        stored = read_json(self.sso_proof_file())
        if not isinstance(stored, dict):
            return None
        return stored if set(stored) == verifier.PROOF_KEYS else stored.get(proof_key(config))

    def keep_sso_proof(self, config: dict, proof: object, beside: dict) -> None:
        """Args:
            config: the sso settings proof signs.
            proof: the operator's passkey proof over config's sso item.
            beside: the sso settings in force; their stored proof, when there
                is one, stays in SSO_PROOF_FILE next to proof until the next
                change of the sso settings replaces the file, which holds at
                most two proofs; for beside equal to config, proof wins.
        """
        kept = self.sso_proof(beside)
        proofs = {**({} if kept is None else {proof_key(beside): kept}), proof_key(config): proof}
        write_atomic(self.sso_proof_file(), json.dumps(proofs, sort_keys=True).encode("utf-8"))

    def sso_signed(self, item: dict, proof: object) -> bool:
        """Returns:
            Whether a pinned key signed the stored proof over item, verified
            once per item, proof and set of pinned keys.
        """
        key = digest(json.dumps([item, proof, [entry["id"] for entry in self.keys()]], sort_keys=True))
        with self.sso_desk.lock:
            known = self.sso_desk.verified.get(key)
        if known is not None:
            return known
        try:
            self.still_signed(proof, item)
            known = True
        except (ToolError, KeyError, TypeError, ValueError, AttributeError):
            known = False
        with self.sso_desk.lock:
            if len(self.sso_desk.verified) >= VERIFIED_LIMIT:
                self.sso_desk.verified.clear()
            self.sso_desk.verified[key] = known
        return known

    def sso_mapped(self, row: dict) -> bool:
        return self.sso_signed(identity_item("assign", IDENTITY, row["value"], row["person"]), row["proof"])

    def sso_config(self) -> dict | None:
        """Returns:
            The sso settings while SSO is set up: issuer and client id set
            and the operator's passkey proof over them stored beside the
            settings (sso_proof()); None otherwise, so settings written
            without the passkey set nothing up.
        """
        with self.settings.lock:
            config = self.settings.get()["sso"]
            proof = self.sso_proof(config)
        return config if config["issuer"] and self.sso_signed(signing.sso_item(config), proof) else None

    def sso_enforced(self) -> bool:
        """Returns:
            Whether a browser route needs a session: once SSO is set up and
            any principal holds an sso identity the operator's passkey
            mapped (sso_mapped()); a mapping stored without that proof counts
            for nothing. Until then the operator signs in once to learn the
            identity and maps it with the passkey (decision 5); making that
            principal external later keeps the gate shut, so only a signed
            release of every sso identity or of the settings, or clearing
            the sso section on the host, opens it again.
        """
        return self.sso_config() is not None and any(self.sso_mapped(row) for row in self.humans.identity_rows(IDENTITY))

    def sso_redirect(self) -> str:
        return f"http://localhost:{self.public_port}{CALLBACK_ROUTE}"

    def sso_provider(self, config: dict, now: float, fresh_keys: bool) -> dict:
        """Args:
            fresh_keys: fetch the JWKS again, for a kid the cached keys do
                not hold (key rotation), at most once per REFETCH_SECONDS.

        Returns:
            {"endpoints", "keys", "expires"} of the issuer, cached for
            PROVIDER_SECONDS.
        """
        issuer = config["issuer"]
        if oidc.loopback(issuer) and not self.sso_loopback:
            raise oidc.Refused(LOOPBACK_OFF)
        with self.sso_desk.lock:
            cached = self.sso_desk.providers.get(issuer)
            refetch = fresh_keys and now - self.sso_desk.refetched.get(issuer, 0.0) >= REFETCH_SECONDS
            if refetch:
                self.sso_desk.refetched[issuer] = now
        if cached is not None and cached["expires"] > now and not refetch:
            return cached
        endpoints = cached["endpoints"] if cached is not None and cached["expires"] > now else oidc.discovered(fetched_json(f"{issuer}/.well-known/openid-configuration", None), issuer)
        provider = {"endpoints": endpoints, "keys": oidc.keyset(fetched_json(endpoints["jwks_uri"], None)), "expires": now + PROVIDER_SECONDS}
        with self.sso_desk.lock:
            self.sso_desk.providers[issuer] = provider
        return provider

    def sso_start(self, cookie: str, now: float) -> tuple[str, str]:
        """Args:
            cookie: the browser cookie the login request carried, "" for
                none; a login keeps it only while another tab of this
                browser holds a live session, so tabs never sign each other
                out, and rotates it otherwise.

        Returns:
            (authorize, binding): the issuer's authorization URL with a fresh
            state, nonce and PKCE S256 challenge, and the flow cookie that
            binds the login to this browser (SsoDesk.flow()); the hub keeps
            nothing per started login, and the verifier and the nonce never
            leave it.
        """
        config = self.sso_config()
        if config is None:
            raise oidc.Refused("SSO is not set up: set the issuer and the client id under Rules, Hub rules and sign them with the passkey")
        provider = self.sso_provider(config, now, False)
        browser = digest(cookie) if cookie and self.sso_desk.of_browser(digest(cookie), now) is not None else ""
        state = secrets.token_urlsafe(32)
        binding = self.sso_desk.flow(state, browser, config, now)
        nonce, verifier = (self.sso_desk.derived(purpose, state) for purpose in ("nonce", "verifier"))
        return oidc.authorize_url(provider["endpoints"]["authorization_endpoint"], config["client_id"], self.sso_redirect(), config["scopes"], state, nonce, verifier), binding

    def sso_subject(self, flow: dict, config: dict, code: str, now: float) -> str:
        provider = self.sso_provider(config, now, False)
        answer = fetched_json(provider["endpoints"]["token_endpoint"], oidc.token_form(code, self.sso_redirect(), config["client_id"], self.sso_desk.derived("verifier", flow["state"])))
        token = answer.get("id_token") if isinstance(answer, dict) else None
        header = oidc.token_header(token)
        if header["kid"] not in provider["keys"]:
            provider = self.sso_provider(config, now, True)
        try:
            claims = oidc.signed_claims(token, provider["keys"])
        except KeyError:
            raise oidc.Refused("the ID token names a key the issuer does not publish") from None
        return oidc.checked_claims(claims, config["issuer"], config["client_id"], self.sso_desk.derived("nonce", flow["state"]), now)

    def sso_principal(self, issuer: str, subject: str) -> dict:
        identity = oidc.identity_of(issuer, subject)
        person = next((row["person"] for row in self.humans.identity_rows(IDENTITY) if row["value"] == identity and self.sso_mapped(row)), None)
        if person is None:
            raise oidc.Refused(f"the SSO identity {identity} maps to no principal: map it as the SSO issuer|subject identity of an internal principal on the Agents page (passkey)")
        try:
            return self.acting_principal(person)
        except ToolError as error:
            raise oidc.Refused(str(error)) from None

    def sso_finish(self, query: dict[str, list[str]], binding: str, now: float) -> tuple[str, str, dict]:
        """Args:
            query: the callback's query: state, code or error.
            binding: the flow cookie the browser sent, "" for none.

        Returns:
            (token, cookie, principal): a fresh session token for an
            internal principal that may act, mapped from the verified ID
            token's issuer and subject, and the new browser cookie value, ""
            when the login keeps the one its browser holds; oidc.Refused
            naming why otherwise, which ends no session. Both outcomes land
            in the audit log, never with a code or a token.
        """
        try:
            state = (query.get("state") or [""])[0]
            config = self.sso_config()
            flow = self.sso_desk.finish(state, binding, config, now) if state and binding and config is not None else None
            if flow is None:
                raise oidc.Refused("this login is unknown, expired, already finished, started in another browser or under other SSO settings: start it again")
            code = (query.get("code") or [""])[0]
            if not oidc.CODE.fullmatch(code):
                raise oidc.Refused(f"the issuer sent no authorization code ({(query.get('error') or ['no code'])[0][:200]})")
            subject = self.sso_subject(flow, config, code, now)
            record = self.sso_principal(config["issuer"], subject)
        except oidc.Refused as refusal:
            self.audit.append(REFUSED_KIND, "hub", "sso", {"reason": str(refusal)})
            raise
        cookie = "" if flow["browser"] else secrets.token_urlsafe(32)
        session = {"principal": record["id"], "name": record["name"], "issuer": config["issuer"], "client_id": config["client_id"], "browser": flow["browser"] or digest(cookie)}
        token = self.sso_desk.open(session, now)
        self.audit.append(LOGIN_KIND, record["name"], record["id"], {"principal": record["id"]})
        return token, cookie, record

    def sso_valid(self, record: dict | None) -> dict | None:
        """Returns:
            The session while the issuer and client it signed in with are
            still the configured ones and its principal is still internal
            and may act; otherwise it ends, every session of a principal
            made external or stripped of its acting roles with it.
        """
        if record is None:
            return None
        config = self.sso_config()
        if config is None or (record["issuer"], record["client_id"]) != (config["issuer"], config["client_id"]):
            self.sso_desk.close(record["key"])
            return None
        current = self.humans.get(record["principal"])
        if current is None or current["scope"] == EXTERNAL or not set(current["roles"]) & set(ACTING_ROLES):
            self.sso_desk.close_principal(record["principal"])
            return None
        return record

    def sso_session(self, token: str, cookie: str, now: float) -> dict | None:
        """Returns:
            The session of a request to an API route: its token header names
            a live session and its cookie is that session's browser; the
            cookie alone, or a token with another browser's cookie, is none.
        """
        record = self.sso_desk.touch(token, now) if token and cookie else None
        if record is None or not hmac.compare_digest(record["browser"], digest(cookie)):
            return None
        return self.sso_valid(record)

    def sso_document(self, cookie: str, now: float) -> dict | None:
        """Returns:
            The session of a page load or a subresource (an image, a sound, a
            download, a frame), which a browser sends without a header: its
            cookie must belong to a live session; the data the page shows
            comes through API routes, which need the token too.
        """
        return self.sso_valid(self.sso_desk.of_browser(digest(cookie), now)) if cookie else None

    def sso_logout(self, record: dict | None) -> dict:
        """Args:
            record: the request's session; the browser it belongs to signs
                out in every tab.
        """
        if record is not None:
            self.sso_desk.close_browser(record["browser"])
            self.audit.append(LOGOUT_KIND, record["name"], record["principal"], {"principal": record["principal"]})
        return {"signed_out": record is not None}

    def sso_view(self, session: dict | None) -> dict:
        """Returns:
            {configured, enforced, test, principal, name, expires}: whether
            SSO is set up and binds browsers, whether this hub dials an http
            loopback issuer, and the signed-in principal of this tab; never
            a token or a cookie.
        """
        signed = session or {}
        expires = min(signed["seen"] + IDLE_SECONDS, signed["created"] + ABSOLUTE_SECONDS) if session else None
        return {"configured": self.sso_config() is not None, "enforced": self.sso_enforced(), "test": self.sso_loopback, "principal": signed.get("principal", ""), "name": signed.get("name", ""),
                "expires": expires}
