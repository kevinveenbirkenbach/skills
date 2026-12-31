"""Read the pinned forks and the settings of the fork commands."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
FULL = re.compile(rf"{NAME.pattern}/{NAME.pattern}")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*")
API = re.compile(r"https://[^/@]+(?:/[^@]*)?|http://127\.0\.0\.1:[0-9]+")
GIT = re.compile(r"https://[^/@]+|file:///.+")
OWN, FOREIGN, OPERATOR = "own", "foreign", "operator"
USES = (OWN, FOREIGN, OPERATOR)
ALARMS = ("diverged", "conflict", "identity", "unreadable", "refused")
MOST_DAYS = 90


class Refused(Exception):
    pass


class Fork(NamedTuple):
    """Args:
        name: the repository of the fork, below login.
        upstream: owner/name the fork must come from.
        id: GitHub's number of the upstream, which a new repository of the same name does not have.
        branch: the default branch both sides must have.
        use: one of USES, how a new state may be taken over.
        listed: active even without a push or a pull request.
        guarded: patterns of paths whose change is the operator's.
    """

    name: str
    login: str
    upstream: str
    id: int
    branch: str
    use: str
    listed: bool
    guarded: tuple[str, ...]

    @property
    def full(self) -> str:
        return f"{self.login}/{self.name}"


class Settings(NamedTuple):
    login: str
    api: str
    git: str
    active_days: int
    state: Path
    messages: dict[str, str]
    forks: dict[str, Fork]

    def fork(self, name: str) -> Fork:
        if name not in self.forks:
            raise Refused(f"{name} is not pinned; add its upstream, id and branch to the settings")
        return self.forks[name]


def need(good: bool, message: str) -> None:
    if not good:
        raise Refused(message)


def pinned(login: str, name: str, row: dict) -> Fork:
    fork = Fork(name, login, row["upstream"], row["id"], row["branch"], row["use"], row["listed"], tuple(row["guarded"]))
    need(bool(NAME.fullmatch(name)), f"{name!r} is no repository name")
    need(bool(FULL.fullmatch(fork.upstream)), f"{name}: upstream is not owner/name")
    need(fork.upstream.split("/")[0].lower() != login.lower(), f"{name}: the upstream belongs to {login} itself")
    need(type(fork.id) is int and type(fork.listed) is bool, f"{name}: id is no number or listed is not true or false")
    need(bool(BRANCH.fullmatch(fork.branch)), f"{name}: {fork.branch!r} is no branch name")
    need(fork.use in USES, f"{name}: use is none of {', '.join(USES)}")
    return fork


def worded(messages: dict) -> dict[str, str]:
    for alarm in ALARMS:
        messages[alarm].format(name="", upstream="", files="", pull="")
    return messages


def load(path: Path) -> Settings:
    """Returns:
        The settings of a JSON file in the form forks.md shows; Refused names
        what is missing or wrong.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        login = data["login"]
        forks = {name: pinned(login, name, row) for name, row in data["forks"].items()}
        settings = Settings(login, data["api"], data["git"], data["active_days"], Path(data["state"]), worded(data["messages"]), forks)
    except KeyError as error:
        raise Refused(f"{path} lacks {error}, or a message names an unknown field") from error
    except (OSError, ValueError, TypeError, AttributeError, IndexError) as error:
        raise Refused(f"{path} is unreadable: {error}") from error
    need(bool(NAME.fullmatch(login)), "login is no account name")
    need(bool(API.fullmatch(settings.api)), "api is no https address")
    need(bool(GIT.fullmatch(settings.git)), "git is no https address")
    need(type(settings.active_days) is int and 0 < settings.active_days <= MOST_DAYS, f"active_days is not 1 to {MOST_DAYS}")
    need(settings.state.is_absolute(), "state is no absolute path")
    return settings
