from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from collections import deque
from pathlib import Path

from .council import SESSION_ID
from .records import epoch, iso_epoch, parse_line, shown

STREAM_KEEP = 20_000
STREAM_TEXT = 20_000
STREAM_CUT = 2000
STREAM_FIRST = 512 << 10
STREAM_AGE = 7 * 86400
STREAM_SCAN = 1.0
STREAM_SWEEP = 30.0
HOT_SECONDS = 600.0
RACY_SECONDS = 2.0
STREAM_KINDS = ("user", "assistant", "tool_call", "tool_result", "system")
SCHEDULED = re.compile(r"Scheduled (?:recurring job|one-shot task) ([0-9a-f]{6,32})")
CRON_LIFETIME = 7 * 86400
LOG_KEEP = 5000
TITLE = "custom-title"


def block_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif isinstance(block, dict) and block.get("type") == "image":
            parts.append("[image]")
    return "\n".join(parts)


def transcript_parts(row: dict) -> list[tuple[str, str]]:
    role = row.get("type")
    if role == "system":
        text = block_text(row.get("content"))
        return [("system", text)] if text else []
    message = row.get("message")
    if role not in ("user", "assistant") or not isinstance(message, dict):
        return []
    content = message.get("content")
    if isinstance(content, str):
        return [("system" if row.get("isMeta") else str(role), content)] if content else []
    found = []
    for block in content if isinstance(content, list) else []:
        part = block.get("type") if isinstance(block, dict) else None
        if part == "text":
            found.append((str(role), block_text([block])))
        elif part == "tool_use":
            found.append(("tool_call", f"{shown(block.get('name'))} {json.dumps(block.get('input'), ensure_ascii=False)}"))
        elif part == "tool_result":
            found.append(("tool_result", block_text(block.get("content"))))
    return [(name, text) for name, text in found if text]


def listing(folder: str) -> tuple[list[str], list[str]]:
    """Returns:
        The subfolders and the *.jsonl files directly in folder, links left
        out; both empty when it cannot be listed.
    """
    folders, files = [], []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    folders.append(entry.path)
                elif entry.name.endswith(".jsonl") and entry.is_file(follow_symlinks=False):
                    files.append(entry.path)
    except OSError:
        return [], []
    return folders, files


def matches(entry: dict, name: str, filters: dict) -> bool:
    begin, end = filters["begin"], filters["end"]
    return all(
        (
            not filters["agent"] or name == filters["agent"],
            not filters["session"] or entry["session"] == filters["session"],
            filters["kinds"] is None or entry["kind"] in filters["kinds"],
            not filters["q"] or filters["q"] in entry["text"].lower(),
            begin is None or entry["ts"] >= begin,
            end is None or entry["ts"] <= end,
        )
    )


def text_of(value: object) -> str:
    return value[:STREAM_CUT] if isinstance(value, str) else ""


class Transcripts:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.scanning = threading.Lock()
        self.offsets: dict[str, int] = {}
        self.entries: deque[dict] = deque(maxlen=STREAM_KEEP)
        self.crons: dict[str, dict] = {}
        self.count = 0
        self.scanned = -math.inf
        self.swept = -math.inf
        self.folders: dict[str, tuple[int, list[str], list[str]]] = {}
        self.changed: dict[str, float] = {}
        self.titles: dict[str, tuple[str, float]] = {}

    def refresh(self) -> None:
        # Trip-wire: a first scan reads hundreds of MiB; only the per-file add takes self.lock, which /api/state also needs.
        with self.scanning:
            if time.monotonic() - self.scanned < STREAM_SCAN:
                return
            self.scanned = time.monotonic()
            sweep = self.scanned - self.swept >= STREAM_SWEEP
            if sweep:
                self.swept = self.scanned
            for path in self.due(self.listed(sweep, time.time()), sweep, time.time()):
                rows = self.read(path)
                with self.lock:
                    for row in rows:
                        (self.title if row.get("type") == TITLE else self.add)(path, row)

    def listed(self, sweep: bool, now: float) -> list[Path]:
        """Args:
            sweep: list every folder again; otherwise only a folder whose
                mtime moved since its last listing, or lies within
                RACY_SECONDS of now, which a same-tick change can hide.
            now: epoch seconds.

        Returns:
            Every *.jsonl under the root; a folder that is gone leaves the
            listing.
        """
        stack, seen, found = [str(self.root)], set(), []
        while stack:
            folder = stack.pop()
            try:
                moved = os.stat(folder).st_mtime_ns
            except OSError:
                continue
            seen.add(folder)
            known = self.folders.get(folder)
            if sweep or known is None or known[0] != moved or moved >= (now - RACY_SECONDS) * 1e9:
                known = (moved, *listing(folder))
                self.folders[folder] = known
            stack.extend(known[1])
            found.extend(known[2])
        self.folders = {folder: known for folder, known in self.folders.items() if folder in seen}
        return found

    def written(self, session: str) -> float | None:
        """Returns:
            When the transcript of session was last written; None without
            one under the root.
        """
        if not SESSION_ID.fullmatch(session):
            return None
        try:
            return max((path.stat().st_mtime for path in self.root.glob(f"*/{session}.jsonl")), default=None)
        except OSError:
            return None

    def due(self, paths: list[str], sweep: bool, now: float) -> list[Path]:
        """Returns:
            The paths a refresh reads, in path order: on a sweep all,
            otherwise those new to it or changed within HOT_SECONDS; a file
            quiet for longer is read again on the next sweep, STREAM_SWEEP
            seconds at most.
        """
        self.changed = {path: self.changed.get(path, now) for path in paths}
        return sorted(Path(path) for path in paths if sweep or path not in self.offsets or self.changed[path] >= now - HOT_SECONDS)

    def start(self, path: Path, info: os.stat_result) -> int:
        offset = self.offsets.get(str(path))
        if offset is None:
            recent = info.st_mtime >= time.time() - STREAM_AGE
            return max(info.st_size - STREAM_FIRST, 0) if recent else info.st_size
        return 0 if info.st_size < offset else offset

    def read(self, path: Path) -> list[dict]:
        try:
            info = path.stat()
            self.changed[str(path)] = info.st_mtime
            begin = self.start(path, info)
            if begin == info.st_size:
                self.offsets[str(path)] = begin
                return []
            with path.open("rb") as handle:
                handle.seek(begin)
                data = handle.read(max(info.st_size - begin, 0))
        except OSError:
            return []
        end = data.rfind(b"\n") + 1
        self.offsets[str(path)] = begin + end
        rows = (parse_line(raw.decode("utf-8", errors="replace")) for raw in data[:end].splitlines())
        return [row for row in rows if row is not None]

    def titled(self) -> dict[str, tuple[str, float]]:
        """Returns:
            Per session the title of its window as its transcript says it
            last, and when the hub first read that title there.
        """
        with self.lock:
            return dict(self.titles)

    def title(self, path: Path, row: dict) -> None:
        name, known = row.get("customTitle"), self.titles.get(path.stem)
        if isinstance(name, str) and row.get("sessionId") == path.stem and (known is None or known[0] != name):
            self.titles[path.stem] = (name, self.changed[str(path)])

    def add(self, path: Path, row: dict) -> None:
        ts = iso_epoch(row.get("timestamp"))
        if ts is None:
            return
        session = row.get("sessionId") if isinstance(row.get("sessionId"), str) else path.stem
        sub = row.get("agentId") if isinstance(row.get("agentId"), str) else ""
        message = row.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                self.schedule(block, ts, session, sub)
            elif isinstance(block, dict) and block.get("type") == "tool_result":
                self.scheduled(block)
        for name, text in transcript_parts(row):
            self.count += 1
            self.entries.append({"id": self.count, "ts": ts, "session": session, "sub": sub, "kind": name, "text": text[:STREAM_TEXT]})

    def end(self, kind_name: str, session: str, sub: str, ts: float) -> None:
        for cron in self.crons.values():
            if cron["type"] == kind_name and cron["session"] == session and cron["sub"] == sub and cron["deleted"] is None:
                cron["deleted"] = ts

    def schedule(self, block: dict, ts: float, session: str, sub: str) -> None:
        name, data, key = block.get("name"), block.get("input"), block.get("id")
        if not isinstance(data, dict) or not isinstance(key, str):
            return
        base = {"key": key, "session": session, "sub": sub, "created": ts, "deleted": None, "until": None, "job": "", "expression": "", "prompt": "", "reason": ""}
        delay = data.get("delaySeconds")
        if name == "CronCreate":
            self.crons[key] = {**base, "type": "cron", "expression": text_of(data.get("cron")), "prompt": text_of(data.get("prompt")), "until": ts + CRON_LIFETIME}
        elif name == "CronDelete":
            for cron in self.crons.values():
                if cron["type"] == "cron" and cron["job"] and cron["job"] == data.get("id") and cron["deleted"] is None:
                    cron["deleted"] = ts
        elif name == "ScheduleWakeup":
            self.end("wakeup", session, sub, ts)
            if data.get("stop") is not True and epoch(delay) is not None:
                wakeup = {"type": "wakeup", "expression": f"in {int(delay)} s", "prompt": text_of(data.get("prompt")), "reason": text_of(data.get("reason")), "until": ts + float(delay)}
                self.crons[key] = {**base, **wakeup}
        elif name == "Bash" and data.get("run_in_background") is True:
            self.crons[key] = {**base, "type": "background", "expression": text_of(data.get("description"))[:200] or "Bash", "prompt": text_of(data.get("command"))}
        while len(self.crons) > LOG_KEEP:
            del self.crons[min(self.crons, key=lambda name: self.crons[name]["created"])]

    def scheduled(self, block: dict) -> None:
        cron = self.crons.get(block.get("tool_use_id"))
        found = SCHEDULED.search(block_text(block.get("content")))
        if cron is not None and cron["type"] == "cron" and found:
            cron["job"] = found.group(1)

    def schedules(self) -> list[dict]:
        with self.lock:
            return [dict(cron) for cron in self.crons.values()]

    def since(self, after: int) -> list[dict]:
        with self.lock:
            return [entry for entry in self.entries if entry["id"] > after]

    def entry(self, entry_id: int) -> dict | None:
        with self.lock:
            return next((dict(entry) for entry in self.entries if entry["id"] == entry_id), None)

    def first(self) -> float | None:
        with self.lock:
            return min((entry["ts"] for entry in self.entries), default=None)

    def last(self) -> int:
        with self.lock:
            return self.count
