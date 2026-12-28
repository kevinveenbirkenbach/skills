import time
from pathlib import Path

HERE = Path(__file__).parent


def test_waits():
    (HERE / "started").touch()
    while not (HERE.parent / "live.jsonl").stat().st_size:
        time.sleep(0.01)


def test_fails():
    while not (HERE / "started").exists():
        time.sleep(0.01)
    assert False
