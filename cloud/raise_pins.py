"""Args:
    part: what to raise in tools.json: quality, core, linters or medusa.
    text: the file that takes the text of the pull request.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud" / "machine"))
from release import NUMBER

TOOLS = "cloud/tools.json"
CLEAN = "skills/kvb-code-clean/scripts/clean_cloud.py"
GATE = "skills/kvb-check-gate/scripts/quickcheck/tools.py"
LINT = "skills/kvb-code-clean/scripts/cloud_tools.txt"
MEDUSA = "skills/kvb-check-security/scripts/cloud/medusa.txt"
SCAN = "skills/kvb-check-security/scripts/cloud/quality.txt"
WAIT = timedelta(days=3)
QUALITY = "https://github.com/infinito-nexus/quality"
TAG = re.compile(r"^([0-9a-f]{40})\trefs/tags/v(\d+\.\d+\.\d+)(\^\{\})?$", re.MULTILINE | re.ASCII)
VERSION = re.compile(r"\d+(?:\.\d+)+", re.ASCII)
PARTS = {"linters": ("ruff", "lizard", "jscpd", "markdownlint-cli2"), "medusa": ("medusa",)}
FILES = {
    "quality": (TOOLS, CLEAN, SCAN),
    "core": (TOOLS,),
    "linters": (TOOLS, CLEAN, GATE, LINT, "pyproject.toml", "requirements-ci.txt", "scripts/install.sh", "tools/package.json", "tools/package-lock.json"),
    "medusa": (TOOLS, MEDUSA),
}
PYPI = {"ruff": "ruff", "lizard": "lizard", "medusa": "medusa-security"}
PLACES = {
    "ruff": {"pyproject.toml": "ruff=={}"},
    "lizard": {"scripts/install.sh": "lizard=={}"},
    "jscpd": {"tools/package.json": '"jscpd": "{}"', CLEAN: "jscpd@{}"},
    "markdownlint-cli2": {"tools/package.json": '"markdownlint-cli2": "{}"', GATE: "markdownlint-cli2@{}"},
    "medusa": {},
}
RELEASED = {CLEAN: "v{version}&rev={commit}", SCAN: "infinito-nexus/quality/{commit}"}
LISTS = {"linters": (LINT, ("ruff", "lizard")), "medusa": (MEDUSA, ("medusa",))}
MADE = {"quality": (), "core": (), "linters": (LINT, "requirements-ci.txt", "tools/package-lock.json"), "medusa": (MEDUSA,)}
COMPILE = ("uv", "pip", "compile", "--generate-hashes", "--universal", "--no-annotate", "--python-version", "3.11")
CI = ("uv", "pip", "compile", "--generate-hashes", "--group", "pyproject.toml:lint", "--group", "pyproject.toml:test", "--python-version", "3.12", "--universal", "-o", "requirements-ci.txt")
AGAIN = {
    "linters": (
        (*CI, "--custom-compile-command", " ".join(CI), "--no-build", "--exclude-newer"),
        ("npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund", "--prefix", "tools", "--before"),
    ),
    "medusa": (),
}
TEXT = """The daily update of the pinned versions, part `{part}`, wrote this change. Nobody has read the new releases: read them before you merge.

| Program | Old | New |
| --- | --- | --- |
{rows}

- {waited}
- Packages these programs need may have moved too: each one is named below, when there is one.
- The daily run rewrites this branch, so a commit made here by hand is lost.
"""


class Refused(Exception):
    pass


def order(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def printed(words: list[str], folder: Path, given: str) -> str:
    return subprocess.run(words, cwd=folder, input=given, stdout=subprocess.PIPE, text=True, check=True).stdout


def releases(address: str) -> dict[str, str]:
    """Returns:
        Per release of the repository its commit, the oldest first.

    Raises:
        Refused: the repository names none.
    """
    found: dict[str, str] = {}
    for commit, version, peeled in TAG.findall(printed(["git", "ls-remote", "--tags", address], ROOT, "")):
        if peeled or version not in found:
            found[version] = commit
    if not found:
        raise Refused(f"{address} names no release")
    return {version: found[version] for version in sorted(found, key=order)}


def grown(name: str, address: str, known: dict[str, str]) -> dict[str, str]:
    """Returns:
        What releases() says, the known ones among them.

    Raises:
        Refused: a known release is gone or its commit moved.
    """
    found = releases(address)
    moved = [version for version, commit in known.items() if version not in found or found[version] != commit]
    if moved:
        raise Refused(f"these releases of {name} are gone or have another commit now: {', '.join(moved)}")
    return found


def swapped(file: Path, old: str, new: str) -> None:
    """Raises:
        Refused: the file does not hold the old text.
    """
    text = file.read_text(encoding="utf-8")
    if old not in text:
        raise Refused(f"{file.name} does not hold {old}")
    file.write_text(text.replace(old, new), encoding="utf-8")


def scanners(tools: dict) -> dict[str, str]:
    """Returns:
        Per program of the group quality the version it answers with, once
        nix built the newest release of the list.

    Raises:
        Refused: a program did not come or tells no version.
    """
    known = tools["quality"]
    newest = known["flake"].format(version=known["newest"], commit=known["releases"][known["newest"]])
    more = [f"nixpkgs#{name}" for name in tools["groups"]["quality"]["packages"]]
    built = printed(["nix", "build", "--option", "flake-registry", "", "--no-link", "--print-out-paths", "--inputs-from", newest, f"{newest}#tools", *more], ROOT, "")
    folders = os.pathsep.join(f"{path}/bin" for path in built.split())
    found = {}
    for name, entry in tools["programs"].items():
        if entry["group"] != "quality" or "version" not in entry:
            continue
        path = shutil.which(name, path=folders)
        said = path and subprocess.run([path, entry["asks"]], cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
        number = said and NUMBER.search(said.stdout + said.stderr)
        if not number:
            raise Refused(f"{name} of the new release tells no version")
        found[name] = number.group(0)
    return found


def quality(tools: dict) -> None:
    known = tools["quality"]
    found = grown("quality", QUALITY, known["releases"])
    old, new = known["newest"], next(reversed(found))
    known["releases"] = found
    if new == old:
        return
    known["newest"] = new
    for name, version in scanners(tools).items():
        tools["programs"][name]["version"] = version


def core(tools: dict) -> None:
    known = tools["core"]
    found = grown("core", known["repository"], known["releases"])
    new = next(reversed(found))
    known.update({"commit": found[new], "releases": {new: found[new]}})


def dated(name: str) -> tuple[str, dict[str, str]]:
    """Returns:
        The newest release of the program on PyPI or npm and, per release
        nobody took back, the time it came out.
    """
    address = f"https://pypi.org/pypi/{PYPI[name]}/json" if name in PYPI else f"https://registry.npmjs.org/{name}"
    with urllib.request.urlopen(address, timeout=60) as answer:
        told = json.load(answer)
    if name in PYPI:
        files = {version: [file["upload_time_iso_8601"] for file in files if not file["yanked"]] for version, files in told["releases"].items()}
        return told["info"]["version"], {version: min(times) for version, times in files.items() if times}
    return told["dist-tags"]["latest"], {version: told["time"][version] for version, entry in told["versions"].items() if "deprecated" not in entry}


def published(name: str, held: str, before: datetime) -> str:
    """Returns:
        The newest release that came out before that time, or the one held.

    Raises:
        Refused: the newest release is no plain version, or none is left.
    """
    latest, times = dated(name)
    if not VERSION.fullmatch(latest):
        raise Refused(f"{name} answers with {latest!r}, which is no plain version")
    plain = [version for version in times if VERSION.fullmatch(version) and order(version) <= order(latest)]
    ripe = [version for version in plain if version == held or datetime.fromisoformat(times[version]) <= before]
    if not ripe:
        raise Refused(f"{name} has no release that is old enough")
    return max(ripe, key=order)


def listed(part: str, base: Path, tools: dict, before: str) -> None:
    """Writes the list with hashes of the part anew; its head does not name the day."""
    path, names = LISTS[part]
    wanted = [f"{PYPI[name]}=={tools['programs'][name]['version']}" for name in names]
    told = "printf '{}' | {} -".format("\\n".join(wanted), " ".join(COMPILE))
    (base / path).write_text(printed([*COMPILE, "--no-build", "--exclude-newer", before, "--custom-compile-command", told, "-"], base, "\n".join(wanted)), encoding="utf-8")


def newer(held: dict[str, str], before: datetime) -> dict[str, str]:
    """Returns:
        Per program with a newer release than the one held that release.

    Raises:
        Refused: the newest release of a program is older than the one held.
    """
    found = {name: published(name, old, before) for name, old in held.items()}
    older = [f"{name} {found[name]}, here {old}" for name, old in held.items() if order(found[name]) < order(old)]
    if older:
        raise Refused(f"the newest release is older than the one here: {'; '.join(older)}")
    return {name: version for name, version in found.items() if version != held[name]}


def named(part: str, base: Path, old: dict, new: dict) -> None:
    """Writes the versions of new in place of the old ones into every file that names them."""
    was, now = old["quality"], new["quality"]
    if part == "quality" and was["newest"] != now["newest"]:
        for path, shape in RELEASED.items():
            swapped(base / path, *(shape.format(version=known["newest"], commit=known["releases"][known["newest"]]) for known in (was, now)))
    for name in PARTS.get(part, ()):
        held, taken = (tools["programs"][name]["version"] for tools in (old, new))
        for path, shape in PLACES[name].items():
            swapped(base / path, shape.format(held), shape.format(taken))


def programs(part: str, base: Path, tools: dict) -> None:
    before, old = datetime.now(UTC) - WAIT, copy.deepcopy(tools)
    raised = newer({name: tools["programs"][name]["version"] for name in PARTS[part]}, before)
    for name, version in raised.items():
        tools["programs"][name]["version"] = version
    named(part, base, old, tools)
    if raised:
        day = before.isoformat(timespec="seconds")
        listed(part, base, tools, day)
        for words in AGAIN[part]:
            printed([*words, day], base, "")


def versions(part: str, tools: dict) -> dict[str, str]:
    """Returns:
        Each version the part may raise, by what it belongs to.
    """
    if part == "core":
        return {"core": next((version for version, commit in tools["core"]["releases"].items() if commit == tools["core"]["commit"]), "")}
    held = {name: entry["version"] for name, entry in tools["programs"].items() if "version" in entry}
    if part in PARTS:
        return {name: held[name] for name in PARTS[part]}
    releases = {f"release {version} of quality": version for version in tools["quality"]["releases"]}
    return {"quality": tools["quality"]["newest"], **releases, **held}


def described(part: str, old: dict[str, str], new: dict[str, str]) -> str:
    """Returns:
        The text of the pull request, where only a plain version is named.
    """
    def plain(held: dict[str, str], name: str) -> str:
        if name not in held:
            return "not here"
        return held[name] if VERSION.fullmatch(held[name]) else "no plain version"

    rows = [f"| {name} | {plain(old, name)} | {plain(new, name)} |" for name in new if name not in old or old[name] != new[name]]
    waited = f"Each new release was at least {WAIT.days} days old, also those of the packages it needs." if part in PARTS else "A release of an own repository is taken without a waiting time."
    return TEXT.format(part=part, rows="\n".join(rows), waited=waited)


def changed(part: str, base: Path, tools: dict) -> None:
    """Args:
        base: a folder with a copy of the FILES of the part, where all is changed.
    """
    if part == "quality":
        old = copy.deepcopy(tools)
        quality(tools)
        named(part, base, old, tools)
    elif part == "core":
        core(tools)
    else:
        programs(part, base, tools)
    written(base, tools)


def written(base: Path, tools: dict) -> None:
    (base / TOOLS).write_text(json.dumps(tools, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(words: list[str]) -> int:
    """Returns:
        0 when the part is at its newest release, 1 when it was refused,
        2 for a part nobody knows.
    """
    if len(words) != 2 or words[0] not in FILES:
        print(__doc__, file=sys.stderr)
        return 2
    [part, text], tools = words, json.loads((ROOT / TOOLS).read_text(encoding="utf-8"))
    old = versions(part, tools)
    with tempfile.TemporaryDirectory() as name:
        base = Path(name)
        for path in FILES[part]:
            (base / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, base / path)
        try:
            changed(part, base, tools)
        except Refused as error:
            print(f"raise_pins: {error}; every file stays as it is, so look at that source before you run this again", file=sys.stderr)
            return 1
        for path in FILES[part]:
            shutil.copyfile(base / path, ROOT / path)
    Path(text).write_text(described(part, old, versions(part, tools)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
