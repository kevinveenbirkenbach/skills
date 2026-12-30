from __future__ import annotations

import datetime
import math
import time
from collections.abc import Iterable
from pathlib import Path

from .crons import outcome_of, queue_entries
from .errors import ToolError
from .fields import instant, single
from .frozen import derived
from .github import GITHUB, GITHUB_FILE, VERSION
from .records import epoch, iso_epoch, read_json
from .register import ENDED, REGISTER, read_register, status_of
from .routing import ROUTE_SCRIPT
from .skill_scripts import script_module

FLOW_ROUTE = "/api/flow"
KINDS = ("queue", "task", "row", "decision", "commit", "pr", "run")
STARTED_KINDS = ("queue", "task", "row", "run")
OPERATOR_KINDS = ("row", "decision", "commit")
QUANTILES = (("p50", 0.5), ("p85", 0.85), ("p95", 0.95))
MEASURES = ("flow", "wait", "work")
WINDOW = 30 * 86400
BAND_STEPS = 60
RECORDS_SHOWN = 5000
TITLE_CHARS = 160
OPERATOR_TASK = "operator/"
DECIDED = ("decided", "approved", "rejected", "withdrawn", "answered", "expired")
PR_DONE = ("merged", "closed")


def record(
    kind: str,
    ident: object,
    title: object,
    agent: object,
    times: tuple[float | None, float | None, float | None],
) -> dict | None:
    """Args:
        kind: one of KINDS.
        ident: the item's id.
        title: its one-line title.
        agent: the agent that owns it, "" for none.
        times: (entered, started, done) in epoch seconds, None where unknown;
            started is None for a kind outside STARTED_KINDS.

    Returns:
        The flow record {kind, id, title, agent, entered, started, done}; a
        start before entering or an end before the start or entering is
        dropped; None without an entering time.
    """
    entered, started, done = times
    if entered is None:
        return None
    started = (
        started
        if started is not None and started >= entered and kind in STARTED_KINDS
        else None
    )
    done = (
        done
        if done is not None and done >= (started if started is not None else entered)
        else None
    )
    return {
        "kind": kind,
        "id": str(ident)[:TITLE_CHARS],
        "title": str(title or ident)[:TITLE_CHARS],
        "agent": str(agent or "")[:TITLE_CHARS],
        "entered": entered,
        "started": started,
        "done": done,
    }


def measured(found: dict) -> dict:
    """Returns:
    found with wait (started less entered), work (done less started),
    flow (done less entered) and efficiency (work over flow), each None
    where a time it needs is missing; a kind without a start has flow
    only, never an efficiency.
    """
    entered, started, done = found["entered"], found["started"], found["done"]
    wait = None if started is None else started - entered
    work = None if started is None or done is None else done - started
    flow = None if done is None else done - entered
    efficiency = None if work is None or not flow else round(work / flow, 4)
    return {**found, "wait": wait, "work": work, "flow": flow, "efficiency": efficiency}


def percentile(values: list[float], share: float) -> float | None:
    """Returns:
    The nearest-rank percentile share (0 < share <= 1) of values, None
    for none.
    """
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(round(share * len(ordered), 9)) - 1)]


def spread(values: list[float]) -> dict:
    return {
        "n": len(values),
        **{name: percentile(values, share) for name, share in QUANTILES},
    }


def summary(records: Iterable[dict]) -> dict:
    """Args:
        records: measured() flow records.

    Returns:
        Per kind found and "all": {flow, wait, work, efficiency, n}, each of
        flow, wait and work spread() of the finished records holding it, and
        efficiency the p50 of their efficiencies; the one function every view
        reads its p50, p85 and p95 from.
    """
    groups: dict[str, list[dict]] = {}
    for found in records:
        if found["done"] is None:
            continue
        groups.setdefault(found["kind"], []).append(found)
        groups.setdefault("all", []).append(found)
    return {
        kind: {
            **{
                measure: spread(
                    [found[measure] for found in rows if found[measure] is not None]
                )
                for measure in MEASURES
            },
            "efficiency": percentile(
                [
                    found["efficiency"]
                    for found in rows
                    if found["efficiency"] is not None
                ],
                0.5,
            ),
            "n": len(rows),
        }
        for kind, rows in groups.items()
    }


def chosen(
    records: Iterable[dict],
    kinds: tuple[str, ...],
    agent: str | None,
    span: tuple[float, float],
) -> list[dict]:
    """Returns:
    The records of kinds (and agent, when given) that overlap span: they
    entered before its end and were not done before its start.
    """
    begin, end = span
    return [
        found
        for found in records
        if found["kind"] in kinds
        and (agent is None or found["agent"] == agent)
        and found["entered"] <= end
        and (found["done"] is None or found["done"] >= begin)
    ]


def bands(records: list[dict], span: tuple[float, float], steps: int) -> list[dict]:
    """Returns:
    steps + 1 points {t, queued, running, done} evenly over span: at t,
    queued counts the records entered but not started or done, running
    those started but not done, done those done since the span began;
    a record of a kind without a start runs from entering.
    """
    begin, end = span
    width = (end - begin) / steps if steps else 0
    points = []
    for step in range(steps + 1):
        t = begin + step * width
        counts = {"queued": 0, "running": 0, "done": 0}
        for found in records:
            if found["entered"] > t:
                continue
            if found["done"] is not None and found["done"] <= t:
                counts["done"] += found["done"] >= begin
            elif (
                found["started"] is not None
                and found["started"] <= t
                or found["kind"] not in STARTED_KINDS
            ):
                counts["running"] += 1
            else:
                counts["queued"] += 1
        points.append({"t": t, **counts})
    return points


def queue_records(history: list[dict], live: list[tuple[dict, float]]) -> list[dict]:
    """Args:
        history: the queue-history.jsonl rows; a row carries enqueued and
            name since 333 (queue.py finished()), an older one enters at its
            start.
        live: queue_entries() of queue.json, (entry, enqueue time).

    Returns:
        One record per finished history row and per entry still waiting or
        running; a settled entry counts through its history row.
    """
    found = []
    for row in history:
        start, end = epoch(row.get("start")), epoch(row.get("end"))
        entered = epoch(row.get("enqueued"))
        found.append(
            record(
                "queue",
                row.get("id"),
                row.get("signature") or row.get("kind"),
                row.get("name"),
                (start if entered is None else entered, start, end),
            )
        )
    for entry, created in live:
        if outcome_of(entry) is not None:
            continue
        started = (
            epoch(entry.get("granted")) if entry.get("status") == "active" else None
        )
        found.append(
            record(
                "queue",
                entry.get("id"),
                entry.get("title") or entry.get("cmd") or entry.get("kind"),
                entry.get("name"),
                (created, started, None),
            )
        )
    return [one for one in found if one is not None]


def task_records(tasks: dict[str, dict]) -> list[dict]:
    """Returns:
    One record per register task but the operator rows' mirrors: entered
    at created (rasci.py since 333), else at its start; done at its end
    once ended.
    """
    found = []
    for task, row in tasks.items():
        if task.startswith(OPERATOR_TASK):
            continue
        started = iso_epoch(row.get("start"))
        created = iso_epoch(row.get("created"))
        done = iso_epoch(row.get("end")) if status_of(row) in ENDED else None
        found.append(
            record(
                "task",
                task,
                row.get("title") or row.get("objective"),
                row.get("worker"),
                (started if created is None else created, started, done),
            )
        )
    return [one for one in found if one is not None]


def run_records(lines: Iterable[dict]) -> list[dict]:
    """Args:
        lines: the run lines log.py run_lines() reads, the same lines the
            routing evidence (log.py tasks()) takes its minutes from.

    Returns:
        One record per line of kind "run": done at its time, started
        minutes earlier, entered at the start (no wait), owned by the line's
        agent when it names one, else by none; a line that is not a run line
        or lacks a time or minutes is skipped.
    """
    found = []
    for line in lines:
        if not isinstance(line, dict) or line.get("kind") != "run":
            continue
        minutes, done = line.get("minutes"), iso_epoch(line.get("time"))
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int | float)
            or minutes < 0
            or done is None
        ):
            continue
        started = done - minutes * 60
        found.append(
            record(
                "run",
                f"{line.get('session')}/{line.get('description')}",
                line.get("description") or line.get("task"),
                line.get("agent"),
                (started, started, done),
            )
        )
    return [one for one in found if one is not None]


def row_records(jobs: list[dict]) -> list[dict]:
    found = (
        record(
            "row",
            job.get("id"),
            job.get("title") or job.get("task"),
            job.get("agent"),
            (
                epoch(job.get("created_ts")),
                epoch(job.get("started")),
                epoch(job.get("finished")),
            ),
        )
        for job in jobs
    )
    return [one for one in found if one is not None]


def card_records(kind: str, cards: list[dict], title: str) -> list[dict]:
    """Returns:
    One record of kind per decision or commit card: entered when asked,
    done when picked; such a card has no start.
    """
    found = []
    for card in cards:
        entered = epoch(card.get("created_ts")) or iso_epoch(card.get("created"))
        done = iso_epoch(card.get("decided")) if card.get("status") in DECIDED else None
        found.append(
            record(
                kind,
                card.get("id"),
                card.get(title),
                card.get("agent"),
                (entered, None, done),
            )
        )
    return [one for one in found if one is not None]


def measured_jobs(jobs: list[dict]) -> list[dict]:
    return [measured(one) for one in row_records(jobs)]


def measured_decisions(decisions: list[dict]) -> list[dict]:
    return [measured(one) for one in card_records("decision", decisions, "question")]


def measured_commits(reviews: list[dict]) -> list[dict]:
    return [measured(one) for one in card_records("commit", reviews, "title")]


def pr_records(folder: Path) -> list[dict]:
    """Args:
        folder: the kept directory holding github.json, as github.served()
            reads it.

    Returns:
        One record per pull request github.json knows: entered at its created
        time or its first logged event, done at its merged or closed event.
    """
    data = read_json(folder / GITHUB_FILE)
    data = data if isinstance(data, dict) and data.get("version") == VERSION else {}
    opened: dict[str, float] = {}
    closed: dict[str, float] = {}
    titles: dict[str, str] = {}
    for item in data.get("prs") if isinstance(data.get("prs"), list) else []:
        if (
            isinstance(item, dict)
            and isinstance(item.get("url"), str)
            and (created := iso_epoch(item.get("created"))) is not None
        ):
            opened[item["url"]], titles[item["url"]] = (
                created,
                str(item.get("title") or item["url"]),
            )
    for event in data.get("events") if isinstance(data.get("events"), list) else []:
        if (
            not isinstance(event, dict)
            or event.get("kind") != "pr"
            or not isinstance(event.get("url"), str)
            or (ts := epoch(event.get("ts"))) is None
        ):
            continue
        url = event["url"]
        opened[url] = min(opened.get(url, ts), ts)
        titles.setdefault(url, str(event.get("title") or url))
        if event.get("event") in PR_DONE:
            closed[url] = max(closed.get(url, ts), ts)
    found = (
        record("pr", url, titles[url], "", (entered, None, closed.get(url)))
        for url, entered in opened.items()
    )
    return [one for one in found if one is not None]


def kinds_of(query: dict[str, list[str]]) -> tuple[str, ...]:
    text = single(query, "kinds")
    if text is None or text == "":
        return KINDS
    picked = tuple(dict.fromkeys(part for part in text.split(",") if part))
    unknown = [part for part in picked if part not in KINDS]
    if unknown:
        raise ToolError(f"kinds takes a comma list of {', '.join(KINDS)}")
    return picked


def day_start(now: float) -> float:
    return (
        datetime.datetime.fromtimestamp(now)
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .timestamp()
    )


class FlowTiming:
    def spawn_lines(self) -> list[dict]:
        """Returns:
        log.py run_lines() of the installed kvb-org-perform over the hub's
        spawn log (spawn_log()), the one reader the routing evidence
        shares; [] while the router or the log is missing.
        """
        route = script_module(self.scripts.skills / ROUTE_SCRIPT)
        try:
            return self.spawn_log(route).run_lines() if route is not None else []
        except (OSError, ValueError, AttributeError, ImportError):
            return []

    def flow_records(self) -> list[dict]:
        """Returns:
        measured() flow records of every queue job, register task,
        operator row, decision card, commit card, pull request and
        subagent run the hub knows, one per item.
        """
        queue = queue_records(
            self.history.rows(), queue_entries(self.council, self.history.rows)
        )
        tasks = task_records(read_register(self.council / REGISTER))
        return [
            *map(measured, queue + tasks),
            *derived(self.jobs.rows(), measured_jobs),
            *derived(self.decisions.rows(), measured_decisions),
            *derived(self.reviews.rows(), measured_commits),
            *map(measured, pr_records(self.kept / GITHUB)),
            *map(measured, run_records(self.spawn_lines())),
        ]

    def flow_view(self, query: dict[str, list[str]]) -> dict:
        """Args:
            query: from and to (epoch seconds; to defaults to now, from to
                WINDOW before it), kinds (comma list of KINDS, all when left
                out) and agent (only that agent's items).

        Returns:
            {kinds, since, until, records, summary, bands}: the chosen()
            records, the newest RECORDS_SHOWN by entering, their summary()
            and the cumulative flow bands() over the span.
        """
        now = time.time()
        end = instant(query, "to")
        end = now if end is None else min(end, now)
        begin = instant(query, "from")
        begin = end - WINDOW if begin is None else begin
        if begin > end:
            raise ToolError("from must not lie after to")
        picked = chosen(
            self.flow_records(), kinds_of(query), single(query, "agent"), (begin, end)
        )
        picked = sorted(picked, key=lambda found: found["entered"])[-RECORDS_SHOWN:]
        return {
            "kinds": list(KINDS),
            "since": begin,
            "until": end,
            "records": picked,
            "summary": summary(picked),
            "bands": bands(picked, (begin, end), BAND_STEPS),
        }

    def flow_today(self, now: float) -> dict | None:
        """Returns:
        summary() of the queue jobs done since today's local midnight,
        the centre of the queue clock (316); None while none is done.
        """
        begin = day_start(now)
        ended = [
            row
            for row in self.history.rows()
            if (end := epoch(row.get("end"))) is not None and end >= begin
        ]
        done = [
            measured(one)
            for one in queue_records(ended, [])
            if one["done"] is not None and one["done"] >= begin
        ]
        return summary(done).get("queue")
