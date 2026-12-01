"""Exercise requirement 125: GitHub PRs and issues as Match cards, the skip rules with their until, and their storage."""

from __future__ import annotations

import copy
import datetime
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_support import FIXTURES
from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import github, settings
from kvb_orchestrator.errors import ToolError

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js")
NOW = int(datetime.datetime(2026, 11, 29, 12, tzinfo=datetime.UTC).timestamp())
MATCH_FILE = FIXTURES / "match.json"
GUARDED = [
    ("^chore\\(deps\\)", True), ("bump [a-z]+ from", True), ("(?:fix|feat): ", True), ("(a+)?", True), ("[(a+)+]", True),
    ("(a+)+", False), ("(a|aa)*", False), ("((ab)*c)+", False), ("(x)\\1", False), ("(?=x)", False), ("(?i)x", False), ("(a", False), ("a)", False), ("[a", False), ("a" * 121, False),
]
PROBE = r"""
const vm = require("vm");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const context = {console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, encodeURIComponent, URLSearchParams};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.mods = {GitHubInbox, TaskQuery, GitHubMatch};", context);
const {GitHubInbox: G, TaskQuery: Q, GitHubMatch: M} = context.mods;
const view = input.view;
const ctx = {me: "Operator", viewer: view.viewer, now: input.now, stale: () => false, running: () => false};
const tasks = (cards) => cards.map((card) => card.task);
const skipped = (rows) => Object.fromEntries(rows.filter((row) => row.skipped).map((row) => [row.task, row.skipped]));
const out = {};
const base = M.deck(view, input.rules, new Set(), ctx);
out.cards = tasks(base.cards);
out.skipped = skipped(base.rows);
out.waits = G.rowsOf(view).map((row) => [row.task, M.waitsOnMe(row)]);
const core = base.cards.find((card) => card.task === "infinito-nexus/core#301");
out.card = {id: core.id, kind: core.kind, github: core.github, agent: core.agent, files: core.files.map((file) => [file.path, file.status, file.additions, file.deletions, file.patch]), checks: core.checks, waits: core.waits, mig: core.mig, url: core.url};
const green = JSON.parse(JSON.stringify(view));
green.prs.find((item) => item.number === 302).checks = "SUCCESS";
out.green = tasks(M.deck(green, input.rules, new Set(), ctx).cards);
out.titled = skipped(M.deck(view, input.titled, new Set(), ctx).rows);
const read = new Set([M.readKey(G.rowsOf(view).find((row) => row.number === 301))]);
out.read = tasks(M.deck(view, input.rules, read, ctx).cards);
const bumped = JSON.parse(JSON.stringify(view));
bumped.prs.find((item) => item.number === 301).updated = "2026-11-29T11:00:00Z";
out.readUpdated = tasks(M.deck(bumped, input.rules, read, ctx).cards);
const row = G.rowsOf(view).find((one) => one.number === 302);
const rule = (until, since) => ({name: "r", q: "author:dependabot", title: "", until, on: true, since});
const pushedLater = {...row, pushed: row.created + 3600};
out.until = {
  commitNone: M.untilHolds(rule("commit", 0), row, input.now), commitLater: M.untilHolds(rule("commit", 0), pushedLater, input.now), commitBeforeSince: M.untilHolds(rule("commit", row.created + 7200), pushedLater, input.now),
  daysShort: M.untilHolds(rule("90d", 0), row, input.now), daysLong: M.untilHolds(rule("1d", 0), row, input.now), never: M.untilHolds(rule("", 0), row, input.now),
  review: M.untilHolds(rule("review", 0), {...row, waits: ["new_review"]}, input.now), news: M.untilHolds(rule("news", 0), {...row, waits: ["mentioned"]}, input.now),
  newsAssigned: M.untilHolds(rule("news", 0), {...row, waits: ["assigned"]}, input.now),
};
out.off = skipped(M.deck(view, input.rules.map((one) => ({...one, on: false})), new Set(), ctx).rows);
out.guard = input.patterns.map((pattern) => M.titleProblem(pattern) === "");
out.problems = [
  M.ruleProblem({name: "x", q: "author:", title: "", until: "", on: true, since: 0}, []),
  M.ruleProblem({name: "x", q: "", title: "", until: "", on: true, since: 0}, []),
  M.ruleProblem({name: "x", q: "kind:pr", title: "", until: "later", on: true, since: 0}, []),
  M.ruleProblem({name: "Drafts", q: "kind:pr", title: "", until: "", on: true, since: 0}, input.rules),
  M.ruleProblem({name: "ok", q: "kind:pr checks:red age:>2d", title: "^chore", until: "3d", on: true, since: 0}, input.rules),
];
const pick = (text) => G.rowsOf(view).filter((one) => Q.matches(Q.parse(text), one, ctx)).map((one) => one.task);
out.keys = {
  bots: pick("author:dependabot,renovate"), me: pick("author:me"), bracketBot: Q.matches(Q.parse("author:dependabot"), {...row, worker: "dependabot[bot]"}, ctx),
  label: pick("label:bug"), draft: pick("draft:true"), base: pick("base:ma*"), red: pick("checks:red"), old: pick("age:>6d"), young: pick("age:<3d"), glob: pick("repo:infinito-nexus/*"),
  errors: ["checks:blue", "age:7", "draft:maybe"].map((text) => Q.parse(text).errors.map((error) => error.error)[0]),
};
console.log(JSON.stringify(out));
"""


def match_view() -> dict:
    """Returns:
        tests/fixtures/github/match.json as written, the shape the hub serves."""
    return json.loads(MATCH_FILE.read_text(encoding="utf-8"))


def titled_rules() -> list[dict]:
    return [{"name": "Deps bumps", "q": "", "title": "^chore\\(deps\\)", "until": "", "on": True, "since": 0}, *settings.SETTINGS["skips"]]


def probed(view: dict, changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        view: the served /api/github answer.
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over the 125 modules with the default skip rules.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    payload = {"sources": [read(name) for name in MODULES], "view": view, "rules": settings.SETTINGS["skips"], "titled": titled_rules(), "now": NOW, "patterns": [pattern for pattern, _ in GUARDED]}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def served_fixture(kept: Path) -> dict:
    """Returns:
        github.served() of tests/fixtures/github/match.json copied into kept/github, with a MIG base."""
    folder = kept / github.GITHUB
    folder.mkdir(parents=True, exist_ok=True)
    (folder / github.GITHUB_FILE).write_text(MATCH_FILE.read_text(encoding="utf-8"), encoding="utf-8")
    return github.served(folder, "https://mig.example")


CARDS = ["infinito-nexus/core#301", "infinito-nexus/core#303", "kevinveenbirkenbach/skills#63", "infinito-nexus/core#400"]
SKIPPED = {"infinito-nexus/core#302": "Bot PRs", "kevinveenbirkenbach/skills#61": "Drafts", "kevinveenbirkenbach/skills#62": "My PRs without news"}


class TestGithubCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.view = served_fixture(Path(tmp))
        cls.data = probed(cls.view, {})

    def test_what_waits_on_me_becomes_a_card_and_a_pr_that_waits_on_nobody_does_not(self):
        self.assertEqual(self.data["cards"], CARDS)
        self.assertIn(["kevinveenbirkenbach/skills#60", False], self.data["waits"])
        self.assertNotIn("kevinveenbirkenbach/skills#60", self.data["skipped"])

    def test_a_review_requested_pr_card_carries_checks_waits_links_and_its_files_for_focus_mode(self):
        card = self.data["card"]
        self.assertEqual((card["id"], card["kind"], card["github"], card["agent"], card["checks"], card["waits"]), ("gh:infinito-nexus/core#301", "pr", True, "alice", "SUCCESS", ["review_requested"]))
        self.assertEqual(card["files"], [["roles/web-app-nextcloud/vars/main.yml", "M", 2, 2, ""], ["roles/web-app-nextcloud/README.md", "A", 4, 0, ""]])
        self.assertEqual((card["url"], card["mig"]), ("https://github.com/infinito-nexus/core/pull/301", "https://mig.example/updates?ref=update%2Fnextcloud-pin"))

    def test_the_starting_rules_skip_red_bot_prs_drafts_and_my_quiet_prs_and_tasks_keeps_them_tagged(self):
        self.assertEqual(self.data["skipped"], SKIPPED)

    def test_a_bot_pr_comes_back_once_its_checks_turn_green(self):
        self.assertIn("infinito-nexus/core#302", self.data["green"])
        self.assertIn("infinito-nexus/core#303", self.data["cards"])

    def test_a_title_regex_rule_skips_the_matching_prs_at_the_next_draw(self):
        self.assertEqual(self.data["titled"], {**SKIPPED, "infinito-nexus/core#302": "Deps bumps", "infinito-nexus/core#303": "Deps bumps"})

    def test_a_switched_off_rule_skips_nothing(self):
        self.assertEqual(self.data["off"], {})

    def test_a_read_card_leaves_the_deck_until_github_shows_an_update(self):
        self.assertNotIn("infinito-nexus/core#301", self.data["read"])
        self.assertIn("infinito-nexus/core#301", self.data["readUpdated"])

    def test_until_commit_days_review_and_news(self):
        self.assertEqual(self.data["until"], {
            "commitNone": False, "commitLater": True, "commitBeforeSince": False, "daysShort": False, "daysLong": True, "never": False, "review": True, "news": True, "newsAssigned": False,
        })

    def test_the_rule_check_names_malformed_tokens_missing_filters_unknown_untils_and_taken_names(self):
        problems = self.data["problems"]
        self.assertTrue(problems[0].startswith("the filter has a malformed token: author:"))
        self.assertEqual(problems[1], "a rule needs a filter, a title regex or both")
        self.assertTrue(problems[2].startswith("until must be one of"))
        self.assertEqual(problems[3], "another rule is already named Drafts")
        self.assertEqual(problems[4], "")

    def test_the_128_keys_of_the_rules_match_github_rows(self):
        keys = self.data["keys"]
        self.assertEqual(keys["bots"], ["infinito-nexus/core#302", "infinito-nexus/core#303"])
        self.assertEqual(keys["me"], ["kevinveenbirkenbach/skills#62", "kevinveenbirkenbach/skills#63"])
        self.assertTrue(keys["bracketBot"])
        self.assertEqual(keys["label"], ["infinito-nexus/core#400"])
        self.assertEqual(keys["draft"], ["kevinveenbirkenbach/skills#61"])
        self.assertEqual(len(keys["base"]), 7)
        self.assertEqual(keys["red"], ["infinito-nexus/core#302"])
        self.assertIn("infinito-nexus/core#301", keys["old"])
        self.assertNotIn("infinito-nexus/core#302", keys["old"])
        self.assertEqual(keys["young"], ["infinito-nexus/core#302"])
        self.assertEqual(keys["glob"], ["infinito-nexus/core#301", "infinito-nexus/core#302", "infinito-nexus/core#303", "infinito-nexus/core#400"])
        self.assertEqual(keys["errors"], ["checks: green, red, running, none", "age: older or younger than, like >7d, <12h or >30m", "draft: true or false"])

    def test_negative_control_without_the_waits_check_the_quiet_pr_becomes_a_card(self):
        found = probed(self.view, {"githubmatch.js": ('const waitsOnMe = (row) => row.waits.length > 0 || row.sources.some((source) => source !== "waits");', "const waitsOnMe = () => true;")})
        self.assertIn("kevinveenbirkenbach/skills#60", found["cards"])

    def test_negative_control_without_the_green_until_the_bot_pr_stays_skipped(self):
        found = probed(self.view, {"githubmatch.js": ('green: () => row.checks === "SUCCESS",', "green: () => false,")})
        self.assertNotIn("infinito-nexus/core#302", found["green"])
        self.assertNotIn("infinito-nexus/core#303", found["cards"])

    def test_negative_control_without_the_read_filter_a_read_card_stays(self):
        found = probed(self.view, {"githubmatch.js": ("&& !read.has(readKey(row))", "")})
        self.assertIn("infinito-nexus/core#301", found["read"])

    def test_negative_control_without_the_author_normalising_a_bracketed_bot_escapes(self):
        found = probed(self.view, {"taskquery.js": ('.replace(/\\[bot\\]$/, "")', "")})
        self.assertFalse(found["keys"]["bracketBot"])


class TestTitleGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(match_view(), {})

    def test_the_page_guard_passes_plain_patterns_and_refuses_catastrophic_ones(self):
        self.assertEqual(self.data["guard"], [ok for _, ok in GUARDED])

    def test_the_hub_guard_agrees_with_the_page_guard_on_every_pattern(self):
        self.assertEqual([github.title_problem(pattern) == "" for pattern, _ in GUARDED], [ok for _, ok in GUARDED])

    def test_negative_control_without_the_nested_quantifier_check_the_page_lets_a_plus_plus_through(self):
        found = probed(match_view(), {"githubmatch.js": ("if (repeated && next !== \"?\" && group.inner) {", "if (false) {")})
        self.assertTrue(found["guard"][[pattern for pattern, _ in GUARDED].index("(a+)+")])


class TestSkipSettings(unittest.TestCase):
    def rule(self, **changes) -> dict:
        return {"name": "r", "q": "kind:pr", "title": "", "until": "", "on": True, "since": 0, **changes}

    def test_the_starting_rules_are_bot_prs_until_green_drafts_and_my_prs_without_news(self):
        self.assertEqual([(rule["name"], rule["until"]) for rule in settings.SETTINGS["skips"]], [("Bot PRs", "green"), ("Drafts", ""), ("My PRs without news", "news")])
        self.assertEqual(settings.valid_settings(settings.SETTINGS)["skips"], settings.SETTINGS["skips"])

    def test_a_page_without_the_skips_section_keeps_the_saved_rules(self):
        self.assertIn("skips", settings.LATE)

    def test_valid_rules_are_kept_in_order(self):
        rules = [self.rule(name="a", title="^chore\\(deps\\)", until="3d"), self.rule(name="b", q="", title="bump", until="commit", since=NOW)]
        self.assertEqual(github.skips_setting(rules), rules)

    def test_bad_rules_are_refused(self):
        wrong = [
            [self.rule(title="(a+)+")], [self.rule(title="(x)\\1")], [self.rule(until="later")], [self.rule(until="400d")], [self.rule(q="", title="")],
            [self.rule(name="")], [self.rule(name="a\nb")], [self.rule(q="x" * 501)], [self.rule(on="yes")], [self.rule(since=-1)], [self.rule(since=True)],
            [self.rule(), self.rule()], [{"name": "r"}], "rules", [self.rule()] * 41,
        ]
        for raw in wrong:
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ToolError):
                github.skips_setting(copy.deepcopy(raw))


class TestHubCards(HubCase):
    def test_cards_and_skips_come_from_the_fixture_github_json_through_the_hub_api_and_a_stored_rule(self):
        served_fixture(self.kept)
        status, _, body = self.get("/api/github")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(view["prs"][0]["paths"][0], {"path": "roles/web-app-nextcloud/vars/main.yml", "status": "M", "additions": 2, "deletions": 2})
        self.assertEqual(view["prs"][0]["pushed"], "2026-11-28T10:00:00Z")
        hub = self.httpd.hub
        saved = hub.settings.get()
        self.assertEqual(saved["skips"], settings.SETTINGS["skips"])
        hub.settings.put({**saved, "skips": titled_rules()}, saved)
        stored = hub.settings.get()["skips"]
        self.assertEqual(stored[0]["name"], "Deps bumps")
        found = probed(view, {})
        self.assertEqual((found["cards"], found["skipped"]), (CARDS, SKIPPED))
        with self.assertRaises(ToolError):
            hub.settings.put({**hub.settings.get(), "skips": [{**stored[0], "title": "(a|aa)*"}]}, hub.settings.get())


if __name__ == "__main__":
    unittest.main()
