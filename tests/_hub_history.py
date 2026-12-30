from __future__ import annotations

import dataclasses
import datetime
import json
import random
import uuid
from pathlib import Path

DAY = 86400
SPAN = 55 * DAY
FRESH = 0.9
HOLD = 3600
WORDS = ("make", "deploy", "scan", "the", "hub", "queue", "branch", "gate", "merge", "review", "stack", "store", "release", "worktree")
PEOPLE = ("Skills", "Store", "Quality", "Harbour", "Radio", "Queue", "Board", "Slides", "Cosmos", "Shop", "Images", "Ledger")
COMMANDS = ("make test-unit", "rm -rf build/cache", "git push origin feature/hub", "docker compose up -d", "gh pr view 46 --json title", "sudo systemctl restart docker", "python3 scripts/budget.py --repo .")
CHANGE_KINDS = ("task", "gate", "queue", "schedule")


@dataclasses.dataclass(frozen=True)
class Size:
    """Args:
        jobs: hub jobs, of which every live one is queued or running.
        reviews: commit cards, of which every live one is pending.
        asks: permission asks, of which every live one still waits.
        stale: the asks among them that stand on pending although their time
            ran out more than HOLD seconds and more than a day ago.
        decisions: decision cards, of which every live one still waits.
        messages: operator messages.
        news: radio rows.
        history: finished queue jobs.
        tasks: register rows.
        live: how many records of each ledger are open now.
        output: characters of command output one job holds.
    """

    jobs: int
    reviews: int
    asks: int
    stale: int
    decisions: int
    messages: int
    news: int
    history: int
    tasks: int
    live: int
    output: int

    def stored(self) -> int:
        return self.jobs + self.reviews + self.asks + self.decisions + self.messages


ISSUE_90 = Size(jobs=7142, reviews=5102, asks=6723, stale=2256, decisions=6354, messages=5783, news=9000, history=6000, tasks=3256, live=6, output=2900)


class Past:
    def __init__(self, size: Size, now: float) -> None:
        """Args:
            size: how many rows of each kind the history holds.
            now: the epoch second it ends at; the same size and now always
                give the same history.
        """
        self.size = size
        self.now = now
        self.random = random.Random(90)
        self.sessions = {str(uuid.UUID(int=self.random.getrandbits(128), version=4)): name for name in PEOPLE}

    def words(self, count: int) -> str:
        return " ".join(self.random.choices(WORDS, k=count))

    def moment(self, index: int, count: int) -> float:
        """Returns:
            The epoch second of row index of count, spread evenly from SPAN
            ago to HOLD ago, oldest first.
        """
        return round(self.now - SPAN + (SPAN - HOLD) * index / count, 3)

    def record(self, ts: float, fields: dict) -> dict:
        created = datetime.datetime.fromtimestamp(ts, datetime.UTC).isoformat(timespec="seconds")
        return {"created_ts": ts, **fields, "id": f"{self.random.getrandbits(64):016x}", "created": created}

    def opens(self, index: int, count: int) -> bool:
        return index >= count - self.size.live

    def session(self) -> str:
        return self.random.choice(list(self.sessions))

    def jobs(self) -> list[dict]:
        found = []
        for index in range(self.size.jobs):
            ts = self.moment(index, self.size.jobs)
            opened = self.opens(index, self.size.jobs)
            changes = not opened and index % 10 < 7
            fields = {"task": f"operator/task-{index % 400}", "command": self.random.choice(COMMANDS), "directory": "/repo", "sha256": "", "proof": {"payload": {"items": [f"{self.random.getrandbits(256):064x}"], "expires": int(ts) + HOLD}, "assertion": self.random.randbytes(900).hex()}}
            kind = {"kind": CHANGE_KINDS[index % len(CHANGE_KINDS)], "argv": ["pause", str(index)]} if changes else {"dismissed": index % 40 != 7}
            ended = {"status": "queued" if index % 2 else "running", "code": None, "output": "", "started": None if index % 2 else ts + 1, "finished": None}
            if not opened:
                ended = {"status": "failed" if index % 9 == 0 else "done", "code": int(index % 9 == 0), "output": self.words(self.size.output // 6), "started": ts + 1, "finished": ts + 30}
            found.append(self.record(ts, {**fields, **kind, **ended}))
        return found

    def reviews(self) -> list[dict]:
        found = []
        for index in range(self.size.reviews):
            opened = self.opens(index, self.size.reviews)
            branch = f"feature/part-{index}" if opened else f"feature/part-{index % 300}"
            status = "pending" if opened else self.random.choice(("approved", "rejected", "superseded", "withdrawn"))
            digests = {name: f"{self.random.getrandbits(256):064x}" for name in ("files_sha256", "sealed_sha256", "withdraw_sha256", "salt")}
            fields = {"agent": self.random.choice(PEOPLE), "branch": branch, "worktree": f"/repo/.worktrees/{branch}", "repo": "/repo/.git", "tree": f"{self.random.getrandbits(160):040x}", "title": self.words(6), "notes": self.words(60), "message": self.words(12), "gate": "pass", "score": "🎯 95 💥 3", "status": status,
                      "decided": None if opened else self.record(self.moment(index, self.size.reviews) + 60, {})["created"], "diff_files": None, "diff_sha256": "", "rules_sha256": "", "parent": "", "files": 0, **digests}
            row = self.record(self.moment(index, self.size.reviews), fields)
            row.pop("created_ts")
            found.append(row)
        return found

    def waits(self, index: int, count: int, stale: int, lifetime: float) -> dict:
        """Args:
            index: the row's place, oldest first.
            count: how many rows its ledger holds.
            stale: how many of the oldest rows nobody ever answered.
            lifetime: seconds a finished row had waited at most.

        Returns:
            Its created_ts, expires, status and decided.
        """
        ts = self.moment(index, count)
        if self.opens(index, count):
            return {"created_ts": ts, "expires": self.now + DAY, "status": "pending", "decided": None}
        if index < stale:
            return {"created_ts": ts, "expires": ts + lifetime, "status": "pending", "decided": None}
        return {"created_ts": ts, "expires": ts + lifetime, "status": self.random.choice(("allowed", "denied", "ran")), "decided": self.record(ts + 5, {})["created"]}

    def asks(self) -> list[dict]:
        found = []
        for index in range(self.size.asks):
            state = self.waits(index, self.size.asks, self.size.stale, 60.0)
            fields = {"tool": "Bash", "command": f"{self.random.choice(COMMANDS)} {self.words(8)}", "cwd": "/repo", "session": self.session(), "agent": "", "agent_id": "", "bound": False, "raw": False, "call_key": f"{self.random.getrandbits(256):064x}", "closer_digest": "", "proof": None, "diff_files": None}
            found.append(self.record(state["created_ts"], {**fields, **state}))
        return found

    def decisions(self) -> list[dict]:
        found = []
        for index in range(self.size.decisions):
            state = self.waits(index, self.size.decisions, self.size.stale // 4, 600.0)
            options = [{"label": "Merge now", "description": self.words(8)}, {"label": "Wait", "description": self.words(8)}]
            answered = state["status"] != "pending"
            fields = {"agent": self.random.choice(PEOPLE), "question": self.words(10), "options": options, "recommended": "Merge now", "documents": [], "documents_sha256": "", "choice": "Merge now" if answered else None}
            found.append(self.record(state["created_ts"], {**state, **fields, "status": "decided" if answered else "pending"}))
        return found

    def messages(self) -> list[dict]:
        found = []
        for index in range(self.size.messages):
            denial = {"denial": {"reason": self.words(3)}} if index % 5 == 0 else {}
            name = self.random.choice(PEOPLE)
            fields = {"to": name, "address": name, "text": self.words(20), "upload": None, "voice": None, "voice_sha256": "", "class": "direct", "proof": {"payload": {"items": []}}, **denial}
            found.append(self.record(self.moment(index, self.size.messages), fields))
        return found

    def news(self) -> list[dict]:
        rows: list[dict] = []
        for index in range(self.size.news):
            ts = round(self.now - (SPAN if index < self.size.news * FRESH else DAY) * (1 - index / self.size.news) - 1, 3)
            row = {"ts": ts, "from": self.random.choice(PEOPLE), "to": [self.random.choice(PEOPLE)] if index % 4 else [], "text": self.words(45), "v": 2, "class": ("newsletter", "call", "receipt", "post")[index % 4]}
            if row["class"] == "receipt":
                row["call"] = rows[-1]["ts"]
            rows.append(row)
        return rows

    def history(self) -> list[dict]:
        kinds = ("test-nostack", "deploy", "build", "scan")
        return [
            {"id": f"q{index}", "name": self.random.choice(PEOPLE), "kind": self.random.choice(kinds), "workdir": f"/repo/.worktrees/feature/part-{index % 300}", "enqueued": ts, "start": ts + 5, "end": ts + 65, "exit": 0, "signature": self.words(3)}
            for index, ts in ((index, self.moment(index, self.size.history)) for index in range(self.size.history))
        ]

    def register(self) -> dict[str, dict]:
        found = {}
        for index in range(self.size.tasks):
            running = index % 60 == 0
            found[f"work/part-{index}"] = {"title": self.words(5), "status": "running" if running else "done", "worker": self.random.choice(PEOPLE), "workdir": f"/repo/.worktrees/feature/part-{index % 300}", "roles": {self.random.choice(PEOPLE): "RA", "Operator": "I"}, "description": self.words(20)}
        for index in range(self.size.live):
            found[f"operator/open-{index}"] = {"title": f"sudo systemctl restart part-{index}", "status": "open", "workdir": "/repo", "description": self.words(8), "check": "done", "roles": {self.random.choice(PEOPLE): "A", "Operator": "R"}}
        return found

    def claims(self) -> dict[str, dict]:
        return {
            f"work/part-{index}/claim.json": {"name": name, "session": session, "runtime": "claude", "since": self.record(self.now - 2 * HOLD, {})["created"], "beat": self.now - 30, "work": self.words(4)}
            for index, (session, name) in enumerate(self.sessions.items())
        }

    def seen(self) -> dict[str, dict]:
        return {f"radio-seen/{session}.json": {"radio": self.now - 60, "mail": self.now - HOLD} for session in self.sessions}

    def snapshot(self) -> dict:
        return {"written": self.now, "sessions": {session: {"name": name, "running": True, "status": "busy", "statusUpdatedAt": int(self.now * 1000)} for session, name in self.sessions.items()}}


def lines(rows: list[dict]) -> str:
    return "".join(f"{json.dumps(row)}\n" for row in rows)


def write_history(size: Size, state: Path, council: Path, now: float) -> Past:
    """Args:
        size: how many rows of each kind to write.
        state: the state directory of a hub that is not open yet.
        council: its council directory.
        now: the epoch second the history ends at.

    Returns:
        The history it wrote as the files the hub and the skills keep.
    """
    past = Past(size, now)
    for name, records in {"jobs": past.jobs(), "reviews": past.reviews(), "asks": past.asks(), "decisions": past.decisions(), "messages": past.messages()}.items():
        (state / f"{name}.json").write_text(json.dumps({record["id"]: record for record in records}, indent=1, sort_keys=True), encoding="utf-8")
    (state / "agent-sessions.json").write_text(json.dumps(past.snapshot()), encoding="utf-8")
    texts = {"news.jsonl": lines(past.news()), "queue-history.jsonl": lines(past.history()), "rasci.json": json.dumps(past.register()), **{name: json.dumps(data) for name, data in {**past.claims(), **past.seen()}.items()}}
    for name, text in texts.items():
        path = council / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return past
