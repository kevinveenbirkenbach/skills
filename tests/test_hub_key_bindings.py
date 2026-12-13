from __future__ import annotations

import copy
import json
import unittest

from hub_case import HubCase
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.keybindings import (
    ACTIONS_LIMIT,
    BINDINGS_LIMIT,
    binding,
    key_bindings,
)
from kvb_orchestrator.viewstore import VIEW, valid_view, value_at

VALID = {"go-resources": ["g r", "6", "Ctrl+("], "help": [], "view-rules-keys": ["Shift+F10"], "match-accept": ["d", "Alt+ArrowRight", "ä"]}
MALFORMED = {
    "not a map": ["go-home"],
    "action id in capitals": {"Go-Home": ["g h"]},
    "action id with a space": {"go home": ["g h"]},
    "action id too long": {"a" * 65: ["g h"]},
    "bindings not a list": {"go-home": "g h"},
    "binding not text": {"go-home": [1]},
    "a gamepad button": {"palette": ["pad:A"]},
    "upper-case letter": {"go-home": ["D"]},
    "three chords": {"go-home": ["g h x"]},
    "double space": {"go-home": ["g  h"]},
    "empty binding": {"go-home": [""]},
    "a control character": {"go-home": ["\u0007"]},
    "a repeated binding": {"go-home": ["g h", "g h"]},
    "too many bindings": {"go-home": [str(digit) for digit in range(BINDINGS_LIMIT + 1)]},
    "too many actions": {f"action-{index}": [] for index in range(ACTIONS_LIMIT + 1)},
}


def change(values: dict, expected: dict) -> bytes:
    return json.dumps({"set": values, "expect": expected}).encode()


class TestKeyBindings(unittest.TestCase):
    def test_chords_and_sequences_as_chord_of_writes_them_are_bindings(self):
        for key in ("d", "Shift+d", "Ctrl+k", "Ctrl+(", "Ctrl+Alt+Shift+F10", "g m", "?", "ArrowLeft", "Space", "ä"):
            with self.subTest(key=key):
                self.assertTrue(binding(key))

    def test_a_valid_section_passes_unchanged_and_sits_in_the_default_document(self):
        self.assertEqual(key_bindings(copy.deepcopy(VALID)), VALID)
        self.assertEqual(VIEW["keys"], {"bindings": {}, "templates": {}})
        doc = {**copy.deepcopy(VIEW), "keys": {"bindings": copy.deepcopy(VALID), "templates": {}}}
        self.assertEqual(valid_view(doc)["keys"]["bindings"], VALID)

    def test_a_malformed_section_is_refused(self):
        for name, value in MALFORMED.items():
            with self.subTest(case=name), self.assertRaises(ToolError):
                key_bindings(value)
        for name, doc in {"keys missing": {key: value for key, value in VIEW.items() if key != "keys"}, "unknown key": {**VIEW, "keys": {"bindings": {}, "pads": {}}}}.items():
            with self.subTest(case=name), self.assertRaises(ToolError):
                valid_view(copy.deepcopy(doc))


class TestHubKeyBindings(HubCase):
    def patch(self, body: bytes) -> tuple[int, bytes]:
        status, _, answer = self.call("PATCH", "/api/view", body, {**self.guard(self.host), "Content-Type": "application/json"})
        return status, answer

    def view(self) -> dict:
        status, _, body = self.get("/api/view")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_the_view_store_keeps_a_valid_keys_section_for_every_browser(self):
        status, body = self.patch(change({"keys.bindings": VALID}, {"keys.bindings": {}}))
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["keys"]["bindings"], VALID)
        self.assertEqual(value_at(self.view(), "keys.bindings"), VALID)
        self.assertEqual(json.loads((self.state / "view.json").read_text(encoding="utf-8"))["keys"]["bindings"], VALID)

    def test_a_malformed_keys_section_answers_400_and_stores_nothing(self):
        self.assertEqual(self.patch(change({"keys.bindings": VALID}, {"keys.bindings": {}}))[0], 200)
        stored = self.state / "view.json"
        before = stored.read_bytes()
        for name, value in MALFORMED.items():
            with self.subTest(case=name):
                status, answer = self.patch(change({"keys.bindings": value}, {"keys.bindings": VALID}))
                self.assertEqual(status, 400, answer)
                self.assertEqual(stored.read_bytes(), before)
        self.assertEqual(self.patch(change({"keys": {"bindings": {}, "pads": {}}}, {"keys": {"bindings": VALID, "templates": {}}}))[0], 400)
        self.assertEqual(value_at(self.view(), "keys.bindings"), VALID)


if __name__ == "__main__":
    unittest.main()
