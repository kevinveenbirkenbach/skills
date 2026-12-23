"""Which packages a manifest or lockfile names, for npm, PyPI and crates.io.

Container images and CI actions are no packages and stay out.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterator
from fnmatch import fnmatch
from pathlib import PurePosixPath
from typing import NamedTuple
from urllib.parse import urlsplit

NPM, PYPI, CRATES = "npm", "pypi", "crates"
PUBLIC = {
    "registry.npmjs.org": NPM, "registry.yarnpkg.com": NPM,
    "pypi.org": PYPI, "files.pythonhosted.org": PYPI, "pypi.python.org": PYPI,
    "index.crates.io": CRATES, "github.com/rust-lang/crates.io-index": CRATES,
}
EXACT_NPM = re.compile(r"[=v]*(\d+\.\d+\.\d+(?:[-+][\w.+-]+)?)")
ELSEWHERE = re.compile(r"^(?:[a-z+]+:|\.{0,2}/|[\w.-]+/)")
PEP_508 = re.compile(r"\s*([A-Za-z0-9][\w.-]*)\s*(?:\[[^\]]*\])?\s*(@\s*\S+|[^;]*)")
EXACT_PYPI = re.compile(r"={2,3}\s*([\w.!+-]+)")
INDEX = re.compile(r"^(?:-i|--index-url|--extra-index-url|-f|--find-links)[\s=]+(\S+)")
EDITABLE = re.compile(r"(?:-e|--editable)[\s=]+(.+)")
ELSEWHERE_KEYS = ("git", "path", "url", "file", "registry", "source", "index")
PNPM_KEY = re.compile(r"  '?/?((?:@[^/@']+/)?[^/@'(]+)[@/]([^'(:]+(?::[^'(\s]+)?)(?:\([^']*)?'?:\s*$")


class Need(NamedTuple):
    """One package a file names.

    registry is NPM, PYPI or CRATES, or where else it comes from, which
    nobody here reads. version is the exact one, "" when the file gives only
    the range in asked. part is the table of the file it stands in.
    """

    registry: str
    name: str
    version: str
    asked: str
    part: str


def source(address: str) -> str:
    """Returns:
        The public registry behind an address, else the address without any
        login in it.
    """
    parts = urlsplit(address.split("+", 1)[1] if re.match(r"(?:registry|sparse|git)\+", address) else address)
    host = parts.hostname or ""
    return PUBLIC.get(host) or PUBLIC.get(f"{host}{parts.path.rstrip('/')}") or f"{parts.scheme}://{host}{parts.path}"


def at(data: dict, *keys: str) -> dict:
    """Returns:
        The table at that path, an empty one where the file has none.
    """
    for key in keys:
        data = data.get(key) or {}
    return data


def npm_need(name: str, asked: str, part: str) -> Need | None:
    if asked.startswith("npm:"):
        name, _, asked = asked[4:].rpartition("@") if "@" in asked[5:] else (asked[4:], "", "")
    if asked.startswith("workspace:"):
        return None
    exact = EXACT_NPM.fullmatch(asked.strip())
    if exact:
        return Need(NPM, name, exact[1], asked, part)
    return Need(source(asked) if "://" in asked else asked, name, "", asked, part) if ELSEWHERE.match(asked) else Need(NPM, name, "", asked, part)


def package_json(text: str) -> Iterator[Need]:
    data = json.loads(text)
    for part in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        for name, asked in at(data, part).items():
            need = npm_need(name, asked, part)
            if need:
                yield need


def package_lock(text: str) -> Iterator[Need]:
    data = json.loads(text)
    if "packages" not in data:
        yield from first_lock(at(data, "dependencies"))
        return
    for key, entry in data["packages"].items():
        if "node_modules/" in key and not entry.get("link"):
            yield locked_npm(entry.get("name") or key.rsplit("node_modules/", 1)[1], entry)


def first_lock(entries: dict) -> Iterator[Need]:
    for name, entry in entries.items():
        yield locked_npm(name, entry)
        yield from first_lock(at(entry, "dependencies"))


def locked_npm(name: str, entry: dict) -> Need:
    version, address = entry["version"], entry.get("resolved")
    part = "lock, dev" if entry.get("dev") else "lock"
    if version.startswith("npm:"):
        name, _, version = version[4:].rpartition("@")
    if "://" in version:
        return Need(source(version), name, "", version, part)
    return Need(source(address) if isinstance(address, str) and "://" in address else NPM, name, version, version, part)


def yarn_lock(text: str) -> Iterator[Need]:
    for block in re.split(r"\n(?=\S)", text):
        version = re.search(r'^  version:? "?([^"\n]+)"?$', block, re.MULTILINE)
        if not version or block.startswith("__metadata:"):
            continue
        resolution = re.search(r'^  resolution: "(@?[^@"]+)@([^"]+)"$', block, re.MULTILINE)
        resolved = re.search(r'^  resolved "([^"#]+)', block, re.MULTILINE)
        name, asked = resolution.groups() if resolution else re.match(r'"?(@?[^@"]+)@([^",\n]*)', block).groups()
        if asked.startswith("workspace:"):
            continue
        aliased = re.match(r"npm:(@?[^@]+)@", asked)
        name = aliased[1] if aliased else name
        origin = source(resolved[1]) if resolved else NPM if asked.startswith(("npm:", "patch:")) else asked
        yield Need(origin, name, version[1], version[1], "lock")


def pnpm_lock(text: str) -> Iterator[Need]:
    part = re.search(r"^packages:\n(.*?)(?=^\S|\Z)", text, re.MULTILINE | re.DOTALL)
    for block in re.split(r"\n(?=  \S)", part[1]) if part else []:
        key = PNPM_KEY.match(block.lstrip("\n").split("\n")[0])
        if key:
            tarball = re.search(r"tarball: ([^,}\s]+)", block)
            address = tarball[1] if tarball else key[2]
            yield Need(source(address) if "://" in address else NPM, key[1], key[2].split("_")[0], key[2], "lock")


def pypi_need(text: str, part: str) -> Need:
    found = PEP_508.match(text)
    asked = found[2].strip().strip("()") if found else "/"
    if asked and asked[0] not in "<>=!~@":
        return Need(text.strip(), text.strip(), "", text.strip(), part)
    name = plain(found[1])
    if asked.startswith("@"):
        return Need(source(asked[1:].strip()), name, "", asked, part)
    exact = EXACT_PYPI.fullmatch(asked)
    return Need(PYPI, name, exact[1] if exact else "", asked, part)


def plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirements(text: str) -> Iterator[Need]:
    lines = [re.sub(r"(?:^|\s)#.*", "", line).strip() for line in re.sub(r"\\\r?\n", " ", text).splitlines()]
    foreign = [index for line in lines for index in INDEX.findall(line) if source(index) != PYPI]
    for need in filter(None, map(requirement, lines)):
        yield need._replace(registry=source(foreign[0])) if foreign and need.registry == PYPI else need


def requirement(line: str) -> Need | None:
    """Returns:
        The package of one line, None for an option or an empty line.
    """
    local = EDITABLE.match(line)
    if not line or (line.startswith("-") and not local):
        return None
    bare = re.split(r"\s--?[a-z]", line)[0]
    if local or "://" in bare.split("@")[0]:
        address = local[1] if local else line
        egg = re.search(r"#egg=([\w.-]+)", address)
        return Need(source(address), egg[1] if egg else address.split("/")[-1], "", address, "requirements")
    return pypi_need(bare, "requirements")


def pyproject(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    listed = {"dependencies": at(data, "project").get("dependencies"), "build-system": at(data, "build-system").get("requires")}
    listed |= {f"optional {name}": wants for name, wants in at(data, "project", "optional-dependencies").items()}
    listed |= {f"group {name}": wants for name, wants in at(data, "dependency-groups").items()}
    elsewhere = {plain(name): where for name, where in at(data, "tool", "uv", "sources").items()}
    for part, wants in listed.items():
        for need in (pypi_need(want, part) for want in wants or [] if isinstance(want, str)):
            yield need._replace(registry=json.dumps(elsewhere[need.name])) if need.name in elsewhere else need
    yield from poetry(at(data, "tool", "poetry"))


def poetry(data: dict) -> Iterator[Need]:
    tables = {"poetry": at(data, "dependencies"), "poetry dev": at(data, "dev-dependencies")}
    tables |= {f"poetry {name}": at(group, "dependencies") for name, group in at(data, "group").items()}
    for part, table in tables.items():
        yield from table_needs({name: want for name, want in table.items() if name != "python"}, part, PYPI)


def table_needs(table: dict, part: str, registry: str) -> Iterator[Need]:
    """Args:
        table: name to range, or to a table with version, git, path or
            registry in it, as Poetry, Pipfile and Cargo write it.
    """
    for alias, want in table.items():
        about = want if isinstance(want, dict) else {"version": want}
        if not about.get("workspace"):
            name, asked = about.get("package") or alias, str(about.get("version") or "")
            origin = next((f"{key}: {about[key]}" for key in ELSEWHERE_KEYS if about.get(key)), registry)
            yield Need(origin, plain(name) if registry == PYPI else name, pinned(asked, registry), asked, part)


def pinned(asked: str, registry: str) -> str:
    """Returns:
        The one version asked for, "" for a range. A bare version is a pin
        for Poetry and a range for Cargo.
    """
    exact = re.fullmatch(r"={1,3}\s*([\w.+-]+)", asked) or (registry == PYPI and re.fullmatch(r"(\d[\w.+-]*)", asked))
    return exact[1] if exact else ""


def pipfile(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    for part in ("packages", "dev-packages"):
        yield from table_needs(at(data, part), part, PYPI)


def pipfile_lock(text: str) -> Iterator[Need]:
    data = json.loads(text)
    indexes = {entry["name"]: source(entry["url"]) for entry in data["_meta"]["sources"]}
    for part, note in (("default", "lock"), ("develop", "lock, dev")):
        for name, entry in at(data, part).items():
            version = str(entry.get("version") or "").lstrip("=")
            origin = indexes.get(entry.get("index")) or (PYPI if version else json.dumps(entry))
            yield Need(origin, plain(name), version, version, note)


def python_lock(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    for entry in data.get("package") or data.get("packages") or []:
        about = at(entry, "source")
        if not about.keys() & {"virtual", "editable"}:
            address = next((str(about[key]) for key in ("url", "registry", "git", "path", "directory") if about.get(key)), entry.get("index"))
            version = str(entry.get("version") or "")
            yield Need(source(address) if address else PYPI, plain(entry["name"]), version, version, "lock")


def cargo_toml(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    homes = {"": data, "workspace ": at(data, "workspace")} | {f"{name} ": table for name, table in at(data, "target").items()}
    for prefix, home in homes.items():
        for part in ("dependencies", "dev-dependencies", "build-dependencies"):
            yield from table_needs(at(home, part), f"{prefix}{part}", CRATES)


def cargo_lock(text: str) -> Iterator[Need]:
    for entry in tomllib.loads(text).get("package") or []:
        if entry.get("source"):
            yield Need(source(entry["source"]), entry["name"], entry["version"], entry["version"], "lock")


READERS: dict[str, Callable[[str], Iterator[Need]]] = {
    "package.json": package_json, "package-lock.json": package_lock, "npm-shrinkwrap.json": package_lock, "yarn.lock": yarn_lock, "pnpm-lock.yaml": pnpm_lock,
    "requirements*.txt": requirements, "requirements*.in": requirements, "constraints*.txt": requirements, "pyproject.toml": pyproject,
    "poetry.lock": python_lock, "uv.lock": python_lock, "pdm.lock": python_lock, "pylock*.toml": python_lock, "Pipfile": pipfile, "Pipfile.lock": pipfile_lock,
    "Cargo.toml": cargo_toml, "Cargo.lock": cargo_lock,
}
LOCKS = {
    "package-lock.json": NPM, "npm-shrinkwrap.json": NPM, "yarn.lock": NPM, "pnpm-lock.yaml": NPM,
    "poetry.lock": PYPI, "uv.lock": PYPI, "pdm.lock": PYPI, "Pipfile.lock": PYPI, "Cargo.lock": CRATES,
}
UNREAD = (
    "go.mod", "go.sum", "Gemfile", "Gemfile.lock", "*.gemspec", "composer.json", "composer.lock", "pom.xml", "build.gradle*", "libs.versions.toml", "*.csproj",
    "packages.config", "packages.lock.json", "setup.py", "setup.cfg", "environment.y*ml", "conda-lock.yml", "bun.lock", "bun.lockb", "deno.json", "deno.lock",
    "bower.json", "mix.exs", "mix.lock", "pubspec.yaml", "pubspec.lock", "Package.swift", "Package.resolved", "Podfile", "Podfile.lock", "Cartfile", "conanfile.*",
    "vcpkg.json", "flake.nix", "flake.lock", "renv.lock", "DESCRIPTION", "cpanfile", "rebar.config", "*.cabal", "build.sbt",
)


def reader(path: str) -> Callable[[str], Iterator[Need]] | None:
    name, folder = PurePosixPath(path).name, PurePosixPath(path).parent.name
    if folder in ("requirements", "constraints") and name.endswith((".txt", ".in")):
        return requirements
    return next((read for shape, read in READERS.items() if fnmatch(name, shape)), None)


def unread(path: str) -> bool:
    """Returns:
        Whether the file names packages of a registry nobody here reads.
    """
    return any(fnmatch(PurePosixPath(path).name, shape) for shape in UNREAD)


def needs(path: str, text: str) -> list[Need]:
    """Raises:
        ValueError: the file does not hold what its name promises.
    """
    read = reader(path)
    if read is None or not text.strip():
        return []
    try:
        return list(dict.fromkeys(read(text)))
    except (KeyError, TypeError, AttributeError, RecursionError) as error:
        raise ValueError(f"an entry has an unknown form: {error!r}") from error


def raised(old: list[Need], new: list[Need]) -> list[tuple[Need, str]]:
    """Returns:
        Each package that is new, has another version or source, or moved to
        another part, with the versions it had before, "" for a new one.
    """
    before: dict[str, list[str]] = {}
    for need in old:
        before.setdefault(need.name, []).append(need.version or need.asked)
    return [(need, ", ".join(dict.fromkeys(before.get(need.name) or []))) for need in new if need not in old]
