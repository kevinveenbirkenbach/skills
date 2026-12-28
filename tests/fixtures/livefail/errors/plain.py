import json
import unittest

import pytest

NAME, NOTHING = "bolt", ""
FOLDER, TABLE, DATA = "C:\\bolt\\", '"id","name"\n"1","bolt"\n', b"abc"
LINES = "parts:\n" + "".join(f'- "item{number}"\n' for number in range(200))
WORDS = "some words of a text that pprint wraps after eighty characters, and not one word earlier " * 2
equal = unittest.TestCase().assertEqual


def test_line_end():
    assert NOTHING == "\n"


def test_line_end_as_key():
    {}["\n"]


def test_line_end_in_list():
    assert ["a", "\n", "b"] == ["a", "b"]


def test_dots():
    raise ValueError(repr("Waiting...\nerror: no space\nWait...\n"))


def test_tab():
    raise ValueError(repr("a\nb\tc"))


def test_backslash():
    assert json.dumps('a"b') == '"a"b"'


def test_folder():
    assert FOLDER == "C:\\bolt"


def test_skipped():
    assert "a b " * 20 + "bolt" + " a b" * 20 == "a b " * 20 + "nuts" + " a b" * 20


@pytest.mark.parametrize("version", ["a1B2c3D4e5F6g7"])
def test_version(version):
    assert version == "a1B2c3"


def test_table():
    assert TABLE == '"id","name"\n"1","nut"\n'


def test_bytes():
    assert DATA == b"abd"


def test_sets():
    assert {b"bolt", b"nut"} == set()


def test_names():
    equal({"bolt", "nut "}, {"screw"})


def test_wrapped():
    equal([WORDS, 1], [WORDS, 2])


def test_many_lines():
    unittest.TestCase().assertIn("nut", LINES)


def test_backslashes():
    raise ValueError("bad pattern: " + "\\" * 200_000)


def test_statement():
    raise ValueError(
        "cannot read " + NAME,
        "in the folder",
    )
