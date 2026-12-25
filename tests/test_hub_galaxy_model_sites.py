from __future__ import annotations

import unittest

import hub_support
import planets
from kvb_orchestrator.galaxy import sites

PLANET = "github.com/alpha/one"
MERGED = 1797588000
HOUR = 3600
MERGED_AT = hub_support.iso(MERGED)


def document(groups: dict[str, list[bool]]) -> str:
    """Returns:
        A requirement document whose Acceptance Criteria hold one ### group
        per name, a box per entry, ticked when True.
    """
    lines = ["# 990 - Fixture", "", "## User Story", "", "As the operator ...", "", "## Acceptance Criteria"]
    for name, ticks in groups.items():
        lines += ["", f"### {name}", "", *(f"- [{'x' if ticked else ' '}] part {at}" for at, ticked in enumerate(ticks))]
    return "\n".join(lines) + "\n"


def parsed(groups: dict[str, list[bool]]) -> dict:
    return planets.requirement("990-fixture.md", document(groups))


def pull(head: str, state: str, checks: str) -> dict:
    return {"url": "https://github.com/alpha/one/pull/5", "repo": "alpha/one", "number": 5, "head": head, "state": state, "updated": MERGED_AT, "checks": checks}


def parts_of(drawn: dict) -> list[bool]:
    return [part for storey in drawn["storeys"] for part in storey["parts"]] + drawn["roof"]


BLANK = parsed({"Walls": [False] * 3})
RUNNING = ("req-990", {"title": "990 build", "status": "running", "worker": "Skills session"}, "feature/990")


class TestBlueprint(unittest.TestCase):
    def test_two_groups_of_three_boxes_and_a_tests_group_build_two_storeys_of_three_parts_and_a_roof(self):
        drawn = sites.built(parsed({"Walls": [False] * 3, "Doors": [False] * 3, "Tests": [False] * 2}))
        self.assertEqual([(storey["title"], len(storey["parts"])) for storey in drawn["storeys"]], [("Walls", 3), ("Doors", 3)])
        self.assertEqual(len(drawn["roof"]), 2)

    def test_one_ticked_box_fills_exactly_one_part_and_the_label_reads_one_of_the_total(self):
        drawn = sites.built(parsed({"Walls": [False, True, False], "Doors": [False] * 3, "Tests": [False] * 2}))
        self.assertEqual(parts_of(drawn).count(True), 1)
        self.assertEqual((drawn["ticked"], drawn["total"]), (1, 8))

    def test_three_boxes_one_ticked_count_two_open_of_three_and_a_fenced_box_never_counts(self):
        text = "# 991 - Count\n\n## Acceptance Criteria\n\n- [ ] one\n- [x] two\n  - [ ] three\n\n```markdown\n- [ ] in a fence\n```\n"
        found = planets.requirement("991-count.md", text)
        self.assertEqual((found["number"], found["title"], found["open"], found["total"]), (991, "991 - Count", 2, 3))

    def test_a_document_without_a_title_is_named_by_its_file(self):
        self.assertEqual(planets.requirement("993-untitled.md", "- [ ] one\n")["title"], "993-untitled.md")

    def test_two_hundred_boxes_draw_forty_parts_and_keep_the_true_numbers(self):
        ticks = [at < 7 for at in range(200)]
        drawn = sites.built(parsed({"Body": ticks[:100], "More": ticks[100:195], "Tests": ticks[195:]}))
        self.assertEqual(len(parts_of(drawn)), 40)
        self.assertEqual((drawn["ticked"], drawn["total"]), (7, 200))


class TestStages(unittest.TestCase):
    def test_each_stage_is_reached_by_its_own_condition_and_by_no_other(self):
        begun = parsed({"Walls": [True, False, False]})
        queued = {"title": "990 build", "status": "queued"}
        running = {"title": "990 build", "status": "running"}
        merged = pull("feature/990", "MERGED", "SUCCESS")
        cases = [
            (None, queued, None, []), (BLANK, queued, None, []), (BLANK, queued, pull("feature/990", "OPEN", ""), []), (begun, queued, None, []), (BLANK, running, None, []),
            (BLANK, running, pull("feature/990", "OPEN", "PENDING"), []), (BLANK, running, merged, [MERGED - 60]), (BLANK, running, merged, [MERGED - 60, MERGED + 60]),
        ]
        stages = [sites.stage_of(*case) for case in cases]
        self.assertEqual(stages, ["staked", "blueprint", "blueprint", "scaffold", "scaffold", "inspection", "finished", "launched"])

    def test_the_beam_is_red_for_a_failed_check_green_for_green_checks_and_amber_for_a_running_one(self):
        beams = [sites.site(PLANET, BLANK, RUNNING, pull("feature/990", "OPEN", checks), [])["beam"] for checks in ("FAILURE", "SUCCESS", "PENDING")]
        self.assertEqual(beams, ["red", "green", "amber"])
        self.assertIsNone(sites.site(PLANET, BLANK, RUNNING, None, [])["beam"])

    def test_a_tag_containing_the_merge_launches_the_site_on_the_next_read(self):
        task = ("req-990", {"title": "990 build", "status": "done"}, "feature/990")
        merged = pull("feature/990", "MERGED", "SUCCESS")
        before = sites.sites(PLANET, [BLANK], {}, [task], ([merged], [MERGED - 60]))
        after = sites.sites(PLANET, [BLANK], {}, [task], ([merged], [MERGED - 60, MERGED + 60]))
        self.assertEqual([one["stage"] for one in before], ["finished"])
        self.assertEqual([one["stage"] for one in after], ["launched"])

    def test_a_tasks_pull_request_is_its_open_one_else_its_newest_merged_one_never_a_closed_one(self):
        closed = {**pull("feature/990", "CLOSED", "FAILURE"), "updated": hub_support.iso(MERGED + 2 * HOUR)}
        merged = pull("feature/990", "MERGED", "SUCCESS")
        opened = {**pull("feature/990", "OPEN", "PENDING"), "updated": hub_support.iso(MERGED - 2 * HOUR)}
        self.assertIs(sites.pr_of([closed, merged, opened], "feature/990"), opened)
        self.assertIs(sites.pr_of([closed, merged], "feature/990"), merged)
        self.assertIsNone(sites.pr_of([closed], "feature/990"))
        self.assertIsNone(sites.pr_of([merged], None))


class TestJoin(unittest.TestCase):
    def test_a_repository_without_requirements_shows_a_running_task_as_a_plain_scaffold_with_its_title(self):
        task = ("work-polish", {"title": "Polish the hub", "status": "running", "worker": "Skills session"}, "feature/polish")
        found = sites.sites(PLANET, [], {}, [task], ([], []))
        self.assertEqual([(one["stage"], one["title"], one["worker"], one["storeys"], one["roof"], one["total"]) for one in found], [("scaffold", "Polish the hub", "Skills", [], [], 0)])
        self.assertEqual(found[0]["id"], f"{PLANET}#task-work-polish")

    def test_a_requirement_whose_number_no_task_names_is_a_blueprint_without_a_worker(self):
        other = ("req-555", {"title": "555 other", "status": "running", "worker": "Skills session"}, "feature/555")
        found = {one["id"]: one for one in sites.sites(PLANET, [BLANK], {}, [other], ([], []))}
        self.assertEqual(sorted(found), [f"{PLANET}#requirement-990", f"{PLANET}#task-req-555"])
        mine = found[f"{PLANET}#requirement-990"]
        self.assertEqual((mine["stage"], mine["worker"], mine["task"]), ("blueprint", None, None))

    def test_a_task_finds_its_document_by_number_or_by_the_one_its_branch_adds(self):
        fresh = planets.requirement("995-new.md", document({"Walls": [False]}))
        default = {990: BLANK}
        self.assertIs(sites.task_doc(990, [], default), BLANK)
        self.assertIs(sites.task_doc(None, [BLANK, fresh], default), fresh)
        self.assertIsNone(sites.task_doc(None, [BLANK], default))
        self.assertEqual(sites.number_of("work/req-401-slice", {}), 401)
        self.assertEqual(sites.number_of("polish", {"title": "Requirement 397 surfaces"}), 397)
        self.assertIsNone(sites.number_of("polish", {"title": "v2 of 12"}))

    def test_the_open_and_latest_changed_task_wins_a_document_two_tasks_name(self):
        ended = ("req-990-a", {"title": "990 a", "status": "done", "updated": hub_support.iso(MERGED), "worker": "Old session"}, "feature/a")
        later = ("req-990-c", {"title": "990 c", "status": "running", "updated": hub_support.iso(MERGED - HOUR), "worker": "Late session"}, "feature/c")
        earlier = ("req-990-b", {"title": "990 b", "status": "running", "updated": hub_support.iso(MERGED - 24 * HOUR), "worker": "Early session"}, "feature/b")
        found = sites.sites(PLANET, [BLANK], {}, [ended, earlier, later], ([], []))
        self.assertEqual([(one["task"], one["worker"]) for one in found], [("req-990-c", "Late")])

    def test_only_a_site_before_its_merge_counts_as_unfinished(self):
        found = [{"stage": stage} for stage in sites.STAGES]
        self.assertEqual(sites.unfinished(found), 4)
        self.assertEqual(sites.unfinished([]), 0)


if __name__ == "__main__":
    unittest.main()
