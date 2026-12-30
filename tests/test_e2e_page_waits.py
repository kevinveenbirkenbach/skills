from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

E2E = Path(__file__).resolve().parent / "e2e"
sys.path.insert(0, str(E2E))

import hub_case
import hub_e2e_kit

PROGRAMS = Path(__file__).resolve().parent / "fixtures"


def started(program: str, said: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(PROGRAMS / program), said], capture_output=True, text=True, timeout=60, check=False)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageWaits(unittest.TestCase):
    def page(self, case: str) -> dict:
        """Args:
            case: a case of page_waits.mjs, which runs beside a fake page.

        Returns:
            {found, order, late}: its answer, the words note() kept and the sentences of the waits that ended in vain.
        """
        done = started("page_waits.mjs", case)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_rest_goes_on_only_after_a_picture_was_taken_from_a_canvas(self):
        self.assertEqual(self.page("restAfterAPicture")["order"], ["taken", "rest"])

    def test_rest_goes_on_only_after_the_answer_the_timer_behind_it_and_the_next_answer(self):
        told = self.page("restAfterTheNextAnswer")
        self.assertEqual((told["found"], told["order"], told["late"]), (True, ["signed", "state", "rest"], []))

    def test_a_call_the_page_leaves_without_a_handler_still_shows_as_its_error(self):
        self.assertEqual(self.page("callsWithoutAHandler")["order"], ["handled: refused", "unhandled: refused"])

    def test_rest_waits_for_a_transition_and_for_the_scrolling_to_end(self):
        told = self.page("restAfterAFade")
        self.assertEqual(told["order"], ["faded", "scrolled", "rest"])

    def test_rest_ends_although_firefox_never_says_that_a_replaced_transition_finished(self):
        told = self.page("restAfterAReplacedFade")
        self.assertEqual((told["found"], told["late"]), (True, []))

    def test_rest_does_not_wait_for_the_clocks_of_the_page(self):
        told = self.page("restBesideAClock")
        self.assertEqual((told["found"], told["order"]), ([True, True], []))

    def test_rest_ends_although_a_poll_comes_back_after_a_pause_of_another_length_each_time(self):
        told = self.page("restBesideAPoll")
        self.assertEqual((told["found"], told["late"]), ([True, True], []))

    def test_a_motion_that_begins_again_after_the_last_round_is_told(self):
        told = self.page("restBesideAMotionThatBeginsAgain")
        self.assertEqual((told["found"], told["late"]), (False, ["the page still moved after 3 rounds: motion opacity of nothing"]))

    def test_rest_gives_up_with_the_names_of_what_the_page_still_has_open(self):
        told = self.page("restInVain")
        self.assertEqual((told["found"], told["late"]), (False, ["the page still had open after 100 ms: POST /api/state"]))

    def test_need_fails_with_a_sentence_that_names_what_did_not_come(self):
        told = self.page("needInVain")
        tile, missing, broken = told["found"]
        self.assertEqual((tile, missing), ("tile", "the tile of the demo did not come within 100 ms"))
        self.assertTrue(broken.startswith("the row did not come within 100 ms; the last look failed with TypeError"), broken)

    def test_until_gives_null_and_keeps_a_sentence(self):
        told = self.page("untilInVain")
        self.assertIsNone(told["found"])
        self.assertEqual(told["late"], ["document.missing stayed undefined for 100 ms"])

    def test_a_wait_whose_time_is_over_looks_again_once_the_hub_has_answered(self):
        told = self.page("lookAfterTheAnswer")
        self.assertEqual(told["found"], ["row", 0])

    def test_until_turns_the_page_between_two_looks(self):
        told = self.page("untilWithATurn")
        self.assertEqual(told["found"], "third")

    def test_many_frames_need_a_reason_and_a_few_do_not(self):
        told = self.page("manyFrames")
        self.assertEqual((told["found"][0], told["found"][2]), (None, None))
        self.assertIn("painted(7) does not say why", told["found"][1])

    def test_dwell_refuses_a_time_without_a_reason(self):
        told = self.page("dwellWithoutAReason")
        self.assertIn("does not say why", told["found"][0])
        self.assertIsNone(told["found"][1])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStepWaits(unittest.TestCase):
    def driver(self, case: str) -> object:
        done = started("step_waits.mjs", case)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_wait_counts_for_the_document_that_replaced_the_one_it_began_in(self):
        self.assertEqual(self.driver("replacedDocument"), "rested")

    def test_a_step_waits_for_its_condition_and_for_rest_after_a_load_and_before_an_input(self):
        self.assertEqual(self.driver("readySteps"), [["rest"], ["until"], ["until", "rest"], ["rest"], [], []])

    def test_the_sentence_of_a_failed_wait_is_told_from_any_other_error_of_the_page(self):
        self.assertEqual(self.driver("failedSentences"), ["the tile did not come within 80 ms", None])

    def test_a_failed_wait_is_asked_once_whatever_its_words(self):
        self.assertEqual(self.driver("askedOnce"), [1, "the context menu did not come within 80 ms"])

    def test_a_load_that_opens_no_document_ends_the_step(self):
        self.assertEqual(self.driver("noDocument"), ["/#stream opened no document within 60 ms", "/#stream opened no document within 60 ms, the last look failed with: browser exited with 139"])

    def test_a_browser_that_is_gone_refuses_every_later_call_at_once(self):
        self.assertEqual(self.driver("goneBrowser"), ["browser exited with 139", "browser exited with 139"])

    def test_a_step_that_ends_early_also_says_what_the_page_still_had_open(self):
        self.assertEqual(self.driver("endedEarly"), [["step 1: the page still had open after 30000 ms: GET /api/match", "step 1: the deck did not come within 80 ms"], ["step 1: the deck did not come within 80 ms"]])

    def test_a_walk_by_tab_that_never_arrives_ends_the_step(self):
        self.assertEqual(self.driver("walkByTab"), [3, "4 presses of Tab never reached #gone", 7])

    def test_a_late_sentence_names_its_step_and_page(self):
        self.assertEqual(self.driver("lateSentence"), ["step 2 (http://hub/#stream): a tile stayed null for 80 ms"])


class TestSettle(unittest.TestCase):
    settle = hub_case.HubCase.settle

    def test_a_condition_of_the_hub_that_never_holds_is_named(self):
        signed = []
        with unittest.mock.patch.object(hub_case.time, "monotonic", side_effect=[0, 0, 11]), self.assertRaisesRegex(AssertionError, "10 s went by without: self.settle.lambda: signed"):
            self.settle(lambda: signed)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestConfettiEnd(unittest.TestCase):
    def test_the_landing_and_the_fading_share_one_deadline_and_the_one_that_ran_over_is_named(self):
        for land, fade, over in ((400, 400, None), (1200, 100, "landing"), (600, 600, "fading"), (100, 5000, "fading")):
            with self.subTest(land=land, fade=fade):
                done = subprocess.run(["node", str(PROGRAMS / "confetti_end.js"), str(land), str(fade)], capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(done.stdout)["over"], over)


class TestReport(unittest.TestCase):
    drive = hub_e2e_kit.OrchestratorE2ECase.drive

    def reported(self, found: dict) -> subprocess.CompletedProcess:
        return started("step_report.mjs", json.dumps(found))

    def test_a_wait_that_ended_in_vain_fails_the_test_with_its_sentence(self):
        told = self.reported({"results": [None], "errors": [], "late": ["step 1: a row stayed null for 80 ms"], "missing": ["step 1: the tile did not come within 80 ms"]})
        with unittest.mock.patch.object(hub_e2e_kit.subprocess, "run", return_value=told), self.assertRaisesRegex(AssertionError, "a row stayed null for 80 ms\nstep 1: the tile did not come within 80 ms"):
            self.drive([{"probe": "null"}], None)

    def test_the_other_waits_only_stand_beside_the_results(self):
        told = self.reported({"results": [7], "errors": [], "late": ["step 1: a row stayed null for 80 ms"], "missing": []})
        with unittest.mock.patch.object(hub_e2e_kit.subprocess, "run", return_value=told):
            self.assertEqual(self.drive([{"probe": "null"}], None)["late"], ["step 1: a row stayed null for 80 ms"])


if __name__ == "__main__":
    unittest.main()
