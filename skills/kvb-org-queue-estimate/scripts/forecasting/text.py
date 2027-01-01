from __future__ import annotations

SIGNS = {"minutes": " min", "percent": " %", "tokens": " tokens", "tasks": " tasks", "time": ""}
NAMES = {
    "reading": "last reading",
    "budget_now": "budget now",
    "minutes": "one task takes",
    "tokens": "one task costs",
    "percent": "one task costs",
    "end": "the list ends",
    "use": "the list costs",
    "budget_at_end": "budget at its end",
    "used_up": "budget used up",
    "goal": "goal",
    "fit": "tasks that fit",
    "fit_without_other": "with no other use",
    "budget_then": "budget after them",
    "other_stops": "other use stops",
}


def age(minutes: int) -> str:
    if minutes < 120:
        return f"{minutes} min old"
    return f"{minutes // 60} h old" if minutes < 2880 else f"{minutes // 1440} days old"


def side(found: dict, name: str) -> str:
    return "not before the refill" if found[name] is None else f"{found[name]}{SIGNS[found['unit']]}"


def phrase(found: dict) -> str:
    """Args:
        found: one number of an answer.

    Returns:
        The number in words, with what it is and how old.
    """
    if found["value"] == "not enough data":
        return f"not enough data ({found['cases']} {found['of']}, {found['needed']} needed)"
    if found["value"] == "not all fit":
        return "not all of them fit, even when it stops now"
    if found["value"] == "no other use measured":
        return "need not, the readings show no other use"
    if found["value"] == "given":
        return f"{found['amount']} % ({found['low']} to {found['high']})"
    if found["value"] == "measured":
        refill = f", refill {found['refill']}" if "refill" in found else ""
        return f"{found['amount']}{SIGNS[found['unit']]}, measured, {age(found['age_minutes'])}{refill}"
    sides = f"{side(found, 'middle')}" if found["low"] is None else f"{side(found, 'middle')} ({side(found, 'low')} to {side(found, 'high')})"
    return f"{sides}, estimated, data {age(found['age_minutes'])}"


def extra(found: dict) -> str:
    if "cases_of_100" in found:
        return f"; before the refill in {found['cases_of_100']} of 100 cases"
    if "at_low" in found:
        return f"; start {found['starts']} of them; {found['at_low']} at the lower and {found['at_high']} at the upper end of the goal"
    if "inside_of_100" in found:
        return f"; inside the goal in {found['inside_of_100']}, above it in {found['above_of_100']} of 100 cases"
    return f"; {origin(found['basis'])}" if "basis" in found else ""


def origin(found: dict) -> str:
    """Args:
        found: the basis of a number.

    Returns:
        Which cases it comes from and the newest of them, after the kinds
        that had too few.
    """
    if "step" not in found:
        return phrase(found)
    few = "".join(f"only {one['cases']} of {one['step']}, so " for one in found["too_few"])
    last = f"{found['tasks'][-1]} of " if found["tasks"] else ""
    return f"{few}{found['cases']} cases of {found['step']} ({found['source']}), newest {last}{found['newest']}"


def course(answer: dict) -> list[str]:
    found = answer["course"]
    lines = [f"{answer['planned']} planned tasks, {answer['working']} of them work, {answer['places']} places, {found['stretches']} stretches between readings"]
    start = found["start_share"]
    if start.get("amount"):
        lines.append(f"start of a task: {round(100 * start['amount'])} of 100 parts of its use in its first {found['start_minutes']} min, estimated, data {age(start['age_minutes'])}")
    return lines


def ahead(found: dict) -> list[str]:
    if "until" not in found:
        return [f"until the refill: {phrase(found)}"]
    return [f"done until {found['until']}: {phrase(found['done'])}", f"budget at that time: {phrase(found['budget'])}"]


def items(answer: dict) -> list[str]:
    """Returns:
        One line per note, release, click and planned task.
    """
    return [
        *(f"note: {one['cause']}: {phrase(one['number'])}{extra(one)}" for one in answer["notes"]),
        *(f"release {one['id']}, {one['tasks']} planned tasks: {phrase(one)}" for one in answer["releases"]),
        *(f"click for {one['id']}: {phrase(one)}" for one in answer["clicks"]),
        *(f"{one['id']}: starts {phrase(one['start'])}; ends {phrase(one['end'])}; costs {phrase(one['percent'])}" for one in answer["tasks"]),
    ]


def text(answer: dict) -> str:
    """Args:
        answer: what one of the three questions gave.

    Returns:
        One line per number.
    """
    lines = [f"budget {answer['budget']}, {answer['now']}"]
    if "course" in answer:
        lines += course(answer)
    lines += [f"{NAMES[name]}: {phrase(found)}{extra(found)}" for name, found in answer.items() if name in NAMES and isinstance(found, dict)]
    if "next_hours" in answer:
        lines += [*ahead(answer["next_hours"]), *ahead(answer["until_refill"]), *items(answer)]
    for one in answer.get("basis", []):
        lines += [f"{unit} of {one[unit]['asked']} in {one['repository']}: {origin(one[unit])}" for unit in ("minutes", "percent")]
    return "\n".join(lines)
