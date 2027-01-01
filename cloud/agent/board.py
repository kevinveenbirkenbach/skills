"""The status comment for people, below the three lines the laptop reads."""

from __future__ import annotations

CELL = 300


def cell(text: object) -> str:
    """Returns:
        The text as one short cell of a table, without a mark-up that could
        hide or break the rest of it.
    """
    plain = " ".join(str(text).split())[:CELL]
    return plain.replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("`", "'")


def spelled(at: str) -> str:
    return at.replace("T", " ").replace(":00Z", " UTC").replace("Z", " UTC")


def question(entry: dict) -> str:
    whom = f"operator, {entry['kind']}" if entry["to"] == "operator" else "laptop"
    state = "answered" if entry["answered"] else "open"
    return f"{entry['id']} ({whom}, {state}): {entry['text']} Way taken: {entry['way']}"


def skill(entry: dict) -> str:
    return f"{entry['name']} {entry['result']}{': ' + entry['note'] if entry['note'] else ''}"


def rows(status: dict) -> list[tuple[str, str]]:
    """Returns:
        What people read, one name and value per line, empty ones left out.
    """
    used, package, taken = status["use"], status["handover"], status.get("taken")
    found = [
        ("Taken over", cell(f"by {taken['by']}, from commit {taken['commit'][:10]} on, since {spelled(taken['since'])}") if taken else ""),
        ("Session", f"[open]({status['session']})" if status["session"] else ""),
        ("Account", cell(status["account"]) + (f", {used['week']} % of the week used, refill {spelled(used['resets'])}" if used else "")),
        ("Sign of life", spelled(status["beat"])),
        ("Commit", status["commit"][:10]),
        *(("Question", cell(question(entry))) for entry in status["questions"]),
        ("Skills", cell(", ".join(map(skill, status["skills"])))),
        ("Package", cell(f"{package['name']}, {package['bytes']} bytes") if package else ""),
    ]
    return [(name, value) for name, value in found if value]


def title(status: dict) -> str:
    step = status["step"]
    return f"**Cloud agent {cell(status['topic'])}: {status['state']}**, step {step['done']} of {step['all']}: {cell(step['text'])}"


def shown(status: dict) -> str:
    return "\n".join([title(status), "", "| | |", "| --- | --- |", *(f"| {name} | {value} |" for name, value in rows(status))])
