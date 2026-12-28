import builtins
import json
import os
import time

import pytest

CALLED = [(os, "write"), (os, "open"), (os, "close"), (json, "dumps"), (time, "gmtime"), (time, "strftime"), (builtins, "open")]


def broken(*args, **kwargs):
    raise OSError("patched")


@pytest.mark.parametrize("module, name", CALLED)
def test_patched(module, name, monkeypatch):
    monkeypatch.setattr(module, name, broken)
    assert False


def test_closed():
    os.closerange(3, 256)
    assert False
