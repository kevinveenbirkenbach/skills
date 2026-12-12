from __future__ import annotations

import copy
import json
import threading
import time
from pathlib import Path

from .errors import Conflict, ToolError
from .records import JSON_LIMIT, digest, read_regular, write_atomic
from .reviewmodels import DEFAULTS, review_setting

RACY_NS = 2_000_000_000
STALE = "the settings changed since this view loaded them: the view now shows the settings in force; set the change again"
UNBASED = "a settings change names the settings it was built on as base; reload the page"
CHANGED = "the settings changed while this save was checked; save again"
BACKGROUND = {"streams": "via"}


def based(base: object) -> dict:
    """Args:
        base: the settings a page built its save or sign request from, as
            /api/state showed them.

    Returns:
        base; ToolError (400) for a request without one.
    """
    if not isinstance(base, dict):
        raise ToolError(UNBASED)
    return base


def foreground(settings: dict) -> dict:
    """Returns:
        settings without the field BACKGROUND names in each row of its list
        section.
    """
    rows = {section: [{key: value for key, value in row.items() if key != field} if isinstance(row, dict) else row for row in settings[section]]
            for section, field in BACKGROUND.items() if isinstance(settings.get(section), list)}
    return {**settings, **rows}


def stored_text(file: Path) -> str | None:
    """Returns:
        The settings file's text; None without a readable one.
    """
    try:
        return read_regular(file, JSON_LIMIT)
    except (OSError, ValueError):
        return None


def stat_mark(file: Path) -> tuple[int, int, int, int, int] | None:
    """Returns:
        The file's device, inode, size, modification and change time in
        nanoseconds; None without a file or while its change time lies
        within RACY_NS of now.
    """
    try:
        found = file.stat()
    except OSError:
        return None
    if time.time_ns() - found.st_ctime_ns < RACY_NS:
        return None
    return found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns


class SettingsFile:
    """Args:
        file: the settings file the hub saves and rereads.
    """

    current: dict

    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.RLock()
        self.mark: tuple[int, int, int, int, int] | None = None
        text = stored_text(file)
        self.seen = None if text is None else digest(text)

    def reread(self) -> dict:
        """Returns:
            The held settings, with the valid review table of a hand edit
            since the last look adopted.
        """
        mark = stat_mark(self.file)
        if mark is not None and mark == self.mark:
            return self.current
        self.mark = mark
        text = stored_text(self.file)
        found = None if text is None else digest(text)
        if found is None or found == self.seen:
            return self.current
        self.seen = found
        try:
            stored = json.loads(text)
            review = review_setting(stored.get("review", DEFAULTS)) if isinstance(stored, dict) else None
        except (ValueError, RecursionError, ToolError):
            return self.current
        if review is not None:
            self.current = {**self.current, "review": review}
        return self.current

    def held_since(self, base: object) -> dict:
        """Args:
            base: as based() takes it.

        Returns:
            A copy of the held settings after reread(); ToolError (400) as
            based() raises it and Conflict (409) with STALE when their
            foreground() no longer equals base's.
        """
        shown = foreground(based(base))
        with self.lock:
            held = self.reread()
            if shown != foreground(held):
                raise Conflict({"reason": STALE})
            return copy.deepcopy(held)

    def unchanged(self, expected: dict) -> None:
        """Args:
            expected: the settings a save was judged against.

        Raises:
            ToolError (400) with CHANGED when the foreground() of the held
            settings after reread() differs from expected's.
        """
        with self.lock:
            if foreground(self.reread()) != foreground(expected):
                raise ToolError(CHANGED)

    def write(self, settings: dict) -> None:
        text = json.dumps(settings, indent=1, sort_keys=True)
        write_atomic(self.file, text.encode("utf-8"))
        self.seen, self.mark = digest(text), None
