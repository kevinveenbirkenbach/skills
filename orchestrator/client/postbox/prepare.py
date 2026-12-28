#!/usr/bin/env python3
"""
Args:
    --server URL: the Nextcloud, 29 or newer, as https://cloud.example.
    --folder DIR: a new folder for the keys, below a path that the settings of
        Claude Code hide from every agent, by denyRead of the sandbox and by
        a Read rule of permissions.deny.
    --name NAME: the new folder on the server.
    --source URL, --sha256 HEX: the archive of dosentelefon and its checksum.

Returns:
    0 the postbox works and each link was proven, 1 it was not set up and
    what it made is gone again or named, 2 usage error. The operator runs it once, by
    a row: it shows an address to sign in at with the account the postbox
    belongs to, best one of its own with a small quota.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import io
import json
import math
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sandbox_paths
from postbox import box, nextcloud

DENIED = ("sandbox", "filesystem", "denyRead")
RULES = ("permissions", "deny")
FIXED = re.compile(r"\s*Read(?:\((?://|~/).*\))?\s*")
REQUIREMENTS = Path(__file__).with_name("requirements.txt")
SERVER = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._/-]*[A-Za-z0-9])?")
NAME = re.compile(r"[a-z0-9-]{1,40}")
YEARS = 2 * 365 * 86400
MOST = 8 << 20
HOST = """role = "host"
folder = "host"
key_file = "host.key"

[carriers.cloud]
kind = "postbox"
address = {address}
user = {user}
password_file = "cloud.password"
"""
ROLES = """number = 1

[roles.host]
key = "{key}"
carriers = ["cloud"]
may_write_to = []
ends = {ends}
"""


def settings() -> list[tuple[dict, Path]]:
    """Returns:
        Each settings file of this host and of its user, with the folder its
        relative paths start from; one of a project counts for that project
        alone.

    Raises:
        sandbox_paths.Unreadable: as sandbox_paths.settings_data().
    """
    read = [(sandbox_paths.settings_data(file), scope) for file, scope in sandbox_paths.settings_files(Path.home()) if scope == sandbox_paths.MANAGED or file.parent == scope]
    return [(data, scope) for data, scope in read if isinstance(data, dict)]


def reopens(sandbox: dict) -> bool:
    """Returns:
        Whether the settings let a command out of the sandbox or open a path
        again that denyRead closes.
    """
    files = sandbox.get("filesystem")
    return bool(sandbox.get("excludedCommands")) or bool(isinstance(files, dict) and files.get("allowRead"))


def agreed(found: list[dict], key: str, wanted: bool) -> bool:
    """Returns:
        Whether one of the settings sets key to wanted and none to another
        value; a key that nobody sets is not agreed.
    """
    said = [sandbox[key] for sandbox in found if key in sandbox]
    return bool(said) and all(value is wanted for value in said)


def closed(found: list[dict]) -> bool:
    """Returns:
        Whether the settings turn the sandbox on, stop a session where it
        cannot start, let no command out of it and open nothing again.
    """
    return agreed(found, "enabled", True) and agreed(found, "failIfUnavailable", True) and agreed(found, "allowUnsandboxedCommands", False) and not any(map(reopens, found))


def covered(folder: Path, entries: list[tuple[str, Path]]) -> bool:
    """Returns:
        Whether an entry without a pattern names what lies beside folder, and
        so folder too.
    """
    roots = [root for entry, scope in entries if not sandbox_paths.GLOB.search(entry) for root in sandbox_paths.resolved(entry, scope)]
    return sandbox_paths.denied(str(folder.parent.resolve()), roots)


def hidden(folder: Path) -> bool:
    """Returns:
        Whether the agents can read folder neither by a command, which the
        closed sandbox and its denyRead stop, nor by their Read tool, which
        runs outside the sandbox and heeds only a Read rule of
        permissions.deny; a relative rule moves with the folder of the
        session and so proves nothing.
    """
    try:
        found = settings()
        commands = [(entry, scope) for data, scope in found for entry in sandbox_paths.strings_at(data, DENIED)]
        tools = [(entry.removesuffix("/**"), scope) for data, scope in found for entry in sandbox_paths.rule_paths(list(filter(FIXED.fullmatch, sandbox_paths.strings_at(data, RULES))), scope, [])]
        return closed([data["sandbox"] for data, _ in found if isinstance(data.get("sandbox"), dict)]) and covered(folder, commands) and covered(folder, tools)
    except sandbox_paths.Unreadable:
        return False


def program(folder: Path, source: str, digest: str) -> None:
    """Puts the checked program and the libraries it needs into folder.

    Raises:
        nextcloud.Refused: the archive is another one than the pinned.
    """
    with urllib.request.urlopen(source, timeout=nextcloud.SECONDS) as answer:
        data = answer.read(MOST)
    if hashlib.sha256(data).hexdigest() != digest:
        raise nextcloud.Refused(f"{source} is not the archive the row names")
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(folder / "archive", filter="data")
    top, = (folder / "archive").iterdir()
    top.rename(folder / "program")
    subprocess.run([sys.executable, "-I", "-m", "venv", str(folder / "venv")], check=True)
    subprocess.run([str(folder / "venv" / "bin" / "python"), "-I", "-m", "pip", "install", "--quiet", "--require-hashes", "--only-binary=:all:", "-r", str(REQUIREMENTS)], check=True)


def run(held: box.Box, *words: str) -> str:
    done = held.run(list(words), "", box.SECONDS, {})
    if done.code != box.DONE:
        raise nextcloud.Refused(done.trouble)
    return done.out.strip()


def keyed(held: box.Box, place: dict[str, str], login: str, source: str) -> None:
    """Makes the keys, the first list and the settings, and starts the postbox."""
    folder, (user, _, password) = held.folder, login.partition(":")
    owner, key = run(held, "keys", "new", str(held.owner)), run(held, "keys", "new", str(folder / "host.key"))
    box.replaced(folder / "cloud.password", password)
    box.replaced(held.settings, HOST.format(address=json.dumps(place["address"]), user=json.dumps(user)))
    box.replaced(folder / "roles.toml", ROLES.format(key=key, ends=time.strftime("%Y-%m-%d", time.gmtime(time.time() + YEARS))))
    run(held, "list", "sign", str(folder / "roles.toml"), "--key", str(held.owner), "--out", str(folder / "roles.list"))
    run(held, "setup", "--settings", str(held.settings), str(folder / "roles.list"), "--owner", owner)
    box.replaced(folder / "facts.json", json.dumps({"owner": owner, "adds": place["adds"], "reads": place["reads"], "source": source}))
    (folder / "orders").mkdir(mode=0o700)


def shown(address: str) -> None:
    print(f"Open this address, sign in with the account of the postbox and agree:\n{address}", flush=True)
    if browser := shutil.which("xdg-open"):
        subprocess.run([browser, address], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def made(args: argparse.Namespace) -> None:
    """Args:
        args: folder gets everything at once at the end; a step that fails
            takes back the ones before it, here and on the server.
    """
    args.folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.ExitStack() as undo:
        staged = Path(tempfile.mkdtemp(prefix=f".{args.folder.name}.", dir=args.folder.parent))
        undo.callback(shutil.rmtree, staged, ignore_errors=True)
        program(staged, args.source, args.sha256)
        login = ":".join(nextcloud.granted(args.server, shown))
        undo.callback(nextcloud.signed_out, args.server, login)
        place = nextcloud.made(args.server, login, args.name)
        undo.callback(nextcloud.removed, place["address"], login)
        keyed(box.Box(staged, math.inf), place, login, f"{args.source}#sha256={args.sha256}")
        staged.rename(args.folder)
        undo.callback(shutil.rmtree, args.folder, ignore_errors=True)
        undo.callback(box.POINTER.unlink, missing_ok=True)
        box.replaced(box.POINTER, json.dumps({"folder": str(args.folder)}))
        undo.pop_all()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--server", required=True)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args(argv)
    if not SERVER.fullmatch(args.server) or not NAME.fullmatch(args.name) or not args.source.startswith("https://"):
        parser.error("--server and --source need https://, --name only a-z, 0-9 and -")
    if not args.folder.is_absolute() or not hidden(args.folder):
        parser.error("--folder must lie below a path that sandbox.filesystem.denyRead and a Read(<path>/**) rule of permissions.deny in the Claude Code settings both name, with sandbox.enabled and failIfUnavailable true, allowUnsandboxedCommands false and neither allowRead nor excludedCommands, or an agent could read the keys")
    if args.folder.exists() or box.POINTER.exists():
        parser.error(f"this host has a postbox already; see {box.POINTER}")
    signal.signal(signal.SIGTERM, lambda number, _: sys.exit(128 + number))
    try:
        made(args)
    except (nextcloud.Refused, OSError, ValueError, LookupError, TypeError, AttributeError, http.client.HTTPException, subprocess.CalledProcessError, tarfile.TarError) as error:
        print(f"postbox: not set up: {error}", file=sys.stderr)
        return 1
    print("postbox: ready; both links were proven, the timer of the hub does the rest")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
