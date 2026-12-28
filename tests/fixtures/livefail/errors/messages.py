import pytest


@pytest.mark.parametrize("width", [10, 150, 5000])
def test_long(width):
    raise ValueError("broken\n" + "\n".join(f"{number} {'x' * width}" for number in range(40)))


def test_missing(nowhere):
    pass


def test_plain():
    pytest.fail("said plainly", pytrace=False)


def test_bytes():
    raise ValueError("caf\xe9 \udcff " + repr("a\nb\tc") + " \x00 \x1b[31mred\x1b[0m")


def test_login():
    raise ValueError("http://me:" + "go@db refused, go on")
