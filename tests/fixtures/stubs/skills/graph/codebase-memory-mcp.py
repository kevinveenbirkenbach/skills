#!/usr/bin/env python3
import json
import os
import sys
import time
from pathlib import Path

refused = {"refuse": "async", "vanish": "status"}
daemon_file = os.environ.get("FAKE_DAEMON_FILE")
mode = Path(daemon_file).read_text().strip() if daemon_file else os.environ["FAKE_DAEMON"]
def log(entry):
    with open(os.environ["FAKE_SERVER_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
if sys.argv[1:] == ["daemon", "start"]:
    log({"daemon": "start"})
    if daemon_file and mode != "session":
        Path(daemon_file).write_text("permanent")
    sys.exit(0)
if sys.argv[1:] == ["daemon", "status"]:
    lines = {
        "permanent": "daemon: active (permanent)",
        "session": "daemon: active (session-managed)",
        "other": "daemon: up, pid 7",
        "none": "daemon: not running",
    }
    print(lines[mode])
    sys.exit(mode == "none")
log({"cwd": os.getcwd()})
server = os.environ["FAKE_SERVER"]
if server == "block":
    deadline = time.time() + 30
    while not os.path.exists(os.environ["FAKE_RELEASE"]) and time.time() < deadline:
        time.sleep(0.05)
    sys.exit(0)
for line in sys.stdin:
    request = json.loads(line)
    params = request.get("params") or {}
    log({"method": request.get("method"), "name": params.get("name"), "arguments": params.get("arguments")})
    if "id" not in request or server == "silent":
        continue
    result = {"protocolVersion": "2025-06-18", "capabilities": {}}
    if request["method"] == "tools/call" and refused.get(server) == ("status" if params["arguments"].get("status") else "async"):
        result = {"content": [{"type": "text", "text": "daemon index job limit reached; async requests do not queue"}], "isError": True}
    elif request["method"] == "tools/call":
        arguments = params["arguments"]
        state = "queued"
        if arguments.get("status"):
            state = {"serve": "succeeded", "fail": "failed", "running": "running"}[server]
            if state == "succeeded":
                Path(os.environ["CBM_CACHE_DIR"], os.environ["FAKE_PROJECT"] + ".db").write_text("")
        result = {"content": [{"type": "text", "text": json.dumps({"state": state})}]}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
