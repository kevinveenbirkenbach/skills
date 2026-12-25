from __future__ import annotations

import fnmatch
import glob
import os
import posixpath
import re

KINDS = ("directory", "worktree", "repo", "global")
EXACT = "directory"
CHECKOUT = "worktree"
DEFAULT = "repo"
EVERYWHERE = "global"
MARK = ":"
SEPARATOR = "/"
NAMELESS = ("", ".", "..")
CLONES = (".state", ".worktrees")
GIT = ".git"
ANYWHERE = "*"
NUL = "\0"
ESCAPED = re.compile(r"\[([*?[])\]")
WILD = re.compile(r"[*?[]")


def kind_of(scope: str) -> str:
    """Returns:
        The kind of a typed scope, <kind>:<path> with a kind of KINDS
        (requirement 261); "" for the glob form every rule signed before it
        carries.
    """
    kind, mark, _ = scope.partition(MARK)
    return kind if mark and kind in KINDS else ""


def path_of(scope: str) -> str:
    return scope.partition(MARK)[2]


def parts_of(path: str) -> list[str]:
    return [part for part in path.split(SEPARATOR) if part]


def typed(kind: str, path: str) -> str:
    return f"{kind}{MARK}{'' if kind == EVERYWHERE else path}"


def problem(scope: object) -> str | None:
    """Returns:
        Why a typed scope is malformed, None for a well-formed one and for
        any scope of the glob form: global names no path, every other kind
        an absolute path without an empty, . or .. part.
    """
    if not isinstance(scope, str):
        return "the scope is no text"
    kind = kind_of(scope)
    if not kind:
        return None
    path = path_of(scope)
    if kind == EVERYWHERE:
        return None if not path else f"a {EVERYWHERE} scope names no path"
    if path == SEPARATOR:
        return None
    head, *rest = path.split(SEPARATOR)
    if head or not rest or any(part in NAMELESS for part in rest):
        return f"a {kind} scope names an absolute path without an empty, . or .. part"
    return None


def scope_problem(scope: object, kinds: object) -> str | None:
    """Returns:
        problem() of the scope, or why its typed form does not fit the
        kinds, as only an ask rule takes one; None for a fitting one.
    """
    typed_scope = isinstance(scope, str) and kind_of(scope) != ""
    return problem(scope) or ("only an ask rule takes a typed scope" if typed_scope and kinds != ["ask"] else None)


def resolved(cwd: object) -> str | None:
    """Returns:
        The real path of an absolute directory, each link and .. resolved as
        the file system holds them now; None for any other value.
    """
    if not isinstance(cwd, str) or not cwd.startswith(SEPARATOR):
        return None
    try:
        return os.path.realpath(cwd)
    except (OSError, ValueError):
        return None


def allows(scope: str, cwd: object) -> bool:
    """Args:
        scope: a rule's scope. A typed one is matched against the real path
            of cwd part by part, so a wildcard never crosses a slash: the
            directory alone for directory, it and every directory below it
            for worktree and repo, every directory for global. A scope of
            the glob form must match both cwd as written and its real path,
            so it never reaches further than it did before 261. The file
            system is asked only where the answer depends on it: the hub
            holds every rule against its last 200 asks.
        cwd: the working directory of the ask; nothing but an absolute path
            matches.
    """
    if not isinstance(cwd, str) or not cwd.startswith(SEPARATOR) or NUL in cwd or problem(scope):
        return False
    kind = kind_of(scope)
    if scope == ANYWHERE or kind == EVERYWHERE:
        return True
    if not kind and not fnmatch.fnmatchcase(cwd, scope):
        return False
    real = resolved(cwd)
    if real is None:
        return False
    if not kind:
        return fnmatch.fnmatchcase(real, scope)
    wanted, held = parts_of(path_of(scope)), parts_of(real)
    if len(held) < len(wanted) or (kind == EXACT and len(held) != len(wanted)):
        return False
    return all(fnmatch.fnmatchcase(part, pattern) for part, pattern in zip(held, wanted))


def convention(cwd: str) -> tuple[str, str]:
    """Returns:
        For a directory inside a clone folder of CLONES that sits below the
        top level, .state/<clone> or .worktrees/<checkout>, the folder that
        holds the clone folder and the checkout; ("", "") for any other.
    """
    parts = cwd.split(SEPARATOR)
    at = next((index for index, part in enumerate(parts) if index > 1 and index + 1 < len(parts) and part in CLONES), -1)
    return ("", "") if at < 0 else (SEPARATOR.join(parts[:at]), SEPARATOR.join(parts[:at + 2]))


def repo_root(cwd: object) -> str:
    """Returns:
        The repository that holds the ask's checkout as the hook that raises
        the ask sees it: convention()'s folder when both it and the checkout
        hold a .git entry; "" otherwise, also for a path the hook cannot read.
    """
    if not isinstance(cwd, str) or not cwd.startswith(SEPARATOR):
        return ""
    repo, checkout = convention(posixpath.normpath(cwd))
    try:
        held = bool(repo) and os.path.lexists(posixpath.join(repo, GIT)) and os.path.lexists(posixpath.join(checkout, GIT))
    except (OSError, ValueError):
        return ""
    return repo if held else ""


def repo_field(payload: dict) -> dict:
    """Args:
        payload: an ask as the hook posts it; its repo, the hook's
            repo_root(), is popped.

    Returns:
        {"repo": ...} for the ask record when that names convention()'s
        folder of the ask's cwd, the only repository roots() widens to; {}
        otherwise, so the record keeps no text the cwd does not hold.
    """
    repo, cwd = payload.pop("repo", None), payload.get("cwd")
    known = isinstance(cwd, str) and cwd.startswith(SEPARATOR) and bool(repo) and convention(posixpath.normpath(cwd))[0] == repo
    return {"repo": repo} if known else {}


def roots(cwd: object, repo: object) -> list[dict]:
    """Args:
        cwd: the ask's directory.
        repo: repo_root() as the hook reported it with the ask; the
            repository scopes reach beyond cwd only when it names
            convention()'s folder of cwd.

    Returns:
        {"kind", "scope"} per kind of KINDS with a well-formed scope, in that
        order: directory cwd, worktree its checkout, repo its repository,
        each glob-escaped, so no character of a folder name acts as a
        wildcard; worktree and repo are cwd itself without the reported
        repository; global always.
    """
    directory = posixpath.normpath(cwd) if isinstance(cwd, str) and cwd.startswith(SEPARATOR) else ""
    held, checkout = convention(directory) if directory else ("", "")
    known = bool(held) and held == repo
    paths = {EXACT: directory, CHECKOUT: checkout if known else directory, DEFAULT: held if known else directory, EVERYWHERE: ""}
    scopes = [typed(kind, glob.escape(paths[kind])) for kind in KINDS]
    return [{"kind": kind, "scope": scope} for kind, scope in zip(KINDS, scopes, strict=True) if (kind == EVERYWHERE or directory) and problem(scope) is None]


def literal(path: str) -> str | None:
    """Returns:
        The path a glob-escaped path names, None when it holds a wildcard.
    """
    plain = ESCAPED.sub(r"\1", path)
    return plain if glob.escape(plain) == path else None


def described(scope: str) -> str:
    """Returns:
        Where a rule of the scope applies, in words with the full path: the
        sentence of the dialog and of a rule request card.
    """
    kind, path = kind_of(scope), path_of(scope)
    if not kind:
        return f"in every directory matching {scope}"
    if kind == EVERYWHERE:
        return "in every directory"
    named = literal(path)
    folder = f"in {named}" if named is not None else f"in every folder matching {path}"
    return f"{folder} only" if kind == EXACT else f"{folder} and every folder below"


def renewed(scope: str) -> str:
    """Returns:
        The typed scope that means what a scope of the glob form meant, for
        signing the rule anew: global for *, directory for one absolute path
        without a wildcard; "" for any other scope.
    """
    if scope == ANYWHERE:
        return typed(EVERYWHERE, "")
    found = typed(EXACT, scope)
    return found if not kind_of(scope) and not WILD.search(scope) and problem(found) is None else ""
