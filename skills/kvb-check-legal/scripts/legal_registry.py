"""The licence npm, PyPI and crates.io state for one version of a package.

Only the description of a version is read, no package is loaded or installed.
What a registry says is text of strangers: it is cut, cleaned and shown, never
followed.
"""

from __future__ import annotations

import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple
from urllib.parse import quote

HOMES = {"npm": "https://registry.npmjs.org", "pypi": "https://pypi.org", "crates": "https://crates.io"}
NAME = re.compile(r"(?:@[\w~-][\w.~-]*/)?[\w~-][\w.~-]*")
VERSION = re.compile(r"(?:\w[\w.!+~-]*)?")
# crates.io blocks clients that ask more than once a second: https://crates.io/data-access
ASKERS = {"npm": 8, "pypi": 8, "crates": 1}
PAUSE_S = {"npm": 0, "pypi": 0, "crates": 1}
TIMEOUT_S = 10
TRIES = 2
SILENCES = 6
LIMIT = 32 << 20
SHOWN = 120


class Answer(NamedTuple):
    """version is the one the registry described; problem says why licence is
    empty, and project is the address of the source code the registry names.
    """

    version: str
    licence: str
    read_from: str
    problem: str
    project: str


class Unanswered(Exception):
    """silent: whether the registry gave no answer at all."""

    def __init__(self, reason: str, silent: bool):
        super().__init__(reason)
        self.silent = silent


def shown(text: object) -> str:
    """Returns:
        The text on one line without control characters, cut at SHOWN.
    """
    plain = " ".join("".join(char if char.isprintable() else " " for char in str(text)).split())
    return plain if len(plain) <= SHOWN else f"{plain[:SHOWN]}..."


def address(registry: str, name: str, version: str) -> str:
    """Args:
        version: "" asks for the newest one.
    """
    home, name, version = HOMES[registry], quote(name, safe="@"), quote(version, safe="")
    if registry == "npm":
        return f"{home}/{name}/{version or 'latest'}"
    if registry == "pypi":
        return f"{home}/pypi/{name}/{version}/json" if version else f"{home}/pypi/{name}/json"
    return f"{home}/api/v1/crates/{name}/{version}" if version else f"{home}/api/v1/crates/{name}"


def fetched(url: str, home: str) -> dict:
    """Raises:
        Unanswered: the registry is silent, refuses, or sends something else.
    """
    asked = urllib.request.Request(url, headers={"User-Agent": "licence-scope (reads the licence of a version)", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(asked, timeout=TIMEOUT_S) as answer:
            body, place = answer.read(LIMIT + 1), answer.geturl()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Unanswered("the registry has no such version", silent=False) from error
        raise Unanswered(f"the registry answered {error.code}", silent=True) from error
    except (OSError, http.client.HTTPException) as error:
        raise Unanswered(f"the registry gave no answer: {shown(getattr(error, 'reason', error))}", silent=True) from error
    if not place.startswith(f"{home}/") or len(body) > LIMIT:
        raise Unanswered("the registry sent an answer too large to read or from another host", silent=False)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise Unanswered("the registry sent no JSON", silent=False) from error
    if not isinstance(data, dict):
        raise Unanswered("the registry sent no description of a version", silent=False)
    return data


def npm_told(data: dict) -> tuple[str, str, str]:
    stated = data.get("license") or data.get("licenses") or []
    each = [entry.get("type") if isinstance(entry, dict) else entry for entry in (stated if isinstance(stated, list) else [stated])]
    repository = data.get("repository")
    return data["version"], ", ".join(str(entry) for entry in each if entry), str((repository.get("url") if isinstance(repository, dict) else repository) or "")


def pypi_told(data: dict) -> tuple[str, str, str]:
    info = data["info"]
    classified = ", ".join(entry.split(" :: ")[-1] for entry in info.get("classifiers") or [] if entry.startswith("License :: "))
    stated = str(info.get("license_expression") or info.get("license") or "").strip().split("\n")[0]
    both = f"{stated} (classifier: {classified})" if stated and classified else stated + classified
    return info["version"], both, project_of(info)


def project_of(info: dict) -> str:
    urls = info.get("project_urls") or {}
    return str(next((url for name, url in urls.items() if re.match(r"(?i)(?:source|repo|code|github)", name)), info.get("home_page")) or "")


def crates_told(data: dict) -> tuple[str, str, str]:
    crate = data.get("crate") or {}
    newest = crate.get("max_stable_version") or crate.get("max_version")
    entry = data.get("version") or next(row for row in data["versions"] if row["num"] == newest)
    return entry["num"], str(entry.get("license") or ""), str(entry.get("repository") or crate.get("repository") or "")


TOLD = {"npm": npm_told, "pypi": pypi_told, "crates": crates_told}


class Registry:
    """One registry; after SILENCES unanswered questions in a row it counts as
    silent and the rest is not asked, so a dead host costs seconds, not hours.
    """

    def __init__(self, name: str):
        self.name = name
        self.silences = 0

    def ask(self, question: tuple[str, str]) -> Answer:
        """Args:
            question: name and exact version, "" for the newest one.
        """
        name, version = question
        if not (NAME.fullmatch(name) and VERSION.fullmatch(version)):
            return Answer(shown(version), "", "", "no name or version this registry could hold", "")
        url = address(self.name, name, version)
        problem = "the registry is silent, not asked again"
        for _ in range(TRIES):
            if self.silences >= SILENCES:
                break
            time.sleep(PAUSE_S[self.name])
            try:
                data = fetched(url, HOMES[self.name])
            except Unanswered as error:
                problem, self.silences = str(error), self.silences + 1 if error.silent else 0
                if not error.silent:
                    break
            else:
                self.silences = 0
                return self.read(data, version, url)
        return Answer(version, "", url, problem, "")

    def read(self, data: dict, version: str, url: str) -> Answer:
        try:
            described, licence, project = TOLD[self.name](data)
        except (KeyError, TypeError, AttributeError, StopIteration) as error:
            return Answer(version, "", url, f"the registry's answer has an unknown form: {error!r}", "")
        return Answer(shown(described), shown(licence), url, "" if licence.strip() else "the registry names no licence for this version", shown(project))


def answers(registry: str, questions: list[tuple[str, str]]) -> dict[tuple[str, str], Answer]:
    asked = list(dict.fromkeys(questions))
    seconds = len(asked) * PAUSE_S[registry]
    if seconds > TIMEOUT_S:
        print(f"asking {HOMES[registry]} for {len(asked)} licences, one a second: about {seconds} s", file=sys.stderr)
    with ThreadPoolExecutor(ASKERS[registry]) as askers:
        return dict(zip(asked, askers.map(Registry(registry).ask, asked), strict=True))
