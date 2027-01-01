#!/usr/bin/env python3
"""Stand-in for docker, claude and systemctl: keeps every call and what it changed in STUB_STATE."""

import json
import os
import sys
from pathlib import Path

tool, args = Path(sys.argv[0]).name, sys.argv[1:]
file = Path(os.environ["STUB_STATE"])
state = json.loads(file.read_text())
state["calls"].append([tool, *args])
code = 0
if tool == "docker" and args[:2] == ["image", "inspect"]:
    code = 0 if args[2] in state["images"] else 1
elif tool == "docker" and args[:2] == ["image", "rm"]:
    code = 0 if args[2] in state["images"] else 1
    state["images"] = [image for image in state["images"] if image != args[2]]
elif tool == "docker" and args[0] == "compose" and "build" in args:
    code = 1 if state.get("fail_build") else 0
elif tool == "docker" and args[0] == "compose" and "up" in args:
    state["images"] = sorted({*state["images"], "kvb-orchestrator:local"})
elif tool == "claude" and args[:2] == ["mcp", "get"]:
    code = 0 if args[2] in state["mcp"] else 1
elif tool == "claude" and args[:2] == ["mcp", "remove"]:
    code = 0 if args[-1] in state["mcp"] else 1
    state["mcp"].pop(args[-1], None)
elif tool == "claude" and args[:2] == ["mcp", "add"]:
    split = args.index("--") if "--" in args else len(args) - 1
    state["mcp"][args[split - 1]] = args[split + 1:] if "--" in args else args[-1]
elif tool == "systemctl":
    verb, unit = args[1], args[-1]
    if verb == "is-enabled":
        print("enabled" if unit in state["enabled"] else "disabled")
        code = 0 if unit in state["enabled"] else 1
    elif verb == "disable":
        state["enabled"] = [name for name in state["enabled"] if name != unit]
    elif verb == "enable":
        state["enabled"] = sorted({*state["enabled"], *(name for name in args[2:] if not name.startswith("-"))})
    elif verb == "is-active":
        print("active" if unit in state["enabled"] else "inactive")
        code = 0 if unit in state["enabled"] else 3
if any([tool, *args][: len(words)] == words for words in state.get("refuse", [])):
    code = 1
file.write_text(json.dumps(state))
sys.exit(code)
