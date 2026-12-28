"""Args:
    One connection job of the hub as connections.py opened it: {service,
    method, item, proof, secret, digest, verifier, redirect}; item is what
    the operator's passkey signed.

Returns:
    item_problem(): why the job is none a passkey may have signed, checked
    before the signature itself. The shapes a credential, a login and a
    nonce hold stand here too.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

import openproject_sources
import principal_items

TOKEN = re.compile(r"[\x21-\x7e]{8,4096}")
PASSWORD = re.compile(r"[^\x00-\x1f\x7f]{1,512}")
NONCE = re.compile(r"[A-Za-z0-9_-]{43}")
MATRIX_USER = re.compile(r"@?[a-z0-9._=/+-]{1,255}(?::[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?)?")
CLIENT_ID = re.compile(r"[A-Za-z0-9._~-]{8,200}")
LOGIN = re.compile(r"[^\x00-\x1f\x7f]{1,200}")
REDIRECT = re.compile(r"http://localhost:[0-9]{1,5}/api/connect/openproject/callback")
SERVICE_METHODS = {"matrix": ("token", "password"), "openproject": ("token", "oauth"), "github": ("token",)}
ITEM_KEYS = ("kind", "service", "method", "url", "credential", "nonce")
METHOD_KEYS = (("password", "account"), ("oauth", "challenge"))
GITHUB_URL = "https://github.com"
ACCOUNT_KIND = "connect-account"
ACCOUNT_SHAPES = {"url": openproject_sources.URL, "client_id": CLIENT_ID, "account": LOGIN, "nonce": NONCE}
ACCOUNT_KEYS = {"kind", "service", *ACCOUNT_SHAPES}


def matches(pattern: re.Pattern, value: object) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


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


def of_principal(item: object) -> bool:
    return isinstance(item, dict) and item.get("kind") == principal_items.CREDENTIAL_KIND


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
    if not matches(TOKEN, job.get("secret")):
        return "the job carries no credential"
    return token_problem(job)


def account_problem(job: dict) -> str | None:
    """Returns:
        Why a confirm job's item is no OpenProject account confirmation a
        passkey may have signed, or None: kind ACCOUNT_KIND, an https base,
        an OAuth client id, an account and the flow nonce.
    """
    item = job.get("item")
    if not isinstance(item, dict) or set(item) != ACCOUNT_KEYS or item["kind"] != ACCOUNT_KIND or item["service"] != "openproject" or job.get("service") != "openproject":
        return "the item is no OpenProject account confirmation"
    shaped = all(matches(shape, item[name]) for name, shape in ACCOUNT_SHAPES.items())
    return None if shaped else "the account confirmation is malformed"


def kind_problem(item: object) -> str | None:
    if isinstance(item, dict):
        keys = {*ITEM_KEYS, *(key for method, key in METHOD_KEYS if item.get("method") == method)}
        if set(item) == keys and item["kind"] == "connect" and item["method"] in SERVICE_METHODS.get(item["service"], ()):
            return None
    return "the item is no connection of a known service and method"


def base_problem(job: dict) -> str | None:
    item = job["item"]
    if item["service"] != job.get("service") or item["method"] != job.get("method") or not matches(openproject_sources.URL, item["url"]):
        return "the item names another service, another method or no https base"
    if item["service"] == "github" and item["url"] != GITHUB_URL:
        return f"a GitHub token belongs to {GITHUB_URL} only"
    return None


def secret_problem(job: dict) -> str | None:
    if not matches(PASSWORD if job["method"] == "password" else TOKEN, job.get("secret")):
        return "the job carries no credential"
    return None if matches(NONCE, job["item"]["nonce"]) else "the item names no flow nonce"


def password_problem(job: dict) -> str | None:
    if not matches(MATRIX_USER, job["item"]["account"]):
        return "the sign-in names no Matrix user"
    return None if sealed_matches(job["item"], job) else "the password is not the one the passkey signed"


def token_problem(job: dict) -> str | None:
    return None if sealed_matches(job["item"], job) else "the token is not the one the passkey signed"


def oauth_problem(job: dict) -> str | None:
    item, verifier_text = job["item"], job.get("verifier")
    if not (matches(CLIENT_ID, item["credential"]) and matches(TOKEN, verifier_text) and matches(REDIRECT, job.get("redirect"))):
        return "the OAuth flow is malformed"
    signed = item["challenge"]
    if isinstance(signed, str) and hmac.compare_digest(pkce_challenge(verifier_text).encode("ascii"), signed.encode("utf-8")):
        return None
    return "the PKCE verifier is not the one whose challenge the passkey signed"


METHOD_PROBLEMS = {"password": password_problem, "token": token_problem, "oauth": oauth_problem}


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
    if of_principal(job.get("item")):
        return credential_problem(job)
    return kind_problem(job.get("item")) or base_problem(job) or secret_problem(job) or METHOD_PROBLEMS[job["method"]](job)
