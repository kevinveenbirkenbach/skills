#!/usr/bin/env python3
"""Stands in for curl against the folder FAKE_STORE, which it lists as a Nextcloud does."""

import os
import shutil
import sys
from email.utils import formatdate
from pathlib import Path

argv = sys.argv[1:]
store, target = Path(os.environ["FAKE_STORE"]), Path(argv[argv.index("--output") + 1])
if not store.is_dir():
    sys.exit(7)
if "PROPFIND" in argv:
    rows = "".join(
        f"<d:response><d:href>/public.php/webdav/{file.name}</d:href><d:propstat><d:prop><d:getlastmodified>{formatdate(file.stat().st_mtime, usegmt=True)}</d:getlastmodified></d:prop></d:propstat></d:response>"
        for file in store.iterdir()
    )
    target.write_text(f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:"><d:response><d:href>/public.php/webdav/</d:href></d:response>{rows}</d:multistatus>', encoding="utf-8")
    sys.stdout.write("207")
else:
    held = store / argv[-1].rpartition("/")[2]
    if held.exists() and held.stat().st_size > int(argv[argv.index("--max-filesize") + 1]):
        sys.exit(63)
    if held.exists():
        shutil.copyfile(held, target)
    sys.stdout.write("200" if held.exists() else "404")
