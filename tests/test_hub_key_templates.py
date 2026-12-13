from __future__ import annotations

import copy
import json
import unittest
from unittest import mock

from hub_case import HubCase
from kvb_orchestrator import viewstore
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.keybindings import LABEL_LIMIT, TEMPLATES_LIMIT, key_templates
from kvb_orchestrator.viewstore import VIEW, valid_view, value_at

COUCH = {"couch": {"label": "Couch", "keys": {"match-accept": ["pad:A", "k"], "match-reject": ["pad:B"], "go-match": ["g m"]}}}
MALFORMED = {
    "not a map": ["couch"],
    "profile id in capitals": {"Couch": COUCH["couch"]},
    "too many templates": {f"profile-{index}": COUCH["couch"] for index in range(TEMPLATES_LIMIT + 1)},
    "template without keys": {"couch": {"label": "Couch"}},
    "template with an extra field": {"couch": {**COUCH["couch"], "active": True}},
    "blank label": {"couch": {"label": "  ", "keys": {}}},
    "label too long": {"couch": {"label": "x" * (LABEL_LIMIT + 1), "keys": {}}},
    "keys not a map": {"couch": {"label": "Couch", "keys": ["k"]}},
    "action id in capitals": {"couch": {"label": "Couch", "keys": {"Match-Accept": ["k"]}}},
    "a malformed pad button": {"couch": {"label": "Couch", "keys": {"match-accept": ["pad:"]}}},
    "an upper-case letter": {"couch": {"label": "Couch", "keys": {"match-accept": ["K"]}}},
    "a repeated binding": {"couch": {"label": "Couch", "keys": {"match-accept": ["k", "k"]}}},
}


def change(values: dict, expected: dict) -> bytes:
    """Args:
        values: view paths to their new values.
        expected: view paths to the values the change expects there now.

    Returns:
        The PATCH body of /api/view.
    """
    return json.dumps({"set": values, "expect": expected}).encode()


class TestKeyTemplates(unittest.TestCase):
    def test_a_template_of_keys_and_pad_buttons_passes_and_the_default_has_none(self):
        self.assertEqual(key_templates(copy.deepcopy(COUCH)), COUCH)
        self.assertEqual(VIEW["keys"]["templates"], {})
        doc = {**copy.deepcopy(VIEW), "keys": {"bindings": {}, "templates": copy.deepcopy(COUCH)}}
        self.assertEqual(valid_view(doc)["keys"]["templates"], COUCH)

    def test_a_label_is_kept_trimmed(self):
        self.assertEqual(key_templates({"couch": {"label": " Couch ", "keys": {}}}), {"couch": {"label": "Couch", "keys": {}}})

    def test_a_malformed_template_is_refused(self):
        for name, value in MALFORMED.items():
            with self.subTest(case=name), self.assertRaises(ToolError):
                key_templates(value)


class TestHubKeyTemplates(HubCase):
    def patch(self, body: bytes) -> tuple[int, bytes]:
        """Args:
            body: a PATCH body of /api/view.

        Returns:
            The status and the answer.
        """
        status, _, answer = self.call("PATCH", "/api/view", body, {**self.guard(self.host), "Content-Type": "application/json"})
        return status, answer

    def view(self) -> dict:
        """Returns:
            The view document a browser without any state of its own loads.
        """
        status, _, body = self.get("/api/view")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_a_saved_template_reaches_a_fresh_browser_and_survives_on_disk(self):
        status, body = self.patch(change({"keys.templates": COUCH}, {"keys.templates": {}}))
        self.assertEqual(status, 200, body)
        self.assertEqual(value_at(self.view(), "keys.templates"), COUCH)
        self.assertEqual(json.loads((self.state / "view.json").read_text(encoding="utf-8"))["keys"]["templates"], COUCH)

    def test_a_malformed_template_answers_400_and_stores_nothing(self):
        self.assertEqual(self.patch(change({"keys.templates": COUCH}, {"keys.templates": {}}))[0], 200)
        stored = self.state / "view.json"
        before = stored.read_bytes()
        for name, value in MALFORMED.items():
            with self.subTest(case=name):
                status, answer = self.patch(change({"keys.templates": value}, {"keys.templates": COUCH}))
                self.assertEqual(status, 400, answer)
                self.assertEqual(stored.read_bytes(), before)
        self.assertEqual(value_at(self.view(), "keys.templates"), COUCH)

    def test_negative_control_without_the_template_check_a_malformed_template_is_stored(self):
        with mock.patch.object(viewstore, "key_templates", lambda value: value):
            status, answer = self.patch(change({"keys.templates": MALFORMED["template with an extra field"]}, {"keys.templates": {}}))
        self.assertEqual(status, 200, answer)
        self.assertEqual(value_at(self.view(), "keys.templates"), MALFORMED["template with an extra field"])


if __name__ == "__main__":
    unittest.main()
