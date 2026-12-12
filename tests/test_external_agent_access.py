from __future__ import annotations

import unittest

from hub_support import b64, key
from kvb_orchestrator import agentaccess as access
from kvb_orchestrator.council import CLASSES
from kvb_orchestrator.fields import NAME_LIMIT
from kvb_orchestrator.messaging import EVERYONE

PRINCIPAL = "0123456789abcdef"
CLOSED = dict.fromkeys(access.AREAS, "none")


def fields(**changes: object) -> dict:
    found = {"name": "Hermes", "key": b64(key(-8, "access-unit").spki[-32:]), "read": ["post", "newsletter"], "post": ["newsletter"], "scopes": dict(CLOSED), "assignable": False}
    return {**found, **changes}


class TestAccessItem(unittest.TestCase):
    def test_a_well_formed_item_of_either_kind_passes(self):
        for external in (True, False):
            with self.subTest(external=external):
                self.assertIsNone(access.access_problem(access.access_item(PRINCIPAL, external, fields(), 7)))
        self.assertEqual(access.access_item(PRINCIPAL, True, fields(), 0)["kind"], access.EXTERNAL_KIND)
        self.assertEqual(access.access_item(PRINCIPAL, False, fields(), 0)["kind"], access.ACCESS_KIND)

    def test_a_principal_of_either_kind_without_a_valid_key_is_refused(self):
        for external in (True, False):
            for text in ("", None, "A" * 43, b64(bytes(32))):
                with self.subTest(external=external, key=text):
                    self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, external, fields(key=text), 0)))

    def test_a_radio_name_the_radio_would_rewrite_or_that_names_everyone_is_refused(self):
        for name in ("", " Hermes", "Hermes ", "Her  mes", "Hermes (node)", "Hermes session", f"Hermes{EVERYONE}", "line\nbreak", "x" * (NAME_LIMIT + 1), None, 5):
            with self.subTest(name=name):
                self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, True, fields(name=name), 0)))

    def test_names_of_another_script_width_or_mark_are_refused(self):
        for name in ("\N{CYRILLIC CAPITAL LETTER EM}ain", "\U0000ff2d\U0000ff41\U0000ff49\U0000ff4e", "Mai\N{COMBINING ACUTE ACCENT}n", "\N{LATIN SMALL LETTER LONG S}tage", "Ma\N{ZERO WIDTH SPACE}in"):
            with self.subTest(name=name):
                self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, True, fields(name=name), 0)))

    def test_negative_control_plain_ascii_names_pass(self):
        for name in ("Hermes", "Hermes Node 2", "ext-agent_1.0", "Hubert Tohr", "GitHub Bot", "x" * NAME_LIMIT):
            with self.subTest(name=name):
                self.assertIsNone(access.access_problem(access.access_item(PRINCIPAL, True, fields(name=name), 0)))

    def test_channels_outside_the_radio_classes_or_out_of_order_or_twice_are_refused(self):
        for channels in (["broadcast", "post"], ["post", "post"], ["sms"], "post", [1], None):
            with self.subTest(channels=channels):
                self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, False, fields(read=channels), 0)))
                self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, False, fields(post=channels), 0)))

    def test_every_radio_class_is_a_channel(self):
        self.assertIsNone(access.access_problem(access.access_item(PRINCIPAL, False, fields(read=list(CLASSES), post=list(CLASSES)), 0)))

    def test_every_area_must_hold_one_level(self):
        missing = {area: level for area, level in CLOSED.items() if area != "secrets"}
        for scopes in (missing, {**CLOSED, "extra": "read"}, {**CLOSED, "rasci": "admin"}, {**CLOSED, "rasci": None}, ["rasci"]):
            with self.subTest(scopes=scopes):
                self.assertIsNotNone(access.access_problem(access.access_item(PRINCIPAL, False, fields(scopes=scopes), 0)))

    def test_a_forged_shape_kind_principal_flag_or_slot_is_refused(self):
        good = access.access_item(PRINCIPAL, False, fields(), 0)
        for item in ({**good, "kind": "grant"}, {**good, "principal": "ALICE"}, {**good, "assignable": "yes"}, {**good, "after": -1}, {**good, "after": True},
                     {**good, "extra": 1}, {name: value for name, value in good.items() if name != "scopes"}, {name: value for name, value in good.items() if name != "name"}, None, []):
            with self.subTest(item=item):
                self.assertIsNotNone(access.access_problem(item))

    def test_token_items_carry_a_sha256_digest_or_nothing(self):
        self.assertIsNone(access.token_problem(access.token_item(PRINCIPAL, "a" * 64, 3)))
        self.assertIsNone(access.token_problem(access.token_item(PRINCIPAL, "", 3)))
        for digest in ("A" * 64, "a" * 63, None, 5):
            with self.subTest(digest=digest):
                self.assertIsNotNone(access.token_problem(access.token_item(PRINCIPAL, digest, 3)))


class TestScopes(unittest.TestCase):
    def test_the_scope_matrix_grants_exactly_up_to_the_signed_level(self):
        grants = {
            ("none", "none"): True, ("none", "read"): False, ("none", "write"): False,
            ("read", "none"): True, ("read", "read"): True, ("read", "write"): False,
            ("write", "none"): True, ("write", "read"): True, ("write", "write"): True,
        }
        for area in access.AREAS:
            for (held, wanted), granted in grants.items():
                with self.subTest(area=area, held=held, wanted=wanted):
                    self.assertEqual(access.allows({**CLOSED, area: held}, area, wanted), granted)

    def test_an_area_that_is_not_set_or_holds_no_level_means_none(self):
        for scopes in ({}, None, {"rasci": "admin"}, {"rasci": ["write"]}, {"memory": "write"}):
            with self.subTest(scopes=scopes):
                self.assertFalse(access.allows(scopes, "rasci", "read"))
                self.assertTrue(access.allows(scopes, "rasci", "none"))


class TestLabels(unittest.TestCase):
    def setUp(self):
        self.rows = access.learning_rows({"learnings": [
            {"id": "a", "text": "home only", "label": "private"},
            {"id": "b", "text": "crew", "label": "team"},
            {"id": "c", "text": "everyone", "label": "shared"},
            {"id": "d", "text": "unlabelled"},
            {"id": "e", "text": "odd", "label": "public"},
            {"id": 5, "text": "broken"},
        ]})

    def test_a_missing_or_unknown_label_reads_as_private(self):
        self.assertEqual({row["id"]: row["label"] for row in self.rows}, {"a": "private", "b": "team", "c": "shared", "d": "private", "e": "private"})

    def test_only_shared_learnings_leave_the_host(self):
        self.assertEqual([row["id"] for row in access.leaving(self.rows)], ["c"])

    def test_negative_control_the_same_learnings_relabelled_shared_all_leave(self):
        relabelled = [{**row, "label": access.LEAVING} for row in self.rows]
        self.assertEqual(access.leaving(relabelled), relabelled)


class TestAssignability(unittest.TestCase):
    def test_the_assign_action_is_offered_for_a_signed_assignable_principal_only(self):
        item = access.access_item(PRINCIPAL, False, fields(assignable=True), 0)
        self.assertEqual(access.offers(item), [access.ASSIGN])
        self.assertEqual(access.offers({**item, "assignable": False}), [])
        self.assertEqual(access.offers({**item, "assignable": "true"}), [])
        self.assertEqual(access.offers(None), [])


class TestAllowlist(unittest.TestCase):
    def test_only_the_keys_the_shape_names_pass_at_any_depth(self):
        shape = {"id": access.SCALAR, "rows": [{"text": access.SCALAR}]}
        answer = {"id": "x", "token": "t", "rows": [{"text": "a", "proof": {"payload": 1}}, {"text": "b", "api_key": "k"}], "secret": "s"}
        self.assertEqual(access.allowed(answer, shape), {"id": "x", "rows": [{"text": "a"}, {"text": "b"}]})

    def test_a_value_of_another_shape_reads_as_none(self):
        shape = {"id": access.SCALAR, "rows": [access.SCALAR], "nested": {"keep": access.SCALAR}}
        answer = {"id": {"password": "p"}, "rows": [{"credential": "c"}, "kept"], "nested": ["private_key"]}
        self.assertEqual(access.allowed(answer, shape), {"id": None, "rows": [None, "kept"], "nested": None})

    def test_a_schema_keeps_its_keywords_and_properties_and_drops_anything_planted_at_any_depth(self):
        schema = {"type": "object", "additionalProperties": False, "required": ["text"], "properties": {
            "text": {"type": "string", "description": "The text."},
            "to": {"type": "array", "maxItems": 4, "items": {"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"]}},
        }}
        planted = {**schema, "token": "t", "properties": {**schema["properties"], "to": {**schema["properties"]["to"], "items": {**schema["properties"]["to"]["items"], "api_key": "k"}},
                                                          "planted-secret-name": {"type": "string"}, "text": {**schema["properties"]["text"], "password": "p"}}}
        self.assertEqual(access.allowed(schema, access.SCHEMA), schema)
        self.assertEqual(access.allowed(planted, access.SCHEMA), schema)
        self.assertIsNone(access.allowed(["not", "a", "schema"], access.SCHEMA))


if __name__ == "__main__":
    unittest.main()
