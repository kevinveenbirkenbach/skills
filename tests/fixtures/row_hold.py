"""
Args:
    QUEUE: the path of queue.py, run as the unit of the hub's runner, so a
        hold of `runner-row <job id>` counts as a row of the hub.
    ARGUMENT ...: its arguments.

Returns:
    The exit code of queue.py.
"""

import importlib.util
import sys


def main() -> int:
    path, *arguments = sys.argv[1:]
    spec = importlib.util.spec_from_file_location("queue_of_the_unit", path)
    queue = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = queue
    spec.loader.exec_module(queue)
    queue.hubrows.cgroup = lambda: f"{queue.hubrows.UNIFIED}/app.slice/{queue.hubrows.UNIT}\n"
    sys.argv = [path, *arguments]
    return queue.main()


if __name__ == "__main__":
    sys.exit(main())
