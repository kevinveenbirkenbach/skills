#!/usr/bin/env python3
"""Give Claude Code in Code OSS access to a repository directory.

Args:
    locate --folder DIR --root DIR: print every .code-workspace file under
        root whose folders include DIR, skipping editor history copies.
    add DIR --workspace FILE [--settings FILE] [--dry-run]: add DIR as a
        folder of the workspace file, relative to it as its other folders
        are, and to permissions.additionalDirectories of the Claude settings
        file (default ~/.claude/settings.json); prints one line per file,
        "added" or "present".
    check DIR [--workspace FILE] [--settings FILE]: print whether DIR is in
        the workspace file, in the settings file, and writable from the
        calling process; "restart: needed" when the settings file lists it
        but it is not writable. A running session reloads the settings file
        and gains the directory at once; the workspace file alone grants
        nothing until a restart, so it counts as not added.

Exit codes:
    0 done, 1 check found DIR not writable, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

SETTINGS = Path.home() / ".claude" / "settings.json"
HISTORY = "History"
INDENT = {"workspace": 4, "settings": 2}


def fail(message: str) -> None:
    print(f"workspace: {message}", file=sys.stderr)
    sys.exit(2)


def directory(text: str) -> Path:
    path = Path(text).expanduser()
    if not path.is_absolute() or not path.is_dir():
        fail(f"{text} is no existing absolute directory")
    return path.resolve()


def grantable(text: str) -> Path:
    """Returns:
        The directory text names. Stops on a path that leads through a link,
        because the command its owner approved would not show where to, and on
        the home directory and everything above it.
    """
    given, path = Path(os.path.normpath(Path(text).expanduser())), directory(text)
    if given != path:
        fail(f"{given} leads through a link to {path}; name that directory")
    if Path.home().resolve().is_relative_to(path):
        fail(f"{path} holds the whole home directory")
    return path


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(f"cannot read {path} as JSON: {error}")


def save(path: Path, data: dict, indent: int) -> None:
    ending = "\n" if path.read_text(encoding="utf-8").endswith("\n") else ""
    handle, staged = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(json.dumps(data, indent=indent, ensure_ascii=False) + ending)
    os.chmod(staged, path.stat().st_mode & 0o777)
    os.replace(staged, path)


def folders(workspace: Path, data: dict) -> list[Path]:
    """Args:
        workspace: the .code-workspace file.
        data: its parsed content.

    Returns:
        every folder path it lists, joined to the file's directory as the
        editor does, lexically, so a workspace opened through a linked
        directory keeps its "../" meaning, then resolved.
    """
    return [Path(os.path.normpath(workspace.parent / entry["path"])).resolve() for entry in data.get("folders", []) if "path" in entry]


def listed(target: Path, workspace: Path | None, settings: Path) -> dict:
    """Args:
        target: the resolved directory.
        workspace: the .code-workspace file, None to skip it.
        settings: the Claude settings file.

    Returns:
        {workspace, settings}: whether each file lists target, None for a
        skipped or missing file.
    """
    found = {"workspace": None, "settings": None}
    if workspace is not None:
        found["workspace"] = target in folders(workspace, load(workspace))
    if settings.is_file():
        extra = load(settings).get("permissions", {}).get("additionalDirectories", [])
        found["settings"] = target in {Path(entry).expanduser().resolve() for entry in extra}
    return found


def writable(target: Path) -> bool:
    try:
        handle, probe = tempfile.mkstemp(dir=target, prefix=".workspace-probe-")
    except OSError:
        return False
    os.close(handle)
    os.unlink(probe)
    return True


def locate(args: argparse.Namespace) -> None:
    target, root = directory(args.folder), Path(args.root).expanduser()
    if not root.is_dir():
        fail(f"{args.root} is no directory")
    for workspace in sorted(root.rglob("*.code-workspace")):
        if HISTORY in workspace.parts:
            continue
        try:
            data = json.loads(workspace.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if target in folders(workspace, data):
            print(workspace)


def add(args: argparse.Namespace) -> None:
    target, workspace, settings = grantable(args.dir), Path(args.workspace).expanduser(), Path(args.settings).expanduser()
    before = listed(target, workspace, settings)
    if before["settings"] is None:
        fail(f"{settings} does not exist")
    if not before["workspace"]:
        data = load(workspace)
        data.setdefault("folders", []).append({"path": os.path.relpath(target, workspace.parent)})
        if not args.dry_run:
            save(workspace, data, INDENT["workspace"])
    if not before["settings"]:
        data = load(settings)
        data.setdefault("permissions", {}).setdefault("additionalDirectories", []).append(str(target))
        if not args.dry_run:
            save(settings, data, INDENT["settings"])
    for name, path in (("workspace", workspace), ("settings", settings)):
        print(f"{name}: {'present' if before[name] else 'added'} {path}{' (dry run)' if args.dry_run and not before[name] else ''}")


def check(args: argparse.Namespace) -> None:
    target = directory(args.dir)
    found = listed(target, Path(args.workspace).expanduser() if args.workspace else None, Path(args.settings).expanduser())
    can = writable(target)
    for name, value in found.items():
        print(f"{name}: {'-' if value is None else 'yes' if value else 'no'}")
    print(f"writable: {'yes' if can else 'no'}")
    if not can:
        print(f"restart: {'needed' if found['settings'] else 'not enough, add it first'}")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    found = commands.add_parser("locate")
    found.add_argument("--folder", required=True)
    found.add_argument("--root", required=True)
    found.set_defaults(run=locate)
    adding = commands.add_parser("add")
    adding.add_argument("dir")
    adding.add_argument("--workspace", required=True)
    adding.add_argument("--settings", default=str(SETTINGS))
    adding.add_argument("--dry-run", action="store_true")
    adding.set_defaults(run=add)
    checking = commands.add_parser("check")
    checking.add_argument("dir")
    checking.add_argument("--workspace")
    checking.add_argument("--settings", default=str(SETTINGS))
    checking.set_defaults(run=check)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
