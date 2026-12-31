"""Runs queue.py on a made host load with short polls, for the real holds of a test.

Args:
    argv[1]: the queue.py.
    argv[2]: its seconds per poll.
    argv[3]: the file that turns the defect on while it exists.
    argv[4]: the queue.py function that raises TypeError then, "-" for none.
    argv[5:]: the arguments of queue.py.
    QUEUE_GROWS: environment, the file that ends the growth of the held command; while it is missing, each reading of the
        command's memory asks it for more by one byte in the file asked and waits until the file grown is as long
        (_queue_growing_child.py), both in the working directory. Not set, no reading asks.
"""

import importlib.util
import os
import sys
import time
from pathlib import Path

LOAD = (1.0, 20.0)
NO_DEFECT = "-"
SCRIPT, POLL, FLAG, DEFECT = sys.argv[1:5]

spec = importlib.util.spec_from_file_location("queue_harness", SCRIPT)
queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue)


def bind(name, value):
    for loaded in (queue, *queue.parts.values()):
        if name in vars(loaded):
            setattr(loaded, name, value)


def broken(*args, **kwargs):
    if os.path.exists(FLAG):
        raise TypeError("injected defect")
    return kept(*args, **kwargs)


def length(path):
    return path.stat().st_size if path.exists() else 0


def grown(pid):
    asked = Path("asked")
    if not steady.exists():
        with asked.open("ab") as handle:
            handle.write(b".")
        while length(Path("grown")) < length(asked) and os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is None:
            time.sleep(0.01)
    return tree_memory(pid)


bind("POLL_SECONDS", float(POLL))
queue.watch.load = lambda cfg: LOAD
queue.watch.core_busy = lambda before, after: {}
kept = getattr(queue, DEFECT, None)
if DEFECT != NO_DEFECT:
    bind(DEFECT, broken)
if "QUEUE_GROWS" in os.environ:
    steady, tree_memory = Path(os.environ["QUEUE_GROWS"]), queue.tree_memory
    bind("tree_memory", grown)
sys.argv = [SCRIPT, *sys.argv[5:]]
sys.exit(queue.main())
