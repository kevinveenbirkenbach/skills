"""Exercise requirement 128: the Tasks filter syntax, its menus, bookmarks and the ?q= of the hash."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

import hub_support
from hub_case import HubCase
from kvb_orchestrator import settings

TEMPLATES = hub_support.HUB / "templates"
PROBE = r"""
const Q = require(process.argv[1]);
const Nav = require(process.argv[2]);
const row = (task, fields) => ({task, title: "-", worker: "-", branch: "-", workdir: "-", objective: "-", kind: "task", status: "queued", ended: false, open_work: [], roles: {}, repo: "", worktree: "", worktree_branch: "", base: "-", queue: null, updated: 0, ...fields});
const rows = [
  row("a", {title: "jellyfin upgrade", worker: "Main 2.0", repo: "core"}),
  row("b", {title: "jellyfin docs", worker: "Stage 2.0", repo: "gui", status: "running", start: 1}),
  row("c", {title: "jellyfin done", worker: "Main 2.0", status: "done", ended: true}),
  row("queue/test-7", {title: "Gate wt1", worker: "Main 2.0", kind: "queue", queue: {title: "Gate wt1", cmd: "make jellyfin", parent: "a"}}),
  row("d", {title: "other", worker: "Store", repo: "gui", status: "awaiting"}),
  row("e", {title: "subagent work", worker: "subagent Explore", roles: {"subagent Explore": "S", "Main 2.0": "R"}}),
  row("f", {title: "mine", worker: "Docs", roles: {Operator: "A"}}),
];
const context = {me: "Operator", stale: (one) => one.task === "d", running: (one) => one.status === "running"};
const shown = (text, on = context) => rows.filter((one) => Q.matches(Q.parse(text), one, on)).map((one) => one.task);
const switched = {...context, subagents: true};
const chips = (text) => Q.topLevel(text).map((item) => [item.kind, item.raw, item.error]);
const errors = (text) => Q.parse(text).errors.map((item) => [item.raw, item.error]);
let list = Q.saved([], "Main open", "agent:Main status:open");
const steps = [list];
list = Q.saved(list, "Gui", "repo:gui");
steps.push(list);
list = Q.saved(list, "Main open", "agent:Main");
steps.push(list);
steps.push(Q.renamed(list, "Gui", "Main open"));
list = Q.renamed(list, "Gui", "GUI");
steps.push(list);
steps.push(Q.dropped(list, "Main open"));
const hash = Q.hashWith("#tasks/board", "agent:Main,Stage status:open -kind:queue");
console.log(JSON.stringify({
  plain: [Q.parse("make lint").plain, Q.parse("foo:bar").plain, Q.parse("agent:Main").plain, Q.parse("").plain],
  phrase: [shown("jellyfin upgrade"), shown("upgrade jellyfin"), shown("make jellyfin"), shown("")],
  accept: shown("agent:Main,Stage status:open -kind:queue jellyfin"),
  group: shown("(agent:Store OR repo:gui) status:awaiting"),
  ungrouped: shown("agent:Store OR repo:gui"),
  quoted: [shown('agent:"Main 2.0" "jellyfin upgrade"'), shown('title:"Gate wt1"'), shown("title:make")],
  keys: [shown("worker:Store"), shown("kind:queue"), shown("source:a"), shown("task:queue/"), shown("stale:true"), shown("running:yes"), shown("-running:true status:open kind:task")],
  subagent: [shown("agent:Main -status:ended"), shown("worker:subagent"), Q.agentCounts(rows, ["Main 2.0", "Docs", "subagent Explore", "Idle"])],
  switched: [shown("agent:Main -status:ended", switched), shown('agent:"subagent Explore"', switched), shown('agent:"subagent Explore"'), Q.agentCounts(rows, ["Main 2.0", "Docs", "subagent Explore", "Idle"], true), Q.ownerOf(rows[5], true), Q.ownerOf(rows[5])],
  mine: shown("agent:me"),
  malformed: [shown("agent:Store wrong:x"), errors("agent:Store wrong:x agent: running:maybe"), chips("agent:Store wrong:x (repo:gui"), errors('agent:"Main status:open'), errors("agent:Main )")],
  menu: [
    Q.withValues("jellyfin", "agent", ["Main 2.0", "Stage"]),
    Q.valuesOf(Q.withValues("jellyfin", "agent", ["Main 2.0", "Stage"]), "agent"),
    Q.withValues("agent:A,B status:open", "agent", []),
    Q.withValues("status:open agent:A -agent:C (agent:D OR kind:queue)", "agent", ["E"]),
    Q.valuesOf("agent:A -agent:B (agent:C)", "agent"),
    Q.valuesOf("agent", "agent"),
    Q.without("agent:A status:open jellyfin", 8, 19),
  ],
  url: [hash, Q.queryOf(hash), Q.queryOf("#tasks/board?q=agent:Main"), Q.queryOf("#tasks/board"), Q.hashWith(hash, ""), Q.hashWith("#tasks/list?open=x", "a b"), Q.queryOf(Q.hashWith("#tasks", 'title:"a&b=c" #x'))],
  route: [Nav.route("#tasks/board?q=agent:Main", 0), Nav.route("#tasks/board", 0), Nav.route("#tasks/list?open=task:a&q=kind:queue", 0)],
  bookmarks: steps,
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTaskQuery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "taskquery.js"), str(TEMPLATES / "nav.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_a_query_without_a_known_key_is_the_plain_text_search_of_before(self):
        self.assertEqual(self.data["plain"], [True, True, False, True])
        self.assertEqual(self.data["phrase"][0], ["a"])
        self.assertEqual(self.data["phrase"][2], ["queue/test-7"])
        self.assertEqual(len(self.data["phrase"][3]), 7)

    def test_negative_control_plain_words_stay_one_phrase_in_their_order(self):
        self.assertEqual(self.data["phrase"][1], [])

    def test_the_acceptance_query_shows_the_open_main_or_stage_non_queue_tasks_with_the_word(self):
        self.assertEqual(self.data["accept"], ["a", "b"])

    def test_a_group_evaluates_or_inside_and_with_the_rest(self):
        self.assertEqual(self.data["group"], ["d"])
        self.assertEqual(self.data["ungrouped"], ["b", "d"])

    def test_quoted_values_keep_their_spaces_and_title_reads_the_queue_title_and_command(self):
        self.assertEqual(self.data["quoted"], [["a"], ["queue/test-7"], ["queue/test-7"]])

    def test_every_key_reads_its_field(self):
        self.assertEqual(self.data["keys"], [["d"], ["queue/test-7"], ["queue/test-7"], ["queue/test-7"], ["d"], ["b"], ["a", "d", "e", "f"]])

    def test_subagents_count_and_filter_under_their_parent_session(self):
        by_agent, by_worker, counts = self.data["subagent"]
        self.assertEqual(by_agent, ["a", "queue/test-7", "e"])
        self.assertEqual(by_worker, ["e"])
        self.assertEqual(counts, [{"name": "Docs", "count": 1}, {"name": "Idle", "count": 0}, {"name": "Main 2.0", "count": 4}, {"name": "Stage 2.0", "count": 1}, {"name": "Store", "count": 1}])

    def test_with_the_subagents_switch_on_a_subagent_is_its_own_agent_with_exactly_its_rows(self):
        by_parent, by_subagent, folded, counts, owner, folded_owner = self.data["switched"]
        self.assertEqual(by_parent, ["a", "queue/test-7"])
        self.assertEqual(by_subagent, ["e"])
        self.assertEqual(folded, [])
        self.assertEqual(counts, [{"name": "Docs", "count": 1}, {"name": "Idle", "count": 0}, {"name": "Main 2.0", "count": 3}, {"name": "Stage 2.0", "count": 1}, {"name": "Store", "count": 1}, {"name": "subagent Explore", "count": 1}])
        self.assertEqual((owner, folded_owner), ("subagent Explore", "Main 2.0"))

    def test_the_subagents_switch_moves_rows_between_entries_and_no_total_changes(self):
        on = sum(entry["count"] for entry in self.data["switched"][3])
        off = sum(entry["count"] for entry in self.data["subagent"][2])
        self.assertEqual(on, off)

    def test_only_mine_is_the_operator_s_own_rows(self):
        self.assertEqual(self.data["mine"], ["f"])

    def test_a_malformed_token_is_an_error_chip_and_the_rest_still_applies(self):
        rows, found, chips, quote, paren = self.data["malformed"]
        self.assertEqual(rows, ["d"])
        self.assertEqual([raw for raw, _ in found], ["wrong:x", "agent:", "running:maybe"])
        self.assertTrue(found[0][1].startswith("unknown key wrong"))
        self.assertEqual(found[1:], [["agent:", "agent: needs a value"], ["running:maybe", "running: true or false"]])
        self.assertEqual(chips, [["field", "agent:Store", ""], ["field", "wrong:x", chips[1][2]], ["group", "(repo:gui", "the ( is not closed"]])
        self.assertEqual(quote, [['agent:"Main status:open', "the quote is not closed"]])
        self.assertEqual(paren, [[")", "no ( opens this )"]])

    def test_a_menu_writes_its_ticks_as_one_token_and_reads_them_back(self):
        written, read, cleared, replaced, top, plain, cut = self.data["menu"]
        self.assertEqual(written, 'jellyfin agent:"Main 2.0",Stage')
        self.assertEqual(read, ["Main 2.0", "Stage"])
        self.assertEqual(cleared, "status:open")
        self.assertEqual(replaced, "status:open -agent:C (agent:D OR kind:queue) agent:E")
        self.assertEqual(top, ["A"])
        self.assertEqual(plain, [])
        self.assertEqual(cut, "agent:A jellyfin")

    def test_the_query_round_trips_through_the_hash(self):
        hash_, back, linked, none, emptied, kept, odd = self.data["url"]
        self.assertEqual(hash_, "#tasks/board?q=agent:Main,Stage%20status:open%20-kind:queue")
        self.assertEqual(back, "agent:Main,Stage status:open -kind:queue")
        self.assertEqual((linked, none, emptied), ("agent:Main", "", "#tasks/board"))
        self.assertEqual(kept, "#tasks/list?open=x&q=a%20b")
        self.assertEqual(odd, 'title:"a&b=c" #x')

    def test_the_route_carries_q_only_when_the_hash_names_it(self):
        with_q, without, opened = self.data["route"]
        self.assertEqual((with_q["screen"], with_q["view"], with_q["q"]), ("tasks", "board", "agent:Main"))
        self.assertNotIn("q", without)
        self.assertEqual((opened["open"], opened["q"], opened["redirect"]), ("task:a", "kind:queue", "#tasks/list?q=kind%3Aqueue"))

    def test_bookmarks_save_replace_rename_refuse_a_taken_name_and_delete(self):
        first, second, replaced, taken, renamed, dropped = self.data["bookmarks"]
        self.assertEqual(first, [{"name": "Main open", "q": "agent:Main status:open"}])
        self.assertEqual(second, [*first, {"name": "Gui", "q": "repo:gui"}])
        self.assertEqual(replaced, [{"name": "Main open", "q": "agent:Main"}, {"name": "Gui", "q": "repo:gui"}])
        self.assertIsNone(taken)
        self.assertEqual(renamed, [{"name": "Main open", "q": "agent:Main"}, {"name": "GUI", "q": "repo:gui"}])
        self.assertEqual(dropped, [{"name": "GUI", "q": "repo:gui"}])


class TestBookmarkSettings(HubCase):
    def save(self, payload: dict) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/settings", {**payload, "proof": None}, self.guard(self.host))
        return status, body

    def marks(self) -> list:
        return self.snapshot()["settings"]["bookmarks"]

    def test_bookmarks_default_empty_and_are_stored_in_and_read_from_the_hub_settings(self):
        self.assertEqual(settings.SETTINGS["bookmarks"], [])
        self.assertEqual(self.marks(), [])
        saved = [{"name": "Main open", "q": "agent:Main status:open"}, {"name": "Gui", "q": "repo:gui"}]
        status, body = self.save({**self.snapshot()["settings"], "bookmarks": saved})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.marks(), saved)
        stored = json.loads((self.state / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["bookmarks"], saved)
        self.assertEqual(settings.Settings(self.state / "settings.json").get()["bookmarks"], saved)

    def test_a_page_without_the_bookmarks_section_keeps_the_saved_ones(self):
        saved = [{"name": "Mine", "q": "agent:me"}]
        self.assertEqual(self.save({**self.snapshot()["settings"], "bookmarks": saved})[0], 200)
        older = {key: value for key, value in self.snapshot()["settings"].items() if key != "bookmarks"}
        self.assertEqual(self.save(older)[0], 200)
        self.assertEqual(self.marks(), saved)

    def test_negative_control_a_malformed_bookmark_list_is_refused_and_nothing_changes(self):
        good = [{"name": "Mine", "q": "agent:me"}]
        self.assertEqual(self.save({**self.snapshot()["settings"], "bookmarks": good})[0], 200)
        broken = (
            {"name": "x", "q": "y"},
            [{"name": "", "q": "a"}],
            [{"name": "a\nb", "q": "a"}],
            [{"name": "a", "q": ""}],
            [{"name": "a", "q": "x" * (settings.QUERY_LIMIT + 1)}],
            [{"name": "a", "q": "b", "extra": 1}],
            [{"name": "a", "q": "b"}, {"name": "a", "q": "c"}],
            [{"name": f"n{index}", "q": "q"} for index in range(settings.BOOKMARKS_LIMIT + 1)],
            [{"name": 3, "q": "b"}],
        )
        for value in broken:
            with self.subTest(value=str(value)[:60]):
                self.assertEqual(self.save({**self.snapshot()["settings"], "bookmarks": value})[0], 400)
                self.assertEqual(self.marks(), good)


if __name__ == "__main__":
    unittest.main()
