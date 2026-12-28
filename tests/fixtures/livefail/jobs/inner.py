import os
import queue
from pathlib import Path


def test_inner():
    assert Path(queue.__file__).parent == Path(os.__file__).parent
    assert False, "inner"
