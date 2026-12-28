import re

import pytest


class Own(Exception):
    pass


def broken(*args, **kwargs):
    raise Own("patched")


def not_called(*args, **kwargs):
    pytest.fail("must not be called")


@pytest.mark.parametrize("stub", [broken, not_called])
def test_patched(monkeypatch, stub):
    monkeypatch.setattr(re, "finditer", stub)
    assert False


def test_later():
    pass
