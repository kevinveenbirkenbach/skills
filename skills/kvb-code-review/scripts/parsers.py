from __future__ import annotations

import json

SEVERITIES = ("critical", "high", "medium", "low", "info")
LIMIT = 100


def finding(lens: str, entry: dict, severity: str, rule: str, message: str) -> dict:
    line = entry.get("line")
    return {
        "lens": lens, "rule": rule, "severity": severity if severity in SEVERITIES else "medium",
        "path": str(entry.get("path") or entry.get("file") or "-"), "line": line if isinstance(line, int) else None,
        "message": message, "evidence": "",
    }


def security_findings(data: object) -> tuple[list[dict], str | None]:
    if not isinstance(data, dict):
        return [], "unreadable report"
    if data.get("security") is None:
        return [], str(data.get("problem"))
    return [finding("security", entry, entry["severity"], entry.get("rule") or "", f"MEDUSA {entry.get('rule') or 'finding'}") for entry in data.get("findings", [])], None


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


PARSERS = {"quality": quality_findings, "security": security_findings, "principles": principle_findings, "performance": performance_findings, "waivers": waiver_findings,
           "catalogs": catalog_findings}


def parsed(lens: str, result: dict) -> tuple[list[dict], str | None]:
    """Returns:
        The findings a script lens printed, or the problem that makes its
        output unusable.
    """
    if "problem" in result:
        return [], result["problem"]
    try:
        data = json.loads(result["stdout"])
    except ValueError:
        return [], f"exit {result['code']} without JSON: {result['stderr'].strip()[-300:]}"
    return PARSERS[lens](data)
