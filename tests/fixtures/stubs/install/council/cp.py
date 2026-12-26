#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

with open(os.environ["STUB_RECORD"], "a") as record:
    record.write(f"cp {Path(os.environ['STUB_CHECK']).is_file()} {sys.argv[-1]}\n")
if sys.argv[-1].startswith(os.environ["HOME"]):
    for late, text in json.loads(os.environ["STUB_LATE"]).items():
        if not Path(late).exists():
            Path(late).parent.mkdir(parents=True, exist_ok=True)
            Path(late).write_text(text)
os.execv(os.environ["REAL_CP"], ["cp", *sys.argv[1:]])
