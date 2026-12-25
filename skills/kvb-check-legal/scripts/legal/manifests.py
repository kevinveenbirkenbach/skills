"""Which npm, PyPI and crates.io packages a manifest or lockfile names, never images or CI actions."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable, Iterator
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

NPM, PYPI, CRATES = "npm", "pypi", "crates"
PUBLIC = {
    "registry.npmjs.org": NPM, "registry.yarnpkg.com": NPM,
    "pypi.org": PYPI, "files.pythonhosted.org": PYPI, "pypi.python.org": PYPI,
    "index.crates.io": CRATES, "github.com/rust-lang/crates.io-index": CRATES,
}
EXACT_NPM = re.compile(r"[=v]*(\d+\.\d+\.\d+(?:[-+][\w.+-]+)?)")
ELSEWHERE = re.compile(r"^(?:[a-z+]+:|\.{0,2}/|[\w.-]+/|[\w.-]+@[\w.-]+:)")
PEP_508 = re.compile(r"\s*([A-Za-z0-9][\w.-]*)\s*(?:\[[^\]]*\])?\s*(@\s*\S+|[^;]*)")
EXACT_PYPI = re.compile(r"={2,3}\s*([\w.!+-]+)")
# Exception: pip takes any start of an option that is unique, and the short ones without a blank
INDEX = re.compile(r"(?<!\S)(?:-[if]|--(?:i|ex|f)[\w-]*)[\s=]*(\S+)")
SETTINGS = {".npmrc": NPM, ".yarnrc": NPM, ".yarnrc.yml": NPM, "uv.toml": PYPI, ".cargo/config.toml": CRATES, ".cargo/config": CRATES}
SETTING = re.compile(r"""(?m)^[ \t]*["']?(?:(@[^:\s]+):)?(?:registry|npmRegistryServer|(?:default-|extra-)?index(?:-url)?|url)["']?[ \t:=]+\[?\s*["']?([^\s"',\]]+)["']?((?:\s*,\s*["'][^"'\n]*["'])*)""")
LISTED = re.compile(r"""["']([^"']+)["']""")
INCLUDE = re.compile(r"(?m)^[ \t]*(?:-[rc]|--(?:r|c)[\w-]*)[ \t=]*([^\s#]+)")
EDITABLE = re.compile(r"(?:-e|--editable)[\s=]+(.+)")
ELSEWHERE_KEYS = ("git", "path", "url", "file", "registry", "registry-index", "source", "index")
FORCING = {NPM: "package.json", PYPI: "pyproject.toml"}
FORCED = {"overrides", "resolutions", "pnpm", "uv override-dependencies"}
LOCAL_KEYS = {"virtual", "editable"}
PLACE_KEYS = ("url", "git", "path", "vcs", "archive", "directory", "registry")
LARGE = 32 << 20
PNPM_KEY = re.compile(r"  '?/?((?:@[^/@']+/)?[^/@'(]+)[@/]([^'(:]+(?::[^'(\s]+)?)(?:\([^']*)?'?:\s*$")


class Need(NamedTuple):
    """Attributes:
        registry: NPM, PYPI or CRATES, or where else the package comes from,
            which nobody here reads.
        name: the one package of the file this is about.
        version: the exact one, "" when the file gives only the range in
            asked.
        part: the table of the file it stands in.
    """

    registry: str
    name: str
    version: str
    asked: str
    part: str


def source(address: str) -> str:
    """Returns:
        The public registry behind an address, else the address.
    """
    bare = re.sub(r"^(?:registry|sparse|git)\+", "", address)
    try:
        parts = urlsplit(bare)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return bare
    public = PUBLIC.get(host) or PUBLIC.get(f"{host}{parts.path.rstrip('/')}")
    return public if public and "\\" not in address and port in (None, 443) else bare


def redirected(settings: str) -> dict[str, str]:
    """Returns:
        The registry a settings file names, by the scope of the packages it
        serves, "" for all others; one beside the public registry counts.
    """
    named = [(scope, address) for scope, first, others in SETTING.findall(settings) for address in (first, *LISTED.findall(others))]
    return dict(named) | {scope: address for scope, address in named if source(address) not in PUBLIC.values()}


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
    asking = [(part, name, asked) for part in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies") for name, asked in at(data, part).items()]
    for part, name, asked in (*asking, *overridden(data)):
        need = npm_need(name, asked, part)
        if need:
            yield need


def overridden(data: dict) -> Iterator[tuple[str, str, str]]:
    """Yields:
        Table, name and range of each package that the file forces on others;
        a value that only points to another entry is left out.
    """
    left = [(part, name, want) for part in ("overrides", "resolutions", "pnpm") for name, want in at(data, *(("pnpm", "overrides") if part == "pnpm" else (part,))).items()]
    while left:
        part, name, want = left.pop(0)
        if isinstance(want, dict):
            left += [(part, name if inner == "." else inner, value) for inner, value in want.items()]
        elif want and want[0] not in "$-":
            yield part, re.search(r"((?:@[^/@>]+/)?[^/@>]+)(?:@[^/>]*)?$", name)[1], want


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
    if ELSEWHERE.match(version):
        return Need(source(version), name, "", version, part)
    return Need(npm_home(address, name, version) if address else NPM, name, version, version, part)


def npm_home(address: str, name: str, version: str) -> str:
    """Returns:
        npm for the address under which the public registry holds exactly
        this package, else the address: an install takes what lies there,
        whatever the lockfile calls it.
    """
    wanted = f"/{name}/-/{name.rsplit('/', 1)[-1]}-{version.split('+')[0]}.tgz"
    home = source(address)
    return address if home == NPM and unquote(urlsplit(address).path) != wanted else home


def yarn_lock(text: str) -> Iterator[Need]:
    for block in re.split(r"\n(?=\S)", text):
        if block.strip() and not block.startswith(("#", "__metadata:")):
            version = re.search(r'^  version:? "?([^"\n]+)"?$', block, re.MULTILINE)
            head = re.search(r'^  resolution: "(@?[^@"]+)@([^"]+)"$', block, re.MULTILINE) or re.match(r'"?(@?[^@"]+)@([^",\n]*)', block)
            if not version or not head:
                raise unknown(block)
            if not head[2].startswith("workspace:"):
                yield yarn_need(block, *head.groups(), version[1])


def yarn_need(block: str, name: str, asked: str, version: str) -> Need:
    aliased = re.match(r"npm:(@?[^@]+)@", asked)
    name = aliased[1] if aliased else name
    resolved = re.search(r'^  resolved "([^"#]+)', block, re.MULTILINE)
    if resolved:
        return Need(npm_home(resolved[1], name, version), name, version, version, "lock")
    public = asked.startswith(("npm:", "patch:")) and "::" not in asked
    return Need(NPM if public else asked, name, version, version, "lock")


def unknown(block: str) -> ValueError:
    return ValueError(f"an entry has an unknown form: {block.strip().splitlines()[0]}")


def pnpm_lock(text: str) -> Iterator[Need]:
    for part in re.findall(r"^packages:[ \t]*\n(.*?)(?=^\S|\Z)", text, re.MULTILINE | re.DOTALL):
        for block in filter(str.strip, re.split(r"\n(?=  \S)", part)):
            key = PNPM_KEY.match(block.lstrip("\n").split("\n")[0])
            if not key:
                raise unknown(block)
            tarball = re.search(r"tarball: ([^,}\s]+)", block)
            address = tarball[1] if tarball else key[2]
            yield Need(source(address) if ELSEWHERE.match(address) else NPM, key[1], key[2].split("_")[0], key[2], "lock")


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
    yield from behind(options(text), filter(None, map(requirement, told(text))))


def told(text: str) -> list[str]:
    """Returns:
        The lines of a requirements file as pip reads them, without remarks.
    """
    whole = re.sub(r"\\\n", " ", re.sub(r"(?m)^[ \t]*#.*$", "", text))
    return [re.sub(r"(?:^|\s)#.*", "", line).strip() for line in whole.splitlines()]


def options(text: str) -> list[str]:
    """Returns:
        Where the options of a requirements file say to look for packages.
    """
    return [index for line in told(text) if line.startswith("-") for index in INDEX.findall(line)]


def included(form: Format, text: str) -> list[str]:
    """Returns:
        The other requirements files that a file of either form names, as it
        writes them.
    """
    if form is REQUIREMENTS:
        return INCLUDE.findall(text)
    try:
        dynamic = at(tomllib.loads(text), "tool", "setuptools", "dynamic")
        named = [table.get("file") or [] for table in (at(dynamic, "dependencies"), *at(dynamic, "optional-dependencies").values())]
        return [name for names in named for name in ([names] if isinstance(names, str) else names) if isinstance(name, str)]
    except (ValueError, AttributeError, TypeError, RecursionError):
        return []


def behind(indexes: list[str], needs: Iterable[Need]) -> Iterator[Need]:
    """Args:
        indexes: where an install looks for packages in place of PyPI or
            beside it.

    Yields:
        The packages, those of PyPI under the first other index, since
        nobody can say here which of both serves them.
    """
    foreign = [index for index in indexes if source(index) != PYPI]
    for need in needs:
        yield need._replace(registry=foreign[0]) if foreign and need.registry == PYPI else need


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
    tool = at(data, "tool")
    listed = {"dependencies": at(data, "project").get("dependencies"), "build-system": at(data, "build-system").get("requires")}
    listed |= {f"uv {name}": at(tool, "uv").get(name) for name in ("dev-dependencies", "override-dependencies", "constraint-dependencies")}
    for part, tables in (("optional", at(data, "project", "optional-dependencies")), ("group", at(data, "dependency-groups")), ("pdm", at(tool, "pdm", "dev-dependencies"))):
        listed |= {f"{part} {name}": wants for name, wants in tables.items()}
    for name, env in at(tool, "hatch", "envs").items():
        listed |= {f"hatch {name}": [*(env.get("dependencies") or []), *(env.get("extra-dependencies") or [])]}
    flit = at(tool, "flit", "metadata")
    listed |= {"flit": flit.get("requires"), "flit dev": flit.get("dev-requires"), "rye": at(tool, "rye").get("dev-dependencies")}
    listed |= {f"flit {name}": wants for name, wants in at(flit, "requires-extra").items()}
    yield from behind(indexes(tool), [*python_needs(listed, at(tool, "uv", "sources")), *poetry(at(tool, "poetry")), *pixi(at(tool, "pixi"))])


def pixi(data: dict) -> Iterator[Need]:
    """Yields:
        The packages of pixi, those of conda under a name nobody here asks.
    """
    for part, tables in {"pixi": data, **{f"pixi {name}": table for name, table in at(data, "feature").items()}}.items():
        yield from table_needs(at(tables, "dependencies"), part, "conda")
        yield from table_needs(at(tables, "pypi-dependencies"), part, PYPI)


def python_needs(listed: dict[str, list], sources: dict) -> Iterator[Need]:
    elsewhere = {plain(name): json.dumps(where) for name, where in sources.items()}
    for part, wants in listed.items():
        for need in (pypi_need(want, part) for want in wants or [] if isinstance(want, str)):
            yield need._replace(registry=elsewhere[need.name]) if need.name in elsewhere else need


def indexes(tool: dict) -> list[str]:
    """Returns:
        The indexes of uv, Poetry and PDM; one that serves only the packages
        that name it is left out.
    """
    tables = [*(at(tool, "uv").get("index") or []), *(at(tool, "poetry").get("source") or []), *(at(tool, "pdm").get("source") or [])]
    named = [table.get("url") for table in tables if not table.get("explicit") and table.get("priority") != "explicit"]
    return [url for url in (at(tool, "uv").get("index-url"), *(at(tool, "uv").get("extra-index-url") or []), *named) if url]


def poetry(data: dict) -> Iterator[Need]:
    tables = {"poetry": at(data, "dependencies"), "poetry dev": at(data, "dev-dependencies")}
    tables |= {f"poetry {name}": at(group, "dependencies") for name, group in at(data, "group").items()}
    for part, table in tables.items():
        yield from table_needs({name: want for name, want in table.items() if name != "python"}, part, PYPI)


def table_needs(table: dict, part: str, registry: str) -> Iterator[Need]:
    """Args:
        table: name to range, or to a table with version, git, path or
            registry in it, or to a list of both, as Poetry, Pipfile and
            Cargo write it.
    """
    entries = [(alias, want) for alias, wants in table.items() for want in (wants if isinstance(wants, list) else [wants])]
    for alias, want in entries:
        about = want if isinstance(want, dict) else {"version": want}
        if not about.get("workspace"):
            yield table_need(about.get("package") or alias, about, part, registry)


def table_need(name: str, about: dict, part: str, registry: str) -> Need:
    asked = str(about.get("version") or "")
    origin = next((f"{key}: {about[key]}" for key in ELSEWHERE_KEYS if about.get(key)), registry)
    return Need(origin, plain(name) if registry == PYPI else name, pinned(asked, registry), asked, part)


def pinned(asked: str, registry: str) -> str:
    """Returns:
        The one version asked for, "" for a range. A bare version is a pin
        for Poetry and a range for Cargo.
    """
    exact = re.fullmatch(r"={1,3}\s*([\w.+-]+)", asked) or (registry == PYPI and re.fullmatch(r"(\d[\w.+-]*)", asked))
    return exact[1] if exact else ""


def pipfile(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    urls = [entry["url"] for entry in data.get("source") or []]
    yield from behind(urls, [need for part in ("packages", "dev-packages") for need in table_needs(at(data, part), part, PYPI)])


def pipfile_lock(text: str) -> Iterator[Need]:
    data = json.loads(text)
    indexes = {entry["name"]: entry["url"] for entry in data["_meta"]["sources"]}
    for part, note in (("default", "lock"), ("develop", "lock, dev")):
        for name, entry in at(data, part).items():
            version, index = str(entry.get("version") or "").lstrip("="), entry.get("index")
            origin = source(indexes[index]) if index else PYPI if version else json.dumps(entry)
            yield from behind([] if index else list(indexes.values()), [Need(origin, plain(name), version, version, note)])


def python_lock(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    for entry in entries_of(data, "packages" if "packages" in data else "package"):
        about = at(entry, "source") | {key: entry[key] for key in PLACE_KEYS if entry.get(key)}
        if not about or about.keys() - LOCAL_KEYS:
            version = str(entry.get("version") or "")
            yield Need(python_home(entry, about), plain(entry["name"]), version, version, "lock")


def entries_of(data: dict, key: str) -> list[dict]:
    """Raises:
        ValueError: the lockfile has no such list, which is not an empty one.
    """
    if key not in data:
        raise ValueError(f"it holds no list named {key}")
    return data[key]


def python_home(entry: dict, about: dict) -> str:
    """Returns:
        PyPI when the entry and each file to install lie there under the
        name of the package, else the first place that says otherwise.
    """
    places = [about[key] if isinstance(about[key], str) else json.dumps(about[key]) for key in PLACE_KEYS if about.get(key)]
    foreign = [place for place in (*places, entry.get("index")) if place and source(place) != PYPI]
    return next(iter((*foreign, *strange_files(entry))), PYPI)


def strange_files(entry: dict) -> list[str]:
    """Returns:
        The addresses of files that are not those of this package on PyPI.
    """
    start = f"{plain(entry['name'])}-"
    files = [entry.get("sdist") or {}, *(entry.get("wheels") or []), *(entry.get("files") or [])]
    urls = [file["url"] for file in files if file.get("url")]
    return [url for url in urls if source(url) != PYPI or not plain(unquote(url.rsplit("/", 1)[-1])).startswith(start)]


def cargo_toml(text: str) -> Iterator[Need]:
    data = tomllib.loads(text)
    homes = {"": data, "workspace ": at(data, "workspace")} | {f"{name} ": table for name, table in at(data, "target").items()}
    for prefix, home in homes.items():
        for part in ("dependencies", "dev-dependencies", "build-dependencies"):
            yield from table_needs(at(home, part), f"{prefix}{part}", CRATES)
    for name, table in at(data, "patch").items():
        yield from table_needs(table, f"patch {name}", CRATES)


def cargo_lock(text: str) -> Iterator[Need]:
    for entry in entries_of(tomllib.loads(text), "package"):
        if entry.get("source"):
            yield Need(source(entry["source"]), entry["name"], entry["version"], entry["version"], "lock")


class Format(NamedTuple):
    """Attributes:
        read: names the packages in one kind of file.
        lock: the registry whose versions it pins, "" for a manifest, which
            only asks for them.
    """

    read: Callable[[str], Iterator[Need]]
    lock: str


REQUIREMENTS, PYPROJECT = Format(requirements, ""), Format(pyproject, "")
INCLUDING = (REQUIREMENTS, PYPROJECT)
FORMATS = {
    "package.json": Format(package_json, ""), "package-lock.json": Format(package_lock, NPM), "npm-shrinkwrap.json": Format(package_lock, NPM),
    "yarn.lock": Format(yarn_lock, NPM), "pnpm-lock.yaml": Format(pnpm_lock, NPM),
    "*requirements*.txt": REQUIREMENTS, "*requirements*.in": REQUIREMENTS, "requirements*.lock": REQUIREMENTS, "*constraints*.txt": REQUIREMENTS,
    "pyproject.toml": PYPROJECT, "pipfile": Format(pipfile, ""), "pipfile.lock": Format(pipfile_lock, PYPI),
    "poetry.lock": Format(python_lock, PYPI), "uv.lock": Format(python_lock, PYPI), "pdm.lock": Format(python_lock, PYPI), "pylock*.toml": Format(python_lock, PYPI),
    "cargo.toml": Format(cargo_toml, ""), "cargo.lock": Format(cargo_lock, CRATES),
}
UNREAD = (
    "go.mod", "go.sum", "go.work", "gemfile", "gemfile.lock", "gems.rb", "gems.locked", "*.gemspec", "composer.json", "composer.lock", "pom.xml", "build.gradle*", "gradle.lockfile",
    "libs.versions.toml", "*.csproj", "*.fsproj", "*.vbproj", "*.nuspec", "directory.packages.props", "packages.config", "packages.lock.json", "paket.dependencies", "paket.lock",
    "setup.py", "setup.cfg", "environment.y*ml", "conda-lock.yml", "pixi.toml", "pixi.lock", "bun.lock", "bun.lockb", "deno.json", "deno.jsonc", "deno.lock", "jsr.json",
    "skills-lock.json", "plugins-lock.json", "pnpm-workspace.yaml", ".yarnrc", ".yarnrc.yml", ".npmrc", "uv.toml", "requirements.y*ml", "galaxy.yml", "bower.json", "mix.exs", "mix.lock", "pubspec.yaml", "pubspec.lock", "package.swift",
    "package.resolved", "podfile", "podfile.lock", "*.podspec", "cartfile", "conanfile.*", "vcpkg.json", "flake.nix", "flake.lock", "renv.lock", "description", "cpanfile",
    "rebar.config", "*.cabal", "stack.yaml", "build.sbt", "module.bazel", "shard.yml",
)


def format_of(path: str) -> Format | None:
    name, folder = PurePosixPath(path).name.lower(), PurePosixPath(path).parent.name.lower()
    if folder in ("requirements", "constraints") and name.endswith((".txt", ".in")):
        return REQUIREMENTS
    return next((form for shape, form in FORMATS.items() if fnmatchcase(name, shape)), None)


def unread(path: str) -> bool:
    """Returns:
        Whether the file names packages, or where they come from, in a form
        nobody here reads.
    """
    return any(fnmatchcase(PurePosixPath(path).name.lower(), shape) for shape in UNREAD)


def needs(form: Format, text: str) -> list[Need]:
    """Args:
        form: the format the name of the file promises.

    Raises:
        ValueError: the file holds something else, or a part nobody here
            understands; none of its packages may then count as read.
    """
    if len(text) > LARGE:
        raise ValueError(f"it holds more than {LARGE >> 20} MiB")
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    if not text.strip():
        return []
    try:
        found = list(dict.fromkeys(form.read(text)))
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as error:
        raise ValueError(f"an entry has an unknown form: {error!r}") from error
    for need in found:
        if not all(isinstance(part, str) for part in need) or (form.lock == need.registry and not need.version):
            raise ValueError(f"an entry has an unknown form: {need.name}")
    return found


def raised(old: list[Need], new: list[Need]) -> list[tuple[Need, str]]:
    """Returns:
        Each package that is new, has another version or source, or moved to
        another part, with the versions it had before, "" for a new one.
    """
    before: dict[str, list[str]] = {}
    for need in old:
        before.setdefault(need.name, []).append(need.version or need.asked)
    return [(need, ", ".join(dict.fromkeys(before.get(need.name) or []))) for need in new if need not in old]
