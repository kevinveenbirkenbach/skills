"""The host file of the further OpenProject instances, beside openproject.json (requirement 375)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openproject_instances as instances
import openproject_sources

FILE_BYTES = 1 << 16
NO_INSTANCE = "no OpenProject instance is called {}"
Config = tuple[dict, str]


def rows_of(path: Path) -> tuple[list[dict], str]:
    """Args:
        path: openproject.json of the host, whose list may lie beside it.

    Returns:
        (rows, error) of the instances by openproject_instances.py; no row
        and "" while the host holds no list.
    """
    file = path.with_name(instances.LIST_FILE)
    if not file.exists():
        return [], ""
    try:
        raw = json.loads(file.read_text(encoding="utf-8")) if file.is_file() and file.stat().st_size <= FILE_BYTES else None
    except (OSError, ValueError):
        raw = None
    found = instances.list_problem(raw)
    return ([], f"{file}: {found}") if found else (raw["instances"], "")


def config_of(path: Path, name: str) -> Config:
    """Returns:
        (config, error) of the instance called name in the list.
    """
    rows, problem = rows_of(path)
    found = next((row for row in rows if row["name"] == name), None)
    if found is None:
        return {"url": "", "projects": [], "boards": []}, problem or NO_INSTANCE.format(name)
    return {key: found[key] for key in openproject_sources.HOST_KEYS}, ""


def listed(path: Path, row: dict, first: Callable[[Path], Config]) -> tuple[dict | None, str]:
    """Args:
        row: the instance the operator picked sources for, with its name.
        first: openproject.host_config(), whose instance moves into the list
            with the first further one.

    Returns:
        (the list file with row in it, why it cannot be written): None while
        path alone holds the one instance there is.
    """
    rows, problem = rows_of(path)
    if not rows and not problem and row["name"] != instances.DEFAULT:
        config, problem = first(path)
        rows = [{"name": instances.DEFAULT, **config}]
    if problem or not rows:
        return None, problem
    found = {"instances": instances.with_row(rows, row)}
    return found, instances.list_problem(found)


def every(sample: Path, path: Path, run: Callable[[Path, str], object]) -> list[str]:
    """Args:
        sample: openproject.json the default instance is read into.
        path: openproject.json of the host.
        run: reads the instance of a name into a folder; all run at the same
            time, and one that fails keeps none of the others waiting.

    Returns:
        The names of the further instances.
    """
    further = [row["name"] for row in rows_of(path)[0][1:]]
    folders = {name: instances.sample_of(sample, name).parent for name in (instances.DEFAULT, *further)}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(folders)) as pool:
        runs = {name: pool.submit(run, folder, name) for name, folder in folders.items()}
    for name, done in runs.items():
        if done.exception():
            print(f"openproject: {name} was not read: {type(done.exception()).__name__}; its items of the last run stay", file=sys.stderr)
    return further
