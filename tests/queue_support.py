from __future__ import annotations

import contextlib
import functools
import io
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures

STOPPED = 128 + signal.SIGTERM
POLL = 0.5
LOAD = (1.0, 20.0)
CPU_SECONDS = 0.25
NO_DEFECT = "-"
DEFECT = "defect"
HARNESS = (
    "import importlib.util, os, sys\n"
    "spec = importlib.util.spec_from_file_location('queue_harness', sys.argv[1])\n"
    "queue = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(queue)\n"
    "def bind(name, value):\n"
    "    for loaded in (queue, *queue.parts.values()):\n"
    "        if name in vars(loaded):\n"
    "            setattr(loaded, name, value)\n"
    "bind('POLL_SECONDS', float(sys.argv[2]))\n"
    f"queue.watch.load = lambda cfg: {LOAD!r}\n"
    "queue.watch.core_busy = lambda before, after: {}\n"
    "flag, name = sys.argv[3], sys.argv[4]\n"
    "kept = getattr(queue, name, None)\n"
    "def broken(*args, **kwargs):\n"
    "    if os.path.exists(flag):\n"
    "        raise TypeError('injected defect')\n"
    "    return kept(*args, **kwargs)\n"
    f"if name != {NO_DEFECT!r}:\n"
    "    bind(name, broken)\n"
    "sys.argv = [sys.argv[1], *sys.argv[5:]]\n"
    "sys.exit(queue.main())\n"
)


class Polls:
    def start_turns(self) -> None:
        self.start_polls()
        self.tag, _ = self.enterContext(self.queue.holding())
        self.enterContext(mock.patch.object(self.queue.watch, "load", return_value=LOAD))

    def start_polls(self) -> None:
        """Args:
            self: a unittest.TestCase whose setUp ran
                kvb_org_queue.support.Commands.setUp; it gains queue, queue.py
                loaded without host skills, a sys tree or this machine's own
                history, act() recorded in sent as (sends, logs) and refusing
                every send while refused, and me, this process as (pid,
                start) of a living holder.
        """
        self.queue = fixtures._load(fixtures.QUEUE)
        self.enterContext(fixtures.everywhere(self.queue, "HISTORIES", (self.history_file, self.kept)))
        self.sent: list[tuple[list, list[str]]] = []
        self.refused = False
        self.enterContext(fixtures.everywhere(self.queue, "HOST_SKILLS", self.base / "no-skills"))
        self.enterContext(fixtures.everywhere(self.queue, "SYS", self.base / "no-sys"))
        self.enterContext(fixtures.everywhere(self.queue, "act", side_effect=self.act))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.me = os.getpid(), self.queue.identity(os.getpid())

    def act(self, sends: list, logs: list[str], _session: str) -> list[str]:
        self.sent.append((sends, logs))
        return [label for label, _ in sends] if self.refused else []

    def stored(self, n: int, status: str, **fields: object) -> dict:
        me = self.me if status == "active" else (None, None)
        return {**fixtures.stored(n, status, self.me, me), "id": f"deploy-{n}", "kind": "deploy", "code": self.queue.CODE, "polled": time.time(), **fields}

    def store(self) -> dict:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))

    def keep(self, data: dict) -> None:
        (self.root / "queue.json").write_text(json.dumps(data), encoding="utf-8")

    def posts(self) -> list[bool]:
        return [bool(sends) for sends, _ in self.sent]

    def polled(self, entry_id: str, polls: int) -> int | None:
        """Returns:
            The exit code of wait() for entry_id, STOPPED once polls polls
            ran without a grant, None for a grant.
        """
        caught: list[int] = []
        paused: list[int] = []

        def pause(_wake: int, _spent: float) -> None:
            paused.append(1)
            if len(paused) == polls:
                caught.append(signal.SIGTERM)

        with fixtures.everywhere(self.queue, "pause", side_effect=pause):
            return self.queue.wait(self.queue.config(), entry_id, caught, -1)[0]


def cpu_seconds(pids: list[int]) -> float:
    """Returns:
        The CPU seconds the processes pids and the children they waited for
        have used so far.
    """
    used = [Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rpartition(")")[2].split()[11:15] for pid in pids]
    return sum(int(ticks) for fields in used for ticks in fields) / os.sysconf("SC_CLK_TCK")


def stored_yet(condition: Callable[[], bool]) -> bool:
    try:
        return condition()
    except FileNotFoundError:
        return False


class RealHolds:
    def wait_for(self, condition: Callable[[], bool]) -> None:
        """Args:
            condition: what kvb_org_queue.support.Commands.wait_for waits for;
                a store no real hold has written yet counts as not met, and
                its deadline still ends the wait.
        """
        fixtures.Commands.wait_for(self, functools.partial(stored_yet, condition))

    def real_hold(self, name: str, defect: str, kind: str, *command: str, cwd: Path | None = None) -> tuple[subprocess.Popen, Path]:
        """Args:
            self: a unittest.TestCase whose setUp ran
                kvb_org_queue.support.Commands.setUp (base, env, addCleanup).
            name: names the hold's stderr file under base.
            defect: the queue.py function that raises TypeError while
                base/DEFECT exists, NO_DEFECT for none.
            kind: the queue kind of the hold.
            command: what the hold runs, polling every POLL seconds on the
                host load LOAD (CPU, RAM percent).
            cwd: the directory the hold starts in, its workdir and so its
                line; base when None.

        Returns:
            (the hold process, its stderr file).
        """
        err = self.base / f"{name}.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(
                [sys.executable, "-c", HARNESS, str(fixtures.QUEUE), str(POLL), str(self.base / DEFECT), defect,
                 "hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--", *command],
                cwd=cwd or self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle,
            )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        return hold, err
