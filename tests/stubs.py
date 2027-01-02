import contextlib
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

STUBS = Path(__file__).resolve().parent / "fixtures" / "stubs"
COOL_CORES = 4


def stub(name: str, target: Path) -> Path:
    """Args:
        name: path of a stub relative to tests/fixtures/stubs, such as hub/runner/login-shell.sh.
        target: path of the executable copy; missing parents are created, an
            existing file or link there is replaced, never written through.

    Returns:
        target.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    shutil.copyfile(STUBS / name, target)
    target.chmod(0o755)
    return target


def own_python(name: str) -> str:
    """Args:
        name: path of a Python stub relative to tests/fixtures/stubs.

    Returns:
        Its text, to be started by the interpreter of the tests, whatever PATH the caller has.
    """
    return (STUBS / name).read_text(encoding="utf-8").replace("/usr/bin/env python3", sys.executable, 1)


def free_memory(base: Path) -> dict[str, str]:
    """Args:
        base: directory that receives proc/, a /proc stand-in with three
            quarters of the RAM available and no swap.

    Returns:
        The environment that points a queue under test at it and at a cgroup
        root without a container or an editor, so its answer never depends
        on the swap, the memory pressure or the containers of the host.
    """
    proc = base / "proc"
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable: 12000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")
    return {"KVB_PROC_ROOT": str(proc), "KVB_CGROUP_ROOT": str(base / "cgroup")}


def cool_sys(base: Path) -> Path:
    """Args:
        base: directory that receives cool-sys/, a /sys stand-in for KVB_QUEUE_SYS.

    Returns:
        base/cool-sys, whose one coretemp sensor reads 40 °C on its package
        and on each of its COOL_CORES `Core N` inputs, so a queue under test
        never waits on the host's real temperatures (requirement 410
        decision 8).
    """
    sensor = base / "cool-sys" / "class" / "hwmon" / "hwmon0"
    sensor.mkdir(parents=True, exist_ok=True)
    (sensor / "name").write_text("coretemp\n", encoding="utf-8")
    labels = ["Package id 0", *(f"Core {core}" for core in range(COOL_CORES))]
    for index, label in enumerate(labels, 1):
        (sensor / f"temp{index}_label").write_text(f"{label}\n", encoding="utf-8")
        (sensor / f"temp{index}_input").write_text("40000\n", encoding="utf-8")
    return base / "cool-sys"


def queue_env(base: Path, root: Path, config: Path) -> dict[str, str]:
    """Args:
        base: the folder of the test; its home/ becomes HOME.
        root: the council directory.
        config: the config of the queue.

    Returns:
        The environment of a queue under test with temperatures and a memory
        state of its own.
    """
    return {
        "PATH": os.environ["PATH"], "HOME": str(base / "home"), "GIT_CEILING_DIRECTORIES": str(base.parent),
        "AGENTS_COUNCIL_ROOT": str(root), "AGENTS_COUNCIL_CONFIG": str(config), "CLAUDE_PROJECT_DIR": str(base / "project"),
        "KVB_QUEUE_SYS": str(cool_sys(base)), **free_memory(base),
    }


@contextlib.contextmanager
def one_busy_core() -> Iterator[None]:
    """Keep one core of the host busy, so a test that needs load never meets an idle one."""
    with subprocess.Popen([sys.executable, str(STUBS.parent / "one_busy_core.py")]) as busy:
        try:
            yield
        finally:
            busy.kill()
