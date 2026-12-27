"""Output:
    The licence npm, PyPI and crates.io state for one version of a package.
    Only the description of a version is read, no package is loaded or
    installed. What a registry says is text of strangers: it is cut, cleaned
    and shown, never followed.
"""

from __future__ import annotations

import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple
from urllib.parse import quote, urlsplit

HOMES = {"npm": "https://registry.npmjs.org", "pypi": "https://pypi.org", "crates": "https://crates.io"}
NAME = re.compile(r"(?:@[\w~-][\w.~-]*/)?[\w~-][\w.~-]*")
VERSION = re.compile(r"(?:\w[\w.!+~-]*)?")
# Exception: crates.io blocks clients that ask more than once a second: https://crates.io/data-access
ASKERS = {"npm": 8, "pypi": 8, "crates": 1}
PAUSE_S = {"npm": 0, "pypi": 0, "crates": 1}
TIMEOUT_S = 10
# Exception: an agent's shell call ends after ten minutes at most, and then nothing of the list is printed
PATIENCE_S = 420
TRIES = 2
SILENCES = 6
LIMIT = 64 << 20
CHUNK = 1 << 16
SHOWN = 120
NO_LICENCE = {"unknown", "non-standard", "none"}
LONGEST = 4000
JSON, NPM_VERSIONS = "application/json", "application/vnd.npm.install-v1+json"
ABSENT = "the registry has no such package or version"


class Answer(NamedTuple):
    """Attributes:
        version: the one the registry described.
        problem: why licence is empty.
        project: the address of the source code the registry names.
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


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, asked: urllib.request.Request, *answer: object) -> urllib.request.Request | None:
        """Args:
            answer: ends with the address the registry names in its place.

        Raises:
            Unanswered: that address is on another host, which is not asked.
        """
        if urlsplit(answer[-1])[:2] != urlsplit(asked.full_url)[:2]:
            raise Unanswered("the registry sent the question on to another host", silent=False)
        return super().redirect_request(asked, *answer)


ASK = urllib.request.build_opener(Stay).open


def shown(text: object, most: int) -> str:
    """Returns:
        The text on one line without control characters, without the login,
        the query and the fragment of an address, which may hold a key, and
        with its middle left out when it is longer than most.
    """
    told = str(text)
    plain = " ".join("".join(char if char.isprintable() else " " for char in told[:LONGEST]).split())
    plain = re.sub(r"(?<=//)[^/\s\"'<>]*@", "", plain)
    plain = re.sub(r"(//[^\s\"'<>?#]*)[?#][^\s\"'<>]*", r"\1", plain)
    if len(told) > LONGEST:
        return f"{plain[:most]}..."
    return plain if len(plain) <= most else f"{plain[:most // 2]}...{plain[-most // 2:]}"


def address(registry: str, name: str, version: str) -> str:
    """Args:
        version: "" asks for the list of all versions.
    """
    home, name, version = HOMES[registry], quote(name, safe="@"), quote(version, safe="")
    if registry == "pypi":
        return f"{home}/pypi/{name}/{version}/json" if version else f"{home}/pypi/{name}/json"
    base = f"{home}/{name}" if registry == "npm" else f"{home}/api/v1/crates/{name}"
    return f"{base}/{version}" if version else base


def fetched(registry: str, name: str, version: str, wanted: str) -> dict:
    """Args:
        wanted: the media type to ask for.

    Raises:
        Unanswered: the registry is silent, refuses, or sends something else.
    """
    asked = urllib.request.Request(address(registry, name, version), headers={"User-Agent": "licence-scope (reads the licence of a version)", "Accept": wanted})
    try:
        with ASK(asked, timeout=TIMEOUT_S) as answer:
            body = received(answer)
    except urllib.error.HTTPError as error:
        problem = ABSENT if error.code == 404 else f"the registry answered {error.code}"
        raise Unanswered(problem, silent=error.code == 429 or error.code >= 500) from error
    except (OSError, http.client.HTTPException, ValueError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise Unanswered(f"the registry gave no answer: {shown(reason, SHOWN)}", silent=True) from error
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise Unanswered("the registry sent no JSON", silent=False) from error
    if not isinstance(data, dict):
        raise Unanswered("the registry sent no description of a version", silent=False)
    return data


def received(answer: http.client.HTTPResponse) -> bytes:
    """Raises:
        Unanswered: the answer is larger than LIMIT or takes too long as a
            whole, however steadily it comes.
    """
    body, until = bytearray(), time.monotonic() + 3 * TIMEOUT_S
    while part := answer.read1(CHUNK):
        body += part
        if len(body) > LIMIT:
            raise Unanswered("the registry sent an answer too large to read", silent=False)
        if time.monotonic() > until:
            raise Unanswered("the registry answered too slowly", silent=True)
    return bytes(body)


def named(licence: object) -> str:
    """Returns:
        The licence a field states, "" for a word that stands for none.
    """
    text = shown(licence or "", SHOWN)
    return "" if text.casefold() in NO_LICENCE else text


def npm_told(data: dict) -> tuple[str, str, str]:
    stated = [entry for field in (data.get("license"), data.get("licenses")) for entry in (field if isinstance(field, list) else [field])]
    each = filter(None, [named(entry.get("type") or entry.get("name") or entry.get("url") if isinstance(entry, dict) else entry) for entry in stated])
    repository = data.get("repository")
    return data["version"], ", ".join(dict.fromkeys(each)), str((repository.get("url") if isinstance(repository, dict) else repository) or "")


def pypi_told(data: dict) -> tuple[str, str, str]:
    info = data["info"]
    classified = ", ".join(entry.split(" :: ")[-1] for entry in info.get("classifiers") or [] if entry.startswith("License :: "))
    stated = named(info.get("license_expression") or info.get("license"))
    both = f"{stated} (classifier: {shown(classified, SHOWN)})" if stated and classified else stated + shown(classified, SHOWN)
    return info["version"], both, project_of(info)


def project_of(info: dict) -> str:
    urls = info.get("project_urls") or {}
    return str(next((url for name, url in urls.items() if re.match(r"(?i)(?:source|repo|code|github)", name)), info.get("home_page")) or "")


def crates_told(data: dict) -> tuple[str, str, str]:
    entry, crate = data["version"], data.get("crate") or {}
    return entry["num"], named(entry.get("license")), str(entry.get("repository") or crate.get("repository") or "")


TOLD = {"npm": npm_told, "pypi": pypi_told, "crates": crates_told}


def listed(registry: str, data: dict) -> list[str]:
    """Returns:
        Every version of the list that an install can still choose.
    """
    if registry == "npm":
        return list(data["versions"])
    if registry == "pypi":
        return [version for version, files in data["releases"].items() if any(not file["yanked"] for file in files)]
    return [entry["num"] for entry in data["versions"] if not entry["yanked"]]


class Registry:
    """Attributes:
        silences: the unanswered questions in a row; after SILENCES of them,
            or when the time is over, the rest is not asked and says so.
    """

    def __init__(self, name: str, until: float):
        """Args:
            until: the moment of the monotonic clock after which nothing more
                is asked.
        """
        self.name = name
        self.silences = 0
        self.until = until

    def each(self, ask: Callable, questions: list) -> dict:
        """Args:
            ask: answer or versions of this registry.

        Returns:
            What it says to each question.
        """
        asked = list(dict.fromkeys(questions))
        seconds = len(asked) * PAUSE_S[self.name]
        if seconds > TIMEOUT_S:
            print(f"asking {HOMES[self.name]} {len(asked)} questions, one a second: about {seconds} s", file=sys.stderr)
        with ThreadPoolExecutor(ASKERS[self.name]) as askers:
            return dict(zip(asked, askers.map(ask, asked), strict=True))

    def said(self, name: str, version: str, wanted: str) -> dict:
        """Raises:
            Unanswered: with the reason, also when nobody asked.
        """
        if not (NAME.fullmatch(name) and VERSION.fullmatch(version)):
            raise Unanswered("no name or version this registry could hold", silent=False)
        problem = Unanswered("the registry is silent, not asked again", silent=True)
        for _ in range(TRIES):
            if self.silences >= SILENCES:
                break
            if time.monotonic() > self.until:
                raise Unanswered("not asked, the time for questions was over", silent=False)
            time.sleep(PAUSE_S[self.name])
            try:
                data = fetched(self.name, name, version, wanted)
            except Unanswered as error:
                problem, self.silences = error, self.silences + 1 if error.silent else 0
                if not error.silent:
                    break
            else:
                self.silences = 0
                return data
        raise problem

    def answer(self, question: tuple[str, str]) -> Answer:
        """Args:
            question: name and exact version, for npm also a tag such as
                latest.
        """
        name, version = question
        url = address(self.name, name, version)
        try:
            described, licence, project = TOLD[self.name](self.said(name, version, JSON))
        except Unanswered as error:
            return Answer(shown(version, SHOWN), "", url, str(error), "")
        except (KeyError, TypeError, AttributeError) as error:
            return Answer(shown(version, SHOWN), "", url, f"the registry's answer has an unknown form: {shown(repr(error), SHOWN)}", "")
        return Answer(shown(described, SHOWN), licence, url, "" if licence else "the registry names no licence for this version", shown(project, SHOWN))

    def versions(self, name: str) -> list[str] | Unanswered:
        """Returns:
            Every version an install can choose, or why nobody could read
            them.
        """
        try:
            return listed(self.name, self.said(name, "", NPM_VERSIONS if self.name == "npm" else JSON))
        except Unanswered as error:
            return error
        except (KeyError, TypeError, AttributeError) as error:
            return Unanswered(f"the registry's list has an unknown form: {shown(repr(error), SHOWN)}", silent=False)
