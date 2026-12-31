from __future__ import annotations

import json
import time
import unittest
import unittest.mock
from pathlib import Path

from hub_case import HubCase
from kvb_orchestrator import cardgate, cardrules

PULL = "octo-org/tools#7"
OPTIONS = [{"label": "Wait", "description": "Nothing changes."}, {"label": "Go", "description": "The work starts today."}]
LONG = "The runner of the staging host has stopped answering " * 3


def question(**changed: object) -> dict:
    return {"question": "The runner stands still. Start it again?", "options": OPTIONS, "agent": "Skills", "recommended": "Wait", **changed}


class TestFaults(unittest.TestCase):
    def of(self, **changed: object) -> list[str]:
        card = question(**changed)
        return cardrules.faults(card["question"], card["options"])

    def test_a_card_that_follows_the_rules_has_no_fault(self):
        for text in (
            question()["question"], "The runner stands still.\n\n- since noon\n- on one host\n- no job is lost", f"[The run]({'https://github.com/octo-org/tools/' + 'a' * 200}) is red. Look again?",
            f"Waive the review for the push of tree {'a' * 64} in /home/operator/{'folder/' * 12}repo?", "The version merged yesterday runs. Keep it?", "The old branch was deleted and the tool installed. Go on?", "Der Zweig gel\u00f6scht, der alte gemer\u0067t, der Dienst installiert. Was folgt?", "Is the volume deleted?", "The file was overwritten. Go on?", "Der alte Zweig i\u0073t \u0065ntfernt. Go?",
            "The merge conflict of the branch is solved. Go on?", "The installer page is too dark. Which colour?", "",
        ):
            with self.subTest(text=text[:60]):
                self.assertEqual(self.of(question=text), [])

    def test_each_rule_is_named_with_its_own_reason(self):
        points = "The runner stands still.\n1. one\n2. two\n3. three\n4. four"
        silent = [OPTIONS[0], {"label": "Go", "description": " "}]
        for changed, wanted in (
            ({"question": points}, "it holds 4 points, at most 3"), ({"question": LONG}, "its first line has 158 characters, at most 120"), ({"options": silent}, "do not say what follows from them: Go"),
            ({"question": "Delete the old runner?"}, "do not say what is gone afterwards"),
        ):
            with self.subTest(wanted=wanted):
                found = self.of(**changed)
                self.assertEqual(len(found), 1, found)
                self.assertRegex(found[0], wanted)

    def test_a_deletion_that_is_still_to_come_counts_in_every_form(self):
        for text in (
            "Should the old volume be deleted?", "Shall the 3 branches be removed now?", "The branch will be safely removed. Go?", "Das alte Volume gel\u00f6scht w\u0065rden?", "Der Dienst w\u0069rd installiert. Go?",
            "Drei Zweige sollen gemer\u0067t w\u0065rden.", "Should we get the branch deleted?", "The volume gets deleted. Go?", "Die Datei \u00fcberschreiben?",
        ):
            with self.subTest(text=text):
                self.assertEqual(len(self.of(question=text)), 1)

    def test_the_line_that_names_what_goes_may_carry_marks(self):
        for line in ("**Takes away**: the runner", "- Takes away: the runner", "### Takes away: the runner", "1. **Takes away:** the runner", "> _Nimmt weg:_ nichts"):
            with self.subTest(line=line):
                self.assertEqual(self.of(question=f"Delete the runner?\n{line}"), [])
        self.assertEqual(len(self.of(question="Delete the runner?\nIt says: Takes away: the runner")), 1)

    def test_a_deletion_a_merge_and_an_install_name_what_is_gone_in_the_first_lines(self):
        row = {"label": "Go", "description": "It runs.", "row": {"slug": "go", "command": "gh pr merge 7 --repo octo-org/tools", "dir": "/", "reason": "x"}}
        label = {"label": "Remove the runner", "description": "It is gone."}
        for changed in ({"question": "Install the runner?"}, {"question": "Den Runner l\u00f6schen?"}, {"options": [OPTIONS[0], row]}, {"options": [OPTIONS[0], label]}):
            card = question(**changed)
            with self.subTest(changed=str(changed)[:80]):
                self.assertEqual(len(self.of(**changed)), 1)
                self.assertEqual(self.of(**{**changed, "question": f"{card['question']}\nTakes away: nothing"}), [])
                self.assertEqual(self.of(**{**changed, "question": f"{card['question']}\n**Nimmt weg:** nichts"}), [])
                self.assertEqual(len(self.of(**{**changed, "question": f"{card['question']}\none\ntwo\nTakes away: nothing"})), 1)
        shown = {**row, "row": {**row["row"], "command": "docker run --rm install.sh"}}
        self.assertEqual(self.of(options=[OPTIONS[0], shown]), [])


class TestCardGate(HubCase):
    def ask(self, **changed: object) -> dict:
        return self.tool("decision_request", question(**changed))

    def refused(self, answer: dict) -> str:
        self.assertTrue(answer.get("isError"), answer)
        return answer["content"][0]["text"]

    def test_a_card_with_faults_goes_through_for_two_weeks_with_their_names_and_is_refused_afterwards(self):
        hub = self.httpd.hub
        early = self.ask(question=LONG)["structuredContent"]
        self.assertEqual((early["status"], len(early["faults"]), early["refused_from"]), ("pending", 1, int(hub.rules_since.at + 14 * 86400)))
        hub.rules_since.at = time.time() - 14 * 86400 + 60
        self.assertEqual(self.ask(question=LONG)["structuredContent"]["status"], "pending")
        hub.rules_since.at = time.time() - 14 * 86400
        before = len(hub.decisions.listed())
        self.assertIn("its first line has 158 characters", self.refused(self.ask(question=LONG)))
        self.assertEqual(len(hub.decisions.listed()), before)
        self.assertEqual(set(self.ask()["structuredContent"]), {"id", "status", "url"})

    def test_the_two_weeks_count_from_the_first_start_and_not_from_a_later_one(self):
        path = Path(self.council) / "rules-since.json"
        first = cardgate.RulesSince(path).at
        self.assertAlmostEqual(first, time.time(), delta=60)
        with unittest.mock.patch.object(cardgate.time, "time", return_value=first + 86400):
            self.assertEqual(cardgate.RulesSince(path).at, first)
        path.write_text(json.dumps({"since": 1000}), encoding="utf-8")
        self.assertEqual(cardgate.RulesSince(path).at, 1000)
        path.write_text("{", encoding="utf-8")
        self.assertAlmostEqual(cardgate.RulesSince(path).at, time.time(), delta=60)

    def test_a_second_card_on_a_pull_request_names_the_first_and_goes_through_with_its_id(self):
        first = self.ask(question=f"{PULL} is red. Wait?")["structuredContent"]["id"]
        for text in (f"Is {PULL} worth a second look?", "Look at https://github.com/octo-org/tools/pull/7 again?"):
            with self.subTest(text=text):
                said = self.refused(self.ask(question=text, agent="Other"))
                self.assertIn(f"pull request {PULL} already has a card: {first} (open, of Skills): {PULL} is red. Wait?", said)
                self.assertIn(json.dumps([first]), said)
        self.assertEqual(self.ask(question=f"Is {PULL} worth a second look?", agent="Other", also=[first])["structuredContent"]["status"], "pending")
        self.assertFalse(self.ask(question="octo-org/tools#8 is red. Wait?").get("isError"))
        self.assertFalse(self.ask(question=f"{PULL} is green now. Go?", replaces=first, also=[card["id"] for card in self.httpd.hub.decisions.listed() if card["agent"] == "Other"]).get("isError"))

    def test_an_answered_card_counts_for_three_days_and_one_taken_back_not_at_all(self):
        decisions = self.httpd.hub.decisions
        first = self.ask(question="Requirement 457 stands. Go on?")["structuredContent"]["id"]
        decisions.change(first, {"status": "decided", "choice": "Go"})
        self.assertIn(f"requirement 457 already has a card: {first} (decided, of Skills)", self.refused(self.ask(question="Build docs/requirements/457-a-card.md next?")))
        decisions.change(first, {"created_ts": time.time() - 3 * 86400 - 60})
        second = self.ask(question="Build requirement 457 next?")["structuredContent"]["id"]
        self.assertFalse(self.tool("decision_withdraw", {"id": second, "reason": "settled"}).get("isError"))
        self.assertFalse(self.ask(question="Build requirement 457 next?").get("isError"))

    def test_a_row_that_waits_for_the_operator_is_a_card_on_its_pull_request(self):
        row = {"title": "gh pr merge 7 --repo octo-org/tools", "workdir": str(self.council), "description": "ship", "check": "manual", "status": "queued", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/ship": row}})
        self.assertIn(f"pull request {PULL} already has a card: operator/ship (open)", self.refused(self.ask(question=f"{PULL} is green. Go?")))
        self.assertFalse(self.ask(question=f"{PULL} is green. Go?", also=["operator/ship"]).get("isError"))

    def test_the_options_of_a_list_to_tick_are_no_subject_and_a_bad_also_is_refused(self):
        rows = [{"label": f"tools #{number}", "description": "It goes in.", "row": {"slug": f"merge-{number}", "command": f"gh pr merge {number} --repo octo-org/tools", "dir": str(self.council), "reason": "x"}} for number in (7, 8)]
        text = "Which pull requests go in?\nTakes away: nothing"
        self.assertFalse(self.ask(question=f"{PULL} is red. Wait?").get("isError"))
        self.assertFalse(self.ask(question=text, options=rows, multi=True, recommended="").get("isError"))
        self.assertIn(PULL, self.refused(self.ask(question=text, options=rows, recommended="")))
        for also in ("x", [1], [""], ["x"] * 21):
            with self.subTest(also=also):
                self.assertIn("also must be a list", self.refused(self.ask(also=also)))


if __name__ == "__main__":
    unittest.main()
