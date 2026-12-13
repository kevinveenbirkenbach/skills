#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --approvers: the pinned passkeys the operator signs with.
    --replay: this client's own replay store of used approvals.
    --matrix: the Matrix host file of connect.py.
    --openproject: the OpenProject host file of openproject_sources.py.
    --secret-tool: the secret-tool executable.
    --code: offer this host client's key to the hub with a fresh pairing
        code, print the code, which the operator types into the pairing
        card of the account popup, and the key fingerprint, which the
        passkey prompt shows to compare, and exit.

Returns:
    Runs on the host every 60 seconds through
    kvb-orchestrator-connections.timer (requirement 191; polling, no
    webhook, no tunnel). Its own key pair (hostkey.py) lives in the Secret
    Service; until the operator's passkey paired it with the hub, the
    client takes nothing, and `--code` offers it. Paired, it takes the connections the account
    popup queued (/api/connect/jobs) with a request its key signs, opens
    each secret the page sealed to it, checks each one's passkey signature
    and digest again and stores its credential in the Secret Service only:
    a pasted OpenProject
    API token under the key client/openproject.py reads, an OAuth
    authorization code exchanged with its PKCE verifier for tokens held
    pending for ten minutes until the passkey confirms the account
    OpenProject names for them, then under
    openproject_sources.oauth_attributes(), a Matrix access token (pasted,
    or got by one password sign-in whose password is dropped) under the key
    matrix.py reads, a GitHub token under the key the Repos menu reads
    (requirement 223), a principal's token under
    principal_items.credential_attributes() (requirement 227). Then asks
    Matrix, OpenProject and GitHub who the stored credentials belong to,
    refreshes an OAuth access token before it expires, and reports per
    service connected, account, expiry, reason and method to the hub
    (/api/connect/status); last it runs the principals' signed actions and
    revocations (principals.act_cycle()). A secret never reaches the hub, a
    log line or an error. The exit code is 0.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

import hostkey
import hub_api
import matrix
import openproject
import openproject_sources
import principal_items
import principals
import signing
import verifier

SECRET_SECONDS = 15
REFRESH_MARGIN = 300
OUTPUT_LIMIT = 300
TOKEN = re.compile(r"[\x21-\x7e]{8,4096}")
PASSWORD = re.compile(r"[^\x00-\x1f\x7f]{1,512}")
NONCE = re.compile(r"[A-Za-z0-9_-]{43}")
MATRIX_USER = re.compile(r"@?[a-z0-9._=/+-]{1,255}(?::[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?)?")
CLIENT_ID = re.compile(r"[A-Za-z0-9._~-]{8,200}")
LOGIN = re.compile(r"[^\x00-\x1f\x7f]{1,200}")
REDIRECT = re.compile(r"http://localhost:[0-9]{1,5}/api/connect/openproject/callback")
REFUSED = "refused: no valid operator signature for this connection"
SERVICE_METHODS = {"matrix": ("token", "password"), "openproject": ("token", "oauth"), "github": ("token",)}
GITHUB_URL = "https://github.com"
GITHUB_API = "https://api.github.com"
GITHUB_KEYRING = ["service", "pkgmgr:github", "username", "github.com|-"]
GITHUB_LABEL = "pkgmgr-github"
MATRIX_LABEL = "Orchestrator Matrix"
MATRIX_DEVICE = "Orchestrator hub"
NO_GITHUB = "no GitHub token in the Secret Service: set it up in the account popup"
HOST_ROUTE = "/api/host"
HOST_OFFER = "/api/host/offer"
JOBS_ROUTE = "/api/connect/jobs"
STATUS_ROUTE = "/api/connect/status"
SECRET_PURPOSE = "secret:{}"
CODE_PURPOSE = "oauth-code:{}"
VERIFIER_PURPOSE = "oauth-verifier:{}"
PENDING_KEYRING = ["service", "kvb-orchestrator-openproject-pending"]
PENDING_LABEL = "Orchestrator OpenProject sign-in awaiting confirmation"
PENDING_SECONDS = 600
ACCOUNT_KIND = "connect-account"
ACCOUNT_KEYS = {"kind", "service", "url", "client_id", "account", "nonce"}
MISMATCH = "account mismatch: OpenProject names another account for the pending tokens; they were discarded, sign in again"
EXPIRED = "the OpenProject sign-in was not confirmed within 10 minutes; its tokens were discarded, sign in again"
CANCELLED = "the OpenProject sign-in was cancelled; its tokens were discarded"

Send = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


class Refused(Exception):
    pass


def store(secret_tool: Path, attributes: list[str], label: str, secret: str) -> None:
    """Args:
        secret_tool: the secret-tool executable.
        attributes: the Secret Service attributes the secret goes under.
        label: the item's label.
        secret: the credential, passed on stdin, so it is in no argv, no
            history and no log.
    """
    done = subprocess.run([str(secret_tool), "store", f"--label={label}", *attributes], input=secret, capture_output=True, text=True, timeout=SECRET_SECONDS, check=False)
    if done.returncode != 0:
        raise Refused(f"secret-tool store failed with {done.returncode}")


def sealed_matches(item: dict, job: dict) -> bool:
    """Returns:
        Whether the item's credential is hostkey.sealed_digest() of the
        sealed secret the job carried, so the passkey signed exactly that
        ciphertext.
    """
    digest = job.get("digest")
    return isinstance(digest, str) and isinstance(item.get("credential"), str) and hmac.compare_digest(item["credential"], digest)


def pkce_challenge(verifier_text: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier_text.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def credential_problem(job: dict) -> str | None:
    """Returns:
        Why a principal's credential job (requirement 227) is none a passkey
        may have signed, or None: a credential item of the job's service,
        a token as the job's secret and the item's credential the digest of
        the sealed token.
    """
    item = job.get("item")
    problem = principal_items.credential_problem(item)
    if problem:
        return problem
    if item["service"] != job.get("service") or job.get("method") != "token":
        return "the item names another service or method"
    secret = job.get("secret")
    if not isinstance(secret, str) or not TOKEN.fullmatch(secret):
        return "the job carries no credential"
    return None if sealed_matches(item, job) else "the token is not the one the passkey signed"


def account_problem(job: dict) -> str | None:
    """Returns:
        Why a confirm job's item is no OpenProject account confirmation a
        passkey may have signed, or None: kind ACCOUNT_KIND, an https base,
        an OAuth client id, an account and the flow nonce.
    """
    item = job.get("item")
    if not isinstance(item, dict) or set(item) != ACCOUNT_KEYS or item.get("kind") != ACCOUNT_KIND or item.get("service") != "openproject" or job.get("service") != "openproject":
        return "the item is no OpenProject account confirmation"
    if not all(isinstance(item[name], str) for name in ACCOUNT_KEYS):
        return "the account confirmation is malformed"
    shaped = openproject_sources.URL.fullmatch(item["url"]) and CLIENT_ID.fullmatch(item["client_id"]) and NONCE.fullmatch(item["nonce"]) and LOGIN.fullmatch(item["account"])
    return None if shaped else "the account confirmation is malformed"


def item_problem(job: dict) -> str | None:
    """Returns:
        Why the job's item is no connection a passkey may have signed for
        this job, or None: kind connect, a service and method of
        SERVICE_METHODS matching the job, an https base (GITHUB_URL for
        GitHub), a flow nonce, and the credential matching the job (the
        digest of the sealed token or Matrix password, the client id for
        OAuth); a principal's credential item goes to credential_problem(),
        an account confirmation to account_problem().
    """
    if job.get("method") == "confirm":
        return account_problem(job)
    item = job.get("item")
    if isinstance(item, dict) and item.get("kind") == principal_items.CREDENTIAL_KIND:
        return credential_problem(job)
    password = isinstance(item, dict) and item.get("method") == "password"
    oauth = isinstance(item, dict) and item.get("method") == "oauth"
    keys = {"kind", "service", "method", "url", "credential", "nonce", *(("account",) if password else ("challenge",) if oauth else ())}
    if not isinstance(item, dict) or set(item) != keys or item.get("kind") != "connect" or item.get("method") not in SERVICE_METHODS.get(item.get("service"), ()):
        return "the item is no connection of a known service and method"
    if item.get("service") != job.get("service") or item.get("method") != job.get("method") or not isinstance(item.get("url"), str) or not openproject_sources.URL.fullmatch(item["url"]):
        return "the item names another service, another method or no https base"
    if item["service"] == "github" and item["url"] != GITHUB_URL:
        return f"a GitHub token belongs to {GITHUB_URL} only"
    secret = job.get("secret")
    if not isinstance(secret, str) or not (PASSWORD if password else TOKEN).fullmatch(secret):
        return "the job carries no credential"
    if not isinstance(item.get("nonce"), str) or not NONCE.fullmatch(item["nonce"]):
        return "the item names no flow nonce"
    if password:
        account = item.get("account")
        if not isinstance(account, str) or not MATRIX_USER.fullmatch(account):
            return "the sign-in names no Matrix user"
        return None if sealed_matches(item, job) else "the password is not the one the passkey signed"
    if item["method"] == "token":
        return None if sealed_matches(item, job) else "the token is not the one the passkey signed"
    verifier_text, redirect = job.get("verifier"), job.get("redirect")
    shaped = isinstance(item["credential"], str) and CLIENT_ID.fullmatch(item["credential"]) and isinstance(verifier_text, str) and TOKEN.fullmatch(verifier_text)
    local = isinstance(redirect, str) and REDIRECT.fullmatch(redirect)
    if not (shaped and local):
        return "the OAuth flow is malformed"
    signed = item.get("challenge")
    return None if isinstance(signed, str) and hmac.compare_digest(pkce_challenge(verifier_text).encode("ascii"), signed.encode("utf-8")) else "the PKCE verifier is not the one whose challenge the passkey signed"


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    problem = item_problem(job)
    if problem:
        return f"{REFUSED}: {problem}"
    try:
        verifier.check(job.get("proof"), job["item"], "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


def token_request(url: str, form: dict, send: Send) -> dict:
    """Returns:
        OpenProject's token answer for form posted to <url>/oauth/token:
        {access_token, refresh_token, expires_in}; Refused naming only the
        HTTP status otherwise.
    """
    status, data = send("POST", f"{url}/oauth/token", {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, urllib.parse.urlencode(form).encode("ascii"))
    try:
        answer = json.loads(data) if status == 200 else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not isinstance(answer.get("access_token"), str) or not TOKEN.fullmatch(answer["access_token"]):
        raise Refused(f"POST /oauth/token: HTTP {status}")
    return answer


def tokens_of(answer: dict, client_id: str, previous: str, now: float) -> dict:
    refresh = answer.get("refresh_token") if isinstance(answer.get("refresh_token"), str) else previous
    lifetime = answer.get("expires_in") if isinstance(answer.get("expires_in"), int) and not isinstance(answer.get("expires_in"), bool) else 7200
    return {"access_token": answer["access_token"], "refresh_token": refresh, "client_id": client_id, "expires": int(now + lifetime)}


def picked(config_path: Path, url: str) -> None:
    """Args:
        config_path: the OpenProject host file, rewritten with url; its
            ticked projects and boards stay while the url is the same.
        url: the connected instance.
    """
    config, _ = openproject.host_config(config_path)
    same = config["url"] == url
    if openproject.pick(config_path, url, config["projects"] if same else [], config["boards"] if same else []) != 0:
        raise Refused("the OpenProject host file refused the url")


def signed_in_as(url: str, tokens: dict, send: Send) -> str:
    """Returns:
        The login OpenProject's /users/me names for the access token, never
        the display name; Refused when it names no login.
    """
    me = openproject.Client(url, f"{openproject.BEARER}{tokens['access_token']}", send).request("GET", "/users/me")
    login = me.get("login") if isinstance(me, dict) else None
    if not isinstance(login, str) or not LOGIN.fullmatch(login):
        raise Refused("OpenProject /users/me named no login for the new tokens")
    return login


def held_pending(secret_tool: Path) -> dict | None:
    """Returns:
        The OpenProject sign-in held pending in the Secret Service under
        PENDING_KEYRING: {url, client_id, nonce, account, expires,
        tokens}; None for none or a malformed one. Sampling never reads it.
    """
    raw = openproject.looked_up([str(secret_tool), "lookup", *PENDING_KEYRING])
    try:
        pending = json.loads(raw) if raw else None
    except ValueError:
        return None
    texts = ("url", "client_id", "nonce", "account")
    shaped = isinstance(pending, dict) and all(isinstance(pending.get(name), str) for name in texts) and type(pending.get("expires")) is int
    tokens = pending.get("tokens") if shaped else None
    return pending if isinstance(tokens, dict) and isinstance(tokens.get("access_token"), str) else None


def discard_pending(secret_tool: Path) -> None:
    subprocess.run([str(secret_tool), "clear", *PENDING_KEYRING], capture_output=True, text=True, timeout=SECRET_SECONDS, check=False)


def connect(job: dict, secret_tool: Path, config_path: Path, send: Send, now: float) -> str:
    """Returns:
        What the job stored, for the report; Refused when a step failed. An
        OAuth code is exchanged for tokens held pending (held_pending()),
        never active, until the operator's passkey confirms the account
        OpenProject names for them (confirm_account()).
    """
    url = job["item"]["url"]
    if job["method"] == "token":
        store(secret_tool, ["service", openproject_sources.KEYRING_SERVICE, "url", url], openproject_sources.KEYRING_LABEL, job["secret"])
        picked(config_path, url)
        return "API token stored in the Secret Service"
    client_id = job["item"]["credential"]
    form = {"grant_type": "authorization_code", "code": job["secret"], "redirect_uri": job["redirect"], "client_id": client_id, "code_verifier": job["verifier"]}
    tokens = tokens_of(token_request(url, form, send), client_id, "", now)
    account = signed_in_as(url, tokens, send)
    pending = {"url": url, "client_id": client_id, "nonce": job["item"]["nonce"], "account": account, "expires": int(now + PENDING_SECONDS), "tokens": tokens}
    store(secret_tool, PENDING_KEYRING, PENDING_LABEL, json.dumps(pending))
    return f"OpenProject signed in as {account}: confirm the account in the account popup"


def confirm_account(job: dict, secret_tool: Path, config_path: Path, send: Send, now: float) -> str:
    """Returns:
        What the signed confirmation activated: the pending tokens of the
        sign-in it names, once OpenProject names the signed account for them
        again; Refused otherwise. The pending tokens are discarded either
        way.
    """
    item = job["item"]
    pending = held_pending(secret_tool)
    try:
        if pending is None or pending["expires"] <= now:
            raise Refused("no OpenProject sign-in waits for confirmation; sign in again")
        if any(not hmac.compare_digest(pending[name].encode("utf-8"), item[name].encode("utf-8")) for name in ("url", "client_id", "nonce")):
            raise Refused("the confirmation names another OpenProject sign-in")
        account = signed_in_as(pending["url"], pending["tokens"], send)
        if not hmac.compare_digest(account.encode("utf-8"), item["account"].encode("utf-8")):
            raise Refused(MISMATCH)
        store(secret_tool, openproject_sources.oauth_attributes(pending["url"]), openproject_sources.OAUTH_LABEL, json.dumps(pending["tokens"]))
        picked(config_path, pending["url"])
    finally:
        discard_pending(secret_tool)
    return f"OpenProject account {account} confirmed: OAuth tokens stored in the Secret Service"


def settled_pending(jobs: list, secret_tool: Path, now: float) -> list[str]:
    """Returns:
        What became of the pending sign-in before this cycle's jobs: a
        cancel job naming its nonce, or its expiry, discards its tokens.
    """
    pending = held_pending(secret_tool)
    if pending is None:
        return []
    cancelled = any(isinstance(job, dict) and job.get("method") == "cancel" and isinstance(job.get("item"), dict) and job["item"].get("nonce") == pending["nonce"] for job in jobs)
    if not cancelled and pending["expires"] > now:
        return []
    discard_pending(secret_tool)
    return [CANCELLED if cancelled else EXPIRED]


def pending_report(secret_tool: Path, now: float) -> dict:
    """Returns:
        {"pending": ...} naming the sign-in that waits for the operator's
        confirmation (nonce, url, client id, login, expiry), never
        its tokens; {} for none.
    """
    pending = held_pending(secret_tool)
    if pending is None or pending["expires"] <= now:
        return {}
    return {"pending": {name: pending[name] for name in ("nonce", "url", "client_id", "account", "expires")}}


def homeserver_file(path: Path, url: str) -> None:
    """Args:
        path: the Matrix host file matrix.py reads, written mode 0600 once
            matrix.homeserver_of() accepts url.
        url: the signed homeserver.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    openproject.replace(path, json.dumps({"homeserver": url}) + "\n", 0o600)
    if matrix.homeserver_of(path) != url:
        raise Refused("the Matrix host file refused the homeserver")


def matrix_login(url: str, user: str, password: str, send: Send) -> str:
    """Returns:
        The access token the homeserver answers for one password sign-in;
        Refused naming only the HTTP status and the Matrix errcode, never
        the password.
    """
    body = {"type": "m.login.password", "identifier": {"type": "m.id.user", "user": user}, "password": password, "initial_device_display_name": MATRIX_DEVICE}
    status, data = send("POST", f"{url}{matrix.API}/login", {"Content-Type": "application/json", "Accept": "application/json"}, json.dumps(body).encode("utf-8"))
    try:
        answer = json.loads(data)
    except ValueError:
        answer = None
    token = answer.get("access_token") if isinstance(answer, dict) else None
    if status != 200 or not isinstance(token, str) or not TOKEN.fullmatch(token):
        code = answer.get("errcode") if isinstance(answer, dict) and isinstance(answer.get("errcode"), str) else "no Matrix answer"
        raise Refused(f"POST /login: HTTP {status} {code[:60]}")
    return token


def connect_job(job: dict, args: argparse.Namespace, send: Send, now: float) -> str:
    """Args:
        job: a job item_problem() and the signature check accepted.
        args: secret_tool, openproject and matrix of the command line.

    Returns:
        What the job stored, for the report: a Matrix password is used for
        one sign-in and dropped, only the token it yields is stored.
    """
    service, url = job["service"], job["item"]["url"]
    if job["method"] == "confirm":
        return confirm_account(job, args.secret_tool, args.openproject, send, now)
    if job["item"]["kind"] == principal_items.CREDENTIAL_KIND:
        store(args.secret_tool, principal_items.credential_attributes(job["item"]["principal"], service, url), principal_items.KEYRING_LABEL, job["secret"])
        return f"{service} token of principal {job['item']['principal']} stored in the Secret Service"
    if service == "openproject":
        return connect(job, args.secret_tool, args.openproject, send, now)
    if service == "github":
        store(args.secret_tool, GITHUB_KEYRING, GITHUB_LABEL, job["secret"])
        return "GitHub token stored in the Secret Service"
    token = matrix_login(url, job["item"]["account"], job["secret"], send) if job["method"] == "password" else job["secret"]
    store(args.secret_tool, list(matrix.KEYRING), MATRIX_LABEL, token)
    homeserver_file(args.matrix, url)
    return "Matrix access token stored in the Secret Service" + ("; the password was not kept" if job["method"] == "password" else "")


def github_state(secret_tool: Path, send: Send) -> dict:
    """Returns:
        {connected, account, expiry, reason, method} of the GitHub token
        the Repos menu and the account popup store: who GET /user names.
    """
    token = openproject.looked_up([str(secret_tool), "lookup", *GITHUB_KEYRING])
    if not token:
        return {"connected": False, "account": "", "expiry": None, "reason": NO_GITHUB, "method": ""}
    status, data = send("GET", f"{GITHUB_API}/user", {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "kvb-orchestrator"}, None)
    try:
        me = json.loads(data) if status == 200 else None
    except ValueError:
        me = None
    login = me.get("login") if isinstance(me, dict) else None
    if not isinstance(login, str) or not LOGIN.fullmatch(login):
        return {"connected": False, "account": "", "expiry": None, "reason": f"GitHub refused the stored token: GET /user HTTP {status}; create a new one in the account popup", "method": "token"}
    return {"connected": True, "account": login, "expiry": None, "reason": "", "method": "token"}


def refreshed(url: str, tokens: dict, secret_tool: Path, send: Send, now: float) -> dict:
    """Returns:
        tokens, or new ones stored in the Secret Service when the access
        token expires within REFRESH_MARGIN seconds.
    """
    if tokens["expires"] - now > REFRESH_MARGIN or not tokens["refresh_token"]:
        return tokens
    form = {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": tokens["client_id"]}
    fresh = tokens_of(token_request(url, form, send), tokens["client_id"], tokens["refresh_token"], now)
    store(secret_tool, openproject_sources.oauth_attributes(url), openproject_sources.OAUTH_LABEL, json.dumps(fresh))
    return fresh


def openproject_state(config_path: Path, secret_tool: Path, send: Send, now: float) -> dict:
    """Returns:
        {connected, account, expiry, reason, method} of the OpenProject
        connection: the host file's url, the API token or else the OAuth
        tokens of the Secret Service, and who /api/v3/users/me names.
    """
    config, problem = openproject.host_config(config_path)
    if problem or not config["url"]:
        return {"connected": False, "account": "", "expiry": None, "reason": problem or "no OpenProject url: connect it in the account popup", "method": ""}
    url = config["url"]
    token = openproject.looked_up([str(secret_tool), "lookup", "service", openproject_sources.KEYRING_SERVICE, "url", url])
    tokens = None if token else openproject.oauth_tokens(url)
    if tokens is not None:
        tokens = refreshed(url, tokens, secret_tool, send, now)
    if not token and tokens is None:
        return {"connected": False, "account": "", "expiry": None, "reason": f"no OpenProject credential in the Secret Service for {url}", "method": ""}
    client = openproject.Client(url, token or f"{openproject.BEARER}{tokens['access_token']}", send)
    me = client.request("GET", "/users/me")
    account = (me.get("login") or me.get("name")) if isinstance(me, dict) else ""
    shown = account if isinstance(account, str) and LOGIN.fullmatch(account) else ""
    return {"connected": True, "account": shown, "expiry": tokens["expires"] if tokens else None, "reason": "", "method": "token" if token else "oauth"}


def matrix_state(config_path: Path, secret_tool: Path) -> dict:
    url, token = matrix.homeserver_of(config_path), matrix.token_of(secret_tool)
    if url is None or token is None:
        return {"connected": False, "account": "", "expiry": None, "reason": matrix.NO_SERVER.format(config_path) if url is None else matrix.NO_TOKEN, "method": ""}
    account = matrix.whoami(matrix.Homeserver(base=url, token=token, send=matrix.opened))
    return {"connected": True, "account": account, "expiry": None, "reason": "", "method": "token"}


def guarded(check: Callable[[], dict]) -> dict:
    try:
        return check()
    except (OSError, ValueError, TypeError, Refused, matrix.MatrixError, openproject.ApiError) as error:
        return {"connected": False, "account": "", "expiry": None, "reason": f"{type(error).__name__}: {error}"[:OUTPUT_LIMIT], "method": ""}


def opened_job(job: dict, key: hostkey.HostKey) -> dict:
    """Returns:
        job with its sealed secret opened into "secret" and its
        sealed_digest() into "digest" (and an OAuth flow's sealed verifier
        into "verifier"), each for the purpose the page sealed it for, bound
        to the item's nonce; Refused when one does not open with this host
        client's key. An account confirmation carries no secret and is
        returned as it came.
    """
    if job.get("method") == "confirm":
        return dict(job)
    item = job.get("item") if isinstance(job.get("item"), dict) else {}
    oauth = job.get("method") == "oauth"
    nonce = item.get("nonce")
    purpose = CODE_PURPOSE.format(nonce) if oauth else SECRET_PURPOSE.format(nonce)
    try:
        secret = hostkey.opened(key, job.get("sealed"), purpose)
        verifier_text = hostkey.opened(key, job.get("verifier"), VERIFIER_PURPOSE.format(nonce)) if oauth else None
    except signing.Refused as error:
        raise Refused(str(error)) from None
    opened = {name: value for name, value in job.items() if name != "sealed"}
    return {**opened, "secret": secret, "digest": hostkey.sealed_digest(job["sealed"]), **({"verifier": verifier_text} if oauth else {})}


def paired(base: str, key: hostkey.HostKey) -> bool:
    """Returns:
        Whether the hub holds this key's pairing; why not, hostkey.pairing_problem(), goes to stderr.
    """
    host = hub_api.call(urllib.request.Request(f"{base}{HOST_ROUTE}", headers=dict(hub_api.GUARD)), hub_api.SLACK)
    if why := hostkey.pairing_problem(key, host):
        print(f"connections: {why}", file=sys.stderr)
    return why is None


def offered_code(base: str, key: hostkey.HostKey, now: float) -> str:
    """Returns:
        The fresh pairing code of the offer this call sends, shown in
        groups; the hub holds only its commitment, and the operator types
        the code into the account popup within ten minutes.
    """
    code, offer = hostkey.pair_offer(key)
    hub_api.call(hostkey.signed_request(base, key, "POST", HOST_OFFER, offer, now), hub_api.SLACK)
    return hostkey.shown_code(code)


def cycle(base: str, args: argparse.Namespace, trust: verifier.Trust, send: Send, now: float) -> dict:
    """Returns:
        The services reported to the hub after the queued connections were
        stored; {} while this host client's key is not paired, since the hub
        then hands out no job. An expired pending sign-in is discarded
        first, paired or not, before the hub is asked anything.
    """
    expired = settled_pending([], args.secret_tool, now)
    key = hostkey.loaded(str(args.secret_tool))
    if not paired(base, key):
        return {}
    jobs = hub_api.call(hostkey.signed_request(base, key, "GET", JOBS_ROUTE, None, now), hub_api.SLACK).get("jobs")
    jobs = jobs if isinstance(jobs, list) else []
    notes: dict[str, list[str]] = {name: [] for name in SERVICE_METHODS}
    notes["openproject"] += expired + settled_pending(jobs, args.secret_tool, now)
    credentials: list[dict] = []
    for job in jobs:
        if isinstance(job, dict) and job.get("method") == "cancel":
            continue
        item = job.get("item") if isinstance(job, dict) else None
        principal = isinstance(item, dict) and item.get("kind") == principal_items.CREDENTIAL_KIND
        named = job.get("service") if isinstance(job, dict) and job.get("service") in notes else "openproject"
        try:
            job = opened_job(job, key) if isinstance(job, dict) else None
            said, stored = refusal(job, trust, now) if job is not None else REFUSED, False
        except Refused as error:
            said, stored = f"{REFUSED}: {error}", False
        if not said:
            try:
                said = connect_job(job, args, send, now)
                if principal:
                    principals.ledger_of(trust).stored(job["item"], job["proof"])
                stored = True
            except (OSError, ValueError, Refused, subprocess.SubprocessError, openproject.ApiError) as error:
                said = f"connection failed: {type(error).__name__}: {error}"[:OUTPUT_LIMIT]
        if principal and not principal_items.credential_problem(item):
            credentials.append({"principal": item["principal"], "service": item["service"], "url": item["url"], "stored": stored, "reason": said[:OUTPUT_LIMIT]})
        elif not principal:
            notes[named].append(said)
    services = {
        "matrix": guarded(lambda: matrix_state(args.matrix, args.secret_tool)), "openproject": guarded(lambda: openproject_state(args.openproject, args.secret_tool, send, now)),
        "github": guarded(lambda: github_state(args.secret_tool, send)),
    }
    for name, said in notes.items():
        if said and not services[name]["connected"]:
            services[name]["reason"] = "; ".join(said)[:OUTPUT_LIMIT]
    hub_api.call(hostkey.signed_request(base, key, "POST", STATUS_ROUTE, {"services": services, **pending_report(args.secret_tool, now)}, now), hub_api.SLACK)
    principals.act_cycle(base, key, trust, str(args.secret_tool), send, credentials, now)
    return services


def main() -> int:
    parser = argparse.ArgumentParser(prog="connections")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--approvers", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--openproject", type=Path, default=Path(os.path.expanduser(openproject_sources.HOST_PATH)))
    parser.add_argument("--secret-tool", type=Path, required=True)
    parser.add_argument("--code", action="store_true")
    args = parser.parse_args()
    trust = verifier.Trust(approvers=args.approvers, replay=args.replay, origin=signing.origin_of(args.port))
    if args.code:
        key = hostkey.renewed(str(args.secret_tool))
        public = hostkey.public_of(key)
        print(f"pairing code {offered_code(hub_api.base_url(args.port), key, time.time())}")
        print(f"key fingerprint {hostkey.fingerprint(public['sign'], public['seal'])}")
        return 0
    try:
        cycle(hub_api.base_url(args.port), args, trust, openproject.send_http, time.time())
    except (OSError, ValueError, TypeError) as error:
        print(f"connections: {type(error).__name__}"[:OUTPUT_LIMIT], file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
