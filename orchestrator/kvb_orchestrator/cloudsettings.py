"""The cloud part of the routing setting (requirements 341, 348 and 464)."""

from __future__ import annotations

import json
import re

from .errors import ToolError

STARTS = ("operator-row", "hub")
RETIRED_START = "agent"
CLOUD_KEYS = ("start", "repos", "confirmed", "secrets", "packages")
CONFIRMS = ("ruleset", "app", "card146")
REPOS_LIMIT = 100
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
SECRETS_LIMIT = 100
SECRET_LIMIT = 200
SECRET = re.compile(r"[^\x00-\x1f\x7f]+")
SECRET_RULES = ["inventories/**", "**/vault*.yml", "**/vault*.yaml", "**/*.vault", "**/.env*", "**/*.pem", "**/*.key", "**/.git-credentials", "**/.netrc", "**/.docker/config.json",
                "**/.aws/**", "**/credentials.json", "~/.ssh/**", "**/*.kdbx", "**/*.kdb"]
PACKAGES_LIMIT = 65_536


def chosen(raw: object, values: tuple, name: str) -> object:
    if raw not in values or isinstance(raw, bool):
        raise ToolError(f"{name} must be one of {', '.join(map(str, values))}")
    return raw


def cloud_setting(raw: object) -> dict:
    """Args:
        raw: {start, repos, confirmed, secrets, packages}: packages is
            cloud_packages()'s, none where nothing is set; confirmed holds the
            operator's ruleset, GitHub App and card 146 confirmations per
            repository (none in a setting saved before them); who starts a
            cloud session, one
            operator row per swarm round or the hub (348 decision 2; agent,
            saved before, reads as operator-row), the repositories opted in
            to the cloud as owner/name (348 decision 1), none in a setting
            saved before them, and the secret rules, globs whose match keeps
            a task's file and so the task local (341).

    Returns:
        The setting; ToolError for another start, more than REPOS_LIMIT
        repositories, one repeated or not owner/name, more than
        SECRETS_LIMIT rules, a rule repeated, empty, longer than
        SECRET_LIMIT or holding a control character.
    """
    if isinstance(raw, dict):
        raw = {"repos": [], "confirmed": {}, "packages": {}, **raw}
    if not isinstance(raw, dict) or set(raw) != set(CLOUD_KEYS):
        raise ToolError(f"routing.cloud must hold exactly {', '.join(CLOUD_KEYS)}")
    repos, confirmed, secrets = cloud_repos(raw["repos"]), cloud_confirmed(raw["confirmed"]), cloud_secrets(raw["secrets"])
    start = STARTS[0] if raw["start"] == RETIRED_START else raw["start"]
    return {"start": chosen(start, STARTS, "routing.cloud.start"), "repos": repos, "confirmed": confirmed, "secrets": secrets, **cloud_packages(raw["packages"])}


def cloud_confirmed(confirmed: object) -> dict[str, dict[str, bool]]:
    """Returns:
        The operator's confirmations per repository, owner/name to {ruleset,
        app, card146} booleans (348 decision 3); ToolError for more than
        REPOS_LIMIT repositories, a name not owner/name, or a map holding
        anything but booleans of those keys; card146 matters for
        infinito-nexus/core only.
    """
    if not isinstance(confirmed, dict) or len(confirmed) > REPOS_LIMIT or not repo_names(confirmed):
        raise ToolError(f"routing.cloud.confirmed maps at most {REPOS_LIMIT} repositories as owner/name")
    if not all(confirms_ok(one) for one in confirmed.values()):
        raise ToolError(f"routing.cloud.confirmed holds per repository only {', '.join(CONFIRMS)}, each true or false")
    return {repo: {key: one[key] for key in CONFIRMS if key in one} for repo, one in confirmed.items()}


def confirms_ok(one: object) -> bool:
    return isinstance(one, dict) and set(one) <= set(CONFIRMS) and all(isinstance(value, bool) for value in one.values())


def repo_names(names: object) -> bool:
    return all(isinstance(name, str) and REPO.fullmatch(name) for name in names)


def cloud_repos(repos: object) -> list[str]:
    """Returns:
        The repositories as owner/name; ToolError for more than REPOS_LIMIT,
        one repeated or not owner/name.
    """
    if not isinstance(repos, list) or len(repos) > REPOS_LIMIT or not repo_names(repos) or len(set(repos)) != len(repos):
        raise ToolError(f"routing.cloud.repos lists at most {REPOS_LIMIT} distinct repositories as owner/name")
    return list(repos)


def cloud_secrets(secrets: object) -> list[str]:
    """Returns:
        The secret rules; ToolError for more than SECRETS_LIMIT, one
        repeated, empty, longer than SECRET_LIMIT or holding a control
        character.
    """
    if not isinstance(secrets, list) or len(secrets) > SECRETS_LIMIT or len(set(map(str, secrets))) != len(secrets):
        raise ToolError(f"routing.cloud.secrets lists at most {SECRETS_LIMIT} distinct rules")
    if not all(isinstance(rule, str) and len(rule) <= SECRET_LIMIT and SECRET.fullmatch(rule) and rule.strip() == rule for rule in secrets):
        raise ToolError(f"routing.cloud.secrets takes globs of 1 to {SECRET_LIMIT} printable characters without surrounding blanks")
    return list(secrets)


def cloud_packages(packages: object) -> dict:
    """Args:
        packages: what package_settings.py of kvb-org-parallel reads; the
            hub's save checks each entry with it.

    Returns:
        {packages}, and nothing where nothing is set.
    """
    if not isinstance(packages, dict) or len(json.dumps(packages)) > PACKAGES_LIMIT:
        raise ToolError(f"routing.cloud.packages is an object of at most {PACKAGES_LIMIT} characters")
    return {"packages": packages} if any(packages.values()) else {}
