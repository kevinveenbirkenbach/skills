from __future__ import annotations

import re

import openproject_sources
import signing

GRANT_KIND = "grant"
CREDENTIAL_KIND = "credential"
REVOKE_KIND = "credential-revoke"
ACT_KIND = "act"
GRANT_KEYS = ("kind", "action", "principal", "service", "target", "expires")
GRANT_SECONDS = 30 * 86400
CREDENTIAL_KEYS = ("kind", "principal", "service", "url", "credential", "nonce")
REVOKE_KEYS = ("kind", "principal", "service", "url")
ACT_KEYS = ("kind", "principal", "service", "action", "target", "number", "title", "text", "status")
GRANT_ACTIONS = ("grant", "revoke")
SERVICES = ("matrix", "openproject", "github", "gitea")
GITHUB_URL = "https://github.com"
GITHUB_API = "https://api.github.com"
PRINCIPAL = re.compile(r"[0-9a-f]{16}")
NONCE = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ROOM = re.compile(r"![^\x00-\x20\x7f:]{1,200}:[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::[0-9]{1,5})?")
PROJECT = re.compile(r"[1-9][0-9]{0,11}")
REPOSITORY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}")
TARGETS = {"matrix": ROOM, "openproject": PROJECT, "github": REPOSITORY, "gitea": REPOSITORY}
TARGET_WORDS = {"matrix": "a Matrix room id !room:server", "openproject": "the numeric id of an OpenProject project", "github": "a repository owner/name", "gitea": "a repository owner/name"}
SERVICE_ACTIONS = {"matrix": ("send",), "openproject": ("comment", "status"), "github": ("comment", "issue"), "gitea": ("comment", "issue")}
ACT_FIELDS = {"send": ("text",), "comment": ("number", "text"), "status": ("number", "status"), "issue": ("title", "text")}
NUMBER_LIMIT = 10**12
TITLE_LIMIT = 256
TEXT_LIMIT = 20000
KEYRING_SERVICE = "kvb-orchestrator-principal"
KEYRING_LABEL = "Orchestrator principal credential"


def url_problem(service: object, url: object) -> str | None:
    """Returns:
        Why url is no base of service, or None: GITHUB_URL for GitHub, an
        https base without user info, query or trailing slash otherwise.
    """
    if not isinstance(url, str) or not openproject_sources.URL.fullmatch(url) or (service == "github" and url != GITHUB_URL):
        return f"url must be an https base like https://service.example without user info, query or trailing slash ({GITHUB_URL} for GitHub)"
    return None


def target_problem(service: object, target: object) -> str | None:
    if service not in SERVICES:
        return f"service must be one of {', '.join(SERVICES)}"
    if not isinstance(target, str) or not TARGETS[service].fullmatch(target):
        return f"target must be {TARGET_WORDS[service]}"
    return None


def grant_item(action: str, principal: str, service: str, target: str, expires: int) -> dict:
    """Args:
        action: grant adds the right, revoke drops it.
        principal: the 16-hex id of an internal principal.
        service: one of SERVICES.
        target: the room, project or repository the right covers, shaped by
            TARGETS; a grant covers exactly this one target.
        expires: the epoch second the grant ends, at most GRANT_SECONDS
            ahead when signed; a renewal signs a new grant. A revocation
            names the expires of the exact grant it revokes.

    Returns:
        The item the operator's passkey signs; the host client acts for a
        principal only under an unexpired, unrevoked grant item a pinned key
        signed.
    """
    return {"kind": GRANT_KIND, "action": action, "principal": principal, "service": service, "target": target, "expires": expires}


def grant_problem(item: object) -> str | None:
    texts = ("kind", "action", "principal", "service", "target")
    if not isinstance(item, dict) or set(item) != set(GRANT_KEYS) or item.get("kind") != GRANT_KIND or not all(isinstance(item[key], str) for key in texts):
        return f"a grant holds exactly {', '.join(GRANT_KEYS)} with kind {GRANT_KIND}"
    if not whole(item["expires"]):
        return "expires must be the epoch second the grant ends"
    if item["action"] not in GRANT_ACTIONS:
        return f"action must be one of {', '.join(GRANT_ACTIONS)}"
    if not PRINCIPAL.fullmatch(item["principal"]):
        return "principal must be the 16-hex id of a principal"
    return target_problem(item["service"], item["target"]) or signing.encoding_problem(item, GRANT_KIND) or signing.hidden_problem(item, GRANT_KIND)


def credential_item(principal: str, service: str, url: str, credential: str, nonce: str) -> dict:
    """Args:
        principal: the 16-hex id of the internal principal the token acts for.
        service: one of SERVICES.
        url: the https base the token belongs to (GITHUB_URL for GitHub).
        credential: hostkey.sealed_digest() of the token sealed to the host
            client for "secret:<nonce>"; never the token or a digest of it.
        nonce: the single-use nonce the hub issued for this setup.

    Returns:
        The item the operator's passkey signs before the host client stores
        the token under credential_attributes() in the Secret Service.
    """
    return {"kind": CREDENTIAL_KIND, "principal": principal, "service": service, "url": url, "credential": credential, "nonce": nonce}


def credential_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != set(CREDENTIAL_KEYS) or item.get("kind") != CREDENTIAL_KIND or not all(isinstance(item[key], str) for key in CREDENTIAL_KEYS):
        return f"a credential holds exactly {', '.join(CREDENTIAL_KEYS)} as text with kind {CREDENTIAL_KIND}"
    if not PRINCIPAL.fullmatch(item["principal"]):
        return "principal must be the 16-hex id of a principal"
    if item["service"] not in SERVICES:
        return f"service must be one of {', '.join(SERVICES)}"
    if not NONCE.fullmatch(item["nonce"]):
        return "nonce must be 43 base64url characters the page drew for this setup"
    if not DIGEST.fullmatch(item["credential"]):
        return "credential must be the sha256 of the sealed token"
    return url_problem(item["service"], item["url"]) or signing.hidden_problem(item, CREDENTIAL_KIND)


def revoke_item(principal: str, service: str, url: str) -> dict:
    """Returns:
        The item the operator's passkey signs to revoke a principal's
        credential: the hub refuses the next call at once, the host client
        clears the Secret Service item only under this signature.
    """
    return {"kind": REVOKE_KIND, "principal": principal, "service": service, "url": url}


def revoke_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != set(REVOKE_KEYS) or item.get("kind") != REVOKE_KIND or not all(isinstance(item[key], str) for key in REVOKE_KEYS):
        return f"a revocation holds exactly {', '.join(REVOKE_KEYS)} as text with kind {REVOKE_KIND}"
    if not PRINCIPAL.fullmatch(item["principal"]) or item["service"] not in SERVICES:
        return "a revocation names a principal and one of " + ", ".join(SERVICES)
    return url_problem(item["service"], item["url"])


def act_item(principal: str, service: str, action: str, target: str, fields: dict) -> dict:
    """Args:
        principal: the calling session's principal.
        service: one of SERVICES.
        action: one of SERVICE_ACTIONS[service].
        target: the room, project or repository, shaped by TARGETS.
        fields: number (work package, issue or pull request), title, text and
            status (an OpenProject status id) as ACT_FIELDS[action] needs
            them; the rest are 0 or "".

    Returns:
        One action of a principal; it carries no secret, the host client
        looks the principal's token up itself.
    """
    return {"kind": ACT_KIND, "principal": principal, "service": service, "action": action, "target": target,
            "number": fields.get("number", 0), "title": fields.get("title", ""), "text": fields.get("text", ""), "status": fields.get("status", 0)}


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < NUMBER_LIMIT


def act_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != set(ACT_KEYS) or item.get("kind") != ACT_KIND:
        return f"an action holds exactly {', '.join(ACT_KEYS)} with kind {ACT_KIND}"
    if not isinstance(item["principal"], str) or not PRINCIPAL.fullmatch(item["principal"]):
        return "principal must be the 16-hex id of a principal"
    problem = target_problem(item["service"], item["target"])
    if problem:
        return problem
    if item["action"] not in SERVICE_ACTIONS[item["service"]]:
        return f"action must be one of {', '.join(SERVICE_ACTIONS[item['service']])} for {item['service']}"
    needed = ACT_FIELDS[item["action"]]
    filled = {"number": whole(item["number"]), "status": whole(item["status"]),
              "title": isinstance(item["title"], str) and 0 < len(item["title"].strip()) and len(item["title"]) <= TITLE_LIMIT and "\n" not in item["title"],
              "text": isinstance(item["text"], str) and 0 < len(item["text"].strip()) and len(item["text"]) <= TEXT_LIMIT}
    empty = {"number": item["number"] == 0, "status": item["status"] == 0, "title": item["title"] == "", "text": item["text"] == ""}
    wrong = next((name for name in ("number", "title", "text", "status") if not (filled[name] if name in needed else empty[name])), None)
    if wrong:
        return f"{item['action']} takes {', '.join(needed)}; {wrong} is missing, malformed or not taken"
    return signing.encoding_problem(item, ACT_KIND)


def credential_attributes(principal: str, service: str, url: str) -> list[str]:
    """Returns:
        The Secret Service attributes of one principal's token for one
        service and base; no other principal, service or base finds it.
    """
    return ["service", KEYRING_SERVICE, "principal", principal, "kind", service, "url", url]
