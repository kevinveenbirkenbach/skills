import shutil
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
