from __future__ import annotations

import json
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB, signing
from kvb_orchestrator import handover, multichoice
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.register import REGISTER, operator_rows, read_register
from test_hub_one_confirmation import OneConfirmationCase

LABELS = ("Start lane A", "Start lane B", "Start lane C")
COMMANDS = ("git status", "git log -1", "git branch")
PICKED = signing.PICKED
SIGN_ITEMS = HUB / "templates" / "signitems.js"
BOUND_PROBE = r"""
const SignItems = require(process.argv[1]);
const [shown, labels] = JSON.parse(process.argv[2]);
console.log(JSON.stringify(labels.map((label) => SignItems.bound(shown, {kind: "decision", id: shown.id, verb: "approve", label, sha256: ""}))));
"""


def options(directory: str, bound: bool) -> list[dict]:
    """Args:
        directory: the directory every bound row runs in.
        bound: whether each option binds its row.

    Returns:
        Three options, A, B and C, each binding its own row multi-<letter>.
    """
    return [{"label": label, "description": "", **({"row": {"slug": f"multi-{label[-1].lower()}", "command": command, "dir": directory, "reason": "picked"}} if bound else {})}
            for label, command in zip(LABELS, COMMANDS, strict=True)]


class TestMultiChoiceRules(unittest.TestCase):
    def decision(self, multi: bool) -> dict:
        return {"options": options("/repo", True), **({"multi": True} if multi else {})}

    def test_multi_is_false_unless_given_and_only_a_boolean_passes(self):
        self.assertEqual((multichoice.multi_of({}), multichoice.multi_of({"multi": True}), multichoice.multi_of({"multi": False})), (False, True, False))
        for raw in ("true", 1, 0, None, [], "yes"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ToolError, "^multi must be true or false$"):
                multichoice.multi_of({"multi": raw})

    def test_a_multi_recommended_is_labels_in_option_order_or_empty(self):
        parsed = options("/repo", True)
        taken = [multichoice.recommended_of(raw, parsed, True) for raw in ("", f"{LABELS[0]}{PICKED}{LABELS[2]}", LABELS[1])]
        self.assertEqual(taken, ["", f"{LABELS[0]}{PICKED}{LABELS[2]}", LABELS[1]])
        for raw in (f"{LABELS[2]}{PICKED}{LABELS[0]}", f"{LABELS[0]}{PICKED}{LABELS[0]}", f"{LABELS[0]}{PICKED}Other", f"{LABELS[0]}{PICKED}", None, 3):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                multichoice.recommended_of(raw, parsed, True)

    def test_a_single_recommended_never_takes_a_list(self):
        with self.assertRaisesRegex(ToolError, "^recommended must be one of the option labels or an empty string$"):
            multichoice.recommended_of(f"{LABELS[0]}{PICKED}{LABELS[2]}", options("/repo", True), False)

    def test_only_the_picked_labels_bind_their_rows_in_option_order_and_other_text_binds_none(self):
        slugs = {label: [row["slug"] for row in multichoice.bound_rows(self.decision(True), label)] for label in (f"{LABELS[0]}{PICKED}{LABELS[2]}", LABELS[1], f"{LABELS[0]}{PICKED}keep it", "keep it")}
        self.assertEqual(slugs, {f"{LABELS[0]}{PICKED}{LABELS[2]}": ["multi-a", "multi-c"], LABELS[1]: ["multi-b"], f"{LABELS[0]}{PICKED}keep it": [], "keep it": []})

    def test_a_single_decision_never_reads_a_list_as_several_picks(self):
        self.assertEqual([multichoice.bound_rows(self.decision(False), label) for label in (f"{LABELS[0]}{PICKED}{LABELS[2]}", "Other")], [[], []])
        self.assertEqual(multichoice.bound_rows(self.decision(False), LABELS[0]), [options("/repo", True)[0]["row"]])

    def test_two_rows_of_one_slug_are_refused_on_a_multi_card_only(self):
        twice = [{**option, "row": {**option["row"], "slug": "same"}} for option in options("/repo", True)]
        multichoice.distinct_rows(twice, False)
        with self.assertRaises(ToolError):
            multichoice.distinct_rows(twice, True)


class TestMultiDecisionRequest(HubCase):
    def asked(self, **extra: object) -> dict:
        return self.tool("decision_request", {"question": "Which lanes start?", "options": options("/", False), "agent": "Skills", "recommended": "", **extra})

    def test_a_non_boolean_multi_is_refused_with_its_reason(self):
        for raw in ("true", 1, None):
            with self.subTest(raw=raw):
                result = self.asked(multi=raw)
                self.assertEqual((result["isError"], result["content"][0]["text"]), (True, "multi must be true or false"))
        self.assertEqual(self.httpd.hub.decisions.pending(), [])

    def test_a_multi_card_takes_a_recommended_list_and_lists_as_multi(self):
        made = self.asked(multi=True, recommended=f"{LABELS[0]}{PICKED}{LABELS[2]}")
        self.assertFalse(made["isError"], made)
        shown = next(item for item in self.snapshot()["inbox"] if item["id"] == made["structuredContent"]["id"])
        self.assertEqual((shown["multi"], shown["recommended"]), (True, f"{LABELS[0]}{PICKED}{LABELS[2]}"))
        self.assertTrue(self.asked(multi=True, recommended=f"{LABELS[2]}{PICKED}{LABELS[0]}")["isError"])

    def test_without_multi_a_card_stays_single_and_keeps_its_stored_fields(self):
        made = self.asked(recommended=LABELS[1])
        self.assertFalse(made["isError"], made)
        record = self.httpd.hub.decisions.get(made["structuredContent"]["id"])
        self.assertNotIn("multi", record)
        self.assertFalse(next(item for item in self.snapshot()["inbox"] if item["id"] == record["id"])["multi"])
        self.assertTrue(self.asked(recommended=f"{LABELS[0]}{PICKED}{LABELS[2]}")["isError"])
        self.assertTrue(self.asked(multi=False, recommended=f"{LABELS[0]}{PICKED}{LABELS[2]}")["isError"])

    def test_the_tool_schema_lists_multi_as_an_optional_boolean(self):
        schema = {entry["name"]: entry["inputSchema"] for entry in self.rpc("tools/list", {})["result"]["tools"]}["decision_request"]
        self.assertEqual(schema["properties"]["multi"]["type"], "boolean")
        self.assertTrue(schema["properties"]["multi"]["description"])
        self.assertNotIn("multi", schema["required"])


class TestMultiBoundDecision(OneConfirmationCase):
    def asked(self) -> str:
        result = self.tool("decision_request", {"question": "Which lanes start?", "options": options(str(self.pages), True), "agent": "Skills", "recommended": "", "multi": True})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def rows(self) -> list[dict]:
        return [signing.operator_item(f"operator/multi-{letter}", command, str(self.pages)) for letter, command in zip("abc", COMMANDS, strict=True)]

    def released_pick(self, label: str, rows: int) -> tuple[str, dict, dict]:
        """Args:
            label: the pick the operator signs.
            rows: how many rows it hands over, which the release waits for.
        """
        decision_id = self.asked()
        entry = [self.entry("decision", decision_id, label, "")]
        prepared = self.prepare(entry)
        proof = self.pin().proof(prepared["payload"], self.origin)
        self.released(entry, proof, lambda: self.choice(decision_id) == label and len(self.events("kinds=approval")["events"]) == 1 + rows)
        return decision_id, prepared, proof

    def test_a_pick_of_a_and_c_signs_both_rows_once_and_queues_them_in_option_order_never_b(self):
        label = f"{LABELS[0]}{PICKED}{LABELS[2]}"
        decision_id, prepared, _ = self.released_pick(label, 2)
        row_a, row_b, row_c = self.rows()
        hashes = prepared["payload"]["items"]
        self.assertEqual(len(hashes), 5)
        self.assertTrue({signing.item_hash(row_a), signing.item_hash(row_c)} <= set(hashes))
        self.assertNotIn(signing.item_hash(row_b), hashes)
        jobs = sorted((job for job in self.httpd.hub.jobs.listed() if job.get("source") == f"decision:{decision_id}"), key=lambda job: job["created_ts"])
        self.assertEqual([job["task"] for job in jobs], ["operator/multi-a", "operator/multi-c"])
        self.assertLess(jobs[0]["created_ts"], jobs[1]["created_ts"])
        self.assertEqual({json.dumps(job["proof"]["payload"], sort_keys=True) for job in jobs}, {json.dumps(prepared["payload"], sort_keys=True)})
        self.assertNotIn("operator/multi-b", [row["task"] for row in operator_rows(read_register(self.council / REGISTER))])
        handed = self.httpd.hub.handed_decisions([{"kind": "decision", "id": decision_id, "verb": "approve", "label": label, "note": None}])
        self.assertEqual([item["id"] for item in handed], ["operator/multi-a", "operator/multi-c"])

    def test_decision_wait_returns_the_list_and_operator_message_verifies_that_answer_only(self):
        label = f"{LABELS[0]}{PICKED}{LABELS[2]}"
        decision_id, _, _ = self.released_pick(label, 2)
        state = self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]
        self.assertEqual((state["status"], state["choice"]), ("decided", label))
        self.assertTrue(all(picked in state["answer"] for picked in (LABELS[0], LABELS[2])))
        self.assertNotIn(LABELS[1], state["answer"])
        found = self.tool("operator_message", {"id": state["message"], "text": state["answer"], "to": "Skills"})
        self.assertEqual((found["isError"], found["structuredContent"]["match"]), (False, True))
        for text in (state["answer"].replace(f"{PICKED}{LABELS[2]}", ""), state["answer"].replace(LABELS[2], LABELS[1])):
            with self.subTest(text=text):
                self.assertTrue(self.tool("operator_message", {"id": state["message"], "text": text, "to": "Skills"})["isError"])

    def test_other_text_on_a_multi_card_signs_the_choice_alone_and_binds_no_row(self):
        decision_id, prepared, _ = self.released_pick("start none of them", 0)
        self.assertEqual(len(prepared["payload"]["items"]), 1)
        self.assertEqual(operator_rows(read_register(self.council / REGISTER)), [])
        self.assertEqual([job for job in self.httpd.hub.jobs.listed() if job.get("source") == f"decision:{decision_id}"], [])

    def test_a_row_the_pick_did_not_bind_is_refused_under_its_signature(self):
        label = f"{LABELS[0]}{PICKED}{LABELS[2]}"
        decision_id, _, proof = self.released_pick(label, 2)
        spec = handover.row_spec(options(str(self.pages), True)[1]["row"])
        self.assertTrue(self.httpd.hub.hand_over(handover.handover_item(f"decision:{decision_id}", spec), proof).startswith("refused"))
        self.assertNotIn("operator/multi-b", [row["task"] for row in operator_rows(read_register(self.council / REGISTER))])

    def test_each_handed_row_of_a_multi_card_shows_as_its_own_approved_card(self):
        decision_id, _, _ = self.released_pick(f"{LABELS[0]}{PICKED}{LABELS[2]}", 2)
        cards = self.match_cards()
        handed = {card_id: (card["ref"], card["blocked_kind"]) for card_id, card in cards.items() if card_id.startswith(f"decision:{decision_id}")}
        self.assertEqual(handed, {f"decision:{decision_id}:operator/multi-a": ("operator/multi-a", handover.HANDED), f"decision:{decision_id}:operator/multi-c": ("operator/multi-c", handover.HANDED)})
        self.assertEqual([card_id for card_id in cards if card_id.startswith("operator:operator/multi-")], [])

    def test_a_retry_of_a_multi_card_signs_only_the_failed_row_its_card_names(self):
        decision_id, _, _ = self.released_pick(f"{LABELS[0]}{PICKED}{LABELS[2]}", 2)
        self.ended("operator/multi-a", 1, "refused")
        self.ended("operator/multi-c", 1, "refused")
        for row, task in ((self.rows()[0], "operator/multi-a"), (self.rows()[2], "operator/multi-c")):
            with self.subTest(task=task):
                status, _, body = self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"decision:{decision_id}:{task}"}, self.guard(self.host))
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body)["payload"]["items"], sorted(map(signing.item_hash, (row, signing.match_item(f"operator:{task}", "")))))
        status, _, body = self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"decision:{decision_id}:operator/multi-b"}, self.guard(self.host))
        self.assertEqual(status, 409, body)

    def test_the_page_signs_the_same_rows_as_the_hub_for_each_pick(self):
        decision_id = self.asked()
        shown = next(item for item in self.snapshot()["inbox"] if item["id"] == decision_id)
        labels = [f"{LABELS[0]}{PICKED}{LABELS[2]}", LABELS[1], f"{LABELS[0]}{PICKED}typed", f"{LABELS[2]}{PICKED}{LABELS[0]}"]
        done = subprocess.run(["node", "-e", BOUND_PROBE, str(SIGN_ITEMS), json.dumps([shown, labels])], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        row_a, row_b, row_c = self.rows()
        none_a, none_b, none_c = (signing.match_item(f"operator:operator/multi-{letter}", "") for letter in "abc")
        self.assertEqual(json.loads(done.stdout), [[row_a, none_a, row_c, none_c], [row_b, none_b], [], []])
        hub = [[part for item in self.httpd.hub.handed_decisions([{"kind": "decision", "id": decision_id, "verb": "approve", "label": label, "note": None}]) for part in handover.signed_parts(item)] for label in labels]
        self.assertEqual(json.loads(done.stdout), hub)


if __name__ == "__main__":
    unittest.main()
