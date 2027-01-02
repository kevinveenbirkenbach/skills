import unittest

import _plain_session
import fixture_rules
import gitobjects

fixture_rules.fence()
_plain_session.hears_signals()
_plain_session.drops_variables()

SENDABLE = (str, int, float, bool, type(None))
_subtest = unittest.TestCase.subTest


def sendable(value: object) -> object:
    """Args:
        value: a subTest parameter or message.

    Returns:
        value itself when pytest-xdist can send it to the controller, else its repr.
    """
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return repr(value)
        return value
    return value if isinstance(value, SENDABLE) else repr(value)


def subTest(self, msg=unittest.case._subtest_msg_sentinel, **params):
    # Trip-wire: pytest-xdist serializes subtest reports through execnet, which refuses Path, exception and
    # surrogate-string parameters and fails the test; unittest alone never loads this file.
    shown = msg if msg is unittest.case._subtest_msg_sentinel else sendable(msg)
    return _subtest(self, shown, **{key: sendable(value) for key, value in params.items()})


unittest.TestCase.subTest = subTest


def pytest_terminal_summary(terminalreporter):
    lacks = _plain_session.lacks(gitobjects.GIT) if terminalreporter.stats.get("failed") else []
    if lacks:
        terminalreporter.write_line(f"Tests can be red for this machine alone. They need: {'; '.join(lacks)}.")
