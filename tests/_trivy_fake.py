from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
FOUND = {"Results": [{"Vulnerabilities": [{"VulnerabilityID": "CVE-1"}]}]}


def note(*words: object) -> None:
    with (HERE / "trivy.log").open("a", encoding="utf-8") as log:
        log.write(json.dumps(words) + "\n")


def stamp(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.123456789Z", time.gmtime(at))


def fetch(cache: Path) -> None:
    (cache / "db").mkdir(parents=True, exist_ok=True)
    now = time.time()
    (cache / "db" / "trivy.db").write_text("db", encoding="utf-8")
    (cache / "db" / "metadata.json").write_text(json.dumps({"NextUpdate": stamp(now + 86400), "DownloadedAt": stamp(now - 1)}), encoding="utf-8")
    note("download", str(cache))


def download(cache: Path) -> int:
    note("image", str(cache), "SESSION_KEY" in os.environ)
    if (HERE / "offline").exists():
        (cache / "db").mkdir(parents=True)
        (cache / "db" / "trivy.db").write_text("half", encoding="utf-8")
        return 1
    fetch(cache)
    return 0


def scan(tree: Path) -> int:
    cache = Path(os.environ["TRIVY_CACHE_DIR"] if "TRIVY_CACHE_DIR" in os.environ else os.environ["HOME"] + "/.cache/trivy")
    skips = "TRIVY_SKIP_DB_UPDATE" in os.environ
    if not (cache / "db" / "trivy.db").exists():
        if skips or (HERE / "offline").exists():
            note("blind", str(cache), skips)
            return 1
        fetch(cache)
    if (tree / "requirements.txt").exists():
        note("look", str(cache), skips)
        print(json.dumps(FOUND if (cache / "db" / "trivy.db").read_text(encoding="utf-8") else {}))
        return 0
    (cache / "fanal").mkdir(parents=True, exist_ok=True)
    note("scan", str(cache), skips, (cache / "fanal" / "seen").exists(), str((cache / "db").resolve()))
    (cache / "fanal" / "seen").write_text("seen", encoding="utf-8")
    print(json.dumps(FOUND))
    return 0


def main(args: list[str]) -> int:
    if (HERE / "hangs").exists() and (HERE / "hangs").read_text(encoding="utf-8") == args[0]:
        (HERE / "trivy.pid").write_text(str(os.getpid()), encoding="utf-8")
        time.sleep(60)
    if args == ["--version"]:
        print("Version: " + (HERE / "version.txt").read_text(encoding="utf-8").strip())
        return 0
    if args[0] == "image":
        return download(Path(args[args.index("--cache-dir") + 1]))
    return scan(Path(args[-1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
