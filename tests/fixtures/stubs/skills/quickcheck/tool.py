#!/usr/bin/env python3
import fcntl
import json
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path


def hits(paths, tool, *more):
    signs = (f"fault-{tool}", *more)
    return [
        (path, number) for path in paths if Path(path).is_file()
        for number, line in enumerate(Path(path).read_bytes().decode("utf-8").split("\n"), 1) if any(sign in line for sign in signs)
    ]


def ruff(args):
    found = hits(args[args.index("--") + 1:], "ruff")
    rows = [{"filename": str(Path(path).resolve()), "code": "F401", "message": "unused", "fix": {"applicability": "safe"}, "location": {"row": row}} for path, row in found]
    return {"stdout": json.dumps(rows), "code": bool(found)}


def shellcheck(args):
    found = hits(args[args.index("--") + 1:], "shellcheck", "\r")
    return {"stdout": json.dumps({"comments": [{"file": path, "line": row, "code": 2086, "message": "quote it"} for path, row in found]}), "code": bool(found)}


def markdownlint(args):
    found = hits([arg for arg in args if arg.endswith(".md")], "markdownlint")
    return {"stderr": "".join(f"{path}:{row}:1 error MD018/no-missing-space-atx No space after hash\n" for path, row in found), "code": bool(found)}


def jscpd(args):
    root, output = Path(args[-1]), Path(args[args.index("--output") + 1])
    most = int(args[args.index("--max-lines") + 1]) if "--max-lines" in args else 1000
    found = hits([str(path) for path in root.rglob("*.py") if len(path.read_text(encoding="utf-8").splitlines()) <= most], "jscpd")
    rows = [{"tokens": 60, "firstFile": {"name": str(root / "app/base.py"), "start": 1, "end": 1}, "secondFile": {"name": path, "start": row, "end": row}} for path, row in found]
    output.mkdir()
    (output / "jscpd-report.json").write_text(json.dumps({"duplicates": rows}), encoding="utf-8")
    return {}


def quality(_):
    listed = subprocess.run(["git", "grep", "--cached", "-n", "fault-[q]uality"], capture_output=True, text=True, check=False).stdout.splitlines()
    found = [row.split(":")[:2] for row in listed]
    rows = [{"rule": "clean.complexity", "severity": "medium", "summary": "too complex", "path": path, "line": int(row)} for path, row in found]
    return {"stdout": json.dumps({"findings": rows, "unchecked": [], "parse_incomplete": [], "notes": []}), "code": bool(found)}


def tell(path):
    links = sorted(str(link) for link in Path().rglob("*") if link.is_symlink())
    row = {"env": dict(os.environ), "home": os.listdir(os.environ["HOME"]), "bytes": resource.getrlimit(resource.RLIMIT_DATA)[0], "links": links}
    Path(path).write_text(json.dumps(row), encoding="utf-8")


def lead(program):
    child = subprocess.Popen([program], start_new_session=True)
    signal.signal(signal.SIGTERM, lambda *_: child.kill())
    child.wait()


def hold(until_killed):
    signal.signal(signal.SIGTERM, signal.SIG_IGN if until_killed else signal.SIG_DFL)
    with Path(f"{sys.argv[0]}.lock").open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        Path(f"{sys.argv[0]}.held").touch()
        time.sleep(60)


def append(path):
    with Path(path).open("a", encoding="utf-8") as file:
        file.write("more")


def say(text):
    sys.stdout.write(text.replace("{last}", os.path.realpath(sys.argv[-1])))


TOOLS = {"ruff": ruff, "shellcheck": shellcheck, "markdownlint-cli2": markdownlint, "jscpd": jscpd, "quality": quality}
DOES = {"tell": tell, "lead": lead, "hold": hold, "append": append, "stdout": say, "stderr": sys.stderr.write, "code": sys.exit}

if __name__ == "__main__":
    beside = Path(f"{sys.argv[0]}.answer")
    answer = json.loads(beside.read_text(encoding="utf-8")) if beside.exists() else TOOLS[Path(sys.argv[0]).name](sys.argv[1:])
    tell(f"{sys.argv[0]}.seen")
    if "TMPDIR" in os.environ:
        Path(os.environ["TMPDIR"], "left").touch()
    for deed, value in answer.items():
        DOES[deed](value)
