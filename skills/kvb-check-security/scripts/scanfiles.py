"""Which files a change touches, where medusa reads them and which of them its rules take up."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from scanbase import LITERALS, digest, git, imported

SKIPPED = (".mjs", ".cjs")
ALIAS = ".js"
NAME_MAX = 255
NEUTRAL = "kvb-scan"
MUTES = re.compile(r"(^|/)\.?(bandit|eslint|gitleaks|golangci|hadolint|htmlhint|kube-linter|luacheck|markdownlint|perlcritic|phpstan|rubocop|semgrep|shellcheck|solhint|sqlfluff|stylelint|swiftlint|tflint|trivy|yamllint)[^/]*$")
RULES = {
    "core/parallel.py": {
        "FILE_SCANNERS": dict, "special_exact_names": set, "special_prefixes": tuple, "env_suffix": str,
        "ai_context_dir_names": set, "MAX_SCAN_FILE_SIZE": int,
    },
    "scanners/base.py": {"MAX_RULE_SCAN_LINES": int},
    "config.py": {"exclude_paths": list, "exclude_files": list},
}
WILD = re.compile(r"[*?\[]")


class Rules(NamedTuple):
    extensions: frozenset
    names: frozenset
    prefixes: tuple
    suffix: str
    folders: frozenset
    file_limit: int
    line_limit: int
    paths: tuple
    files: tuple


def changed(root: Path, base: str, exclude: list[str]) -> list[str]:
    """Args:
        exclude: fnmatch globs; a repository path matching one is left out.

    Returns:
        every path that differs from base, a moved file at its old and at its
        new one, which rename detection would hide, and the untracked ones.
    """
    listed = git(root, "diff", "--no-renames", "-z", "--name-only", base, "--")
    listed += git(root, "ls-files", "-z", "--others", "--exclude-standard")
    return sorted({p for p in listed.split("\0") if p and not any(fnmatchcase(p, glob) for glob in exclude)})


def alike(old: str, new: str, exclude: list[str]) -> bool:
    """Returns:
        whether an accept may follow a rename: the same file name, the same
        top folder and the same result under exclude.
    """
    before, after = PurePosixPath(old), PurePosixPath(new)
    excluded = [any(fnmatchcase(path, glob) for glob in exclude) for path in (old, new)]
    return before.name == after.name and before.parts[0] == after.parts[0] and excluded[0] == excluded[1]


def raw_blob(path: Path) -> str:
    """Returns:
        the SHA-1 blob id of the file's bytes as they lie on disk, without the
        clean, ident or eol filters `git hash-object` would apply.
    """
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def renamed(root: Path, base: str, exclude: list[str]) -> dict[str, str]:
    """Args:
        exclude: fnmatch globs as changed() takes them.

    Returns:
        the new path of every exact rename `git diff -M <base>` detects that
        alike() admits, mapped to its old path: old and new a regular file of
        the same mode and the new file's raw_blob() the old file's blob id.
    """
    fields = iter(git(root, "diff", "-z", "--raw", "--no-abbrev", "-M", base, "--").split("\0"))
    moved = {}
    for head in fields:
        if not head.startswith(":"):
            continue
        old_mode, new_mode, old_blob, _, status = head[1:].split()
        paths = (next(fields), next(fields)) if status[0] in "RC" else (next(fields),)
        if status[0] == "R" and alike(paths[0], paths[1], exclude) and unchanged(root / paths[1], (old_mode, new_mode), old_blob):
            moved[paths[1]] = paths[0]
    return moved


def unchanged(target: Path, modes: tuple[str, str], old_blob: str) -> bool:
    """Returns:
        whether target is a regular file of the old regular file's mode whose
        raw_blob() is old_blob.
    """
    regular = modes[0] == modes[1] and modes[0].startswith("100")
    return regular and target.is_file() and not target.is_symlink() and raw_blob(target) == old_blob


def alias(name: str, taken: set[str]) -> str:
    """Returns:
        the tree path of name, whose suffix medusa skips: its file name with
        ALIAS appended, again while taken holds that path, or the sha1 of name
        treated the same way when that file name would pass NAME_MAX bytes.
    """
    folder = Path(name).parent
    for stem in (Path(name).name, digest(name)):
        scratch = stem + ALIAS
        while (folder / scratch).as_posix() in taken:
            scratch += ALIAS
        if len(os.fsencode(scratch)) <= NAME_MAX:
            break
    return (folder / scratch).as_posix()


def copy(root: Path, paths: list[str], tree: Path) -> dict[str, str]:
    """Returns:
        the tree path of every copied file mapped to its repository path. A
        symlink is left out, also one a parent folder is: its target may lie
        outside the repository, and even a copied link lets the scan read it.
    """
    names = {}
    top = root.resolve()
    taken = set(paths) | {parent.as_posix() for name in paths for parent in Path(name).parents}
    for name in paths:
        source = root / name
        if source.is_symlink() or not source.resolve().is_relative_to(top) or not source.is_file():
            continue
        scratch = name
        if Path(name).suffix.lower() in SKIPPED:
            scratch = alias(name, taken)
            taken.add(scratch)
        target = tree / scratch
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        names[scratch] = name
    return names


def located(name: str, tree: Path) -> str:
    path = Path(name)
    if not path.is_absolute():
        path = tree / path if (tree / path).exists() else tree.parent / path
    try:
        return path.resolve().relative_to(tree.resolve()).as_posix()
    except ValueError:
        return name


def rules(folder: Path | None) -> Rules | None:
    """Returns:
        medusa's RULES from its package folder, else None when one is missing.
    """
    read = imported("kvb_security_literals", LITERALS).assigned
    try:
        values = {name: value for file, names in RULES.items() for name, value in read(folder / file, names).items()}
    except (OSError, SyntaxError, ValueError, TypeError):
        return None
    strings = (*values["FILE_SCANNERS"], *values["special_exact_names"], *values["special_prefixes"],
               *values["ai_context_dir_names"], *values["exclude_paths"], *values["exclude_files"])
    if not all(isinstance(item, str) and item for item in strings):
        return None
    return Rules(
        frozenset(values["FILE_SCANNERS"]), frozenset(values["special_exact_names"]), values["special_prefixes"],
        values["env_suffix"], frozenset(values["ai_context_dir_names"]), values["MAX_SCAN_FILE_SIZE"],
        values["MAX_RULE_SCAN_LINES"], tuple(path.rstrip("/") for path in values["exclude_paths"]),
        tuple(values["exclude_files"]),
    )


def typed(path: PurePosixPath, found: Rules) -> bool:
    extension = os.path.splitext(path.name)[1].lower()
    return (
        extension in found.extensions or path.name in found.names or path.name.startswith(found.prefixes)
        or path.name.endswith(found.suffix)
        or (len(path.parts) == 2 and path.parts[0] in found.folders and extension == ".md")
    )


def path_dropped(name: str, found: Rules) -> bool:
    """Returns:
        whether a path exclusion of medusa drops this tree path: a part equal to
        or matching a path pattern, or a path pattern anywhere inside it, as
        medusa's find_scannable_files matches them.
    """
    return any(
        part == pattern or WILD.search(pattern) and fnmatchcase(part, pattern)
        for part in PurePosixPath(name).parts for pattern in found.paths
    ) or any(pattern in name or WILD.search(pattern) and fnmatchcase(name, f"*{pattern}*") for pattern in found.paths)


def file_dropped(path: PurePosixPath, found: Rules) -> bool:
    return any(fnmatchcase(path.name, pattern) for pattern in found.files)


def taken(name: str, found: Rules) -> bool:
    """Returns:
        whether medusa's find_scannable_files takes up a file of this tree path:
        a type it scans, and no exclusion that drops it.
    """
    path = PurePosixPath(name)
    return typed(path, found) and not path_dropped(name, found) and not file_dropped(path, found)


def neutral(scratch: str, name: str, found: Rules) -> str:
    """Args:
        scratch: the tree path of the file, name its repository path.

    Returns:
        the tree path medusa scans the file at. A file a path exclusion drops
        goes to NEUTRAL/<sha1 of name>/<its name>, or to NEUTRAL/<that
        sha1><its suffix> where medusa takes up only that; a file neither path
        makes taken, as one a file pattern drops, stays put. The settings of a
        linter always go to the last, where no linter obeys them.
    """
    path, key = PurePosixPath(scratch), digest(name)
    bare = f"{NEUTRAL}/{key}{path.suffix}"
    if MUTES.search(scratch):
        return bare
    if not path_dropped(scratch, found) or file_dropped(path, found):
        return scratch
    return next((candidate for candidate in (f"{NEUTRAL}/{key}/{path.name}", bare) if taken(candidate, found)), scratch)


def relocated(names: dict[str, str], tree: Path, found: Rules) -> dict[str, str]:
    """Args:
        names: copy() of the change, tree path to repository path.
        tree: the temporary tree medusa scans.
        found: medusa's rules.

    Returns:
        names after each file moved in tree to its neutral() path.
    """
    moved = {}
    for scratch, name in names.items():
        target = neutral(scratch, name, found)
        if target != scratch:
            (tree / target).parent.mkdir(parents=True, exist_ok=True)
            (tree / scratch).rename(tree / target)
        moved[target] = name
    return moved


def sized(tree: Path) -> dict[str, tuple[int, int, int]]:
    """Returns:
        of every file in the tree by its tree path: its bytes, its LF bytes
        plus one as medusa's `lines_scanned` counts them, and its lines with
        CR, CRLF and LF as breaks, as medusa's scanners read them in text mode.
    """
    sizes = {}
    for path in sorted(p for p in tree.rglob("*") if p.is_file()):
        data = path.read_bytes()
        breaks = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").count(b"\n")
        sizes[path.relative_to(tree).as_posix()] = (len(data), data.count(b"\n") + 1, breaks + 1)
    return sizes


def oversized(sizes: dict[str, tuple[int, int, int]], found: Rules) -> str | None:
    """Returns:
        the first file over medusa's file or line limit with the limit it breaks, else None.
    """
    for name, (size, _, lines) in sizes.items():
        if size > found.file_limit:
            return f"{name} has {size} bytes, over medusa's {found.file_limit} byte file limit"
        if lines > found.line_limit:
            return f"{name} has {lines} lines, over medusa's {found.line_limit} line regex limit"
    return None
