import time
from pathlib import Path


def test_slow():
    end = time.monotonic() + 60
    while not Path(__file__).with_name("go").exists():
        assert time.monotonic() < end
        time.sleep(0.01)
