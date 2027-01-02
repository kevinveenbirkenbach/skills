from __future__ import annotations

import json
from collections import Counter

SEVERITIES = ("critical", "high", "medium", "low", "info")
LIMIT = 100
UNREAD = "security.unread"
ANSWERED = (0, 1)
NOTHING = "nothing to scan: "
NOT_LOOKED = "not looked at: "


def finding(lens: str, entry: dict, severity: str, rule: str, message: str) -> dict:
    line = entry.get("line")
    return {
        "lens": lens, "rule": rule, "severity": severity if severity in SEVERITIES else "medium",
        "path": str(entry.get("path") or entry.get("file") or "-"), "line": line if isinstance(line, int) else None,
        "message": message, "evidence": "",
    }


def security_findings(data: object) -> tuple[list[dict], str | None]:
    """Returns:
        The raw findings of the scan, the accepted ones too, each with what
        an accept row names of it, or its problem, behind NOTHING when the
        change holds no file the scanner reads; the files it does not read
        beside others are one low finding.
    """
    if not isinstance(data, dict):
        return [], "unreadable report"
    if data.get("security") is None:
        return [], f"{NOTHING if data.get('nothing') is True else ''}{data.get('problem')}"
    found, renames = [], data.get("renames", {})
    for entry in [*data["findings"], *data.get("accepted", [])]:
        rule = "" if entry["rule"] is None else entry["rule"]
        proof = {"sha1": entry.get("sha1"), "context": entry.get("context"), "before": renames.get(entry["path"])}
        found.append({**finding("security", entry, entry["severity"], rule, f"MEDUSA {rule}".rstrip()), **proof})
    if data.get("not_covered"):
        aside = data["not_covered"]
        found.append(finding("security", {"path": aside[0]}, "low", "not-covered", f"no scanner reads {', '.join(aside)}: read by hand"))
    return found, None


def principle_findings(data: list[dict]) -> tuple[list[dict], str | None]:
    return [finding("principles", entry, "medium", f"{entry['tool']}:{entry['lens']}", entry["message"]) for entry in data], None


def performance_findings(data: dict) -> tuple[list[dict], str | None]:
    return [finding("performance", {}, "medium", key, f"{key} {data[key]} % of the base") for key in ("efficiency", "speed") if data.get(key, 0) > LIMIT], None


def quality_findings(data: object) -> tuple[list[dict], str | None]:
    entries = data.get("findings", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    return [finding("quality", entry, str(entry.get("severity", "")).lower(), str(entry.get("rule") or entry.get("rule_id") or ""), str(entry.get("message") or entry.get("summary") or "")) for entry in entries if isinstance(entry, dict)], None


def waiver_findings(data: list[dict]) -> tuple[list[dict], str | None]:
    return [finding("waivers", entry, "high", entry["rule"], entry["message"]) for entry in data], None


def catalog_findings(data: object) -> tuple[list[dict], str | None]:
    if not isinstance(data, list):
        return [], "unreadable report"
    return [finding("catalogs", entry, "high", entry["rule"], entry["message"]) for entry in data], None


def design_findings(data: object) -> tuple[list[dict], str | None]:
    """Returns:
        What the marks of the touched pages stop or tell, and as problem every
        page nobody looked at, or behind NOT_LOOKED the line that says why
        this stops nothing.
    """
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        return [], "unreadable report"
    problem = f"{NOT_LOOKED}{data['skipped']}" if data["skipped"] else data["problem"]
    return [finding("design", entry, entry["severity"], entry["rule"], entry["message"]) for entry in data["findings"]], problem


def told(entry: dict, *names: str) -> str:
    """Returns:
        The first of names the entry fills, as text; empty for none.
    """
    return next((str(entry[name]) for name in names if entry.get(name)), "")


def secret_findings(data: object) -> tuple[list[dict], str | None]:
    """Returns:
        The secrets quality found, each under a rule of its own that names
        the commit, the line and which one of that line it is, so one verdict
        never clears two of them, and every file it could not read, for a
        skeptic to look into.
    """
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        return [], "unreadable report"
    found, seen = [], Counter()
    for entry in data["findings"]:
        commit = told(entry, "commit")[:12]
        place = f"@{commit}:{entry.get('line')}" if commit else ""
        rule = f"{told(entry, 'rule', 'rule_id')}{place}"
        spot = (rule, told(entry, "path"), entry.get("line"))
        seen[spot] += 1
        nth = f"#{seen[spot]}" if seen[spot] > 1 else ""
        found.append(finding("secrets", entry, told(entry, "severity").lower(), f"{rule}{nth}", told(entry, "message", "summary")))
    return [*found, *(finding("secrets", {"path": path}, "high", UNREAD, "too large, a submodule or an unprintable name: nobody looked for a secret in it") for path in data.get("unchecked") or [])], None


PARSERS = {"quality": quality_findings, "secrets": secret_findings, "security": security_findings, "principles": principle_findings, "performance": performance_findings, "waivers": waiver_findings,
           "catalogs": catalog_findings, "design": design_findings}


def parsed(lens: str, result: dict) -> tuple[list[dict], str | None]:
    """Returns:
        The findings a script lens printed, or the problem that makes its
        output unusable.
    """
    if "problem" in result:
        return [], result["problem"]
    if lens == "secrets" and result["code"] not in ANSWERED:
        return [], f"exit {result['code']}: {result['stderr'].strip()[-300:]}"
    try:
        data = json.loads(result["stdout"])
    except ValueError:
        return [], f"exit {result['code']} without JSON: {result['stderr'].strip()[-300:]}"
    return PARSERS[lens](data)
