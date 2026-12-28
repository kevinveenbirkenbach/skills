import time
from pathlib import Path


def test_slow():
    while not Path(__file__).with_name("go").exists():
        time.sleep(0.01)
