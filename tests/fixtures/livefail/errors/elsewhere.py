import dataclasses
import json
import pprint
import re
import unittest

import pytest

PASSWORD, SLASHED = "correct-horse-" + "battery-staple", "Zt5NyMwQ/oLp3iUe/" + "YrT1qAsDfGh/jKlZxCv"
KEY_ID, DASHED = "AK" + "IA" + "Q7RZ" * 4, "eRq-hqWJYAX" + "eRpzds3mOjAq"
LOGIN = "postgresql://service_account:" + "%s@db.example.org/app"
SIGNS, KEY = "aB3(dE5[gH7*jK9+mN1", "-----BEGIN RSA " + "PRIVATE KEY-----\n"
PARTS = ["aB3", "dE5", "gH7", "jK9", "mN1", "pQ2", "rS4"]
WORDS = "the job of the night cannot reach the store and " * 3
equal = unittest.TestCase().assertEqual


@dataclasses.dataclass
class Settings:
    user: str
    password: str


@pytest.fixture
def password():
    return PASSWORD


def refused(password):
    return False


def test_one_field():
    assert Settings("me", PASSWORD) == Settings("me", "x")


def test_fixture(password):
    assert refused(password)


def test_not_in_the_log(password):
    assert password not in "connecting to " + LOGIN % PASSWORD


def test_no_login_in_the_log():
    assert PASSWORD not in "connecting to " + LOGIN % PASSWORD


def test_no_sign_in_the_log():
    assert "@" not in WORDS[:60] + LOGIN % PASSWORD + " and gave up"


def test_login_with_signs():
    raise OSError("no " + LOGIN % SIGNS + ", " + SIGNS)


def test_long_message():
    raise ValueError(PASSWORD + " refused\n" + "a b\n" * 2000 + f'password = "{PASSWORD}"\n' + "a b\n" * 20_000)


def test_two_lines():
    equal(WORDS + f'\npassword =\r\n"{PASSWORD}"\n' + WORDS, "")


def test_long_key():
    raise ValueError(KEY + (SLASHED + "\n") * 200)


def test_domain():
    raise OSError("proxy http://CORP\\nancy:" + PASSWORD + "@proxy.example.org refused")


def test_next_line():
    raise ValueError(repr(f'{{"password":\n\t"{PASSWORD}"}}'))


def test_expression():
    raise ValueError(repr(re.escape(f'password = "{PASSWORD}"')))


def test_colour():
    raise ValueError(json.dumps("\x1b[31m" + KEY_ID) + repr("\x1b[0K" + KEY_ID) + ascii("\U0001f511" + KEY_ID))


def test_dashes():
    raise ValueError("no " + "-".join(PARTS))


def test_colour_inside():
    raise ValueError('password = "' + PASSWORD.replace("horse", "\x1b[01;31m\x1b[Khorse\x1b[m\x1b[K") + '"')


def test_colour_between():
    raise ValueError("\x1b[1mkey\x1b[0m" + KEY_ID)


@pytest.mark.parametrize("host, key", [("production-database-main", DASHED)])
def test_between_parameters(host, key):
    assert False


@pytest.mark.parametrize("more", range(40))
def test_key_without_its_header(more):
    equal(WORDS[: 100 + more] + "\n" + KEY + (SLASHED + "\n") * 3 + "=" * more, "ok")


@pytest.mark.parametrize("before", range(40, 80, 5))
def test_key_with_a_wrapped_header(before):
    raise ValueError(pprint.pformat([WORDS[:before] + KEY + (SLASHED + "\n") * 2]))


@pytest.mark.parametrize("before", range(0, 80, 5))
def test_first_line(before):
    assert False, pprint.pformat([(WORDS[:before] + LOGIN % PASSWORD + " " + WORDS[:50]).encode()])


@pytest.mark.parametrize("before", range(0, 80, 5))
def test_group(before):
    try:
        equal([(WORDS[:before] + LOGIN % PASSWORD).encode()], [])
    except AssertionError as error:
        raise ExceptionGroup("tasks", [error])


class TestNames(unittest.TestCase):
    def test_parts(self):
        with self.subTest(token=PASSWORD):
            self.fail("no " + PASSWORD)


setattr(TestNames, "test_login_0_" + KEY_ID, lambda self: self.fail("no"))
