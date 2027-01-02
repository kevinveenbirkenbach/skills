import time
from pathlib import Path

HERE = Path(__file__).parent


def waited(done):
    end = time.monotonic() + 60
    while not done():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_waits():
    (HERE / "started").touch()
    waited(lambda: (HERE.parent / "live.jsonl").stat().st_size)


def test_fails():
    waited((HERE / "started").exists)
    assert False
