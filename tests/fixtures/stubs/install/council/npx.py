#!/usr/bin/env python3
import json
import os
from pathlib import Path

with open(os.environ["STUB_RECORD"], "a") as record:
    record.write(f"npx {Path(os.environ['STUB_CHECK']).is_file()}\n")
if os.environ.get("STUB_LINK"):
    os.link(*json.loads(os.environ["STUB_LINK"]))
skill = Path(".agents/skills/kvb-new/SKILL.md")
skill.parent.mkdir(parents=True)
skill.write_text("new\n")
