"""Loads livefail.py as a pytest plugin, from a copy of this file beside a source.json that names it.
An install removes the skill for a moment, and a plugin that raises ends pytest before its first
test: what goes wrong here costs one line on stderr at most, and the tests run without the plugin.
"""

import contextlib
import importlib.util
import json
import os
from pathlib import Path
from types import ModuleType


def plugin() -> ModuleType:
    """Returns:
        livefail.py, loaded without a __pycache__ in the skill.

    Raises:
        ImportError: the file ends before main(), its last function.
    """
    source = json.loads(Path(__file__).with_name("source.json").read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location("kvb_livefail_plugin", source)
    spec.loader.set_data = lambda *_, **__: None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    if not hasattr(loaded, "main"):
        raise ImportError(f"{source} is only half there")
    return loaded


def give_up(error: BaseException) -> None:
    """Args:
        error: why there is no plugin, told once: the variable is gone then,
            so a pytest that a test starts when the skill is back writes
            nothing either.
    """
    if os.environ.pop("KVB_LIVEFAIL", None):
        with contextlib.suppress(OSError):
            os.write(2, f"livefail: failures of this run show at its end only: {error}\n".encode(errors="backslashreplace"))


try:
    pytest_addoption = plugin().pytest_addoption
except BaseException as error:
    if isinstance(error, (KeyboardInterrupt, SystemExit)):
        raise
    give_up(error)
