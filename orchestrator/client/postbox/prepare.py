#!/usr/bin/env python3
"""
Args:
    --server URL: the Nextcloud, 29 or newer, as https://cloud.example.
    --folder DIR: a new folder for the keys, below a path that denyRead of
        ~/.claude/settings.json hides from every agent.
    --name NAME: the new folder on the server.
    --source URL, --sha256 HEX: the archive of dosentelefon and its checksum.

Returns:
    0 the postbox works and each link was proven, 1 it was not set up and
    this host stays as it was, 2 usage error. The operator runs it once, by
    a row: it shows an address to sign in at with the account the postbox
    belongs to, best one of its own with a small quota.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from postbox import box, nextcloud

SETTINGS = Path.home() / ".claude" / "settings.json"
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


def hidden(folder: Path) -> bool:
    """Returns:
        Whether an entry of denyRead keeps the agents from reading what
        lies beside folder, and so folder too.
    """
    try:
        entries = json.loads(SETTINGS.read_text(encoding="utf-8"))["sandbox"]["filesystem"]["denyRead"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return any(folder.parent.resolve().is_relative_to(Path(entry).expanduser().resolve()) for entry in entries)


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
    subprocess.run([sys.executable, "-m", "venv", str(folder / "venv")], check=True)
    subprocess.run([str(folder / "venv" / "bin" / "pip"), "install", "--quiet", "--require-hashes", "--only-binary=:all:", "-r", str(REQUIREMENTS)], check=True)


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
    """Builds everything in a folder beside its place and moves it there at the end."""
    staged = args.folder.with_name(f"{args.folder.name}.new")
    shutil.rmtree(staged, ignore_errors=True)
    staged.mkdir(mode=0o700, parents=True)
    try:
        program(staged, args.source, args.sha256)
        login = ":".join(nextcloud.granted(args.server, shown))
        keyed(box.Box(staged, math.inf), nextcloud.made(args.server, login, args.name), login, f"{args.source}#sha256={args.sha256}")
        staged.rename(args.folder)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    box.replaced(box.POINTER, json.dumps({"folder": str(args.folder)}))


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
        parser.error(f"--folder must lie below a path in denyRead of {SETTINGS}, or an agent could read the keys")
    if args.folder.exists() or box.POINTER.exists():
        parser.error(f"this host has a postbox already; see {box.POINTER}")
    try:
        made(args)
    except (nextcloud.Refused, OSError, ValueError, LookupError, TypeError, AttributeError, http.client.HTTPException, subprocess.CalledProcessError, tarfile.TarError) as error:
        print(f"postbox: not set up: {error}", file=sys.stderr)
        return 1
    print("postbox: ready; both links were proven, the timer of the hub does the rest")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
