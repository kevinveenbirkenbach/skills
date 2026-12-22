"""Answer queue.py's block and gate hooks without loading the queue wherever that gives the same answer.

hooks.py asks settled() before it runs queue.py. Both hooks run before every
Bash call, and almost none of those calls holds a job or is heavy. watch.py and
lightgate.py alone tell which ones do not. Every doubt (an error, an unusable
config, a refused council root) goes to queue.py, which then answers and prints
as if this file were not there.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
WATCH = HERE.parents[1] / "kvb-org-organize" / "scripts" / "watch.py"
LIGHTGATE = HERE / "lightgate.py"
RULES = [HERE / "core" / f"{name}.py" for name in ("block", "common", "settings")]
# Trap: this file repeats the rules of exactly these RULES. Any others make every call go to queue.py: carry a new rule over
# here with a case in tests/test_quickhook.py, then enter the sha256 of the files in this order.
JUDGED = "2e2301e3f882b028ad8a7c5dcd741e54f9a162bb62fef72a3d9eecbc48d42b1e"
QUEUE = "queue.py"
GATE = r"gate\.py"
RESOURCES = ("ram", "cpu")
BAND = {"low": ("lower", "band_low", 70), "high": ("upper", "band_high", 90)}


def script(path: Path) -> ModuleType:
    """Returns:
        The module this process already runs from path, as hooks.py does
        watch.py before it, else path loaded now.
    """
    for module in list(sys.modules.values()):
        if getattr(module, "__file__", None) == str(path):
            return module
    spec = importlib.util.spec_from_file_location(f"kvb_quickhook_{path.stem}", path)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def passes(event: dict, watch: ModuleType) -> bool:
    """Returns:
        Whether core/block.py cmd_block() lets event pass without a word: its
        command names no queue.py in any word, and watch.heavy() finds it light
        with GATE as one more heavy pattern and without the exemption of
        queue.py hold, so whatever the core calls heavy is heavy here too. An
        event without a command goes to queue.py.
    """
    command = (event.get("tool_input") or {}).get("command")
    if not command or any(QUEUE in text for text in (command, *(word for part in watch.segments(command) for word in part))):
        return False
    cfg, warning = watch.settled_config()
    if warning is not None:
        return False
    if cfg is None or cfg.get("queue_enforce") is not True:
        return True
    return not watch.heavy(command, {**cfg, "heavy_commands": [*cfg["heavy_commands"], GATE]}, tuple(cfg["never_block"]), watch.payload_cwd(event))


def band(cfg: dict, key: str) -> dict[str, dict[str, float]]:
    """Args:
        cfg: the config under the limits file in force.
        key: the key limits.applied() keeps those limits under.

    Returns:
        What core/settings.py band() returns or raises for cfg.
    """
    held = cfg.get(key)
    if held is not None:
        return {edge: {name: held[name][limit] for name in RESOURCES} for edge, (limit, _, _) in BAND.items()}
    return {edge: dict.fromkeys(RESOURCES, cfg["load_limits"].get(name, unset)) for edge, (_, name, unset) in BAND.items()}


def gate(event: dict, watch: ModuleType) -> dict | None:
    """Returns:
        The answer of core/block.py cmd_gate() to event.
    """
    lightgate = script(LIGHTGATE)
    cfg, _ = watch.settled_config()
    held = lightgate.settings(cfg, lambda given: band(given, watch.limit_file.KEY))
    return lightgate.answer(event, held, lambda: watch.quick_cpu(held.window), watch)


def settled(sub: str, raw: str) -> bool:
    """Args:
        sub: block or gate.
        raw: the hook event.

    Returns:
        Whether the hook is done with exit 0, a gate answer printed; False
        and any error leave the event to queue.py.
    """
    if hashlib.sha256(b"".join(path.read_bytes() for path in RULES)).hexdigest() != JUDGED:
        return False
    watch = script(WATCH)
    # Trap: a watch.py cut off half way still loads; the queue refuses every command on it, so its last function must be there.
    if not hasattr(watch, "cli"):
        return False
    with contextlib.redirect_stdout(io.StringIO()):
        refused = watch.guard_root(hook=True)
    if refused is not None:
        return False
    event = json.loads(raw)
    if sub == "block":
        return passes(event, watch)
    reply = gate(event, watch)
    if reply is not None:
        print(json.dumps(reply))
    return True


def main() -> int:
    """Loads queue.py with its whole core and judges nothing.

    hooks.py calls it at each session start: a queue that cannot load shows
    its error there, as most commands no longer load it.
    """
    script(HERE / QUEUE)
    return 0
