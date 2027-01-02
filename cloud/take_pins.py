"""Args:
    part: what was raised: quality, core, linters or medusa.
    folder: the files that changed, each below it under its path.
    text: the file that takes the text of the pull request.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import raise_pins

HEAD = re.compile(r"(?:#.*\n)*")
TERM = (
    r"\(?(?:python_version|python_full_version|sys_platform|platform_python_implementation|platform_machine|platform_system|os_name|implementation_name)"
    r" (?:==|!=|<=?|>=?|in|not in) '[\w.]{1,16}'\)?"
)
PACKAGE = re.compile(
    r"([a-z0-9]+(?:-[a-z0-9]+)*)(?:\[[a-z0-9,-]+\])?==(\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?"
    rf"(?: ; {TERM}(?: (?:and|or) {TERM})*)?)(?: \\\n    --hash=sha256:[0-9a-f]{{64}})+\n"
    r"(?:    #(?: via|  )(?: [a-z0-9-]+| \(pyproject\.toml:[a-z]+\))?\n)*",
    re.ASCII,
)
NEEDED = re.compile(r"^    #(?: via|  ) ([a-z0-9-]+)$", re.MULTILINE)
LOCK_HEAD = re.compile(r'.*?(?="node_modules/)', re.DOTALL)
PLACE = re.compile(r"node_modules/(?:@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*(?:/node_modules/(?:@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*)*", re.ASCII | re.IGNORECASE)
RELEASE = re.compile(r"\d+\.\d+\.\d+(?:-[a-z]{0,8}\.?\d+(?:\.\d+)*)?", re.ASCII | re.IGNORECASE)
SHA512 = re.compile(r"sha512-[A-Za-z0-9+/]{86}==")
SOLD = {"version", "resolved", "integrity"}
TOLD = {
    "dev", "optional", "devOptional", "peer", "license", "funding", "engines", "os", "cpu", "libc", "bin", "deprecated",
    "dependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta",
}
LOCK = "tools/package-lock.json"
REGISTRY = "https://registry.npmjs.org/"
HELD = {raise_pins.LINT: ("ruff", "lizard"), "requirements-ci.txt": ("ruff",), LOCK: ("jscpd", "markdownlint-cli2"), raise_pins.MEDUSA: ("medusa",)}


def fits(part: str, name: str, version: str, held: str) -> bool:
    """Returns:
        Whether it is a version; one from PyPI or npm is the one held, or a plain, newer one that came out long enough ago.
    """
    if part == "quality":
        return bool(raise_pins.NUMBER.fullmatch(version))
    if version == held:
        return True
    if not raise_pins.VERSION.fullmatch(version) or raise_pins.order(version) < raise_pins.order(held):
        return False
    _, times = raise_pins.dated(name)
    return version in times and datetime.fromisoformat(times[version]) <= datetime.now(UTC) - raise_pins.WAIT


def taken(part: str, known: dict, given: dict) -> dict:
    """Returns:
        The known tools with the new numbers of the part: the releases of the
        own repositories as these name them now, only the others from given.

    Raises:
        Refused: a number has another shape, is older or too new, or quality has a newer release by now.
    """
    tools = copy.deepcopy(known)
    if part == "core":
        raise_pins.core(tools)
        return tools
    names = raise_pins.PARTS.get(part)
    if part == "quality":
        found = raise_pins.grown(part, raise_pins.QUALITY, known[part]["releases"])
        newest = next(reversed(found))
        if given[part]["newest"] != newest:
            raise raise_pins.Refused(f"quality {newest} came out after the scanners were asked")
        tools[part].update({"releases": found, "newest": newest})
        names = [name for name, entry in known["programs"].items() if entry["group"] == part and "version" in entry]
    for name in names:
        version, held = given["programs"][name]["version"], known["programs"][name]["version"]
        if not fits(part, name, version, held):
            raise raise_pins.Refused(f"what came as the version of {name} is none, too new, or older than {held}")
        tools["programs"][name]["version"] = version
    return tools


def pinned(path: str, text: str) -> set[tuple[str, str]]:
    """Returns:
        Each package of a list for pip with its version.

    Raises:
        Refused: something else than packages with their sums stands below the head, or one is needed by a package that is not there.
    """
    body = text[HEAD.match(text).end():]
    found = list(PACKAGE.finditer(body))
    if "".join(package[0] for package in found) != body:
        raise raise_pins.Refused(f"{path} holds more than packages with their sums")
    unknown = {*NEEDED.findall(body)} - {package[1] for package in found}
    if unknown:
        raise raise_pins.Refused(f"{path} names {', '.join(sorted(unknown))} without holding it")
    return {(package[1], package[2]) for package in found}


def commands(text: str) -> set[tuple[str, str]]:
    """Returns:
        Each place of a package in the list for npm with each command it brings.
    """
    return {(place, command) for place, entry in json.loads(text)["packages"].items() if "bin" in entry for command in entry["bin"]}


def sold(path: str, place: str, entry: dict) -> str:
    """Returns:
        The version of a package in the list for npm.

    Raises:
        Refused: the entry has a field or a value npm does not write so, or lies elsewhere than in the registry.
    """
    name = place.rpartition("node_modules/")[2]
    if not PLACE.fullmatch(place) or not SOLD <= entry.keys() <= SOLD | TOLD or not RELEASE.fullmatch(entry["version"]) or not SHA512.fullmatch(entry["integrity"]):
        raise raise_pins.Refused(f"{path} holds {name} in a shape nobody knows here")
    if entry["resolved"] != f"{REGISTRY}{name}/-/{name.rpartition('/')[2]}-{entry['version']}.tgz":
        raise raise_pins.Refused(f"{path} takes {name} from another place than the registry")
    return entry["version"]


def locked(path: str, text: str) -> set[tuple[str, str]]:
    """Returns:
        Each place of a package in the list for npm with its version.

    Raises:
        Refused: npm does not write it so, or it brings a command the list here does not hold.
    """
    data = json.loads(text)
    if text != f"{json.dumps(data, indent=2, ensure_ascii=False)}\n" or [*data][-1] != "packages":
        raise raise_pins.Refused(f"{path} is not as npm writes it")
    found = {(place.removeprefix("node_modules/"), sold(path, place, entry)) for place, entry in [*data["packages"].items()][1:]}
    more = {command for _, command in commands(text) - commands((raise_pins.ROOT / path).read_text(encoding="utf-8"))}
    if more:
        raise raise_pins.Refused(f"{path} brings the command {', '.join(sorted(more))}, so a person has to read that package and add it")
    return found


def packages(path: str, text: str) -> set[tuple[str, str]]:
    """Returns:
        Each package of a generated list with its version.

    Raises:
        Refused: it holds other words above its packages than the list here, a character nobody sees, or no plain package.
    """
    read, head = (locked, LOCK_HEAD) if path == LOCK else (pinned, HEAD)
    heads = {raise_pins.VERSION.sub("", head.match(one)[0]) for one in (text, (raise_pins.ROOT / path).read_text(encoding="utf-8"))}
    if len(heads) > 1 or not all(line.isascii() and line.isprintable() for line in text.split("\n")):
        raise raise_pins.Refused(f"{path} holds words the list here does not hold")
    return read(path, text)


def agreed(path: str, held: set[tuple[str, str]], tools: dict) -> None:
    """Raises:
        Refused: the list names another version of a program than the tools, or a second one.
    """
    for name in HELD[path]:
        package, version = raise_pins.PYPI[name] if path != LOCK else name, tools["programs"][name]["version"]
        if {one for one in held if one[0].rpartition("node_modules/")[2] == package} != {(package, version)}:
            raise raise_pins.Refused(f"{path} does not hold {name} {version}")


def moved(old: set[tuple[str, str]], new: set[tuple[str, str]]) -> list[str]:
    """Returns:
        Each package with a version the list did not hold before, and what it held.
    """
    told = []
    for name, version in sorted(new - old):
        before = sorted({one.split()[0] for place, one in old if place == name})
        told.append(f"`{name}` {', '.join(before) if before else 'new'} to {version.split()[0]}")
    return told


def listed(part: str, folder: Path, tools: dict) -> tuple[dict[str, str], str]:
    """Returns:
        Per list of the part its text, and a line per list that names what moved in it.
    """
    texts, said = {}, ""
    for path in raise_pins.MADE[part]:
        here, given = raise_pins.ROOT / path, folder / path
        texts[path] = (given if given.is_file() else here).read_text(encoding="utf-8")
        held = packages(path, texts[path])
        agreed(path, held, tools)
        told = moved(packages(path, here.read_text(encoding="utf-8")), held)
        said += f"- Moved in `{path}`: {'; '.join(told)}.\n" if told else ""
    return texts, said


def take(part: str, folder: Path) -> str:
    """Returns:
        The text of the pull request, once every file of the part is written.
    """
    known = json.loads((raise_pins.ROOT / raise_pins.TOOLS).read_text(encoding="utf-8"))
    told, tools, more = folder / raise_pins.TOOLS, known, ""
    if told.is_file():
        tools = taken(part, known, json.loads(told.read_text(encoding="utf-8")))
    if tools != known:
        texts, more = listed(part, folder, tools)
        raise_pins.named(part, raise_pins.ROOT, known, tools)
        raise_pins.written(raise_pins.ROOT, tools)
        for path, text in texts.items():
            (raise_pins.ROOT / path).write_text(text, encoding="utf-8")
    return raise_pins.described(part, *(raise_pins.versions(part, one) for one in (known, tools))) + more


def main(words: list[str]) -> int:
    """Returns:
        0 when the files of the part are written, 1 when something was refused,
        2 for a part nobody knows.
    """
    if len(words) != 3 or words[0] not in raise_pins.FILES:
        print(__doc__, file=sys.stderr)
        return 2
    part, folder, text = words
    try:
        said = take(part, Path(folder))
    except raise_pins.Refused as error:
        print(f"take_pins: {error}; nothing was taken, so read the log of the job that raised it", file=sys.stderr)
        return 1
    Path(text).write_text(said, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
