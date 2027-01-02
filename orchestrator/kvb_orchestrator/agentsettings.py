from __future__ import annotations

import datetime
import time
from collections import Counter
from typing import TYPE_CHECKING

from .errors import ToolError
from .fields import decode, expect
from .flowtime import task_records
from .jobs import LINES_JOB, argv_items
from .records import read_json
from .register import REGISTER, read_register
from .signed import agentlines, agentstart, signing

if TYPE_CHECKING:
    from pathlib import Path

LINES_ROUTE = "/api/agent-settings"
DAYS_ROUTE = "/api/agent-days"
LINES_READS = {LINES_ROUTE: "agent_lines", DAYS_ROUTE: "agent_days"}
LINES_TASK = "agent-settings"
DAILY = "resources/daily.json"
HARNESS = "claude-code"
DAY = 86400.0
SPAN = 7
ANY = ""
SUMMED = ("steps", "cost", "unpriced", "pauses", "paused", "stood", "failures")
LAST = ("folder", "model", "effort", "size")
NOT_MEASURED = "nothing is measured yet: kvb-orchestrator-tokens.timer measures every hour"
DAMAGED = "the measurement {} cannot be read; move it away and the next run measures anew"


def lines_request(raw: object) -> bool:
    return isinstance(raw, list) and bool(raw) and all(isinstance(entry, dict) and entry.get("kind") == LINES_JOB for entry in raw)


def shown_command(argv: list[str]) -> str:
    return " ".join(["agentlines.py", *argv])


def day_of(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).date().isoformat()


def noon(day: str) -> float:
    return datetime.datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp()


def days_to(last: str, count: int) -> list[str]:
    """Returns:
        The count days up to last, the newest first.
    """
    return [day_of(noon(last) - step * DAY) for step in range(count)]


def measurement(path: Path) -> dict:
    """Args:
        path: the report of context.py --daily --out.

    Returns:
        {"at", "until", "beaten", "rows", "problem"}: the report, without a
        row and with the reason in problem while there is none.
    """
    none = {"at": None, "until": "", "beaten": {}, "rows": [], "problem": NOT_MEASURED if not path.exists() else DAMAGED.format(path)}
    held = read_json(path)
    if not isinstance(held, dict) or not all(isinstance(held.get(key), kind) for key, kind in (("until", str), ("beaten", dict), ("rows", list))):
        return none
    return {**{key: held[key] for key in ("until", "beaten", "rows")}, "at": held.get("at"), "problem": ""}


def together(rows: list[dict]) -> dict:
    """Args:
        rows: rows of the measurement of one agent on one day, one per
            session.

    Returns:
        Their sums with the tokens in all, and LAST of the one with the most
        steps.
    """
    most = max(rows, key=lambda row: row["steps"])
    return {**{key: sum(row[key] for row in rows) for key in SUMMED}, "tokens": sum(sum(row["tokens"].values()) for row in rows), **{key: most[key] for key in LAST}}


class AgentSettings:
    def lines_kept(self) -> tuple[dict, str]:
        """Returns:
            agentlines.read() of the host-only root, which the hub cannot
            write, and "", or no line and why the
            file cannot be read.
        """
        try:
            return agentlines.read(self.kept), ""
        except LookupError as error:
            return agentlines.empty(), str(error)

    def starting_line(self, task: str) -> str:
        """Returns:
            In words the line an agent the hub starts for task would get.
        """
        lines, problem = self.lines_kept()
        return problem or agentlines.words(agentlines.chosen(lines, agentstart.agent_name(task), agentlines.HUB))

    def agent_named(self, name: str, at: float) -> str:
        """Returns:
            The name the agent goes by now that was called name at that time.
        """
        return self.names.directory().current(name, at) or name

    def finished_tasks(self) -> Counter[tuple[str, str]]:
        """Returns:
            Per day and agent how many tasks of the register ended.
        """
        found: Counter[tuple[str, str]] = Counter()
        for record in task_records(read_register(self.council / REGISTER)):
            if record["done"] is not None and record["agent"]:
                found[day_of(record["done"]), self.agent_named(record["agent"], record["done"])] += 1
        return found

    def measured_agents(self, found: dict) -> dict[tuple[str, str], dict]:
        """Args:
            found: measurement().

        Returns:
            Per day and agent together() of its sessions. A session no name
            is known for stands under "" and its id, so none is lost.
        """
        directory = self.names.directory()
        groups: dict[tuple[str, str], list[dict]] = {}
        for row in found["rows"]:
            groups.setdefault((row["day"], directory.now(row["session"]) or row["session"]), []).append(row)
        return {key: together(rows) for key, rows in groups.items()}

    def agent_days(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"at", "problem", "days"}: per day of SPAN, the newest first,
            {"day", "agents"}: per agent {"agent", "measured", "finished"},
            measured together() or None for one that only finished work. A day
            the measurement did not reach has agents None.
        """
        expect(query, ())
        found = measurement(self.kept / DAILY)
        measured, finished = self.measured_agents(found), self.finished_tasks()
        first = min((row["day"] for row in found["rows"]), default="")
        days = []
        for day in days_to(day_of(time.time()), SPAN):
            names = sorted({agent for on, agent in (*measured, *finished) if on == day})
            rows = [{"agent": name, "measured": measured.get((day, name)), "finished": finished[day, name]} for name in names]
            days.append({"day": day, "agents": rows if first and first <= day <= found["until"] else None})
        return {"at": found["at"], "problem": found["problem"], "days": days}

    def agent_facts(self, found: dict) -> dict[str, dict]:
        """Args:
            found: measurement().

        Returns:
            Per agent what it ran with on its last measured day: "day",
            together() of it and "beaten", the settings files that beat a
            line in its folder.
        """
        facts: dict[str, dict] = {}
        for (day, name), row in sorted(self.measured_agents(found).items()):
            facts[name] = {"day": day, **row, "beaten": found["beaten"].get(row["folder"])}
        return facts

    def agent_lines(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"lines", "problem", "models", "efforts", "sizes", "agents",
            "beaten", "measured"}: the signed lines and why they
            cannot be read, what a line may hold, agent_facts(), the settings
            files that beat a line anywhere, and whether and when it was
            measured.
        """
        expect(query, ())
        lines, problem = self.lines_kept()
        found = measurement(self.kept / DAILY)
        return {
            "lines": lines, "problem": problem, "models": self.harness_models().get(HARNESS, []), "efforts": list(agentlines.EFFORTS), "sizes": list(agentlines.SIZES), "agents": self.agent_facts(found),
            "beaten": found["beaten"].get(ANY), "measured": {key: found[key] for key in ("at", "problem")},
        }

    def lines_changes(self, raw: object) -> list[dict]:
        """Args:
            raw: the page's items, each {"kind", "argv"}.

        Returns:
            The signed items, one per line that changes.

        Raises:
            ToolError: a shape agentlines.argv_of() refuses, two changes of
                one line, a model the one table of models does not name, or a
                line more than the file takes (agentlines.changed()).
        """
        items = argv_items(raw, lambda argv: agentlines.item_of(agentlines.argv_of(argv)), "agent settings change")
        places = [tuple(item["argv"][1:3]) for item in items]
        if len(set(places)) < len(places):
            raise ToolError("two changes of one line: the one that counts is not clear")
        known = [model for harness, models in self.harness_models().items() if harness == HARNESS for model in models]
        for item in items:
            model = agentlines.told(item["argv"]).get("model")
            if model is not None and model not in known:
                raise ToolError(f"{model} is in no table of the models: Controls › Models and the routing matrix name {', '.join(known) if known else 'none'}")
        self.lines_after(items)
        return items

    def lines_after(self, items: list[dict]) -> dict:
        """Returns:
            The lines as the changes of items would leave them.

        Raises:
            ToolError: there would be more than the file takes.
        """
        lines, _ = self.lines_kept()
        try:
            for item in items:
                lines = agentlines.changed(lines, item["argv"])
        except signing.Refused as error:
            raise ToolError(str(error)) from None
        return lines

    def save_agent_lines(self, body: bytes) -> dict:
        """Args:
            body: {"items", "proof"}: the changed lines, signed with the
                passkey.

        Returns:
            {"jobs": ids, "status": "queued"} (queued_changes()). The runner
            writes the file, nothing here does.
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = self.lines_changes(payload["items"])
        proof = self.proven(payload["proof"], items)
        return self.queued_changes(items, proof, LINES_JOB, LINES_TASK, shown_command)
