#!/usr/bin/env python3
"""Stand in for `gh api` on a cloud machine: pull requests and comments in one JSON file.

Environment:
    FORGE: the file, {"login", "uid", "pulls", "comments", "log", "down"};
        down true answers like a GitHub nobody reaches, readonly true like
        one that takes no change.
"""

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

FILE = Path(os.environ["FORGE"])


def answered(code: int, data: object, etag: str) -> None:
    body = "" if code == 304 else json.dumps(data)
    print(f"HTTP/2.0 {code} X\r\nContent-Type: application/json\r\nEtag: {etag}\r\n\r\n{body}", end="")
    if code >= 300:
        print(f"gh: {data if code >= 400 else ''} (HTTP {code})", file=sys.stderr)
    sys.exit(0 if code < 300 else 1)


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


argv = sys.argv[1:]
method, path = argv[argv.index("--method") + 1], argv[argv.index("--method") + 2]
etag = argv[argv.index("--header") + 1].split(": ", 1)[1] if "--header" in argv else ""
data = json.loads(sys.stdin.read()) if "--input" in argv else None
forge = json.loads(FILE.read_text(encoding="utf-8"))
if forge["down"]:
    print("error connecting to api.github.com", file=sys.stderr)
    sys.exit(1)
if method != "GET" and forge.get("readonly"):
    print("error connecting to api.github.com", file=sys.stderr)
    sys.exit(1)
forge["log"].append(f"{method} {path.split('?')[0]}")
user = {"login": forge["login"], "id": forge["uid"]}
if method == "GET" and "/pulls?" in path:
    head = re.search(r"head=[^:]+:([^&]+)", path)[1]
    code, answer = 200, [pull for pull in forge["pulls"] if pull["head"]["ref"] == head and pull["state"] == "open"]
elif method == "GET" and "/pulls/" in path:
    code, answer = 200, [row for row in reversed(forge["comments"]) if "in_reply_to_id" in row]
elif method == "GET":
    since = re.search(r"since=([^&]+)", path)[1]
    page = int([1, *re.findall(r"&page=(\d+)", path)][-1])
    rows = [row for row in forge["comments"] if row["updated_at"] >= since]
    code, answer = 200, rows[100 * (page - 1) : 100 * page]
elif method == "POST" and path.endswith("/pulls"):
    number = len(forge["pulls"]) + 1
    answer = {"number": number, "state": "open", "draft": data["draft"], "title": data["title"], "user": user, "head": {"ref": data["head"].split(":")[1]}, "base": {"ref": data["base"]}, "created_at": now(), "html_url": f"https://github.com/o/r/pull/{number}"}
    code = 201
    forge["pulls"].append(answer)
elif method == "POST":
    answer = {"id": 1000 + len(forge["comments"]), "user": user, "body": data["body"], "created_at": now(), "updated_at": now(), "html_url": f"https://github.com/o/r/{path}"}
    if thread := re.search(r"/comments/(\d+)/replies$", path):
        answer["in_reply_to_id"] = int(thread[1])
    code = 201
    forge["comments"].append(answer)
    if forge.get("mute"):
        FILE.write_text(json.dumps(forge), encoding="utf-8")
        sys.exit("error connecting to api.github.com")
elif "/issues/comments/" in path:
    answer = next((row for row in forge["comments"] if row["id"] == int(path.rsplit("/", 1)[1])), None)
    code = 200 if answer else 404
    if answer:
        answer.update({"body": data["body"], "updated_at": now()})
else:
    code, answer = 200, next(pull for pull in forge["pulls"] if pull["number"] == int(path.rsplit("/", 1)[1]))
    answer.update(data)
FILE.write_text(json.dumps(forge), encoding="utf-8")
fresh = f'"{hashlib.sha256(json.dumps(answer).encode()).hexdigest()}"'
answered(304 if fresh == etag else code, answer if code < 400 else "Not Found", fresh)
