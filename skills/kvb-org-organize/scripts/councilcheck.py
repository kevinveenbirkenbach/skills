"""The preflight of councilroot.py: which allowWrite entries are missing or wrong, and why a move would be refused."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
from pathlib import Path
from types import ModuleType

NIGHT = "night.json"
SUSPENDED = ("suspend", "sunset")
ENCODED = re.compile(r"[^A-Za-z0-9]")


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_councilcheck_{name}", Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


councilroot, councilmove = sibling("councilroot"), sibling("councilmove")


def written(entry: object, base: Path) -> Path | None:
    """Args:
        entry: one allowWrite entry.
        base: the directory a relative entry lies below.

    Returns:
        The normalised path the entry names, a trailing /** dropped; None for
        anything but a string.
    """
    if not isinstance(entry, str):
        return None
    text = entry.removesuffix("/**").rstrip("/") or "/"
    path = Path(os.path.expanduser(text[1:] if text.startswith("//") else text))
    return Path(os.path.normpath(base / path))


def allowed(settings: Path, base: Path) -> list[tuple[str, Path]] | None:
    """Returns:
        (entry, path) per sandbox.filesystem.allowWrite entry of settings,
        relative ones below base; None when it holds no such list.
    """
    try:
        entries = json.loads(settings.read_text(encoding="utf-8"))["sandbox"]["filesystem"]["allowWrite"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(entries, list):
        return None
    return [(entry, path) for entry in entries if (path := written(entry, base)) is not None]


def pkgmgr_roots() -> list[Path]:
    """Returns:
        The repositories and worktrees directories of the directories block
        of ~/.config/pkgmgr/config.yaml, pkgmgr's defaults where it names
        none.
    """
    found = dict(councilroot.PKGMGR_DIRECTORIES)
    inside = False
    with contextlib.suppress(OSError):
        for line in (Path.home() / ".config" / "pkgmgr" / "config.yaml").read_text(encoding="utf-8").splitlines():
            text = line.split("#", 1)[0]
            if text[:1].strip():
                inside = text.strip() == "directories:"
                continue
            key, _, value = text.strip().partition(":")
            if inside and key in found and value.strip():
                found[key] = value.strip().strip("'\"")
    return [Path(os.path.expanduser(value)) for value in found.values()]


def settings_in(folder: Path) -> list[Path]:
    """Returns:
        folder/.claude/settings.json and settings.local.json where they are
        files, read through a link like Claude Code does.
    """
    return [path for name in councilroot.PROJECT_FILES if (path := folder / ".claude" / name).is_file()]


def project_settings(top: Path) -> list[Path]:
    """Returns:
        The settings_in() of every directory at most councilroot.PROJECT_DEPTH levels
        below top, in walk order, following directory links but entering each
        real directory once and never one of councilroot.PRUNED.
    """
    found, seen = [], set()
    for folder, folders, _ in os.walk(top, followlinks=True):
        here = Path(folder)
        real = os.path.realpath(here)
        if real in seen:
            folders[:] = []
            continue
        seen.add(real)
        depth = len(here.relative_to(top).parts)
        folders[:] = sorted(name for name in folders if name not in councilroot.PRUNED) if depth < councilroot.PROJECT_DEPTH else []
        found += settings_in(here)
    return found


def decoded(folder: Path, rest: str) -> list[Path]:
    """Returns:
        Every directory below folder whose path after folder encodes to rest
        the way Claude Code names a project: each character but an ASCII
        letter or digit turned into '-'.
    """
    if not rest:
        return [folder]
    try:
        with os.scandir(folder) as entries:
            children = sorted((entry.name, entry.path) for entry in entries)
    except OSError:
        return []
    found = []
    for name, path in children:
        mark = "-" + ENCODED.sub("-", name)
        if rest.startswith(mark) and rest[len(mark):][:1] in ("", "-") and os.path.isdir(path):
            found += decoded(Path(path), rest[len(mark):])
    return found


def started(projects: Path) -> list[Path]:
    """Returns:
        The decoded() start directory of every Claude Code session folder
        below projects that still exists.
    """
    try:
        with os.scandir(projects) as entries:
            names = sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False))
    except OSError:
        return []
    return [folder for name in names for folder in decoded(Path("/"), name)]


def missing(settings: Path) -> list[str]:
    """Returns:
        An add line per agent path the allowWrite of the user settings file
        lacks, or one line for a file without such a list.
    """
    shared, release = councilroot.root(), councilroot.state_home() / councilroot.RELEASES
    user = allowed(settings, settings.parent)
    if user is None:
        return [f"{settings} holds no sandbox.filesystem.allowWrite list; the operator adds {shared} and {release} there"]
    paths = {path for _, path in user}
    return [f"add {path} to sandbox.filesystem.allowWrite in {settings} (operator step)" for path in (shared, release) if path not in paths]


def applied(settings: Path, managed: Path) -> list[tuple[Path, Path]]:
    """Returns:
        (file, directory its relative entries lie below) of settings, of
        every councilroot.settings_files() file, of every project_settings()
        file below pkgmgr_roots(), and of every settings_in() file of a
        started() session directory; each real file once.
    """
    files = [(path, path.parent) for path in (*councilroot.settings_files(None, managed), settings)]
    files += [(path, path.parent.parent) for top in pkgmgr_roots() for path in project_settings(top)]
    files += [(path, path.parent.parent) for folder in started(Path.home() / ".claude" / "projects") for path in settings_in(folder)]
    unique: dict[tuple[str, Path], tuple[Path, Path]] = {}
    for file, base in files:
        unique.setdefault((os.path.realpath(file), base.resolve()), (file, base))
    return list(unique.values())


def sandbox_problems(settings: Path, managed: Path) -> list[str]:
    """Args:
        settings: the user settings file.
        managed: the managed settings directory.

    Returns:
        The missing() lines, and a drop line per allowWrite entry of an
        applied() file that is the host-only root, inside it or above it.
    """
    host = councilroot.durable()
    problems = missing(settings)
    for file, base in applied(settings, managed):
        problems += [
            f"{file}: drop allowWrite entry {entry!r} ({path}): the sandbox must never write the host-only {host}"
            for entry, path in allowed(file, base) or [] if path == host or path in host.parents or host in path.parents
        ]
    return problems


def suspended(legacy: Path) -> bool:
    """Returns:
        True when night.json exists in legacy or the council root and every
        one there is in a suspend mode.
    """
    helper, modes = sibling("nofollow"), []
    for base in (legacy, councilroot.root()):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            modes.append(json.loads(helper.read_text(base, base / NIGHT)).get("mode"))
    return bool(modes) and all(mode in SUSPENDED for mode in modes)


def preflight(settings: Path, managed: Path, legacy: Path) -> list[str]:
    """Args:
        settings: the user settings file, only read.
        managed: the managed settings directory, only read.
        legacy: the earlier council root.

    Returns:
        Every reason the install must stop before it copies anything: the
        sandbox_problems(), a refused council root, and for an existing
        legacy root its refusal, councilmove's held() and conflicts().
    """
    problems = sandbox_problems(settings, managed)
    target = councilroot.root()
    if target.exists() or target.is_symlink():
        problems += [problem for problem in (councilroot.refusal(target),) if problem is not None]
    if not legacy.exists() and not legacy.is_symlink():
        return problems
    problem = councilroot.refusal(legacy)
    if problem is not None:
        return [*problems, problem]
    helper = sibling("nofollow")
    with contextlib.ExitStack() as stack:
        problems += councilmove.held(helper, legacy, stack)
    return problems + councilmove.conflicts(helper, legacy, target)
