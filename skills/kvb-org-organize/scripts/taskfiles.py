"""The .claude/scheduled_tasks.json files of Claude tasks for schedules.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

TASK_FILE = Path(".claude") / "scheduled_tasks.json"
REPO_DEPTHS = ("*", "*/*", "*/*/*")
LAYOUTS = ({"indent": 2}, {"separators": (",", ":")}, {}, {"indent": 4}, {"indent": "\t"})


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_taskfiles_{name}", Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def task_files(repos: Path) -> list[Path]:
    return sorted({path for depth in REPO_DEPTHS for path in repos.glob(f"{depth}/{TASK_FILE}") if path.is_file() and not path.is_symlink()})


def read_tasks(repos: Path, path: Path) -> tuple[str, object, list] | None:
    """Returns:
        (text, data, tasks) of a task file read below repos without
        following a link: tasks the list under "tasks", or data itself when
        it is a list; None when unreadable or of another shape.
    """
    try:
        text = sibling("nofollow").read_text(repos, path)
        data = json.loads(text)
    except (OSError, ValueError):
        return None
    tasks = data.get("tasks") if isinstance(data, dict) else data
    return (text, data, tasks) if isinstance(tasks, list) else None


def layout_of(text: str, data: object) -> tuple[dict, str] | None:
    """Returns:
        The json.dumps options and trailing text that give back text from
        data exactly, None when no LAYOUTS entry does.
    """
    for layout in LAYOUTS:
        dumped = json.dumps(data, ensure_ascii=False, **layout)
        for tail in ("", "\n"):
            if dumped + tail == text:
                return layout, tail
    return None


def cron_change(path: Path, task_id: str, cron: str | None, repos: Path) -> str:
    """Args:
        cron: the new cron, or None to remove the task.

    Returns:
        Why the change was refused, "" once the file holds it with every
        other byte kept.
    """
    if path not in task_files(repos):
        return f"{path} is no task file below {repos}"
    found = read_tasks(repos, path)
    layout = layout_of(found[0], found[1]) if found else None
    index = next((place for place, task in enumerate(found[2]) if isinstance(task, dict) and task.get("id") == task_id), None) if found else None
    if layout is None or index is None:
        return f"{path} holds no task {task_id} in a layout this script keeps byte for byte"
    tasks = found[2]
    if cron is None:
        del tasks[index]
    else:
        tasks[index]["cron"] = cron
    sibling("nofollow").rewrite(repos, path, json.dumps(found[1], ensure_ascii=False, **layout[0]) + layout[1], path.stat().st_mode & 0o777)
    return ""
