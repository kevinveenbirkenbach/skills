"""How security.py starts medusa: with which variables, from which package, with which scanners."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path

KEPT = ("LANG", "LC_ALL", "PATH", "TMPDIR")
NETWORK = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"}
INSIDE = Path(__file__).resolve().parent / "inside"


def network(name: str) -> bool:
    return name.upper() in NETWORK


def surroundings(home: Path) -> dict[str, str]:
    """Returns:
        the environment medusa runs with: KEPT, the way to the network() and
        what holds MEDUSA_ in its name of this one, so no key of the session,
        home as HOME, and the place of the Python packages of the user, among
        which medusa may lie.
    """
    kept = {name: value for name, value in os.environ.items() if name in KEPT or network(name) or "MEDUSA_" in name}
    return {**kept, "HOME": str(home), "PYTHONUSERBASE": site.getuserbase()}


def looked_up(words: list[str]) -> list[str]:
    """Returns:
        the command behind `env` in words, its program looked up on PATH,
        empty when it names none or PATH holds none.
    """
    named = [word for word in words[1:] if not word.startswith("-") and "=" not in word]
    program = shutil.which(named[0]) if named else None
    return [program, *words[words.index(named[0]) + 1:]] if program else []


def interpreter(medusa: str) -> list[str] | None:
    """Returns:
        the interpreter command of the medusa script's shebang, its `env`
        program looked up on PATH, else None.
    """
    try:
        head = Path(medusa).resolve().read_bytes().split(b"\n", 1)[0].decode()
    except (OSError, UnicodeDecodeError):
        return None
    words = head[2:].split() if head.startswith("#!") else []
    if words and Path(words[0]).name == "env":
        words = looked_up(words)
    return words or None


def package(medusa: str, work: Path, env: dict[str, str]) -> Path | None:
    """Returns:
        the folder of the medusa package that medusa's own interpreter imports
        with medusa's environment, else None.
    """
    command = interpreter(medusa)
    if command is None:
        return None
    try:
        result = subprocess.run(
            [*command, str(INSIDE / "locate.py")], cwd=work, stdin=subprocess.DEVNULL, capture_output=True, check=False,
            env=env, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    folders = result.stdout.decode(errors="replace").splitlines() if result.returncode == 0 else []
    return Path(folders[0]) if folders and folders[0] else None


def readers(medusa: str, tree: Path, names: list[str], env: dict[str, str], deadline: int) -> dict[str, list[str]] | None:
    """Args:
        medusa: one whose package() is known.
        tree: the folder of the copied files.
        names: tree paths; medusa counts each as scanned, with a scanner or not.

    Returns:
        the scanners medusa has here by tree path, None for a medusa without a
        list of its scanners.

    Raises:
        ValueError: medusa does not answer.
    """
    try:
        result = subprocess.run(
            [*interpreter(medusa), str(INSIDE / "readers.py"), str(tree)], cwd=tree.parent, input=json.dumps(names), capture_output=True,
            text=True, check=True, env=env, timeout=deadline,
        )
        return json.loads(result.stdout.splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        raise ValueError(f"medusa does not name the scanners of a file: {type(error).__name__}") from None


def unread(names: dict[str, str], taken_up: dict[str, tuple[int, int, int]], read: dict[str, list[str]] | None) -> list[str]:
    """Args:
        names: tree path to repository path.
        taken_up: the files medusa takes up, by their tree path.
        read: what readers() returns for names.

    Returns:
        the repository paths medusa does not take up or has no scanner for.
    """
    if read is None:
        print("security: this medusa does not name its scanners, so a file without one counts as covered", file=sys.stderr)
    return sorted(name for scratch, name in names.items() if scratch not in taken_up or read is not None and not read[scratch])


def keyed(keys: dict[str, str], read: dict[str, list[str]] | None) -> dict[str, str]:
    """Returns:
        keys, each with the scanners that read its file, so a linter installed
        later reads the file again.
    """
    return {scratch: hashlib.sha256(json.dumps([key, read and read[scratch]]).encode()).hexdigest() for scratch, key in keys.items()}
