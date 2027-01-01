#!/usr/bin/env python3
"""Args:
    info, pull --quiet IMAGE or image inspect IMAGE. It answers only while
    dockerd runs, and pulls from the hosts the real registries use.
"""

import subprocess
import sys
from pathlib import Path

HOSTS = {"ghcr.io": ["pkg-containers.githubusercontent.com"], "registry-1.docker.io": ["auth.docker.io", "production.cloudfront.docker.com"]}
STATE = Path.home() / "docker"

if not (STATE / "service").is_file():
    sys.exit("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?")
words = sys.argv[1:]
store = STATE / "images"
if words[0] == "pull":
    image = words[-1]
    host, _, path = image.partition("/") if image.startswith("ghcr.io/") else ("registry-1.docker.io", "", image)
    for asked in (host, *HOSTS[host]):
        subprocess.run(["curl", "-fsS", f"https://{asked}/{path}"], capture_output=True, check=True)
    store.mkdir(exist_ok=True)
    (store / image.replace("/", "_")).touch()
elif words[:2] == ["image", "inspect"]:
    sys.exit(not all((store / image.replace("/", "_")).is_file() for image in words[2:]))
