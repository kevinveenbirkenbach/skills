from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def empty_digest() -> bytes:
    return hashlib.sha256().digest()


@dataclass
class Appended:
    offset: int = 0
    digest: bytes = field(default_factory=empty_digest)

    def take(self, data: bytes) -> tuple[bool, bytes, bytes]:
        """Args:
            data: the whole file as it reads now.

        Returns:
            (reset, lines, partial): reset when data no longer starts with
            the bytes taken before (rewritten, replaced or shrunk), lines
            then start at byte 0, else right after them; lines: the whole
            lines from there to the last newline, which are taken; partial:
            the bytes after the last newline, which are not.
        """
        head = memoryview(data)[:self.offset]
        hasher = hashlib.sha256(head)
        reset = len(head) < self.offset or hasher.digest() != self.digest
        if reset:
            hasher = hashlib.sha256()
        start = 0 if reset else self.offset
        stop = data.rfind(b"\n", start) + 1 or start
        lines = data[start:stop]
        hasher.update(lines)
        self.offset, self.digest = stop, hasher.digest()
        return reset, lines, data[stop:]
