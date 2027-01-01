#!/usr/bin/env python3
"""Args:
    the words of ansible-galaxy collection install. Each entry with an address
    comes from there; without --no-deps the server its settings name is asked
    for what the collections need, as the real program does. That server
    stands in ~/galaxy-server afterwards. The files of a collection come
    after its manifest; while ~/cut is there, the program is killed between
    the two with all that belongs to it.
"""

import argparse
import configparser
import json
import os
import re
import signal
import subprocess
from pathlib import Path

ENTRY = re.compile(r"  - name: (\S+)\n    source: (\S+)\.git\n    type: git\n    version: (\S+)\n")


def server() -> str:
    """Returns:
        The address of Galaxy: a variable goes before the file.
    """
    if "ANSIBLE_GALAXY_SERVER" in os.environ:
        return os.environ["ANSIBLE_GALAXY_SERVER"]
    settings = configparser.ConfigParser()
    settings.read_dict({"galaxy": {"server": "https://galaxy.ansible.com/"}})
    settings.read(os.environ["ANSIBLE_CONFIG"] if "ANSIBLE_CONFIG" in os.environ else Path.home() / ".ansible.cfg")
    return settings["galaxy"]["server"]


def loaded(address: str) -> bytes:
    return subprocess.run(["curl", "-fsS", address], capture_output=True, check=True).stdout


parser = argparse.ArgumentParser()
parser.add_argument("words", nargs=2)
parser.add_argument("--force", action="store_true")
parser.add_argument("--no-deps", action="store_true")
parser.add_argument("-r", type=Path)
parser.add_argument("-p", type=Path)
args = parser.parse_args()
(Path.home() / "galaxy-server").write_text(server(), encoding="utf-8")
if not args.no_deps:
    loaded(f"{server()}api/")
folders = []
for name, source, version in ENTRY.findall(args.r.read_text(encoding="utf-8")):
    folders.append(args.p.joinpath("ansible_collections", *name.split(".")))
    content = loaded(f"{source}/{version}").decode()
    folders[-1].mkdir(parents=True, exist_ok=True)
    (folders[-1] / "MANIFEST.json").write_text(json.dumps({"collection_info": {"version": content}}), encoding="utf-8")
if (Path.home() / "cut").exists():
    os.killpg(0, signal.SIGKILL)
for folder in folders:
    (folder / "plugins").mkdir(exist_ok=True)
