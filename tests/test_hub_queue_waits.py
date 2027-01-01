from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))
from kvb_orchestrator import queue_order
from kvb_orchestrator.queuelist.rows import queue_job

PROBE = Path(__file__).with_name("fixtures") / "queue_waits_probe.js"
CPU = "load 84 % CPU >= 77 % band"
RUN = "https://github.com/a/b/actions/runs/77"
MAIL = "<b>the mail</b> of https://evil.example/x"
RAM = "RAM 58 % used + 28 % still to come reach the limit 85 %"
LATE = {"minutes": 10, "since": 5.0, "before": {"jobs": 2719, "late": 326, "percent": 12.0}, "after": {"jobs": 300, "late": 6, "percent": 2.0}}
GIVEN = {
    "jobs": [{"id": "a", "status": "waiting", "reason": CPU}], "calm": [{"id": "a", "status": "waiting", "reason": RAM}, {"id": "b", "status": "active", "reason": CPU}],
    "learned": {"late_waits": LATE}, "machine": {"busiest": [{"name": name, "cpu": cpu} for name, cpu in (("claude", 12.4), ("<b>x</b>", 5), ("java", 4), ("node", 3), ("cc", 2))]},
    "reasons": [CPU, "CPU 96 % busy reaches the limit 95 %", f"override held by the live guard: {CPU}", RAM, "disk"],
    "lates": [LATE, {**LATE, "after": None}, {**LATE, "after": None, "since": None}, {**LATE, "before": None}, None],
    "words": [{"status": "active", "lane": True}, {"status": "active"}, {"status": "waiting", "reason": "parked: the CI run of its commit"}, {"status": "waiting", "reason": "parked: until CI frees the test slots"}],
    "awaited": [
        {"id": "a", "status": "active", "awaits": {"text": f"{RUN}/job/5", "url": RUN, "since": 40, "jobs": {"t": 60, "green": 12, "running": 3, "red": 1}}},
        {"id": "a", "status": "active", "awaits": {"text": RUN, "url": RUN, "since": None, "jobs": None}},
        {"id": "a", "status": "active", "awaits": {"text": MAIL, "url": None, "since": 40, "jobs": None}},
        {"id": "a", "status": "active"}, {"id": "a", "status": "waiting", "reason": "disk", "awaits": {"text": "x", "url": None, "since": 1, "jobs": None}},
    ],
    "fates": [{"id": "a", "status": "active", **fields} for fields in ({}, {"stays": None, "alone": False}, {"stays": "docker", "alone": False}, {"stays": "sandbox", "alone": False}, {"stays": "session", "alone": False}, {"stays": None, "alone": True})],
    "needs": [{"id": "a", "status": "waiting", "need_gb": 0, "need_stated": True}, {"id": "a", "status": "waiting", "need_gb": 5, "need_stated": True}, {"id": "a", "status": "waiting", "need_gb": 5}],
}


@unittest.skipUnless(shutil.which("node"), "needs node")
class TestQueueWaits(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as given:
            json.dump(GIVEN, given)
            given.flush()
            done = subprocess.run(["node", str(PROBE), str(HUB / "templates"), given.name], capture_output=True, text=True, check=True)
        cls.data = json.loads(done.stdout)

    def test_a_row_that_waits_for_github_is_drawn_again_for_new_counts_and_not_for_its_run_time_or_free_share(self):
        first, later, counted, done = self.data["signed"]
        self.assertEqual((first == later, first == counted, done), (True, False, "null"))

    def test_only_a_waiting_job_whose_reason_names_the_processor_waits_for_it(self):
        self.assertEqual(self.data["reasons"], [True, True, True, False, False])

    def test_the_page_shows_the_names_and_shares_of_the_machine_panel_while_a_job_waits_for_the_processor(self):
        busiest = ["queue-busiest", [self.data["panel"]]]
        first, second, _, calm = self.data["draws"]
        self.assertEqual(self.data["panel"], "Outside the queue: claude 12 %, <b>x</b> 5 %, java 4 %, node 3 %, cc 2 %")
        self.assertEqual([draw["lines"][0][1] for draw in (first, second)], [busiest[1], busiest[1]])
        self.assertIn("queue-busiest", first["lines"][0][0])
        self.assertEqual([line[0] for line in calm["lines"]], ["muted queue-late"])

    def test_it_asks_for_the_machine_as_often_as_its_panel_and_never_while_nothing_waits_for_the_processor(self):
        self.assertEqual([draw["fetched"] for draw in self.data["draws"]], [1, 1, 2, 2])

    def test_the_share_of_late_jobs_stands_before_and_since_the_lane(self):
        both, day, unused, none, missing = self.data["late"]
        self.assertEqual(both, "Waited over 10 min: 12 % of 2719 jobs before the lane for short jobs · since: 2 % of 300 jobs")
        self.assertTrue(day.endswith("since: counted a day after its first job"))
        self.assertTrue(unused.endswith("since: no job used it yet"))
        self.assertEqual((none, missing), ("", ""))

    def test_a_job_in_the_lane_and_a_parked_one_say_so(self):
        self.assertEqual(self.data["words"], ["Runs now in the lane for short jobs", "Runs now", "Parked until: the CI run of its commit", "Parked until: until CI frees the test slots"])

    def test_a_job_says_what_becomes_of_it_without_its_session_and_an_older_row_says_nothing(self):
        silent, goes_on, docker, sandbox, session, alone = self.data["fates"]
        self.assertEqual(silent, [None, None, "Runs now"])
        self.assertEqual([goes_on, session], [[None, text, text] for text in ("It goes on", "It ends with the program that asked for it")])
        self.assertEqual([(shown["kids"], shown["attrs"]["data-tip"] == full == tip) for shown, full, tip in (docker, sandbox, alone)],
                         [(["Ends with its session · "], True), (["Ends with its session · "], True), (["Session gone, goes on · "], True)])
        self.assertEqual([docker[1], alone[1]], ["It ends with its session, because it uses Docker", "The session is gone and the job goes on. Cancel… ends it"])

    def test_a_job_shows_the_disk_need_its_row_states_and_no_stated_one_without(self):
        self.assertEqual(self.data["needs"], [["0 GB, stated by the row", ["Disk need 0 GB, stated by the row"]], ["5 GB, stated by the row", ["Disk need 5 GB, stated by the row"]], ["5 GB", []]])

    def test_a_waiting_row_shows_the_numbers_as_a_link_in_a_new_tab_their_age_and_a_smaller_clock(self):
        (reason, shown), *_ = self.data["awaited"]
        link, age, clock = shown["kids"][1:]
        self.assertEqual(reason, "Waits for GitHub: 12 green · 3 running · 1 red")
        self.assertEqual((link["tag"], link["attrs"]["href"], link["attrs"]["target"], link["attrs"]["rel"], link["kids"]), ("a", RUN, "_blank", "noopener noreferrer", ["12 green · 3 running · 1 red"]))
        self.assertEqual((age["kids"], clock["tag"], clock["kids"]), ([" · counted ", "time 60"], "small", [" · began to wait ", "time 40"]))

    def test_a_row_without_numbers_shows_its_words_as_text_and_links_only_an_address_on_github(self):
        _, (_, uncounted), (reason, words), goes_on, waiting = self.data["awaited"]
        self.assertEqual((uncounted["kids"][1]["tag"], uncounted["kids"][1]["kids"], uncounted["kids"][2:]), ("a", ["jobs not counted yet"], [None, None]))
        self.assertEqual((reason, words["kids"][:2], words["kids"][2]), ("Waits for something outside the hub", ["Waits for ", {"text": MAIL}], None))
        self.assertEqual((goes_on, waiting), (["Runs now", None], ["Not enough free disk", None]))


class TestTakenOver(unittest.TestCase):
    def test_the_hub_passes_the_late_jobs_and_the_lane_on_and_nothing_of_another_type(self):
        learned = {"kinds": {}, "signatures": [], "budget_percent": {}, "ram_cap_percent": {}, "load_limits": {}, "slot_limits": {}, "history": []}
        self.assertEqual(queue_order.learned_of(json.dumps({**learned, "late_waits": LATE}))["late_waits"], LATE)
        self.assertNotIn("late_waits", queue_order.learned_of(json.dumps({**learned, "late_waits": "12 %"})))
        self.assertTrue(queue_job({"id": "a", "lane": True})["lane"])
        self.assertNotIn("lane", queue_job({"id": "a", "lane": 0}))
        self.assertTrue(queue_job({"id": "a", "need_stated": True})["need_stated"])
        self.assertNotIn("need_stated", queue_job({"id": "a", "need_stated": "0"}))

    def test_the_hub_passes_on_why_a_job_stays_and_whether_its_session_is_gone_and_no_other_word(self):
        cases = ({"stays": None, "alone": True}, {"stays": "docker"}, {"stays": "sandbox", "alone": "yes"}, {"stays": "<b>x</b>", "alone": True}, {"stays": ["docker"]}, {"alone": True})
        rows = [queue_job({"id": "a", **fields}) for fields in cases]
        self.assertEqual([(row["stays"], row["alone"]) for row in rows[:3]], [(None, True), ("docker", False), ("sandbox", False)])
        self.assertEqual([{"stays", "alone"} & set(row) for row in rows[3:]], [set()] * 3)


if __name__ == "__main__":
    unittest.main()
