"""Args:
    QUEUE: the queue.py to run.
    BASE: a folder; its LOG gets one line per evaluation and per replaced
        file: epoch seconds, pid, EVALUATED or the name of the file. The
        evaluation that finds DIES there removes it and kills its process,
        the queue lock held.
    POLL: seconds, POLL_SECONDS of the run; CLAIM_SECONDS keeps its ratio.
    LOAD: "CPU,RAM", the host load in percent every pass measures over its
        load_limits.sample_seconds; MEASURED leaves the machine's own.
    ARGUMENT: what queue.py gets.
"""

from __future__ import annotations

import importlib.util
import os
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

LOG = "counted.log"
DIES = "dies"
EVALUATED = "evaluated"
MEASURED = "measured"


def loaded(path: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("queue_counted_queue", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bind(queue: ModuleType, name: str, value: object) -> None:
    for part in (queue, *queue.parts.values()):
        if name in vars(part):
            setattr(part, name, value)


def noted(base: Path, call: Callable, named: Callable[..., str]) -> Callable:
    """Returns:
        call, logging named(its arguments) first.
    """

    def run(*args: object, **kwargs: object) -> object:
        with open(base / LOG, "a", encoding="utf-8") as log:
            log.write(f"{time.time()} {os.getpid()} {named(*args)}\n")
        return call(*args, **kwargs)

    return run


def fixed(cpu: float, mem: float) -> Callable[[dict], tuple[float, float]]:
    def load(cfg: dict) -> tuple[float, float]:
        time.sleep(cfg["load_limits"]["sample_seconds"])
        return cpu, mem

    return load


def deadly(base: Path, call: Callable) -> Callable:
    def run(*args: object, **kwargs: object) -> object:
        if (base / DIES).exists():
            (base / DIES).unlink()
            os.kill(os.getpid(), signal.SIGKILL)
        return call(*args, **kwargs)

    return run


def main() -> int:
    path, folder, poll, load, *arguments = sys.argv[1:]
    queue, base = loaded(path), Path(folder)
    common = queue.parts["common"]
    ratio = common.CLAIM_SECONDS / common.POLL_SECONDS
    bind(queue, "POLL_SECONDS", float(poll))
    bind(queue, "CLAIM_SECONDS", ratio * float(poll))
    bind(queue, "decide", noted(base, deadly(base, queue.decide), lambda *_: EVALUATED))
    queue.nofollow.replace = noted(base, queue.nofollow.replace, lambda _root, file, *_: file.name)
    if load != MEASURED:
        queue.watch.load = fixed(*map(float, load.split(",")))
        queue.watch.core_busy = lambda *_: {}
    sys.argv = [path, *arguments]
    return queue.main()


if __name__ == "__main__":
    sys.exit(main())
