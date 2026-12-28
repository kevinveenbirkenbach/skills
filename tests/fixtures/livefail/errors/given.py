import json
import os
import unittest

import pytest

SECRETS = json.loads(os.environ["SECRETS"])


class TestSecrets(unittest.TestCase):
    def test_compared(self):
        for value in SECRETS.values():
            assert value == "x"

    def test_each(self):
        for name, value in SECRETS.items():
            with self.subTest(value=value):
                assert value == "x"
            with self.subTest(name, how="unittest"):
                self.assertEqual(["a", value], ["a", "x"])
            with self.subTest(name, how="message"):
                raise ValueError("refused " + value)
            with self.subTest(name, how="long"):
                raise ValueError("word " * 790 + value + " word" * 790)


class TestHubAQrOfSha256X509V3:
    @pytest.mark.parametrize("key", [SECRETS["token"]])
    def test_p256_es256_v3_x509_a1(self, key):
        assert False


@pytest.mark.parametrize("at", [0, 1])
def test_config(at):
    raise ValueError(f"password = '{SECRETS['named'][at]}'")
