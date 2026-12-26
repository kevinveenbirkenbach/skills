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
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import hostkey
import hub_api
import matrix
import openproject
import openproject_sources
import principal_items
import principals
import signing
import verifier
from jobchecks import (
    LOGIN,
    SERVICE_METHODS,
    TOKEN,
    item_problem,
    matches,
    of_principal,
)
from signins import (
    Refused,
    confirm_account,
    connect,
    pending_report,
    refreshed,
    settled_pending,
    store,
)

OUTPUT_LIMIT = 300
REFUSED = "refused: no valid operator signature for this connection"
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


class Turn(NamedTuple):
    """Args:
        key: this host client's paired key pair, which opens each secret.
        args: secret_tool, openproject and matrix of the command line.
        trust: the pinned passkeys, this client's replay store and the
            origin.
        send: the HTTP call of the services.
        now: the epoch second the cycle runs at.
    """

    key: hostkey.HostKey
    args: argparse.Namespace
    trust: verifier.Trust
    send: openproject.Send
    now: float


def refusal(job: dict, trust: verifier.Trust, now: float) -> str | None:
    problem = item_problem(job)
    if problem:
        return f"{REFUSED}: {problem}"
    try:
        verifier.check(job.get("proof"), job["item"], "", trust, now)
    except (signing.Refused, OSError) as error:
        return f"{REFUSED}: {error}"
    return None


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


def matrix_login(url: str, user: str, password: str, send: openproject.Send) -> str:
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
    if status != 200 or not matches(TOKEN, token):
        code = answer.get("errcode") if isinstance(answer, dict) and isinstance(answer.get("errcode"), str) else "no Matrix answer"
        raise Refused(f"POST /login: HTTP {status} {code[:60]}")
    return token


def connect_job(job: dict, args: argparse.Namespace, send: openproject.Send, now: float) -> str:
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


def connected(account: str, expiry: float | None, method: str) -> dict:
    return {"connected": True, "account": account, "expiry": expiry, "reason": "", "method": method}


def unconnected(reason: str, method: str) -> dict:
    return {"connected": False, "account": "", "expiry": None, "reason": reason, "method": method}


def github_state(secret_tool: Path, send: openproject.Send) -> dict:
    """Returns:
        {connected, account, expiry, reason, method} of the GitHub token
        the Repos menu and the account popup store: who GET /user names.
    """
    token = openproject.looked_up([str(secret_tool), "lookup", *GITHUB_KEYRING])
    if not token:
        return unconnected(NO_GITHUB, "")
    status, data = send("GET", f"{GITHUB_API}/user", {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "kvb-orchestrator"}, None)
    try:
        me = json.loads(data) if status == 200 else None
    except ValueError:
        me = None
    login = me.get("login") if isinstance(me, dict) else None
    if not matches(LOGIN, login):
        return unconnected(f"GitHub refused the stored token: GET /user HTTP {status}; create a new one in the account popup", "token")
    return connected(login, None, "token")


def openproject_access(url: str, secret_tool: Path, send: openproject.Send, now: float) -> tuple[str, float | None, str] | None:
    """Returns:
        (credential of openproject.Client, expiry, method) of the API token
        the Secret Service holds for url or else of its OAuth tokens,
        refreshed() first; None for neither.
    """
    token = openproject.looked_up([str(secret_tool), "lookup", "service", openproject_sources.KEYRING_SERVICE, "url", url])
    if token:
        return token, None, "token"
    tokens = openproject.oauth_tokens(url)
    if tokens is None:
        return None
    tokens = refreshed(url, tokens, secret_tool, send, now)
    return f"{openproject.BEARER}{tokens['access_token']}", tokens["expires"], "oauth"


def openproject_state(config_path: Path, secret_tool: Path, send: openproject.Send, now: float) -> dict:
    """Returns:
        {connected, account, expiry, reason, method} of the OpenProject
        connection: the host file's url, the API token or else the OAuth
        tokens of the Secret Service, and who /api/v3/users/me names.
    """
    config, problem = openproject.host_config(config_path)
    if problem or not config["url"]:
        return unconnected(problem or "no OpenProject url: connect it in the account popup", "")
    access = openproject_access(config["url"], secret_tool, send, now)
    if access is None:
        return unconnected(f"no OpenProject credential in the Secret Service for {config['url']}", "")
    credential, expiry, method = access
    me = openproject.Client(config["url"], credential, send).request("GET", "/users/me")
    account = me.get("login") or me.get("name")
    return connected(account if matches(LOGIN, account) else "", expiry, method)


def matrix_state(config_path: Path, secret_tool: Path) -> dict:
    url, token = matrix.homeserver_of(config_path), matrix.token_of(secret_tool)
    if url is None or token is None:
        return unconnected(matrix.NO_SERVER.format(config_path) if url is None else matrix.NO_TOKEN, "")
    return connected(matrix.whoami(matrix.Homeserver(base=url, token=token, send=matrix.opened)), None, "token")


def guarded(check: Callable[[], dict]) -> dict:
    try:
        return check()
    except (OSError, ValueError, TypeError, Refused, matrix.MatrixError, openproject.ApiError) as error:
        return unconnected(f"{type(error).__name__}: {error}"[:OUTPUT_LIMIT], "")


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


def job_outcome(job: object, turn: Turn) -> tuple[str, bool]:
    """Returns:
        (what became of the job, whether its credential is stored): refused
        before anything is stored unless a pinned passkey signed its item;
        a principal's credential is entered in the ledger of principals.py
        too.
    """
    if not isinstance(job, dict):
        return REFUSED, False
    try:
        opened = opened_job(job, turn.key)
        refused = refusal(opened, turn.trust, turn.now)
    except Refused as error:
        refused = f"{REFUSED}: {error}"
    if refused:
        return refused, False
    try:
        said = connect_job(opened, turn.args, turn.send, turn.now)
        if of_principal(opened["item"]):
            principals.ledger_of(turn.trust).stored(opened["item"], opened["proof"])
    except (OSError, ValueError, Refused, subprocess.SubprocessError, openproject.ApiError) as error:
        return f"connection failed: {type(error).__name__}: {error}"[:OUTPUT_LIMIT], False
    return said, True


def taken(jobs: list, turn: Turn, notes: dict[str, list[str]]) -> list[dict]:
    """Args:
        jobs: the queued connections the hub handed out; a cancel job is
            settled_pending()'s.
        notes: per service what became of its jobs, appended to here.

    Returns:
        One {principal, service, url, stored, reason} per credential job of
        a principal, which no service's note names.
    """
    credentials: list[dict] = []
    for job in jobs:
        if isinstance(job, dict) and job.get("method") == "cancel":
            continue
        item = job.get("item") if isinstance(job, dict) else None
        named = job.get("service") if isinstance(job, dict) and job.get("service") in notes else "openproject"
        said, stored = job_outcome(job, turn)
        if not of_principal(item):
            notes[named].append(said)
        elif not principal_items.credential_problem(item):
            credentials.append({"principal": item["principal"], "service": item["service"], "url": item["url"], "stored": stored, "reason": said[:OUTPUT_LIMIT]})
    return credentials


def service_states(turn: Turn, notes: dict[str, list[str]]) -> dict[str, dict]:
    """Returns:
        Per service who its stored credential belongs to; a service without
        a working one gives what became of its jobs as the reason.
    """
    args = turn.args
    services = {
        "matrix": guarded(lambda: matrix_state(args.matrix, args.secret_tool)), "openproject": guarded(lambda: openproject_state(args.openproject, args.secret_tool, turn.send, turn.now)),
        "github": guarded(lambda: github_state(args.secret_tool, turn.send)),
    }
    for name, said in notes.items():
        if said and not services[name]["connected"]:
            services[name]["reason"] = "; ".join(said)[:OUTPUT_LIMIT]
    return services


def cycle(base: str, args: argparse.Namespace, trust: verifier.Trust, send: openproject.Send, now: float) -> dict:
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
    turn = Turn(key, args, trust, send, now)
    credentials = taken(jobs, turn, notes)
    services = service_states(turn, notes)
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
