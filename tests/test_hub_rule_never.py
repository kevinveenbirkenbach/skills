from __future__ import annotations

import time
import unittest

from hub_support import signing
from kvb_orchestrator import rules
from kvb_orchestrator.errors import ToolError

DRAFT = {"kind": "ask", "tool": "Bash", "pattern": "make deploy*", "scope": "/repo*"}
LOCAL_LAST_DAY = 253402300799 - 14 * 3600


def payload(expires: int) -> dict:
    return signing.targeted(signing.rule_payload("0123456789abcdef", ["ask"], "Bash", "make deploy*", "/repo*", expires), [signing.ALL_AGENTS])


class TestRuleNever(unittest.TestCase):
    def test_a_date_from_year_9999_on_is_stored_as_never(self):
        now = time.time()
        for expires in (signing.NEVER_FROM, LOCAL_LAST_DAY, signing.NEVER, signing.NEVER + 86400):
            with self.subTest(expires=expires):
                self.assertEqual(rules.rule_fields({**DRAFT, "expires": expires}, rules.EVERY_AGENT, now)["expires"], signing.NEVER)

    def test_the_cap_still_refuses_a_date_beyond_366_days_before_year_9999(self):
        now = time.time()
        with self.assertRaises(ToolError):
            rules.rule_fields({**DRAFT, "expires": now + 400 * 86400}, rules.EVERY_AGENT, now)

    def test_the_verifier_lets_never_pass_and_still_refuses_any_other_far_date(self):
        now = time.time()
        self.assertEqual(signing.checked_rule(payload(signing.NEVER), now)["expires"], signing.NEVER)
        for expires in (int(now) + 400 * 86400, signing.NEVER - 1, signing.NEVER + 1):
            with self.subTest(expires=expires), self.assertRaises(signing.Refused):
                signing.checked_rule(payload(expires), now)

    def test_a_float_never_is_no_never(self):
        with self.assertRaises(signing.Refused):
            signing.checked_rule(payload(float(signing.NEVER)), time.time())


if __name__ == "__main__":
    unittest.main()
