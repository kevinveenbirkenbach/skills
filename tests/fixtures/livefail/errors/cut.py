import unittest

import pytest

PASSWORD, OTHER = "correct-horse-" + "battery-staple", "some-words-in-a-row-of-words"
RANDOM = "eRqhqWJYAXeRpz" + "ds3mOjAqnJ"
KEY_ID = "AK" + "IA" + "Q7RZ" * 4
HEAD = "-----BEGIN RSA " + "PRIVATE KEY-----\n"
WORDS = "the job of the night cannot reach the store " * 30
FORMS = ["postgresql://service_account_production_eu:" + "%s@db.example.org/app", 'password = "%s"']
form = pytest.mark.parametrize("form", FORMS, ids=["login", "name"])
equal = unittest.TestCase().assertEqual


@form
def test_skipped(form):
    text = WORDS[:50] + form + WORDS[:70]
    assert text % PASSWORD == text % OTHER


def test_skipped_behind():
    assert FORMS[1] % PASSWORD + WORDS[:70] == FORMS[1] % ("x" + PASSWORD[1:]) + WORDS[:70]


def test_skipped_header():
    assert HEAD + PASSWORD == HEAD + OTHER


@form
@pytest.mark.parametrize("before", range(0, 60, 5))
def test_cut_by_unittest(form, before):
    equal(WORDS[:before] + " " + form % PASSWORD + " and gave up", "ok")


@form
@pytest.mark.parametrize("before", range(520, 640, 9))
def test_cut_by_pytest(form, before):
    assert WORDS[:before] + " " + form % PASSWORD + " and gave up " + WORDS[:300] == "ok"


@form
@pytest.mark.parametrize("before", range(1, 76, 7))
def test_wrapped(form, before):
    equal([(WORDS[:before] + " " + form % PASSWORD).encode()], [])


@form
@pytest.mark.parametrize("before", range(4, 76, 7))
@pytest.mark.parametrize("turn", [1, -1])
def test_wrapped_beside_another(form, before, turn):
    equal(*[[(WORDS[:before] + " " + form % word).encode() for word in words] for words in ((PASSWORD, "a"), (OTHER, "b"))][::turn])


@pytest.mark.parametrize("before", range(1, 76, 7))
def test_wrapped_behind_its_name(before):
    equal([WORDS[:before] + " " + FORMS[1] % PASSWORD + " " + WORDS[:80]], [])


@pytest.mark.parametrize(
    "text",
    [
        repr("start\n" + KEY_ID + "\n"),
        repr("start\t" + KEY_ID),
        "\x1b[31m" + KEY_ID + "\x1b[0m",
        repr("\x1b[31m" + KEY_ID),
        "bad config: " + repr(str({"password": PASSWORD, "note": "it's"})),
    ],
    ids=["newline", "tab", "colour", "printed colour", "quote"],
)
def test_escaped(text):
    raise RuntimeError(text)


@pytest.mark.parametrize("host, key", [("production-database-main", RANDOM)])
def test_joined(host, key):
    assert False
