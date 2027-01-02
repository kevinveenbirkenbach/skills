#!/usr/bin/env python3
import os
import sys
from pathlib import Path

PNG = b"\x89PNG\r\n\x1a\n"
VIEWS = ("wide-light", "wide-dark", "narrow-light", "narrow-dark")
LEFT_OUT = sys.argv[1:]

for page in os.environ["DESIGN_PAGES"].split("\n"):
    source = Path(page)
    seen = b"".join(path.read_bytes() for path in [source, *sorted(source.parent.glob("*.css"))])
    for view in VIEWS:
        if view not in LEFT_OUT:
            (Path(os.environ["DESIGN_OUT"]) / page / f"{view}.png").write_bytes(PNG + view.encode() + seen)
