"""Args:
    The facts the host clients avatars.py and belts.py share with the hub
    (requirements 190 and 311), in a module that imports nothing but the
    standard library, so a host client that reads them loads no other part
    of the hub.

Returns:
    The keys, shapes, file names and limits both sides read, and
    image_type().
"""

from __future__ import annotations

import re

RECORD_ID = re.compile(r"[0-9a-f]{16}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
OP_USER = re.compile(r"[1-9][0-9]{0,11}")
OP_IDENTITY = re.compile(rf"{OP_USER.pattern}(?:@(?!default\Z)[a-z0-9](?:[a-z0-9-]{{0,28}}[a-z0-9])?)?")
BOTS = frozenset({"dependabot", "renovate", "github-actions", "copilot", "ghost"})
HUMANS_WANTED = "/api/humans/wanted"
OPERATOR_KEY = "operator"
PARTICIPANT_KEY = "participant-"
AVATAR_KEY = rf"{OPERATOR_KEY}|[0-9a-f]{{16}}|{PARTICIPANT_KEY}[0-9a-f]{{16}}"
AVATAR_FILE = rf"person-(?:{AVATAR_KEY})-[0-9a-f]{{16}}"
AVATAR_LIMIT = 256 << 10
MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
PARTICIPANTS_LIMIT = 400
PERSONS_WANTED = 1000
WANTED_LIMIT = 1 + PERSONS_WANTED + PARTICIPANTS_LIMIT
REGISTER = "rasci.json"


def image_type(data: bytes) -> str | None:
    found = next((kind for magic, kind in MAGIC if data.startswith(magic)), None)
    return "image/webp" if found is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP" else found
