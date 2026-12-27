from __future__ import annotations

from fnmatch import fnmatchcase

NAME_BYTES = 255
SENSITIVE = (
    "*.kdb", "*.kdbx", "*.key", "*.pem", "*.p12", "*.pfx", "*.jks", "*.ppk", "*.gpg", ".env*", "*.env",
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", ".ssh", ".gnupg", ".netrc", ".git-credentials",
    "*passw*", "*keepass*", "*credential*", "*secret*", "*token*", "*apikey*", "*api-key*", "*api_key*", "*zugangsdaten*",
)


class Refused(Exception):
    pass


class Changed(Refused):
    pass


def unsafe(name: str) -> bool:
    return name in ("", ".", "..") or not name.isprintable() or "/" in name or "\\" in name or len(name.encode()) > NAME_BYTES


def sensitive(name: str) -> bool:
    return any(fnmatchcase(name.casefold(), pattern) for pattern in SENSITIVE)


def parts(path: str) -> tuple[str, ...]:
    """Args:
        path: a path below the account or the mirror, without a leading slash.

    Returns:
        Its names, none of which leaves the folder above it.
    """
    names = tuple(path.split("/"))
    if any(unsafe(name) for name in names):
        raise Refused("a path has an empty, relative or unprintable part")
    return names


def ordinary(path: str) -> tuple[str, ...]:
    """Returns:
        The names of a path in which nothing looks like a credential.
    """
    names = parts(path)
    if any(sensitive(name) for name in names):
        raise Refused("the path looks like a credential")
    return names
