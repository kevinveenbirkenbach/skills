from __future__ import annotations

import functools
import time
from collections import Counter

from .asking import dialog_state
from .choosing import answered
from .council import MAYDAY_ACTIVE, NEWS, read_claims, sessions
from .crons import cron_event
from .errors import Missing, ToolError
from .events import event, event_filters, wanted
from .fields import instant, single, whole
from .github import GITHUB, events_served
from .jobs import cli_marks, row_blocked
from .names import Directory
from .receipts import read_of
from .records import digest, iso_epoch
from .register import REGISTER, adder, operator_rows, read_register
from .sharedrows import message_window, read_rows
from .signed import signing
from .takingback import withdrawal
from .transcripts import STREAM_CUT, STREAM_KINDS, matches

STREAM_LIMIT = 2000
EVENT_LIMIT = 3000
MESSAGE_DIGEST = 16
WARNED_KEPT = 4096


def message_ids(rows: list[dict]) -> list[str]:
    """Args:
        rows: message_rows() of any window.

    Returns:
        The id of each message, in order. It hangs on the message alone, so
        no other message that comes or goes changes it; only equal messages
        of one moment are numbered.
    """
    seen: Counter[str] = Counter()
    found = []
    for row in rows:
        words = digest("\0".join((row["from"], *row["to"], row["class"], row["text"])))[:MESSAGE_DIGEST]
        name = f"radio:{row['ts']}:{words}"
        found.append(f"{name}:{seen[name]}" if seen[name] else name)
        seen[name] += 1
    return found


@functools.lru_cache(maxsize=WARNED_KEPT)
def warned(command: str) -> tuple[str, ...]:
    """Returns:
        signing.warnings() of command, which its text alone decides.
    """
    return tuple(signing.warnings(command))


class Timeline:
    def stream(self, query: dict[str, list[str]]) -> dict:
        self.transcripts.refresh()
        names = sessions(read_claims(self.council))
        wanted = single(query, "kind")
        kinds = None if not wanted else set(wanted.split(","))
        if kinds is not None and not kinds <= set(STREAM_KINDS):
            raise ToolError(f"kind must be a comma list of {', '.join(STREAM_KINDS)}")
        filters = {
            "agent": single(query, "agent") or "",
            "session": single(query, "session") or "",
            "kinds": kinds,
            "q": (single(query, "q") or "").lower(),
            "begin": instant(query, "from"),
            "end": instant(query, "to"),
        }
        limit = min(whole(query, "limit") or STREAM_LIMIT, STREAM_LIMIT)
        picked = [
            {**entry, "agent": names.get(entry["session"], ""), "text": entry["text"][:STREAM_CUT], "truncated": len(entry["text"]) > STREAM_CUT}
            for entry in self.transcripts.since(whole(query, "after") or 0)
            if matches(entry, names.get(entry["session"], ""), filters)
        ]
        picked.sort(key=lambda entry: (entry["ts"], entry["id"]))
        return {"entries": picked[-limit:], "last": self.transcripts.last(), "sessions": names}

    def entry(self, entry_id: int) -> dict:
        record = self.transcripts.entry(entry_id)
        if record is None:
            raise Missing(str(entry_id))
        return {"id": record["id"], "text": record["text"]}

    def timeline(self, begin: float, end: float, now: float, tasks: dict[str, dict], claims: list[dict], radio: list[dict], directory: Directory) -> list[dict]:
        rows = []
        inlined = self.inlined(radio, (begin, end), now)
        messages = message_window(radio, begin, end)
        for ident, row in zip(message_ids(messages), messages, strict=True):
            alarm = row["class"] in ("mayday", "pan-pan") and row["ts"] >= end - MAYDAY_ACTIVE
            reached = directory.reached(row)
            title = f"{reached['from_now'] or '?'} → {', '.join(reached['to_now']) or 'all'}"
            read = read_of(inlined, row["ts"])
            ref = {"to": row["to"], "to_now": reached["to_now"], "class": row["class"], "targets": [directory.key(name, row["ts"]) for name in row["to"]], **read}
            rows.append(event({"id": ident, "ts": row["ts"], "kind": "radio", "part": row["class"], **directory.who(row["from"], row["ts"]), "title": title, "text": row["text"], "waiting": alarm, "ref": ref,
                               "from": row["from"], "principal": bool(row.get("principal"))}))
        for review in self.reviews.rows():
            created = iso_epoch(review["created"]) or now
            if created <= end and (review["status"] == "pending" or created >= begin):
                ref = {key: review.get(key, "") for key in ("id", "status", "gate", "score", "branch", "worktree", "tree", "files", "withdrawn_reason", "withdrawn_by")}
                rows.append(event({"id": f"review:{review['id']}", "ts": created, "kind": "review", **directory.who(review.get("agent", ""), created), "title": review["title"], "text": review["notes"][:STREAM_CUT], "waiting": review["status"] == "pending", "ref": ref}))
        for ask in self.asks.rows():
            status = dialog_state(ask, now)
            if ask["created_ts"] <= end and (status == "pending" or ask["created_ts"] >= begin):
                ref = {"id": ask["id"], "status": status, "cwd": ask["cwd"], "tool": ask["tool"], "warnings": list(warned(ask["command"])), "reason": ask.get("reason", "")}
                who = {"agent": directory.at(ask["session"], ask["created_ts"]), "now": directory.now(ask["session"]), "session": ask["session"]}
                rows.append(event({"id": f"ask:{ask['id']}", "ts": ask["created_ts"], "kind": "ask", **who, "title": ask["tool"], "text": ask["command"], "waiting": status == "pending", "ref": ref}))
        for decision in self.decisions.rows():
            status = dialog_state(decision, now)
            if decision["created_ts"] <= end and (status == "pending" or decision["created_ts"] >= begin):
                ref = {**{key: decision.get(key, "") for key in ("id", "choice", "recommended", "options")}, "status": status, **withdrawal(decision)}
                text = " · ".join(option["label"] for option in decision["options"])
                who = directory.who(decision["agent"], decision["created_ts"])
                rows.append(event({"id": f"decision:{decision['id']}", "ts": decision["created_ts"], "kind": "decision", **who, "title": decision["question"][:300], "text": text, "waiting": status == "pending", "ref": ref}))
        reasons = self.blocked_rows(self.jobs.rows(), cli_marks(tasks), now)
        for row in operator_rows(tasks):
            first = self.watch.first(row["task"], now)
            if first <= end:
                answer = self.answers.get(row["task"])
                ref = {**{key: row[key] for key in ("task", "directory", "check", "status")}, "blocked": row_blocked(row, reasons), "answered": answer["label"] if answered(answer, row) else ""}
                rows.append(event({"id": f"operator:{row['task']}", "ts": first, "kind": "operator", **directory.who(adder(tasks[row["task"]]), first), "title": row["command"], "text": row["why"], "waiting": True, "ref": ref}))
        rows += [{**change, **directory.who(change["agent"], change["ts"])} for change in self.watch.listed() if begin <= change["ts"] <= end]
        rows += [cron_event(cron, directory) for cron in self.schedules(claims, now) if cron["created"] <= end and (cron["active"] or cron["created"] >= begin)]
        rows += [row for row in self.log.listed() if begin <= row["ts"] <= end]
        rows += [event(row) for row in events_served(self.kept / GITHUB, (begin, end))]
        rows += directory.renames(begin, end)
        return sorted(rows, key=lambda row: (row["ts"], row["id"]))

    def events(self, query: dict[str, list[str]]) -> dict:
        now = time.time()
        begin, end = self.span(query, now)
        filters = event_filters(query)
        limit = min(whole(query, "limit") or EVENT_LIMIT, EVENT_LIMIT)
        after = whole(query, "after") or 0
        self.transcripts.refresh()
        claims = read_claims(self.council)
        news = read_rows(self.council / NEWS)
        directory = self.directory(claims, news, now)
        filters["aliases"] = directory.aliases(filters["agent"]) if filters["agent"] else set()
        tasks = read_register(self.council / REGISTER)
        self.watch.see(tasks, now)
        rows = [row for row in self.timeline(begin, end, now, tasks, claims, news, directory) if wanted(row, filters)]
        live = instant(query, "to") is None
        entries = []
        for entry in self.transcripts.since(after) if "transcript" in filters["kinds"] else []:
            shaped = event({
                "id": f"transcript:{entry['id']}", "ts": entry["ts"], "kind": "transcript", "part": entry["kind"], "agent": directory.at(entry["session"], entry["ts"]),
                "now": directory.now(entry["session"]), "session": entry["session"], "sub": entry["sub"], "title": entry["kind"], "text": entry["text"][:STREAM_CUT],
                "ref": {"entry": entry["id"], "truncated": len(entry["text"]) > STREAM_CUT},
            })
            if entry["ts"] >= begin and (live or entry["ts"] <= end) and wanted(shaped, filters):
                entries.append(shaped)
        return {"events": rows[-limit:], "entries": entries[-limit:], "last": self.transcripts.last(), "sessions": sessions(claims)}
