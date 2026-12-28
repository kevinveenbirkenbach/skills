import pytest


@pytest.fixture
def closing():
    yield
    raise ValueError("still open")


def test_twice(closing):
    assert not "left"


@pytest.mark.xfail(strict=True, reason="known")
def test_mended():
    pass


@pytest.mark.xfail
def test_known():
    assert False


def test_parts_and_more(subtests):
    with subtests.test("first", size=1):
        assert False
    raise KeyError("more")


@pytest.mark.xfail(strict=True, raises=KeyError, reason="both")
def test_parts_and_mended(subtests):
    with subtests.test("part", size=3):
        assert False


def test_parts_only(subtests):
    with subtests.test("only", size=2):
        assert False
