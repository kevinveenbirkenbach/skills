"""Returns:
    The host reader of the galaxy (406 decisions 3 to 5): the stations of the
    two sources a signed hub setting names, the computer inventory for the
    machines and their hardware, the Infinito.Nexus inventory files for the
    deploy targets and the applications assigned to each. It keeps host,
    group and application names only, plus the four hardware fields of the
    plaque; a tagged YAML node (!vault and every other tag) is never
    constructed, so no vaulted text and no other variable's value reaches
    an answer.
"""

from __future__ import annotations

import functools
import json
import os
import re
from http import HTTPStatus
from pathlib import Path

import yaml

from . import timing
from .errors import ToolError, Unsigned
from .fields import decode, expect
from .inventory_walk import (
    HOST,
    HOSTS_LIMIT,
    TOO_LARGE,
    TooLarge,
    hardware_of,
    inventory,
)
from .records import read_json, read_regular, write_atomic

SETTING_FILE = "galaxy-hosts.json"
SIGN_ROUTE = "/api/galaxy/hosts/sign"
SAVE_ROUTE = "/api/galaxy/hosts"
KIND = "galaxy-hosts"
STATION = "host:"
SUN = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
PATH = re.compile(r"/[^\x00-\x1f\x7f]{0,4095}")
SUFFIXES = (".yml", ".yaml")
HOST_VARS = "host_vars"
FILE_LIMIT = 1 << 20
FILES_LIMIT = 64
DEPLOYS_LIMIT = 16
CACHED = FILES_LIMIT + DEPLOYS_LIMIT + HOSTS_LIMIT
FAILURES = (ArithmeticError, AttributeError, LookupError, MemoryError, RecursionError, TypeError, ValueError)
CLUSTER = frozenset({"svc-swarm-manager"})
STORAGE = frozenset({"svc-bkp-remote-2-local"})
BOARDS = frozenset({"single-board"})
TYPES = ("cluster", "storage", "node", "server")
SETTING_KEYS = ("machines", "deploys", "workstation")
SOURCE_KEYS = ("sun", "path")
UNREADABLE = "unreadable"
NOT_YAML = "not valid YAML"


class Tagged:
    """Args:
        What a tagged YAML node loads as: one shared marker that holds none
        of the node's text.
    """


TAGGED = Tagged()


class Loader(yaml.SafeLoader):
    """Args:
        yaml.SafeLoader whose every explicit tag (!vault included) loads as
        TAGGED instead of failing the whole file or building its value.
    """


def tagged(_loader: Loader, _suffix: str, _node: yaml.Node) -> Tagged:
    return TAGGED


Loader.add_multi_constructor("!", tagged)


def loaded(text: str) -> object:
    """Raises:
        yaml.YAMLError for text that is not YAML; RecursionError for one
        nested too deep.
    """
    reader = Loader(text)
    try:
        return reader.get_single_data()
    finally:
        reader.dispose()


def parsed(path: Path) -> tuple[object, dict | None]:
    """Returns:
        (data, error): the file's YAML, or None and {file, reason} naming the
        file and never its content or the parser's message, which quotes it.
    """
    try:
        text = read_regular(path, FILE_LIMIT)
    except (OSError, ValueError):
        return None, {"file": str(path), "reason": UNREADABLE}
    try:
        return loaded(text), None
    except (yaml.YAMLError, RecursionError, ValueError):
        return None, {"file": str(path), "reason": NOT_YAML}


def stamp_of(path: Path) -> tuple[int, int, int] | None:
    try:
        info = os.lstat(path)
    except OSError:
        return None
    return info.st_ino, info.st_mtime_ns, info.st_size


@functools.lru_cache(maxsize=CACHED)
def inventory_at(path: Path, _stamp: tuple[int, int, int]) -> tuple[dict[str, dict], dict | None]:
    """Args:
        path: an inventory file.
        _stamp: its stamp_of(), so a changed file is read again and an
            unchanged one answers from the cache.

    Returns:
        (inventory(), error): {} and the parsed() error, or TOO_LARGE for a
        file past the limits, or UNREADABLE for any of FAILURES, the errors
        a hostile inventory can raise, which never reaches the feed as more
        than this error.
    """
    data, error = parsed(path)
    if error is not None:
        return {}, error
    try:
        return inventory(data), None
    except TooLarge:
        return {}, {"file": str(path), "reason": TOO_LARGE}
    except FAILURES:
        return {}, {"file": str(path), "reason": UNREADABLE}


@functools.lru_cache(maxsize=CACHED)
def hardware_at(path: Path, _stamp: tuple[int, int, int]) -> tuple[dict | None, dict | None]:
    data, error = parsed(path)
    return hardware_of(data), error


def read_inventory(path: Path) -> tuple[dict[str, dict], dict | None]:
    stamp = stamp_of(path)
    return ({}, {"file": str(path), "reason": UNREADABLE}) if stamp is None else inventory_at(path, stamp)


def merged(into: dict[str, dict], found: dict[str, dict]) -> None:
    for host, entry in found.items():
        held = into.setdefault(host, {"groups": set(), "hardware": None})
        held["groups"] |= entry["groups"]
        held["hardware"] = held["hardware"] or entry["hardware"]


def inventory_files(root: Path) -> list[Path]:
    """Returns:
        The YAML files directly in root, no link among them, by name, at
        most FILES_LIMIT; OSError for a root that cannot be listed.
    """
    with os.scandir(root) as listing:
        names = sorted(entry.name for entry in listing if entry.name.endswith(SUFFIXES) and entry.is_file(follow_symlinks=False))
    return [root / name for name in names[:FILES_LIMIT]]


def host_hardware(root: Path, host: str, errors: list[dict]) -> dict | None:
    """Returns:
        hardware_of() the host_vars file of host below the computer
        inventory root, None without one; a file that does not parse adds
        its parsed() error.
    """
    path = root / HOST_VARS / f"{host}.yml"
    stamp = stamp_of(path)
    if stamp is None or not plain(str(path)):
        return None
    hardware, error = hardware_at(path, stamp)
    if error is not None:
        errors.append(error)
    return hardware


def machines_of(source: dict) -> tuple[dict[str, dict], list[dict]]:
    """Returns:
        (hosts, errors): read_inventory() of every YAML file of the computer
        inventory's root, merged, each host without hardware of its own
        given host_hardware(); errors one entry per file that failed, the
        root's own for a root that cannot be listed or is no plain() path.
    """
    root = Path(source["path"])
    try:
        files = inventory_files(root) if plain(source["path"]) else None
    except OSError:
        files = None
    if files is None:
        return {}, [{"file": source["path"], "reason": UNREADABLE}]
    found: dict[str, dict] = {}
    errors: list[dict] = []
    for path in files:
        read, error = read_inventory(path)
        errors.extend([error] if error is not None else [])
        merged(found, read)
    for host, entry in found.items():
        entry["hardware"] = entry["hardware"] or host_hardware(root, host, errors)
    return found, errors


def deploys_of(source: dict) -> tuple[dict[str, dict], list[dict]]:
    if not plain(source["path"]):
        return {}, [{"file": source["path"], "reason": UNREADABLE}]
    found: dict[str, dict] = {}
    read, error = read_inventory(Path(source["path"]))
    merged(found, read)
    return found, [] if error is None else [error]


def type_of(groups: set[str], hardware: dict | None) -> str:
    """Returns:
        The station type (406 decision 5): cluster for a swarm manager,
        storage for a backup target, node for a single-board machine, else
        server.
    """
    if groups & CLUSTER:
        return TYPES[0]
    if groups & STORAGE:
        return TYPES[1]
    if hardware is not None and hardware["class"] in BOARDS:
        return TYPES[2]
    return TYPES[3]


def station_of(name: str, machine: dict | None, deployed: list[tuple[str, dict]], machines_sun: str | None) -> dict:
    """Args:
        name: the host's inventory name.
        machine: its computer inventory entry, None when only a deploy
            inventory lists it.
        deployed: (sun, entry) of each deploy inventory listing it, in the
            setting's order.
        machines_sun: the sun of the computer inventory.

    Returns:
        {id, name, sun, type, groups, applications, hardware}: the sun of
        the computer inventory for a machine it lists, else of the first
        deploy inventory (406 decision 1); applications the host's groups
        in the deploy inventories, hardware the computer inventory's.
    """
    applications = set().union(*(entry["groups"] for _, entry in deployed))
    groups = applications | (machine["groups"] if machine else set())
    hardware = machine["hardware"] if machine else None
    sun = machines_sun if machine else deployed[0][0]
    return {"id": STATION + name, "name": name, "sun": sun, "type": type_of(groups, hardware), "groups": sorted(groups), "applications": sorted(applications), "hardware": hardware}


def stations_of(setting: dict) -> dict:
    """Args:
        setting: a setting_of() value.

    Returns:
        {stations, hosts_errors}: station_of() every host of either source
        but the hub's own machine (406 decision 2), by name, and the files
        that did not parse, each named once.
    """
    machines, errors = machines_of(setting["machines"]) if setting["machines"] is not None else ({}, [])
    deploys = []
    for source in setting["deploys"]:
        found, failed = deploys_of(source)
        deploys.append((source["sun"], found))
        errors.extend(failed)
    names = (set(machines) | {host for _, found in deploys for host in found}) - {setting["workstation"]}
    sun = setting["machines"]["sun"] if setting["machines"] is not None else None
    stations = [station_of(name, machines.get(name), [(one, found[name]) for one, found in deploys if name in found], sun) for name in sorted(names)]
    return {"stations": stations, "hosts_errors": list({error["file"]: error for error in errors}.values())}


def plain(path: str) -> bool:
    """Returns:
        Whether path is its own realpath(), which is absolute: no empty, .
        or .. part, no leading // or trailing /, and no link on the way.
    """
    return os.path.realpath(path) == path


def source_of(raw: object, name: str) -> dict:
    """Returns:
        {sun, path}: a sun id host/owner and a plain() path; ToolError for
        anything else.
    """
    if not isinstance(raw, dict) or set(raw) != set(SOURCE_KEYS):
        raise ToolError(f"{name} must be an object of sun and path")
    if not isinstance(raw["sun"], str) or not SUN.fullmatch(raw["sun"]):
        raise ToolError(f"{name}.sun must be a sun id host/owner")
    if not isinstance(raw["path"], str) or not PATH.fullmatch(raw["path"]) or not plain(raw["path"]):
        raise ToolError(f"{name}.path must be an absolute path in normal form without a link on the way")
    return {"sun": raw["sun"], "path": raw["path"]}


def deploys_setting(raw: object) -> list[dict]:
    if not isinstance(raw, list) or len(raw) > DEPLOYS_LIMIT:
        raise ToolError(f"deploys must be a list of at most {DEPLOYS_LIMIT} inventory files")
    return [source_of(one, f"deploys[{at}]") for at, one in enumerate(raw)]


def setting_of(raw: object) -> dict:
    """Args:
        raw: {machines, deploys, workstation}: the computer inventory's root
            {sun, path} or None, the deploy inventory files [{sun, path}]
            and the inventory name of the machine the hub runs on, None for
            none.

    Returns:
        The checked setting; ToolError for another shape or one naming no
        source.
    """
    if not isinstance(raw, dict) or set(raw) != set(SETTING_KEYS):
        raise ToolError("hosts must be an object of machines, deploys and workstation")
    machines = None if raw["machines"] is None else source_of(raw["machines"], "machines")
    deploys = deploys_setting(raw["deploys"])
    workstation = raw["workstation"]
    if workstation is not None and not (isinstance(workstation, str) and HOST.fullmatch(workstation)):
        raise ToolError("workstation must be a host name or null")
    if machines is None and not deploys:
        raise ToolError("hosts must name the computer inventory or a deploy inventory")
    return {"machines": machines, "deploys": deploys, "workstation": workstation}


def item(setting: dict) -> dict:
    return {"kind": KIND, "hosts": setting}


def setting_file(hub: object) -> Path:
    return hub.settings.file.with_name(SETTING_FILE)


def configured(hub: object) -> dict | None:
    """Returns:
        The signed setting the hub keeps, once a pinned key still signs its
        stored proof; None without one, which leaves the galaxy without
        stations.
    """
    stored = read_json(setting_file(hub))
    if not isinstance(stored, dict) or set(stored) != {"hosts", "proof"} or not isinstance(stored["proof"], dict):
        return None
    try:
        setting = setting_of(stored["hosts"])
        hub.still_signed(stored["proof"], item(setting))
    except (ToolError, KeyError, TypeError):
        return None
    return setting


def sign(hub: object, body: bytes) -> dict:
    payload = decode(body)
    expect(payload, ("hosts",))
    return hub.challenge_for([item(setting_of(payload["hosts"]))])


def save(hub: object, body: bytes) -> dict:
    """Args:
        body: {hosts, proof}: the setting and the passkey proof over its
            item, which the hub asks for whatever the signing switch says.

    Returns:
        {hosts}: the setting, kept with its proof; ToolError, before
        anything is written, for a malformed setting, Unsigned for a proof
        that does not list it.
    """
    payload = decode(body)
    expect(payload, ("hosts", "proof"))
    setting = setting_of(payload["hosts"])
    try:
        proof = hub.operator_proven(payload["proof"], item(setting))
    except ToolError as error:
        raise Unsigned(str(error)) from None
    path = setting_file(hub)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps({"hosts": setting, "proof": proof}, sort_keys=True).encode())
    return {"hosts": setting}


ROUTES = {SIGN_ROUTE: sign, SAVE_ROUTE: save}


def answer(handler: object, path: str, body: bytes) -> None:
    """Args:
        handler: the request's Handler, past the same-origin guard.
        path: one of ROUTES.
        body: the request's body.
    """
    with timing.phase("hosts"):
        handler.answer(lambda: ROUTES[path](handler.server.hub, body), HTTPStatus.OK)
