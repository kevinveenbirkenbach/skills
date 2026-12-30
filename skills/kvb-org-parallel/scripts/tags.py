from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

RANK = {"path": 2, "area": 1, "repo": 0}
FILE_KINDS = {"path", "area"}


def tags_of(value: str) -> list[tuple[str, str]]:
    words = re.split(r"[\s,]+", value.strip().removeprefix("[").removesuffix("]"))
    pairs = (word.strip("'\"").partition(":") for word in words)
    return [(kind, pattern) for kind, colon, pattern in pairs if kind in RANK and colon and pattern]


def glob_match(parts: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return any(glob_match(parts[at:], pattern[1:]) for at in range(len(parts) + 1))
    return bool(parts) and fnmatch.fnmatchcase(parts[0], pattern[0]) and glob_match(parts[1:], pattern[1:])


def file_hit(kind: str, pattern: str, path: str) -> bool:
    if kind == "path":
        return glob_match(PurePosixPath(path).parts, PurePosixPath(pattern).parts)
    return f"/{pattern.strip('/')}/" in f"/{PurePosixPath(path).parent.as_posix()}/"


def tag_hit(kind: str, pattern: str, repo: str, files: list[str]) -> bool:
    if kind == "repo":
        return fnmatch.fnmatchcase(repo, pattern)
    return any(file_hit(kind, pattern, path) for path in files)


def rank(tags: list[tuple[str, str]], repo: str, files: list[str]) -> int | None:
    """Returns:
        The RANK of the most specific of the tags that matches; None when a
        tagged kind matches nothing: no repo tag matches repo, or no area or
        path tag matches one of files.
    """
    kinds = {kind for kind, _ in tags}
    hits = {kind for kind, pattern in tags if tag_hit(kind, pattern, repo, files)}
    if ("repo" in kinds and "repo" not in hits) or (kinds & FILE_KINDS and not hits & FILE_KINDS):
        return None
    return max((RANK[kind] for kind in hits), default=0)
