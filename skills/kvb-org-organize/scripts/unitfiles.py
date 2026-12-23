"""The systemd user timer units for schedules.py: what they say, their schedule.conf drop-in and the switches of systemctl."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

TIMER_KEYS = ("OnCalendar", "OnActiveSec", "OnBootSec", "OnStartupSec", "OnUnitActiveSec", "OnUnitInactiveSec")
SEARCHED = (Path("/etc/systemd/user"), Path("/usr/lib/systemd/user"))
DROP_IN = "schedule.conf"
SWITCHED = ("enabled", "disabled")
SYSTEMCTL = ("systemctl", "--user")
ANALYZE = ("systemd-analyze", "calendar", "--")

Runner = Callable[[list[str]], tuple[int, str]]


def unit_file(units: Path, unit: str) -> Path | None:
    return next((folder / unit for folder in (units, *SEARCHED) if (folder / unit).is_file()), None)


def timer_settings(file: Path) -> list[tuple[str, str]]:
    """Returns:
        (key, value) per assignment of one of TIMER_KEYS in a unit file or
        drop-in, in order; none when it cannot be read.
    """
    try:
        lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        key, sign, value = line.strip().partition("=")
        if sign and key.strip() in TIMER_KEYS:
            found.append((key.strip(), value.strip()))
    return found


def schedule_of(path: Path | None, units: Path) -> str:
    """Returns:
        The timer settings of the unit file, its drop-ins beside it and its
        drop-ins in the user unit directory, in order; an empty assignment
        resets the ones before it, as systemd reads them.
    """
    if path is None:
        return ""
    found: list[str] = []
    folders = {path.with_name(f"{path.name}.d"), units / f"{path.name}.d"}
    drop_ins = sorted((file for folder in folders for file in folder.glob("*.conf")), key=lambda file: file.name)
    for file in (path, *drop_ins):
        for key, value in timer_settings(file):
            found = [*found, f"{key}={value}"] if value else [item for item in found if not item.startswith(f"{key}=")]
    return "; ".join(found)


def enabled_states(names: list[str], run: Runner) -> dict[str, str]:
    """Returns:
        Per unit its `systemctl --user is-enabled` answer, one call for all;
        "" for a unit the answer leaves out.
    """
    if not names:
        return {}
    lines = run([*SYSTEMCTL, "is-enabled", *names])[1].splitlines()
    return {name: lines[index].strip() if index < len(lines) else "" for index, name in enumerate(names)}


def drop_in_text(schedule: dict) -> str:
    lines = [f"OnCalendar={schedule['calendar']}"] if "calendar" in schedule else [f"OnCalendar=*-*-* {item}:00" for item in schedule["at"]]
    return "[Timer]\nOnCalendar=\n" + "".join(f"{line}\n" for line in lines)


def drop_in(units: Path, unit: str, schedule: dict) -> bool:
    """Returns:
        True when DIR/<unit>.d/schedule.conf changed: OnCalendar reset, then
        one daily OnCalendar per time or the calendar.
    """
    path = units / f"{unit}.d" / DROP_IN
    text = drop_in_text(schedule)
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{DROP_IN}.{os.getpid()}")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)
    return True


def remove_drop_in(units: Path, unit: str) -> bool:
    path = units / f"{unit}.d" / DROP_IN
    if not path.is_file():
        return False
    path.unlink()
    return True


def calendar_error(schedule: dict, run: Runner) -> str:
    """Returns:
        Why systemd-analyze refuses the calendar of schedule, "" for a
        valid one or daily times.
    """
    if "calendar" not in schedule:
        return ""
    code, _ = run([*ANALYZE, schedule["calendar"]])
    return "" if code == 0 else f"systemd-analyze refuses OnCalendar={schedule['calendar']}; the old schedule stays"


def retimed(units: Path, unit: str, schedule: dict, run: Runner, errors: dict[str, str]) -> bool:
    """Args:
        schedule: {at} or {calendar} to write, or {} to remove the drop-in.

    Returns:
        Whether the drop-in changed; a refused calendar leaves it and goes
        into errors.
    """
    if not schedule:
        return remove_drop_in(units, unit)
    error = calendar_error(schedule, run)
    if error:
        errors[unit] = error
        return False
    return drop_in(units, unit, schedule)


def reload(retimed_units: list[str], run: Runner) -> list[list[str]]:
    calls = [[*SYSTEMCTL, "daemon-reload"], *([*SYSTEMCTL, "try-restart", unit] for unit in retimed_units)] if retimed_units else []
    for call in calls:
        run(call)
    return calls


def switched(wanted: dict[str, bool], run: Runner) -> list[list[str]]:
    """Returns:
        The enable --now or disable --now calls made for each unit whose
        enabled or disabled state differs from wanted; a masked, static or
        missing unit is never switched.
    """
    states = enabled_states(list(wanted), run)
    calls = [[*SYSTEMCTL, "enable" if on else "disable", "--now", unit] for unit, on in wanted.items() if states[unit] in SWITCHED and on != (states[unit] == "enabled")]
    for call in calls:
        run(call)
    return calls
