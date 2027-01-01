"""Args:
    The OpenProject sources of the host file HOST_FILE in
    ~/.config/kvb-orchestrator, which the hub mounts read-only, so only an
    operator row on the host changes them (`client/openproject.py pick`,
    requirement 145):
    url: the https base of the instance, without user info, query,
        fragment or trailing slash.
    projects: the ids of the ticked projects, their work packages and
        versions are read.
    boards: the ids of the ticked boards (OpenProject grids), their work
        packages are read and carry the board.
    The API token is never part of it: client/openproject.py reads it from
    the operator's keyring through `secret-tool lookup service
    KEYRING_SERVICE url <url>`, stored once with store_command(url).

Returns:
    HOST_DEFAULTS, host_problem(), command(), lookup_argv() and
    store_command(); the hub imports this module too, so it reads no file
    and reaches no network.
"""

from __future__ import annotations

import re
import shlex

HOST_FILE = "openproject.json"
HOST_PATH = f"~/.config/kvb-orchestrator/{HOST_FILE}"
SCRIPT_PATH = "~/.local/share/kvb-orchestrator/client/openproject.py"
HOST_KEYS = ("url", "projects", "boards")
HOST_DEFAULTS = {"url": "", "projects": [], "boards": []}
KEYRING_SERVICE = "kvb-orchestrator-openproject"
KEYRING_LABEL = "OpenProject API token for the Orchestrator"
AGENTS_SERVICE = "kvb-orchestrator-openproject-agents"
AGENTS_LABEL = "OpenProject API token of the agents' own user"
OAUTH_SERVICE = "kvb-orchestrator-openproject-oauth"
OAUTH_LABEL = "OpenProject OAuth tokens for the Orchestrator"
URL = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[1-9][0-9]{0,4})?(?:/[A-Za-z0-9._~-]{1,100}){0,8}")
IDS_LIMIT = 50
ID_LIMIT = 10**9


def ids_problem(value: object, name: str) -> str:
    """Returns:
        "" when value lists at most IDS_LIMIT distinct whole ids from 1 to
        ID_LIMIT; else what is wrong.
    """
    if not isinstance(value, list) or len(value) > IDS_LIMIT:
        return f"{name} must list at most {IDS_LIMIT} ids"
    if not all(isinstance(entry, int) and not isinstance(entry, bool) and 0 < entry <= ID_LIMIT for entry in value) or len(set(value)) != len(value):
        return f"{name} must list distinct whole ids from 1 to {ID_LIMIT}"
    return ""


def host_problem(raw: object) -> str:
    """Returns:
        "" when raw holds exactly HOST_KEYS: url "" or an https base URL
        accepts, and the ticked project and board ids; else what is wrong.
    """
    if not isinstance(raw, dict) or set(raw) != set(HOST_KEYS):
        return f"the OpenProject sources must be an object with {', '.join(HOST_KEYS)}"
    url = raw["url"]
    if not isinstance(url, str) or (url and not URL.fullmatch(url)):
        return "url must be empty or an https base like https://openproject.example without user info, query or trailing slash"
    return ids_problem(raw["projects"], "projects") or ids_problem(raw["boards"], "boards")


def command(config: dict) -> str:
    """Returns:
        The operator row that writes config into the host file; "" without
        a url. Joined unquoted so the shell expands the leading ~: every
        word is a fixed path, a url URL accepts or a whole id.
    """
    if not config.get("url"):
        return ""
    return " ".join(["python3", SCRIPT_PATH, "pick", "--file", HOST_PATH, "--url", config["url"], *picks(config)])


def picks(config: dict) -> list[str]:
    return [*(["--projects", *map(str, config["projects"])] if config.get("projects") else []), *(["--boards", *map(str, config["boards"])] if config.get("boards") else [])]


def lookup_argv(url: str) -> list[str]:
    return ["secret-tool", "lookup", "service", KEYRING_SERVICE, "url", url]


def oauth_attributes(url: str) -> list[str]:
    """Returns:
        The Secret Service attributes of the OAuth tokens of url
        (requirement 191): a JSON object of access_token, refresh_token,
        client_id and expires that client/connections.py stores and
        refreshes.
    """
    return ["service", OAUTH_SERVICE, "url", url]


def store_command(url: str) -> str:
    """Returns:
        The operator row that stores the API token for url in the keyring;
        secret-tool asks for it, so it never lands in a shell history.
    """
    return shlex.join(["secret-tool", "store", f"--label={KEYRING_LABEL}", "service", KEYRING_SERVICE, "url", url or "https://openproject.example"])


def agents_lookup_argv(url: str) -> list[str]:
    return ["secret-tool", "lookup", "service", AGENTS_SERVICE, "url", url]


def agents_store_command(url: str) -> str:
    """Returns:
        The operator row that stores the token of the user OpenProject knows
        the agents by (requirement 453), never the operator's own.
    """
    return shlex.join(["secret-tool", "store", f"--label={AGENTS_LABEL}", "service", AGENTS_SERVICE, "url", url])
