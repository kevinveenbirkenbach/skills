"""Tell whether a folder stays where it is, whatever other users do."""

from __future__ import annotations

import grp
import os
import pwd
import stat
from pathlib import Path

NOBODY = 65534


def mapped() -> bool:
    """Returns:
        Whether this is a user namespace, which shows root and every
        user it does not map as NOBODY.
    """
    try:
        return Path("/proc/self/uid_map").read_text(encoding="ascii").split() != ["0", "0", "4294967295"]
    except OSError:
        return False


def listed(place: Path) -> bool:
    """Returns:
        Whether place has an access list, whose users the group bits of its
        mode stand for too.
    """
    try:
        return "system.posix_acl_access" in os.listxattr(place)
    except (AttributeError, OSError):
        return False


def names_in(gid: int) -> set[str]:
    """Returns:
        Everybody the system lists in the group, as a member or with it as
        the main group; nobody for a group without a name.
    """
    groups = [group for group in grp.getgrall() if group.gr_gid == gid]
    main = {entry.pw_name for entry in pwd.getpwall() if entry.pw_gid == gid}
    return main.union(*(group.gr_mem for group in groups)) if groups else set()


def alone(gid: int) -> bool:
    """Returns:
        Whether the system lists the user in the group and nobody else. The
        root of a user namespace cannot know that.
    """
    user = os.getuid()
    names = names_in(gid)
    own = {entry.pw_name for entry in pwd.getpwall() if entry.pw_uid == user}
    return bool(names) and names <= own and not (user == 0 and mapped())


def closed(folder: Path) -> bool:
    """Args:
        folder: an absolute path without links; it need not exist itself.

    Returns:
        False when a user other than root can put a folder of their own in
        its place: a folder above it is theirs, or they can enter and write
        it, also below one they cannot enter, as a mount has another way in.
        The folder of a user the namespace does not map passes, as nothing
        tells that user from root.
    """
    owners = {0, os.getuid(), NOBODY if mapped() else 0}
    for place in folder.parents:
        found = place.lstat()
        others = found.st_mode & (0o007 if alone(found.st_gid) and not listed(place) else 0o077)
        if found.st_uid not in owners:
            return False
        if others & 0o011 and others & 0o022 and not found.st_mode & stat.S_ISVTX:
            return False
    return True
