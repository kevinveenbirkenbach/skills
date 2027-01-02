from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, REPO_ROOT
from test_hub_tab_flyout import DOM_STUB

PAGE = DOM_STUB + (REPO_ROOT / "tests" / "fixtures" / "agentlines" / "page.js").read_text(encoding="utf-8")
FACT = {"day": "2026-01-02", "steps": 9, "cost": 4.5, "unpriced": 0, "pauses": 2, "paused": 100, "stood": 60, "failures": 1, "tokens": 5000, "folder": "/work", "model": "claude-opus-9", "effort": "high", "size": 7000, "beaten": None}
USER_FILE = {"file": "/home/ada/.claude/settings.json", "value": "250000", "read": True}
PROJECT_FILE = {"file": "/work/.claude/settings.json", "value": "150000", "read": True}
VIEW = {"lines": {"agent": {"Ada": {"model": "opus", "compact": 300000}, "Bo": {"effort": "gone"}}, "hub": {}, "cloud": {"all": {"model": "sonnet"}}}, "problem": "", "models": ["opus", "sonnet"], "efforts": ["low", "high"], "sizes": [100000, 1000000], "agents": {"Ada": FACT},
        "beaten": None, "measured": {"at": 5, "problem": ""}}
MODELS = {"hub_tiers": {"fast": "fast", "balanced": "standard", "deep": "deep"}, "claude_tiers": {"fast": "haiku", "standard": "sonnet", "deep": "opus"}, "efforts": ["low", "high"],
          "defaults": {"explore": {"tier": "fast", "effort": "low"}, "review": {"tier": "deep", "effort": "occasion"}, "offline": {"tier": "local", "effort": "low"}}}
DEFAULT_SIZE = "default: Claude Code chooses"


class PageCase(unittest.TestCase):
    def page(self, *steps: list, **more: object) -> dict:
        given = {"view": VIEW, "models": MODELS, "days": None, "classes": {}, "names": ["Ada", "Cy"], "then": {}, "refused": "", "steps": steps, **more}
        done = subprocess.run(["node", "-e", PAGE, str(HUB / "templates"), json.dumps(given)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return json.loads(done.stdout)

    def table(self, *steps: list, **more: object) -> dict:
        return self.page(["open", "table"], *steps, **more)

    def control(self, seen: dict, label: str) -> dict:
        (found,) = (node for row in seen["rows"] for node in row["controls"] if node["label"] == label)
        return found

    def line(self, seen: dict, line: str) -> dict:
        (found,) = (row for row in seen["rows"] if row["line"] == line)
        return found


class TestTable(PageCase):
    def test_every_agent_the_hub_the_cloud_and_each_type_of_helper_has_one_line_with_the_value_in_force(self):
        (seen,) = self.table()["seen"]
        self.assertEqual([row["head"] for row in seen["rows"]], ["Ada", "Cy", "Bo", "Agents started from the hub", "Cloud agents", "Helper: explore", "Helper: review"])
        cells = {row["head"]: row["cells"] for row in seen["rows"]}
        self.assertEqual(cells["Ada"]["In force"], "claude-opus-9 · high · the size it was started with2026-01-02: $4.50, 2 pauses of 50 s")
        self.assertEqual(cells["Cy"]["In force"], "not measured · the size it was started with")
        self.assertEqual(cells["Agents started from the hub"]["In force"], "Claude Code's own · that of the model · Claude Code chooses")
        self.assertEqual(cells["Cloud agents"]["In force"], "sonnet · that of the model · on claude.ai")
        self.assertEqual(cells["Helper: explore"]["In force"], "haiku (fast) · low")
        self.assertEqual({head: row["Takes effect"] for head, row in cells.items()}, {**dict.fromkeys(("Ada", "Cy", "Bo", "Agents started from the hub", "Cloud agents"), "next start"), "Helper: explore": "at once", "Helper: review": "at once"})
        self.assertEqual((cells["Cloud agents"]["Compacts at"], cells["Helper: review"]["Compacts at"], cells["Helper: review"]["Effort"]), ("on claude.ai", "as its session", "by occasion"))

    def test_the_controls_show_the_signed_line_and_a_screen_reader_hears_the_agent_and_the_size(self):
        (seen,) = self.table()["seen"]
        model = self.control(seen, "Ada: model")
        self.assertEqual((model["value"], model["options"]), ("opus", [["", "default: Claude Code's own"], ["opus", "opus"], ["sonnet", "sonnet"]]))
        self.assertEqual(self.control(seen, "Ada: compacts at"), {"label": "Ada: compacts at", "off": False, "min": "90000", "max": "1000000", "step": "10000", "value": "300000", "spoken": "300,000 tokens"})
        self.assertEqual((self.control(seen, "Cy: compacts at")["value"], self.control(seen, "Cy: compacts at")["spoken"]), ("90000", DEFAULT_SIZE))
        self.assertEqual(self.control(seen, "Bo: effort")["options"][-1], ["gone", "gone (in no table any more)"])

    def test_one_passkey_signs_every_changed_line_and_nothing_else(self):
        done = self.table(["pick", "Ada: model", "sonnet"], ["slide", "Cy: compacts at", "450000"], ["pick", "Cloud agents: effort", "high"], ["press", "data-lines-sign", "line"])
        self.assertEqual([seen["buttons"] for seen in done["seen"]], [[], ["Sign 1 changed line"], ["Sign 2 changed lines"], ["Sign 3 changed lines"], []])
        argvs = [["set", "agent", "Ada", "--model", "sonnet", "--compact", "300000"], ["set", "agent", "Cy", "--compact", "450000"], ["set", "cloud", "all", "--model", "sonnet", "--effort", "high"]]
        self.assertEqual(done["signed"], [{"argvs": argvs, "label": "Settings of 3 lines", "same": True}])
        self.assertEqual(done["sent"], [["/api/agent-settings", argvs, {"signed": "Settings of 3 lines"}]])
        self.assertIn("signed, the runner writes it", self.line(done["seen"][-1], "agent Cy")["head"])

    def test_the_wait_ends_once_the_runner_wrote_the_line(self):
        written = {"lines": {**VIEW["lines"], "agent": {**VIEW["lines"]["agent"], "Cy": {"model": "opus"}}}}
        done = self.table(["pick", "Cy: model", "opus"], ["press", "data-lines-sign", "line"], ["later", 1], then=written)
        self.assertEqual([self.line(seen, "agent Cy")["head"] for seen in done["seen"]], ["Cy", "Cy", "Cysigned, the runner writes it", "Cy"])
        self.assertEqual(self.control(done["seen"][-1], "Cy: model")["value"], "opus")

    def test_the_signed_value_shows_until_the_last_look_finds_that_the_runner_wrote_none(self):
        done = self.table(["pick", "Cy: model", "opus"], ["press", "data-lines-sign", "line"], ["later", 2], ["later", 1])
        self.assertEqual([self.control(seen, "Cy: model")["value"] for seen in done["seen"][2:]], ["opus", "opus", ""])
        self.assertEqual([self.line(seen, "agent Cy")["head"] for seen in done["seen"][2:]], ["Cysigned, the runner writes it", "Cysigned, the runner writes it", "Cy"])

    def test_a_change_moved_back_asks_for_no_signature_and_the_lowest_notch_is_the_default(self):
        done = self.table(["slide", "Ada: compacts at", "310000"], ["slide", "Ada: compacts at", "300000"], ["slide", "Ada: compacts at", "90000"], ["press", "data-lines-sign", "line"])
        self.assertEqual([seen["buttons"] for seen in done["seen"][1:4]], [["Sign 1 changed line"], [], ["Sign 1 changed line"]])
        self.assertEqual(done["signed"][0]["argvs"], [["set", "agent", "Ada", "--model", "opus"]])
        self.assertEqual(self.control(done["seen"][3], "Ada: compacts at")["spoken"], DEFAULT_SIZE)

    def test_the_way_back_clears_the_line_and_is_off_without_one(self):
        done = self.table(["press", "aria-label", "Ada: back to the default"])
        self.assertEqual(done["sent"][0][1], [["clear", "agent", "Ada"]])
        self.assertEqual({head: self.control(done["seen"][0], f"{head}: back to the default")["off"] for head in ("Ada", "Cy", "Agents started from the hub", "Cloud agents", "Helper explore")}, {"Ada": False, "Cy": True, "Agents started from the hub": True, "Cloud agents": False, "Helper explore": True})

    def test_a_refused_passkey_or_hub_keeps_the_change_on_the_page(self):
        for refused, sent, told in (("passkey", 0, []), ("hub", 1, [["Settings of Ada: not changed", False]])):
            with self.subTest(refused=refused):
                done = self.table(["pick", "Ada: effort", "low"], ["press", "data-lines-sign", "line"], refused=refused)
                self.assertEqual((len(done["sent"]), done["told"]), (sent, told))
                self.assertEqual((done["seen"][-1]["buttons"], self.line(done["seen"][-1], "agent Ada")["head"]), (["Sign 1 changed line"], "Ada"))

    def test_a_drawn_again_table_keeps_the_keyboard_on_its_control(self):
        done = self.table(["pick", "Ada: effort", "low"], ["press", "data-lines-sign", "line"], ["focus", "Ada: compacts at"], ["later", 1])
        self.assertEqual(done["seen"][-1]["focus"], "Ada: compacts at")

    def test_a_file_that_beats_every_line_is_named_once_and_one_of_a_folder_at_its_agent(self):
        everywhere = {"compact": USER_FILE, "effort": None}
        for own, shown, force in ((everywhere, "", "250,000 tokens"), ({"compact": PROJECT_FILE, "effort": None}, "Size: /work/.claude/settings.json sets 150,000 tokens, which beats the line", "150,000 tokens")):
            with self.subTest(own=own):
                (seen,) = self.table(view={**VIEW, "beaten": everywhere, "agents": {"Ada": {**FACT, "beaten": own}}})["seen"]
                self.assertEqual([line.strip() for line in seen["beaten"]], ["Size: /home/ada/.claude/settings.json sets 250,000 tokens, which beats the line", *([shown] if shown else [])])
                self.assertIn(f"claude-opus-9 · high · {force}", self.line(seen, "agent Ada")["cells"]["In force"])
                self.assertIn("250,000 tokens", self.line(seen, "agent Cy")["cells"]["In force"])
                self.assertNotIn("250,000 tokens", self.line(seen, "hub all")["cells"]["In force"])

    def test_the_file_of_an_agent_named_like_the_line_of_the_hub_stays_with_that_agent(self):
        (seen,) = self.table(view={**VIEW, "agents": {"all": {**FACT, "beaten": {"compact": PROJECT_FILE, "effort": None}}}})["seen"]
        self.assertEqual({line: PROJECT_FILE["file"] in self.line(seen, line)["cells"]["In force"] for line in ("agent all", "hub all", "cloud all")}, {"agent all": True, "hub all": False, "cloud all": False})

    def test_a_file_nobody_can_read_or_with_a_strange_value_is_named_without_a_number(self):
        for found, words in (({**USER_FILE, "read": False, "value": ""}, "cannot be read, so what it sets is not known"), ({**USER_FILE, "value": ""}, "sets a value this page does not show, which beats the line")):
            with self.subTest(found=found):
                (seen,) = self.table(view={**VIEW, "beaten": {"compact": found, "effort": None}})["seen"]
                self.assertIn(f"/home/ada/.claude/settings.json {words}", seen["beaten"][0])
                self.assertIn("as /home/ada/.claude/settings.json says", self.line(seen, "agent Cy")["cells"]["In force"])

    def test_an_agent_named_like_something_every_object_has_gets_its_own_line(self):
        for name in ("constructor", "toString"):
            with self.subTest(name=name):
                (seen,) = self.table(names=["Ada", name])["seen"]
                self.assertIn("not measured", self.line(seen, f"agent {name}")["cells"]["In force"])
                self.assertEqual(self.control(seen, f"{name}: model")["value"], "")
                self.assertIn("No measurement", str(self.page(["open", "dialog", name], names=["Ada", name])))

    def test_the_page_says_what_it_could_not_read(self):
        (seen,) = self.table(view={**VIEW, "problem": "the file of the lines is damaged"})["seen"]
        self.assertIn("the file of the lines is damaged", seen["text"])
        (seen,) = self.table(view=None)["seen"]
        self.assertEqual((seen["text"], seen["rows"]), ("no answer", []))


class TestHelpers(PageCase):
    def test_a_type_of_helper_moves_its_class_through_the_one_save_of_the_settings(self):
        done = self.table(["pick", "Helper explore: model", "deep"], ["pick", "Helper explore: effort", "high"], ["press", "data-lines-sign", "helper type"], classes={"review": {"tier": "fast"}})
        self.assertEqual(done["seen"][2]["buttons"], ["Sign 1 changed helper type"])
        self.assertEqual((done["saved"], done["sent"]), ([{"review": {"tier": "fast"}, "explore": {"tier": "deep", "effort": "high"}}], []))
        self.assertEqual(self.line(done["seen"][-1], "helper explore")["cells"]["In force"], "opus (deep) · high")

    def test_the_way_back_of_a_helper_lets_its_class_follow_the_matrix(self):
        done = self.table(["press", "aria-label", "Helper review: back to the default"], classes={"review": {"tier": "fast", "note": "kept"}})
        self.assertEqual(done["saved"], [{"review": {"note": "kept"}}])
        self.assertTrue(self.control(done["seen"][-1], "Helper review: back to the default")["off"])


class TestDialog(PageCase):
    def test_the_tab_of_an_agent_shows_force_default_cost_and_when_a_change_takes_effect(self):
        (seen,) = self.page(["open", "dialog", "Ada"])["seen"]
        self.assertIn("In force: claude-opus-9. Default: Claude Code's own.", seen["fields"]["model"])
        self.assertIn("In force: high. Default: that of the model.", seen["fields"]["effort"])
        self.assertIn("In force: the size it was started with. Default: Claude Code chooses.", seen["fields"]["compact"])
        self.assertIn("Measured 2026-01-02: $4.50, 2 pauses of 50 s", seen["text"])
        self.assertIn("A change takes effect at the next start", seen["text"])

    def test_the_tab_signs_the_line_of_its_agent_alone(self):
        done = self.page(["open", "dialog", "Cy"], ["slide", "Cy: compacts at", "200000"], ["focus", "Sign the settings of Cy"], ["press", "data-line-sign"])
        self.assertEqual(done["sent"], [["/api/agent-settings", [["set", "agent", "Cy", "--compact", "200000"]], {"signed": "Settings of Cy"}]])
        self.assertIn("signed, the runner writes it", done["seen"][-1]["text"])
        self.assertEqual([seen["focus"] for seen in done["seen"][2:]], ["Sign the settings of Cy", "settings"])

    def test_the_command_of_the_tab_hands_the_name_over_whole(self):
        name = "Ada's $(id) \"x\""
        (seen,) = self.page(["open", "dialog", name])["seen"]
        said = subprocess.run(["bash", "-c", seen["command"][0].replace("python3 ~/.local/share/kvb-orchestrator/client/agentlines.py start", "printf %s")], capture_output=True, text=True, check=True, timeout=10).stdout
        self.assertEqual(said, name)
        self.assertIn("No measurement of this agent yet.", seen["text"])


class TestDays(PageCase):
    def test_the_daily_page_shows_measured_unmeasured_and_finished_work_apart(self):
        found = {**FACT, "unpriced": 1, "stood": 5400}
        days = {"at": 5, "problem": "", "days": [{"day": "2026-01-03", "agents": [{"agent": "Ada", "measured": found, "finished": 2}, {"agent": "Cy", "measured": None, "finished": 1}]}, {"day": "2026-01-02", "agents": []}, {"day": "2026-01-01", "agents": None}]}
        done = self.page(["open", "days"], ["press", "data-agent-open", "Ada"], days=days)
        self.assertEqual(done["seen"][0]["days"], [
            ["2026-01-03", "Ada", "claude-opus-9 · high", "9", "5000 in short", "at least $4.50", "2 · 2 min", "1.5 h", "1", "2"],
            ["2026-01-03", "Cy", *["–"] * 7, "1"],
            ["2026-01-01", "not measured"],
        ])
        self.assertEqual(done["opened"], ["Ada"])

    def test_the_home_tile_shows_the_first_lines_of_the_daily_page(self):
        days = {"at": 5, "problem": "", "days": [{"day": "2026-01-05", "agents": [{"agent": "Ada", "measured": FACT, "finished": 2}]}, *({"day": f"2026-01-0{day}", "agents": None} for day in (4, 3, 2))]}
        waits, tile, page = self.page(["open", "tile"], ["open", "tile"], ["open", "days"], days=days)["seen"]
        self.assertEqual(waits["text"], "Reading the measurement …")
        self.assertEqual((len(page["days"]), tile["days"], page["panels"]), (4, page["days"][:3], ["resources/daily"]))

    def test_the_home_tile_names_why_days_are_unmeasured_or_old_as_the_page_does(self):
        days = {"at": 5, "problem": "no measurement yet", "days": [{"day": "2026-01-05", "agents": None}]}
        _, tile, page = self.page(["open", "tile"], ["open", "tile"], ["open", "days"], days=days)["seen"]
        self.assertEqual([("no measurement yet" in seen["text"], seen["days"]) for seen in (tile, page)], [(True, [["2026-01-05", "not measured"]])] * 2)
        *_, tile, page = self.page(["open", "tile"], ["open", "tile"], ["lost"], ["open", "tile"], ["open", "tile"], ["open", "days"], days={**days, "problem": ""})["seen"]
        self.assertEqual([("no answer" in seen["text"], len(seen["days"])) for seen in (tile, page)], [(True, 1)] * 2)

    def test_without_an_answer_the_daily_page_and_its_home_tile_say_so(self):
        seen, _, tile = self.page(["open", "days"], ["open", "tile"], ["open", "tile"])["seen"]
        self.assertEqual((seen["days"], "no answer" in seen["text"], tile["text"]), ([], True, "No measurement: no answer"))


if __name__ == "__main__":
    unittest.main()
