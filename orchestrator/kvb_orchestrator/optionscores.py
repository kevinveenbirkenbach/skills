from __future__ import annotations

import argparse
import json
import posixpath
import re
import time

from .assisting import KIND as ASSIST_KIND
from .council import agent
from .errors import ToolError
from .records import epoch, iso_epoch
from .register import ENDED, REGISTER, read_register, status_of
from .scores import journal
from .skill_scripts import script_module

SCORE_SCRIPT = "kvb-check-score/scripts/score.py"
METRICS = ("fix", "break", "security", "tokens", "speed", "coverage", "legal")
FORMULA = ("fix", "break", "tokens", "speed", "security")
POSITIVE = ("tokens", "speed")
JOURNAL_KEYS = {"fix": "fix", "break": "break", "security": "security", "tokens": "tokens", "speed": "velocity"}
REASON_LIMIT = 300
SOURCES = ("agent", "journal", "model")
FILL_TASK = "hub/score-fill"
REPLY = re.compile(r"\{.*\}", re.DOTALL)


def checked_value(metric: str, entry: object) -> dict:
    if not isinstance(entry, dict) or set(entry) != {"value", "reason"}:
        raise ToolError(f"scores: {metric} takes {{value, reason}}")
    value, reason = entry["value"], entry["reason"]
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 100 or (metric in POSITIVE and value <= 0):
        raise ToolError(f"scores: {metric} takes a value from {'above 0' if metric in POSITIVE else '0'} to 100")
    if not isinstance(reason, str) or len(reason) > REASON_LIMIT:
        raise ToolError(f"scores: the reason of {metric} is text of at most {REASON_LIMIT} characters")
    return {"value": float(value), "reason": reason.strip()}


def checked_scores(raw: object, labels: list[str]) -> dict[str, dict[str, dict]]:
    """Args:
        raw: the decision_request scores: option label to metric to
            {value 0-100, reason}.
        labels: the option labels.

    Returns:
        The scores per label, every metric of METRICS only; raises ToolError
        for an unknown label or metric, a value outside 0-100 (tokens and
        speed above 0, as score.py divides by them) or a reason too long.
    """
    if not isinstance(raw, dict):
        raise ToolError("scores: takes option label to metric to {value, reason}")
    found = {}
    for label, metrics in raw.items():
        if label not in labels:
            raise ToolError(f"scores: {str(label)[:40]!r} is no option label")
        if not isinstance(metrics, dict) or not metrics:
            raise ToolError(f"scores: {label[:40]!r} takes metric to {{value, reason}}")
        unknown = sorted(set(metrics) - set(METRICS))
        if unknown:
            raise ToolError(f"scores: unknown metric {unknown[0][:20]!r}; one of {', '.join(METRICS)}")
        found[label] = {metric: checked_value(metric, entry) for metric, entry in metrics.items()}
    return found


def overall(score_module: object, scores: dict[str, dict]) -> int | None:
    """Returns:
        score.py's score over the FORMULA metrics, None while one is missing
        or score.py does not load.
    """
    if score_module is None or any(metric not in scores for metric in FORMULA):
        return None
    value = {metric: scores[metric]["value"] for metric in FORMULA}
    args = argparse.Namespace(fix=value["fix"], risk=value["break"], efficiency=value["tokens"], speed=value["speed"], security=(value["security"], ""))
    return score_module.score(args)


def gaps(options: list[dict]) -> dict[str, list[str]]:
    return {option["label"]: missing for option in options if (missing := [metric for metric in METRICS if metric not in option.get("scores", {})])}


def open_tasks(tasks: dict[str, dict], asker: str) -> list[dict]:
    """Args:
        tasks: the register's task rows.
        asker: the agent that asks the decision.

    Returns:
        The open register tasks with a workdir whose worker is asker, both
        read by council.agent(); none for an empty asker.
    """
    name = agent(asker)
    return [row for row in tasks.values() if name and agent(row.get("worker")) == name and status_of(row) not in ENDED and isinstance(row.get("workdir"), str)]


def place(task: dict) -> tuple[str, str, float] | None:
    """Args:
        task: a register task as open_tasks() returns it.

    Returns:
        (workdir, branch, start in epoch seconds) of task; None when its
        workdir is not absolute and normalised, it names no branch or its
        start does not parse.
    """
    workdir, branch, start = task["workdir"], task.get("branch"), iso_epoch(task.get("start"))
    if not workdir.startswith("/") or posixpath.normpath(workdir) != workdir:
        return None
    return (workdir, branch, start) if isinstance(branch, str) and branch and start is not None else None


def task_rows(rows: list[dict], task: dict) -> list[dict]:
    """Args:
        rows: score journal rows.
        task: a register task as open_tasks() returns it.

    Returns:
        The rows whose path is the place() workdir of task, whose branch is
        its branch and whose time lies after its start; none without a
        place().
    """
    found = place(task)
    if found is None:
        return []
    workdir, branch, start = found
    return [row for row in rows if (row.get("path"), row.get("branch")) == (workdir, branch) and (moment := epoch(row.get("time"))) is not None and moment > start]


def journal_row(rows: list[dict], tasks: dict[str, dict], asker: str) -> dict | None:
    """Args:
        rows: the score journal rows, as scores.journal() reads them.
        tasks: the register's task rows.
        asker: the agent that asks the decision.

    Returns:
        The newest row authored by asker (both read by council.agent()) of
        the one open_tasks() entry whose task_rows() hold any; None when no
        entry or more than one does, or for an empty asker.
    """
    name = agent(asker)
    mine = [row for row in rows if name and agent(row.get("author")) == name]
    matched = [found for task in open_tasks(tasks, name) if (found := task_rows(mine, task))]
    return max(matched[0], key=lambda row: epoch(row["time"])) if len(matched) == 1 else None


def journal_scores(row: dict | None) -> dict[str, dict]:
    """Args:
        row: a score journal row as journal_row() returns it, or None.

    Returns:
        Metric to {value, reason} for each JOURNAL_KEYS value of row that
        checked_value() takes; a value the row lacks, a dash or new (null),
        or one outside the metric's range is left out; none for None.
    """
    if row is None:
        return {}
    commit = f" {row['sha']}" if isinstance(row.get("sha"), str) else ""
    reason = f"score journal: {row['path']}{commit}"[:REASON_LIMIT]
    found = {}
    for metric, key in JOURNAL_KEYS.items():
        try:
            found[metric] = checked_value(metric, {"value": row["values"].get(key), "reason": reason})
        except ToolError:
            continue
    return found


def fill_prompt(question: str, options: list[dict], missing: dict[str, list[str]]) -> str:
    asked = {label: metrics for label, metrics in missing.items()}
    lines = [
        "Score the options of a decision. Answer one JSON object only: option label to metric to {\"value\": 0-100, \"reason\": one sentence}.",
        "fix: confidence it works; break: risk it breaks something else; security: 100 safe; tokens and speed: percent of today's cost and time, above 0;",
        "coverage: test coverage kept; legal: licence and law fit. Score only the metrics asked.",
        f"Question: {question[:300]}",
        *(f"Option {option['label'][:80]}: {option.get('description', '')[:200]}" for option in options),
        f"Asked: {json.dumps(asked)}",
    ]
    return "\n".join(lines)


def fill_reply(output: str, missing: dict[str, list[str]]) -> dict[str, dict[str, dict]]:
    """Returns:
        Of the model's answer, the valid {value, reason} of each asked gap;
        an answer that is no JSON object, or any entry outside the asked gaps
        or 0-100, is dropped.
    """
    text = output
    try:
        envelope = json.loads(output)
    except ValueError:
        envelope = None
    if isinstance(envelope, dict) and isinstance(envelope.get("result"), str):
        text = envelope["result"]
    found = REPLY.search(text)
    try:
        answer = json.loads(found[0]) if found else {}
    except ValueError:
        answer = {}
    filled = {}
    for label, metrics in missing.items():
        given = answer.get(label) if isinstance(answer, dict) else None
        for metric in metrics:
            entry = given.get(metric) if isinstance(given, dict) else None
            try:
                filled.setdefault(label, {})[metric] = checked_value(metric, {"value": entry["value"], "reason": str(entry["reason"])[:REASON_LIMIT]})
            except (ToolError, TypeError, KeyError):
                continue
    return {label: metrics for label, metrics in filled.items() if metrics}


class OptionScoring:
    def score_module(self) -> object:
        return script_module(self.scripts.skills / SCORE_SCRIPT)

    def scored(self, options: list[dict]) -> list[dict]:
        module = self.score_module()
        return [{**option, "overall": overall(module, option.get("scores", {}))} for option in options]

    def record_scores(self, decision_id: str, asker: str, scores: dict[str, dict[str, dict]], source: str) -> None:
        for label, metrics in scores.items():
            for metric, entry in metrics.items():
                self.audit.append("score.set", asker if source == "agent" else source, f"decision:{decision_id}", {"option": label, "metric": metric, **entry, "source": source})

    def score_options(self, parsed: list[dict], raw: object) -> list[dict]:
        scores = checked_scores(raw, [option["label"] for option in parsed])
        return self.scored([{**option, **({"scores": {metric: {**entry, "source": "agent"} for metric, entry in scores[option["label"]].items()}} if option["label"] in scores else {})} for option in parsed])

    def fill_harness(self) -> tuple[str, str] | None:
        """Returns:
            The first configured and installed harness with the model Controls
            → Models resolves for score-fill on it, else its first review
            model; None when none is installed.
        """
        configured = self.settings.get()["review"]["harnesses"]
        installed = set(self.runner_seen.harnesses)
        fill = self.model_table()[0].get("score-fill", {})
        return next(((name, fill.get(name, {}).get("model") or entry["models"][0]) for name, entry in configured.items() if name in installed and entry["models"]), None)

    def add_scores(self, record: dict, filled: dict[str, dict[str, dict]], source: str) -> dict:
        """Args:
            record: the decision.
            filled: option label to metric to {value, reason}.
            source: one of SOURCES but agent.

        Returns:
            The stored decision with each filled metric its option lacks added
            under source, its overall value again, and one audit row per added
            sub-score.
        """
        added = {option["label"]: new for option in record["options"] if (new := {metric: entry for metric, entry in filled.get(option["label"], {}).items() if metric not in option.get("scores", {})})}
        options = [{**option, "scores": {**option.get("scores", {}), **{metric: {**entry, "source": source} for metric, entry in added.get(option["label"], {}).items()}}} for option in record["options"]]
        changed = self.decisions.change(record["id"], {"options": self.scored(options)})
        self.record_scores(record["id"], "", added, source)
        return record if changed is None else changed

    def journal_fill(self, record: dict) -> dict:
        """Returns:
            The decision with every option's gaps filled from journal_scores()
            of journal_row() for the asking agent; unchanged when no gap is
            open or no row qualifies.
        """
        if not gaps(record["options"]):
            return record
        found = journal_scores(journal_row(journal(self.council), read_register(self.council / REGISTER), record["agent"]))
        return self.add_scores(record, {option["label"]: found for option in record["options"]}, "journal") if found else record

    def queue_fill(self, record: dict) -> str | None:
        """Returns:
            After journal_fill(), the id of the one runner job that asks the
            cheapest configured model for the sub-scores still missing, None
            when nothing is missing or no harness is installed.
        """
        record = self.journal_fill(record)
        missing = gaps(record["options"])
        found = self.fill_harness() if missing else None
        if found is None:
            return None
        harness, model = found
        fields = {"kind": ASSIST_KIND, "task": FILL_TASK, "harness": harness, "model": model, "prompt": fill_prompt(record["question"], record["options"], missing), "decision": record["id"], "gaps": missing,
                  "command": f"{harness} {model}", "directory": "", "sha256": "", "status": "queued", "proof": None}
        return self.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": True})["id"]

    def merge_fill(self, job: dict) -> None:
        record = self.decisions.get(job["decision"])
        if record is None or job["status"] != "done":
            return
        self.add_scores(record, fill_reply(job["output"], job["gaps"]), "model")
