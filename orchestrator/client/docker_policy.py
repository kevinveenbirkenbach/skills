"""Returns:
    POLICY: the one path of Quality's Docker policy file for the rootless
        runner (requirement 282, decision 6), root-owned, written by the
        operator row of scripts/runner-root/policy.sh from Quality's file;
        the runner only reads it. It holds exactly
        {"version": 1, "bind_sources": ["@workspace", "/abs/prefix", ...],
        "images": ["registry/name@sha256:<64 hex>", ...]}, "@workspace"
        standing for the job's own checkout.
    load(): the policy, signing.Refused when the file is missing, loose or
        malformed, so no Docker job starts without it.
    config_problem(): the first bind source outside the allowlist or image
        not digest-pinned on the list in a `docker compose config` JSON.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path
from typing import NamedTuple

import signing

POLICY = Path("/etc/kvb-runner/docker-policy.json")
VERSION = 1
KEYS = {"version", "bind_sources", "images"}
WORKSPACE = "@workspace"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
PINNED = re.compile(r"[^\s@]{1,255}@sha256:[0-9a-f]{64}")
HUB_PREFIXES = ("docker.io/", "library/")
LOOSE = stat.S_IWGRP | stat.S_IWOTH
SIZE_LIMIT = 1 << 20
CONFIG_LIMIT = 120.0
ERROR_LIMIT = 300
SAFE_PATH = "/usr/bin:/bin"


class Policy(NamedTuple):
    """Args:
        path: the file it was read from, named in every refusal.
        binds: the allowed bind source prefixes, WORKSPACE among them as is.
        images: the pinned images, each as image_key() of a list entry.
    """

    path: Path
    binds: tuple[str, ...]
    images: frozenset[str]


def image_key(image: str) -> str | None:
    """Returns:
        name@sha256:<hex> of an image reference pinned by digest, its tag
        dropped and a leading docker.io/ and library/ stripped, so the
        spellings of one Docker Hub image compare equal; None for an image
        without a digest.
    """
    name, at, digest = image.partition("@")
    if not at or not DIGEST.fullmatch(digest) or not name:
        return None
    head, _, last = name.rpartition("/")
    name = f"{head}/{last.split(':', 1)[0]}" if head else last.split(":", 1)[0]
    for prefix in HUB_PREFIXES:
        name = name.removeprefix(prefix)
    return f"{name}@{digest}"


def private_file(path: Path, owner: int) -> None:
    """Raises:
        signing.Refused unless path and its directory are owned by owner,
        neither group- nor world-writable, and path is a regular file
        reached without a symlink.
    """
    for part, regular in ((path.parent, False), (path, True)):
        try:
            found = os.lstat(part)
        except OSError as error:
            raise signing.Refused(f"Quality's Docker policy {path} cannot be read ({error}); the runner starts no Docker job without it") from error
        if found.st_uid != owner or found.st_mode & LOOSE or (regular and not stat.S_ISREG(found.st_mode)):
            raise signing.Refused(f"Quality's Docker policy {path}: {part} is a symlink, not owned by uid {owner} or writable by others; the runner starts no Docker job under it")


def load(path: Path, owner: int) -> Policy:
    """Args:
        path: POLICY outside tests.
        owner: the uid that must own it and its directory, 0 outside tests.

    Returns:
        The policy.

    Raises:
        signing.Refused for a missing, loose or malformed file.
    """
    private_file(path, owner)
    try:
        raw = path.read_bytes()
        if len(raw) > SIZE_LIMIT:
            raise ValueError(f"over {SIZE_LIMIT} bytes")
        data = json.loads(raw)
    except (OSError, ValueError, RecursionError) as error:
        raise signing.Refused(f"Quality's Docker policy {path} is no JSON: {error}") from error
    if not isinstance(data, dict) or set(data) != KEYS or data["version"] != VERSION:
        raise signing.Refused(f"Quality's Docker policy {path} holds other keys than {sorted(KEYS)} or no version {VERSION}")
    binds, images = data["bind_sources"], data["images"]
    if not isinstance(binds, list) or not all(isinstance(entry, str) and (entry == WORKSPACE or os.path.isabs(entry)) for entry in binds):
        raise signing.Refused(f"Quality's Docker policy {path}: bind_sources lists other entries than {WORKSPACE} and absolute paths")
    if not isinstance(images, list) or not all(isinstance(entry, str) and PINNED.fullmatch(entry) for entry in images):
        raise signing.Refused(f"Quality's Docker policy {path}: images lists an entry that is no name@sha256:<64 hex>")
    return Policy(path=path, binds=tuple(binds), images=frozenset(image_key(entry) for entry in images))


def mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def inside(source: str, prefix: str) -> bool:
    return source == prefix or source.startswith(prefix.rstrip("/") + "/")


def bind_problem(source: object, policy: Policy, workspace: Path) -> str | None:
    """Returns:
        Why a bind source must not be mounted: it is no absolute path, or
        with every symlink resolved it lies under no allowed prefix (WORKSPACE
        resolved to the job's checkout); None for an allowed one.
    """
    if not isinstance(source, str) or not os.path.isabs(source):
        return f"bind source {source!r} is no absolute path"
    real = os.path.realpath(source)
    prefixes = [os.path.realpath(workspace) if entry == WORKSPACE else os.path.realpath(entry) for entry in policy.binds]
    if any(inside(real, prefix) for prefix in prefixes):
        return None
    return f"bind source {source} lies outside Quality's allowlist in {policy.path}"


def image_problem(image: object, policy: Policy) -> str | None:
    if not isinstance(image, str) or image_key(image) is None:
        return f"image {image!r} is not pinned by a sha256 digest"
    if image_key(image) not in policy.images:
        return f"image {image} is not digest-pinned on Quality's list in {policy.path}"
    return None


def service_problem(name: str, service: object, policy: Policy, workspace: Path) -> str | None:
    """Returns:
        The first refusal of one compose service: a bind volume outside the
        allowlist, or an image not on the list unless the service builds
        its image from the signed checkout.
    """
    if not isinstance(service, dict):
        return f"service {name} is no mapping"
    for volume in service.get("volumes") or []:
        if isinstance(volume, dict) and volume.get("type") == "bind":
            problem = bind_problem(volume.get("source"), policy, workspace)
            if problem:
                return f"service {name}: {problem}"
    if "build" in service:
        return None
    problem = image_problem(service.get("image"), policy)
    return f"service {name}: {problem}" if problem else None


def config_problem(config: object, policy: Policy, workspace: Path) -> str | None:
    """Args:
        config: `docker compose config --format json` of the checkout.
        policy: load() of Quality's file.
        workspace: the job's checkout, which WORKSPACE stands for.

    Returns:
        The first offending entry, named: a service's bind volume or image
        (service_problem()), a named volume whose driver options bind a host
        device, or a secret or config read from a host file outside the
        allowlist; None when every entry passes.
    """
    if not isinstance(config, dict):
        return "the compose config is no mapping"
    services = config.get("services") or {}
    if not isinstance(services, dict):
        return "the compose config's services are no mapping"
    for name in sorted(services):
        problem = service_problem(name, services[name], policy, workspace)
        if problem:
            return problem
    for name, volume in sorted(mapping(config.get("volumes")).items()):
        options = mapping(mapping(volume).get("driver_opts"))
        if "bind" in str(options.get("o", "")).split(","):
            problem = bind_problem(options.get("device"), policy, workspace)
            if problem:
                return f"volume {name}: {problem}"
    for kind in ("secrets", "configs"):
        for name, entry in sorted(mapping(config.get(kind)).items()):
            if isinstance(entry, dict) and "file" in entry:
                problem = bind_problem(entry["file"], policy, workspace)
                if problem:
                    return f"{kind[:-1]} {name}: {problem}"
    return None


def compose_config(workspace: Path, docker: str, env: dict[str, str]) -> dict:
    """Args:
        workspace: the job's checkout.
        docker: the docker client program.
        env: the job's environment; DOCKER_HOST among it, which
            `compose config` never calls.

    Returns:
        The parsed `docker compose config --format json` of the checkout.

    Raises:
        signing.Refused when it fails or prints no JSON object, so a job
        whose config cannot be checked never starts.
    """
    try:
        done = subprocess.run([docker, "compose", "config", "--format", "json"], cwd=workspace, env={"PATH": SAFE_PATH, **env}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", timeout=CONFIG_LIMIT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise signing.Refused(f"the compose config of the checkout cannot be read: {error}") from error
    if done.returncode != 0:
        raise signing.Refused(f"the compose config of the checkout cannot be read: {done.stderr.strip()[-ERROR_LIMIT:]}")
    try:
        found = json.loads(done.stdout)
    except ValueError as error:
        raise signing.Refused(f"the compose config of the checkout is no JSON: {error}") from error
    if not isinstance(found, dict):
        raise signing.Refused("the compose config of the checkout is no JSON object")
    return found
