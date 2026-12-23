"""Args:
    The operator's OpenProject sign-in of requirement 191: a pasted API
    token, or an OAuth authorization code with its PKCE verifier.

Returns:
    connect() and confirm_account(), which store what a job brought: an API
    token at once under the key client/openproject.py reads, OAuth tokens
    held pending under PENDING_KEYRING for PENDING_SECONDS until the
    passkey confirms the account OpenProject names for them;
    settled_pending() and pending_report() of the sign-in that waits,
    refreshed() for tokens about to expire, and store(), which hands any
    secret to the Secret Service. A secret never reaches an argv, a log
    line or an error.
"""

from __future__ import annotations

import hmac
import json
import subprocess
import urllib.parse
from pathlib import Path

import openproject
import openproject_sources
from jobchecks import LOGIN, TOKEN, matches

SECRET_SECONDS = 15
REFRESH_MARGIN = 300
PENDING_KEYRING = ["service", "kvb-orchestrator-openproject-pending"]
PENDING_LABEL = "Orchestrator OpenProject sign-in awaiting confirmation"
PENDING_SECONDS = 600
MISMATCH = "account mismatch: OpenProject names another account for the pending tokens; they were discarded, sign in again"
EXPIRED = "the OpenProject sign-in was not confirmed within 10 minutes; its tokens were discarded, sign in again"
CANCELLED = "the OpenProject sign-in was cancelled; its tokens were discarded"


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


def token_request(url: str, form: dict, send: openproject.Send) -> dict:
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
    if not isinstance(answer, dict) or not matches(TOKEN, answer.get("access_token")):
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


def signed_in_as(url: str, tokens: dict, send: openproject.Send) -> str:
    """Returns:
        The login OpenProject's /users/me names for the access token, never
        the display name; Refused when it names no login.
    """
    me = openproject.Client(url, f"{openproject.BEARER}{tokens['access_token']}", send).request("GET", "/users/me")
    login = me.get("login") if isinstance(me, dict) else None
    if not matches(LOGIN, login):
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


def connect(job: dict, secret_tool: Path, config_path: Path, send: openproject.Send, now: float) -> str:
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


def confirm_account(job: dict, secret_tool: Path, config_path: Path, send: openproject.Send, now: float) -> str:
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


def refreshed(url: str, tokens: dict, secret_tool: Path, send: openproject.Send, now: float) -> dict:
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
