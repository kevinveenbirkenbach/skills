"""Returns:
    LOG_DIR, LOG_SUFFIX, LOG_NAME: where queue.py hold writes each job's
        combined output (<council>/logs/<name>.log) and the only names the
        hub opens there (requirement 112).
    LOG_GENERATION: the xattr counting the renewals of a log (file_key()).
    GRANT_IDLE, GRANT_LIMIT: a passkey approval of one job log lives
        GRANT_IDLE seconds past its last read and GRANT_LIMIT seconds at
        most; closing the popup ends it at once.
    CHUNK_LIMIT, TAIL_LINES, TAIL_BYTES: the most bytes one read answers,
        and the last lines (out of at most the last TAIL_BYTES) a first read
        or a finished job shows.
    SHEET_LINES: the masked lines the queue job sheet's tail shows (240).
    RECENT_SECONDS, JOBS_SHOWN: how long a finished job stays listed, and
        how many jobs a task lists.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .assisting import masked
from .errors import ToolError, Unsigned
from .fields import decode, expect
from .records import read_json, shown

LOG_DIR = "logs"
LOG_SUFFIX = ".log"
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
LOG_GENERATION = "user.kvb.generation"
GRANT_IDLE = 60
GRANT_LIMIT = 30 * 60
CHUNK_LIMIT = 256 << 10
TAIL_LINES = 500
SHEET_LINES = 200
TAIL_BYTES = 1 << 20
RECENT_SECONDS = 86400
JOBS_SHOWN = 10
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
LINE_ENDS = (b"\n", b"\r")
TEXT_SHOWN = 300


def job_log_item(job: str) -> dict:
    """Returns:
        The item a passkey signs to unblur the log of one queue job; its
        hash equals no item an executor approves.
    """
    return {"kind": "joblog", "job": job}


def open_log(council: Path, job: str) -> int:
    """Args:
        council: the council directory.
        job: a LOG_NAME.

    Returns:
        A read descriptor of <council>/LOG_DIR/<job>LOG_SUFFIX, opened
        without following a link on the way; OSError for a missing, linked
        or other than regular file, and for one with a second hard link,
        which may name a file outside the logs.
    """
    top = os.open(council, DIRECTORY)
    try:
        logs = os.open(LOG_DIR, DIRECTORY, dir_fd=top)
    finally:
        os.close(top)
    try:
        fd = os.open(f"{job}{LOG_SUFFIX}", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=logs)
    finally:
        os.close(logs)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise OSError("not a regular file of one link")
    return fd


def file_key(fd: int) -> tuple[int, int, bytes]:
    """Returns:
        (st_dev, st_ino, LOG_GENERATION) of the open log: the generation
        xattr queue.py JobLog.renew() counts up tells a renewed log even on
        an inode the filesystem reused; b"" without it (never renewed, or a
        filesystem without xattrs).
    """
    info = os.fstat(fd)
    try:
        generation = os.getxattr(fd, LOG_GENERATION)
    except OSError:
        generation = b""
    return info.st_dev, info.st_ino, generation


def tail_of(fd: int, size: int, lines: int) -> bytes:
    start = max(0, size - TAIL_BYTES)
    data = os.pread(fd, size - start, start)
    if start:
        data = data[data.find(b"\n") + 1:]
    return b"".join(data.splitlines(keepends=True)[-lines:])


def whole_lines(data: bytes) -> bytes:
    """Returns:
        data up to its last line break or carriage return; all of it when
        it is a full CHUNK_LIMIT without one, so a read always advances.
    """
    end = max(data.rfind(mark) for mark in LINE_ENDS)
    return data if end < 0 and len(data) == CHUNK_LIMIT else data[:end + 1]


def read_from(fd: int, offset: int, done: bool) -> dict:
    """Args:
        fd: the open log.
        offset: the byte the page read up to; below 0 asks for the tail.
        done: whether the job ended, so a last line without its line break
            goes out too.

    Returns:
        {text, offset, reset}: the tail (TAIL_LINES) on a first read or once
        the log shrank below offset (queue.py kept its tail), else the
        whole lines written since offset, at most CHUNK_LIMIT bytes.
    """
    size = os.fstat(fd).st_size
    reset = 0 <= size < offset
    if offset < 0 or reset:
        return {"text": tail_of(fd, size, TAIL_LINES).decode("utf-8", errors="replace"), "offset": size, "reset": reset}
    data = os.pread(fd, min(size - offset, CHUNK_LIMIT), offset)
    if not done or len(data) == CHUNK_LIMIT:
        data = whole_lines(data)
    return {"text": data.decode("utf-8", errors="replace"), "offset": offset + len(data), "reset": False}


@dataclass
class LogGrants:
    lock: threading.Lock = field(default_factory=threading.Lock)
    grants: dict[str, dict] = field(default_factory=dict)

    def grant(self, job: str, now: float) -> dict:
        with self.lock:
            self.grants = {token: held for token, held in self.grants.items() if live(held, now)}
            token = secrets.token_hex(16)
            self.grants[token] = {"job": job, "until": now + GRANT_LIMIT, "last": now}
        return {"token": token, "idle": GRANT_IDLE, "until": now + GRANT_LIMIT}

    def job_of(self, token: object, now: float) -> str:
        """Returns:
            The job the unexpired grant of token covers, its idle clock
            restarted; Unsigned for any other token, an expired grant
            dropped.
        """
        key = token if isinstance(token, str) else ""
        with self.lock:
            held = self.grants.get(key)
            if held is None or not live(held, now):
                self.grants.pop(key, None)
                raise Unsigned("no passkey approval for this job log: unblur it again")
            held["last"] = now
            return held["job"]

    def renewed(self, token: str, file: tuple[int, int, bytes]) -> bool:
        """Args:
            token: a grant job_of() just passed.
            file: file_key() of the log this read opened.

        Returns:
            Whether the grant's previous read opened another file, which
            queue.py JobLog.renew() wrote when it dropped the oldest bytes;
            file is remembered for the next read.
        """
        with self.lock:
            held = self.grants.get(token)
            if held is None:
                return False
            before = held.get("file")
            held["file"] = file
            return before is not None and before != file

    def drop(self, token: object) -> bool:
        with self.lock:
            return isinstance(token, str) and self.grants.pop(token, None) is not None


def live(held: dict, now: float) -> bool:
    return now <= held["until"] and now - held["last"] <= GRANT_IDLE


def entry_job(entry: dict) -> dict:
    return {"job": entry["log"], "kind": shown(entry.get("kind"))[:TEXT_SHOWN], "cmd": shown(entry.get("cmd"))[:TEXT_SHOWN],
            "status": "running", "exit": None, "start": entry.get("granted"), "end": None}


def row_job(row: dict) -> dict:
    code = row.get("exit")
    return {"job": row["log"], "kind": shown(row.get("kind"))[:TEXT_SHOWN], "cmd": shown(row.get("signature"))[:TEXT_SHOWN],
            "status": "finished", "exit": code if isinstance(code, int) and not isinstance(code, bool) else None,
            "start": row.get("start"), "end": row.get("end")}


def named(found: dict, task: str | None) -> bool:
    return isinstance(found, dict) and isinstance(found.get("log"), str) and bool(LOG_NAME.fullmatch(found["log"])) and (task is None or found.get("task") == task)


class JobLogs:
    def running_entries(self, task: str | None) -> list[dict]:
        data = read_json(self.council / "queue.json")
        entries = data.get("entries") if isinstance(data, dict) else None
        return [entry for entry in entries if named(entry, task) and entry.get("status") == "active"] if isinstance(entries, list) else []

    def finished_rows(self, task: str | None, now: float) -> list[dict]:
        rows = [row for row in self.history.rows() if named(row, task) and isinstance(row.get("end"), (int, float)) and now - row["end"] <= RECENT_SECONDS]
        return sorted(rows, key=lambda row: -row["end"])

    def task_jobs(self, task: str | None, now: float) -> list[dict]:
        running = [entry_job(entry) for entry in self.running_entries(task)]
        seen = {job["job"] for job in running}
        finished = [row_job(row) for row in self.finished_rows(task, now) if row["log"] not in seen]
        return (running + finished)[:JOBS_SHOWN]

    def job_logs(self, body: bytes) -> dict:
        """Args:
            body: {task}: a task of the register.

        Returns:
            {jobs}: the task's running queue jobs, then its finished ones of
            the last RECENT_SECONDS, newest first, at most JOBS_SHOWN, each
            {job, kind, cmd, status, exit, start, end}; no log byte and no
            log size.
        """
        payload = decode(body)
        expect(payload, ("task",))
        if not isinstance(payload["task"], str):
            raise ToolError("task must be a string")
        return {"jobs": self.task_jobs(payload["task"], time.time())}

    def listed_job(self, job: object) -> str:
        """Returns:
            job, a LOG_NAME a running entry or a recent history row names;
            ToolError for any other value, a path or a traversal included.
        """
        if not isinstance(job, str) or not LOG_NAME.fullmatch(job):
            raise ToolError("job must name a queue job log")
        if job not in {found["job"] for found in self.task_jobs(None, time.time())}:
            raise ToolError("no running or recent queue job has that log")
        return job

    def job_done(self, job: str) -> tuple[bool, int | None]:
        if any(entry["log"] == job for entry in self.running_entries(None)):
            return False, None
        rows = [row_job(row) for row in self.finished_rows(None, time.time()) if row["log"] == job]
        return True, rows[0]["exit"] if rows else None

    def sign_job_log(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("job",))
        return self.challenge_for([job_log_item(self.listed_job(payload["job"]))])

    def open_job_log(self, body: bytes) -> dict:
        """Args:
            body: {job, proof}: the passkey proof over job_log_item(job).

        Returns:
            {token, idle, until}: a grant scoped to that one job; no log
            byte, which only read_job_log() sends under the token. The
            approval stream records the job, never a line.
        """
        payload = decode(body)
        expect(payload, ("job", "proof"))
        job = self.listed_job(payload["job"])
        self.operator_proven(payload["proof"], job_log_item(job))
        self.log.add({"kind": "approval", "title": f"Unblur job log: {job}", "text": job, "ref": {"kind": "joblog", "id": job, "verb": "unblur"}})
        return self.log_grants.grant(job, time.time())

    def read_job_log(self, body: bytes) -> dict:
        """Args:
            body: {token, offset}: a live grant and the byte offset read so
                far, -1 for the first read.

        Returns:
            {job, text, offset, reset, truncated, done, exit} (read_from()):
            truncated, with reset and the tail, once the log was cut since
            the last read of this grant, by a new file (LogGrants.renewed())
            or a shrink below offset; Unsigned (403) without a live grant,
            before the log is even opened.
        """
        payload = decode(body)
        expect(payload, ("token", "offset"))
        job = self.log_grants.job_of(payload["token"], time.time())
        offset = payload["offset"]
        if not isinstance(offset, int) or isinstance(offset, bool):
            raise ToolError("offset must be an integer")
        done, code = self.job_done(job)
        try:
            fd = open_log(self.council, job)
        except OSError:
            raise ToolError("the job log is gone") from None
        try:
            renewed = self.log_grants.renewed(payload["token"], file_key(fd)) and offset >= 0
            found = read_from(fd, -1 if renewed else offset, done)
            truncated = renewed or found["reset"]
            return {"job": job, **found, "reset": truncated, "truncated": truncated, "done": done, "exit": code}
        finally:
            os.close(fd)

    def tail_job_log(self, body: bytes) -> dict:
        """Args:
            body: {job}: the LOG_NAME a running entry or a recent history row
                names (listed_job()), never a path.

        Returns:
            {job, lines, done, exit} (240): the last SHEET_LINES lines of the
            job's log, each through assisting.masked(), with no passkey, since
            no line leaves unmasked; ToolError for any other job and for a
            log open_log() refuses.
        """
        payload = decode(body)
        expect(payload, ("job",))
        job = self.listed_job(payload["job"])
        done, code = self.job_done(job)
        try:
            fd = open_log(self.council, job)
        except OSError:
            raise ToolError("the job log is gone") from None
        try:
            text = tail_of(fd, os.fstat(fd).st_size, SHEET_LINES).decode("utf-8", errors="replace")
        finally:
            os.close(fd)
        return {"job": job, "lines": [masked(line) for line in text.splitlines()][-SHEET_LINES:], "done": done, "exit": code}

    def close_job_log(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("token",))
        return {"closed": self.log_grants.drop(payload["token"])}
