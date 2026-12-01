"""Args:
    The GitHub sources of the host file HOST_FILE in
    ~/.config/kvb-orchestrator, which the hub mounts read-only, so only an
    operator row on the host changes them (decision 7 of requirement 126);
    client/github_owners.py reads and writes that file, client/github.py
    samples GitHub with it and client/runner.py acts only inside its owners:
    owners: the GitHub logins whose repositories are sampled.
    waits: review requested from the operator, assigned, mentioned, and own
        PRs with new reviews or red checks.
    admin_issues: every open issue of a repository the operator administers.
    open_prs: every open PR.
    created: every open issue and PR the operator created.
    scope: which repositories the sources read (requirement 144), optional,
        SCOPES[0] when missing: all, the repositories the gh user owns,
        administers or is a member of, every repository the user is
        involved in, and the owners; owned, the owned and administered
        repositories and the owners; owners, the owners' repositories only.
        Scope all reads the open PRs and issues of the member repositories
        without a switch; the hub serves such an item without a source, so
        it is no Match card unless it waits on the operator.
    The github section of the hub settings keeps only mig: the https base of
    MIG, which serves /updates and /artifact for infinito-nexus/core and its
    forks; "" links none. A section of an older hub that still names the
    owners or sources passes, and those keys are dropped.

Returns:
    DEFAULTS, problem() and section() for the hub section, HOST_DEFAULTS,
    host_problem(), scoped() and command() for the host file; the hub imports this
    module too, so it reads no file and reaches no network.
"""

from __future__ import annotations

import re

SOURCES = ("waits", "admin_issues", "open_prs", "created")
HOST_KEYS = ("owners", *SOURCES)
SCOPE = "scope"
SCOPES = ("all", "owned", "owners")
HOST_DEFAULTS = {"owners": ["infinito-nexus", "kevinveenbirkenbach"], "waits": True, "admin_issues": False, "open_prs": False, "created": False, SCOPE: SCOPES[0]}
HOST_FILE = "github-sources.json"
HOST_PATH = f"~/.config/kvb-orchestrator/{HOST_FILE}"
SCRIPT_PATH = "~/.local/share/kvb-orchestrator/client/github_owners.py"
DEFAULTS = {"mig": ""}
OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
OWNERS_LIMIT = 10
MIG = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[1-9][0-9]{0,4})?(?:/[A-Za-z0-9._~/-]{0,200})?")


def problem(raw: object) -> str:
    """Returns:
        "" when raw is a hub github section holding mig, "" or an https base
        without query, user info or a trailing slash, and besides it at most
        the HOST_KEYS an older hub stored; else what is wrong.
    """
    if not isinstance(raw, dict) or "mig" not in raw or not set(raw) <= {"mig", *HOST_KEYS}:
        return "github must be an object with mig"
    mig = raw["mig"]
    if not isinstance(mig, str) or (mig and (not MIG.fullmatch(mig) or mig.endswith("/"))):
        return "github.mig must be empty or an https base like https://mig.example without a trailing slash"
    return ""


def section(raw: dict) -> dict:
    return {"mig": raw["mig"]}


def host_problem(raw: object) -> str:
    """Returns:
        "" when raw holds exactly HOST_KEYS and at most SCOPE besides: 1 to
        OWNERS_LIMIT distinct owner logins, a true or false per source and
        one of SCOPES; else what is wrong.
    """
    if not isinstance(raw, dict) or set(raw) - {SCOPE} != set(HOST_KEYS):
        return f"the GitHub sources must be an object with {', '.join(HOST_KEYS)} and an optional {SCOPE}"
    if raw.get(SCOPE, SCOPES[0]) not in SCOPES:
        return f"{SCOPE} must be one of {', '.join(SCOPES)}"
    owners = raw["owners"]
    if not isinstance(owners, list) or not 0 < len(owners) <= OWNERS_LIMIT or not all(isinstance(owner, str) and OWNER.fullmatch(owner) for owner in owners) or len({owner.lower() for owner in owners}) != len(owners):
        return f"owners must list 1 to {OWNERS_LIMIT} distinct GitHub logins"
    wrong = next((source for source in SOURCES if not isinstance(raw[source], bool)), "")
    return f"{wrong} must be true or false" if wrong else ""


def command(config: dict) -> str:
    """Returns:
        The operator row that writes config into the host file.
    """
    on = [source for source in SOURCES if config.get(source) is True]
    return " ".join(["python3", SCRIPT_PATH, "--file", HOST_PATH, "--owners", *config.get("owners", []), *(["--on", *on] if on else []), "--scope", config.get(SCOPE) or SCOPES[0]])


def scoped(config: dict) -> dict:
    """Returns:
        config, a host_problem()-accepted object, with SCOPE filled in.
    """
    return {**config, "owners": list(config["owners"]), SCOPE: config.get(SCOPE) or SCOPES[0]}
