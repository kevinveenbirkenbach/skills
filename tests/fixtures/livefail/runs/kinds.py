import unittest

import pytest


def test_passes():
    pass


def test_fails():
    count = 1
    assert count == 2


@pytest.fixture
def database():
    raise RuntimeError("no database")


def test_setup_fails(database):
    pass


class TestParts(unittest.TestCase):
    def test_parts(self):
        for part in ("bolt", "nut"):
            with self.subTest(part=part):
                self.assertEqual(part, "bolt")
