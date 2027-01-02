from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).parent
FAILED = 22
MISUSED = 2


def note(*words: object) -> None:
    with (HERE / "trivy.log").open("a", encoding="utf-8") as log:
        log.write(json.dumps(words) + "\n")


def stamp(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.123456789Z", time.gmtime(at))


def read(name: str, missing: str) -> str:
    path = HERE / name
    return path.read_text(encoding="utf-8").strip() if path.exists() else missing


def layer(release: str) -> bytes:
    """Returns:
        The packed database of release, made once, so its digest stays.
    """
    path = HERE / f"layer-{release}.tgz"
    if not path.exists():
        metadata = json.dumps({"NextUpdate": stamp(time.time() + 86400), "DownloadedAt": "0001-01-01T00:00:00Z"})
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as archive:
            for name, text in json.loads(read("files.json", json.dumps({"trivy.db": f"db {release}", "metadata.json": metadata}))).items():
                member = tarfile.TarInfo(name)
                member.size = len(text)
                archive.addfile(member, io.BytesIO(text.encode()))
        path.write_bytes(packed.getvalue())
    return path.read_bytes()


def manifest(data: bytes) -> str:
    return json.dumps({"layers": [{"digest": f"sha256:{hashlib.sha256(data).hexdigest()}", "size": len(data)}]})


def piece(args: list[str], data: bytes, mode: str) -> int:
    first, last = map(int, args[args.index("--range") + 1].split("-"))
    part = data[first:last] if mode == "short" else data[first:last + 1]
    if mode == "wrong":
        part = bytes(len(part))
    Path(args[args.index("--output") + 1]).write_bytes(part)
    return 0


def behaviour(host: str) -> str:
    if (HERE / "offline").exists():
        return "down"
    modes = json.loads(read("servers.json", "{}"))
    return "".join(mode for name, mode in modes.items() if name == host)


def hang() -> None:
    if read("hangs", "") == "image":
        (HERE / "trivy.pid").write_text(str(os.getpid()), encoding="utf-8")
        time.sleep(60)


def served(host: str, path: str, args: list[str], mode: str) -> int:
    release = read("release.txt", "1")
    data = layer(f"{release}-other" if mode == "other" else release)
    if "/manifests/" in path:
        print(manifest(data))
        return 0
    note("download", host)
    if mode == "slow":
        time.sleep(60)
    return FAILED if mode == "broken" else piece(args, data, mode)


def main(args: list[str]) -> int:
    if args[0] != "-q" or "=https" not in args:
        return MISUSED
    host, _, path = args[-1].removeprefix("https://").partition("/")
    mode = behaviour(host)
    if "/manifests/" in path and host == "public.ecr.aws":
        note("image", host, "SESSION_KEY" in os.environ)
    hang()
    if mode == "down":
        return FAILED
    if "token" in path:
        print(json.dumps({"token": "anybody"}))
        return 0
    allowed = any(word.startswith("Authorization: Bearer ") for word in args)
    return FAILED if allowed == (host == "mirror.gcr.io") else served(host, path, args, mode)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
