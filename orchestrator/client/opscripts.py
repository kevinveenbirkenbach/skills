"""Args:
    The operator scripts of requirement 307, shared by the root wrapper
    kvb-opscript, the hub runner, operator.py and install.py; stdlib only,
    as root imports it from the installed lib/ beside the wrapper.

Returns:
    load() checks a manifest.json, checked() a card's params against its
    schema subset, shown() and argv() build the one command a card signs and
    the argv the runner runs from it, parse() reads that command back and
    refuses every other spelling, admitted() is the root wrapper's whole
    check (ownership, sha256, schema, the passkey proof through verifier.py)
    and returns the argv it execs, and tree(), stage() and sudoers() are the
    install of the root-owned copy and its one sudoers entry.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

INSTALLED = Path("/usr/local/lib/kvb-operator-scripts")
CONFIG = Path("/etc/kvb-operator-scripts")
SUDOERS = Path("/etc/sudoers.d/kvb-operator-scripts")
VISUDO = "/usr/sbin/visudo"
WRAPPER = "kvb-opscript"
INSTALLER = "install.py"
MANIFEST = "manifest.json"
LIB = "lib"
LIB_MODULES = ("opscripts.py", "signing.py", "signing_env.py", "glyphs.py", "rule_scopes.py", "shell_segments.py", "hub_limits.py", "git-grants.json", "gh_calls.py", "rule_match.py", "passkey.py", "verifier.py")
APPROVERS = "approvers.json"
REPLAY = "replay.json"
SETTINGS = "settings.json"
SOURCE = "operator-scripts"
CLIENT = Path("orchestrator") / "client"
INSTALLED_ENV = "KVB_OPERATOR_SCRIPTS"
REPO_ENV = "KVB_OPERATOR_SCRIPTS_REPO"
CLIENT_ENV = "KVB_ORCHESTRATOR_CLIENT"
SUDO = ("sudo", "-n")
ROOT_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
SHA = re.compile(r"[0-9a-f]{64}")
INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,17})")
ENTRY_KEYS = frozenset({"name", "description", "file", "params", "needs_root", "sha256"})
SCHEMA_KEYS = frozenset({"type", "properties", "required"})
TYPE_KEYS = {"string": frozenset({"type", "enum", "pattern"}), "integer": frozenset({"type", "enum", "minimum", "maximum"})}
RESERVED = frozenset({WRAPPER, MANIFEST, LIB})
VALUE_LIMIT = 256
DESCRIPTION_LIMIT = 500
READ_LIMIT = 1 << 20
WRITABLE = 0o022
EXECUTABLE = 0o755
READABLE = 0o644
SUDOERS_MODE = 0o440
VISUDO_SECONDS = 30
REQUEST_KEYS = frozenset({"task", "directory", "proof"})


class Refused(ValueError):
    pass


class Script(NamedTuple):
    name: str
    description: str
    file: str
    params: dict[str, dict]
    needs_root: bool
    sha256: str


class Layout(NamedTuple):
    """Args:
        folder: the installed scripts, INSTALLED outside tests.
        config: the root-owned approvers, settings and replay store,
            CONFIG outside tests.
    """

    folder: Path
    config: Path


def read_regular(path: Path) -> bytes:
    """Returns:
        The bytes of path, refused as a link, a non-regular file or one
        over READ_LIMIT bytes.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as error:
        raise Refused(f"{path}: {error.strerror}") from error
    with open(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise Refused(f"{path} is no regular file")
        data = handle.read(READ_LIMIT + 1)
    if len(data) > READ_LIMIT:
        raise Refused(f"{path} is larger than {READ_LIMIT} bytes")
    return data


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def owned(path: Path, owner: int) -> None:
    """Args:
        path: a file or directory of the installed folder or the config.
        owner: the uid that must own it, 0 outside tests.

    Raises:
        Refused for a link, a path another uid owns, or one its group or
        others may write.
    """
    try:
        found = os.lstat(path)
    except OSError as error:
        raise Refused(f"{path}: {error.strerror}") from error
    if stat.S_ISLNK(found.st_mode):
        raise Refused(f"{path} is a link")
    if found.st_uid != owner:
        raise Refused(f"{path} is owned by uid {found.st_uid}, not {owner}")
    if found.st_mode & WRITABLE:
        raise Refused(f"{path} is writable by its group or others")


def checked_schema(name: str, schema: object, needs_root: bool) -> dict[str, dict]:
    if not isinstance(schema, dict) or set(schema) - SCHEMA_KEYS or schema.get("type") != "object":
        raise Refused(f"{name}: params must be an object schema of only {', '.join(sorted(SCHEMA_KEYS))}")
    properties, required = schema.get("properties", {}), schema.get("required", [])
    if not isinstance(properties, dict) or not isinstance(required, list) or sorted(required) != sorted(properties) or len(set(required)) != len(required):
        raise Refused(f"{name}: every param is required, as the script takes them in order")
    for key, rule in properties.items():
        if not NAME.fullmatch(key) or not isinstance(rule, dict) or rule.get("type") not in TYPE_KEYS:
            raise Refused(f"{name}: param {key!r} needs a lowercase name and type string or integer")
        extra = set(rule) - TYPE_KEYS[rule["type"]]
        if extra:
            raise Refused(f"{name}: param {key!r} uses {', '.join(sorted(extra))}, outside the supported subset")
        integer = rule["type"] == "integer"
        if "enum" in rule and (not isinstance(rule["enum"], list) or not rule["enum"] or not all(isinstance(value, int) and not isinstance(value, bool) if integer else isinstance(value, str) for value in rule["enum"])):
            raise Refused(f"{name}: param {key!r} has an enum of the wrong type")
        if "pattern" in rule:
            try:
                re.compile(rule["pattern"])
            except (re.error, TypeError) as error:
                raise Refused(f"{name}: param {key!r} has no valid pattern") from error
        if any(bound in rule and (not isinstance(rule[bound], int) or isinstance(rule[bound], bool)) for bound in ("minimum", "maximum")):
            raise Refused(f"{name}: param {key!r} has a bound that is no integer")
        if needs_root and not integer and "enum" not in rule and "pattern" not in rule:
            raise Refused(f"{name}: a needs_root script's text param {key!r} needs an enum or a pattern")
    return dict(properties)


def entry_of(raw: object) -> Script:
    if not isinstance(raw, dict) or set(raw) != ENTRY_KEYS:
        raise Refused(f"a manifest entry needs exactly {', '.join(sorted(ENTRY_KEYS))}")
    name, text, file = raw["name"], raw["description"], raw["file"]
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Refused(f"the script name {name!r} is no lowercase word")
    if not isinstance(text, str) or not text.strip() or len(text) > DESCRIPTION_LIMIT or not text.isprintable():
        raise Refused(f"{name}: the description must be one printable line")
    if not isinstance(file, str) or not FILE.fullmatch(file) or file in RESERVED:
        raise Refused(f"{name}: the file {file!r} is no plain file name beside the manifest")
    if not isinstance(raw["needs_root"], bool):
        raise Refused(f"{name}: needs_root must be true or false")
    if not isinstance(raw["sha256"], str) or not SHA.fullmatch(raw["sha256"]):
        raise Refused(f"{name}: sha256 must be 64 lowercase hex digits")
    return Script(name, text, file, checked_schema(name, raw["params"], raw["needs_root"]), raw["needs_root"], raw["sha256"])


def load(data: bytes) -> dict[str, Script]:
    """Args:
        data: the bytes of a manifest.json, {"scripts": [entry, ...]}.

    Returns:
        The scripts by name, in manifest order.

    Raises:
        Refused for anything but exactly the entry keys, a schema keyword
        outside the subset, a duplicate name or file.
    """
    try:
        manifest = json.loads(data)
    except (ValueError, RecursionError) as error:
        raise Refused("the manifest is no JSON") from error
    if not isinstance(manifest, dict) or set(manifest) != {"scripts"} or not isinstance(manifest["scripts"], list):
        raise Refused('the manifest must be {"scripts": [...]}')
    scripts: dict[str, Script] = {}
    for raw in manifest["scripts"]:
        script = entry_of(raw)
        if script.name in scripts or script.file in {known.file for known in scripts.values()}:
            raise Refused(f"{script.name}: the name or file is listed twice")
        scripts[script.name] = script
    return scripts


def read_manifest(folder: Path) -> dict[str, Script]:
    return load(read_regular(folder / MANIFEST))


def checked_value(script: Script, key: str, value: object) -> str:
    rule = script.params[key]
    if not isinstance(value, str) or not value or len(value) > VALUE_LIMIT or not value.isprintable():
        raise Refused(f"{script.name}: {key} must be one printable value of at most {VALUE_LIMIT} characters")
    if script.needs_root and ("/" in value or value.startswith("-")):
        raise Refused(f"{script.name}: {key} of a root script holds no path and starts with no dash")
    if rule["type"] == "integer":
        if not INTEGER.fullmatch(value):
            raise Refused(f"{script.name}: {key} must be an integer")
        number = int(value)
        if "enum" in rule and number not in rule["enum"]:
            raise Refused(f"{script.name}: {key} must be one of {', '.join(map(str, rule['enum']))}")
        if number < rule.get("minimum", number) or number > rule.get("maximum", number):
            raise Refused(f"{script.name}: {key} must lie between {rule.get('minimum', '-')} and {rule.get('maximum', '-')}")
        return value
    if "enum" in rule and value not in rule["enum"]:
        raise Refused(f"{script.name}: {key} must be one of {', '.join(rule['enum'])}")
    if "pattern" in rule and not re.fullmatch(rule["pattern"], value):
        raise Refused(f"{script.name}: {key} does not match {rule['pattern']}")
    return value


def checked(script: Script, given: dict[str, object]) -> list[str]:
    """Args:
        script: a manifest script.
        given: its params by key.

    Returns:
        The values in manifest order.

    Raises:
        Refused for an unknown or missing key or a value outside its schema.
    """
    unknown = sorted(set(given) - set(script.params))
    if unknown:
        raise Refused(f"{script.name}: unknown param {', '.join(unknown)}; it takes {', '.join(script.params) or 'none'}")
    missing = [key for key in script.params if key not in given]
    if missing:
        raise Refused(f"{script.name}: missing param {', '.join(missing)}")
    return [checked_value(script, key, given[key]) for key in script.params]


def pairs(script: Script, values: list[str]) -> list[str]:
    return [f"{key}={value}" for key, value in zip(script.params, values, strict=True)]


def argv(script: Script, folder: Path, values: list[str]) -> list[str]:
    """Returns:
        `sudo -n <folder>/kvb-opscript <name> <sha256> <key=value>...` for a
        needs_root script, `<folder>/<file> <value>...` for any other.
    """
    if script.needs_root:
        return [*SUDO, str(folder / WRAPPER), script.name, script.sha256, *pairs(script, values)]
    return [str(folder / script.file), *values]


def shown(script: Script, folder: Path, values: list[str]) -> str:
    return shlex.join(argv(script, folder, values))


def parse(command: str, folder: Path, scripts: dict[str, Script]) -> tuple[Script, list[str]] | None:
    """Args:
        command: the signed command of an operator row.
        folder: the installed folder.
        scripts: its manifest.

    Returns:
        None for a command that names nothing in folder, else the script
        and its checked values.

    Raises:
        Refused for a command that names folder but is not exactly shown()
        of a script and params the manifest accepts.
    """
    if str(folder) not in command:
        return None
    try:
        words = shlex.split(command)
    except ValueError as error:
        raise Refused("the command does not parse") from error
    root = [*SUDO, str(folder / WRAPPER)]
    if words[: len(root)] == root and len(words) >= len(root) + 2:
        name, sha = words[len(root)], words[len(root) + 1]
        script = known(scripts, name)
        if not script.needs_root or sha != script.sha256:
            raise Refused(f"{name}: the command names no needs_root script of sha256 {script.sha256}")
        values = from_pairs(script, words[len(root) + 2 :])
    else:
        script = next((entry for entry in scripts.values() if not entry.needs_root and words[:1] == [str(folder / entry.file)]), None)
        if script is None or len(words) - 1 != len(script.params):
            raise Refused("the command names the operator scripts folder but no script of its manifest")
        values = checked(script, dict(zip(script.params, words[1:], strict=True)))
    if shown(script, folder, values) != command:
        raise Refused("the command is not the canonical one of its script")
    return script, values


def installed_copy() -> Path:
    """Returns:
        Where this process reads the installed folder: INSTALLED_ENV, the
        hub's read-only mount of it, else INSTALLED itself.
    """
    return Path(os.environ.get(INSTALLED_ENV) or INSTALLED)


def is_installed(command: str, name: str, installed: dict[str, Script]) -> bool:
    """Args:
        command: an operator row's command.
        name: the script the row names.
        installed: the installed manifest.

    Returns:
        Whether the runner would run command as that script now: parse()
        of it against INSTALLED accepts it, so the installed entry has the
        sha256 and the schema the row was added with.
    """
    try:
        found = parse(command, INSTALLED, installed)
    except Refused:
        return False
    return found is not None and found[0].name == name


def known(scripts: dict[str, Script], name: str) -> Script:
    if name not in scripts:
        raise Refused(f"unknown script {name!r}; known: {', '.join(scripts) or 'none'}")
    return scripts[name]


def from_pairs(script: Script, words: list[str]) -> list[str]:
    keys = [word.partition("=")[0] for word in words]
    if any("=" not in word for word in words) or keys != list(script.params)[: len(keys)] or len(set(keys)) != len(keys):
        raise Refused(f"{script.name}: params must be key=value in manifest order: {', '.join(script.params) or 'none'}")
    return checked(script, {word.partition("=")[0]: word.partition("=")[2] for word in words})


def installed_file(folder: Path, script: Script, owner: int | None) -> Path:
    """Args:
        owner: the uid that must own the file, None to skip that check.

    Returns:
        The script's file once its bytes hash to the manifest's sha256.
    """
    path = folder / script.file
    if owner is not None:
        owned(path, owner)
    if digest(read_regular(path)) != script.sha256:
        raise Refused(f"{script.name}: {path} changed since the install; its sha256 is not the manifest's")
    return path


def request_of(data: bytes) -> dict:
    try:
        request = json.loads(data)
    except (ValueError, RecursionError, UnicodeDecodeError) as error:
        raise Refused("stdin holds no JSON request") from error
    if not isinstance(request, dict) or set(request) != REQUEST_KEYS or not isinstance(request["task"], str) or not isinstance(request["directory"], str):
        raise Refused(f"the request needs exactly {', '.join(sorted(REQUEST_KEYS))}")
    proof = request["proof"]
    if not isinstance(proof, dict) or not isinstance(proof.get("payload"), dict) or proof["payload"].get("kind") != "approve":
        raise Refused("a root script runs only under an approval the operator signed, never under a rule")
    return request


def admitted(words: list[str], data: bytes, layout: Layout, owner: int, now: float) -> tuple[list[str], dict[str, str]]:
    """Args:
        words: the wrapper's arguments, `<name> <sha256> <key=value>...`.
        data: its stdin, {"task", "directory", "proof"} of the hub job.
        layout: the installed folder and the config.
        owner: the uid every installed file and the config must belong to,
            0 outside tests.
        now: the current time in epoch seconds.

    Returns:
        The argv and environment to exec: the script with its values.

    Raises:
        Refused, before the proof is used, for a folder, manifest, config or
        script that is no owner's file or that others may write, an unknown
        or not needs_root script, a sha256 other than the manifest's or the
        file's, params outside the schema; then, consuming it, for a proof
        that a pinned key did not sign over exactly this command or that the
        replay store saw before.
    """
    import signing
    import verifier

    for path in (layout.folder, layout.folder / MANIFEST, layout.config, layout.config / APPROVERS, layout.config / SETTINGS):
        owned(path, owner)
    scripts = read_manifest(layout.folder)
    if len(words) < 2:
        raise Refused(f"usage: {WRAPPER} <name> <sha256> <key=value>...")
    script = known(scripts, words[0])
    if not script.needs_root:
        raise Refused(f"{script.name} needs no root; the runner runs it without sudo")
    if words[1] != script.sha256:
        raise Refused(f"{script.name}: the signed sha256 is not the installed manifest's")
    path = installed_file(layout.folder, script, owner)
    values = from_pairs(script, words[2:])
    request = request_of(data)
    settings = json.loads(read_regular(layout.config / SETTINGS))
    origin = settings.get("origin") if isinstance(settings, dict) else None
    if not isinstance(origin, str) or not origin:
        raise Refused(f"{layout.config / SETTINGS} names no origin")
    trust = verifier.Trust(approvers=layout.config / APPROVERS, replay=layout.config / REPLAY, origin=origin)
    item = signing.operator_item(request["task"], shown(script, layout.folder, values), request["directory"])
    try:
        verifier.check(request["proof"], item, "", trust, now)
    except signing.Refused as error:
        raise Refused(f"no valid operator signature for this script: {error}") from error
    return [str(path), *values], {"PATH": ROOT_PATH, "LANG": "C.UTF-8"}


def tree(repo: Path) -> dict[str, bytes]:
    """Args:
        repo: a skills repository checkout.

    Returns:
        Every file an install copies, by its path inside the installed
        folder, each read once: the manifest, the wrapper, the installer,
        each manifest script, and LIB_MODULES of the hub client under lib/.

    Raises:
        Refused for a manifest that load() refuses or a script whose bytes
        do not hash to its sha256.
    """
    source = repo / SOURCE
    files = {MANIFEST: read_regular(source / MANIFEST), WRAPPER: read_regular(source / WRAPPER), INSTALLER: read_regular(source / INSTALLER)}
    for script in load(files[MANIFEST]).values():
        data = read_regular(source / script.file)
        if digest(data) != script.sha256:
            raise Refused(f"{script.name}: {source / script.file} does not hash to its manifest sha256")
        files[script.file] = data
    for name in LIB_MODULES:
        files[f"{LIB}/{name}"] = read_regular(repo / CLIENT / name)
    return files


def tree_digest(files: dict[str, bytes]) -> str:
    return digest(json.dumps({name: digest(data) for name, data in files.items()}, sort_keys=True, separators=(",", ":")).encode("ascii"))


def mode_of(name: str, scripts: dict[str, Script]) -> int:
    return EXECUTABLE if name in (WRAPPER, INSTALLER) or name in {script.file for script in scripts.values()} else READABLE


def stage(files: dict[str, bytes], folder: Path, owner: int) -> None:
    """Args:
        files: tree() of the repository.
        folder: the installed folder, replaced as a whole.
        owner: the uid that owns every copy, chowned when it is not ours.
    """
    scripts = load(files[MANIFEST])
    staged = folder.with_name(f".{folder.name}.new-{secrets.token_hex(8)}")
    staged.mkdir(mode=EXECUTABLE)
    try:
        (staged / LIB).mkdir(mode=EXECUTABLE)
        for name, data in files.items():
            target = staged / name
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(target, mode_of(name, scripts))
        for path in (staged, staged / LIB, *(staged / name for name in files)):
            if os.lstat(path).st_uid != owner:
                os.chown(path, owner, owner, follow_symlinks=False)
        os.chmod(staged, EXECUTABLE)
        os.chmod(staged / LIB, EXECUTABLE)
    except OSError:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    old = folder.with_name(f".{folder.name}.old-{secrets.token_hex(8)}")
    with contextlib.suppress(FileNotFoundError):
        os.rename(folder, old)
    try:
        os.rename(staged, folder)
    except OSError:
        with contextlib.suppress(FileNotFoundError):
            os.rename(old, folder)
        shutil.rmtree(staged, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)


def sudoers(user: str, folder: Path) -> str:
    """Returns:
        The one sudoers line that lets user run only the wrapper as root,
        without a password, its arguments checked by the wrapper itself.
    """
    if not USER.fullmatch(user) or user == "root":
        raise Refused(f"{user!r} is no user name the sudoers entry may name")
    return f"{user} ALL=(root) NOPASSWD: {folder / WRAPPER}\n"


def write_sudoers(text: str, target: Path, owner: int, check: Callable[[list[str]], int]) -> None:
    """Args:
        text: sudoers() of the runner user.
        target: the sudoers.d file.
        owner: the uid that owns it, 0 outside tests.
        check: runs `visudo -cf <file>` and returns its exit code.

    Raises:
        Refused: check failed on the copy beside target, which is removed;
            target stays as it was.
    """
    temp = target.with_name(f".{target.name}.new-{secrets.token_hex(8)}")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, SUDOERS_MODE)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(text)
        os.chmod(temp, SUDOERS_MODE)
        if os.lstat(temp).st_uid != owner:
            os.chown(temp, owner, owner, follow_symlinks=False)
        if check([VISUDO, "-cf", str(temp)]) != 0:
            raise Refused(f"visudo -cf refused the sudoers entry for {target}")
        os.replace(temp, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)


def visudo(argv: list[str]) -> int:
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=VISUDO_SECONDS, check=False).returncode
    except (OSError, subprocess.TimeoutExpired):
        return errno.ENOENT


def write_root_file(path: Path, data: bytes, mode: int, owner: int) -> None:
    temp = path.with_name(f".{path.name}.new-{secrets.token_hex(8)}")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.chmod(temp, mode)
        if os.lstat(temp).st_uid != owner:
            os.chown(temp, owner, owner, follow_symlinks=False)
        os.replace(temp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
