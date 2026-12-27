#!/usr/bin/env python3
"""Args:
    argv: a docker client call.

Environment:
    STUB_DOCKER_LOG: a file each call appends {argv, cwd, docker_host} to.

Returns:
    The fake rootless docker client of requirement 282's tests, which never
    opens a socket: `compose config` prints the checkout's compose.json with
    @CWD@ replaced by the working directory, or fails without it; `ps`
    prints ps.jsonl beside this file, nothing without it; `info` prints
    rootless security options; `logs` prints two lines; every other call
    exits 0.
"""

import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = os.environ.get("STUB_DOCKER_LOG")
docker_host = os.environ.get("DOCKER_HOST", "")
if log:
    with open(log, "a", encoding="utf-8") as out:
        out.write(json.dumps({"argv": args, "cwd": os.getcwd(), "docker_host": docker_host}) + "\n")
if args[:2] == ["compose", "config"]:
    config = Path("compose.json")
    if not config.is_file():
        print("no configuration file provided: not found", file=sys.stderr)
        sys.exit(1)
    print(config.read_text(encoding="utf-8").replace("@CWD@", os.getcwd()))
elif args[:1] == ["ps"]:
    listed = Path(__file__).with_name("ps.jsonl")
    print(listed.read_text(encoding="utf-8") if listed.is_file() else "")
elif args[:1] == ["logs"]:
    print("\x1b[32mready\x1b[0m\nlistening on 5432")
elif args[:1] == ["info"]:
    print(json.dumps(["name=seccomp,profile=builtin", "name=rootless", "name=cgroupns"]))
